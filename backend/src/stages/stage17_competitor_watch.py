"""Stage 17: Competitor Sitemap Radar & Topic Diff Detection (100% Python Deterministic)."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

from src.clients.scraper_psi_client import ScraperAndPSIConnector
from src.models.monitoring import (
    CompetitorDiff,
    CompetitorSitemapSnapshot,
    CompetitorWatchSummary,
)
from src.stages.monitoring_common import MonitoringRuntime, domain_to_filename_slug
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.text_norm import extract_url_slug, is_non_html_asset_url, normalize_url

_GENERIC_SLUGS: frozenset[str] = frozenset(
    {
        "home",
        "blog",
        "news",
        "tin-tuc",
        "category",
        "tag",
        "page",
        "author",
        "about",
        "contact",
        "lien-he",
        "gioi-thieu",
        "index",
        "search",
    }
)


def infer_topics_from_urls(urls: list[str]) -> list[str]:
    """Convert newly detected competitor URL slugs into clean, readable topic phrases."""
    topics: list[str] = []
    seen: set[str] = set()
    for url in urls:
        slug = extract_url_slug(url)
        if not slug or slug in _GENERIC_SLUGS:
            continue
        # Remove trailing numeric IDs (e.g. "-12345") while keeping years like 2026 readable
        cleaned = re.sub(r"-\d{5,}$", "", slug)
        phrase = cleaned.replace("-", " ").strip()
        if len(phrase) < 3:
            continue
        if phrase not in seen:
            seen.add(phrase)
            topics.append(phrase)
    return topics


def _find_latest_previous_snapshot(
    runtime: MonitoringRuntime,
    domain_slug: str,
    current_scan_date: str,
) -> CompetitorSitemapSnapshot | None:
    """Locate the newest saved snapshot for `domain_slug` strictly older than `current_scan_date`."""
    prefix = f"{domain_slug}_"
    candidates: list[tuple[str, Path]] = []
    for fp in runtime.competitor_sitemaps_dir.glob(f"{prefix}*.json"):
        stem = fp.stem
        date_part = stem[len(prefix) :]
        if len(date_part) == 10 and date_part < current_scan_date:
            candidates.append((date_part, fp))

    if not candidates:
        return None

    candidates.sort(key=lambda item: item[0], reverse=True)
    snap = read_json_artifact(CompetitorSitemapSnapshot, candidates[0][1])
    runtime.enforce_project_isolation(snap.project_id, candidates[0][1].name)
    return snap


def run_stage17_competitor_watch(
    runtime: MonitoringRuntime,
    *,
    scan_date: date | None = None,
) -> CompetitorWatchSummary:
    """Crawl competitor `sitemap.xml` files, diff against previous snapshots, and infer new topics."""
    as_of = scan_date or date.today()
    as_of_str = as_of.isoformat()
    source_ctx = runtime.load_source_context()

    scraper: Any = runtime.connector_factory.create(
        "scraper_psi", project_slug_or_id=runtime.project.id
    )
    assert isinstance(scraper, ScraperAndPSIConnector)

    diffs: list[CompetitorDiff] = []
    snapshot_paths: list[str] = []

    for comp_domain in source_ctx.competitor_domains:
        domain_slug = domain_to_filename_slug(comp_domain)
        raw_urls = scraper.crawl_sitemap(comp_domain)

        curr_norm_map: dict[str, str] = {}
        for u in raw_urls:
            if not u or is_non_html_asset_url(u):
                continue
            norm = normalize_url(u)
            if norm and norm not in curr_norm_map:
                curr_norm_map[norm] = u

        prev_snap = _find_latest_previous_snapshot(runtime, domain_slug, as_of_str)
        if prev_snap is not None:
            prev_norm_map: dict[str, str] = {}
            for u in prev_snap.urls:
                norm = normalize_url(u)
                if norm and norm not in prev_norm_map:
                    prev_norm_map[norm] = u

            new_urls = [
                orig for norm, orig in curr_norm_map.items() if norm not in prev_norm_map
            ]
            removed_urls = [
                orig for norm, orig in prev_norm_map.items() if norm not in curr_norm_map
            ]
            prev_scan_date: str | None = prev_snap.scan_date
        else:
            # First baseline snapshot: capture full URL list without false-positive new-URL flood
            new_urls = []
            removed_urls = []
            prev_scan_date = None

        inferred_topics = infer_topics_from_urls(new_urls)
        diff = CompetitorDiff(
            competitor_domain=comp_domain,
            scan_date=as_of_str,
            prev_scan_date=prev_scan_date,
            total_urls_current=len(curr_norm_map),
            new_urls_detected=sorted(new_urls),
            removed_urls_detected=sorted(removed_urls),
            inferred_new_topics=inferred_topics,
        )

        snapshot = CompetitorSitemapSnapshot(
            project_id=runtime.project.id,
            project_slug=runtime.project.slug,
            competitor_domain=comp_domain,
            scan_date=as_of_str,
            urls=sorted(curr_norm_map.values()),
            diff=diff,
        )

        out_path = runtime.competitor_sitemaps_dir / f"{domain_slug}_{as_of_str}.json"
        write_json_artifact(snapshot, out_path)
        diffs.append(diff)
        snapshot_paths.append(str(out_path))

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="monitoring_stage17",
        action="monitoring.stage17_competitor_watch_completed",
        target_type="competitor_watch",
        target_id=as_of_str,
        details={
            "competitors_scanned": len(diffs),
            "total_new_urls": sum(len(d.new_urls_detected) for d in diffs),
            "total_removed_urls": sum(len(d.removed_urls_detected) for d in diffs),
        },
    )

    return CompetitorWatchSummary(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        scan_date=as_of_str,
        competitors_scanned=len(diffs),
        diffs=diffs,
        snapshot_paths=snapshot_paths,
    )
