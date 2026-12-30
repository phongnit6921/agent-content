"""Regression coverage for bounded article generation and subscription token spending."""
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from src.api.deps import build_container
from src.clients.ai_router import AIRouter
from src.core.db_models import CostLogORM
from src.core.exceptions import TokenBudgetExceededError
from src.core.orchestrator import SEOOrchestrator
from src.core.orchestrator_store import OrchestratorStore
from src.models.ai import AIUsageRecord
from src.models.article import (
    ArticleDraftLLMResponse, ArticleRevisionLLMResponse, ArticleMetadata,
    FactSheet, FinalArticlePayload, KeywordCoverage, MediaAsset, MediaManifest,
    PreQAReport, SchemaBundle,
)
from src.models.brief import ContentBrief, HeadingOutlineItem
from src.models.orchestrator import QACheckResult, OrchestratorJobStatus as S, UnverifiedClaimRecord
from src.stages.content_common import ContentRuntime
from src.stages.content_pipeline import run_content_pipeline
from src.stages.stage9_drafting_geo import apply_revision_patches, run_stage9_drafting_geo
from src.utils.exporters import write_json_artifact


BODY = "# Khám tổng quát\n\nGiới thiệu cần sửa.\n\n## Quy trình\n\nGiữ nguyên đoạn này và [liên kết](https://alpha.example.com/dich-vu/).\n\n## Câu hỏi thường gặp\n\n### Chuẩn bị gì?\n\nHỏi cơ sở khám để được hướng dẫn.\n"


class SpyProvider:
    def __init__(self):
        self.calls = []

    def call_structured(self, **kwargs):
        self.calls.append(kwargs)
        cls = kwargs["response_model"]
        if cls is ArticleDraftLLMResponse:
            result = cls(
                markdown_content=BODY,
                seo_title="Khám tổng quát: hướng dẫn chuẩn bị và quy trình",
                meta_description="Tìm hiểu khám tổng quát, cách chuẩn bị, quy trình thực hiện và những câu hỏi cần trao đổi với cơ sở khám.",
            )
        elif cls is ArticleRevisionLLMResponse:
            result = cls(patches=[{"old_text": "Giới thiệu cần sửa.", "new_text": "Giới thiệu đã sửa."}])
        else:
            raise AssertionError(f"Unexpected extra AI call: {kwargs['response_model']}")
        return result, AIUsageRecord(provider="gemini", model="test", tokens_in=20000,
                                     tokens_out=3000, estimated_usd=0)


@pytest.fixture
def bundle(isolated_env, two_projects):
    settings, db, service = isolated_env
    project, _ = two_projects
    provider = SpyProvider()
    router = AIRouter(settings=settings, project_service=service,
                      providers={"gemini": provider, "codex": provider})
    factory = SimpleNamespace()
    runtime = ContentRuntime(settings=settings, project=project, project_service=service,
                             ai_router=router, connector_factory=factory)
    brief = ContentBrief(project_id=project.id, project_slug=project.slug, node_id="node_1",
                         slug="kham-tong-quat", main_keyword="khám tổng quát", action_tag="NEW",
                         page_type="BLOG_GUIDE", search_intent="INFORMATIONAL",
                         schema_markup_types=["Article", "FAQPage"],
                         target_word_count_range=(20, 200), target_url=project.domain + "/kham-tong-quat/",
                         heading_outline=[HeadingOutlineItem(level="H2", text="Quy trình")])
    write_json_artifact(brief, runtime.briefs_dir / (brief.slug + "_brief.json"))
    art = runtime.article_dir(brief.slug)
    facts = FactSheet(project_id=project.id, project_slug=project.slug, node_id=brief.node_id,
                      slug=brief.slug, action_tag="NEW")
    write_json_artifact(facts, art / "01_fact_sheet.json")
    meta = ArticleMetadata(seo_title="Khám tổng quát", meta_description="Hướng dẫn khám tổng quát.",
                           url_slug=brief.slug)
    schema = SchemaBundle(project_id=project.id, project_slug=project.slug, node_id=brief.node_id,
                          slug=brief.slug, metadata=meta, json_ld_schemas=[])
    pre = PreQAReport(project_id=project.id, project_slug=project.slug, node_id=brief.node_id,
                      slug=brief.slug, passed=True, keyword_coverage=KeywordCoverage())
    payload = FinalArticlePayload(project_id=project.id, project_slug=project.slug,
                                   node_id=brief.node_id, slug=brief.slug, metadata=meta,
                                   markdown_content=BODY, html_content="<p>saved</p>",
                                   schema_bundle=schema, pre_qa_report=pre,
                                   writer_provider="gemini", writer_model="test")
    write_json_artifact(payload, art / "final_payload.json")
    image = runtime.assets_dir(brief.slug) / "hero.webp"
    image.write_bytes(b"saved-image-content")
    manifest = MediaManifest(project_id=project.id, project_slug=project.slug,
                             node_id=brief.node_id, slug=brief.slug, image_mode="generate",
                             assets=[MediaAsset(asset_id="hero", placement_heading="Khám tổng quát",
                                                image_type="HERO", prompt_or_instruction="saved",
                                                seo_filename="hero.webp", alt_text="Ảnh cũ",
                                                local_path="assets/hero.webp")])
    write_json_artifact(manifest, art / "04_media_manifest.json")
    return runtime, brief, facts, provider, image


