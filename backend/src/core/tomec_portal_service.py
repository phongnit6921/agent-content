"""Project-isolated TOMEC Approval Portal (`hanhtomec.truongdx.id.vn`) integration service.

Provides:
- Per-project configuration (`tomec_portal.json` + `.credentials/tomec_portal_secret.json`)
- Pushing completed articles (content + internal links + approved images) directly to Hạnh (`WAIT_HANH`)
  with automatic sequential code reservation (`Bxxx`), Google Drive folder/Google Docs/PDF/image upload
  and optional local export mirror
- Batch & single-job status/feedback synchronization from `tomec-seo-portal`
- 1-click handling of Hạnh's revision feedback (AI patch, manual edit, or image studio)
- Automatic `PUBLISHED` sync back to `seotomec.truongdx.id.vn` once confirmed live on WordPress
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select

from src.clients.google_drive_client import (
    DriveUploadResult,
    GoogleDriveClient,
    _sanitize_drive_name,
    get_drive_oauth_status,
)
from src.core.db_models import OrchestratorJobORM
from src.core.exceptions import ConnectorError, PublishGuardrailError
from src.models.article import FinalArticlePayload
from src.models.orchestrator import OrchestratorJobRecord, OrchestratorJobStatus
from src.models.project import ProjectRead
from src.stages.stage19_qa_deterministic import scan_payload_placeholders_and_leaks
from src.utils.article_exporter import (
    ArticleExportBundle,
    convert_image_for_export,
    export_article_to_docx,
    export_article_to_pdf,
    resolve_article_export_bundle,
)

PORTAL_CONFIG_FILENAME = "tomec_portal.json"
PORTAL_SECRET_FILENAME = "tomec_portal_secret.json"
SOURCE_SYSTEM_ID = "school_do_seo_agent"
DEFAULT_PORTAL_BASE_URL = "https://hanhtomec.truongdx.id.vn"
DEFAULT_DRIVE_FOLDER = "Tomec 2026/SEO Agent"
MASKED_SECRET = "****"

PortalArticleStatus = Literal[
    "WAIT_DESIGN",
    "WAIT_DESIGN_FIX",
    "WAIT_CONTENT_PDF",
    "WAIT_CONTENT_REVISE",
    "WAIT_HANH",
    "WAIT_BOSS",
    "WAIT_SEO",
    "PUBLISHED",
    "CANCELLED",
]

PORTAL_STATUS_LABELS: dict[str, str] = {
    "WAIT_DESIGN": "Chờ Thiết kế",
    "WAIT_DESIGN_FIX": "Thiết kế sửa ảnh",
    "WAIT_CONTENT_PDF": "Chờ gắn PDF",
    "WAIT_CONTENT_REVISE": "Hạnh trả sửa",
    "WAIT_HANH": "Chờ Hạnh duyệt",
    "WAIT_BOSS": "Đã gửi Sếp đọc",
    "WAIT_SEO": "Sếp OK — Chờ đăng web",
    "PUBLISHED": "Đã đăng web",
    "CANCELLED": "Đã hủy / Bỏ",
}


class TomecPortalConfig(BaseModel):
    """Non-secret per-project settings for pushing articles to TOMEC Approval Portal."""

    enabled: bool = False
    portal_base_url: str = DEFAULT_PORTAL_BASE_URL
    default_writer: str = "Trường"
    default_designer: str = "AI"
    drive_folder_id_or_path: str = DEFAULT_DRIVE_FOLDER
    doc_share_role: Literal["reader", "commenter"] = "commenter"
    local_export_dir: str = ""
    auto_sync_published: bool = True
    last_portal_version: int | None = None


class TomecPortalConfigRead(TomecPortalConfig):
    """API-safe configuration payload with masked token and Drive OAuth status."""

    project_id: str
    project_slug: str
    has_agent_token: bool = False
    agent_token_masked: str = ""
    google_drive: dict[str, Any] = Field(default_factory=dict)


class TomecPortalConfigUpdate(BaseModel):
    """Partial update payload for per-project TOMEC Portal settings."""

    enabled: bool | None = None
    portal_base_url: str | None = None
    default_writer: str | None = None
    default_designer: str | None = None
    drive_folder_id_or_path: str | None = None
    doc_share_role: Literal["reader", "commenter"] | None = None
    local_export_dir: str | None = None
    auto_sync_published: bool | None = None
    agent_token: str | None = None


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tomec_portal_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _config_path(workspace_dir: Path) -> Path:
    return workspace_dir / PORTAL_CONFIG_FILENAME


def _secret_path(workspace_dir: Path) -> Path:
    return workspace_dir / ".credentials" / PORTAL_SECRET_FILENAME


def load_portal_config(workspace_dir: Path) -> TomecPortalConfig:
    path = _config_path(workspace_dir)
    if not path.is_file():
        return TomecPortalConfig()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return TomecPortalConfig.model_validate(raw)
    except Exception:
        return TomecPortalConfig()


def load_portal_token(workspace_dir: Path) -> str:
    path = _secret_path(workspace_dir)
    if not path.is_file():
        return ""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return str(raw.get("agent_token") or "").strip()
    except Exception:
        return ""


def save_portal_config(
    workspace_dir: Path,
    update: TomecPortalConfigUpdate,
) -> TomecPortalConfig:
    current = load_portal_config(workspace_dir)
    merged = current.model_dump()
    for field_name in (
        "enabled",
        "portal_base_url",
        "default_writer",
        "default_designer",
        "drive_folder_id_or_path",
        "doc_share_role",
        "local_export_dir",
        "auto_sync_published",
    ):
        val = getattr(update, field_name)
        if val is not None:
            if isinstance(val, str):
                val = val.strip()
            merged[field_name] = val

    if not merged.get("portal_base_url"):
        merged["portal_base_url"] = DEFAULT_PORTAL_BASE_URL
    merged["portal_base_url"] = str(merged["portal_base_url"]).rstrip("/")
    if not merged.get("drive_folder_id_or_path"):
        merged["drive_folder_id_or_path"] = DEFAULT_DRIVE_FOLDER

    validated = TomecPortalConfig.model_validate(merged)
    _atomic_write_json(_config_path(workspace_dir), validated.model_dump())

    if update.agent_token is not None:
        cleaned = update.agent_token.strip()
        if cleaned and cleaned != MASKED_SECRET and not set(cleaned) <= {"*"}:
            _atomic_write_json(
                _secret_path(workspace_dir),
                {
                    "agent_token": cleaned,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
            )
    return validated


def get_portal_config_read(
    project: ProjectRead,
    workspace_dir: Path,
    *,
    oauth_dir: str | Path | None = None,
) -> TomecPortalConfigRead:
    cfg = load_portal_config(workspace_dir)
    token = load_portal_token(workspace_dir)
    drive_status = get_drive_oauth_status(workspace_dir, oauth_dir=oauth_dir)
    return TomecPortalConfigRead(
        **cfg.model_dump(),
        project_id=project.id,
        project_slug=project.slug,
        has_agent_token=bool(token),
        agent_token_masked=MASKED_SECRET if token else "",
        google_drive=drive_status,
    )


def _portal_request(
    base_url: str,
    token: str,
    method: Literal["GET", "POST"],
    route: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    if not token:
        raise ConnectorError(
            "Chưa cấu hình Agent Token cho Portal TOMEC. Vui lòng nhập token trong Cài đặt dự án → Portal Duyệt bài."
        )
    url = f"{base_url.rstrip('/')}{route}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    own_client = http_client is None
    client = http_client or httpx.Client(timeout=30.0)
    try:
        resp = client.request(method, url, headers=headers, params=params, json=json_body)
        try:
            data = resp.json()
        except Exception:
            data = {}
        if resp.status_code == 401:
            raise ConnectorError("Agent Token của Portal TOMEC không đúng hoặc đã hết hạn (HTTP 401).")
        if resp.status_code >= 400:
            err_msg = str(data.get("error") or resp.text[:260] or f"HTTP {resp.status_code}")
            raise ConnectorError(f"Portal TOMEC ({route}) lỗi HTTP {resp.status_code}: {err_msg}")
        return data if isinstance(data, dict) else {"data": data}
    except httpx.HTTPError as exc:
        raise ConnectorError(f"Không thể kết nối tới {url}: {exc}") from exc
    finally:
        if own_client:
            client.close()


def test_portal_and_drive_connection(
    workspace_dir: Path,
    *,
    oauth_dir: str | Path | None = None,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    cfg = load_portal_config(workspace_dir)
    token = load_portal_token(workspace_dir)

    portal_res: dict[str, Any] = {"ok": False, "detail": ""}
    try:
        ping = _portal_request(
            cfg.portal_base_url,
            token,
            "GET",
            "/api/agent/ping",
            http_client=http_client,
        )
        portal_res = {
            "ok": True,
            "detail": (
                f"Kết nối Portal OK (version={ping.get('version')}, mã bài gần nhất=B{int(ping.get('last_code_num') or 0):03d})"
            ),
            "version": ping.get("version"),
            "last_code_num": ping.get("last_code_num"),
        }
    except Exception as exc:
        portal_res = {"ok": False, "detail": str(exc)}

    drive_res: dict[str, Any] = {"ok": False, "detail": ""}
    try:
        drive_client = GoogleDriveClient(workspace_dir, oauth_dir=oauth_dir, http_client=http_client)
        info = drive_client.test_connection()
        drive_res = {
            "ok": True,
            "detail": f"Google Drive OK ({info.get('email') or 'Đã kết nối'})",
            "email": info.get("email") or "",
        }
    except Exception as exc:
        drive_res = {"ok": False, "detail": str(exc)}

    return {
        "ok": bool(portal_res["ok"] and drive_res["ok"]),
        "portal": portal_res,
        "google_drive": drive_res,
    }


def _select_hero_and_extra_images(
    bundle: ArticleExportBundle,
) -> tuple[tuple[str, bytes, str] | None, list[tuple[str, bytes, str]]]:
    """Extract HERO image as PNG and remaining images as PNG/JPG for Drive upload."""
    hero_asset_filenames: set[str] = set()
    for asset in bundle.media_assets:
        if asset.image_type == "HERO":
            if asset.seo_filename:
                hero_asset_filenames.add(Path(asset.seo_filename).name.lower())
            if asset.local_path:
                hero_asset_filenames.add(Path(asset.local_path).name.lower())

    hero_tuple: tuple[str, bytes, str] | None = None
    extra_list: list[tuple[str, bytes, str]] = []

    for export_name, img_path in bundle.ready_image_files:
        if not img_path.is_file():
            continue
        is_hero = (
            hero_tuple is None
            and (
                export_name.lower() in hero_asset_filenames
                or img_path.name.lower() in hero_asset_filenames
                or "hero" in export_name.lower()
            )
        )
        raw_bytes, mime, out_name = convert_image_for_export(img_path, fmt="png" if is_hero else "jpg")
        if is_hero:
            hero_tuple = (out_name, raw_bytes, mime)
        else:
            extra_list.append((out_name, raw_bytes, mime))

    if hero_tuple is None and extra_list:
        # Fallback: first ready image becomes HERO if no asset explicitly tagged HERO
        first_name, first_bytes, first_mime = extra_list.pop(0)
        hero_tuple = (first_name, first_bytes, first_mime)

    return hero_tuple, extra_list


def _write_local_mirror(
    local_export_dir: str,
    *,
    code: str,
    title: str,
    review_round: int,
    docx_bytes: bytes,
    pdf_bytes: bytes,
    hero_image: tuple[str, bytes, str] | None,
    extra_images: list[tuple[str, bytes, str]],
) -> str:
    raw = str(local_export_dir or "").strip()
    if not raw:
        return ""
    base = Path(raw)
    clean_title = _sanitize_drive_name(title, max_len=75)
    round_suffix = f" (v{review_round})" if review_round > 1 else ""
    folder = base / f"{code} - {clean_title}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{code} - {clean_title}{round_suffix}.docx").write_bytes(docx_bytes)
    (folder / f"{code} - {clean_title}{round_suffix}.pdf").write_bytes(pdf_bytes)
    if hero_image is not None:
        h_name, h_bytes, _ = hero_image
        h_ext = Path(h_name).suffix or ".png"
        (folder / f"{code} - anh-dai-dien{round_suffix}{h_ext}").write_bytes(h_bytes)
    if extra_images:
        sub = folder / "Anh minh hoa"
        sub.mkdir(parents=True, exist_ok=True)
        for fname, raw_bytes, _ in extra_images:
            stem = _sanitize_drive_name(Path(fname).stem, max_len=60)
            ext = Path(fname).suffix or ".jpg"
            (sub / f"{stem}{round_suffix}{ext}").write_bytes(raw_bytes)
    return str(folder)


def _merge_article_into_portal_meta(
    existing_meta: dict[str, Any],
    article: dict[str, Any],
    *,
    drive_upload: DriveUploadResult | None = None,
    local_mirror_path: str = "",
    recent_logs: list[dict[str, Any]] | None = None,
    portal_base_url: str = DEFAULT_PORTAL_BASE_URL,
) -> dict[str, Any]:
    merged = dict(existing_meta or {})
    now_iso = datetime.now(timezone.utc).isoformat()
    status_val = str(article.get("status") or merged.get("portal_status") or "WAIT_HANH")
    prev_status = str(merged.get("portal_status") or "")

    merged.update(
        {
            "article_id": int(article["id"]) if article.get("id") is not None else merged.get("article_id"),
            "code": str(article.get("code") or merged.get("code") or ""),
            "portal_status": status_val,
            "portal_status_label": PORTAL_STATUS_LABELS.get(status_val, status_val),
            "portal_base_url": portal_base_url.rstrip("/"),
            "writer": str(article.get("writer") or merged.get("writer") or ""),
            "designer": str(article.get("designer") or merged.get("designer") or ""),
            "review_round": int(article.get("review_round") or merged.get("review_round") or 1),
            "revision_count": int(article.get("revision_count") or merged.get("revision_count") or 0),
            "hanh_feedback": str(article.get("hanh_feedback") or ""),
            "hanh_fix_type": str(article.get("hanh_fix_type") or ""),
            "design_note": str(article.get("design_note") or ""),
            "approved_at": str(article.get("approved_at") or ""),
            "web_link": str(article.get("web_link") or merged.get("web_link") or ""),
            "published_date": str(article.get("published_date") or merged.get("published_date") or ""),
            "doc_link": str(article.get("doc_link") or merged.get("doc_link") or ""),
            "pdf_link": str(article.get("pdf_link") or merged.get("pdf_link") or ""),
            "image_link": str(article.get("image_link") or merged.get("image_link") or ""),
            "portal_updated_at": str(article.get("updated_at") or merged.get("portal_updated_at") or ""),
            "last_synced_at": now_iso,
        }
    )
    if drive_upload is not None:
        merged["folder_id"] = drive_upload.folder_id
        merged["folder_link"] = drive_upload.folder_link
        merged["doc_id"] = drive_upload.doc_id
        merged["pdf_id"] = drive_upload.pdf_id
        merged["image_id"] = drive_upload.image_id
        merged["extra_image_links"] = drive_upload.extra_image_links
        merged["pushed_at"] = now_iso
        merged["feedback_handling"] = ""
    elif prev_status != status_val and status_val == "WAIT_CONTENT_REVISE":
        merged["feedback_handling"] = ""

    if local_mirror_path:
        merged["local_mirror_path"] = local_mirror_path
    if recent_logs is not None:
        merged["recent_logs"] = recent_logs
    return merged


def push_job_to_tomec_portal(
    container: Any,
    job: OrchestratorJobRecord,
    *,
    article_dir: Path,
    payload: FinalArticlePayload | None,
    writer: str | None = None,
    designer: str | None = None,
    note: str = "",
    actor: str = "operator",
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Export PDF/DOCX/Images, upload to Google Drive, and submit/resubmit article to `hanhtomec`."""
    project = container.project_service.get_project(job.project_id)
    workspace_dir = container.project_service.project_workspace_dir(project.slug)
    cfg = load_portal_config(workspace_dir)
    if not cfg.enabled:
        raise PublishGuardrailError(
            "Dự án này chưa bật cấu hình đẩy bài sang Portal TOMEC (hanhtomec.truongdx.id.vn)."
        )

    token = load_portal_token(workspace_dir)
    if not token:
        raise PublishGuardrailError(
            "Chưa cấu hình Agent Token của Portal TOMEC trong Cài đặt dự án."
        )

    if job.status not in (
        OrchestratorJobStatus.MEDIA_APPROVED,
        OrchestratorJobStatus.CMS_DRAFT_PUSHED,
    ):
        raise PublishGuardrailError(
            f"Chỉ được đẩy sang Hạnh duyệt khi bài đã hoàn tất Bước 3 (Đã duyệt ảnh). "
            f"Trạng thái hiện tại: {job.status.value}."
        )

    if not bool((job.metadata or {}).get("internal_links_applied")):
        raise PublishGuardrailError(
            "Chưa hoàn tất bước Thêm liên kết nội bộ (Bước 2). Vui lòng chèn link nội bộ trước khi đẩy cho Hạnh duyệt."
        )

    if payload is not None:
        all_ph, meta_ph, _leaks = scan_payload_placeholders_and_leaks(payload)
        if all_ph or meta_ph:
            raise PublishGuardrailError(
                f"Bài viết còn {len(all_ph) + len(meta_ph)} vị trí [CẦN BỔ SUNG]. "
                "Vui lòng điền đủ số liệu trước khi gửi Hạnh duyệt."
            )

    bundle = resolve_article_export_bundle(
        article_dir,
        job,
        payload,
        project_domain=project.domain or "",
    )
    if bundle is None:
        raise PublishGuardrailError("Không tìm thấy nội dung bài viết để xuất PDF/Google Docs.")

    if not bundle.ready_image_files:
        raise PublishGuardrailError("Bài viết chưa có file ảnh nào để gửi sang Hạnh duyệt.")

    existing_portal = dict((job.metadata or {}).get("tomec_portal") or {})
    existing_article_id = existing_portal.get("article_id")

    # 1. Reserve (or reuse) sequential code `Bxxx` on tomec-seo-portal
    reserved = _portal_request(
        cfg.portal_base_url,
        token,
        "POST",
        "/api/agent/articles/reserve-code",
        json_body={
            "article_id": existing_article_id,
            "source_system": SOURCE_SYSTEM_ID,
            "external_job_id": job.job_id,
        },
        http_client=http_client,
    )
    article_code = str(reserved.get("code") or "").strip().upper()
    if not article_code:
        raise ConnectorError("Portal TOMEC không trả về mã bài hợp lệ.")

    is_resubmit = bool(reserved.get("existing"))
    next_round = (int(reserved.get("review_round") or 0) + 1) if is_resubmit else 1
    reserved_article_id = reserved.get("article_id") or existing_article_id

    # 2. Build DOCX, PDF, HERO & illustration image bytes
    docx_bytes = export_article_to_docx(bundle, include_metadata=True)
    pdf_bytes = export_article_to_pdf(bundle, include_metadata=True)
    hero_image, extra_images = _select_hero_and_extra_images(bundle)

    # 3. Upload bundle to Google Drive (auto converts DOCX -> Google Docs & shares links)
    drive_client = GoogleDriveClient(
        workspace_dir,
        oauth_dir=container.settings.shared_google_oauth_dir or None,
        http_client=http_client,
    )
    drive_upload = drive_client.upload_article_package(
        root_folder_id_or_path=cfg.drive_folder_id_or_path,
        code=article_code,
        title=bundle.title,
        review_round=next_round,
        docx_bytes=docx_bytes,
        pdf_bytes=pdf_bytes,
        hero_image=hero_image,
        extra_images=extra_images,
        doc_share_role=cfg.doc_share_role,
    )

    # 4. Optional local mirror copy
    local_mirror_path = ""
    if cfg.local_export_dir:
        try:
            local_mirror_path = _write_local_mirror(
                cfg.local_export_dir,
                code=article_code,
                title=bundle.title,
                review_round=next_round,
                docx_bytes=docx_bytes,
                pdf_bytes=pdf_bytes,
                hero_image=hero_image,
                extra_images=extra_images,
            )
        except Exception:
            local_mirror_path = ""

    # 5. Submit/resubmit directly to `WAIT_HANH` on tomec-seo-portal
    eff_writer = (writer or cfg.default_writer or "Trường").strip()
    eff_designer = (designer or cfg.default_designer or "AI").strip()
    submit_resp = _portal_request(
        cfg.portal_base_url,
        token,
        "POST",
        "/api/agent/articles/submit-hanh",
        json_body={
            "article_id": reserved_article_id,
            "source_system": SOURCE_SYSTEM_ID,
            "external_job_id": job.job_id,
            "code": article_code,
            "title": bundle.title,
            "writer": eff_writer,
            "designer": eff_designer,
            "doc_link": drive_upload.doc_link,
            "image_link": drive_upload.image_link,
            "pdf_link": drive_upload.pdf_link,
            "note": note.strip() or (f"Gửi lại vòng {next_round} từ SEO Agent" if is_resubmit else "Bài hoàn chỉnh từ SEO Agent"),
        },
        http_client=http_client,
    )
    article_row = submit_resp.get("article") or {}

    portal_meta = _merge_article_into_portal_meta(
        existing_portal,
        article_row,
        drive_upload=drive_upload,
        local_mirror_path=local_mirror_path,
        portal_base_url=cfg.portal_base_url,
    )
    updated_job = container.orchestrator.store.update_metadata(
        job.job_id,
        {"tomec_portal": portal_meta},
    )

    container.project_service.record_audit_log(
        project_id=job.project_id,
        job_id=job.system_job_id,
        actor=actor,
        action="tomec_portal.pushed_to_hanh",
        target_type="orchestrator_job",
        target_id=job.job_id,
        details={
            "code": portal_meta.get("code"),
            "article_id": portal_meta.get("article_id"),
            "review_round": portal_meta.get("review_round"),
            "resubmit": is_resubmit,
            "doc_link": portal_meta.get("doc_link"),
            "pdf_link": portal_meta.get("pdf_link"),
            "image_link": portal_meta.get("image_link"),
        },
    )
    container.task_runner.events.publish(
        job.job_id,
        "tomec_portal_update",
        {
            "code": portal_meta.get("code"),
            "portal_status": portal_meta.get("portal_status"),
            "review_round": portal_meta.get("review_round"),
        },
    )

    return {
        "ok": True,
        "resubmitted": is_resubmit,
        "job": updated_job,
        "portal": portal_meta,
    }


