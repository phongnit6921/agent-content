"""Multi-source live inventory, deep diagnostics, GEO observations, and API isolation."""
from datetime import datetime, timezone
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from src.audit.collectors import collect_connected
from src.audit.diagnostics import evaluate_deep, compare_runs
from src.audit.geo import analyze_geo
from src.audit.inspection import collect_inspections
from src.audit.rules import evaluate_pages, group_incidents, RULESET
from src.audit.runner import create_run, execute_run, metadata_from_response
from src.audit.store import AuditStore
from src.audit.artifacts import load_audit_artifact
from src.models.audit import AuditInputs, AuditOptions, AuditPage, AuditRun, AuditSource, IndexationRule
from src.models.connectors import CoreWebVitalsRecord, URLInspectionResult
from src.models.project import ProjectConnectorUpsert, ProjectCreate
from src.api.deps import build_container
from src.api.server import create_app
from src.clients.ga4_client import GA4Connector
from src.clients.wordpress_client import WordPressConnector
from test_website_audit_phase1 import audit_env, html, sitemap, DOMAIN


def options(**kwargs):
    return AuditOptions(with_render=False, with_inspection=False, request_delay_seconds=0, **kwargs)


def run(env, **kwargs):
    rt, _, _, http = env
    audit = create_run(rt, options(**kwargs))
    return execute_run(rt, audit.run_id, http_factory=http)


def bind_sources(rt, fail=None, partial=False):
    configs = {"gsc": {"gsc_property": "sc-domain:audit.example.com"}, "ga4": {"property_id": "123"}, "wordpress": {"site_url": DOMAIN}}
    for name, config in configs.items():
        rt.project_service.upsert_connector_config(rt.project.id, name, ProjectConnectorUpsert(config=config))
    calls = []
    class Source:
        def __init__(self, name):
            self.name, self.config = name, configs[name]
            self.last_query_meta = {"source": "api", "dimensions_available": ["page"], "is_truncated": partial}
        def resolve_site_url(self, domain):
            return "sc-domain:audit.example.com"
        def get_search_analytics(self, **kw):
            calls.append((self.name, kw))
            if fail == self.name:
                raise RuntimeError("secret-token-must-not-leak")
            return [{"keys": [DOMAIN+"/only-gsc/"], "clicks": 8, "impressions": 48}]
        def get_audit_pages(self, *args):
            calls.append((self.name, args))
            if fail == self.name:
                raise RuntimeError("secret-token-must-not-leak")
            return {"rows": [{"url": DOMAIN+"/only-ga4/?x=1", "sessions": 12, "conversions": 2}, {"url": "https://other.example.com/private"}], "source": "api", "is_truncated": False}
        def get_audit_urls(self, *args):
            calls.append((self.name, args))
            if fail == self.name:
                raise RuntimeError("secret-token-must-not-leak")
            return {"rows": [{"url": DOMAIN+"/only-cms/", "type": "page"}], "source": "api", "is_truncated": False}
    rt.connector_factory = SimpleNamespace(create=lambda name, **kw: Source(name))
    return calls


def test_connected_sources_are_called_and_expand_inventory(audit_env):
    rt, routes, _, _ = audit_env
    calls = bind_sources(rt)
    for p in ("/only-gsc/", "/only-ga4/?x=1", "/only-cms/"):
        routes[p] = html(p)
    artifact = run(audit_env)
    pages = {p.url: p for p in artifact.pages}
    assert len(calls) == 3
    assert pages[DOMAIN+"/only-gsc/"].metadata["source_metrics"]["gsc"]["clicks"] == 8
    assert pages[DOMAIN+"/only-ga4/?x=1"].sources == ["ga4_connected"]
    assert pages[DOMAIN+"/only-cms/"].sources == ["wordpress_connected"]
    assert not any("other.example" in p for p in pages)
    assert artifact.source_coverage_status == "AVAILABLE"


def test_failed_live_source_uses_dated_fallback_and_sanitizes_errors(audit_env):
    rt = audit_env[0]
    bind_sources(rt)
    first = run(audit_env)
    bind_sources(rt, fail="gsc")
    second = run(audit_env)
    source = next(s for s in second.sources if s.name == "gsc_connected")
    old = next(s for s in first.sources if s.name == "gsc_connected")
    assert source.acquisition == "STALE_FALLBACK" and source.observed_at == old.observed_at
    assert source.status == "PARTIAL" and second.source_coverage_status == "PARTIAL"
    assert "secret-token" not in second.model_dump_json()
    assert any(e.source == "gsc_connected" for e in second.collection_errors)


