"""Verification tests for Module 3 Technical SEO & GEO upgrades (noise hygiene, rules, pillars, GEO 2026, API)."""
from __future__ import annotations

from datetime import date
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from src.api.deps import build_container
from src.api.server import create_app
from src.audit.catalog import classify_url_query
from src.audit.diagnostics import find_missing_schema_properties
from src.audit.inspection import collect_inspections
from src.audit.reverify import _check_single_url_for_code
from src.audit.runner import create_run, execute_run
from src.audit.store import AuditStore
from src.models.audit import AuditOptions, AuditSource
from src.models.project import ProjectConnectorUpsert
from test_website_audit_phase1 import audit_env, html, sitemap, DOMAIN


def _run(env, **kwargs):
    rt, _, _, factory = env
    kwargs.setdefault("with_render", False)
    kwargs.setdefault("with_inspection", False)
    opts = AuditOptions(request_delay_seconds=0, **kwargs)
    run = create_run(rt, opts, date(2026, 12, 27))
    return execute_run(rt, run.run_id, http_factory=factory)


def test_query_classifier_separates_tracking_cms_and_functional():
    assert classify_url_query(DOMAIN + "/a/?utm_source=google&fbclid=123")[0] == "tracking_noise"
    assert classify_url_query(DOMAIN + "/a/?zarsrc=30&gidzl=abc")[0] == "tracking_noise"
    assert classify_url_query(DOMAIN + "/a/?elementor-preview=123&ver=1.2")[0] == "cms_noise"
    assert classify_url_query(DOMAIN + "/a/?preview_id=1&preview=true")[0] == "cms_noise"
    assert classify_url_query(DOMAIN + "/?s=kham-suc-khoe")[0] == "functional"
    assert classify_url_query(DOMAIN + "/dich-vu/")[0] == "clean"


def test_ga4_tracking_noise_is_collapsed_and_duplicates_ignore_redirects_and_canonicals(audit_env):
    rt, routes, calls, _ = audit_env
    rt.project_service.upsert_connector_config(
        rt.project.id, "ga4", ProjectConnectorUpsert(config={"property_id": "123"})
    )
    body_text = " ".join(f"medicalword{i}" for i in range(180))
    routes["/"] = html("Trang chu TOMEC", '<a href="/dich-vu/">Dich vu</a>')
    routes["/dich-vu/"] = f"<html><head><title>Dich vu kham benh</title><meta name='description' content='Mo ta chi tiet dich vu kham benh tai phong kham TOMEC.'></head><body class='page page-template-elementor'><h1>Dich vu</h1><main>{body_text}</main></body></html>"
    routes["/dich-vu"] = (301, "", {"location": "/dich-vu/"})
    for i in range(8):
        routes[f"/dich-vu/?zarsrc={i}"] = f"<html><head><title>Dich vu kham benh</title><link rel='canonical' href='{DOMAIN}/dich-vu/'></head><body class='page'><h1>Dich vu</h1><main>{body_text}</main></body></html>"
        routes[f"/dich-vu/?elementor-preview={i}&ver={i}"] = (403, "Forbidden")

    ga_rows = (
        [{"url": DOMAIN + "/dich-vu", "sessions": 20, "conversions": 1}]
        + [{"url": f"{DOMAIN}/dich-vu/?zarsrc={i}", "sessions": 5, "conversions": 0} for i in range(8)]
        + [{"url": f"{DOMAIN}/dich-vu/?elementor-preview={i}&ver={i}", "sessions": 2, "conversions": 0} for i in range(8)]
    )
    rt.connector_factory = SimpleNamespace(
        create=lambda name, **kw: SimpleNamespace(
            config={"property_id": "123"},
            get_audit_pages=lambda *a: {"rows": ga_rows, "source": "api", "is_truncated": False},
        )
    )

    artifact = _run(audit_env, max_noise_param_samples=1)
    hygiene = artifact.diagnostics["parameter_hygiene"]
    assert hygiene["enabled"] is True
    assert hygiene["collapsed_noise_urls"] >= 14  # 7 zarsrc + 7 elementor-preview collapsed
    # Neither 301 /dich-vu nor canonicalized /dich-vu/?zarsrc=0 should create false duplicate content or title!
    assert not any(i.rule_id == "duplicates.exact" for i in artifact.issues)
    assert not any(i.rule_id == "onpage.duplicate_title" for i in artifact.issues)
    # 403 preview URL with no inbound links is LOW NEEDS_REVIEW, never HIGH!
    preview_403 = [i for i in artifact.issues if "elementor-preview" in i.url and i.rule_id == "http.status"]
    assert all(i.severity == "LOW" and i.check_status == "NEEDS_REVIEW" for i in preview_403)