def test_first_draft_uses_one_call_for_all_headings(bundle):
    runtime, brief, facts, provider, _ = bundle
    result = run_stage9_drafting_geo(runtime, brief, facts)
    assert "Giữ nguyên đoạn này" in result
    assert len(provider.calls) == 1
    assert provider.calls[0]["response_model"] is ArticleDraftLLMResponse
    assert "FULL_ARTICLE" in provider.calls[0]["user_prompt"]
    assert "Quy trình" in provider.calls[0]["user_prompt"]


def test_writer_does_not_promote_customer_wishes_to_verified_service_facts():
    from src.models.article import VerifiedFact
    from src.stages.stage9_drafting_geo import _relevant_facts

    sheet = FactSheet(project_id="p", project_slug="clinic", node_id="n", slug="article", action_tag="NEW",
        verified_facts=[
            VerifiedFact(fact_id="wish", fact="Cần hồ sơ, báo cáo sức khỏe tổng hợp",
                         source_file="persona.md", heading_context="Khách hàng > Nỗi đau"),
            VerifiedFact(fact_id="goal", fact="Lấy mẫu tận nơi, khám lưu động",
                         source_file="persona.md", heading_context="Mong muốn"),
            VerifiedFact(fact_id="proof", fact="Hỗ trợ lấy mẫu tận nơi",
                         source_file="source_context.yaml", heading_context="usp_and_proofs"),
        ])
    context = _relevant_facts(sheet, "lấy mẫu tận nơi và báo cáo sức khỏe tổng hợp")
    assert "[proof]" in context
    assert "source_context.yaml" in context and "usp_and_proofs" in context
    assert "[wish]" not in context and "[goal]" not in context


def test_revision_preserves_unchanged_text_and_media_with_only_one_ai_call(bundle, monkeypatch):
    runtime, brief, _, provider, image = bundle
    def unexpected(*args, **kwargs):
        raise AssertionError("Revision must not regenerate facts or internal links")
    monkeypatch.setattr("src.stages.content_pipeline.run_stage8_grounding", unexpected)
    monkeypatch.setattr("src.stages.content_pipeline.run_stage10_internal_links", unexpected)
    result = run_content_pipeline(settings=runtime.settings, project_service=runtime.project_service,
                                  ai_router=runtime.ai_router, connector_factory=runtime.connector_factory,
                                  project_slug_or_id=runtime.project.id, slug=brief.slug,
                                  revision_notes=["Sửa mở bài cho rõ hơn."])
    assert len(provider.calls) == 1
    assert provider.calls[0]["response_model"] is ArticleRevisionLLMResponse
    assert "Giới thiệu đã sửa." in result.final_payload.markdown_content
    assert "Giữ nguyên đoạn này và [liên kết](https://alpha.example.com/dich-vu/)." in result.final_payload.markdown_content
    assert image.read_bytes() == b"saved-image-content"
    assert result.media_manifest.assets[0].local_path == "assets/hero.webp"
    assert result.schema_bundle.metadata.faq_items[0].answer == "Hỏi cơ sở khám để được hướng dẫn."
    faq = next(s for s in result.schema_bundle.json_ld_schemas if s["@type"] == "FAQPage")
    assert faq["mainEntity"][0]["acceptedAnswer"]["text"] == "Hỏi cơ sở khám để được hướng dẫn."
    assert (result.article_dir / "02_before_revision.md").read_text(encoding="utf-8") == BODY


