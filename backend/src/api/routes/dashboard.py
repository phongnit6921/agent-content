"""Dashboard aggregation endpoints (Global Agent Ops & Single Project SEO Progress)."""

from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import logging
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from src.api.deps import AppContainer, get_container, resolve_project
from src.api.schemas import (
    AICostDailyPoint,
    ChangeLogROIItem,
    ClusterProgressPoint,
    DashboardDataSources,
    DeviceBreakdownPoint,
    GA4ChannelPoint,
    GA4DailyPoint,
    GlobalDashboardResponse,
    GlobalKPIs,
    GSCTrendPoint,
    PipelineStagePoint,
    ProjectContentActivity,
    ProjectDashboardResponse,
    ProjectKPIs,
    ProjectQuickSummary,
    RankingBucketPoint,
    TechPillarPoint,
    TopPageItem,
    TopQueryItem,
)
from src.clients.ga4_client import GA4Connector
from src.clients.gsc_client import GSCConnector
from src.clients.wordpress_client import WordPressConnector
from src.core.db_models import CostLogORM, OrchestratorJobORM, ProjectORM
from src.core.state_machine import ACTIVE_JOB_STATUSES
from src.models.monitoring import (
    ChangeLogStore,
    PerformanceSnapshotArtifact,
    TechAuditArtifact,
)
from src.models.orchestrator import OrchestratorJobStatus
from src.models.project import ProjectRead
from src.models.roadmap import RoadmapArtifact
from src.models.topical_map import TopicalMapDraft
from src.stages.monitoring_common import (
    CHANGELOG_FILENAME,
    GSC_SNAPSHOTS_SUBDIR,
    MONITORING_SUBDIR,
    TECH_AUDITS_SUBDIR,
)
from src.stages.strategy_common import ARTIFACT_ROADMAP_JSON, ARTIFACT_TOPICAL_MAP_DRAFT
from src.utils.exporters import read_json_artifact
from src.utils.text_norm import is_non_html_asset_url, normalize_url

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


def compute_tech_health_score(audit: TechAuditArtifact | None) -> int | None:
    """Use evidence-normalized scores; ignore collector failures in legacy snapshots."""
    if audit is None:
        return None
    if audit.schema_version >= 2:
        return audit.health_score
    if not audit.crawled_url_count:
        return None
    weights = {"CRITICAL": 1.0, "HIGH": 0.6, "MEDIUM": 0.25, "LOW": 0.1}
    penalties: dict[str, float] = {}
    for issue in audit.issues:
        if issue.category == "CWV_POOR" and (not audit.cwv_checked or "Không thể đo" in issue.detail):
            continue
        if issue.category == "SUSPECTED_ORPHAN_PAGE":
            continue
        penalties[issue.url] = max(penalties.get(issue.url, 0), weights.get(issue.severity, 0))
    score = round(100 * (1 - sum(penalties.values()) / max(1, audit.crawled_url_count)))
    if any(i.severity == "CRITICAL" and i.category != "CWV_POOR" for i in audit.issues):
        score = min(score, 49)
    return max(0, min(100, score))


def tech_health_status(audit: TechAuditArtifact | None) -> str:
    if audit is None:
        return "NOT_SCANNED"
    if audit.schema_version >= 2:
        return audit.health_status
    return "PARTIAL" if audit.is_partial_crawl else "MEASURED" if audit.crawled_url_count else "INSUFFICIENT_DATA"


def load_perf_snapshots(
    ws: Path, project_id: str
) -> list[PerformanceSnapshotArtifact]:
    snap_dir = ws / MONITORING_SUBDIR / GSC_SNAPSHOTS_SUBDIR
    if not snap_dir.is_dir():
        return []
    snapshots: list[PerformanceSnapshotArtifact] = []
    for fp in sorted(snap_dir.glob("*_perf.json")):
        try:
            snap = read_json_artifact(PerformanceSnapshotArtifact, fp)
            if snap.project_id and snap.project_id != project_id:
                continue
            snapshots.append(snap)
        except Exception:
            continue
    return snapshots


def load_latest_perf_snapshot(
    ws: Path, project_id: str
) -> PerformanceSnapshotArtifact | None:
    snapshots = load_perf_snapshots(ws, project_id)
    return snapshots[-1] if snapshots else None


def load_latest_tech_audit(ws: Path, project_id: str) -> TechAuditArtifact | None:
    from src.audit.runner import latest_artifact
    return latest_artifact(ws, project_id)


def load_change_log(ws: Path, project_id: str) -> ChangeLogStore | None:
    path = ws / MONITORING_SUBDIR / CHANGELOG_FILENAME
    if not path.is_file():
        return None
    try:
        store = read_json_artifact(ChangeLogStore, path)
        if store.project_id and store.project_id != project_id:
            return None
        return store
    except Exception:
        return None


def load_roadmap(ws: Path, project_id: str) -> RoadmapArtifact | None:
    path = ws / ARTIFACT_ROADMAP_JSON
    if not path.is_file():
        return None
    try:
        rm = read_json_artifact(RoadmapArtifact, path)
        if rm.project_id and rm.project_id != project_id:
            return None
        return rm
    except Exception:
        return None


def load_topical_map_draft(ws: Path, project_id: str) -> TopicalMapDraft | None:
    path = ws / ARTIFACT_TOPICAL_MAP_DRAFT
    if not path.is_file():
        return None
    try:
        draft = read_json_artifact(TopicalMapDraft, path)
        if draft.project_id and draft.project_id != project_id:
            return None
        return draft
    except Exception:
        return None


