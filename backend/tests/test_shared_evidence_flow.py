"""Shared evidence ownership, bounded supplementation and honest ungraded QA state."""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import yaml

from test_token_usage import bundle
from test_claim_verification import research, CLAIM, QUOTE, URL
from src.models.ai import AIUsageRecord
from src.models.article import BrandVoiceConfig, FinalArticlePayload, ResearchSource
from src.models.orchestrator import QACheckResult, QAJudgeLLMResponse, QARubricConfig
from src.stages.claim_verification import EvidenceComparison, verify_article_claims
from src.stages.editorial_research import research_external_sources, research_sources_prompt
from src.stages.evidence_ledger import evidence_version
from src.stages.qa_reporting import normalize_qa_report, review_fingerprint
from src.stages.qa_window_cache import JudgeWindowCache
from src.stages.stage9_drafting_geo import run_stage9_drafting_geo
from src.utils.exporters import read_json_artifact


@pytest.mark.parametrize("project_rules", [False, True])
def test_writer_uses_project_source_count_and_searches_in_writing_call(bundle, monkeypatch, project_rules):
    runtime, brief, facts, _, _ = bundle
    if project_rules:
        (runtime.workspace_dir / "brand_voice.yaml").write_text(yaml.safe_dump({
            "writing_instructions": "Viết rõ ràng.", "min_external_sources": 0,
        }, allow_unicode=True), encoding="utf-8")
    calls = []
    original = runtime.ai_router.call_structured_with_usage
    def capture(**kwargs):
        calls.append(kwargs)
        return original(**kwargs)
    monkeypatch.setattr(runtime.ai_router, "call_structured_with_usage", capture)
    run_stage9_drafting_geo(runtime, brief, facts)
    assert len(calls) == 1
    assert calls[0]["enable_search"] is True
    prompt = calls[0]["system_prompt"] + calls[0]["user_prompt"]
    assert "Tài liệu nguồn đã lưu" in prompt
    assert "Số URL nguồn ngoài tối thiểu theo dự án: 0" in prompt
    assert "Chủ động tìm" not in prompt
    assert "ít nhất 3 nguồn" not in prompt


def test_enough_pinned_sources_skip_search_and_preserve_fetched_page(bundle):
    runtime, brief, facts, _, _ = bundle
    url, body = "https://who.int/pinned", "Dữ kiện nguồn chính thức được cung cấp. " * 30
    calls = []
    class Search:
        def has_live_serp_provider(self): return True
        def get_serp_top10(self, *a, **k): pytest.fail("Already have the required evidence")
    class Scraper:
        def extract_clean_markdown(self, target):
            calls.append(target)
            return body
    runtime.connector_factory = SimpleNamespace(create=lambda name, **k: Search() if name == "dataforseo" else Scraper())
    voice = BrandVoiceConfig(min_external_sources=1, reference_source_urls=[url])
    research_external_sources(runtime, brief, facts, voice)
    first_version = evidence_version(facts)
    research_external_sources(runtime, brief, facts, voice)
    assert calls == [url]
    assert facts.research_sources[0].content_text == body
    assert facts.research_sources[0].source_id.startswith("src_")
    assert evidence_version(facts) == first_version


def test_window_evidence_can_select_proof_beyond_original_excerpt(bundle):
    _, _, facts, _, _ = bundle
    proof = "Quy định ALPHA_791 áp dụng chính xác cho nhóm được mô tả trong điều khoản này."
    facts.research_sources = [ResearchSource(url=URL, excerpt="Phần giới thiệu. " * 20,
        content_text=("Nội dung không liên quan. " * 400) + "\n\n" + proof)]
    prompt = research_sources_prompt(facts, query="ALPHA_791", max_chars=1500)
    assert proof in prompt
    assert len(prompt) <= 1500