def test_source_snapshot_cannot_cross_projects(audit_env):
    rt = audit_env[0]
    bind_sources(rt, fail="gsc")
    directory = rt.monitoring_dir / "audit_source_snapshots"
    directory.mkdir(exist_ok=True)
    (directory/"gsc.json").write_text(json.dumps({"project_id": "someone-else", "observed_at": "yesterday", "rows": [{"url": DOMAIN+"/leak/"}]}))
    artifact = run(audit_env)
    assert not any(p.url.endswith("/leak/") for p in artifact.pages)
    assert next(s for s in artifact.sources if s.name == "gsc_connected").status == "ERROR"


def test_disabled_live_sources_never_calls_connectors(audit_env):
    rt = audit_env[0]
    calls = bind_sources(rt)
    artifact = run(audit_env, collect_connected_sources=False)
    assert not calls
    assert all(s.connection_status == "DISABLED" for s in artifact.sources if s.name.endswith("_connected"))


def test_unknown_historical_404_is_review_but_current_link_is_failure(audit_env):
    rt, routes, _, _ = audit_env
    (rt.workspace_dir/"01_inventory.json").write_text(json.dumps({"project_id": rt.project.id, "urls": [{"url": DOMAIN+"/old/"}]}))
    artifact = run(audit_env)
    finding = next(i for i in artifact.issues if i.url.endswith("/old/") and i.rule_id == "http.status")
    assert finding.check_status == "NEEDS_REVIEW" and finding.severity == "LOW"
    routes["/"] = html("Home", '<a href="/old/">Current link</a>')
    artifact = run(audit_env)
    finding = next(i for i in artifact.issues if i.url.endswith("/old/") and i.rule_id == "http.status")
    assert finding.check_status == "FAIL" and finding.severity == "HIGH"


def test_intentional_410_has_no_http_error(audit_env):
    rt, routes, _, _ = audit_env
    routes["/gone/"] = (410, "Gone")
    artifact = run(audit_env, seed_urls=[DOMAIN+"/gone/"], indexation_rules=[IndexationRule(pattern="/gone/", expected="exclude")])
    assert not any(i.rule_id == "http.status" and i.url.endswith("/gone/") for i in artifact.issues)


def page(url, body, sources=None):
    return AuditPage(url=url, sources=sources or [], fetch_status="FETCHED", metadata=metadata_from_response(
        {"url": url, "final_url": url, "status_code": 200, "headers": {"content-type": "text/html"}, "text": body}))


def test_main_text_duplicates_exclude_nav_and_group_template():
    article = " ".join(f"word{i}" for i in range(160))
    pages = [page(DOMAIN+p, html("T", f"<nav>Different {p}</nav><main><h2>Text</h2>{article}</main>", noindex=True), ["sitemap"]) for p in ("/a/", "/b/")]
    audit = AuditRun(project_id="p", project_slug="p", domain=DOMAIN, audit_date="2026-12-26", run_id="r")
    issues, checks, diagnostics = evaluate_deep(pages, audit)
    assert len(diagnostics["templates"]) == 1
    assert diagnostics["duplicates"][0]["kind"] == "EXACT_MAIN_TEXT"
    assert len([i for i in issues if i.rule_id == "duplicates.exact"]) == 2
    base, _ = evaluate_pages(project_id="p", run_id="r", pages=pages, options=options(), robots={}, graph_complete=True)
    grouped = [i for i in group_incidents(base, pages) if i.rule_id == "index.noindex"]
    assert len(grouped) == 1 and grouped[0].affected_count == 2 and grouped[0].cause_status == "HYPOTHESIS"


def test_render_directive_conflict_has_raw_and_dom_evidence():
    p = page(DOMAIN+"/a/", html("A", canonical="/a/"))
    dom = page(p.url, html("A", canonical="/b/", noindex=True)).metadata
    p.metadata["render"] = {"status": "MEASURED", "metadata": dom}
    audit = AuditRun(project_id="p", project_slug="p", domain=DOMAIN, audit_date="2026-12-26", run_id="r")
    issues, _, _ = evaluate_deep([p], audit)
    finding = next(i for i in issues if i.rule_id == "render.directives")
    assert finding.check_status == "FAIL" and finding.observed_value["raw_canonical"] != finding.observed_value["dom_canonical"]


