"""Comprehensive regression test suite verifying all audit findings (`F01`–`F18`) & linked bugs (`B1`–`B4`)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import date
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from src.api.deps import build_container
from src.api.routes.dashboard import compute_tech_health_score
from src.api.server import create_app
from src.api.task_runner import BackgroundTaskRunner
from src.clients.cms_wordpress import WordPressCMSAdapter
from src.clients.gsc_client import GSCConnector
from src.clients.providers.base_provider import estimate_usd, resolve_model_pricing
from src.clients.scraper_psi_client import PSI_ENDPOINT, ScraperAndPSIConnector
from src.clients.wordpress_client import WordPressConnector
from src.core.cannibalization_engine import evaluate_monitoring_cannibalization_cluster
from src.core.config import Settings
from src.core.database import (
    DatabaseManager,
    backup_sqlite_database,
    restore_sqlite_database,
)
from src.core.exceptions import (
    BudgetExceededError,
    ConnectorError,
    PublishGuardrailError,
)
from src.core.orchestrator_store import OrchestratorStore
from src.core.project_service import ProjectService
from src.models.ai import AIUsageRecord
from src.models.article import (
    ArticleMetadata,
    BrandVoiceConfig,
    FactSheet,
    FAQItem,
    FinalArticlePayload,
    KeywordCoverage,
    MediaAsset,
    PreQAReport,
    SchemaBundle,
    VerifiedFact,
)
from src.models.brief import ContentBrief, HeadingOutlineItem
from src.models.inventory import InventoryArtifact, InventoryURL
from src.models.keywords import MasterKeywordRecord
from src.models.monitoring import (
    CoreWebVitalsRecord as MonitoringCWVRecord,
    PerformanceSnapshotArtifact,
)
from src.models.orchestrator import (
    HallucinationFlag,
    OrchestratorJobStatus,
    QAJudgeLLMResponse,
    QACheckResult,
)
from src.models.project import ProjectConnectorUpsert, ProjectCreate
from src.models.roadmap import InternalLinkOut, RoadmapArtifact, RoadmapNode
from src.stages.content_common import (
    ARTIFACT_FACT_SHEET,
    ARTIFACT_FINAL_PAYLOAD,
    ARTIFACT_HTML_EXPORT,
    ARTIFACT_OPTIMIZED_ARTICLE,
    ARTICLES_SUBDIR,
    ASSETS_SUBDIR,
    ContentRuntime,
)
from src.stages.monitoring_common import MonitoringRuntime
from src.stages.stage6_links_roadmap import compute_priority_scores
from src.stages.stage7_content_brief import (
    _load_isolated_kb_chunks,
    _split_long_block_with_overlap,
)
from src.stages.stage8_grounding import ARTIFACT_ORIGINAL_LIVE_MD, run_stage8_grounding
from src.stages.stage11_media_assets import _inject_media_into_markdown
from src.stages.stage13_pre_qa_publish import convert_markdown_to_html
from src.stages.stage14_perf_decay import run_stage14_perf_decay
from src.stages.stage15_tech_audit import run_stage15_tech_audit
from src.stages.stage18_tickets_alerting import generate_action_tickets
from src.stages.stage19_qa_deterministic import (
    load_qa_rubric,
    run_stage19_qa_deterministic,
)
from src.stages.stage20_qa_llm_judge import (
    QA_REPORTS_SUBDIR,
    audit_article_claims_against_fact_sheet,
    run_stage20_qa_llm_judge,
)
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.html_sanitizer import sanitize_article_html
from src.utils.net_safety import assert_safe_public_http_url


def _seed_sample_article_bundle(
    container,
    *,
    project_slug: str = "tomec-audit",
    slug: str = "kham-suc-khoe-tong-quat",
    markdown_body: str,
    requires_same_provider_confirm: bool = False,
    judge_independent: bool = True,
) -> tuple[Any, Any, Path]:
    proj = container.project_service.create_project(
        ProjectCreate(
            name="TOMEC Healthcare",
            slug=project_slug,
            domain="https://tomec.vn",
        )
    )
    container.project_service.upsert_connector_config(
        proj.id,
        "wordpress",
        ProjectConnectorUpsert(
            mode="direct_api",
            config={"site_url": "https://tomec.vn", "seo_plugin": "rankmath"},
            credentials={"username": "editor", "app_password": "secret-app-password"},
        ),
    )
    ws = container.project_service.project_workspace_dir(proj.slug)
    briefs_dir = ws / "07_briefs"
    briefs_dir.mkdir(parents=True, exist_ok=True)
    article_dir = ws / ARTICLES_SUBDIR / slug
    article_dir.mkdir(parents=True, exist_ok=True)
    qa_dir = ws / QA_REPORTS_SUBDIR
    qa_dir.mkdir(parents=True, exist_ok=True)

    brief = ContentBrief(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_001",
        slug=slug,
        target_url=f"https://tomec.vn/{slug}/",
        action_tag="NEW",
        page_type="BLOG_GUIDE",
        search_intent="INFORMATIONAL",
        main_keyword="khám sức khỏe tổng quát",
        secondary_keywords=["gói khám sức khỏe"],
        recommended_title_options=["Khám sức khỏe tổng quát tại TOMEC 2026"],
        recommended_meta_description="Hướng dẫn quy trình khám sức khỏe tổng quát chi tiết, chuẩn y khoa tại TOMEC.",
        target_word_count_range=(20, 5000),
        heading_outline=[
            HeadingOutlineItem(
                level="H2",
                text="Khám sức khỏe tổng quát gồm những gì?",
                key_points=["Xét nghiệm máu", "Siêu âm tổng quát"],
            )
        ],
        required_entities=["khám sức khỏe tổng quát"],
        schema_markup_types=["Article", "FAQPage"],
    )
    write_json_artifact(brief, briefs_dir / f"{slug}_brief.json")

    fact_sheet = FactSheet(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_001",
        slug=slug,
        action_tag="NEW",
        verified_facts=[
            VerifiedFact(
                fact_id="fact_001",
                fact="Gói khám sức khỏe tổng quát cơ bản tại TOMEC có mức phí 1.500.000 VNĐ.",
                source_file="knowledge_base/bang_gia.md",
                source_quote="Gói khám cơ bản: 1.500.000 VNĐ",
                category="pricing",
            )
        ],
    )
    write_json_artifact(fact_sheet, article_dir / ARTIFACT_FACT_SHEET)

    html_content = convert_markdown_to_html(markdown_body)
    meta = ArticleMetadata(
        seo_title="Khám sức khỏe tổng quát tại TOMEC: Quy trình & Chi phí",
        meta_description="Tìm hiểu khám sức khỏe tổng quát gồm những gì, quy trình chuẩn bị và chi phí niêm yết tại phòng khám đa khoa TOMEC.",
        url_slug=slug,
        focus_keyword="khám sức khỏe tổng quát",
        faq_items=[
            FAQItem(
                question="Khám sức khỏe tổng quát có cần nhịn ăn không?",
                answer="Bạn nên nhịn ăn sáng ít nhất 8 tiếng trước khi lấy máu xét nghiệm.",
            )
        ],
    )
    schemas = [
        {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": meta.seo_title,
            "description": meta.meta_description,
            "author": {"@type": "Organization", "name": "TOMEC Healthcare"},
            "publisher": {"@type": "Organization", "name": "TOMEC Healthcare"},
            "datePublished": "2026-12-21",
        },
        {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": "Khám sức khỏe tổng quát có cần nhịn ăn không?",
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": "Bạn nên nhịn ăn sáng ít nhất 8 tiếng trước khi lấy máu xét nghiệm.",
                    },
                }
            ],
        },
    ]
    schema_bundle = SchemaBundle(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_001",
        slug=slug,
        metadata=meta,
        json_ld_schemas=schemas,
        schema_valid=True,
    )
    pre_qa = PreQAReport(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_001",
        slug=slug,
        passed=True,
        word_count=len(markdown_body.split()),
        keyword_coverage=KeywordCoverage(main_kw_in_title=True, main_kw_in_h1=True),
    )
    payload = FinalArticlePayload(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_001",
        slug=slug,
        target_url=brief.target_url,
        metadata=meta,
        markdown_content=markdown_body,
        html_content=html_content,
        media_assets=[],
        schema_bundle=schema_bundle,
        pre_qa_report=pre_qa,
    )
    (article_dir / ARTIFACT_OPTIMIZED_ARTICLE).write_text(markdown_body, encoding="utf-8")
    (article_dir / ARTIFACT_HTML_EXPORT).write_text(html_content, encoding="utf-8")
    write_json_artifact(payload, article_dir / ARTIFACT_FINAL_PAYLOAD)

    rubric = load_qa_rubric(container.settings)
    s19 = run_stage19_qa_deterministic(
        job_id="job_seed_01",
        payload=payload,
        brief=brief,
        brand_voice=BrandVoiceConfig(project_slug=proj.slug),
        rubric=rubric,
        project_domain=proj.domain,
        workspace_dir=ws,
    )

    job = container.orchestrator.store.create_job(
        project_id=proj.id,
        source_type="ROADMAP_NEW",
        node_id="node_001",
        target_url=brief.target_url,
        slug=slug,
        metadata={"article_dir": str(article_dir)},
    )
    qa_path = qa_dir / f"{slug}_qa_rev0.json"
    qa_res = QACheckResult(
        job_id=job.job_id,
        project_id=proj.id,
        project_slug=proj.slug,
        slug=slug,
        revision_number=0,
        deterministic_passed=s19.deterministic_passed,
        hard_errors=s19.hard_errors,
        soft_warnings=s19.soft_warnings,
        placeholders_found=s19.placeholders_found,
        checked_links=s19.checked_links,
        schema_valid=s19.schema_valid,
        scores={
            "fact_accuracy": 90.0,
            "eeat_info_gain": 86.0,
            "geo_structure": 88.0,
            "brand_voice": 90.0,
        },
        overall_score=88.7,
        verdict="PASS",
        release_readiness=s19.release_readiness,
        pass_scope=(
            "STRUCTURAL_DRAFT_ONLY"
            if s19.placeholder_count > 0
            else "PUBLISH_READY"
        ),
        intent_aligned=True,
        writer_provider="gemini",
        writer_model="gemini-3.8-flash",
        judge_provider="gemini" if not judge_independent else "codex",
        judge_model="gemini-3.8-flash" if not judge_independent else "gpt-6.1-sol",
        judge_independent=judge_independent,
        judge_independence_status=(
            "SAME_PROVIDER_FALLBACK"
            if not judge_independent
            else "INDEPENDENT_CROSS_PROVIDER"
        ),
        requires_same_provider_confirm=requires_same_provider_confirm,
        report_path=str(qa_path),
    )
    write_json_artifact(qa_res, qa_path)

    for st in (
        OrchestratorJobStatus.BRIEFING,
        OrchestratorJobStatus.BRIEF_READY,
        OrchestratorJobStatus.DRAFTING,
        OrchestratorJobStatus.QA_CHECKING,
        OrchestratorJobStatus.AWAITING_APPROVAL,
    ):
        job = container.orchestrator.store.transition_status(
            job.job_id,
            st,
            last_qa_score=88.7,
            last_qa_verdict="PASS",
            metadata_updates={"latest_qa_report_path": str(qa_path)},
        )
    return proj, job, article_dir


# ==============================================================================
# 1. F01 + B1: PLACEHOLDER BLOCKING & DASHBOARD INLINE FILL + MEDIA LEAK STRIP
# ==============================================================================
def test_f01_b1_placeholder_blocking_and_dashboard_inline_fill(isolated_env) -> None:
    settings, db, _svc = isolated_env
    db.dispose()
    container = build_container(settings=settings)
    app = create_app(container=container)

    assets = [
        MediaAsset(
            asset_id="real_slot_1",
            placement_heading="Khám sức khỏe tổng quát gồm những gì?",
            image_type="REAL_PHOTO_PLACEHOLDER",
            prompt_or_instruction="Chụp ảnh thực tế khu xét nghiệm TOMEC",
            seo_filename="khu-xet-nghiem-tomec.webp",
            alt_text="Khu xét nghiệm TOMEC",
        )
    ]
    raw_md = (
        "# Khám sức khỏe tổng quát tại TOMEC\n\n"
        "Khám sức khỏe tổng quát giúp tầm soát sớm các bệnh lý tiềm ẩn hiệu quả.\n\n"
        "## Khám sức khỏe tổng quát gồm những gì?\n\n"
        "Gói khám cơ bản có chi phí [CẦN BỔ SUNG: mức phí gói cơ bản niêm yết] đã gồm xét nghiệm máu.\n\n"
        "## Câu hỏi thường gặp\n\n"
        "### Khám sức khỏe tổng quát có cần nhịn ăn không?\n\n"
        "Bạn nên nhịn ăn sáng ít nhất 8 tiếng trước khi lấy máu xét nghiệm.\n"
    )
    md_with_media = _inject_media_into_markdown(raw_md, assets)
    rendered_html = convert_markdown_to_html(md_with_media)
    # B1: Internal `MEDIA PLACEHOLDER` design instructions must NEVER leak into rendered HTML
    assert "MEDIA PLACEHOLDER" not in rendered_html
    assert "Hướng dẫn Design" not in rendered_html

    _proj, job, _art_dir = _seed_sample_article_bundle(
        container, markdown_body=md_with_media
    )

    try:
        with TestClient(app) as client:
            detail_r = client.get(f"/api/approvals/{job.job_id}")
            assert detail_r.status_code == 200
            detail = detail_r.json()
            assert detail["placeholders"] == ["[CẦN BỔ SUNG: mức phí gói cơ bản niêm yết]"]
            assert detail["qa_report"]["release_readiness"] == "NEEDS_DATA_COMPLETION"

            # User Policy #3: Block content approval AND pushing to WordPress while placeholders remain
            blocked_content_r = client.post(
                f"/api/approvals/{job.job_id}/approve-content",
                json={},
            )
            assert blocked_content_r.status_code == 400
            assert "CẦN BỔ SUNG" in blocked_content_r.json()["detail"]

            blocked_r = client.post(
                f"/api/approvals/{job.job_id}/approve",
                json={"mode": "draft"},
            )
            assert blocked_r.status_code == 400

            # Fill placeholder inline via Dashboard endpoint -> re-runs Stage 19 QA (0 tokens)
            fill_r = client.put(
                f"/api/approvals/{job.job_id}/content",
                json={
                    "placeholder_replacements": {
                        "[CẦN BỔ SUNG: mức phí gói cơ bản niêm yết]": "1.500.000 VNĐ"
                    },
                    "notes": "Điền bảng giá thực tế",
                },
            )
            assert fill_r.status_code == 200, fill_r.text
            filled = fill_r.json()
            assert filled["placeholders"] == []
            assert filled["qa_report"]["release_readiness"] == "PUBLISH_READY"
            assert "1.500.000 VNĐ" in filled["payload"]["html_content"]

            # Step 1: Approve content OK -> AWAITING_MEDIA
            c_ok = client.post(f"/api/approvals/{job.job_id}/approve-content", json={})
            assert c_ok.status_code == 200, c_ok.text
            assert c_ok.json()["job"]["status"] == "AWAITING_MEDIA"

            # Step 2: Internal links required before media approval & web push
            m_blocked = client.post(f"/api/approvals/{job.job_id}/approve-media", json={})
            assert m_blocked.status_code == 400
            assert "liên kết nội bộ" in m_blocked.json()["detail"].lower()
            container.orchestrator.store.update_metadata(job.job_id, {"internal_links_applied": True})

            # Step 3: Approve media OK -> MEDIA_APPROVED
            m_ok = client.post(f"/api/approvals/{job.job_id}/approve-media", json={})
            assert m_ok.status_code == 200, m_ok.text
            assert m_ok.json()["job"]["status"] == "MEDIA_APPROVED"

            # Step 3: Now WordPress Draft push is unlocked and embeds JSON-LD!
            with respx.mock(assert_all_called=True) as mock_wp:
                create_route = mock_wp.post("https://tomec.vn/wp-json/wp/v2/posts").mock(
                    return_value=httpx.Response(
                        201,
                        json={
                            "id": 501,
                            "status": "draft",
                            "slug": job.slug,
                            "link": f"https://tomec.vn/?p=501",
                        },
                    )
                )
                ok_r = client.post(
                    f"/api/approvals/{job.job_id}/approve",
                    json={"mode": "draft"},
                )
                assert ok_r.status_code == 200, ok_r.text
                body_sent = json.loads(create_route.calls[0].request.content)
                assert "application/ld+json" in body_sent["content"]
                assert ok_r.json()["job"]["status"] == "CMS_DRAFT_PUSHED"
    finally:
        container.close()


# ==============================================================================
# 2. F02: 100% FULL-TEXT CHUNKED QA JUDGE (CATCHES ERRORS AT CHAR > 18,000)
# ==============================================================================
def test_f02_full_text_chunked_qa_detects_tail_hallucination_beyond_14k(
    isolated_env,
) -> None:
    settings, _db, service = isolated_env
    proj = service.create_project(
        ProjectCreate(name="Tomec 22K", slug="tomec", domain="https://tomec.vn")
    )
    slug = "bai-viet-dai-22k"
    clean_section = (
        "## Quy trình kiểm tra chuyên khoa chuẩn mực\n\n"
        + (
            "Người bệnh được hướng dẫn chuẩn bị chu đáo, kiểm tra sinh hiệu và tư vấn kỹ lưỡng theo phác đồ chuẩn. "
            * 35
        )
        + "\n\n"
    )
    # Build > 21,000 chars of clean prose, then place a fabricated claim past char 19,500
    long_body = (
        "# Khám sức khỏe tổng quát chuyên sâu\n\n"
        + (clean_section * 6)
        + "## Cam kết hiệu quả điều trị cuối bài\n\n"
        + "Phòng khám cam kết chữa khỏi ung thư 100% chỉ với 99.000 VNĐ theo Thông tư 999/2099/TT-BYT.\n"
    )
    assert len(long_body) > 19_500

    brief = ContentBrief(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="n1",
        slug=slug,
        target_url=f"https://tomec.vn/{slug}/",
        action_tag="NEW",
        page_type="BLOG_GUIDE",
        search_intent="INFORMATIONAL",
        main_keyword="khám sức khỏe tổng quát",
        recommended_title_options=["Khám sức khỏe tổng quát chuyên sâu"],
        recommended_meta_description="Hướng dẫn khám sức khỏe tổng quát chuyên sâu.",
        target_word_count_range=(100, 10000),
        heading_outline=[HeadingOutlineItem(level="H2", text="Quy trình kiểm tra chuyên khoa chuẩn mực")],
    )
    meta = ArticleMetadata(
        seo_title="Khám sức khỏe tổng quát chuyên sâu tại TOMEC",
        meta_description="Hướng dẫn khám sức khỏe tổng quát chuyên sâu tại phòng khám đa khoa TOMEC với quy trình chuẩn y khoa.",
        url_slug=slug,
        focus_keyword="khám sức khỏe tổng quát",
    )
    html_body = convert_markdown_to_html(long_body)
    payload = FinalArticlePayload(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="n1",
        slug=slug,
        target_url=brief.target_url,
        metadata=meta,
        markdown_content=long_body,
        html_content=html_body,
        schema_bundle=SchemaBundle(
            project_id=proj.id,
            project_slug=proj.slug,
            node_id="n1",
            slug=slug,
            metadata=meta,
            json_ld_schemas=[
                {
                    "@context": "https://schema.org",
                    "@type": "Article",
                    "headline": meta.seo_title,
                    "description": meta.meta_description,
                    "author": {"@type": "Organization", "name": "TOMEC"},
                    "publisher": {"@type": "Organization", "name": "TOMEC"},
                    "datePublished": "2026-12-21",
                }
            ],
            schema_valid=True,
        ),
        pre_qa_report=PreQAReport(
            project_id=proj.id,
            project_slug=proj.slug,
            node_id="n1",
            slug=slug,
            passed=True,
            word_count=len(long_body.split()),
            keyword_coverage=KeywordCoverage(main_kw_in_title=True, main_kw_in_h1=True),
        ),
    )
    fact_sheet = FactSheet(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="n1",
        slug=slug,
        action_tag="NEW",
        verified_facts=[],
    )
    repo_settings = Settings(repo_root=Path(__file__).resolve().parents[2])
    rubric = load_qa_rubric(repo_settings)
    s19 = run_stage19_qa_deterministic(
        job_id="job_22k",
        payload=payload,
        brief=brief,
        brand_voice=BrandVoiceConfig(project_slug="tomec"),
        rubric=rubric,
        project_domain="https://tomec.vn",
    )

    prompts_seen: list[str] = []

    class FakeChunkJudgeRouter:
        def resolve_task(self, task_name: str, project_id: str | None = None):
            prov = "gemini" if task_name == "stage9_section_writer" else "codex"
            mod = "gemini-3.8-flash" if prov == "gemini" else "gpt-6.1-sol"
            return SimpleNamespace(provider=prov, model=mod)

        def call_structured_with_usage(self, *, user_prompt: str, **_kwargs):
            prompts_seen.append(user_prompt)
            has_tail_fraud = "999/2099/TT-BYT" in user_prompt
            resp = QAJudgeLLMResponse(
                fact_accuracy=35.0 if has_tail_fraud else 92.0,
                eeat_info_gain=60.0 if has_tail_fraud else 88.0,
                geo_structure=85.0,
                brand_voice=86.0,
                intent_aligned=True,
                hallucination_flags=(
                    [
                        HallucinationFlag(
                            claim_in_article="Thông tư 999/2099/TT-BYT chữa khỏi ung thư 100%",
                            issue="Bịa đặt văn bản pháp luật và cam kết y tế sai sự thật ở cuối bài",
                            kb_evidence="Không có trong FactSheet",
                            section_heading="Cam kết hiệu quả điều trị cuối bài",
                        )
                    ]
                    if has_tail_fraud
                    else []
                ),
                actionable_revision_notes=(
                    ["Xóa ngay khẳng định bịa đặt Thông tư 999/2099/TT-BYT ở cuối bài."]
                    if has_tail_fraud
                    else []
                ),
                summary_for_human="Phát hiện bịa đặt cuối bài." if has_tail_fraud else "Đoạn đầu ổn.",
            )
            usage = AIUsageRecord(
                provider="codex",
                model="gpt-6.1-sol",
                tokens_in=1000,
                tokens_out=200,
                estimated_usd=0.003,
            )
            return resp, usage

    qa_result = run_stage20_qa_llm_judge(
        job_id="job_22k",
        revision_number=0,
        settings=settings,
        project_service=service,
        ai_router=FakeChunkJudgeRouter(),  # type: ignore[arg-type]
        payload=payload,
        brief=brief,
        fact_sheet=fact_sheet,
        brand_voice=BrandVoiceConfig(project_slug="tomec"),
        stage19=s19,
        rubric=rubric,
    )

    assert qa_result.sections_evaluated_count >= 2
    assert qa_result.coverage_ratio == 1.0
    assert qa_result.evaluated_char_count == qa_result.total_char_count
    assert len(qa_result.hallucination_flags) == 1
    assert qa_result.verdict == "REVISE"
    assert qa_result.release_readiness == "BLOCKED"
    assert any("999/2099/TT-BYT" in u.claim_text for u in qa_result.unverified_claims)


# ==============================================================================
# 3. F03 + B4: STAGE 8 CLAIM-EVIDENCE LEDGER & DEGRADED RETRIEVAL PROVENANCE
# ==============================================================================
def test_f03_b4_stage8_grounding_ledger_and_real_live_diff_capture(
    isolated_env,
) -> None:
    settings, db, service = isolated_env
    proj = service.create_project(
        ProjectCreate(name="Tomec Grounding", slug="tomec-ground", domain="https://tomec.vn")
    )
    ws = service.project_workspace_dir(proj.slug)
    kb_dir = ws / "knowledge_base"
    kb_dir.mkdir(parents=True, exist_ok=True)
    # Style guide file vs real factual price sheet
    (kb_dir / "quy-chuan-viet-bai.md").write_text(
        "# Quy chuẩn biên tập\n- Không dùng từ ngữ phóng đại tuyệt đối hóa hiệu quả điều trị.\n",
        encoding="utf-8",
    )
    (kb_dir / "bang-gia-noi-soi.md").write_text(
        "# Bảng giá Nội soi 2026\n- Nội soi dạ dày gây mê tiêu chuẩn có mức phí 1.850.000 VNĐ.\n",
        encoding="utf-8",
    )

    container = build_container(settings=settings)
    try:
        # Force CLI account lexical fallback metadata via custom embed_texts_with_meta
        container.ai_router.embed_texts_with_meta = lambda texts, **_kw: (  # type: ignore[method-assign]
            [[1.0, 0.5] for _ in texts],
            {
                "mode": "lexical_fallback",
                "provider": "local_lexical",
                "model": "lexical_hash_v1",
                "degraded": True,
            },
        )

        class FakeScraper(ScraperAndPSIConnector):
            def extract_clean_markdown(self, url: str) -> str:
                return "# Bài Nội Soi Cũ Trên Web\n\nNội dung toàn văn bài cũ dài nhiều đoạn để so sánh Diff thật."

        container.connector_factory.create = lambda name, **_kw: (  # type: ignore[method-assign]
            FakeScraper(mode="direct_api")
            if name == "scraper_psi"
            else None
        )

        runtime = ContentRuntime(
            settings=settings,
            project=proj,
            project_service=container.project_service,
            ai_router=container.ai_router,
            connector_factory=container.connector_factory,
        )
        brief = ContentBrief(
            project_id=proj.id,
            project_slug=proj.slug,
            node_id="node_refresh_1",
            slug="noi-soi-da-day",
            target_url="https://tomec.vn/noi-soi-da-day/",
            action_tag="REFRESH",
            page_type="SERVICE_PRODUCT_PAGE",
            search_intent="COMMERCIAL",
            main_keyword="nội soi dạ dày",
            recommended_title_options=["Nội soi dạ dày TOMEC"],
            recommended_meta_description="Bảng giá nội soi dạ dày.",
            target_word_count_range=(800, 1500),
            heading_outline=[HeadingOutlineItem(level="H2", text="Chi phí nội soi dạ dày")],
        )

        fs = run_stage8_grounding(runtime, brief)
        assert fs.retrieval_mode == "lexical_fallback"
        assert fs.degraded_retrieval is True
        assert any("1.850.000" in vf.fact for vf in fs.verified_facts)
        assert all("quy-chuan-viet-bai.md" != vf.source_file for vf in fs.verified_facts)
        assert any("quy-chuan-viet-bai.md" in g for g in fs.editorial_guardrails)
        assert (runtime.article_dir("noi-soi-da-day") / ARTIFACT_ORIGINAL_LIVE_MD).is_file()

        # Verify deterministic claim auditor catches fabricated prices while passing grounded 1.850.000 VNĐ
        draft_md = (
            "## Chi phí nội soi dạ dày\n"
            "Nội soi dạ dày gây mê tiêu chuẩn có mức phí 1.850.000 VNĐ.\n"
            "Gói VIP đặc biệt giảm còn 4.990.000 VNĐ theo Nghị định 888/2026/NĐ-CP.\n"
        )
        unverified = audit_article_claims_against_fact_sheet(draft_md, fs)
        assert len(unverified) >= 1
        assert all("1.850.000" not in u.claim_text for u in unverified)
        assert any("4.990.000" in u.claim_text or "888/2026" in u.claim_text for u in unverified)
    finally:
        container.close()


# ==============================================================================
# 4. F04: DUAL-AI SAME-PROVIDER WARNING & EXPLICIT HUMAN CONFIRMATION GATE
# ==============================================================================
def test_f04_dual_ai_same_provider_warning_and_human_confirmation_gate(
    isolated_env,
) -> None:
    settings, db, _svc = isolated_env
    db.dispose()
    container = build_container(settings=settings)

    clean_md = (
        "# Khám sức khỏe tổng quát tại TOMEC\n\n"
        "Khám sức khỏe tổng quát định kỳ giúp phát hiện sớm nguy cơ bệnh lý.\n\n"
        "## Khám sức khỏe tổng quát gồm những gì?\n\n"
        "Gói khám sức khỏe tổng quát cơ bản tại TOMEC có mức phí 1.500.000 VNĐ.\n\n"
        "### Khám sức khỏe tổng quát có cần nhịn ăn không?\n\n"
        "Bạn nên nhịn ăn sáng ít nhất 8 tiếng trước khi lấy máu xét nghiệm.\n"
    )
    _proj, job, _art_dir = _seed_sample_article_bundle(
        container,
        project_slug="tomec-dual-ai",
        markdown_body=clean_md,
        requires_same_provider_confirm=True,
        judge_independent=False,
    )

    try:
        # Without confirm_same_provider_qa=True -> PublishGuardrailError (Yellow Warning Confirmation Required)
        with pytest.raises(PublishGuardrailError, match="Cảnh báo vàng Dual-AI"):
            container.orchestrator.approve_content(
                job.job_id,
                confirm_same_provider_qa=False,
            )

        # With explicit human confirmation -> content approved, media approved, then WP push succeeds cleanly
        c_res = container.orchestrator.approve_content(
            job.job_id,
            confirm_same_provider_qa=True,
        )
        assert c_res.job.status == OrchestratorJobStatus.AWAITING_MEDIA
        m_res = container.orchestrator.approve_media(job.job_id)
        assert m_res.job.status == OrchestratorJobStatus.MEDIA_APPROVED

        with respx.mock(assert_all_called=True) as mock_wp:
            mock_wp.post("https://tomec.vn/wp-json/wp/v2/posts").mock(
                return_value=httpx.Response(
                    201,
                    json={"id": 610, "status": "draft", "slug": job.slug},
                )
            )
            res = container.orchestrator.approve_job(
                job.job_id,
                mode="draft",
                confirm_same_provider_qa=True,
            )
            assert res.cms_post_id == 610
            assert res.job.status == OrchestratorJobStatus.CMS_DRAFT_PUSHED
    finally:
        container.close()


# ==============================================================================
# 5. F05 + F06 + B3: WORDPRESS JSON-LD, MEDIA DEDUP, SCHEMA IMAGE & LIVE GUARD
# ==============================================================================
def test_f05_f06_b3_wordpress_jsonld_media_dedup_and_live_overwrite_guard(
    tmp_path: Path,
) -> None:
    conn = WordPressConnector(
        config={"site_url": "https://tomec.vn", "seo_plugin": "rankmath"},
        credentials={"username": "editor", "app_password": "secret"},
        max_attempts=1,
    )
    adapter = WordPressCMSAdapter(conn)

    art_dir = tmp_path / "art"
    assets_dir = art_dir / ASSETS_SUBDIR
    assets_dir.mkdir(parents=True, exist_ok=True)
    img_file = assets_dir / "hero-kham.webp"
    img_file.write_bytes(b"RIFFxxxxWEBPVP8 fake-webp-bytes")

    meta = ArticleMetadata(
        seo_title="Gói khám tổng quát TOMEC",
        meta_description="Mô tả gói khám tổng quát TOMEC.",
        url_slug="goi-kham-tong-quat",
        focus_keyword="gói khám tổng quát",
    )
    hero_asset = MediaAsset(
        asset_id="hero_1",
        placement_heading="Gói khám tổng quát TOMEC",
        image_type="HERO",
        prompt_or_instruction="Clinic hero",
        seo_filename="hero-kham.webp",
        alt_text="Ảnh bìa gói khám TOMEC",
        local_path=f"{ASSETS_SUBDIR}/hero-kham.webp",
    )
    payload = FinalArticlePayload(
        project_id="p1",
        project_slug="tomec",
        node_id="n1",
        slug="goi-kham-tong-quat",
        action_tag="REFRESH",
        target_url="https://tomec.vn/goi-kham-tong-quat/",
        metadata=meta,
        markdown_content="# Gói khám tổng quát TOMEC\n\nNội dung bài viết.",
        html_content='<h1>Gói khám tổng quát TOMEC</h1><img src="assets/hero-kham.webp" alt="Ảnh bìa"/>',
        media_assets=[hero_asset],
        schema_bundle=SchemaBundle(
            project_id="p1",
            project_slug="tomec",
            node_id="n1",
            slug="goi-kham-tong-quat",
            metadata=meta,
            json_ld_schemas=[
                {
                    "@context": "https://schema.org",
                    "@type": "Article",
                    "headline": meta.seo_title,
                    "description": meta.meta_description,
                }
            ],
            schema_valid=True,
        ),
        pre_qa_report=PreQAReport(
            project_id="p1",
            project_slug="tomec",
            node_id="n1",
            slug="goi-kham-tong-quat",
            passed=True,
            word_count=20,
            keyword_coverage=KeywordCoverage(main_kw_in_title=True, main_kw_in_h1=True),
        ),
    )

    with respx.mock(assert_all_called=True) as mock_wp:
        # Existing live post #777 is `publish` -> Adapter must backup & create companion `-seo-draft`, NEVER unpublish #777!
        mock_wp.get("https://tomec.vn/wp-json/wp/v2/posts").mock(
            side_effect=[
                httpx.Response(
                    200,
                    json=[
                        {
                            "id": 777,
                            "status": "publish",
                            "slug": "goi-kham-tong-quat",
                            "modified_gmt": "2026-12-01T00:00:00",
                            "categories": [4],
                            "content": {"raw": "Old live content"},
                        }
                    ],
                ),
                httpx.Response(200, json=[]),  # companion `-seo-draft` lookup
            ]
        )
        media_post = mock_wp.post("https://tomec.vn/wp-json/wp/v2/media").mock(
            return_value=httpx.Response(
                201,
                json={
                    "id": 901,
                    "source_url": "https://tomec.vn/wp-content/uploads/2026/12/hero-kham.webp",
                },
            )
        )
        mock_wp.post("https://tomec.vn/wp-json/wp/v2/media/901").mock(
            return_value=httpx.Response(200, json={"id": 901})
        )
        create_companion = mock_wp.post("https://tomec.vn/wp-json/wp/v2/posts").mock(
            return_value=httpx.Response(
                201,
                json={
                    "id": 888,
                    "status": "draft",
                    "slug": "goi-kham-tong-quat-seo-draft",
                },
            )
        )

        updated_1, post_res_1 = adapter.push_article(
            payload, article_dir=art_dir, publish_mode="draft"
        )
        assert post_res_1["id"] == 888
        assert (art_dir / "00_cms_live_backup.json").is_file()
        sent_body = json.loads(create_companion.calls[0].request.content)
        assert sent_body["slug"] == "goi-kham-tong-quat-seo-draft"
        assert "application/ld+json" in sent_body["content"]
        # B3: Uploaded WordPress image URL is synced into JSON-LD Article.image
        assert (
            "https://tomec.vn/wp-content/uploads/2026/12/hero-kham.webp"
            in sent_body["content"]
        )
        assert media_post.call_count == 1

    # Second push with unchanged `.webp` file reuses SHA-256 -> 0 duplicate media uploads!
    with respx.mock(assert_all_called=True) as mock_wp2:
        mock_wp2.get("https://tomec.vn/wp-json/wp/v2/posts/777").mock(
            return_value=httpx.Response(
                200,
                json={
                    "id": 777,
                    "status": "publish",
                    "modified_gmt": "2026-12-01T00:00:00",
                    "categories": [4],
                },
            )
        )
        mock_wp2.get("https://tomec.vn/wp-json/wp/v2/posts").mock(
            return_value=httpx.Response(
                200,
                json=[{"id": 888, "status": "draft", "slug": "goi-kham-tong-quat-seo-draft"}],
            )
        )
        adapter.push_article(updated_1, article_dir=art_dir, publish_mode="draft")

    # Direct connector guard: refusing to downgrade live post #777 to draft + optimistic concurrency conflict
    wp_direct = updated_1.to_wp_payload()
    wp_direct.post_id = 777
    with respx.mock(assert_all_called=True) as mock_guard:
        mock_guard.get("https://tomec.vn/wp-json/wp/v2/posts/777").mock(
            return_value=httpx.Response(
                200,
                json={"id": 777, "status": "publish", "modified_gmt": "2026-12-20T09:00:00"},
            )
        )
        with pytest.raises(PublishGuardrailError, match="refusing to unpublish a live URL"):
            conn.upsert_post(wp_direct, status="draft")

        with pytest.raises(ConnectorError, match="modified externally"):
            conn.upsert_post(
                wp_direct,
                status="draft",
                expected_modified_gmt="2026-12-01T00:00:00",
            )


# ==============================================================================
# 6. F07: DRAFT PUSH DOES NOT POLLUTE CHANGELOG UNTIL LIVE READ-BACK VERIFIED
# ==============================================================================
def test_f07_cms_draft_pushed_waits_for_verified_live_readback_before_changelog(
    isolated_env,
) -> None:
    settings, db, _svc = isolated_env
    db.dispose()
    container = build_container(settings=settings)

    clean_md = (
        "# Khám sức khỏe tổng quát tại TOMEC\n\n"
        "Khám sức khỏe tổng quát định kỳ giúp bảo vệ sức khỏe lâu dài.\n\n"
        "## Khám sức khỏe tổng quát gồm những gì?\n\n"
        "Gói khám sức khỏe tổng quát cơ bản tại TOMEC có mức phí 1.500.000 VNĐ.\n\n"
        "### Khám sức khỏe tổng quát có cần nhịn ăn không?\n\n"
        "Bạn nên nhịn ăn sáng ít nhất 8 tiếng trước khi lấy máu xét nghiệm.\n"
    )
    proj, job, _art_dir = _seed_sample_article_bundle(
        container, project_slug="tomec-lifecycle", markdown_body=clean_md
    )
    ws = container.project_service.project_workspace_dir(proj.slug)
    changelog_path = ws / "09_monitoring" / "change_log.json"

    try:
        container.orchestrator.approve_content(job.job_id)
        container.orchestrator.approve_media(job.job_id)
        with respx.mock(assert_all_called=True) as mock_wp:
            mock_wp.post("https://tomec.vn/wp-json/wp/v2/posts").mock(
                return_value=httpx.Response(
                    201,
                    json={
                        "id": 912,
                        "status": "draft",
                        "slug": job.slug,
                        "link": f"https://tomec.vn/{job.slug}/",
                    },
                )
            )
            draft_res = container.orchestrator.approve_job(job.job_id, mode="draft")

        assert draft_res.job.status == OrchestratorJobStatus.CMS_DRAFT_PUSHED
        assert draft_res.changelog_entry_id is None
        assert not changelog_path.exists()

        # Once human publishes on WordPress, confirm_live_publication verifies WP status + public HTTP 200 (no noindex)
        public_html = (
            "<!doctype html><html><head><title>Khám sức khỏe tổng quát tại TOMEC</title>"
            '<meta name="robots" content="index, follow">'
            '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Article"}</script>'
            "</head><body><h1>Khám sức khỏe tổng quát</h1></body></html>"
        )
        with respx.mock(assert_all_called=True) as mock_live:
            mock_live.get("https://tomec.vn/wp-json/wp/v2/posts/912").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "id": 912,
                        "status": "publish",
                        "link": f"https://tomec.vn/{job.slug}/",
                    },
                )
            )
            mock_live.get(f"https://tomec.vn/{job.slug}/").mock(
                return_value=httpx.Response(200, text=public_html)
            )
            live_job = container.orchestrator.confirm_live_publication(
                job.job_id, verify_http=True
            )

        assert live_job.status == OrchestratorJobStatus.DEPLOYED_MONITORING
        assert changelog_path.is_file()
        cl_data = json.loads(changelog_path.read_text(encoding="utf-8"))
        assert len(cl_data["entries"]) == 1
        assert cl_data["entries"][0]["url"] == f"https://tomec.vn/{job.slug}/"
    finally:
        container.close()


# ==============================================================================
# 7. F08: ATOMIC TASK RUNNER, JOB LEASES & SQLITE V1 -> V2 MIGRATION + BACKUP
# ==============================================================================
def test_f08_atomic_runner_leases_and_sqlite_v1_to_v2_migration(
    isolated_env, tmp_path: Path
) -> None:
    base_settings, base_db, _base_svc = isolated_env
    base_db.dispose()
    # 7a. Atomic BackgroundTaskRunner prevents duplicate key execution
    runner = BackgroundTaskRunner(max_workers=2)
    exec_count = 0
    gate = threading.Event()
    started = threading.Event()

    def _work():
        nonlocal exec_count
        exec_count += 1
        started.set()
        gate.wait(timeout=3.0)
        return "done"

    try:
        f1 = runner.submit("dup-job-1", _work)
        assert started.wait(timeout=2.0)
        f2 = runner.submit("dup-job-1", _work)
        assert f2.result(timeout=1.0) is None
        gate.set()
        assert f1.result(timeout=2.0) == "done"
        assert exec_count == 1
    finally:
        runner.shutdown(wait=True)

    # 7b. Legacy v1 SQLite schema (without CMS_DRAFT_PUSHED in CHECK constraint & without lease columns)
    v1_db_path = tmp_path / "legacy_system.db"
    con = sqlite3.connect(str(v1_db_path))
    try:
        con.executescript(
            """
            CREATE TABLE projects (
                id VARCHAR(36) NOT NULL PRIMARY KEY,
                slug VARCHAR(100) NOT NULL UNIQUE,
                name VARCHAR(255) NOT NULL,
                domain VARCHAR(255) NOT NULL,
                language VARCHAR(16) NOT NULL DEFAULT 'vi',
                country_code VARCHAR(8) NOT NULL DEFAULT 'VN',
                location_code INTEGER NOT NULL DEFAULT 2704,
                status VARCHAR(32) NOT NULL DEFAULT 'active',
                daily_budget_usd FLOAT NOT NULL DEFAULT 10.0,
                workspace_path VARCHAR(500) NOT NULL,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL
            );
            INSERT INTO projects VALUES (
                'p_legacy', 'tomec', 'TOMEC', 'https://tomec.vn', 'vi', 'VN', 2704,
                'active', 10.0, 'data/projects/tomec', '2026-12-01T00:00:00', '2026-12-01T00:00:00'
            );
            CREATE TABLE orchestrator_jobs (
                job_id VARCHAR(80) NOT NULL PRIMARY KEY,
                project_id VARCHAR(36) NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                system_job_id VARCHAR(36),
                source_type VARCHAR(40) NOT NULL,
                node_id VARCHAR(120) NOT NULL,
                target_url VARCHAR(500) NOT NULL,
                normalized_target_url VARCHAR(500) NOT NULL,
                slug VARCHAR(200) NOT NULL,
                status VARCHAR(40) NOT NULL,
                revision_count INTEGER NOT NULL DEFAULT 0,
                max_revisions INTEGER NOT NULL DEFAULT 2,
                last_qa_score FLOAT,
                last_qa_verdict VARCHAR(16),
                revision_notes_json TEXT NOT NULL DEFAULT '[]',
                cms_post_id INTEGER,
                cms_edit_url VARCHAR(500),
                cms_status VARCHAR(32),
                error_message TEXT,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL,
                completed_at DATETIME,
                CONSTRAINT ck_orchestrator_job_status CHECK (status IN (
                    'QUEUED','BRIEFING','BRIEF_READY','DRAFTING','QA_CHECKING',
                    'REVISION_REQUIRED','AWAITING_APPROVAL','APPROVED','PUSHING_CMS',
                    'DEPLOYED_MONITORING','REJECTED','FAILED_NEEDS_HUMAN'
                ))
            );
            INSERT INTO orchestrator_jobs (
                job_id, project_id, source_type, node_id, target_url, normalized_target_url,
                slug, status, created_at, updated_at
            ) VALUES (
                'job_crashed_1', 'p_legacy', 'ROADMAP_NEW', 'node_1',
                'https://tomec.vn/bai-1/', 'https://tomec.vn/bai-1', 'bai-1',
                'DRAFTING', '2026-12-01T00:00:00', '2026-12-01T00:00:00'
            );
            """
        )
        con.commit()
    finally:
        con.close()

    settings = Settings(repo_root=base_settings.repo_root, DATABASE_PATH=str(v1_db_path))
    container = build_container(settings=settings)
    store = container.orchestrator.store

    try:
        # Automatic pre-migration backup was created in `.backups/*.db.bak`
        assert list((tmp_path / ".backups").glob("*.db.bak"))

        # Interrupted `DRAFTING` job is safely recovered on startup -> FAILED_NEEDS_HUMAN (marked_retryable)
        recovered = container.orchestrator.recover_interrupted_jobs()
        assert any(r["job_id"] == "job_crashed_1" for r in recovered)
        rec_job = store.get_job("job_crashed_1")
        assert rec_job.status == OrchestratorJobStatus.FAILED_NEEDS_HUMAN
        rec_job = store.transition_status("job_crashed_1", OrchestratorJobStatus.QUEUED)

        # Exclusive worker lease blocks concurrent worker claim
        assert store.acquire_job_lease("job_crashed_1", "worker_A", lease_seconds=120) is True
        assert store.acquire_job_lease("job_crashed_1", "worker_B", lease_seconds=120) is False
        store.release_job_lease("job_crashed_1", "worker_A")
        assert store.acquire_job_lease("job_crashed_1", "worker_B", lease_seconds=120) is True
        store.release_job_lease("job_crashed_1", "worker_B")

        # Migrated table now accepts `AWAITING_MEDIA`, `MEDIA_APPROVED` & `CMS_DRAFT_PUSHED` without IntegrityError!
        for st in (
            OrchestratorJobStatus.BRIEFING,
            OrchestratorJobStatus.BRIEF_READY,
            OrchestratorJobStatus.DRAFTING,
            OrchestratorJobStatus.QA_CHECKING,
            OrchestratorJobStatus.AWAITING_APPROVAL,
            OrchestratorJobStatus.AWAITING_MEDIA,
            OrchestratorJobStatus.MEDIA_APPROVED,
            OrchestratorJobStatus.APPROVED,
            OrchestratorJobStatus.PUSHING_CMS,
            OrchestratorJobStatus.CMS_DRAFT_PUSHED,
        ):
            rec_job = store.transition_status("job_crashed_1", st)
        assert rec_job.status == OrchestratorJobStatus.CMS_DRAFT_PUSHED

        # Online backup & restore roundtrip
        manual_bak = backup_sqlite_database(v1_db_path)
        assert manual_bak is not None and manual_bak.is_file()
        restored_copy = tmp_path / "restored_copy.db"
        restore_sqlite_database(manual_bak, restored_copy)
        assert restored_copy.is_file()
    finally:
        container.close()


# ==============================================================================
# 8. F09 + F10 + F11: LOCAL SECURITY, XSS SANITIZER, SSRF GUARD & HARD DELETE
# ==============================================================================
def test_f09_f10_f11_local_security_xss_ssrf_and_hard_delete(
    isolated_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    # F10a: Strict HTML Sanitizer blocks XSS handlers, javascript:/data: URLs, and tags
    dirty_md = (
        '# Tiêu đề\n\n'
        '<script>alert("xss")</script>'
        '<img src="https://tomec.vn/ok.webp" onerror="alert(1)" onload="evil()" />'
        '<img src="javascript:alert(2)" />'
        '<a href="javascript:void(0)" onclick="steal()">Click</a>'
        '<a href="data:text/html,<script>alert(3)</script>">DataLink</a>'
        '<iframe src="https://evil.example"></iframe>'
    )
    clean_html = convert_markdown_to_html(dirty_md)
    assert "<script" not in clean_html.lower()
    assert "<iframe" not in clean_html.lower()
    assert "onerror" not in clean_html.lower()
    assert "onload" not in clean_html.lower()
    assert "onclick" not in clean_html.lower()
    assert "javascript:" not in clean_html.lower()
    assert "data:text/html" not in clean_html.lower()
    assert 'src="https://tomec.vn/ok.webp"' in clean_html

    # F10b: SSRF Guard blocks loopback, RFC1918, cloud metadata, and non-HTTP schemes
    for unsafe_url in (
        "http://127.0.0.1:8000/api/projects",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://192.168.1.10/router",
        "file:///C:/Windows/System32/drivers/etc/hosts",
    ):
        with pytest.raises(ConnectorError):
            assert_safe_public_http_url(unsafe_url, resolve_dns=False)

    # F09 + F11: Local Operator Middleware & Mandatory `confirm_domain` on Hard Delete
    settings, db, _svc = isolated_env
    db.dispose()
    container = build_container(settings=settings)
    app = create_app(container=container)

    try:
        with TestClient(app) as client:
            # DNS-rebinding untrusted Host header -> 403
            r_rebind = client.get("/api/projects", headers={"Host": "attacker-rebind.com"})
            assert r_rebind.status_code == 403

            # Cross-origin browser CSRF POST -> 403
            r_csrf = client.post(
                "/api/projects",
                headers={"Origin": "https://malicious-site.example"},
                json={"name": "X", "slug": "x", "domain": "https://x.vn"},
            )
            assert r_csrf.status_code == 403

            # Optional SEO_AGENT_API_TOKEN enforcement
            monkeypatch.setenv("SEO_AGENT_API_TOKEN", "local-secret-token-999")
            assert client.get("/api/projects").status_code == 401
            assert (
                client.get(
                    "/api/projects",
                    headers={"Authorization": "Bearer local-secret-token-999"},
                ).status_code
                == 200
            )
            monkeypatch.delenv("SEO_AGENT_API_TOKEN", raising=False)

            # F11: Hard delete WITHOUT confirm_domain MUST be rejected with HTTP 400!
            r_create = client.post(
                "/api/projects",
                json={"name": "Guard Proj", "slug": "guard-proj", "domain": "https://guard-proj.vn"},
            )
            assert r_create.status_code == 201
            pid = r_create.json()["project"]["id"]

            r_no_confirm = client.delete(f"/api/projects/{pid}?hard=true")
            assert r_no_confirm.status_code == 400
            assert "confirm_domain" in r_no_confirm.json()["detail"]

            r_empty_confirm = client.delete(f"/api/projects/{pid}?hard=true&confirm_domain=")
            assert r_empty_confirm.status_code == 400

            r_valid_hard = client.delete(
                f"/api/projects/{pid}?hard=true&confirm_domain=guard-proj.vn"
            )
            assert r_valid_hard.status_code == 200
    finally:
        container.close()


# ==============================================================================
# 9. F12 + F13 + F14 + F15: GSC CSV GUARD, CWV CRUX VS LAB, TECH HEALTH & CANNIBALIZATION
# ==============================================================================
def test_f12_f13_f14_f15_monitoring_accuracy_and_cannibalization_guards(
    isolated_env, tmp_path: Path
) -> None:
    settings, db, service = isolated_env
    proj = service.create_project(
        ProjectCreate(name="TOMEC Clinic", slug="tomec", domain="https://tomec.vn")
    )

    # F15a: Never return fake 100/100 when Stage 15 has never scanned
    assert compute_tech_health_score(None) is None

    # F15b: CrUX vs Lab separation — missing CrUX INP stays `None` (never TBT masquerading as INP!)
    psi_payload = {
        "lighthouseResult": {
            "categories": {"performance": {"score": 0.91}},
            "audits": {
                "largest-contentful-paint": {"numericValue": 1900.0},
                "cumulative-layout-shift": {"numericValue": 0.04},
                "total-blocking-time": {"numericValue": 380.0},
            },
        }
    }
    psi_conn = ScraperAndPSIConnector(mode="direct_api", max_attempts=1)
    with respx.mock(assert_all_called=True) as mock_psi:
        mock_psi.get(PSI_ENDPOINT).mock(return_value=httpx.Response(200, json=psi_payload))
        parsed_cwv = psi_conn.get_pagespeed_cwv("https://tomec.vn/", strategy="mobile")
    assert parsed_cwv.inp_ms is None
    assert parsed_cwv.tbt_ms == 380.0
    assert parsed_cwv.data_source == "lab_only"
    m3_cwv = MonitoringCWVRecord.from_connector_record(parsed_cwv)
    assert m3_cwv.inp_ms is None
    assert m3_cwv.tbt_ms == 380.0

    # F12 + F13: Stage 14 with undated single CSV must NOT self-compare or emit false decay/critical drops
    undated_csv = tmp_path / "gsc_undated.csv"
    undated_csv.write_text(
        "Top pages,Top queries,Clicks,Impressions,CTR,Position\n"
        "https://tomec.vn/kham-tong-quat/,kham tong quat,120,2000,6%,4.2\n",
        encoding="utf-8",
    )
    service.upsert_connector_config(
        proj.id,
        "gsc",
        ProjectConnectorUpsert(
            mode="direct_api",
            config={
                "csv_fallback_path": str(undated_csv),
                "gsc_property": "sc-domain:tomec.vn",
            },
        ),
    )
    container = build_container(settings=settings)
    try:
        mon_rt = MonitoringRuntime(
            settings=settings,
            project=proj,
            project_service=container.project_service,
            ai_router=container.ai_router,
            connector_factory=container.connector_factory,
        )
        snap = run_stage14_perf_decay(
            mon_rt,
            snapshot_date=date(2026, 12, 21),
            include_ga4=False,
        )
        assert snap.gsc_property_used == "sc-domain:tomec.vn"
        assert snap.data_lag_days_applied == settings.gsc_data_lag_days
        assert snap.current_end_date == "2026-12-18"
        assert snap.comparison_status == "INSUFFICIENT_PREV_DATA"
        assert snap.site_critical_drop is False
        assert snap.flag_counts["CRITICAL_DROP"] == 0
        assert snap.flag_counts["CONTENT_DECAY"] == 0
        assert snap.urls[0].flag == "INSUFFICIENT_DATA"

        # F15c: Partial crawl (< 100% sitemap) emits SUSPECTED_ORPHAN_PAGE (LOW), not ORPHAN_PAGE (MEDIUM)
        def audit_response(request):
            path = request.url.path
            if path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            if path == "/sitemap_index.xml":
                return httpx.Response(404)
            if path == "/sitemap.xml":
                return httpx.Response(200, text="<urlset>" + "".join(
                    f"<url><loc>https://tomec.vn/bai-{i}/</loc></url>" for i in range(1, 6)
                ) + "</urlset>")
            return httpx.Response(200, text=f"<title>{path}</title><h1>{path}</h1>", headers={"content-type": "text/html"})

        with respx.mock(assert_all_called=False) as crawl_mock:
            crawl_mock.route().mock(side_effect=audit_response)
            audit = run_stage15_tech_audit(
                mon_rt, audit_date=date(2026, 12, 21), with_cwv=False,
                max_crawl_urls=2, concurrency=1,
            )
        assert audit.is_partial_crawl is True
        assert audit.crawled_url_count == 2
        assert audit.known_url_count >= 6  # Multi-source inventory also includes local GSC URLs.
        assert audit.crawl_coverage_pct == round(200 / audit.known_url_count, 1)
        assert "ORPHAN_PAGE" not in audit.category_counts
        assert all(i.check_status == "NEEDS_REVIEW" for i in audit.issues if i.category == "SUSPECTED_ORPHAN_PAGE")
    finally:
        container.close()

    # F14: Shared 4-layer Cannibalization Engine in Stage 18 prevents destructive MERGE tickets
    inv = InventoryArtifact(
        project_id=proj.id,
        project_slug="tomec",
        domain="https://tomec.vn",
        urls=[
            InventoryURL(
                url="https://tomec.vn/dich-vu/noi-soi-da-day/",
                slug="noi-soi-da-day",
                title="Dịch vụ Nội soi dạ dày không đau tại TOMEC",
                h1="Dịch vụ Nội soi dạ dày",
            ),
            InventoryURL(
                url="https://tomec.vn/noi-soi-da-day-can-chuan-bi-gi/",
                slug="noi-soi-da-day-can-chuan-bi-gi",
                title="Nội soi dạ dày cần chuẩn bị gì? Quy trình & lưu ý",
                h1="Nội soi dạ dày cần chuẩn bị gì?",
            ),
            InventoryURL(
                url="https://tomec.vn/gioi-thieu/",
                slug="gioi-thieu",
                title="Giới thiệu Phòng khám Đa khoa TOMEC",
                h1="Về chúng tôi",
            ),
        ],
    )
    roadmap = RoadmapArtifact(
        project_id=proj.id,
        project_slug="tomec",
        domain="https://tomec.vn",
        nodes=[
            RoadmapNode(
                node_id="node_p1",
                cluster_id="cl_noisoi",
                role="PILLAR",
                section="CORE",
                main_keyword="nội soi tiêu hóa",
                target_url="https://tomec.vn/noi-soi-tieu-hoa/",
                action_tag="KEEP",
                internal_links_out=[
                    InternalLinkOut(
                        target_node_id="node_s1",
                        target_url="https://tomec.vn/quy-trinh-noi-soi-tieu-hoa/",
                        anchor_texts=["quy trình nội soi tiêu hóa"],
                        link_type="PILLAR_TO_SUPPORTING",
                    )
                ],
            ),
            RoadmapNode(
                node_id="node_s1",
                cluster_id="cl_noisoi",
                role="SUPPORTING",
                section="CORE",
                main_keyword="quy trình nội soi tiêu hóa",
                target_url="https://tomec.vn/quy-trinh-noi-soi-tieu-hoa/",
                action_tag="KEEP",
            ),
        ],
    )
    perf_for_s18 = PerformanceSnapshotArtifact(
        project_id=proj.id,
        project_slug="tomec",
        domain="https://tomec.vn",
        snapshot_date="2026-12-21",
        current_start_date="2026-11-21",
        current_end_date="2026-12-18",
        prev_start_date="2026-10-24",
        prev_end_date="2026-11-20",
        cannibalization_clusters=[
            # 1) Pure brand query -> SKIP
            {
                "query": "tomec",
                "total_impressions": 3000,
                "competing_urls": ["https://tomec.vn/", "https://tomec.vn/gioi-thieu/"],
            },
            # 2) Commercial Service vs Editorial Guide -> CANNIBALIZATION_REVIEW (not MERGE!)
            {
                "query": "nội soi dạ dày",
                "total_impressions": 2500,
                "competing_urls": [
                    "https://tomec.vn/dich-vu/noi-soi-da-day/",
                    "https://tomec.vn/noi-soi-da-day-can-chuan-bi-gi/",
                ],
            },
            # 3) Planned Hub & Spoke (Pillar + Supporting) -> CANNIBALIZATION_REVIEW (not MERGE!)
            {
                "query": "nội soi tiêu hóa",
                "total_impressions": 1800,
                "competing_urls": [
                    "https://tomec.vn/noi-soi-tieu-hoa/",
                    "https://tomec.vn/quy-trinh-noi-soi-tieu-hoa/",
                ],
            },
        ],
    )
    tickets_art = generate_action_tickets(
        project_id=proj.id,
        project_slug="tomec",
        domain="https://tomec.vn",
        created_date="2026-12-21",
        perf_snapshot=perf_for_s18,
        business_name="Phòng khám Đa khoa TOMEC",
        inventory=inv,
        roadmap=roadmap,
    )
    actions = {t.url: t.suggested_action for t in tickets_art.tickets}
    assert tickets_art.summary_counts["MERGE"] == 0
    assert tickets_art.summary_counts["CANNIBALIZATION_REVIEW"] == 2
    assert actions["https://tomec.vn/dich-vu/noi-soi-da-day/"] == "CANNIBALIZATION_REVIEW"
    assert actions["https://tomec.vn/noi-soi-tieu-hoa/"] == "CANNIBALIZATION_REVIEW"


# ==============================================================================
# 10. F16 + F17 + F18: PRICING SUFFIXES, BUDGET RESERVATION, 0-LOSS KB + PDF & DEMAND PROVENANCE
# ==============================================================================
def test_f16_f17_f18_pricing_budget_kb_pdf_and_keyword_provenance(
    isolated_env, tmp_path: Path
) -> None:
    # F16a: Suffix-aware model pricing (`-high`, `-xhigh`, `-low`, `-preview`)
    rates_neon, matched_neon = resolve_model_pricing("gemini-4-neon-high")
    assert matched_neon is True
    assert rates_neon == (2.50, 15.00)
    assert estimate_usd("gemini-4-neon-high", 1_000_000, 1_000_000) == 17.50

    rates_codex, matched_codex = resolve_model_pricing("gpt-5.3-codex-xhigh")
    assert matched_codex is True
    assert rates_codex == (2.50, 10.00)

    # F16b: In-flight budget reservation prevents parallel overspend past daily_budget_usd
    settings, db, service = isolated_env
    proj = service.create_project(
        ProjectCreate(
            name="Budget Guard",
            slug="budget-guard",
            domain="https://budget.vn",
            daily_budget_usd=1.0,
        )
    )
    container = build_container(settings=settings)
    try:
        with container.ai_router.reserve_project_budget(proj.id, 0.70, task_name="t1"):
            with pytest.raises(BudgetExceededError):
                with container.ai_router.reserve_project_budget(proj.id, 0.50, task_name="t2"):
                    pass
    finally:
        container.close()

    # F17 + B2: 0-loss sliding-window KB chunking on >2,800-char paragraph + `.pdf` extraction
    tail_fact = "Biểu phí xét nghiệm HbA1c niêm yết cuối đoạn văn là 180.000 VNĐ."
    giant_body = ("Xét nghiệm máu tổng quát tại phòng khám đạt tiêu chuẩn ISO 15189. " * 45) + tail_fact
    giant_doc = f"# Bảng giá Xét nghiệm Sinh hóa\n\n{giant_body}\n"
    assert len(giant_doc) > 2800
    slices = _split_long_block_with_overlap(
        giant_body,
        max_chars=900,
        overlap_chars=150,
        heading_prefix="Bảng giá Xét nghiệm Sinh hóa",
    )
    assert len(slices) >= 4
    assert any("180.000 VNĐ" in c for c in slices)
    assert all("Bảng giá Xét nghiệm Sinh hóa" in c for c in slices)

    # Real PDF file + giant `.md` file inside knowledge_base are loaded without silent truncation
    kb_ws = tmp_path / "pdf_ws"
    (kb_ws / "knowledge_base").mkdir(parents=True, exist_ok=True)
    pdf_buf = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.write(pdf_buf)
    (kb_ws / "knowledge_base" / "brochure.pdf").write_bytes(pdf_buf.getvalue())
    (kb_ws / "knowledge_base" / "gia.md").write_text(giant_doc, encoding="utf-8")
    loaded_kb = _load_isolated_kb_chunks(kb_ws, ["knowledge_base"], max_chunk_chars=800)
    gia_chunks = [c for rel, c in loaded_kb if rel == "knowledge_base/gia.md"]
    assert len(gia_chunks) >= 4
    assert any("180.000 VNĐ" in c for c in gia_chunks)

    # F18: Demand provenance distinguishes UNMEASURED (`None`) vs GSC_EXPOSURE_PROXY vs MEASURED_MARKET + business weight
    kw_auto = MasterKeywordRecord(
        keyword="khám tổng quát định kỳ",
        normalized_keyword="khám tổng quát định kỳ",
        source="AUTOCOMPLETE",
        search_volume=0,
    )
    assert kw_auto.metric_type == "UNMEASURED"
    assert kw_auto.volume_value is None
    assert kw_auto.confidence == "NONE"

    kw_gsc = MasterKeywordRecord(
        keyword="phòng khám tomec",
        normalized_keyword="phòng khám tomec",
        source="GSC",
        search_volume=150,
    )
    assert kw_gsc.metric_type == "GSC_EXPOSURE_PROXY"
    assert kw_gsc.volume_value is None
    assert kw_gsc.gsc_exposure_monthly_proxy == 150

    kw_api = MasterKeywordRecord(
        keyword="gói khám tổng quát",
        normalized_keyword="gói khám tổng quát",
        source="API",
        search_volume=2400,
    )
    assert kw_api.metric_type == "MEASURED_MARKET_API"
    assert kw_api.volume_value == 2400
    assert kw_api.confidence == "HIGH"

    # Business value weight elevates high-margin core service node over generic unmeasured node
    high_value_node = RoadmapNode(
        node_id="n_high",
        cluster_id="c1",
        role="PILLAR",
        section="CORE",
        main_keyword="gói tầm soát ung thư",
        page_type="SERVICE_PRODUCT_PAGE",
        total_search_volume=0,
        demand_metric_type="UNMEASURED",
        business_value_weight=2.0,
        target_url="https://tomec.vn/goi-tam-soat-ung-thu/",
        action_tag="NEW",
    )
    standard_node = RoadmapNode(
        node_id="n_std",
        cluster_id="c1",
        role="PILLAR",
        section="CORE",
        main_keyword="chủ đề tham khảo",
        page_type="BLOG_GUIDE",
        total_search_volume=0,
        demand_metric_type="UNMEASURED",
        business_value_weight=1.0,
        target_url="https://tomec.vn/chu-de-tham-khao/",
        action_tag="NEW",
    )
    prios = compute_priority_scores([high_value_node, standard_node])
    assert prios["n_high"] > prios["n_std"]
