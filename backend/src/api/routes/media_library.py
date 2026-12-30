"""Settings and previews for each project's raw image source."""
from pathlib import Path
from typing import Literal
import hashlib

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from src.api.deps import AppContainer, get_container
from src.api.security_local import resolve_verified_operator_actor
from src.core.media_library import (
    MAX_IMAGE_BYTES, MediaLibraryConfig, atomic_write_bytes, canonical_folder_url, library_dir,
    canonical_local_folder, load_library, local_original_path, normalized_image, save_library, source_image_path, sync_library,
)

from src.utils.article_exporter import build_content_disposition

router = APIRouter(prefix="/api/projects/{project_id}/media-library", tags=["Media Library"])


class LibraryUpdate(BaseModel):
    source_type: Literal["google_drive", "local"] = "google_drive"
    drive_folder_url: str = ""
    local_folder_path: str = ""
    illustration_count: int = Field(default=2, ge=1, le=3)


def _workspace(container: AppContainer, project_id: str) -> Path:
    project = container.project_service.get_project(project_id)
    return container.project_service.project_workspace_dir(project.slug)


@router.get("", response_model=MediaLibraryConfig)
def get_library(project_id: str, container: AppContainer = Depends(get_container)):
    return load_library(_workspace(container, project_id))


@router.put("", response_model=MediaLibraryConfig)
def update_library(project_id: str, body: LibraryUpdate, request: Request, container: AppContainer = Depends(get_container)):
    workspace = _workspace(container, project_id)
    config = load_library(workspace)
    try:
        url = canonical_folder_url(body.drive_folder_url)
        local_path = body.local_folder_path.strip().strip('"')
        if body.source_type == "local":
            local_path = str(canonical_local_folder(local_path))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    old_folder = config.local_folder_path if config.source_type == "local" else config.drive_folder_url
    new_folder = local_path if body.source_type == "local" else url
    if body.source_type != config.source_type or new_folder != old_folder:
        config.images = []
        config.synced_at = None
    config.drive_folder_url = url
    config.source_type = body.source_type
    config.local_folder_path = local_path
    config.illustration_count = body.illustration_count
    save_library(workspace, config)
    container.project_service.record_audit_log(
        project_id=project_id, actor=resolve_verified_operator_actor(request),
        action="media_library.settings_updated", target_type="project", target_id=project_id,
        details={"illustration_count": config.illustration_count, "source_type": config.source_type, "has_source_folder": bool(new_folder)},
    )
    return config


@router.post("/sync", response_model=MediaLibraryConfig)
def sync_source_library(project_id: str, container: AppContainer = Depends(get_container)):
    return sync_library(_workspace(container, project_id))


@router.get("/images/{file_id}")
def preview_source_image(
    project_id: str,
    file_id: str,
    original: bool = Query(default=False),
    download: bool = Query(default=False),
    container: AppContainer = Depends(get_container),
):
    try:
        workspace = _workspace(container, project_id)
        path = source_image_path(workspace, file_id)
        download_name = path.name
        config = load_library(workspace)
        matched = next((image for image in config.images if image.file_id == file_id), None)
        if matched and matched.name:
            download_name = matched.name
        if original and config.source_type == "local" and matched is not None:
            path = local_original_path(config, matched)
            download_name = path.name
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    mime_type = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(path.suffix.lower(), "image/png")
    headers = {"Cache-Control": "private, no-cache"}
    if download:
        headers["Content-Disposition"] = build_content_disposition(download_name)
    return FileResponse(path, media_type=mime_type, headers=headers)


@router.post("/logo", response_model=MediaLibraryConfig)
async def upload_logo(project_id: str, file: UploadFile = File(...), container: AppContainer = Depends(get_container)):
    workspace = _workspace(container, project_id)
    raw = await file.read(MAX_IMAGE_BYTES + 1)
    try:
        normalized = normalized_image(raw)
    except (ValueError, OSError) as exc:
        raise HTTPException(422, "Logo phải là ảnh PNG, JPG hoặc WebP hợp lệ, dưới 15 MB.") from exc
    config = load_library(workspace)
    config.logo_filename = "logo.png"
    config.logo_sha256 = hashlib.sha256(normalized).hexdigest()
    atomic_write_bytes(normalized, library_dir(workspace) / config.logo_filename)
    save_library(workspace, config)
    return config


@router.get("/logo")
def preview_logo(project_id: str, container: AppContainer = Depends(get_container)):
    path = library_dir(_workspace(container, project_id)) / "logo.png"
    if not path.is_file():
        raise HTTPException(404, "Chưa tải logo gốc.")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, no-cache"})