def test_render_discovered_urls_are_fetched_within_same_budget(audit_env, monkeypatch):
    rt, routes, _, http = audit_env
    routes["/js-only/"] = html("JS only")
    def fake(pages, *args, **kwargs):
        pages[0].metadata["render"] = {"status": "MEASURED", "metadata": page(DOMAIN+"/", html("Home", '<a href="/js-only/">JS</a>')).metadata}
        return [{"url": DOMAIN+"/", "status": "MEASURED"}], []
    monkeypatch.setattr("src.audit.runner.collect_render_samples", fake)
    artifact = run(audit_env)
    found = next(p for p in artifact.pages if p.url.endswith("/js-only/"))
    assert found.fetch_status == "FETCHED" and found.sources == ["render_link"]
    assert DOMAIN+"/" in found.inbound_urls and found.depth == 1


def test_schema_graph_and_hreflang_do_not_claim_external_validation():
    body = '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Article","author":{"@id":"#missing"}}</script>'
    first = page(DOMAIN+"/vi/", html("A", body).replace("</head>", '<link rel="alternate" hreflang="en" href="/en/"></head>'))
    second = page(DOMAIN+"/en/", html("B"))
    audit = AuditRun(project_id="p", project_slug="p", domain=DOMAIN, audit_date="2026-12-26", run_id="r")
    issues, _, diag = evaluate_deep([first, second], audit)
    assert any(i.rule_id == "schema.graph" and i.check_status == "NEEDS_REVIEW" for i in issues)
    assert any(i.rule_id == "international.hreflang" for i in issues)
    assert diag["schema"][0]["unresolved_local_ids"]


def test_bot_training_policy_and_unverified_ua_are_not_search_failures():
    robots = "User-agent: GPTBot\nDisallow: /\nUser-agent: OAI-SearchBot\nAllow: /"
    audit = AuditRun(project_id="p", project_slug="p", domain=DOMAIN, audit_date="2026-12-26", run_id="r",
        robots={DOMAIN: {"status": "AVAILABLE", "text": robots}})
    inputs = AuditInputs.model_validate({"logs": [{"url": DOMAIN+"/", "timestamp": "2026-12-26T00:00:00Z", "status": 200, "user_agent": "OAI-SearchBot"}]})
    geo = analyze_geo([page(DOMAIN+"/", html())], audit, inputs)
    matrix = {r["bot"]: r for r in geo["bot_matrix"]}
    assert matrix["GPTBot"]["blocked_urls"] == 1
    assert matrix["OAI-SearchBot"]["allowed_urls"] == 1
    assert matrix["OAI-SearchBot"]["actual_bot_access"] == "NOT_VERIFIED"
    assert geo["visibility"]["status"] == "NO_MEASURED_SOURCE"


def test_visibility_rates_are_only_imported_sample_and_entities_are_reviews():
    audit = AuditRun(project_id="p", project_slug="p", domain=DOMAIN, audit_date="2026-12-26", run_id="r")
    rows = [{"platform": "ChatGPT", "query": str(i), "surface": "Web", "observed_at": "2026-12-26T00:00:00Z", "evidence": "Observed answer", "citation_urls": [DOMAIN+"/a/"] if i else []} for i in range(2)]
    inputs = AuditInputs.model_validate({"visibility": rows})
    pages = [page(DOMAIN+p, html("T", '<script type="application/ld+json">'+json.dumps({"@type": "Organization", "@id": DOMAIN+"/#org", "telephone": phone})+'</script>')) for p, phone in (("/a/", "111"), ("/b/", "222"))]
    geo = analyze_geo(pages, audit, inputs)
    assert geo["visibility"]["samples"][0]["citation_rate_in_sample"] == 50
    assert geo["visibility"]["samples"][0]["sample_size"] == 2
    assert geo["entity_conflicts"][0]["status"] == "NEEDS_REVIEW"