@pytest.mark.parametrize("change_body", [False, True])
def test_qa_revision_repairs_metadata_and_schema_in_the_same_call(bundle, monkeypatch, change_body):
    runtime, brief, _, provider, image = bundle
    description = "Tìm hiểu lấy mẫu tận nơi và phân tích mẫu tại phòng xét nghiệm TOMEC đạt ISO 15189:2022."
    title = "Lấy mẫu tận nơi: phạm vi dịch vụ TOMEC"

    def revise(**kwargs):
        provider.calls.append(kwargs)
        assert "Meta Description: Hướng dẫn khám tổng quát." in kwargs["user_prompt"]
        return ArticleRevisionLLMResponse(
            patches=([{"old_text": "Giới thiệu cần sửa.", "new_text": "Giới thiệu đã sửa."}]
                     if change_body else []),
            seo_title=title, meta_description=description,
        ), AIUsageRecord(provider="gemini", model="test", tokens_in=200, tokens_out=100)

    monkeypatch.setattr(runtime.ai_router, "call_structured_with_usage", revise)
    result = run_content_pipeline(
        settings=runtime.settings, project_service=runtime.project_service,
        ai_router=runtime.ai_router, connector_factory=runtime.connector_factory,
        project_slug_or_id=runtime.project.id, slug=brief.slug,
        revision_notes=["Sửa phạm vi ISO trong meta description."],
    )
    saved = FinalArticlePayload.model_validate_json(
        (result.article_dir / "final_payload.json").read_text(encoding="utf-8"))
    assert saved.metadata.meta_description == description
    assert saved.metadata.seo_title == title
    article_schema = next(s for s in saved.schema_bundle.json_ld_schemas if s["@type"] == "Article")
    assert article_schema["description"] == description
    assert article_schema["headline"] == title
    assert ("Giới thiệu đã sửa." if change_body else "Giới thiệu cần sửa.") in saved.markdown_content
    assert "Giữ nguyên đoạn này" in saved.markdown_content
    assert image.read_bytes() == b"saved-image-content"
    assert len(provider.calls) == 1


def test_invalid_body_patch_does_not_commit_metadata(bundle, monkeypatch):
    runtime, brief, facts, _, _ = bundle
    before = (runtime.article_dir(brief.slug) / "final_payload.json").read_bytes()
    monkeypatch.setattr(runtime.ai_router, "call_structured_with_usage", lambda **kwargs: (
        ArticleRevisionLLMResponse(patches=[{"old_text": "absent", "new_text": "replacement"}],
                                   meta_description="Corrected description."),
        AIUsageRecord(provider="gemini", model="test"),
    ))
    updates = {}
    with pytest.raises(ValueError, match="exactly one"):
        run_stage9_drafting_geo(runtime, brief, facts, revision_notes=["Sửa meta và thân bài"],
                                metadata_updates=updates)
    assert not updates
    assert (runtime.article_dir(brief.slug) / "final_payload.json").read_bytes() == before


@pytest.mark.parametrize("patches", [
    [{"old_text": "không tồn tại", "new_text": "mới"}],
    [{"old_text": "a", "new_text": "mới"}],
    [{"old_text": "abc", "new_text": "x"}, {"old_text": "bc", "new_text": "y"}],
    [],
])
def test_ambiguous_or_overlapping_patches_never_replace_draft(patches):
    with pytest.raises(ValueError):
        apply_revision_patches("abc abcde", ArticleRevisionLLMResponse(patches=patches))


def test_zero_dollar_usage_is_capped_across_child_stages_and_restarts(bundle):
    runtime, _, _, provider, _ = bundle
    service = runtime.project_service
    parent = service.create_job(project_id=runtime.project.id, job_type="orchestrator", stage="test", status="running")
    child = service.create_job(project_id=runtime.project.id, job_type="content_production", stage="test", status="running")
    runtime.settings.max_job_ai_tokens = 40000
    router = runtime.ai_router
    with router.job_token_budget(runtime.project.id, parent.id):
        router.call_structured_with_usage(task_name="stage9_section_writer", system_prompt="S", user_prompt="U",
                                          response_model=ArticleDraftLLMResponse,
                                          project_id=runtime.project.id, job_id=child.id)
    # Simulate another process/router after restart: persisted parent totals remain authoritative.
    fresh = AIRouter(settings=runtime.settings, project_service=service,
                     providers={"gemini": provider, "codex": provider})
    with fresh.job_token_budget(runtime.project.id, parent.id):
        fresh.call_structured_with_usage(task_name="stage9_section_writer", system_prompt="S", user_prompt="U",
                                         response_model=ArticleDraftLLMResponse,
                                         project_id=runtime.project.id, job_id=child.id)
        with pytest.raises(TokenBudgetExceededError):
            fresh.call_structured_with_usage(task_name="stage9_section_writer", system_prompt="S", user_prompt="U",
                                             response_model=ArticleDraftLLMResponse,
                                             project_id=runtime.project.id, job_id=child.id)
    assert len(provider.calls) == 2
    with service.db.session() as session:
        logs = list(session.scalars(select(CostLogORM)))
    assert all(row.job_id == parent.id for row in logs)
    assert all(row.estimated_usd == 0 for row in logs)
    assert fresh.billing_job_id(runtime.project.id, child.id) == child.id


