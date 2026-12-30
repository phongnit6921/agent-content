"""Execution implementations for all 10 daily/weekly SEO automation tasks (Web Dashboard only, no Telegram)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import re
import socket
import ssl
from typing import Any, Literal
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
import httpx
from sqlalchemy import func, select

from src.audit.runner import create_run, execute_run
from src.audit.store import AuditBusyError
from src.clients.ai_router import AIRouter
from src.clients.factory import ConnectorFactory
from src.clients.wordpress_client import WordPressConnector
from src.core.config import Settings
from src.core.database import DatabaseManager, backup_sqlite_database
from src.core.db_models import AutomationRunORM, CostLogORM
from src.core.exceptions import BudgetExceededError
from src.core.orchestrator import SEOOrchestrator
from src.core.project_service import ProjectService
from src.models.article import FinalArticlePayload
from src.models.audit import AuditOptions
from src.models.automation import (
    BriefingActionItem,
    DailyBriefingArtifact,
    InternalLinkOpportunitiesArtifact,
    InternalLinkOpportunity,
    ProjectBriefingSummary,
)
from src.models.inventory import InventoryArtifact
from src.models.monitoring import ActionTicketsArtifact, PerformanceSnapshotArtifact
from src.models.orchestrator import OrchestratorJobStatus
from src.models.project import ProjectRead
from src.models.roadmap import RoadmapArtifact
from src.stages.monitoring_common import (
    COMPETITOR_SITEMAPS_SUBDIR,
    GSC_SNAPSHOTS_SUBDIR,
    MONITORING_SUBDIR,
    TICKETS_SUBDIR,
    MonitoringRuntime,
)
from src.stages.monitoring_pipeline import run_competitor_watch_pipeline
from src.stages.stage7_content_brief import _resolve_brief_slug
from src.stages.stage14_perf_decay import run_stage14_perf_decay
from src.stages.stage16_changelog_impact import (
    load_change_log_store,
    record_change_log_entry,
    run_stage16_changelog_impact,
)
from src.stages.stage17_competitor_watch import run_stage17_competitor_watch
from src.stages.stage18_tickets_alerting import run_stage18_tickets_alerting
from src.stages.stage19_qa_deterministic import load_qa_rubric
from src.stages.strategy_common import ARTIFACT_INVENTORY, ARTIFACT_ROADMAP_JSON
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.text_norm import extract_url_slug, normalize_url, normalize_vietnamese_keyword

logger = logging.getLogger(__name__)

_TRANSIENT_ERROR_PATTERNS = (
    "timeout",
    "timed out",
    "429",
    "rate limit",
    "too many requests",
    "502",
    "503",
    "504",
    "bad gateway",
    "service unavailable",
    "connection reset",
    "connection aborted",
    "temporarily unavailable",
    "remoteprotocolerror",
    "connecterror",
    "readerror",
)

_NON_RETRYABLE_PATTERNS = (
    "budget",
    "token",
    "guardrail",
    "thiếu nguồn",
    "missing",
    "credentials",
    "permission",
    "401",
    "403",
    "invalid",
)

_STOPWORDS_VI = frozenset(
    {
        "va", "cua", "cho", "la", "co", "khong", "trong", "voi", "nhung", "cac",
        "mot", "nhu", "khi", "tu", "den", "ve", "tai", "de", "duoc", "bi", "se",
        "da", "dang", "theo", "nay", "do", "bao", "nhieu", "gia", "tot", "nhat",
        "huong", "dan", "chi", "tiet", "nam", "2024", "2025", "2026", "2027",
    }
)


@dataclass
class TaskOutcome:
    status: Literal["completed", "skipped", "failed"]
    summary: str
    metrics: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass
class AutomationContext:
    settings: Settings
    db: DatabaseManager
    project_service: ProjectService
    ai_router: AIRouter
    connector_factory: ConnectorFactory
    orchestrator: SEOOrchestrator


def _automations_dir(settings: Settings) -> Path:
    d = settings.repo_root / "data" / "automations"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


def _read_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _connector_configured(ctx: AutomationContext, project_id: str, connector_name: str) -> bool:
    rows = ctx.project_service.list_project_connectors(project_id)
    row = next((r for r in rows if r.connector_name == connector_name), None)
    if row is None:
        return False
    has_creds = bool(row.credentials_masked)
    if connector_name == "gsc":
        return bool(
            has_creds
            or row.config.get("gsc_property")
            or row.config.get("property_url")
            or row.config.get("site_url")
        )
    if connector_name == "ga4":
        return bool(has_creds or row.config.get("property_id"))
    if connector_name == "wordpress":
        return bool(row.config.get("site_url") and has_creds)
    if connector_name == "dataforseo":
        return bool(has_creds)
    return bool(has_creds or row.config)


def _make_monitoring_runtime(ctx: AutomationContext, project: ProjectRead) -> MonitoringRuntime:
    return MonitoringRuntime(
        settings=ctx.settings,
        project=project,
        project_service=ctx.project_service,
        ai_router=ctx.ai_router,
        connector_factory=ctx.connector_factory,
    )


def _latest_perf_snapshot(ws: Path, project_id: str) -> PerformanceSnapshotArtifact | None:
    snap_dir = ws / MONITORING_SUBDIR / GSC_SNAPSHOTS_SUBDIR
    if not snap_dir.is_dir():
        return None
    files = sorted(snap_dir.glob("*_perf.json"))
    for fp in reversed(files):
        try:
            snap = read_json_artifact(PerformanceSnapshotArtifact, fp)
            if not snap.project_id or snap.project_id == project_id:
                return snap
        except Exception:
            continue
    return None


def _auto_spend_today_for_project(db: DatabaseManager, project_id: str) -> tuple[float, int]:
    start_utc = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    with db.session() as sess:
        row = sess.execute(
            select(
                func.coalesce(func.sum(AutomationRunORM.cost_usd), 0.0),
                func.coalesce(func.sum(AutomationRunORM.tokens_used), 0),
            ).where(
                AutomationRunORM.project_id == project_id,
                AutomationRunORM.started_at >= start_utc,
            )
        ).one()
    return float(row[0] or 0.0), int(row[1] or 0)


# ==============================================================================
# 1. DAILY GSC + GA4 PULSE (STAGE 14 — 0 AI TOKENS)
# ==============================================================================
def run_daily_gsc_ga4_pulse(
    ctx: AutomationContext,
    project: ProjectRead,
    config: dict[str, Any],
) -> TaskOutcome:
    if not _connector_configured(ctx, project.id, "gsc"):
        return TaskOutcome(
            status="skipped",
            summary=f"Bỏ qua [{project.slug}]: chưa cấu hình kết nối Google Search Console.",
            metrics={"reason": "gsc_not_configured"},
        )
    runtime = _make_monitoring_runtime(ctx, project)
    compare_mode = "yoy" if str(config.get("compare_mode", "prev")) == "yoy" else "prev"
    include_ga4 = bool(config.get("include_ga4", True)) and _connector_configured(
        ctx, project.id, "ga4"
    )
    snap = run_stage14_perf_decay(
        runtime,
        snapshot_date=date.today(),
        compare_mode=compare_mode,
        include_ga4=include_ga4,
    )
    flags = snap.flag_counts or {}
    summary = (
        f"GSC 28 ngày: {snap.total_current_clicks:,} clicks ({snap.site_clicks_change_pct:+.1f}%), "
        f"tụt mạnh: {flags.get('CRITICAL_DROP', 0)}, suy giảm: {flags.get('CONTENT_DECAY', 0)}, "
        f"quick win: {flags.get('QUICK_WIN', 0)}, ăn thịt từ khóa: {flags.get('CANNIBALIZATION', 0)}."
    )
    return TaskOutcome(
        status="completed",
        summary=summary,
        metrics={
            "snapshot_date": snap.snapshot_date,
            "clicks_28d": snap.total_current_clicks,
            "prev_clicks_28d": snap.total_prev_clicks,
            "clicks_change_pct": snap.site_clicks_change_pct,
            "impressions_28d": snap.total_current_impressions,
            "flag_counts": flags,
            "site_critical_drop": snap.site_critical_drop,
        },
    )


# ==============================================================================
# 2. DAILY COMPETITOR SITEMAP RADAR (STAGE 17 — 0 AI TOKENS)
# ==============================================================================
def run_daily_competitor_radar(
    ctx: AutomationContext,
    project: ProjectRead,
    config: dict[str, Any],
) -> TaskOutcome:
    runtime = _make_monitoring_runtime(ctx, project)
    source_ctx = runtime.load_source_context()
    if not source_ctx.competitor_domains:
        return TaskOutcome(
            status="skipped",
            summary=f"Bỏ qua [{project.slug}]: chưa khai báo competitor_domains trong Bối cảnh dự án.",
            metrics={"reason": "no_competitor_domains"},
        )
    _job_id, comp_summary = run_competitor_watch_pipeline(
        settings=ctx.settings,
        project_service=ctx.project_service,
        ai_router=ctx.ai_router,
        connector_factory=ctx.connector_factory,
        project_slug_or_id=project.id,
        scan_date=date.today(),
    )
    new_urls = sum(len(d.new_urls_detected) for d in comp_summary.diffs)
    removed_urls = sum(len(d.removed_urls_detected) for d in comp_summary.diffs)
    topics: list[str] = []
    for d in comp_summary.diffs:
        topics.extend(d.inferred_new_topics[:5])
    summary = (
        f"Đã quét {comp_summary.competitors_scanned} đối thủ: "
        f"+{new_urls} bài mới, -{removed_urls} bài gỡ."
        + (f" Chủ đề nổi bật: {', '.join(topics[:4])}." if topics else "")
    )
    return TaskOutcome(
        status="completed",
        summary=summary,
        metrics={
            "competitors_scanned": comp_summary.competitors_scanned,
            "new_urls": new_urls,
            "removed_urls": removed_urls,
            "top_new_topics": topics[:10],
        },
    )


# ==============================================================================
# 3. DAILY WP PUBLISH SYNC + CHANGELOG 14/30/60D (STAGE 16 — 0 AI TOKENS)
# ==============================================================================
def run_daily_wp_sync_and_changelog(
    ctx: AutomationContext,
    project: ProjectRead,
    config: dict[str, Any],
) -> TaskOutcome:
    runtime = _make_monitoring_runtime(ctx, project)
    sync_wp = bool(config.get("sync_wordpress_publish", True))
    eval_milestones = bool(config.get("evaluate_milestones", True))

    synced_urls: list[str] = []
    wp_checked = 0
    wp_configured = _connector_configured(ctx, project.id, "wordpress")

    if sync_wp and wp_configured:
        wp: Any = ctx.connector_factory.create("wordpress", project_slug_or_id=project.id)
        assert isinstance(wp, WordPressConnector)
        jobs = ctx.orchestrator.store.list_jobs(project.id)
        draft_jobs = [j for j in jobs if j.status == OrchestratorJobStatus.CMS_DRAFT_PUSHED]
        existing_cl = load_change_log_store(runtime)
        tracked_norm_urls = {normalize_url(e.url) for e in existing_cl.entries if e.url}

        for job in draft_jobs:
            wp_checked += 1
            post_data: dict[str, Any] | None = None
            try:
                if job.cms_post_id:
                    post_data = wp.get_post(int(job.cms_post_id))
                if post_data is None and job.slug:
                    post_data = wp.find_post_by_slug(job.slug)
            except Exception as exc:
                logger.warning("WP publish sync lookup failed for job %s: %s", job.job_id, exc)
                continue
            if not post_data:
                continue
            wp_status = str(post_data.get("status") or "").strip().lower()
            if wp_status != "publish":
                continue

            live_url = str(post_data.get("link") or job.target_url or "").strip()
            pub_date = date.today()
            raw_date = str(post_data.get("date") or post_data.get("date_gmt") or "").strip()
            if len(raw_date) >= 10:
                try:
                    pub_date = date.fromisoformat(raw_date[:10])
                except ValueError:
                    pub_date = date.today()

            raw_action = str(job.metadata.get("action_tag") or "").upper()
            action_type: Literal["NEW", "REFRESH", "MERGE"] = (
                "REFRESH"
                if raw_action == "REFRESH" or job.source_type == "M3_TICKET_REFRESH"
                else ("MERGE" if raw_action == "MERGE" or job.source_type == "M3_TICKET_MERGE" else "NEW")
            )
            norm_live = normalize_url(live_url)
            entry_id = ""
            if norm_live and norm_live not in tracked_norm_urls:
                entry = record_change_log_entry(
                    runtime,
                    url=live_url,
                    action_type=action_type,
                    deployed_date=pub_date,
                    notes=f"Auto-synced from WordPress publish (job {job.job_id})",
                )
                entry_id = entry.entry_id
                tracked_norm_urls.add(norm_live)

            try:
                ctx.orchestrator.store.transition_status(
                    job.job_id,
                    OrchestratorJobStatus.DEPLOYED_MONITORING,
                    actor="automation_wp_sync",
                    cms_status="publish",
                    mark_completed=True,
                    metadata_updates={
                        "wp_published_url": live_url,
                        "wp_published_date": pub_date.isoformat(),
                        "changelog_entry_id": entry_id or job.metadata.get("changelog_entry_id"),
                    },
                )
            except Exception as exc:
                logger.warning("Failed transitioning job %s to DEPLOYED_MONITORING: %s", job.job_id, exc)
            synced_urls.append(live_url)

    gsc_configured = _connector_configured(ctx, project.id, "gsc")
    changelog_evaluated = 0
    verdict_counts: dict[str, int] = {}
    total_tracked = len(load_change_log_store(runtime).entries)

    if eval_milestones and gsc_configured and total_tracked > 0:
        latest_perf = _latest_perf_snapshot(runtime.workspace_dir, project.id)
        cl_summary = run_stage16_changelog_impact(
            runtime,
            evaluation_date=date.today(),
            perf_snapshot=latest_perf,
        )
        changelog_evaluated = len(cl_summary.evaluated_reports)
        verdict_counts = dict(cl_summary.verdict_counts)
        total_tracked = cl_summary.total_tracked_entries

    if not wp_configured and not gsc_configured:
        return TaskOutcome(
            status="skipped",
            summary=f"Bỏ qua [{project.slug}]: chưa kết nối cả WordPress lẫn GSC.",
            metrics={"reason": "wp_and_gsc_not_configured"},
        )

    summary = (
        f"WP sync: kiểm tra {wp_checked} bản nháp, đồng bộ {len(synced_urls)} bài đã Publish. "
        f"ChangeLog: {total_tracked} URL đang theo dõi, đánh giá mới {changelog_evaluated} mốc 14/30/60D."
    )
    return TaskOutcome(
        status="completed",
        summary=summary,
        metrics={
            "wp_checked": wp_checked,
            "wp_published_synced": len(synced_urls),
            "synced_urls": synced_urls[:20],
            "total_tracked_entries": total_tracked,
            "newly_evaluated_milestones": changelog_evaluated,
            "verdict_counts": verdict_counts,
        },
    )


# ==============================================================================
# 4. DAILY CANARY TECH WATCHDOG (LIGHTWEIGHT, 0 AI TOKENS)
# ==============================================================================
def _check_ssl_days_remaining(domain: str, timeout: float = 6.0) -> tuple[int | None, str | None]:
    parsed = urlsplit(domain)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return None, None
    host = parsed.hostname
    port = parsed.port or 443
    try:
        context = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with context.wrap_socket(sock, server_hostname=host) as ssock:
                cert = ssock.getpeercert()
        not_after = cert.get("notAfter") if cert else None
        if not not_after:
            return None, None
        expires = datetime.strptime(str(not_after), "%b %d %H:%M:%S %Y %Z").replace(
            tzinfo=timezone.utc
        )
        days = int((expires - datetime.now(timezone.utc)).total_seconds() // 86400)
        return days, expires.date().isoformat()
    except Exception as exc:
        return None, f"SSL check error: {exc}"


def _collect_canary_urls(ws: Path, project_id: str, domain: str, limit: int) -> list[str]:
    base = domain.rstrip("/")
    urls: list[str] = [f"{base}/"]
    seen: set[str] = {normalize_url(urls[0])}

    def _push(raw_url: str | None) -> None:
        if len(urls) >= limit:
            return
        if not raw_url:
            return
        u = raw_url.strip()
        if not u.startswith(("http://", "https://")):
            return
        norm = normalize_url(u)
        if not norm or norm in seen:
            return
        seen.add(norm)
        urls.append(u)

    perf = _latest_perf_snapshot(ws, project_id)
    if perf and perf.urls:
        ranked = sorted(perf.urls, key=lambda x: (-x.current_clicks, -x.current_impressions))
        for item in ranked:
            _push(item.url)

    rm_path = ws / ARTIFACT_ROADMAP_JSON
    if rm_path.is_file() and len(urls) < limit:
        try:
            rm = read_json_artifact(RoadmapArtifact, rm_path)
            for node in sorted(rm.nodes, key=lambda n: -float(n.priority_score or 0)):
                if node.target_url and node.action_tag in ("KEEP", "REFRESH"):
                    _push(node.target_url)
        except Exception:
            pass

    inv_path = ws / ARTIFACT_INVENTORY
    if inv_path.is_file() and len(urls) < limit:
        try:
            inv = read_json_artifact(InventoryArtifact, inv_path)
            for page in inv.existing_pages:
                _push(getattr(page, "url", ""))
        except Exception:
            pass

    return urls[:limit]


def run_daily_canary_tech_watchdog(
    ctx: AutomationContext,
    project: ProjectRead,
    config: dict[str, Any],
) -> TaskOutcome:
    ws = ctx.project_service.project_workspace_dir(project.slug)
    domain = project.domain.rstrip("/")
    limit = max(3, min(50, int(config.get("canary_url_limit", 20))))
    ssl_warn_days = max(1, int(config.get("ssl_warn_days", 14)))
    timeout = float(config.get("timeout_seconds", 12))

    issues: list[dict[str, Any]] = []
    checked_pages: list[dict[str, Any]] = []

    # 1. SSL expiry check
    ssl_days, ssl_info = _check_ssl_days_remaining(domain)
    if ssl_days is not None and ssl_days < 0:
        issues.append(
            {
                "severity": "CRITICAL",
                "category": "SSL",
                "url": domain,
                "detail": f"Chứng chỉ SSL đã hết hạn ({ssl_info}).",
            }
        )
    elif ssl_days is not None and ssl_days <= ssl_warn_days:
        issues.append(
            {
                "severity": "HIGH",
                "category": "SSL",
                "url": domain,
                "detail": f"Chứng chỉ SSL chỉ còn {ssl_days} ngày (hết hạn {ssl_info}).",
            }
        )

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; SchoolDoSEOCanary/1.0; +https://school.local)"
    }
    with httpx.Client(follow_redirects=True, timeout=timeout, headers=headers) as client:
        # 2. robots.txt check
        robots_url = f"{domain}/robots.txt"
        try:
            r_rob = client.get(robots_url)
            if r_rob.status_code >= 400:
                issues.append(
                    {
                        "severity": "HIGH",
                        "category": "ROBOTS",
                        "url": robots_url,
                        "detail": f"robots.txt trả về HTTP {r_rob.status_code}.",
                    }
                )
            else:
                # Detect accidental blanket Disallow: / under User-agent: *
                in_star = False
                for raw_line in r_rob.text.splitlines():
                    line = raw_line.split("#", 1)[0].strip()
                    low = line.lower()
                    if low.startswith("user-agent:"):
                        in_star = low.split(":", 1)[1].strip() == "*"
                    elif in_star and low == "disallow: /":
                        issues.append(
                            {
                                "severity": "CRITICAL",
                                "category": "ROBOTS_BLOCK_ALL",
                                "url": robots_url,
                                "detail": "robots.txt đang có `Disallow: /` cho User-agent: * (chặn toàn bộ Googlebot!).",
                            }
                        )
                        break
        except Exception as exc:
            issues.append(
                {
                    "severity": "HIGH",
                    "category": "ROBOTS",
                    "url": robots_url,
                    "detail": f"Không đọc được robots.txt: {exc}",
                }
            )

        # 3. sitemap.xml check
        sitemap_url = f"{domain}/sitemap.xml"
        try:
            r_sm = client.get(sitemap_url)
            if r_sm.status_code >= 400:
                # Fallback common WordPress sitemap
                r_wp_sm = client.get(f"{domain}/sitemap_index.xml")
                if r_wp_sm.status_code >= 400:
                    issues.append(
                        {
                            "severity": "HIGH",
                            "category": "SITEMAP",
                            "url": sitemap_url,
                            "detail": f"sitemap.xml ({r_sm.status_code}) và sitemap_index.xml ({r_wp_sm.status_code}) đều lỗi.",
                        }
                    )
        except Exception as exc:
            issues.append(
                {
                    "severity": "MEDIUM",
                    "category": "SITEMAP",
                    "url": sitemap_url,
                    "detail": f"Không kiểm tra được sitemap.xml: {exc}",
                }
            )

        # 4. Top Money / Traffic URLs check
        target_urls = _collect_canary_urls(ws, project.id, domain, limit)
        for url in target_urls:
            try:
                resp = client.get(url)
                code = resp.status_code
                x_robots = (resp.headers.get("x-robots-tag") or "").lower()
                page_record: dict[str, Any] = {
                    "url": url,
                    "final_url": str(resp.url),
                    "status_code": code,
                    "elapsed_ms": int(resp.elapsed.total_seconds() * 1000),
                    "has_schema": False,
                }
                if code >= 500:
                    issues.append(
                        {
                            "severity": "CRITICAL",
                            "category": "HTTP_5XX",
                            "url": url,
                            "detail": f"Trang trả về lỗi máy chủ HTTP {code}.",
                        }
                    )
                elif code >= 400:
                    issues.append(
                        {
                            "severity": "CRITICAL" if url.rstrip("/") == domain else "HIGH",
                            "category": "HTTP_4XX",
                            "url": url,
                            "detail": f"Trang trả về lỗi HTTP {code}.",
                        }
                    )
                else:
                    if "noindex" in x_robots:
                        issues.append(
                            {
                                "severity": "CRITICAL",
                                "category": "NOINDEX",
                                "url": url,
                                "detail": f"Header X-Robots-Tag chứa noindex ({x_robots}).",
                            }
                        )
                    ctype = (resp.headers.get("content-type") or "").lower()
                    if "html" in ctype or not ctype:
                        soup = BeautifulSoup(resp.text, "html.parser")
                        meta_rob = soup.find("meta", attrs={"name": re.compile(r"^robots$", re.I)})
                        if meta_rob and "noindex" in str(meta_rob.get("content") or "").lower():
                            issues.append(
                                {
                                    "severity": "CRITICAL",
                                    "category": "NOINDEX",
                                    "url": url,
                                    "detail": "Thẻ <meta name='robots'> đang chứa noindex!",
                                }
                            )
                        title_tag = soup.find("title")
                        if not title_tag or not title_tag.get_text(strip=True):
                            issues.append(
                                {
                                    "severity": "MEDIUM",
                                    "category": "MISSING_TITLE",
                                    "url": url,
                                    "detail": "Trang bị thiếu hoặc trống thẻ <title>.",
                                }
                            )
                        h1_tag = soup.find("h1")
                        if not h1_tag or not h1_tag.get_text(strip=True):
                            issues.append(
                                {
                                    "severity": "MEDIUM",
                                    "category": "MISSING_H1",
                                    "url": url,
                                    "detail": "Trang bị thiếu thẻ <h1>.",
                                }
                            )
                        canon = soup.find("link", attrs={"rel": lambda v: v and "canonical" in [x.lower() for x in (v if isinstance(v, list) else [v])]})
                        if canon and canon.get("href"):
                            canon_abs = urljoin(str(resp.url), str(canon.get("href")).strip())
                            if normalize_url(canon_abs) != normalize_url(str(resp.url)):
                                page_record["canonical"] = canon_abs
                                issues.append(
                                    {
                                        "severity": "HIGH",
                                        "category": "CANONICAL_MISMATCH",
                                        "url": url,
                                        "detail": f"Canonical trỏ sang URL khác: {canon_abs}",
                                    }
                                )
                        has_schema = bool(
                            soup.find("script", attrs={"type": re.compile(r"application/ld\+json", re.I)})
                        )
                        page_record["has_schema"] = has_schema
                checked_pages.append(page_record)
            except Exception as exc:
                issues.append(
                    {
                        "severity": "CRITICAL" if url.rstrip("/") == domain else "HIGH",
                        "category": "FETCH_ERROR",
                        "url": url,
                        "detail": f"Không thể tải trang: {exc}",
                    }
                )
                checked_pages.append({"url": url, "status_code": 0, "error": str(exc)})

    crit_count = sum(1 for i in issues if i["severity"] == "CRITICAL")
    high_count = sum(1 for i in issues if i["severity"] == "HIGH")
    canary_status = "CRITICAL" if crit_count > 0 else ("WARN" if high_count > 0 or issues else "OK")

    artifact = {
        "project_id": project.id,
        "project_slug": project.slug,
        "domain": domain,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "status": canary_status,
        "ssl_days_remaining": ssl_days,
        "urls_checked": len(checked_pages),
        "critical_count": crit_count,
        "high_count": high_count,
        "total_issues": len(issues),
        "issues": issues,
        "pages": checked_pages,
    }
    canary_dir = ws / MONITORING_SUBDIR / "canary_checks"
    _atomic_write_json(canary_dir / f"{date.today().isoformat()}_canary.json", artifact)
    _atomic_write_json(canary_dir / "latest.json", artifact)

    summary = (
        f"Canary [{canary_status}]: kiểm tra {len(checked_pages)} URL + robots/sitemap/SSL → "
        f"{crit_count} lỗi nghiêm trọng, {high_count} lỗi cao, tổng {len(issues)} cảnh báo."
    )
    return TaskOutcome(
        status="completed",
        summary=summary,
        metrics={
            "canary_status": canary_status,
            "urls_checked": len(checked_pages),
            "critical_count": crit_count,
            "high_count": high_count,
            "total_issues": len(issues),
            "ssl_days_remaining": ssl_days,
        },
    )


# ==============================================================================
# 5. DAILY QUEUE WATCHDOG & TRANSIENT AUTO-RETRY (0 AI TOKENS)
# ==============================================================================
def _is_transient_error(error_message: str | None) -> bool:
    low = (error_message or "").lower()
    if not low:
        return False
    if any(p in low for p in _NON_RETRYABLE_PATTERNS):
        return False
    return any(p in low for p in _TRANSIENT_ERROR_PATTERNS)


def run_daily_queue_watchdog(
    ctx: AutomationContext,
    project: ProjectRead,
    config: dict[str, Any],
) -> TaskOutcome:
    stale_hours = max(1, int(config.get("stale_hours", 48)))
    auto_retry = bool(config.get("auto_retry_transient", True))
    max_auto_retries = max(0, min(3, int(config.get("max_auto_retries", 1))))

    now_utc = datetime.now(timezone.utc)
    cutoff = now_utc - timedelta(hours=stale_hours)
    jobs = ctx.orchestrator.store.list_jobs(project.id)

    watch_statuses = {
        OrchestratorJobStatus.AWAITING_APPROVAL,
        OrchestratorJobStatus.AWAITING_MEDIA,
        OrchestratorJobStatus.MEDIA_APPROVED,
        OrchestratorJobStatus.CMS_DRAFT_PUSHED,
    }

    stale_items: list[dict[str, Any]] = []
    retried_job_ids: list[str] = []
    failed_items: list[dict[str, Any]] = []

    for job in jobs:
        updated = job.updated_at
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        age_hours = round((now_utc - updated).total_seconds() / 3600.0, 1)

        if job.status in watch_statuses and updated <= cutoff:
            stale_items.append(
                {
                    "job_id": job.job_id,
                    "slug": job.slug,
                    "status": job.status.value,
                    "age_hours": age_hours,
                }
            )
        elif job.status == OrchestratorJobStatus.FAILED_NEEDS_HUMAN:
            failed_items.append(
                {
                    "job_id": job.job_id,
                    "slug": job.slug,
                    "error": (job.error_message or "")[:200],
                    "age_hours": age_hours,
                }
            )
            prev_auto = int(job.metadata.get("auto_retry_count") or 0)
            if auto_retry and prev_auto < max_auto_retries and _is_transient_error(job.error_message):
                try:
                    resume = str(job.metadata.get("resume_from_status") or "")
                    ws = ctx.project_service.project_workspace_dir(project.slug)
                    payload_path = ws / "08_articles" / job.slug / "final_payload.json"
                    if resume == "QA_CHECKING" and payload_path.is_file():
                        saved = read_json_artifact(FinalArticlePayload, payload_path)
                        next_status = (
                            OrchestratorJobStatus.QA_CHECKING
                            if saved.project_id == project.id and saved.slug == job.slug
                            else OrchestratorJobStatus.QUEUED
                        )
                    elif resume in ("DRAFTING", "BRIEF_READY", "REVISION_REQUIRED"):
                        next_status = OrchestratorJobStatus.BRIEF_READY
                    else:
                        next_status = OrchestratorJobStatus.QUEUED

                    ctx.orchestrator.store.transition_status(
                        job.job_id,
                        next_status,
                        actor="automation_queue_watchdog",
                        clear_error=True,
                        metadata_updates={
                            "auto_retry_count": prev_auto + 1,
                            "auto_retried_at": now_utc.isoformat(),
                            "stop_reason": None,
                            "resume_from_status": None,
                        },
                    )
                    ctx.orchestrator.process_job(job.job_id, project_slug_or_id=project.id)
                    retried_job_ids.append(job.job_id)
                except Exception as exc:
                    logger.warning("Auto-retry failed for job %s: %s", job.job_id, exc)

    ws = ctx.project_service.project_workspace_dir(project.slug)
    report = {
        "project_id": project.id,
        "project_slug": project.slug,
        "checked_at": now_utc.isoformat(),
        "stale_hours_threshold": stale_hours,
        "stale_count": len(stale_items),
        "stale_items": stale_items,
        "failed_count": len(failed_items),
        "failed_items": failed_items,
        "auto_retried_job_ids": retried_job_ids,
    }
    _atomic_write_json(ws / MONITORING_SUBDIR / "queue_watchdog_latest.json", report)

    summary = (
        f"Hàng đợi: {len(stale_items)} bài tồn >{stale_hours}h, "
        f"{len(failed_items)} bài lỗi, đã tự retry {len(retried_job_ids)} bài lỗi mạng tạm thời."
    )
    return TaskOutcome(
        status="completed",
        summary=summary,
        metrics={
            "stale_count": len(stale_items),
            "failed_count": len(failed_items),
            "auto_retried_count": len(retried_job_ids),
            "auto_retried_job_ids": retried_job_ids,
        },
    )


# ==============================================================================
# 6. DAILY INTERNAL LINK OPPORTUNITY RADAR (0 AI TOKENS)
# ==============================================================================
def _tokenize_phrase(text: str) -> set[str]:
    norm = normalize_vietnamese_keyword(text or "")
    tokens = [t for t in re.split(r"[^a-z0-9]+", norm) if len(t) >= 2 and t not in _STOPWORDS_VI]
    return set(tokens)


def run_daily_internal_link_radar(
    ctx: AutomationContext,
    project: ProjectRead,
    config: dict[str, Any],
) -> TaskOutcome:
    lookback_days = max(1, int(config.get("lookback_days", 14)))
    max_per_target = max(1, min(10, int(config.get("max_suggestions_per_target", 5))))
    ws = ctx.project_service.project_workspace_dir(project.slug)
    runtime = _make_monitoring_runtime(ctx, project)

    # 1. Gather recently published / pushed target articles
    cutoff_date = date.today() - timedelta(days=lookback_days)
    targets: list[dict[str, str]] = []
    seen_targets: set[str] = set()

    cl_store = load_change_log_store(runtime)
    for entry in reversed(cl_store.entries):
        try:
            d = date.fromisoformat(entry.deployed_date[:10])
        except Exception:
            d = date.today()
        if d < cutoff_date:
            continue
        norm_u = normalize_url(entry.url)
        if not norm_u or norm_u in seen_targets:
            continue
        seen_targets.add(norm_u)
        targets.append(
            {
                "url": entry.url,
                "slug": extract_url_slug(entry.url),
                "title": "",
                "keyword": extract_url_slug(entry.url).replace("-", " "),
                "published_date": entry.deployed_date,
            }
        )

    # Also include recently pushed/deployed orchestrator jobs
    for job in ctx.orchestrator.store.list_jobs(project.id):
        if job.status not in (
            OrchestratorJobStatus.DEPLOYED_MONITORING,
            OrchestratorJobStatus.CMS_DRAFT_PUSHED,
        ):
            continue
        updated = job.updated_at
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        if updated.date() < cutoff_date:
            continue
        url = str(job.metadata.get("wp_published_url") or job.target_url or "").strip()
        if not url:
            continue
        norm_u = normalize_url(url)
        if not norm_u or norm_u in seen_targets:
            continue
        seen_targets.add(norm_u)
        targets.append(
            {
                "url": url,
                "slug": job.slug,
                "title": str(job.metadata.get("main_keyword") or job.slug.replace("-", " ")),
                "keyword": str(job.metadata.get("main_keyword") or job.slug.replace("-", " ")),
                "published_date": updated.date().isoformat(),
            }
        )

    if not targets:
        artifact = InternalLinkOpportunitiesArtifact(
            project_id=project.id,
            project_slug=project.slug,
            generated_at=datetime.now(timezone.utc),
            total_targets_scanned=0,
            total_suggestions=0,
            opportunities=[],
        )
        write_json_artifact(artifact, ws / MONITORING_SUBDIR / "internal_link_opportunities.json")
        return TaskOutcome(
            status="completed",
            summary=f"Chưa có bài mới xuất bản/đẩy nháp trong {lookback_days} ngày gần đây.",
            metrics={"targets_scanned": 0, "total_suggestions": 0},
        )

    # 2. Load candidate source pages from Roadmap & Inventory
    roadmap: RoadmapArtifact | None = None
    rm_path = ws / ARTIFACT_ROADMAP_JSON
    if rm_path.is_file():
        try:
            roadmap = read_json_artifact(RoadmapArtifact, rm_path)
        except Exception:
            roadmap = None

    inventory: InventoryArtifact | None = None
    inv_path = ws / ARTIFACT_INVENTORY
    if inv_path.is_file():
        try:
            inventory = read_json_artifact(InventoryArtifact, inv_path)
        except Exception:
            inventory = None

    source_pool: list[dict[str, Any]] = []
    seen_sources: set[str] = set()
    node_by_norm_url: dict[str, Any] = {}

    if roadmap:
        for node in roadmap.nodes:
            norm_u = normalize_url(node.target_url)
            if not norm_u:
                continue
            node_by_norm_url[norm_u] = node
            if node.action_tag in ("KEEP", "REFRESH") and norm_u not in seen_sources:
                seen_sources.add(norm_u)
                source_pool.append(
                    {
                        "url": node.target_url,
                        "title": node.main_keyword or node.h1 or extract_url_slug(node.target_url),
                        "cluster_id": node.cluster_id,
                        "tokens": _tokenize_phrase(f"{node.main_keyword} {extract_url_slug(node.target_url)}"),
                        "source": "roadmap",
                    }
                )

    if inventory:
        for page in inventory.existing_pages:
            raw_u = getattr(page, "url", "")
            norm_u = normalize_url(raw_u)
            if not norm_u or norm_u in seen_sources:
                continue
            seen_sources.add(norm_u)
            title = str(getattr(page, "title", "") or extract_url_slug(raw_u).replace("-", " "))
            source_pool.append(
                {
                    "url": raw_u,
                    "title": title,
                    "cluster_id": None,
                    "tokens": _tokenize_phrase(f"{title} {extract_url_slug(raw_u)}"),
                    "source": "inventory",
                }
            )

    opportunities: list[InternalLinkOpportunity] = []
    total_suggestions = 0

    for target in targets:
        norm_t = normalize_url(target["url"])
        t_node = node_by_norm_url.get(norm_t)
        t_cluster = getattr(t_node, "cluster_id", None)
        t_kw = (getattr(t_node, "main_keyword", "") if t_node else "") or target["keyword"]
        t_tokens = _tokenize_phrase(f"{t_kw} {target['slug'].replace('-', ' ')}")

        scored: list[tuple[float, dict[str, Any]]] = []
        for cand in source_pool:
            if normalize_url(cand["url"]) == norm_t:
                continue
            score = 0.0
            reasons: list[str] = []
            if t_cluster and cand.get("cluster_id") == t_cluster:
                score += 5.0
                reasons.append("Cùng cụm chủ đề (Cluster)")
            overlap = t_tokens & cand["tokens"]
            if overlap:
                score += min(4.0, len(overlap) * 1.2)
                reasons.append(f"Chung từ khóa: {', '.join(sorted(overlap)[:4])}")
            if score >= 2.0:
                scored.append(
                    (
                        score,
                        {
                            "source_url": cand["url"],
                            "source_title": cand["title"],
                            "suggested_anchor": t_kw or target["slug"].replace("-", " "),
                            "relevance_score": round(score, 2),
                            "reason": "; ".join(reasons),
                        },
                    )
                )
        scored.sort(key=lambda item: (-item[0], item[1]["source_url"]))
        top_cands = [item[1] for item in scored[:max_per_target]]
        if top_cands:
            total_suggestions += len(top_cands)
            opportunities.append(
                InternalLinkOpportunity(
                    target_url=target["url"],
                    target_slug=target["slug"],
                    target_title=target["title"] or t_kw,
                    target_keyword=t_kw,
                    published_date=target["published_date"],
                    source_candidates=top_cands,
                )
            )

    artifact = InternalLinkOpportunitiesArtifact(
        project_id=project.id,
        project_slug=project.slug,
        generated_at=datetime.now(timezone.utc),
        total_targets_scanned=len(targets),
        total_suggestions=total_suggestions,
        opportunities=opportunities,
    )
    write_json_artifact(artifact, ws / MONITORING_SUBDIR / "internal_link_opportunities.json")

    summary = (
        f"Quét {len(targets)} bài mới (trong {lookback_days} ngày) → "
        f"tìm thấy {total_suggestions} gợi ý bài cũ cần chèn Internal Link."
    )
    return TaskOutcome(
        status="completed",
        summary=summary,
        metrics={
            "targets_scanned": len(targets),
            "targets_with_suggestions": len(opportunities),
            "total_suggestions": total_suggestions,
        },
    )


# ==============================================================================
# 7. DAILY AUTO-WRITE DRIP (BUDGET-GUARDED, DRAFT-ONLY)
# ==============================================================================
def run_daily_auto_write_drip(
    ctx: AutomationContext,
    project: ProjectRead,
    config: dict[str, Any],
    *,
    max_daily_auto_usd: float = 2.5,
) -> TaskOutcome:
    max_articles = max(1, min(5, int(config.get("max_articles_per_day", 1))))
    max_auto_tokens = max(50_000, int(config.get("max_daily_auto_tokens", 500_000)))
    include_tickets = bool(config.get("include_tickets", True))
    include_roadmap = bool(config.get("include_roadmap", True))

    # 1. Enforce project daily budget AND automation-specific caps
    try:
        ctx.orchestrator.guardrails.check_daily_budget(project.id)
    except BudgetExceededError as exc:
        return TaskOutcome(
            status="skipped",
            summary=f"Dừng tự động viết bài [{project.slug}]: chạm trần ngân sách dự án hôm nay.",
            metrics={"reason": "project_budget_exceeded", "detail": str(exc)},
        )

    auto_spent_usd, auto_spent_tokens = _auto_spend_today_for_project(ctx.db, project.id)
    if max_daily_auto_usd > 0 and auto_spent_usd >= max_daily_auto_usd:
        return TaskOutcome(
            status="skipped",
            summary=(
                f"Dừng tự động viết bài [{project.slug}]: chi phí tự động hôm nay "
                f"(${auto_spent_usd:.2f}) đã đạt trần ${max_daily_auto_usd:.2f}."
            ),
            metrics={"reason": "auto_usd_cap_reached", "auto_spent_usd": auto_spent_usd},
        )
    if auto_spent_tokens >= max_auto_tokens:
        return TaskOutcome(
            status="skipped",
            summary=(
                f"Dừng tự động viết bài [{project.slug}]: token tự động hôm nay "
                f"({auto_spent_tokens:,}) đã đạt trần {max_auto_tokens:,}."
            ),
            metrics={"reason": "auto_token_cap_reached", "auto_spent_tokens": auto_spent_tokens},
        )

    ws = ctx.project_service.project_workspace_dir(project.slug)
    rubric = load_qa_rubric(ctx.settings)
    max_rev = ctx.orchestrator._effective_max_revisions(rubric)
    created_jobs: list[dict[str, Any]] = []

    # 2. Candidate source A: High-priority OPEN REFRESH tickets from Module 3
    if include_tickets and len(created_jobs) < max_articles:
        t_dir = ws / MONITORING_SUBDIR / TICKETS_SUBDIR
        ticket_files = [
            p for p in sorted(t_dir.glob("*_action_tickets.json")) if not p.name.startswith("manual_")
        ] if t_dir.is_dir() else []
        if ticket_files:
            latest_tf = ticket_files[-1]
            try:
                art = read_json_artifact(ActionTicketsArtifact, latest_tf)
                candidates = [
                    t
                    for t in art.tickets
                    if t.status == "OPEN"
                    and t.suggested_action == "REFRESH"
                    and t.priority in ("P0_URGENT", "P1_HIGH")
                ]
                for tkt in candidates:
                    if len(created_jobs) >= max_articles:
                        break
                    slug = extract_url_slug(tkt.url) or tkt.ticket_id
                    dedup = ctx.orchestrator.guardrails.check_url_deduplication(
                        project.id, tkt.url, slug=slug
                    )
                    if dedup.is_duplicate:
                        continue
                    job = ctx.orchestrator.store.create_job(
                        project_id=project.id,
                        source_type="M3_TICKET_REFRESH",
                        node_id=tkt.ticket_id,
                        target_url=tkt.url,
                        slug=slug,
                        max_revisions=max_rev,
                        actor="automation_drip",
                        metadata={
                            "action_tag": "REFRESH",
                            "ticket_file": str(latest_tf.resolve()),
                            "ticket_id": tkt.ticket_id,
                            "main_keyword": str(tkt.supporting_metrics.get("query") or slug.replace("-", " ")),
                            "auto_drip": True,
                        },
                    )
                    final_job, _qa = ctx.orchestrator.process_job(
                        job.job_id, project_slug_or_id=project.id
                    )
                    created_jobs.append(
                        {"job_id": final_job.job_id, "slug": final_job.slug, "status": final_job.status.value, "source": "ticket"}
                    )
            except Exception as exc:
                logger.warning("Auto-drip ticket scan warning for %s: %s", project.slug, exc)

    # 3. Candidate source B: Next actionable nodes from Module 1 Roadmap
    if include_roadmap and len(created_jobs) < max_articles:
        rm_path = ws / ARTIFACT_ROADMAP_JSON
        if rm_path.is_file():
            roadmap = read_json_artifact(RoadmapArtifact, rm_path)
            actionable = [n for n in roadmap.nodes if n.action_tag in ("NEW", "REFRESH")]
            actionable.sort(key=lambda n: (int(n.sprint_week or 999), -float(n.priority_score or 0.0), n.node_id))
            for node in actionable:
                if len(created_jobs) >= max_articles:
                    break
                article_slug = _resolve_brief_slug(node)
                dedup = ctx.orchestrator.guardrails.check_url_deduplication(
                    project.id, node.target_url, slug=article_slug
                )
                if dedup.is_duplicate:
                    continue
                # Double-check remaining daily budget before each article
                ctx.orchestrator.guardrails.check_daily_budget(project.id)
                src_type = "M3_TICKET_REFRESH" if node.action_tag == "REFRESH" else "ROADMAP_NEW"
                job = ctx.orchestrator.store.create_job(
                    project_id=project.id,
                    source_type=src_type,
                    node_id=node.node_id,
                    target_url=node.target_url,
                    slug=article_slug,
                    max_revisions=max_rev,
                    actor="automation_drip",
                    metadata={
                        "action_tag": node.action_tag,
                        "main_keyword": node.main_keyword,
                        "sprint_week": node.sprint_week,
                        "cannibal_urls": list(node.cannibal_urls),
                        "auto_drip": True,
                    },
                )
                final_job, _qa = ctx.orchestrator.process_job(
                    job.job_id, project_slug_or_id=project.id
                )
                created_jobs.append(
                    {"job_id": final_job.job_id, "slug": final_job.slug, "status": final_job.status.value, "source": "roadmap"}
                )

    if not created_jobs:
        return TaskOutcome(
            status="skipped",
            summary=f"Không có bài mới hợp lệ để viết tự động cho [{project.slug}] (chưa có Roadmap/Tickets hoặc đã trùng hàng đợi).",
            metrics={"created_count": 0},
        )

    awaiting = sum(1 for j in created_jobs if j["status"] == OrchestratorJobStatus.AWAITING_APPROVAL.value)
    summary = (
        f"Đã tự động sản xuất {len(created_jobs)}/{max_articles} bài cho [{project.slug}] "
        f"({awaiting} bài sẵn sàng chờ duyệt nội dung)."
    )
    return TaskOutcome(
        status="completed",
        summary=summary,
        metrics={"created_count": len(created_jobs), "jobs": created_jobs},
    )


# ==============================================================================
# 8. WEEKLY DEEP AUDIT & EXECUTIVE REPORT (NO TELEGRAM)
# ==============================================================================
def run_weekly_deep_audit_and_report(
    ctx: AutomationContext,
    project: ProjectRead,
    config: dict[str, Any],
) -> TaskOutcome:
    runtime = _make_monitoring_runtime(ctx, project)
    run_full_audit = bool(config.get("run_full_audit", True))
    gen_weekly_report = bool(config.get("generate_weekly_report", True))
    with_cwv = bool(config.get("with_cwv", True))

    audit_artifact = None
    audit_run_id = None
    if run_full_audit:
        options = AuditOptions(with_cwv=with_cwv)
        cfg_path = runtime.monitoring_dir / "audit_config.json"
        if cfg_path.is_file():
            try:
                raw_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(raw_cfg, dict) and isinstance(raw_cfg.get("options"), dict):
                    options = AuditOptions.model_validate(raw_cfg["options"])
            except Exception:
                pass
        try:
            audit_run = create_run(runtime, options)
            audit_run_id = audit_run.run_id
            execute_run(runtime, audit_run.run_id)
            from src.audit.runner import latest_artifact

            audit_artifact = latest_artifact(runtime.workspace_dir, project.id)
        except AuditBusyError:
            return TaskOutcome(
                status="skipped",
                summary=f"Bỏ qua Audit tuần [{project.slug}]: đang có 1 lượt Audit khác chạy.",
                metrics={"reason": "audit_busy"},
            )

    tickets_count = 0
    report_filename = ""
    if gen_weekly_report:
        perf_snap = None
        if _connector_configured(ctx, project.id, "gsc"):
            try:
                perf_snap = run_stage14_perf_decay(
                    runtime,
                    snapshot_date=date.today(),
                    compare_mode="prev",
                    include_ga4=_connector_configured(ctx, project.id, "ga4"),
                )
            except Exception as exc:
                logger.warning("Weekly stage14 skipped for %s: %s", project.slug, exc)
        else:
            perf_snap = _latest_perf_snapshot(runtime.workspace_dir, project.id)

        cl_summary = None
        try:
            cl_summary = run_stage16_changelog_impact(
                runtime, evaluation_date=date.today(), perf_snapshot=perf_snap
            )
        except Exception:
            cl_summary = None

        comp_summary = None
        try:
            source_ctx = runtime.load_source_context()
            if source_ctx.competitor_domains:
                comp_summary = run_stage17_competitor_watch(runtime, scan_date=date.today())
        except Exception:
            comp_summary = None

        stage18 = run_stage18_tickets_alerting(
            runtime,
            report_date=date.today(),
            perf_snapshot=perf_snap,
            tech_audit=audit_artifact,
            changelog_summary=cl_summary,
            competitor_summary=comp_summary,
            send_notifications=False,  # Strictly Web Dashboard only (no Telegram)
        )
        tickets_count = stage18.tickets_artifact.summary_counts.get("TOTAL", 0)
        report_filename = stage18.report_path.name

    health_score = getattr(audit_artifact, "health_score", None) if audit_artifact else None
    summary = (
        f"Audit tuần [{project.slug}] hoàn tất"
        + (f" (Điểm kỹ thuật: {health_score}/100)" if health_score is not None else "")
        + f", sinh {tickets_count} Action Ticket và cập nhật báo cáo tuần lên Dashboard."
    )
    return TaskOutcome(
        status="completed",
        summary=summary,
        metrics={
            "audit_run_id": audit_run_id,
            "health_score": health_score,
            "tickets_count": tickets_count,
            "report_filename": report_filename,
        },
    )


# ==============================================================================
# 9. GLOBAL DAILY HOUSEKEEPING: BACKUP DB, CLEAN CACHE, CHECK CONNECTORS (0 AI)
# ==============================================================================
def run_daily_housekeeping(
    ctx: AutomationContext,
    config: dict[str, Any],
) -> TaskOutcome:
    backup_keep_days = max(1, int(config.get("backup_keep_days", 14)))
    cache_max_age_days = max(1, int(config.get("cache_max_age_days", 7)))
    check_connectors = bool(config.get("check_connectors", True))

    now_utc = datetime.now(timezone.utc)
    backup_dir = ctx.settings.repo_root / "data" / "backups"
    backup_path = backup_sqlite_database(ctx.db.database_path, backup_dir=backup_dir)

    # Prune old backups
    pruned_backups = 0
    backup_cutoff = now_utc - timedelta(days=backup_keep_days)
    if backup_dir.is_dir():
        for fp in backup_dir.glob("*.db.bak"):
            try:
                mtime = datetime.fromtimestamp(fp.stat().st_mtime, tz=timezone.utc)
                if mtime < backup_cutoff:
                    fp.unlink(missing_ok=True)
                    pruned_backups += 1
            except OSError:
                continue

    # Prune expired cache files in data/.cache
    cache_dir = ctx.settings.repo_root / "data" / ".cache"
    cache_cutoff = now_utc - timedelta(days=cache_max_age_days)
    deleted_cache_files = 0
    freed_bytes = 0
    if cache_dir.is_dir():
        for fp in cache_dir.rglob("*"):
            if not fp.is_file():
                continue
            try:
                st = fp.stat()
                mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
                if mtime < cache_cutoff:
                    freed_bytes += st.st_size
                    fp.unlink(missing_ok=True)
                    deleted_cache_files += 1
            except OSError:
                continue

    # Lightweight connector health check (excluding notify/telegram)
    connector_warnings: list[str] = []
    if check_connectors:
        projects = ctx.project_service.list_projects(include_archived=False)
        for proj in projects:
            for cname in ("gsc", "ga4", "wordpress", "dataforseo"):
                if not _connector_configured(ctx, proj.id, cname):
                    continue
                try:
                    conn = ctx.connector_factory.create(cname, project_slug_or_id=proj.id)
                    hc = conn.health_check()
                    if hc.status == "ERROR":
                        connector_warnings.append(f"[{proj.slug}] {cname}: {hc.detail}")
                except Exception as exc:
                    connector_warnings.append(f"[{proj.slug}] {cname}: {exc}")

    freed_mb = round(freed_bytes / (1024 * 1024), 2)
    payload = {
        "checked_at": now_utc.isoformat(),
        "backup_file": backup_path.name if backup_path else None,
        "pruned_backups": pruned_backups,
        "deleted_cache_files": deleted_cache_files,
        "freed_cache_mb": freed_mb,
        "connector_warnings": connector_warnings,
    }
    _atomic_write_json(_automations_dir(ctx.settings) / "housekeeping_latest.json", payload)

    summary = (
        f"Đã sao lưu DB ({backup_path.name if backup_path else 'trống'}), "
        f"dọn {deleted_cache_files:,} file cache ({freed_mb:.2f} MB)"
        + (f", phát hiện {len(connector_warnings)} cảnh báo kết nối." if connector_warnings else ", tất cả kết nối đã cấu hình đều ổn.")
    )
    return TaskOutcome(
        status="completed",
        summary=summary,
        metrics=payload,
    )


# ==============================================================================
# 10. GLOBAL DAILY MORNING BRIEFING (WEB DASHBOARD DIGEST — NO TELEGRAM)
# ==============================================================================
def run_daily_morning_briefing(
    ctx: AutomationContext,
    config: dict[str, Any],
) -> TaskOutcome:
    now_utc = datetime.now(timezone.utc)
    today_str = date.today().isoformat()
    projects = ctx.project_service.list_projects(include_archived=False)

    start_utc = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    with ctx.db.session() as sess:
        runs_today = sess.scalars(
            select(AutomationRunORM).where(AutomationRunORM.started_at >= start_utc)
        ).all()
        cost_row = sess.execute(
            select(
                func.coalesce(func.sum(CostLogORM.estimated_usd), 0.0),
                func.coalesce(func.sum(CostLogORM.tokens_in + CostLogORM.tokens_out), 0),
            ).where(CostLogORM.created_at >= start_utc)
        ).one()

    total_today_spend = float(cost_row[0] or 0.0)
    total_today_tokens = int(cost_row[1] or 0)

    proj_summaries: list[ProjectBriefingSummary] = []
    action_items: list[BriefingActionItem] = []

    for proj in projects:
        ws = ctx.project_service.project_workspace_dir(proj.slug)
        perf = _latest_perf_snapshot(ws, proj.id)
        canary = _read_json_if_exists(ws / MONITORING_SUBDIR / "canary_checks" / "latest.json")
        qw = _read_json_if_exists(ws / MONITORING_SUBDIR / "queue_watchdog_latest.json")
        il = _read_json_if_exists(ws / MONITORING_SUBDIR / "internal_link_opportunities.json")

        # Latest competitor new URLs within 2 days
        comp_new_urls = 0
        comp_topics: list[str] = []
        comp_dir = ws / MONITORING_SUBDIR / COMPETITOR_SITEMAPS_SUBDIR
        if comp_dir.is_dir():
            cutoff_comp = (date.today() - timedelta(days=2)).isoformat()
            for fp in sorted(comp_dir.glob("*.json")):
                data = _read_json_if_exists(fp)
                if not data or str(data.get("scan_date") or "") < cutoff_comp:
                    continue
                diff = data.get("diff") or {}
                comp_new_urls += len(diff.get("new_urls_detected") or [])
                for t in (diff.get("inferred_new_topics") or [])[:3]:
                    if t not in comp_topics:
                        comp_topics.append(str(t))

        # ChangeLog verdicts
        runtime = _make_monitoring_runtime(ctx, proj)
        cl_store = load_change_log_store(runtime)
        not_indexed = 0
        negative_cl = 0
        for entry in cl_store.entries:
            if entry.impact_reports:
                latest_rep = entry.impact_reports[-1]
                if latest_rep.verdict == "NOT_INDEXED":
                    not_indexed += 1
                elif latest_rep.verdict == "NEGATIVE":
                    negative_cl += 1

        # Jobs counts
        jobs = ctx.orchestrator.store.list_jobs(proj.id)
        pending_approval = sum(1 for j in jobs if j.status == OrchestratorJobStatus.AWAITING_APPROVAL)
        pending_media = sum(1 for j in jobs if j.status == OrchestratorJobStatus.AWAITING_MEDIA)
        ready_push = sum(1 for j in jobs if j.status == OrchestratorJobStatus.MEDIA_APPROVED)
        failed_jobs = sum(1 for j in jobs if j.status == OrchestratorJobStatus.FAILED_NEEDS_HUMAN)
        stale_count = int((qw or {}).get("stale_count") or 0)
        il_count = int((il or {}).get("total_suggestions") or 0)

        wp_synced_today = 0
        for r in runs_today:
            if r.project_id == proj.id and r.task_type == "daily_wp_sync_and_changelog":
                try:
                    m = json.loads(r.metrics_json or "{}")
                    wp_synced_today += int(m.get("wp_published_synced") or 0)
                except Exception:
                    pass

        flags = (perf.flag_counts or {}) if perf else {}
        crit_drop = int(flags.get("CRITICAL_DROP", 0))
        decay_cnt = int(flags.get("CONTENT_DECAY", 0))
        qw_cnt = int(flags.get("QUICK_WIN", 0))
        canni_cnt = int(flags.get("CANNIBALIZATION", 0))

        canary_status = str((canary or {}).get("status") or "NOT_RUN")
        if canary_status not in ("OK", "WARN", "CRITICAL", "NOT_RUN"):
            canary_status = "NOT_RUN"
        canary_issues = int((canary or {}).get("total_issues") or 0)

        ps = ProjectBriefingSummary(
            project_id=proj.id,
            project_slug=proj.slug,
            project_name=proj.name,
            domain=proj.domain,
            gsc_clicks_28d=perf.total_current_clicks if perf else None,
            gsc_clicks_change_pct=perf.site_clicks_change_pct if perf else None,
            gsc_snapshot_date=perf.snapshot_date if perf else None,
            critical_drop_count=crit_drop,
            content_decay_count=decay_cnt,
            quick_win_count=qw_cnt,
            cannibalization_count=canni_cnt,
            canary_status=canary_status,  # type: ignore[arg-type]
            canary_issues_count=canary_issues,
            canary_checked_at=(canary or {}).get("checked_at"),
            competitor_new_urls=comp_new_urls,
            competitor_new_topics=comp_topics[:6],
            wp_published_synced_today=wp_synced_today,
            changelog_not_indexed_count=not_indexed,
            changelog_negative_count=negative_cl,
            pending_approval_count=pending_approval,
            pending_media_count=pending_media,
            ready_to_push_count=ready_push,
            stale_jobs_count=stale_count,
            failed_jobs_count=failed_jobs,
            internal_link_opportunities_count=il_count,
            today_spend_usd=ctx.project_service.get_daily_spend_usd(proj.id),
            today_tokens=ctx.project_service.get_daily_ai_tokens(proj.id),
        )
        proj_summaries.append(ps)

        # Prioritized Action Items
        if canary_status == "CRITICAL":
            action_items.append(
                BriefingActionItem(
                    severity="critical",
                    project_slug=proj.slug,
                    project_name=proj.name,
                    category="Kỹ thuật khẩn cấp",
                    title=f"[{proj.name}] Phát hiện lỗi kỹ thuật nghiêm trọng (Canary)",
                    detail=f"Canary ghi nhận {canary_issues} vấn đề (5xx/4xx/noindex/robots/SSL). Kiểm tra ngay!",
                    suggested_nav="monitoring",
                )
            )
        if crit_drop > 0 or (perf and perf.site_critical_drop):
            action_items.append(
                BriefingActionItem(
                    severity="critical",
                    project_slug=proj.slug,
                    project_name=proj.name,
                    category="Tụt traffic mạnh",
                    title=f"[{proj.name}] Có {crit_drop} URL tụt traffic nghiêm trọng",
                    detail=f"Clicks 28 ngày biến động {perf.site_clicks_change_pct:+.1f}%." if perf else "",
                    suggested_nav="monitoring",
                )
            )
        if not_indexed > 0:
            action_items.append(
                BriefingActionItem(
                    severity="warning",
                    project_slug=proj.slug,
                    project_name=proj.name,
                    category="Index",
                    title=f"[{proj.name}] {not_indexed} bài đã xuất bản chưa được Google index",
                    detail="Kiểm tra lại URL Inspection, sitemap và internal link trỏ về bài.",
                    suggested_nav="monitoring",
                )
            )
        if pending_approval > 0 or ready_push > 0 or stale_count > 0:
            action_items.append(
                BriefingActionItem(
                    severity="warning" if stale_count > 0 else "info",
                    project_slug=proj.slug,
                    project_name=proj.name,
                    category="Hàng đợi bài viết",
                    title=f"[{proj.name}] {pending_approval} bài chờ duyệt chữ · {pending_media} chờ ảnh · {ready_push} sẵn sàng đẩy WP",
                    detail=(
                        f"Có {stale_count} bài đã tồn lâu hơn ngưỡng nhắc."
                        if stale_count > 0
                        else "Mở Trung tâm duyệt để đẩy nhanh tiến độ xuất bản."
                    ),
                    suggested_nav="approvals",
                )
            )
        if comp_new_urls > 0:
            action_items.append(
                BriefingActionItem(
                    severity="info",
                    project_slug=proj.slug,
                    project_name=proj.name,
                    category="Đối thủ",
                    title=f"[{proj.name}] Đối thủ vừa đăng {comp_new_urls} bài mới",
                    detail=(
                        f"Chủ đề mới: {', '.join(comp_topics[:4])}"
                        if comp_topics
                        else "Xem chi tiết trong Giám sát đối thủ."
                    ),
                    suggested_nav="monitoring",
                )
            )
        if il_count > 0:
            action_items.append(
                BriefingActionItem(
                    severity="info",
                    project_slug=proj.slug,
                    project_name=proj.name,
                    category="Internal Link",
                    title=f"[{proj.name}] {il_count} gợi ý gắn Internal Link cho bài mới",
                    detail="Thêm link từ bài cũ cùng cụm chủ đề giúp bài mới index & lên top nhanh hơn.",
                    suggested_nav="automations",
                )
            )

    hk = _read_json_if_exists(_automations_dir(ctx.settings) / "housekeeping_latest.json") or {}
    connector_warnings = [str(w) for w in (hk.get("connector_warnings") or [])]
    if connector_warnings:
        action_items.append(
            BriefingActionItem(
                severity="warning",
                category="Hệ thống",
                title=f"Có {len(connector_warnings)} cảnh báo kết nối API",
                detail="; ".join(connector_warnings[:3]),
                suggested_nav="projects",
            )
        )

    sev_rank = {"critical": 0, "warning": 1, "info": 2, "success": 3}
    action_items.sort(key=lambda a: (sev_rank.get(a.severity, 9), a.project_slug or ""))

    crit_items = sum(1 for a in action_items if a.severity == "critical")
    warn_items = sum(1 for a in action_items if a.severity == "warning")
    if crit_items > 0:
        headline = f"Cần chú ý ngay: {crit_items} cảnh báo nghiêm trọng và {warn_items} nhắc việc trên {len(projects)} dự án."
    elif warn_items > 0:
        headline = f"Ổn định — có {warn_items} đầu việc cần xử lý trên {len(projects)} dự án hôm nay."
    else:
        headline = f"Tất cả {len(projects)} dự án đang vận hành ổn định, chưa có sự cố khẩn cấp."

    executive_summary = headline
    ai_summary_used = False
    if bool(config.get("use_ai_summary", False)) and action_items:
        try:
            bullets = "\n".join(f"- [{a.severity.upper()}] {a.title}: {a.detail}" for a in action_items[:10])
            res = ctx.ai_router.call_text(
                task_name="stage4_intent_classifier",
                system_prompt="Bạn là trợ lý quản trị SEO. Hãy tóm tắt 3 ưu tiên ngắn gọn bằng tiếng Việt (tối đa 80 từ).",
                user_prompt=f"Bản tin SEO ngày {today_str}:\n{bullets}",
            )
            if res and res.strip():
                executive_summary = res.strip()
                ai_summary_used = True
        except Exception as exc:
            logger.warning("Optional AI briefing summary skipped: %s", exc)

    hk_summary = ""
    if hk:
        hk_summary = (
            f"Backup gần nhất: {hk.get('backup_file') or '-'} · "
            f"Đã dọn {hk.get('deleted_cache_files', 0)} file cache ({hk.get('freed_cache_mb', 0)} MB)."
        )

    artifact = DailyBriefingArtifact(
        generated_at=now_utc,
        briefing_date=today_str,
        headline=headline,
        executive_summary=executive_summary,
        ai_summary_used=ai_summary_used,
        total_projects=len(projects),
        runs_today_total=len(runs_today),
        runs_today_completed=sum(1 for r in runs_today if r.status == "completed"),
        runs_today_failed=sum(1 for r in runs_today if r.status == "failed"),
        runs_today_skipped=sum(1 for r in runs_today if r.status == "skipped"),
        total_today_spend_usd=round(total_today_spend, 4),
        total_today_tokens=total_today_tokens,
        housekeeping_summary=hk_summary,
        connector_warnings=connector_warnings,
        action_items=action_items[:20],
        projects=proj_summaries,
    )

    b_dir = _automations_dir(ctx.settings) / "briefings"
    b_dir.mkdir(parents=True, exist_ok=True)
    write_json_artifact(artifact, b_dir / f"{today_str}_briefing.json")
    write_json_artifact(artifact, b_dir / "latest_briefing.json")

    return TaskOutcome(
        status="completed",
        summary=f"Đã tổng hợp Bản tin SEO ngày {today_str} ({len(projects)} dự án, {len(action_items)} mục hành động).",
        metrics={
            "briefing_date": today_str,
            "projects_count": len(projects),
            "action_items_count": len(action_items),
            "critical_items": crit_items,
            "warning_items": warn_items,
        },
    )


def load_latest_briefing(settings: Settings) -> DailyBriefingArtifact | None:
    path = _automations_dir(settings) / "briefings" / "latest_briefing.json"
    if not path.is_file():
        return None
    try:
        return read_json_artifact(DailyBriefingArtifact, path)
    except Exception:
        return None