def test_inspection_budget_is_durable_and_missing_result_never_passes(audit_env):
    rt = audit_env[0]
    assert URLInspectionResult(inspection_url=DOMAIN).verdict == "UNKNOWN"
    store = AuditStore(rt.workspace_dir, rt.project.id)
    assert store.reserve_api("test", 1)
    assert not AuditStore(rt.workspace_dir, rt.project.id).reserve_api("test", 1)
    raw = {"verdict": "NEUTRAL", "coverage_state": "Discovered - currently not indexed"}
    rt.connector_factory = SimpleNamespace(create=lambda *a, **kw: SimpleNamespace(resolve_site_url=lambda u: u, inspect_url=lambda *a: raw))
    audit = create_run(rt, AuditOptions(max_inspection_urls=1, with_render=False))
    audit.sources = [AuditSource(name="gsc_connected", connection_status="CONNECTED")]
    rows, issues, checks, errors = collect_inspections(rt, [page(DOMAIN+"/", html(), ["homepage"])], audit, store, stopped=lambda: False, heartbeat=lambda: None)
    assert rows[0]["is_live_test"] is False and not errors
    assert issues[0].check_status == "NEEDS_REVIEW"


def test_ga4_inventory_paginates_and_preserves_full_url(respx_mock):
    client = GA4Connector(mode="direct_api", config={"property_id": "123"}, credentials={})
    client._has_live_auth = lambda: True
    client._get_access_token = lambda: "test"
    requests = []
    def response(request):
        body = json.loads(request.content); requests.append(body)
        offset = body["offset"]
        return httpx.Response(200, json={"rowCount": 2, "rows": [{"dimensionValues": [{"value": f"audit.example.com/p?x={offset}"}], "metricValues": [{"value": "3"}, {"value": "1"}]}]})
    respx_mock.post("https://analyticsdata.googleapis.com/v1beta/properties/123:runReport").mock(side_effect=response)
    rows = client.get_audit_pages("2026-01-01", "2026-02-01", 100)
    assert len(rows["rows"]) == 2 and requests[1]["offset"] == 1
    assert rows["rows"][1]["url"].endswith("?x=1") and not rows["is_truncated"]


def test_wordpress_inventory_get_only_public_types_and_pagination(respx_mock, monkeypatch):
    monkeypatch.setattr("src.utils.net_safety.assert_safe_public_http_url", lambda *a, **kw: None)
    client = WordPressConnector(mode="direct_api", config={"site_url": DOMAIN}, credentials={"username": "u", "app_password": "p"})
    respx_mock.get(DOMAIN+"/wp-json/wp/v2/types").respond(200, json={"post": {"rest_base": "posts"}, "page": {"rest_base": "pages"}, "attachment": {"rest_base": "media"}})
    def posts(request):
        n = int(request.url.params["page"])
        return httpx.Response(200, headers={"x-wp-totalpages": "2"}, json=[{"id": n, "link": DOMAIN+f"/post-{n}/", "status": "publish"}])
    respx_mock.get(DOMAIN+"/wp-json/wp/v2/posts").mock(side_effect=posts)
    respx_mock.get(DOMAIN+"/wp-json/wp/v2/pages").respond(200, json=[{"id": 3, "link": DOMAIN+"/page/", "status": "publish"}])
    result = client.get_audit_urls()
    assert len(result["rows"]) == 3
    assert all(c.request.method == "GET" and "media" not in str(c.request.url) for c in respx_mock.calls)


