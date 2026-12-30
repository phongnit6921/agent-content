"""Regression coverage for handing over reviewed content without repeated full rewrites."""
from types import SimpleNamespace

import pytest
import yaml

from test_token_usage import bundle
from src.core.orchestrator import SEOOrchestrator
from src.models.article import BrandVoiceConfig, FinalArticlePayload, ResearchSource
from src.models.orchestrator import (
    QACheckResult, QARubricConfig, UnverifiedClaimRecord, OrchestratorJobStatus as S,
)
from src.stages.editorial_research import _is_source_relevant, research_external_sources
from src.stages.qa_reporting import normalize_qa_report, review_fingerprint
from src.stages.stage9_drafting_geo import run_stage9_drafting_geo
from src.stages.stage19_qa_deterministic import run_stage19_qa_deterministic
from src.utils.exporters import read_json_artifact, write_json_artifact


def make_orchestrator(runtime, monkeypatch):
    orch = SEOOrchestrator(settings=runtime.settings, db=runtime.project_service.db,
        project_service=runtime.project_service, ai_router=runtime.ai_router,
        connector_factory=runtime.connector_factory)
    monkeypatch.setattr(orch, "_safe_send_alert", lambda *a, **k: None)
    monkeypatch.setattr(orch, "_safe_send_approval_request", lambda *a, **k: None)
    return orch


def make_job(orch, runtime, brief):
    job = orch.store.create_job(project_id=runtime.project.id, source_type="ROADMAP_NEW",
        node_id=brief.node_id, target_url=brief.target_url, slug=brief.slug)
    for state in (S.BRIEFING, S.BRIEF_READY):
        job = orch.store.transition_status(job.job_id, state)
    return job


def report_for(job, runtime, brief, verdict="PASS", **kwargs):
    return QACheckResult(job_id=job.job_id, project_id=runtime.project.id,
        project_slug=runtime.project.slug, slug=brief.slug, deterministic_passed=True,
        verdict=verdict, overall_score=90 if verdict == "PASS" else 45, **kwargs)


def test_project_writer_receives_shared_evidence_contract_and_word_allocation(bundle):
    runtime, brief, facts, provider, _ = bundle
    (runtime.workspace_dir / "brand_voice.yaml").write_text(yaml.safe_dump({
        "writing_instructions": "Giữ phong cách riêng của dự án.",
        "target_word_count_range": [100, 200],
    }, allow_unicode=True), encoding="utf-8")
    brief.required_entities = ["thiết bị cần xác nhận"]
    run_stage9_drafting_geo(runtime, brief, facts)
    call = provider.calls[0]
    assert "Giữ phong cách riêng" in call["system_prompt"]
    assert "HỢP ĐỒNG CHẤT LƯỢNG CHUNG" in call["system_prompt"]
    assert "không tự áp dụng cho từng gói" in call["system_prompt"]
    assert "thiết bị cần xác nhận" in call["system_prompt"]
    assert "PHÂN BỔ TỪ" in call["user_prompt"]
    assert len(provider.calls) == 1


@pytest.mark.parametrize("title", [
    "Khám sức khỏe tiền hôn nhân và sàng lọc trước sinh, sơ sinh",
    "Antibody level after hepatitis-B vaccination in hemodialysis patients",
    "Impact of body mass index on immunogenicity in bariatric surgery candidates",
])
def test_school_article_rejects_wrong_population_even_when_terms_match(bundle, title):
    _, brief, _, _, _ = bundle
    brief.main_keyword = "gói khám sức khỏe tổng quát trẻ em học sinh"
    brief.required_entities = ["HBsAb", "BMI", "hepatitis B"]
    relevant, _ = _is_source_relevant("https://pubmed.ncbi.nlm.nih.gov/123/", title,
        title + " khám sức khỏe tổng quát hepatitis B BMI " * 30, brief)
    assert not relevant