def test_claim_repair_checks_only_new_claim_without_refetching_existing_evidence(research):
    runtime, brief, facts, calls, fetched = research
    facts.research_sources = [ResearchSource(url=URL, excerpt=QUOTE * 3, content_text=QUOTE * 3)]
    runtime.connector_factory = SimpleNamespace(create=lambda *a, **k: SimpleNamespace(has_live_serp_provider=lambda: False))
    verify_article_claims(runtime, brief, facts, CLAIM)
    assert len(calls) == 1 and not fetched
    verify_article_claims(runtime, brief, facts, CLAIM)
    assert len(calls) == 1
    second = CLAIM.replace("12/2022", "13/2022")
    verify_article_claims(runtime, brief, facts, CLAIM + "\n\n" + second)
    assert len(calls) == 2
    assert json.loads(calls[-1]["user_prompt"])["claims"] == [second]
    assert not fetched


def test_changed_evidence_invalidates_supported_claim_and_cached_missing_judgment(research):
    runtime, brief, facts, calls, _ = research
    facts.research_sources = [ResearchSource(url=URL, excerpt=QUOTE * 3, content_text=QUOTE * 3)]
    runtime.connector_factory = SimpleNamespace(create=lambda *a, **k: SimpleNamespace(has_live_serp_provider=lambda: False))
    verify_article_claims(runtime, brief, facts, CLAIM)
    assert facts.claim_verifications[0].status == "supported"
    facts.research_sources[0].content_text = "Nguồn mới không còn chứa đoạn trích được dùng trước đây. " * 5
    facts.research_sources[0].excerpt = facts.research_sources[0].content_text
    verify_article_claims(runtime, brief, facts, CLAIM)
    assert len(calls) == 2
    assert facts.claim_verifications[0].status == "insufficient"
    verify_article_claims(runtime, brief, facts, CLAIM)
    assert len(calls) == 2  # Same negative result, same evidence; no new paid check.
    facts.research_sources[0].content_text = QUOTE * 3
    verify_article_claims(runtime, brief, facts, CLAIM)
    assert len(calls) == 3
    assert facts.claim_verifications[0].status == "supported"


def test_fingerprint_ignores_network_bookkeeping_and_new_internal_link_markup(bundle):
    runtime, brief, facts, _, _ = bundle
    payload = read_json_artifact(FinalArticlePayload, runtime.article_dir(brief.slug) / "final_payload.json")
    brief.target_url = ""  # NEW has no public URL yet.
    payload.markdown_content = "# Bài\n\nĐọc thông tin dịch vụ để chuẩn bị."
    voice, rubric = BrandVoiceConfig(), QARubricConfig()
    before = review_fingerprint(payload, brief, facts, voice, rubric)
    facts.source_research_attempts["failed-request"] = datetime.now(timezone.utc)
    facts.verification_warnings.append("Một kết nối vừa được kiểm tra lại.")
    brief.internal_links_to_insert = [{"target_url": runtime.project.domain + "/dich-vu/"}]
    payload.markdown_content = payload.markdown_content.replace("thông tin dịch vụ", f"[thông tin dịch vụ]({runtime.project.domain}/dich-vu/)")
    assert review_fingerprint(payload, brief, facts, voice, rubric) == before


def test_window_cache_reuses_only_identical_prompt_and_route(bundle, tmp_path, monkeypatch):
    runtime, brief, _, _, _ = bundle
    calls = []
    def judge(**kwargs):
        calls.append(kwargs)
        return QAJudgeLLMResponse(fact_accuracy=89), AIUsageRecord(provider="codex", model="test")
    monkeypatch.setattr(runtime.ai_router, "call_structured_with_usage", judge)
    args = dict(task_name="stage20_qa_judge", project_id=runtime.project.id,
                writer_provider="gemini", system_prompt="Rules", user_prompt="Window one",
                response_model=QAJudgeLLMResponse)
    path = tmp_path / "windows.json"
    cache = JudgeWindowCache(path, runtime.project.id, brief.slug)
    cache.call(runtime.ai_router, **args)
    reloaded = JudgeWindowCache(path, runtime.project.id, brief.slug)
    response, usage = reloaded.call(runtime.ai_router, **args)
    assert len(calls) == 1 and reloaded.reused == 1
    assert response.fact_accuracy == 89 and usage.provider == "codex"
    reloaded.call(runtime.ai_router, **{**args, "user_prompt": "Changed window"})
    assert len(calls) == 2
    runtime.ai_router.config.tasks["stage20_qa_judge"].model += "-changed"
    reloaded.call(runtime.ai_router, **args)
    assert len(calls) == 3
    other = JudgeWindowCache(path, "other-project", brief.slug)
    assert not other.saved.windows


