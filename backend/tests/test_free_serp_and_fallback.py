"""Tests for free Google Autocomplete, Serper.dev SERP, CSV fallback, and Stage 4 Embedding fallback."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.clients.dataforseo_client import DataForSEOConnector, location_code_to_gl
from src.clients.factory import ConnectorFactory
from src.core.config import Settings
from src.core.database import DatabaseManager
from src.core.exceptions import TokenBudgetExceededError
from src.core.project_service import ProjectService
from src.models.brief import ContentBriefLLMResponse, HeadingOutlineItem
from src.models.connectors import SERPOrganicItem, SERPResult
from src.models.inventory import GSCQueryStat, InventoryArtifact
from src.models.keywords import (
    IntentClassificationBatch,
    IntentClassificationItem,
    MasterKeywordRecord,
    MasterKeywordsArtifact,
)
from src.models.project import ProjectConnectorUpsert, ProjectCreate
from src.models.roadmap import RoadmapArtifact, RoadmapNode
from src.models.topical_map import TopicalCluster, TopicalMapDraft
from src.stages.stage3_keyword_research import (
    _load_keyword_csv_records,
    _parse_volume_value,
    run_stage3_keyword_research,
)
from src.stages.stage4_serp_clustering import (
    cluster_keywords_by_embeddings,
    run_stage4_serp_clustering,
)
from src.stages.stage7_content_brief import run_stage7_content_brief
from src.stages.strategy_common import (
    ARTIFACT_INVENTORY,
    ARTIFACT_MASTER_KEYWORDS,
    ARTIFACT_ROADMAP_JSON,
    ARTIFACT_TOPICAL_MAP_DRAFT,
    StrategyRuntime,
)
from src.utils.exporters import write_json_artifact


def _make_runtime(
    tmp_path: Path,
    *,
    serper_api_key: str = "",
    csv_fallback_path: str = "",
    ai_router: Any = None,
) -> StrategyRuntime:
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    settings = Settings(
        repo_root=tmp_path,
        DATAFORSEO_LOGIN="",
        DATAFORSEO_PASSWORD="",
        SERPER_API_KEY=serper_api_key,
        KEYWORD_CSV_FALLBACK_PATH=csv_fallback_path,
    )
    db = DatabaseManager(settings.database_path)
    db.init_db()
    ps = ProjectService(db=db, settings=settings)
    proj = ps.create_project(
        ProjectCreate(
            name="Tomec Test",
            slug="tomec-test",
            domain="https://tomec.vn",
            language="vi",
            country_code="VN",
            location_code=2704,
        )
    )
    if serper_api_key or csv_fallback_path:
        ps.upsert_connector_config(
            proj.id,
            "dataforseo",
            ProjectConnectorUpsert(
                mode="direct_api",
                config={"csv_fallback_path": csv_fallback_path} if csv_fallback_path else None,
                credentials={"serper_api_key": serper_api_key} if serper_api_key else None,
            ),
        )
    factory = ConnectorFactory(settings, project_service=ps)
    return StrategyRuntime(
        settings=settings,
        project=proj,
        project_service=ps,
        ai_router=ai_router or MagicMock(),
        connector_factory=factory,
    )


def test_provider_resolution_and_location_mapping() -> None:
    assert location_code_to_gl(2704, "vi") == "vn"
    assert location_code_to_gl(2840, "en") == "us"

    c_none = DataForSEOConnector(mode="direct_api", credentials={})
    assert c_none.active_keyword_provider() == "autocomplete"
    assert c_none.active_serp_provider() == "none"
    assert c_none.has_live_serp_provider() is False

    c_serper = DataForSEOConnector(mode="direct_api", credentials={"serper_api_key": "srp_test"})
    assert c_serper.active_keyword_provider() == "autocomplete"
    assert c_serper.active_serp_provider() == "serper"
    assert c_serper.has_live_serp_provider() is True

    c_dfs = DataForSEOConnector(
        mode="direct_api",
        credentials={"login": "a@b.com", "password": "secret", "serper_api_key": "srp_test"},
    )
    assert c_dfs.active_keyword_provider() == "dataforseo"
    assert c_dfs.active_serp_provider() == "dataforseo"

    c_mcp = DataForSEOConnector(mode="mcp", credentials={})
    assert c_mcp.active_keyword_provider() == "mcp"
    assert c_mcp.active_serp_provider() == "mcp"


def test_google_autocomplete_and_serper_parsing(tmp_path: Path) -> None:
    conn = DataForSEOConnector(
        mode="direct_api",
        cache_dir=tmp_path / "cache",
        credentials={"serper_api_key": "srp_demo"},
        sleep_fn=lambda _: None,
    )

    fake_suggest_resp = MagicMock()
    fake_suggest_resp.raise_for_status.return_value = None
    fake_suggest_resp.json.return_value = [
        "khám tổng quát",
        ["khám tổng quát giá bao nhiêu", "khám tổng quát gồm những gì"],
    ]

    with patch("httpx.Client.get", return_value=fake_suggest_resp) as mock_get:
        ideas = conn.get_autocomplete_ideas(["khám tổng quát"], location_code=2704, lang="vi")
        assert len(ideas) == 2
        assert ideas[0].keyword == "khám tổng quát giá bao nhiêu"
        # Second call hits disk cache
        ideas_cached = conn.get_autocomplete_ideas(["khám tổng quát"], location_code=2704, lang="vi")
        assert len(ideas_cached) == 2
        assert mock_get.call_count == 1

    fake_serper_resp = MagicMock()
    fake_serper_resp.raise_for_status.return_value = None
    fake_serper_resp.json.return_value = {
        "organic": [
            {
                "position": 1,
                "title": "Khám tổng quát tại Tomec",
                "link": "https://www.tomec.vn/kham-tong-quat/",
                "snippet": "Bảng giá gói khám tổng quát.",
            }
        ],
        "peopleAlsoAsk": [{"question": "Khám tổng quát có cần nhịn ăn không?"}],
        "answerBox": {"snippet": "Nên nhịn ăn 8 tiếng trước khi lấy máu."},
    }

    with patch("httpx.Client.post", return_value=fake_serper_resp) as mock_post:
        serp_map = conn.get_serp_top10(["khám tổng quát"], location_code=2704, lang="vi")
        assert "khám tổng quát" in serp_map
        serp = serp_map["khám tổng quát"]
        assert serp.organic_results[0].domain == "tomec.vn"
        assert serp.paa_questions == ["Khám tổng quát có cần nhịn ăn không?"]
        assert "nhịn ăn" in (serp.ai_overview_text or "")
        assert mock_post.call_count == 1


def test_keyword_csv_parser_supports_gkp_and_standard_csv(tmp_path: Path) -> None:
    assert _parse_volume_value("100 - 1K") == 550
    assert _parse_volume_value("1K – 10K") == 5500
    assert _parse_volume_value("2,400") == 2400

    gkp_file = tmp_path / "gkp_export.csv"
    gkp_file.write_text(
        "Keyword Stats 2026-12-01\n"
        "December 1, 2025 - November 30, 2026\n"
        "Keyword\tAvg. monthly searches\tCompetition (indexed value)\tTop of page bid (low range)\n"
        "nội soi dạ dày\t1K – 10K\t42\t0.5\n"
        "khám tổng quát\t100 - 1K\t30\t1.2\n",
        encoding="utf-16",
    )
    recs = _load_keyword_csv_records(gkp_file)
    assert len(recs) == 2
    by_kw = {r.normalized_keyword: r for r in recs}
    assert by_kw["nội soi dạ dày"].search_volume == 5500
    assert by_kw["nội soi dạ dày"].keyword_difficulty is None
    assert by_kw["khám tổng quát"].search_volume == 550


def test_stage3_runs_free_with_autocomplete_gsc_and_csv(tmp_path: Path) -> None:
    csv_file = tmp_path / "kw_planner.csv"
    csv_file.write_text(
        "keyword,search_volume,kd,cpc\n"
        "khám tổng quát giá bao nhiêu,1800,28,0.45\n",
        encoding="utf-8",
    )
    runtime = _make_runtime(tmp_path, csv_fallback_path=str(csv_file))

    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        central_entity="Phòng khám Tomec",
        central_search_intent="Khám chữa bệnh",
        clusters=[
            TopicalCluster(
                cluster_id="c1",
                cluster_name="Khám tổng quát",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Khám tổng quát",
                seed_keywords=["khám tổng quát"],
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
            GSCQueryStat(query="gói khám sức khỏe tomec", impressions=600, clicks=40, avg_position=5.0)
        ],
    )
    write_json_artifact(inv, runtime.artifact_path(ARTIFACT_INVENTORY))

    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = [
        "khám tổng quát",
        ["khám tổng quát giá bao nhiêu", "khám tổng quát có cần nhịn ăn"],
    ]

    with patch("httpx.Client.get", return_value=fake_resp):
        artifact = run_stage3_keyword_research(runtime)

    by_kw = {k.normalized_keyword: k for k in artifact.keywords}
    assert "khám tổng quát giá bao nhiêu" in by_kw
    assert by_kw["khám tổng quát giá bao nhiêu"].search_volume == 1800
    assert by_kw["khám tổng quát giá bao nhiêu"].source == "API"
    assert "khám tổng quát có cần nhịn ăn" in by_kw
    assert by_kw["khám tổng quát có cần nhịn ăn"].source == "AUTOCOMPLETE"
    assert "gói khám sức khỏe tomec" in by_kw
    assert by_kw["gói khám sức khỏe tomec"].source == "GSC"


def test_stage4_falls_back_to_option_b_embedding_when_no_serper(tmp_path: Path) -> None:
    fake_ai = MagicMock()
    # Two near-identical vectors for "khám tổng quát" variants, orthogonal vector for "nội soi"
    fake_ai.embed_texts.return_value = [
        [1.0, 0.0, 0.0],
        [0.98, 0.19, 0.0],
        [0.0, 0.0, 1.0],
    ]

    def _fake_structured(**kwargs: Any) -> tuple[IntentClassificationBatch, Any]:
        return (
            IntentClassificationBatch(
                items=[
                    IntentClassificationItem(
                        group_id="grp_001",
                        search_intent="COMMERCIAL",
                        page_type="SERVICE_PRODUCT_PAGE",
                    ),
                    IntentClassificationItem(
                        group_id="grp_002",
                        search_intent="INFORMATIONAL",
                        page_type="BLOG_GUIDE",
                    ),
                ]
            ),
            SimpleNamespace(),
        )

    fake_ai.call_structured_with_usage.side_effect = _fake_structured
    runtime = _make_runtime(tmp_path, serper_api_key="", ai_router=fake_ai)

    master = MasterKeywordsArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        keywords=[
            MasterKeywordRecord(
                keyword="khám tổng quát",
                normalized_keyword="khám tổng quát",
                source="GSC",
                search_volume=500,
            ),
            MasterKeywordRecord(
                keyword="gói khám tổng quát",
                normalized_keyword="gói khám tổng quát",
                source="AUTOCOMPLETE",
                search_volume=0,
            ),
            MasterKeywordRecord(
                keyword="nội soi dạ dày",
                normalized_keyword="nội soi dạ dày",
                source="GSC",
                search_volume=300,
            ),
        ],
    )
    write_json_artifact(master, runtime.artifact_path(ARTIFACT_MASTER_KEYWORDS))

    groups_artifact = run_stage4_serp_clustering(runtime)
    assert groups_artifact.clustering_method == "embedding_semantic"
    assert len(groups_artifact.groups) == 2
    assert groups_artifact.groups[0].main_keyword == "khám tổng quát"
    assert groups_artifact.groups[0].secondary_keywords == ["gói khám tổng quát"]
    assert groups_artifact.groups[1].main_keyword == "nội soi dạ dày"


def test_stage4_resumes_completed_intent_batches_and_invalidates_changed_inputs(tmp_path: Path) -> None:
    fake_ai = MagicMock()
    fake_ai.embed_texts.return_value = [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]
    interrupted = False

    def classify(**kwargs):
        nonlocal interrupted
        if fake_ai.call_structured_with_usage.call_count == 2 and not interrupted:
            interrupted = True
            raise TokenBudgetExceededError("test interruption")
        gid = re.search(r'"group_id":\s*"([^"]+)"', kwargs["user_prompt"]).group(1)
        return IntentClassificationBatch(items=[IntentClassificationItem(
            group_id=gid, search_intent="COMMERCIAL", page_type="SERVICE_PRODUCT_PAGE",
        )]), SimpleNamespace()

    fake_ai.call_structured_with_usage.side_effect = classify
    runtime = _make_runtime(tmp_path, ai_router=fake_ai)
    master = MasterKeywordsArtifact(project_id=runtime.project.id, project_slug=runtime.project.slug,
        keywords=[MasterKeywordRecord(keyword=kw, normalized_keyword=kw, source="GSC", search_volume=100-i)
                  for i, kw in enumerate(["topic alpha", "topic beta", "topic gamma"])])
    write_json_artifact(master, runtime.artifact_path(ARTIFACT_MASTER_KEYWORDS))
    with pytest.raises(TokenBudgetExceededError):
        run_stage4_serp_clustering(runtime, llm_batch_size=1)
    checkpoint_path = runtime.artifact_path(".stage4_intent_checkpoint.json")
    assert len(json.loads(checkpoint_path.read_text(encoding="utf-8"))["batches"]) == 1
    assert not runtime.artifact_path("04_keyword_groups.json").exists()

    # A new runtime after a retry loads successful batches from disk.
    fresh = StrategyRuntime(settings=runtime.settings, project=runtime.project,
        project_service=runtime.project_service, ai_router=fake_ai, connector_factory=runtime.connector_factory)
    result = run_stage4_serp_clustering(fresh, llm_batch_size=1)
    assert len(result.groups) == 3
    assert all(g.search_intent == "COMMERCIAL" for g in result.groups)
    assert fake_ai.call_structured_with_usage.call_count == 4
    run_stage4_serp_clustering(fresh, llm_batch_size=1)
    assert fake_ai.call_structured_with_usage.call_count == 4

    master.keywords[-1].keyword = "changed gamma"
    write_json_artifact(master, runtime.artifact_path(ARTIFACT_MASTER_KEYWORDS))
    run_stage4_serp_clustering(fresh, llm_batch_size=1)
    assert fake_ai.call_structured_with_usage.call_count == 5

    # A foreign checkpoint must never be accepted, even if its prompts match.
    saved = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    saved["project_id"] = "another-project"
    checkpoint_path.write_text(json.dumps(saved), encoding="utf-8")
    run_stage4_serp_clustering(fresh, llm_batch_size=1)
    assert fake_ai.call_structured_with_usage.call_count == 8


def test_stage4_uses_serper_when_configured(tmp_path: Path) -> None:
    fake_ai = MagicMock()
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
        SimpleNamespace(),
    )
    runtime = _make_runtime(tmp_path, serper_api_key="srp_live_key", ai_router=fake_ai)

    master = MasterKeywordsArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        keywords=[
            MasterKeywordRecord(
                keyword="khám tổng quát",
                normalized_keyword="khám tổng quát",
                source="GSC",
                search_volume=500,
            ),
            MasterKeywordRecord(
                keyword="giá khám tổng quát",
                normalized_keyword="giá khám tổng quát",
                source="AUTOCOMPLETE",
                search_volume=100,
            ),
        ],
    )
    write_json_artifact(master, runtime.artifact_path(ARTIFACT_MASTER_KEYWORDS))

    shared_serp_payload = {
        "organic": [
            {"position": 1, "title": "A", "link": "https://a.vn/1", "snippet": "..."},
            {"position": 2, "title": "B", "link": "https://b.vn/2", "snippet": "..."},
            {"position": 3, "title": "C", "link": "https://c.vn/3", "snippet": "..."},
        ],
        "peopleAlsoAsk": [],
    }
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = shared_serp_payload

    with patch("httpx.Client.post", return_value=fake_resp):
        groups_artifact = run_stage4_serp_clustering(runtime, overlap_threshold=3)

    assert groups_artifact.clustering_method == "serp_overlap_serper"
    assert len(groups_artifact.groups) == 1
    assert groups_artifact.groups[0].main_keyword == "khám tổng quát"
    assert groups_artifact.groups[0].secondary_keywords == ["giá khám tổng quát"]
    fake_ai.embed_texts.assert_not_called()


def test_stage7_runs_gracefully_without_serp_credentials(tmp_path: Path) -> None:
    fake_ai = MagicMock()
    fake_ai.embed_texts.return_value = [[1.0, 0.0]]
    fake_ai.call_structured_with_usage.return_value = (
        ContentBriefLLMResponse(
            recommended_title_options=["Khám tổng quát Tomec 2026"],
            recommended_meta_description="Hướng dẫn khám tổng quát chi tiết.",
            target_word_count_range=(1400, 1800),
            heading_outline=[
                HeadingOutlineItem(level="H2", text="Khám tổng quát gồm những gì?", key_points=["Xét nghiệm"])
            ],
            required_entities=["khám tổng quát"],
            paa_questions_to_answer=["Khám tổng quát mất bao lâu?"],
            ai_overview_insights="Tóm tắt quy trình khám.",
            information_gain_angles=["Quy trình thực tế tại Tomec."],
            kb_references=[],
            schema_markup_types=["Article", "FAQPage"],
        ),
        SimpleNamespace(),
    )
    runtime = _make_runtime(tmp_path, serper_api_key="", ai_router=fake_ai)

    roadmap = RoadmapArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://tomec.vn",
        nodes=[
            RoadmapNode(
                node_id="node_001",
                cluster_id="c1",
                role="PILLAR",
                section="CORE",
                main_keyword="khám tổng quát",
                secondary_keywords=["gói khám tổng quát"],
                search_intent="COMMERCIAL",
                page_type="SERVICE_PRODUCT_PAGE",
                target_url="https://tomec.vn/kham-tong-quat/",
                action_tag="NEW",
                priority_score=90.0,
                sprint_week=1,
            )
        ],
    )
    write_json_artifact(roadmap, runtime.artifact_path(ARTIFACT_ROADMAP_JSON))

    fake_suggest = MagicMock()
    fake_suggest.raise_for_status.return_value = None
    fake_suggest.json.return_value = [
        "khám tổng quát",
        ["khám tổng quát cần nhịn ăn bao lâu"],
    ]

    with patch("httpx.Client.get", return_value=fake_suggest):
        briefs = run_stage7_content_brief(runtime, node_id="node_001")

    assert len(briefs) == 1
    assert briefs[0].competitor_snapshots == []
    assert fake_ai.call_structured_with_usage.call_args.kwargs["enable_search"] is False
    assert "khám tổng quát cần nhịn ăn bao lâu" in briefs[0].paa_questions_to_answer


def test_cluster_keywords_by_embeddings_deterministic() -> None:
    kws = [
        MasterKeywordRecord(keyword="a1", normalized_keyword="a1", search_volume=100),
        MasterKeywordRecord(keyword="a2", normalized_keyword="a2", search_volume=50),
        MasterKeywordRecord(keyword="b1", normalized_keyword="b1", search_volume=200),
    ]
    vecs = [[1.0, 0.0], [0.95, 0.31], [0.0, 1.0]]
    clusters = cluster_keywords_by_embeddings(kws, vecs, similarity_threshold=0.82)
    assert len(clusters) == 2
    assert [r.keyword for r in clusters[0]] == ["b1"]
    assert [r.keyword for r in clusters[1]] == ["a1", "a2"]