def test_cached_wrong_population_cannot_meet_source_requirement(bundle):
    runtime, brief, facts, _, _ = bundle
    brief.main_keyword = "khám sức khỏe trẻ em học sinh"
    facts.research_sources = [ResearchSource(url="https://pubmed.ncbi.nlm.nih.gov/123/",
        title="Hepatitis B vaccination in hemodialysis patients", excerpt="hemodialysis " * 40)]
    runtime.connector_factory = SimpleNamespace(create=lambda *a, **k:
        SimpleNamespace(has_live_serp_provider=lambda: False))
    research_external_sources(runtime, brief, facts, BrandVoiceConfig(min_external_sources=1))
    assert not facts.research_sources


def test_findings_are_deduplicated_without_calling_missing_evidence_false(bundle):
    runtime, brief, _, _, _ = bundle
    claim = "Gói có 10 danh mục."
    report = report_for(SimpleNamespace(job_id="j"), runtime, brief, verdict="FAIL",
        hallucination_flags=[
            {"claim_in_article": claim, "issue": "Chưa xác nhận phạm vi.", "section_heading": "Mở bài"},
            {"claim_in_article": "**Gói có 10 danh mục**", "issue": "Chưa xác nhận phạm vi.", "section_heading": "FAQ"},
        ], unverified_claims=[UnverifiedClaimRecord(claim_text=claim, reason="Chưa đủ chứng cứ.")],
        actionable_revision_notes=[f"Nhóm sửa {i}" for i in range(26)])
    result = normalize_qa_report(report)
    assert len(result.issues) == 1
    assert len(result.hallucination_flags) == 1
    assert result.issues[0].evidence_status == "unsupported"
    assert result.issues[0].sections == ["Mở bài", "FAQ"]
    assert len(result.actionable_revision_notes) == 5
    # Normalization must be idempotent and preserve evidence at every location.
    assert normalize_qa_report(result).model_dump() == result.model_dump()


@pytest.mark.parametrize("after_repair", ["PASS", "FAIL"])
def test_draft_goes_to_human_without_automatic_repair(bundle, monkeypatch, after_repair):
    runtime, brief, _, _, image = bundle
    orch = make_orchestrator(runtime, monkeypatch)
    job = make_job(orch, runtime, brief)
    calls = []
    def content(**kwargs):
        calls.append(("write", kwargs["revision_notes"], kwargs["image_mode"]))
        return SimpleNamespace(article_dir=runtime.article_dir(brief.slug), job_id="content",
            pre_qa_report=SimpleNamespace(placeholder_count=0))
    def review(current, **kwargs):
        calls.append(("review", current.status))
        assert current.status == S.QA_CHECKING
        if current.revision_count:
            assert current.metadata["last_revision_notes"] == ["Bỏ cam kết thời gian chưa có nguồn."]
        verdict = "FAIL" if current.revision_count == 0 else after_repair
        return report_for(job, runtime, brief, verdict=verdict,
            actionable_revision_notes=["Bỏ cam kết thời gian chưa có nguồn."] if verdict == "FAIL" else [])
    monkeypatch.setattr("src.core.orchestrator.run_content_pipeline", content)
    monkeypatch.setattr(orch, "_run_qa_for_job", review)
    result, _ = orch.process_job(job.job_id)
    assert result.status == S.AWAITING_APPROVAL
    assert [call[0] for call in calls] == ["write", "review"]
    assert calls[0][1] is None
    assert calls[0][2] == "placeholder"
    assert result.revision_count == 0
    assert image.read_bytes() == b"saved-image-content"


def test_core_data_gap_stops_before_repair_call(bundle, monkeypatch):
    runtime, brief, _, _, _ = bundle
    orch = make_orchestrator(runtime, monkeypatch)
    job = make_job(orch, runtime, brief)
    for state in (S.DRAFTING, S.QA_CHECKING):
        job = orch.store.transition_status(job.job_id, state)
    monkeypatch.setattr(orch, "_run_qa_for_job", lambda *a, **k:
        report_for(job, runtime, brief, verdict="REVISE", core_answer_missing=True,
            release_readiness="NEEDS_DATA_COMPLETION", actionable_revision_notes=["Bổ sung bảng giá."]))
    monkeypatch.setattr("src.core.orchestrator.run_content_pipeline", lambda **k: pytest.fail("Must not rewrite missing data"))
    result, _ = orch.process_job(job.job_id)
    assert result.status == S.AWAITING_APPROVAL
    assert result.revision_count == 0


