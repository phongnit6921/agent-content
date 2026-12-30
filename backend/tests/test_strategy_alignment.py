"""Regression coverage for URL conservation and strategy-aware manual article jobs."""
from __future__ import annotations
from pathlib import Path
import json
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from src.api.deps import build_container
from src.api.server import create_app
from src.core.job_strategy import plan_keyword_job
from src.core.strategy_reconciliation import load_context, reconcile_nodes, reconcile_workspace, build_url_coverage
from src.models.inventory import InventoryArtifact, InventoryURL, GSCQueryStat
from src.models.roadmap import RoadmapArtifact, RoadmapNode, TopicalMapMergedArtifact
from src.models.topical_map import TopicalMapDraft, TopicalCluster
from src.models.keywords import KeywordGroup, KeywordGroupsArtifact
from src.utils.exporters import write_json_artifact

DOMAIN = "https://clinic.example"

def live(slug: str, title: str, **kw):
    return InventoryURL(url=f"{DOMAIN}/{slug}/", slug=slug, title=title, h1=title, http_status=200, health_status="LIVE", **kw)

def seed(ws: Path, pid="p1"):
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "source_context.yaml").write_text(f"project_id: {pid}\ndomain: {DOMAIN}\nnegative_scope: [casino]\n", encoding="utf-8")
    draft = TopicalMapDraft(project_id=pid, project_slug="clinic", domain=DOMAIN, central_entity="Clinic", central_search_intent="Health",
        clusters=[TopicalCluster(cluster_id="jobs", cluster_name="Khám sức khỏe xin việc", section="CORE", pillar_type="COMMERCIAL_PILLAR",
            pillar_topic="Dịch vụ khám sức khỏe xin việc", seed_keywords=["khám sức khỏe xin việc"],
            planned_subtopics=["hồ sơ khám sức khỏe xin việc", "chi phí khám sức khỏe xin việc"]),
            TopicalCluster(cluster_id="eyes", cluster_name="Khám mắt", section="OUTER", pillar_type="GUIDE_PILLAR", pillar_topic="Khám mắt và thị lực")], checkpoint_approved=True)
    urls = [live("kham-suc-khoe-xin-viec", "Khám sức khỏe xin việc"),
        live("ho-so-kham-suc-khoe-xin-viec", "Hồ sơ khám sức khỏe xin việc"),
        live("chu-de-rieng-biet", "Thiên văn vũ trụ"), live("gioi-thieu", "Giới thiệu phòng khám"),
        live("casino", "Casino"), InventoryURL(url=DOMAIN+"/old/", slug="old", http_status=404, health_status="NOT_FOUND")]
    urls[0].top_gsc_queries = [GSCQueryStat(query="khám sức khỏe xin việc ở đâu", impressions=50, clicks=5, position=8),
                              GSCQueryStat(query="casino", impressions=100, clicks=20, position=1)]
    inv = InventoryArtifact(project_id=pid, project_slug="clinic", domain=DOMAIN, urls=urls)
    node = RoadmapNode(node_id="pillar", cluster_id="jobs", role="PILLAR", section="CORE", main_keyword="khám sức khỏe xin việc",
        secondary_keywords=["khám sức khỏe đi làm"], search_intent="COMMERCIAL", page_type="SERVICE_PRODUCT_PAGE",
        target_url=urls[0].url, action_tag="KEEP")
    planned = RoadmapNode(node_id="future", cluster_id="jobs", role="SUPPORTING", section="CORE", main_keyword="chi phí khám sức khỏe xin việc",
        target_url=DOMAIN+"/chi-phi/", action_tag="NEW")
    roadmap = RoadmapArtifact(project_id=pid, project_slug="clinic", domain=DOMAIN, nodes=[node, planned], checkpoint_approved=True)
    groups = KeywordGroupsArtifact(project_id=pid, project_slug="clinic", groups=[KeywordGroup(group_id="g1", main_keyword="khám sức khỏe xin việc",
        secondary_keywords=["khám sức khỏe đi làm"], search_intent="COMMERCIAL", page_type="SERVICE_PRODUCT_PAGE")])
    for filename, value in [("01_inventory.json", inv), ("02_topical_map_draft.json", draft), ("04_keyword_groups.json", groups),
        ("05_topical_map_merged.json", TopicalMapMergedArtifact(project_id=pid, project_slug="clinic", domain=DOMAIN, nodes=roadmap.nodes)),
        ("06_roadmap_and_links.json", roadmap)]:
        write_json_artifact(value, ws / filename)
    return inv, draft, roadmap


