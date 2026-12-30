"""Safety Guardrails for Module 4 Orchestrator: Daily Budget, URL Dedup & Safe Publish."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from src.core.config import Settings
from src.core.exceptions import BudgetExceededError, PublishGuardrailError
from src.core.orchestrator_store import OrchestratorStore
from src.core.project_service import ProjectService
from src.core.state_machine import ACTIVE_JOB_STATUSES
from src.models.orchestrator import (
    CMSPublishMode,
    DeduplicationCheckResult,
    OrchestratorJobStatus,
)


class OrchestratorGuardrails:
    """Enforces budget caps, 30-day URL deduplication, and Safe-by-Default publishing."""

    def __init__(
        self,
        *,
        settings: Settings,
        project_service: ProjectService,
        store: OrchestratorStore,
    ) -> None:
        self.settings = settings
        self.project_service = project_service
        self.store = store

    def get_daily_budget_status(self, project_id: str) -> tuple[float, float]:
        """Return `(spent_today_usd, effective_limit_usd)` for `project_id`."""
        project = self.project_service.get_project(project_id)
        effective_limit = min(project.daily_budget_usd, self.settings.max_daily_usd_budget)
        spent_today = self.project_service.get_daily_spend_usd(project.id)
        return spent_today, effective_limit

    def check_daily_budget(
        self,
        project_id: str,
        *,
        job_id: str | None = None,
        system_job_id: str | None = None,
    ) -> tuple[float, float]:
        """Verify daily USD spend is strictly below limit; raise `BudgetExceededError` otherwise."""
        project = self.project_service.get_project(project_id)
        spent, limit = self.get_daily_budget_status(project.id)
        if spent >= limit:
            self.project_service.record_audit_log(
                project_id=project.id,
                job_id=system_job_id,
                actor="guardrails",
                action="orchestrator.budget_guardrail_triggered",
                target_type="orchestrator_job" if job_id else "project",
                target_id=job_id or project.id,
                details={
                    "daily_spent_usd": spent,
                    "daily_limit_usd": limit,
                    "orchestrator_job_id": job_id,
                },
            )
            raise BudgetExceededError(
                f"Daily AI budget guardrail exceeded for project '{project.slug}': "
                f"${spent:.4f} / ${limit:.2f}. Job paused to prevent token overspend."
            )
        return spent, limit

    def check_url_deduplication(
        self,
        project_id: str,
        target_url: str,
        *,
        slug: str | None = None,
        cooldown_days: int | None = None,
        now: datetime | None = None,
    ) -> DeduplicationCheckResult:
        """Prevent duplicate active jobs or re-processing the same URL (or slug for NEW) within cooldown window."""
        days = (
            self.settings.job_dedup_cooldown_days
            if cooldown_days is None
            else max(0, int(cooldown_days))
        )
        ref_now = now or datetime.now(timezone.utc)
        cutoff = ref_now - timedelta(days=days)

        existing_jobs = (
            self.store.find_jobs_by_url(project_id, target_url)
            if (target_url or "").strip()
            else (self.store.find_jobs_by_slug(project_id, slug) if slug else [])
        )
        for job in existing_jobs:
            if job.status in ACTIVE_JOB_STATUSES:
                return DeduplicationCheckResult(
                    is_duplicate=True,
                    reason=(
                        f"URL already has an active job '{job.job_id}' in status "
                        f"'{job.status.value}'."
                    ),
                    conflicting_job_id=job.job_id,
                    conflicting_status=job.status.value,
                )
            if job.status == OrchestratorJobStatus.DEPLOYED_MONITORING:
                finished_at = job.completed_at or job.updated_at
                if finished_at >= cutoff:
                    return DeduplicationCheckResult(
                        is_duplicate=True,
                        reason=(
                            f"URL was already deployed by job '{job.job_id}' on "
                            f"{finished_at.date().isoformat()} (within {days}-day cooldown)."
                        ),
                        conflicting_job_id=job.job_id,
                        conflicting_status=job.status.value,
                    )

        return DeduplicationCheckResult(is_duplicate=False)

    def validate_publish_mode(
        self,
        *,
        project_id: str,
        requested_mode: str | None = None,
        explicit_human_confirm: bool = False,
        job_id: str | None = None,
        system_job_id: str | None = None,
    ) -> CMSPublishMode:
        """Enforce Safe-by-Default Draft-Only publishing unless ALL publish locks are granted."""
        mode = (requested_mode or self.settings.default_cms_publish_mode or "draft").strip().lower()
        if mode not in ("draft", "publish"):
            raise ValueError(f"Unsupported CMS publish mode '{mode}'. Must be 'draft' or 'publish'.")

        if mode == "draft":
            return "draft"

        env_raw = os.getenv("ALLOW_AUTO_PUBLISH_ON_APPROVE")
        env_allowed = (
            env_raw.strip().lower() == "true"
            if env_raw is not None
            else self.settings.allow_auto_publish_on_approve
        )
        _wp_mode, _wp_cfg, _wp_creds, project_allowed = (
            self.project_service.get_connector_runtime_config(project_id, "wordpress")
        )

        if not (env_allowed and project_allowed and explicit_human_confirm):
            reasons: list[str] = []
            if not env_allowed:
                reasons.append("ALLOW_AUTO_PUBLISH_ON_APPROVE is not true")
            if not project_allowed:
                reasons.append("project wordpress connector allow_auto_publish is false")
            if not explicit_human_confirm:
                reasons.append("explicit human publish confirmation (--confirm-publish) missing")

            self.project_service.record_audit_log(
                project_id=project_id,
                job_id=system_job_id,
                actor="guardrails",
                action="orchestrator.publish_mode_blocked",
                target_type="orchestrator_job" if job_id else "project",
                target_id=job_id or project_id,
                details={"requested_mode": mode, "reasons": reasons},
            )
            raise PublishGuardrailError(
                "Blocked CMS publish mode='publish' under Safe-by-Default Guardrail: "
                + "; ".join(reasons)
                + ". Use mode='draft' or explicitly enable all publish safety locks."
            )

        return "publish"