def test_prompt_guard_rejects_before_provider(bundle):
    runtime, _, _, provider, _ = bundle
    runtime.settings.max_ai_prompt_chars = 1000
    with pytest.raises(TokenBudgetExceededError):
        runtime.ai_router.call_structured_with_usage(task_name="stage9_section_writer", system_prompt="S",
                                                      user_prompt="x" * 1001,
                                                      response_model=ArticleDraftLLMResponse,
                                                      project_id=runtime.project.id)
    assert not provider.calls


@pytest.mark.parametrize("reason", ["missing_sources", "no_improvement"])
def test_orchestrator_stops_without_another_rewrite(bundle, monkeypatch, reason):
    runtime, brief, _, provider, _ = bundle
    store = OrchestratorStore(db=runtime.project_service.db, project_service=runtime.project_service)
    orch = SEOOrchestrator(settings=runtime.settings, db=runtime.project_service.db,
                           project_service=runtime.project_service, ai_router=runtime.ai_router,
                           connector_factory=runtime.connector_factory, store=store)
    job = store.create_job(project_id=runtime.project.id, source_type="ROADMAP_NEW",
                            node_id=brief.node_id, target_url=brief.target_url, slug=brief.slug)
    for st in (S.BRIEFING, S.BRIEF_READY, S.DRAFTING, S.QA_CHECKING):
        job = store.transition_status(job.job_id, st)
    if reason == "no_improvement":
        job = store.transition_status(job.job_id, S.REVISION_REQUIRED, revision_count=1, last_qa_score=85)
        job = store.transition_status(job.job_id, S.DRAFTING)
        job = store.transition_status(job.job_id, S.QA_CHECKING)
    qa = QACheckResult(job_id=job.job_id, project_id=runtime.project.id,
                       project_slug=runtime.project.slug, slug=brief.slug, deterministic_passed=True,
                       verdict="REVISE", overall_score=75, release_readiness="BLOCKED",
                       unverified_claims=([UnverifiedClaimRecord(claim_text="Medical claim", risk_level="HIGH")]
                                          if reason == "missing_sources" else []))
    monkeypatch.setattr(orch, "_run_qa_for_job", lambda *args, **kwargs: qa)
    result, _ = orch.process_job(job.job_id)
    assert result.status == S.AWAITING_APPROVAL
    assert result.metadata["stop_reason"] is None
    assert result.last_qa_score is None
    assert not provider.calls


def test_missing_data_skips_llm_judge(bundle):
    runtime, brief, _, provider, _ = bundle
    payload_path = runtime.article_dir(brief.slug) / "final_payload.json"
    payload = FinalArticlePayload.model_validate_json(payload_path.read_text(encoding="utf-8"))
    payload.markdown_content += "\n[CẦN BỔ SUNG: giấy phép dịch vụ]\n"
    write_json_artifact(payload, payload_path)
    store = OrchestratorStore(db=runtime.project_service.db, project_service=runtime.project_service)
    orch = SEOOrchestrator(settings=runtime.settings, db=runtime.project_service.db,
                           project_service=runtime.project_service, ai_router=runtime.ai_router,
                           connector_factory=runtime.connector_factory, store=store)
    job = store.create_job(project_id=runtime.project.id, source_type="ROADMAP_NEW",
                            node_id=brief.node_id, target_url=brief.target_url, slug=brief.slug)
    qa = orch._run_qa_for_job(job)
    assert qa.release_readiness == "NEEDS_DATA_COMPLETION"
    assert qa.coverage_ratio == 0
    assert qa.sections_evaluated_count == 0
    assert qa.placeholders_found
    assert not provider.calls


def test_unique_but_overlapping_patches_are_rejected():
    response = ArticleRevisionLLMResponse(patches=[
        {"old_text": "abc", "new_text": "new"},
        {"old_text": "cde", "new_text": "other"},
    ])
    with pytest.raises(ValueError, match="Overlapping"):
        apply_revision_patches("abcdef", response)


def test_dashboard_exposes_tokens_even_when_recorded_cost_is_zero(bundle):
    from fastapi.testclient import TestClient
    from src.api.server import create_app
    runtime, _, _, _, _ = bundle
    runtime.project_service.record_cost_log(
        project_id=runtime.project.id, task_name="stage9_section_writer",
        usage=AIUsageRecord(provider="gemini", model="test", tokens_in=21000,
                            tokens_out=4000, estimated_usd=0),
    )
    container = build_container(settings=runtime.settings)
    try:
        client = TestClient(create_app(container=container))
        response = client.get("/api/projects")
        assert response.status_code == 200
        item = next(p for p in response.json() if p["id"] == runtime.project.id)
        assert item["daily_ai_tokens"] == 25000
        assert item["daily_spend_usd"] == 0
        kpis = client.get("/api/dashboard/global").json()["kpis"]
        assert kpis["today_ai_tokens"] == 25000
    finally:
        container.close()