def test_all_inventory_urls_have_one_status_and_reconcile_is_idempotent(tmp_path):
    inv, draft, roadmap = seed(tmp_path)
    ctx, _, _, _ = load_context(tmp_path, "p1", DOMAIN)
    nodes, coverage = reconcile_nodes(inv, draft, roadmap.nodes, ctx)
    assert len(coverage.entries) == len(inv.urls) == coverage.counts["TOTAL"]
    assert sum(v for k, v in coverage.counts.items() if k != "TOTAL") == len(inv.urls)
    by_url = {e.url: e for e in coverage.entries}
    assert by_url[DOMAIN+"/chu-de-rieng-biet/"].status == "UNCLASSIFIED"
    assert by_url[DOMAIN+"/chu-de-rieng-biet/"].suggested_cluster_id is None
    assert by_url[DOMAIN+"/gioi-thieu/"].status == "STRUCTURAL"
    assert by_url[DOMAIN+"/casino/"].status == "OUT_OF_SCOPE"
    assert by_url[DOMAIN+"/old/"].status == "UNHEALTHY"
    assert by_url[DOMAIN+"/ho-so-kham-suc-khoe-xin-viec/"].status == "MAPPED"
    added = [n for n in nodes if n.node_id.startswith("url_")]
    assert len(added) == 1 and added[0].action_tag == "KEEP" and added[0].sprint_week is None
    coverage1 = reconcile_workspace(tmp_path, "p1", DOMAIN)
    coverage2 = reconcile_workspace(tmp_path, "p1", DOMAIN)
    rm = json.loads((tmp_path/"06_roadmap_and_links.json").read_text(encoding="utf-8"))
    assert len(rm["nodes"]) == len(nodes)
    assert coverage1.counts == coverage2.counts
    assert (tmp_path/"06_roadmap_export.csv").is_file()


def test_new_keyword_reuses_live_article_and_inherits_group_intent_and_live_links(tmp_path):
    seed(tmp_path)
    plan = plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="khám sức khỏe xin việc")
    assert plan.decision == "READY" and plan.effective_action == "REFRESH"
    assert plan.node.target_url == DOMAIN+"/kham-suc-khoe-xin-viec/"
    assert plan.node.page_type == "SERVICE_PRODUCT_PAGE" and plan.node.search_intent == "COMMERCIAL"
    assert "khám sức khỏe đi làm" in plan.node.secondary_keywords
    assert "casino" not in plan.node.secondary_keywords
    links = [l.target_url for l in plan.node.internal_links_out]
    assert DOMAIN+"/ho-so-kham-suc-khoe-xin-viec/" in links
    assert DOMAIN+"/chi-phi/" not in links
    assert plan.node.target_url not in links


def test_ambiguous_duplicate_never_automerges(tmp_path):
    inv, _, _ = seed(tmp_path)
    inv.urls.append(live("kham-xin-viec-khac", "Khám sức khỏe xin việc"))
    write_json_artifact(inv, tmp_path/"01_inventory.json")
    plan = plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="khám sức khỏe xin việc")
    assert plan.decision == "NEEDS_REVIEW" and plan.node is None
    chosen = plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="khám sức khỏe xin việc", action_tag="REFRESH", target_url=inv.urls[0].url)
    assert chosen.decision == "READY" and chosen.effective_action == "REFRESH"


@pytest.mark.parametrize("action,target,sources", [
    ("REFRESH", DOMAIN+"/old/", []), ("REFRESH", "https://other.example/article/", []),
    ("REFRESH", DOMAIN+"/gioi-thieu/", []), ("MERGE", DOMAIN+"/kham-suc-khoe-xin-viec/", []),
    ("MERGE", DOMAIN+"/kham-suc-khoe-xin-viec/", [DOMAIN+"/gioi-thieu/"]),
    ("MERGE", DOMAIN+"/kham-suc-khoe-xin-viec/", [DOMAIN+"/kham-suc-khoe-xin-viec/"]),
    ("MERGE", DOMAIN+"/kham-suc-khoe-xin-viec/", ["https://other.example/article/"]),
])
def test_invalid_refresh_and_merge_are_blocked(tmp_path, action, target, sources):
    seed(tmp_path)
    assert plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="khám sức khỏe xin việc", action_tag=action, target_url=target, cannibal_urls=sources).decision == "BLOCKED"


