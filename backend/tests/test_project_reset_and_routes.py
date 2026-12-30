"""Destructive reset: isolation, backups, idle guards and failure recovery."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from src.api.deps import build_container
from src.api.server import create_app
from src.core import project_reset
from src.core.db_models import AuditLogORM, CostLogORM, JobApprovalORM, JobORM, OrchestratorJobORM


@pytest.fixture()
def reset_client(isolated_env):
    settings, db, _ = isolated_env
    dist = settings.repo_root / "frontend/dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html>spa-reset-test</html>", encoding="utf-8")
    db.dispose()
    container = build_container(settings=settings)
    with TestClient(create_app(container=container)) as client:
        yield client, container
    container.close()


def seed(client, container, slug):
    response = client.post("/api/projects", json={"name": slug, "slug": slug, "domain": f"https://{slug}.vn"})
    assert response.status_code == 201
    pid = response.json()["project"]["id"]
    ws = container.project_service.project_workspace_dir(slug)
    (ws / "03_master_keywords.json").write_text(json.dumps({"keywords": ["one", "two"]}), encoding="utf-8")
    (ws / "04_keyword_groups.json").write_text(json.dumps({"groups": ["group"]}), encoding="utf-8")
    (ws / "06_roadmap_and_links.json").write_text(json.dumps({"nodes": ["node"]}), encoding="utf-8")
    (ws / ".stage4_intent_checkpoint.json").write_text('{"batches": {}}', encoding="utf-8")
    for name in ("07_briefs/brief.json", "08_articles/first/article.html", "09_monitoring/tickets/old.json", "10_qa_reports/qa.json"):
        path = ws / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("generated-content", encoding="utf-8")
    (ws / ".credentials").mkdir()
    (ws / ".credentials/source.json").write_text("private-config", encoding="utf-8")
    (ws / "knowledge_base/source.md").write_text("private-knowledge", encoding="utf-8")
    (ws / "custom-notes.txt").write_text("keep-me", encoding="utf-8")
    assert client.put(f"/api/projects/{pid}/connectors/wordpress", json={"credentials": {"username": "tester", "app_password": "private-app-password"}}).status_code == 200
    system = container.project_service.create_job(pid, "orchestrator_lifecycle", status="completed")
    with container.db.session() as session:
        session.add(OrchestratorJobORM(job_id=f"job-{slug}", project_id=pid, system_job_id=system.id,
            source_type="ROADMAP_NEW", node_id="node", target_url=f"https://{slug}.vn/first/",
            normalized_target_url=f"https://{slug}.vn/first/", slug="first", status="AWAITING_APPROVAL", cms_post_id=123))
        session.flush()
        session.add(JobApprovalORM(project_id=pid, orchestrator_job_id=f"job-{slug}", channel="api", actor="tester", decision="REJECT"))
        session.add(CostLogORM(project_id=pid, job_id=system.id, task_name="test", provider="gemini", model="test", tokens_in=100, tokens_out=20, estimated_usd=0.12))
    return pid, ws, system.id


def file_bytes(ws):
    return {p.relative_to(ws).as_posix(): p.read_bytes() for p in ws.rglob("*") if p.is_file()}


def test_reset_preserves_settings_history_and_other_project_with_verified_backup(reset_client, monkeypatch):
    client, container = reset_client
    pid, ws, system_id = seed(client, container, "reset-alpha")
    other_pid, other_ws, _ = seed(client, container, "reset-beta")
    before = file_bytes(ws)
    other_before = file_bytes(other_ws)
    detail_before = client.get(f"/api/projects/{pid}").json()
    other_detail_before = client.get(f"/api/projects/{other_pid}").json()
    monkeypatch.setattr(container.connector_factory, "create", lambda *a, **k: pytest.fail("Reset must not call a connector/WordPress"))
    preview = client.get(f"/api/projects/{pid}/reset-data")
    assert preview.status_code == 200
    assert preview.json()["keywords"] == 2 and preview.json()["articles"] == 1
    assert preview.json()["can_reset"]
    result = client.post(f"/api/projects/{pid}/reset-data", json={"confirm_domain": "reset-alpha.vn"})
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["deleted_rows"] == {"jobs": 1, "orchestrator_jobs": 1, "job_approvals": 1}
    backup = container.settings.repo_root / body["backup_path"]
    assert backup.is_dir()
    generated = file_bytes(backup / "generated")
    expected = {k: v for k, v in before.items() if k.split("/")[0] in project_reset.GENERATED_PATHS}
    assert generated == expected
    assert file_bytes(ws) == {k: v for k, v in before.items() if k not in expected}
    assert file_bytes(other_ws) == other_before
    assert client.get(f"/api/projects/{pid}").json() == detail_before
    assert client.get(f"/api/projects/{other_pid}").json() == other_detail_before
    assert "private-app-password" not in result.text
    with sqlite3.connect(backup / "system.db.bak") as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT COUNT(*) FROM jobs WHERE project_id=?", (pid,)).fetchone()[0] == 1
        assert conn.execute("SELECT job_id FROM cost_logs WHERE project_id=?", (pid,)).fetchone()[0] == system_id
    with container.db.session() as session:
        assert not session.scalars(select(JobORM).where(JobORM.project_id == pid)).all()
        assert len(session.scalars(select(JobORM).where(JobORM.project_id == other_pid)).all()) == 1
        usage = session.scalar(select(CostLogORM).where(CostLogORM.project_id == pid))
        assert usage.job_id is None and usage.tokens_in == 100 and usage.estimated_usd == 0.12
        log = session.scalar(select(AuditLogORM).where(AuditLogORM.project_id == pid, AuditLogORM.action == "project.generated_content_reset"))
        assert log.actor == "local_operator"
    after = client.get(f"/api/projects/{pid}/reset-data").json()
    assert all(after[k] == 0 for k in ("keywords", "keyword_groups", "roadmap_nodes", "articles", "system_jobs", "article_jobs", "generated_files"))
    # Repeating an empty reset is safe and does not resurrect an old job.
    assert client.post(f"/api/projects/{pid}/reset-data", json={"confirm_domain": "https://reset-alpha.vn/"}).json()["deleted_rows"]["jobs"] == 0


def test_reset_requires_correct_confirmation_and_trusted_origin(reset_client):
    client, container = reset_client
    pid, ws, _ = seed(client, container, "confirm-test")
    before = file_bytes(ws)
    for body, status in (({}, 422), ({"confirm_domain": ""}, 422), ({"confirm_domain": "different.vn"}, 400)):
        assert client.post(f"/api/projects/{pid}/reset-data", json=body).status_code == status
    assert client.post(f"/api/projects/{pid}/reset-data", json={"confirm_domain": "confirm-test.vn"}, headers={"origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/projects/missing/reset-data", json={"confirm_domain": "missing.vn"}).status_code == 404
    assert file_bytes(ws) == before
    assert not (container.settings.data_dir / ".backups/project-resets").exists()


@pytest.mark.parametrize("kind", ["strategy", "monitoring", "article", "system"])
def test_reset_blocks_active_background_tasks_including_queued_futures(reset_client, kind):
    client, container = reset_client
    pid, ws, system_id = seed(client, container, "busy-test")
    before = file_bytes(ws)
    key = {"strategy": f"strategy:{pid}", "monitoring": f"monitoring:{pid}", "article": "job-busy-test", "system": system_id}[kind]
    release = threading.Event()
    future = container.task_runner.submit(key, release.wait, 15)
    try:
        assert not client.get(f"/api/projects/{pid}/reset-data").json()["can_reset"]
        assert client.post(f"/api/projects/{pid}/reset-data", json={"confirm_domain": "busy-test.vn"}).status_code == 409
        assert file_bytes(ws) == before
        assert not (container.settings.data_dir / ".backups/project-resets").exists()
    finally:
        release.set()
        future.result(timeout=5)


@pytest.mark.parametrize("kind", ["running-system", "drafting-article", "leased-article"])
def test_reset_blocks_persisted_inflight_work_without_a_local_future(reset_client, kind):
    client, container = reset_client
    pid, ws, system_id = seed(client, container, "db-busy")
    with container.db.session() as session:
        if kind == "running-system":
            session.get(JobORM, system_id).status = "running"
        elif kind == "drafting-article":
            session.get(OrchestratorJobORM, "job-db-busy").status = "DRAFTING"
        else:
            session.get(OrchestratorJobORM, "job-db-busy").claimed_by = "other-worker"
    before = file_bytes(ws)
    assert client.post(f"/api/projects/{pid}/reset-data", json={"confirm_domain": "db-busy.vn"}).status_code == 409
    assert file_bytes(ws) == before


@pytest.mark.parametrize("failure", ["file-move", "database-delete"])
def test_reset_restores_files_and_database_when_a_step_fails(reset_client, monkeypatch, failure):
    client, container = reset_client
    pid, ws, system_id = seed(client, container, "rollback-test")
    before = file_bytes(ws)
    if failure == "file-move":
        original = project_reset.shutil.move
        def fail_second(source, destination, *args, **kwargs):
            if Path(source).name == "04_keyword_groups.json" and Path(destination).parent.name == "generated":
                raise OSError("Simulated Windows file lock")
            return original(source, destination, *args, **kwargs)
        monkeypatch.setattr(project_reset.shutil, "move", fail_second)
    else:
        with sqlite3.connect(container.settings.database_path) as connection:
            connection.execute("CREATE TRIGGER reset_test_abort BEFORE DELETE ON jobs BEGIN SELECT RAISE(ABORT, 'simulated failure'); END")
    response = client.post(f"/api/projects/{pid}/reset-data", json={"confirm_domain": "rollback-test.vn"})
    assert response.status_code == 500
    assert file_bytes(ws) == before
    with container.db.session() as session:
        assert session.get(JobORM, system_id) is not None
        assert session.get(OrchestratorJobORM, "job-rollback-test") is not None
        assert session.scalar(select(CostLogORM).where(CostLogORM.project_id == pid)).job_id == system_id
    assert list((container.settings.data_dir / ".backups/project-resets").rglob("system.db.bak"))


def test_menu_deep_links_serve_the_spa_and_unknown_api_remains_404(reset_client):
    client, _ = reset_client
    for path in ("/dashboard", "/projects", "/strategy", "/strategy/keywords?project=tomec", "/strategy/coverage", "/approvals", "/monitoring", "/ai-jobs"):
        response = client.get(path)
        assert response.status_code == 200 and "spa-reset-test" in response.text
        assert "no-store" in response.headers["cache-control"]
    assert client.get("/api/no-such-route").status_code == 404


def test_other_project_running_does_not_block_reset(reset_client):
    client, container = reset_client
    pid, _, _ = seed(client, container, "idle-alpha")
    other_pid, other_ws, other_job = seed(client, container, "running-beta")
    with container.db.session() as session:
        session.get(JobORM, other_job).status = "running"
    before = file_bytes(other_ws)
    assert client.get(f"/api/projects/{pid}/reset-data").json()["can_reset"]
    assert client.post(f"/api/projects/{pid}/reset-data", json={"confirm_domain": "idle-alpha.vn"}).status_code == 200
    assert file_bytes(other_ws) == before
    with container.db.session() as session:
        assert session.get(JobORM, other_job).status == "running"
