"""Tests for Module 3 v2: 86-item Master Checklist, 9 Pillars, Cross-Audit (GSC×GA4×WP×GEO), Re-verify & Checklist CSV."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from fastapi.testclient import TestClient

from src.api.deps import build_container
from src.api.server import create_app
from src.audit.checklist_v2 import CHECKLIST_V2, V2_PILLARS
from src.audit.reverify import reverify_checklist_item
from src.audit.runner import create_run, execute_run
from src.audit.store import AuditStore
from src.models.audit import AuditOptions
from src.models.project import ProjectConnectorUpsert
from test_website_audit_phase1 import DOMAIN, audit_env, html, sitemap


def test_checklist_v2_has_86_complete_items_and_9_pillars():
    assert len(V2_PILLARS) == 9
    assert len(CHECKLIST_V2) == 86
    pillar_ids = {p["id"] for p in V2_PILLARS}
    codes = set()
    for item in CHECKLIST_V2:
        assert item["code"] not in codes, f"Duplicate code {item['code']}"
        codes.add(item["code"])
        assert item["pillar"] in pillar_ids
        assert item["priority"] in ("P0", "P1", "P2", "INFO")
        assert item["owner_role"] in ("SEO", "Content", "Dev", "IT")
        assert item["title"].strip()
        assert item["what_happened"].strip()
        assert item["root_cause"].strip()
        assert item["impact_seo"].strip()
        assert item["impact_ux"].strip()
        assert item["impact_geo"].strip()
        assert isinstance(item["fix_steps"], list) and len(item["fix_steps"]) >= 1
        assert item["acceptance_criteria"].strip()
        assert isinstance(item["sources"], list) and len(item["sources"]) >= 1


def test_cross_audit_gsc_ga4_wp_geo_and_reverify_flow(audit_env):
    rt, routes, _calls, factory = audit_env
    rt.project_service.upsert_connector_config(rt.project.id, "gsc", ProjectConnectorUpsert(config={"site_url": DOMAIN}))
    rt.project_service.upsert_connector_config(rt.project.id, "ga4", ProjectConnectorUpsert(config={"property_id": "999"}))
    rt.project_service.upsert_connector_config(rt.project.id, "wordpress", ProjectConnectorUpsert(config={"site_url": DOMAIN}))

    routes["/robots.txt"] = (200, "User-agent: OAI-SearchBot\nDisallow: /\nUser-agent: *\nAllow: /\n", {"content-type": "text/plain"})
    routes["/sitemap.xml"] = sitemap("/dich-vu/", "/bai-cu/", "/bai-bi-tut/", "/bai-a/", "/bai-b/")
    routes["/"] = html("Trang chu", '<a href="/dich-vu/">DV</a><a href="/bai-cu/">Cu</a><a href="/bai-bi-tut/">Tut</a><a href="/bai-a/">A</a><a href="/bai-b/">B</a>')
    routes["/dich-vu/"] = html("Dich vu kham tong quat")
    routes["/bai-cu/"] = html("Bai viet cu lau khong cap nhat")
    routes["/bai-bi-tut/"] = html("Bai bi tut hang sau")
    routes["/bai-a/"] = html("Bai A canh tranh tu khoa")
    routes["/bai-b/"] = html("Bai B canh tranh tu khoa")
    routes["/trang-loi-ai/"] = (404, "Not found")
    routes["/dich-vu/?utm_source=fb&fbclid=abc"] = html("Dich vu UTM", canonical=DOMAIN + "/dich-vu/")

    class FakeGSC:
        config = {"site_url": DOMAIN}
        cache_ttl_hours = 0
        max_attempts = 1
        last_query_meta = {"source": "api", "dimensions_available": ["page"], "is_truncated": False}

        def resolve_site_url(self, fb):
            return DOMAIN

        def get_search_analytics(self, **kw):
            return [
                {"keys": [DOMAIN + "/dich-vu/"], "clicks": 40, "impressions": 4000, "ctr": 0.01, "position": 2.5},
                {"keys": [DOMAIN + "/bai-bi-tut/"], "clicks": 10, "impressions": 500, "ctr": 0.02, "position": 8.0},
                {"keys": [DOMAIN + "/dich-vu/?utm_source=fb&fbclid=abc"], "clicks": 2, "impressions": 120, "ctr": 0.016, "position": 6.0},
            ]

        def get_cross_audit_data(self, **kw):
            return {
                "prev_page_metrics": {
                    DOMAIN + "/bai-bi-tut/": {"clicks": 60, "impressions": 1500, "position": 3.0},
                },
                "query_page_rows": [
                    {"query": "kham tong quat", "url": DOMAIN + "/bai-a/", "clicks": 10, "impressions": 300, "position": 5.0},
                    {"query": "kham tong quat", "url": DOMAIN + "/bai-b/", "clicks": 5, "impressions": 180, "position": 7.0},
                ],
            }

        def list_sitemaps(self, site_url):
            return []

    class FakeGA4:
        config = {"property_id": "999"}
        cache_ttl_hours = 0
        max_attempts = 1

        def get_audit_pages(self, start, end, max_rows=20000):
            return {
                "rows": [
                    {"url": DOMAIN + "/dich-vu/", "sessions": 100, "conversions": 1, "engaged_sessions": 15, "engagement_rate": 0.15},
                    # Note: /bai-bi-tut/ intentionally has 0 GA4 sessions despite 10 GSC clicks -> D07 Tracking Gap!
                ],
                "source": "api",
                "is_truncated": False,
            }

        def get_ai_referrals(self, start, end, max_rows=500):
            return [
                {"source": "chatgpt.com", "landing_page": "/trang-loi-ai/", "sessions": 24, "engaged_sessions": 18, "conversions": 2},
                {"source": "perplexity.ai", "landing_page": "/dich-vu/", "sessions": 12, "engaged_sessions": 10, "conversions": 1},
            ]

    class FakeWP:
        config = {"site_url": DOMAIN}
        cache_ttl_hours = 0
        max_attempts = 1

        def get_audit_urls(self, max_rows=20000):
            return {
                "rows": [
                    {"url": DOMAIN + "/dich-vu/", "type": "page", "modified_at": "2024-01-10T00:00:00"},
                    {"url": DOMAIN + "/bai-cu/", "type": "post", "modified_at": "2024-02-01T00:00:00"},
                ],
                "source": "api",
                "is_truncated": False,
            }

    connectors = {"gsc": FakeGSC(), "ga4": FakeGA4(), "wordpress": FakeWP()}
    rt.connector_factory = SimpleNamespace(create=lambda name, **kw: connectors[name])

    opts = AuditOptions(request_delay_seconds=0, with_render=False, with_inspection=False, with_cwv=False, with_media_audit=False, with_asset_waterfall=False, with_external_links_audit=False, with_security_hygiene=False)
    run = create_run(rt, opts, date(2026, 12, 28))
    artifact = execute_run(rt, run.run_id, http_factory=factory)

    rule_ids = {i.rule_id for i in artifact.issues}
    assert "geo.ai_search_bot_blocked" in rule_ids       # G01
    assert "geo.ai_referral_landing_issues" in rule_ids  # G08
    assert "gsc.keyword_cannibalization" in rule_ids     # D02
    assert "gsc.content_decay" in rule_ids               # D03
    assert "gsc.high_imp_low_ctr" in rule_ids            # D04
    assert "ga4.low_engagement_pages" in rule_ids        # D06
    assert "ga4.tracking_gap" in rule_ids                # D07
    assert "gsc.param_noise_indexed" in rule_ids         # I11
    assert "wp.stale_content" in rule_ids                # W07

    # Verify checklist_v2 structure
    v2 = artifact.checklist_v2
    assert v2["total_checks"] == 86
    assert len(v2["pillars"]) == 9
    assert len(v2["top_actions"]) >= 1
    assert artifact.cross_audit["ai_referrals"]["total_sessions"] == 36
    assert len(artifact.cross_audit["ai_referrals"]["by_platform"]) == 2

    # Fix robots.txt to allow OAI-SearchBot and run 1-click Re-verify for G01!
    routes["/robots.txt"] = (200, "User-agent: *\nAllow: /\n", {"content-type": "text/plain"})
    store = AuditStore(rt.workspace_dir, rt.project.id)
    rev = reverify_checklist_item(domain=DOMAIN, code="G01", artifact=artifact, store=store, http_factory=factory)
    assert rev["all_passed"] is True
    assert rev["passed_count"] == 1
    assert rev["updated_findings"] >= 1

    # Verify API endpoints return checklist_v2 and checklist.csv
    container = build_container(settings=rt.settings)
    app = create_app(container=container)
    with TestClient(app) as client:
        r_detail = client.get(f"/api/projects/{rt.project.id}/monitoring/audits/{run.run_id}")
        assert r_detail.status_code == 200
        g01 = next(x for x in r_detail.json()["artifact"]["checklist_v2"]["items"] if x["code"] == "G01")
        assert g01["workflow_status"] == "VERIFIED_RESOLVED"

        r_csv = client.get(f"/api/projects/{rt.project.id}/monitoring/audits/{run.run_id}/exports/checklist.csv")
        assert r_csv.status_code == 200
        assert "C01" in r_csv.text and "W07" in r_csv.text


def test_l01_expands_exact_template_links_and_softens_external_shortlinks():
    from src.audit.checklist_v2 import build_checklist_v2_report
    from src.models.monitoring import TechAuditArtifact, TechAuditIssue

    # Case 1: Internal broken/redirect template links stay P0 FAIL and expand exact links
    art_internal = TechAuditArtifact(
        project_id="p1",
        project_slug="demo",
        domain="https://demo.vn",
        audit_date="2026-12-28",
        issues=[
            TechAuditIssue(
                url="https://demo.vn/",
                severity="CRITICAL",
                category="INTERNAL_LINKS",
                rule_id="links.sitewide_template_issues",
                run_id="r1",
                finding_id="f1",
                check_status="FAIL",
                detail="2 liên kết nằm trong Header/Footer/Sidebar gây ra 400 lượt lỗi/redirect trên toàn site.",
                recommendation="Sửa trong Menu/Footer",
                observed_value=[
                    {
                        "link_type": "Internal",
                        "zone": "template",
                        "target_url": "https://demo.vn/old-pricing",
                        "status_code": 404,
                        "final_url": "https://demo.vn/old-pricing",
                        "occurrences_count": 200,
                        "classification": "BROKEN_404",
                        "sample_anchors": ["Bảng giá"],
                        "sample_source_pages": ["https://demo.vn/", "https://demo.vn/gioi-thieu/"],
                    },
                    {
                        "link_type": "Internal",
                        "zone": "template",
                        "target_url": "https://demo.vn/lien-he",
                        "status_code": 200,
                        "final_url": "https://demo.vn/lien-he/",
                        "occurrences_count": 200,
                        "classification": "REDIRECT_301",
                        "sample_anchors": ["Liên hệ"],
                        "sample_source_pages": ["https://demo.vn/"],
                    },
                ],
            )
        ],
    )
    rep1 = build_checklist_v2_report(art_internal)
    l01 = next(x for x in rep1["items"] if x["code"] == "L01")
    assert l01["priority"] == "P0"
    assert l01["status"] == "FAIL"
    assert l01["affected_count"] == 2
    assert l01["unit_label"] == "liên kết"
    assert len(l01["evidence_rows"]) == 2
    assert l01["evidence_rows"][0]["url"] == "https://demo.vn/old-pricing"
    assert l01["evidence_rows"][0]["anchors"] == ["Bảng giá"]
    assert l01["evidence_rows"][0]["occurrences"] == 200
    assert l01["evidence_rows"][1]["final_url"] == "https://demo.vn/lien-he/"
    assert "https://demo.vn/old-pricing" in l01["sample_detail"]

    # Case 2: External-only 302 shortlinks (e.g. Google Maps / share.google) soften to P2 NEEDS_REVIEW while showing exact links
    art_ext = TechAuditArtifact(
        project_id="p1",
        project_slug="demo",
        domain="https://demo.vn",
        audit_date="2026-12-28",
        issues=[
            TechAuditIssue(
                url="https://demo.vn/",
                severity="HIGH",
                category="INTERNAL_LINKS",
                rule_id="links.sitewide_template_issues",
                run_id="r1",
                finding_id="f2",
                check_status="FAIL",
                detail="2 liên kết nằm trong Header/Footer/Sidebar gây ra 1,422 lượt lỗi/redirect trên toàn site.",
                recommendation="Sửa trong Menu/Footer",
                observed_value=[
                    {
                        "link_type": "External",
                        "zone": "template",
                        "target_url": "https://maps.google.com/?cid=6540573229276829597",
                        "status_code": 200,
                        "final_url": "https://maps.google.com/maps?cid=6540573229276829597",
                        "occurrences_count": 711,
                        "classification": "REDIRECT_302",
                        "sample_anchors": [],
                        "sample_source_pages": ["https://demo.vn/"],
                    }
                ],
            )
        ],
    )
    rep2 = build_checklist_v2_report(art_ext)
    l01_ext = next(x for x in rep2["items"] if x["code"] == "L01")
    assert l01_ext["priority"] == "P2"
    assert l01_ext["status"] == "NEEDS_REVIEW"
    assert l01_ext["evidence_rows"][0]["url"] == "https://maps.google.com/?cid=6540573229276829597"
    assert l01_ext["evidence_rows"][0]["is_external"] is True