def test_explicit_merge_excludes_source_urls_from_link_plan(tmp_path):
    seed(tmp_path)
    source = DOMAIN+"/ho-so-kham-suc-khoe-xin-viec/"
    plan = plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="khám sức khỏe xin việc", action_tag="MERGE",
        target_url=DOMAIN+"/kham-suc-khoe-xin-viec/", cannibal_urls=[source, source])
    assert plan.decision == "READY" and plan.node.cannibal_urls == [source]
    assert all(l.target_url != source for l in plan.node.internal_links_out)


def test_scope_missing_strategy_and_foreign_artifacts_fail_closed(tmp_path):
    assert plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="test").decision == "BLOCKED"
    inv, _, _ = seed(tmp_path)
    assert plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="casino online").decision == "BLOCKED"
    inv.project_id = "foreign-project"
    write_json_artifact(inv, tmp_path/"01_inventory.json")
    plan = plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="khám sức khỏe xin việc")
    assert plan.decision == "BLOCKED" and "không thuộc" in " ".join(plan.messages)


def test_unknown_topic_requires_an_explicit_cluster(tmp_path):
    seed(tmp_path)
    plan = plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="Thiết bị quang học mới")
    assert plan.decision == "NEEDS_REVIEW"
    chosen = plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="Thiết bị quang học mới", cluster_id="eyes")
    assert chosen.decision == "READY" and chosen.node.cluster_id == "eyes"


@pytest.fixture()
def api_client(isolated_env):
    settings, db, _ = isolated_env
    db.dispose()
    container = build_container(settings=settings)
    with TestClient(create_app(container=container)) as client:
        yield client, container
    container.close()


def test_api_preflight_create_revalidates_and_persists_prepared_context(api_client):
    client, container = api_client
    pid = client.post("/api/projects", json={"name":"Clinic", "slug":"clinic", "domain":DOMAIN}).json()["project"]["id"]
    ws = container.project_service.project_workspace_dir("clinic")
    inv, _, _ = seed(ws, pid)
    payload = {"project_id":pid, "items":[{"main_keyword":"khám sức khỏe xin việc", "action_tag":"NEW"}], "auto_process":False}
    before = (ws/"06_roadmap_and_links.json").read_bytes()
    pre = client.post("/api/jobs/preflight", json=payload)
    assert pre.status_code == 200 and pre.json()["effective_action"] == "REFRESH"
    assert (ws/"06_roadmap_and_links.json").read_bytes() == before  # preview is read-only
    # Inventory can change between preview and create: never trust the old browser preview.
    inv.urls.append(live("another", "Khám sức khỏe xin việc"))
    write_json_artifact(inv, ws/"01_inventory.json")
    assert client.post("/api/jobs/create", json=payload).status_code == 409
    inv.urls.pop()
    write_json_artifact(inv, ws/"01_inventory.json")
    created = client.post("/api/jobs/create", json=payload)
    assert created.status_code == 201, created.text
    job = created.json()["created_jobs"][0]
    assert job["metadata"]["prepared_node"]["action_tag"] == "REFRESH"
    assert job["metadata"]["prepared_node"]["secondary_keywords"]
    assert job["metadata"]["strategy_alignment"]["decision"] == "READY"
    duplicate = client.post("/api/jobs/create", json=payload)
    assert not duplicate.json()["created_jobs"] and duplicate.json()["skipped_duplicates"]
    cov = client.get(f"/api/projects/{pid}/topical-map").json()["url_coverage"]
    assert cov["counts"]["TOTAL"] == len(inv.urls)
    sync = client.post(f"/api/projects/{pid}/strategy/url-coverage/reconcile")
    assert sync.status_code == 200
    classify = client.put(f"/api/projects/{pid}/strategy/url-coverage/classify", json={"url": DOMAIN+"/chu-de-rieng-biet/", "cluster_id":"eyes"})
    assert classify.status_code == 200, classify.text
    entry = next(e for e in classify.json()["entries"] if e["url"] == DOMAIN+"/chu-de-rieng-biet/")
    assert entry["status"] == "MAPPED" and entry["cluster_id"] == "eyes"
    protected = client.put(f"/api/projects/{pid}/strategy/url-coverage/classify", json={"url":DOMAIN+"/gioi-thieu/", "cluster_id":"eyes"})
    assert protected.status_code == 409
    other = client.post("/api/projects", json={"name":"Other", "slug":"other", "domain":"https://other.example"}).json()["project"]["id"]
    assert client.put(f"/api/projects/{other}/strategy/url-coverage/classify", json={"url":inv.urls[0].url,"cluster_id":"jobs"}).status_code == 409


