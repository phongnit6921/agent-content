"""Technical Audit, Performance Decay, Competitor Watch & Action Tickets routes (Module 3)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
import csv
import io

from src.api.deps import AppContainer, get_container, resolve_project
from src.api.routes.dashboard import (
    compute_tech_health_score,
    load_change_log,
    load_latest_perf_snapshot,
    load_latest_tech_audit,
    tech_health_status,
)
from src.api.schemas import (
    MonitoringLatestResponse,
    MonitoringRunRequest,
    MonitoringRunResponse,
)
from src.models.monitoring import (
    ActionTicketsArtifact,
    CompetitorDiff,
    CompetitorSitemapSnapshot,
)
from src.stages.monitoring_common import (
    COMPETITOR_SITEMAPS_SUBDIR,
    MONITORING_SUBDIR,
    REPORTS_SUBDIR,
    TICKETS_SUBDIR,
)
from src.stages.monitoring_pipeline import run_log_change_pipeline, run_monitoring_pipeline
from src.stages.monitoring_common import MonitoringRuntime
from src.audit.catalog import PILLAR_META, RULE_CATALOG, SCAN_MODES, SITE_PROFILES
from src.audit.checklist_v2 import CHECKLIST_V2, V2_PILLARS, build_checklist_v2_report
from src.audit.diagnostics import build_grouped_issues
from src.audit.rules import compute_pillar_health
from src.audit.runner import create_run, execute_run
from src.audit.artifacts import load_audit_artifact
from src.audit.http import allowed_url
from src.audit.store import AuditStore, AuditBusyError
from src.models.audit import AuditOptions, AuditInputs, utc_now
from src.models.monitoring import TechAuditArtifact
from src.utils.exporters import read_json_artifact

router = APIRouter(prefix="/api/projects/{project_id}/monitoring", tags=["Monitoring"])


def _load_latest_competitor_diffs(ws: Path, project_id: str) -> list[CompetitorDiff]:
    comp_dir = ws / MONITORING_SUBDIR / COMPETITOR_SITEMAPS_SUBDIR
    if not comp_dir.is_dir():
        return []
    latest_by_domain: dict[str, CompetitorDiff] = {}
    for fp in sorted(comp_dir.glob("*.json")):
        try:
            snap = read_json_artifact(CompetitorSitemapSnapshot, fp)
            if snap.project_id and snap.project_id != project_id:
                continue
            latest_by_domain[snap.competitor_domain] = snap.diff
        except Exception:
            continue
    return list(latest_by_domain.values())


def _load_latest_tickets(ws: Path, project_id: str) -> ActionTicketsArtifact | None:
    t_dir = ws / MONITORING_SUBDIR / TICKETS_SUBDIR
    if not t_dir.is_dir():
        return None
    files = [
        p
        for p in sorted(t_dir.glob("*_action_tickets.json"))
        if not p.name.startswith("manual_")
    ]
    if not files:
        files = sorted(t_dir.glob("*_action_tickets.json"))
    if not files:
        return None
    try:
        art = read_json_artifact(ActionTicketsArtifact, files[-1])
        if art.project_id and art.project_id != project_id:
            return None
        return art
    except Exception:
        return None


def _load_latest_weekly_report(ws: Path) -> tuple[str, str | None]:
    r_dir = ws / MONITORING_SUBDIR / REPORTS_SUBDIR
    if not r_dir.is_dir():
        return "", None
    files = sorted(r_dir.glob("*_weekly_report.md"))
    if not files:
        return "", None
    latest = files[-1]
    report_date = latest.name.replace("_weekly_report.md", "")
    return latest.read_text(encoding="utf-8", errors="ignore"), report_date


@router.get("/latest", response_model=MonitoringLatestResponse)
def get_latest_monitoring(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> MonitoringLatestResponse:
    """Return latest read-only Module 3 artifacts strictly isolated to `project_id`."""
    project = resolve_project(project_id, container)
    ws = container.project_service.project_workspace_dir(project.slug)

    perf = load_latest_perf_snapshot(ws, project.id)
    audit = load_latest_tech_audit(ws, project.id)
    changelog = load_change_log(ws, project.id)
    comp_diffs = _load_latest_competitor_diffs(ws, project.id)
    tickets = _load_latest_tickets(ws, project.id)
    weekly_md, weekly_date = _load_latest_weekly_report(ws)

    has_data = any(
        x is not None for x in (perf, audit, changelog, tickets)
    ) or bool(comp_diffs or weekly_md)

    th_score = compute_tech_health_score(audit)
    return MonitoringLatestResponse(
        project_id=project.id,
        project_slug=project.slug,
        domain=project.domain,
        has_data=has_data,
        tech_health_score=th_score,
        tech_health_status=tech_health_status(audit),
        perf_snapshot=perf,
        tech_audit=audit.model_copy(update={"pages": [], "checks": []}) if audit else None,
        change_log=changelog,
        competitor_diffs=comp_diffs,
        tickets_artifact=tickets,
        weekly_report_markdown=weekly_md,
        weekly_report_date=weekly_date,
    )


def _audit_runtime(project_id: str, container: AppContainer) -> MonitoringRuntime:
    project = resolve_project(project_id, container)
    return MonitoringRuntime(settings=container.settings, project=project,
        project_service=container.project_service, ai_router=container.ai_router,
        connector_factory=container.connector_factory)


def _audit_store(runtime: MonitoringRuntime) -> AuditStore:
    return AuditStore(runtime.workspace_dir, runtime.project.id)


def _submit_audit(runtime: MonitoringRuntime, container: AppContainer, options: AuditOptions, parent: str | None = None):
    if any(not allowed_url(url, runtime.load_source_context().domain) for url in options.seed_urls):
        raise HTTPException(422, "URL bổ sung phải thuộc domain dự án hoặc biến thể www của domain này.")
    try:
        run = create_run(runtime, options, parent_run_id=parent)
    except AuditBusyError as exc:
        raise HTTPException(409, str(exc)) from exc
    try:
        container.task_runner.submit(f"monitoring:{runtime.project.id}:audit:{run.run_id}", execute_run, runtime, run.run_id)
    except Exception:
        run.status, run.error = "FAILED", "Không khởi động được tác vụ nền."
        _audit_store(runtime).save(run)
        raise
    return run


class AuditConfig(BaseModel):
    project_id: str
    options: AuditOptions = Field(default_factory=AuditOptions)


@router.get("/audit-config")
def get_audit_config(project_id: str, container: AppContainer = Depends(get_container)) -> AuditConfig:
    runtime = _audit_runtime(project_id, container)
    path = runtime.monitoring_dir / "audit_config.json"
    if path.is_file():
        config = AuditConfig.model_validate_json(path.read_text(encoding="utf-8"))
        runtime.enforce_project_isolation(config.project_id, path.name)
        return config
    return AuditConfig(project_id=runtime.project.id)


@router.get("/audit-capabilities")
def get_audit_capabilities(project_id: str, container: AppContainer = Depends(get_container)):
    runtime = _audit_runtime(project_id, container)
    rows = runtime.project_service.list_project_connectors(runtime.project.id)
    result = []
    for name in ("gsc", "ga4", "wordpress"):
        row = next((r for r in rows if r.connector_name == name), None)
        keys = {"gsc": ("gsc_property", "property_url", "site_url"), "ga4": ("property_id",), "wordpress": ("site_url",)}[name]
        configured = bool(row and any(row.config.get(k) for k in keys))
        result.append({"name": name, "connection_status": "CONFIGURED" if configured else "NOT_CONFIGURED",
            "detail": "Sẽ kiểm tra quyền truy cập khi chạy audit." if configured else "Chưa có thuộc tính/site được chọn trong dự án."})
    browser = False
    try:
        from src.audit.rendering import configure_browser_cache
        configure_browser_cache()
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = Path(p.chromium.executable_path).is_file()
    except Exception:
        pass
    return {
        "connectors": result,
        "render_available": browser,
        "logs": "IMPORT_REQUIRED",
        "visibility": "MEASURED_OBSERVATIONS_IMPORT",
        "site_profiles": list(SITE_PROFILES.values()),
        "scan_modes": list(SCAN_MODES.values()),
        "pillars": PILLAR_META,
        "pillars_v2": V2_PILLARS,
        "checklist_v2_catalog": CHECKLIST_V2,
        "rule_catalog": RULE_CATALOG,
    }


@router.get("/audit-inputs")
def get_audit_inputs(project_id: str, container: AppContainer = Depends(get_container)):
    from src.audit.collectors import read_inputs
    runtime = _audit_runtime(project_id, container)
    return {"project_id": runtime.project.id, "data": read_inputs(runtime)}


@router.put("/audit-inputs")
def put_audit_inputs(project_id: str, data: AuditInputs, container: AppContainer = Depends(get_container)):
    from src.utils.net_safety import assert_safe_public_http_url
    runtime = _audit_runtime(project_id, container)
    domain = runtime.load_source_context().domain
    try:
        for row in data.logs:
            assert_safe_public_http_url(row.url)
            if not allowed_url(row.url, domain):
                raise ValueError("URL log phải thuộc website dự án.")
            if row.verification == "provider_verified" and not row.verification_evidence:
                raise ValueError("Log xác minh bởi nhà cung cấp cần có bằng chứng xác minh.")
        for row in data.visibility:
            for url in row.citation_urls:
                assert_safe_public_http_url(url)
    except Exception as exc:
        raise HTTPException(422, "URL nhập không hợp lệ/ngoài phạm vi hoặc log thiếu bằng chứng xác minh.") from exc
    payload = {"project_id": runtime.project.id, "updated_at": utc_now(), "data": data.model_dump(mode="json")}
    path = runtime.monitoring_dir / "audit_inputs.json"
    temporary = path.with_suffix(".tmp")
    import json
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)
    return {"project_id": runtime.project.id, "logs": len(data.logs), "visibility": len(data.visibility), "updated_at": payload["updated_at"]}


@router.put("/audit-config")
def put_audit_config(project_id: str, options: AuditOptions, container: AppContainer = Depends(get_container)) -> AuditConfig:
    from src.utils.exporters import write_json_artifact
    runtime = _audit_runtime(project_id, container)
    config = AuditConfig(project_id=runtime.project.id, options=options)
    write_json_artifact(config, runtime.monitoring_dir / "audit_config.json")
    return config


@router.post("/audits", status_code=202)
def start_website_audit(project_id: str, options: AuditOptions | None = None, container: AppContainer = Depends(get_container)):
    runtime = _audit_runtime(project_id, container)
    return _submit_audit(runtime, container, options or get_audit_config(project_id, container).options)


@router.get("/audits")
def list_website_audits(project_id: str, container: AppContainer = Depends(get_container)):
    return [r.model_dump(exclude={"source_metrics"}) for r in _audit_store(_audit_runtime(project_id, container)).list_runs()]


def _run_artifact(runtime: MonitoringRuntime, run):
    if not run.artifact_filename:
        return None
    if Path(run.artifact_filename).name != run.artifact_filename:
        raise ValueError("Invalid artifact filename.")
    artifact = load_audit_artifact(runtime.tech_audits_dir / run.artifact_filename)
    runtime.enforce_project_isolation(artifact.project_id, run.artifact_filename)
    states = _audit_store(runtime).finding_states()
    for issue in artifact.issues:
        if issue.finding_id in states:
            issue.workflow_status = states[issue.finding_id]["status"]
    if not artifact.health_pillars and (artifact.checks or artifact.issues):
        artifact.health_pillars = compute_pillar_health(artifact.checks, artifact.issues)
    if "grouped_issues" not in artifact.diagnostics and artifact.issues:
        artifact.diagnostics = {
            **artifact.diagnostics,
            "grouped_issues": build_grouped_issues(artifact.issues, artifact.pages),
        }
    # Always refresh checklist_v2 so workflow_status updates & historical artifacts work seamlessly in v2 UI
    artifact.checklist_v2 = build_checklist_v2_report(artifact)
    return artifact


@router.get("/audits/{run_id}")
def get_website_audit(project_id: str, run_id: str, container: AppContainer = Depends(get_container)):
    runtime = _audit_runtime(project_id, container)
    store = _audit_store(runtime)
    store.recover_stale()
    run = store.get(run_id)
    artifact = _run_artifact(runtime, run)
    return {"run": run.model_dump(exclude={"source_metrics"}), "artifact": artifact.model_dump(exclude={"pages", "checks"}) if artifact else None}


def _filter_audit_pages(pages, *, q: str = "", source: str = "", state: str = "", template: str = ""):
    q_cf = q.casefold().strip()
    filtered = []
    for p in pages:
        if q_cf and q_cf not in p.url.casefold() and q_cf not in str(p.metadata.get("title") or "").casefold():
            continue
        if source and source not in p.sources:
            continue
        if template and p.metadata.get("template_id") != template and p.metadata.get("template_label") != template:
            continue
        if state:
            code = int(p.metadata.get("status_code") or 0)
            hops = bool(p.metadata.get("redirect_hops"))
            if state == "REDIRECT" and not hops:
                continue
            elif state == "ERROR_4XX" and not (400 <= code < 500):
                continue
            elif state == "ERROR_5XX" and not (code >= 500):
                continue
            elif state == "INDEXABLE" and not (
                p.fetch_status == "FETCHED" and code == 200 and not hops and p.observed_indexability == "ALLOWED"
            ):
                continue
            elif state not in ("REDIRECT", "ERROR_4XX", "ERROR_5XX", "INDEXABLE") and state not in (
                p.fetch_status, p.observed_indexability, p.google_index_status
            ):
                continue
        filtered.append(p)
    return filtered


@router.get("/audits/{run_id}/pages")
def get_website_audit_pages(
    project_id: str,
    run_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    q: str = "",
    source: str = "",
    state: str = "",
    template: str = "",
    sort: str = "",
    container: AppContainer = Depends(get_container),
):
    runtime = _audit_runtime(project_id, container)
    store = _audit_store(runtime)
    run = store.get(run_id)
    artifact = _run_artifact(runtime, run)
    pages = artifact.pages if artifact else store.rows(run_id)
    if artifact:
        pages = _filter_audit_pages(pages, q=q, source=source, state=state, template=template)
        if sort == "inbound_desc":
            pages.sort(key=lambda p: -len(p.inbound_urls))
        elif sort == "depth_desc":
            pages.sort(key=lambda p: -(p.depth if p.depth is not None else -1))
        elif sort == "ttfb_desc":
            pages.sort(key=lambda p: -(float(p.metadata.get("ttfb_ms") or -1)))
        elif sort == "words_asc":
            pages.sort(key=lambda p: int(p.metadata.get("word_count") or 0))
        keep_keys = (
            "status_code", "initial_status_code", "final_url", "title", "template_id",
            "template_label", "source_metrics", "inspection", "word_count", "ttfb_ms",
            "h1_count", "images_missing_alt", "meta_description", "redirect_hops",
            "is_money_page", "dom_nodes_count", "blocking_head_js_count", "images_total",
            "images_missing_dimensions", "external_links_count",
        )
        selected = [
            p.model_copy(update={"metadata": {k: v for k, v in p.metadata.items() if k in keep_keys}})
            for p in pages[offset:offset + limit]
        ]
        return {"total": len(pages), "items": selected}
    return {"total": len(pages), "items": pages[offset:offset + limit]}


@router.get("/audits/{run_id}/pages/export.csv")
def export_website_audit_pages_csv(
    project_id: str,
    run_id: str,
    q: str = "",
    source: str = "",
    state: str = "",
    template: str = "",
    container: AppContainer = Depends(get_container),
):
    """Export 01_All_Pages_Technical_Audit.csv (full 38+ agency columns, UTF-8 BOM, formula-safe)."""
    from src.audit.reports import export_all_pages_csv
    runtime = _audit_runtime(project_id, container)
    artifact = _run_artifact(runtime, _audit_store(runtime).get(run_id))
    if not artifact:
        raise HTTPException(409, "Audit chưa hoàn tất.")
    pages = _filter_audit_pages(artifact.pages, q=q, source=source, state=state, template=template)
    csv_text = export_all_pages_csv(artifact, pages)
    filename = f"01_All_Pages_Technical_Audit_{artifact.project_slug}_{artifact.audit_date}.csv"
    return StreamingResponse(
        iter([csv_text]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/audits/{run_id}/exports/links.csv")
def export_website_audit_links_csv(
    project_id: str,
    run_id: str,
    container: AppContainer = Depends(get_container),
):
    """Export 02_Broken_And_Redirect_Links.csv (Internal + External broken/redirect links with Zone & Occurrences)."""
    from src.audit.reports import export_links_csv
    runtime = _audit_runtime(project_id, container)
    artifact = _run_artifact(runtime, _audit_store(runtime).get(run_id))
    if not artifact:
        raise HTTPException(409, "Audit chưa hoàn tất.")
    csv_text = export_links_csv(artifact)
    filename = f"02_Broken_And_Redirect_Links_{artifact.project_slug}_{artifact.audit_date}.csv"
    return StreamingResponse(
        iter([csv_text]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/audits/{run_id}/exports/images.csv")
def export_website_audit_images_csv(
    project_id: str,
    run_id: str,
    container: AppContainer = Depends(get_container),
):
    """Export 03_Image_Issues.csv (Broken 404/403, heavy >=200KB, non-WebP, hotlink, missing alt/dimensions)."""
    from src.audit.reports import export_images_csv
    runtime = _audit_runtime(project_id, container)
    artifact = _run_artifact(runtime, _audit_store(runtime).get(run_id))
    if not artifact:
        raise HTTPException(409, "Audit chưa hoàn tất.")
    csv_text = export_images_csv(artifact)
    filename = f"03_Image_Issues_{artifact.project_slug}_{artifact.audit_date}.csv"
    return StreamingResponse(
        iter([csv_text]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/audits/{run_id}/exports/report.md")
def export_website_audit_report_md(
    project_id: str,
    run_id: str,
    as_json: bool = Query(False),
    container: AppContainer = Depends(get_container),
):
    """Generate full Agency Technical SEO & GEO Audit Report (.md) with multi-run Scorecard progression."""
    from src.audit.reports import generate_technical_audit_report
    runtime = _audit_runtime(project_id, container)
    store = _audit_store(runtime)
    run = store.get(run_id)
    artifact = _run_artifact(runtime, run)
    if not artifact:
        raise HTTPException(409, "Audit chưa hoàn tất.")
    # Load up to 2 prior completed runs for progression scorecard
    prior_artifacts = []
    for r in reversed(store.list_runs(limit=12)):
        if r.run_id == run_id or r.status != "COMPLETED" or not r.artifact_filename:
            continue
        if r.created_at < run.created_at:
            try:
                prior_artifacts.append(load_audit_artifact(runtime.tech_audits_dir / r.artifact_filename))
            except Exception:
                continue
    md = generate_technical_audit_report(artifact, prior_artifacts[-2:])
    filename = f"Bao_Cao_Audit_Technical_SEO_GEO_{artifact.project_slug}_{artifact.audit_date}.md"
    if as_json:
        return {"filename": filename, "markdown": md}
    return StreamingResponse(
        iter([md]),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/audits/{run_id}/exports/it-ticket.md")
def export_website_audit_it_ticket_md(
    project_id: str,
    run_id: str,
    as_json: bool = Query(False),
    container: AppContainer = Depends(get_container),
):
    """Generate dedicated IT / SysAdmin Server, Security & Cache Ticket (.md)."""
    from src.audit.reports import generate_it_ticket_markdown
    runtime = _audit_runtime(project_id, container)
    artifact = _run_artifact(runtime, _audit_store(runtime).get(run_id))
    if not artifact:
        raise HTTPException(409, "Audit chưa hoàn tất.")
    md = generate_it_ticket_markdown(artifact)
    filename = f"Ticket_IT_Server_BaoMat_Cache_{artifact.project_slug}_{artifact.audit_date}.md"
    if as_json:
        return {"filename": filename, "markdown": md}
    return StreamingResponse(
        iter([md]),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/audits/{run_id}/evidence")
def get_website_audit_evidence(project_id: str, run_id: str, url: str, container: AppContainer = Depends(get_container)):
    runtime = _audit_runtime(project_id, container)
    artifact = _run_artifact(runtime, _audit_store(runtime).get(run_id))
    if not artifact:
        raise HTTPException(409, "Audit chưa hoàn tất.")
    page = next((p for p in artifact.pages if p.url == url), None)
    if not page:
        raise FileNotFoundError("URL không thuộc lượt audit này.")
    return {"page": page, "checks": [c for c in artifact.checks if c.url == url]}


@router.post("/audits/{run_id}/control")
def control_website_audit(project_id: str, run_id: str, action: str = Query(pattern="^(pause|cancel|resume)$"),
                          container: AppContainer = Depends(get_container)):
    runtime = _audit_runtime(project_id, container)
    store = _audit_store(runtime)
    if action != "resume":
        return store.request_control(run_id, action)
    try:
        run = store.resume(run_id)
    except AuditBusyError as exc:
        raise HTTPException(409, str(exc)) from exc
    try:
        container.task_runner.submit(f"monitoring:{runtime.project.id}:audit:{run_id}:{uuid4().hex}", execute_run, runtime, run_id)
    except Exception:
        run.status, run.error = "FAILED", "Không tiếp tục được tác vụ nền."
        store.save(run)
        raise
    return run


@router.post("/audits/{run_id}/recheck", status_code=202)
def recheck_website_audit(project_id: str, run_id: str, container: AppContainer = Depends(get_container)):
    runtime = _audit_runtime(project_id, container)
    parent = _audit_store(runtime).get(run_id)
    if parent.status != "COMPLETED" or not parent.artifact_filename:
        raise HTTPException(409, "Chỉ kiểm tra lại lượt audit đã hoàn tất.")
    return _submit_audit(runtime, container, parent.options, run_id)


class FindingStatusRequest(BaseModel):
    status: Literal["ACKNOWLEDGED", "IN_PROGRESS", "FIXED_PENDING_VERIFY", "ACCEPTED_RISK"]


class BulkFindingStatusRequest(BaseModel):
    finding_ids: list[str] = Field(min_length=1, max_length=200)
    status: Literal["OPEN", "ACKNOWLEDGED", "IN_PROGRESS", "FIXED_PENDING_VERIFY", "ACCEPTED_RISK"]


class ReverifyItemRequest(BaseModel):
    code: str = Field(min_length=2, max_length=120)
    urls: list[str] = Field(default_factory=list, max_length=50)
    max_urls: int = Field(default=20, ge=1, le=50)


class LogChangeRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    action_type: Literal["NEW", "REFRESH", "MERGE"] = "REFRESH"
    deployed_date: str | None = None
    notes: str = Field(default="", max_length=1000)


@router.patch("/audits/{run_id}/findings/{finding_id}")
def update_audit_finding(project_id: str, run_id: str, finding_id: str, body: FindingStatusRequest,
                          container: AppContainer = Depends(get_container)):
    runtime = _audit_runtime(project_id, container)
    store = _audit_store(runtime)
    artifact = _run_artifact(runtime, store.get(run_id))
    if not artifact or not any(i.finding_id == finding_id for i in artifact.issues):
        raise FileNotFoundError("Finding không thuộc lượt audit này.")
    current = store.finding_states().get(finding_id)
    if current and current["status"] == "VERIFIED_RESOLVED":
        raise HTTPException(409, "Lỗi đã được xác nhận khắc phục; hãy chạy audit mới nếu nghi ngờ tái phát.")
    container.project_service.record_audit_log(project_id=runtime.project.id, actor="local_operator",
        action="audit.finding_status_changed", target_type="audit_finding", target_id=finding_id,
        details={"run_id": run_id, "status": body.status})
    return store.set_finding(finding_id, body.status)


@router.patch("/audits/{run_id}/findings-bulk")
def bulk_update_audit_findings(
    project_id: str,
    run_id: str,
    body: BulkFindingStatusRequest,
    container: AppContainer = Depends(get_container),
):
    runtime = _audit_runtime(project_id, container)
    store = _audit_store(runtime)
    artifact = _run_artifact(runtime, store.get(run_id))
    if not artifact:
        raise HTTPException(409, "Audit chưa hoàn tất.")
    valid_ids = {i.finding_id for i in artifact.issues if i.finding_id}
    states = store.finding_states()
    updated = 0
    skipped = 0
    for fid in body.finding_ids:
        if fid not in valid_ids:
            skipped += 1
            continue
        if states.get(fid, {}).get("status") == "VERIFIED_RESOLVED":
            skipped += 1
            continue
        store.set_finding(fid, body.status)
        updated += 1
    container.project_service.record_audit_log(
        project_id=runtime.project.id, actor="local_operator",
        action="audit.findings_bulk_status_changed", target_type="audit_run", target_id=run_id,
        details={"status": body.status, "updated": updated, "skipped": skipped},
    )
    return {"updated": updated, "skipped": skipped, "status": body.status}


@router.post("/audits/{run_id}/reverify")
def reverify_audit_checklist_item(
    project_id: str,
    run_id: str,
    body: ReverifyItemRequest,
    container: AppContainer = Depends(get_container),
):
    """Run fast live read-only re-verification for a single checklist item (C01..W07) and update finding status."""
    from src.audit.reverify import reverify_checklist_item
    runtime = _audit_runtime(project_id, container)
    store = _audit_store(runtime)
    run = store.get(run_id)
    artifact = _run_artifact(runtime, run)
    if not artifact:
        raise HTTPException(409, "Audit chưa hoàn tất.")
    try:
        res = reverify_checklist_item(
            domain=run.domain,
            code=body.code,
            artifact=artifact,
            store=store,
            urls=body.urls or None,
            max_urls=body.max_urls,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    container.project_service.record_audit_log(
        project_id=runtime.project.id, actor="local_operator",
        action="audit.item_reverified", target_type="audit_run", target_id=run_id,
        details={"code": res["code"], "passed": res["passed_count"], "failed": res["failed_count"]},
    )
    return res


@router.get("/audits/{run_id}/exports/checklist.csv")
def export_website_audit_checklist_csv(
    project_id: str,
    run_id: str,
    container: AppContainer = Depends(get_container),
):
    """Export full 86-item Technical SEO & GEO Master Checklist CSV (UTF-8 BOM, Excel-friendly)."""
    runtime = _audit_runtime(project_id, container)
    artifact = _run_artifact(runtime, _audit_store(runtime).get(run_id))
    if not artifact:
        raise HTTPException(409, "Audit chưa hoàn tất.")
    v2 = artifact.checklist_v2 or build_checklist_v2_report(artifact)
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow([
        "Mã", "Trụ cột", "Mức độ", "Trạng thái", "Người phụ trách", "Nguồn dữ liệu",
        "Hạng mục kiểm tra", "Số URL ảnh hưởng", "Chuyện gì đang xảy ra",
        "Nguyên nhân gốc", "Ảnh hưởng SEO", "Ảnh hưởng UX/Chuyển đổi", "Ảnh hưởng AI/GEO",
        "Cách sửa chi tiết", "Tiêu chuẩn ĐẠT sau khi sửa", "URL mẫu",
    ])
    pillar_names = {p["id"]: p["name"] for p in V2_PILLARS}
    for item in v2.get("items", []):
        writer.writerow([
            item["code"],
            pillar_names.get(item["pillar"], item["pillar"]),
            item["priority"],
            item["status"],
            item["owner_label"],
            ", ".join(item.get("sources") or []),
            item["title"],
            item["affected_count"],
            item["what_happened"],
            item["root_cause"],
            item["impact_seo"],
            item["impact_ux"],
            item["impact_geo"],
            " | ".join(f"{idx+1}. {s}" for idx, s in enumerate(item.get("fix_steps") or [])),
            item["acceptance_criteria"],
            " ; ".join((item.get("affected_urls") or [])[:5]),
        ])
    filename = f"Checklist_Audit_SEO_GEO_86_{artifact.project_slug}_{artifact.audit_date}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/changelog", status_code=201)
def create_monitoring_changelog_entry(
    project_id: str,
    body: LogChangeRequest,
    container: AppContainer = Depends(get_container),
):
    project = resolve_project(project_id, container)
    dep = date.fromisoformat(body.deployed_date) if body.deployed_date else date.today()
    _job_id, entry = run_log_change_pipeline(
        settings=container.settings,
        project_service=container.project_service,
        ai_router=container.ai_router,
        connector_factory=container.connector_factory,
        project_slug_or_id=project.id,
        url=body.url.strip(),
        action_type=body.action_type,
        deployed_date=dep,
        notes=body.notes.strip(),
    )
    return entry.model_dump(mode="json")


@router.post("/run", response_model=MonitoringRunResponse)
def run_project_monitoring(
    project_id: str,
    payload: MonitoringRunRequest | None = None,
    container: AppContainer = Depends(get_container),
) -> MonitoringRunResponse:
    """Execute read-only Module 3 Monitoring Pipeline (Stages 14 -> 18) for `project_id`."""
    project = resolve_project(project_id, container)
    req = payload or MonitoringRunRequest()
    today = date.today()

    if req.run_async:
        task_key = f"monitoring:{project.id}"
        container.task_runner.submit(
            task_key,
            run_monitoring_pipeline,
            settings=container.settings,
            project_service=container.project_service,
            ai_router=container.ai_router,
            connector_factory=container.connector_factory,
            project_slug_or_id=project.id,
            run_date=today,
            compare_mode=req.compare_mode,
            with_cwv=req.with_cwv,
            include_ga4=req.include_ga4,
            send_notifications=req.send_notifications,
        )
        return MonitoringRunResponse(
            project_id=project.id,
            project_slug=project.slug,
            job_id=task_key,
            status="running",
            run_date=today.isoformat(),
            message=f"Started read-only Monitoring Pipeline in background for '{project.slug}'.",
        )

    res = run_monitoring_pipeline(
        settings=container.settings,
        project_service=container.project_service,
        ai_router=container.ai_router,
        connector_factory=container.connector_factory,
        project_slug_or_id=project.id,
        run_date=today,
        compare_mode=req.compare_mode,
        with_cwv=req.with_cwv,
        include_ga4=req.include_ga4,
        send_notifications=req.send_notifications,
    )
    return MonitoringRunResponse(
        project_id=project.id,
        project_slug=project.slug,
        job_id=res.job_id,
        status="completed",
        run_date=res.run_date,
        message=(
            f"Completed Module 3 monitoring for '{project.slug}': "
            f"{len(res.tech_audit.issues)} tech issue(s), "
            f"{len(res.tickets_artifact.tickets)} action ticket(s)."
        ),
    )