def test_legacy_child_usage_cannot_be_reset_by_resuming(bundle):
    runtime, _, _, provider, _ = bundle
    service = runtime.project_service
    parent = service.create_job(project_id=runtime.project.id, job_type="orchestrator", stage="test", status="running")
    child = service.create_job(project_id=runtime.project.id, job_type="content_production", stage="test", status="running")
    runtime.settings.max_job_ai_tokens = 40000
    service.record_cost_log(project_id=runtime.project.id, job_id=child.id,
                             task_name="stage9_section_writer",
                             usage=AIUsageRecord(provider="gemini", model="test", tokens_in=35000,
                                                 tokens_out=0, estimated_usd=0))
    with runtime.ai_router.job_token_budget(runtime.project.id, parent.id, legacy_job_ids=(child.id,)):
        with pytest.raises(TokenBudgetExceededError):
            runtime.ai_router.call_structured_with_usage(
                task_name="stage9_section_writer", system_prompt="S", user_prompt="U",
                response_model=ArticleDraftLLMResponse, project_id=runtime.project.id,
            )
    assert not provider.calls


def test_concurrent_token_reservations_and_project_scope(bundle):
    runtime, _, _, _, _ = bundle
    parent = runtime.project_service.create_job(project_id=runtime.project.id, job_type="orchestrator",
                                                stage="test", status="running")
    runtime.settings.max_job_ai_tokens = 40000
    with runtime.ai_router.job_token_budget(runtime.project.id, parent.id):
        with runtime.ai_router.reserve_job_tokens(runtime.project.id, parent.id, 30000):
            with pytest.raises(TokenBudgetExceededError):
                with runtime.ai_router.reserve_job_tokens(runtime.project.id, parent.id, 15000):
                    pytest.fail("Combined reservations must be capped")
        with pytest.raises(ValueError, match="Cross-project"):
            runtime.ai_router.billing_job_id("different-project", parent.id)
    assert not runtime.ai_router._reserved_tokens


@pytest.mark.parametrize("job_type", ["strategy_pipeline", "strategy_brief", "orchestrator", "content_production"])
def test_strategy_uses_its_own_durable_token_limit(bundle, job_type):
    runtime, _, _, provider, _ = bundle
    service = runtime.project_service
    job = service.create_job(project_id=runtime.project.id, job_type=job_type, stage="test", status="running")
    used_tokens = runtime.settings.max_job_ai_tokens - 3000
    next_tokens = 39614
    service.record_cost_log(
        project_id=runtime.project.id, job_id=job.id, task_name="stage4_intent_classifier",
        usage=AIUsageRecord(provider="gemini", model="test", tokens_in=used_tokens, tokens_out=0, estimated_usd=0),
    )
    strategy = job_type.startswith("strategy_")
    assert runtime.settings.max_strategy_ai_tokens == 2000000
    if strategy:
        with runtime.ai_router.reserve_job_tokens(runtime.project.id, job.id, next_tokens):
            pass  # The exact reservation from the reported failure now fits.
        runtime.settings.max_strategy_ai_tokens = used_tokens + next_tokens - 1000
    with pytest.raises(TokenBudgetExceededError, match=("MAX_STRATEGY_AI_TOKENS" if strategy else "MAX_JOB_AI_TOKENS")):
        with runtime.ai_router.reserve_job_tokens(runtime.project.id, job.id, next_tokens):
            pytest.fail("The appropriate budget must still be enforced")
    assert not runtime.ai_router._reserved_tokens
    assert not provider.calls


def test_article_parent_budget_still_includes_strategy_brief_child(bundle):
    runtime, _, _, _, _ = bundle
    service = runtime.project_service
    parent = service.create_job(project_id=runtime.project.id, job_type="orchestrator", stage="test", status="running")
    child = service.create_job(project_id=runtime.project.id, job_type="strategy_brief", stage="stage7", status="running")
    with runtime.ai_router.job_token_budget(runtime.project.id, parent.id):
        with pytest.raises(TokenBudgetExceededError, match="MAX_JOB_AI_TOKENS"):
            with runtime.ai_router.reserve_job_tokens(
                runtime.project.id, child.id, runtime.settings.max_job_ai_tokens + 10000
            ):
                pytest.fail("Stage 7 must not evade its article parent's budget")


def test_intent_checkpoint_key_includes_route_and_prompt(bundle):
    from src.stages.stage4_serp_clustering import _intent_batch_key
    runtime, _, _, _, _ = bundle
    original = _intent_batch_key(runtime, "system", "user")
    assert _intent_batch_key(runtime, "system", "changed") != original
    runtime.ai_router.config.tasks["stage4_intent_classifier"].temperature = 0.2
    assert _intent_batch_key(runtime, "system", "user") != original