def test_fingerprint_changes_with_claims_metadata_evidence_and_requirements(bundle):
    runtime, brief, facts, _, _ = bundle
    payload = read_json_artifact(FinalArticlePayload, runtime.article_dir(brief.slug) / "final_payload.json")
    voice, rubric = BrandVoiceConfig(), QARubricConfig()
    original = review_fingerprint(payload, brief, facts, voice, rubric)
    changed = payload.model_copy(deep=True)
    changed.metadata.meta_description += " Thêm cam kết."
    assert review_fingerprint(changed, brief, facts, voice, rubric) != original
    facts.missing_info_warnings.append("Giá chưa có xác nhận.")
    assert review_fingerprint(payload, brief, facts, voice, rubric) != original
    facts.missing_info_warnings.clear()
    brief.information_gain_angles.append("Góc nhìn mới")
    assert review_fingerprint(payload, brief, facts, voice, rubric) != original


def test_fingerprint_keeps_structure_and_ignores_only_internal_link_markup(bundle):
    runtime, brief, facts, _, _ = bundle
    payload = read_json_artifact(FinalArticlePayload, runtime.article_dir(brief.slug) / "final_payload.json")
    original = review_fingerprint(payload, brief, facts, BrandVoiceConfig(), QARubricConfig())
    payload.markdown_content = payload.markdown_content.replace(
        "[liên kết](https://alpha.example.com/dich-vu/)", "liên kết")
    assert review_fingerprint(payload, brief, facts, BrandVoiceConfig(), QARubricConfig()) == original
    payload.markdown_content = payload.markdown_content.replace("\n## Quy trình", " ## Quy trình")
    assert review_fingerprint(payload, brief, facts, BrandVoiceConfig(), QARubricConfig()) != original


def test_identical_review_reused_but_final_technical_errors_still_fail(bundle, monkeypatch):
    runtime, brief, facts, _, _ = bundle
    orch = make_orchestrator(runtime, monkeypatch)
    job = make_job(orch, runtime, brief)
    payload_path = runtime.article_dir(brief.slug) / "final_payload.json"
    payload = read_json_artifact(FinalArticlePayload, payload_path)
    from src.stages.stage19_qa_deterministic import load_qa_rubric
    voice = runtime.load_brand_voice(runtime.load_source_context())
    review = report_for(job, runtime, brief, judge_provider="codex", review_phase="content",
        content_fingerprint=review_fingerprint(payload, brief, facts, voice, load_qa_rubric(runtime.settings)))
    monkeypatch.setattr(orch, "load_latest_qa_report", lambda *a: review)
    monkeypatch.setattr(runtime.ai_router, "call_structured_with_usage", lambda **k: pytest.fail("No AI grading"))
    job = orch.store.update_metadata(job.job_id, {"media_approved_at": "test"})
    # Keep semantic text fixed but introduce a real final HTML security error.
    payload.html_content = '<h1 onclick="evil()">Khám tổng quát</h1>'
    write_json_artifact(payload, payload_path)
    result = orch._run_qa_for_job(job)
    assert not result.deterministic_passed
    assert result.verdict != "PASS"
    assert any("UNSAFE_HTML" in error for error in result.hard_errors)


def test_content_review_ignores_planned_media_but_keeps_editorial_placeholders(bundle):
    runtime, brief, _, _, _ = bundle
    payload = read_json_artifact(FinalArticlePayload, runtime.article_dir(brief.slug) / "final_payload.json")
    payload.markdown_content += (
        "\n<!-- SEO_AGENT_MEDIA_START -->\n"
        "> **[MEDIA PLACEHOLDER — HERO]** `hero.webp`\n"
        "> **Hướng dẫn Design / Chụp ảnh thật:** Ghi chú ảnh.\n"
        "<!-- SEO_AGENT_MEDIA_END -->\n"
    )
    payload.markdown_content += "\n[CẦN BỔ SUNG: giấy phép cốt lõi]\n"
    result = run_stage19_qa_deterministic(job_id="j", payload=payload, brief=brief,
        brand_voice=BrandVoiceConfig(), rubric=QARubricConfig(), content_only=True)
    assert result.placeholders_found
    assert not result.production_artifacts_found