def _compute_topical_progress(
    roadmap: RoadmapArtifact | None,
    draft: TopicalMapDraft | None,
    project_jobs: list[OrchestratorJobORM],
) -> tuple[int, int, list[ClusterProgressPoint]]:
    deployed_nodes = {
        j.node_id
        for j in project_jobs
        if j.status == OrchestratorJobStatus.DEPLOYED_MONITORING.value
    }
    deployed_urls = {
        j.normalized_target_url
        for j in project_jobs
        if j.status == OrchestratorJobStatus.DEPLOYED_MONITORING.value
    }
    active_status_vals = {s.value for s in ACTIVE_JOB_STATUSES}
    active_nodes = {j.node_id for j in project_jobs if j.status in active_status_vals}
    active_urls = {
        j.normalized_target_url for j in project_jobs if j.status in active_status_vals
    }

    cluster_name_map: dict[str, str] = {}
    if draft is not None:
        for c in draft.clusters:
            cluster_name_map[c.cluster_id] = c.cluster_name

    if roadmap is not None and roadmap.nodes:
        grouped: dict[str, dict[str, int | str]] = {}
        done_total = 0
        for node in roadmap.nodes:
            norm_url = normalize_url(node.target_url) or node.target_url.strip().lower()
            entry = grouped.setdefault(
                node.cluster_id,
                {
                    "cluster_name": cluster_name_map.get(node.cluster_id, node.cluster_id),
                    "section": node.section,
                    "completed": 0,
                    "in_progress": 0,
                    "planned": 0,
                    "total": 0,
                },
            )
            entry["total"] = int(entry["total"]) + 1
            if (
                node.action_tag == "KEEP"
                or node.node_id in deployed_nodes
                or norm_url in deployed_urls
            ):
                entry["completed"] = int(entry["completed"]) + 1
                done_total += 1
            elif node.node_id in active_nodes or norm_url in active_urls:
                entry["in_progress"] = int(entry["in_progress"]) + 1
            else:
                entry["planned"] = int(entry["planned"]) + 1

        points = [
            ClusterProgressPoint(
                cluster_id=cid,
                cluster_name=str(vals["cluster_name"]),
                section=str(vals["section"]),
                completed=int(vals["completed"]),
                in_progress=int(vals["in_progress"]),
                planned=int(vals["planned"]),
                total=int(vals["total"]),
                completion_pct=round(
                    (int(vals["completed"]) / int(vals["total"]) * 100.0)
                    if int(vals["total"]) > 0
                    else 0.0,
                    1,
                ),
            )
            for cid, vals in grouped.items()
        ]
        return done_total, len(roadmap.nodes), points

    if draft is not None and draft.clusters:
        points = []
        total = 0
        for c in draft.clusters:
            cnt = 1 + len(c.planned_subtopics)
            total += cnt
            points.append(
                ClusterProgressPoint(
                    cluster_id=c.cluster_id,
                    cluster_name=c.cluster_name,
                    section=c.section,
                    completed=0,
                    in_progress=0,
                    planned=cnt,
                    total=cnt,
                    completion_pct=0.0,
                )
            )
        return 0, total, points

    return 0, 0, []


def _weighted_avg_position(snap: PerformanceSnapshotArtifact) -> float:
    if not snap.urls:
        return 0.0
    num = sum(u.current_avg_pos * max(1, u.current_impressions) for u in snap.urls)
    den = sum(max(1, u.current_impressions) for u in snap.urls)
    return round(num / den, 2) if den > 0 else 0.0


def _build_gsc_trend_series(
    *,
    range_key: Literal["7d", "28d", "90d"],
    snapshots: list[PerformanceSnapshotArtifact],
) -> tuple[list[GSCTrendPoint], float, float]:
    """Build GSC trend strictly from real saved Stage 14 snapshots (zero synthetic data)."""
    if not snapshots:
        return [], 0.0, 0.0

    days = {"7d": 7, "28d": 28, "90d": 90}[range_key]
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    filtered = [s for s in snapshots if s.snapshot_date >= cutoff] or snapshots[-1:]

    points: list[GSCTrendPoint] = []
    for s in filtered:
        clicks = int(s.total_current_clicks)
        impr = int(s.total_current_impressions)
        ctr = round((clicks / impr * 100.0) if impr > 0 else 0.0, 2)
        pos = _weighted_avg_position(s)
        points.append(
            GSCTrendPoint(
                date=s.snapshot_date,
                clicks=clicks,
                impressions=impr,
                avg_position=pos,
                ctr_pct=ctr,
            )
        )

    latest = filtered[-1]
    latest_pos = _weighted_avg_position(latest)
    latest_ctr = round(
        (latest.total_current_clicks / latest.total_current_impressions * 100.0)
        if latest.total_current_impressions > 0
        else 0.0,
        2,
    )
    return points, latest_pos, latest_ctr


