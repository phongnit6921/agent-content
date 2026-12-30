"""Google Analytics 4 (GA4) Read-Only Shared Connector + CSV Fallback."""

from __future__ import annotations

import csv
import time
from pathlib import Path
from typing import Any

import httpx

from src.clients.base import BaseConnector
from src.clients.google_oauth import (
    get_shared_oauth_access_token,
    get_shared_oauth_status,
)
from src.core.exceptions import ConnectorError
from src.models.common import ConnectorName, HealthCheckResult
from src.models.connectors import GA4PageMetric

GA4_SCOPES = ["https://www.googleapis.com/auth/analytics.readonly"]


class GA4Connector(BaseConnector):
    """Read-only GA4 Data API v1 connector isolated by `project_id` with CSV fallback."""

    connector_name: ConnectorName = "ga4"
    cache_scope = "project"

    def _property_id(self) -> str:
        return str(
            self.config.get("property_id") or self.credentials.get("property_id") or ""
        ).strip()

    def _auth_type(self) -> str:
        raw = str(
            self.config.get("auth_type")
            or self.credentials.get("auth_type")
            or "service_account"
        ).strip().lower()
        return "shared_oauth" if raw == "shared_oauth" else "service_account"

    def _resolve_shared_oauth_dir(self) -> str | None:
        raw = str(
            self.config.get("oauth_credentials_dir")
            or self.credentials.get("oauth_credentials_dir")
            or ""
        ).strip()
        return raw or None

    def _has_live_auth(self) -> bool:
        if self._auth_type() == "shared_oauth":
            return bool(get_shared_oauth_status(self._resolve_shared_oauth_dir()).get("ready"))
        return self._resolve_credentials_path() is not None

    def has_live_connection(self) -> bool:
        """Public check whether this GA4 connector can query live GA4 Data API."""
        return bool(self._property_id()) and (self.mode == "mcp" or self._has_live_auth())

    def _resolve_credentials_path(self) -> Path | None:
        raw = str(
            self.credentials.get("credentials_path")
            or self.config.get("credentials_path")
            or ""
        ).strip()
        if not raw:
            return None
        path = Path(raw)
        return path if path.exists() else None

    def _resolve_csv_fallback_path(self) -> Path | None:
        raw = str(
            self.config.get("csv_fallback_path")
            or self.credentials.get("csv_fallback_path")
            or ""
        ).strip()
        if not raw:
            return None
        path = Path(raw)
        return path if path.exists() else None

    def _get_access_token(self) -> str:
        if self._auth_type() == "shared_oauth":
            return get_shared_oauth_access_token(
                self._resolve_shared_oauth_dir(),
                required_scopes=GA4_SCOPES,
            )
        cred_path = self._resolve_credentials_path()
        if cred_path is None:
            raise ConnectorError("GA4 service account JSON file not found.")
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_file(
            str(cred_path), scopes=GA4_SCOPES
        )
        creds.refresh(Request())
        if not creds.token:
            raise ConnectorError("Failed to obtain Google OAuth access token for GA4.")
        return str(creds.token)

    @staticmethod
    def _parse_ga4_csv(csv_path: Path) -> dict[str, dict[str, Any]]:
        metrics: dict[str, dict[str, Any]] = {}
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for item in reader:
                norm = {str(k).strip().lower(): (v or "").strip() for k, v in item.items() if k}
                page_path = (
                    norm.get("page path")
                    or norm.get("pagepath")
                    or norm.get("page path and screen class")
                    or ""
                )
                if not page_path:
                    continue
                sessions = int(float(norm.get("sessions", "0").replace(",", "") or 0))
                engaged = int(
                    float(
                        (
                            norm.get("engaged sessions")
                            or norm.get("engaged_sessions")
                            or "0"
                        ).replace(",", "")
                        or 0
                    )
                )
                conversions = float(
                    (norm.get("conversions") or norm.get("key events") or "0").replace(",", "")
                    or 0
                )
                rate = round(engaged / sessions, 4) if sessions > 0 else 0.0
                rec = GA4PageMetric(
                    page_path=page_path,
                    sessions=sessions,
                    engaged_sessions=engaged,
                    engagement_rate=rate,
                    conversions=conversions,
                    avg_engagement_time_sec=float(
                        norm.get("avg_engagement_time_sec", "65.0") or 65.0
                    ),
                )
                metrics[page_path] = rec.model_dump(mode="json")
        return metrics

    def _direct_page_metrics(
        self, start_date: str, end_date: str
    ) -> dict[str, dict[str, Any]]:
        has_live = self._has_live_auth()
        csv_path = self._resolve_csv_fallback_path()
        prop_id = self._property_id()
        if (not has_live or not prop_id) and csv_path is not None:
            return self._parse_ga4_csv(csv_path)
        if not prop_id:
            raise ConnectorError("GA4 direct_api requires GA4_PROPERTY_ID.")

        token = self._get_access_token()
        endpoint = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop_id}:runReport"
        body = {
            "dateRanges": [{"startDate": start_date, "endDate": end_date}],
            "dimensions": [{"name": "pagePath"}],
            "metrics": [
                {"name": "sessions"},
                {"name": "engagedSessions"},
                {"name": "conversions"},
                {"name": "userEngagementDuration"},
            ],
            "limit": 10000,
        }

        def _req() -> dict[str, Any]:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {token}"},
                    json=body,
                )
                resp.raise_for_status()
                return resp.json()

        data = self._with_retry(_req)
        metrics: dict[str, dict[str, Any]] = {}
        for row in data.get("rows", []):
            dims = row.get("dimensionValues", [])
            vals = row.get("metricValues", [])
            if not dims:
                continue
            path = str(dims[0].get("value") or "/")
            sessions = int(float(vals[0].get("value", 0))) if len(vals) > 0 else 0
            engaged = int(float(vals[1].get("value", 0))) if len(vals) > 1 else 0
            conversions = float(vals[2].get("value", 0.0)) if len(vals) > 2 else 0.0
            duration = float(vals[3].get("value", 0.0)) if len(vals) > 3 else 0.0
            rec = GA4PageMetric(
                page_path=path,
                sessions=sessions,
                engaged_sessions=engaged,
                engagement_rate=round(engaged / sessions, 4) if sessions > 0 else 0.0,
                conversions=conversions,
                avg_engagement_time_sec=round(duration / sessions, 2) if sessions > 0 else 0.0,
            )
            metrics[path] = rec.model_dump(mode="json")
        return metrics

    def get_page_metrics(
        self, start_date: str, end_date: str
    ) -> dict[str, dict[str, Any]]:
        params = {
            "property_id": self._property_id(),
            "start_date": start_date,
            "end_date": end_date,
        }

        def _produce() -> dict[str, dict[str, Any]]:
            if self.mode == "mcp":
                raw = self._call_mcp(
                    "ga4_get_page_metrics",
                    {
                        "property_id": self._property_id(),
                        "start_date": start_date,
                        "end_date": end_date,
                    },
                )
                return {
                    k: GA4PageMetric.model_validate(v).model_dump(mode="json")
                    for k, v in (raw or {}).items()
                }
            return self._direct_page_metrics(start_date, end_date)

        return self._cached_call("get_page_metrics", params, _produce)

    def get_daily_channel_metrics(
        self,
        start_date: str,
        end_date: str,
        *,
        bypass_cache: bool = False,
        ttl_hours: float = 6.0,
    ) -> list[dict[str, Any]]:
        """Fetch daily GA4 sessions, engagedSessions, keyEvents & totalUsers broken down by channel group."""
        prop_id = self._property_id()
        if not prop_id or (self.mode != "mcp" and not self._has_live_auth()):
            return []

        params = {
            "property_id": prop_id,
            "start_date": start_date,
            "end_date": end_date,
            "dims": ["date", "sessionDefaultChannelGroup"],
        }

        def _produce() -> list[dict[str, Any]]:
            if self.mode == "mcp":
                return []
            token = self._get_access_token()
            endpoint = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop_id}:runReport"
            body = {
                "dateRanges": [{"startDate": start_date, "endDate": end_date}],
                "dimensions": [
                    {"name": "date"},
                    {"name": "sessionDefaultChannelGroup"},
                ],
                "metrics": [
                    {"name": "sessions"},
                    {"name": "engagedSessions"},
                    {"name": "keyEvents"},
                    {"name": "totalUsers"},
                ],
                "limit": 10000,
            }

            def _req(req_body: dict[str, Any] = body) -> dict[str, Any]:
                with httpx.Client(timeout=25.0) as client:
                    resp = client.post(
                        endpoint,
                        headers={"Authorization": f"Bearer {token}"},
                        json=req_body,
                    )
                    resp.raise_for_status()
                    return resp.json()

            try:
                data = self._with_retry(_req)
            except Exception:
                # Fallback for older properties where `conversions` is used instead of `keyEvents`
                fallback_body = {
                    **body,
                    "metrics": [
                        {"name": "sessions"},
                        {"name": "engagedSessions"},
                        {"name": "conversions"},
                        {"name": "totalUsers"},
                    ],
                }
                data = self._with_retry(lambda: _req(fallback_body))

            out: list[dict[str, Any]] = []
            for row in data.get("rows", []) or []:
                dims = row.get("dimensionValues", [])
                vals = row.get("metricValues", [])
                if len(dims) < 2:
                    continue
                raw_date = str(dims[0].get("value") or "")
                iso_date = (
                    f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
                    if len(raw_date) == 8 and raw_date.isdigit()
                    else raw_date
                )
                channel = str(dims[1].get("value") or "Unassigned")
                sessions = int(float(vals[0].get("value", 0) or 0)) if len(vals) > 0 else 0
                engaged = int(float(vals[1].get("value", 0) or 0)) if len(vals) > 1 else 0
                key_events = float(vals[2].get("value", 0.0) or 0.0) if len(vals) > 2 else 0.0
                users = int(float(vals[3].get("value", 0) or 0)) if len(vals) > 3 else 0
                out.append(
                    {
                        "date": iso_date,
                        "channel": channel,
                        "sessions": sessions,
                        "engaged_sessions": engaged,
                        "key_events": round(key_events, 2),
                        "users": users,
                    }
                )
            return out

        return self._cached_call(
            "get_daily_channel_metrics",
            params,
            _produce,
            ttl_hours=ttl_hours,
            bypass_cache=bypass_cache,
        )

    def get_audit_pages(self, start_date: str, end_date: str, max_rows: int = 20000) -> dict[str, Any]:
        """Fresh, paginated full URLs, preserving host/query for technical discovery."""
        if self.mode == "mcp":
            raw = self._call_mcp("ga4_get_audit_pages", {"property_id": self._property_id(),
                "start_date": start_date, "end_date": end_date, "max_rows": max_rows})
            if not isinstance(raw, dict) or not isinstance(raw.get("rows"), list):
                raise ConnectorError("GA4 MCP audit inventory capability unavailable.")
            return {**raw, "source": "mcp"}
        if not self._has_live_auth() and self._resolve_csv_fallback_path():
            rows = [{"url": k, **v} for k, v in self._parse_ga4_csv(self._resolve_csv_fallback_path()).items()]
            return {"rows": rows[:max_rows], "source": "csv", "is_truncated": len(rows) > max_rows}
        token = self._get_access_token()
        endpoint = f"https://analyticsdata.googleapis.com/v1beta/properties/{self._property_id()}:runReport"
        rows, total = [], 0
        while len(rows) < max_rows:
            body = {"dateRanges": [{"startDate": start_date, "endDate": end_date}],
                "dimensions": [{"name": "fullPageUrl"}],
                "metrics": [{"name": "sessions"}, {"name": "keyEvents"}, {"name": "engagedSessions"}],
                "limit": min(10000, max_rows - len(rows)), "offset": len(rows)}
            def request():
                with httpx.Client(timeout=30, follow_redirects=False) as client:
                    response = client.post(endpoint, headers={"Authorization": f"Bearer {token}"}, json=body)
                    response.raise_for_status()
                    return response.json()
            data = self._with_retry(request)
            batch = data.get("rows", [])
            total = int(data.get("rowCount", len(rows) + len(batch)))
            for row in batch:
                dims, vals = row.get("dimensionValues", []), row.get("metricValues", [])
                if dims:
                    raw = str(dims[0].get("value", ""))
                    sess = float(vals[0].get("value", 0)) if vals else 0.0
                    conv = float(vals[1].get("value", 0)) if len(vals) > 1 else 0.0
                    eng = float(vals[2].get("value", 0)) if len(vals) > 2 else 0.0
                    rows.append({
                        "url": raw if raw.startswith(("http://", "https://", "/")) else "https://" + raw,
                        "sessions": sess,
                        "conversions": conv,
                        "engaged_sessions": eng,
                        "engagement_rate": round(eng / sess, 4) if sess > 0 else 0.0,
                    })
            if not batch or len(rows) >= total:
                break
        return {"rows": rows, "source": "api", "is_truncated": len(rows) < total}

    def get_ai_referrals(self, start_date: str, end_date: str, max_rows: int = 500) -> list[dict[str, Any]]:
        """Fetch GA4 sessions & keyEvents originating from AI Search platforms (ChatGPT, Perplexity, Gemini, Claude, Copilot...)."""
        prop_id = self._property_id()
        if not prop_id or self.mode == "mcp" or not self._has_live_auth():
            return []
        token = self._get_access_token()
        endpoint = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop_id}:runReport"
        ai_regex = "chatgpt|openai|perplexity|gemini\\.google|claude\\.ai|copilot\\.microsoft|you\\.com|poe\\.com|deepseek|grok"
        body = {
            "dateRanges": [{"startDate": start_date, "endDate": end_date}],
            "dimensions": [{"name": "sessionSource"}, {"name": "landingPagePlusQueryString"}],
            "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}, {"name": "keyEvents"}],
            "dimensionFilter": {
                "filter": {
                    "fieldName": "sessionSource",
                    "stringFilter": {"matchType": "PARTIAL_REGEXP", "value": ai_regex, "caseSensitive": False},
                }
            },
            "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}],
            "limit": min(1000, max_rows),
        }

        def _req() -> dict[str, Any]:
            with httpx.Client(timeout=25.0, follow_redirects=False) as client:
                resp = client.post(endpoint, headers={"Authorization": f"Bearer {token}"}, json=body)
                resp.raise_for_status()
                return resp.json()

        data = self._with_retry(_req)
        results: list[dict[str, Any]] = []
        for row in data.get("rows", []):
            dims = row.get("dimensionValues", [])
            vals = row.get("metricValues", [])
            if len(dims) < 2:
                continue
            results.append({
                "source": str(dims[0].get("value") or ""),
                "landing_page": str(dims[1].get("value") or "/"),
                "sessions": float(vals[0].get("value", 0)) if len(vals) > 0 else 0.0,
                "engaged_sessions": float(vals[1].get("value", 0)) if len(vals) > 1 else 0.0,
                "conversions": float(vals[2].get("value", 0)) if len(vals) > 2 else 0.0,
            })
        return results

    def health_check(self) -> HealthCheckResult:
        started = time.perf_counter()
        if self.mode == "mcp":
            res = self.mcp_bridge.health_check(self.connector_name) if self.mcp_bridge else HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="mcp",
                status="ERROR",
                detail="MCP bridge unavailable",
            )
            res.project_slug = self.project_slug
            return res

        if self._auth_type() == "shared_oauth":
            prop_id = self._property_id()
            if not prop_id:
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="ERROR",
                    detail="Thiếu mã thuộc tính GA4 (Property ID). Hãy chọn thuộc tính GA4 từ danh sách.",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )
            try:
                token = self._get_access_token()
                meta_url = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop_id}/metadata"
                with httpx.Client(timeout=20.0) as client:
                    resp = client.get(meta_url, headers={"Authorization": f"Bearer {token}"})
                    resp.raise_for_status()
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="OK",
                    detail=f"GA4 Property {prop_id} authenticated via Shared OAuth (read-only)",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )
            except Exception as exc:
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="ERROR",
                    detail=f"GA4 Shared OAuth failed for property {prop_id}: {exc}",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )

        if not self._property_id() or self._resolve_credentials_path() is None:
            csv_path = self._resolve_csv_fallback_path()
            if csv_path is not None:
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="WARN",
                    detail=f"Using GA4 CSV fallback: {csv_path}",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )
            return HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="direct_api",
                status="ERROR",
                detail="Missing GA4_PROPERTY_ID or GA4 service account JSON",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                project_slug=self.project_slug,
            )

        try:
            self._get_access_token()
            return HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="direct_api",
                status="OK",
                detail=f"GA4 Property {self._property_id()} authenticated (read-only)",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                project_slug=self.project_slug,
            )
        except Exception as exc:
            return HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="direct_api",
                status="ERROR",
                detail=f"GA4 authentication failed: {exc}",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                project_slug=self.project_slug,
            )