def test_full_draft_pipeline_uses_one_write_and_code_review(bundle, monkeypatch):
    from src.models.ai import AIUsageRecord
    from src.models.orchestrator import QAJudgeLLMResponse

    runtime, brief, facts, provider, _ = bundle
    brief.internal_links_to_insert = [{"target_url": runtime.project.domain + "/dich-vu/", "anchor_text": "liên kết"}]
    write_json_artifact(brief, runtime.briefs_dir / (brief.slug + "_brief.json"))
    monkeypatch.setattr("src.stages.content_pipeline.run_stage8_grounding", lambda *a, **k: facts)
    original_call = provider.call_structured
    def structured(**kwargs):
        if kwargs["response_model"] is QAJudgeLLMResponse:
            provider.calls.append(kwargs)
            assert "HỢP ĐỒNG CHẤT LƯỢNG CHUNG" in kwargs["system_prompt"]
            assert "Không trừ điểm vì chưa có ảnh/internal link" in kwargs["system_prompt"]
            return QAJudgeLLMResponse(fact_accuracy=90, eeat_info_gain=90,
                geo_structure=90, brand_voice=90), AIUsageRecord(provider="codex", model=kwargs["model"])
        return original_call(**kwargs)
    monkeypatch.setattr(provider, "call_structured", structured)
    orch = make_orchestrator(runtime, monkeypatch)
    job = make_job(orch, runtime, brief)
    result, review = orch.process_job(job.job_id)
    assert result.status == S.AWAITING_APPROVAL
    assert review.verdict == "PASS" and review.review_method == "code"
    assert not review.judge_provider and review.overall_score is None
    assert review.review_phase == "content" and review.content_fingerprint
    assert len(provider.calls) == 1  # One draft; QA uses zero AI calls.
    payload = read_json_artifact(FinalArticlePayload, runtime.article_dir(brief.slug) / "final_payload.json")
    assert payload.metadata.faq_items[0].answer == "Hỏi cơ sở khám để được hướng dẫn."


def test_saved_review_becomes_stale_when_metadata_or_project_rules_change(bundle, monkeypatch):
    runtime, brief, facts, _, _ = bundle
    orch = make_orchestrator(runtime, monkeypatch)
    job = make_job(orch, runtime, brief)
    payload_path = runtime.article_dir(brief.slug) / "final_payload.json"
    payload = read_json_artifact(FinalArticlePayload, payload_path)
    from src.stages.stage19_qa_deterministic import load_qa_rubric
    voice = runtime.load_brand_voice(runtime.load_source_context())
    report = report_for(job, runtime, brief, judge_provider="codex",
        content_fingerprint=review_fingerprint(payload, brief, facts, voice, load_qa_rubric(runtime.settings)))
    qa_path = runtime.workspace_dir / "10_qa_reports" / f"{job.job_id}_rev0_qa.json"
    qa_path.parent.mkdir(exist_ok=True)
    write_json_artifact(report, qa_path)
    assert not orch.load_latest_qa_report(job).stale
    payload.metadata.seo_title += " mới"
    write_json_artifact(payload, payload_path)
    assert orch.load_latest_qa_report(job).stale
    payload.metadata.seo_title = payload.metadata.seo_title.removesuffix(" mới")
    write_json_artifact(payload, payload_path)
    rule_path = runtime.workspace_dir / "knowledge_base" / "writing-rules.md"
    rule_path.parent.mkdir(exist_ok=True)
    rule_path.write_text("Quy tắc mới.", encoding="utf-8")
    assert orch.load_latest_qa_report(job).stale


