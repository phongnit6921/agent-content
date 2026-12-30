"""Deep Technical SEO & GEO Forensics: Sitemap/GSC 404 Bleed, Security/Hygiene, WP Backend, Entity/NAP & Money Pages."""

from __future__ import annotations

from collections import Counter, defaultdict
from fnmatch import fnmatchcase
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from src.audit.diagnostics import schema_nodes
from src.audit.http import allowed_url, robots_allowed, url_key
from src.audit.rules import finding_id, robot_directives
from src.clients.wordpress_client import is_non_content_wp_type
from src.models.audit import AuditCheck, AuditPage
from src.models.monitoring import TechAuditIssue

_DEFAULT_MONEY_PATTERNS = (
    "/", "/nganh-hoc*", "/nghanh-hoc*", "/tuyen-sinh*", "/hoc-phi*", "/hoc-bong*",
    "/dich-vu*", "/goi-kham*", "/chuyen-khoa*", "/bang-gia*", "/san-pham*",
    "/lien-he*", "/dang-ky*", "/phieu-dang-ky*", "/gioi-thieu*", "/ve-chung-toi*",
    "/xettuyen*", "/lo-trinh*", "/khuyen-mai*",
)

_REDIRECT_PLUGIN_PATTERNS = (
    ("rank-math", "Rank Math SEO"),
    ("redirection/redirection.php", "Redirection"),
    ("redirect-redirection", "Redirect Redirection"),
    ("safe-redirect-manager", "Safe Redirect Manager"),
    ("301-redirects", "301 Redirects"),
)
_PAGE_CACHE_PLUGIN_PATTERNS = (
    "wp-rocket", "litespeed-cache", "flying-press", "w3-total-cache",
    "wp-super-cache", "wp-fastest-cache", "sg-cachepress", "breeze", "perfmatters",
)
_RISKY_PROD_PLUGINS = (
    ("filester", "Filester - File Manager Pro (rủi ro bảo mật sửa file trực tiếp từ WP Admin)"),
    ("wp-file-manager", "WP File Manager (rủi ro bảo mật trên production)"),
    ("file-manager", "File Manager plugin trên production"),
    ("go-live-update-urls", "Go Live Update URLs (chỉ nên bật khi migrate)"),
    ("regenerate-thumbnails", "Regenerate Thumbnails (công cụ tạm)"),
    ("wp-all-import", "WP All Import (công cụ tạm)"),
    ("li-xi", "Plugin sự kiện/mùa vụ đang bật"),
)
_GENERIC_AUTHOR_RE = re.compile(
    r"^(?:admin|administrator|editor|user|webmaster|root|btec|tomec|mpv|topcom|[a-z]{2,8}\d{1,3})$",
    re.I,
)
_ADMIN_ORG_NAME_RE = re.compile(r"^[a-z0-9_.\-]{3,20}$")


def is_money_page(page: AuditPage, extra_patterns: list[str] | None = None) -> bool:
    if "homepage" in page.sources or "core" in page.sources:
        return True
    path = urlsplit(page.url).path or "/"
    if "?" in page.url:
        return False
    patterns = list(extra_patterns or []) + list(_DEFAULT_MONEY_PATTERNS)
    for pat in patterns:
        if fnmatchcase(path.lower(), pat.lower()):
            return True
    return False