def test_inspection_skips_redirect_urls_and_picks_canonical_targets(audit_env):
    rt, routes, _, _ = audit_env
    routes["/"] = html("Home", '<a href="/bai-viet">No slash</a><a href="/bai-viet/">Slash</a>')
    routes["/bai-viet"] = (301, "", {"location": "/bai-viet/"})
    routes["/bai-viet/"] = html("Bai viet", canonical=DOMAIN + "/bai-viet/")
    artifact = _run(audit_env)

    inspected_urls = []
    rt.connector_factory = SimpleNamespace(
        create=lambda *a, **kw: SimpleNamespace(
            resolve_site_url=lambda u: u,
            inspect_url=lambda site, u: (inspected_urls.append(u), {"verdict": "PASS", "coverage_state": "Submitted and indexed"})[1],
        )
    )
    store = AuditStore(rt.workspace_dir, rt.project.id)
    run_obj = store.get(artifact.run_id)
    run_obj.options.with_inspection = True
    run_obj.options.max_inspection_urls = 5
    run_obj.sources = [AuditSource(name="gsc_connected", connection_status="CONNECTED")]
    collect_inspections(rt, artifact.pages, run_obj, store, stopped=lambda: False, heartbeat=lambda: None)
    assert DOMAIN + "/bai-viet/" in inspected_urls
    assert DOMAIN + "/bai-viet" not in inspected_urls


def test_core_technical_rules_broken_links_depth_archive_geo2026_and_pillars(audit_env):
    rt, routes, _, _ = audit_env
    article_body = " ".join(f"benhly{i}" for i in range(180))
    routes["/sitemap.xml"] = sitemap("/page-1/", "/2026/12/27/")
    routes["/llms.txt"] = (200, "# TOMEC\n- https://audit.example.com/page-1/", {"content-type": "text/plain"})
    routes["/"] = f"<html><head><title>Home</title></head><body class='home'><h1>Home</h1><main>{article_body}<a href='/page-1/'>P1</a><a href='/broken-404/'>Broken</a><a href='/redir'>Redir</a></main></body></html>"
    routes["/redir"] = (301, "", {"location": "/page-1/"})
    routes["/page-1/"] = f"<html><head><title>Short</title><meta name='robots' content='nosnippet'></head><body class='single-post'><h1>H1 A</h1><h1>H1 B</h1><main><table><tr><td>1</td></tr></table><img src='/x.png'><a href='/d2/'>D2</a></main></body></html>"
    routes["/d2/"] = html("D2", '<a href="/d3/">D3</a>')
    routes["/d3/"] = html("D3", '<a href="/d4/">D4</a>')
    routes["/d4/"] = html("Deep page level 4")
    routes["/2026/12/27/"] = f"<html><head><title>Archive</title></head><body class='archive date'><h1>Archive</h1><main>{article_body}</main></body></html>"

    artifact = _run(audit_env)
    rule_ids = {i.rule_id for i in artifact.issues}
    assert "links.broken_internal" in rule_ids
    assert "links.redirect_internal" in rule_ids
    assert "links.click_depth" in rule_ids
    assert "onpage.multiple_h1" in rule_ids
    assert "onpage.images_alt" in rule_ids
    assert "onpage.archive_bloat" in rule_ids
    assert "geo.snippet_restricted" in rule_ids
    assert len(artifact.health_pillars) == 6
    assert artifact.site_foundation["llms_txt"]["status"] == "PRESENT"
    assert artifact.sitemap_reconciliation["in_sitemap_total"] == 2
    assert artifact.architecture_summary["broken_internal_link_pages"] >= 1
    assert artifact.architecture_summary["ttfb_summary"]["sample_count"] > 0
    # 2026 GEO 3-tier bot matrix
    bots = {b["bot"]: b for b in artifact.geo["bot_matrix"]}
    assert {"Googlebot", "OAI-SearchBot", "PerplexityBot", "ChatGPT-User", "GPTBot", "ClaudeBot"} <= set(bots)
    assert bots["PerplexityBot"]["group"] == "search"
    assert bots["ChatGPT-User"]["group"] == "user_fetch"
    assert bots["ClaudeBot"]["group"] == "training"
    assert artifact.geo["extractability"]["pages_with_tables"] >= 1
    assert len(artifact.diagnostics["grouped_issues"]) > 0