@router.get("/global", response_model=GlobalDashboardResponse)
def get_global_dashboard(
    container: AppContainer = Depends(get_container),
) -> GlobalDashboardResponse:
    """Global Agent Ops Dashboard across all isolated projects."""
    now_utc = datetime.now(timezone.utc)
    start_30d = (now_utc - timedelta(days=29)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start_month = now_utc.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    start_today = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)

    with container.db.session() as sess:
        project_rows = sess.scalars(
            select(ProjectORM).order_by(ProjectORM.created_at.asc())
        ).all()
        job_rows = sess.scalars(select(OrchestratorJobORM)).all()
        cost_rows = sess.scalars(
            select(CostLogORM).where(CostLogORM.created_at >= start_30d)
        ).all()

    active_projects = [p for p in project_rows if p.status == "active"]
    archived_projects = [p for p in project_rows if p.status == "archived"]

    running_statuses = {
        OrchestratorJobStatus.QUEUED.value,
        OrchestratorJobStatus.BRIEFING.value,
        OrchestratorJobStatus.BRIEF_READY.value,
        OrchestratorJobStatus.DRAFTING.value,
        OrchestratorJobStatus.QA_CHECKING.value,
        OrchestratorJobStatus.REVISION_REQUIRED.value,
        OrchestratorJobStatus.APPROVED.value,
        OrchestratorJobStatus.PUSHING_CMS.value,
    }
    jobs_running = sum(1 for j in job_rows if j.status in running_statuses)
    jobs_awaiting = sum(
        1 for j in job_rows if j.status == OrchestratorJobStatus.AWAITING_APPROVAL.value
    )
    jobs_awaiting_media = sum(
        1 for j in job_rows if j.status == OrchestratorJobStatus.AWAITING_MEDIA.value
    )
    jobs_media_approved = sum(
        1 for j in job_rows if j.status == OrchestratorJobStatus.MEDIA_APPROVED.value
    )
    jobs_cms_draft = sum(
        1 for j in job_rows if j.status == OrchestratorJobStatus.CMS_DRAFT_PUSHED.value
    )
    jobs_failed = sum(
        1 for j in job_rows if j.status == OrchestratorJobStatus.FAILED_NEEDS_HUMAN.value
    )
    jobs_deployed = sum(
        1 for j in job_rows if j.status == OrchestratorJobStatus.DEPLOYED_MONITORING.value
    )

    evaluated_jobs = [j for j in job_rows if j.last_qa_score is not None]
    first_pass_jobs = [
        j
        for j in evaluated_jobs
        if (j.last_qa_score or 0.0) >= container.settings.qa_pass_threshold
        and j.revision_count == 0
    ]
    qa_first_pass_rate = (
        round((len(first_pass_jobs) / len(evaluated_jobs)) * 100.0, 1)
        if evaluated_jobs
        else 0.0
    )

    # 30-day AI cost & tokens split strictly by gemini vs codex
    daily_buckets: dict[str, dict[str, float | int]] = {}
    for offset in range(29, -1, -1):
        d_str = (now_utc.date() - timedelta(days=offset)).isoformat()
        daily_buckets[d_str] = {
            "gemini_usd": 0.0,
            "codex_usd": 0.0,
            "gemini_tokens": 0,
            "codex_tokens": 0,
        }

    monthly_gemini_usd = 0.0
    monthly_codex_usd = 0.0
    monthly_gemini_tokens = 0
    monthly_codex_tokens = 0
    today_spend_usd = 0.0
    today_ai_tokens = 0

    for row in cost_rows:
        created = row.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        d_str = created.date().isoformat()
        tokens_total = int(row.tokens_in or 0) + int(row.tokens_out or 0)
        usd = float(row.estimated_usd or 0.0)

        if d_str in daily_buckets:
            if row.provider == "gemini":
                daily_buckets[d_str]["gemini_usd"] = float(daily_buckets[d_str]["gemini_usd"]) + usd
                daily_buckets[d_str]["gemini_tokens"] = (
                    int(daily_buckets[d_str]["gemini_tokens"]) + tokens_total
                )
            elif row.provider == "codex":
                daily_buckets[d_str]["codex_usd"] = float(daily_buckets[d_str]["codex_usd"]) + usd
                daily_buckets[d_str]["codex_tokens"] = (
                    int(daily_buckets[d_str]["codex_tokens"]) + tokens_total
                )

        if created >= start_month:
            if row.provider == "gemini":
                monthly_gemini_usd += usd
                monthly_gemini_tokens += tokens_total
            elif row.provider == "codex":
                monthly_codex_usd += usd
                monthly_codex_tokens += tokens_total

        if created >= start_today:
            today_spend_usd += usd
            today_ai_tokens += tokens_total

    ai_cost_30d = [
        AICostDailyPoint(
            date=d_str,
            gemini_usd=round(float(vals["gemini_usd"]), 4),
            codex_usd=round(float(vals["codex_usd"]), 4),
            gemini_tokens=int(vals["gemini_tokens"]),
            codex_tokens=int(vals["codex_tokens"]),
            total_usd=round(float(vals["gemini_usd"]) + float(vals["codex_usd"]), 4),
        )
        for d_str, vals in daily_buckets.items()
    ]

    jobs_by_project: dict[str, list[OrchestratorJobORM]] = defaultdict(list)
    for j in job_rows:
        jobs_by_project[j.project_id].append(j)

    project_summaries: list[ProjectQuickSummary] = []
    for p in active_projects:
        ws = container.project_service.project_workspace_dir(p.slug)
        snap = load_latest_perf_snapshot(ws, p.id)
        audit = load_latest_tech_audit(ws, p.id)
        roadmap = load_roadmap(ws, p.id)
        draft = load_topical_map_draft(ws, p.id)
        p_jobs = jobs_by_project.get(p.id, [])
        done, total, _ = _compute_topical_progress(roadmap, draft, p_jobs)
        spent_p, limit_p = container.orchestrator.guardrails.get_daily_budget_status(p.id)
        pending_p = sum(
            1
            for j in p_jobs
            if j.status
            in (
                OrchestratorJobStatus.AWAITING_APPROVAL.value,
                OrchestratorJobStatus.AWAITING_MEDIA.value,
                OrchestratorJobStatus.MEDIA_APPROVED.value,
                OrchestratorJobStatus.FAILED_NEEDS_HUMAN.value,
            )
        )
        crit_tech = int((audit.severity_counts or {}).get("CRITICAL", 0)) if audit else 0
        th_score = compute_tech_health_score(audit)
        project_summaries.append(
            ProjectQuickSummary(
                project_id=p.id,
                slug=p.slug,
                name=p.name,
                domain=p.domain,
                status=p.status,
                clicks_28d=snap.total_current_clicks if snap else 0,
                impressions_28d=snap.total_current_impressions if snap else 0,
                clicks_change_pct=round(snap.site_clicks_change_pct, 1) if snap else 0.0,
                topical_map_done=done,
                topical_map_total=total,
                topical_map_pct=round((done / total * 100.0) if total > 0 else 0.0, 1),
                pending_approvals=pending_p,
                critical_tech_issues=crit_tech,
                tech_health_score=th_score,
                tech_health_status=tech_health_status(audit),
                tech_audit_date=audit.audit_date if audit else None,
                today_spend_usd=round(spent_p, 4),
                daily_budget_usd=round(limit_p, 2),
            )
        )

    kpis = GlobalKPIs(
        active_projects_count=len(active_projects),
        archived_projects_count=len(archived_projects),
        jobs_running=jobs_running,
        jobs_awaiting_approval=jobs_awaiting,
        jobs_awaiting_media=jobs_awaiting_media,
        jobs_media_approved=jobs_media_approved,
        jobs_cms_draft=jobs_cms_draft,
        jobs_failed=jobs_failed,
        jobs_deployed=jobs_deployed,
        qa_first_pass_rate_pct=qa_first_pass_rate,
        qa_evaluated_count=len(evaluated_jobs),
        monthly_ai_cost_usd=round(monthly_gemini_usd + monthly_codex_usd, 4),
        monthly_gemini_cost_usd=round(monthly_gemini_usd, 4),
        monthly_codex_cost_usd=round(monthly_codex_usd, 4),
        monthly_gemini_tokens=monthly_gemini_tokens,
        monthly_codex_tokens=monthly_codex_tokens,
        today_spend_usd=round(today_spend_usd, 4),
        today_ai_tokens=today_ai_tokens,
        today_budget_limit_usd=round(container.settings.max_daily_usd_budget, 2),
    )

    return GlobalDashboardResponse(
        kpis=kpis,
        ai_cost_30d=ai_cost_30d,
        projects=project_summaries,
    )


def _pct_change(curr: float, prev: float) -> float | None:
    if prev > 0:
        return round(((curr - prev) / prev) * 100.0, 1)
    if curr > 0:
        return 100.0
    return 0.0 if prev == 0 else None