def test_stage2_includes_every_url_across_bounded_batches(isolated_env):
    from unittest.mock import MagicMock
    from src.models.project import ProjectCreate
    from src.models.topical_map import TopicalMapLLMResponse
    from src.stages.strategy_common import StrategyRuntime
    from src.stages.stage2_topical_map import run_stage2_topical_map
    settings, _, service = isolated_env
    p = service.create_project(ProjectCreate(name="Clinic", slug="clinic", domain=DOMAIN))
    ws = service.project_workspace_dir(p.slug)
    inv, draft, _ = seed(ws, p.id)
    inv.urls = [live(f"page-{i:04d}", f"Unique-{i:04d} " + "nội dung mô tả chi tiết " * 8) for i in range(200)]
    write_json_artifact(inv, ws/"01_inventory.json")
    router = MagicMock()
    router.resolve_task.return_value = SimpleNamespace(provider="codex", model="test-model")
    router.call_structured_with_usage.return_value = (TopicalMapLLMResponse(central_entity="Clinic", central_search_intent="Health", clusters=draft.clusters), SimpleNamespace(provider="codex", model="test-model"))
    runtime = StrategyRuntime(settings=settings, project=p, project_service=service, ai_router=router, connector_factory=MagicMock())
    result = run_stage2_topical_map(runtime)
    prompts = [c.kwargs["user_prompt"] for c in router.call_structured_with_usage.call_args_list]
    assert len(prompts) > 1
    assert max(map(len, prompts)) < 26000
    for i in range(200):
        assert sum(f"/page-{i:04d}/" in prompt for prompt in prompts) == 1
    assert len(result.clusters) == len(draft.clusters)  # repeated batches do not duplicate clusters


def test_prepared_job_context_reaches_stage7_brief_without_losing_links_or_keywords(isolated_env, monkeypatch):
    from unittest.mock import MagicMock
    from src.models.project import ProjectCreate
    from src.models.brief import ContentBriefLLMResponse
    from src.clients.factory import ConnectorFactory
    from src.clients.dataforseo_client import DataForSEOConnector
    from src.stages.strategy_common import StrategyRuntime
    from src.stages.stage7_content_brief import run_stage7_content_brief
    settings, _, service = isolated_env
    p = service.create_project(ProjectCreate(name="Clinic", slug="clinic", domain=DOMAIN))
    ws = service.project_workspace_dir(p.slug)
    seed(ws, p.id)
    plan = plan_keyword_job(ws, p.id, DOMAIN, main_keyword="khám sức khỏe xin việc")
    router = MagicMock()
    router.call_structured_with_usage.return_value = (ContentBriefLLMResponse(recommended_title_options=["Khám sức khỏe xin việc"]), None)
    monkeypatch.setattr(DataForSEOConnector, "active_serp_provider", lambda self: "none")
    monkeypatch.setattr(DataForSEOConnector, "get_autocomplete_ideas", lambda *args, **kwargs: [])
    monkeypatch.setattr("src.stages.stage7_content_brief._load_isolated_kb_chunks", lambda *args: [])
    runtime = StrategyRuntime(settings=settings, project=p, project_service=service, ai_router=router, connector_factory=ConnectorFactory(settings, project_service=service))
    briefs = run_stage7_content_brief(runtime, prepared_nodes=[plan.node])
    assert len(briefs) == 1
    brief = briefs[0]
    assert brief.action_tag == "REFRESH" and brief.page_type == "SERVICE_PRODUCT_PAGE"
    assert brief.secondary_keywords == plan.node.secondary_keywords
    assert brief.internal_links_to_insert == [l.model_dump(mode="json") for l in plan.node.internal_links_out]
    assert json.loads((ws/"07_briefs/kham-suc-khoe-xin-viec_brief.json").read_text(encoding="utf-8"))["node_id"] == plan.node.node_id


