"""Bounded Chromium sampling with every HTTP read proxied through AuditHTTP policies."""
from __future__ import annotations

from src.audit.http import allowed_url
from pathlib import Path
import os
import time


def configure_browser_cache():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path(__file__).resolve().parents[3] / "data" / ".browsers"))


def render_document(url, http, robots, parse_metadata):
    configure_browser_cache()
    from playwright.sync_api import sync_playwright
    resources, blocked = [], []
    started = time.monotonic()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=[
            "--disable-quic", "--disable-background-networking", "--disable-sync",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"])
        try:
            context = browser.new_context(service_workers="block", accept_downloads=False,
                viewport={"width": 390, "height": 844}, is_mobile=True, offline=True)
            context.set_default_timeout(15000)
            # Offline context and route fulfillment keep the browser from making direct HTTP reads.
            def route_request(route):
                request = route.request
                if request.method != "GET" or not allowed_url(request.url, http.domain) or len(resources) >= 25 or time.monotonic() - started > 25:
                    blocked.append({"url": request.url[:1000], "reason": "METHOD_SCOPE_OR_BUDGET"})
                    route.abort()
                    return
                if request.resource_type in ("image", "media", "font"):
                    blocked.append({"url": request.url[:1000], "reason": "TEXT_RENDER_ONLY"})
                    route.abort()
                    return
                response = http.get(request.url, robots=robots, max_bytes=1_000_000)
                resources.append({"url": request.url, "status": response["status_code"], "error": response.get("error")})
                if not 200 <= response["status_code"] < 300:
                    route.abort()
                    return
                route.fulfill(status=response["status_code"], body=response.get("text", ""),
                    headers={k: v for k, v in response.get("headers", {}).items() if k in ("content-type", "x-robots-tag", "link")})
            context.route("**/*", route_request)
            if hasattr(context, "route_web_socket"):
                context.route_web_socket("**/*", lambda ws: ws.close())
            page = context.new_page()
            response = page.goto(url, wait_until="domcontentloaded", timeout=20000)
            page.wait_for_timeout(800)
            dom = page.content()
            if len(dom.encode("utf-8")) > 2_000_000:
                raise ValueError("RENDER_DOM_SIZE_LIMIT")
            metadata = parse_metadata({"url": url, "final_url": page.url,
                "status_code": response.status if response else 200,
                "headers": {**(response.headers if response else {}), "content-type": "text/html"}, "text": dom})
            return {"status": "MEASURED", "engine": "Chromium/Playwright", "device": "mobile 390x844",
                "metadata": metadata, "resources": resources, "blocked_resources": blocked[:80],
                "limitation": "Mẫu DOM text; không tải tài nguyên ngoài site, ảnh/font/media; không mô phỏng Googlebot hay đo tốc độ."}
        finally:
            browser.close()


def collect_render_samples(pages, run, http, parse_metadata, *, stopped, heartbeat):
    from src.models.audit import CollectionError
    rows, errors = [], []
    if not run.options.with_render or not run.options.max_render_urls:
        return rows, errors
    valid = [p for p in pages if p.fetch_status == "FETCHED" and p.metadata.get("status_code") == 200
             and p.metadata.get("is_html") and not p.metadata.get("challenge_detected") and not p.metadata.get("redirect_hops")]
    candidates = sorted(valid, key=lambda p: (
        not (p.metadata.get("word_count", 0) < 80 or p.metadata.get("js_shell")),
        "homepage" not in p.sources, "core" not in p.sources, p.url))
    selected, signatures = [], set()
    for page in candidates:
        signature = page.metadata.get("template_id", page.url)
        if signature not in signatures or page.metadata.get("js_shell"):
            selected.append(page)
            signatures.add(signature)
        if len(selected) >= run.options.max_render_urls:
            break
    for page in selected:
        if stopped():
            break
        heartbeat()
        try:
            observation = render_document(page.url, http, run.robots, parse_metadata)
            page.metadata["render"] = observation
            dom = observation["metadata"]
            rows.append({"url": page.url, "status": observation["status"], "raw_words": page.metadata.get("word_count", 0),
                "dom_words": dom.get("word_count", 0), "added_links": sorted(set(dom.get("internal_links", [])) - set(page.metadata.get("internal_links", []))),
                "canonical_changed": set(dom.get("canonicals", [])) != set(page.metadata.get("canonicals", [])),
                "observed_at": dom.get("observed_at"), "limited_resources": len(observation["blocked_resources"])})
        except ImportError:
            errors.append(CollectionError(source="render", code="BROWSER_NOT_INSTALLED", detail="Chưa cài Playwright/Chromium; mẫu render chưa được kiểm tra."))
            rows.append({"url": page.url, "status": "NOT_AVAILABLE"})
            break
        except Exception as exc:
            errors.append(CollectionError(source="render", url=page.url, code=type(exc).__name__, detail="Không hoàn tất render DOM; giữ bằng chứng HTML gốc.", retryable=True))
            rows.append({"url": page.url, "status": "ERROR"})
        heartbeat()
    return rows, errors
