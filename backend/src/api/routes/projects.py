"""Multi-Project CRUD, Isolated Credentials, Test Connection & Knowledge Base routes."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import func, select
from pydantic import ValidationError

from src.api.deps import AppContainer, get_container, resolve_project
from src.api.schemas import (
    KnowledgeBaseFileItem,
    ModuleResetPreview,
    ModuleResetResponse,
    ProjectCreateRequest,
    ProjectDeleteResponse,
    ProjectDetailResponse,
    ProjectListItem,
    ProjectModuleResetOverview,
    ProjectResetRequest,
    ProjectResetPreview,
    ProjectResetResponse,
    ProjectUpdateRequest,
    ResetModuleId,
    SharedGoogleOAuthResourcesResponse,
    SharedGoogleOAuthStatus,
    TestConnectionRequest,
    TestConnectionResponse,
)
from src.clients.google_oauth import (
    discover_shared_oauth_resources,
    get_shared_oauth_status,
)
from src.core.db_models import OrchestratorJobORM
from src.core.exceptions import ProjectDeleteError
from src.core.project_reset import (
    ProjectResetBlocked,
    preview_module_reset,
    preview_module_resets,
    preview_project_reset,
    reset_module_data,
    reset_project_data,
)
from src.api.security_local import resolve_verified_operator_actor
from src.models.article import BrandVoiceConfig
from src.stages.stage7_content_brief import extract_kb_document_text
from src.models.common import ALLOWED_CONNECTORS, ConnectorName, HealthCheckResult
from src.models.context import SourceContext
from src.models.orchestrator import OrchestratorJobStatus
from src.models.project import (
    ProjectConnectorRead,
    ProjectConnectorUpsert,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
)

router = APIRouter(prefix="/api/projects", tags=["Projects"])

ALLOWED_KB_EXTENSIONS: frozenset[str] = frozenset({".md", ".txt", ".pdf"})
MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB


def _normalize_host(domain_or_url: str) -> str:
    raw = (domain_or_url or "").strip().lower()
    if not raw:
        return ""
    parsed = urlsplit(raw if "://" in raw else f"https://{raw}")
    host = (parsed.netloc or parsed.path).split("/")[0].split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host


def _sanitize_filename(raw_name: str) -> str:
    base = Path(raw_name or "").name.strip()
    if not base or base in (".", "..") or "/" in base or "\\" in base:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename.",
        )
    cleaned = re.sub(r"[^a-zA-Z0-9._\-\u00C0-\u024F\u1E00-\u1EFF ]+", "_", base).strip()
    if not cleaned or cleaned.startswith("."):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid sanitized filename.",
        )
    return cleaned


def _kb_dir(container: AppContainer, slug: str) -> Path:
    d = container.project_service.project_workspace_dir(slug) / "knowledge_base"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _list_kb_files(container: AppContainer, slug: str) -> list[KnowledgeBaseFileItem]:
    kb_dir = _kb_dir(container, slug)
    items: list[KnowledgeBaseFileItem] = []
    for p in sorted(kb_dir.iterdir(), key=lambda x: x.name.lower()):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext not in ALLOWED_KB_EXTENSIONS:
            continue
        stat = p.stat()
        items.append(
            KnowledgeBaseFileItem(
                filename=p.name,
                size_bytes=stat.st_size,
                extension=ext,
                updated_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
            )
        )
    return items


def _load_source_context(container: AppContainer, project: ProjectRead) -> SourceContext:
    ws = container.project_service.project_workspace_dir(project.slug)
    path = ws / "source_context.yaml"
    raw: dict[str, Any] = {}
    if path.is_file():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    raw.setdefault("project_id", project.id)
    raw.setdefault("project_slug", project.slug)
    raw.setdefault("business_name", project.name)
    raw.setdefault("domain", project.domain)
    raw.setdefault("language", project.language)
    raw.setdefault("country_code", project.country_code)
    raw.setdefault("location_code", project.location_code)
    ctx = SourceContext.model_validate(raw)
    ctx.project_id = project.id
    ctx.project_slug = project.slug
    return ctx


def _save_source_context(container: AppContainer, project: ProjectRead, ctx: SourceContext) -> SourceContext:
    ctx.project_id = project.id
    ctx.project_slug = project.slug
    ws = container.project_service.project_workspace_dir(project.slug)
    ws.mkdir(parents=True, exist_ok=True)
    path = ws / "source_context.yaml"
    path.write_text(
        yaml.safe_dump(ctx.model_dump(mode="json"), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return ctx


def _load_brand_voice(container: AppContainer, project: ProjectRead) -> BrandVoiceConfig:
    ws = container.project_service.project_workspace_dir(project.slug)
    path = ws / "brand_voice.yaml"
    raw: dict[str, Any] = {}
    if path.is_file():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    elif container.settings.default_brand_voice_path.is_file():
        raw = (
            yaml.safe_load(
                container.settings.default_brand_voice_path.read_text(encoding="utf-8")
            )
            or {}
        )
    voice = BrandVoiceConfig.model_validate(raw)
    voice.project_slug = project.slug
    return voice


def _save_brand_voice(
    container: AppContainer, project: ProjectRead, voice: BrandVoiceConfig
) -> BrandVoiceConfig:
    voice.project_slug = project.slug
    ws = container.project_service.project_workspace_dir(project.slug)
    ws.mkdir(parents=True, exist_ok=True)
    path = ws / "brand_voice.yaml"
    path.write_text(
        yaml.safe_dump(voice.model_dump(mode="json"), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return voice


def _build_project_detail(
    container: AppContainer, project: ProjectRead
) -> ProjectDetailResponse:
    spent, limit = container.orchestrator.guardrails.get_daily_budget_status(project.id)
    return ProjectDetailResponse(
        project=project,
        source_context=_load_source_context(container, project),
        brand_voice=_load_brand_voice(container, project),
        connectors=container.project_service.list_project_connectors(project.id),
        knowledge_base_files=_list_kb_files(container, project.slug),
        daily_spend_usd=round(spent, 4),
        daily_budget_limit_usd=round(limit, 2),
    )


def _project_connectors_configured(container: AppContainer, project_id: str) -> bool:
    """Return True if core live connector credentials (WP or GSC or DataForSEO) are configured."""
    for name in ("wordpress", "gsc", "ga4", "dataforseo"):
        mode, cfg, creds, _ = container.project_service.get_connector_runtime_config(
            project_id, name  # type: ignore[arg-type]
        )
        if mode == "mcp":
            return True
        if name == "wordpress" and creds.get("username") and creds.get("app_password"):
            return True
        if name == "gsc" and (
            (cfg.get("auth_type") == "shared_oauth" and (cfg.get("site_url") or cfg.get("gsc_property")))
            or creds.get("credentials_path")
            or cfg.get("csv_fallback_path")
        ):
            return True
        if name == "ga4" and (
            (cfg.get("property_id") and (cfg.get("auth_type") == "shared_oauth" or creds.get("credentials_path")))
            or cfg.get("csv_fallback_path")
        ):
            return True
        if name == "dataforseo" and (
            (creds.get("login") and creds.get("password"))
            or creds.get("serper_api_key")
            or cfg.get("csv_fallback_path")
            or (cfg.get("google_ads_enabled") is True and cfg.get("google_ads_customer_id")
                and all(creds.get(k) for k in ("google_ads_client_id", "google_ads_client_secret", "google_ads_refresh_token")))
            or (container.settings.dataforseo_login and container.settings.dataforseo_password)
            or container.settings.serper_api_key
        ):
            return True
    return False


@router.get("", response_model=list[ProjectListItem])
def list_projects(
    include_archived: bool = Query(default=False),
    container: AppContainer = Depends(get_container),
) -> list[ProjectListItem]:
    """List isolated website projects with quick status & pending approval counters."""
    projects = container.project_service.list_projects(include_archived=include_archived)

    with container.db.session() as sess:
        approval_rows = sess.execute(
            select(OrchestratorJobORM.project_id, func.count(OrchestratorJobORM.job_id))
            .where(
                OrchestratorJobORM.status.in_(
                    [
                        OrchestratorJobStatus.AWAITING_APPROVAL.value,
                        OrchestratorJobStatus.AWAITING_MEDIA.value,
                        OrchestratorJobStatus.MEDIA_APPROVED.value,
                        OrchestratorJobStatus.FAILED_NEEDS_HUMAN.value,
                    ]
                )
            )
            .group_by(OrchestratorJobORM.project_id)
        ).all()
    pending_map = {pid: int(cnt) for pid, cnt in approval_rows}

    items: list[ProjectListItem] = []
    for proj in projects:
        spent, limit = container.orchestrator.guardrails.get_daily_budget_status(proj.id)
        kb_files = _list_kb_files(container, proj.slug)
        items.append(
            ProjectListItem(
                **proj.model_dump(),
                daily_spend_usd=round(spent, 4),
                daily_ai_tokens=container.project_service.get_daily_ai_tokens(proj.id),
                daily_budget_limit_usd=round(limit, 2),
                pending_approvals_count=pending_map.get(proj.id, 0),
                connectors_ok=_project_connectors_configured(container, proj.id),
                knowledge_base_count=len(kb_files),
            )
        )
    return items


@router.post("", response_model=ProjectDetailResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    container: AppContainer = Depends(get_container),
) -> ProjectDetailResponse:
    """Create a new isolated website project + scaffold its `data/projects/{slug}/` workspace."""
    base = ProjectCreate(
        name=payload.name,
        slug=payload.slug,
        domain=payload.domain,
        language=payload.language,
        country_code=payload.country_code,
        location_code=payload.location_code,
        daily_budget_usd=payload.daily_budget_usd,
    )
    project = container.project_service.create_project(base, actor="api")

    # Apply optional SourceContext fields provided during creation
    ctx = _load_source_context(container, project)
    if payload.business_description:
        ctx.business_description = payload.business_description
    if payload.core_products_services:
        ctx.core_products_services = payload.core_products_services
    if payload.target_audience:
        ctx.target_audience = payload.target_audience
    if payload.usp_and_proofs:
        ctx.usp_and_proofs = payload.usp_and_proofs
    if payload.negative_scope:
        ctx.negative_scope = payload.negative_scope
    if payload.competitor_domains:
        ctx.competitor_domains = payload.competitor_domains
    ctx = SourceContext.model_validate(ctx.model_dump())
    _save_source_context(container, project, ctx)

    return _build_project_detail(container, project)


@router.get("/shared-google-oauth/status", response_model=SharedGoogleOAuthStatus)
def get_shared_google_oauth_status_route(
    container: AppContainer = Depends(get_container),
) -> SharedGoogleOAuthStatus:
    """Inspect status of local shared Google OAuth credentials (synced with Quota Monitor / ga4-gsc-mcp)."""
    raw = get_shared_oauth_status(
        container.settings.shared_google_oauth_dir or None,
        bridge_url=container.settings.shared_google_oauth_bridge_url,
    )
    return SharedGoogleOAuthStatus.model_validate(raw)


@router.get(
    "/shared-google-oauth/resources",
    response_model=SharedGoogleOAuthResourcesResponse,
)
def list_shared_google_oauth_resources_route(
    container: AppContainer = Depends(get_container),
) -> SharedGoogleOAuthResourcesResponse:
    """List GSC sites and GA4 properties accessible via local shared Google OAuth."""
    raw = discover_shared_oauth_resources(
        container.settings.shared_google_oauth_dir or None,
        bridge_url=container.settings.shared_google_oauth_bridge_url,
    )
    return SharedGoogleOAuthResourcesResponse.model_validate(raw)


@router.get("/{project_id}", response_model=ProjectDetailResponse)
def get_project_detail(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> ProjectDetailResponse:
    """Get full project settings (all connector credentials strictly masked)."""
    project = resolve_project(project_id, container)
    return _build_project_detail(container, project)


@router.put("/{project_id}", response_model=ProjectDetailResponse)
def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> ProjectDetailResponse:
    """Update project metadata, `source_context.yaml`, and/or `brand_voice.yaml`."""
    project = resolve_project(project_id, container)

    db_updates = ProjectUpdate(
        name=payload.name,
        domain=payload.domain,
        language=payload.language,
        country_code=payload.country_code,
        location_code=payload.location_code,
        status=payload.status,
        daily_budget_usd=payload.daily_budget_usd,
    )
    if db_updates.model_dump(exclude_none=True):
        project = container.project_service.update_project(
            project.id, db_updates, actor="api"
        )

    if payload.source_context is not None:
        current_ctx = _load_source_context(container, project).model_dump()
        current_ctx.update(payload.source_context)
        current_ctx["project_id"] = project.id
        current_ctx["project_slug"] = project.slug
        current_ctx["domain"] = project.domain
        current_ctx["business_name"] = current_ctx.get("business_name") or project.name
        current_ctx["language"] = project.language
        current_ctx["country_code"] = project.country_code
        current_ctx["location_code"] = project.location_code
        validated_ctx = SourceContext.model_validate(current_ctx)
        _save_source_context(container, project, validated_ctx)
        container.project_service.record_audit_log(
            project_id=project.id,
            actor="api",
            action="project.source_context_updated",
            target_type="project",
            target_id=project.id,
            details={"keys": sorted(payload.source_context.keys())},
        )

    if payload.brand_voice is not None:
        current_bv = _load_brand_voice(container, project).model_dump()
        current_bv.update(payload.brand_voice)
        current_bv["project_slug"] = project.slug
        try:
            validated_bv = BrandVoiceConfig.model_validate(current_bv)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        _save_brand_voice(container, project, validated_bv)
        container.project_service.record_audit_log(
            project_id=project.id,
            actor="api",
            action="project.brand_voice_updated",
            target_type="project",
            target_id=project.id,
            details={"keys": sorted(payload.brand_voice.keys())},
        )

    return _build_project_detail(container, project)


@router.delete("/{project_id}", response_model=ProjectDeleteResponse)
def delete_project(
    project_id: str,
    hard: bool = Query(default=False, description="False = Soft Archive, True = Permanent delete"),
    confirm_domain: str | None = Query(
        default=None,
        description="Optional/UI safety confirmation matching project domain host when hard=true",
    ),
    container: AppContainer = Depends(get_container),
) -> ProjectDeleteResponse:
    """Soft-delete (archive) by default; `?hard=true` permanently removes DB records & files."""
    project = resolve_project(project_id, container)

    if not hard:
        updated = container.project_service.update_project(
            project.id, ProjectUpdate(status="archived"), actor="api"
        )
        return ProjectDeleteResponse(
            project_id=updated.id,
            slug=updated.slug,
            action="archived",
            message=f"Project '{updated.slug}' has been safely archived (soft deleted).",
        )

    # F11: Server-side mandatory `confirm_domain` & running-job safety guard on `hard=True`
    if not confirm_domain or not confirm_domain.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Hard delete requires explicit `confirm_domain` matching '{_normalize_host(project.domain)}'."
            ),
        )

    expected_host = _normalize_host(project.domain)
    provided_host = _normalize_host(confirm_domain)
    if not provided_host or provided_host != expected_host:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Domain confirmation mismatch: expected '{expected_host}', "
                f"received '{confirm_domain}'."
            ),
        )

    in_flight_statuses = [
        OrchestratorJobStatus.BRIEFING.value,
        OrchestratorJobStatus.DRAFTING.value,
        OrchestratorJobStatus.QA_CHECKING.value,
        OrchestratorJobStatus.APPROVED.value,
        OrchestratorJobStatus.PUSHING_CMS.value,
    ]
    with container.db.session() as sess:
        running_cnt = sess.scalar(
            select(func.count(OrchestratorJobORM.job_id)).where(
                OrchestratorJobORM.project_id == project.id,
                OrchestratorJobORM.status.in_(in_flight_statuses),
            )
        )
    audit_active = False
    audit_db = container.project_service.project_workspace_dir(project.slug) / "09_monitoring" / "website_audit.sqlite3"
    if audit_db.is_file():
        from src.audit.store import AuditStore
        audit_active = any(r.status in ("QUEUED", "RUNNING") for r in AuditStore(audit_db.parent.parent, project.id).list_runs())
    if int(running_cnt or 0) > 0 or audit_active or container.task_runner.has_running_prefix(f"monitoring:{project.id}"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot permanently delete project '{project.slug}' while background jobs are running."
            ),
        )

    try:
        slug = container.project_service.delete_project(project.id, remove_files=True)
    except ProjectDeleteError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return ProjectDeleteResponse(
        project_id=project.id,
        slug=slug,
        action="deleted",
        message=f"Project '{slug}' and its isolated workspace were permanently deleted.",
    )


@router.get("/{project_id}/reset-data", response_model=ProjectResetPreview)
def get_project_reset_preview(project_id: str, container: AppContainer = Depends(get_container)):
    project = resolve_project(project_id, container)
    try:
        return preview_project_reset(container.project_service, project, container.task_runner.has_running_prefix)
    except ProjectResetBlocked as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{project_id}/reset-data", response_model=ProjectResetResponse)
def reset_generated_project_data(project_id: str, payload: ProjectResetRequest, request: Request,
                                 container: AppContainer = Depends(get_container)):
    project = resolve_project(project_id, container)
    if not _normalize_host(payload.confirm_domain) or _normalize_host(payload.confirm_domain) != _normalize_host(project.domain):
        raise HTTPException(status_code=400, detail="Tên miền xác nhận không khớp với dự án.")
    try:
        return reset_project_data(container.project_service, project,
            actor=resolve_verified_operator_actor(request), is_running=container.task_runner.has_running_prefix)
    except ProjectResetBlocked as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, sqlite3.Error) as exc:
        raise HTTPException(status_code=500, detail="Đặt lại dữ liệu thất bại. Kiểm tra quyền truy cập và bản sao lưu dự án.") from exc


@router.get("/{project_id}/reset-modules", response_model=ProjectModuleResetOverview)
def get_project_module_reset_overview(
    project_id: str,
    container: AppContainer = Depends(get_container),
):
    """Preview wipeable data counts and busy guards for every module of a project."""
    project = resolve_project(project_id, container)
    try:
        return preview_module_resets(
            container.project_service,
            project,
            container.task_runner.has_running_prefix,
        )
    except ProjectResetBlocked as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{project_id}/reset-modules/{module_id}", response_model=ModuleResetPreview)
def get_project_module_reset_preview(
    project_id: str,
    module_id: ResetModuleId,
    container: AppContainer = Depends(get_container),
):
    """Preview wipeable data counts and busy guard for a single module."""
    project = resolve_project(project_id, container)
    try:
        return preview_module_reset(
            container.project_service,
            project,
            module_id,
            container.task_runner.has_running_prefix,
        )
    except ProjectResetBlocked as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{project_id}/reset-modules/{module_id}", response_model=ModuleResetResponse)
def reset_project_module_data(
    project_id: str,
    module_id: ResetModuleId,
    payload: ProjectResetRequest,
    request: Request,
    container: AppContainer = Depends(get_container),
):
    """Back up and wipe all data for a single module of a project."""
    project = resolve_project(project_id, container)
    if not _normalize_host(payload.confirm_domain) or _normalize_host(payload.confirm_domain) != _normalize_host(project.domain):
        raise HTTPException(status_code=400, detail="Tên miền xác nhận không khớp với dự án.")
    try:
        return reset_module_data(
            container.project_service,
            project,
            module_id,
            actor=resolve_verified_operator_actor(request),
            is_running=container.task_runner.has_running_prefix,
        )
    except ProjectResetBlocked as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, sqlite3.Error) as exc:
        raise HTTPException(
            status_code=500,
            detail="Xóa dữ liệu module thất bại. Hệ thống đã khôi phục dữ liệu gốc; kiểm tra quyền truy cập và bản sao lưu dự án.",
        ) from exc


@router.put("/{project_id}/connectors/{connector_name}", response_model=ProjectConnectorRead)
def upsert_project_connector(
    project_id: str,
    connector_name: ConnectorName,
    payload: ProjectConnectorUpsert,
    container: AppContainer = Depends(get_container),
) -> ProjectConnectorRead:
    """Update a single connector's mode/config/encrypted credentials (returns masked secrets only)."""
    project = resolve_project(project_id, container)
    if connector_name not in ALLOWED_CONNECTORS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown connector '{connector_name}'.",
        )
    return container.project_service.upsert_connector_config(
        project.id, connector_name, payload, actor="api"
    )