def _summarize_gsc_date_rows(
    rows: list[dict[str, Any]],
) -> tuple[list[GSCTrendPoint], int, int, float, float]:
    points: list[GSCTrendPoint] = []
    total_clicks = 0.0
    total_impr = 0.0
    weighted_pos = 0.0
    for r in rows:
        keys = r.get("keys") or []
        if not keys:
            continue
        d_str = str(keys[0])[:10]
        c = float(r.get("clicks") or 0.0)
        i = float(r.get("impressions") or 0.0)
        p = float(r.get("position") or 0.0)
        ctr = round((c / i * 100.0) if i > 0 else 0.0, 2)
        total_clicks += c
        total_impr += i
        weighted_pos += p * max(1.0, i)
        points.append(
            GSCTrendPoint(
                date=d_str,
                clicks=int(round(c)),
                impressions=int(round(i)),
                avg_position=round(p, 2),
                ctr_pct=ctr,
            )
        )
    points.sort(key=lambda pt: pt.date)
    avg_pos = round(weighted_pos / total_impr, 2) if total_impr > 0 else 0.0
    avg_ctr = round((total_clicks / total_impr * 100.0) if total_impr > 0 else 0.0, 2)
    return points, int(round(total_clicks)), int(round(total_impr)), avg_pos, avg_ctr


def _build_ranking_buckets_and_queries(
    query_rows: list[dict[str, Any]],
) -> tuple[list[RankingBucketPoint], list[TopQueryItem], list[TopQueryItem]]:
    buckets_spec = [
        ("top_1_3", "Top 1–3"),
        ("top_4_10", "Top 4–10"),
        ("top_11_20", "Top 11–20"),
        ("beyond_20", "Ngoài Top 20"),
    ]
    bucket_acc: dict[str, dict[str, float]] = {
        key: {"count": 0.0, "clicks": 0.0, "impressions": 0.0}
        for key, _ in buckets_spec
    }
    parsed: list[TopQueryItem] = []

    for r in query_rows:
        keys = r.get("keys") or []
        if not keys:
            continue
        q_text = str(keys[0]).strip()
        if not q_text:
            continue
        clicks = int(round(float(r.get("clicks") or 0.0)))
        impr = int(round(float(r.get("impressions") or 0.0)))
        pos = round(float(r.get("position") or 0.0), 1)
        ctr_pct = round((clicks / impr * 100.0) if impr > 0 else 0.0, 2)

        if pos <= 3.5:
            bkey = "top_1_3"
        elif pos <= 10.5:
            bkey = "top_4_10"
        elif pos <= 20.5:
            bkey = "top_11_20"
        else:
            bkey = "beyond_20"

        bucket_acc[bkey]["count"] += 1
        bucket_acc[bkey]["clicks"] += clicks
        bucket_acc[bkey]["impressions"] += impr

        parsed.append(
            TopQueryItem(
                query=q_text,
                clicks=clicks,
                impressions=impr,
                ctr_pct=ctr_pct,
                position=pos,
            )
        )

    buckets = [
        RankingBucketPoint(
            bucket=key,
            label=label,
            query_count=int(bucket_acc[key]["count"]),
            clicks=int(bucket_acc[key]["clicks"]),
            impressions=int(bucket_acc[key]["impressions"]),
        )
        for key, label in buckets_spec
    ]

    top_queries = sorted(
        parsed, key=lambda x: (-x.clicks, -x.impressions, x.position)
    )[:15]

    quick_wins = [
        item
        for item in parsed
        if 3.5 < item.position <= 20.5 and item.impressions >= 15
    ]
    quick_wins.sort(
        key=lambda x: (-(x.impressions * max(0.05, 1.0 - x.ctr_pct / 100.0)), x.position)
    )
    return buckets, top_queries, quick_wins[:12]


def _build_device_breakdown(
    device_rows: list[dict[str, Any]],
) -> list[DeviceBreakdownPoint]:
    labels = {
        "MOBILE": "Di động",
        "DESKTOP": "Máy tính",
        "TABLET": "Máy tính bảng",
    }
    total_clicks = sum(float(r.get("clicks") or 0.0) for r in device_rows)
    total_impr = sum(float(r.get("impressions") or 0.0) for r in device_rows)
    items: list[DeviceBreakdownPoint] = []
    for r in device_rows:
        keys = r.get("keys") or []
        if not keys:
            continue
        dev = str(keys[0]).upper()
        c = float(r.get("clicks") or 0.0)
        i = float(r.get("impressions") or 0.0)
        p = float(r.get("position") or 0.0)
        ctr = round((c / i * 100.0) if i > 0 else 0.0, 2)
        share = (
            round((c / total_clicks) * 100.0, 1)
            if total_clicks > 0
            else round((i / total_impr) * 100.0, 1)
            if total_impr > 0
            else 0.0
        )
        items.append(
            DeviceBreakdownPoint(
                device=dev,
                label=labels.get(dev, dev.title()),
                clicks=int(round(c)),
                impressions=int(round(i)),
                ctr_pct=ctr,
                avg_position=round(p, 1),
                share_pct=share,
            )
        )
    items.sort(key=lambda x: (-x.clicks, -x.impressions))
    return items


def _build_top_pages(
    page_rows: list[dict[str, Any]],
    snap: PerformanceSnapshotArtifact | None,
) -> list[TopPageItem]:
    snap_by_url: dict[str, Any] = {}
    if snap is not None:
        for u in snap.urls:
            nu = normalize_url(u.url) or u.url.strip().lower()
            snap_by_url[nu] = u

    items: list[TopPageItem] = []
    if page_rows:
        for r in page_rows:
            keys = r.get("keys") or []
            if not keys:
                continue
            url = str(keys[0]).strip()
            if not url or is_non_html_asset_url(url):
                continue
            clicks = int(round(float(r.get("clicks") or 0.0)))
            impr = int(round(float(r.get("impressions") or 0.0)))
            pos = round(float(r.get("position") or 0.0), 1)
            ctr = round((clicks / impr * 100.0) if impr > 0 else 0.0, 2)
            nu = normalize_url(url) or url.lower()
            su = snap_by_url.get(nu)
            items.append(
                TopPageItem(
                    url=url,
                    clicks=clicks,
                    impressions=impr,
                    ctr_pct=ctr,
                    position=pos,
                    clicks_change_pct=round(su.clicks_change_pct, 1) if su else None,
                    ga4_sessions=su.ga4_sessions if su else None,
                    ga4_conversions=float(su.ga4_conversions)
                    if (su and su.ga4_conversions is not None)
                    else None,
                    flag=su.flag if su else None,
                )
            )
    elif snap is not None:
        for u in snap.urls:
            items.append(
                TopPageItem(
                    url=u.url,
                    clicks=u.current_clicks,
                    impressions=u.current_impressions,
                    ctr_pct=round(u.current_ctr * 100.0, 2),
                    position=round(u.current_avg_pos, 1),
                    clicks_change_pct=round(u.clicks_change_pct, 1),
                    ga4_sessions=u.ga4_sessions,
                    ga4_conversions=float(u.ga4_conversions)
                    if u.ga4_conversions is not None
                    else None,
                    flag=u.flag,
                )
            )

    items.sort(key=lambda x: (-x.clicks, -x.impressions))
    return items[:15]


