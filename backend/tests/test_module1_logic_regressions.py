"""Regression tests for Module 1 (Stages 1-6 & Strategy Reconciliation) logic fixes."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from src.clients.dataforseo_client import DataForSEOConnector
from src.clients.gsc_client import GSCConnector
from src.clients.scraper_psi_client import ScraperAndPSIConnector
from src.core.config import Settings
from src.core.database import Database
from src.core.project_service import ProjectService
from src.core.strategy_reconciliation import same_site
from src.models.connectors import KeywordRecord
from src.models.inventory import GSCQueryStat, InventoryArtifact, InventoryURL
from src.models.keywords import (
    IntentClassificationBatch,
    IntentClassificationItem,
    KeywordGroup,
    KeywordGroupsArtifact,
    MasterKeywordRecord,
    MasterKeywordsArtifact,
)
from src.models.project import ProjectCreate
from src.models.roadmap import RoadmapNode, TopicalMapMergedArtifact
from src.models.topical_map import TopicalCluster, TopicalMapDraft
from src.stages.stage1_inventory import _classify_url_health, run_stage1_inventory
from src.stages.stage2_topical_map import _merge_duplicate_clusters, _sanitize_clusters
from src.stages.stage3_keyword_research import run_stage3_keyword_research
from src.stages.stage4_serp_clustering import (
    cluster_keywords_by_serp_overlap,
    run_stage4_serp_clustering,
)
from src.stages.stage5_merge_cannibalization import run_stage5_merge_cannibalization
from src.stages.stage6_links_roadmap import compute_priority_scores, run_stage6_links_roadmap
from src.stages.strategy_common import (
    ARTIFACT_INVENTORY,
    ARTIFACT_KEYWORD_GROUPS,
    ARTIFACT_MASTER_KEYWORDS,
    ARTIFACT_TOPICAL_MAP_DRAFT,
    ARTIFACT_TOPICAL_MAP_MERGED,
    StrategyRuntime,
)
from src.utils.exporters import write_json_artifact
from src.utils.text_norm import normalize_url

TEST_HOST = "example.com"
EXTERNAL_HOST = "example.org"
TEST_DOMAIN = f"https://{TEST_HOST}"
WWW_DOMAIN = f"https://www.{TEST_HOST}"
HTTP_DOMAIN = f"http://{TEST_HOST}"
EXTERNAL_DOMAIN = f"https://{EXTERNAL_HOST}"


def _make_runtime(
    tmp_path: Path,
    *,
    ai_router: MagicMock | None = None,
    connector_factory: MagicMock | None = None,
) -> StrategyRuntime:
    settings = Settings(
        repo_root=tmp_path,
        data_dir=tmp_path / "data",
        config_dir=tmp_path / "config",
        database_url=f"sqlite:///{(tmp_path / 'data' / 'system.db').as_posix()}",
    )
    settings.ensure_directories()
    db = Database(settings)
    db.init_db()
    svc = ProjectService(settings, db)
    proj = svc.create_project(
        ProjectCreate(
            slug="clinic-reg",
            name="ClinicDemo",
            domain=TEST_DOMAIN,
            language="vi",
            country_code="VN",
            location_code=2704,
        )
    )
    ws = svc.project_workspace_dir(proj.slug)
    (ws / "source_context.yaml").write_text(
        "\n".join(
            [
                f"project_id: {proj.id}",
                f"project_slug: {proj.slug}",
                "business_name: ClinicDemo",
                f"domain: {TEST_DOMAIN}",
                "language: vi",
                "country_code: VN",
                "location_code: 2704",
                "core_products_services:",
                "  - khám sức khỏe tổng quát",
                "negative_scope: []",
            ]
        ),
        encoding="utf-8",
    )
    return StrategyRuntime(
        settings=settings,
        project=proj,
        project_service=svc,
        ai_router=ai_router or MagicMock(),
        connector_factory=connector_factory or MagicMock(),
    )


def test_stage1_merges_http_and_www_gsc_rows_into_canonical_sitemap_url(tmp_path: Path) -> None:
    sitemap_url = f"{TEST_DOMAIN}/kham-tong-quat/"
    scraper = MagicMock(spec=ScraperAndPSIConnector)
    scraper.crawl_sitemap.return_value = [sitemap_url]
    scraper.fetch_page_metadata.return_value = [
        {
            "url": sitemap_url,
            "status_code": 200,
            "final_url": sitemap_url,
            "title": "Khám tổng quát",
            "h1": ["Khám tổng quát"],
            "canonical": sitemap_url,
        }
    ]

    gsc = MagicMock(spec=GSCConnector)
    gsc.get_search_analytics.return_value = [
        {
            "keys": [f"{HTTP_DOMAIN}/kham-tong-quat/", "khám tổng quát"],
            "clicks": 20,
            "impressions": 400,
            "position": 5.0,
        },
        {
            "keys": [f"{WWW_DOMAIN}/kham-tong-quat/", "gói khám tổng quát"],
            "clicks": 15,
            "impressions": 600,
            "position": 4.0,
        },
        {
            "keys": [f"{EXTERNAL_DOMAIN}/external-page/", "external query"],
            "clicks": 5,
            "impressions": 100,
            "position": 2.0,
        },
    ]

    factory = MagicMock()
    factory.create.side_effect = lambda name, **kw: scraper if name == "scraper_psi" else gsc
    runtime = _make_runtime(tmp_path, connector_factory=factory)

    inv = run_stage1_inventory(runtime)
    assert len(inv.urls) == 1
    live_url = inv.urls[0]
    assert live_url.url == sitemap_url
    assert live_url.health_status == "LIVE"
    assert live_url.gsc_clicks_12m == 35
    assert live_url.gsc_impressions_12m == 1000
    assert {q.query for q in live_url.top_gsc_queries} == {
        "khám tổng quát",
        "gói khám tổng quát",
    }


def test_stage1_marks_non_self_canonical_as_noindex() -> None:
    non_self = _classify_url_health(
        f"{TEST_DOMAIN}/kham-tong-quat/?page=2",
        {
            "status_code": 200,
            "final_url": f"{TEST_DOMAIN}/kham-tong-quat/?page=2",
            "canonical": f"{TEST_DOMAIN}/kham-tong-quat/",
            "title": "Khám tổng quát - Trang 2",
        },
    )
    assert non_self["health_status"] == "NOINDEX"

    self_canonical = _classify_url_health(
        f"{TEST_DOMAIN}/kham-tong-quat/",
        {
            "status_code": 200,
            "final_url": f"{TEST_DOMAIN}/kham-tong-quat/",
            "canonical": f"{WWW_DOMAIN}/kham-tong-quat",
            "title": "Khám tổng quát",
        },
    )
    assert self_canonical["health_status"] == "LIVE"


def test_same_site_ignores_www_prefix() -> None:
    assert same_site(f"{WWW_DOMAIN}/dich-vu/kham-tong-quat/", TEST_DOMAIN)
    assert same_site(f"{TEST_DOMAIN}/dich-vu/kham-tong-quat/", WWW_DOMAIN)
    assert not same_site(f"{EXTERNAL_DOMAIN}/kham-tong-quat/", TEST_DOMAIN)


def test_stage2_merges_duplicate_clusters_across_sections_without_suffix_2() -> None:
    c1 = TopicalCluster(
        cluster_id="Khám Tổng Quát",
        cluster_name="Khám tổng quát",
        section="CORE",
        pillar_type="COMMERCIAL_PILLAR",
        pillar_topic="Khám sức khỏe tổng quát",
        seed_keywords=["khám tổng quát"],
        planned_subtopics=["quy trình khám tổng quát"],
    )
    c2 = TopicalCluster(
        cluster_id="kham-tong-quat",
        cluster_name="Khám tổng quát",
        section="OUTER",
        pillar_type="INFORMATIONAL_PILLAR",
        pillar_topic="Khám sức khỏe tổng quát",
        seed_keywords=["chi phí khám tổng quát"],
        planned_subtopics=["lưu ý trước khi khám tổng quát"],
    )
    merged = _merge_duplicate_clusters([c1, c2])
    cleaned = _sanitize_clusters(merged, [])
    assert len(cleaned) == 1
    assert cleaned[0].cluster_id == "kham_tong_quat"
    assert cleaned[0].section == "CORE"
    assert "chi phí khám tổng quát" in cleaned[0].seed_keywords
    assert len(cleaned[0].planned_subtopics) == 2


def test_stage3_csv_positive_volume_beats_api_zero_volume(tmp_path: Path) -> None:
    csv_file = tmp_path / "kw_planner.csv"
    csv_file.write_text(
        "Keyword,Avg. monthly searches,Keyword Difficulty,CPC (VND)\n"
        "khám tổng quát,1200,25,15000\n"
        "nội soi dạ dày,500,30,18000\n",
        encoding="utf-8",
    )

    dfs = MagicMock(spec=DataForSEOConnector)
    dfs.active_keyword_provider.return_value = "dataforseo"
    dfs.config = {"csv_fallback_path": str(csv_file)}
    dfs.get_keyword_ideas.return_value = [
        KeywordRecord(keyword="khám tổng quát", search_volume=0, keyword_difficulty=20.0, cpc=0.0),
        KeywordRecord(keyword="nội soi dạ dày", search_volume=900, keyword_difficulty=35.0, cpc=0.9),
    ]
    fake_ads = MagicMock()
    fake_ads.enabled = False
    dfs.google_ads_client.return_value = fake_ads

    factory = MagicMock()
    factory.create.return_value = dfs
    runtime = _make_runtime(tmp_path, connector_factory=factory)

    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain=TEST_DOMAIN,
        central_entity="ClinicDemo",
        central_search_intent="Khám chữa bệnh",
        clusters=[
            TopicalCluster(
                cluster_id="c1",
                cluster_name="Khám tổng quát",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Khám tổng quát",
                seed_keywords=["khám tổng quát", "nội soi dạ dày"],
            )
        ],
    )
    write_json_artifact(draft, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT))

    artifact = run_stage3_keyword_research(runtime)
    by_kw = {k.normalized_keyword: k for k in artifact.keywords}
    assert by_kw["khám tổng quát"].volume_value == 1200
    assert by_kw["khám tổng quát"].metric_type == "MEASURED_MARKET_CSV"
    assert by_kw["nội soi dạ dày"].volume_value == 900
    assert by_kw["nội soi dạ dày"].metric_type == "MEASURED_MARKET_API"


def test_stage4_separates_market_volume_from_gsc_proxy_and_mixed_cpc(tmp_path: Path) -> None:
    serp_urls = [
        f"{EXTERNAL_DOMAIN}/a",
        f"{EXTERNAL_DOMAIN}/b",
        f"{EXTERNAL_DOMAIN}/c",
        f"{EXTERNAL_DOMAIN}/d",
    ]
    r_api = MasterKeywordRecord(
        keyword="khám tổng quát",
        normalized_keyword="khám tổng quát",
        source="API",
        search_volume=400,
        volume_value=400,
        metric_type="MEASURED_MARKET_API",
        confidence="HIGH",
        cpc=10000.0,
        cpc_currency="VND",
        serp_top10_urls=serp_urls,
    )
    r_api_2 = MasterKeywordRecord(
        keyword="gói khám tổng quát",
        normalized_keyword="gói khám tổng quát",
        source="API",
        search_volume=200,
        volume_value=200,
        metric_type="MEASURED_MARKET_API",
        confidence="HIGH",
        cpc=14000.0,
        cpc_currency="VND",
        serp_top10_urls=serp_urls,
    )
    r_gsc = MasterKeywordRecord(
        keyword="khám sức khỏe tổng quát phòng khám",
        normalized_keyword="khám sức khỏe tổng quát phòng khám",
        source="GSC",
        search_volume=900,
        volume_value=None,
        gsc_exposure_monthly_proxy=900,
        metric_type="GSC_EXPOSURE_PROXY",
        confidence="MEDIUM",
        cpc=0.85,
        cpc_currency="USD",
        serp_top10_urls=serp_urls,
    )

    clustered = cluster_keywords_by_serp_overlap([r_gsc, r_api_2, r_api], overlap_threshold=3)
    assert len(clustered) == 1
    assert clustered[0][0].keyword == "khám tổng quát"

    fake_ai = MagicMock()
    fake_ai.embed_texts.return_value = [[1.0, 0.0], [1.0, 0.0], [1.0, 0.0]]
    fake_ai.call_structured_with_usage.return_value = (
        IntentClassificationBatch(
            items=[
                IntentClassificationItem(
                    group_id="grp_001",
                    search_intent="COMMERCIAL",
                    page_type="SERVICE_PRODUCT_PAGE",
                )
            ]
        ),
        MagicMock(),
    )
    dfs = MagicMock(spec=DataForSEOConnector)
    dfs.active_serp_provider.return_value = "none"
    factory = MagicMock()
    factory.create.return_value = dfs
    runtime = _make_runtime(tmp_path, ai_router=fake_ai, connector_factory=factory)

    master = MasterKeywordsArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        keywords=[r_gsc, r_api_2, r_api],
    )
    write_json_artifact(master, runtime.artifact_path(ARTIFACT_MASTER_KEYWORDS))

    groups_art = run_stage4_serp_clustering(runtime)
    assert len(groups_art.groups) == 1
    grp = groups_art.groups[0]
    assert grp.main_keyword == "khám tổng quát"
    assert grp.total_search_volume == 600
    assert grp.measured_market_volume == 600
    assert grp.gsc_exposure_proxy_volume == 900
    assert grp.cpc_currency == "VND"
    assert grp.avg_cpc == 12000.0
    assert grp.grouping_method == "embedding_semantic"


def test_stage5_deduplicates_shared_target_url_protects_protected_and_selects_commercial_pillar(
    tmp_path: Path,
) -> None:
    fake_ai = MagicMock()

    def _fake_embed(texts: list[str], **kw) -> list[list[float]]:
        vecs: list[list[float]] = []
        for t in texts:
            low = t.lower()
            if "giới thiệu" in low or "gioi thieu" in low:
                vecs.append([0.0, 1.0, 0.0])
            elif "đường huyết" in low or "duong huyet" in low:
                vecs.append([0.0, 0.0, 1.0])
            else:
                vecs.append([1.0, 0.0, 0.0])
        return vecs

    fake_ai.embed_texts.side_effect = _fake_embed
    runtime = _make_runtime(tmp_path, ai_router=fake_ai)

    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain=TEST_DOMAIN,
        central_entity="ClinicDemo",
        central_search_intent="Khám chữa bệnh",
        clusters=[
            TopicalCluster(
                cluster_id="c_core",
                cluster_name="Khám tổng quát",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Khám sức khỏe tổng quát",
                seed_keywords=["khám sức khỏe tổng quát"],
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
                group_id="grp_blog",
                main_keyword="chỉ số đường huyết bình thường",
                secondary_keywords=[],
                search_intent="INFORMATIONAL",
                page_type="BLOG_GUIDE",
                total_search_volume=5000,
                measured_market_volume=5000,
            ),
            KeywordGroup(
                group_id="grp_svc_1",
                main_keyword="khám sức khỏe tổng quát",
                secondary_keywords=["gói khám tổng quát"],
                search_intent="COMMERCIAL",
                page_type="SERVICE_PRODUCT_PAGE",
                total_search_volume=800,
                measured_market_volume=800,
            ),
            KeywordGroup(
                group_id="grp_svc_2",
                main_keyword="bảng giá khám sức khỏe tổng quát",
                secondary_keywords=[],
                search_intent="COMMERCIAL",
                page_type="SERVICE_PRODUCT_PAGE",
                total_search_volume=300,
                measured_market_volume=300,
            ),
            KeywordGroup(
                group_id="grp_about",
                main_keyword="giới thiệu phòng khám",
                secondary_keywords=[],
                search_intent="INFORMATIONAL",
                page_type="BLOG_GUIDE",
                total_search_volume=200,
                measured_market_volume=200,
            ),
        ],
    )
    write_json_artifact(groups, runtime.artifact_path(ARTIFACT_KEYWORD_GROUPS))

    svc_url = f"{TEST_DOMAIN}/dich-vu-kham-suc-khoe-tong-quat/"
    about_url = f"{TEST_DOMAIN}/gioi-thieu/"
    inventory = InventoryArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain=TEST_DOMAIN,
        urls=[
            InventoryURL(
                url=svc_url,
                slug="dich-vu-kham-suc-khoe-tong-quat",
                title="Dịch vụ khám sức khỏe tổng quát",
                h1="Dịch vụ khám sức khỏe tổng quát",
                http_status=200,
                health_status="LIVE",
                gsc_clicks_12m=100,
                gsc_avg_position=6.0,
            ),
            InventoryURL(
                url=about_url,
                slug="gioi-thieu",
                title="Giới thiệu phòng khám đa khoa",
                h1="Giới thiệu phòng khám đa khoa",
                http_status=200,
                health_status="LIVE",
                gsc_clicks_12m=20,
                gsc_avg_position=8.0,
                top_gsc_queries=[
                    GSCQueryStat(
                        query="giới thiệu phòng khám",
                        clicks=10,
                        impressions=200,
                        position=8.0,
                    )
                ],
            ),
        ],
    )
    write_json_artifact(inventory, runtime.artifact_path(ARTIFACT_INVENTORY))

    merged = run_stage5_merge_cannibalization(runtime, enable_llm_verifier=False)

    svc_owners = [
        n for n in merged.nodes if normalize_url(n.target_url) == normalize_url(svc_url)
    ]
    assert len(svc_owners) == 1
    assert svc_owners[0].role == "PILLAR"
    assert svc_owners[0].main_keyword == "khám sức khỏe tổng quát"
    assert "bảng giá khám sức khỏe tổng quát" in svc_owners[0].secondary_keywords

    about_nodes = [
        n for n in merged.nodes if normalize_url(n.target_url) == normalize_url(about_url)
    ]
    assert len(about_nodes) == 1
    assert about_nodes[0].action_tag == "KEEP"
    assert about_nodes[0].cannibal_urls == []


def test_stage6_mixed_currency_cpc_and_no_self_links(tmp_path: Path) -> None:
    n_high_vnd = RoadmapNode(
        node_id="n_vnd_high",
        cluster_id="c1",
        role="PILLAR",
        section="CORE",
        main_keyword="khám tổng quát",
        search_intent="COMMERCIAL",
        page_type="SERVICE_PRODUCT_PAGE",
        total_search_volume=1000,
        measured_market_volume=1000,
        avg_cpc=50000.0,
        cpc_currency="VND",
        target_url=f"{TEST_DOMAIN}/kham-tong-quat/",
        action_tag="REFRESH",
    )
    n_mid_usd = RoadmapNode(
        node_id="n_usd_mid",
        cluster_id="c1",
        role="SUPPORTING",
        section="CORE",
        main_keyword="gói khám định kỳ",
        search_intent="COMMERCIAL",
        page_type="SERVICE_PRODUCT_PAGE",
        total_search_volume=1000,
        measured_market_volume=1000,
        avg_cpc=1.0,
        cpc_currency="USD",
        target_url=f"{TEST_DOMAIN}/goi-kham-dinh-ky/",
        action_tag="REFRESH",
    )
    n_low_vnd = RoadmapNode(
        node_id="n_vnd_low",
        cluster_id="c1",
        role="SUPPORTING",
        section="CORE",
        main_keyword="xét nghiệm máu",
        search_intent="COMMERCIAL",
        page_type="SERVICE_PRODUCT_PAGE",
        total_search_volume=1000,
        measured_market_volume=1000,
        avg_cpc=10000.0,
        cpc_currency="VND",
        target_url=f"{TEST_DOMAIN}/xet-nghiem-mau/",
        action_tag="REFRESH",
    )
    scores = compute_priority_scores([n_high_vnd, n_mid_usd, n_low_vnd])
    assert scores["n_vnd_high"] > scores["n_usd_mid"] > scores["n_vnd_low"]

    runtime = _make_runtime(tmp_path)
    dup_sup = n_mid_usd.model_copy(
        update={
            "node_id": "n_dup_same_url",
            "target_url": f"{TEST_DOMAIN}/kham-tong-quat/",
        }
    )
    write_json_artifact(
        TopicalMapMergedArtifact(
            project_id=runtime.project.id,
            project_slug=runtime.project.slug,
            domain=TEST_DOMAIN,
            nodes=[n_high_vnd, dup_sup, n_low_vnd],
        ),
        runtime.artifact_path(ARTIFACT_TOPICAL_MAP_MERGED),
    )
    roadmap = run_stage6_links_roadmap(runtime)
    for node in roadmap.nodes:
        self_norm = normalize_url(node.target_url)
        for link in node.internal_links_out:
            assert normalize_url(link.target_url) != self_norm
