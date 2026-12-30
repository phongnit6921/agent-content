"""Stage 14: GSC & GA4 Performance Monitoring, Content Decay, Quick Wins & Cannibalization (100% Python)."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Literal
from urllib.parse import urlsplit

from src.clients.ga4_client import GA4Connector
from src.clients.gsc_client import GSCConnector
from src.models.monitoring import (
    PerformanceFlag,
    PerformanceSnapshotArtifact,
    URLPerformanceDelta,
)
from src.stages.monitoring_common import MonitoringRuntime, normalize_url_path
from src.stages.stage1_inventory import _extract_page_and_query
from src.utils.exporters import write_json_artifact
from src.utils.text_norm import (
    is_non_html_asset_url,
    normalize_url,
    normalize_vietnamese_keyword,
)

logger = logging.getLogger(__name__)


def _aggregate_gsc_period(
    rows: list[dict[str, Any]],
    dimensions: list[str],
    base_domain: str,
) -> tuple[
    dict[str, dict[str, Any]],
    dict[str, dict[str, dict[str, Any]]],
]:
    """Aggregate GSC rows by normalized URL and by `(normalized_query -> norm_url)`."""
    base_host = urlsplit(base_domain).netloc.lower()
    if base_host.startswith("www."):
        base_host = base_host[4:]
    url_stats: dict[str, dict[str, Any]] = {}
    query_urls: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)

    for row in rows:
        keys = list(row.get("keys") or [])
        clicks = float(row.get("clicks") or 0.0)
        impressions = float(row.get("impressions") or 0.0)
        position = float(row.get("position") or 0.0)

        page_url, query_text = _extract_page_and_query(keys, dimensions, base_domain)
        if not page_url or is_non_html_asset_url(page_url):
            continue
        norm_page = normalize_url(page_url)
        if not norm_page:
            continue
        page_host = urlsplit(norm_page).netloc.lower()
        if page_host.startswith("www."):
            page_host = page_host[4:]
        if base_host and page_host != base_host:
            continue

        bucket = url_stats.setdefault(
            norm_page,
            {
                "url": page_url,
                "clicks": 0.0,
                "impressions": 0.0,
                "pos_weighted": 0.0,
            },
        )
        bucket["clicks"] += clicks
        bucket["impressions"] += impressions
        bucket["pos_weighted"] += position * max(impressions, 1.0)

        if query_text:
            norm_q = normalize_vietnamese_keyword(query_text)
            if norm_q:
                q_bucket = query_urls[norm_q].setdefault(
                    norm_page,
                    {
                        "query": query_text.strip(),
                        "url": page_url,
                        "clicks": 0.0,
                        "impressions": 0.0,
                        "pos_weighted": 0.0,
                    },
                )
                q_bucket["clicks"] += clicks
                q_bucket["impressions"] += impressions
                q_bucket["pos_weighted"] += position * max(impressions, 1.0)

    return url_stats, query_urls


def _detect_cannibalization(
    query_urls: dict[str, dict[str, dict[str, Any]]],
    *,
    min_impressions: int,
    min_share: float,
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Identify queries with >= `min_impressions` where >=2 URLs each receive >= `min_share` impressions."""
    url_to_cannibal: dict[str, list[dict[str, Any]]] = defaultdict(list)
    clusters: list[dict[str, Any]] = []

    for _norm_q, per_url in query_urls.items():
        if len(per_url) < 2:
            continue
        total_impr = sum(float(v["impressions"]) for v in per_url.values())
        if total_impr < float(min_impressions):
            continue

        competing: list[tuple[str, str, float, float]] = []
        display_query = ""
        for norm_u, info in per_url.items():
            display_query = display_query or str(info["query"])
            impr = float(info["impressions"])
            share = impr / total_impr if total_impr > 0 else 0.0
            if share >= min_share:
                competing.append((norm_u, str(info["url"]), impr, round(share, 4)))

        if len(competing) < 2:
            continue

        competing.sort(key=lambda item: (-item[2], item[0]))
        competing_urls = [orig_u for _, orig_u, _, _ in competing]
        url_shares = {orig_u: share for _, orig_u, _, share in competing}

        cluster_info = {
            "query": display_query,
            "total_impressions": int(round(total_impr)),
            "competing_urls": competing_urls,
            "url_shares": url_shares,
        }
        clusters.append(cluster_info)

        for norm_u, orig_u, _impr, share in competing:
            url_to_cannibal[norm_u].append(
                {
                    "query": display_query,
                    "competing_urls": competing_urls,
                    "total_impressions": int(round(total_impr)),
                    "url_share": share,
                    "primary_url": competing_urls[0],
                    "is_primary_winner": orig_u == competing_urls[0],
                }
            )

    clusters.sort(key=lambda c: (-int(c["total_impressions"]), str(c["query"])))
    return url_to_cannibal, clusters