def run_security_hygiene(pages: list[AuditPage], run, http, *, stopped=lambda: False, heartbeat=lambda: None):
    """Probe DNS www, HTTP->HTTPS, custom 404, /?s= internal search, /feed/, xmlrpc.php, readme.html & Security Headers."""
    home_page = next((p for p in pages if "homepage" in p.sources), None)
    home_url = home_page.url if home_page else run.domain
    home_headers = (home_page.metadata.get("headers") or {}) if home_page else {}
    parsed = urlsplit(run.domain)
    host = (parsed.hostname or "").lower()
    bare_host = host.removeprefix("www.")
    alt_host = bare_host if host.startswith("www.") else f"www.{bare_host}"
    origin = f"{parsed.scheme}://{parsed.netloc}"

    issues: list[TechAuditIssue] = []
    checks: list[AuditCheck] = []

    # 1. Security Headers analysis (works even without live probing, straight from homepage headers!)
    hsts = home_headers.get("strict-transport-security", "")
    xcto = home_headers.get("x-content-type-options", "")
    xfo = home_headers.get("x-frame-options", "")
    ref_pol = home_headers.get("referrer-policy", "")
    csp = home_headers.get("content-security-policy", "")
    perm_pol = home_headers.get("permissions-policy", "")
    deprecated_headers = [h for h in ("expect-ct", "x-xss-protection") if home_headers.get(h)]

    # W3C Permissions-Policy syntax bug check (e.g. "camera=self; microphone=self" instead of "camera=(self), microphone=(self)")
    perm_syntax_error = False
    if perm_pol:
        if ";" in perm_pol or re.search(r"=\s*self(?:\s*[,;]|$)", perm_pol, re.I):
            perm_syntax_error = True

    security_headers = {
        "strict_transport_security": hsts or None,
        "x_content_type_options": xcto or None,
        "x_frame_options": xfo or None,
        "referrer_policy": ref_pol or None,
        "content_security_policy": csp or None,
        "permissions_policy": perm_pol or None,
        "permissions_policy_syntax_error": perm_syntax_error,
        "deprecated_headers": deprecated_headers,
    }
    if perm_syntax_error:
        checks.append(AuditCheck(rule_id="security.permissions_policy_syntax", url=home_url, status="NEEDS_REVIEW",
                                 observed=perm_pol, expected="Cú pháp W3C: camera=(self), microphone=(self)"))
        issues.append(TechAuditIssue(
            url=home_url, severity="LOW", category="SECURITY_HYGIENE", rule_id="security.permissions_policy_syntax", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "security.permissions_policy_syntax", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"Header Permissions-Policy sai cú pháp chuẩn W3C: `{perm_pol}`.",
            recommendation="Đổi dấu `;` thành `,` và bọc giá trị trong ngoặc tròn, ví dụ: `camera=(self), microphone=(self)`.",
            observed_value=perm_pol, expected_value="camera=(self), microphone=(self)",
        ))

    # 2. Active read-only probes (only if enabled & http supports probe_resource)
    dns_alt: dict = {"hostname": alt_host, "checked": False}
    http_redirect: dict = {"checked": False}
    probe_404: dict = {"checked": False}
    probe_search: dict = {"checked": False}
    probe_feed: dict = {"checked": False}
    probe_xmlrpc: dict = {"checked": False}
    probe_readme: dict = {"checked": False}

    can_probe = bool(run.options.with_security_hygiene and hasattr(http, "probe_resource"))
    if can_probe and not stopped():
        # 2a. Alt host (www vs non-www) DNS check
        if hasattr(http, "probe_dns_host"):
            dns_alt = {**http.probe_dns_host(alt_host), "checked": True}
            if not dns_alt.get("resolved"):
                checks.append(AuditCheck(rule_id="hygiene.www_dns_missing", url=home_url, status="NEEDS_REVIEW",
                                         observed=dns_alt, expected=f"Bản ghi DNS + 301 {alt_host} -> {host}"))
                issues.append(TechAuditIssue(
                    url=home_url, severity="LOW", category="SECURITY_HYGIENE", rule_id="hygiene.www_dns_missing", run_id=run.run_id,
                    finding_id=finding_id(run.project_id, "hygiene.www_dns_missing", home_url),
                    check_status="NEEDS_REVIEW", confidence="HIGH",
                    detail=f"Tên miền `{alt_host}` không phân giải được DNS (NXDOMAIN/ENODATA); người dùng gõ `{alt_host}` sẽ gặp lỗi không mở được trang.",
                    recommendation=f"Thêm bản ghi DNS (A/CNAME) cho `{alt_host}` và cấu hình Redirect 301 1-hop về `{origin}/`.",
                    observed_value=dns_alt, expected_value=f"301 -> {origin}/",
                ))
            else:
                checks.append(AuditCheck(rule_id="hygiene.www_dns_missing", url=home_url, status="PASS", observed=dns_alt))

        # 2b. HTTP -> HTTPS check (single-hop HEAD without re-fetching HTTPS homepage)
        if parsed.scheme == "https" and not getattr(http, "_is_mock_transport", False):
            http_url = f"http://{parsed.netloc}/"
            res = http.probe_resource(http_url, method="HEAD", allow_external=False, max_redirects=0)
            loc = str((res.get("headers") or {}).get("location") or "")
            http_redirect = {
                "checked": True,
                "url": http_url,
                "initial_status": res.get("status_code"),
                "final_status": res.get("status_code"),
                "final_url": loc or res.get("final_url"),
                "hops": 1 if res.get("status_code") in (301, 302, 307, 308) else 0,
                "ok": bool(res.get("status_code") in (301, 308) and loc.startswith("https://")),
            }

        # 2c. Real 404 Page probe (detect Soft-404 200 or bare unstyled 404 < 1.5KB)
        u_404 = urljoin(origin + "/", f"__seo-audit-404-check-{run.run_id[:8]}/")
        r_404 = http.probe_resource(u_404, method="GET", allow_external=False, max_bytes=131_072, measure_body=True)
        c_404 = int(r_404.get("status_code") or 0)
        b_404 = int(r_404.get("size_bytes") or 0)
        probe_404 = {
            "checked": True, "url": u_404, "status_code": c_404, "size_bytes": b_404,
            "ttfb_ms": r_404.get("ttfb_ms"), "is_soft_404": c_404 == 200,
            "is_bare_minimal": c_404 == 404 and 0 < b_404 < 1500,
        }
        if c_404 == 200:
            checks.append(AuditCheck(rule_id="hygiene.soft_404", url=u_404, status="FAIL", observed=200, expected=404))
            issues.append(TechAuditIssue(
                url=home_url, severity="HIGH", category="INDEXABILITY", rule_id="hygiene.soft_404", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "hygiene.soft_404", home_url),
                check_status="FAIL", confidence="HIGH",
                detail=f"URL không tồn tại (`{u_404}`) trả về HTTP 200 (Soft-404) thay vì HTTP 404.",
                recommendation="Cấu hình server/theme trả đúng HTTP 404 cho đường dẫn không tồn tại để tránh rác chỉ mục.",
                observed_value=probe_404, expected_value=404,
            ))
        elif probe_404["is_bare_minimal"]:
            checks.append(AuditCheck(rule_id="hygiene.bare_404", url=home_url, status="NEEDS_REVIEW", observed=b_404, expected="Trang 404 có thương hiệu & điều hướng"))
            issues.append(TechAuditIssue(
                url=home_url, severity="LOW", category="SECURITY_HYGIENE", rule_id="hygiene.bare_404", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "hygiene.bare_404", home_url),
                check_status="NEEDS_REVIEW", confidence="HIGH",
                detail=f"Trang 404 chỉ nặng {b_404} bytes (trang 404 trần của Nginx/Apache, thiếu giao diện thương hiệu & link quay lại).",
                recommendation="Thiết kế trang 404.php có menu/link điều hướng về trang chủ và các trang dịch vụ/ngành chính.",
                observed_value=probe_404, expected_value="Custom 404 ≥ 2 KB",
            ))

        # 2d. Internal Search /?s= probe
        u_search = urljoin(origin + "/", "?s=seo_audit_probe")
        r_search = http.probe_resource(u_search, method="GET", allow_external=False, max_bytes=131_072, measure_body=True)
        c_search = int(r_search.get("status_code") or 0)
        s_txt = (r_search.get("text_excerpt") or "").lower()
        s_xrob = str(r_search.get("headers", {}).get("x-robots-tag") or "").lower()
        s_noindex = "noindex" in s_xrob or ("noindex" in s_txt and "robots" in s_txt)
        probe_search = {
            "checked": True, "url": u_search, "status_code": c_search, "ttfb_ms": r_search.get("ttfb_ms"),
            "has_noindex": s_noindex, "error": r_search.get("error") or "",
        }
        if c_search >= 500 or c_search == 0:
            checks.append(AuditCheck(rule_id="hygiene.internal_search_broken", url=u_search, status="FAIL", observed=c_search, expected="200 + noindex"))
            issues.append(TechAuditIssue(
                url=home_url, severity="HIGH", category="SECURITY_HYGIENE", rule_id="hygiene.internal_search_broken", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "hygiene.internal_search_broken", home_url),
                check_status="FAIL", confidence="HIGH",
                detail=f"Trang tìm kiếm nội bộ `/?s=...` trả lỗi HTTP {c_search or 'Connection Reset'} (phá hỏng trải nghiệm tìm kiếm & SearchAction Schema).",
                recommendation="Kiểm tra lỗi PHP/template search.php hoặc rule WAF đang chặn tham số `/?s=` và đặt `noindex, follow`.",
                observed_value=probe_search, expected_value="HTTP 200 + noindex",
            ))
        elif c_search == 200 and not s_noindex:
            checks.append(AuditCheck(rule_id="hygiene.internal_search_indexable", url=u_search, status="NEEDS_REVIEW", observed="indexable", expected="noindex"))
            issues.append(TechAuditIssue(
                url=home_url, severity="MEDIUM", category="INDEXABILITY", rule_id="hygiene.internal_search_indexable", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "hygiene.internal_search_indexable", home_url),
                check_status="NEEDS_REVIEW", confidence="HIGH",
                detail="Trang kết quả tìm kiếm nội bộ `/?s=...` trả HTTP 200 nhưng KHÔNG có `noindex` (nguy cơ spam index kết quả tìm kiếm).",
                recommendation="Bật `noindex` cho Search Results trong plugin SEO (Rank Math/Yoast) và Disallow `/*?s=` trong robots.txt.",
                observed_value=probe_search, expected_value="noindex",
            ))

        # 2e. /feed/ probe
        u_feed = urljoin(origin + "/", "feed/")
        r_feed = http.probe_resource(u_feed, method="HEAD", allow_external=False, max_bytes=32_768)
        c_feed = int(r_feed.get("status_code") or 0)
        feed_xrob = str(r_feed.get("headers", {}).get("x-robots-tag") or "")
        probe_feed = {"checked": True, "url": u_feed, "status_code": c_feed, "x_robots_tag": feed_xrob, "has_noindex": "noindex" in feed_xrob.lower()}
        if c_feed == 200 and "noindex" not in feed_xrob.lower():
            checks.append(AuditCheck(rule_id="hygiene.feed_no_noindex", url=u_feed, status="NEEDS_REVIEW", observed="200 without X-Robots-Tag", expected="X-Robots-Tag: noindex"))
            issues.append(TechAuditIssue(
                url=home_url, severity="LOW", category="SECURITY_HYGIENE", rule_id="hygiene.feed_no_noindex", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "hygiene.feed_no_noindex", home_url),
                check_status="NEEDS_REVIEW", confidence="HIGH",
                detail="Đường dẫn `/feed/` trả HTTP 200 không có header `X-Robots-Tag: noindex, follow` (lãng phí crawl budget).",
                recommendation="Thêm header `X-Robots-Tag: noindex, follow` cho `/feed/` hoặc Disallow `/feed/` trong robots.txt.",
                observed_value=probe_feed, expected_value="X-Robots-Tag: noindex",
            ))

        # 2f. Read-only /xmlrpc.php & /readme.html security check (GET only — zero mutation!)
        u_xmlrpc = urljoin(origin + "/", "xmlrpc.php")
        r_xmlrpc = http.probe_resource(u_xmlrpc, method="GET", allow_external=False, max_bytes=4096, measure_body=True)
        c_xmlrpc = int(r_xmlrpc.get("status_code") or 0)
        x_txt = (r_xmlrpc.get("text_excerpt") or "").lower()
        xmlrpc_exposed = c_xmlrpc in (200, 405) and ("xml-rpc server accepts post" in x_txt or c_xmlrpc == 405)
        probe_xmlrpc = {"checked": True, "url": u_xmlrpc, "status_code": c_xmlrpc, "exposed": xmlrpc_exposed}
        if xmlrpc_exposed:
            checks.append(AuditCheck(rule_id="security.xmlrpc_exposed", url=u_xmlrpc, status="FAIL", observed=probe_xmlrpc, expected="403/404 blocked"))
            issues.append(TechAuditIssue(
                url=home_url, severity="MEDIUM", category="SECURITY_HYGIENE", rule_id="security.xmlrpc_exposed", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "security.xmlrpc_exposed", home_url),
                check_status="FAIL", confidence="HIGH",
                detail=f"`xmlrpc.php` đang mở phản hồi (HTTP {c_xmlrpc}, cho phép POST brute-force/DDoS pingback trên WordPress).",
                recommendation="Chặn hoàn toàn `/xmlrpc.php` tại Cloudflare WAF, Nginx/Apache `.htaccess` hoặc plugin bảo mật.",
                observed_value=probe_xmlrpc, expected_value="HTTP 403 / 404",
            ))

        u_readme = urljoin(origin + "/", "readme.html")
        r_readme = http.probe_resource(u_readme, method="HEAD", allow_external=False)
        probe_readme = {"checked": True, "url": u_readme, "status_code": int(r_readme.get("status_code") or 0), "exposed": int(r_readme.get("status_code") or 0) == 200}
        heartbeat()

    security_hygiene = {
        "security_headers": security_headers,
        "www_dns": dns_alt,
        "http_to_https": http_redirect,
        "probe_404": probe_404,
        "probe_search": probe_search,
        "probe_feed": probe_feed,
        "probe_xmlrpc": probe_xmlrpc,
        "probe_readme": probe_readme,
    }
    return security_hygiene, issues, checks