def sync_project_portal_statuses(
    container: Any,
    project: ProjectRead,
    *,
    job_ids: list[str] | None = None,
    include_logs: bool = False,
    force: bool = False,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Sync live Hạnh/Sếp/SEO statuses & revision notes from `tomec-seo-portal` back into SQLite jobs."""
    workspace_dir = container.project_service.project_workspace_dir(project.slug)
    cfg = load_portal_config(workspace_dir)
    if not cfg.enabled:
        return {
            "ok": True,
            "enabled": False,
            "synced_count": 0,
            "changed_count": 0,
            "counts": {},
            "items": [],
        }

    token = load_portal_token(workspace_dir)
    if not token:
        raise ConnectorError("Chưa cấu hình Agent Token cho Portal TOMEC.")

    with container.db.session() as sess:
        stmt = select(OrchestratorJobORM).where(OrchestratorJobORM.project_id == project.id)
        if job_ids:
            stmt = stmt.where(OrchestratorJobORM.job_id.in_(job_ids))
        rows = sess.execute(stmt).scalars().all()

    tracked_jobs: list[tuple[OrchestratorJobRecord, dict[str, Any]]] = []
    for orm in rows:
        meta = json.loads(orm.metadata_json or "{}")
        pm = meta.get("tomec_portal")
        if isinstance(pm, dict) and (pm.get("article_id") or pm.get("code")):
            tracked_jobs.append(
                (container.orchestrator.store._to_job_record(orm, project_slug=project.slug), pm)
            )

    if not tracked_jobs:
        return {
            "ok": True,
            "enabled": True,
            "synced_count": 0,
            "changed_count": 0,
            "counts": {},
            "items": [],
        }

    ids = [int(pm["article_id"]) for _, pm in tracked_jobs if pm.get("article_id")]
    params: dict[str, Any] = {
        "source_system": SOURCE_SYSTEM_ID,
        "include_logs": "1" if include_logs else "0",
    }
    if ids:
        params["ids"] = ",".join(str(i) for i in ids)
    else:
        params["external_job_ids"] = ",".join(j.job_id for j, _ in tracked_jobs)

    if not force and not include_logs and not job_ids and cfg.last_portal_version is not None:
        params["since_version"] = str(cfg.last_portal_version)

    resp = _portal_request(
        cfg.portal_base_url,
        token,
        "GET",
        "/api/agent/articles/status",
        params=params,
        http_client=http_client,
    )

    remote_version = resp.get("version")
    if isinstance(remote_version, int) and remote_version != cfg.last_portal_version:
        cfg.last_portal_version = remote_version
        _atomic_write_json(_config_path(workspace_dir), cfg.model_dump())

    counts: dict[str, int] = {}
    items: list[dict[str, Any]] = []
    changed_count = 0

    if resp.get("unchanged"):
        for job, pm in tracked_jobs:
            st = str(pm.get("portal_status") or "")
            counts[st] = counts.get(st, 0) + 1
            items.append({"job_id": job.job_id, "slug": job.slug, "portal": pm, "changed": False})
        return {
            "ok": True,
            "enabled": True,
            "unchanged": True,
            "version": remote_version,
            "synced_count": len(tracked_jobs),
            "changed_count": 0,
            "counts": counts,
            "items": items,
        }

    remote_articles = resp.get("articles") or []
    logs_by_article = resp.get("logs_by_article") or {}
    by_id = {int(a["id"]): a for a in remote_articles if a.get("id") is not None}
    by_ext = {str(a.get("external_job_id") or ""): a for a in remote_articles if a.get("external_job_id")}

    for job, pm in tracked_jobs:
        remote = None
        if pm.get("article_id") is not None:
            remote = by_id.get(int(pm["article_id"]))
        if remote is None:
            remote = by_ext.get(job.job_id)

        if remote is None:
            st = str(pm.get("portal_status") or "")
            counts[st] = counts.get(st, 0) + 1
            items.append({"job_id": job.job_id, "slug": job.slug, "portal": pm, "changed": False})
            continue

        prev_sig = (
            pm.get("portal_status"),
            pm.get("hanh_feedback"),
            pm.get("hanh_fix_type"),
            pm.get("design_note"),
            pm.get("revision_count"),
            pm.get("review_round"),
            pm.get("web_link"),
        )
        art_logs = logs_by_article.get(str(remote["id"])) if include_logs else None
        merged = _merge_article_into_portal_meta(
            pm,
            remote,
            recent_logs=art_logs,
            portal_base_url=cfg.portal_base_url,
        )
        new_sig = (
            merged.get("portal_status"),
            merged.get("hanh_feedback"),
            merged.get("hanh_fix_type"),
            merged.get("design_note"),
            merged.get("revision_count"),
            merged.get("review_round"),
            merged.get("web_link"),
        )
        changed = prev_sig != new_sig
        container.orchestrator.store.update_metadata(job.job_id, {"tomec_portal": merged})
        if changed:
            changed_count += 1
            container.task_runner.events.publish(
                job.job_id,
                "tomec_portal_update",
                {
                    "code": merged.get("code"),
                    "portal_status": merged.get("portal_status"),
                    "hanh_feedback": merged.get("hanh_feedback"),
                },
            )
        st = str(merged.get("portal_status") or "")
        counts[st] = counts.get(st, 0) + 1
        items.append({"job_id": job.job_id, "slug": job.slug, "portal": merged, "changed": changed})

    return {
        "ok": True,
        "enabled": True,
        "unchanged": False,
        "version": remote_version,
        "synced_count": len(tracked_jobs),
        "changed_count": changed_count,
        "counts": counts,
        "items": items,
    }


def sync_live_publication_to_portal(
    container: Any,
    job: OrchestratorJobRecord,
    *,
    web_link: str,
    actor: str = "SEO Agent",
    http_client: httpx.Client | None = None,
) -> dict[str, Any] | None:
    """Best-effort notification to `tomec-seo-portal` when a tracked article is confirmed live on WP."""
    pm = dict((job.metadata or {}).get("tomec_portal") or {})
    article_id = pm.get("article_id")
    if not article_id or not web_link:
        return None

    project = container.project_service.get_project(job.project_id)
    workspace_dir = container.project_service.project_workspace_dir(project.slug)
    cfg = load_portal_config(workspace_dir)
    if not cfg.enabled or not cfg.auto_sync_published:
        return None
    token = load_portal_token(workspace_dir)
    if not token:
        return None

    try:
        resp = _portal_request(
            cfg.portal_base_url,
            token,
            "POST",
            f"/api/agent/articles/{int(article_id)}/mark-published",
            json_body={
                "web_link": web_link,
                "actor_name": actor or "SEO Agent",
                "note": f"Xác nhận đã xuất bản từ SchoolDoSEOAgent ({web_link})",
            },
            http_client=http_client,
        )
        article_row = resp.get("article") or {}
        merged = _merge_article_into_portal_meta(
            pm,
            article_row,
            portal_base_url=cfg.portal_base_url,
        )
        merged["publish_sync_error"] = ""
        container.orchestrator.store.update_metadata(job.job_id, {"tomec_portal": merged})
        return merged
    except Exception as exc:
        pm["publish_sync_error"] = str(exc)
        container.orchestrator.store.update_metadata(job.job_id, {"tomec_portal": pm})
        return pm


def build_hanh_revision_prompt(portal_meta: dict[str, Any], extra_notes: str = "") -> str:
    """Format Hạnh's feedback clearly for Stage 9 exact-patch revision."""
    code = str(portal_meta.get("code") or "").strip()
    rev = int(portal_meta.get("revision_count") or 1)
    fix_type = str(portal_meta.get("hanh_fix_type") or "content").strip()
    fb = str(portal_meta.get("hanh_feedback") or "").strip()
    dnote = str(portal_meta.get("design_note") or "").strip()

    parts = [f"[Yêu cầu sửa từ Hạnh — Mã bài {code or 'TOMEC'} · Lần {rev}]"]
    if fb:
        parts.append(f"Nội dung cần sửa: {fb}")
    if dnote and dnote != fb and fix_type in ("image", "both"):
        parts.append(f"Ghi chú phần ảnh đại diện (tham khảo ngữ cảnh): {dnote}")
    if extra_notes.strip():
        parts.append(f"Ghi chú bổ sung từ biên tập viên: {extra_notes.strip()}")
    parts.append(
        "Chỉ sửa chính xác các đoạn/ý được yêu cầu ở trên, giữ nguyên cấu trúc chuẩn SEO, liên kết nội bộ và dữ kiện đã kiểm chứng."
    )
    return "\n".join(parts)