def test_legacy_ungraded_zero_is_null_without_losing_blockers(bundle):
    runtime, brief, _, _, _ = bundle
    report = QACheckResult(job_id="j", project_id=runtime.project.id, project_slug=runtime.project.slug,
        slug=brief.slug, deterministic_passed=False, verdict="REVISE", overall_score=0,
        coverage_ratio=0, sections_evaluated_count=0, hard_errors=["[EXTERNAL_SOURCES] Thiếu nguồn"])
    result = normalize_qa_report(report)
    assert result.overall_score is None and result.verdict == "REVISE"
    assert result.hard_errors and result.model_dump(mode="json")["overall_score"] is None


def test_changed_window_only_is_rejudged_and_source_version_invalidates_cache(bundle, monkeypatch):
    import src.stages.stage20_qa_llm_judge as stage20
    from src.models.orchestrator import Stage19DeterministicResult

    runtime, brief, facts, _, _ = bundle
    payload = read_json_artifact(FinalArticlePayload, runtime.article_dir(brief.slug) / "final_payload.json")
    payload.markdown_content = "# Bài\n\n" + "\n\n".join(
        f"## Phần {i}\n\n" + (f"Thông tin mục {i} được trình bày rõ ràng. " * 5)
        for i in range(1, 4))
    monkeypatch.setattr(stage20, "DEFAULT_JUDGE_WINDOW_CHARS", 300)
    calls = []
    def judge(**kwargs):
        calls.append(kwargs)
        return QAJudgeLLMResponse(), AIUsageRecord(provider="codex", model="test")
    monkeypatch.setattr(runtime.ai_router, "call_structured_with_usage", judge)
    args = dict(job_id="window-job", revision_number=0, settings=runtime.settings,
        project_service=runtime.project_service, ai_router=runtime.ai_router,
        payload=payload, brief=brief, fact_sheet=facts, brand_voice=BrandVoiceConfig(),
        stage19=Stage19DeterministicResult(job_id="window-job", project_id=payload.project_id,
            project_slug=payload.project_slug, slug=payload.slug, deterministic_passed=True))
    report = stage20.run_stage20_qa_llm_judge(**args)
    first_count = len(calls)
    assert first_count > 1 and report.coverage_ratio == 1
    stage20.run_stage20_qa_llm_judge(**{**args, "revision_number": 1})
    assert len(calls) == first_count
    payload.markdown_content = payload.markdown_content.replace("Thông tin mục 2", "Nội dung mục 2", 1)
    stage20.run_stage20_qa_llm_judge(**{**args, "revision_number": 2})
    assert len(calls) == first_count + 1
    facts.research_sources.append(ResearchSource(url=URL, excerpt=QUOTE * 3))
    refreshed = stage20.run_stage20_qa_llm_judge(**args)
    assert len(calls) == first_count * 2 + 1
    assert refreshed.evidence_version != report.evidence_version


def test_ungraded_result_clears_previous_job_score(bundle, monkeypatch):
    from test_content_quality_flow import make_orchestrator, make_job, report_for
    from src.models.orchestrator import OrchestratorJobStatus as S

    runtime, brief, _, _, _ = bundle
    orch = make_orchestrator(runtime, monkeypatch)
    job = make_job(orch, runtime, brief)
    job = orch.store.transition_status(job.job_id, S.DRAFTING, last_qa_score=88)
    job = orch.store.transition_status(job.job_id, S.QA_CHECKING)
    monkeypatch.setattr(orch, "_run_qa_for_job", lambda *a, **k:
        report_for(job, runtime, brief, verdict="REVISE",
            release_readiness="NEEDS_DATA_COMPLETION", coverage_ratio=0,
            sections_evaluated_count=0).model_copy(update={"overall_score": None}))
    updated, _ = orch.process_job(job.job_id)
    assert updated.last_qa_score is None and updated.status == S.AWAITING_APPROVAL


