"""API tests for Strategy Checkpoint 1 (Draft) and Checkpoint 2 (Roadmap / MERGE) UI operations."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.api.deps import build_container
from src.api.server import create_app
from src.models.roadmap import InternalLinkOut, RoadmapArtifact, RoadmapNode
from src.models.topical_map import TopicalCluster, TopicalMapDraft
from src.stages.strategy_common import (
    ARTIFACT_ROADMAP_CSV,
    ARTIFACT_ROADMAP_JSON,
    ARTIFACT_TOPICAL_MAP_DRAFT,
)
from src.utils.exporters import export_roadmap_csv, write_json_artifact


@pytest.fixture()
def api_client(isolated_env):
    settings, db, _service = isolated_env
    db.dispose()
    container = build_container(settings=settings)
    app = create_app(container=container)
    with TestClient(app) as client:
        yield client, container
    container.close()


def _seed_project_with_strategy(client: TestClient, container):
    resp = client.post(
        "/api/projects",
        json={
            "name": "Demo Clinic",
            "slug": "demo-clinic",
            "domain": "https://demo-clinic.vn",
            "language": "vi",
            "country_code": "VN",
        },
    )
    assert resp.status_code == 201, resp.text
    project_id = resp.json()["project"]["id"]
    ws = container.project_service.project_workspace_dir("demo-clinic")

    draft = TopicalMapDraft(
        project_id=project_id,
        project_slug="demo-clinic",
        domain="https://demo-clinic.vn",
        central_entity="Phòng khám Demo",
        central_search_intent="Khám tổng quát và tầm soát bệnh tại Hà Nội",
        clusters=[
            TopicalCluster(
                cluster_id="cluster_core_kham",
                cluster_name="Khám tổng quát",
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic="Dịch vụ khám sức khỏe tổng quát",
                seed_keywords=["khám tổng quát", "gói khám sức khỏe"],
                planned_subtopics=["Chi phí khám tổng quát", "Quy trình khám"],
            )
        ],
        checkpoint_approved=True,
    )
    write_json_artifact(draft, ws / ARTIFACT_TOPICAL_MAP_DRAFT)

    n1 = RoadmapNode(
        node_id="node_001",
        cluster_id="cluster_core_kham",
        role="PILLAR",
        section="CORE",
        main_keyword="khám tổng quát",
        secondary_keywords=["gói khám tổng quát"],
        search_intent="COMMERCIAL",
        page_type="SERVICE_PRODUCT_PAGE",
        total_search_volume=500,
        target_url="https://demo-clinic.vn/kham-tong-quat/",
        action_tag="MERGE",
        cannibal_urls=[
            "https://demo-clinic.vn/kham-tong-quat-cu/",
            "https://demo-clinic.vn/lien-he/",
        ],
        internal_links_out=[
            InternalLinkOut(
                target_node_id="node_002",
                target_url="https://demo-clinic.vn/chi-phi-kham/",
                anchor_texts=["chi phí khám tổng quát"],
                link_type="PILLAR_TO_SUPPORTING",
            )
        ],
        internal_links_in=["node_002"],
        priority_score=88.5,
        sprint_week=1,
    )
    n2 = RoadmapNode(
        node_id="node_002",
        cluster_id="cluster_core_kham",
        role="SUPPORTING",
        section="CORE",
        main_keyword="chi phí khám tổng quát",
        secondary_keywords=[],
        search_intent="INFORMATIONAL",
        page_type="BLOG_GUIDE",
        total_search_volume=200,
        target_url="https://demo-clinic.vn/chi-phi-kham/",
        action_tag="NEW",
        cannibal_urls=[],
        internal_links_out=[
            InternalLinkOut(
                target_node_id="node_001",
                target_url="https://demo-clinic.vn/kham-tong-quat/",
                anchor_texts=["khám tổng quát"],
                link_type="SUPPORTING_TO_PILLAR",
            )
        ],
        internal_links_in=["node_001"],
        priority_score=72.0,
        sprint_week=1,
    )
    roadmap = RoadmapArtifact(
        project_id=project_id,
        project_slug="demo-clinic",
        domain="https://demo-clinic.vn",
        summary_counts={"NEW": 1, "REFRESH": 0, "MERGE": 1, "KEEP": 0, "TOTAL": 2},
        merge_actions=[
            {
                "node_id": "node_001",
                "main_keyword": "khám tổng quát",
                "target_url": "https://demo-clinic.vn/kham-tong-quat/",
                "cannibal_urls": list(n1.cannibal_urls),
            }
        ],
        checkpoint_approved=False,
        nodes=[n1, n2],
    )
    write_json_artifact(roadmap, ws / ARTIFACT_ROADMAP_JSON)
    export_roadmap_csv(roadmap, ws / ARTIFACT_ROADMAP_CSV)

    # Create awaiting_approval strategy_pipeline job
    job = container.project_service.create_job(
        project_id=project_id,
        job_type="strategy_pipeline",
        stage="checkpoint_2_roadmap",
        status="awaiting_approval",
        payload={"from_stage": 1, "to_stage": 6, "auto_continue": True},
    )
    container.project_service.update_job(
        job.id,
        stage="checkpoint_2_roadmap",
        status="awaiting_approval",
        result={
            "from_stage": 1,
            "to_stage": 6,
            "executed_stages": [1, 2, 3, 4, 5, 6],
            "paused_at_checkpoint": "checkpoint_2",
            "current_message": "Hoàn tất Chặng 1 → 6 — chờ duyệt Checkpoint 2 (Roadmap).",
            "stages": {},
            "logs": [],
        },
    )
    return project_id, ws


def test_update_cp1_draft_and_cp2_nodes_and_approve_syncs_status(api_client):
    client, container = api_client
    pid, ws = _seed_project_with_strategy(client, container)

    # 1. Update Checkpoint 1 draft from UI
    r_draft = client.put(
        f"/api/projects/{pid}/strategy/draft",
        json={
            "central_entity": "Phòng khám Đa khoa Demo Pro",
            "central_search_intent": "Khám doanh nghiệp và khám tổng quát chuẩn Bộ Y tế",
            "clusters": [
                {
                    "cluster_id": "cluster_core_kham",
                    "cluster_name": "Khám tổng quát",
                    "section": "CORE",
                    "pillar_type": "COMMERCIAL_PILLAR",
                    "pillar_topic": "Gói khám sức khỏe tổng quát",
                    "seed_keywords": ["khám tổng quát", "khám định kỳ"],
                    "planned_subtopics": ["Chi phí", "Lưu ý nhịn ăn"],
                },
                {
                    "cluster_id": "",
                    "cluster_name": "Tầm soát ung thư",
                    "section": "CORE",
                    "pillar_type": "COMMERCIAL_PILLAR",
                    "pillar_topic": "Tầm soát ung thư sớm",
                    "seed_keywords": ["tầm soát ung thư"],
                    "planned_subtopics": ["Xét nghiệm dấu ấn ung thư"],
                },
            ],
            "reset_approval": True,
        },
    )
    assert r_draft.status_code == 200, r_draft.text
    draft_data = r_draft.json()
    assert draft_data["central_entity"] == "Phòng khám Đa khoa Demo Pro"
    assert draft_data["checkpoint_approved"] is False
    assert len(draft_data["clusters"]) == 2
    assert draft_data["clusters"][1]["cluster_id"].startswith("cluster_core_")

    # 2. Patch node_001: remove false-positive /lien-he/ from cannibal_urls & change target_url
    r_patch = client.patch(
        f"/api/projects/{pid}/strategy/roadmap/nodes/node_001",
        json={
            "target_url": "https://demo-clinic.vn/goi-kham-tong-quat/",
            "cannibal_urls": ["https://demo-clinic.vn/kham-tong-quat-cu/"],
        },
    )
    assert r_patch.status_code == 200, r_patch.text
    rm = r_patch.json()
    assert rm["summary_counts"]["MERGE"] == 1
    assert rm["merge_actions"][0]["cannibal_urls"] == ["https://demo-clinic.vn/kham-tong-quat-cu/"]
    # Sibling node_002 internal_links_out should sync target_url
    n2 = next(n for n in rm["nodes"] if n["node_id"] == "node_002")
    assert n2["internal_links_out"][0]["target_url"] == "https://demo-clinic.vn/goi-kham-tong-quat/"
    # CSV must also be regenerated with updated URL
    csv_text = (ws / ARTIFACT_ROADMAP_CSV).read_text(encoding="utf-8-sig")
    assert "https://demo-clinic.vn/goi-kham-tong-quat/" in csv_text
    assert "https://demo-clinic.vn/lien-he/" not in csv_text

    # 3. Convert node_001 from MERGE -> REFRESH with empty cannibal_urls
    r_refresh = client.patch(
        f"/api/projects/{pid}/strategy/roadmap/nodes/node_001",
        json={"action_tag": "REFRESH", "cannibal_urls": []},
    )
    assert r_refresh.status_code == 200, r_refresh.text
    rm2 = r_refresh.json()
    assert rm2["summary_counts"]["MERGE"] == 0
    assert rm2["summary_counts"]["REFRESH"] == 1
    assert rm2["merge_actions"] == []

    # 4. Delete node_002 and verify link references are cleaned
    r_del = client.delete(f"/api/projects/{pid}/strategy/roadmap/nodes/node_002")
    assert r_del.status_code == 200, r_del.text
    rm3 = r_del.json()
    assert len(rm3["nodes"]) == 1
    assert rm3["nodes"][0]["internal_links_out"] == []
    assert rm3["nodes"][0]["internal_links_in"] == []
    assert rm3["summary_counts"]["TOTAL"] == 1

    # 5. Approve Checkpoint 2 and confirm strategy/status transitions from awaiting_approval -> completed
    r_app = client.post(f"/api/projects/{pid}/strategy/checkpoints/checkpoint_2/approve")
    assert r_app.status_code == 200, r_app.text
    assert r_app.json()["approved"] is True

    r_status = client.get(f"/api/projects/{pid}/strategy/status")
    assert r_status.status_code == 200, r_status.text
    st = r_status.json()
    assert st["status"] == "completed"
    assert st["paused_at_checkpoint"] is None
    assert "Đã duyệt Checkpoint 2" in st["current_message"]


def test_export_keywords_planner_csv_and_checkpoint_status_suggestions(api_client):
    from src.models.keywords import MasterKeywordRecord, MasterKeywordsArtifact
    from src.stages.strategy_common import ARTIFACT_MASTER_KEYWORDS

    client, container = api_client
    pid, ws = _seed_project_with_strategy(client, container)

    mk = MasterKeywordsArtifact(
        project_id=pid,
        project_slug="demo-clinic",
        total_raw=2,
        filtered_negative_count=0,
        keywords=[
            MasterKeywordRecord(
                keyword="khám tổng quát",
                normalized_keyword="khám tổng quát",
                source="SEED",
                search_volume=0,
            ),
            MasterKeywordRecord(
                keyword="gói khám sức khỏe",
                normalized_keyword="gói khám sức khỏe",
                source="AUTOCOMPLETE",
                search_volume=0,
            ),
        ],
    )
    write_json_artifact(mk, ws / ARTIFACT_MASTER_KEYWORDS)

    r_planner = client.get(f"/api/projects/{pid}/keywords/export.csv?format=planner")
    assert r_planner.status_code == 200, r_planner.text
    assert "keywords_for_planner.csv" in r_planner.headers.get("content-disposition", "")
    lines = [ln.strip() for ln in r_planner.content.decode("utf-8-sig").splitlines() if ln.strip()]
    assert lines == ["Keyword", "khám tổng quát", "gói khám sức khỏe"]

    r_full = client.get(f"/api/projects/{pid}/keywords/export.csv")
    assert r_full.status_code == 200, r_full.text
    assert r_full.content.decode("utf-8-sig").splitlines()[0].startswith("keyword,source,search_volume")