def test_oversized_draft_shortens_once_before_downstream_work(bundle, monkeypatch):
    from src.stages.stage9_drafting_geo import enforce_article_length, count_markdown_words
    runtime, brief, _, _, _ = bundle
    oversized = "# Hướng dẫn\n\n" + "Nội dung. " * 250
    calls = []
    def shorten(**kwargs):
        calls.append(kwargs)
        return ArticleDraftLLMResponse(markdown_content=BODY), AIUsageRecord(provider="gemini", model="test")
    monkeypatch.setattr(runtime.ai_router, "call_structured_with_usage", shorten)
    result, usage = enforce_article_length(runtime, brief, oversized)
    assert count_markdown_words(result) <= 200
    assert len(calls) == 1
    assert usage.provider == "gemini"
    assert (runtime.article_dir(brief.slug) / "02_before_shortening.md").read_text(encoding="utf-8") == oversized


def test_unsuccessful_shortening_stops_and_preserves_saved_draft(bundle, monkeypatch):
    from src.stages.stage9_drafting_geo import enforce_article_length
    runtime, brief, _, _, _ = bundle
    oversized = "# Hướng dẫn\n\n" + "Nội dung. " * 250
    path = runtime.article_dir(brief.slug) / "02_draft_raw.md"
    path.write_text(BODY, encoding="utf-8")
    def unchanged(**kwargs):
        return ArticleDraftLLMResponse(markdown_content=oversized), AIUsageRecord(provider="gemini", model="test")
    monkeypatch.setattr(runtime.ai_router, "call_structured_with_usage", unchanged)
    with pytest.raises(ValueError, match="WORD_COUNT"):
        enforce_article_length(runtime, brief, oversized)
    assert path.read_text(encoding="utf-8") == BODY


def test_judge_automatically_uses_other_provider_after_actual_writer_fallback(bundle):
    runtime, _, _, _, _ = bundle
    router = runtime.ai_router
    # The configured route says Gemini wrote, but the saved draft was actually written by Codex.
    configured = router.resolve_task("stage20_qa_judge", runtime.project.id)
    assert configured.provider == "codex"
    gemini_calls, codex_calls = [], []
    class Provider:
        def __init__(self, name, calls): self.name, self.calls = name, calls
        def call_structured(self, **kwargs):
            self.calls.append(kwargs)
            return ArticleDraftLLMResponse(markdown_content=BODY), AIUsageRecord(provider=self.name, model=kwargs["model"])
    router.providers = {"gemini": Provider("gemini", gemini_calls), "codex": Provider("codex", codex_calls)}
    _, usage = router.call_structured_with_usage(task_name="stage20_qa_judge", system_prompt="S", user_prompt="U",
        response_model=ArticleDraftLLMResponse, project_id=runtime.project.id, writer_provider="codex")
    assert usage.provider == "gemini"
    assert len(gemini_calls) == 1 and not codex_calls


def test_same_provider_judge_only_after_independent_provider_fails(bundle):
    from src.core.exceptions import AIRouterError
    runtime, _, _, _, _ = bundle
    calls = []
    class Provider:
        def __init__(self, name): self.name = name
        def call_structured(self, **kwargs):
            calls.append(self.name)
            if self.name == "codex": raise AIRouterError("Independent provider unavailable")
            return ArticleDraftLLMResponse(markdown_content=BODY), AIUsageRecord(provider=self.name, model=kwargs["model"])
    router = runtime.ai_router
    router.config.tasks["stage20_qa_judge"].provider = "gemini"
    router.config.tasks["stage20_qa_judge"].model = "same-writer"
    router.providers = {name: Provider(name) for name in ("gemini", "codex")}
    _, usage = router.call_structured_with_usage(task_name="stage20_qa_judge", system_prompt="S", user_prompt="U",
        response_model=ArticleDraftLLMResponse, project_id=runtime.project.id, writer_provider="gemini")
    assert calls == ["codex", "gemini"]
    assert usage.fallback_used


def test_new_article_pipeline_needs_only_writer_ai_call(bundle, monkeypatch):
    runtime, brief, facts, provider, _ = bundle
    brief.recommended_title_options = ["Khám tổng quát: hướng dẫn chuẩn bị và quy trình"]
    brief.recommended_meta_description = "Tìm hiểu khám tổng quát, cách chuẩn bị, quy trình thực hiện và những câu hỏi cần trao đổi với cơ sở khám."
    brief.internal_links_to_insert = [{"target_url": "https://alpha.example.com/dich-vu/",
                                      "anchor_texts": ["đoạn này"], "link_type": "LATERAL"}]
    write_json_artifact(brief, runtime.briefs_dir / (brief.slug + "_brief.json"))
    monkeypatch.setattr("src.stages.content_pipeline.run_stage8_grounding", lambda *args: facts)
    result = run_content_pipeline(settings=runtime.settings, project_service=runtime.project_service,
        ai_router=runtime.ai_router, connector_factory=runtime.connector_factory,
        project_slug_or_id=runtime.project.id, slug=brief.slug, image_mode="placeholder")
    assert len(provider.calls) == 1
    assert result.schema_bundle.schema_valid
    assert result.final_payload.metadata.faq_items[0].answer == "Hỏi cơ sở khám để được hướng dẫn."
    assert result.media_manifest.assets
    assert all(a.local_path is None for a in result.media_manifest.assets)
    assert "https://alpha.example.com/dich-vu/" in result.final_payload.markdown_content
    assert "Giữ nguyên đoạn này" in result.final_payload.markdown_content


