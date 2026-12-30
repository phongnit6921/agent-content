"""Regression tests for site URL structure inference & NEW article URL generation."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from src.clients.factory import ConnectorFactory
from src.core.config import Settings
from src.core.database import DatabaseManager
from src.core.project_service import ProjectService
from src.models.inventory import InventoryArtifact, InventoryURL
from src.models.keywords import KeywordGroup, KeywordGroupsArtifact
from src.models.monitoring import ActionTicket, ActionTicketsArtifact
from src.models.project import ProjectCreate
from src.models.topical_map import TopicalCluster, TopicalMapDraft
from src.stages.stage5_merge_cannibalization import run_stage5_merge_cannibalization
from src.stages.stage7_content_brief import _build_nodes_from_action_tickets
from src.stages.strategy_common import (
    ARTIFACT_INVENTORY,
    ARTIFACT_KEYWORD_GROUPS,
    ARTIFACT_TOPICAL_MAP_DRAFT,
    StrategyRuntime,
)
from src.utils.exporters import write_json_artifact
from src.utils.url_structure import infer_site_url_structure


def _live_url(url: str) -> InventoryURL:
    return InventoryURL(
        url=url,
        slug=url.rstrip("/").split("/")[-1] or "home",
        title="Live page",
        h1="Live page",
        http_status=200,
        initial_http_status=200,
        health_status="LIVE",
        in_sitemap=True,
    )


def _make_runtime(tmp_path: Path, *, domain: str = "https://tomec.vn", ai_router: Any = None) -> StrategyRuntime:
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    settings = Settings(repo_root=tmp_path)
    db = DatabaseManager(settings.database_path)
    db.init_db()
    ps = ProjectService(db=db, settings=settings)
    proj = ps.create_project(
        ProjectCreate(
            name="URL Structure Test",
            slug="url-struct-test",
            domain=domain,
            language="vi",
            country_code="VN",
            location_code=2704,
        )
    )
    factory = ConnectorFactory(settings, project_service=ps)
    return StrategyRuntime(
        settings=settings,
        project=proj,
        project_service=ps,
        ai_router=ai_router or MagicMock(),
        connector_factory=factory,
    )


def test_flat_site_with_tiny_category_hub_never_invents_blog_or_dich_vu() -> None:
    """Matches tomec.vn: ~250 flat root URLs + 2 /tin-tuc/ hub pages -> all NEW URLs must be flat."""
    inv_urls = [_live_url("https://tomec.vn/")]
    inv_urls += [_live_url(f"https://tomec.vn/bai-viet-y-khoa-{i}/") for i in range(50)]
    inv_urls += [
        _live_url("https://tomec.vn/tin-tuc/kien-thuc-y-khoa/"),
        _live_url("https://tomec.vn/tin-tuc/cam-nang-suc-khoe/"),
    ]

    struct = infer_site_url_structure("https://tomec.vn", inv_urls)
    assert struct.trailing_slash is True
    assert struct.prefix_for_page_type("BLOG_GUIDE") == ""
    assert struct.prefix_for_page_type("SERVICE_PRODUCT_PAGE") == ""
    assert struct.prefix_for_page_type("CATEGORY_PAGE") == ""
    assert struct.prefix_for_page_type("COMPARISON") == ""

    assert (
        struct.build_url("chi phí khám sức khỏe doanh nghiệp", page_type="BLOG_GUIDE")
        == "https://tomec.vn/chi-phi-kham-suc-khoe-doanh-nghiep/"
    )
    assert (
        struct.build_url("gói khám sức khỏe doanh nghiệp thông tư 32", page_type="SERVICE_PRODUCT_PAGE")
        == "https://tomec.vn/goi-kham-suc-khoe-doanh-nghiep-thong-tu-32/"
    )
    assert (
        struct.build_url("công nghệ", page_type="CATEGORY_PAGE")
        == "https://tomec.vn/cong-nghe/"
    )


def test_hybrid_site_flat_blog_with_real_dich_vu_directory() -> None:
    """Site with flat blog posts + genuine /dich-vu/ section uses flat for blog and /dich-vu for services."""
    inv_urls = [_live_url(f"https://clinic.vn/bai-viet-{i}/") for i in range(40)]
    inv_urls += [_live_url(f"https://clinic.vn/dich-vu/goi-kham-{i}/") for i in range(6)]

    struct = infer_site_url_structure("https://clinic.vn", inv_urls)
    assert struct.prefix_for_page_type("BLOG_GUIDE") == ""
    assert struct.prefix_for_page_type("SERVICE_PRODUCT_PAGE") == "/dich-vu"
    assert struct.prefix_for_page_type("CATEGORY_PAGE") == ""
    assert (
        struct.build_url("khám sức khỏe là gì", page_type="BLOG_GUIDE")
        == "https://clinic.vn/kham-suc-khoe-la-gi/"
    )
    assert (
        struct.build_url("nội soi dạ dày", page_type="SERVICE_PRODUCT_PAGE")
        == "https://clinic.vn/dich-vu/noi-soi-da-day/"
    )


def test_prefixed_site_uses_actual_confirmed_prefixes() -> None:
    """Site using /tin-tuc/ for editorial, /san-pham/ for products, /danh-muc/ for categories."""
    inv_urls = [_live_url(f"https://shop.vn/tin-tuc/bai-{i}/") for i in range(25)]
    inv_urls += [_live_url(f"https://shop.vn/san-pham/xe-{i}/") for i in range(12)]
    inv_urls += [_live_url(f"https://shop.vn/danh-muc/dong-xe-{i}/") for i in range(4)]
    inv_urls += [_live_url("https://shop.vn/lien-he/"), _live_url("https://shop.vn/gioi-thieu/")]

    struct = infer_site_url_structure("https://shop.vn", inv_urls)
    assert struct.prefix_for_page_type("BLOG_GUIDE") == "/tin-tuc"
    assert struct.prefix_for_page_type("SERVICE_PRODUCT_PAGE") == "/san-pham"
    assert struct.prefix_for_page_type("CATEGORY_PAGE") == "/danh-muc"
    assert (
        struct.build_url("đánh giá vespa sprint", page_type="BLOG_GUIDE")
        == "https://shop.vn/tin-tuc/danh-gia-vespa-sprint/"
    )
    assert (
        struct.build_url("vespa sprint s 150", page_type="SERVICE_PRODUCT_PAGE")
        == "https://shop.vn/san-pham/vespa-sprint-s-150/"
    )


def test_non_trailing_slash_site_and_empty_inventory_default_flat() -> None:
    no_slash_urls = [_live_url(f"https://modern.dev/post-{i}") for i in range(10)]
    struct = infer_site_url_structure("https://modern.dev", no_slash_urls)
    assert struct.trailing_slash is False
    assert (
        struct.build_url("huong dan seo", page_type="BLOG_GUIDE")
        == "https://modern.dev/huong-dan-seo"
    )

    empty_struct = infer_site_url_structure("https://brandnew.vn", [])
    assert empty_struct.prefix_for_page_type("BLOG_GUIDE") == ""
    assert empty_struct.prefix_for_page_type("SERVICE_PRODUCT_PAGE") == ""
    assert (
        empty_struct.build_url("gioi thieu dich vu", page_type="SERVICE_PRODUCT_PAGE")
        == "https://brandnew.vn/gioi-thieu-dich-vu/"
    )


def test_explicit_source_context_url_prefixes_override_detection() -> None:
    inv_urls = [_live_url(f"https://site.vn/post-{i}/") for i in range(20)]
    struct = infer_site_url_structure(
        "https://site.vn",
        inv_urls,
        explicit_prefixes={"BLOG_GUIDE": "/kien-thuc/", "SERVICE_PRODUCT_PAGE": ""},
    )
    assert struct.prefix_for_page_type("BLOG_GUIDE") == "/kien-thuc"
    assert struct.prefix_for_page_type("SERVICE_PRODUCT_PAGE") == ""


def test_stage5_new_nodes_and_zero_volume_subtopics_follow_flat_inventory(tmp_path: Path) -> None:
    """End-to-end Stage 5: NEW keyword groups & zero-volume subtopics never get fake /blog/ or /dich-vu/."""
    fake_ai = MagicMock()

    # Orthogonal vectors between groups/subtopics and inventory so everything becomes NEW
    def _fake_embed(texts: list[str], **kw: Any) -> list[list[float]]:
        vecs: list[list[float]] = []
        for idx, txt in enumerate(texts):
            if "bai-viet-hien-co" in txt or "Existing Live Page" in txt:
                vecs.append([0.0, 1.0, 0.0])
            elif "zero volume" in txt.lower() or "quy chuẩn" in txt.lower():
                vecs.append([0.0, 0.0, 1.0])
            else:
                vecs.append([1.0, 0.0, 0.0])
        return vecs

    fake_ai.embed_texts.side_effect = _fake_embed
    runtime = _make_runtime(tmp_path, domain="https://tomec.vn", ai_router=fake_ai)

    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        central_entity="TOMEC",
        central_search_intent="Khám sức khỏe",
        clusters=[
            TopicalCluster(
                cluster_id="cluster_ksk",
                cluster_name="Khám sức khỏe doanh nghiệp",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Khám sức khỏe doanh nghiệp",
                seed_keywords=["khám sức khỏe doanh nghiệp"],
                planned_subtopics=["quy chuẩn thông tư 25 zero volume"],
            )
        ],
    )
    write_json_artifact(draft, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT))

    groups = KeywordGroupsArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        groups=[
            KeywordGroup(
                group_id="grp_001",
                main_keyword="chi phí khám sức khỏe doanh nghiệp",
                secondary_keywords=[],
                search_intent="COMMERCIAL",
                page_type="BLOG_GUIDE",
                total_search_volume=300,
            ),
            KeywordGroup(
                group_id="grp_002",
                main_keyword="gói khám sức khỏe doanh nghiệp thông tư 32",
                secondary_keywords=[],
                search_intent="COMMERCIAL",
                page_type="SERVICE_PRODUCT_PAGE",
                total_search_volume=500,
            ),
            KeywordGroup(
                group_id="grp_003",
                main_keyword="công nghệ",
                secondary_keywords=[],
                search_intent="NAVIGATIONAL",
                page_type="CATEGORY_PAGE",
                total_search_volume=100,
            ),
        ],
    )
    write_json_artifact(groups, runtime.artifact_path(ARTIFACT_KEYWORD_GROUPS))

    inventory = InventoryArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        urls=[
            InventoryURL(
                url=f"https://tomec.vn/bai-viet-hien-co-{i}/",
                slug=f"bai-viet-hien-co-{i}",
                title=f"Existing Live Page {i}",
                h1=f"Existing Live Page {i}",
                http_status=200,
                initial_http_status=200,
                health_status="LIVE",
                in_sitemap=True,
            )
            for i in range(15)
        ],
    )
    write_json_artifact(inventory, runtime.artifact_path(ARTIFACT_INVENTORY))

    merged = run_stage5_merge_cannibalization(runtime)
    by_kw = {n.main_keyword: n for n in merged.nodes}

    assert by_kw["chi phí khám sức khỏe doanh nghiệp"].action_tag == "NEW"
    assert (
        by_kw["chi phí khám sức khỏe doanh nghiệp"].target_url
        == "https://tomec.vn/chi-phi-kham-suc-khoe-doanh-nghiep/"
    )
    assert (
        by_kw["gói khám sức khỏe doanh nghiệp thông tư 32"].target_url
        == "https://tomec.vn/goi-kham-suc-khoe-doanh-nghiep-thong-tu-32/"
    )
    assert by_kw["công nghệ"].target_url == "https://tomec.vn/cong-nghe/"
    assert (
        by_kw["quy chuẩn thông tư 25 zero volume"].target_url
        == "https://tomec.vn/quy-chuan-thong-tu-25-zero-volume/"
    )

    for node in merged.nodes:
        assert "/blog/" not in node.target_url
        assert "/dich-vu/" not in node.target_url
        assert "/danh-muc/" not in node.target_url


def test_stage7_new_competitor_gap_ticket_uses_inferred_url_structure() -> None:
    tickets = ActionTicketsArtifact(
        project_id="proj-1",
        project_slug="tomec",
        domain="https://tomec.vn",
        created_date="2026-12-20",
        tickets=[
            ActionTicket(
                ticket_id="tkt_gap_01",
                created_date="2026-12-20",
                priority="P1_HIGH",
                url="https://competitor.vn/tam-soat-dot-quy-som/",
                reason="Competitor gap",
                suggested_action="NEW_COMPETITOR_GAP",
                supporting_metrics={"inferred_topic": "tầm soát đột quỵ sớm"},
            )
        ],
    )
    flat_struct = infer_site_url_structure(
        "https://tomec.vn", [_live_url(f"https://tomec.vn/post-{i}/") for i in range(10)]
    )
    nodes, _ = _build_nodes_from_action_tickets(
        tickets,
        expected_project_id="proj-1",
        base_domain="https://tomec.vn",
        url_structure=flat_struct,
    )
    assert len(nodes) == 1
    assert nodes[0].target_url == "https://tomec.vn/tam-soat-dot-quy-som/"
