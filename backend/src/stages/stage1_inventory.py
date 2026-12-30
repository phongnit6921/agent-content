"""Stage 1: Load Source Context, Crawl Sitemap & Competitor Sitemaps, Enrich with GSC (100% Python)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any
from urllib.parse import urljoin, urlsplit

from src.clients.gsc_client import GSCConnector
from src.clients.scraper_psi_client import ScraperAndPSIConnector
from src.models.inventory import (
    CompetitorInventory,
    GSCQueryStat,
    InventoryArtifact,
    InventoryURL,
    UrlHealthStatus,
)
from src.stages.strategy_common import ARTIFACT_INVENTORY, StrategyRuntime
from src.utils.exporters import write_json_artifact
from src.utils.text_norm import (
    extract_url_slug,
    is_non_html_asset_url,
    normalize_url,
    normalize_vietnamese_keyword,
)


def _looks_like_url(value: str) -> bool:
    v = (value or "").strip().lower()
    return v.startswith("http://") or v.startswith("https://") or v.startswith("/")


def _canonical_url_key(url: str) -> str:
    """Scheme- and www-agnostic key so http/https or www/non-www GSC rows merge into sitemap URLs."""
    norm = normalize_url(url)
    if not norm:
        return ""
    parts = urlsplit(norm)
    host = parts.netloc.lower().removeprefix("www.")
    if not host:
        return ""
    return f"{host}{parts.path}" + (f"?{parts.query}" if parts.query else "")


def _extract_page_and_query(
    keys: list[str], dimensions: list[str], base_domain: str
) -> tuple[str | None, str | None]:
    """Robustly parse `(page, query)` from GSC API rows or single-column CSV fallback rows."""
    if not keys:
        return None, None

    if len(keys) >= 2:
        page_val: str | None = None
        query_val: str | None = None
        for dim, key in zip(dimensions, keys):
            if dim == "page":
                page_val = key
            elif dim == "query":
                query_val = key
        # Fallback heuristic if dimensions order didn't match keys
        if page_val is None or query_val is None:
            for key in keys:
                if _looks_like_url(key) and page_val is None:
                    page_val = key
                elif query_val is None:
                    query_val = key
        if page_val and page_val.startswith("/"):
            page_val = f"{base_domain.rstrip('/')}{page_val}"
        return page_val, query_val

    single = keys[0].strip()
    if not single:
        return None, None
    if _looks_like_url(single):
        full = f"{base_domain.rstrip('/')}{single}" if single.startswith("/") else single
        return full, None
    return None, single


def _same_canonical_target(url_a: str, url_b: str) -> bool:
    """Return True when two URLs resolve to the same page (ignoring scheme, www., and trailing slash)."""
    norm_a = normalize_url(url_a)
    norm_b = normalize_url(url_b)
    if not norm_a or not norm_b:
        return True
    pa = urlsplit(norm_a)
    pb = urlsplit(norm_b)
    host_a = pa.netloc.lower().removeprefix("www.")
    host_b = pb.netloc.lower().removeprefix("www.")
    return (host_a, pa.path, pa.query) == (host_b, pb.path, pb.query)


def _classify_url_health(
    orig_url: str, meta: dict[str, Any]
) -> dict[str, Any]:
    """Derive HTTP status, redirect status, indexability, and clean title/h1 from crawl metadata."""
    if not meta:
        return {
            "http_status": None,
            "initial_http_status": None,
            "final_url": None,
            "redirect_chain": [],
            "is_redirect": False,
            "meta_robots": None,
            "canonical": None,
            "crawl_error": None,
            "health_status": "UNKNOWN",
            "title": None,
            "h1": None,
        }

    status_code = int(meta.get("status_code") or 0)
    raw_initial = meta.get("initial_status_code")
    redirect_chain = [str(u) for u in (meta.get("redirect_chain") or []) if u]
    final_url = str(meta.get("final_url") or orig_url).strip() or orig_url
    crawl_error = str(meta.get("error") or "").strip() or None
    meta_robots = str(meta.get("meta_robots") or "").strip() or None
    canonical = str(meta.get("canonical") or "").strip() or None

    moved_to_other_page = bool(redirect_chain) and not _same_canonical_target(orig_url, final_url)
    if raw_initial is not None:
        initial_http_status = int(raw_initial)
    elif moved_to_other_page:
        initial_http_status = 301
    else:
        initial_http_status = status_code

    raw_title = str(meta.get("title") or "").strip() or None
    raw_h1_list = meta.get("h1") or []
    raw_h1 = (
        str(raw_h1_list[0]).strip()
        if isinstance(raw_h1_list, list) and raw_h1_list
        else (str(raw_h1_list).strip() if isinstance(raw_h1_list, str) and raw_h1_list.strip() else None)
    )

    health_status: UrlHealthStatus
    keep_html_meta = True

    if crawl_error or status_code == 0 or status_code >= 500:
        health_status = "ERROR"
        keep_html_meta = False
    elif 400 <= status_code < 500:
        health_status = "NOT_FOUND"
        keep_html_meta = False
    elif moved_to_other_page or (300 <= status_code < 400):
        health_status = "REDIRECT"
        keep_html_meta = False
    elif "__trashed" in orig_url.lower():
        health_status = "NOT_FOUND"
        keep_html_meta = False
    elif 200 <= status_code < 300:
        resolved_canonical = urljoin(final_url, canonical) if canonical else None
        has_non_self_canonical = bool(
            resolved_canonical and not _same_canonical_target(final_url, resolved_canonical)
        )
        if (meta_robots and "noindex" in meta_robots.lower()) or has_non_self_canonical:
            health_status = "NOINDEX"
        else:
            health_status = "LIVE"
    else:
        health_status = "ERROR"
        keep_html_meta = False

    return {
        "http_status": status_code,
        "initial_http_status": initial_http_status,
        "final_url": final_url,
        "redirect_chain": redirect_chain,
        "is_redirect": moved_to_other_page or (300 <= status_code < 400),
        "meta_robots": meta_robots,
        "canonical": canonical,
        "crawl_error": crawl_error,
        "health_status": health_status,
        "title": raw_title if keep_html_meta else None,
        "h1": raw_h1 if keep_html_meta else None,
    }


def run_stage1_inventory(
    runtime: StrategyRuntime,
    *,
    concurrency: int = 5,
    lookback_days: int = 365,
    crawl_competitors: bool = False,
) -> InventoryArtifact:
    """Execute Stage 1 deterministically and save `01_inventory.json`."""
    source_ctx = runtime.load_source_context()
    base_domain = source_ctx.domain.rstrip("/")
    base_host = urlsplit(base_domain).netloc.lower().removeprefix("www.")

    scraper: Any = runtime.connector_factory.create(
        "scraper_psi", project_slug_or_id=runtime.project.id
    )
    gsc: Any = runtime.connector_factory.create(
        "gsc", project_slug_or_id=runtime.project.id
    )
    assert isinstance(scraper, ScraperAndPSIConnector)
    assert isinstance(gsc, GSCConnector)

    # 1. Crawl primary sitemap & filter out images/PDFs/assets
    runtime.report_progress(1, f"Đang tải sitemap website chính ({base_domain})...")
    raw_sitemap_urls = scraper.crawl_sitemap(base_domain)
    norm_to_original_url: dict[str, str] = {}
    canon_to_norm_url: dict[str, str] = {}
    sitemap_norm_set: set[str] = set()
    for url in raw_sitemap_urls:
        if not url or is_non_html_asset_url(url):
            continue
        norm = normalize_url(url)
        canon = _canonical_url_key(url)
        if norm and canon and canon not in canon_to_norm_url:
            canon_to_norm_url[canon] = norm
            norm_to_original_url[norm] = url
            sitemap_norm_set.add(norm)

    sitemap_html_urls = list(norm_to_original_url.values())

    # 2. Pull 12-month GSC analytics (page, query) BEFORE full HTTP verification
    # so that GSC-only URLs (often deleted 404 or already 301-redirected) are ALSO HTTP-checked!
    runtime.report_progress(1, f"Đang tải dữ liệu GSC {lookback_days} ngày gần nhất...")
    end_dt = date.today()
    start_dt = end_dt - timedelta(days=lookback_days)
    dimensions = ["page", "query"]
    gsc_rows = gsc.get_search_analytics(
        site_url=f"{base_domain}/",
        start_date=start_dt.isoformat(),
        end_date=end_dt.isoformat(),
        dimensions=dimensions,
    )

    page_clicks: dict[str, float] = defaultdict(float)
    page_impr: dict[str, float] = defaultdict(float)
    page_pos_weighted: dict[str, float] = defaultdict(float)
    page_queries: dict[str, dict[str, dict[str, float]]] = defaultdict(dict)
    site_queries: dict[str, dict[str, Any]] = {}
    gsc_only_urls: list[str] = []

    for row in gsc_rows:
        keys = list(row.get("keys") or [])
        clicks = float(row.get("clicks") or 0.0)
        impressions = float(row.get("impressions") or 0.0)
        position = float(row.get("position") or 0.0)

        page_url, query_text = _extract_page_and_query(keys, dimensions, base_domain)

        if query_text:
            norm_q = normalize_vietnamese_keyword(query_text)
            if norm_q:
                agg = site_queries.setdefault(
                    norm_q,
                    {
                        "query": query_text.strip(),
                        "clicks": 0.0,
                        "impressions": 0.0,
                        "pos_weighted": 0.0,
                    },
                )
                agg["clicks"] += clicks
                agg["impressions"] += impressions
                agg["pos_weighted"] += position * max(impressions, 1.0)

        if page_url and not is_non_html_asset_url(page_url):
            norm_page = normalize_url(page_url)
            canon_page = _canonical_url_key(page_url)
            if not norm_page or not canon_page:
                continue
            page_host = urlsplit(norm_page).netloc.lower().removeprefix("www.")
            if canon_page in canon_to_norm_url:
                target_norm = canon_to_norm_url[canon_page]
            elif page_host == base_host:
                canon_to_norm_url[canon_page] = norm_page
                norm_to_original_url[norm_page] = page_url
                gsc_only_urls.append(page_url)
                target_norm = norm_page
            else:
                continue

            page_clicks[target_norm] += clicks
            page_impr[target_norm] += impressions
            page_pos_weighted[target_norm] += position * max(impressions, 1.0)

            if query_text:
                norm_q = normalize_vietnamese_keyword(query_text)
                if norm_q:
                    q_bucket = page_queries[target_norm].setdefault(
                        norm_q,
                        {
                            "query": query_text.strip(),
                            "clicks": 0.0,
                            "impressions": 0.0,
                            "pos_weighted": 0.0,
                        },
                    )
                    q_bucket["clicks"] += clicks
                    q_bucket["impressions"] += impressions
                    q_bucket["pos_weighted"] += position * max(impressions, 1.0)

    # 3. Fetch HTTP status, redirects, meta robots & Title/H1 for BOTH sitemap and GSC-only URLs
    meta_by_norm_url: dict[str, dict[str, Any]] = {}
    if sitemap_html_urls:
        runtime.report_progress(
            1,
            f"Đang kiểm tra HTTP status & Title/H1 cho {len(sitemap_html_urls)} URL từ sitemap...",
        )
        for rec in scraper.fetch_page_metadata(sitemap_html_urls, concurrency=concurrency):
            rec_url = str(rec.get("url") or "")
            norm = normalize_url(rec_url)
            if norm:
                meta_by_norm_url[norm] = rec

    if gsc_only_urls:
        runtime.report_progress(
            1,
            f"Đang kiểm tra HTTP status (404/301/200) cho {len(gsc_only_urls)} URL phát sinh từ GSC ngoài sitemap...",
        )
        for rec in scraper.fetch_page_metadata(gsc_only_urls, concurrency=concurrency):
            rec_url = str(rec.get("url") or "")
            norm = normalize_url(rec_url)
            if norm:
                meta_by_norm_url[norm] = rec

    # 4. Assemble unified InventoryURL list with full HTTP health classification
    inventory_urls: list[InventoryURL] = []
    status_summary: dict[str, int] = {
        "LIVE": 0,
        "REDIRECT": 0,
        "NOT_FOUND": 0,
        "NOINDEX": 0,
        "ERROR": 0,
        "UNKNOWN": 0,
    }
    for norm_url, orig_url in norm_to_original_url.items():
        meta = meta_by_norm_url.get(norm_url, {})
        health = _classify_url_health(orig_url, meta)
        status_summary[health["health_status"]] = (
            status_summary.get(health["health_status"], 0) + 1
        )

        total_impr = int(round(page_impr.get(norm_url, 0.0)))
        total_clicks = int(round(page_clicks.get(norm_url, 0.0)))
        avg_pos: float | None = None
        if norm_url in page_impr and page_impr[norm_url] > 0:
            avg_pos = round(page_pos_weighted[norm_url] / page_impr[norm_url], 2)

        q_stats: list[GSCQueryStat] = []
        for q_info in page_queries.get(norm_url, {}).values():
            q_impr = float(q_info["impressions"])
            q_pos = round(q_info["pos_weighted"] / max(q_impr, 1.0), 2)
            q_stats.append(
                GSCQueryStat(
                    query=str(q_info["query"]),
                    clicks=int(round(q_info["clicks"])),
                    impressions=int(round(q_impr)),
                    position=q_pos,
                )
            )
        q_stats.sort(key=lambda item: (-item.impressions, -item.clicks, item.query))

        inventory_urls.append(
            InventoryURL(
                url=orig_url,
                slug=extract_url_slug(orig_url),
                title=health["title"],
                h1=health["h1"],
                http_status=health["http_status"],
                initial_http_status=health["initial_http_status"],
                final_url=health["final_url"],
                redirect_chain=health["redirect_chain"],
                is_redirect=health["is_redirect"],
                meta_robots=health["meta_robots"],
                canonical=health["canonical"],
                in_sitemap=norm_url in sitemap_norm_set,
                crawl_error=health["crawl_error"],
                health_status=health["health_status"],
                gsc_clicks_12m=total_clicks,
                gsc_impressions_12m=total_impr,
                gsc_avg_position=avg_pos,
                top_gsc_queries=q_stats[:10],
            )
        )

    # 5. Competitor sitemaps are handled by Stage 17 Competitor Watch (09_monitoring/competitor_sitemaps/).
    # Skipping full recursive competitor crawl here prevents bloating 01_inventory.json (e.g. 40+ MB of unused URLs).
    competitors: list[CompetitorInventory] = []
    if crawl_competitors:
        total_comps = len(source_ctx.competitor_domains)
        for idx_comp, comp_domain in enumerate(source_ctx.competitor_domains, start=1):
            runtime.report_progress(
                1,
                f"Đang quét mẫu sitemap đối thủ ({idx_comp}/{total_comps}): {comp_domain}",
            )
            comp_raw_urls = scraper.crawl_sitemap(comp_domain)
            comp_html_urls: list[str] = []
            comp_slugs: list[str] = []
            seen_comp: set[str] = set()
            for c_url in comp_raw_urls:
                if not c_url or is_non_html_asset_url(c_url):
                    continue
                norm_c = normalize_url(c_url)
                if norm_c and norm_c not in seen_comp:
                    seen_comp.add(norm_c)
                    comp_html_urls.append(c_url)
                    comp_slugs.append(extract_url_slug(c_url))
                    if len(comp_html_urls) >= 200:
                        break
            competitors.append(
                CompetitorInventory(
                    domain=comp_domain,
                    urls=comp_html_urls,
                    slugs=comp_slugs,
                )
            )

    site_query_summary: list[GSCQueryStat] = []
    for q_info in site_queries.values():
        q_impr = float(q_info["impressions"])
        site_query_summary.append(
            GSCQueryStat(
                query=str(q_info["query"]),
                clicks=int(round(q_info["clicks"])),
                impressions=int(round(q_impr)),
                position=round(q_info["pos_weighted"] / max(q_impr, 1.0), 2),
            )
        )
    site_query_summary.sort(key=lambda item: (-item.impressions, -item.clicks, item.query))

    artifact = InventoryArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain=source_ctx.domain,
        status_summary=status_summary,
        urls=inventory_urls,
        competitors=competitors,
        gsc_queries_summary=site_query_summary,
    )
    write_json_artifact(artifact, runtime.artifact_path(ARTIFACT_INVENTORY))
    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="strategy_stage1",
        action="strategy.stage1_inventory_completed",
        target_type="artifact",
        target_id=ARTIFACT_INVENTORY,
        details={
            "url_count": len(inventory_urls),
            "sitemap_url_count": len(sitemap_html_urls),
            "gsc_only_url_count": len(gsc_only_urls),
            "status_summary": status_summary,
            "competitor_count": len(competitors),
            "gsc_query_count": len(site_query_summary),
        },
    )
    return artifact