def test_generic_service_phrase_does_not_block_different_customer_intent(tmp_path):
    inv, _, _ = seed(tmp_path)
    inv.urls = [live("dich-vu-tai-cong-ty", "Dịch vụ tại công ty")]
    write_json_artifact(inv, tmp_path/"01_inventory.json")
    plan = plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="dịch vụ xin việc", cluster_id="jobs")
    assert plan.decision == "READY" and plan.effective_action == "NEW"
    assert not plan.candidates
    from src.core.strategy_reconciliation import topic_score
    assert topic_score("gói bảo dưỡng định kỳ tại hà nội", "gói bảo dưỡng không định kỳ tại hà nội") < 0.90


def test_exact_topic_reuses_existing_article(tmp_path):
    inv, _, _ = seed(tmp_path)
    inv.urls = [live("kham-suc-khoe-xin-viec", "Khám sức khỏe xin việc")]
    write_json_artifact(inv, tmp_path/"01_inventory.json")
    plan = plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="khám sức khỏe xin việc")
    assert plan.decision == "READY" and plan.effective_action == "REFRESH"
    assert plan.node.target_url == inv.urls[0].url


def test_incremental_keywords_preserve_metrics_and_exclude_other_pages_and_negative_scope(tmp_path):
    from src.core.keyword_supplement import supplement_keywords
    from src.core.job_strategy import commit_plan_node
    from src.models.connectors import KeywordRecord
    from src.models.keywords import MasterKeywordsArtifact, MasterKeywordRecord
    inv, _, _ = seed(tmp_path)
    master = MasterKeywordsArtifact(project_id="p1", project_slug="clinic", keywords=[MasterKeywordRecord(keyword="measured", normalized_keyword="measured", search_volume=120, source="API")])
    write_json_artifact(master, tmp_path/"03_master_keywords.json")
    plan = plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="quy trình khám sức khỏe xin việc", cluster_id="jobs", differentiation_reason="Bài riêng giải thích quy trình thay vì trang dịch vụ khám tổng thể.")
    assert plan.decision == "READY"
    commit_plan_node(plan, tmp_path, DOMAIN)
    plan.node.secondary_keywords = []
    runtime = SimpleNamespace(workspace_dir=tmp_path, project=SimpleNamespace(id="p1", slug="clinic"))
    connector = SimpleNamespace(active_keyword_provider=lambda: "autocomplete")
    ctx, _, _, _ = load_context(tmp_path, "p1", DOMAIN)
    evidence = supplement_keywords(runtime, plan.node, connector, ctx, autocomplete=[
        KeywordRecord(keyword="quy trình khám sức khỏe xin việc cần chuẩn bị gì"),
        KeywordRecord(keyword="chi phí khám sức khỏe xin việc"),  # already owned by the future page
        KeywordRecord(keyword="quy trình khám sức khỏe xin việc casino")])
    assert plan.node.secondary_keywords == ["quy trình khám sức khỏe xin việc cần chuẩn bị gì"]
    assert evidence["added_keywords"][0]["source"] == "AUTOCOMPLETE"
    updated = MasterKeywordsArtifact.model_validate_json((tmp_path/"03_master_keywords.json").read_text(encoding="utf-8"))
    assert updated.keywords[0].volume_value == 120
    suggestion = next(k for k in updated.keywords if k.keyword == plan.node.secondary_keywords[0])
    assert suggestion.volume_value is None and suggestion.metric_type == "UNMEASURED"
    groups = KeywordGroupsArtifact.model_validate_json((tmp_path/"04_keyword_groups.json").read_text(encoding="utf-8"))
    group = next(g for g in groups.groups if g.group_id == plan.node.keyword_group_id)
    assert group.grouping_method == "manual_strategy_alignment"
    assert suggestion.keyword in group.secondary_keywords