def run_sitemap_gsc_forensics(
    pages: list[AuditPage],
    run,
    sitemap_telemetry: dict,
    gsc_sitemaps: list[dict],
):
    """Detect cross-sitemap duplicate <loc>, missing child sitemaps, GSC sitemap errors & GSC traffic URLs returning 404."""
    issues: list[TechAuditIssue] = []
    checks: list[AuditCheck] = []
    home_url = next((p.url for p in pages if "homepage" in p.sources), run.domain)

    # 1. Cross-sitemap duplicate <loc> (e.g. Rank Math duplicating 177-204 URLs across post-sitemap1/2/3.xml)
    raw_locs_total = int(sitemap_telemetry.get("raw_locs_total") or 0)
    unique_locs_total = int(sitemap_telemetry.get("unique_locs_total") or 0)
    duplicate_locs = sitemap_telemetry.get("duplicate_locs") or []
    duplicate_count = max(0, raw_locs_total - unique_locs_total)
    child_sitemaps = sitemap_telemetry.get("child_sitemaps") or []

    if duplicate_count > 0:
        sev = "CRITICAL" if duplicate_count >= 50 else "HIGH" if duplicate_count >= 10 else "MEDIUM"
        checks.append(AuditCheck(rule_id="sitemap.duplicate_locs", url=home_url, status="FAIL",
                                 observed={"raw_locs": raw_locs_total, "unique_locs": unique_locs_total, "duplicate_count": duplicate_count},
                                 expected="0 URL trùng lặp giữa các file sitemap con"))
        issues.append(TechAuditIssue(
            url=home_url, severity=sev, category="INDEXABILITY", rule_id="sitemap.duplicate_locs", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "sitemap.duplicate_locs", home_url),
            check_status="FAIL", confidence="HIGH",
            detail=f"Phát hiện {duplicate_count} lượt URL bị trùng lặp chéo giữa các file XML Sitemap ({raw_locs_total} dòng <loc> nhưng chỉ có {unique_locs_total} URL duy nhất) — lỗi kinh điển do cache từng trang sitemap khiến bài viết hợp lệ bị đẩy rớt khỏi sitemap.",
            recommendation="Xóa cache XML Sitemap (Rank Math/Yoast) và loại trừ toàn bộ `*sitemap*.xml` khỏi WP Rocket / Cloudflare / Nginx cache.",
            observed_value={"duplicate_count": duplicate_count, "samples": duplicate_locs[:20], "child_sitemaps": child_sitemaps},
            expected_value=0,
        ))
    elif unique_locs_total > 0:
        checks.append(AuditCheck(rule_id="sitemap.duplicate_locs", url=home_url, status="PASS", observed=0, expected=0))

    # 2. GSC submitted sitemaps with errors/warnings
    gsc_bad_sitemaps = [
        {
            "path": s.get("path"),
            "errors": int(s.get("errors") or 0),
            "warnings": int(s.get("warnings") or 0),
            "is_pending": bool(s.get("isPending")),
            "last_downloaded": s.get("lastDownloaded"),
        }
        for s in (gsc_sitemaps or [])
        if int(s.get("errors") or 0) > 0 or int(s.get("warnings") or 0) > 0
    ]
    if gsc_bad_sitemaps:
        checks.append(AuditCheck(rule_id="sitemap.gsc_errors", url=home_url, status="FAIL",
                                 observed=gsc_bad_sitemaps, expected="0 sitemap báo lỗi trong GSC"))
        issues.append(TechAuditIssue(
            url=home_url, severity="HIGH", category="INDEXABILITY", rule_id="sitemap.gsc_errors", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "sitemap.gsc_errors", home_url),
            check_status="FAIL", confidence="HIGH",
            detail=f"Google Search Console đang tồn đọng {len(gsc_bad_sitemaps)} sitemap báo lỗi/cảnh báo.",
            recommendation="Vào GSC -> Sitemaps, xóa (Remove) các sitemap cũ/404/lỗi và chỉ giữ duy nhất `sitemap_index.xml` sạch.",
            observed_value=gsc_bad_sitemaps, expected_value=0,
        ))

    # 3. GSC Traffic Bleed: URLs with real GSC impressions/clicks that currently return 404/410/5xx!
    gsc_404_urls: list[dict] = []
    prefix_groups: dict[str, dict] = defaultdict(lambda: {"count": 0, "impressions": 0.0, "clicks": 0.0, "samples": []})
    for p in pages:
        if p.fetch_status != "FETCHED":
            continue
        code = int(p.metadata.get("status_code") or 0)
        if code not in (404, 410) and code < 500:
            continue
        gsc = (p.metadata.get("source_metrics") or {}).get("gsc") or {}
        imp = float(gsc.get("impressions") or 0)
        clk = float(gsc.get("clicks") or 0)
        if imp > 0 or clk > 0:
            gsc_404_urls.append({"url": p.url, "status_code": code, "impressions": imp, "clicks": clk})
            segs = [s for s in urlsplit(p.url).path.split("/") if s]
            prefix = "/" + "/".join(segs[:2]) + "/*" if len(segs) >= 2 else "/" + (segs[0] if segs else "")
            g = prefix_groups[prefix]
            g["count"] += 1
            g["impressions"] += imp
            g["clicks"] += clk
            if len(g["samples"]) < 5:
                g["samples"].append(p.url)

    gsc_404_urls.sort(key=lambda x: (-x["impressions"], -x["clicks"]))
    gsc_404_total_imp = sum(x["impressions"] for x in gsc_404_urls)
    gsc_404_total_clk = sum(x["clicks"] for x in gsc_404_urls)
    gsc_404_patterns = sorted(
        [{"pattern": k, **v} for k, v in prefix_groups.items()],
        key=lambda x: (-x["impressions"], -x["count"]),
    )[:15]

    if gsc_404_urls:
        sev = "CRITICAL" if (gsc_404_total_imp >= 1000 or gsc_404_total_clk >= 20 or len(gsc_404_urls) >= 15) else "HIGH"
        checks.append(AuditCheck(rule_id="gsc.traffic_404_bleed", url=home_url, status="FAIL",
                                 observed={"url_count": len(gsc_404_urls), "impressions": gsc_404_total_imp, "clicks": gsc_404_total_clk},
                                 expected="0 URL có hiển thị/click trên Google trả về 404/5xx"))
        issues.append(TechAuditIssue(
            url=home_url, severity=sev, category="HTTP_ERROR", rule_id="gsc.traffic_404_bleed", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "gsc.traffic_404_bleed", home_url),
            check_status="FAIL", confidence="HIGH",
            detail=f"Phát hiện {len(gsc_404_urls)} URL vẫn đang nhận {int(gsc_404_total_imp):,} lượt hiển thị & {int(gsc_404_total_clk):,} click từ Google nhưng hiện trả lỗi 404/5xx!",
            recommendation="Thiết lập quy tắc Redirect 301 (hoặc Regex 301 theo mẫu đường dẫn trong bằng chứng) về URL tương đương còn sống để chặn chảy máu traffic.",
            observed_value={"patterns": gsc_404_patterns, "top_urls": gsc_404_urls[:25]}, expected_value=0,
        ))

    extra_recon = {
        "raw_locs_total": raw_locs_total,
        "unique_locs_total": unique_locs_total,
        "duplicate_locs_count": duplicate_count,
        "duplicate_locs_samples": duplicate_locs[:25],
        "child_sitemaps": child_sitemaps,
        "gsc_sitemaps": gsc_sitemaps or [],
        "gsc_bad_sitemaps": gsc_bad_sitemaps,
        "gsc_404_bleed": {
            "url_count": len(gsc_404_urls),
            "total_impressions": gsc_404_total_imp,
            "total_clicks": gsc_404_total_clk,
            "patterns": gsc_404_patterns,
            "top_urls": gsc_404_urls[:50],
        },
    }
    return extra_recon, issues, checks


_NON_CONTENT_WP_QUERY_KEYS = frozenset({
    "elementor-preview",
    "preview",
    "preview_id",
    "et_pb_preview",
    "fl_builder",
    "bricks",
})


def _is_non_content_wp_page(page: AuditPage) -> bool:
    wp_meta = (page.metadata.get("source_metrics") or {}).get("wordpress") or {}
    wp_type = str(wp_meta.get("type") or "").strip()
    if wp_type and is_non_content_wp_type(wp_type):
        return True
    query = urlsplit(page.url).query
    if query:
        for param in parse_qs(query, keep_blank_values=True):
            key = param.strip().lower()
            if is_non_content_wp_type(key) or key in _NON_CONTENT_WP_QUERY_KEYS:
                return True
    return False


