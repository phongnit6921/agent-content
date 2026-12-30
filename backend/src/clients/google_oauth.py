"""Shared Google OAuth 2.0 helper syncing with local `ga4-gsc-mcp` / Quota Monitor credentials."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from src.core.exceptions import ConnectorError

DEFAULT_SHARED_OAUTH_CANDIDATES: tuple[Path, ...] = (
    Path(r"D:\For me\ga4-gsc-mcp\credentials"),
)
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"
ACCESS_TOKEN_REFRESH_MARGIN_SECONDS = 60

_TOKEN_FILE_LOCK = threading.Lock()


def resolve_shared_oauth_dir(configured_dir: str | Path | None = None) -> Path | None:
    """Resolve the shared Google OAuth credentials directory (never leaks secret values)."""
    if configured_dir is not None and str(configured_dir).strip():
        return Path(str(configured_dir).strip())

    for env_key in ("SHARED_GOOGLE_OAUTH_DIR", "GA4_GSC_CREDENTIALS_DIR"):
        env_val = os.getenv(env_key, "").strip()
        if env_val:
            return Path(env_val)

    for candidate in DEFAULT_SHARED_OAUTH_CANDIDATES:
        if candidate.is_dir():
            return candidate
    return None


def find_client_secret_file(oauth_dir: Path) -> Path | None:
    """Locate `client_secret.json` or `client_secret*.json` inside the OAuth directory."""
    if not oauth_dir.is_dir():
        return None
    exact = oauth_dir / "client_secret.json"
    if exact.is_file():
        return exact
    candidates = sorted(
        p for p in oauth_dir.iterdir()
        if p.is_file() and p.name.lower().startswith("client_secret") and p.suffix.lower() == ".json"
    )
    return candidates[0] if candidates else None


def load_oauth_client_config(oauth_dir: Path) -> dict[str, Any]:
    """Read Desktop/Web OAuth client_id & client_secret from `client_secret*.json`."""
    secret_path = find_client_secret_file(oauth_dir)
    if secret_path is None:
        raise ConnectorError(
            f"Không tìm thấy file OAuth client_secret*.json trong thư mục: {oauth_dir}"
        )
    try:
        parsed = json.loads(secret_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ConnectorError(
            f"File OAuth client_secret JSON không hợp lệ ({secret_path}): {exc}"
        ) from exc

    client_type = "installed" if isinstance(parsed.get("installed"), dict) else (
        "web" if isinstance(parsed.get("web"), dict) else None
    )
    if not client_type:
        raise ConnectorError(
            f"File {secret_path.name} không phải OAuth Client JSON (thiếu key 'installed' hoặc 'web')."
        )

    section = parsed[client_type]
    client_id = str(section.get("client_id") or "").strip()
    client_secret = str(section.get("client_secret") or "").strip()
    token_uri = str(section.get("token_uri") or DEFAULT_TOKEN_URI).strip()
    if not client_id or not client_secret:
        raise ConnectorError(
            f"File {secret_path.name} thiếu client_id hoặc client_secret."
        )
    return {
        "path": secret_path,
        "client_type": client_type,
        "client_id": client_id,
        "client_secret": client_secret,
        "token_uri": token_uri,
    }


def _parse_iso_ms(raw: Any) -> int | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return int(datetime.fromisoformat(text).timestamp() * 1000)
    except ValueError:
        return None


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".token_", suffix=".tmp", dir=str(path.parent))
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


def get_shared_oauth_status(
    configured_dir: str | Path | None = None,
    *,
    bridge_url: str = "http://127.0.0.1:43891",
) -> dict[str, Any]:
    """Return non-secret status metadata for the shared Google OAuth token."""
    clean_bridge = (bridge_url or "http://127.0.0.1:43891").strip().rstrip("/")
    reauth_url = f"{clean_bridge}/auth/start"
    oauth_dir = resolve_shared_oauth_dir(configured_dir)

    result: dict[str, Any] = {
        "ready": False,
        "state": "missing",
        "label": "Chưa cấu hình OAuth dùng chung",
        "credentials_dir": str(oauth_dir) if oauth_dir else "",
        "has_client_secret": False,
        "has_token": False,
        "has_refresh_token": False,
        "granted_scopes": [],
        "expiry_date": None,
        "is_access_token_expired": None,
        "refresh_token_expires_at": None,
        "refresh_token_expires_in_sec": None,
        "bridge_url": clean_bridge,
        "reauth_url": reauth_url,
        "error": None,
    }

    if oauth_dir is None or not oauth_dir.is_dir():
        result["error"] = (
            "Không tìm thấy thư mục credentials OAuth dùng chung "
            "(mặc định: D:\\For me\\ga4-gsc-mcp\\credentials hoặc biến SHARED_GOOGLE_OAUTH_DIR)."
        )
        return result

    secret_path = find_client_secret_file(oauth_dir)
    result["has_client_secret"] = secret_path is not None
    if secret_path is not None:
        try:
            load_oauth_client_config(oauth_dir)
        except ConnectorError as exc:
            result["state"] = "error"
            result["label"] = "Lỗi file client_secret"
            result["error"] = str(exc)
            return result
    else:
        result["state"] = "missing"
        result["label"] = "Thiếu OAuth Client Secret"
        result["error"] = f"Không tìm thấy client_secret*.json tại {oauth_dir}"
        return result

    token_path = oauth_dir / "token.json"
    result["has_token"] = token_path.is_file()
    if not token_path.is_file():
        result["state"] = "expired"
        result["label"] = "Chưa đăng nhập Google OAuth"
        result["error"] = (
            "Chưa có token.json. Hãy bấm 'Kết nối lại GA4 & GSC' trên quota.truongdx.id.vn "
            "hoặc chạy 'npm run auth' trong d:\\For me\\ga4-gsc-mcp."
        )
        return result

    try:
        token_data = json.loads(token_path.read_text(encoding="utf-8"))
        if not isinstance(token_data, dict):
            raise ValueError("token.json must contain a JSON object")
    except Exception as exc:
        result["state"] = "error"
        result["label"] = "File token.json bị lỗi"
        result["error"] = f"Không đọc được token.json: {exc}"
        return result

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    has_refresh = bool(str(token_data.get("refresh_token") or "").strip())
    result["has_refresh_token"] = has_refresh

    raw_scope = token_data.get("scope")
    if isinstance(raw_scope, str):
        result["granted_scopes"] = [s for s in raw_scope.split() if s]
    elif isinstance(raw_scope, list):
        result["granted_scopes"] = [str(s) for s in raw_scope if s]

    expiry_ms = token_data.get("expiry_date")
    if isinstance(expiry_ms, (int, float)):
        exp_dt = datetime.fromtimestamp(expiry_ms / 1000.0, tz=timezone.utc)
        result["expiry_date"] = exp_dt.isoformat()
        result["is_access_token_expired"] = now_ms >= int(expiry_ms)

    refresh_exp_ms = _parse_iso_ms(token_data.get("refresh_token_expires_at"))
    if refresh_exp_ms is None:
        issued_ms = _parse_iso_ms(
            token_data.get("refresh_token_issued_at") or token_data.get("updated_at")
        )
        raw_refresh_ttl = token_data.get("refresh_token_expires_in")
        if issued_ms is not None and isinstance(raw_refresh_ttl, (int, float)):
            refresh_exp_ms = issued_ms + int(raw_refresh_ttl * 1000)
        elif issued_ms is not None and has_refresh:
            refresh_exp_ms = issued_ms + 7 * 24 * 60 * 60 * 1000

    secs_left: int | None = None
    if refresh_exp_ms is not None:
        result["refresh_token_expires_at"] = datetime.fromtimestamp(
            refresh_exp_ms / 1000.0, tz=timezone.utc
        ).isoformat()
        secs_left = int((refresh_exp_ms - now_ms) // 1000)
        result["refresh_token_expires_in_sec"] = secs_left

    has_valid_access = bool(token_data.get("access_token")) and result["is_access_token_expired"] is False
    ready = has_refresh or has_valid_access
    result["ready"] = ready

    if not ready:
        result["state"] = "expired"
        result["label"] = "Token đã hết hạn"
        result["error"] = "Token OAuth đã hết hạn. Hãy kết nối lại GA4 & GSC."
    elif secs_left is not None and secs_left <= 0:
        result["state"] = "expired"
        result["label"] = "Refresh token đã hết hạn"
        result["ready"] = False
        result["error"] = (
            "Refresh token đã quá hạn 7 ngày (Google Testing mode). "
            "Hãy bấm 'Kết nối lại GA4 & GSC' trên quota.truongdx.id.vn hoặc chạy 'npm run auth'."
        )
    elif secs_left is not None and secs_left <= 24 * 60 * 60:
        result["state"] = "warn"
        result["label"] = "Đã kết nối (sắp hết hạn < 24g)"
    else:
        result["state"] = "ok"
        result["label"] = "Đã kết nối (đồng bộ Quota Monitor)"

    return result


def get_shared_oauth_access_token(
    configured_dir: str | Path | None = None,
    *,
    required_scopes: list[str] | None = None,
    force_refresh: bool = False,
) -> str:
    """Return a valid Google OAuth 2.0 Bearer access token, refreshing & persisting `token.json` if needed."""
    oauth_dir = resolve_shared_oauth_dir(configured_dir)
    if oauth_dir is None or not oauth_dir.is_dir():
        raise ConnectorError(
            "Không tìm thấy thư mục OAuth dùng chung (SHARED_GOOGLE_OAUTH_DIR hoặc D:\\For me\\ga4-gsc-mcp\\credentials)."
        )

    with _TOKEN_FILE_LOCK:
        client_cfg = load_oauth_client_config(oauth_dir)
        token_path = oauth_dir / "token.json"
        if not token_path.is_file():
            raise ConnectorError(
                f"Chưa đăng nhập Google OAuth (không tìm thấy {token_path}). "
                "Hãy kết nối lại GA4 & GSC trên quota.truongdx.id.vn."
            )

        try:
            token_data = json.loads(token_path.read_text(encoding="utf-8"))
            if not isinstance(token_data, dict):
                raise ValueError("token.json must be a JSON object")
        except Exception as exc:
            raise ConnectorError(f"File token.json bị lỗi: {exc}") from exc

        access_token = str(token_data.get("access_token") or "").strip()
        refresh_token = str(token_data.get("refresh_token") or "").strip()
        expiry_ms = token_data.get("expiry_date")
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)

        if (
            not force_refresh
            and access_token
            and isinstance(expiry_ms, (int, float))
            and int(expiry_ms) > now_ms + (ACCESS_TOKEN_REFRESH_MARGIN_SECONDS * 1000)
        ):
            return access_token

        if not refresh_token:
            raise ConnectorError(
                "Shared Google OAuth access token đã hết hạn và không có refresh_token. "
                "Hãy bấm 'Kết nối lại GA4 & GSC' trên quota.truongdx.id.vn."
            )

        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        raw_scope = token_data.get("scope")
        scopes = (
            [s for s in raw_scope.split() if s]
            if isinstance(raw_scope, str) and raw_scope.strip()
            else list(required_scopes or [])
        )

        creds = Credentials(
            token=access_token or None,
            refresh_token=refresh_token,
            token_uri=client_cfg["token_uri"],
            client_id=client_cfg["client_id"],
            client_secret=client_cfg["client_secret"],
            scopes=scopes or None,
        )
        try:
            creds.refresh(Request())
        except Exception as exc:
            msg = str(exc)
            if "invalid_grant" in msg.lower() or "expired" in msg.lower() or "revoked" in msg.lower():
                raise ConnectorError(
                    "Shared Google OAuth token đã hết hạn hoặc bị thu hồi (Google Testing mode hết hạn sau 7 ngày). "
                    "Hãy bấm 'Kết nối lại GA4 & GSC' trên quota.truongdx.id.vn hoặc chạy 'npm run auth' tại d:\\For me\\ga4-gsc-mcp."
                ) from exc
            raise ConnectorError(f"Làm mới Google OAuth access token thất bại: {msg}") from exc

        if not creds.token:
            raise ConnectorError("Không nhận được access token sau khi refresh Google OAuth.")

        new_expiry_ms: int | None = None
        if creds.expiry is not None:
            exp = creds.expiry
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            new_expiry_ms = int(exp.timestamp() * 1000)

        updated = dict(token_data)
        updated["access_token"] = str(creds.token)
        if creds.refresh_token:
            updated["refresh_token"] = str(creds.refresh_token)
        if new_expiry_ms is not None:
            updated["expiry_date"] = new_expiry_ms
        updated["updated_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

        try:
            _atomic_write_json(token_path, updated)
        except OSError:
            # Non-fatal: still return the valid in-memory access token
            pass

        return str(creds.token)


def list_shared_gsc_sites(access_token: str, timeout: float = 20.0) -> list[dict[str, str]]:
    """List verified GSC sites accessible by the shared OAuth account."""
    endpoint = "https://www.googleapis.com/webmasters/v3/sites"
    with httpx.Client(timeout=timeout) as client:
        resp = client.get(endpoint, headers={"Authorization": f"Bearer {access_token}"})
        resp.raise_for_status()
        data = resp.json()
    sites: list[dict[str, str]] = []
    for item in data.get("siteEntry", []) or []:
        site_url = str(item.get("siteUrl") or "").strip()
        if not site_url:
            continue
        sites.append(
            {
                "site_url": site_url,
                "permission_level": str(item.get("permissionLevel") or ""),
            }
        )
    sites.sort(key=lambda s: s["site_url"].lower())
    return sites


def list_shared_ga4_properties(access_token: str, timeout: float = 20.0) -> list[dict[str, str]]:
    """List GA4 properties accessible by the shared OAuth account via Analytics Admin API."""
    endpoint = "https://analyticsadmin.googleapis.com/v1beta/accountSummaries"
    properties: list[dict[str, str]] = []
    page_token: str | None = None
    with httpx.Client(timeout=timeout) as client:
        while True:
            params: dict[str, Any] = {"pageSize": 200}
            if page_token:
                params["pageToken"] = page_token
            resp = client.get(
                endpoint,
                headers={"Authorization": f"Bearer {access_token}"},
                params=params,
            )
            resp.raise_for_status()
            data = resp.json()
            for acc in data.get("accountSummaries", []) or []:
                account_name = str(acc.get("displayName") or acc.get("account") or "").strip()
                for prop in acc.get("propertySummaries", []) or []:
                    raw_prop = str(prop.get("property") or "").strip()
                    prop_id = raw_prop.replace("properties/", "", 1) if raw_prop.startswith("properties/") else raw_prop
                    if not prop_id:
                        continue
                    properties.append(
                        {
                            "property_id": prop_id,
                            "display_name": str(prop.get("displayName") or prop_id).strip(),
                            "account_name": account_name,
                        }
                    )
            page_token = data.get("nextPageToken")
            if not page_token:
                break
    properties.sort(key=lambda p: (p["account_name"].lower(), p["display_name"].lower()))
    return properties


def discover_shared_oauth_resources(
    configured_dir: str | Path | None = None,
    *,
    bridge_url: str = "http://127.0.0.1:43891",
) -> dict[str, Any]:
    """Fetch shared OAuth status + live list of accessible GSC sites & GA4 properties."""
    status_info = get_shared_oauth_status(configured_dir, bridge_url=bridge_url)
    gsc_sites: list[dict[str, str]] = []
    ga4_properties: list[dict[str, str]] = []
    gsc_error: str | None = None
    ga4_error: str | None = None

    if not status_info["ready"]:
        return {
            "status": status_info,
            "gsc_sites": gsc_sites,
            "ga4_properties": ga4_properties,
            "gsc_error": status_info.get("error"),
            "ga4_error": status_info.get("error"),
        }

    try:
        access_token = get_shared_oauth_access_token(configured_dir)
    except ConnectorError as exc:
        status_info["ready"] = False
        status_info["state"] = "expired"
        status_info["label"] = "Token đã hết hạn"
        status_info["error"] = str(exc)
        return {
            "status": status_info,
            "gsc_sites": gsc_sites,
            "ga4_properties": ga4_properties,
            "gsc_error": str(exc),
            "ga4_error": str(exc),
        }

    try:
        gsc_sites = list_shared_gsc_sites(access_token)
    except Exception as exc:
        gsc_error = f"Không tải được danh sách Search Console: {exc}"

    try:
        ga4_properties = list_shared_ga4_properties(access_token)
    except Exception as exc:
        ga4_error = f"Không tải được danh sách GA4: {exc}"

    return {
        "status": status_info,
        "gsc_sites": gsc_sites,
        "ga4_properties": ga4_properties,
        "gsc_error": gsc_error,
        "ga4_error": ga4_error,
    }