def test_grounding_refresh_keeps_successful_external_sources(bundle):
    from src.stages.stage8_grounding import run_stage8_grounding
    from src.utils.exporters import write_json_artifact

    runtime, brief, facts, _, _ = bundle
    facts.research_sources = [ResearchSource(url=URL, excerpt=QUOTE * 3, content_text=QUOTE * 3)]
    write_json_artifact(facts, runtime.article_dir(brief.slug) / "01_fact_sheet.json")
    (runtime.workspace_dir / "brand_voice.yaml").write_text(
        yaml.safe_dump({"min_external_sources": 1}), encoding="utf-8")
    runtime.connector_factory = SimpleNamespace(create=lambda *a, **k: pytest.fail("Enough saved external evidence"))
    refreshed = run_stage8_grounding(runtime, brief)
    assert refreshed.research_sources[0].content_text == QUOTE * 3


def test_failed_claim_search_is_not_repeated_until_evidence_or_request_changes(research):
    runtime, brief, facts, calls, _ = research
    queries = []
    class Search:
        def has_live_serp_provider(self): return True
        def get_serp_top10(self, items, **kwargs):
            queries.extend(items)
            return {}
    runtime.connector_factory = SimpleNamespace(create=lambda *a, **k: Search())
    verify_article_claims(runtime, brief, facts, CLAIM)
    before = list(queries)
    verify_article_claims(runtime, brief, facts, CLAIM)
    assert queries == before and before and not calls


def test_claim_budget_failure_is_propagated_without_fake_insufficient_cache(research):
    from src.core.exceptions import TokenBudgetExceededError
    runtime, brief, facts, _, _ = research
    facts.research_sources = [ResearchSource(url=URL, excerpt=QUOTE * 3)]
    def exceeded(**kwargs): raise TokenBudgetExceededError("stop")
    runtime.ai_router.call_structured_with_usage = exceeded
    with pytest.raises(TokenBudgetExceededError):
        verify_article_claims(runtime, brief, facts, CLAIM)
    assert not facts.claim_verifications


def test_unknown_citation_cannot_pass_even_when_project_requires_zero_sources(bundle):
    from src.stages.editorial_research import audit_external_citations
    runtime, _, facts, _, _ = bundle
    errors = audit_external_citations('<a href="https://who.int/never-read">Nguồn</a>',
                                      facts, runtime.project.domain, 0)
    assert errors and "chưa có trong bộ bằng chứng" in errors[0]


def test_cached_sources_are_revalidated_when_authority_policy_changes(bundle):
    runtime, brief, facts, _, _ = bundle
    facts.research_sources = [ResearchSource(url="https://old-authority.example/a", excerpt="Saved evidence " * 30)]
    research_external_sources(runtime, brief, facts, BrandVoiceConfig(min_external_sources=0))
    assert not facts.research_sources


def test_expired_claim_result_is_rechecked_from_saved_evidence(research):
    runtime, brief, facts, calls, fetched = research
    facts.research_sources = [ResearchSource(url=URL, excerpt=QUOTE * 3)]
    verify_article_claims(runtime, brief, facts, CLAIM)
    facts.claim_verifications[0].checked_at -= timedelta(hours=25)
    verify_article_claims(runtime, brief, facts, CLAIM)
    assert len(calls) == 2 and not fetched


def test_removing_bad_source_does_not_trigger_research_when_enough_good_sources_remain(bundle):
    runtime, brief, facts, _, _ = bundle
    facts.research_sources = [ResearchSource(url="https://who.int/good", excerpt=QUOTE * 3),
                             ResearchSource(url="https://unapproved.example/bad", excerpt=QUOTE * 3)]
    runtime.connector_factory = SimpleNamespace(create=lambda *a, **k: pytest.fail("Enough good sources remain"))
    research_external_sources(runtime, brief, facts, BrandVoiceConfig(min_external_sources=1))
    assert [s.url for s in facts.research_sources] == ["https://who.int/good"]