def test_completed_draft_metadata_replaces_brief_suggestions_without_extra_call(bundle, monkeypatch):
    from src.utils.exporters import read_json_artifact

    runtime, brief, facts, provider, _ = bundle
    brief.recommended_title_options = ["Khám tổng quát: tiêu đề gợi ý trước khi viết bài"]
    brief.recommended_meta_description = "Gợi ý cũ từ dàn ý."
    write_json_artifact(brief, runtime.briefs_dir / (brief.slug + "_brief.json"))
    manifest = read_json_artifact(MediaManifest, runtime.article_dir(brief.slug) / "04_media_manifest.json")
    monkeypatch.setattr("src.stages.content_pipeline.run_stage8_grounding", lambda *args: facts)
    monkeypatch.setattr("src.stages.content_pipeline.run_stage11_media_assets",
                        lambda runtime, brief, markdown, **kwargs: (manifest, markdown))
    result = run_content_pipeline(settings=runtime.settings, project_service=runtime.project_service,
        ai_router=runtime.ai_router, connector_factory=runtime.connector_factory,
        project_slug_or_id=runtime.project.id, slug=brief.slug, image_mode="placeholder")
    assert len(provider.calls) == 1
    assert result.final_payload.metadata.seo_title == "Khám tổng quát: hướng dẫn chuẩn bị và quy trình"
    assert result.final_payload.metadata.meta_description == (
        "Tìm hiểu khám tổng quát, cách chuẩn bị, quy trình thực hiện và những câu hỏi cần trao đổi với cơ sở khám."
    )
    assert result.schema_bundle.json_ld_schemas[0]["headline"] == result.final_payload.metadata.seo_title


def test_shortening_updates_metadata_for_the_final_version(bundle, monkeypatch):
    from src.stages.stage9_drafting_geo import enforce_article_length

    runtime, brief, _, _, _ = bundle
    updates = {"seo_title": "Tiêu đề cũ", "meta_description": "Mô tả cũ."}
    response = ArticleDraftLLMResponse(markdown_content=BODY,
        seo_title="Khám tổng quát: cách chuẩn bị trước buổi khám",
        meta_description="Những câu hỏi cần trao đổi với cơ sở khám.")
    monkeypatch.setattr(runtime.ai_router, "call_structured_with_usage",
                        lambda **kwargs: (response, AIUsageRecord(provider="gemini", model="test")))
    result, usage = enforce_article_length(runtime, brief, "# Bài\n\n" + "Nội dung. " * 250,
                                          metadata_updates=updates)
    assert usage is not None
    assert result.strip() == BODY.strip()
    assert updates == {"seo_title": response.seo_title, "meta_description": response.meta_description}


def test_deterministic_qa_blocks_cut_off_metadata(bundle):
    from src.stages.stage19_qa_deterministic import load_qa_rubric, run_stage19_qa_deterministic
    from src.utils.exporters import read_json_artifact

    runtime, brief, _, _, _ = bundle
    payload = read_json_artifact(FinalArticlePayload, runtime.article_dir(brief.slug) / "final_payload.json")
    payload.metadata.seo_title = "Khám sức khỏe tổng quát tại TOMEC gồm"
    payload.metadata.meta_description = "Hướng dẫn chuẩn bị trước khi nội."
    result = run_stage19_qa_deterministic(job_id="test", payload=payload, brief=brief,
        brand_voice=runtime.load_brand_voice(), rubric=load_qa_rubric(runtime.settings),
        project_domain=runtime.project.domain, workspace_dir=runtime.workspace_dir, verify_live_http=False)
    errors = [error for error in result.hard_errors if "ONPAGE_META" in error]
    assert len(errors) == 2
    assert all("chưa đủ ý" in error for error in errors)
    assert not result.deterministic_passed