def _aggregate_ga4_rows(
    rows: list[dict[str, Any]],
) -> tuple[list[GA4DailyPoint], list[GA4ChannelPoint], dict[str, float]]:
    daily_map: dict[str, dict[str, float]] = {}
    channel_map: dict[str, dict[str, float]] = {}

    total_sessions = 0
    total_engaged = 0
    total_key_events = 0.0
    organic_sessions = 0
    organic_key_events = 0.0
    ai_sessions = 0

    for r in rows:
        d = str(r.get("date") or "")
        ch = str(r.get("channel") or "Unassigned")
        s = int(r.get("sessions") or 0)
        e = int(r.get("engaged_sessions") or 0)
        k = float(r.get("key_events") or 0.0)

        total_sessions += s
        total_engaged += e
        total_key_events += k

        ch_lower = ch.lower().strip()
        is_organic = ch_lower == "organic search"
        is_paid = (
            ch_lower.startswith("paid")
            or ch_lower in ("cross-network", "display")
        )
        is_direct = ch_lower == "direct"
        is_ai = (
            not is_paid
            and (
                ch_lower == "ai assistant"
                or ch_lower.startswith("ai ")
                or ch_lower.endswith(" ai")
                or " ai " in ch_lower
                or "chatgpt" in ch_lower
                or "assistant" in ch_lower
                or "perplexity" in ch_lower
            )
        )

        if is_organic:
            organic_sessions += s
            organic_key_events += k
        if is_ai:
            ai_sessions += s

        if d:
            db = daily_map.setdefault(
                d,
                {
                    "total": 0.0,
                    "organic": 0.0,
                    "paid": 0.0,
                    "direct": 0.0,
                    "ai": 0.0,
                    "other": 0.0,
                    "engaged": 0.0,
                    "key_events": 0.0,
                },
            )
            db["total"] += s
            db["engaged"] += e
            db["key_events"] += k
            if is_organic:
                db["organic"] += s
            elif is_paid:
                db["paid"] += s
            elif is_direct:
                db["direct"] += s
            elif is_ai:
                db["ai"] += s
            else:
                db["other"] += s

        cb = channel_map.setdefault(
            ch, {"sessions": 0.0, "engaged": 0.0, "key_events": 0.0}
        )
        cb["sessions"] += s
        cb["engaged"] += e
        cb["key_events"] += k

    daily_points = [
        GA4DailyPoint(
            date=d,
            total_sessions=int(v["total"]),
            organic_sessions=int(v["organic"]),
            paid_sessions=int(v["paid"]),
            direct_sessions=int(v["direct"]),
            ai_sessions=int(v["ai"]),
            other_sessions=int(v["other"]),
            engaged_sessions=int(v["engaged"]),
            key_events=round(v["key_events"], 1),
        )
        for d, v in sorted(daily_map.items())
    ]

    channel_points = [
        GA4ChannelPoint(
            channel=ch,
            sessions=int(v["sessions"]),
            engaged_sessions=int(v["engaged"]),
            engagement_rate_pct=round(
                (v["engaged"] / v["sessions"] * 100.0) if v["sessions"] > 0 else 0.0, 1
            ),
            key_events=round(v["key_events"], 1),
            share_pct=round(
                (v["sessions"] / total_sessions * 100.0) if total_sessions > 0 else 0.0,
                1,
            ),
        )
        for ch, v in sorted(
            channel_map.items(), key=lambda kv: (-kv[1]["sessions"], kv[0])
        )
    ]

    summary = {
        "total_sessions": float(total_sessions),
        "engaged_sessions": float(total_engaged),
        "engagement_rate_pct": round(
            (total_engaged / total_sessions * 100.0) if total_sessions > 0 else 0.0, 1
        ),
        "key_events": round(total_key_events, 1),
        "organic_sessions": float(organic_sessions),
        "organic_key_events": round(organic_key_events, 1),
        "organic_share_pct": round(
            (organic_sessions / total_sessions * 100.0) if total_sessions > 0 else 0.0,
            1,
        ),
        "ai_sessions": float(ai_sessions),
    }
    return daily_points, channel_points, summary


def _build_content_pipeline(p_jobs: list[OrchestratorJobORM]) -> list[PipelineStagePoint]:
    running_vals = {
        OrchestratorJobStatus.QUEUED.value,
        OrchestratorJobStatus.BRIEFING.value,
        OrchestratorJobStatus.BRIEF_READY.value,
        OrchestratorJobStatus.DRAFTING.value,
        OrchestratorJobStatus.QA_CHECKING.value,
        OrchestratorJobStatus.REVISION_REQUIRED.value,
    }
    stages = [
        (
            "writing",
            "Đang viết / Brief",
            sum(1 for j in p_jobs if j.status in running_vals),
        ),
        (
            "awaiting_approval",
            "Chờ duyệt chữ",
            sum(
                1
                for j in p_jobs
                if j.status == OrchestratorJobStatus.AWAITING_APPROVAL.value
            ),
        ),
        (
            "awaiting_media",
            "Chờ duyệt ảnh",
            sum(
                1
                for j in p_jobs
                if j.status == OrchestratorJobStatus.AWAITING_MEDIA.value
            ),
        ),
        (
            "media_approved",
            "Sẵn sàng đẩy Web",
            sum(
                1
                for j in p_jobs
                if j.status
                in (
                    OrchestratorJobStatus.MEDIA_APPROVED.value,
                    OrchestratorJobStatus.APPROVED.value,
                    OrchestratorJobStatus.PUSHING_CMS.value,
                )
            ),
        ),
        (
            "cms_draft",
            "Bản nháp WordPress",
            sum(
                1
                for j in p_jobs
                if j.status == OrchestratorJobStatus.CMS_DRAFT_PUSHED.value
            ),
        ),
        (
            "deployed",
            "Đã xuất bản",
            sum(
                1
                for j in p_jobs
                if j.status == OrchestratorJobStatus.DEPLOYED_MONITORING.value
            ),
        ),
    ]
    return [PipelineStagePoint(stage=k, label=lbl, count=cnt) for k, lbl, cnt in stages]


