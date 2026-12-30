"""In-process FastAPI Daily/Weekly Automation Scheduler with Windows Daytime Misfire Catch-up."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone, tzinfo
import json
import logging
import threading
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select

from src.clients.ai_router import AIRouter
from src.clients.factory import ConnectorFactory
from src.core.automation_tasks import (
    AutomationContext,
    TaskOutcome,
    load_latest_briefing,
    run_daily_auto_write_drip,
    run_daily_canary_tech_watchdog,
    run_daily_competitor_radar,
    run_daily_gsc_ga4_pulse,
    run_daily_housekeeping,
    run_daily_internal_link_radar,
    run_daily_morning_briefing,
    run_daily_queue_watchdog,
    run_daily_wp_sync_and_changelog,
    run_weekly_deep_audit_and_report,
)
from src.core.config import Settings
from src.core.database import DatabaseManager
from src.core.db_models import AutomationRunORM, AutomationScheduleORM, CostLogORM, ProjectORM
from src.core.orchestrator import SEOOrchestrator
from src.core.project_service import ProjectService
from src.models.automation import (
    AUTOMATION_TASK_CATALOG,
    GLOBAL_TASK_ORDER,
    PROJECT_TASK_ORDER,
    AutomationOverviewResponse,
    AutomationRunRead,
    AutomationScheduleRead,
    AutomationScheduleUpdate,
    AutomationSchedulerStatus,
    AutomationTaskType,
    AutomationTriggerType,
    DailyBriefingArtifact,
)

logger = logging.getLogger(__name__)

DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh"


def resolve_tz(tz_name: str | None) -> tzinfo:
    """Resolve IANA timezone safely on Windows (with UTC+7 fallback for Vietnam if tzdata is absent)."""
    name = (tz_name or DEFAULT_TIMEZONE).strip()
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        if name in ("Asia/Ho_Chi_Minh", "Asia/Saigon", "Asia/Bangkok", "Asia/Jakarta"):
            return timezone(timedelta(hours=7))
        return timezone.utc


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_hhmm(run_time: str) -> tuple[int, int]:
    parts = (run_time or "08:30").strip().split(":")
    if len(parts) != 2:
        return 8, 30
    try:
        hh = max(0, min(23, int(parts[0])))
        mm = max(0, min(59, int(parts[1])))
        return hh, mm
    except ValueError:
        return 8, 30


def compute_current_and_next_occurrence(
    *,
    cadence: str,
    run_time: str,
    day_of_week: int | None,
    tz_name: str,
    now_utc: datetime | None = None,
) -> tuple[datetime, datetime]:
    """Return `(most_recent_scheduled_utc, next_future_scheduled_utc)` relative to `now_utc`."""
    ref_utc = _ensure_utc(now_utc) or datetime.now(timezone.utc)
    tz = resolve_tz(tz_name)
    local_now = ref_utc.astimezone(tz)
    hh, mm = parse_hhmm(run_time)

    if cadence == "weekly":
        target_dow = 0 if day_of_week is None else max(0, min(6, int(day_of_week)))
        days_since = (local_now.weekday() - target_dow) % 7
        candidate_local = (local_now - timedelta(days=days_since)).replace(
            hour=hh, minute=mm, second=0, microsecond=0
        )
        if candidate_local <= local_now:
            most_recent_local = candidate_local
            next_local = candidate_local + timedelta(days=7)
        else:
            most_recent_local = candidate_local - timedelta(days=7)
            next_local = candidate_local
    else:
        today_local = local_now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if today_local <= local_now:
            most_recent_local = today_local
            next_local = today_local + timedelta(days=1)
        else:
            most_recent_local = today_local - timedelta(days=1)
            next_local = today_local

    return most_recent_local.astimezone(timezone.utc), next_local.astimezone(timezone.utc)


class AutomationEngine:
    """Manages SQLite automation schedules, misfire catch-up on Windows startup, and sequential execution."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseManager,
        project_service: ProjectService,
        ai_router: AIRouter,
        connector_factory: ConnectorFactory,
        orchestrator: SEOOrchestrator,
        poll_interval_seconds: float = 30.0,
        startup_delay_seconds: float = 12.0,
    ) -> None:
        self.ctx = AutomationContext(
            settings=settings,
            db=db,
            project_service=project_service,
            ai_router=ai_router,
            connector_factory=connector_factory,
            orchestrator=orchestrator,
        )
        self.poll_interval_seconds = max(5.0, float(poll_interval_seconds))
        self.startup_delay_seconds = max(0.0, float(startup_delay_seconds))

        # Dedicated single-worker executor so daily automations run smoothly one-by-one
        # without starving user-triggered UI jobs or Playwright RAM.
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="seo-auto")
        self._lock = threading.Lock()
        self._active_schedule_ids: set[str] = set()
        self._stop_event = threading.Event()
        self._loop_thread: threading.Thread | None = None
        self._last_tick_at: datetime | None = None

    @property
    def is_running(self) -> bool:
        return bool(self._loop_thread is not None and self._loop_thread.is_alive())

    # ==========================================================================
    # LIFECYCLE (FASTAPI LIFESPAN)
    # ==========================================================================
    def start(self) -> None:
        """Seed default schedules, recover interrupted runs, and launch background ticker."""
        self.ensure_default_schedules()
        self._recover_interrupted_runs()
        if self.is_running:
            return
        self._stop_event.clear()
        self._loop_thread = threading.Thread(
            target=self._scheduler_loop,
            name="seo-auto-ticker",
            daemon=True,
        )
        self._loop_thread.start()
        logger.info("AutomationEngine started (poll=%ss, startup_delay=%ss).", self.poll_interval_seconds, self.startup_delay_seconds)

    def stop(self) -> None:
        self._stop_event.set()
        if self._loop_thread is not None and self._loop_thread.is_alive():
            self._loop_thread.join(timeout=3.0)
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _scheduler_loop(self) -> None:
        if self.startup_delay_seconds > 0:
            if self._stop_event.wait(self.startup_delay_seconds):
                return
        while not self._stop_event.is_set():
            try:
                self.ensure_default_schedules()
                self.tick()
            except Exception as exc:
                logger.exception("AutomationEngine tick error: %s", exc)
            if self._stop_event.wait(self.poll_interval_seconds):
                break

    def _recover_interrupted_runs(self) -> None:
        """Mark any leftover `running`/`queued` automation runs from a crashed session as failed."""
        now_utc = datetime.now(timezone.utc)
        with self.ctx.db.session() as sess:
            stuck = sess.scalars(
                select(AutomationRunORM).where(AutomationRunORM.status.in_(("running", "queued")))
            ).all()
            for r in stuck:
                r.status = "failed"
                r.error_message = "Tác vụ bị gián đoạn khi tắt máy chủ."
                r.finished_at = now_utc
                sched = sess.get(AutomationScheduleORM, r.schedule_id)
                if sched and sched.last_run_status == "running":
                    sched.last_run_status = "failed"
                    sched.last_run_summary = r.error_message

    # ==========================================================================
    # SCHEDULE PROVISIONING & CRUD
    # ==========================================================================
    def ensure_default_schedules(self) -> int:
        """Idempotently ensure global and active-project default schedules exist."""
        created = 0
        now_utc = datetime.now(timezone.utc)
        projects = self.ctx.project_service.list_projects(include_archived=False)

        with self.ctx.db.session() as sess:
            existing_rows = sess.scalars(select(AutomationScheduleORM)).all()
            existing_keys = {(r.project_id, r.task_type) for r in existing_rows}

            # Global schedules
            for task_type in GLOBAL_TASK_ORDER:
                if (None, task_type) in existing_keys:
                    continue
                defn = AUTOMATION_TASK_CATALOG[task_type]
                _recent, next_dt = compute_current_and_next_occurrence(
                    cadence=defn.default_cadence,
                    run_time=defn.default_run_time,
                    day_of_week=defn.default_day_of_week,
                    tz_name=DEFAULT_TIMEZONE,
                    now_utc=now_utc,
                )
                sess.add(
                    AutomationScheduleORM(
                        project_id=None,
                        task_type=defn.task_type,
                        scope="global",
                        display_name=defn.display_name,
                        description=defn.description,
                        cadence=defn.default_cadence,
                        run_time=defn.default_run_time,
                        day_of_week=defn.default_day_of_week,
                        timezone=DEFAULT_TIMEZONE,
                        enabled=defn.default_enabled,
                        uses_ai=defn.uses_ai,
                        misfire_grace_minutes=defn.default_misfire_grace_minutes,
                        max_daily_auto_usd=defn.default_max_daily_auto_usd,
                        config_json=json.dumps(defn.default_config, ensure_ascii=False),
                        next_run_at=next_dt,
                    )
                )
                created += 1

            # Project schedules
            for proj in projects:
                for task_type in PROJECT_TASK_ORDER:
                    if (proj.id, task_type) in existing_keys:
                        continue
                    defn = AUTOMATION_TASK_CATALOG[task_type]
                    _recent, next_dt = compute_current_and_next_occurrence(
                        cadence=defn.default_cadence,
                        run_time=defn.default_run_time,
                        day_of_week=defn.default_day_of_week,
                        tz_name=DEFAULT_TIMEZONE,
                        now_utc=now_utc,
                    )
                    sess.add(
                        AutomationScheduleORM(
                            project_id=proj.id,
                            task_type=defn.task_type,
                            scope="project",
                            display_name=defn.display_name,
                            description=defn.description,
                            cadence=defn.default_cadence,
                            run_time=defn.default_run_time,
                            day_of_week=defn.default_day_of_week,
                            timezone=DEFAULT_TIMEZONE,
                            enabled=defn.default_enabled,
                            uses_ai=defn.uses_ai,
                            misfire_grace_minutes=defn.default_misfire_grace_minutes,
                            max_daily_auto_usd=defn.default_max_daily_auto_usd,
                            config_json=json.dumps(defn.default_config, ensure_ascii=False),
                            next_run_at=next_dt,
                        )
                    )
                    created += 1
        return created

    def _to_schedule_read(
        self,
        row: AutomationScheduleORM,
        proj_map: dict[str, tuple[str, str]],
    ) -> AutomationScheduleRead:
        defn = AUTOMATION_TASK_CATALOG.get(row.task_type)  # type: ignore[arg-type]
        slug, name = proj_map.get(row.project_id or "", (None, None)) if row.project_id else (None, None)
        try:
            cfg = json.loads(row.config_json or "{}")
            if not isinstance(cfg, dict):
                cfg = {}
        except Exception:
            cfg = {}
        with self._lock:
            running = row.id in self._active_schedule_ids
        return AutomationScheduleRead(
            id=row.id,
            project_id=row.project_id,
            project_slug=slug,
            project_name=name,
            task_type=row.task_type,  # type: ignore[arg-type]
            scope=row.scope,  # type: ignore[arg-type]
            category=defn.category if defn else "monitoring",
            display_name=row.display_name,
            description=row.description,
            cadence=row.cadence,  # type: ignore[arg-type]
            run_time=row.run_time,
            day_of_week=row.day_of_week,
            timezone=row.timezone,
            enabled=row.enabled,
            uses_ai=row.uses_ai,
            misfire_grace_minutes=row.misfire_grace_minutes,
            max_daily_auto_usd=row.max_daily_auto_usd,
            config=cfg,
            is_running=running,
            last_run_at=_ensure_utc(row.last_run_at),
            last_run_status=row.last_run_status,
            last_run_summary=row.last_run_summary,
            next_run_at=_ensure_utc(row.next_run_at),
            updated_at=_ensure_utc(row.updated_at) or datetime.now(timezone.utc),
        )

    def _to_run_read(
        self,
        row: AutomationRunORM,
        proj_map: dict[str, tuple[str, str]],
    ) -> AutomationRunRead:
        defn = AUTOMATION_TASK_CATALOG.get(row.task_type)  # type: ignore[arg-type]
        slug, name = proj_map.get(row.project_id or "", (None, None)) if row.project_id else (None, None)
        try:
            metrics = json.loads(row.metrics_json or "{}")
            if not isinstance(metrics, dict):
                metrics = {}
        except Exception:
            metrics = {}
        started = _ensure_utc(row.started_at) or datetime.now(timezone.utc)
        finished = _ensure_utc(row.finished_at)
        dur = round((finished - started).total_seconds(), 2) if finished else None
        return AutomationRunRead(
            id=row.id,
            schedule_id=row.schedule_id,
            project_id=row.project_id,
            project_slug=slug,
            project_name=name,
            task_type=row.task_type,
            display_name=defn.display_name if defn else row.task_type,
            trigger_type=row.trigger_type,  # type: ignore[arg-type]
            status=row.status,  # type: ignore[arg-type]
            summary_text=row.summary_text or "",
            metrics=metrics,
            error_message=row.error_message,
            cost_usd=float(row.cost_usd or 0.0),
            tokens_used=int(row.tokens_used or 0),
            started_at=started,
            finished_at=finished,
            duration_seconds=dur,
        )

    def _project_lookup(self) -> dict[str, tuple[str, str]]:
        with self.ctx.db.session() as sess:
            rows = sess.execute(select(ProjectORM.id, ProjectORM.slug, ProjectORM.name)).all()
        return {r[0]: (r[1], r[2]) for r in rows}

    def list_schedules(self, project_id: str | None = None) -> list[AutomationScheduleRead]:
        self.ensure_default_schedules()
        proj_map = self._project_lookup()
        order_index: dict[str, int] = {
            t: idx for idx, t in enumerate([*GLOBAL_TASK_ORDER, *PROJECT_TASK_ORDER])
        }
        with self.ctx.db.session() as sess:
            stmt = select(AutomationScheduleORM)
            if project_id is not None:
                stmt = stmt.where(
                    (AutomationScheduleORM.project_id == project_id)
                    | (AutomationScheduleORM.project_id.is_(None))
                )
            rows = sess.scalars(stmt).all()
        items = [self._to_schedule_read(r, proj_map) for r in rows]
        items.sort(key=lambda s: (0 if s.scope == "global" else 1, s.project_slug or "", order_index.get(s.task_type, 99)))
        return items

    def update_schedule(
        self, schedule_id: str, patch: AutomationScheduleUpdate
    ) -> AutomationScheduleRead:
        proj_map = self._project_lookup()
        now_utc = datetime.now(timezone.utc)
        with self.ctx.db.session() as sess:
            row = sess.get(AutomationScheduleORM, schedule_id)
            if row is None:
                raise KeyError(f"Automation schedule '{schedule_id}' not found.")
            if patch.enabled is not None:
                row.enabled = patch.enabled
            if patch.cadence is not None:
                row.cadence = patch.cadence
                if patch.cadence == "weekly" and row.day_of_week is None:
                    row.day_of_week = 0
            if patch.run_time is not None:
                row.run_time = patch.run_time
            if patch.day_of_week is not None:
                row.day_of_week = patch.day_of_week
            if patch.misfire_grace_minutes is not None:
                row.misfire_grace_minutes = patch.misfire_grace_minutes
            if patch.max_daily_auto_usd is not None:
                row.max_daily_auto_usd = patch.max_daily_auto_usd
            if patch.config is not None:
                existing_cfg = json.loads(row.config_json or "{}")
                if not isinstance(existing_cfg, dict):
                    existing_cfg = {}
                existing_cfg.update(patch.config)
                row.config_json = json.dumps(existing_cfg, ensure_ascii=False)

            _recent, next_dt = compute_current_and_next_occurrence(
                cadence=row.cadence,
                run_time=row.run_time,
                day_of_week=row.day_of_week,
                tz_name=row.timezone,
                now_utc=now_utc,
            )
            row.next_run_at = next_dt
            sess.flush()
            return self._to_schedule_read(row, proj_map)

    def list_runs(
        self,
        *,
        project_id: str | None = None,
        status_filter: str | None = None,
        limit: int = 80,
    ) -> list[AutomationRunRead]:
        proj_map = self._project_lookup()
        with self.ctx.db.session() as sess:
            stmt = select(AutomationRunORM).order_by(AutomationRunORM.started_at.desc()).limit(limit)
            if project_id is not None:
                stmt = stmt.where(
                    (AutomationRunORM.project_id == project_id)
                    | (AutomationRunORM.project_id.is_(None))
                )
            if status_filter and status_filter.strip().lower() != "all":
                stmt = stmt.where(AutomationRunORM.status == status_filter.strip().lower())
            rows = sess.scalars(stmt).all()
        return [self._to_run_read(r, proj_map) for r in rows]

    def get_overview(
        self,
        *,
        project_id: str | None = None,
        runs_limit: int = 60,
    ) -> AutomationOverviewResponse:
        schedules = self.list_schedules(project_id=project_id)
        recent_runs = self.list_runs(project_id=project_id, limit=runs_limit)
        briefing = load_latest_briefing(self.ctx.settings)

        start_utc = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        with self.ctx.db.session() as sess:
            today_runs = sess.scalars(
                select(AutomationRunORM).where(AutomationRunORM.started_at >= start_utc)
            ).all()

        with self._lock:
            active_count = len(self._active_schedule_ids)

        status_obj = AutomationSchedulerStatus(
            engine_running=self.is_running,
            timezone=DEFAULT_TIMEZONE,
            active_run_count=active_count,
            enabled_schedules_count=sum(1 for s in schedules if s.enabled),
            total_schedules_count=len(schedules),
            runs_today_completed=sum(1 for r in today_runs if r.status == "completed"),
            runs_today_failed=sum(1 for r in today_runs if r.status == "failed"),
            runs_today_skipped=sum(1 for r in today_runs if r.status == "skipped"),
            auto_spend_today_usd=round(sum(float(r.cost_usd or 0.0) for r in today_runs), 4),
            auto_tokens_today=sum(int(r.tokens_used or 0) for r in today_runs),
            last_tick_at=self._last_tick_at,
        )
        return AutomationOverviewResponse(
            status=status_obj,
            schedules=schedules,
            recent_runs=recent_runs,
            latest_briefing=briefing,
        )

    def get_latest_briefing(self) -> DailyBriefingArtifact | None:
        return load_latest_briefing(self.ctx.settings)

    # ==========================================================================
    # TICK, MISFIRE CATCH-UP & EXECUTION
    # ==========================================================================
    def tick(self, *, now_utc: datetime | None = None, project_id: str | None = None) -> list[str]:
        """Evaluate all enabled schedules and submit due / misfired schedules sequentially."""
        ref_utc = _ensure_utc(now_utc) or datetime.now(timezone.utc)
        self._last_tick_at = ref_utc
        due_items: list[tuple[str, AutomationTriggerType, int]] = []

        order_index: dict[str, int] = {
            t: idx for idx, t in enumerate(
                [
                    "daily_housekeeping",
                    "daily_gsc_ga4_pulse",
                    "daily_competitor_radar",
                    "daily_wp_sync_and_changelog",
                    "daily_canary_tech_watchdog",
                    "daily_queue_watchdog",
                    "daily_internal_link_radar",
                    "daily_morning_briefing",
                    "daily_auto_write_drip",
                    "weekly_deep_audit_and_report",
                ]
            )
        }

        with self.ctx.db.session() as sess:
            stmt = select(AutomationScheduleORM).where(AutomationScheduleORM.enabled.is_(True))
            if project_id is not None:
                stmt = stmt.where(
                    (AutomationScheduleORM.project_id == project_id)
                    | (AutomationScheduleORM.project_id.is_(None))
                )
            schedules = sess.scalars(stmt).all()

            for sched in schedules:
                most_recent_utc, next_utc = compute_current_and_next_occurrence(
                    cadence=sched.cadence,
                    run_time=sched.run_time,
                    day_of_week=sched.day_of_week,
                    tz_name=sched.timezone,
                    now_utc=ref_utc,
                )
                sched.next_run_at = next_utc

                last_run = _ensure_utc(sched.last_run_at)
                if last_run is not None and last_run >= most_recent_utc:
                    continue

                delay_seconds = (ref_utc - most_recent_utc).total_seconds()
                grace_seconds = max(0, int(sched.misfire_grace_minutes)) * 60
                if 0 <= delay_seconds <= grace_seconds:
                    trigger: AutomationTriggerType = (
                        "scheduled" if delay_seconds <= 300 else "misfire_catchup"
                    )
                    due_items.append((sched.id, trigger, order_index.get(sched.task_type, 99)))

        due_items.sort(key=lambda x: x[2])
        submitted: list[str] = []
        for sched_id, trigger, _ord in due_items:
            if self._submit_schedule(sched_id, trigger=trigger):
                submitted.append(sched_id)
        return submitted

    def trigger_now(self, schedule_id: str, *, run_async: bool = True) -> tuple[bool, str]:
        with self.ctx.db.session() as sess:
            sched = sess.get(AutomationScheduleORM, schedule_id)
            if sched is None:
                raise KeyError(f"Automation schedule '{schedule_id}' not found.")
            task_type = sched.task_type

        if not run_async:
            self._execute_schedule_sync(schedule_id, trigger="manual")
            return True, f"Đã chạy xong tác vụ '{task_type}'."

        started = self._submit_schedule(schedule_id, trigger="manual")
        if not started:
            return False, f"Tác vụ '{task_type}' đang chạy rồi, bỏ qua yêu cầu trùng."
        return True, f"Đã đưa tác vụ '{task_type}' vào hàng đợi chạy ngay."

    def _submit_schedule(
        self, schedule_id: str, *, trigger: AutomationTriggerType
    ) -> bool:
        with self._lock:
            if schedule_id in self._active_schedule_ids:
                return False
            self._active_schedule_ids.add(schedule_id)

        def _worker() -> None:
            try:
                self._execute_schedule_sync(schedule_id, trigger=trigger)
            finally:
                with self._lock:
                    self._active_schedule_ids.discard(schedule_id)

        self._executor.submit(_worker)
        return True

    def _cost_snapshot(self, project_id: str | None) -> tuple[float, int]:
        with self.ctx.db.session() as sess:
            stmt = select(
                func.coalesce(func.sum(CostLogORM.estimated_usd), 0.0),
                func.coalesce(func.sum(CostLogORM.tokens_in + CostLogORM.tokens_out), 0),
            )
            if project_id is not None:
                stmt = stmt.where(CostLogORM.project_id == project_id)
            row = sess.execute(stmt).one()
        return float(row[0] or 0.0), int(row[1] or 0)

    def _execute_schedule_sync(
        self, schedule_id: str, *, trigger: AutomationTriggerType
    ) -> AutomationRunRead:
        started_utc = datetime.now(timezone.utc)
        proj_map = self._project_lookup()

        with self.ctx.db.session() as sess:
            sched = sess.get(AutomationScheduleORM, schedule_id)
            if sched is None:
                raise KeyError(f"Automation schedule '{schedule_id}' not found.")
            task_type: AutomationTaskType = sched.task_type  # type: ignore[arg-type]
            project_id = sched.project_id
            max_daily_auto_usd = float(sched.max_daily_auto_usd or 0.0)
            try:
                config = json.loads(sched.config_json or "{}")
                if not isinstance(config, dict):
                    config = {}
            except Exception:
                config = {}

            run_row = AutomationRunORM(
                schedule_id=sched.id,
                project_id=project_id,
                task_type=task_type,
                trigger_type=trigger,
                status="running",
                summary_text="Đang thực thi...",
                metrics_json="{}",
                started_at=started_utc,
            )
            sess.add(run_row)
            sched.last_run_at = started_utc
            sched.last_run_status = "running"
            sched.last_run_summary = "Đang thực thi..."
            sess.flush()
            run_id = run_row.id

        cost_before_usd, tokens_before = self._cost_snapshot(project_id)

        try:
            outcome = self._dispatch_task(
                task_type=task_type,
                project_id=project_id,
                config=config,
                max_daily_auto_usd=max_daily_auto_usd,
            )
        except Exception as exc:
            logger.exception("Automation task '%s' (schedule=%s) failed: %s", task_type, schedule_id, exc)
            outcome = TaskOutcome(
                status="failed",
                summary=f"Lỗi khi chạy tác vụ: {exc}",
                metrics={},
                error=str(exc),
            )

        cost_after_usd, tokens_after = self._cost_snapshot(project_id)
        delta_usd = max(0.0, round(cost_after_usd - cost_before_usd, 6))
        delta_tokens = max(0, tokens_after - tokens_before)
        finished_utc = datetime.now(timezone.utc)

        with self.ctx.db.session() as sess:
            run_row = sess.get(AutomationRunORM, run_id)
            sched = sess.get(AutomationScheduleORM, schedule_id)
            if run_row is not None:
                run_row.status = outcome.status
                run_row.summary_text = outcome.summary
                run_row.metrics_json = json.dumps(outcome.metrics, ensure_ascii=False, default=str)
                run_row.error_message = outcome.error
                run_row.cost_usd = delta_usd
                run_row.tokens_used = delta_tokens
                run_row.finished_at = finished_utc
            if sched is not None:
                sched.last_run_at = started_utc
                sched.last_run_status = outcome.status
                sched.last_run_summary = outcome.summary
                _recent, next_dt = compute_current_and_next_occurrence(
                    cadence=sched.cadence,
                    run_time=sched.run_time,
                    day_of_week=sched.day_of_week,
                    tz_name=sched.timezone,
                    now_utc=finished_utc,
                )
                sched.next_run_at = next_dt
            sess.flush()
            assert run_row is not None
            return self._to_run_read(run_row, proj_map)

    def _dispatch_task(
        self,
        *,
        task_type: AutomationTaskType,
        project_id: str | None,
        config: dict[str, Any],
        max_daily_auto_usd: float,
    ) -> TaskOutcome:
        if task_type == "daily_housekeeping":
            return run_daily_housekeeping(self.ctx, config)
        if task_type == "daily_morning_briefing":
            return run_daily_morning_briefing(self.ctx, config)

        if not project_id:
            return TaskOutcome(status="failed", summary="Thiếu project_id cho tác vụ cấp dự án.", error="missing_project_id")
        project = self.ctx.project_service.get_project(project_id)
        if project.status != "active":
            return TaskOutcome(
                status="skipped",
                summary=f"Bỏ qua [{project.slug}]: dự án đang ở trạng thái {project.status}.",
            )

        if task_type == "daily_gsc_ga4_pulse":
            return run_daily_gsc_ga4_pulse(self.ctx, project, config)
        if task_type == "daily_competitor_radar":
            return run_daily_competitor_radar(self.ctx, project, config)
        if task_type == "daily_wp_sync_and_changelog":
            return run_daily_wp_sync_and_changelog(self.ctx, project, config)
        if task_type == "daily_canary_tech_watchdog":
            return run_daily_canary_tech_watchdog(self.ctx, project, config)
        if task_type == "daily_queue_watchdog":
            return run_daily_queue_watchdog(self.ctx, project, config)
        if task_type == "daily_internal_link_radar":
            return run_daily_internal_link_radar(self.ctx, project, config)
        if task_type == "daily_auto_write_drip":
            return run_daily_auto_write_drip(
                self.ctx, project, config, max_daily_auto_usd=max_daily_auto_usd
            )
        if task_type == "weekly_deep_audit_and_report":
            return run_weekly_deep_audit_and_report(self.ctx, project, config)

        return TaskOutcome(
            status="failed",
            summary=f"Không hỗ trợ loại tác vụ '{task_type}'.",
            error=f"unsupported_task:{task_type}",
        )
