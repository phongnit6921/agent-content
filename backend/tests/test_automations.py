"""Unit & API integration tests for Daily/Weekly Automation Engine & Web Dashboard Briefing."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from src.api.deps import build_container
from src.api.server import create_app
from src.core.automation_engine import compute_current_and_next_occurrence
from src.core.automation_tasks import (
    run_daily_housekeeping,
    run_daily_internal_link_radar,
    run_daily_morning_briefing,
    run_daily_queue_watchdog,
)
from src.core.config import Settings
from src.models.automation import AutomationScheduleUpdate
from src.models.project import ProjectCreate


def _make_test_env(tmp_path: Path):
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    # Copy minimal ai_routing.yaml from real repo so AIRouter loads cleanly
    real_cfg = Path(__file__).resolve().parents[2] / "config" / "ai_routing.yaml"
    if real_cfg.is_file():
        (tmp_path / "config" / "ai_routing.yaml").write_text(
            real_cfg.read_text(encoding="utf-8"), encoding="utf-8"
        )
    real_qa = Path(__file__).resolve().parents[2] / "config" / "qa_rubric.yaml"
    if real_qa.is_file():
        (tmp_path / "config" / "qa_rubric.yaml").write_text(
            real_qa.read_text(encoding="utf-8"), encoding="utf-8"
        )
    settings = Settings(
        repo_root=tmp_path,
        DATABASE_PATH=str(tmp_path / "data" / "system.db"),
        LOCAL_API_TOKEN="",
    )
    container = build_container(repo_root=tmp_path, settings=settings)
    proj = container.project_service.create_project(
        ProjectCreate(name="Demo Clinic", slug="demo-clinic", domain="https://demo.vn"),
        actor="test",
    )
    return container, proj


def test_occurrence_math_daily_and_weekly() -> None:
    # 2026-12-28 is a Monday; 10:00 VN = 03:00 UTC
    now_utc = datetime(2026, 12, 28, 3, 0, 0, tzinfo=timezone.utc)
    recent, nxt = compute_current_and_next_occurrence(
        cadence="daily",
        run_time="08:30",
        day_of_week=None,
        tz_name="Asia/Ho_Chi_Minh",
        now_utc=now_utc,
    )
    assert recent == datetime(2026, 12, 28, 1, 30, 0, tzinfo=timezone.utc)
    assert nxt == datetime(2026, 12, 29, 1, 30, 0, tzinfo=timezone.utc)

    # Weekly Monday 10:00 VN when now is Monday 10:00 VN -> recent is today 03:00 UTC, next is +7d
    w_recent, w_next = compute_current_and_next_occurrence(
        cadence="weekly",
        run_time="10:00",
        day_of_week=0,
        tz_name="Asia/Ho_Chi_Minh",
        now_utc=now_utc,
    )
    assert w_recent == datetime(2026, 12, 28, 3, 0, 0, tzinfo=timezone.utc)
    assert w_next == datetime(2027, 1, 4, 3, 0, 0, tzinfo=timezone.utc)


def test_default_schedules_and_misfire_catchup(tmp_path: Path) -> None:
    container, proj = _make_test_env(tmp_path)
    try:
        schedules = container.automation_engine.list_schedules()
        # 2 global + 8 project = 10 schedules
        assert len(schedules) == 10
        auto_write = next(s for s in schedules if s.task_type == "daily_auto_write_drip")
        assert auto_write.enabled is False  # Safety: auto-write defaults OFF
        housekeeping = next(s for s in schedules if s.task_type == "daily_housekeeping")
        assert housekeeping.enabled is True

        # Update run_time and verify validation
        updated = container.automation_engine.update_schedule(
            housekeeping.id,
            AutomationScheduleUpdate(run_time="07:45", misfire_grace_minutes=600),
        )
        assert updated.run_time == "07:45"
        assert updated.misfire_grace_minutes == 600

        # Execute housekeeping + briefing synchronously
        hk_out = run_daily_housekeeping(
            container.automation_engine.ctx,
            {"backup_keep_days": 7, "cache_max_age_days": 1, "check_connectors": False},
        )
        assert hk_out.status == "completed"
        assert (tmp_path / "data" / "backups").is_dir()

        qw_out = run_daily_queue_watchdog(
            container.automation_engine.ctx,
            proj,
            {"stale_hours": 24, "auto_retry_transient": False},
        )
        assert qw_out.status == "completed"

        il_out = run_daily_internal_link_radar(
            container.automation_engine.ctx,
            proj,
            {"lookback_days": 14, "max_suggestions_per_target": 5},
        )
        assert il_out.status == "completed"

        br_out = run_daily_morning_briefing(
            container.automation_engine.ctx,
            {"use_ai_summary": False},
        )
        assert br_out.status == "completed"
        briefing = container.automation_engine.get_latest_briefing()
        assert briefing is not None
        assert briefing.total_projects == 1
        assert briefing.projects[0].project_slug == "demo-clinic"
    finally:
        container.close()


def test_automations_api_endpoints(tmp_path: Path) -> None:
    container, proj = _make_test_env(tmp_path)
    app = create_app(repo_root=tmp_path, container=container)
    try:
        with TestClient(app) as client:
            resp = client.get("/api/automations/overview")
            assert resp.status_code == 200
            data = resp.json()
            assert data["status"]["total_schedules_count"] == 10
            assert len(data["schedules"]) == 10

            # Refresh briefing synchronously
            b_resp = client.post("/api/automations/briefing/refresh")
            assert b_resp.status_code == 200
            b_data = b_resp.json()
            assert b_data["total_projects"] == 1

            # Trigger housekeeping synchronously via run-now?run_async=false
            hk_sched = next(s for s in data["schedules"] if s["task_type"] == "daily_housekeeping")
            run_resp = client.post(
                f"/api/automations/schedules/{hk_sched['id']}/run-now?run_async=false"
            )
            assert run_resp.status_code == 200
            assert run_resp.json()["started"] is True

            # Verify runs list records the execution
            runs_resp = client.get("/api/automations/runs")
            assert runs_resp.status_code == 200
            runs = runs_resp.json()
            assert len(runs) >= 1
            assert runs[0]["task_type"] == "daily_housekeeping"
            assert runs[0]["status"] == "completed"

            # Verify signals endpoint
            sig_resp = client.get(f"/api/automations/projects/{proj.id}/signals")
            assert sig_resp.status_code == 200
            assert sig_resp.json()["project_slug"] == "demo-clinic"
    finally:
        container.close()
