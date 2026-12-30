"""Phase 5 Agency Technical SEO & GEO Forensics integration tests (Media, Waterfall, Links, Security, Sitemap/GSC, WP, Entity, Reports & 3 CSVs)."""

from __future__ import annotations

from datetime import date
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx

from src.api.deps import build_container
from src.api.server import create_app
from src.audit.http import AuditHTTP
from src.audit.reports import (
    export_all_pages_csv,
    export_images_csv,
    export_links_csv,
    generate_it_ticket_markdown,
    generate_technical_audit_report,
)
from src.audit.runner import create_run, execute_run
from src.models.audit import AuditOptions
from src.models.project import ProjectConnectorUpsert, ProjectCreate
from src.stages.monitoring_common import MonitoringRuntime

DOMAIN = "https://forensics.example.edu.vn"


def _make_page(
    *,
    title: str,
    body: str,
    canonical: str = "",
    head_extra: str = "",
    json_ld: list[dict] | None = None,
    viewport: str = "width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=0",
    logo_h1: bool = False,
) -> str:
    scripts = "".join(
        f'<script type="application/ld+json">{json.dumps(obj, ensure_ascii=False)}</script>'
        for obj in (json_ld or [])
    )
    logo = '<h1><img src="/uploads/logo.png" alt="logo"></h1>' if logo_h1 else '<div class="logo"><img src="/uploads/logo.png" width="120" height="40" alt="Brand"></div>'
    canon = f'<link rel="canonical" href="{canonical}">' if canonical else ""
    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="{viewport}">
  <title>{title}</title>
  {canon}
  <link rel="stylesheet" href="/assets/main.css">
  <script src="/assets/video.min.js"></script>
  <script src="https://connect.facebook.net/en_US/fbevents.js"></script>
  <script src="https://connect.facebook.net/vi_VN/sdk.js"></script>
  {head_extra}
  {scripts}
</head>
<body>
  <header>
    {logo}
    <nav>
      <a href="/hoc-phi-2/">Học phí</a>
      <a href="https://www.youtube.com/@broken_channel_404/featured" target="_blank">YouTube</a>
      <a href="https://www.facebook.com/officialpage" target="_blank">Facebook</a>
    </nav>
  </header>
  <main>{body}</main>
  <footer>
    <p>Hotline: 0961398466</p>
    <a href="/cdn-cgi/l/email-protection">Email</a>
  </footer>