@router.get("/projects/{project_id}", response_model=ProjectDashboardResponse)
def get_project_dashboard(
    project_id: str,
    range: Literal["7d", "28d", "90d"] = Query(default="28d"),
    refresh: bool = Query(default=False),
    container: AppContainer = Depends(get_container),
) -> ProjectDashboardResponse:
    """Single-Project SEO Progress Dashboard strictly scoped to `project_id` with live GSC & GA4 trends."""
    project = resolve_project(project_id, container)
    ws = container.project_service.project_workspace_dir(project.slug)

    snapshots = load_perf_snapshots(ws, project.id)
    snap = snapshots[-1] if snapshots else None
    audit = load_latest_tech_audit(ws, project.id)
    changelog = load_change_log(ws, project.id)
    roadmap = load_roadmap(ws, project.id)
    draft = load_topical_map_draft(ws, project.id)

    with container.db.session() as sess:
        p_jobs = sess.scalars(
            select(OrchestratorJobORM).where(OrchestratorJobORM.project_id == project.id)
        ).all()

    done, total, cluster_progress = _compute_topical_progress(roadmap, draft, list(p_jobs))

    # Resolve live connectors
    days = {"7d": 7, "28d": 28, "90d": 90}[range]
    today = date.today()
    gsc_end = today - timedelta(days=3)
    gsc_start = gsc_end - timedelta(days=days - 1)
    gsc_prev_end = gsc_start - timedelta(days=1)
    gsc_prev_start = gsc_prev_end - timedelta(days=days - 1)

    ga4_end = today - timedelta(days=1)
    ga4_start = ga4_end - timedelta(days=days - 1)
    ga4_prev_end = ga4_start - timedelta(days=1)
    ga4_prev_start = ga4_prev_end - timedelta(days=days - 1)

    gsc_conn = container.connector_factory.create("gsc", project.id)
    ga4_conn = container.connector_factory.create("ga4", project.id)
    wp_conn = container.connector_factory.create("wordpress", project.id)
    has_wp = bool(str((wp_conn.config or {}).get("site_url") or "").strip())

    gsc_live_ok = isinstance(gsc_conn, GSCConnector) and gsc_conn.has_live_connection()
    ga4_live_ok = isinstance(ga4_conn, GA4Connector) and ga4_conn.has_live_connection()
    wp_live_ok = isinstance(wp_conn, WordPressConnector) and has_wp

    gsc_date_curr: list[dict[str, Any]] = []
    gsc_date_prev: list[dict[str, Any]] = []
    gsc_device_rows: list[dict[str, Any]] = []
    gsc_query_rows: list[dict[str, Any]] = []
    gsc_page_rows: list[dict[str, Any]] = []
    ga4_rows_curr: list[dict[str, Any]] = []
    ga4_rows_prev: list[dict[str, Any]] = []
    wp_activity_raw: dict[str, Any] | None = None

    def _safe(label: str, fn):
        try:
            return fn()
        except Exception as exc:
            logger.warning("Dashboard live fetch '%s' failed for %s: %s", label, project.slug, exc)
            return []

    def _safe_wp(label: str, fn):
        try:
            return fn()
        except Exception as exc:
            logger.warning("Dashboard live fetch '%s' failed for %s: %s", label, project.slug, exc)
            return {"source": "error", "error_detail": str(exc)}

    futures: dict[str, Any] = {}
    if gsc_live_ok or ga4_live_ok or wp_live_ok:
        with ThreadPoolExecutor(max_workers=8) as pool:
            if gsc_live_ok and isinstance(gsc_conn, GSCConnector):
                futures["gsc_date_curr"] = pool.submit(
                    _safe,
                    "gsc_date_curr",
                    lambda: gsc_conn.get_search_analytics(
                        project.domain,
                        gsc_start.isoformat(),
                        gsc_end.isoformat(),
                        ["date"],
                        bypass_cache=refresh,
                        ttl_hours=6.0,
                    ),
                )
                futures["gsc_date_prev"] = pool.submit(
                    _safe,
                    "gsc_date_prev",
                    lambda: gsc_conn.get_search_analytics(
                        project.domain,
                        gsc_prev_start.isoformat(),
                        gsc_prev_end.isoformat(),
                        ["date"],
                        bypass_cache=refresh,
                        ttl_hours=6.0,
                    ),
                )
                futures["gsc_device"] = pool.submit(
                    _safe,
                    "gsc_device",
                    lambda: gsc_conn.get_search_analytics(
                        project.domain,
                        gsc_start.isoformat(),
                        gsc_end.isoformat(),
                        ["device"],
                        bypass_cache=refresh,
                        ttl_hours=6.0,
                    ),
                )
                futures["gsc_query"] = pool.submit(
                    _safe,
                    "gsc_query",
                    lambda: gsc_conn.get_search_analytics(
                        project.domain,
                        gsc_start.isoformat(),
                        gsc_end.isoformat(),
                        ["query"],
                        bypass_cache=refresh,
                        ttl_hours=6.0,
                    ),
                )
                futures["gsc_page"] = pool.submit(
                    _safe,
                    "gsc_page",
                    lambda: gsc_conn.get_search_analytics(
                        project.domain,
                        gsc_start.isoformat(),
                        gsc_end.isoformat(),
                        ["page"],
                        bypass_cache=refresh,
                        ttl_hours=6.0,
                    ),
                )
            if ga4_live_ok and isinstance(ga4_conn, GA4Connector):
                futures["ga4_curr"] = pool.submit(
                    _safe,
                    "ga4_curr",
                    lambda: ga4_conn.get_daily_channel_metrics(
                        ga4_start.isoformat(),
                        ga4_end.isoformat(),
                        bypass_cache=refresh,
                        ttl_hours=6.0,
                    ),
                )
                futures["ga4_prev"] = pool.submit(
                    _safe,
                    "ga4_prev",
                    lambda: ga4_conn.get_daily_channel_metrics(
                        ga4_prev_start.isoformat(),
                        ga4_prev_end.isoformat(),
                        bypass_cache=refresh,
                        ttl_hours=6.0,
                    ),
                )
            if wp_live_ok and isinstance(wp_conn, WordPressConnector):
                futures["wp_activity"] = pool.submit(
                    _safe_wp,
                    "wp_activity",
                    lambda: wp_conn.get_content_activity(
                        bypass_cache=refresh,
                        ttl_hours=0.25,
                    ),
                )

            gsc_date_curr = futures["gsc_date_curr"].result() if "gsc_date_curr" in futures else []
            gsc_date_prev = futures["gsc_date_prev"].result() if "gsc_date_prev" in futures else []
            gsc_device_rows = futures["gsc_device"].result() if "gsc_device" in futures else []
            gsc_query_rows = futures["gsc_query"].result() if "gsc_query" in futures else []
            gsc_page_rows = futures["gsc_page"].result() if "gsc_page" in futures else []
            ga4_rows_curr = futures["ga4_curr"].result() if "ga4_curr" in futures else []
            ga4_rows_prev = futures["ga4_prev"].result() if "ga4_prev" in futures else []
            wp_activity_raw = futures["wp_activity"].result() if "wp_activity" in futures else None

    if isinstance(wp_activity_raw, dict):
        try:
            content_activity = ProjectContentActivity.model_validate(wp_activity_raw)
        except Exception as exc:
            logger.warning("Failed to parse WP content activity for %s: %s", project.slug, exc)
            content_activity = ProjectContentActivity(source="error", error_detail=str(exc))
    else:
        content_activity = ProjectContentActivity(
            source="not_configured",
            error_detail="Chưa cấu hình WordPress Site URL trong Dự án & Cài đặt.",
        )

    wordpress_source: Literal["live_api", "auth_required", "none"] = (
        "live_api"
        if content_activity.source == "wordpress_api"
        else "auth_required"
        if content_activity.source == "auth_required"
        else "none"
    )

    # Build GSC trend & KPIs (prefer live daily API, fallback to Stage 14 snapshots)
    gsc_source: Literal["live_api", "snapshot", "none"] = "none"
    avg_pos_prev: float | None = None
    avg_ctr_prev: float | None = None
    gsc_range_start: str | None = None
    gsc_range_end: str | None = None

    if gsc_date_curr:
        gsc_source = "live_api"
        trend_points, clicks_curr, impr_curr, avg_pos, avg_ctr = _summarize_gsc_date_rows(
            gsc_date_curr
        )
        _, clicks_prev, impr_prev, prev_pos_val, prev_ctr_val = _summarize_gsc_date_rows(
            gsc_date_prev
        )
        clicks_change = _pct_change(clicks_curr, clicks_prev) or 0.0
        impr_change = _pct_change(impr_curr, impr_prev) or 0.0
        avg_pos_prev = prev_pos_val if prev_pos_val > 0 else None
        avg_ctr_prev = prev_ctr_val if impr_prev > 0 else None
        gsc_range_start = trend_points[0].date if trend_points else gsc_start.isoformat()
        gsc_range_end = trend_points[-1].date if trend_points else gsc_end.isoformat()
    else:
        trend_points, avg_pos, avg_ctr = _build_gsc_trend_series(
            range_key=range, snapshots=snapshots
        )
        if snap is not None:
            gsc_source = "snapshot"
            clicks_curr = snap.total_current_clicks
            clicks_prev = snap.total_prev_clicks
            clicks_change = round(snap.site_clicks_change_pct, 1)
            impr_curr = snap.total_current_impressions
            impr_prev = snap.total_prev_impressions
            impr_change = (
                round(((impr_curr - impr_prev) / impr_prev) * 100.0, 1)
                if impr_prev > 0
                else 0.0
            )
            avg_ctr = round((clicks_curr / impr_curr * 100.0) if impr_curr > 0 else avg_ctr, 2)
            gsc_range_start = snap.current_start_date
            gsc_range_end = snap.current_end_date
        else:
            clicks_curr = 0
            clicks_prev = 0
            clicks_change = 0.0
            impr_curr = 0
            impr_prev = 0
            impr_change = 0.0

    # Build GSC breakdowns
    position_buckets, top_queries, quick_win_queries = _build_ranking_buckets_and_queries(
        gsc_query_rows
    )
    device_breakdown = _build_device_breakdown(gsc_device_rows)
    top_pages = _build_top_pages(gsc_page_rows, snap)

    # Build GA4 trend & channel mix
    ga4_source: Literal["live_api", "snapshot", "none"] = "none"
    ga4_daily_trend: list[GA4DailyPoint] = []
    ga4_channel_mix: list[GA4ChannelPoint] = []
    ga4_total_sessions = 0
    ga4_total_sessions_prev = 0
    ga4_total_change_pct: float | None = None
    ga4_organic_sessions = 0
    ga4_organic_sessions_prev = 0
    ga4_organic_change_pct: float | None = None
    ga4_organic_share_pct = 0.0
    ga4_engagement_rate_pct = 0.0
    ga4_key_events = 0.0
    ga4_organic_key_events = 0.0
    ga4_ai_sessions = 0
    ga4_range_start: str | None = None
    ga4_range_end: str | None = None

    if ga4_rows_curr:
        ga4_source = "live_api"
        ga4_daily_trend, ga4_channel_mix, ga4_curr_sum = _aggregate_ga4_rows(ga4_rows_curr)
        _, _, ga4_prev_sum = _aggregate_ga4_rows(ga4_rows_prev)
        ga4_total_sessions = int(ga4_curr_sum["total_sessions"])
        ga4_total_sessions_prev = int(ga4_prev_sum["total_sessions"])
        ga4_total_change_pct = _pct_change(ga4_total_sessions, ga4_total_sessions_prev)
        ga4_organic_sessions = int(ga4_curr_sum["organic_sessions"])
        ga4_organic_sessions_prev = int(ga4_prev_sum["organic_sessions"])
        ga4_organic_change_pct = _pct_change(ga4_organic_sessions, ga4_organic_sessions_prev)
        ga4_organic_share_pct = float(ga4_curr_sum["organic_share_pct"])
        ga4_engagement_rate_pct = float(ga4_curr_sum["engagement_rate_pct"])
        ga4_key_events = float(ga4_curr_sum["key_events"])
        ga4_organic_key_events = float(ga4_curr_sum["organic_key_events"])
        ga4_ai_sessions = int(ga4_curr_sum["ai_sessions"])
        ga4_range_start = ga4_daily_trend[0].date if ga4_daily_trend else ga4_start.isoformat()
        ga4_range_end = ga4_daily_trend[-1].date if ga4_daily_trend else ga4_end.isoformat()

    # Tech audit pillars
    tech_pillars: list[TechPillarPoint] = []
    if audit is not None and audit.health_pillars:
        for pil in audit.health_pillars:
            tech_pillars.append(
                TechPillarPoint(
                    id=str(pil.get("id") or ""),
                    name=str(pil.get("name") or ""),
                    short_name=str(pil.get("short_name") or pil.get("name") or ""),
                    score=int(round(float(pil.get("score") or 0))),
                    status=str(pil.get("status") or "UNKNOWN"),
                    pass_count=int(pil.get("pass_count") or 0),
                    fail_count=int(pil.get("fail_count") or 0),
                    critical_count=int(pil.get("critical_count") or 0),
                )
            )

    url_health_flags = dict(snap.flag_counts or {}) if snap else {}
    decay_count = int(url_health_flags.get("CONTENT_DECAY", 0))
    critical_drop_count = int(url_health_flags.get("CRITICAL_DROP", 0))
    quick_win_count = int(url_health_flags.get("QUICK_WIN", 0))
    cannibal_count = int(url_health_flags.get("CANNIBALIZATION", 0))

    pending_approvals = sum(
        1
        for j in p_jobs
        if j.status
        in (
            OrchestratorJobStatus.AWAITING_APPROVAL.value,
            OrchestratorJobStatus.AWAITING_MEDIA.value,
            OrchestratorJobStatus.MEDIA_APPROVED.value,
            OrchestratorJobStatus.FAILED_NEEDS_HUMAN.value,
        )
    )
    awaiting_media_count = sum(
        1
        for j in p_jobs
        if j.status == OrchestratorJobStatus.AWAITING_MEDIA.value
    )
    media_approved_count = sum(
        1
        for j in p_jobs
        if j.status == OrchestratorJobStatus.MEDIA_APPROVED.value
    )
    cms_draft_count = sum(
        1
        for j in p_jobs
        if j.status == OrchestratorJobStatus.CMS_DRAFT_PUSHED.value
    )
    spent_today, daily_limit = container.orchestrator.guardrails.get_daily_budget_status(
        project.id
    )

    roi_items: list[ChangeLogROIItem] = []
    if changelog is not None:
        for entry in reversed(changelog.entries):
            latest_ev = entry.evaluations[-1] if entry.evaluations else None
            roi_items.append(
                ChangeLogROIItem(
                    entry_id=entry.entry_id,
                    url=entry.url,
                    action_type=entry.action_type,
                    deployed_date=entry.deployed_date,
                    baseline_clicks_28d=entry.baseline_clicks_28d,
                    baseline_pos_28d=entry.baseline_pos_28d,
                    latest_milestone=latest_ev.evaluation_milestone if latest_ev else None,
                    current_clicks_28d=latest_ev.current_clicks_28d if latest_ev else None,
                    current_pos_28d=latest_ev.current_pos_28d if latest_ev else None,
                    clicks_change_pct=round(latest_ev.clicks_change_pct, 1)
                    if latest_ev
                    else None,
                    verdict=latest_ev.verdict if latest_ev else "PENDING",
                    notes=entry.notes,
                )
            )

    th_score = compute_tech_health_score(audit)
    kpis = ProjectKPIs(
        clicks_current=clicks_curr,
        clicks_prev=clicks_prev,
        clicks_change_pct=clicks_change,
        impressions_current=impr_curr,
        impressions_prev=impr_prev,
        impressions_change_pct=impr_change,
        avg_position=avg_pos,
        avg_position_prev=avg_pos_prev,
        avg_ctr_pct=avg_ctr,
        avg_ctr_prev_pct=avg_ctr_prev,
        ga4_total_sessions=ga4_total_sessions,
        ga4_total_sessions_prev=ga4_total_sessions_prev,
        ga4_total_change_pct=ga4_total_change_pct,
        ga4_organic_sessions=ga4_organic_sessions,
        ga4_organic_sessions_prev=ga4_organic_sessions_prev,
        ga4_organic_change_pct=ga4_organic_change_pct,
        ga4_organic_share_pct=ga4_organic_share_pct,
        ga4_engagement_rate_pct=ga4_engagement_rate_pct,
        ga4_key_events=ga4_key_events,
        ga4_organic_key_events=ga4_organic_key_events,
        ga4_ai_sessions=ga4_ai_sessions,
        topical_map_done=done,
        topical_map_total=total,
        topical_map_pct=round((done / total * 100.0) if total > 0 else 0.0, 1),
        tech_health_score=th_score,
        tech_health_status=tech_health_status(audit),
        tech_audit_date=audit.audit_date if audit else None,
        content_decay_count=decay_count,
        critical_drop_count=critical_drop_count,
        quick_win_count=quick_win_count,
        cannibalization_count=cannibal_count,
        pending_approvals_count=pending_approvals,
        jobs_awaiting_media_count=awaiting_media_count,
        jobs_media_approved_count=media_approved_count,
        jobs_cms_draft_count=cms_draft_count,
        today_spend_usd=round(spent_today, 4),
        daily_budget_limit_usd=round(daily_limit, 2),
    )

    data_sources = DashboardDataSources(
        gsc_source=gsc_source,
        ga4_source=ga4_source,
        wordpress_source=wordpress_source,
        has_tech_audit=audit is not None,
        has_topical_map=total > 0,
        has_wordpress=has_wp,
        gsc_start_date=gsc_range_start,
        gsc_end_date=gsc_range_end,
        ga4_start_date=ga4_range_start,
        ga4_end_date=ga4_range_end,
        total_ranked_queries=len(gsc_query_rows),
        total_ranked_pages=len(gsc_page_rows) if gsc_page_rows else (len(snap.urls) if snap else 0),
    )

    return ProjectDashboardResponse(
        project=project,
        range=range,
        kpis=kpis,
        data_sources=data_sources,
        gsc_trend=trend_points,
        ga4_daily_trend=ga4_daily_trend,
        ga4_channel_mix=ga4_channel_mix,
        gsc_position_buckets=position_buckets,
        gsc_devices=device_breakdown,
        top_queries=top_queries,
        quick_win_queries=quick_win_queries,
        top_pages=top_pages,
        tech_health_pillars=tech_pillars,
        url_health_flags=url_health_flags,
        content_pipeline=_build_content_pipeline(list(p_jobs)),
        content_activity=content_activity,
        cluster_progress=cluster_progress,
        changelog_roi=roi_items,
    )
