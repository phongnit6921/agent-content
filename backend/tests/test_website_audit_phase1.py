"""Behavioral coverage for multi-source crawling, uncertainty, run control and verification."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from src.api.deps import build_container
from src.api.routes.dashboard import compute_tech_health_score, load_latest_tech_audit
from src.api.server import create_app
from src.audit.http import AuditHTTP, robots_allowed, url_key
from src.audit.runner import create_run, execute_run, metadata_from_response
from src.audit.store import AuditBusyError, AuditStore
from src.models.audit import AuditOptions, IndexationRule
from src.models.monitoring import TechAuditArtifact, TechAuditIssue
from src.models.project import ProjectCreate
from src.stages.monitoring_common import MonitoringRuntime

DOMAIN = "https://audit.example.com"


def html(title="Page", links="", *, noindex=False, canonical=""):
    robots = '<meta name="robots" content="noindex">' if noindex else ""
    canon = f'<link rel="canonical" href="{canonical}">' if canonical else ""
    return f"<html><head><title>{title}</title>{robots}{canon}</head><body><h1>{title}</h1>{links}</body></html>"


def sitemap(*paths):
    return "<urlset>" + "".join(f"<url><loc>{DOMAIN}{p}</loc></url>" for p in paths) + "</urlset>"


@pytest.fixture
def audit_env(isolated_env, monkeypatch):
    settings, _db, service = isolated_env
    project = service.create_project(ProjectCreate(name="Audit Test", slug="audit-phase1", domain=DOMAIN))
    calls = []
    routes = {"/": html("Home"), "/robots.txt": "User-agent: *\nAllow: /", "/sitemap.xml": sitemap()}
    # Unit/integration traffic is all MockTransport; no DNS or live services.
    monkeypatch.setattr("src.audit.http.assert_safe_public_http_url", lambda url, **kw: url)

    def handler(request):
        calls.append(str(request.url))
        path = request.url.raw_path.decode()
        entry = routes.get(path, (404, "Missing"))
        if callable(entry):
            return entry(request)
        if isinstance(entry, tuple):
            code, body, *headers = entry
            return httpx.Response(code, text=body, headers=headers[0] if headers else {"content-type": "text/html"})
        return httpx.Response(200, text=entry, headers={"content-type": "text/plain" if path == "/robots.txt" else "text/html"})

    factory = lambda domain, delay: AuditHTTP(domain, 0, transport=httpx.MockTransport(handler))
    runtime = MonitoringRuntime(settings=settings, project=project, project_service=service,
        ai_router=None, connector_factory=SimpleNamespace(create=lambda *a, **k: (_ for _ in ()).throw(AssertionError("No AI/API needed"))))
    return runtime, routes, calls, factory


def run_audit(env, **kwargs):
    runtime, _routes, _calls, factory = env
    kwargs.setdefault("with_render", False)  # Browser behavior is covered separately in phase 2/3 tests.
    options = AuditOptions(request_delay_seconds=0, **kwargs)
    run = create_run(runtime, options, date(2026, 12, 26))
    return execute_run(runtime, run.run_id, http_factory=factory)


def test_discovers_links_outside_sitemap_and_preserves_variants(audit_env):
    rt, routes, calls, _factory = audit_env
    routes["/"] = html("Home", '<a href="/hidden/">Hidden</a><a href="/v">v</a><a href="/v/">v slash</a><a href="/v?utm_source=x">tracking</a>')
    routes["/hidden/"] = html("Hidden", '<a href="/nested/">Nested</a>')
    routes["/nested/"] = html("Nested")
    routes["/v"] = (301, "", {"location": "/v/"})
    routes["/v/"] = html("Variant")
    routes["/v?utm_source=x"] = html("Tracking", canonical="/v/")
    result = run_audit(audit_env)
    pages = {p.url: p for p in result.pages}
    assert DOMAIN + "/nested/" in pages
    assert pages[DOMAIN + "/nested/"].depth == 2
    assert pages[DOMAIN + "/hidden/"].sources == ["internal_link"]
    assert all(DOMAIN + suffix in pages for suffix in ("/v", "/v/", "/v?utm_source=x"))
    assert pages[DOMAIN + "/v"].metadata["initial_status_code"] == 301
    assert pages[DOMAIN + "/v"].metadata["final_url"] == DOMAIN + "/v/"
    assert result.graph_complete
    assert result.ruleset_version == "phase3.1"
    assert result.run_id
    assert result.cwv_status == "NOT_CHECKED"
    assert any(s.name == "gsc_snapshot" and s.status == "MISSING" for s in result.sources)
    assert all("No AI" not in c for c in calls)


def test_intent_noindex_and_canonical_target_evidence(audit_env):
    _rt, routes, _calls, _factory = audit_env
    routes["/sitemap.xml"] = sitemap("/exclude/", "/service/", "/canonical/", "/broken/")
    routes["/exclude/"] = html("Search", noindex=True)
    routes["/service/"] = html("Service", noindex=True)
    routes["/canonical/"] = html("Canonical", canonical="/broken/")
    result = run_audit(audit_env, indexation_rules=[IndexationRule(pattern="/exclude/*", expected="exclude")])
    assert not any(i.rule_id == "index.noindex" and i.url.endswith("/exclude/") for i in result.issues)
    issue = next(i for i in result.issues if i.rule_id == "index.noindex" and i.url.endswith("/service/"))
    assert issue.check_status == "FAIL" and issue.evidence_refs and issue.finding_id
    assert any(i.rule_id == "canonical.target" and i.url.endswith("/canonical/") for i in result.issues)
    assert all(p.google_index_status == "NOT_CHECKED" for p in result.pages)


def test_partial_crawl_prioritizes_home_and_never_confirms_orphan(audit_env):
    _rt, routes, _calls, _factory = audit_env
    routes["/sitemap.xml"] = sitemap(*(f"/p-{i}/" for i in range(10)))
    routes["/p-0/"] = html("Article")
    result = run_audit(audit_env, max_urls=2, concurrency=1)
    assert result.crawled_url_count == 2
    assert result.known_url_count == 11
    assert result.crawl_coverage_pct == 18.2
    assert result.pages[0].url == DOMAIN + "/"
    assert result.is_partial_crawl and not result.graph_complete
    assert "url_budget" in result.stop_reasons
    assert not any(i.category == "ORPHAN_PAGE" for i in result.issues)
    assert all(i.check_status == "NEEDS_REVIEW" for i in result.issues if i.category == "SUSPECTED_ORPHAN_PAGE")


def test_robots_block_and_redirect_are_respected_before_fetch(audit_env):
    _rt, routes, calls, _factory = audit_env
    routes["/robots.txt"] = "User-agent: *\nDisallow: /secret/\nUser-agent: Googlebot\nDisallow: /"
    routes["/"] = html("Home", '<a href="/secret/">Secret</a><a href="/go/">Go</a>')
    routes["/go/"] = (302, "", {"location": "/secret/"})
    result = run_audit(audit_env)
    assert DOMAIN + "/secret/" not in calls
    assert any(p.url.endswith("/secret/") and p.fetch_status == "BLOCKED" for p in result.pages)
    assert result.health_status == "BLOCKED"
    assert result.health_score <= 49
    assert any(i.rule_id == "robots.googlebot" and i.severity == "CRITICAL" for i in result.issues)


def test_psI_429_is_collection_error_without_site_penalty(audit_env):
    rt, _routes, _calls, factory = audit_env
    def fail(*a, **k):
        req = httpx.Request("GET", "https://pagespeed.example/api?key=do-not-serialize")
        raise httpx.HTTPStatusError("provider error", request=req, response=httpx.Response(429, request=req))
    rt.connector_factory = SimpleNamespace(create=lambda *a, **k: SimpleNamespace(get_pagespeed_cwv=fail))
    run = create_run(rt, AuditOptions(with_cwv=True, request_delay_seconds=0))
    result = execute_run(rt, run.run_id, http_factory=factory)
    assert result.cwv_status == "INSUFFICIENT_DATA"
    assert not result.cwv_checked
    assert not any(i.category == "CWV_POOR" for i in result.issues)
    assert any(e.source == "pagespeed" and e.code == "429" for e in result.collection_errors)
    assert compute_tech_health_score(result) == 100
    assert "do-not-serialize" not in result.model_dump_json()


def test_sources_isolation_query_budget_and_unique_run_files(audit_env):
    rt, routes, calls, _factory = audit_env
    source_file = rt.monitoring_dir / "url_sources.json"
    source_file.write_text(json.dumps({"project_id": rt.project.id, "ga4": [DOMAIN + "/ga/"], "cms": [DOMAIN + "/cms/"]}), encoding="utf-8")
    routes["/"] = html("Home", "".join(f'<a href="/search?q={i}">{i}</a>' for i in range(6)))
    routes["/ga/"] = html("GA")
    routes["/cms/"] = html("CMS")
    for i in range(6):
        routes[f"/search?q={i}"] = html(f"Search {i}")
    first = run_audit(audit_env, max_query_variants=2)
    assert len([u for u in calls if "/search?" in u]) == 2
    assert "query_variant_limit" in first.stop_reasons
    assert any(p.url.endswith("/ga/") and "ga4_import" in p.sources for p in first.pages)
    source_file.write_text(json.dumps({"project_id": "other-project", "ga4": [DOMAIN + "/foreign/"]}), encoding="utf-8")
    second = run_audit(audit_env, max_query_variants=2)
    assert not any(p.url.endswith("/foreign/") for p in second.pages)
    assert any(e.source == "ga4_import" for e in second.collection_errors)
    assert first.run_id != second.run_id
    assert len(list(rt.tech_audits_dir.glob("*_audit.json"))) == 2
    assert load_latest_tech_audit(rt.workspace_dir, rt.project.id).run_id == second.run_id


def test_pause_resume_recheck_and_failed_recheck_remains_pending(audit_env):
    rt, routes, _calls, factory = audit_env
    store = AuditStore(rt.workspace_dir, rt.project.id)
    routes["/"] = html("Home", noindex=True)
    run = create_run(rt, AuditOptions(request_delay_seconds=0))
    store.request_control(run.run_id, "pause")
    assert execute_run(rt, run.run_id, http_factory=factory) is None
    assert store.get(run.run_id).status == "PAUSED"
    store.resume(run.run_id)
    first = execute_run(rt, run.run_id, http_factory=factory)
    finding = next(i for i in first.issues if i.rule_id == "index.noindex")
    store.set_finding(finding.finding_id, "FIXED_PENDING_VERIFY")
    assert store.finding_states()[finding.finding_id]["status"] != "VERIFIED_RESOLVED"
    routes["/"] = lambda req: (_ for _ in ()).throw(httpx.ConnectError("Unavailable", request=req))
    retry = create_run(rt, AuditOptions(request_delay_seconds=0), parent_run_id=run.run_id)
    failed = execute_run(rt, retry.run_id, http_factory=factory)
    assert next(v for v in failed.verification_results if v.finding_id == finding.finding_id).status == "FIXED_PENDING_VERIFY"
    routes["/"] = html("Home")
    retry2 = create_run(rt, AuditOptions(request_delay_seconds=0), parent_run_id=run.run_id)
    fixed = execute_run(rt, retry2.run_id, http_factory=factory)
    assert next(v for v in fixed.verification_results if v.finding_id == finding.finding_id).status == "VERIFIED_RESOLVED"
    routes["/"] = html("Home", noindex=True)
    reopened = run_audit(audit_env)
    assert next(i for i in reopened.issues if i.finding_id == finding.finding_id).workflow_status == "REOPENED"


def test_atomic_run_claim_and_stale_recovery(audit_env):
    rt, _routes, _calls, _factory = audit_env
    store = AuditStore(rt.workspace_dir, rt.project.id)
    first = create_run(rt, AuditOptions())
    with pytest.raises(AuditBusyError):
        create_run(rt, AuditOptions())
    store.claim(first.run_id)
    with pytest.raises(AuditBusyError):
        store.claim(first.run_id)
    old = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
    with store.connect() as db:
        db.execute("UPDATE runs SET updated_at=? WHERE run_id=?", (old, first.run_id))
    store.recover_stale()
    assert store.get(first.run_id).status == "INTERRUPTED"
    store.resume(first.run_id)
    assert store.get(first.run_id).status == "QUEUED"


def test_robots_matching_and_header_scoping():
    text = "User-agent: *\nDisallow: /a*\nAllow: /abc$\nUser-agent: Googlebot\nDisallow: /private/\nUser-agent: Googlebot\nAllow: /private/public/"
    assert not robots_allowed(text, DOMAIN + "/abcd")
    assert robots_allowed(text, DOMAIN + "/abc")
    assert robots_allowed(text, DOMAIN + "/a", "Googlebot")
    assert not robots_allowed(text, DOMAIN + "/private/x", "Googlebot")
    assert robots_allowed(text, DOMAIN + "/private/public/x", "Googlebot")
    from src.audit.rules import robot_directives
    assert "noindex" not in robot_directives({"x_robots_tag": "bingbot: noindex, nofollow, googlebot: index, follow"})
    assert "noindex" in robot_directives({"robots_meta": [{"name": "googlebot", "content": "none"}]})
    assert url_key(DOMAIN + "/A/?b=2&a=1#hash") == DOMAIN + "/A/?b=2&a=1"


def test_http_redirect_scope_and_payload_limit(monkeypatch):
    monkeypatch.setattr("src.audit.http.assert_safe_public_http_url", lambda url, **kw: url)
    visited = []
    def transport(req):
        visited.append(str(req.url))
        if req.url.path == "/external":
            return httpx.Response(302, headers={"location": "http://127.0.0.1/private"})
        if req.url.path == "/loop":
            return httpx.Response(302, headers={"location": "/loop"})
        return httpx.Response(200, text="x" * 100)
    http = AuditHTTP(DOMAIN, 0, transport=httpx.MockTransport(transport))
    try:
        assert http.get(DOMAIN + "/external")["error"] == "REDIRECT_OUT_OF_SCOPE"
        assert http.get(DOMAIN + "/loop")["error"] == "REDIRECT_LOOP"
        assert http.get(DOMAIN + "/large", max_bytes=10)["error"] == "RESPONSE_TOO_LARGE"
        assert len(visited) == 3
    finally:
        http.close()


def test_legacy_pagespeed_error_no_longer_penalizes_health():
    artifact = TechAuditArtifact(project_id="p", project_slug="p", domain=DOMAIN, audit_date="2026-12-26", crawled_url_count=200,
        cwv_checked=False, severity_counts={"LOW": 8}, issues=[TechAuditIssue(url=DOMAIN, severity="LOW", category="CWV_POOR",
        detail="Không thể đo PageSpeed Insights: 429", recommendation="Check quota")])
    assert compute_tech_health_score(artifact) == 100


def test_default_crawl_exceeds_200_and_groups_technical_tickets(audit_env):
    _rt, routes, _calls, _factory = audit_env
    paths = [f"/service-{i}/" for i in range(273)]
    routes["/sitemap.xml"] = sitemap(*paths)
    routes["/"] = html("Home", "".join(f'<a href="{p}">{p}</a>' for p in paths))
    for i, path in enumerate(paths):
        routes[path] = html(f"Service {i}", noindex=True)
    result = run_audit(audit_env)
    assert result.crawled_url_count == 274
    assert result.crawl_coverage_pct == 100
    incident = next(i for i in result.incidents if i.rule_id == "index.noindex")
    assert incident.affected_count == 273
    assert incident.cause_status == "HYPOTHESIS"
    from src.stages.stage18_tickets_alerting import generate_action_tickets
    tickets = generate_action_tickets(project_id=result.project_id, project_slug=result.project_slug,
        domain=DOMAIN, created_date="2026-12-26", tech_audit=result)
    assert tickets.summary_counts["FIX_TECH"] == 1
    assert len(tickets.tickets[0].supporting_metrics["affected_urls"]) == 273


def test_mid_crawl_pause_preserves_fetched_pages(audit_env):
    rt, routes, calls, factory = audit_env
    run = create_run(rt, AuditOptions(concurrency=1, request_delay_seconds=0, with_render=False))
    store = AuditStore(rt.workspace_dir, rt.project.id)
    def pause_home(request):
        store.request_control(run.run_id, "pause")
        return httpx.Response(200, text=html("Home", '<a href="/later/">Later</a>'), headers={"content-type": "text/html"})
    routes["/"] = pause_home
    routes["/later/"] = html("Later")
    assert execute_run(rt, run.run_id, http_factory=factory) is None
    assert store.get(run.run_id).fetched_urls == 1
    store.resume(run.run_id)
    result = execute_run(rt, run.run_id, http_factory=factory)
    assert result.crawled_url_count == 2
    assert calls.count(DOMAIN + "/") == 1


def test_missing_optional_pagespeed_config_cannot_fail_core_audit(audit_env):
    result = run_audit(audit_env, with_cwv=True)
    assert result.run_status == "COMPLETED"
    assert result.cwv_status == "INSUFFICIENT_DATA"
    assert result.health_score == 100
    assert any(e.code == "CONFIGURATION" for e in result.collection_errors)


def test_bot_challenge_does_not_resolve_previous_noindex(audit_env):
    rt, routes, _calls, factory = audit_env
    routes["/"] = html("Home", noindex=True)
    initial = run_audit(audit_env)
    issue = next(i for i in initial.issues if i.rule_id == "index.noindex")
    routes["/"] = "<title>Just a moment...</title><p>Enable JavaScript and cookies to continue</p>"
    run = create_run(rt, AuditOptions(), parent_run_id=initial.run_id)
    result = execute_run(rt, run.run_id, http_factory=factory)
    assert any(i.rule_id == "access.challenge" for i in result.issues)
    assert next(v for v in result.verification_results if v.finding_id == issue.finding_id).status == "FIXED_PENDING_VERIFY"


def test_saved_config_is_used_by_legacy_stage_entrypoint(audit_env, monkeypatch):
    rt, routes, _calls, factory = audit_env
    routes["/"] = html("Home", noindex=True)
    path = rt.monitoring_dir / "audit_config.json"
    path.write_text(json.dumps({"project_id": rt.project.id, "options": {"max_urls": 2, "indexation_rules": [{"pattern": "/", "expected": "exclude"}]}}), encoding="utf-8")
    from src.stages import stage15_tech_audit as stage
    monkeypatch.setattr(stage, "run_audit", lambda runtime, *, options, audit_date: execute_run(runtime, create_run(runtime, options, audit_date).run_id, http_factory=factory))
    result = stage.run_stage15_tech_audit(rt, with_cwv=False)
    assert not any(i.rule_id == "index.noindex" for i in result.issues)
    assert result.pages[0].expected_indexation == "exclude"


def test_private_destination_is_rejected_before_transport(monkeypatch):
    monkeypatch.delenv("ALLOW_PRIVATE_SCRAPE_HOSTS", raising=False)
    calls = []
    http = AuditHTTP("http://127.0.0.1", 0, transport=httpx.MockTransport(lambda req: calls.append(req)))
    try:
        result = http.get("http://127.0.0.1/metadata")
        assert result["status_code"] == 0
        assert not calls
    finally:
        http.close()


def test_api_runs_in_background_and_enforces_project_boundaries(audit_env, monkeypatch):
    rt, routes, calls, factory = audit_env
    container = build_container(settings=rt.settings)
    # Same deterministic engine, injected HTTP transport; no live traffic or AI.
    monkeypatch.setattr("src.api.routes.monitoring.execute_run", lambda runtime, run_id: execute_run(runtime, run_id, http_factory=factory))
    other = container.project_service.create_project(ProjectCreate(name="Other", slug="other-audit", domain="https://other.example.com"))
    try:
        app = create_app(container=container)
        with TestClient(app) as client:
            prefix = f"/api/projects/{rt.project.id}/monitoring"
            config = client.get(prefix + "/audit-config")
            assert config.status_code == 200
            assert config.json()["options"]["max_urls"] == 5000
            response = client.post(prefix + "/audits", json={"request_delay_seconds": 0})
            assert response.status_code == 202
            run_id = response.json()["run_id"]
            container.task_runner.wait_all()
            detail = client.get(prefix + f"/audits/{run_id}")
            assert detail.json()["run"]["status"] == "COMPLETED"
            assert detail.json()["artifact"]["run_id"] == run_id
            assert "pages" not in detail.json()["artifact"]
            assert client.get(prefix + f"/audits/{run_id}/pages").json()["total"] == 1
            assert client.get(prefix + f"/audits/{run_id}/evidence", params={"url": DOMAIN + "/"}).status_code == 200
            assert client.get(f"/api/projects/{other.id}/monitoring/audits/{run_id}").status_code == 404
            assert client.patch(prefix + f"/audits/{run_id}/findings/fake", json={"status": "VERIFIED_RESOLVED"}).status_code == 422
            assert client.post(prefix + "/audits", json={"seed_urls": ["file:///private"]}).status_code == 422
            retry = client.post(prefix + f"/audits/{run_id}/recheck")
            assert retry.status_code == 202 and retry.json()["parent_run_id"] == run_id
            container.task_runner.wait_all()
    finally:
        container.close()


def test_core_seeds_preserve_trailing_slash_and_drop_legacy_core_ghosts(audit_env):
    from src.audit.runner import write_artifact
    from src.models.audit import AuditPage
    from src.models.roadmap import RoadmapArtifact, RoadmapNode

    rt, routes, calls, _factory = audit_env
    roadmap = RoadmapArtifact(
        project_id=rt.project.id,
        project_slug=rt.project.slug,
        domain=DOMAIN,
        nodes=[
            RoadmapNode(
                node_id="n1",
                cluster_id="c1",
                role="PILLAR",
                section="CORE",
                main_keyword="kham tong quat",
                target_url=DOMAIN + "/pillar-guide/",
                action_tag="KEEP",
            ),
            RoadmapNode(
                node_id="n2",
                cluster_id="c1",
                role="SUPPORTING",
                section="CORE",
                main_keyword="goi kham",
                target_url="",
                action_tag="NEW",
            ),
        ],
    )
    rt.roadmap_path.write_text(roadmap.model_dump_json(indent=2), encoding="utf-8")

    # Simulate a legacy audit artifact that contained synthetic no-slash `core` duplicates
    # alongside a genuine non-slash URL discovered via internal link.
    legacy = TechAuditArtifact(
        project_id=rt.project.id,
        project_slug=rt.project.slug,
        domain=DOMAIN,
        audit_date="2026-12-25",
        run_id="legacy-run-1",
        run_status="COMPLETED",
        pages=[
            AuditPage(
                url=DOMAIN + "/pillar-guide",
                sources=["core"],
                fetch_status="FETCHED",
                metadata={"initial_status_code": 301, "status_code": 200, "final_url": DOMAIN + "/pillar-guide/"},
            ),
            AuditPage(
                url=DOMAIN + "/pillar-guide/",
                sources=["sitemap", "internal_link"],
                fetch_status="FETCHED",
                metadata={"initial_status_code": 200, "status_code": 200, "final_url": DOMAIN + "/pillar-guide/"},
            ),
            AuditPage(
                url=DOMAIN + "/queued-core-ghost",
                sources=["core"],
                fetch_status="QUEUED",
                metadata={},
            ),
            AuditPage(
                url=DOMAIN + "/queued-core-ghost/",
                sources=["sitemap"],
                fetch_status="FETCHED",
                metadata={"initial_status_code": 200, "status_code": 200, "final_url": DOMAIN + "/queued-core-ghost/"},
            ),
            AuditPage(
                url=DOMAIN + "/real-noslash",
                sources=["internal_link"],
                fetch_status="FETCHED",
                metadata={"initial_status_code": 301, "status_code": 200, "final_url": DOMAIN + "/real-noslash/"},
            ),
        ],
    )
    write_artifact(legacy, rt.tech_audits_dir / "2026-12-25_000000_legacy_audit.json")

    routes["/"] = html("Home", '<a href="/pillar-guide/">Pillar</a>')
    routes["/pillar-guide"] = (301, "", {"location": "/pillar-guide/"})
    routes["/pillar-guide/"] = html("Pillar Guide")
    routes["/queued-core-ghost"] = (301, "", {"location": "/queued-core-ghost/"})
    routes["/queued-core-ghost/"] = html("Queued Ghost Real")
    routes["/real-noslash"] = (301, "", {"location": "/real-noslash/"})
    routes["/real-noslash/"] = html("Real NoSlash Target")

    # Stage 14 normalized helper stays slash-stripped for membership matching.
    assert DOMAIN + "/pillar-guide" in rt.load_core_and_pillar_urls()
    assert DOMAIN + "/pillar-guide/" in rt.load_core_and_pillar_seed_urls()

    result = run_audit(audit_env)
    pages = {p.url: p for p in result.pages}

    # The real trailing-slash pillar URL is crawled with `core` source and zero 301s.
    assert DOMAIN + "/pillar-guide/" in pages
    assert "core" in pages[DOMAIN + "/pillar-guide/"].sources
    assert pages[DOMAIN + "/pillar-guide/"].metadata["initial_status_code"] == 200

    # Neither the new seed loader nor history re-introduces legacy no-slash `core` ghosts.
    assert DOMAIN + "/pillar-guide" not in pages
    assert DOMAIN + "/pillar-guide" not in calls
    assert DOMAIN + "/queued-core-ghost" not in pages
    assert DOMAIN + "/queued-core-ghost" not in calls

    # Legitimate non-slash URLs from real discovery sources are still kept in history.
    assert DOMAIN + "/real-noslash" in pages
    assert "history" in pages[DOMAIN + "/real-noslash"].sources