@router.post(
    "/{project_id}/connectors/{connector_name}/upload-credentials",
    response_model=ProjectConnectorRead,
)
async def upload_connector_credentials_file(
    project_id: str,
    connector_name: ConnectorName,
    file: UploadFile = File(...),
    container: AppContainer = Depends(get_container),
) -> ProjectConnectorRead:
    """Upload a per-project Service Account JSON or CSV fallback file (never returned plaintext)."""
    project = resolve_project(project_id, container)
    if connector_name not in ("gsc", "ga4", "dataforseo"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Credentials file upload is supported only for 'gsc', 'ga4', and 'dataforseo' connectors.",
        )

    clean_name = _sanitize_filename(file.filename or f"{connector_name}_credentials.json")
    ext = Path(clean_name).suffix.lower()
    if connector_name == "dataforseo":
        if ext != ".csv":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="For 'dataforseo', only .csv keyword fallback files (Google Keyword Planner / Ahrefs / Semrush) are supported.",
            )
    elif ext not in (".json", ".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .json (Service Account) or .csv (fallback export) files are supported.",
        )

    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Uploaded file exceeds 15 MB limit.",
        )

    if ext == ".json":
        try:
            parsed = json.loads(content.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("JSON root must be an object.")
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid Service Account JSON file: {exc}",
            ) from exc

    cred_dir = container.project_service.project_workspace_dir(project.slug) / ".credentials"
    cred_dir.mkdir(parents=True, exist_ok=True)
    target = (cred_dir / f"{connector_name}_{clean_name}").resolve()
    try:
        target.relative_to(cred_dir.resolve())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid credential path."
        ) from exc

    target.write_bytes(content)

    if ext == ".json":
        upsert = ProjectConnectorUpsert(
            config={"auth_type": "service_account"},
            credentials={"credentials_path": str(target)},
        )
    else:
        upsert = ProjectConnectorUpsert(
            config={"csv_fallback_path": str(target)},
        )
    return container.project_service.upsert_connector_config(
        project.id, connector_name, upsert, actor="api"
    )


