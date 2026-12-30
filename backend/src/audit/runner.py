"""Resumable multi-source crawl and evidence-backed technical audit, with no AI dependency."""

from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from uuid import uuid4
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup

from src.audit.catalog import classify_url_query
from src.audit.checklist_v2 import build_checklist_v2_report
from src.audit.cross_audit import run_cross_audit
from src.audit.forensics import (
    run_entity_and_money_forensics,
    run_security_hygiene,
    run_sitemap_gsc_forensics,
    run_wp_forensics,
)
from src.audit.http import AUDIT_BOT, AuditHTTP, allowed_url, parse_robots, robots_allowed, url_key
from src.audit.inventory import local_sources
from src.audit.artifacts import load_audit_artifact
from src.audit.collectors import collect_connected, read_inputs
from src.audit.diagnostics import EXTRACTOR_VERSION, build_grouped_issues, compare_runs, evaluate_deep, extract_document
from src.audit.media_waterfall import (
    extract_deep_page_signals,
    run_asset_waterfall,
    run_links_forensics,
    run_media_audit,
)
from src.audit.rendering import collect_render_samples
from src.audit.inspection import collect_inspections
from src.audit.geo import analyze_geo
from src.audit.rules import RULESET, compute_pillar_health, evaluate_pages, finding_id, group_incidents, health_summary, robot_directives
from src.audit.store import AuditStore
from src.clients.scraper_psi_client import ScraperAndPSIConnector
from src.models.audit import AuditCheck, AuditOptions, AuditPage, AuditRun, AuditSource, AuditVerification, CollectionError, utc_now
from src.models.monitoring import CoreWebVitalsRecord, TechAuditArtifact, TechAuditIssue
from src.stages.monitoring_common import MonitoringRuntime
from src.utils.text_norm import is_non_html_asset_url

_EXTERNAL_NOISE_PRONE_SOURCES = frozenset({
    "ga4_connected", "gsc_connected", "gsc_snapshot", "history",
    "ga4_import", "gsc_import", "module1_inventory", "server_log_import",
})


def _is_legacy_stripped_core_duplicate(page: AuditPage, sibling_urls: set[str]) -> bool:
    """Detect synthetic no-slash URLs created only by the legacy normalized `core` seeder."""
    if set(page.sources) != {"core"}:
        return False
    url = page.url or ""
    if not url or url.endswith("/") or "?" in url:
        return False
    slashed = f"{url}/"
    final_url = str((page.metadata or {}).get("final_url") or "")
    return slashed in sibling_urls or final_url == slashed