def test_api_inputs_and_url_filters_are_project_isolated(isolated_env, monkeypatch):
    settings, _, service = isolated_env
    project = service.create_project(ProjectCreate(name="Audit", slug="audit-inputs", domain=DOMAIN))
    container = build_container(settings=settings)
    app = create_app(container=container)
    base = f"/api/projects/{project.id}/monitoring"
    with TestClient(app) as client:
        bad = client.put(base+"/audit-inputs", json={"logs": [{"url": "https://evil.example/a", "timestamp": "2026-12-26T00:00:00Z", "status": 200}]})
        assert bad.status_code == 422
        good = client.put(base+"/audit-inputs", json={"logs": [{"url": DOMAIN+"/a/", "timestamp": "2026-12-26T00:00:00Z", "status": 404}]})
        assert good.status_code == 200 and good.json()["logs"] == 1
        assert client.get(base+"/audit-inputs").json()["data"]["logs"][0]["url"] == DOMAIN+"/a/"
        response = client.get(base+"/audit-capabilities")
        assert response.status_code == 200 and len(response.json()["connectors"]) == 3
        from src.models.monitoring import TechAuditArtifact
        from src.audit.runner import write_artifact
        ws = service.project_workspace_dir(project.slug)
        store = AuditStore(ws, project.id)
        audit = store.create(project_slug=project.slug, domain=DOMAIN, audit_date="2026-12-26", options=options())
        artifact = TechAuditArtifact(project_id=project.id, project_slug=project.slug, domain=DOMAIN,
            audit_date="2026-12-26", run_id=audit.run_id, pages=[page(DOMAIN+"/a/", html(), ["gsc_connected"]), page(DOMAIN+"/b/", html(), ["sitemap"])])
        write_artifact(artifact, ws/"09_monitoring/tech_audits/filter_audit.json")
        audit.status, audit.artifact_filename = "COMPLETED", "filter_audit.json"
        store.save(audit)
        filtered = client.get(base+f"/audits/{audit.run_id}/pages", params={"q": "/a/", "source": "gsc_connected"}).json()
        assert filtered["total"] == 1 and filtered["items"][0]["url"] == DOMAIN+"/a/"
        assert "main_text_excerpt" not in filtered["items"][0]["metadata"]
        other = service.create_project(ProjectCreate(name="Other", slug="other-audit", domain="https://other.example.com"))
        assert client.get(f"/api/projects/{other.id}/monitoring/audits/{audit.run_id}").status_code == 404
    container.close()


def test_origin_cwv_is_not_used_as_url_field_failure(audit_env):
    rt, _, _, factory = audit_env
    record = CoreWebVitalsRecord(url=DOMAIN+"/", field_scope="ORIGIN", field_lcp_ms=9000, field_inp_ms=900,
        field_cls=.9, performance_score=25, lab_lcp_ms=10000, lab_cls=.4, data_source="crux_and_lab")
    rt.connector_factory = SimpleNamespace(create=lambda *a, **kw: SimpleNamespace(get_pagespeed_cwv=lambda *a, **kw: record))
    audit = create_run(rt, options(with_cwv=True))
    artifact = execute_run(rt, audit.run_id, http_factory=factory)
    assert artifact.cwv_field_count == 0
    assert artifact.cwv_status == "INSUFFICIENT_DATA"
    assert not any(i.rule_id == "performance.field_cwv" for i in artifact.issues)
    assert artifact.cwv_records[0].field_scope == "ORIGIN" and artifact.cwv_records[0].lab_lcp_ms == 10000


def test_artifact_cache_does_not_leak_workflow_between_reads(tmp_path):
    from src.models.monitoring import TechAuditArtifact, TechAuditIssue
    from src.audit.runner import write_artifact
    path = tmp_path/"audit.json"
    artifact = TechAuditArtifact(project_id="p", project_slug="p", domain=DOMAIN, audit_date="2026-12-26",
        issues=[TechAuditIssue(url=DOMAIN, severity="HIGH", category="HTTP_ERROR", detail="x", recommendation="x")])
    write_artifact(artifact, path)
    first = load_audit_artifact(path)
    first.issues[0].workflow_status = "IN_PROGRESS"
    assert load_audit_artifact(path).issues[0].workflow_status == "OPEN"


def test_hreflang_aggregate_does_not_hide_failure_behind_later_pass():
    first = page(DOMAIN+"/a/", html("A").replace("</head>", '<link hreflang="en" href="/broken/"><link hreflang="vi" href="/ok/"></head>'))
    broken = AuditPage(url=DOMAIN+"/broken/", fetch_status="FETCHED", metadata={"status_code":404})
    ok = page(DOMAIN+"/ok/", html("B").replace("</head>", '<link hreflang="vi" href="/a/"></head>'))
    audit = AuditRun(project_id="p", project_slug="p", domain=DOMAIN, audit_date="2026-12-26", run_id="r")
    _, checks, _ = evaluate_deep([first, broken, ok], audit)
    matches = [c for c in checks if c.url == first.url and c.rule_id == "international.hreflang"]
    assert len(matches) == 1 and matches[0].status == "FAIL"


