"""Isolated per-project Google Drive OAuth 2.0 & multipart upload client.

Used by the TOMEC Portal integration to:
- Authenticate once via standard Google Desktop OAuth loopback (`drive` + `userinfo.email`)
- Create/locate project & article folders in the user's Google Drive (syncs to `G:\\My Drive\\...`)
- Upload DOCX converted natively into Google Docs (`application/vnd.google-apps.document`)
- Upload PDF, HERO image, and illustration assets
- Enable shareable view/comment permissions automatically and return clean links
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode

import httpx

from src.clients.google_oauth import (
    DEFAULT_TOKEN_URI,
    load_oauth_client_config,
    resolve_shared_oauth_dir,
)
from src.core.exceptions import ConnectorError

DRIVE_OAUTH_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/userinfo.email",
)
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD_BASE = "https://www.googleapis.com/upload/drive/v3"
GOOGLE_FOLDER_MIME = "application/vnd.google-apps.folder"
GOOGLE_DOC_MIME = "application/vnd.google-apps.document"
DRIVE_TOKEN_FILENAME = "google_drive_token.json"
ACCESS_TOKEN_MARGIN_SECONDS = 90
STATE_TTL_SECONDS = 900

_DRIVE_TOKEN_LOCK = threading.Lock()
_DRIVE_FOLDER_URL_RE = re.compile(r"/folders/([a-zA-Z0-9_-]{10,})")
_DRIVE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{18,}$")


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".gdrive_", suffix=".tmp", dir=str(path.parent))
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


def _drive_token_path(workspace_dir: Path) -> Path:
    return workspace_dir / ".credentials" / DRIVE_TOKEN_FILENAME


def _load_client_cfg(oauth_dir: str | Path | None = None) -> dict[str, Any]:
    resolved = resolve_shared_oauth_dir(oauth_dir)
    if resolved is None or not resolved.is_dir():
        raise ConnectorError(
            "Không tìm thấy thư mục Google OAuth client_secret*.json "
            "(mặc định: D:\\For me\\ga4-gsc-mcp\\credentials)."
        )
    return load_oauth_client_config(resolved)


def _state_signing_key(client_secret: str) -> bytes:
    return hashlib.sha256(f"school-do-seo-agent-drive-oauth:{client_secret}".encode("utf-8")).digest()


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def build_drive_oauth_state(project_id: str, client_secret: str) -> str:
    payload = {
        "project_id": project_id,
        "nonce": secrets.token_urlsafe(12),
        "exp": int(time.time()) + STATE_TTL_SECONDS,
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(_state_signing_key(client_secret), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def verify_drive_oauth_state(state: str, client_secret: str) -> str:
    if not state or "." not in state:
        raise ConnectorError("OAuth state không hợp lệ.")
    payload_b64, sig_b64 = state.split(".", 1)
    expected_sig = _b64url_encode(
        hmac.new(_state_signing_key(client_secret), payload_b64.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise ConnectorError("Chữ ký OAuth state không hợp lệ.")
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise ConnectorError(f"Không giải mã được OAuth state: {exc}") from exc
    if int(payload.get("exp") or 0) < int(time.time()):
        raise ConnectorError("Phiên ủy quyền Google Drive đã hết hạn, vui lòng thử lại.")
    project_id = str(payload.get("project_id") or "").strip()
    if not project_id:
        raise ConnectorError("OAuth state thiếu project_id.")
    return project_id


def get_drive_oauth_status(
    workspace_dir: Path,
    *,
    oauth_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Return non-secret Google Drive OAuth status for a project."""
    resolved_oauth = resolve_shared_oauth_dir(oauth_dir)
    has_client = False
    client_error: str | None = None
    if resolved_oauth is not None and resolved_oauth.is_dir():
        try:
            load_oauth_client_config(resolved_oauth)
            has_client = True
        except ConnectorError as exc:
            client_error = str(exc)
    else:
        client_error = (
            "Chưa tìm thấy file client_secret*.json (mặc định tại D:\\For me\\ga4-gsc-mcp\\credentials)."
        )

    token_path = _drive_token_path(workspace_dir)
    if not token_path.is_file():
        return {
            "connected": False,
            "has_client_secret": has_client,
            "email": "",
            "scopes": [],
            "has_refresh_token": False,
            "expiry_date": None,
            "error": client_error,
        }

    try:
        data = json.loads(token_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "connected": False,
            "has_client_secret": has_client,
            "email": "",
            "scopes": [],
            "has_refresh_token": False,
            "expiry_date": None,
            "error": f"File google_drive_token.json bị lỗi: {exc}",
        }

    has_refresh = bool(str(data.get("refresh_token") or "").strip())
    has_access = bool(str(data.get("access_token") or "").strip())
    scopes_raw = data.get("scope") or ""
    scopes = [s for s in str(scopes_raw).split() if s] if isinstance(scopes_raw, str) else list(scopes_raw)
    expiry_ms = data.get("expiry_date")
    expiry_iso: str | None = None
    if isinstance(expiry_ms, (int, float)) and expiry_ms > 0:
        expiry_iso = datetime.fromtimestamp(expiry_ms / 1000.0, tz=timezone.utc).isoformat()

    return {
        "connected": has_client and (has_refresh or has_access),
        "has_client_secret": has_client,
        "email": str(data.get("email") or ""),
        "scopes": scopes,
        "has_refresh_token": has_refresh,
        "expiry_date": expiry_iso,
        "error": client_error,
    }


