"""Regression tests for Stage 1 HTTP status crawling, search-operator filtering, and Stage 5 live-URL enforcement."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from src.clients.dataforseo_client import DataForSEOConnector
from src.clients.factory import ConnectorFactory
from src.clients.gsc_client import GSCConnector
from src.clients.scraper_psi_client import ScraperAndPSIConnector
from src.core.config import Settings
from src.core.database import DatabaseManager
from src.core.project_service import ProjectService
from src.models.inventory import GSCQueryStat, InventoryArtifact, InventoryURL
from src.models.keywords import KeywordGroup, KeywordGroupsArtifact
from src.models.project import ProjectCreate
from src.models.topical_map import TopicalCluster, TopicalMapDraft
from src.stages.stage1_inventory import run_stage1_inventory
from src.stages.stage3_keyword_research import run_stage3_keyword_research
from src.stages.stage5_merge_cannibalization import run_stage5_merge_cannibalization
from src.stages.strategy_common import (
    ARTIFACT_INVENTORY,
    ARTIFACT_KEYWORD_GROUPS,
    ARTIFACT_TOPICAL_MAP_DRAFT,
    StrategyRuntime,
)
from src.utils.exporters import write_json_artifact
from src.utils.text_norm import is_search_operator_query


def _make_runtime(tmp_path: Path, ai_router: Any = None) -> StrategyRuntime:
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    settings = Settings(repo_root=tmp_path)
    db = DatabaseManager(settings.database_path)
    db.init_db()
    ps = ProjectService(db=db, settings=settings)
    proj = ps.create_project(
        ProjectCreate(
            name="Tomec URL Health",
            slug="tomec-health",
            domain="https://tomec.vn",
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


def test_is_search_operator_query() -> None:
    assert is_search_operator_query("site:tomec.vn") is True
    assert is_search_operator_query("inurl:tuyen-dung tomec") is True
    assert is_search_operator_query("intitle:nội soi") is True
    assert is_search_operator_query("https://tomec.vn/lien-he/") is True
    assert is_search_operator_query("nội soi tiêu hóa tomec") is False
    assert is_search_operator_query("khám sức khỏe tổng quát") is False


def test_stage1_checks_http_status_for_both_sitemap_and_gsc_only_urls(tmp_path: Path) -> None:
    runtime = _make_runtime(tmp_path)

    fake_scraper = MagicMock(spec=ScraperAndPSIConnector)
    fake_scraper.crawl_sitemap.return_value = [
        "https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/",
        "https://tomec.vn/trang-noindex/",
        "https://tomec.vn/trang-slash",  # harmless trailing-slash redirect to same page
    ]

    fetched_batches: list[list[str]] = []

    def _fake_fetch(urls: list[str], concurrency: int = 5) -> list[dict[str, Any]]:
        fetched_batches.append(list(urls))
        catalog: dict[str, dict[str, Any]] = {
            "https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/": {
                "url": "https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/",
                "status_code": 200,
                "initial_status_code": 200,
                "final_url": "https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/",
                "redirect_chain": [],
                "title": "Dịch vụ nội soi tiêu hóa TOMEC",
                "h1": ["Nội soi tiêu hóa không đau"],
                "meta_robots": "index, follow",
            },
            "https://tomec.vn/trang-noindex/": {
                "url": "https://tomec.vn/trang-noindex/",
                "status_code": 200,
                "initial_status_code": 200,
                "final_url": "https://tomec.vn/trang-noindex/",
                "redirect_chain": [],
                "title": "Trang nội bộ",
                "h1": ["Nội bộ"],
                "meta_robots": "noindex, nofollow",
            },
            "https://tomec.vn/trang-slash": {
                "url": "https://tomec.vn/trang-slash",
                "status_code": 200,
                "initial_status_code": 301,
                "final_url": "https://tomec.vn/trang-slash/",
                "redirect_chain": ["https://tomec.vn/trang-slash"],
                "title": "Trang slash",
                "h1": ["Trang slash"],
                "meta_robots": "index, follow",
            },
            "https://tomec.vn/lien-he/tuyen-dung-tomec/": {
                "url": "https://tomec.vn/lien-he/tuyen-dung-tomec/",
                "status_code": 404,
                "initial_status_code": 404,
                "final_url": "https://tomec.vn/lien-he/tuyen-dung-tomec/",
                "redirect_chain": [],
                "title": "Page not found - TOMEC",
                "h1": ["404"],
            },
            "https://tomec.vn/noi-soi-tieu-hoa/": {
                "url": "https://tomec.vn/noi-soi-tieu-hoa/",
                "status_code": 200,
                "initial_status_code": 301,
                "final_url": "https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/",
                "redirect_chain": ["https://tomec.vn/noi-soi-tieu-hoa/"],
                "title": "Dịch vụ nội soi tiêu hóa TOMEC",
                "h1": ["Nội soi tiêu hóa không đau"],
            },
        }
        return [catalog[u] for u in urls if u in catalog]

    fake_scraper.fetch_page_metadata.side_effect = _fake_fetch

    fake_gsc = MagicMock(spec=GSCConnector)
    fake_gsc.get_search_analytics.return_value = [
        {
            "keys": ["https://tomec.vn/lien-he/tuyen-dung-tomec/", "tomec tuyển dụng"],
            "clicks": 119,
            "impressions": 1372,
            "position": 2.47,
        },
        {
            "keys": ["https://tomec.vn/noi-soi-tieu-hoa/", "nội soi tiêu hóa"],
            "clicks": 7,
            "impressions": 5025,
            "position": 5.2,
        },
    ]

    runtime.connector_factory.create = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda name, **kw: fake_scraper if name == "scraper_psi" else fake_gsc
    )

    artifact = run_stage1_inventory(runtime)

    # Both sitemap URLs AND GSC-only URLs must have been HTTP-checked
    all_fetched = [u for batch in fetched_batches for u in batch]
    assert "https://tomec.vn/lien-he/tuyen-dung-tomec/" in all_fetched
    assert "https://tomec.vn/noi-soi-tieu-hoa/" in all_fetched

    by_url = {u.url: u for u in artifact.urls}
    assert by_url["https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/"].health_status == "LIVE"
    assert by_url["https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/"].is_indexable_live is True

    # Trailing-slash normalization to same page stays LIVE
    assert by_url["https://tomec.vn/trang-slash"].health_status == "LIVE"
    assert by_url["https://tomec.vn/trang-slash"].is_redirect is False
    assert by_url["https://tomec.vn/trang-slash"].is_indexable_live is True

    # 404 GSC-only URL is marked NOT_FOUND and loses fake "Page not found" title
    dead = by_url["https://tomec.vn/lien-he/tuyen-dung-tomec/"]
    assert dead.http_status == 404
    assert dead.health_status == "NOT_FOUND"
    assert dead.in_sitemap is False
    assert dead.title is None
    assert dead.h1 is None
    assert dead.is_indexable_live is False

    # Already-301'd GSC-only URL is marked REDIRECT and excluded from live URLs
    redir = by_url["https://tomec.vn/noi-soi-tieu-hoa/"]
    assert redir.initial_http_status == 301
    assert redir.http_status == 200
    assert redir.is_redirect is True
    assert redir.final_url == "https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/"
    assert redir.health_status == "REDIRECT"
    assert redir.is_indexable_live is False

    # Noindex page is marked NOINDEX and excluded
    noindex = by_url["https://tomec.vn/trang-noindex/"]
    assert noindex.health_status == "NOINDEX"
    assert noindex.is_indexable_live is False

    assert artifact.status_summary["LIVE"] == 2
    assert artifact.status_summary["NOT_FOUND"] == 1
    assert artifact.status_summary["REDIRECT"] == 1
    assert artifact.status_summary["NOINDEX"] == 1


def test_stage5_never_selects_404_or_301_urls_as_target_or_cannibal(tmp_path: Path) -> None:
    fake_ai = MagicMock()
    # Deterministic identical vectors so every URL in the live pool would match by cosine if not filtered
    fake_ai.embed_texts.side_effect = lambda texts, **kw: [[1.0, 0.0] for _ in texts]
    runtime = _make_runtime(tmp_path, ai_router=fake_ai)

    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        central_entity="Phòng khám TOMEC",
        central_search_intent="Khám chữa bệnh",
        clusters=[
            TopicalCluster(
                cluster_id="cluster_noi_soi",
                cluster_name="Nội soi tiêu hóa",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Nội soi tiêu hóa không đau",
                seed_keywords=["nội soi tiêu hóa"],
                planned_subtopics=[],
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
                main_keyword="nội soi tiêu hóa",
                secondary_keywords=["nội soi tiêu hóa không đau"],
                search_intent="COMMERCIAL",
                page_type="SERVICE_PRODUCT_PAGE",
                total_search_volume=1000,
            ),
            # Legacy search-operator group should be dropped by Stage 5
            KeywordGroup(
                group_id="grp_002",
                main_keyword="site:tomec.vn",
                secondary_keywords=[],
                search_intent="NAVIGATIONAL",
                page_type="BLOG_GUIDE",
                total_search_volume=128,
            ),
        ],
    )
    write_json_artifact(groups, runtime.artifact_path(ARTIFACT_KEYWORD_GROUPS))

    inventory = InventoryArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        urls=[
            # 404 URL with HUGE historical GSC clicks — MUST NEVER win or appear!
            InventoryURL(
                url="https://tomec.vn/lien-he/tuyen-dung-tomec/",
                slug="tuyen-dung-tomec",
                http_status=404,
                initial_http_status=404,
                health_status="NOT_FOUND",
                in_sitemap=False,
                gsc_clicks_12m=999,
                gsc_impressions_12m=10000,
                gsc_avg_position=1.2,
                top_gsc_queries=[
                    GSCQueryStat(query="nội soi tiêu hóa", clicks=999, impressions=10000, position=1.2)
                ],
            ),
            # Already 301-redirected URL — MUST NEVER appear as target OR cannibal!
            InventoryURL(
                url="https://tomec.vn/noi-soi-tieu-hoa/",
                slug="noi-soi-tieu-hoa",
                http_status=200,
                initial_http_status=301,
                final_url="https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/",
                is_redirect=True,
                health_status="REDIRECT",
                in_sitemap=False,
                gsc_clicks_12m=500,
                gsc_impressions_12m=5000,
                gsc_avg_position=2.0,
            ),
            # Legacy uncrawled URL (no http_status, no title/h1) — MUST be excluded!
            InventoryURL(
                url="https://tomec.vn/trang-cu-chua-crawl/",
                slug="trang-cu-chua-crawl",
                title=None,
                h1=None,
                gsc_clicks_12m=300,
                gsc_impressions_12m=3000,
            ),
            # Live 200 OK primary URL
            InventoryURL(
                url="https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/",
                slug="dich-vu-noi-soi-tieu-hoa-tomec",
                title="Dịch vụ nội soi tiêu hóa không đau TOMEC",
                h1="Nội soi tiêu hóa không đau",
                http_status=200,
                initial_http_status=200,
                health_status="LIVE",
                in_sitemap=True,
                gsc_clicks_12m=50,
                gsc_impressions_12m=800,
                gsc_avg_position=5.4,
            ),
            # Second live 200 OK competing SERVICE URL -> legitimate MERGE candidate
            InventoryURL(
                url="https://tomec.vn/dich-vu-noi-soi-tieu-hoa-khong-dau/",
                slug="dich-vu-noi-soi-tieu-hoa-khong-dau",
                title="Dịch vụ nội soi tiêu hóa không đau",
                h1="Dịch vụ nội soi tiêu hóa không đau",
                http_status=200,
                initial_http_status=200,
                health_status="LIVE",
                in_sitemap=True,
                gsc_clicks_12m=10,
                gsc_impressions_12m=200,
                gsc_avg_position=9.0,
            ),
        ],
    )
    write_json_artifact(inventory, runtime.artifact_path(ARTIFACT_INVENTORY))

    merged = run_stage5_merge_cannibalization(runtime, enable_llm_verifier=False)

    # site:tomec.vn must be dropped completely
    assert len(merged.nodes) == 1
    node = merged.nodes[0]
    assert node.main_keyword == "nội soi tiêu hóa"
    assert node.action_tag == "MERGE"
    assert node.target_url == "https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/"
    assert node.cannibal_urls == ["https://tomec.vn/dich-vu-noi-soi-tieu-hoa-khong-dau/"]
    assert len(node.cannibal_evidence) == 1
    assert node.cannibal_evidence[0].verdict == "MERGE_301"


def test_stage3_filters_search_operator_gsc_queries(tmp_path: Path) -> None:
    runtime = _make_runtime(tmp_path)
    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        central_entity="TOMEC",
        central_search_intent="Khám chữa bệnh",
        clusters=[
            TopicalCluster(
                cluster_id="c1",
                cluster_name="Nội soi",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Nội soi",
                seed_keywords=["nội soi dạ dày"],
                planned_subtopics=[],
            )
        ],
    )
    write_json_artifact(draft, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT))

    inv = InventoryArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        gsc_queries_summary=[
            GSCQueryStat(query="site:tomec.vn", clicks=20, impressions=1500, position=2.5),
            GSCQueryStat(query="inurl:tuyen-dung tomec", clicks=5, impressions=200, position=3.0),
            GSCQueryStat(query="nội soi dạ dày không đau", clicks=80, impressions=900, position=4.2),
        ],
    )
    write_json_artifact(inv, runtime.artifact_path(ARTIFACT_INVENTORY))

    fake_dfs = MagicMock(spec=DataForSEOConnector)
    fake_dfs.active_keyword_provider.return_value = "autocomplete"
    fake_dfs.get_autocomplete_ideas.return_value = []
    fake_dfs.config = {}
    runtime.connector_factory.create = MagicMock(return_value=fake_dfs)  # type: ignore[method-assign]

    artifact = run_stage3_keyword_research(runtime)
    kws = {k.normalized_keyword for k in artifact.keywords}
    assert "site:tomec.vn" not in kws
    assert "inurl:tuyen-dung tomec" not in kws
    assert "nội soi dạ dày không đau" in kws


def test_stage5_blocks_gsc_noise_brand_protected_and_hub_vs_spoke_merges(tmp_path: Path) -> None:
    """Verify Layers 0, 1, 2:
    - Stray GSC impressions (1-4 imp, low semantic match) like 'ge healthcare' NEVER trigger MERGE
    - Brand/Navigational queries ('tomec', 'tomec tuyển dụng') NEVER 301 protected pages
    - Hub SERVICE page vs Spoke BLOG guide ('nội soi tiêu hóa') NEVER triggers 301
    - True duplicate BLOG_GUIDE pair DOES trigger MERGE with CannibalEvidence
    """
    from src.utils.text_norm import build_lexical_vectors

    fake_ai = MagicMock()
    fake_ai.embed_texts.side_effect = lambda texts, **kw: build_lexical_vectors(texts, dim=128)
    runtime = _make_runtime(tmp_path, ai_router=fake_ai)

    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        central_entity="TOMEC",
        central_search_intent="Khám chữa bệnh",
        clusters=[
            TopicalCluster(
                cluster_id="cluster_core_01",
                cluster_name="Khám sức khỏe & Nội soi",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Nội soi tiêu hóa và khám sức khỏe doanh nghiệp",
                seed_keywords=["nội soi tiêu hóa", "khám sức khỏe định kỳ"],
                planned_subtopics=[],
            )
        ],
    )
    write_json_artifact(draft, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT))

    groups = KeywordGroupsArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        groups=[
            KeywordGroup(
                group_id="grp_ge",
                main_keyword="ge healthcare",
                secondary_keywords=[],
                search_intent="NAVIGATIONAL",
                page_type="SERVICE_PRODUCT_PAGE",
                total_search_volume=10,
            ),
            KeywordGroup(
                group_id="grp_brand",
                main_keyword="tomec tuyển dụng",
                secondary_keywords=[],
                search_intent="NAVIGATIONAL",
                page_type="SERVICE_PRODUCT_PAGE",
                total_search_volume=200,
            ),
            KeywordGroup(
                group_id="grp_noisoi",
                main_keyword="nội soi tiêu hóa",
                secondary_keywords=[],
                search_intent="COMMERCIAL",
                page_type="SERVICE_PRODUCT_PAGE",
                total_search_volume=1000,
            ),
            KeywordGroup(
                group_id="grp_dup",
                main_keyword="quy định khám sức khỏe định kỳ cho người lao động",
                secondary_keywords=[],
                search_intent="INFORMATIONAL",
                page_type="BLOG_GUIDE",
                total_search_volume=500,
            ),
        ],
    )
    write_json_artifact(groups, runtime.artifact_path(ARTIFACT_KEYWORD_GROUPS))

    inventory = InventoryArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        urls=[
            # Unrelated articles that got 1-2 stray GSC impressions for 'ge healthcare'
            InventoryURL(
                url="https://tomec.vn/lay-cao-rang-dinh-ky/",
                slug="lay-cao-rang-dinh-ky",
                title="Lấy cao răng định kỳ bảo vệ nướu",
                h1="Lấy cao răng định kỳ bảo vệ nướu",
                http_status=200,
                health_status="LIVE",
                top_gsc_queries=[
                    GSCQueryStat(query="ge healthcare", clicks=0, impressions=2, position=44.0)
                ],
            ),
            InventoryURL(
                url="https://tomec.vn/cach-ve-sinh-mat-an-toan/",
                slug="cach-ve-sinh-mat-an-toan",
                title="Cách vệ sinh mắt an toàn ngừa viêm nhiễm",
                h1="Cách vệ sinh mắt an toàn ngừa viêm nhiễm",
                http_status=200,
                health_status="LIVE",
                top_gsc_queries=[
                    GSCQueryStat(query="ge healthcare", clicks=0, impressions=1, position=79.5)
                ],
            ),
            # Protected pages showing up for 'tomec tuyển dụng'
            InventoryURL(
                url="https://tomec.vn/",
                slug="home",
                title="TOMEC - Hệ thống y khoa công nghệ cao",
                h1="TOMEC - Hệ thống y khoa công nghệ cao",
                http_status=200,
                health_status="LIVE",
                gsc_clicks_12m=500,
                top_gsc_queries=[
                    GSCQueryStat(query="tomec tuyển dụng", clicks=23, impressions=1018, position=6.0)
                ],
            ),
            InventoryURL(
                url="https://tomec.vn/gioi-thieu/",
                slug="gioi-thieu",
                title="Giới thiệu TOMEC",
                h1="Giới thiệu hệ thống y khoa TOMEC",
                http_status=200,
                health_status="LIVE",
                top_gsc_queries=[
                    GSCQueryStat(query="tomec tuyển dụng", clicks=0, impressions=131, position=8.3)
                ],
            ),
            InventoryURL(
                url="https://tomec.vn/chinh-sach-bao-mat/",
                slug="chinh-sach-bao-mat",
                title="Chính sách bảo mật TOMEC",
                h1="Chính sách bảo mật thông tin khách hàng",
                http_status=200,
                health_status="LIVE",
                top_gsc_queries=[
                    GSCQueryStat(query="tomec tuyển dụng", clicks=0, impressions=54, position=17.8)
                ],
            ),
            # Hub vs Spoke vs Protected Specialty for 'nội soi tiêu hóa'
            InventoryURL(
                url="https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/",
                slug="dich-vu-noi-soi-tieu-hoa-tomec",
                title="Dịch vụ nội soi tiêu hóa TOMEC",
                h1="Dịch vụ nội soi tiêu hóa",
                http_status=200,
                health_status="LIVE",
                gsc_clicks_12m=40,
                top_gsc_queries=[
                    GSCQueryStat(query="nội soi tiêu hóa", clicks=5, impressions=120, position=8.2)
                ],
            ),
            InventoryURL(
                url="https://tomec.vn/noi-soi-tieu-hoa-la-gi-nhung-ai-nen-thuc-hien/",
                slug="noi-soi-tieu-hoa-la-gi-nhung-ai-nen-thuc-hien",
                title="Nội soi tiêu hóa là gì? Những ai nên thực hiện?",
                h1="Nội soi tiêu hóa là gì? Những ai nên thực hiện?",
                http_status=200,
                health_status="LIVE",
                gsc_clicks_12m=10,
                top_gsc_queries=[
                    GSCQueryStat(query="nội soi tiêu hóa", clicks=1, impressions=45, position=18.0)
                ],
            ),
            InventoryURL(
                url="https://tomec.vn/chuyen-khoa-noi-soi-tieu-hoa/",
                slug="chuyen-khoa-noi-soi-tieu-hoa",
                title="Chuyên khoa nội soi tiêu hóa",
                h1="Chuyên khoa nội soi tiêu hóa",
                http_status=200,
                health_status="LIVE",
                top_gsc_queries=[
                    GSCQueryStat(query="nội soi tiêu hóa", clicks=0, impressions=30, position=15.0)
                ],
            ),
            # TRUE DUPLICATE pair (same BLOG_GUIDE funnel, near-identical topic)
            InventoryURL(
                url="https://tomec.vn/quy-dinh-kham-suc-khoe-dinh-ky-cho-nguoi-lao-dong-huong-dan/",
                slug="quy-dinh-kham-suc-khoe-dinh-ky-cho-nguoi-lao-dong-huong-dan",
                title="Quy định khám sức khỏe định kỳ cho người lao động: Hướng dẫn áp dụng",
                h1="Quy định khám sức khỏe định kỳ cho người lao động: Hướng dẫn áp dụng",
                http_status=200,
                health_status="LIVE",
                gsc_clicks_12m=15,
                gsc_impressions_12m=700,
                gsc_avg_position=6.6,
                top_gsc_queries=[
                    GSCQueryStat(
                        query="quy định khám sức khỏe định kỳ cho người lao động",
                        clicks=5,
                        impressions=647,
                        position=6.6,
                    )
                ],
            ),
            InventoryURL(
                url="https://tomec.vn/quy-dinh-kham-suc-khoe-dinh-ky-cho-nguoi-lao-dong-moi-nhat/",
                slug="quy-dinh-kham-suc-khoe-dinh-ky-cho-nguoi-lao-dong-moi-nhat",
                title="Quy định khám sức khỏe định kỳ cho người lao động mới nhất",
                h1="Quy định khám sức khỏe định kỳ cho người lao động mới nhất",
                http_status=200,
                health_status="LIVE",
                gsc_clicks_12m=1,
                gsc_impressions_12m=40,
                gsc_avg_position=18.0,
            ),
        ],
    )
    write_json_artifact(inventory, runtime.artifact_path(ARTIFACT_INVENTORY))

    merged = run_stage5_merge_cannibalization(runtime, enable_llm_verifier=False)
    by_kw = {n.main_keyword: n for n in merged.nodes}

    # 1. 'ge healthcare': stray GSC noise -> NEW (zero false 301s!)
    assert by_kw["ge healthcare"].action_tag == "NEW"
    assert by_kw["ge healthcare"].cannibal_urls == []

    # 2. 'tomec tuyển dụng': navigational/brand -> NEVER MERGE protected pages
    assert by_kw["tomec tuyển dụng"].action_tag != "MERGE"
    assert by_kw["tomec tuyển dụng"].cannibal_urls == []

    # 3. 'nội soi tiêu hóa': SERVICE hub wins; BLOG & SPECIALTY kept separate (NO 301!)
    noisoi = by_kw["nội soi tiêu hóa"]
    assert noisoi.action_tag == "REFRESH"
    assert noisoi.target_url == "https://tomec.vn/dich-vu-noi-soi-tieu-hoa-tomec/"
    assert noisoi.cannibal_urls == []
    assert len(noisoi.differentiation_notes) >= 1

    # 4. True duplicate pair -> MERGE with CannibalEvidence
    dup = by_kw["quy định khám sức khỏe định kỳ cho người lao động"]
    assert dup.action_tag == "MERGE"
    assert dup.target_url == "https://tomec.vn/quy-dinh-kham-suc-khoe-dinh-ky-cho-nguoi-lao-dong-huong-dan/"
    assert dup.cannibal_urls == ["https://tomec.vn/quy-dinh-kham-suc-khoe-dinh-ky-cho-nguoi-lao-dong-moi-nhat/"]
    assert len(dup.cannibal_evidence) == 1
    assert dup.cannibal_evidence[0].pair_cosine >= 0.72
    assert dup.cannibal_evidence[0].verdict == "MERGE_301"


def test_stage5_layer3_llm_verifier_and_global_conflict_resolution(tmp_path: Path) -> None:
    """Verify Layer 3 LLM verdicts (DIFFERENTIATE, CONTENT_GAP -> NEW) and Global Target/Cannibal Conflict Lock."""
    from src.stages.stage5_merge_cannibalization import (
        CannibalizationJudgeBatch,
        _LLMCandidateVerdict,
        _LLMCaseJudgment,
    )

    fake_ai = MagicMock()
    # Make all URLs collide semantically so we specifically exercise Layer 3 & Global Conflict Resolution
    fake_ai.embed_texts.side_effect = lambda texts, **kw: [[1.0, 0.0] for _ in texts]

    def _fake_judge(**kw: Any) -> tuple[CannibalizationJudgeBatch, MagicMock]:
        # Extract case_ids dynamically from user_prompt JSON
        import json

        prompt = kw["user_prompt"]
        payload_start = prompt.index("[")
        cases = json.loads(prompt[payload_start:])
        judgments: list[_LLMCaseJudgment] = []
        for c in cases:
            if c["main_keyword"] == "phân loại khám sức khỏe định kỳ":
                judgments.append(
                    _LLMCaseJudgment(
                        case_id=c["case_id"],
                        primary_matches_intent=False,
                        primary_reason="Chưa có bài giải đáp trực tiếp phân loại sức khỏe.",
                        candidates=[
                            _LLMCandidateVerdict(
                                url=cand["url"],
                                verdict="CONTENT_GAP",
                                reason="Chỉ nói về danh mục, không trả lời phân loại.",
                            )
                            for cand in c["candidates"]
                        ],
                    )
                )
            else:
                judgments.append(
                    _LLMCaseJudgment(
                        case_id=c["case_id"],
                        primary_matches_intent=True,
                        candidates=[
                            _LLMCandidateVerdict(
                                url=cand["url"],
                                verdict="MERGE_301",
                                reason="Hai bài trùng hoàn toàn chủ đề.",
                            )
                            for cand in c["candidates"]
                        ],
                    )
                )
        return CannibalizationJudgeBatch(cases=judgments), MagicMock()

    fake_ai.call_structured_with_usage.side_effect = _fake_judge
    runtime = _make_runtime(tmp_path, ai_router=fake_ai)

    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        central_entity="TOMEC",
        central_search_intent="Khám chữa bệnh",
        clusters=[
            TopicalCluster(
                cluster_id="c1",
                cluster_name="Khám sức khỏe",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Khám sức khỏe định kỳ",
                seed_keywords=["khám sức khỏe định kỳ"],
                planned_subtopics=[],
            )
        ],
    )
    write_json_artifact(draft, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT))

    groups = KeywordGroupsArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        groups=[
            KeywordGroup(
                group_id="grp_gap",
                main_keyword="phân loại khám sức khỏe định kỳ",
                secondary_keywords=[],
                search_intent="INFORMATIONAL",
                page_type="BLOG_GUIDE",
                total_search_volume=300,
            ),
            KeywordGroup(
                group_id="grp_a",
                main_keyword="khám sức khỏe định kỳ",
                secondary_keywords=[],
                search_intent="INFORMATIONAL",
                page_type="BLOG_GUIDE",
                total_search_volume=800,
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
                url="https://tomec.vn/kham-suc-khoe-dinh-ky-a/",
                slug="kham-suc-khoe-dinh-ky-a",
                title="Khám sức khỏe định kỳ A",
                h1="Khám sức khỏe định kỳ A",
                http_status=200,
                health_status="LIVE",
                gsc_clicks_12m=50,
            ),
            InventoryURL(
                url="https://tomec.vn/kham-suc-khoe-dinh-ky-b/",
                slug="kham-suc-khoe-dinh-ky-b",
                title="Khám sức khỏe định kỳ B",
                h1="Khám sức khỏe định kỳ B",
                http_status=200,
                health_status="LIVE",
                gsc_clicks_12m=5,
            ),
        ],
    )
    write_json_artifact(inventory, runtime.artifact_path(ARTIFACT_INVENTORY))

    merged = run_stage5_merge_cannibalization(runtime, enable_llm_verifier=True)
    by_kw = {n.main_keyword: n for n in merged.nodes}

    # Content Gap verdict converts node to NEW with proposed URL and zero cannibals
    gap_node = by_kw["phân loại khám sức khỏe định kỳ"]
    assert gap_node.action_tag == "NEW"
    assert gap_node.cannibal_urls == []
    assert "phan-loai-kham-suc-khoe-dinh-ky" in gap_node.target_url

    # Confirmed MERGE keeps evidence with llm_verified source
    merge_node = by_kw["khám sức khỏe định kỳ"]
    assert merge_node.action_tag == "MERGE"
    assert merge_node.cannibal_urls == ["https://tomec.vn/kham-suc-khoe-dinh-ky-b/"]
    assert merge_node.cannibal_evidence[0].reason == "Hai bài trùng hoàn toàn chủ đề."
    assert "llm" in merge_node.cannibal_evidence[0].match_source


def test_stage5_zero_volume_subtopic_skips_when_matching_already_claimed_live_url(tmp_path: Path) -> None:
    """Regression: a Zero-Volume planned_subtopic matching a live URL already claimed by another node
    must NOT emit a duplicate NEW node, while unclaimed live URLs are still reused as REFRESH/KEEP."""
    psa_url = "https://tomec.vn/chi-so-psa-la-gi-y-nghia-xet-nghiem-psa-trong-tam-soat-ung-thu-tien-liet-tuyen/"
    biopsy_url = "https://tomec.vn/tam-soat-ung-thu-tuyen-tien-liet-chi-so-psa-bao-nhieu-la-nguy-hiem-va-khi-nao-can-thuc-hien-sinh-thiet/"

    def _fake_embed(texts: list[str], **kw: Any) -> list[list[float]]:
        vecs: list[list[float]] = []
        for t in texts:
            low = t.lower()
            if low.strip() == "psa" or low.startswith("psa "):
                # Short keyword group vector: cosine vs editorial PSA = 0.5 (< 0.72)
                vecs.append([1.0, 0.0, 0.0, 0.0])
            elif "sinh thiết" in low or "bao nhiêu là" in low:
                vecs.append([0.0, 1.0, 0.0, 0.0])
            elif "chỉ số psa" in low:
                # Editorial PSA vector: < 0.72 vs short group, 1.0 vs PSA live article
                vecs.append([0.5, 0.0, 0.866, 0.0])
            else:
                # Distinct topic (e.g. CA 19-9): orthogonal to PSA & biopsy
                vecs.append([0.0, 0.0, 0.0, 1.0])
        return vecs

    fake_ai = MagicMock()
    fake_ai.embed_texts.side_effect = _fake_embed
    runtime = _make_runtime(tmp_path, ai_router=fake_ai)

    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        central_entity="Phòng khám TOMEC",
        central_search_intent="Tầm soát ung thư",
        clusters=[
            TopicalCluster(
                cluster_id="cluster_core_01",
                cluster_name="Tầm soát ung thư",
                section="CORE",
                pillar_type="GUIDE_PILLAR",
                pillar_topic="Tầm soát ung thư",
                seed_keywords=["psa"],
                planned_subtopics=[],
            ),
            TopicalCluster(
                cluster_id="cluster_outer_02",
                cluster_name="Giải mã chỉ số xét nghiệm",
                section="OUTER",
                pillar_type="GUIDE_PILLAR",
                pillar_topic="Giải mã chỉ số xét nghiệm",
                seed_keywords=["chỉ số xét nghiệm"],
                planned_subtopics=[
                    "Chỉ số PSA là gì? Ý nghĩa và giới hạn của xét nghiệm PSA trong tầm soát ung thư tiền liệt tuyến",
                    "Tầm soát ung thư tuyến tiền liệt: Chỉ số PSA bao nhiêu là nguy hiểm và khi nào cần thực hiện sinh thiết",
                    "Xét nghiệm CA 19-9 là gì và ý nghĩa trong tầm soát ung thư tụy",
                ],
            ),
        ],
    )
    write_json_artifact(draft, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT))

    groups = KeywordGroupsArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        groups=[
            KeywordGroup(
                group_id="grp_003",
                main_keyword="psa",
                secondary_keywords=["chỉ số psa là gì"],
                search_intent="INFORMATIONAL",
                page_type="BLOG_GUIDE",
                total_search_volume=3870,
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
                url=psa_url,
                slug="chi-so-psa-la-gi-y-nghia-xet-nghiem-psa-trong-tam-soat-ung-thu-tien-liet-tuyen",
                title="Chỉ số PSA là gì? Ý nghĩa xét nghiệm PSA trong tầm soát ung thư tiền liệt tuyến",
                h1="Chỉ số PSA là gì? Ý nghĩa xét nghiệm PSA trong tầm soát ung thư tiền liệt tuyến",
                http_status=200,
                health_status="LIVE",
                gsc_impressions_12m=166,
                gsc_avg_position=9.54,
                top_gsc_queries=[GSCQueryStat(query="psa", impressions=103, clicks=0, position=8.01)],
            ),
            InventoryURL(
                url=biopsy_url,
                slug="tam-soat-ung-thu-tuyen-tien-liet-chi-so-psa-bao-nhieu-la-nguy-hiem-va-khi-nao-can-thuc-hien-sinh-thiet",
                title="Tầm soát ung thư tuyến tiền liệt: Chỉ số PSA bao nhiêu là nguy hiểm và khi nào cần thực hiện sinh thiết?",
                h1="Tầm soát ung thư tuyến tiền liệt: Chỉ số PSA bao nhiêu là nguy hiểm và khi nào cần thực hiện sinh thiết?",
                http_status=200,
                health_status="LIVE",
                gsc_impressions_12m=40,
                gsc_avg_position=40.7,
            ),
        ],
    )
    write_json_artifact(inventory, runtime.artifact_path(ARTIFACT_INVENTORY))

    merged = run_stage5_merge_cannibalization(runtime, enable_llm_verifier=False)

    # 1. Existing PSA article is owned by the keyword-group REFRESH node
    psa_owner = next(n for n in merged.nodes if n.main_keyword == "psa")
    assert psa_owner.action_tag == "REFRESH"
    assert psa_owner.target_url == psa_url
    assert any("Chỉ số PSA là gì?" in note for note in psa_owner.differentiation_notes)

    # 2. The Zero-Volume PSA subtopic must NOT create a duplicate NEW node
    assert not any(
        "Ý nghĩa và giới hạn của xét nghiệm PSA" in n.main_keyword for n in merged.nodes
    )

    # 3. Unclaimed live URL (biopsy) is still reused as REFRESH instead of NEW
    biopsy_node = next(
        n for n in merged.nodes if "sinh thiết" in n.main_keyword.lower()
    )
    assert biopsy_node.action_tag == "REFRESH"
    assert biopsy_node.target_url == biopsy_url

    # 4. Truly uncovered subtopic (CA 19-9) is still emitted as NEW
    ca_node = next(n for n in merged.nodes if "CA 19-9" in n.main_keyword)
    assert ca_node.action_tag == "NEW"
    assert ca_node.target_url == ""


def test_openai_embedding_threshold_calibration_helpers() -> None:
    from src.stages.strategy_common import (
        calibrate_similarity_threshold,
        is_openai_embedding_meta,
    )

    openai_meta = {
        "mode": "semantic",
        "provider": "codex",
        "model": "text-embedding-3-large",
        "degraded": False,
    }
    gemini_meta = {
        "mode": "semantic",
        "provider": "gemini",
        "model": "gemini-embedding-001",
        "degraded": False,
    }
    degraded_meta = {
        "mode": "lexical_fallback",
        "provider": "codex",
        "model": "lexical_hash_v1",
        "degraded": True,
    }

    assert is_openai_embedding_meta(openai_meta) is True
    assert is_openai_embedding_meta(gemini_meta) is False
    assert is_openai_embedding_meta(degraded_meta) is False
    assert is_openai_embedding_meta(None) is False

    assert calibrate_similarity_threshold(0.80, openai_meta, openai_delta=0.12) == 0.68
    assert calibrate_similarity_threshold(0.68, openai_meta, openai_delta=0.22) == 0.46
    assert calibrate_similarity_threshold(0.82, openai_meta, openai_delta=0.08) == 0.74
    assert calibrate_similarity_threshold(0.80, gemini_meta, openai_delta=0.12) == 0.80
    assert calibrate_similarity_threshold(0.80, degraded_meta, openai_delta=0.12) == 0.80


def test_stage5_matches_short_keywords_and_calibrates_openai_thresholds(tmp_path: Path) -> None:
    """Short 1-2 word keywords ('nhôm', 'logistics') must match existing definitional/GSC URLs
    without falsely matching unrelated subtopic articles, and OpenAI embeddings must calibrate thresholds."""
    nhom_url = "https://tomec.vn/nhom-va-hop-chat-cua-nhom/"
    nhom_multi_url = "https://tomec.vn/tong-on-kim-loai-kiem-tho-nhom-sat/"
    logistics_def_url = "https://tomec.vn/logistics-la-gi/"
    marketing_tuition_url = "https://tomec.vn/marketing-hoc-truong-nao-hoc-phi-re/"
    longtail_url = "https://tomec.vn/luong-nganh-logistics-moi-nhat/"

    def _fake_embed(texts: list[str], **kw: Any) -> list[list[float]]:
        # Use orthogonal 2D subspaces per topic so unrelated topics have 0.0 cosine
        vecs: list[list[float]] = []
        for t in texts:
            low = t.lower().strip()
            if low == "nhôm":
                # Cosine vs nhom_url = 0.58 (typical OpenAI score, below 0.68 semantic threshold)
                vecs.append([1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
            elif "nhôm và hợp chất của nhôm" in low:
                vecs.append([0.58, 0.8146, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
            elif "tổng ôn" in low or "kim loại kiềm thổ" in low:
                vecs.append([0.35, 0.9367, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
            elif low == "logistics":
                # Low cosine (0.50), relies on definitional editorial match ("Logistics là gì?")
                vecs.append([0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
            elif "logistics là gì" in low:
                vecs.append([0.0, 0.0, 0.50, 0.866, 0.0, 0.0, 0.0, 0.0, 0.0])
            elif low == "marketing":
                vecs.append([0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0])
            elif "marketing học trường nào" in low:
                vecs.append([0.0, 0.0, 0.0, 0.0, 0.35, 0.9367, 0.0, 0.0, 0.0])
            elif low == "lương ngành logistics":
                # Cosine = 0.72 vs longtail_url: fails Gemini 0.80, passes OpenAI calibrated 0.68!
                vecs.append([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0])
            elif "lương ngành logistics mới nhất" in low:
                vecs.append([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.72, 0.694, 0.0])
            else:
                vecs.append([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0])
        return vecs

    fake_ai = MagicMock()
    fake_ai.embed_texts.side_effect = _fake_embed
    fake_ai.last_embedding_meta = {
        "mode": "semantic",
        "provider": "codex",
        "model": "text-embedding-3-large",
        "degraded": False,
    }
    runtime = _make_runtime(tmp_path, ai_router=fake_ai)

    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        central_entity="Education Portal",
        central_search_intent="Học tập và hướng nghiệp",
        clusters=[
            TopicalCluster(
                cluster_id="cluster_hoa",
                cluster_name="Ôn thi Hóa học THPT",
                section="OUTER",
                pillar_type="GUIDE_PILLAR",
                pillar_topic="Tổng hợp kiến thức Hóa học 12",
                seed_keywords=["nhôm", "hóa học 12"],
                planned_subtopics=[],
            ),
            TopicalCluster(
                cluster_id="cluster_nganh",
                cluster_name="Ngành Logistics và Marketing",
                section="CORE",
                pillar_type="GUIDE_PILLAR",
                pillar_topic="Tìm hiểu ngành Logistics và Marketing",
                seed_keywords=["logistics", "marketing"],
                planned_subtopics=[],
            ),
        ],
    )
    write_json_artifact(draft, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT))

    groups = KeywordGroupsArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        groups=[
            KeywordGroup(
                group_id="grp_nhom",
                main_keyword="nhôm",
                secondary_keywords=[],
                search_intent="INFORMATIONAL",
                page_type="BLOG_GUIDE",
                total_search_volume=9900,
            ),
            KeywordGroup(
                group_id="grp_log",
                main_keyword="logistics",
                secondary_keywords=[],
                search_intent="INFORMATIONAL",
                page_type="BLOG_GUIDE",
                total_search_volume=50000,
            ),
            KeywordGroup(
                group_id="grp_mkt",
                main_keyword="marketing",
                secondary_keywords=[],
                search_intent="INFORMATIONAL",
                page_type="BLOG_GUIDE",
                total_search_volume=40000,
            ),
            KeywordGroup(
                group_id="grp_sal",
                main_keyword="lương ngành logistics",
                secondary_keywords=[],
                search_intent="INFORMATIONAL",
                page_type="BLOG_GUIDE",
                total_search_volume=2400,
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
                url=nhom_url,
                slug="nhom-va-hop-chat-cua-nhom",
                title="Nhôm và hợp chất của nhôm là gì? Sơ đồ tư duy, lý thuyết và bài tập",
                h1="Nhôm và hợp chất của nhôm là gì? Sơ đồ tư duy, lý thuyết và bài tập",
                http_status=200,
                health_status="LIVE",
                gsc_clicks_12m=4,
                gsc_impressions_12m=10887,
                gsc_avg_position=7.07,
                top_gsc_queries=[
                    GSCQueryStat(query="nhôm là gì", clicks=2, impressions=1025, position=9.08),
                ],
            ),
            InventoryURL(
                url=nhom_multi_url,
                slug="tong-on-kim-loai-kiem-tho-nhom-sat",
                title="Tổng ôn Hóa 12: Kim loại kiềm thổ, Nhôm, Sắt và hợp chất",
                h1="Tổng ôn Hóa 12: Kim loại kiềm thổ, Nhôm, Sắt và hợp chất",
                http_status=200,
                health_status="LIVE",
                gsc_impressions_12m=300,
                top_gsc_queries=[
                    GSCQueryStat(query="nhôm là gì", clicks=0, impressions=40, position=19.0),
                ],
            ),
            InventoryURL(
                url=logistics_def_url,
                slug="logistics-la-gi",
                title="Logistics là gì? Làm gì, lương bao nhiêu?",
                h1="Logistics là gì? Làm gì, lương bao nhiêu?",
                http_status=200,
                health_status="LIVE",
                gsc_impressions_12m=0,
            ),
            InventoryURL(
                url=marketing_tuition_url,
                slug="marketing-hoc-truong-nao-hoc-phi-re",
                title="Marketing học trường nào học phí rẻ?",
                h1="Marketing học trường nào học phí rẻ?",
                http_status=200,
                health_status="LIVE",
                gsc_impressions_12m=100,
            ),
            InventoryURL(
                url=longtail_url,
                slug="luong-nganh-logistics-moi-nhat",
                title="Lương ngành Logistics mới nhất theo kinh nghiệm",
                h1="Lương ngành Logistics mới nhất theo kinh nghiệm",
                http_status=200,
                health_status="LIVE",
                gsc_impressions_12m=0,
            ),
        ],
    )
    write_json_artifact(inventory, runtime.artifact_path(ARTIFACT_INVENTORY))

    merged = run_stage5_merge_cannibalization(runtime, enable_llm_verifier=False)
    by_kw = {n.main_keyword: n for n in merged.nodes}

    # 1. 'nhôm' matches dedicated nhom_url via definitional GSC + lead core subject (NOT multi-topic recap)
    nhom_node = by_kw["nhôm"]
    assert nhom_node.action_tag == "REFRESH"
    assert nhom_node.target_url == nhom_url
    assert nhom_node.cannibal_urls == []

    # 2. 'logistics' matches dedicated 'Logistics là gì?' even with 0 GSC data
    log_node = by_kw["logistics"]
    assert log_node.action_tag == "REFRESH"
    assert log_node.target_url == logistics_def_url

    # 3. 'marketing' does NOT falsely match 'Marketing học trường nào học phí rẻ?'
    mkt_node = by_kw["marketing"]
    assert mkt_node.action_tag == "NEW"
    assert mkt_node.target_url == ""

    # 4. OpenAI calibrated threshold (0.68) allows cosine=0.72 long-tail match to succeed
    sal_node = by_kw["lương ngành logistics"]
    assert sal_node.action_tag == "REFRESH"
    assert sal_node.target_url == longtail_url
