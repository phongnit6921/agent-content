"""Per-module destructive reset: strict isolation, backups, busy guards, and rollback."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from src.api.deps import build_container
from src.api.server import create_app
from src.audit.store import AuditStore
from src.core import project_reset
from src.core.db_models import AuditLogORM, CostLogORM, JobApprovalORM, JobORM, OrchestratorJobORM
from src.models.audit import AuditOptions


@pytest.fixture()
def module_reset_client(isolated_env):
    settings, db, _ = isolated_env
    dist = settings.repo_root / "frontend/dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html>spa-module-reset</html>", encoding="utf-8")
    db.dispose()
    container = build_container(settings=settings)
    with TestClient(create_app(container=container)) as client:
        yield client, container
    container.close()


def seed_full_project(client: TestClient, container, slug: str) -> dict:
    resp = client.post(
        "/api/projects",
        json={"name": slug, "slug": slug, "domain": f"https://{slug}.vn"},
    )
    assert resp.status_code == 201
    pid = resp.json()["project"]["id"]
    ws = container.project_service.project_workspace_dir(slug)

    # Module 1: strategy
    (ws / "01_inventory.json").write_text(json.dumps({"urls": ["https://a.vn/"]}), encoding="utf-8")
    (ws / "02_topical_map_draft.json").write_text(json.dumps({"clusters": []}), encoding="utf-8")
    (ws / "03_master_keywords.json").write_text(json.dumps({"keywords": ["kw1", "kw2"]}), encoding="utf-8")
    (ws / "04_keyword_groups.json").write_text(json.dumps({"groups": ["g1"]}), encoding="utf-8")
    (ws / "06_roadmap_and_links.json").write_text(json.dumps({"nodes": ["n1", "n2"]}), encoding="utf-8")
    (ws / ".stage4_intent_checkpoint.json").write_text("{}", encoding="utf-8")

    # Module 2: content + QA
    for rel in (
        "07_briefs/first_brief.json",
        "08_articles/first/article.html",
        "08_articles/first/assets/hero.webp",
        "10_qa_reports/job_rev0_qa.json",
    ):
        p = ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"content:{rel}", encoding="utf-8")

    # Module 3: monitoring (with preserved audit_config.json + website_audit.sqlite3)
    mon_dir = ws / "09_monitoring"
    mon_dir.mkdir(parents=True, exist_ok=True)
    (mon_dir / "audit_config.json").write_text(
        json.dumps({"project_id": pid, "options": {"max_urls": 123}}),
        encoding="utf-8",
    )
    for rel in (
        "09_monitoring/tech_audits/2026-12-26_audit.json",
        "09_monitoring/gsc_snapshots/2026-12-26_perf.json",
        "09_monitoring/tickets/2026-12-26_action_tickets.json",
        "09_monitoring/reports/2026-12-26_weekly_report.md",
        "09_monitoring/change_log.json",
    ):
        p = ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"mon:{rel}", encoding="utf-8")

    store = AuditStore(ws, pid)
    run = store.create(
        project_slug=slug,
        domain=f"https://{slug}.vn",
        audit_date="2026-12-27",
        options=AuditOptions(),
    )
    run.status = "COMPLETED"
    store.save(run)

    # Knowledge Base
    (ws / "knowledge_base").mkdir(exist_ok=True)
    (ws / "knowledge_base/guide.md").write_text("# Guide", encoding="utf-8")
    (ws / "knowledge_registry.json").write_text(json.dumps({"items": {}}), encoding="utf-8")

    # Media library
    (ws / "media_library").mkdir(exist_ok=True)
    (ws / "media_library/config.json").write_text(json.dumps({"source_type": "local"}), encoding="utf-8")
    (ws / "media_library/logo.png").write_bytes(b"fake-png-logo")
    (ws / "media_library/source-abc.png").write_bytes(b"fake-png-source")

    # DB rows for each module
    strat_job = container.project_service.create_job(pid, "strategy_pipeline", status="completed")
    orch_sys_job = container.project_service.create_job(pid, "orchestrator_lifecycle", status="completed")
    content_job = container.project_service.create_job(pid, "content_production", status="completed")
    qa_job = container.project_service.create_job(pid, "content_quality_verification", status="completed")
    mon_job = container.project_service.create_job(pid, "monitoring_weekly", status="completed")

    with container.db.session() as session:
        session.add(
            OrchestratorJobORM(
                job_id=f"job-{slug}",
                project_id=pid,
                system_job_id=orch_sys_job.id,
                source_type="ROADMAP_NEW",
                node_id="n1",
                target_url=f"https://{slug}.vn/first/",
                normalized_target_url=f"https://{slug}.vn/first/",
                slug="first",
                status="AWAITING_APPROVAL",
                last_qa_score=88.5,
                last_qa_verdict="PASS",
            )
        )
        session.flush()
        session.add(
            JobApprovalORM(
                project_id=pid,
                orchestrator_job_id=f"job-{slug}",
                channel="api",
                actor="tester",
                decision="APPROVE_CONTENT",
            )
        )
        session.add(
            CostLogORM(
                project_id=pid,
                job_id=strat_job.id,
                task_name="strategy",
                provider="gemini",
                model="test",
                tokens_in=200,
                tokens_out=50,
                estimated_usd=0.05,
            )
        )

    return {
        "pid": pid,
        "ws": ws,
        "strat_job": strat_job.id,
        "orch_sys_job": orch_sys_job.id,
        "content_job": content_job.id,
        "qa_job": qa_job.id,
        "mon_job": mon_job.id,
        "orch_job": f"job-{slug}",
        "audit_run_id": run.run_id,
    }


def _file_map(ws: Path) -> dict[str, bytes]:
    return {p.relative_to(ws).as_posix(): p.read_bytes() for p in ws.rglob("*") if p.is_file()}


def test_overview_lists_all_six_modules_with_counts(module_reset_client):
    client, container = module_reset_client
    data = seed_full_project(client, container, "mod-overview")
    resp = client.get(f"/api/projects/{data['pid']}/reset-modules")
    assert resp.status_code == 200
    body = resp.json()
    ids = [m["module_id"] for m in body["modules"]]
    assert ids == ["strategy", "content", "qa", "monitoring", "knowledge", "media_library"]
    by_id = {m["module_id"]: m for m in body["modules"]}
    assert all(m["can_reset"] and m["has_data"] for m in body["modules"])
    assert {x["key"]: x["count"] for x in by_id["strategy"]["metrics"]}["keywords"] == 2
    assert {x["key"]: x["count"] for x in by_id["content"]["metrics"]}["articles"] == 1
    assert {x["key"]: x["count"] for x in by_id["qa"]["metrics"]}["scored_jobs"] == 1
    assert {x["key"]: x["count"] for x in by_id["monitoring"]["metrics"]}["audit_runs"] == 1
    assert {x["key"]: x["count"] for x in by_id["knowledge"]["metrics"]}["kb_files"] >= 1
    assert {x["key"]: x["count"] for x in by_id["media_library"]["metrics"]}["synced_images"] == 1


def test_reset_strategy_only_isolates_other_modules_and_projects(module_reset_client):
    client, container = module_reset_client
    alpha = seed_full_project(client, container, "strat-alpha")
    beta = seed_full_project(client, container, "strat-beta")
    beta_files_before = _file_map(beta["ws"])

    resp = client.post(
        f"/api/projects/{alpha['pid']}/reset-modules/strategy",
        json={"confirm_domain": "strat-alpha.vn"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["deleted_rows"] == {"jobs": 1}
    assert (container.settings.repo_root / body["backup_path"] / "system.db.bak").is_file()

    # Strategy artifacts gone; Module 2, Module 3, KB, media_library intact
    assert not (alpha["ws"] / "03_master_keywords.json").exists()
    assert not (alpha["ws"] / "06_roadmap_and_links.json").exists()
    assert (alpha["ws"] / "08_articles/first/article.html").is_file()
    assert (alpha["ws"] / "09_monitoring/tech_audits/2026-12-26_audit.json").is_file()
    assert (alpha["ws"] / "knowledge_base/guide.md").is_file()
    assert (alpha["ws"] / "media_library/logo.png").is_file()
    assert _file_map(beta["ws"]) == beta_files_before

    # DB isolation: strategy job gone, content/qa/monitoring/orchestrator/cost logs intact
    with container.db.session() as session:
        assert session.get(JobORM, alpha["strat_job"]) is None
        assert session.get(JobORM, alpha["content_job"]) is not None
        assert session.get(JobORM, alpha["qa_job"]) is not None
        assert session.get(JobORM, alpha["mon_job"]) is not None
        assert session.get(OrchestratorJobORM, alpha["orch_job"]) is not None
        cost = session.scalar(select(CostLogORM).where(CostLogORM.project_id == alpha["pid"]))
        assert cost is not None and cost.job_id is None and cost.tokens_in == 200
        log = session.scalar(
            select(AuditLogORM).where(
                AuditLogORM.project_id == alpha["pid"],
                AuditLogORM.action == "project.module_reset.strategy",
            )
        )
        assert log is not None

    after = client.get(f"/api/projects/{alpha['pid']}/reset-modules/strategy").json()
    assert after["has_data"] is False and after["generated_files"] == 0


def test_reset_qa_only_clears_reports_and_scores_but_keeps_articles(module_reset_client):
    client, container = module_reset_client
    data = seed_full_project(client, container, "qa-only")

    resp = client.post(
        f"/api/projects/{data['pid']}/reset-modules/qa",
        json={"confirm_domain": "qa-only.vn"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["deleted_rows"] == {"jobs": 1}
    assert body["updated_rows"] == {"orchestrator_jobs": 1}

    assert not (data["ws"] / "10_qa_reports").exists()
    assert (data["ws"] / "08_articles/first/article.html").is_file()
    assert (data["ws"] / "07_briefs/first_brief.json").is_file()

    with container.db.session() as session:
        assert session.get(JobORM, data["qa_job"]) is None
        assert session.get(JobORM, data["content_job"]) is not None
        orch = session.get(OrchestratorJobORM, data["orch_job"])
        assert orch is not None
        assert orch.last_qa_score is None
        assert orch.last_qa_verdict is None


def test_reset_content_clears_articles_briefs_qa_and_jobs_only(module_reset_client):
    client, container = module_reset_client
    data = seed_full_project(client, container, "content-only")

    resp = client.post(
        f"/api/projects/{data['pid']}/reset-modules/content",
        json={"confirm_domain": "content-only.vn"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["deleted_rows"]["orchestrator_jobs"] == 1
    assert body["deleted_rows"]["job_approvals"] == 1
    assert body["deleted_rows"]["jobs"] == 3  # orch_sys_job + content_job + qa_job

    assert not (data["ws"] / "07_briefs").exists()
    assert not (data["ws"] / "08_articles").exists()
    assert not (data["ws"] / "10_qa_reports").exists()
    # Strategy and monitoring preserved
    assert (data["ws"] / "03_master_keywords.json").is_file()
    assert (data["ws"] / "09_monitoring/tech_audits/2026-12-26_audit.json").is_file()

    with container.db.session() as session:
        assert session.get(JobORM, data["strat_job"]) is not None
        assert session.get(JobORM, data["mon_job"]) is not None
        assert session.get(OrchestratorJobORM, data["orch_job"]) is None


def test_reset_monitoring_preserves_audit_config_and_wipes_audit_db(module_reset_client):
    client, container = module_reset_client
    data = seed_full_project(client, container, "mon-only")

    resp = client.post(
        f"/api/projects/{data['pid']}/reset-modules/monitoring",
        json={"confirm_domain": "mon-only.vn"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["deleted_rows"] == {"jobs": 1}

    # audit_config.json preserved, everything else in 09_monitoring removed
    assert (data["ws"] / "09_monitoring/audit_config.json").is_file()
    assert not (data["ws"] / "09_monitoring/website_audit.sqlite3").exists()
    assert not (data["ws"] / "09_monitoring/tech_audits").exists()
    assert not (data["ws"] / "09_monitoring/gsc_snapshots").exists()
    assert not (data["ws"] / "09_monitoring/tickets").exists()
    assert not (data["ws"] / "09_monitoring/reports").exists()
    assert not (data["ws"] / "09_monitoring/change_log.json").exists()
    # Module 1 & 2 preserved
    assert (data["ws"] / "03_master_keywords.json").is_file()
    assert (data["ws"] / "08_articles/first/article.html").is_file()

    with container.db.session() as session:
        assert session.get(JobORM, data["mon_job"]) is None
        assert session.get(JobORM, data["strat_job"]) is not None
        assert session.get(OrchestratorJobORM, data["orch_job"]) is not None

    after = client.get(f"/api/projects/{data['pid']}/reset-modules/monitoring").json()
    assert after["has_data"] is False


def test_reset_knowledge_and_media_library_only(module_reset_client):
    client, container = module_reset_client
    data = seed_full_project(client, container, "kb-media")

    r_kb = client.post(
        f"/api/projects/{data['pid']}/reset-modules/knowledge",
        json={"confirm_domain": "kb-media.vn"},
    )
    assert r_kb.status_code == 200, r_kb.text
    assert list((data["ws"] / "knowledge_base").iterdir()) == []
    assert not (data["ws"] / "knowledge_registry.json").exists()
    assert (data["ws"] / "source_context.yaml").is_file()
    assert (data["ws"] / "brand_voice.yaml").is_file()
    assert (data["ws"] / "media_library/logo.png").is_file()

    r_media = client.post(
        f"/api/projects/{data['pid']}/reset-modules/media_library",
        json={"confirm_domain": "kb-media.vn"},
    )
    assert r_media.status_code == 200, r_media.text
    assert list((data["ws"] / "media_library").iterdir()) == []
    assert (data["ws"] / "08_articles/first/assets/hero.webp").is_file()


def test_module_reset_busy_guards_only_block_affected_modules(module_reset_client):
    client, container = module_reset_client
    data = seed_full_project(client, container, "busy-mod")

    # 1. Active strategy task blocks strategy & knowledge, NOT monitoring or content
    release = threading.Event()
    fut = container.task_runner.submit(f"strategy:{data['pid']}", release.wait, 15)
    try:
        ov = {m["module_id"]: m for m in client.get(f"/api/projects/{data['pid']}/reset-modules").json()["modules"]}
        assert not ov["strategy"]["can_reset"]
        assert not ov["knowledge"]["can_reset"]
        assert ov["monitoring"]["can_reset"]
        assert ov["content"]["can_reset"]
        assert client.post(
            f"/api/projects/{data['pid']}/reset-modules/strategy",
            json={"confirm_domain": "busy-mod.vn"},
        ).status_code == 409
    finally:
        release.set()
        fut.result(timeout=5)

    # 2. Active website_audit.sqlite3 run blocks monitoring (and full project reset), NOT strategy
    audit_db = data["ws"] / "09_monitoring" / "website_audit.sqlite3"
    with sqlite3.connect(audit_db) as conn:
        conn.execute(
            "UPDATE runs SET status='RUNNING', updated_at=? WHERE run_id=?",
            (datetime.now(timezone.utc).isoformat(), data["audit_run_id"]),
        )
    ov2 = {m["module_id"]: m for m in client.get(f"/api/projects/{data['pid']}/reset-modules").json()["modules"]}
    assert not ov2["monitoring"]["can_reset"]
    assert ov2["strategy"]["can_reset"]
    assert not client.get(f"/api/projects/{data['pid']}/reset-data").json()["can_reset"]
    assert client.post(
        f"/api/projects/{data['pid']}/reset-modules/monitoring",
        json={"confirm_domain": "busy-mod.vn"},
    ).status_code == 409


def test_module_reset_confirmation_origin_and_rollback(module_reset_client, monkeypatch):
    client, container = module_reset_client
    data = seed_full_project(client, container, "guard-mod")
    before = _file_map(data["ws"])

    # Invalid domain, untrusted origin, unknown module
    assert client.post(f"/api/projects/{data['pid']}/reset-modules/strategy", json={"confirm_domain": "wrong.vn"}).status_code == 400
    assert client.post(
        f"/api/projects/{data['pid']}/reset-modules/strategy",
        json={"confirm_domain": "guard-mod.vn"},
        headers={"origin": "https://evil.example"},
    ).status_code == 403
    assert client.post(f"/api/projects/{data['pid']}/reset-modules/invalid", json={"confirm_domain": "guard-mod.vn"}).status_code == 422
    assert _file_map(data["ws"]) == before

    # Rollback on simulated Windows file lock mid-move
    original_move = project_reset.shutil.move

    def fail_midway(source, destination, *args, **kwargs):
        if Path(source).name == "04_keyword_groups.json" and "generated" in Path(destination).parts:
            raise OSError("Simulated file lock")
        return original_move(source, destination, *args, **kwargs)

    monkeypatch.setattr(project_reset.shutil, "move", fail_midway)
    resp = client.post(
        f"/api/projects/{data['pid']}/reset-modules/strategy",
        json={"confirm_domain": "guard-mod.vn"},
    )
    assert resp.status_code == 500
    assert _file_map(data["ws"]) == before
    with container.db.session() as session:
        assert session.get(JobORM, data["strat_job"]) is not None