def build_drive_auth_url(
    project_id: str,
    redirect_uri: str,
    *,
    oauth_dir: str | Path | None = None,
) -> tuple[str, str]:
    """Generate Google OAuth 2.0 consent URL for Drive upload access."""
    cfg = _load_client_cfg(oauth_dir)
    state = build_drive_oauth_state(project_id, cfg["client_secret"])
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(DRIVE_OAUTH_SCOPES),
        "access_type": "offline",
        "prompt": "consent select_account",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}", state


def exchange_drive_oauth_code(
    code: str,
    redirect_uri: str,
    workspace_dir: Path,
    *,
    oauth_dir: str | Path | None = None,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Exchange OAuth authorization code for tokens and persist in project `.credentials`."""
    cfg = _load_client_cfg(oauth_dir)
    own_client = http_client is None
    client = http_client or httpx.Client(timeout=30.0)
    try:
        resp = client.post(
            cfg["token_uri"] or DEFAULT_TOKEN_URI,
            data={
                "code": code,
                "client_id": cfg["client_id"],
                "client_secret": cfg["client_secret"],
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if resp.status_code >= 400:
            raise ConnectorError(
                f"Đổi mã Google OAuth thất bại (HTTP {resp.status_code}): {resp.text[:300]}"
            )
        token_data = resp.json()
        access_token = str(token_data.get("access_token") or "").strip()
        if not access_token:
            raise ConnectorError("Google OAuth không trả về access_token.")

        expires_in = int(token_data.get("expires_in") or 3600)
        expiry_ms = int((time.time() + expires_in) * 1000)

        email = ""
        try:
            u_resp = client.get(
                GOOGLE_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if u_resp.status_code == 200:
                email = str(u_resp.json().get("email") or "").strip()
        except Exception:
            pass

        token_path = _drive_token_path(workspace_dir)
        existing_refresh = ""
        if token_path.is_file():
            try:
                existing_refresh = str(
                    json.loads(token_path.read_text(encoding="utf-8")).get("refresh_token") or ""
                ).strip()
            except Exception:
                existing_refresh = ""

        persisted = {
            "access_token": access_token,
            "refresh_token": str(token_data.get("refresh_token") or existing_refresh).strip(),
            "token_type": str(token_data.get("token_type") or "Bearer"),
            "scope": str(token_data.get("scope") or " ".join(DRIVE_OAUTH_SCOPES)),
            "expiry_date": expiry_ms,
            "email": email,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        with _DRIVE_TOKEN_LOCK:
            _atomic_write_json(token_path, persisted)

        return {
            "connected": True,
            "email": email,
            "has_refresh_token": bool(persisted["refresh_token"]),
        }
    finally:
        if own_client:
            client.close()


def disconnect_drive_oauth(workspace_dir: Path) -> bool:
    token_path = _drive_token_path(workspace_dir)
    if token_path.is_file():
        token_path.unlink()
        return True
    return False


def get_valid_drive_access_token(
    workspace_dir: Path,
    *,
    oauth_dir: str | Path | None = None,
    http_client: httpx.Client | None = None,
) -> str:
    """Return a valid Google Drive Bearer access token, refreshing automatically if expired."""
    token_path = _drive_token_path(workspace_dir)
    if not token_path.is_file():
        raise ConnectorError(
            "Chưa kết nối Google Drive cho dự án này. Hãy vào Cài đặt dự án → Portal Duyệt bài để bấm 'Kết nối Google Drive'."
        )

    with _DRIVE_TOKEN_LOCK:
        try:
            data = json.loads(token_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ConnectorError(f"File token Google Drive bị hỏng: {exc}") from exc

        access_token = str(data.get("access_token") or "").strip()
        expiry_ms = int(data.get("expiry_date") or 0)
        now_ms = int(time.time() * 1000)
        if access_token and expiry_ms > now_ms + ACCESS_TOKEN_MARGIN_SECONDS * 1000:
            return access_token

        refresh_token = str(data.get("refresh_token") or "").strip()
        if not refresh_token:
            raise ConnectorError(
                "Token Google Drive đã hết hạn và thiếu refresh_token. Vui lòng kết nối lại Google Drive."
            )

        cfg = _load_client_cfg(oauth_dir)
        own_client = http_client is None
        client = http_client or httpx.Client(timeout=30.0)
        try:
            resp = client.post(
                cfg["token_uri"] or DEFAULT_TOKEN_URI,
                data={
                    "client_id": cfg["client_id"],
                    "client_secret": cfg["client_secret"],
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            if resp.status_code >= 400:
                raise ConnectorError(
                    f"Làm mới token Google Drive thất bại (HTTP {resp.status_code}). "
                    "Vui lòng kết nối lại Google Drive trong Cài đặt dự án."
                )
            refreshed = resp.json()
            new_access = str(refreshed.get("access_token") or "").strip()
            if not new_access:
                raise ConnectorError("Google không trả về access_token mới khi refresh.")
            expires_in = int(refreshed.get("expires_in") or 3600)
            data["access_token"] = new_access
            data["expiry_date"] = int((time.time() + expires_in) * 1000)
            if refreshed.get("scope"):
                data["scope"] = str(refreshed["scope"])
            data["updated_at"] = datetime.now(timezone.utc).isoformat()
            _atomic_write_json(token_path, data)
            return new_access
        finally:
            if own_client:
                client.close()


def _sanitize_drive_name(name: str, max_len: int = 90) -> str:
    clean = re.sub(r'[<>:"/\\|?*\r\n]+', " ", str(name or "")).strip()
    clean = re.sub(r"\s+", " ", clean)
    return (clean[:max_len].rstrip(" .") or "article")


def _escape_drive_query(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


@dataclass
class DriveUploadResult:
    """Links and IDs produced when uploading an article package to Google Drive."""

    folder_id: str
    folder_link: str
    doc_id: str
    doc_link: str
    pdf_id: str
    pdf_link: str
    image_id: str = ""
    image_link: str = ""
    extra_image_links: list[dict[str, str]] = field(default_factory=list)


class GoogleDriveClient:
    """Thin httpx Google Drive v3 client for uploading TOMEC article review bundles."""

    def __init__(
        self,
        workspace_dir: Path,
        *,
        oauth_dir: str | Path | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.workspace_dir = workspace_dir
        self.oauth_dir = oauth_dir
        self._external_client = http_client

    def _client(self) -> tuple[httpx.Client, bool]:
        if self._external_client is not None:
            return self._external_client, False
        return httpx.Client(timeout=120.0), True

    def _headers(self, client: httpx.Client) -> dict[str, str]:
        token = get_valid_drive_access_token(
            self.workspace_dir,
            oauth_dir=self.oauth_dir,
            http_client=client,
        )
        return {"Authorization": f"Bearer {token}"}

    def test_connection(self) -> dict[str, Any]:
        client, own = self._client()
        try:
            resp = client.get(
                f"{DRIVE_API_BASE}/about",
                params={"fields": "user(displayName,emailAddress)"},
                headers=self._headers(client),
            )
            if resp.status_code >= 400:
                raise ConnectorError(f"Google Drive API HTTP {resp.status_code}: {resp.text[:240]}")
            user = resp.json().get("user") or {}
            return {
                "ok": True,
                "email": str(user.get("emailAddress") or ""),
                "display_name": str(user.get("displayName") or ""),
            }
        finally:
            if own:
                client.close()

    def _find_folder(self, client: httpx.Client, parent_id: str, name: str) -> dict[str, Any] | None:
        q = (
            f"name = '{_escape_drive_query(name)}' "
            f"and mimeType = '{GOOGLE_FOLDER_MIME}' "
            f"and '{parent_id}' in parents and trashed = false"
        )
        resp = client.get(
            f"{DRIVE_API_BASE}/files",
            params={"q": q, "fields": "files(id,name,webViewLink)", "pageSize": 5},
            headers=self._headers(client),
        )
        if resp.status_code >= 400:
            raise ConnectorError(f"Tìm thư mục Drive thất bại (HTTP {resp.status_code}): {resp.text[:240]}")
        files = resp.json().get("files") or []
        return files[0] if files else None

    def _find_folder_by_code_prefix(
        self, client: httpx.Client, parent_id: str, code: str
    ) -> dict[str, Any] | None:
        q = (
            f"name contains '{_escape_drive_query(code)}' "
            f"and mimeType = '{GOOGLE_FOLDER_MIME}' "
            f"and '{parent_id}' in parents and trashed = false"
        )
        resp = client.get(
            f"{DRIVE_API_BASE}/files",
            params={"q": q, "fields": "files(id,name,webViewLink)", "pageSize": 10},
            headers=self._headers(client),
        )
        if resp.status_code >= 400:
            return None
        prefix_upper = code.upper()
        for item in resp.json().get("files") or []:
            nm = str(item.get("name") or "").strip().upper()
            if nm == prefix_upper or nm.startswith(f"{prefix_upper} ") or nm.startswith(f"{prefix_upper}-"):
                return item
        return None

    def _create_folder(self, client: httpx.Client, parent_id: str, name: str) -> dict[str, Any]:
        resp = client.post(
            f"{DRIVE_API_BASE}/files",
            params={"fields": "id,name,webViewLink"},
            headers={**self._headers(client), "Content-Type": "application/json"},
            json={
                "name": name,
                "mimeType": GOOGLE_FOLDER_MIME,
                "parents": [parent_id],
            },
        )
        if resp.status_code >= 400:
            raise ConnectorError(f"Tạo thư mục Drive '{name}' thất bại (HTTP {resp.status_code}): {resp.text[:240]}")
        return resp.json()

    def ensure_folder(self, client: httpx.Client, parent_id: str, name: str) -> dict[str, Any]:
        existing = self._find_folder(client, parent_id, name)
        if existing:
            return existing
        return self._create_folder(client, parent_id, name)

    def resolve_root_folder(self, client: httpx.Client, folder_id_or_path: str) -> dict[str, Any]:
        raw = str(folder_id_or_path or "").strip() or "Tomec 2026/SEO Agent"
        url_match = _DRIVE_FOLDER_URL_RE.search(raw)
        candidate_id = url_match.group(1) if url_match else (raw if _DRIVE_ID_RE.match(raw) else "")
        if candidate_id:
            resp = client.get(
                f"{DRIVE_API_BASE}/files/{candidate_id}",
                params={"fields": "id,name,mimeType,webViewLink,trashed"},
                headers=self._headers(client),
            )
            if resp.status_code == 200:
                meta = resp.json()
                if meta.get("mimeType") == GOOGLE_FOLDER_MIME and not meta.get("trashed"):
                    return meta
            raise ConnectorError(
                f"Không tìm thấy thư mục Google Drive với ID '{candidate_id}' hoặc tài khoản không có quyền truy cập."
            )

        segments = [seg.strip() for seg in re.split(r"[/\\]+", raw) if seg.strip()]
        if not segments:
            segments = ["Tomec 2026", "SEO Agent"]
        # Strip leading "My Drive" / "G:" if user pasted a local G:\My Drive\... path
        if segments and re.match(r"^[a-zA-Z]:$", segments[0]):
            segments = segments[1:]
        if segments and segments[0].lower() in ("my drive", "drive của tôi"):
            segments = segments[1:]
        if not segments:
            segments = ["Tomec 2026", "SEO Agent"]

        parent_id = "root"
        current: dict[str, Any] = {"id": "root", "name": "My Drive", "webViewLink": "https://drive.google.com/drive/my-drive"}
        for seg in segments:
            current = self.ensure_folder(client, parent_id, seg)
            parent_id = str(current["id"])
        return current

    def set_anyone_permission(
        self,
        client: httpx.Client,
        file_id: str,
        role: Literal["reader", "commenter", "writer"] = "reader",
    ) -> None:
        resp = client.post(
            f"{DRIVE_API_BASE}/files/{file_id}/permissions",
            headers={**self._headers(client), "Content-Type": "application/json"},
            json={"type": "anyone", "role": role},
        )
        if resp.status_code >= 400:
            raise ConnectorError(
                f"Không bật được quyền chia sẻ ({role}) cho file Drive {file_id}: HTTP {resp.status_code} {resp.text[:200]}"
            )

    def upload_multipart(
        self,
        client: httpx.Client,
        *,
        parent_id: str,
        name: str,
        content_bytes: bytes,
        source_mime: str,
        target_mime: str | None = None,
    ) -> dict[str, Any]:
        boundary = f"school_do_seo_{uuid.uuid4().hex}"
        metadata: dict[str, Any] = {"name": name, "parents": [parent_id]}
        if target_mime:
            metadata["mimeType"] = target_mime

        meta_json = json.dumps(metadata, ensure_ascii=False).encode("utf-8")
        body = (
            f"--{boundary}\r\n"
            f"Content-Type: application/json; charset=UTF-8\r\n\r\n"
        ).encode("utf-8") + meta_json + (
            f"\r\n--{boundary}\r\n"
            f"Content-Type: {source_mime}\r\n\r\n"
        ).encode("utf-8") + content_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

        headers = {
            **self._headers(client),
            "Content-Type": f"multipart/related; boundary={boundary}",
        }
        resp = client.post(
            f"{DRIVE_UPLOAD_BASE}/files",
            params={"uploadType": "multipart", "fields": "id,name,mimeType,webViewLink"},
            headers=headers,
            content=body,
        )
        if resp.status_code >= 400:
            raise ConnectorError(
                f"Upload file '{name}' lên Google Drive thất bại (HTTP {resp.status_code}): {resp.text[:260]}"
            )
        return resp.json()

    def upload_article_package(
        self,
        *,
        root_folder_id_or_path: str,
        code: str,
        title: str,
        review_round: int,
        docx_bytes: bytes,
        pdf_bytes: bytes,
        hero_image: tuple[str, bytes, str] | None = None,
        extra_images: list[tuple[str, bytes, str]] | None = None,
        doc_share_role: Literal["reader", "commenter"] = "commenter",
    ) -> DriveUploadResult:
        """Create/reuse article folder in Google Drive and upload Google Doc, PDF, HERO & illustrations."""
        clean_code = str(code or "").strip().upper() or "B000"
        clean_title = _sanitize_drive_name(title, max_len=75)
        round_suffix = f" (v{review_round})" if review_round > 1 else ""
        folder_name = f"{clean_code} - {clean_title}"

        client, own = self._client()
        try:
            root_folder = self.resolve_root_folder(client, root_folder_id_or_path)
            root_id = str(root_folder["id"])

            art_folder = (
                self._find_folder_by_code_prefix(client, root_id, clean_code)
                or self.ensure_folder(client, root_id, folder_name)
            )
            art_folder_id = str(art_folder["id"])
            art_folder_link = str(
                art_folder.get("webViewLink") or f"https://drive.google.com/drive/folders/{art_folder_id}"
            )
            self.set_anyone_permission(client, art_folder_id, role="reader")

            # 1. Upload DOCX -> natively converted to Google Docs
            doc_name = f"{clean_code} - {clean_title}{round_suffix}"
            doc_meta = self.upload_multipart(
                client,
                parent_id=art_folder_id,
                name=doc_name,
                content_bytes=docx_bytes,
                source_mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                target_mime=GOOGLE_DOC_MIME,
            )
            doc_id = str(doc_meta["id"])
            self.set_anyone_permission(client, doc_id, role=doc_share_role)
            doc_link = f"https://docs.google.com/document/d/{doc_id}/edit"

            # 2. Upload PDF
            pdf_name = f"{clean_code} - {clean_title}{round_suffix}.pdf"
            pdf_meta = self.upload_multipart(
                client,
                parent_id=art_folder_id,
                name=pdf_name,
                content_bytes=pdf_bytes,
                source_mime="application/pdf",
            )
            pdf_id = str(pdf_meta["id"])
            self.set_anyone_permission(client, pdf_id, role="reader")
            pdf_link = f"https://drive.google.com/file/d/{pdf_id}/view"

            # 3. Upload HERO image
            image_id = ""
            image_link = ""
            if hero_image is not None:
                hero_fname, hero_bytes, hero_mime = hero_image
                hero_ext = Path(hero_fname).suffix or ".png"
                hero_drive_name = f"{clean_code} - anh-dai-dien{round_suffix}{hero_ext}"
                hero_meta = self.upload_multipart(
                    client,
                    parent_id=art_folder_id,
                    name=hero_drive_name,
                    content_bytes=hero_bytes,
                    source_mime=hero_mime,
                )
                image_id = str(hero_meta["id"])
                self.set_anyone_permission(client, image_id, role="reader")
                image_link = f"https://drive.google.com/file/d/{image_id}/view"

            # 4. Upload illustration images (if any) into subfolder "Anh minh hoa"
            extra_links: list[dict[str, str]] = []
            if extra_images:
                img_folder = self.ensure_folder(client, art_folder_id, "Anh minh hoa")
                img_folder_id = str(img_folder["id"])
                self.set_anyone_permission(client, img_folder_id, role="reader")
                for fname, raw_bytes, mime in extra_images:
                    stem = _sanitize_drive_name(Path(fname).stem, max_len=60)
                    ext = Path(fname).suffix or ".png"
                    up_name = f"{stem}{round_suffix}{ext}"
                    meta = self.upload_multipart(
                        client,
                        parent_id=img_folder_id,
                        name=up_name,
                        content_bytes=raw_bytes,
                        source_mime=mime,
                    )
                    fid = str(meta["id"])
                    self.set_anyone_permission(client, fid, role="reader")
                    extra_links.append(
                        {
                            "name": up_name,
                            "id": fid,
                            "link": f"https://drive.google.com/file/d/{fid}/view",
                        }
                    )

            return DriveUploadResult(
                folder_id=art_folder_id,
                folder_link=art_folder_link,
                doc_id=doc_id,
                doc_link=doc_link,
                pdf_id=pdf_id,
                pdf_link=pdf_link,
                image_id=image_id,
                image_link=image_link,
                extra_image_links=extra_links,
            )
        finally:
            if own:
                client.close()