def _compute_clicks_change_pct(current_clicks: int, prev_clicks: int) -> float:
    if prev_clicks > 0:
        return round(((current_clicks - prev_clicks) / prev_clicks) * 100.0, 2)
    if current_clicks > 0:
        return 100.0
    return 0.0


def run_stage14_perf_decay(
    runtime: MonitoringRuntime,
    *,
    snapshot_date: date | None = None,
    compare_mode: Literal["prev", "yoy"] = "prev",
    window_days: int = 28,
    include_ga4: bool = True,
    data_lag_days: int | None = None,
) -> PerformanceSnapshotArtifact:
    """Execute Stage 14 deterministically with GSC 72h lag offset, period-safe CSV guard & property totals (`F12`, `F13`)."""
    as_of = snapshot_date or date.today()
    lag_days = max(
        0,
        int(
            runtime.settings.gsc_data_lag_days
            if data_lag_days is None
            else data_lag_days
        ),
    )
    source_ctx = runtime.load_source_context()
    base_domain = source_ctx.domain.rstrip("/")
    core_urls = runtime.load_core_and_pillar_urls(source_ctx)

    current_end = as_of - timedelta(days=lag_days)
    current_start = current_end - timedelta(days=max(1, window_days) - 1)
    if compare_mode == "yoy":
        prev_end = current_end - timedelta(days=365)
        prev_start = current_start - timedelta(days=365)
    else:
        prev_end = current_start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=max(1, window_days) - 1)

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
    curr_rows = gsc.get_search_analytics(
        site_url=site_url,
        start_date=current_start.isoformat(),
        end_date=current_end.isoformat(),
        dimensions=dimensions,
    )
    curr_meta = dict(getattr(gsc, "last_query_meta", {}) or {})

    prev_rows = gsc.get_search_analytics(
        site_url=site_url,
        start_date=prev_start.isoformat(),
        end_date=prev_end.isoformat(),
        dimensions=dimensions,
    )
    prev_meta = dict(getattr(gsc, "last_query_meta", {}) or {})

    curr_dims = [str(d).lower() for d in (curr_meta.get("dimensions_available") or dimensions)]
    prev_dims = [str(d).lower() for d in (prev_meta.get("dimensions_available") or dimensions)]
    eff_curr_dims = [d for d in dimensions if d in curr_dims] or dimensions
    eff_prev_dims = [d for d in dimensions if d in prev_dims] or dimensions

    curr_by_url, curr_query_urls = _aggregate_gsc_period(curr_rows, eff_curr_dims, base_domain)
    prev_by_url, _prev_query_urls = _aggregate_gsc_period(prev_rows, eff_prev_dims, base_domain)

    has_page_dim = "page" in curr_dims
    insufficient_prev = bool(
        prev_meta.get("insufficient_comparison_data", False)
        or curr_meta.get("insufficient_comparison_data", False)
    )
    is_truncated = bool(
        curr_meta.get("is_truncated", False) or prev_meta.get("is_truncated", False)
    )

    comparison_status: Literal[
        "OK",
        "INSUFFICIENT_PREV_DATA",
        "TRUNCATED_SAMPLE",
        "QUERY_ONLY_CSV",
    ] = "OK"
    if not has_page_dim and curr_rows:
        comparison_status = "QUERY_ONLY_CSV"
    elif insufficient_prev:
        comparison_status = "INSUFFICIENT_PREV_DATA"
    elif is_truncated:
        comparison_status = "TRUNCATED_SAMPLE"

    # Optional GA4 metrics keyed by normalized URL path
    ga4_by_path: dict[str, dict[str, Any]] = {}
    if include_ga4:
        try:
            ga4: Any = runtime.connector_factory.create(
                "ga4", project_slug_or_id=runtime.project.id
            )
            assert isinstance(ga4, GA4Connector)
            raw_ga4 = ga4.get_page_metrics(
                start_date=current_start.isoformat(),
                end_date=current_end.isoformat(),
            )
            for raw_path, metric in (raw_ga4 or {}).items():
                ga4_by_path[normalize_url_path(raw_path)] = metric
        except Exception as exc:
            logger.warning(
                "Stage 14 optional GA4 join skipped for project '%s': %s",
                runtime.project.slug,
                exc,
            )

    # Site-wide totals: prefer true property-level `dimensions=[]` totals over query-filtered row sums (`F13`)
    curr_site_totals = (
        gsc.get_site_totals(site_url, current_start.isoformat(), current_end.isoformat())
        if hasattr(gsc, "get_site_totals")
        else None
    )
    prev_site_totals = (
        gsc.get_site_totals(site_url, prev_start.isoformat(), prev_end.isoformat())
        if (
            hasattr(gsc, "get_site_totals")
            and comparison_status in ("OK", "TRUNCATED_SAMPLE")
        )
        else None
    )

    if isinstance(curr_site_totals, dict) and "clicks" in curr_site_totals:
        total_curr_clicks = int(round(float(curr_site_totals.get("clicks") or 0.0)))
        total_curr_impr = int(round(float(curr_site_totals.get("impressions") or 0.0)))
    else:
        total_curr_clicks = int(round(sum(v["clicks"] for v in curr_by_url.values())))
        total_curr_impr = int(round(sum(v["impressions"] for v in curr_by_url.values())))

    if comparison_status in ("INSUFFICIENT_PREV_DATA", "QUERY_ONLY_CSV"):
        total_prev_clicks = 0
        total_prev_impr = 0
        site_clicks_change_pct = 0.0
        site_critical_drop = False
    else:
        if isinstance(prev_site_totals, dict) and "clicks" in prev_site_totals:
            total_prev_clicks = int(round(float(prev_site_totals.get("clicks") or 0.0)))
            total_prev_impr = int(round(float(prev_site_totals.get("impressions") or 0.0)))
        else:
            total_prev_clicks = int(round(sum(v["clicks"] for v in prev_by_url.values())))
            total_prev_impr = int(round(sum(v["impressions"] for v in prev_by_url.values())))
        site_clicks_change_pct = _compute_clicks_change_pct(
            total_curr_clicks, total_prev_clicks
        )
        site_critical_drop = (
            comparison_status == "OK"
            and total_prev_clicks > 0
            and site_clicks_change_pct <= -runtime.settings.critical_drop_pct
        )

    # Query-level cannibalization scan
    url_cannibal_map, cannibal_clusters = _detect_cannibalization(
        curr_query_urls,
        min_impressions=runtime.settings.cannibal_min_impressions,
        min_share=runtime.settings.cannibal_min_share,
    )

    s = runtime.settings
    all_norm_urls = sorted(set(curr_by_url.keys()) | set(prev_by_url.keys()))
    deltas: list[URLPerformanceDelta] = []
    flag_counts: dict[str, int] = {
        "CRITICAL_DROP": 0,
        "CONTENT_DECAY": 0,
        "CANNIBALIZATION": 0,
        "QUICK_WIN": 0,
        "HEALTHY": 0,
        "INSUFFICIENT_DATA": 0,
    }
    can_compare_decay = comparison_status in ("OK", "TRUNCATED_SAMPLE")

    for norm_u in all_norm_urls:
        c = curr_by_url.get(norm_u)
        p = prev_by_url.get(norm_u) if can_compare_decay else None
        display_url = (c["url"] if c else (p["url"] if p else norm_u))

        c_clicks = int(round(c["clicks"])) if c else 0
        p_clicks = int(round(p["clicks"])) if p else 0
        c_impr = int(round(c["impressions"])) if c else 0
        p_impr = int(round(p["impressions"])) if p else 0

        c_pos = (
            round(c["pos_weighted"] / max(c["impressions"], 1.0), 2)
            if (c and c["impressions"] > 0)
            else 0.0
        )
        p_pos = (
            round(p["pos_weighted"] / max(p["impressions"], 1.0), 2)
            if (p and p["impressions"] > 0)
            else 0.0
        )
        pos_delta = round(c_pos - p_pos, 2) if (c_pos > 0 and p_pos > 0) else 0.0
        c_ctr = round(c_clicks / c_impr, 4) if c_impr > 0 else 0.0
        clicks_change_pct = (
            _compute_clicks_change_pct(c_clicks, p_clicks) if can_compare_decay else 0.0
        )

        is_core = runtime.is_core_or_money_url(display_url, core_urls)
        cannibal_list = url_cannibal_map.get(norm_u, [])

        matched: list[PerformanceFlag] = []
        if can_compare_decay:
            if (
                p_clicks >= s.decay_min_prev_clicks
                and clicks_change_pct <= -s.critical_drop_pct
                and (is_core or site_critical_drop)
            ):
                matched.append("CRITICAL_DROP")

            if p_clicks >= s.decay_min_prev_clicks and (
                clicks_change_pct <= -s.decay_clicks_drop_pct
                or (c_pos > 0 and p_pos > 0 and pos_delta >= s.decay_pos_drop)
            ):
                matched.append("CONTENT_DECAY")

        if cannibal_list:
            matched.append("CANNIBALIZATION")

        if (
            c_impr >= s.quick_win_min_impressions
            and s.quick_win_min_pos <= c_pos <= s.quick_win_max_pos
            and c_ctr < s.quick_win_max_ctr
        ):
            matched.append("QUICK_WIN")

        default_flag: PerformanceFlag = (
            "HEALTHY" if can_compare_decay else "INSUFFICIENT_DATA"
        )
        primary_flag: PerformanceFlag = matched[0] if matched else default_flag
        secondary_flags: list[PerformanceFlag] = matched[1:] if len(matched) > 1 else []
        flag_counts[primary_flag] = flag_counts.get(primary_flag, 0) + 1

        ga4_rec = ga4_by_path.get(normalize_url_path(display_url))
        ga4_sessions = int(ga4_rec["sessions"]) if ga4_rec is not None else None
        ga4_conversions = (
            int(round(float(ga4_rec.get("conversions", 0.0))))
            if ga4_rec is not None
            else None
        )

        deltas.append(
            URLPerformanceDelta(
                url=display_url,
                current_clicks=c_clicks,
                prev_clicks=p_clicks,
                clicks_change_pct=clicks_change_pct,
                current_impressions=c_impr,
                prev_impressions=p_impr,
                current_avg_pos=c_pos,
                prev_avg_pos=p_pos,
                pos_delta=pos_delta,
                current_ctr=c_ctr,
                ga4_sessions=ga4_sessions,
                ga4_conversions=ga4_conversions,
                flag=primary_flag,
                cannibal_queries=cannibal_list,
                is_core_or_pillar=is_core,
                secondary_flags=secondary_flags,
            )
        )

    severity_rank = {
        "CRITICAL_DROP": 0,
        "CONTENT_DECAY": 1,
        "CANNIBALIZATION": 2,
        "QUICK_WIN": 3,
        "HEALTHY": 4,
        "INSUFFICIENT_DATA": 5,
    }
    deltas.sort(
        key=lambda d: (
            severity_rank.get(d.flag, 9),
            d.clicks_change_pct,
            -d.prev_clicks,
            d.url,
        )
    )

    artifact = PerformanceSnapshotArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain=source_ctx.domain,
        snapshot_date=as_of.isoformat(),
        compare_mode=compare_mode,
        current_start_date=current_start.isoformat(),
        current_end_date=current_end.isoformat(),
        prev_start_date=prev_start.isoformat(),
        prev_end_date=prev_end.isoformat(),
        total_current_clicks=total_curr_clicks,
        total_prev_clicks=total_prev_clicks,
        site_clicks_change_pct=site_clicks_change_pct,
        site_critical_drop=site_critical_drop,
        total_current_impressions=total_curr_impr,
        total_prev_impressions=total_prev_impr,
        gsc_property_used=site_url,
        data_lag_days_applied=lag_days,
        data_source=str(curr_meta.get("source") or "api"),
        comparison_status=comparison_status,
        curr_rows_fetched=len(curr_rows),
        prev_rows_fetched=len(prev_rows),
        is_truncated=is_truncated,
        flag_counts=flag_counts,
        urls=deltas,
        cannibalization_clusters=cannibal_clusters,
    )

    out_path = runtime.gsc_snapshots_dir / f"{as_of.isoformat()}_perf.json"
    write_json_artifact(artifact, out_path)

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="monitoring_stage14",
        action="monitoring.stage14_perf_snapshot_completed",
        target_type="artifact",
        target_id=out_path.name,
        details={
            "compare_mode": compare_mode,
            "gsc_property_used": site_url,
            "data_lag_days_applied": lag_days,
            "comparison_status": comparison_status,
            "is_truncated": is_truncated,
            "total_urls": len(deltas),
            "site_clicks_change_pct": site_clicks_change_pct,
            "site_critical_drop": site_critical_drop,
            "flag_counts": flag_counts,
        },
    )
    return artifact
