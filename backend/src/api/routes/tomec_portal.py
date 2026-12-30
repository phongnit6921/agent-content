"""FastAPI routes for Project-Specific TOMEC Approval Portal (`hanhtomec.truongdx.id.vn`) & Google Drive OAuth."""

from __future__ import annotations

import html
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from src.api.deps import AppContainer, get_container, resolve_project
from src.api.routes.approvals import _load_payload_and_fact_sheet, _resolve_article_dir
from src.api.security_local import resolve_verified_operator_actor
from src.clients.google_drive_client import (
    build_drive_auth_url,
    disconnect_drive_oauth,
    exchange_drive_oauth_code,
    get_drive_oauth_status,
    verify_drive_oauth_state,
)
from src.clients.google_oauth import load_oauth_client_config, resolve_shared_oauth_dir
from src.core.exceptions import ConnectorError, InvalidStateTransitionError, PublishGuardrailError
from src.core.tomec_portal_service import (
    TomecPortalConfigRead,
    TomecPortalConfigUpdate,
    build_hanh_revision_prompt,
    get_portal_config_read,
    push_job_to_tomec_portal,
    save_portal_config,
    sync_project_portal_statuses,
    test_portal_and_drive_connection,
)
from src.models.orchestrator import OrchestratorJobStatus

router = APIRouter(tags=["TOMEC Portal"])


class PushToTomecPortalRequest(BaseModel):
    writer: str | None = Field(default=None, max_length=80)
    designer: str | None = Field(default=None, max_length=80)
    note: str = Field(default="", max_length=500)


class HandleHanhFeedbackRequest(BaseModel):
    action: Literal["ai_revise", "manual_edit", "fix_image"] = "ai_revise"
    extra_notes: str = Field(default="", max_length=2000)


class SyncPortalRequest(BaseModel):
    job_ids: list[str] | None = None
    include_logs: bool = False
    force: bool = True