def test_new_data_completion_report_is_current_even_without_ai_grading(bundle, monkeypatch):
    runtime, brief, _, provider, _ = bundle
    orch = make_orchestrator(runtime, monkeypatch)
    job = make_job(orch, runtime, brief)
    payload_path = runtime.article_dir(brief.slug) / "final_payload.json"
    payload = read_json_artifact(FinalArticlePayload, payload_path)
    payload.markdown_content += "\n[CẦN BỔ SUNG: giấy phép cốt lõi]\n"
    write_json_artifact(payload, payload_path)
    result = orch._run_qa_for_job(job)
    assert not result.judge_provider and result.content_fingerprint
    assert not orch.load_latest_qa_report(job).stale
    assert not provider.calls


def test_revision_receives_remaining_word_budget_and_treats_qa_suggestions_as_unverified(bundle):
    from src.stages.stage9_drafting_geo import count_markdown_words
    runtime, brief, facts, provider, _ = bundle
    original = read_json_artifact(FinalArticlePayload, runtime.article_dir(brief.slug) / "final_payload.json")
    run_stage9_drafting_geo(runtime, brief, facts, revision_notes=["Sửa mở bài theo nguồn."])
    call = provider.calls[0]
    remaining = brief.target_word_count_range[1] - count_markdown_words(original.markdown_content)
    assert f"chỉ còn {remaining} từ" in call["user_prompt"]
    assert "Gợi ý sửa của QA cũng KHÔNG phải bằng chứng" in call["system_prompt"]


def test_judge_receives_previous_fix_requests_without_exempting_them_from_evidence(bundle, tmp_path):
    from test_stage20_qa_fixes import _sample_brief, _sample_payload
    from src.models.ai import AIUsageRecord
    from src.models.article import FactSheet
    from src.models.orchestrator import QAJudgeLLMResponse, Stage19DeterministicResult
    from src.stages.stage20_qa_llm_judge import run_stage20_qa_llm_judge
    runtime, _, _, _, _ = bundle
    brief, payload = _sample_brief(), _sample_payload()
    payload.writer_provider, payload.writer_model = "gemini", "test"
    facts = FactSheet(project_id=payload.project_id, project_slug=payload.project_slug,
        node_id=payload.node_id, slug=payload.slug, action_tag="NEW")
    captured = []
    def judge(**kwargs):
        captured.append(kwargs)
        return QAJudgeLLMResponse(), AIUsageRecord(provider="codex", model="test")
    run_stage20_qa_llm_judge(job_id="j", revision_number=1, settings=runtime.settings,
        project_service=SimpleNamespace(project_workspace_dir=lambda _: tmp_path, record_audit_log=lambda **k: None),
        ai_router=SimpleNamespace(call_structured_with_usage=judge), payload=payload, brief=brief,
        fact_sheet=facts, brand_voice=BrandVoiceConfig(), rubric=QARubricConfig(),
        stage19=Stage19DeterministicResult(job_id="j", project_id=payload.project_id,
            project_slug=payload.project_slug, slug=payload.slug, deterministic_passed=True),
        previous_revision_notes=["Câu sửa từng được QA đề xuất."])
    assert "Câu sửa từng được QA đề xuất." in captured[0]["system_prompt"]
    assert "Không miễn kiểm chứng" in captured[0]["system_prompt"]


@pytest.mark.parametrize("answer", ["Giá theo tài liệu được cung cấp.", "Bạn có thể liên hệ cơ sở để đặt lịch."])
def test_contact_footer_does_not_become_part_of_the_last_faq(answer):
    from src.stages.stage12_meta_schema import extract_faq_items_from_markdown
    markdown = ("## Câu hỏi thường gặp\n\n### Hỏi gì?\n\n" + answer
        + "\n\nLiên hệ trực tiếp để nhận bảng chi tiết hoặc đặt lịch.\n\n"
          "Thông tin liên hệ TOMEC:\nĐịa chỉ: Hà Nội.\nHotline: 123.\n"
          "\n## Tài liệu tham khảo\n- Nguồn\n")
    items = extract_faq_items_from_markdown(markdown)
    assert len(items) == 1 and items[0].answer == answer
