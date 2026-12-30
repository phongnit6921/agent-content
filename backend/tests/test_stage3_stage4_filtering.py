"""Unit tests for Stage 3 3-layer + AI keyword filtering and Stage 4 Serper quota hybrid fallback."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx

from src.clients.dataforseo_client import DataForSEOConnector, SerperQuotaExhaustedError
from src.clients.factory import ConnectorFactory
from src.core.config import Settings
from src.core.database import DatabaseManager
from src.core.project_service import ProjectService
from src.models.inventory import GSCQueryStat, InventoryArtifact
from src.models.keywords import (
    IntentClassificationBatch,
    IntentClassificationItem,
    KeywordRelevanceFilterBatch,
    MasterKeywordRecord,
    MasterKeywordsArtifact,
)
from src.models.project import ProjectConnectorUpsert, ProjectCreate
from src.models.topical_map import TopicalCluster, TopicalMapDraft
from src.stages.stage3_keyword_research import run_stage3_keyword_research
from src.stages.stage4_serp_clustering import (
    merge_singleton_clusters_hybrid,
    run_stage4_serp_clustering,
)
from src.stages.strategy_common import (
    ARTIFACT_INVENTORY,
    ARTIFACT_MASTER_KEYWORDS,
    ARTIFACT_TOPICAL_MAP_DRAFT,
    StrategyRuntime,
)
from src.utils.exporters import write_json_artifact
from src.utils.text_norm import is_low_quality_keyword_noise, matches_negative_scope


def _make_runtime(
    tmp_path: Path,
    *,
    serper_api_key: str = "",
    ai_router: object | None = None,
    negative_scope: list[str] | None = None,
    stage3_max_keywords: int = 2000,
) -> StrategyRuntime:
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    settings = Settings(
        repo_root=tmp_path,
        DATAFORSEO_LOGIN="",
        DATAFORSEO_PASSWORD="",
        SERPER_API_KEY=serper_api_key,
        STAGE3_MAX_KEYWORDS=stage3_max_keywords,
    )
    db = DatabaseManager(settings.database_path)
    db.init_db()
    ps = ProjectService(db=db, settings=settings)
    proj = ps.create_project(
        ProjectCreate(
            name="BTEC Test",
            slug="btec-test",
            domain="https://btec.fpt.edu.vn",
            language="vi",
            country_code="VN",
            location_code=2704,
        )
    )
    import yaml

    sc_path = ps.project_workspace_dir(proj.slug) / "source_context.yaml"
    sc_data = yaml.safe_load(sc_path.read_text(encoding="utf-8"))
    sc_data["core_products_services"] = [
        "Cao đẳng Anh Quốc ngành Công nghệ thông tin",
        "Nội dung hỗ trợ học tập và giải bài tập THPT",
    ]
    sc_data["negative_scope"] = negative_scope or ["fpt polytechnic", "y dược"]
    sc_path.write_text(yaml.safe_dump(sc_data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    if serper_api_key:
        ps.upsert_connector_config(
            proj.id,
            "dataforseo",
            ProjectConnectorUpsert(
                mode="direct_api",
                credentials={"serper_api_key": serper_api_key},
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


def test_layer1_noise_and_negative_scope_resilience() -> None:
    for junk in ("hà nội", "h", "ảnh", "có", "hình ảnh", "đáp án", "tập hóa", "dđạo hàm", "h v", "12345"):
        blocked, _reason = is_low_quality_keyword_noise(junk)
        assert blocked is True, f"Expected noise filter to drop {junk!r}"

    for clean in (
        "học phí btec fpt 2026",
        "btec fpt hà nội",
        "công thức đạo hàm toán 12",
        "khối d01 gồm những ngành nào",
    ):
        blocked, _reason = is_low_quality_keyword_noise(clean)
        assert blocked is False, f"Expected noise filter to keep {clean!r}"

    # Short brand tokens are preserved when allowlisted
    assert is_low_quality_keyword_noise("it", allowed_short_tokens={"it", "btec"})[0] is False

    # Long prose rules in negative_scope should not break substring matching, while concise terms still match
    neg = [
        "fpt polytechnic",
        "y dược",
        "Nội dung cam kết tuyệt đối 100 phần trăm có việc làm không căn cứ",
    ]
    assert matches_negative_scope("trường cao đẳng fpt polytechnic", neg) is True
    assert matches_negative_scope("học phí btec fpt", neg) is False
    assert matches_negative_scope("ngành y dược có nên học không", neg) is True


def test_stage3_three_layer_and_ai_filter_with_cap(tmp_path: Path) -> None:
    fake_ai = MagicMock()

    def _fake_ai_filter(**kwargs):
        # Drop any candidate mentioning "đạo hamg" (typo) or "giá vàng" (off-topic)
        user_prompt = kwargs["user_prompt"]
        import json
        # Extract JSON array from prompt
        start = user_prompt.index("[{")
        items = json.loads(user_prompt[start:].strip())
        drop_ids = [
            it["id"]
            for it in items
            if "đạo hamg" in it["kw"].lower() or "giá vàng" in it["kw"].lower()
        ]
        return KeywordRelevanceFilterBatch(drop_ids=drop_ids), SimpleNamespace()

    fake_ai.call_structured_with_usage.side_effect = _fake_ai_filter
    runtime = _make_runtime(tmp_path, ai_router=fake_ai)

    draft = TopicalMapDraft(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://btec.fpt.edu.vn",
        central_entity="Cao đẳng Anh Quốc BTEC FPT",
        central_search_intent="Tuyển sinh và đào tạo cao đẳng quốc tế",
        clusters=[
            TopicalCluster(
                cluster_id="c1",
                cluster_name="Tuyển sinh & Học phí BTEC",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Tuyển sinh BTEC FPT",
                seed_keywords=["học phí btec fpt", "tuyển sinh btec fpt"],
                planned_subtopics=[],
            )
        ],
    )
    write_json_artifact(draft, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT))

    inv = InventoryArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain="https://btec.fpt.edu.vn",
        gsc_queries_summary=[
            GSCQueryStat(query="hà nội", impressions=500, clicks=0, avg_position=4.0),
            GSCQueryStat(query="h", impressions=300, clicks=0, avg_position=7.0),
            GSCQueryStat(query="ảnh", impressions=200, clicks=1, avg_position=10.0),
            GSCQueryStat(query="trường cao đẳng fpt polytechnic", impressions=900, clicks=5, avg_position=6.0),
            GSCQueryStat(query="đạo hamg", impressions=200, clicks=0, avg_position=5.0),
            GSCQueryStat(query="giá vàng hôm nay sjc", impressions=400, clicks=1, avg_position=8.0),
            GSCQueryStat(query="công thức đạo hàm", impressions=5000, clicks=400, avg_position=2.0),
            GSCQueryStat(query="bảng đạo hàm đầy đủ", impressions=3000, clicks=200, avg_position=3.0),
            GSCQueryStat(query="học lập trình btec fpt", impressions=600, clicks=50, avg_position=4.0),
            GSCQueryStat(query="xét tuyển học bạ btec", impressions=550, clicks=45, avg_position=3.0),
        ],
    )
    write_json_artifact(inv, runtime.artifact_path(ARTIFACT_INVENTORY))

    fake_suggest = MagicMock()
    fake_suggest.raise_for_status.return_value = None
    fake_suggest.json.return_value = ["học phí btec fpt", []]

    with patch("httpx.Client.get", return_value=fake_suggest):
        artifact = run_stage3_keyword_research(runtime, max_keywords=5, enable_ai_filter=True)

    kept = {k.normalized_keyword for k in artifact.keywords}
    assert len(artifact.keywords) <= 5
    # Seeds are always kept
    assert "học phí btec fpt" in kept
    assert "tuyển sinh btec fpt" in kept
    # Noise, negative_scope, typos & off-topic are all dropped
    for bad in ("hà nội", "h", "ảnh", "trường cao đẳng fpt polytechnic", "đạo hamg", "giá vàng hôm nay sjc"):
        assert bad not in kept
    # Clean THPT & BTEC queries survive
    assert "công thức đạo hàm" in kept
    assert artifact.filtered_negative_count >= 1
    assert artifact.filtered_noise_count >= 3
    assert artifact.filtered_irrelevant_count >= 2
    assert artifact.capped_count >= 1


def test_stage4_serper_quota_exhaustion_triggers_hybrid_embedding_fallback(tmp_path: Path) -> None:
    fake_ai = MagicMock()
    # Two SERP-less keywords have high embedding similarity -> clustered together instead of 2 singletons
    fake_ai.embed_texts.return_value = [
        [1.0, 0.0, 0.0],
        [0.97, 0.24, 0.0],
    ]

    def _fake_intent(**kwargs):
        import json
        prompt = kwargs["user_prompt"]
        start = prompt.index("[")
        groups = json.loads(prompt[start:].strip())
        return (
            IntentClassificationBatch(
                items=[
                    IntentClassificationItem(
                        group_id=g["group_id"],
                        search_intent="INFORMATIONAL",
                        page_type="BLOG_GUIDE",
                    )
                    for g in groups
                ]
            ),
            SimpleNamespace(),
        )

    fake_ai.call_structured_with_usage.side_effect = _fake_intent
    runtime = _make_runtime(tmp_path, serper_api_key="srp_test_key", ai_router=fake_ai)

    master = MasterKeywordsArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        keywords=[
            MasterKeywordRecord(keyword="công thức đạo hàm", normalized_keyword="công thức đạo hàm", source="GSC", search_volume=500),
            MasterKeywordRecord(keyword="bảng đạo hàm", normalized_keyword="bảng đạo hàm", source="GSC", search_volume=400),
            MasterKeywordRecord(keyword="học phí btec fpt", normalized_keyword="học phí btec fpt", source="SEED", search_volume=0),
            MasterKeywordRecord(keyword="chi phí học btec fpt", normalized_keyword="chi phí học btec fpt", source="SEED", search_volume=0),
        ],
    )
    write_json_artifact(master, runtime.artifact_path(ARTIFACT_MASTER_KEYWORDS))

    shared_serp = {
        "organic": [
            {"position": 1, "title": "A", "link": "https://a.vn/1", "snippet": "..."},
            {"position": 2, "title": "B", "link": "https://b.vn/2", "snippet": "..."},
            {"position": 3, "title": "C", "link": "https://c.vn/3", "snippet": "..."},
        ],
        "peopleAlsoAsk": [],
    }

    def _mock_post(url, headers=None, json=None, **kwargs):
        q = (json or {}).get("q", "")
        if "đạo hàm" in q:
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = shared_serp
            return resp
        # Simulate Serper HTTP 400 Not enough credits for subsequent keywords
        req = httpx.Request("POST", url)
        raw_resp = httpx.Response(400, text='{"message":"Not enough credits"}', request=req)
        err = httpx.HTTPStatusError("400 Bad Request", request=req, response=raw_resp)
        resp = MagicMock()
        resp.raise_for_status.side_effect = err
        return resp

    with patch("httpx.Client.post", side_effect=_mock_post):
        groups_artifact = run_stage4_serp_clustering(runtime, overlap_threshold=3, serp_batch_size=2)

    assert groups_artifact.clustering_method == "serp_overlap_serper_hybrid_embedding"
    # 2 SERP keywords merged into 1 group + 2 SERP-less keywords merged into 1 group = 2 groups total (NOT 3 singletons!)
    assert len(groups_artifact.groups) == 2


def test_stage4_hybrid_singleton_merge_rules_and_guards() -> None:
    def _rec(kw: str, vol: int = 0, urls: list[str] | None = None) -> MasterKeywordRecord:
        return MasterKeywordRecord(
            keyword=kw,
            normalized_keyword=kw.lower(),
            source="API" if vol > 0 else "SEED",
            search_volume=vol,
            volume_value=vol if vol > 0 else None,
            serp_top10_urls=urls or [],
        )

    # Existing multi-keyword cluster
    c_main = _rec(
        "khám sức khỏe theo thông tư 25",
        vol=500,
        urls=["https://a.vn/1", "https://b.vn/2", "https://c.vn/3"],
    )
    c_sec = _rec(
        "thông tư 25 khám sức khỏe định kỳ",
        vol=200,
        urls=["https://a.vn/1", "https://b.vn/2", "https://c.vn/3"],
    )

    # 1. Singleton with 2-URL overlap + cosine >= 0.84 -> merges into multi-cluster
    s_near = _rec(
        "giấy khám sức khỏe theo thông tư 25",
        vol=100,
        urls=["https://a.vn/1", "https://b.vn/2", "https://d.vn/4"],
    )
    # 2. Singleton with Vietnamese tone variant ("khoẻ" vs "khỏe") and 0 SERP overlap -> canonical match
    s_tone = _rec(
        "giấy khám sức khoẻ theo thông tư 25",
        vol=0,
        urls=["https://x.vn/9"],
    )
    # 3. Singleton with year variant ("2026") and 0 SERP overlap -> canonical match into multi-cluster
    s_year = _rec(
        "khám sức khỏe theo thông tư 25 2026",
        vol=0,
        urls=["https://y.vn/8"],
    )
    # 4. Guard: different non-year code ("a00" vs "a01") MUST NOT merge even at cosine 0.99
    s_a00 = _rec("khối a00 gồm những ngành nào", vol=300, urls=["https://e.vn/1"])
    s_a01 = _rec("khối a01 gồm những ngành nào", vol=250, urls=["https://f.vn/2"])

    # 5. Guard: conflicting intent ("là gì" vs "giá bao nhiêu") MUST NOT merge even at cosine 0.96
    s_info = _rec("nội soi dạ dày gây mê là gì", vol=150, urls=["https://g.vn/1"])
    s_price = _rec("nội soi dạ dày gây mê giá bao nhiêu", vol=180, urls=["https://h.vn/2"])

    vectors = {
        c_main.normalized_keyword: [1.0, 0.0, 0.0, 0.0],
        c_sec.normalized_keyword: [0.98, 0.2, 0.0, 0.0],
        s_near.normalized_keyword: [0.88, 0.47, 0.0, 0.0],  # cosine ~0.88 with c_main
        s_tone.normalized_keyword: [0.2, 0.98, 0.0, 0.0],   # low vector, but canonical matches s_near
        s_year.normalized_keyword: [0.1, 0.99, 0.0, 0.0],   # low vector, but canonical matches c_main
        s_a00.normalized_keyword: [0.0, 0.0, 1.0, 0.0],
        s_a01.normalized_keyword: [0.0, 0.0, 0.99, 0.14],   # cosine ~0.99, blocked by number guard
        s_info.normalized_keyword: [0.0, 0.0, 0.0, 1.0],
        s_price.normalized_keyword: [0.0, 0.0, 0.28, 0.96], # cosine 0.96, blocked by intent guard
    }

    clusters = [
        [c_main, c_sec],
        [s_near],
        [s_tone],
        [s_year],
        [s_a00],
        [s_a01],
        [s_info],
        [s_price],
    ]
    merged, merged_count = merge_singleton_clusters_hybrid(clusters, vectors)

    assert merged_count == 3
    # c_main group absorbed s_near + s_year + s_tone (via s_near attached? wait: s_tone checked before/after)
    # Verify exact grouping behavior:
    # - s_near, s_year merged into c_main cluster
    # - s_tone matches s_near (if already in c_main) -> also in c_main cluster
    # - s_a00, s_a01 remain separate singletons
    # - s_info, s_price remain separate singletons
    assert len(merged) == 5
    tt25_grp = next(g for g in merged if any("thông tư 25" in r.normalized_keyword for r in g))
    tt25_kws = {r.normalized_keyword for r in tt25_grp}
    assert s_near.normalized_keyword in tt25_kws
    assert s_year.normalized_keyword in tt25_kws
    assert s_tone.normalized_keyword in tt25_kws
    assert all(
        not ({s_a00.normalized_keyword, s_a01.normalized_keyword} <= {r.normalized_keyword for r in g})
        for g in merged
    )
    assert all(
        not ({s_info.normalized_keyword, s_price.normalized_keyword} <= {r.normalized_keyword for r in g})
        for g in merged
    )
