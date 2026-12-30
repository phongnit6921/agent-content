"""Stage 16: Change Log Management & 14D/30D/60D Impact Evaluation (100% Python Deterministic)."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.clients.gsc_client import GSCConnector
from src.audit.store import AuditStore
from src.models.monitoring import (
    ChangeActionType,
    ChangeLogEntry,
    ChangeLogImpactSummary,
    ChangeLogStore,
    EvaluationMilestone,
    ImpactReport,
    ImpactVerdict,
    PerformanceSnapshotArtifact,
)
from src.stages.monitoring_common import MonitoringRuntime
from src.stages.stage14_perf_decay import _aggregate_gsc_period, _compute_clicks_change_pct
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.text_norm import extract_url_slug, normalize_url

MAX_DAILY_URL_INSPECTIONS = 20


def load_change_log_store(runtime: MonitoringRuntime) -> ChangeLogStore:
    """Load `09_monitoring/change_log.json` or initialize an empty project-isolated store."""
    path = runtime.change_log_path
    if not path.is_file():
        return ChangeLogStore(
            project_id=runtime.project.id,
            project_slug=runtime.project.slug,
            domain=runtime.project.domain,
        )
    store = read_json_artifact(ChangeLogStore, path)
    runtime.enforce_project_isolation(store.project_id, "09_monitoring/change_log.json")
    return store


def save_change_log_store(runtime: MonitoringRuntime, store: ChangeLogStore) -> Path:
    store.updated_at = datetime.now(timezone.utc)
    return write_json_artifact(store, runtime.change_log_path)


def _fetch_gsc_url_metrics_28d(
    runtime: MonitoringRuntime,
    *,
    end_date: date,
    window_days: int = 28,
) -> dict[str, dict[str, Any]]:
    source_ctx = runtime.load_source_context()
    base_domain = source_ctx.domain.rstrip("/")
    start_date = end_date - timedelta(days=max(1, window_days) - 1)

    gsc: Any = runtime.connector_factory.create(
        "gsc", project_slug_or_id=runtime.project.id
    )
    assert isinstance(gsc, GSCConnector)
    dimensions = ["page", "query"]
    site_url = (
        gsc.resolve_site_url(f"{base_domain}/")
        if hasattr(gsc, "resolve_site_url")
        else f"{base_domain}/"
    )
    rows = gsc.get_search_analytics(
        site_url=site_url,
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        dimensions=dimensions,
    )
    url_stats, _ = _aggregate_gsc_period(rows, dimensions, base_domain)
    return url_stats


def record_change_log_entry(
    runtime: MonitoringRuntime,
    *,
    url: str,
    action_type: ChangeActionType,
    deployed_date: date | None = None,
    baseline_clicks_28d: int | None = None,
    baseline_pos_28d: float | None = None,
    notes: str = "",
) -> ChangeLogEntry:
    """Record a published/refreshed/merged URL in `change_log.json` with 28d GSC baseline."""
    dep_date = deployed_date or date.today()
    norm_target = normalize_url(url)
    if not norm_target:
        raise ValueError(f"Invalid URL for change log: '{url}'")

    clicks_base = baseline_clicks_28d
    pos_base = baseline_pos_28d
    if clicks_base is None:
        pre_end = dep_date - timedelta(days=1)
        try:
            stats = _fetch_gsc_url_metrics_28d(runtime, end_date=pre_end, window_days=28)
            hit = stats.get(norm_target)
        except Exception as exc:
            logging.getLogger(__name__).warning(
                "Stage 16 baseline GSC lookup skipped for '%s' (%s); defaulting baseline_clicks_28d=0.",
                url,
                exc,
            )
            hit = None
        if hit is not None:
            clicks_base = int(round(hit["clicks"]))
            if pos_base is None and hit["impressions"] > 0:
                pos_base = round(hit["pos_weighted"] / max(hit["impressions"], 1.0), 2)
        else:
            clicks_base = 0

    store = load_change_log_store(runtime)
    slug = extract_url_slug(norm_target)[:32]
    seq = len(store.entries) + 1
    entry_id = f"chg_{dep_date.strftime('%Y%m%d')}_{slug}_{seq:03d}"

    entry = ChangeLogEntry(
        entry_id=entry_id,
        project_id=runtime.project.id,
        url=url.strip(),
        action_type=action_type,
        deployed_date=dep_date.isoformat(),
        baseline_clicks_28d=int(clicks_base),
        baseline_pos_28d=pos_base,
        notes=notes.strip(),
    )
    store.entries.append(entry)
    save_change_log_store(runtime, store)

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="monitoring_stage16",
        action="monitoring.changelog_entry_recorded",
        target_type="changelog_entry",
        target_id=entry.entry_id,
        details={
            "url": entry.url,
            "action_type": entry.action_type,
            "deployed_date": entry.deployed_date,
            "baseline_clicks_28d": entry.baseline_clicks_28d,
            "baseline_pos_28d": entry.baseline_pos_28d,
        },
    )
    return entry


def _due_milestone(days_elapsed: int, existing_milestones: set[str]) -> EvaluationMilestone | None:
    """Return the highest reached milestone (14D/30D/60D) that has not yet been evaluated."""
    if days_elapsed >= 60 and "60D" not in existing_milestones:
        return "60D"
    if 30 <= days_elapsed < 60 and "30D" not in existing_milestones:
        return "30D"
    if 14 <= days_elapsed < 30 and "14D" not in existing_milestones:
        return "14D"
    # If entry is >=60d and already has 60D, no new milestone; if 30..59 and already has 30D, wait for 60D
    return None


def _classify_impact_verdict(
    *,
    action_type: ChangeActionType,
    milestone: EvaluationMilestone,
    baseline_clicks: int,
    baseline_pos: float | None,
    current_clicks: int,
    current_impressions: int,
    current_pos: float | None,
    is_indexed: bool | None,
) -> tuple[ImpactVerdict, float, float | None]:
    clicks_change_pct = _compute_clicks_change_pct(current_clicks, baseline_clicks)
    pos_delta = (
        round(current_pos - baseline_pos, 2)
        if (current_pos is not None and current_pos > 0 and baseline_pos is not None and baseline_pos > 0)
        else None
    )

    if current_impressions == 0 and is_indexed is None:
        return "UNKNOWN_INDEX", clicks_change_pct, pos_delta
    if current_impressions == 0 and is_indexed is False:
        return "NOT_INDEXED", clicks_change_pct, pos_delta

    if baseline_clicks == 0:
        if current_clicks >= 5 or (
            action_type == "NEW"
            and current_impressions >= 100
            and current_pos is not None
            and current_pos <= 20.0
        ):
            return "POSITIVE", clicks_change_pct, pos_delta
        return "NEUTRAL", clicks_change_pct, pos_delta

    if clicks_change_pct >= 15.0 or (pos_delta is not None and pos_delta <= -2.0):
        return "POSITIVE", clicks_change_pct, pos_delta

    if milestone in ("30D", "60D") and clicks_change_pct <= -15.0:
        return "NEGATIVE", clicks_change_pct, pos_delta

    return "NEUTRAL", clicks_change_pct, pos_delta


def run_stage16_changelog_impact(
    runtime: MonitoringRuntime,
    *,
    evaluation_date: date | None = None,
    perf_snapshot: PerformanceSnapshotArtifact | None = None,
    max_url_inspections_per_day: int = MAX_DAILY_URL_INSPECTIONS,
) -> ChangeLogImpactSummary:
    """Evaluate all `change_log.json` entries hitting 14D / 30D / 60D milestones."""
    as_of = evaluation_date or date.today()
    as_of_str = as_of.isoformat()
    source_ctx = runtime.load_source_context()
    site_url = f"{source_ctx.domain.rstrip('/')}/"

    store = load_change_log_store(runtime)
    if not store.entries:
        return ChangeLogImpactSummary(
            project_id=runtime.project.id,
            project_slug=runtime.project.slug,
            evaluation_date=as_of_str,
            total_tracked_entries=0,
            verdict_counts={"POSITIVE": 0, "NEUTRAL": 0, "NEGATIVE": 0, "NOT_INDEXED": 0},
        )

    # Build current 28d URL metrics map (reuse Stage 14 snapshot when matching date)
    current_metrics: dict[str, dict[str, Any]] = {}
    if perf_snapshot is not None and perf_snapshot.snapshot_date == as_of_str:
        for item in perf_snapshot.urls:
            norm_u = normalize_url(item.url)
            if norm_u:
                current_metrics[norm_u] = {
                    "clicks": item.current_clicks,
                    "impressions": item.current_impressions,
                    "avg_pos": item.current_avg_pos if item.current_avg_pos > 0 else None,
                }
    else:
        raw_stats = _fetch_gsc_url_metrics_28d(runtime, end_date=as_of, window_days=28)
        for norm_u, info in raw_stats.items():
            impr = int(round(info["impressions"]))
            avg_pos = (
                round(info["pos_weighted"] / max(info["impressions"], 1.0), 2)
                if info["impressions"] > 0
                else None
            )
            current_metrics[norm_u] = {
                "clicks": int(round(info["clicks"])),
                "impressions": impr,
                "avg_pos": avg_pos,
            }

    gsc: Any = runtime.connector_factory.create(
        "gsc", project_slug_or_id=runtime.project.id
    )
    assert isinstance(gsc, GSCConnector)

    gsc.cache_ttl_hours = 0  # The observation timestamp must refer to a fresh Inspection request.
    inspections_used_today = int(store.inspection_quota_log.get(as_of_str, 0))
    daily_cap = max(0, min(max_url_inspections_per_day, MAX_DAILY_URL_INSPECTIONS))

    newly_evaluated: list[ImpactReport] = []
    all_latest: list[ImpactReport] = []
    verdict_counts: dict[str, int] = {
        "POSITIVE": 0,
        "NEUTRAL": 0,
        "NEGATIVE": 0,
        "NOT_INDEXED": 0,
    }

    for entry in store.entries:
        try:
            dep_dt = date.fromisoformat(entry.deployed_date[:10])
        except ValueError:
            continue

        days_elapsed = (as_of - dep_dt).days
        existing_milestones = {ev.evaluation_milestone for ev in entry.evaluations}
        milestone = _due_milestone(days_elapsed, existing_milestones)

        if milestone is not None:
            norm_u = normalize_url(entry.url)
            stats = current_metrics.get(norm_u)
            curr_clicks = int(stats["clicks"]) if stats else 0
            curr_impr = int(stats["impressions"]) if stats else 0
            curr_pos: float | None = stats["avg_pos"] if stats else None

            is_indexed: bool | None
            index_observation = {"source": "NOT_CHECKED", "is_live_test": False}
            if curr_impr > 0:
                is_indexed = None
                index_observation = {"source": "GSC_IMPRESSIONS_IN_PERIOD", "is_live_test": False,
                    "detail": "Có impression trong kỳ, không xác nhận trạng thái index hiện tại."}
            elif inspections_used_today < daily_cap and AuditStore(runtime.workspace_dir, runtime.project.id).reserve_api("gsc_inspection_shared", 100):
                inspections_used_today += 1
                try:
                    insp = gsc.inspect_url(site_url=site_url, inspection_url=entry.url)
                    verdict_raw = str(insp.get("verdict") or "").upper()
                    coverage_raw = str(insp.get("coverage_state") or "").lower()
                    is_indexed = True if verdict_raw == "PASS" and "not indexed" not in coverage_raw else False if verdict_raw in ("FAIL", "NEUTRAL") else None
                    index_observation = {"source": "GSC_URL_INSPECTION", "is_live_test": False,
                        "observed_at": datetime.now(timezone.utc).isoformat(), "result": insp}
                except Exception:
                    is_indexed = None
                    index_observation["source"] = "INSPECTION_ERROR"
            else:
                is_indexed = None
                index_observation["source"] = "BUDGET_NOT_AVAILABLE"

            verdict, clicks_change_pct, pos_delta = _classify_impact_verdict(
                action_type=entry.action_type,
                milestone=milestone,
                baseline_clicks=entry.baseline_clicks_28d,
                baseline_pos=entry.baseline_pos_28d,
                current_clicks=curr_clicks,
                current_impressions=curr_impr,
                current_pos=curr_pos,
                is_indexed=is_indexed,
            )

            report = ImpactReport(
                entry_id=entry.entry_id,
                url=entry.url,
                action_type=entry.action_type,
                deployed_date=entry.deployed_date,
                baseline_clicks_28d=entry.baseline_clicks_28d,
                baseline_pos_28d=entry.baseline_pos_28d,
                evaluation_milestone=milestone,
                evaluation_date=as_of_str,
                is_indexed=is_indexed,
                index_observation=index_observation,
                current_clicks_28d=curr_clicks,
                current_impressions_28d=curr_impr,
                current_pos_28d=curr_pos,
                clicks_change_pct=clicks_change_pct,
                pos_delta=pos_delta,
                verdict=verdict,
            )
            entry.evaluations.append(report)
            newly_evaluated.append(report)

        if entry.evaluations:
            latest = entry.evaluations[-1]
            all_latest.append(latest)
            verdict_counts[latest.verdict] = verdict_counts.get(latest.verdict, 0) + 1

    store.inspection_quota_log[as_of_str] = inspections_used_today
    save_change_log_store(runtime, store)

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="monitoring_stage16",
        action="monitoring.stage16_changelog_evaluated",
        target_type="artifact",
        target_id="change_log.json",
        details={
            "evaluation_date": as_of_str,
            "total_entries": len(store.entries),
            "newly_evaluated": len(newly_evaluated),
            "inspections_used_today": inspections_used_today,
            "verdict_counts": verdict_counts,
        },
    )

    return ChangeLogImpactSummary(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        evaluation_date=as_of_str,
        total_tracked_entries=len(store.entries),
        newly_evaluated_reports=newly_evaluated,
        all_latest_reports=all_latest,
        inspections_used_today=inspections_used_today,
        verdict_counts=verdict_counts,
    )
