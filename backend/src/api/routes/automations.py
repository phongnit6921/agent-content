"""FastAPI endpoints for Daily/Weekly Automation Scheduler & Web Dashboard Daily Briefing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.api.deps import AppContainer, get_container, resolve_project
from src.core.automation_tasks import run_daily_morning_briefing
from src.models.automation import (
    AutomationCatchupResponse,
    AutomationOverviewResponse,
    AutomationRunNowResponse,
    AutomationRunRead,
    AutomationScheduleRead,
    AutomationScheduleUpdate,
    DailyBriefingArtifact,
)
from src.stages.monitoring_common import MONITORING_SUBDIR

router = APIRouter(prefix="/api/automations", tags=["Automations"])


def _read_json_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


@router.get("/overview", response_model=AutomationOverviewResponse)
def get_automation_overview(
    project_id: str | None = Query(default=None),
    runs_limit: int = Query(default=60, ge=1, le=200),
    container: AppContainer = Depends(get_container),
) -> AutomationOverviewResponse:
    """Return scheduler status, schedules, recent runs, and latest Daily Briefing."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    return container.automation_engine.get_overview(
        project_id=resolved_pid,
        runs_limit=runs_limit,
    )


@router.get("/schedules", response_model=list[AutomationScheduleRead])
def list_automation_schedules(
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> list[AutomationScheduleRead]:
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    return container.automation_engine.list_schedules(project_id=resolved_pid)


@router.patch("/schedules/{schedule_id}", response_model=AutomationScheduleRead)
def update_automation_schedule(
    schedule_id: str,
    payload: AutomationScheduleUpdate,
    container: AppContainer = Depends(get_container),
) -> AutomationScheduleRead:
    try:
        return container.automation_engine.update_schedule(schedule_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/schedules/{schedule_id}/run-now", response_model=AutomationRunNowResponse)
def run_automation_schedule_now(
    schedule_id: str,
    run_async: bool = Query(default=True),
    container: AppContainer = Depends(get_container),
) -> AutomationRunNowResponse:
    try:
        started, message = container.automation_engine.trigger_now(schedule_id, run_async=run_async)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    schedules = container.automation_engine.list_schedules()
    matched = next((s for s in schedules if s.id == schedule_id), None)
    return AutomationRunNowResponse(
        schedule_id=schedule_id,
        task_type=matched.task_type if matched else "",
        started=started,
        message=message,
    )


@router.post("/run-due", response_model=AutomationCatchupResponse)
def trigger_due_automations(
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> AutomationCatchupResponse:
    """Manually trigger misfire catch-up check for all due/missed schedules today."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    submitted = container.automation_engine.tick(project_id=resolved_pid)
    msg = (
        f"Đã kích hoạt chạy bù {len(submitted)} tác vụ đến hạn."
        if submitted
        else "Tất cả tác vụ đến hạn trong ngày đều đã chạy hoặc đang chạy."
    )
    return AutomationCatchupResponse(
        triggered_count=len(submitted),
        schedule_ids=submitted,
        message=msg,
    )


@router.get("/runs", response_model=list[AutomationRunRead])
def list_automation_runs(
    project_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=80, ge=1, le=200),
    container: AppContainer = Depends(get_container),
) -> list[AutomationRunRead]:
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    return container.automation_engine.list_runs(
        project_id=resolved_pid,
        status_filter=status_filter,
        limit=limit,
    )


@router.get("/briefing/latest", response_model=DailyBriefingArtifact | None)
def get_latest_daily_briefing(
    container: AppContainer = Depends(get_container),
) -> DailyBriefingArtifact | None:
    return container.automation_engine.get_latest_briefing()


@router.post("/briefing/refresh", response_model=DailyBriefingArtifact)
def refresh_daily_briefing_now(
    use_ai_summary: bool = Query(default=False),
    container: AppContainer = Depends(get_container),
) -> DailyBriefingArtifact:
    """Synchronously rebuild today's Daily Briefing for immediate Dashboard viewing."""
    run_daily_morning_briefing(
        container.automation_engine.ctx,
        {"use_ai_summary": use_ai_summary},
    )
    briefing = container.automation_engine.get_latest_briefing()
    if briefing is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Không thể tạo Bản tin hàng ngày.",
        )
    return briefing


@router.get("/projects/{project_id}/signals")
def get_project_automation_signals(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    """Return latest Canary Watchdog, Queue Watchdog & Internal Link Opportunities for a project."""
    project = resolve_project(project_id, container)
    ws = container.project_service.project_workspace_dir(project.slug)
    mon = ws / MONITORING_SUBDIR
    return {
        "project_id": project.id,
        "project_slug": project.slug,
        "canary_check": _read_json_file(mon / "canary_checks" / "latest.json"),
        "queue_watchdog": _read_json_file(mon / "queue_watchdog_latest.json"),
        "internal_link_opportunities": _read_json_file(mon / "internal_link_opportunities.json"),
    }