def test_new_api_capabilities_csv_export_and_bulk_finding_update(audit_env, monkeypatch):
    rt, routes, _, factory = audit_env
    routes["/"] = html("Home", '<a href="/missing/">Missing</a>')
    container = build_container(settings=rt.settings)
    monkeypatch.setattr("src.api.routes.monitoring.execute_run", lambda runtime, run_id: execute_run(runtime, run_id, http_factory=factory))
    try:
        app = create_app(container=container)
        with TestClient(app) as client:
            prefix = f"/api/projects/{rt.project.id}/monitoring"
            caps = client.get(prefix + "/audit-capabilities").json()
            assert len(caps["site_profiles"]) >= 5
            assert len(caps["scan_modes"]) == 3
            assert len(caps["pillars"]) == 6
            assert "links.broken_internal" in caps["rule_catalog"]

            resp = client.post(prefix + "/audits", json={"request_delay_seconds": 0, "with_render": False})
            assert resp.status_code == 202
            run_id = resp.json()["run_id"]
            container.task_runner.wait_all()

            detail = client.get(prefix + f"/audits/{run_id}").json()
            art = detail["artifact"]
            assert len(art["health_pillars"]) == 6
            assert len(art["diagnostics"]["grouped_issues"]) >= 1

            # Server-side CSV export
            csv_res = client.get(prefix + f"/audits/{run_id}/pages/export.csv")
            assert csv_res.status_code == 200
            assert "text/csv" in csv_res.headers["content-type"]
            assert DOMAIN + "/" in csv_res.text

            # Bulk update findings
            fids = [i["finding_id"] for i in art["issues"] if i.get("finding_id")][:5]
            bulk = client.patch(
                prefix + f"/audits/{run_id}/findings-bulk",
                json={"finding_ids": fids, "status": "IN_PROGRESS"},
            )
            assert bulk.status_code == 200
            assert bulk.json()["updated"] == len(fids)

            # Create Change Log entry via API
            chg = client.post(
                prefix + "/changelog",
                json={"url": DOMAIN + "/", "action_type": "REFRESH", "notes": "Test log"},
            )
            assert chg.status_code == 201
            assert chg.json()["action_type"] == "REFRESH"
    finally:
        container.close()


def test_schema_properties_skips_nested_person_affiliations_but_checks_primary_nodes():
    doctor_meta = {
        "status_code": 200,
        "json_ld": [
            {
                "@context": "https://schema.org",
                "@graph": [
                    {
                        "@type": "ProfilePage",
                        "@id": "https://tomec.vn/chuyen-gia-a/#webpage",
                        "name": "Bác sĩ A",
                    },
                    {
                        "@type": "Person",
                        "@id": "https://tomec.vn/chuyen-gia-a/#person",
                        "name": "Bác sĩ A",
                        "affiliation": [
                            {"@type": "Hospital", "name": "Bệnh viện Bạch Mai"},
                        ],
                        "memberOf": [
                            {"@type": "Organization", "name": "Hội Ngoại khoa Việt Nam"},
                        ],
                        "alumniOf": [
                            {"@type": "Organization", "name": "Đại học Y Hà Nội"},
                        ],
                    },
                ],
            }
        ],
    }
    assert find_missing_schema_properties(doctor_meta) == []
    ok, _ = _check_single_url_for_code("S06", "https://tomec.vn/chuyen-gia-a/", doctor_meta, "https://tomec.vn/", "")
    assert ok is True

    article_missing_name = {
        "status_code": 200,
        "json_ld": [
            {
                "@context": "https://schema.org",
                "@type": "Article",
                "headline": "Bài viết y khoa",
                "author": {"@type": "Person", "name": "Bác sĩ A"},
                "datePublished": "2026-12-24",
                "mainEntityOfPage": {
                    "@type": "MedicalWebPage",
                    "@id": "https://tomec.vn/bai-viet/#webpage",
                    "url": "https://tomec.vn/bai-viet/",
                },
            }
        ],
    }
    assert find_missing_schema_properties(article_missing_name) == [
        {"type": "MedicalWebPage", "missing": ["name"]}
    ]
    ok, detail = _check_single_url_for_code("S06", "https://tomec.vn/bai-viet/", article_missing_name, "https://tomec.vn/", "")
    assert ok is False
    assert "MedicalWebPage" in detail

    top_level_hospital_missing_address = {
        "status_code": 200,
        "json_ld": [
            {
                "@context": "https://schema.org",
                "@type": "Hospital",
                "name": "Bệnh viện ABC",
            }
        ],
    }
    assert find_missing_schema_properties(top_level_hospital_missing_address) == [
        {"type": "Hospital", "missing": ["address"]}
    ]
