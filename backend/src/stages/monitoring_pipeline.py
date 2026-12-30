"""Module 3 Technical Audit & Performance Monitoring Pipeline Runners (Stages 14 -> 18)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from src.clients.ai_router import AIRouter
from src.clients.factory import ConnectorFactory
from src.core.config import Settings
from src.core.project_service import ProjectService
from src.models.connectors import NotifyResult
from src.models.monitoring import (
    ActionTicketsArtifact,
    ChangeActionType,
    ChangeLogEntry,
    ChangeLogImpactSummary,
    CompetitorWatchSummary,
    ExecutiveSummaryLLMResponse,
    PerformanceSnapshotArtifact,
    TechAuditArtifact,
)
from src.stages.monitoring_common import MonitoringRuntime
from src.stages.stage14_perf_decay import run_stage14_perf_decay
from src.stages.stage15_tech_audit import run_stage15_tech_audit
from src.stages.stage16_changelog_impact import (
    record_change_log_entry,
    run_stage16_changelog_impact,
)
from src.stages.stage17_competitor_watch import run_stage17_competitor_watch
from src.stages.stage18_tickets_alerting import run_stage18_tickets_alerting


@dataclass
class MonitoringPipelineResult:
    """Structured result returned after executing full Module 3 (Stages 14 -> 18)."""

    project_id: str
    project_slug: str
    job_id: str
    run_date: str
    perf_snapshot: PerformanceSnapshotArtifact
    tech_audit: TechAuditArtifact
    changelog_summary: ChangeLogImpactSummary
    competitor_summary: CompetitorWatchSummary
    tickets_artifact: ActionTicketsArtifact
    tickets_path: Path
    report_path: Path
    executive_summary: ExecutiveSummaryLLMResponse
    urgent_alert: NotifyResult | None = None
    weekly_alert: NotifyResult | None = None


def run_monitoring_pipeline(
    *,
    settings: Settings,
    project_service: ProjectService,
    ai_router: AIRouter,
    connector_factory: ConnectorFactory,
    project_slug_or_id: str,
    run_date: date | None = None,
    compare_mode: Literal["prev", "yoy"] = "prev",
    with_cwv: bool = True,
    include_ga4: bool = True,
    send_notifications: bool = True,
    max_cwv_urls: int = 8,
) -> MonitoringPipelineResult:
    """Execute full read-only Module 3 pipeline (Stages 14 -> 18) isolated by `project_id`."""
    as_of = run_date or date.today()
    project = project_service.get_project(project_slug_or_id)
    job = project_service.create_job(
        project_id=project.id,
        job_type="monitoring_weekly",
        stage="stage14_perf_decay",
        status="running",
        payload={
            "run_date": as_of.isoformat(),
            "compare_mode": compare_mode,
            "with_cwv": with_cwv,
            "include_ga4": include_ga4,
            "send_notifications": send_notifications,
        },
    )

    runtime = MonitoringRuntime(
        settings=settings,
        project=project,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
        job_id=job.id,
    )

    try:
        # Stage 14: GSC & GA4 Performance Decay / Quick Wins / Cannibalization
        project_service.update_job(job.id, stage="stage14_perf_decay", status="running")
        perf_snapshot = run_stage14_perf_decay(
            runtime,
            snapshot_date=as_of,
            compare_mode=compare_mode,
            include_ga4=include_ga4,
        )

        # Stage 15: Read-Only Technical SEO Audit & Core Web Vitals
        project_service.update_job(job.id, stage="stage15_tech_audit", status="running")
        tech_audit = run_stage15_tech_audit(
            runtime,
            audit_date=as_of,
            with_cwv=with_cwv,
            max_cwv_urls=max_cwv_urls,
        )

        # Stage 16: Change Log & 14D/30D/60D Impact Evaluation
        project_service.update_job(job.id, stage="stage16_changelog_impact", status="running")
        changelog_summary = run_stage16_changelog_impact(
            runtime,
            evaluation_date=as_of,
            perf_snapshot=perf_snapshot,
        )

        # Stage 17: Competitor Sitemap Diff Watch
        project_service.update_job(job.id, stage="stage17_competitor_watch", status="running")
        competitor_summary = run_stage17_competitor_watch(
            runtime,
            scan_date=as_of,
        )

        # Stage 18: Action Tickets + Dual-AI Executive Summary + Alerting
        project_service.update_job(job.id, stage="stage18_tickets_alerting", status="running")
        stage18 = run_stage18_tickets_alerting(
            runtime,
            report_date=as_of,
            perf_snapshot=perf_snapshot,
            tech_audit=tech_audit,
            changelog_summary=changelog_summary,
            competitor_summary=competitor_summary,
            send_notifications=send_notifications,
        )

        project_service.update_job(
            job.id,
            stage="stage18_completed",
            status="completed",
            result={
                "run_date": as_of.isoformat(),
                "site_clicks_change_pct": perf_snapshot.site_clicks_change_pct,
                "flag_counts": perf_snapshot.flag_counts,
                "tech_issue_count": len(tech_audit.issues),
                "tech_severity_counts": tech_audit.severity_counts,
                "ticket_counts": stage18.tickets_artifact.summary_counts,
                "tickets_path": str(stage18.tickets_path),
                "report_path": str(stage18.report_path),
                "urgent_alert_sent": stage18.urgent_alert is not None,
            },
            mark_completed=True,
        )

        return MonitoringPipelineResult(
            project_id=project.id,
            project_slug=project.slug,
            job_id=job.id,
            run_date=as_of.isoformat(),
            perf_snapshot=perf_snapshot,
            tech_audit=tech_audit,
            changelog_summary=changelog_summary,
            competitor_summary=competitor_summary,
            tickets_artifact=stage18.tickets_artifact,
            tickets_path=stage18.tickets_path,
            report_path=stage18.report_path,
            executive_summary=stage18.executive_summary,
            urgent_alert=stage18.urgent_alert,
            weekly_alert=stage18.weekly_alert,
        )
    except Exception as exc:
        project_service.update_job(
            job.id,
            status="failed",
            error_message=str(exc),
            mark_completed=True,
        )
        raise


def run_tech_audit_pipeline(
    *,
    settings: Settings,
    project_service: ProjectService,
    ai_router: AIRouter,
    connector_factory: ConnectorFactory,
    project_slug_or_id: str,
    audit_date: date | None = None,
    with_cwv: bool = False,
    max_cwv_urls: int = 8,
) -> tuple[str, TechAuditArtifact]:
    """Run Stage 15 Technical SEO Audit standalone wrapped in a project-isolated Job."""
    as_of = audit_date or date.today()
    project = project_service.get_project(project_slug_or_id)
    job = project_service.create_job(
        project_id=project.id,
        job_type="monitoring_tech_audit",
        stage="stage15_tech_audit",
        status="running",
        payload={
            "audit_date": as_of.isoformat(),
            "with_cwv": with_cwv,
            "max_cwv_urls": max_cwv_urls,
        },
    )
    runtime = MonitoringRuntime(
        settings=settings,
        project=project,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
        job_id=job.id,
    )
    try:
        audit = run_stage15_tech_audit(
            runtime,
            audit_date=as_of,
            with_cwv=with_cwv,
            max_cwv_urls=max_cwv_urls,
        )
        project_service.update_job(
            job.id,
            stage="stage15_completed",
            status="completed",
            result={
                "audit_date": audit.audit_date,
                "audit_run_id": audit.run_id,
                "health_status": audit.health_status,
                "health_score": audit.health_score,
                "crawled_url_count": audit.crawled_url_count,
                "issue_count": len(audit.issues),
                "severity_counts": audit.severity_counts,
                "cwv_checked": audit.cwv_checked,
            },
            mark_completed=True,
        )
        return job.id, audit
    except Exception as exc:
        project_service.update_job(
            job.id,
            status="failed",
            error_message=str(exc),
            mark_completed=True,
        )
        raise


def run_log_change_pipeline(
    *,
    settings: Settings,
    project_service: ProjectService,
    ai_router: AIRouter,
    connector_factory: ConnectorFactory,
    project_slug_or_id: str,
    url: str,
    action_type: ChangeActionType,
    deployed_date: date | None = None,
    baseline_clicks_28d: int | None = None,
    baseline_pos_28d: float | None = None,
    notes: str = "",
) -> tuple[str, ChangeLogEntry]:
    """Record a deployment event in `09_monitoring/change_log.json` under an isolated Job."""
    dep_date = deployed_date or date.today()
    project = project_service.get_project(project_slug_or_id)
    job = project_service.create_job(
        project_id=project.id,
        job_type="monitoring_log_change",
        stage="stage16_log_change",
        status="running",
        payload={
            "url": url,
            "action_type": action_type,
            "deployed_date": dep_date.isoformat(),
        },
    )
    runtime = MonitoringRuntime(
        settings=settings,
        project=project,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
        job_id=job.id,
    )
    try:
        entry = record_change_log_entry(
            runtime,
            url=url,
            action_type=action_type,
            deployed_date=dep_date,
            baseline_clicks_28d=baseline_clicks_28d,
            baseline_pos_28d=baseline_pos_28d,
            notes=notes,
        )
        project_service.update_job(
            job.id,
            stage="stage16_log_change_completed",
            status="completed",
            result={
                "entry_id": entry.entry_id,
                "url": entry.url,
                "action_type": entry.action_type,
                "deployed_date": entry.deployed_date,
                "baseline_clicks_28d": entry.baseline_clicks_28d,
            },
            mark_completed=True,
        )
        return job.id, entry
    except Exception as exc:
        project_service.update_job(
            job.id,
            status="failed",
            error_message=str(exc),
            mark_completed=True,
        )
        raise


def run_competitor_watch_pipeline(
    *,
    settings: Settings,
    project_service: ProjectService,
    ai_router: AIRouter,
    connector_factory: ConnectorFactory,
    project_slug_or_id: str,
    scan_date: date | None = None,
) -> tuple[str, CompetitorWatchSummary]:
    """Run Stage 17 Competitor Sitemap Diff Watch standalone under an isolated Job."""
    as_of = scan_date or date.today()
    project = project_service.get_project(project_slug_or_id)
    job = project_service.create_job(
        project_id=project.id,
        job_type="monitoring_competitor_watch",
        stage="stage17_competitor_watch",
        status="running",
        payload={"scan_date": as_of.isoformat()},
    )
    runtime = MonitoringRuntime(
        settings=settings,
        project=project,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
        job_id=job.id,
    )
    try:
        summary = run_stage17_competitor_watch(runtime, scan_date=as_of)
        project_service.update_job(
            job.id,
            stage="stage17_completed",
            status="completed",
            result={
                "scan_date": summary.scan_date,
                "competitors_scanned": summary.competitors_scanned,
                "total_new_urls": sum(len(d.new_urls_detected) for d in summary.diffs),
                "total_removed_urls": sum(len(d.removed_urls_detected) for d in summary.diffs),
            },
            mark_completed=True,
        )
        return job.id, summary
    except Exception as exc:
        project_service.update_job(
            job.id,
            status="failed",
            error_message=str(exc),
            mark_completed=True,
        )
        raise