def _wp_sitemap_candidate_state(page: AuditPage) -> str:
    """Classify a published WP content URL relative to the XML sitemap.

    Returns one of:
    - "IN_SITEMAP": already present in XML sitemap.
    - "EXCLUDED": legitimately excluded (noindex, robots blocked, non-200, redirect, non-self canonical, excluded rule).
    - "CONFIRMED_MISSING": fetched 200 indexable self-canonical HTML page confirmed absent from XML sitemap.
    - "UNVERIFIED_MISSING": absent from XML sitemap, but HTML was not fetched so noindex/redirect/canonical is unknown.
    """
    if "sitemap" in page.sources:
        return "IN_SITEMAP"
    if page.expected_indexation == "exclude" or page.fetch_status == "BLOCKED":
        return "EXCLUDED"
    meta = page.metadata
    if "noindex" in robot_directives(meta):
        return "EXCLUDED"
    if page.fetch_status != "FETCHED":
        return "UNVERIFIED_MISSING"
    if int(meta.get("status_code") or 0) != 200 or not meta.get("is_html", True):
        return "EXCLUDED"
    if meta.get("redirect_hops"):
        return "EXCLUDED"
    final_url = meta.get("final_url")
    if final_url and url_key(final_url) != url_key(page.url):
        return "EXCLUDED"
    canonicals = meta.get("canonicals") or ([meta["canonical"]] if meta.get("canonical") else [])
    if canonicals:
        effective_url = final_url or page.url
        canonical_target = url_key(urljoin(effective_url, str(canonicals[0])))
        if canonical_target != url_key(effective_url):
            return "EXCLUDED"
    return "CONFIRMED_MISSING"


def _is_indexable_wp_sitemap_candidate(page: AuditPage) -> bool:
    return _wp_sitemap_candidate_state(page) == "CONFIRMED_MISSING"


def _minimal_metadata_from_response(response: dict, domain: str | None = None) -> dict:
    """Lightweight HTML parser for sitemap-candidate verification when runner's full metadata_from_response isn't passed."""
    from bs4 import BeautifulSoup

    headers = response.get("headers", {})
    text = response.get("text", "")
    content_type = headers.get("content-type", "").lower()
    is_html = "html" in content_type or (not content_type and bool(text.lstrip().startswith("<")))
    metadata = {k: v for k, v in response.items() if k != "text"}
    metadata["is_html"] = is_html
    metadata["x_robots_tag"] = headers.get("x-robots-tag", "")
    if not is_html:
        return metadata
    soup = BeautifulSoup(text, "lxml")
    base_url = response.get("final_url") or response.get("url") or ""
    canonicals: list[str] = []
    for link in soup.find_all("link", href=True):
        if "canonical" in [str(x).lower() for x in (link.get("rel") or [])]:
            try:
                canonicals.append(url_key(urljoin(base_url, str(link["href"]))))
            except ValueError:
                pass
    metadata["canonicals"] = canonicals
    metadata["canonical"] = canonicals[0] if canonicals else None
    robots_tags = [
        {"name": str(m.get("name", "")).lower(), "content": str(m.get("content", ""))}
        for m in soup.find_all("meta", attrs={"name": True})
        if str(m.get("name", "")).lower() in ("robots", "googlebot", "bingbot")
    ]
    metadata["robots_meta"] = robots_tags
    if robots_tags:
        metadata["meta_robots"] = ", ".join(t["content"] for t in robots_tags if t["content"])
    return metadata