</body>
</html>"""


def test_phase5_full_agency_forensics_and_deliverables(isolated_env, monkeypatch):
    settings, _db, service = isolated_env
    project = service.create_project(ProjectCreate(name="Forensics Edu", slug="forensics-edu", domain=DOMAIN))
    monkeypatch.setattr("src.audit.http.assert_safe_public_http_url", lambda url, **kw: url)

    # Configure fake connected GSC + WordPress connectors
    service.upsert_connector_config(project.id, "gsc", ProjectConnectorUpsert(config={"site_url": DOMAIN}))
    service.upsert_connector_config(project.id, "wordpress", ProjectConnectorUpsert(config={"site_url": DOMAIN}))

    class FakeGSC:
        def __init__(self):
            self.config = {"site_url": DOMAIN}
            self.cache_ttl_hours = 0
            self.max_attempts = 1
            self.last_query_meta = {"source": "api", "dimensions_available": ["page"], "is_truncated": False}

        def resolve_site_url(self, fallback):
            return DOMAIN

        def get_search_analytics(self, **kw):
            return [
                {"keys": [f"{DOMAIN}/"], "clicks": 300, "impressions": 5000},
                {"keys": [f"{DOMAIN}/tin-tuc/tin-tuc-chung/bai-cu-1/"], "clicks": 45, "impressions": 2400},
                {"keys": [f"{DOMAIN}/tin-tuc/tin-tuc-chung/bai-cu-2/"], "clicks": 12, "impressions": 900},
            ]

        def list_sitemaps(self, site_url):
            return [
                {"path": f"{DOMAIN}/sitemap_index.xml", "errors": 0, "warnings": 0},
                {"path": f"{DOMAIN}/post_tag-sitemap.xml", "errors": 1, "warnings": 0},
            ]

    class FakeWP:
        def __init__(self):
            self.config = {"site_url": DOMAIN}
            self.cache_ttl_hours = 0
            self.max_attempts = 1

        def get_audit_urls(self, max_rows=20000):
            return {
                "rows": [
                    {"url": f"{DOMAIN}/", "type": "page"},
                    {"url": f"{DOMAIN}/nganh-hoc/ky-thuat-phan-mem/", "type": "nganh-hoc"},
                    {"url": f"{DOMAIN}/bai-viet-bi-rot-sitemap/", "type": "post"},
                ],
                "source": "api",
                "errors": [],
                "is_truncated": False,
            }

        def get_site_forensics(self):
            return {
                "status": "AVAILABLE",
                "site_url": DOMAIN,
                "settings": {"timezone": "", "posts_per_page": 4, "email": "old@agency.vn"},
                "plugins": {
                    "active": [
                        {"plugin": "seo-by-rank-math/rank-math.php", "name": "Rank Math SEO", "status": "active"},
                        {"plugin": "redirection/redirection.php", "name": "Redirection", "status": "active"},
                        {"plugin": "filester/ninja-file-manager.php", "name": "Filester", "status": "active"},
                    ],
                    "inactive": [
                        {"plugin": "redis-cache/redis-cache.php", "name": "Redis Object Cache", "status": "inactive"},
                    ],
                    "access": "AVAILABLE",
                },
                "site_health": {
                    "access": "AVAILABLE",
                    "directory_sizes": {
                        "database_size": {"size": "871.69 MB", "raw": 914_000_000},
                        "uploads_size": {"size": "39.24 GB", "raw": 42_130_000_000},
                        "wordpress_size": {"size": "22.17 GB", "raw": 23_800_000_000},
                    },
                    "page_cache": {"status": "critical", "label": "Page cache is not detected"},
                    "background_updates": {"status": "good", "label": "OK"},
                },
                "users": {"count": 2, "items": [], "public_unauth_exposed": True, "public_usernames": ["admin", "thubt14"]},
                "categories": {"count": 5, "empty_or_thin": [{"name": "Empty", "slug": "empty", "count": 0, "link": f"{DOMAIN}/cat/empty/"}]},
                "media_total": 19217,
                "errors": [],
            }

    class FakeFactory:
        def create(self, name, **kw):
            if name == "gsc":
                return FakeGSC()
            if name == "wordpress":
                return FakeWP()
            raise ValueError(name)

    # Misclassified Organization ("Duongnv" / #person) + NAP mismatch + duplicate Course + generic authors
    bad_org = {"@type": ["Organization", "Person"], "@id": f"{DOMAIN}/#person", "name": "Duongnv", "telephone": "0967206798"}
    course_a = {"@type": "Course", "name": "Kỹ thuật phần mềm"}
    course_b = {"@type": "Course", "name": "Kỹ thuật phần mềm duplicate"}
    art_generic = {"@type": "Article", "headline": "Bài viết 2024", "author": {"@type": "Person", "name": "thubt14"}, "datePublished": "2024-01-10"}

    pages_html = {
        "/": _make_page(
            title="Trang chủ Tuyển sinh 2024",
            canonical=f"{DOMAIN}/",
            logo_h1=True,
            json_ld=[{"@graph": [bad_org, art_generic]}],
            body="""
                <img src="/uploads/hero-big.png" loading="lazy" alt="IMG_8484.jpg">
                <img src="https://scontent.fbcdn.net/expired.jpg" alt="">
                <p>Nội dung trang chủ đủ dài để không bị coi là nội dung mỏng trong bài kiểm tra toàn diện Technical SEO và GEO cho hệ thống đại học cao đẳng quốc tế tại Việt Nam năm nay.</p>
                <a href="/nganh-hoc/ky-thuat-phan-mem/">Ngành KTPM</a>
                <a href="/bai-viet-1/?utm_source=banner">Xem thêm</a>
                <a href="http://forensics.example.edu.vn/bai-viet-2/" rel="nofollow">Bài 2</a>
                <a href="/bai-viet-3/">Bài 3</a>
                <a href="/bai-viet-4/">Bài 4</a>
                <a href="/bai-viet-5/">Bài 5</a>
            """,
        ),
        "/nganh-hoc/ky-thuat-phan-mem/": _make_page(
            title="Ngành Kỹ thuật phần mềm",
            canonical=f"{DOMAIN}/nganh-hoc/ky-thuat-phan-mem/",
            logo_h1=True,
            json_ld=[{"@graph": [bad_org, course_a, course_b]}],
            body="<p>Chương trình đào tạo Kỹ thuật phần mềm chuẩn quốc tế với đầy đủ thông tin học phần, thời gian đào tạo hai năm và cơ hội nghề nghiệp rộng mở.</p>",
        ),
        "/hoc-phi/": _make_page(
            title="Học phí chính thức",
            canonical=f"{DOMAIN}/hoc-phi/",
            logo_h1=True,
            json_ld=[{"@graph": [bad_org]}],
            body="<p>Thông tin học phí minh bạch cho từng học kỳ tại tất cả các cơ sở đào tạo trên toàn quốc.</p>",
        ),
        "/bai-viet-bi-rot-sitemap/": _make_page(
            title="Bài viết mới xuất bản nhưng bị rớt khỏi XML Sitemap",
            canonical=f"{DOMAIN}/bai-viet-bi-rot-sitemap/",
            logo_h1=True,
            json_ld=[{"@graph": [bad_org, art_generic]}],
            body="<p>Bài viết mới xuất bản hoàn toàn hợp lệ trả HTTP 200 nhưng bị đẩy rớt khỏi XML Sitemap do lỗi cache trùng lặp của Rank Math.</p>",
        ),
    }
    for i in range(1, 6):
        pages_html[f"/bai-viet-{i}/"] = _make_page(
            title=f"Bài viết hướng nghiệp số {i}",
            canonical=f"{DOMAIN}/bai-viet-{i}/",
            logo_h1=True,
            json_ld=[{"@graph": [bad_org, art_generic]}],
            body=f"<p>Nội dung bài viết số {i} phân tích sâu về chọn ngành học, lộ trình nghề nghiệp và kinh nghiệm thực tế của sinh viên khóa trước trong ngành công nghệ.</p>",
        )

    sitemap_index = f"""<?xml version="1.0" encoding="UTF-8"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>{DOMAIN}/post-sitemap1.xml</loc></sitemap>
      <sitemap><loc>{DOMAIN}/post-sitemap2.xml</loc></sitemap>
    </sitemapindex>"""
    # Duplicate /bai-viet-1/ across BOTH child sitemaps!
    sm1 = f"""<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>{DOMAIN}/</loc></url>
      <url><loc>{DOMAIN}/nganh-hoc/ky-thuat-phan-mem/</loc></url>
      <url><loc>{DOMAIN}/bai-viet-1/</loc></url>
      <url><loc>{DOMAIN}/bai-viet-2/</loc></url>
    </urlset>"""
    sm2 = f"""<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>{DOMAIN}/bai-viet-1/</loc></url>
      <url><loc>{DOMAIN}/bai-viet-3/</loc></url>
      <url><loc>{DOMAIN}/bai-viet-4/</loc></url>
      <url><loc>{DOMAIN}/bai-viet-5/</loc></url>
    </urlset>"""

    def handler(request: httpx.Request):
        u = str(request.url)
        host = request.url.host
        path = request.url.raw_path.decode()
        # External resources & links
        if host == "www.youtube.com":
            return httpx.Response(404, text="Not Found")
        if host == "www.facebook.com":
            return httpx.Response(400, text="Bot block")
        if host == "scontent.fbcdn.net":
            return httpx.Response(403, text="Expired CDN")
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n", headers={"content-type": "text/plain"})
        if path == "/sitemap_index.xml":
            return httpx.Response(200, text=sitemap_index, headers={"content-type": "application/xml"})
        if path == "/post-sitemap1.xml":
            return httpx.Response(200, text=sm1, headers={"content-type": "application/xml"})
        if path == "/post-sitemap2.xml":
            return httpx.Response(200, text=sm2, headers={"content-type": "application/xml"})
        if path == "/llms.txt":
            return httpx.Response(200, text="# Site\nwindow.option_df_123 = {}; if(window.DFLIP){}", headers={"content-type": "text/plain"})
        if path == "/hoc-phi-2/":
            return httpx.Response(301, headers={"location": f"{DOMAIN}/hoc-phi/"})
        if path == "/uploads/hero-big.png":
            return httpx.Response(200, content=b"x" * 100, headers={"content-type": "image/png", "content-length": str(1_400_000)})
        if path == "/uploads/logo.png":
            return httpx.Response(200, content=b"x" * 100, headers={"content-type": "image/png", "content-length": str(25_000)})
        if path == "/assets/main.css":
            return httpx.Response(200, text="body{}", headers={"content-type": "text/css", "content-length": "55000", "cache-control": "max-age=300"})
        if path == "/assets/video.min.js":
            return httpx.Response(200, text="console.log(1)", headers={"content-type": "application/javascript", "content-length": "1080000"})
        if path == "/xmlrpc.php":
            return httpx.Response(405, text="XML-RPC server accepts POST requests only.", headers={"content-type": "text/plain"})
        if path.startswith("/?s="):
            return httpx.Response(500, text="PHP Fatal Error", headers={"content-type": "text/html"})
        if path == "/feed/":
            return httpx.Response(200, text="<rss></rss>", headers={"content-type": "application/xml"})
        if path in pages_html:
            return httpx.Response(
                200,
                text=pages_html[path],
                headers={
                    "content-type": "text/html; charset=utf-8",
                    "cf-cache-status": "DYNAMIC",
                    "permissions-policy": "camera=self; microphone=self",
                    "expect-ct": "max-age=86400",
                },
            )
        # Missing pages (including GSC 404 traffic bleed URLs and 404 probe)
        return httpx.Response(404, text="<html><body>404 Not Found</body></html>", headers={"content-type": "text/html"})

    factory = lambda domain, delay: AuditHTTP(domain, 0, transport=httpx.MockTransport(handler))
    runtime = MonitoringRuntime(
        settings=settings, project=project, project_service=service,
        ai_router=None, connector_factory=FakeFactory(),
    )
    opts = AuditOptions(
        max_urls=50, request_delay_seconds=0, with_render=False, with_inspection=False,
        with_media_audit=True, with_asset_waterfall=True, with_external_links_audit=True,
        with_wp_forensics=True, with_security_hygiene=True,
    )
    run = create_run(runtime, opts, date(2026, 12, 27))
    artifact = execute_run(runtime, run.run_id, http_factory=factory)
    assert artifact is not None

    rule_ids = {i.rule_id for i in artifact.issues}

    # 1. Media & Image Deep Audit
    assert artifact.media_audit["over_1mb_count"] >= 1
    assert artifact.media_audit["real_webp_pct"] == 0.0
    assert artifact.media_audit["hotlink_broken_count"] >= 1
    assert artifact.media_audit["lcp_lazy_pages_count"] >= 1
    assert "media.broken_images" in rule_ids
    assert "media.heavy_images" in rule_ids
    assert "media.lcp_lazy_loaded" in rule_ids

    # 2. Live Asset Waterfall & Frontend Perf
    assert len(artifact.asset_waterfall["templates"]) >= 2
    assert artifact.asset_waterfall["sitewide"]["cf_dynamic_pct"] == 100.0
    assert "Meta Pixel / FB SDK" in artifact.asset_waterfall["sitewide"]["duplicate_trackers"]
    assert "video.min.js" in artifact.asset_waterfall["sitewide"]["heavy_libs"]
    assert "performance.duplicate_tracking" in rule_ids

    # 3. External & Template Link Forensics
    assert artifact.links_forensics["external_broken_real_count"] >= 1
    assert artifact.links_forensics["external_bot_block_count"] >= 1  # Facebook 400 separated from real 404!
    assert len(artifact.links_forensics["template_issue_rows"]) >= 2  # /hoc-phi-2/ 301 + YouTube 404 in header
    assert artifact.links_forensics["internal_utm_total"] >= 1
    assert artifact.links_forensics["internal_nofollow_total"] >= 1
    assert artifact.links_forensics["cf_email_protection_occurrences"] >= 5
    assert "links.sitewide_template_issues" in rule_ids
    assert "links.broken_external" in rule_ids

    # 4. Sitemap Duplicates, GSC Sitemaps & GSC 404 Traffic Bleed
    assert artifact.sitemap_reconciliation["duplicate_locs_count"] == 1
    assert len(artifact.sitemap_reconciliation["gsc_bad_sitemaps"]) == 1
    assert artifact.sitemap_reconciliation["gsc_404_bleed"]["url_count"] == 2
    assert artifact.sitemap_reconciliation["gsc_404_bleed"]["total_impressions"] == 3300.0
    assert "sitemap.duplicate_locs" in rule_ids
    assert "sitemap.gsc_errors" in rule_ids
    assert "gsc.traffic_404_bleed" in rule_ids

    # 5. Security & Crawl Hygiene
    assert artifact.security_hygiene["security_headers"]["permissions_policy_syntax_error"] is True
    assert artifact.security_hygiene["probe_xmlrpc"]["exposed"] is True
    assert artifact.security_hygiene["probe_search"]["status_code"] == 500
    assert "security.xmlrpc_exposed" in rule_ids
    assert "security.permissions_policy_syntax" in rule_ids
    assert "hygiene.internal_search_broken" in rule_ids

    # 6. WordPress Backend Forensics
    assert artifact.wp_forensics["published_missing_from_sitemap_count"] == 1
    assert artifact.wp_forensics["redis_inactive"] is True
    assert len(artifact.wp_forensics["redirect_plugins_found"]) == 2
    assert "wp.published_missing_sitemap" in rule_ids
    assert "wp.page_cache_disabled" in rule_ids
    assert "wp.plugin_conflicts_or_risk" in rule_ids
    assert "wp.storage_db_bloat" in rule_ids

    # 7. Deep Entity / Schema / GEO / Money Pages
    assert artifact.entity_forensics["misclassified_person_org_count"] >= 1
    assert artifact.entity_forensics["duplicate_schema_count"] == 1
    assert artifact.entity_forensics["nap_conflict"] is True
    assert artifact.entity_forensics["generic_author_pct"] == 100.0
    assert artifact.entity_forensics["llms_txt_quality"]["js_polluted"] is True
    assert "schema.entity_misclassified" in rule_ids
    assert "schema.duplicate_blocks" in rule_ids
    assert "geo.nap_phone_mismatch" in rule_ids
    assert "geo.generic_author_dominance" in rule_ids
    assert "geo.llms_txt_polluted" in rule_ids
    assert "onpage.h1_logo_wrapped" in rule_ids
    assert "onpage.viewport_zoom_blocked" in rule_ids

    # 8. Agency Deliverables (Executive Report, IT Ticket, 3 CSVs) & FastAPI Export Routes
    md_report = generate_technical_audit_report(artifact)
    assert "EXECUTIVE SCORECARD" in md_report
    assert "Chảy máu Traffic GSC 404" in md_report
    assert "Live Asset Waterfall" in md_report

    md_ticket = generate_it_ticket_markdown(artifact)
    assert "TICKET IT / SYSADMIN" in md_ticket
    assert "xmlrpc.php" in md_ticket

    csv_pages = export_all_pages_csv(artifact)
    assert "IsMoneyPage" in csv_pages and "BlockingHeadJs" in csv_pages and "DomNodes" in csv_pages
    csv_links = export_links_csv(artifact)
    assert "broken_channel_404" in csv_links and "template" in csv_links
    csv_imgs = export_images_csv(artifact)
    assert "hero-big.png" in csv_imgs and "HEAVY_1MB" in csv_imgs

    # Verify HTTP API export endpoints end-to-end
    container = build_container(settings=settings)
    try:
        app = create_app(container=container)
        with TestClient(app) as client:
            r1 = client.get(f"/api/projects/{project.id}/monitoring/audits/{run.run_id}/pages/export.csv")
            assert r1.status_code == 200 and "IsMoneyPage" in r1.text
            r2 = client.get(f"/api/projects/{project.id}/monitoring/audits/{run.run_id}/exports/links.csv")
            assert r2.status_code == 200 and "broken_channel_404" in r2.text
            r3 = client.get(f"/api/projects/{project.id}/monitoring/audits/{run.run_id}/exports/images.csv")
            assert r3.status_code == 200 and "hero-big.png" in r3.text
            r4 = client.get(f"/api/projects/{project.id}/monitoring/audits/{run.run_id}/exports/report.md?as_json=true")
            assert r4.status_code == 200 and "EXECUTIVE SCORECARD" in r4.json()["markdown"]
            r5 = client.get(f"/api/projects/{project.id}/monitoring/audits/{run.run_id}/exports/it-ticket.md?as_json=true")
            assert r5.status_code == 200 and "TICKET IT / SYSADMIN" in r5.json()["markdown"]
    finally:
        container.close()


def test_wordpress_get_audit_urls_excludes_builder_and_internal_cpts(respx_mock, monkeypatch):
    from src.clients.wordpress_client import WordPressConnector

    monkeypatch.setattr("src.utils.net_safety.assert_safe_public_http_url", lambda *a, **kw: None)
    client = WordPressConnector(
        mode="direct_api",
        config={"site_url": DOMAIN},
        credentials={"username": "u", "app_password": "p"},
    )
    respx_mock.get(DOMAIN + "/wp-json/wp/v2/types").respond(
        200,
        json={
            "post": {"rest_base": "posts", "viewable": True},
            "page": {"rest_base": "pages", "viewable": True},
            "nganh-hoc": {"rest_base": "nganh-hoc", "viewable": True},
            "attachment": {"rest_base": "media", "viewable": True},
            "elementor_library": {"rest_base": "elementor_library", "viewable": True},
            "elementor_snippet": {"rest_base": "elementor_snippet", "viewable": True},
            "e-floating-buttons": {"rest_base": "e-floating-buttons", "viewable": True},
            "acf-field-group": {"rest_base": "acf-field-group", "viewable": True},
            "wp_template": {"rest_base": "templates", "viewable": True},
        },
    )
    respx_mock.get(DOMAIN + "/wp-json/wp/v2/posts").respond(
        200, headers={"x-wp-totalpages": "1"},
        json=[{"id": 1, "link": DOMAIN + "/bai-viet-1/", "status": "publish"}],
    )
    respx_mock.get(DOMAIN + "/wp-json/wp/v2/pages").respond(
        200, headers={"x-wp-totalpages": "1"},
        json=[{"id": 2, "link": DOMAIN + "/gioi-thieu/", "status": "publish"}],
    )
    respx_mock.get(DOMAIN + "/wp-json/wp/v2/nganh-hoc").respond(
        200, headers={"x-wp-totalpages": "1"},
        json=[{"id": 3, "link": DOMAIN + "/nganh-hoc/cntt/", "status": "publish"}],
    )

    result = client.get_audit_urls()
    returned_types = {r["type"] for r in result["rows"]}
    assert returned_types == {"post", "page", "nganh-hoc"}
    called_urls = [str(c.request.url) for c in respx_mock.calls]
    assert not any(
        bad in u for u in called_urls
        for bad in ("elementor_library", "elementor_snippet", "e-floating-buttons", "acf-field-group", "templates", "media")
    )


def test_run_wp_forensics_excludes_builder_redirect_and_non_canonical_urls():
    from types import SimpleNamespace
    from src.audit.forensics import run_wp_forensics
    from src.models.audit import AuditPage

    runtime = SimpleNamespace(
        project=SimpleNamespace(id="proj-1"),
        project_service=SimpleNamespace(list_project_connectors=lambda _pid: []),
    )
    run = SimpleNamespace(
        project_id="proj-1",
        run_id="run-1",
        domain=DOMAIN,
        options=SimpleNamespace(with_wp_forensics=False),
    )

    pages = [
        AuditPage(
            url=DOMAIN + "/",
            sources=["homepage", "sitemap", "wordpress_connected"],
            fetch_status="FETCHED",
            metadata={"status_code": 200, "final_url": DOMAIN + "/", "source_metrics": {"wordpress": {"type": "page"}}},
        ),
        # Real published post genuinely missing from sitemap -> MUST be reported
        AuditPage(
            url=DOMAIN + "/bai-viet-that-bi-rot/",
            sources=["wordpress_connected"],
            fetch_status="FETCHED",
            metadata={
                "status_code": 200,
                "final_url": DOMAIN + "/bai-viet-that-bi-rot/",
                "canonicals": [DOMAIN + "/bai-viet-that-bi-rot/"],
                "meta_robots": "index, follow",
                "source_metrics": {"wordpress": {"type": "post"}},
            },
        ),
        # Elementor template (both by wp type and query param, even if SKIPPED or 200) -> MUST be excluded
        AuditPage(
            url=DOMAIN + "/?elementor_library=elementor-header-9628",
            sources=["wordpress_connected"],
            fetch_status="FETCHED",
            metadata={
                "status_code": 200,
                "final_url": DOMAIN + "/",
                "meta_robots": "index, follow",
                "source_metrics": {"wordpress": {"type": "elementor_library"}},
            },
        ),
        AuditPage(
            url=DOMAIN + "/?elementor_snippet=form-loading",
            sources=["wordpress_connected"],
            fetch_status="SKIPPED",
            metadata={"status_code": 0, "source_metrics": {"wordpress": {"type": "elementor_snippet"}}},
        ),
        # Query-param builder URL without wp type metadata -> MUST be excluded
        AuditPage(
            url=DOMAIN + "/?elementor_library=cached-snapshot-template",
            sources=["wordpress_connected"],
            fetch_status="SKIPPED",
            metadata={"status_code": 0},
        ),
        # Redirected post -> MUST be excluded
        AuditPage(
            url=DOMAIN + "/bai-cu-da-redirect/",
            sources=["wordpress_connected"],
            fetch_status="FETCHED",
            metadata={
                "status_code": 200,
                "final_url": DOMAIN + "/bai-moi/",
                "redirect_hops": [{"status": 301, "from": DOMAIN + "/bai-cu-da-redirect/", "to": DOMAIN + "/bai-moi/"}],
                "source_metrics": {"wordpress": {"type": "post"}},
            },
        ),
        # Non-self-canonical post -> MUST be excluded
        AuditPage(
            url=DOMAIN + "/bai-canonical-noi-khac/",
            sources=["wordpress_connected"],
            fetch_status="FETCHED",
            metadata={
                "status_code": 200,
                "final_url": DOMAIN + "/bai-canonical-noi-khac/",
                "canonicals": [DOMAIN + "/bai-chinh/"],
                "meta_robots": "index, follow",
                "source_metrics": {"wordpress": {"type": "post"}},
            },
        ),
        # Noindex page -> MUST be excluded from missing list
        AuditPage(
            url=DOMAIN + "/trang-noindex/",
            sources=["wordpress_connected"],
            fetch_status="FETCHED",
            metadata={
                "status_code": 200,
                "final_url": DOMAIN + "/trang-noindex/",
                "meta_robots": "noindex, follow",
                "source_metrics": {"wordpress": {"type": "page"}},
            },
        ),
    ]

    wp_forensics, issues, checks = run_wp_forensics(runtime, pages, run)
    assert wp_forensics["wp_published_count"] == 5  # 3 elementor entries excluded from denominator
    assert wp_forensics["published_missing_from_sitemap_count"] == 1
    assert wp_forensics["published_missing_from_sitemap_samples"] == [DOMAIN + "/bai-viet-that-bi-rot/"]
    missing_issues = [i for i in issues if i.rule_id == "wp.published_missing_sitemap"]
    assert len(missing_issues) == 1
    assert missing_issues[0].url == DOMAIN + "/bai-viet-that-bi-rot/"
    assert missing_issues[0].url != DOMAIN + "/"
    assert missing_issues[0].severity == "HIGH"
    assert missing_issues[0].check_status == "FAIL"
    assert missing_issues[0].observed_value["url"] == DOMAIN + "/bai-viet-that-bi-rot/"


def test_run_wp_forensics_verifies_queued_urls_and_never_blames_homepage():
    from types import SimpleNamespace
    from src.audit.diagnostics import build_grouped_issues
    from src.audit.forensics import run_wp_forensics
    from src.audit.http import AuditHTTP
    from src.models.audit import AuditPage

    runtime = SimpleNamespace(
        project=SimpleNamespace(id="proj-2"),
        project_service=SimpleNamespace(list_project_connectors=lambda _pid: []),
    )
    run = SimpleNamespace(
        project_id="proj-2",
        run_id="run-2",
        domain=DOMAIN,
        robots={DOMAIN: {"status": "AVAILABLE", "text": "User-agent: *\nAllow: /\n"}},
        options=SimpleNamespace(with_wp_forensics=False),
    )

    def handler(request: httpx.Request):
        path = request.url.raw_path.decode()
        if path == "/trang-noindex-chua-crawl/":
            return httpx.Response(
                200,
                text='<html><head><meta name="robots" content="nofollow, noindex"/></head><body>Noindex</body></html>',
                headers={"content-type": "text/html; charset=utf-8"},
            )
        if path == "/bai-viet-moi-chua-crawl/":
            return httpx.Response(
                200,
                text=(
                    f'<html><head><title>Bài mới</title><meta name="robots" content="index, follow"/>'
                    f'<link rel="canonical" href="{DOMAIN}/bai-viet-moi-chua-crawl/"/></head><body><h1>Bài mới</h1></body></html>'
                ),
                headers={"content-type": "text/html; charset=utf-8"},
            )
        return httpx.Response(404, text="Not found")

    http = AuditHTTP(DOMAIN, 0, transport=httpx.MockTransport(handler))
    try:
        pages = [
            AuditPage(
                url=DOMAIN + "/",
                sources=["homepage", "sitemap", "wordpress_connected"],
                fetch_status="FETCHED",
                metadata={
                    "status_code": 200,
                    "final_url": DOMAIN + "/",
                    "source_metrics": {"gsc": {"clicks": 1256}, "ga4": {"sessions": 7517}, "wordpress": {"type": "page"}},
                },
            ),
            # QUEUED noindex page -> must be fetched, detected as noindex, and EXCLUDED
            AuditPage(
                url=DOMAIN + "/trang-noindex-chua-crawl/",
                sources=["wordpress_connected"],
                fetch_status="QUEUED",
                metadata={"source_metrics": {"wordpress": {"type": "page"}}},
            ),
            # QUEUED real indexable post -> must be fetched and CONFIRMED missing under its own URL
            AuditPage(
                url=DOMAIN + "/bai-viet-moi-chua-crawl/",
                sources=["wordpress_connected"],
                fetch_status="QUEUED",
                metadata={"source_metrics": {"gsc": {"clicks": 12}, "ga4": {"sessions": 45}, "wordpress": {"type": "post"}}},
            ),
            # Already fetched missing post -> must also be reported under its own URL
            AuditPage(
                url=DOMAIN + "/bai-viet-da-crawl-bi-rot/",
                sources=["wordpress_connected"],
                fetch_status="FETCHED",
                metadata={
                    "status_code": 200,
                    "final_url": DOMAIN + "/bai-viet-da-crawl-bi-rot/",
                    "canonicals": [DOMAIN + "/bai-viet-da-crawl-bi-rot/"],
                    "meta_robots": "index, follow",
                    "source_metrics": {"gsc": {"clicks": 8}, "ga4": {"sessions": 20}, "wordpress": {"type": "post"}},
                },
            ),
            # SKIPPED page (not fetched by http because status != QUEUED) -> NEEDS_REVIEW, not FAIL
            AuditPage(
                url=DOMAIN + "/bai-viet-bi-skip/",
                sources=["wordpress_connected"],
                fetch_status="SKIPPED",
                metadata={"source_metrics": {"wordpress": {"type": "post"}}},
            ),
            # BLOCKED by robots.txt -> EXCLUDED
            AuditPage(
                url=DOMAIN + "/trang-bi-chan-robots/",
                sources=["wordpress_connected"],
                fetch_status="BLOCKED",
                metadata={"source_metrics": {"wordpress": {"type": "page"}}},
            ),
        ]

        recorded: list[tuple[str, str]] = []
        wp_forensics, issues, checks = run_wp_forensics(
            runtime, pages, run,
            http=http,
            on_page_verified=lambda u, st, _m: recorded.append((u, st)),
        )
    finally:
        http.close()

    assert (DOMAIN + "/trang-noindex-chua-crawl/", "FETCHED") in recorded
    assert (DOMAIN + "/bai-viet-moi-chua-crawl/", "FETCHED") in recorded
    assert wp_forensics["published_missing_from_sitemap_count"] == 2
    assert set(wp_forensics["published_missing_from_sitemap_samples"]) == {
        DOMAIN + "/bai-viet-moi-chua-crawl/",
        DOMAIN + "/bai-viet-da-crawl-bi-rot/",
    }
    assert wp_forensics["published_missing_unverified_count"] == 1
    assert wp_forensics["published_missing_unverified_samples"] == [DOMAIN + "/bai-viet-bi-skip/"]

    fail_issues = [i for i in issues if i.rule_id == "wp.published_missing_sitemap" and i.check_status == "FAIL"]
    review_issues = [i for i in issues if i.rule_id == "wp.published_missing_sitemap" and i.check_status == "NEEDS_REVIEW"]
    assert {i.url for i in fail_issues} == {
        DOMAIN + "/bai-viet-moi-chua-crawl/",
        DOMAIN + "/bai-viet-da-crawl-bi-rot/",
    }
    assert DOMAIN + "/" not in {i.url for i in issues}
    assert {i.url for i in review_issues} == {DOMAIN + "/bai-viet-bi-skip/"}

    # Grouped issues must report the 2 real affected URLs and ONLY their traffic (NOT homepage's 1256 clicks / 7517 sessions)
    grouped = build_grouped_issues(issues, pages)
    fail_group = next(g for g in grouped if g["rule_id"] == "wp.published_missing_sitemap" and g["check_status"] == "FAIL")
    assert fail_group["affected_count"] == 2
    assert set(fail_group["affected_urls"]) == {
        DOMAIN + "/bai-viet-moi-chua-crawl/",
        DOMAIN + "/bai-viet-da-crawl-bi-rot/",
    }
    assert fail_group["observed_clicks"] == 20.0
    assert fail_group["observed_sessions"] == 65.0