@pytest.mark.parametrize("budget", [0, 20])
def test_change_impact_missing_inspection_is_unknown_not_not_indexed(audit_env, budget):
    from datetime import date
    from src.clients.gsc_client import GSCConnector
    from src.stages.stage16_changelog_impact import record_change_log_entry, run_stage16_changelog_impact
    from src.models.monitoring import PerformanceSnapshotArtifact
    rt = audit_env[0]
    record_change_log_entry(rt, url=DOMAIN+"/a/", action_type="REFRESH", deployed_date=date(2026,12,1), baseline_clicks_28d=10)
    connector = GSCConnector()
    connector.inspect_url = lambda **kw: (_ for _ in ()).throw(RuntimeError("unavailable"))
    rt.connector_factory = SimpleNamespace(create=lambda *a, **kw: connector)
    snapshot = PerformanceSnapshotArtifact(project_id=rt.project.id, project_slug=rt.project.slug, domain=DOMAIN,
        snapshot_date="2026-12-26", current_start_date="2026-11-29", current_end_date="2026-12-26", prev_start_date="2026-11-01", prev_end_date="2026-11-28")
    summary = run_stage16_changelog_impact(rt, evaluation_date=date(2026,12,26), perf_snapshot=snapshot, max_url_inspections_per_day=budget)
    result = summary.newly_evaluated_reports[0]
    assert result.verdict == "UNKNOWN_INDEX" and result.is_indexed is None
    assert result.index_observation["source"] in ("BUDGET_NOT_AVAILABLE", "INSPECTION_ERROR")


def test_extended_options_survive_checkpoint_with_legacy_readable_envelope(audit_env):
    rt = audit_env[0]
    audit = create_run(rt, AuditOptions(source_window_days=45, max_render_urls=2))
    store = AuditStore(rt.workspace_dir, rt.project.id)
    with store.connect() as db:
        raw = json.loads(db.execute("SELECT data FROM runs WHERE run_id=?", (audit.run_id,)).fetchone()[0])
    assert "source_window_days" not in raw["options"]
    assert raw["options_extension"]["source_window_days"] == 45
    restored = store.get(audit.run_id)
    assert restored.options.source_window_days == 45 and restored.options.max_render_urls == 2
    store.request_control(audit.run_id, "pause")
    assert store.get(audit.run_id).options.source_window_days == 45


def test_csv_fallback_is_not_stamped_as_fresh_api_period(audit_env):
    rt = audit_env[0]
    bind_sources(rt)
    old_create = rt.connector_factory.create
    def source(name, **kw):
        connector = old_create(name, **kw)
        if name == "gsc":
            connector.last_query_meta["source"] = "csv"
        return connector
    rt.connector_factory = SimpleNamespace(create=source)
    audit = run(audit_env)
    source = next(s for s in audit.sources if s.name == "gsc_connected")
    assert source.acquisition == "CSV" and source.status == "PARTIAL"
    assert source.observed_at == "unknown" and source.period_start is None and source.period_end is None


def test_main_extraction_does_not_choose_first_testimonial_article():
    body = '<html><body><article>A short testimonial</article><div data-elementor-type="wp-page"><h1>Actual homepage</h1>' + ' '.join(f'service{i}' for i in range(180)) + '</div></body></html>'
    metadata = page(DOMAIN, body).metadata
    assert metadata["word_count"] >= 180 and "service179" in metadata["main_text_excerpt"]
    assert "testimonial" not in metadata["main_text_excerpt"]


def test_resume_reprocesses_html_from_old_content_extractor(audit_env):
    rt, _, calls, factory = audit_env
    audit = create_run(rt, options())
    store = AuditStore(rt.workspace_dir, rt.project.id)
    store.add_url(audit.run_id, DOMAIN+"/", "homepage", 0)
    store.record(audit.run_id, DOMAIN+"/", "FETCHED", {"status_code": 200, "is_html": True, "word_count": 33, "content_extractor_version": "main-v1"})
    audit.phase = "crawl"
    store.save(audit)
    result = execute_run(rt, audit.run_id, http_factory=factory)
    assert result.pages[0].metadata["content_extractor_version"] == "main-v2"
    assert calls.count(DOMAIN+"/") == 1


def test_inspection_missing_provider_fields_never_become_pass(respx_mock):
    from src.clients.gsc_client import GSCConnector
    connector = GSCConnector(cache_ttl_hours=0)
    connector._get_access_token = lambda: "token"
    respx_mock.post("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect").respond(200, json={"inspectionResult": {}})
    observed = connector.inspect_url(DOMAIN, DOMAIN+"/")
    assert observed["verdict"] == "UNKNOWN" and observed["mobile_usability_verdict"] == "UNKNOWN"