def test_content_edit_synchronizes_metadata_and_all_schema_artifacts(bundle):
    import json
    from fastapi.testclient import TestClient
    from src.api.server import create_app
    from src.utils.exporters import read_json_artifact

    runtime, brief, _, _, _ = bundle
    payload_path = runtime.article_dir(brief.slug) / "final_payload.json"
    payload = read_json_artifact(FinalArticlePayload, payload_path)
    payload.schema_bundle.json_ld_schemas = [
        {"@type": "Article", "headline": "old", "description": "old"},
        {"@type": "HowTo", "name": "old", "description": "old"},
        {"@type": "Product", "name": "product name", "description": "old"},
        {"@type": "Service", "name": "service name", "description": "old"},
    ]
    write_json_artifact(payload, payload_path)
    container = build_container(settings=runtime.settings)
    try:
        job = container.orchestrator.store.create_job(project_id=runtime.project.id,
            source_type="ROADMAP_NEW", node_id=brief.node_id, target_url=brief.target_url, slug=brief.slug)
        for state in (S.BRIEFING, S.BRIEF_READY, S.DRAFTING, S.QA_CHECKING, S.AWAITING_APPROVAL):
            job = container.orchestrator.store.transition_status(job.job_id, state)
        title = "Khám tổng quát: chuẩn bị gì trước khi khám?"
        description = "Hướng dẫn chuẩn bị và các câu hỏi cần trao đổi với cơ sở khám."
        with TestClient(create_app(container=container)) as client:
            response = client.put(f"/api/approvals/{job.job_id}/content",
                                    json={"seo_title": title, "meta_description": description})
        assert response.status_code == 200, response.text
        saved = read_json_artifact(FinalArticlePayload, payload_path)
        assert saved.schema_bundle.metadata.seo_title == title
        assert saved.schema_bundle.metadata.meta_description == description
        schemas = saved.schema_bundle.json_ld_schemas
        assert schemas[0]["headline"] == title
        assert schemas[1]["name"] == title
        assert schemas[2]["name"] == "product name"
        assert schemas[3]["name"] == "service name"
        assert all(schema["description"] == description for schema in schemas)
        assert json.loads((payload_path.parent / "05_schema.jsonld").read_text(encoding="utf-8")) == schemas
    finally:
        container.close()


def test_retry_resumes_saved_qa_without_rewriting_or_spending_revision(bundle, monkeypatch):
    from fastapi.testclient import TestClient
    from src.api.server import create_app
    runtime, brief, _, provider, _ = bundle
    container = build_container(settings=runtime.settings)
    try:
        store = container.orchestrator.store
        job = store.create_job(project_id=runtime.project.id, source_type="ROADMAP_NEW",
            node_id=brief.node_id, target_url=brief.target_url, slug=brief.slug)
        for st in (S.BRIEFING, S.BRIEF_READY, S.DRAFTING, S.QA_CHECKING, S.FAILED_NEEDS_HUMAN):
            job = store.transition_status(job.job_id, st)
        submitted = []
        monkeypatch.setattr(container.task_runner, "submit", lambda *args: submitted.append(args))
        with TestClient(create_app(container=container)) as client:
            response = client.post(f"/api/jobs/{job.job_id}/retry")
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "QA_CHECKING"
        assert response.json()["revision_count"] == 0
        assert len(submitted) == 1
        assert not provider.calls
    finally:
        container.close()


def test_default_article_jobs_defer_images(bundle, monkeypatch):
    runtime, brief, _, _, _ = bundle
    store = OrchestratorStore(db=runtime.project_service.db, project_service=runtime.project_service)
    orch = SEOOrchestrator(settings=runtime.settings, db=runtime.project_service.db,
        project_service=runtime.project_service, ai_router=runtime.ai_router,
        connector_factory=runtime.connector_factory, store=store)
    job = store.create_job(project_id=runtime.project.id, source_type="ROADMAP_NEW",
        node_id=brief.node_id, target_url=brief.target_url, slug=brief.slug)
    for st in (S.BRIEFING, S.BRIEF_READY):
        job = store.transition_status(job.job_id, st)
    modes = []
    def content(**kwargs):
        modes.append(kwargs["image_mode"])
        return SimpleNamespace(article_dir=runtime.article_dir(brief.slug), job_id="test",
                               pre_qa_report=SimpleNamespace(placeholder_count=0))
    monkeypatch.setattr("src.core.orchestrator.run_content_pipeline", content)
    monkeypatch.setattr(orch, "_run_qa_for_job", lambda *args, **kwargs: QACheckResult(
        job_id=job.job_id, project_id=runtime.project.id, project_slug=runtime.project.slug,
        slug=brief.slug, deterministic_passed=True, verdict="PASS", overall_score=90,
        release_readiness="PUBLISH_READY", pass_scope="PUBLISH_READY"))
    monkeypatch.setattr(orch, "_get_notify_connector", lambda *args: SimpleNamespace(send_alert=lambda **kw: None, send_approval_request=lambda *args, **kw: None))
    result, _ = orch.process_job(job.job_id)
    assert result.status == S.AWAITING_APPROVAL
    assert modes == ["placeholder"]