@router.post("/{project_id}/connectors/dataforseo/google-ads/test", response_model=HealthCheckResult)
def test_google_ads_connection(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> HealthCheckResult:
    """Verify saved OAuth AND Keyword Planning access with a read-only metrics call."""
    project = resolve_project(project_id, container)
    connector = container.connector_factory.create("dataforseo", project_slug_or_id=project.id)
    return connector.google_ads_client().health_check(location_code=project.location_code, lang=project.language)


@router.post("/{project_id}/test-connection", response_model=TestConnectionResponse)
def test_project_connection(
    project_id: str,
    payload: TestConnectionRequest | None = None,
    container: AppContainer = Depends(get_container),
) -> TestConnectionResponse:
    """Run isolated live health checks for one or all 6 connectors of a project."""
    project = resolve_project(project_id, container)
    if payload and payload.connector_name:
        conn = container.connector_factory.create(
            payload.connector_name, project_slug_or_id=project.id
        )
        results = [conn.health_check()]
    else:
        results = container.connector_factory.health_check_all(project_slug_or_id=project.id)

    all_ok = all(r.status != "ERROR" for r in results)
    return TestConnectionResponse(
        project_id=project.id,
        project_slug=project.slug,
        results=results,
        all_ok=all_ok,
    )


@router.get("/{project_id}/knowledge-base", response_model=list[KnowledgeBaseFileItem])
def list_knowledge_base_files(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> list[KnowledgeBaseFileItem]:
    """List documents stored in `data/projects/{slug}/knowledge_base/`."""
    project = resolve_project(project_id, container)
    return _list_kb_files(container, project.slug)


@router.post(
    "/{project_id}/knowledge-base/upload",
    response_model=KnowledgeBaseFileItem,
    status_code=status.HTTP_201_CREATED,
)
async def upload_knowledge_base_file(
    project_id: str,
    file: UploadFile = File(...),
    container: AppContainer = Depends(get_container),
) -> KnowledgeBaseFileItem:
    """Upload a `.md`, `.txt`, or `.pdf` document into the project's isolated `knowledge_base/`."""
    project = resolve_project(project_id, container)
    clean_name = _sanitize_filename(file.filename or "")
    ext = Path(clean_name).suffix.lower()
    if ext not in ALLOWED_KB_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported extension '{ext}'. Allowed: {sorted(ALLOWED_KB_EXTENSIONS)}.",
        )

    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File exceeds maximum size of 15 MB.",
        )

    kb_dir = _kb_dir(container, project.slug).resolve()
    target = (kb_dir / clean_name).resolve()
    try:
        target.relative_to(kb_dir)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename path.",
        ) from exc

    target.write_bytes(content)
    if ext == ".pdf":
        extracted = extract_kb_document_text(target)
        if len(extracted.strip()) < 10:
            target.unlink(missing_ok=True)
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "File PDF không chứa lớp văn bản đọc được (PDF ảnh scan hoặc rỗng). "
                    "Vui lòng OCR sang PDF có text hoặc tải lên file .md / .txt."
                ),
            )
    stat = target.stat()

    container.project_service.record_audit_log(
        project_id=project.id,
        actor="api",
        action="knowledge_base.file_uploaded",
        target_type="knowledge_base_file",
        target_id=clean_name,
        details={"filename": clean_name, "size_bytes": stat.st_size},
    )
    return KnowledgeBaseFileItem(
        filename=target.name,
        size_bytes=stat.st_size,
        extension=ext,
        updated_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
    )


@router.delete("/{project_id}/knowledge-base/{filename}")
def delete_knowledge_base_file(
    project_id: str,
    filename: str,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    """Safely remove a file from `data/projects/{slug}/knowledge_base/`."""
    project = resolve_project(project_id, container)
    clean_name = _sanitize_filename(filename)
    kb_dir = _kb_dir(container, project.slug).resolve()
    target = (kb_dir / clean_name).resolve()
    try:
        target.relative_to(kb_dir)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename path.",
        ) from exc

    if not target.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Knowledge Base file '{clean_name}' not found.",
        )

    target.unlink()
    container.project_service.record_audit_log(
        project_id=project.id,
        actor="api",
        action="knowledge_base.file_deleted",
        target_type="knowledge_base_file",
        target_id=clean_name,
        details={"filename": clean_name},
    )
    return {"deleted": True, "filename": clean_name, "project_id": project.id}
