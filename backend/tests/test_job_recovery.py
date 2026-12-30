"""Tests for failed-job recovery: rewrite from scratch and return to Strategy."""

from __future__ import annotations

from pathlib import Path

from src.models.orchestrator import OrchestratorJobStatus as S
from src.models.roadmap import RoadmapArtifact, RoadmapNode
from src.utils.exporters import write_json_artifact
from test_api_projects_and_ai import api_client  # noqa: F401


def _seed_roadmap(ws: Path, project_id: str, project_slug: str, nodes: list[RoadmapNode]) -> None:
    artifact = RoadmapArtifact(
        project_id=project_id,
        project_slug=project_slug,
        domain=f"https://{project_slug}.vn",
        nodes=nodes,
        summary_counts={"NEW": len(nodes), "TOTAL": len(nodes)},
    )
    write_json_artifact(artifact, ws / "06_roadmap_and_links.json")


def _seed_failed_job_with_artifacts(
    container,
    *,
    project_id: str,
    project_slug: str,
    node_id: str,
    slug: str,
    target_url: str,
    main_keyword: str,
) -> str:
    store = container.orchestrator.store
    ws = container.project_service.project_workspace_dir(project_slug)

    job = store.create_job(
        project_id=project_id,
        source_type="ROADMAP_NEW",
        node_id=node_id,
        target_url=target_url,
        slug=slug,
        metadata={"action_tag": "NEW", "main_keyword": main_keyword},
    )
    for st in (S.BRIEFING, S.BRIEF_READY, S.DRAFTING, S.QA_CHECKING):
        job = store.transition_status(job.job_id, st)

    (ws / "07_briefs").mkdir(parents=True, exist_ok=True)
    (ws / "07_briefs" / f"{slug}_brief.json").write_text('{"brief": true}', encoding="utf-8")
    (ws / "07_briefs" / f"{slug}_brief.md").write_text("# Old brief\n", encoding="utf-8")

    art_dir = ws / "08_articles" / slug
    art_dir.mkdir(parents=True, exist_ok=True)
    (art_dir / "final_payload.json").write_text('{"old": true}', encoding="utf-8")

    qa_dir = ws / "10_qa_reports"
    qa_dir.mkdir(parents=True, exist_ok=True)
    qa_file = qa_dir / f"{job.job_id}_rev2_qa.json"
    qa_file.write_text('{"overall_score": 61.0}', encoding="utf-8")

    store.transition_status(
        job.job_id,
        S.FAILED_NEEDS_HUMAN,
        revision_count=2,
        last_qa_score=61.0,
        last_qa_verdict="REVISE",
        revision_notes=["Thiếu nguồn tham khảo"],
        error_message="Vượt quá số lần sửa tối đa",
        metadata_updates={
            "article_dir": str(art_dir),
            "latest_qa_report_path": str(qa_file),
            "qa_report_paths": [str(qa_file)],
            "stop_reason": "missing_sources",
        },
    )
    return job.job_id