def _resolve_oauth_redirect_uri(request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    return f"{base}/api/tomec-portal/google-drive/callback"


# ==============================================================================
# PER-PROJECT PORTAL SETTINGS & GOOGLE DRIVE OAUTH
# ==============================================================================
@router.get(
    "/api/projects/{project_id}/tomec-portal/config",
    response_model=TomecPortalConfigRead,
)
def get_tomec_portal_config(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> TomecPortalConfigRead:
    proj = resolve_project(project_id, container)
    workspace_dir = container.project_service.project_workspace_dir(proj.slug)
    return get_portal_config_read(
        proj,
        workspace_dir,
        oauth_dir=container.settings.shared_google_oauth_dir or None,
    )


@router.put(
    "/api/projects/{project_id}/tomec-portal/config",
    response_model=TomecPortalConfigRead,
)
def update_tomec_portal_config(
    project_id: str,
    payload: TomecPortalConfigUpdate,
    request: Request,
    container: AppContainer = Depends(get_container),
) -> TomecPortalConfigRead:
    proj = resolve_project(project_id, container)
    workspace_dir = container.project_service.project_workspace_dir(proj.slug)
    save_portal_config(workspace_dir, payload)
    actor = resolve_verified_operator_actor(request)
    container.project_service.record_audit_log(
        project_id=proj.id,
        actor=actor,
        action="tomec_portal.config_updated",
        target_type="project",
        target_id=proj.slug,
        details={
            "enabled": payload.enabled,
            "portal_base_url": payload.portal_base_url,
            "drive_folder_id_or_path": payload.drive_folder_id_or_path,
            "token_updated": bool(payload.agent_token and payload.agent_token.strip() != "****"),
        },
    )
    return get_portal_config_read(
        proj,
        workspace_dir,
        oauth_dir=container.settings.shared_google_oauth_dir or None,
    )


@router.post("/api/projects/{project_id}/tomec-portal/test")
def test_tomec_portal_connection(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    proj = resolve_project(project_id, container)
    workspace_dir = container.project_service.project_workspace_dir(proj.slug)
    return test_portal_and_drive_connection(
        workspace_dir,
        oauth_dir=container.settings.shared_google_oauth_dir or None,
    )


@router.get("/api/projects/{project_id}/tomec-portal/google-drive/auth-url")
def get_google_drive_auth_url(
    project_id: str,
    request: Request,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    proj = resolve_project(project_id, container)
    redirect_uri = _resolve_oauth_redirect_uri(request)
    try:
        auth_url, _state = build_drive_auth_url(
            proj.id,
            redirect_uri,
            oauth_dir=container.settings.shared_google_oauth_dir or None,
        )
    except ConnectorError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {
        "auth_url": auth_url,
        "redirect_uri": redirect_uri,
        "project_id": proj.id,
    }


@router.get("/api/tomec-portal/google-drive/callback", response_class=HTMLResponse)
def tomec_portal_google_drive_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> HTMLResponse:
    """Loopback OAuth callback from Google consent screen; saves isolated Drive token for project."""
    if error:
        safe_err = html.escape(error)
        return HTMLResponse(
            status_code=400,
            content=(
                "<!doctype html><html lang='vi'><head><meta charset='utf-8'><title>Lỗi kết nối Google Drive</title></head>"
                "<body style='font-family:system-ui;padding:32px;max-width:520px;margin:auto'>"
                "<h2 style='color:#dc2626'>Không thể kết nối Google Drive</h2>"
                f"<p>Google trả về lỗi: <code>{safe_err}</code></p>"
                "<p>Anh có thể đóng tab này và thử lại từ Cài đặt dự án.</p></body></html>"
            ),
        )

    if not code or not state:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Thiếu tham số code hoặc state.")

    oauth_dir = resolve_shared_oauth_dir(container.settings.shared_google_oauth_dir or None)
    if oauth_dir is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Không tìm thấy thư mục Google OAuth.")

    try:
        cfg = load_oauth_client_config(oauth_dir)
        project_id = verify_drive_oauth_state(state, cfg["client_secret"])
        proj = resolve_project(project_id, container)
        workspace_dir = container.project_service.project_workspace_dir(proj.slug)
        redirect_uri = _resolve_oauth_redirect_uri(request)
        res = exchange_drive_oauth_code(
            code,
            redirect_uri,
            workspace_dir,
            oauth_dir=oauth_dir,
        )
    except Exception as exc:
        safe_msg = html.escape(str(exc))
        return HTMLResponse(
            status_code=400,
            content=(
                "<!doctype html><html lang='vi'><head><meta charset='utf-8'><title>Lỗi kết nối Google Drive</title></head>"
                "<body style='font-family:system-ui;padding:32px;max-width:520px;margin:auto'>"
                "<h2 style='color:#dc2626'>Kết nối Google Drive thất bại</h2>"
                f"<p>{safe_msg}</p>"
                "<p>Anh có thể đóng tab này và kiểm tra lại cấu hình.</p></body></html>"
            ),
        )

    email_txt = html.escape(str(res.get("email") or "tài khoản Google"))
    proj_name = html.escape(proj.name)
    return HTMLResponse(
        content=(
            "<!doctype html><html lang='vi'><head><meta charset='utf-8'>"
            "<title>Đã kết nối Google Drive</title></head>"
            "<body style='font-family:system-ui;padding:36px;max-width:520px;margin:auto;text-align:center'>"
            "<div style='font-size:42px;margin-bottom:10px'>✅</div>"
            "<h2 style='color:#059669;margin-bottom:8px'>Kết nối Google Drive thành công!</h2>"
            f"<p style='color:#334155'>Dự án <b>{proj_name}</b> đã kết nối với <b>{email_txt}</b>.</p>"
            "<p style='color:#64748B;font-size:13px;margin-top:12px'>Cửa sổ này sẽ tự đóng sau giây lát...</p>"
            "<script>"
            "try { if (window.opener) { window.opener.postMessage({ type: 'tomec-gdrive-connected', projectId: "
            f"{proj.id!r}"
            " }, '*'); } } catch (e) {}"
            "setTimeout(function(){ window.close(); }, 1200);"
            "</script></body></html>"
        )
    )


@router.post("/api/projects/{project_id}/tomec-portal/google-drive/disconnect")
def disconnect_google_drive(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    proj = resolve_project(project_id, container)
    workspace_dir = container.project_service.project_workspace_dir(proj.slug)
    removed = disconnect_drive_oauth(workspace_dir)
    return {
        "ok": True,
        "disconnected": removed,
        "google_drive": get_drive_oauth_status(
            workspace_dir,
            oauth_dir=container.settings.shared_google_oauth_dir or None,
        ),
    }


@router.post("/api/projects/{project_id}/tomec-portal/sync")
def sync_project_tomec_portal(
    project_id: str,
    payload: SyncPortalRequest | None = None,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    proj = resolve_project(project_id, container)
    req = payload or SyncPortalRequest()
    try:
        return sync_project_portal_statuses(
            container,
            proj,
            job_ids=req.job_ids,
            include_logs=req.include_logs,
            force=req.force,
        )
    except ConnectorError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# ==============================================================================
# JOB-LEVEL PUSH, SYNC & 1-CLICK HANH FEEDBACK HANDLING
# ==============================================================================
@router.post("/api/approvals/{job_id}/push-tomec-portal")
def push_job_to_tomec_portal_endpoint(
    job_id: str,
    request: Request,
    payload: PushToTomecPortalRequest | None = None,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    """Push (or resubmit after revision) a completed article straight to `hanhtomec.truongdx.id.vn`."""
    req = payload or PushToTomecPortalRequest()
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    article_dir = _resolve_article_dir(container, job)
    art_payload, _fs = _load_payload_and_fact_sheet(container, job)
    actor = resolve_verified_operator_actor(request)

    try:
        result = push_job_to_tomec_portal(
            container,
            job,
            article_dir=article_dir,
            payload=art_payload,
            writer=req.writer,
            designer=req.designer,
            note=req.note,
            actor=actor,
        )
    except (PublishGuardrailError, ConnectorError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return {
        "ok": True,
        "resubmitted": result["resubmitted"],
        "job": result["job"].model_dump(mode="json"),
        "portal": result["portal"],
    }


@router.post("/api/approvals/{job_id}/sync-tomec-portal")
def sync_single_job_tomec_portal(
    job_id: str,
    include_logs: bool = Query(default=True),
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    proj = container.project_service.get_project(job.project_id)
    try:
        return sync_project_portal_statuses(
            container,
            proj,
            job_ids=[job.job_id],
            include_logs=include_logs,
            force=True,
        )
    except ConnectorError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/api/approvals/{job_id}/handle-hanh-feedback")
def handle_hanh_feedback_endpoint(
    job_id: str,
    payload: HandleHanhFeedbackRequest,
    request: Request,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    """1-click handler when Hạnh returns an article (`WAIT_CONTENT_REVISE`): AI patch, manual edit, or image fix."""
    if container.task_runner.is_running(job_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Job '{job_id}' đang chạy trong tiến trình nền; vui lòng đợi hoàn tất.",
        )

    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    portal_meta = dict((job.metadata or {}).get("tomec_portal") or {})
    if not portal_meta:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bài viết này chưa có dữ liệu liên kết từ Portal TOMEC.",
        )

    actor = resolve_verified_operator_actor(request)

    if payload.action == "fix_image":
        updated_job = job
        if job.status == OrchestratorJobStatus.MEDIA_APPROVED:
            updated_job = container.orchestrator.store.transition_status(
                job.job_id,
                OrchestratorJobStatus.AWAITING_MEDIA,
                actor=actor,
                clear_error=True,
                audit_detail={
                    "reason": "Mở lại Xưởng ảnh để sửa ảnh theo góp ý của Hạnh",
                    "code": portal_meta.get("code"),
                },
            )
        portal_meta["feedback_handling"] = "fixing_image"
        updated_job = container.orchestrator.store.update_metadata(
            updated_job.job_id,
            {"tomec_portal": portal_meta},
        )
        return {
            "ok": True,
            "action": "fix_image",
            "background_started": False,
            "job": updated_job.model_dump(mode="json"),
        }

    # For `manual_edit` or `ai_revise`, ensure job is in AWAITING_APPROVAL first if currently in media stages
    current_job = job
    if current_job.status in (
        OrchestratorJobStatus.AWAITING_MEDIA,
        OrchestratorJobStatus.MEDIA_APPROVED,
    ):
        try:
            current_job = container.orchestrator.reopen_content_review(
                current_job.job_id,
                project_slug_or_id=current_job.project_id,
                actor=actor,
                notes=f"Mở lại nội dung để xử lý góp ý của Hạnh ({portal_meta.get('code') or ''})",
            )
        except InvalidStateTransitionError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if payload.action == "manual_edit":
        portal_meta["feedback_handling"] = "manual_editing"
        updated_job = container.orchestrator.store.update_metadata(
            current_job.job_id,
            {"tomec_portal": portal_meta},
        )
        return {
            "ok": True,
            "action": "manual_edit",
            "background_started": False,
            "job": updated_job.model_dump(mode="json"),
        }

    # `ai_revise`: submit exact-patch revision using Hạnh's feedback
    revision_notes = build_hanh_revision_prompt(portal_meta, extra_notes=payload.extra_notes)
    try:
        action_res, _qa = container.orchestrator.request_revision(
            current_job.job_id,
            notes=revision_notes,
            project_slug_or_id=current_job.project_id,
            actor=actor,
            channel="api",
            rerun=False,
        )
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    portal_meta["feedback_handling"] = "ai_revising"
    container.orchestrator.store.update_metadata(
        current_job.job_id,
        {"tomec_portal": portal_meta},
    )

    target_job_id = action_res.job.job_id
    target_project_id = action_res.job.project_id

    def _rerun_job() -> Any:
        container.task_runner.events.publish(
            target_job_id,
            "status_update",
            {"status": "DRAFTING", "message": "Đang sửa bài theo ghi chú của Hạnh..."},
        )
        updated_job, updated_qa = container.orchestrator.process_job(
            target_job_id, project_slug_or_id=target_project_id
        )
        container.task_runner.events.publish(
            target_job_id,
            "status_update",
            {
                "status": updated_job.status.value,
                "last_qa_score": updated_job.last_qa_score,
                "last_qa_verdict": updated_job.last_qa_verdict,
            },
        )
        return updated_job, updated_qa

    fut = container.task_runner.submit(target_job_id, _rerun_job)
    bg_started = not fut.done() or fut.result() is not None
    refreshed = container.orchestrator.store.get_job(target_job_id, project_id=target_project_id)
    return {
        "ok": True,
        "action": "ai_revise",
        "background_started": bg_started,
        "revision_notes": revision_notes,
        "job": refreshed.model_dump(mode="json"),
    }