def _verify_unfetched_wp_sitemap_candidates(
    wp_pages: list[AuditPage],
    run,
    http,
    *,
    max_verify: int = 50,
    metadata_parser=None,
    stopped=None,
    heartbeat=None,
    on_page_verified=None,
) -> None:
    """Fetch QUEUED WP URLs suspected missing from sitemap so noindex/redirect/canonical pages are not falsely flagged."""
    if http is None:
        return
    parse_meta = metadata_parser or _minimal_metadata_from_response
    unfetched = [
        p for p in wp_pages
        if "sitemap" not in p.sources
        and p.expected_indexation != "exclude"
        and p.fetch_status == "QUEUED"
        and "noindex" not in robot_directives(p.metadata)
    ]
    robots_map = getattr(run, "robots", None) or {}
    for page in unfetched[:max_verify]:
        if stopped and stopped():
            break
        parsed = urlsplit(page.url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        rob = robots_map.get(origin)
        if rob and (rob.get("status") != "AVAILABLE" or not robots_allowed(rob.get("text", ""), page.url)):
            page.fetch_status = "BLOCKED"
            blocked_meta = {"error": "ROBOTS_DISALLOW" if rob.get("status") == "AVAILABLE" else "ROBOTS_UNAVAILABLE", "status_code": 0}
            existing_sm = page.metadata.get("source_metrics")
            page.metadata = {**blocked_meta, **({"source_metrics": existing_sm} if existing_sm is not None else {})}
            if on_page_verified:
                on_page_verified(page.url, "BLOCKED", blocked_meta)
            continue
        try:
            resp = http.get(page.url, robots=robots_map)
            code = int(resp.get("status_code") or 0)
            if code not in (0, 429):
                fetched_meta = parse_meta(resp, domain=run.domain)
                existing_sm = page.metadata.get("source_metrics")
                page.metadata = {**fetched_meta, **({"source_metrics": existing_sm} if existing_sm is not None else {})}
                page.fetch_status = "FETCHED"
                if on_page_verified:
                    on_page_verified(page.url, "FETCHED", fetched_meta)
            if heartbeat:
                heartbeat()
            if code == 429:
                break
        except Exception:
            continue


def run_wp_forensics(
    runtime,
    pages: list[AuditPage],
    run,
    http=None,
    stopped=None,
    heartbeat=None,
    on_page_verified=None,
    metadata_parser=None,
):
    """Read-only WordPress backend reconciliation & Site Health / Plugin conflict forensics."""
    issues: list[TechAuditIssue] = []
    checks: list[AuditCheck] = []
    home_url = next((p.url for p in pages if "homepage" in p.sources), run.domain)

    # 1. Published in WP REST vs XML Sitemap reconciliation (works from already-collected wordpress_connected source!)
    wp_pages = [
        p for p in pages
        if "wordpress_connected" in p.sources and not _is_non_content_wp_page(p)
    ]
    _verify_unfetched_wp_sitemap_candidates(
        wp_pages, run, http,
        metadata_parser=metadata_parser,
        stopped=stopped,
        heartbeat=heartbeat,
        on_page_verified=on_page_verified,
    )
    wp_in_sitemap: list[AuditPage] = []
    wp_missing_confirmed: list[AuditPage] = []
    wp_missing_unverified: list[AuditPage] = []
    for p in wp_pages:
        state = _wp_sitemap_candidate_state(p)
        if state == "IN_SITEMAP":
            wp_in_sitemap.append(p)
        elif state == "CONFIRMED_MISSING":
            wp_missing_confirmed.append(p)
        elif state == "UNVERIFIED_MISSING":
            wp_missing_unverified.append(p)
    wp_missing_from_sitemap = [p.url for p in wp_missing_confirmed]
    wp_missing_unverified_urls = [p.url for p in wp_missing_unverified]

    wp_backend: dict = {"status": "NOT_CONFIGURED"}
    connected = {c.connector_name: c for c in runtime.project_service.list_project_connectors(runtime.project.id)}
    wp_binding = connected.get("wordpress")
    if run.options.with_wp_forensics and wp_binding and wp_binding.config.get("site_url"):
        try:
            connector = runtime.connector_factory.create("wordpress", project_slug_or_id=runtime.project.id)
            if hasattr(connector, "get_site_forensics") and allowed_url(connector.config.get("site_url", ""), run.domain):
                wp_backend = connector.get_site_forensics()
        except Exception as exc:
            wp_backend = {"status": "ERROR", "error": str(exc)}

    # Analyze WP plugins, site health, settings, users
    plugin_findings: list[str] = []
    active_plugins = wp_backend.get("plugins", {}).get("active", []) if isinstance(wp_backend.get("plugins"), dict) else []
    inactive_plugins = wp_backend.get("plugins", {}).get("inactive", []) if isinstance(wp_backend.get("plugins"), dict) else []
    active_slugs = [str(p.get("plugin") or "").lower() + " " + str(p.get("name") or "").lower() for p in active_plugins]

    redirect_plugins_found = [label for key, label in _REDIRECT_PLUGIN_PATTERNS if any(key in s for s in active_slugs)]
    seo_plugins_found = [
        label for key, label in (
            ("seo-by-rank-math", "Rank Math SEO"),
            ("wordpress-seo", "Yoast SEO"),
            ("all-in-one-seo-pack", "All in One SEO"),
            ("wp-seopress", "SEOPress"),
        ) if any(key in s for s in active_slugs)
    ]
    if len(seo_plugins_found) >= 2:
        plugin_findings.append(f"Chạy song song {len(seo_plugins_found)} plugin SEO: {', '.join(seo_plugins_found)}")
    if len(redirect_plugins_found) >= 2:
        plugin_findings.append(f"Chạy song song {len(redirect_plugins_found)} plugin Redirect: {', '.join(redirect_plugins_found)}")
    has_page_cache_plugin = any(any(k in s for k in _PAGE_CACHE_PLUGIN_PATTERNS) for s in active_slugs)
    redis_inactive = any("redis" in (str(p.get("plugin") or "").lower() + str(p.get("name") or "").lower()) for p in inactive_plugins)
    risky_active = [msg for key, msg in _RISKY_PROD_PLUGINS if any(key in s for s in active_slugs)]

    # Emit WP Forensics findings (per-URL so affected_urls & traffic metrics reflect the actual missing URLs, never home_url)
    for page in wp_in_sitemap:
        checks.append(AuditCheck(
            rule_id="wp.published_missing_sitemap", url=page.url, status="PASS",
            observed={"in_sitemap": True},
            expected="URL Published hợp lệ có mặt trong XML Sitemap",
        ))
    if wp_missing_confirmed:
        sev = "CRITICAL" if len(wp_missing_confirmed) >= 20 else "HIGH"
        for page in wp_missing_confirmed:
            wp_type = ((page.metadata.get("source_metrics") or {}).get("wordpress") or {}).get("type")
            checks.append(AuditCheck(
                rule_id="wp.published_missing_sitemap", url=page.url, status="FAIL",
                observed={"in_sitemap": False, "status_code": page.metadata.get("status_code"), "verified_html": True},
                expected="URL Published hợp lệ có mặt trong XML Sitemap",
            ))
            issues.append(TechAuditIssue(
                url=page.url, severity=sev, category="CMS_INFRASTRUCTURE", rule_id="wp.published_missing_sitemap", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "wp.published_missing_sitemap", page.url),
                check_status="FAIL", confidence="HIGH",
                detail=(
                    f"URL đang Publish trong WP REST API (HTTP 200, indexable, self-canonical) nhưng bị RỚT khỏi XML Sitemap "
                    f"(tổng {len(wp_missing_confirmed)}/{len(wp_pages)} URL Published bị rớt)."
                ),
                recommendation="Xóa cache sitemap, kiểm tra cài đặt bật Page/Post/CPT Sitemap trong Rank Math/Yoast và tắt cache file `*sitemap*.xml`.",
                observed_value={"url": page.url, "status_code": page.metadata.get("status_code"), "wp_type": wp_type, "verified_html": True},
                expected_value="Present in XML Sitemap",
            ))
    if wp_missing_unverified:
        for page in wp_missing_unverified:
            wp_type = ((page.metadata.get("source_metrics") or {}).get("wordpress") or {}).get("type")
            checks.append(AuditCheck(
                rule_id="wp.published_missing_sitemap", url=page.url, status="NEEDS_REVIEW",
                observed={"in_sitemap": False, "fetch_status": page.fetch_status, "verified_html": False},
                expected="URL Published hợp lệ có mặt trong XML Sitemap",
            ))
            issues.append(TechAuditIssue(
                url=page.url, severity="MEDIUM", category="CMS_INFRASTRUCTURE", rule_id="wp.published_missing_sitemap", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "wp.published_missing_sitemap", page.url),
                check_status="NEEDS_REVIEW", confidence="LOW",
                detail=(
                    f"URL đang Publish trong WP REST API và chưa thấy trong XML Sitemap, nhưng chưa thu thập được HTML ({page.fetch_status}) "
                    "để xác minh noindex/redirect/canonical."
                ),
                recommendation="Kiểm tra trực tiếp URL xem có cố ý đặt noindex/redirect hay bị rớt khỏi XML Sitemap; nếu cần index hãy xóa cache sitemap.",
                observed_value={"url": page.url, "fetch_status": page.fetch_status, "wp_type": wp_type, "verified_html": False},
                expected_value="Present in XML Sitemap or explicitly excluded",
            ))

    page_cache_sh = (wp_backend.get("site_health") or {}).get("page_cache") or {}
    if page_cache_sh.get("status") == "critical" or (active_plugins and not has_page_cache_plugin and redis_inactive):
        checks.append(AuditCheck(rule_id="wp.page_cache_disabled", url=home_url, status="FAIL",
                                 observed={"site_health": page_cache_sh, "has_cache_plugin": has_page_cache_plugin, "redis_inactive": redis_inactive},
                                 expected="Page Cache & Object Cache hoạt động"))
        issues.append(TechAuditIssue(
            url=home_url, severity="CRITICAL", category="CMS_INFRASTRUCTURE", rule_id="wp.page_cache_disabled", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "wp.page_cache_disabled", home_url),
            check_status="FAIL", confidence="HIGH",
            detail=f"WordPress Site Health báo Critical bộ nhớ đệm trang ({page_cache_sh.get('label') or 'Chưa có Page Cache'})" + ("; Redis Object Cache đang TẮT." if redis_inactive else "."),
            recommendation="Cài/kích hoạt Page Cache (WP Rocket / LiteSpeed / FlyingPress / FastCGI) và bật Redis Object Cache.",
            observed_value={"page_cache": page_cache_sh, "redis_inactive": redis_inactive}, expected_value="good",
        ))

    if len(redirect_plugins_found) >= 2 or len(seo_plugins_found) >= 2 or risky_active:
        checks.append(AuditCheck(rule_id="wp.plugin_conflicts_or_risk", url=home_url, status="NEEDS_REVIEW",
                                 observed={"seo_plugins": seo_plugins_found, "redirect_plugins": redirect_plugins_found, "risky_plugins": risky_active, "active_count": len(active_plugins)},
                                 expected="Không xung đột plugin SEO/redirect và không bật plugin rủi ro trên production"))
        issues.append(TechAuditIssue(
            url=home_url, severity="HIGH" if (risky_active or len(seo_plugins_found) >= 2) else "MEDIUM", category="CMS_INFRASTRUCTURE",
            rule_id="wp.plugin_conflicts_or_risk", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "wp.plugin_conflicts_or_risk", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail="; ".join(plugin_findings + risky_active),
            recommendation="Gộp về 1 plugin SEO/Redirect duy nhất và gỡ/tắt ngay các plugin quản lý file hoặc công cụ tạm trên Production.",
            observed_value={"seo_plugins": seo_plugins_found, "redirect_plugins": redirect_plugins_found, "risky_plugins": risky_active, "inactive_count": len(inactive_plugins)},
            expected_value="Clean plugin stack",
        ))
    if risky_active:
        checks.append(AuditCheck(rule_id="wp.risky_prod_plugins", url=home_url, status="FAIL",
                                 observed=risky_active, expected="0 plugin rủi ro/công cụ tạm bật trên production"))
        issues.append(TechAuditIssue(
            url=home_url, severity="CRITICAL", category="SECURITY_HYGIENE",
            rule_id="wp.risky_prod_plugins", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "wp.risky_prod_plugins", home_url),
            check_status="FAIL", confidence="HIGH",
            detail=f"Phát hiện {len(risky_active)} plugin rủi ro cao đang bật trên Production: {'; '.join(risky_active)}.",
            recommendation="Tắt và xóa ngay các plugin File Manager / công cụ migrate tạm khỏi môi trường Production.",
            observed_value=risky_active, expected_value="0 risky plugins",
        ))
    elif active_plugins:
        checks.append(AuditCheck(rule_id="wp.risky_prod_plugins", url=home_url, status="PASS", observed=0, expected=0))

    # W06 — Taxonomy / Tag Archive Bloat vs Published Posts
    tag_indexable_pages = [
        p.url for p in pages
        if p.fetch_status == "FETCHED"
        and int((p.metadata or {}).get("status_code") or 0) == 200
        and (p.metadata or {}).get("template_id") == "tag-archive"
        and "noindex" not in robot_directives(p.metadata or {})
        and p.expected_indexation != "exclude"
    ]
    if len(tag_indexable_pages) >= 15 and len(wp_pages) > 0 and len(tag_indexable_pages) >= max(15, int(len(wp_pages) * 0.4)):
        checks.append(AuditCheck(rule_id="wp.taxonomy_bloat", url=home_url, status="NEEDS_REVIEW",
                                 observed={"indexable_tags": len(tag_indexable_pages), "published_posts": len(wp_pages)},
                                 expected="Tag Archive mỏng được noindex hoặc tỷ lệ Tag/Bài hợp lý"))
        issues.append(TechAuditIssue(
            url=home_url, severity="LOW", category="CMS_INFRASTRUCTURE", rule_id="wp.taxonomy_bloat", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "wp.taxonomy_bloat", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"Phát hiện {len(tag_indexable_pages)} trang Tag Archive đang cho phép index (so với {len(wp_pages)} bài Publish) gây phình chỉ mục.",
            recommendation="Đặt 'noindex, follow' cho Tag Archive trong Rank Math/Yoast hoặc xóa các thẻ Tag mỏng chỉ có 1–2 bài.",
            observed_value=tag_indexable_pages[:30], expected_value="Noindex thin tags",
        ))

    if (wp_backend.get("users") or {}).get("public_unauth_exposed"):
        checks.append(AuditCheck(rule_id="wp.users_rest_exposed", url=home_url, status="NEEDS_REVIEW",
                                 observed=wp_backend["users"].get("public_usernames"), expected="Ẩn danh sách username qua REST API công khai"))
        issues.append(TechAuditIssue(
            url=home_url, severity="LOW", category="SECURITY_HYGIENE", rule_id="wp.users_rest_exposed", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "wp.users_rest_exposed", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"`/wp-json/wp/v2/users` đang lộ công khai {len(wp_backend['users'].get('public_usernames') or [])} username tài khoản WordPress.",
            recommendation="Chặn endpoint `/wp-json/wp/v2/users` với khách chưa đăng nhập qua plugin bảo mật hoặc filter REST API.",
            observed_value=wp_backend["users"].get("public_usernames"), expected_value="401/403",
        ))

    dir_sizes = (wp_backend.get("site_health") or {}).get("directory_sizes") or {}
    db_raw = int((dir_sizes.get("database_size") or {}).get("raw") or 0)
    wp_root_raw = int((dir_sizes.get("wordpress_size") or {}).get("raw") or 0)
    uploads_raw = int((dir_sizes.get("uploads_size") or {}).get("raw") or 0)
    if db_raw > 300_000_000 or wp_root_raw > 2_000_000_000 or uploads_raw > 10_000_000_000:
        checks.append(AuditCheck(rule_id="wp.storage_db_bloat", url=home_url, status="NEEDS_REVIEW",
                                 observed=dir_sizes, expected="DB < 300MB, WP root < 2GB, Uploads tối ưu"))
        issues.append(TechAuditIssue(
            url=home_url, severity="MEDIUM", category="CMS_INFRASTRUCTURE", rule_id="wp.storage_db_bloat", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "wp.storage_db_bloat", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"Hạ tầng WordPress phình lớn bất thường (DB: {(dir_sizes.get('database_size') or {}).get('size', 'N/A')}, WP root: {(dir_sizes.get('wordpress_size') or {}).get('size', 'N/A')}, Uploads: {(dir_sizes.get('uploads_size') or {}).get('size', 'N/A')}).",
            recommendation="Dọn file backup/log rác ở thư mục gốc WP, tối ưu bảng Revisions/Transients/Log trong DB và nén thư viện uploads.",
            observed_value=dir_sizes, expected_value="Optimized DB & disk",
        ))

    wp_forensics = {
        **wp_backend,
        "wp_published_count": len(wp_pages),
        "published_missing_from_sitemap_count": len(wp_missing_from_sitemap),
        "published_missing_from_sitemap_samples": wp_missing_from_sitemap[:50],
        "published_missing_unverified_count": len(wp_missing_unverified_urls),
        "published_missing_unverified_samples": wp_missing_unverified_urls[:50],
        "redirect_plugins_found": redirect_plugins_found,
        "has_page_cache_plugin": has_page_cache_plugin,
        "redis_inactive": redis_inactive,
        "risky_active_plugins": risky_active,
        "active_plugins_count": len(active_plugins),
        "inactive_plugins_count": len(inactive_plugins),
    }
    return wp_forensics, issues, checks


