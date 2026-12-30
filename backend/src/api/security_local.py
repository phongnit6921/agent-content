"""Local Single-Operator (`127.0.0.1`) API Security Middleware (`F09`).

Protects the local FastAPI instance against:
1. DNS-rebinding attacks (`Host` header validation).
2. Cross-Site Request Forgery from untrusted browser tabs (`Origin` / `Sec-Fetch-Site` check).
3. Accidental non-loopback network exposure (`0.0.0.0` / LAN access blocked unless `SEO_AGENT_API_TOKEN` is authenticated).
4. Client-spoofed operator identity (`request.state.operator_actor`).
"""

from __future__ import annotations

import hmac
import os
from urllib.parse import urlsplit

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

LOOPBACK_HOSTS: frozenset[str] = frozenset(
    {"127.0.0.1", "localhost", "::1", "[::1]", "testserver", "testclient"}
)
SAFE_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "OPTIONS"})


def _extract_host_only(raw_host: str) -> str:
    val = (raw_host or "").strip().lower()
    if not val:
        return ""
    if val.startswith("[") and "]" in val:
        return val[: val.index("]") + 1]
    return val.split(":", 1)[0]


def _is_loopback_origin(origin: str) -> bool:
    parsed = urlsplit(origin.strip())
    if parsed.scheme not in ("http", "https"):
        return False
    host = _extract_host_only(parsed.netloc)
    return host in LOOPBACK_HOSTS


def resolve_verified_operator_actor(request: Request, fallback: str = "local_operator") -> str:
    """Return the server-authenticated operator identity rather than trusting client JSON."""
    actor = getattr(request.state, "operator_actor", None)
    if isinstance(actor, str) and actor.strip():
        return actor.strip()
    return fallback


class LocalOperatorSecurityMiddleware(BaseHTTPMiddleware):
    """Enforce loopback boundary, DNS-rebinding & CSRF protection, and optional Bearer token."""

    def __init__(self, app, *, configured_api_token: str = "") -> None:
        super().__init__(app)
        self._configured_token = configured_api_token.strip()

    def _expected_token(self) -> str:
        env_tok = os.getenv("SEO_AGENT_API_TOKEN", "").strip()
        return env_tok or self._configured_token

    async def dispatch(self, request: Request, call_next):
        path = request.url.path or ""

        # 1. Anti-DNS-Rebinding: Host header MUST be loopback (or configured allowed hosts)
        extra_hosts = {
            h.strip().lower()
            for h in os.getenv("SEO_AGENT_ALLOWED_HOSTS", "").split(",")
            if h.strip()
        }
        req_host = _extract_host_only(request.headers.get("host", ""))
        if req_host and req_host not in LOOPBACK_HOSTS and req_host not in extra_hosts:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": f"Blocked untrusted Host header '{req_host}' (DNS-rebinding guard)."},
            )

        if not path.startswith("/api/") or path in (
            "/api/health",
            "/api/tomec-portal/google-drive/callback",
        ):
            request.state.operator_actor = "local_operator"
            return await call_next(request)

        # 2. Anti-CSRF on state-mutating endpoints from cross-origin browser pages
        if request.method.upper() not in SAFE_METHODS:
            origin = request.headers.get("origin", "").strip()
            if origin and not _is_loopback_origin(origin):
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": f"Blocked cross-origin state mutation from '{origin}'."},
                )
            sec_site = request.headers.get("sec-fetch-site", "").strip().lower()
            if sec_site == "cross-site" and not (origin and _is_loopback_origin(origin)):
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "Blocked cross-site browser request to local API."},
                )

        # 3. Token / Loopback Client Boundary Enforcement
        expected_token = self._expected_token()
        client_host = (request.client.host if request.client else "").strip().lower()
        is_loopback_peer = (not client_host) or (client_host in LOOPBACK_HOSTS)

        provided_token = ""
        auth_header = request.headers.get("authorization", "").strip()
        if auth_header.lower().startswith("bearer "):
            provided_token = auth_header[7:].strip()
        elif request.headers.get("x-seo-agent-token"):
            provided_token = request.headers["x-seo-agent-token"].strip()

        if expected_token:
            if not provided_token or not hmac.compare_digest(provided_token, expected_token):
                return JSONResponse(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    content={"detail": "Missing or invalid SEO_AGENT_API_TOKEN."},
                )
            request.state.operator_actor = "authenticated_local_operator"
        else:
            if not is_loopback_peer:
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={
                        "detail": (
                            f"Remote peer '{client_host}' rejected: server runs in Local Single-Operator "
                            "mode (127.0.0.1). Set SEO_AGENT_API_TOKEN before binding outside loopback."
                        )
                    },
                )
            request.state.operator_actor = "local_operator"

        return await call_next(request)