def write_artifact(artifact: TechAuditArtifact, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    temporary.write_text(artifact.model_dump_json(indent=2), encoding="utf-8")
    temporary.replace(path)


def latest_artifact(workspace: Path, project_id: str) -> TechAuditArtifact | None:
    artifact = None
    paths = (workspace / "09_monitoring" / "tech_audits").glob("*_audit.json")
    # Do not parse every historic graph on each dashboard poll.
    for path in sorted(paths, key=lambda p: p.stat().st_mtime_ns, reverse=True):
        try:
            candidate = load_audit_artifact(path)
            if candidate.project_id == project_id and candidate.run_status == "COMPLETED":
                artifact = candidate
                break
        except (ValueError, OSError):
            continue
    if artifact is None:
        return None
    db_path = workspace / "09_monitoring" / "website_audit.sqlite3"
    if db_path.is_file():
        states = AuditStore(workspace, project_id).finding_states()
        for issue in artifact.issues:
            if issue.finding_id in states:
                issue.workflow_status = states[issue.finding_id]["status"]
    return artifact


def metadata_from_response(response: dict, domain: str | None = None) -> dict:
    headers = response.get("headers", {})
    text = response.get("text", "")
    content_type = headers.get("content-type", "").lower()
    is_html = "html" in content_type or not content_type and bool(text.lstrip().startswith("<"))
    metadata = {k: v for k, v in response.items() if k != "text"}
    metadata["observed_at"] = utc_now()
    metadata["is_html"] = is_html
    metadata["x_robots_tag"] = headers.get("x-robots-tag", "")
    if not is_html:
        return metadata
    parsed = ScraperAndPSIConnector._parse_html_metadata(
        response["url"], text, response["status_code"], response["final_url"],
        response.get("redirect_chain", []), response.get("initial_status_code"), headers.get("x-robots-tag"),
    )
    metadata.update(parsed)
    soup = BeautifulSoup(text, "lxml")
    base_url = response["final_url"]
    base_tag = soup.find("base", href=True)
    if base_tag:
        base_url = urljoin(base_url, str(base_tag["href"]))
    canonicals = []
    for link in soup.find_all("link", href=True):
        if "canonical" in [str(x).lower() for x in (link.get("rel") or [])]:
            canonicals.append(urljoin(base_url, str(link["href"])))
    # Preserve header canonical alongside HTML declarations, including conflicts.
    import re
    for match in re.finditer(r'<([^>]+)>\s*;\s*rel\s*=\s*[\"\']?canonical[\"\']?', headers.get("link", ""), re.I):
        canonicals.append(urljoin(base_url, match.group(1)))
    metadata["canonicals"] = []
    for target in canonicals:
        try:
            metadata["canonicals"].append(url_key(target))
        except ValueError:
            metadata.setdefault("canonical_errors", []).append(target)
    metadata["canonical"] = metadata["canonicals"][0] if metadata["canonicals"] else None
    metadata["robots_meta"] = [{"name": str(m.get("name", "")).lower(), "content": str(m.get("content", ""))}
                               for m in soup.find_all("meta", attrs={"name": True})
                               if str(m.get("name", "")).lower() in ("robots", "googlebot", "bingbot", AUDIT_BOT.lower())]
    preview = soup.get_text(" ", strip=True)[:1500].lower()
    metadata["challenge_detected"] = any(marker in preview for marker in (
        "verify you are human", "checking your browser", "enable javascript and cookies to continue",
        "performing security verification", "just a moment...",
    ))
    links = []
    for anchor in soup.find_all("a", href=True):
        try:
            target = url_key(urljoin(base_url, str(anchor["href"])))
        except ValueError:
            continue
        links.append({"url": target, "anchor": anchor.get_text(" ", strip=True)[:300], "rel": anchor.get("rel", [])})
    metadata["links"] = links
    metadata["internal_links"] = sorted({x["url"] for x in links if allowed_url(x["url"], domain or response["url"])})
    metadata.update(extract_document(soup, base_url))
    metadata.update(extract_deep_page_signals(soup, base_url, domain or response["url"], raw_html=text))
    return metadata


def create_run(runtime: MonitoringRuntime, options: AuditOptions, audit_date: date | None = None,
               parent_run_id: str | None = None) -> AuditRun:
    return AuditStore(runtime.workspace_dir, runtime.project.id).create(
        project_slug=runtime.project.slug, domain=runtime.load_source_context().domain,
        audit_date=(audit_date or date.today()).isoformat(), options=options, parent_run_id=parent_run_id,
    )


def execute_run(runtime: MonitoringRuntime, run_id: str, *, http_factory=AuditHTTP) -> TechAuditArtifact | None:
    store = AuditStore(runtime.workspace_dir, runtime.project.id)
    run = store.claim(run_id)
    try:
        http = http_factory(run.domain, run.options.request_delay_seconds)
    except Exception as exc:
        run.status, run.error = "FAILED", str(exc)
        store.save(run)
        raise

    def stopped() -> bool:
        action = store.control(run_id)
        if action:
            run.status = "PAUSED" if action == "pause" else "CANCELLED"
            store.update_counts(run)
            return True
        return False

    def policy(url: str) -> dict:
        p = urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin not in run.robots:
            response = http.get(origin + "/robots.txt", max_bytes=512_000)
            code = response["status_code"]
            available = code == 200 or code in (404, 410)
            run.robots[origin] = {"status": "AVAILABLE" if available else "ERROR", "http_status": code,
                                  "text": response.get("text", "") if code == 200 else "",
                                  "observed_at": utc_now(), "url": origin + "/robots.txt"}
            if not available:
                run.collection_errors.append(CollectionError(source="robots", url=origin + "/robots.txt",
                    code=str(code), detail="Chưa lấy được chính sách robots; không crawl origin này.", retryable=True))
            store.save(run)
        return run.robots[origin]

    noise_param_buckets: dict[tuple[str, tuple[str, ...], str], list[str]] = defaultdict(list)
    noise_param_sampled: dict[tuple[str, tuple[str, ...]], int] = Counter()
    noise_collapsed_count = 0

    def add(url: str, source: str, depth: int | None = None) -> bool:
        nonlocal noise_collapsed_count
        try:
            url = url_key(url)
        except (ValueError, TypeError):
            return False
        if not allowed_url(url, run.domain) or is_non_html_asset_url(url):
            return False
        # Collapse excess tracking/CMS-noise query URLs from external sources (e.g. GA4 fullPageUrl)
        # while always preserving HTML internal links, sitemaps, core/user seeds, and at least a sample.
        if run.options.filter_noise_params and source in _EXTERNAL_NOISE_PRONE_SOURCES:
            q_kind, q_keys = classify_url_query(url)
            if q_kind in ("tracking_noise", "cms_noise"):
                parsed = urlsplit(url)
                bucket_key = (parsed.path or "/", tuple(q_keys), q_kind)
                if len(noise_param_buckets[bucket_key]) < 10:
                    noise_param_buckets[bucket_key].append(url)
                # Ensure the clean base URL is discovered too
                clean_base = urlunsplit((parsed.scheme, parsed.netloc, parsed.path or "/", "", ""))
                if clean_base != url and clean_base not in known:
                    add(clean_base, "param_canonical_base", depth)
                sample_key = (parsed.path or "/", tuple(q_keys))
                if noise_param_sampled[sample_key] >= run.options.max_noise_param_samples:
                    noise_collapsed_count += 1
                    return False
                noise_param_sampled[sample_key] += 1
        # Bound the discovered inventory as well as the HTTP budget.
        if len(known) >= run.options.max_known_urls and url not in known:
            if "inventory_limit" not in run.stop_reasons:
                run.stop_reasons.append("inventory_limit")
            return False
        is_new = store.add_url(run_id, url, source, depth)
        known.add(url)
        return is_new

    try:
        known = {row["url"] for row in store.rows(run_id)}
        if run.phase != "inventory" and store.requeue_outdated_content(run_id, EXTRACTOR_VERSION):
            # A resumed checkpoint must not mix old and new main-content parsers in one report.
            store.update_counts(run)
        previous = latest_artifact(runtime.workspace_dir, runtime.project.id)
        try:
            inputs = read_inputs(runtime)
        except Exception:
            from src.models.audit import AuditInputs
            inputs = AuditInputs()
            run.collection_errors.append(CollectionError(source="audit_inputs", detail="Không đọc được log/visibility đã nhập trong dự án."))
        if stopped():
            return None
        if run.phase == "inventory":
            # Critical seeds precede sitemap and historical seeds before any crawl cap.
            add(run.domain, "homepage", 0)
            core_seed_loader = getattr(runtime, "load_core_and_pillar_seed_urls", runtime.load_core_and_pillar_urls)
            for url in sorted(core_seed_loader()):
                add(url, "core")
            for url in run.options.seed_urls:
                add(url, "user")
            live_seeds, source_metrics, live_sources, live_errors = collect_connected(runtime, run,
                stopped=stopped, heartbeat=lambda: store.save(run))
            run.source_metrics = source_metrics
            run.sources = live_sources
            run.collection_errors.extend(live_errors)
            live_seeds.sort(key=lambda item: (bool(urlsplit(item[0]).query),
                {"wordpress_connected": 0, "gsc_connected": 1, "ga4_connected": 2}.get(item[1], 3),
                -float(source_metrics.get(item[0], {}).get("gsc", {}).get("clicks", 0)),
                -float(source_metrics.get(item[0], {}).get("ga4", {}).get("sessions", 0)), item[0]))
            for url, source in live_seeds:
                add(url, source)
            if stopped():
                return None
            for row in inputs.logs:
                add(row.url, "server_log_import")
            run.sources.append(AuditSource(name="server_logs", status="AVAILABLE" if inputs.logs else "MISSING",
                acquisition="IMPORTED", url_count=len({r.url for r in inputs.logs}),
                observed_at=max((r.timestamp.isoformat() for r in inputs.logs), default="unknown"),
                detail="Log đã nhập theo dự án; không suy ra quyền truy cập log từ kết nối GSC/GA4/CMS."))
            if run.parent_run_id:
                parent = store.get(run.parent_run_id)
                if parent.artifact_filename:
                    baseline = TechAuditArtifact.model_validate_json((runtime.tech_audits_dir / parent.artifact_filename).read_text(encoding="utf-8"))
                    baseline_urls = known | {page.url for page in baseline.pages}
                    for page in baseline.pages:
                        if _is_legacy_stripped_core_duplicate(page, baseline_urls):
                            continue
                        add(page.url, "recheck")
            seeds, statuses, errors = local_sources(runtime.workspace_dir, runtime.project.id)
            run.sources.extend(statuses)
            run.collection_errors.extend(errors)
            for url, source in seeds:
                add(url, source)
            prior = previous
            if prior:
                if prior.pages:
                    prior_urls = known | {p.url for p in prior.pages}
                    history = [p.url for p in prior.pages if not _is_legacy_stripped_core_duplicate(p, prior_urls)]
                else:
                    history = [i.url for i in prior.issues]
                for url in history:
                    add(url, "history")
                run.sources.append(AuditSource(name="history", status="AVAILABLE", url_count=len(history), observed_at=prior.generated_at.isoformat()))
            robots = policy(run.domain)
            sitemap_queue = [urljoin(run.domain.rstrip("/") + "/", name) for name in ("sitemap_index.xml", "sitemap.xml")]
            sitemap_queue.extend(parse_robots(robots.get("text", ""))[1])
            visited, sitemap_urls = set(), set()
            sitemap_loc_seen: dict[str, str] = {}
            sitemap_dup_locs: list[dict] = []
            sitemap_raw_locs = 0
            sitemap_child_list: list[dict] = []
            sitemap_failed = False
            while sitemap_queue and len(visited) < 100:
                if stopped():
                    return None
                target = sitemap_queue.pop(0)
                try:
                    target = url_key(target)
                except ValueError:
                    continue
                if target in visited or not allowed_url(target, run.domain):
                    continue
                visited.add(target)
                rob = policy(target)
                if rob["status"] != "AVAILABLE" or not robots_allowed(rob["text"], target):
                    sitemap_failed = True
                    continue
                response = http.get(target)
                store.save(run)
                if response["status_code"] in (404, 410):
                    continue
                if response["status_code"] != 200:
                    sitemap_failed = True
                    run.collection_errors.append(CollectionError(source="sitemap", url=target, code=str(response["status_code"]), detail="Không đọc được sitemap.", retryable=True))
                    continue
                try:
                    root = ET.fromstring(response["text"])
                    kind = root.tag.rsplit("}", 1)[-1]
                    if kind not in ("urlset", "sitemapindex"):
                        raise ValueError("Unexpected sitemap root")
                    locations = [e.text.strip() for item in root for e in item if e.tag.rsplit("}", 1)[-1] == "loc" and e.text]
                    if kind == "sitemapindex":
                        sitemap_queue.extend(urljoin(target, loc) for loc in locations[:100])
                        if len(locations) > 100 or len(sitemap_queue) > 200:
                            sitemap_queue = sitemap_queue[:200]
                            sitemap_failed = True
                            if "sitemap_limit" not in run.stop_reasons:
                                run.stop_reasons.append("sitemap_limit")
                    else:
                        sitemap_child_list.append({
                            "url": target,
                            "loc_count": len(locations),
                            "status_code": response["status_code"],
                            "ttfb_ms": response.get("ttfb_ms"),
                        })
                        for loc in locations:
                            loc = urljoin(target, loc)
                            sitemap_raw_locs += 1
                            if loc in sitemap_loc_seen:
                                if len(sitemap_dup_locs) < 50:
                                    sitemap_dup_locs.append({"url": loc, "first_sitemap": sitemap_loc_seen[loc], "dup_sitemap": target})
                            else:
                                sitemap_loc_seen[loc] = target
                            if add(loc, "sitemap") or loc in known:
                                sitemap_urls.add(loc)
                except (ET.ParseError, ValueError):
                    sitemap_failed = True
                    run.collection_errors.append(CollectionError(source="sitemap", url=target, detail="Sitemap XML không hợp lệ."))
            if sitemap_queue:
                run.stop_reasons.append("sitemap_limit")
                sitemap_failed = True
            run.sources.append(AuditSource(name="sitemap", status="PARTIAL" if sitemap_failed else "AVAILABLE" if sitemap_urls else "MISSING", url_count=len(sitemap_urls)))
            run.sources.append(AuditSource(name="robots", status="AVAILABLE" if all(r["status"] == "AVAILABLE" for r in run.robots.values()) else "PARTIAL"))
            run.source_metrics["__sitemap_telemetry__"] = {
                "raw_locs_total": sitemap_raw_locs,
                "unique_locs_total": len(sitemap_loc_seen),
                "duplicate_locs": sitemap_dup_locs,
                "child_sitemaps": sitemap_child_list,
            }
            run.phase = "crawl"
            store.update_counts(run)

        query_counts = Counter((urlsplit(r["url"]).netloc, urlsplit(r["url"]).path)
                               for r in store.rows(run_id) if urlsplit(r["url"]).query and r["status"] in ("FETCHED", "FAILED"))
        def crawl_frontier():
            while True:
                if stopped():
                    return False
                store.update_counts(run)
                attempts = run.fetched_urls + run.failed_urls
                remaining = run.options.max_urls - attempts
                if remaining <= 0:
                    if run.pending_urls and "url_budget" not in run.stop_reasons:
                        run.stop_reasons.append("url_budget")
                    break
                batch = store.pending(run_id, min(remaining, run.options.concurrency))
                if not batch:
                    break
                ready = []
                for row in batch:
                    url = row["url"]
                    p = urlsplit(url)
                    rob = policy(url)
                    if rob["status"] != "AVAILABLE" or not robots_allowed(rob["text"], url):
                        store.record(run_id, url, "BLOCKED", {"error": "ROBOTS_UNAVAILABLE" if rob["status"] != "AVAILABLE" else "ROBOTS_DISALLOW", "status_code": 0})
                        continue
                    if row["depth"] is not None and row["depth"] > run.options.max_depth:
                        store.record(run_id, url, "SKIPPED", {"error": "DEPTH_LIMIT", "status_code": 0})
                        if "depth_limit" not in run.stop_reasons:
                            run.stop_reasons.append("depth_limit")
                        continue
                    if p.query:
                        if query_counts[(p.netloc, p.path)] >= run.options.max_query_variants:
                            store.record(run_id, url, "SKIPPED", {"error": "QUERY_VARIANT_LIMIT", "status_code": 0})
                            if "query_variant_limit" not in run.stop_reasons:
                                run.stop_reasons.append("query_variant_limit")
                            continue
                        query_counts[(p.netloc, p.path)] += 1
                    ready.append(row)
                if ready:
                    with ThreadPoolExecutor(max_workers=run.options.concurrency) as pool:
                        responses = list(pool.map(lambda row: http.get(row["url"], robots=run.robots), ready))
                    for row, response in zip(ready, responses):
                        metadata = metadata_from_response(response, domain=run.domain)
                        code = int(response["status_code"])
                        store.record(run_id, row["url"], "FAILED" if code in (0, 429) else "FETCHED", metadata)
                        if code in (0, 429):
                            run.collection_errors.append(CollectionError(source="http", url=row["url"], code=str(code), detail=response.get("error") or "Crawler bị giới hạn tốc độ.", retryable=True))
                        # Redirect alias edges are explicit and retain the original requested URL.
                        final = metadata.get("final_url", row["url"])
                        if final != row["url"]:
                            add(final, "redirect", row["depth"])
                        if code == 200:
                            for target in metadata.get("internal_links", []):
                                add(target, "internal_link", row["depth"] + 1 if row["depth"] is not None else None)
                            for target in metadata.get("canonicals", []):
                                add(target, "canonical")
                            for alternate in metadata.get("hreflang", []):
                                add(alternate["url"], "hreflang")
                        if code == 429 and "rate_limited" not in run.stop_reasons:
                            run.stop_reasons.append("rate_limited")
                    store.update_counts(run)
                    if "rate_limited" in run.stop_reasons:
                        break
            return True

        if not crawl_frontier():
            return None
        if stopped():
            return None
        run.phase = "render"
        store.update_counts(run)
        rows = store.rows(run_id)
        pages = [AuditPage(url=r["url"], sources=r["sources"], fetch_status=r["status"], metadata=r["metadata"]) for r in rows]
        render_rows, render_errors = collect_render_samples(pages, run, http, metadata_from_response,
            stopped=stopped, heartbeat=lambda: store.save(run))
        run.collection_errors.extend(render_errors)
        for page in pages:
            if page.metadata.get("render"):
                store.record(run_id, page.url, page.fetch_status, page.metadata)
                dom = page.metadata["render"].get("metadata", {})
                for target in dom.get("internal_links", []):
                    add(target, "render_link")
                for target in dom.get("canonicals", []):
                    add(target, "render_canonical")
        if stopped():
            return None
        # Render-discovered URLs share the original crawl budget and robots policies.
        if store.pending(run_id, 1) and "rate_limited" not in run.stop_reasons:
            run.phase = "crawl"
            if not crawl_frontier():
                return None
        store.update_counts(run)
        pages = [AuditPage(url=r["url"], sources=r["sources"], fetch_status=r["status"], metadata=r["metadata"]) for r in store.rows(run_id)]
        for page in pages:
            page.metadata["source_metrics"] = run.source_metrics.get(page.url, {})
        run.phase = "inspection"
        inspection_rows, inspection_issues, inspection_checks, inspection_errors = collect_inspections(
            runtime, pages, run, store, stopped=stopped, heartbeat=lambda: store.save(run))
        run.collection_errors.extend(inspection_errors)
        if stopped():
            return None
        run.phase = "evaluate"
        store.update_counts(run)
        source_problem = any(s.name == "sitemap" and s.status in ("ERROR", "PARTIAL") for s in run.sources)
        partial = bool(run.pending_urls or run.failed_urls or run.blocked_urls or run.skipped_urls or run.stop_reasons or source_problem)
        issues, checks = evaluate_pages(project_id=run.project_id, run_id=run_id, pages=pages, options=run.options,
                                        robots=run.robots, graph_complete=not partial)
        deep_issues, deep_checks, diagnostics = evaluate_deep(pages, run)
        diagnostics.update({
            "render": render_rows,
            "inspection": inspection_rows,
            "parameter_hygiene": {
                "enabled": run.options.filter_noise_params,
                "collapsed_noise_urls": noise_collapsed_count,
                "noise_groups": [
                    {"path": p, "keys": list(ks), "kind": kind, "sample_urls": urls}
                    for (p, ks, kind), urls in sorted(noise_param_buckets.items(), key=lambda x: -len(x[1]))[:50]
                ],
            },
        })
        issues.extend(deep_issues + inspection_issues)
        checks.extend(deep_checks + inspection_checks)

        # Optional lightweight informational /llms.txt check (never penalized, respects robots.txt)
        llms_txt_info = {"status": "NOT_CHECKED", "informational_only": True, "note": "Thông tin tham khảo; Google không yêu cầu llms.txt và không cộng/trừ điểm."}
        if run.options.with_geo and run.options.check_site_foundation:
            try:
                llms_url = url_key(urljoin(run.domain.rstrip("/") + "/", "llms.txt"))
                rob = policy(llms_url)
                if rob["status"] == "AVAILABLE" and robots_allowed(rob["text"], llms_url):
                    resp = http.get(llms_url, max_bytes=256_000, robots=run.robots)
                    code = int(resp.get("status_code") or 0)
                    body_txt = resp.get("text", "") if code == 200 else ""
                    llms_txt_info = {
                        "url": llms_url,
                        "status": "PRESENT" if code == 200 and body_txt.strip() else "NOT_FOUND" if code in (404, 410) else f"HTTP_{code}",
                        "http_status": code,
                        "bytes": len(body_txt.encode("utf-8")) if body_txt else 0,
                        "ttfb_ms": resp.get("ttfb_ms"),
                        "cf_cache_status": (resp.get("headers") or {}).get("cf-cache-status"),
                        "text_excerpt": body_txt[:4000] if body_txt else "",
                        "informational_only": True,
                        "note": "Thông tin tham khảo; có hay thiếu llms.txt không ảnh hưởng điểm Technical SEO/Google Search.",
                    }
            except Exception:
                pass

        # --- Phase 5 Agency Forensics (Entity/Money Pages, Media, Asset Waterfall, Links, Security, Sitemap/GSC, WP) ---
        entity_forensics, ent_issues, ent_checks = run_entity_and_money_forensics(pages, run, llms_txt_info)
        issues.extend(ent_issues)
        checks.extend(ent_checks)

        media_audit, med_issues, med_checks = run_media_audit(
            pages, run, http, stopped=stopped, heartbeat=lambda: store.save(run),
        )
        issues.extend(med_issues)
        checks.extend(med_checks)

        asset_waterfall, wf_issues, wf_checks = run_asset_waterfall(
            pages, run, http, stopped=stopped, heartbeat=lambda: store.save(run),
        )
        issues.extend(wf_issues)
        checks.extend(wf_checks)

        links_forensics, lnk_issues, lnk_checks = run_links_forensics(
            pages, run, http, stopped=stopped, heartbeat=lambda: store.save(run),
        )
        issues.extend(lnk_issues)
        checks.extend(lnk_checks)

        security_hygiene, sec_issues, sec_checks = run_security_hygiene(
            pages, run, http, stopped=stopped, heartbeat=lambda: store.save(run),
        )
        issues.extend(sec_issues)
        checks.extend(sec_checks)

        gsc_sitemaps: list[dict] = []
        if run.options.collect_connected_sources:
            try:
                connected_map = {c.connector_name: c for c in runtime.project_service.list_project_connectors(runtime.project.id)}
                if connected_map.get("gsc") and any(connected_map["gsc"].config.get(k) for k in ("gsc_property", "property_url", "site_url")):
                    gsc_conn = runtime.connector_factory.create("gsc", project_slug_or_id=runtime.project.id)
                    if hasattr(gsc_conn, "list_sitemaps"):
                        gsc_sitemaps = gsc_conn.list_sitemaps(gsc_conn.resolve_site_url(run.domain))
            except Exception:
                gsc_sitemaps = []

        sitemap_telemetry = run.source_metrics.get("__sitemap_telemetry__", {}) if isinstance(run.source_metrics, dict) else {}
        sitemap_extra_recon, sm_issues, sm_checks = run_sitemap_gsc_forensics(pages, run, sitemap_telemetry, gsc_sitemaps)
        issues.extend(sm_issues)
        checks.extend(sm_checks)

        wp_forensics, wp_issues, wp_checks = run_wp_forensics(
            runtime, pages, run,
            http=http,
            stopped=stopped,
            heartbeat=lambda: store.save(run),
            on_page_verified=lambda u, st, meta: store.record(run_id, u, st, meta),
            metadata_parser=metadata_from_response,
        )
        store.update_counts(run)
        issues.extend(wp_issues)
        checks.extend(wp_checks)

        geo = analyze_geo(pages, run, inputs, llms_txt=llms_txt_info) if run.options.with_geo else {"status": "DISABLED"}
        cross_audit_data, cross_issues, cross_checks = run_cross_audit(
            pages, run,
            geo=geo,
            sitemap_reconciliation=sitemap_extra_recon,
            wp_forensics=wp_forensics,
        )
        issues.extend(cross_issues)
        checks.extend(cross_checks)
        cwv_records = []
        targets = []
        if run.options.with_cwv:
            targets = sorted([p for p in pages if p.fetch_status == "FETCHED" and p.metadata.get("status_code") == 200],
                             key=lambda p: ("homepage" not in p.sources, "core" not in p.sources, p.url))[:run.options.max_cwv_urls]
            try:
                scraper = runtime.connector_factory.create("scraper_psi", project_slug_or_id=runtime.project.id)
                scraper.cache_ttl_hours = 0  # Recheck must observe a fresh measurement.
            except Exception:
                scraper = None
                run.collection_errors.append(CollectionError(source="pagespeed", code="CONFIGURATION", detail="Không khởi tạo được nguồn PageSpeed; audit cốt lõi vẫn hoàn tất."))
            for page in targets:
                store.save(run)
                if stopped():
                    return None
                try:
                    if scraper is None:
                        raise ValueError("PAGESPEED_NOT_CONFIGURED")
                    raw = scraper.get_pagespeed_cwv(page.url, strategy="mobile")
                    record = CoreWebVitalsRecord.from_connector_record(raw)
                    cwv_records.append(record)
                    # Field metrics determine CWV. Lab is recorded for diagnostics, never substituted.
                    values = [raw.field_lcp_ms, raw.field_inp_ms, raw.field_cls]
                    url_field = getattr(raw, "field_scope", "UNKNOWN") == "URL"
                    field_known = url_field and all(v is not None for v in values)
                    field_bad = url_field and any(v is not None and v > limit for v, limit in zip(values, (2500, 200, 0.1)))
                    status = "FAIL" if field_bad else "PASS" if field_known else "UNKNOWN"
                    checks.append(AuditCheck(rule_id="performance.field_cwv", url=page.url, status=status, observed=values, expected=[2500, 200, 0.1], evidence_refs=[f"cwv:{page.url}"]))
                    if field_bad:
                        issues.append(TechAuditIssue(url=page.url, category="CWV_POOR", severity="MEDIUM", rule_id="performance.field_cwv",
                            finding_id=finding_id(run.project_id, "performance.field_cwv", page.url), run_id=run_id,
                            detail="Chỉ số CrUX field vượt ngưỡng tốt.", recommendation="Đối chiếu dữ liệu field với Lighthouse để tìm nguyên nhân.",
                            observed_value=values, expected_value=[2500, 200, 0.1], evidence_refs=[f"cwv:{page.url}"]))
                except Exception as exc:
                    # Do not serialize provider exception URLs (which can contain API keys).
                    code = getattr(getattr(exc, "response", None), "status_code", None)
                    run.collection_errors.append(CollectionError(source="pagespeed", url=page.url, code=str(code or type(exc).__name__), detail="Không đo được PageSpeed; chưa kết luận hiệu năng.", retryable=True))
                    checks.append(AuditCheck(rule_id="performance.field_cwv", url=page.url, status="ERROR", observed=str(code or type(exc).__name__)))
                    if code == 429:
                        break
        if stopped():
            return None
        field_count = sum(c.rule_id == "performance.field_cwv" and c.status in ("PASS", "FAIL") for c in checks)
        cwv_status = "MEASURED" if field_count and field_count == len(targets) else "PARTIAL" if field_count else "INSUFFICIENT_DATA" if run.options.with_cwv else "NOT_CHECKED"
        connected_sources = [s for s in run.sources if s.name.endswith("_connected")]
        source_coverage = "AVAILABLE" if connected_sources and all(s.status == "AVAILABLE" and s.acquisition == "LIVE" for s in connected_sources) else "PARTIAL"
        score, health_status, group_scores = health_summary(checks, issues, partial=partial or source_coverage != "AVAILABLE")
        prior_states = store.finding_states()
        issues.sort(key=lambda issue: ({"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}[issue.severity], issue.rule_id, issue.url))
        page_sources = {p.url: p.sources for p in pages}
        for issue in issues:
            issue.discovery_sources = page_sources.get(issue.url, [])
            prior = prior_states.get(issue.finding_id)
            status = ("REOPENED" if issue.check_status == "FAIL" else "FIXED_PENDING_VERIFY") if prior and prior["status"] == "VERIFIED_RESOLVED" else prior["status"] if prior else "OPEN"
            state = store.set_finding(issue.finding_id, status, seen=True)
            issue.workflow_status, issue.first_seen, issue.last_seen = state["status"], state["first_seen"], state["last_seen"]
        verifications = []
        if run.parent_run_id:
            parent = store.get(run.parent_run_id)
            if parent.artifact_filename:
                baseline = TechAuditArtifact.model_validate_json((runtime.tech_audits_dir / parent.artifact_filename).read_text(encoding="utf-8"))
                results = {(c.url, c.rule_id): c.status for c in checks}
                for old in baseline.issues:
                    current = results.get((old.url, old.rule_id), "UNKNOWN")
                    verified = current == "PASS"
                    state = "VERIFIED_RESOLVED" if verified else "REOPENED" if current == "FAIL" else "FIXED_PENDING_VERIFY"
                    store.set_finding(old.finding_id, state)
                    for issue in issues:
                        if issue.finding_id == old.finding_id:
                            issue.workflow_status = state
                    verifications.append(AuditVerification(finding_id=old.finding_id, url=old.url, rule_id=old.rule_id, status=state,
                        reason="Luật đã PASS với bằng chứng mới." if verified else f"Kết quả {current}; chưa xác nhận khắc phục."))
        severity = Counter(i.severity for i in issues)
        incidents = group_incidents(issues, pages)
        health_pillars = compute_pillar_health(checks, issues)
        diagnostics["grouped_issues"] = build_grouped_issues(issues, pages)

        # Site Foundation summary (derived cleanly from observed homepage, robots.txt, and sitemaps)
        home_page = next((p for p in pages if "homepage" in p.sources), None)
        home_meta = home_page.metadata if home_page else {}
        home_headers = home_meta.get("headers", {}) if isinstance(home_meta, dict) else {}
        primary_origin = "{0.scheme}://{0.netloc}".format(urlsplit(run.domain))
        primary_robots = run.robots.get(primary_origin, {})
        robots_text = primary_robots.get("text", "")
        _, declared_sitemaps = parse_robots(robots_text)
        robots_blocks_assets = any(
            not robots_allowed(robots_text, urljoin(primary_origin + "/", asset), "Googlebot")
            for asset in ("wp-content/themes/test.css", "assets/app.js", "static/main.css")
        ) if primary_robots.get("status") == "AVAILABLE" else None
        site_foundation = {
            "domain": run.domain,
            "uses_https": urlsplit(home_meta.get("final_url") or run.domain).scheme == "https",
            "has_hsts": bool(home_headers.get("strict-transport-security")),
            "compression": home_headers.get("content-encoding") or "none_observed",
            "homepage_status": home_meta.get("status_code"),
            "homepage_ttfb_ms": home_meta.get("ttfb_ms"),
            "homepage_redirects": home_meta.get("redirect_hops", []),
            "robots_status": primary_robots.get("status", "UNKNOWN"),
            "robots_http_status": primary_robots.get("http_status"),
            "robots_sitemaps_declared": declared_sitemaps,
            "robots_blocks_css_js": robots_blocks_assets,
            "robots_excerpt": robots_text[:4000],
            "llms_txt": llms_txt_info,
        }

        # Sitemap 3-way reconciliation (Sitemap vs Crawl vs Indexable)
        sitemap_pages = [p for p in pages if "sitemap" in p.sources]
        sm_indexable = []
        sm_non_200 = []
        sm_redirect = []
        sm_noindex = []
        sm_non_canonical = []
        for p in sitemap_pages:
            if p.fetch_status != "FETCHED":
                continue
            m = p.metadata
            code = int(m.get("status_code") or 0)
            hops = m.get("redirect_hops") or []
            c_list = m.get("canonicals") or ([m["canonical"]] if m.get("canonical") else [])
            final_u = m.get("final_url") or p.url
            ni = "noindex" in robot_directives(m)
            if hops:
                sm_redirect.append(p.url)
            elif not 200 <= code < 300:
                sm_non_200.append(p.url)
            elif ni:
                sm_noindex.append(p.url)
            elif c_list and c_list[0] != final_u:
                sm_non_canonical.append(p.url)
            else:
                sm_indexable.append(p.url)
        missing_from_sitemap = [
            p.url for p in pages
            if p.fetch_status == "FETCHED"
            and "sitemap" not in p.sources
            and int(p.metadata.get("status_code") or 0) == 200
            and p.metadata.get("is_html", True)
            and not p.metadata.get("redirect_hops")
            and p.expected_indexation != "exclude"
            and "noindex" not in robot_directives(p.metadata)
            and not (p.metadata.get("canonicals") and p.metadata["canonicals"][0] != (p.metadata.get("final_url") or p.url))
            and "?" not in p.url
        ]
        sitemap_reconciliation = {
            "in_sitemap_total": len(sitemap_pages),
            "in_sitemap_indexable": len(sm_indexable),
            "in_sitemap_non_200": len(sm_non_200),
            "in_sitemap_redirect": len(sm_redirect),
            "in_sitemap_noindex": len(sm_noindex),
            "in_sitemap_non_canonical": len(sm_non_canonical),
            "indexable_missing_from_sitemap": len(missing_from_sitemap),
            "samples": {
                "non_200": sm_non_200[:30],
                "redirect": sm_redirect[:30],
                "noindex": sm_noindex[:30],
                "non_canonical": sm_non_canonical[:30],
                "missing_from_sitemap": missing_from_sitemap[:30],
            },
            **sitemap_extra_recon,
        }

        # Architecture & Indexability breakdown + Click depth + TTFB telemetry
        idx_counts = Counter()
        depth_hist = Counter({"0": 0, "1": 0, "2": 0, "3": 0, "4+": 0, "unreachable": 0})
        ttfb_values = []
        for p in pages:
            m = p.metadata
            if p.fetch_status == "BLOCKED":
                idx_counts["blocked"] += 1
            elif p.fetch_status == "SKIPPED":
                idx_counts["skipped"] += 1
            elif p.fetch_status == "FAILED":
                idx_counts["failed"] += 1
            elif p.fetch_status == "QUEUED":
                idx_counts["pending"] += 1
            else:
                code = int(m.get("status_code") or 0)
                hops = m.get("redirect_hops") or []
                if isinstance(m.get("ttfb_ms"), (int, float)):
                    ttfb_values.append(float(m["ttfb_ms"]))
                if hops:
                    idx_counts["redirect"] += 1
                elif 400 <= code < 500:
                    idx_counts["error_4xx"] += 1
                elif code >= 500:
                    idx_counts["error_5xx"] += 1
                elif not 200 <= code < 300:
                    idx_counts["other_http"] += 1
                elif "noindex" in robot_directives(m):
                    idx_counts["noindex"] += 1
                else:
                    c_list = m.get("canonicals") or ([m["canonical"]] if m.get("canonical") else [])
                    final_u = m.get("final_url") or p.url
                    if c_list and c_list[0] != final_u:
                        idx_counts["non_canonical"] += 1
                    else:
                        idx_counts["indexable"] += 1
                        if "?" not in p.url:
                            if p.depth is None:
                                depth_hist["unreachable"] += 1
                            elif p.depth >= 4:
                                depth_hist["4+"] += 1
                            else:
                                depth_hist[str(p.depth)] += 1
        ttfb_sorted = sorted(ttfb_values)
        p95_idx = min(len(ttfb_sorted) - 1, int(len(ttfb_sorted) * 0.95)) if ttfb_sorted else 0
        architecture_summary = {
            "indexability_breakdown": dict(idx_counts),
            "depth_histogram": [
                {"bucket": "Trang chủ (0)", "key": "0", "count": depth_hist["0"]},
                {"bucket": "1 click", "key": "1", "count": depth_hist["1"]},
                {"bucket": "2 clicks", "key": "2", "count": depth_hist["2"]},
                {"bucket": "3 clicks", "key": "3", "count": depth_hist["3"]},
                {"bucket": "4+ clicks", "key": "4+", "count": depth_hist["4+"]},
                {"bucket": "Chưa nối tới", "key": "unreachable", "count": depth_hist["unreachable"]},
            ],
            "broken_internal_link_pages": sum(1 for i in issues if i.rule_id == "links.broken_internal"),
            "redirect_internal_link_pages": sum(1 for i in issues if i.rule_id == "links.redirect_internal"),
            "ttfb_summary": {
                "sample_count": len(ttfb_sorted),
                "avg_ms": round(sum(ttfb_sorted) / len(ttfb_sorted)) if ttfb_sorted else None,
                "p95_ms": round(ttfb_sorted[p95_idx]) if ttfb_sorted else None,
                "slow_count": sum(1 for v in ttfb_sorted if v > 1800),
            },
        }

        change_impact = compare_runs(previous, pages, checks, issues, RULESET)
        tickets = [{"ticket_id": i.incident_id, "action": "FIX_TECH", "owner": i.owner,
            "priority": "P0" if i.severity == "CRITICAL" else "P1" if i.severity == "HIGH" else "P2",
            "rule_id": i.rule_id, "title": i.title, "pillar": i.pillar,
            "template_id": i.template_id, "template_label": i.template_label, "affected_urls": i.affected_urls,
            "finding_ids": i.finding_ids, "recommendation": i.recommendation, "cause_status": i.cause_status,
            "observed_clicks": i.observed_clicks, "observed_sessions": i.observed_sessions,
            "observed_conversions": i.observed_conversions, "metrics_note": "Giá trị quan sát trong kỳ nguồn; không phải thiệt hại do lỗi gây ra."} for i in incidents]
        artifact = TechAuditArtifact(project_id=run.project_id, project_slug=run.project_slug, domain=run.domain, audit_date=run.audit_date,
            schema_version=3, ruleset_version=RULESET, run_id=run_id, parent_run_id=run.parent_run_id,
            crawled_url_count=run.fetched_urls + run.failed_urls, sitemap_url_count=sum("sitemap" in p.sources for p in pages),
            known_url_count=run.known_urls, fetched_url_count=run.fetched_urls, blocked_url_count=run.blocked_urls,
            failed_url_count=run.failed_urls, skipped_url_count=run.skipped_urls, pending_url_count=run.pending_urls,
            crawl_coverage_pct=round(100 * run.fetched_urls / run.known_urls, 1) if run.known_urls else 0,
            graph_complete=not partial, is_partial_crawl=partial, stop_reasons=run.stop_reasons,
            cwv_checked=bool(cwv_records), cwv_status=cwv_status, cwv_target_count=len(targets), cwv_field_count=field_count,
            cwv_records=cwv_records, issues=issues, checks=checks, pages=pages, sources=run.sources,
            collection_errors=run.collection_errors, health_score=score, health_status=health_status,
            health_group_scores=group_scores, health_pillars=health_pillars,
            site_foundation=site_foundation, architecture_summary=architecture_summary,
            sitemap_reconciliation=sitemap_reconciliation,
            media_audit=media_audit, asset_waterfall=asset_waterfall,
            links_forensics=links_forensics, security_hygiene=security_hygiene,
            wp_forensics=wp_forensics, entity_forensics=entity_forensics,
            cross_audit=cross_audit_data,
            severity_counts={s: severity[s] for s in ("CRITICAL", "HIGH", "MEDIUM", "LOW")},
            category_counts=dict(Counter(i.category for i in issues)), incidents=incidents, verification_results=verifications,
            source_coverage_status=source_coverage, diagnostics=diagnostics, geo=geo,
            change_impact=change_impact, diagnostic_tickets=tickets)
        artifact.checklist_v2 = build_checklist_v2_report(artifact)
        name = f"{run.audit_date}_{run.created_at[11:19].replace(':', '')}_{run_id}_audit.json"
        write_artifact(artifact, runtime.tech_audits_dir / name)
        run.status, run.phase, run.artifact_filename = "COMPLETED", "completed", name
        store.update_counts(run)
        runtime.project_service.record_audit_log(project_id=run.project_id, job_id=runtime.job_id,
            actor="website_audit", action="monitoring.stage15_tech_audit_completed", target_type="artifact", target_id=name,
            details={"run_id": run_id, "read_only_enforced": True, "crawled_urls": artifact.crawled_url_count,
                     "issue_count": len(issues), "coverage_pct": artifact.crawl_coverage_pct})
        return artifact
    except Exception as exc:
        run.status, run.error = "FAILED", str(exc)
        store.save(run)
        raise
    finally:
        http.close()


def run_audit(runtime: MonitoringRuntime, *, options: AuditOptions, audit_date: date | None = None) -> TechAuditArtifact:
    run = create_run(runtime, options, audit_date)
    artifact = execute_run(runtime, run.run_id)
    if artifact is None:
        raise ValueError("Audit đã được tạm dừng hoặc hủy; có thể tiếp tục từ tiến độ đã lưu.")
    return artifact