def run_entity_and_money_forensics(pages: list[AuditPage], run, llms_txt_info: dict | None = None):
    """Deep Money-Page P0 audit + JSON-LD Entity Misclassification, Duplicate Schema, NAP, Author E-E-A-T, llms.txt quality & deep On-Page."""
    issues: list[TechAuditIssue] = []
    checks: list[AuditCheck] = []
    html_pages = [
        p for p in pages
        if p.fetch_status == "FETCHED"
        and int(p.metadata.get("status_code") or 0) == 200
        and p.metadata.get("is_html", True)
        and not p.metadata.get("redirect_hops")
        and not p.metadata.get("challenge_detected")
    ]
    home_url = next((p.url for p in html_pages if "homepage" in p.sources), run.domain)
    extra_money = list(run.options.money_page_patterns or [])

    money_pages_summary: list[dict] = []
    misclassified_person_org_pages: list[dict] = []
    duplicate_schema_pages: list[dict] = []
    wrong_article_on_money_pages: list[str] = []
    author_counter: Counter[str] = Counter()
    footer_phones: Counter[str] = Counter()
    schema_phones: Counter[str] = Counter()
    same_as_pages = 0
    logo_h1_pages: list[str] = []
    hidden_h1_pages: list[str] = []
    empty_heading_pages: list[str] = []
    heading_skip_pages: list[str] = []
    viewport_blocked_pages: list[str] = []
    missing_og_image_pages: list[str] = []
    outdated_year_pages: list[dict] = []
    unicode_nfd_pages: list[str] = []
    paged_indexable_pages: list[str] = []
    broken_comment_pages: list[str] = []

    for page in html_pages:
        m = page.metadata
        noindex = "noindex" in robot_directives(m)
        excluded = page.expected_indexation == "exclude"
        canonicals = m.get("canonicals") or ([m["canonical"]] if m.get("canonical") else [])
        final_u = m.get("final_url") or page.url
        non_self_canonical = bool(canonicals and canonicals[0] != final_u)
        money = is_money_page(page, extra_money)
        m["is_money_page"] = money

        # Track NAP phones from header/footer
        for ph in m.get("nap_phones") or []:
            footer_phones[ph] += 1

        # Track deep on-page signals on indexable pages
        if not noindex and not excluded and not non_self_canonical:
            if m.get("h1_is_logo_only"):
                logo_h1_pages.append(page.url)
            if m.get("h1_hidden"):
                hidden_h1_pages.append(page.url)
            if int(m.get("empty_headings_count") or 0) > 0:
                empty_heading_pages.append(page.url)
            if m.get("heading_hierarchy_skipped"):
                heading_skip_pages.append(page.url)
            if m.get("viewport_blocks_zoom"):
                viewport_blocked_pages.append(page.url)
            if not m.get("og_image"):
                missing_og_image_pages.append(page.url)
            if m.get("outdated_years"):
                outdated_year_pages.append({"url": page.url, "years": m["outdated_years"], "title": m.get("title", "")})
            if m.get("has_unicode_nfd"):
                unicode_nfd_pages.append(page.url)
            if m.get("template_id") == "paged-archive":
                paged_indexable_pages.append(page.url)
            if int(m.get("broken_html_comments_count") or 0) > 0:
                broken_comment_pages.append(page.url)

        # Money page specific audit scorecard & P0 escalations
        if money and not excluded:
            mp_issues: list[str] = []
            h1_cnt = int(m.get("h1_count") or 0)
            if h1_cnt == 0 or m.get("h1_is_logo_only") or m.get("h1_hidden"):
                mp_issues.append("NO_VISIBLE_H1")
            if not str(m.get("meta_description") or "").strip():
                mp_issues.append("MISSING_META_DESC")
            if non_self_canonical:
                mp_issues.append("NON_SELF_CANONICAL")
            if noindex:
                mp_issues.append("NOINDEX")
            if m.get("viewport_blocks_zoom"):
                mp_issues.append("VIEWPORT_BLOCKS_ZOOM")
            if not m.get("json_ld"):
                mp_issues.append("NO_SCHEMA")
            money_pages_summary.append({
                "url": page.url,
                "title": m.get("title") or "",
                "h1_count": h1_cnt,
                "h1_text": (m.get("h1_texts") or [""])[0][:100],
                "meta_desc_len": len(str(m.get("meta_description") or "")),
                "word_count": int(m.get("word_count") or 0),
                "ttfb_ms": m.get("ttfb_ms"),
                "inbound_count": len(page.inbound_urls),
                "issues": mp_issues,
            })

        # Deep JSON-LD inspection
        nodes = schema_nodes(m)
        type_counts: Counter[str] = Counter()
        page_has_same_as = False
        for node in nodes:
            raw_types = node.get("@type", [])
            types = [raw_types] if isinstance(raw_types, str) else [str(t) for t in raw_types if isinstance(t, str)]
            for t in types:
                type_counts[t] += 1
            node_id = str(node.get("@id") or "")
            org_name = str(node.get("name") or "").strip()

            # Entity misclassification: ["Organization", "Person"] or #person on Organization or admin username as Org name!
            if "Organization" in types and (
                "Person" in types
                or node_id.lower().endswith("#person")
                or (_ADMIN_ORG_NAME_RE.match(org_name) and org_name.lower() not in ("tomec", "btec", "mpv", "fpt"))
            ):
                misclassified_person_org_pages.append({
                    "url": page.url, "types": types, "id": node_id, "name": org_name,
                })

            if node.get("sameAs"):
                page_has_same_as = True
            tel = node.get("telephone")
            if isinstance(tel, str):
                digits = re.sub(r"\D+", "", tel)
                if 8 <= len(digits) <= 12:
                    schema_phones[digits] += 1

            # Author tracking for E-E-A-T concentration
            auth = node.get("author")
            if isinstance(auth, dict) and auth.get("name"):
                author_counter[str(auth["name"]).strip()] += 1
            elif isinstance(auth, str) and auth.strip():
                author_counter[auth.strip()] += 1

        if page_has_same_as:
            same_as_pages += 1

        # Duplicate high-value schema blocks (e.g. 2 Course blocks, 2 FAQPage, 2 Organization)
        dups = {t: c for t, c in type_counts.items() if t in ("Course", "FAQPage", "Organization", "Product", "LocalBusiness", "MedicalClinic") and c >= 2}
        if dups:
            duplicate_schema_pages.append({"url": page.url, "duplicates": dups})

        # Homepage wrongly typed as Article / BlogPosting
        if "homepage" in page.sources and (type_counts["Article"] > 0 or type_counts["BlogPosting"] > 0):
            wrong_article_on_money_pages.append(page.url)

    # Emit Deep Entity / Schema / GEO / Money-Page Findings
    if misclassified_person_org_pages:
        sample_name = misclassified_person_org_pages[0].get("name") or "#person"
        checks.append(AuditCheck(rule_id="schema.entity_misclassified", url=home_url, status="FAIL",
                                 observed={"affected_pages": len(misclassified_person_org_pages), "sample": misclassified_person_org_pages[0]},
                                 expected="Organization / EducationalOrganization / MedicalClinic chuẩn (không phải Person/user admin)"))
        issues.append(TechAuditIssue(
            url=home_url, severity="CRITICAL", category="SCHEMA_ERROR", rule_id="schema.entity_misclassified", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "schema.entity_misclassified", home_url),
            check_status="FAIL", confidence="HIGH",
            detail=f"LỖI THỰC THỂ NGHIÊM TRỌNG: {len(misclassified_person_org_pages)} trang khai báo sai Organization thành Person (`#person` / tên `{sample_name}`) trong JSON-LD!",
            recommendation="Vào Rank Math/Yoast -> Local SEO, chuyển loại thực thể từ Person sang Organization (hoặc CollegeOrUniversity / MedicalClinic) với tên thương hiệu, logo chính thức và sameAs.",
            observed_value=misclassified_person_org_pages[:15], expected_value="Organization entity",
        ))

    if duplicate_schema_pages:
        checks.append(AuditCheck(rule_id="schema.duplicate_blocks", url=home_url, status="FAIL",
                                 observed=duplicate_schema_pages[:15], expected="Mỗi loại Schema chính chỉ xuất 1 block duy nhất"))
        issues.append(TechAuditIssue(
            url=duplicate_schema_pages[0]["url"], severity="HIGH", category="SCHEMA_ERROR", rule_id="schema.duplicate_blocks", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "schema.duplicate_blocks", duplicate_schema_pages[0]["url"]),
            check_status="FAIL", confidence="HIGH",
            detail=f"{len(duplicate_schema_pages)} trang xuất trùng nhiều block Schema cùng loại (VD: 2 block Course/FAQPage/Organization) gây xung đột Rich Results.",
            recommendation="Hợp nhất thành 1 block JSON-LD chuẩn duy nhất (gỡ block thủ công trùng với plugin SEO).",
            observed_value=duplicate_schema_pages[:15], expected_value="1 block/loại",
        ))

    if wrong_article_on_money_pages:
        checks.append(AuditCheck(rule_id="schema.homepage_article_type", url=home_url, status="NEEDS_REVIEW",
                                 observed=wrong_article_on_money_pages, expected="Trang chủ dùng WebSite + Organization, không dùng Article"))
        issues.append(TechAuditIssue(
            url=home_url, severity="MEDIUM", category="SCHEMA_ERROR", rule_id="schema.homepage_article_type", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "schema.homepage_article_type", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail="Trang chủ đang gắn nhầm Schema `@type: Article/BlogPosting`.",
            recommendation="Chuyển Schema Trang chủ sang `WebSite` + `Organization` (hoặc chuyên ngành tương ứng) thay vì `Article`.",
            observed_value=wrong_article_on_money_pages, expected_value="Organization + WebSite",
        ))

    # NAP phone mismatch between Footer/Header and Schema
    nap_conflict = False
    if footer_phones and schema_phones:
        top_footer_phones = {p for p, c in footer_phones.most_common(3) if c >= max(2, int(len(html_pages) * 0.2))}
        top_schema_phones = set(schema_phones.keys())
        if top_footer_phones and top_schema_phones and not (top_footer_phones & top_schema_phones):
            nap_conflict = True
            checks.append(AuditCheck(rule_id="geo.nap_phone_mismatch", url=home_url, status="NEEDS_REVIEW",
                                     observed={"footer_phones": sorted(top_footer_phones), "schema_phones": sorted(top_schema_phones)},
                                     expected="Hotline Footer nhất quán với Schema & trang Liên hệ"))
            issues.append(TechAuditIssue(
                url=home_url, severity="HIGH", category="GEO_READINESS", rule_id="geo.nap_phone_mismatch", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "geo.nap_phone_mismatch", home_url),
                check_status="NEEDS_REVIEW", confidence="HIGH",
                detail=f"Xung đột NAP (Hotline): Footer hiển thị `{', '.join(sorted(top_footer_phones))}` nhưng Schema JSON-LD khai báo `{', '.join(sorted(top_schema_phones))}`.",
                recommendation="Đồng bộ 1 số hotline/địa chỉ chính thức duy nhất giữa Header/Footer, trang Liên hệ, JSON-LD và Google Business Profile.",
                observed_value={"footer_phones": dict(footer_phones.most_common(5)), "schema_phones": dict(schema_phones.most_common(5))},
                expected_value="Consistent NAP",
            ))

    # Author Concentration (E-E-A-T generic/admin author dominance)
    total_authored = sum(author_counter.values())
    generic_authored = sum(c for name, c in author_counter.items() if _GENERIC_AUTHOR_RE.match(name))
    generic_author_pct = round(100.0 * generic_authored / total_authored, 1) if total_authored else None
    if total_authored >= 5 and generic_author_pct is not None and generic_author_pct >= 60.0:
        checks.append(AuditCheck(rule_id="geo.generic_author_dominance", url=home_url, status="NEEDS_REVIEW",
                                 observed={"generic_pct": generic_author_pct, "top_authors": author_counter.most_common(5)},
                                 expected="Tác giả thật có chuyên môn, tiểu sử & sameAs"))
        issues.append(TechAuditIssue(
            url=home_url, severity="MEDIUM", category="GEO_READINESS", rule_id="geo.generic_author_dominance", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "geo.generic_author_dominance", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"{generic_author_pct}% bài viết ({generic_authored}/{total_authored}) đứng tên tài khoản chung/mã nhân viên ({', '.join(k for k, _ in author_counter.most_common(3))}), làm yếu tín hiệu E-E-A-T.",
            recommendation="Chuẩn hóa Display Name sang tên thật/chức danh chuyên gia, điền Author Bio và gắn Person Schema + sameAs.",
            observed_value=dict(author_counter.most_common(10)), expected_value="Named expert authors",
        ))

    # /llms.txt Content Quality Check (raw JS pollution)
    llms_quality: dict = {"status": (llms_txt_info or {}).get("status", "NOT_CHECKED"), "js_polluted": False}
    llms_excerpt = str((llms_txt_info or {}).get("text_excerpt") or "")
    if llms_excerpt:
        js_markers = [m for m in ("window.", "function(", "if(window", "<script", "var option_") if m in llms_excerpt]
        if js_markers:
            llms_quality["js_polluted"] = True
            llms_quality["js_markers"] = js_markers
            checks.append(AuditCheck(rule_id="geo.llms_txt_polluted", url=str((llms_txt_info or {}).get("url") or home_url), status="NEEDS_REVIEW",
                                     observed=js_markers, expected="/llms.txt Markdown sạch không lẫn mã JS"))
            issues.append(TechAuditIssue(
                url=str((llms_txt_info or {}).get("url") or home_url), severity="MEDIUM", category="GEO_READINESS",
                rule_id="geo.llms_txt_polluted", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "geo.llms_txt_polluted", home_url),
                check_status="NEEDS_REVIEW", confidence="HIGH",
                detail=f"File `/llms.txt` đang bị ô nhiễm mã JavaScript thô ({', '.join(js_markers)}) do plugin tự xuất nội dung shortcode/widget.",
                recommendation="Tắt auto-generate cho trang chứa shortcode/flipbook hoặc xuất bản file `/llms.txt` tĩnh dạng Markdown sạch.",
                observed_value=js_markers, expected_value="Clean Markdown",
            ))

    # Sitewide Logo-H1 / Viewport Zoom Lock / Money Page Missing H1
    if logo_h1_pages:
        pct = round(100.0 * len(logo_h1_pages) / max(1, len(html_pages)), 1)
        checks.append(AuditCheck(rule_id="onpage.h1_logo_wrapped", url=home_url, status="FAIL" if pct >= 30 else "NEEDS_REVIEW",
                                 observed={"count": len(logo_h1_pages), "pct": pct}, expected="Logo bọc bằng <div>/<span>, không bọc <h1>"))
        issues.append(TechAuditIssue(
            url=home_url, severity="CRITICAL" if pct >= 50 else "HIGH", category="ONPAGE_TECH",
            rule_id="onpage.h1_logo_wrapped", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "onpage.h1_logo_wrapped", home_url),
            check_status="FAIL" if pct >= 30 else "NEEDS_REVIEW", confidence="HIGH",
            detail=f"LỖI THEME: {len(logo_h1_pages)}/{len(html_pages)} trang ({pct}%) bọc logo header trong thẻ `<h1>` rỗng chữ (gây Multiple H1 toàn site & Trang chủ mất H1 thực).",
            recommendation="Đổi thẻ `<h1>` bọc logo trong `header.php` sang `<div>`/`<span>`, giữ đúng 1 thẻ `<h1>` tiêu đề chính có nghĩa trên mỗi trang.",
            observed_value=logo_h1_pages[:20], expected_value=0,
        ))

    if viewport_blocked_pages:
        checks.append(AuditCheck(rule_id="onpage.viewport_zoom_blocked", url=home_url, status="FAIL",
                                 observed=len(viewport_blocked_pages), expected="Viewport cho phép pinch-to-zoom"))
        issues.append(TechAuditIssue(
            url=home_url, severity="HIGH", category="ONPAGE_TECH", rule_id="onpage.viewport_zoom_blocked", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "onpage.viewport_zoom_blocked", home_url),
            check_status="FAIL", confidence="HIGH",
            detail=f"{len(viewport_blocked_pages)} trang đặt `user-scalable=0` hoặc `maximum-scale=1` trong `<meta name=\"viewport\">` (khóa zoom trên Mobile, lỗi Accessibility/UX).",
            recommendation="Sửa trong `header.php` thành `<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">`.",
            observed_value=viewport_blocked_pages[:20], expected_value="width=device-width, initial-scale=1",
        ))

    mp_no_h1 = [mp["url"] for mp in money_pages_summary if "NO_VISIBLE_H1" in mp["issues"]]
    if mp_no_h1 and not logo_h1_pages and len(html_pages) > 1:
        checks.append(AuditCheck(rule_id="onpage.money_page_missing_h1", url=mp_no_h1[0], status="FAIL",
                                 observed=mp_no_h1, expected="100% Money Pages có 1 thẻ H1 hiển thị rõ"))
        issues.append(TechAuditIssue(
            url=mp_no_h1[0], severity="CRITICAL", category="ONPAGE_TECH", rule_id="onpage.money_page_missing_h1", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "onpage.money_page_missing_h1", mp_no_h1[0]),
            check_status="FAIL", confidence="HIGH",
            detail=f"{len(mp_no_h1)} trang trọng điểm (Money Pages) thiếu thẻ `<h1>` hiển thị hoặc dùng H1 ẩn 1px.",
            recommendation="Bổ sung đúng 1 thẻ `<h1>` hiển thị chứa từ khóa chính trên Trang chủ và toàn bộ các trang Dịch vụ/Ngành/Tuyển sinh.",
            observed_value=mp_no_h1[:20], expected_value="1 visible H1",
        ))

    if len(paged_indexable_pages) >= 5:
        checks.append(AuditCheck(rule_id="onpage.pagination_bloat", url=home_url, status="NEEDS_REVIEW",
                                 observed=len(paged_indexable_pages), expected="Phân trang /page/2+ được noindex hoặc tối ưu"))
        issues.append(TechAuditIssue(
            url=home_url, severity="MEDIUM", category="INDEXABILITY", rule_id="onpage.pagination_bloat", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "onpage.pagination_bloat", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"Có {len(paged_indexable_pages)} trang phân trang `/page/N/` đang ở trạng thái indexable (gây loãng chỉ mục, trùng Title và đẩy sâu click depth).",
            recommendation="Tăng `posts_per_page` lên 12–18, thêm số trang vào Title hoặc đặt `noindex, follow` cho `/page/2+`.",
            observed_value=paged_indexable_pages[:20], expected_value=0,
        ))

    if outdated_year_pages:
        checks.append(AuditCheck(rule_id="onpage.outdated_years", url=home_url, status="NEEDS_REVIEW",
                                 observed=len(outdated_year_pages), expected="Trang evergreen cập nhật năm hiện hành"))
        issues.append(TechAuditIssue(
            url=home_url, severity="LOW", category="ONPAGE_TECH", rule_id="onpage.outdated_years", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "onpage.outdated_years", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"{len(outdated_year_pages)} trang vẫn chứa năm cũ (2018–2025) trong Title/H1/URL.",
            recommendation="Rà soát các bài evergreen (tuyển sinh, học phí, bảng giá, hướng dẫn) để cập nhật nội dung/Title mới hoặc hợp nhất sang URL không gắn năm.",
            observed_value=outdated_year_pages[:20], expected_value="Current year / evergreen",
        ))

    if unicode_nfd_pages:
        checks.append(AuditCheck(rule_id="onpage.unicode_nfd", url=home_url, status="NEEDS_REVIEW",
                                 observed=len(unicode_nfd_pages), expected="Chuẩn Unicode dựng sẵn (NFC)"))
        issues.append(TechAuditIssue(
            url=home_url, severity="LOW", category="ONPAGE_TECH", rule_id="onpage.unicode_nfd", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "onpage.unicode_nfd", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"{len(unicode_nfd_pages)} trang chứa tiếng Việt bảng mã Unicode tổ hợp (NFD) trong Title/H1.",
            recommendation="Chuẩn hóa chuỗi tiêu đề/heading trong theme & bài viết về Unicode dựng sẵn (NFC).",
            observed_value=unicode_nfd_pages[:20], expected_value="NFC",
        ))

    entity_forensics = {
        "money_pages_count": len(money_pages_summary),
        "money_pages_with_issues": sum(1 for mp in money_pages_summary if mp["issues"]),
        "money_pages": money_pages_summary[:50],
        "misclassified_person_org_count": len(misclassified_person_org_pages),
        "misclassified_person_org_samples": misclassified_person_org_pages[:20],
        "duplicate_schema_count": len(duplicate_schema_pages),
        "duplicate_schema_samples": duplicate_schema_pages[:20],
        "wrong_article_on_money_pages": wrong_article_on_money_pages,
        "same_as_pages_count": same_as_pages,
        "same_as_coverage_pct": round(100.0 * same_as_pages / max(1, len(html_pages)), 1) if html_pages else 0.0,
        "nap_conflict": nap_conflict,
        "footer_phones": dict(footer_phones.most_common(5)),
        "schema_phones": dict(schema_phones.most_common(5)),
        "author_total": total_authored,
        "generic_author_pct": generic_author_pct,
        "top_authors": [{"name": k, "count": v} for k, v in author_counter.most_common(10)],
        "llms_txt_quality": llms_quality,
        "onpage_deep_counts": {
            "logo_h1_pages": len(logo_h1_pages),
            "hidden_h1_pages": len(hidden_h1_pages),
            "empty_heading_pages": len(empty_heading_pages),
            "heading_skip_pages": len(heading_skip_pages),
            "viewport_blocked_pages": len(viewport_blocked_pages),
            "missing_og_image_pages": len(missing_og_image_pages),
            "outdated_year_pages": len(outdated_year_pages),
            "unicode_nfd_pages": len(unicode_nfd_pages),
            "paged_indexable_pages": len(paged_indexable_pages),
            "broken_comment_pages": len(broken_comment_pages),
        },
    }
    return entity_forensics, issues, checks