def test_explicit_refresh_of_an_unmapped_duplicate_gets_its_own_node_identity(tmp_path):
    from src.core.job_strategy import commit_plan_node
    inv, _, _ = seed(tmp_path)
    inv.urls.append(live("duplicate", "Khám sức khỏe xin việc"))
    write_json_artifact(inv, tmp_path/"01_inventory.json")
    plan = plan_keyword_job(tmp_path, "p1", DOMAIN, main_keyword="khám sức khỏe xin việc", action_tag="REFRESH", target_url=DOMAIN+"/duplicate/")
    assert plan.decision == "READY" and plan.node.node_id != "pillar"
    commit_plan_node(plan, tmp_path, DOMAIN)
    rm = RoadmapArtifact.model_validate_json((tmp_path/"06_roadmap_and_links.json").read_text(encoding="utf-8"))
    assert any(n.target_url == DOMAIN+"/duplicate/" for n in rm.nodes)
    assert next(n for n in rm.nodes if n.node_id == "pillar").target_url == DOMAIN+"/kham-suc-khoe-xin-viec/"


def test_idf_cluster_matcher_disambiguates_shared_templates_and_keeps_unrelated_unclassified(tmp_path):
    """Clusters sharing generic template terms ('mức lương ngành', 'chương trình đào tạo') should route by domain identity."""
    draft = TopicalMapDraft(
        project_id="p2",
        project_slug="edu",
        domain=DOMAIN,
        central_entity="Cao đẳng Quốc tế",
        central_search_intent="Tuyển sinh",
        clusters=[
            TopicalCluster(
                cluster_id="c_logistics",
                cluster_name="Cao đẳng Logistics & Quản lý chuỗi cung ứng",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Ngành Logistics",
                seed_keywords=["ngành logistics", "trường đào tạo logistics ở hà nội"],
                planned_subtopics=["chương trình đào tạo logistics", "mức lương ngành logistics"],
            ),
            TopicalCluster(
                cluster_id="c_marketing",
                cluster_name="Cao đẳng Quản trị kinh doanh & Marketing",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Ngành Marketing",
                seed_keywords=["ngành marketing", "trường đào tạo marketing ở hà nội"],
                planned_subtopics=["chương trình đào tạo marketing", "mức lương ngành marketing"],
            ),
            TopicalCluster(
                cluster_id="c_semiconductor",
                cluster_name="Cao đẳng Kỹ thuật – Công nghệ bán dẫn",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Ngành Công nghệ bán dẫn",
                seed_keywords=["ngành bán dẫn", "trường đào tạo bán dẫn ở hà nội"],
                planned_subtopics=["chương trình đào tạo bán dẫn", "mức lương ngành bán dẫn"],
            ),
        ],
        checkpoint_approved=True,
    )
    urls = [
        live("muc-luong-nganh-logistic", "Mức lương ngành logistic là bao nhiêu? Theo từng vị trí, cấp độ"),
        live("cac-truong-dao-tao-logistic-o-ha-noi", "Top 10 Trường Đào Tạo Logistics Ở Hà Nội Tốt Nhất 2027"),
        live("chuong-trinh-dao-tao-marketing", "Chương trình đào tạo Marketing tại BTEC FPT"),
        live("dem-gala-van-nghe-sinh-vien", "Đêm Gala văn nghệ chào đón tân sinh viên mùa thu"),
    ]
    inv = InventoryArtifact(project_id="p2", project_slug="edu", domain=DOMAIN, urls=urls)
    (tmp_path / "source_context.yaml").write_text(f"project_id: p2\ndomain: {DOMAIN}\n", encoding="utf-8")
    ctx, _, _, _ = load_context(tmp_path, "p2", DOMAIN)
    nodes, cov = reconcile_nodes(inv, draft, [], ctx)
    by_url = {e.url: e for e in cov.entries}
    assert by_url[DOMAIN + "/muc-luong-nganh-logistic/"].status == "MAPPED"
    assert by_url[DOMAIN + "/muc-luong-nganh-logistic/"].cluster_id == "c_logistics"
    assert by_url[DOMAIN + "/cac-truong-dao-tao-logistic-o-ha-noi/"].status == "MAPPED"
    assert by_url[DOMAIN + "/cac-truong-dao-tao-logistic-o-ha-noi/"].cluster_id == "c_logistics"
    assert by_url[DOMAIN + "/chuong-trinh-dao-tao-marketing/"].status == "MAPPED"
    assert by_url[DOMAIN + "/chuong-trinh-dao-tao-marketing/"].cluster_id == "c_marketing"
    assert by_url[DOMAIN + "/dem-gala-van-nghe-sinh-vien/"].status == "UNCLASSIFIED"
    assert len(nodes) == 3