def test_rewrite_from_scratch_archives_old_artifacts_and_rebinds_renumbered_node(
    api_client, monkeypatch  # noqa: F811
) -> None:
    client, container = api_client
    proj = client.post(
        "/api/projects",
        json={"name": "Tomec Test", "slug": "tomec-test", "domain": "https://tomec-test.vn"},
    ).json()["project"]
    ws = container.project_service.project_workspace_dir("tomec-test")

    # Simulate roadmap regeneration where node_407 shifted to an unrelated topic
    # while the job's real URL moved to node_427.
    _seed_roadmap(
        ws,
        proj["id"],
        "tomec-test",
        [
            RoadmapNode(
                node_id="node_407",
                cluster_id="c1",
                role="SUPPORTING",
                section="CORE",
                main_keyword="ge healthcare",
                target_url="https://tomec-test.vn/ge-healthcare/",
                action_tag="NEW",
            ),
            RoadmapNode(
                node_id="node_427",
                cluster_id="c2",
                role="SUPPORTING",
                section="CORE",
                main_keyword="gan nhiễm mỡ độ 2 cần làm xét nghiệm gì",
                target_url="https://tomec-test.vn/gan-nhiem-mo-do-2-can-lam-xet-nghiem-gi/",
                action_tag="NEW",
            ),
        ],
    )

    old_job_id = _seed_failed_job_with_artifacts(
        container,
        project_id=proj["id"],
        project_slug="tomec-test",
        node_id="node_407",
        slug="gan-nhiem-mo-do-2-can-lam-xet-nghiem-gi",
        target_url="https://tomec-test.vn/gan-nhiem-mo-do-2-can-lam-xet-nghiem-gi/",
        main_keyword="gan nhiễm mỡ độ 2 cần làm xét nghiệm gì",
    )

    # Confirm Strategy topical-map does NOT mis-assign the failed status to node_407 (ge healthcare)
    tm_before = client.get(f"/api/projects/{proj['id']}/topical-map").json()
    assert "node_407" not in tm_before["node_job_statuses"]
    assert tm_before["node_job_statuses"]["node_427"]["job_id"] == old_job_id
    assert tm_before["node_job_statuses"]["node_427"]["status"] == "FAILED_NEEDS_HUMAN"

    submitted: list[str] = []
    monkeypatch.setattr(
        container.task_runner,
        "submit",
        lambda key, *_a, **_kw: submitted.append(key),
    )

    resp = client.post(
        f"/api/jobs/{old_job_id}/rewrite-from-scratch",
        json={"auto_start": True, "run_async": True},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["action"] == "rewrite_from_scratch"
    assert body["in_roadmap"] is True
    assert body["resolved_node_id"] == "node_427"
    assert body["background_started"] is True
    assert body["backup_path"]

    old_job = body["old_job"]
    new_job = body["new_job"]
    assert old_job["status"] == "REJECTED"
    assert old_job["metadata"]["reset_action"] == "rewrite_from_scratch"
    assert old_job["metadata"]["replaced_by_job_id"] == new_job["job_id"]

    assert new_job["job_id"] != old_job_id
    assert new_job["system_job_id"] != old_job["system_job_id"]
    assert new_job["node_id"] == "node_427"
    assert new_job["status"] == "QUEUED"
    assert new_job["revision_count"] == 0
    assert new_job["last_qa_score"] is None
    assert new_job["revision_notes"] == []
    assert new_job["metadata"]["rewritten_from_job_id"] == old_job_id
    assert submitted == [new_job["job_id"]]

    # Old workspace artifacts were cleanly archived out of active folders
    assert not (ws / "07_briefs" / "gan-nhiem-mo-do-2-can-lam-xet-nghiem-gi_brief.json").exists()
    assert not (ws / "08_articles" / "gan-nhiem-mo-do-2-can-lam-xet-nghiem-gi").exists()
    assert not (ws / "10_qa_reports" / f"{old_job_id}_rev2_qa.json").exists()

    # Backup folder contains the moved files & manifest
    backup_dir = container.settings.repo_root / body["backup_path"]
    assert (backup_dir / "manifest.json").is_file()
    assert (backup_dir / "08_articles" / "gan-nhiem-mo-do-2-can-lam-xet-nghiem-gi" / "final_payload.json").is_file()

    # Approvals queue no longer shows the failed job
    approvals = client.get(f"/api/approvals?project_id={proj['id']}").json()
    assert all(item["job"]["job_id"] != old_job_id for item in approvals)

    # Strategy topical-map now tracks the brand-new QUEUED job on node_427
    tm_after = client.get(f"/api/projects/{proj['id']}/topical-map").json()
    assert tm_after["node_job_statuses"]["node_427"]["job_id"] == new_job["job_id"]
    assert tm_after["node_job_statuses"]["node_427"]["status"] == "QUEUED"


def test_rewrite_from_scratch_auto_start_false_leaves_job_queued(
    api_client, monkeypatch  # noqa: F811
) -> None:
    client, container = api_client
    proj = client.post(
        "/api/projects",
        json={"name": "Queue Only", "slug": "queue-only", "domain": "https://queue-only.vn"},
    ).json()["project"]
    old_job_id = _seed_failed_job_with_artifacts(
        container,
        project_id=proj["id"],
        project_slug="queue-only",
        node_id="node_1",
        slug="bai-viet-loi",
        target_url="https://queue-only.vn/bai-viet-loi/",
        main_keyword="bài viết lỗi",
    )

    submitted: list[str] = []
    monkeypatch.setattr(
        container.task_runner,
        "submit",
        lambda key, *_a, **_kw: submitted.append(key),
    )

    resp = client.post(
        f"/api/jobs/{old_job_id}/rewrite-from-scratch",
        json={"auto_start": False, "run_async": True},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["background_started"] is False
    assert body["new_job"]["status"] == "QUEUED"
    assert submitted == []


def test_return_to_strategy_resets_roadmap_node_and_allows_requeue(
    api_client, monkeypatch  # noqa: F811
) -> None:
    client, container = api_client
    proj = client.post(
        "/api/projects",
        json={"name": "Strategy Back", "slug": "strategy-back", "domain": "https://strategy-back.vn"},
    ).json()["project"]
    ws = container.project_service.project_workspace_dir("strategy-back")

    _seed_roadmap(
        ws,
        proj["id"],
        "strategy-back",
        [
            RoadmapNode(
                node_id="node_037",
                cluster_id="c1",
                role="SUPPORTING",
                section="CORE",
                main_keyword="review phòng khám tomec",
                target_url="https://strategy-back.vn/review-phong-kham-tomec/",
                action_tag="NEW",
            ),
        ],
    )

    old_job_id = _seed_failed_job_with_artifacts(
        container,
        project_id=proj["id"],
        project_slug="strategy-back",
        node_id="node_037",
        slug="review-phong-kham-tomec",
        target_url="https://strategy-back.vn/review-phong-kham-tomec/",
        main_keyword="review phòng khám tomec",
    )

    resp = client.post(f"/api/jobs/{old_job_id}/return-to-strategy", json={})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["action"] == "return_to_strategy"
    assert body["new_job"] is None
    assert body["in_roadmap"] is True
    assert body["resolved_node_id"] == "node_037"
    assert body["old_job"]["status"] == "REJECTED"
    assert body["old_job"]["metadata"]["reset_action"] == "return_to_strategy"

    # Artifacts archived
    assert not (ws / "07_briefs" / "review-phong-kham-tomec_brief.json").exists()
    assert not (ws / "08_articles" / "review-phong-kham-tomec").exists()

    # Approvals queue is now empty
    assert client.get(f"/api/approvals?project_id={proj['id']}").json() == []

    # Strategy topical-map shows node_037 as unrun ("Chưa chạy" -> absent from node_job_statuses)
    tm = client.get(f"/api/projects/{proj['id']}/topical-map").json()
    assert "node_037" not in tm["node_job_statuses"]

    # Re-queueing the same node from Strategy succeeds cleanly without URL dedup conflict
    monkeypatch.setattr(container.task_runner, "submit", lambda *_a, **_kw: None)
    requeue = client.post(
        "/api/jobs/create",
        json={
            "project_id": proj["id"],
            "node_ids": ["node_037"],
            "auto_process": False,
            "run_async": True,
        },
    )
    assert requeue.status_code == 201, requeue.text
    created = requeue.json()["created_jobs"]
    assert len(created) == 1
    assert created[0]["node_id"] == "node_037"

    tm_requeued = client.get(f"/api/projects/{proj['id']}/topical-map").json()
    assert tm_requeued["node_job_statuses"]["node_037"]["job_id"] == created[0]["job_id"]
    assert tm_requeued["node_job_statuses"]["node_037"]["status"] == "QUEUED"


def test_recovery_blocks_running_or_cms_pushed_jobs(api_client, monkeypatch) -> None:  # noqa: F811
    client, container = api_client
    proj = client.post(
        "/api/projects",
        json={"name": "Guards", "slug": "guards", "domain": "https://guards.vn"},
    ).json()["project"]
    old_job_id = _seed_failed_job_with_artifacts(
        container,
        project_id=proj["id"],
        project_slug="guards",
        node_id="node_1",
        slug="running-job",
        target_url="https://guards.vn/running-job/",
        main_keyword="running job",
    )

    # 1. Running in background -> 409 Conflict
    monkeypatch.setattr(container.task_runner, "is_running", lambda key: key == old_job_id)
    assert client.post(f"/api/jobs/{old_job_id}/rewrite-from-scratch", json={}).status_code == 409
    assert client.post(f"/api/jobs/{old_job_id}/return-to-strategy", json={}).status_code == 409

    # 2. Already pushed to CMS -> 400 Bad Request
    monkeypatch.setattr(container.task_runner, "is_running", lambda _key: False)
    container.orchestrator.store.record_step_receipt(
        old_job_id, "cms_push", {"cms_post_id": 123}, cms_post_id=123, cms_status="draft"
    )
    assert client.post(f"/api/jobs/{old_job_id}/rewrite-from-scratch", json={}).status_code == 400
    assert client.post(f"/api/jobs/{old_job_id}/return-to-strategy", json={}).status_code == 400
