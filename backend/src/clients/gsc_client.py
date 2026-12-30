"""Google Search Console (GSC) Read-Only Shared Connector with Paginated API, Site Totals & Period-Safe CSV (`F12`, `F13`)."""

from __future__ import annotations

import csv
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

from src.clients.base import BaseConnector
from src.clients.google_oauth import (
    get_shared_oauth_access_token,
    get_shared_oauth_status,
    list_shared_gsc_sites,
)
from src.core.exceptions import ConnectorError
from src.models.common import ConnectorName, HealthCheckResult
from src.models.connectors import GSCSearchRow, URLInspectionResult

GSC_SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
GSC_PAGE_LIMIT = 25_000

_PAGE_COLS: tuple[str, ...] = ("top pages", "page", "pages", "url", "trang")
_QUERY_COLS: tuple[str, ...] = ("top queries", "query", "queries", "truy vấn", "tu khoa", "từ khóa")
_DATE_COLS: tuple[str, ...] = ("date", "ngày", "ngay")


class GSCConnector(BaseConnector):
    """Read-only GSC connector isolated by `project_id` with period-aware CSV fallback and `startRow` pagination."""

    connector_name: ConnectorName = "gsc"
    cache_scope = "project"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._bound_undated_csv_period: tuple[str, str] | None = None
        self.last_query_meta: dict[str, Any] = {
            "source": "none",
            "rows_fetched": 0,
            "pages_fetched": 0,
            "is_truncated": False,
            "dimensions_available": [],
            "insufficient_comparison_data": False,
        }

    def resolve_site_url(self, fallback_site_url: str) -> str:
        """Prefer explicit configured GSC property (`sc-domain:example.com` or URL-prefix) over inferred domain."""
        configured = str(
            self.config.get("gsc_property")
            or self.config.get("property_url")
            or self.config.get("site_url")
            or ""
        ).strip()
        if configured:
            if configured.startswith("sc-domain:"):
                return configured
            return configured if configured.endswith("/") else f"{configured}/"
        fb = (fallback_site_url or "").strip()
        if fb.startswith("sc-domain:"):
            return fb
        return fb if fb.endswith("/") else f"{fb}/"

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
        """Public check whether this GSC connector can query live data (direct API or MCP)."""
        return self.mode == "mcp" or self._has_live_auth()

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

    def _resolve_prev_csv_fallback_path(self) -> Path | None:
        raw = str(self.config.get("prev_csv_fallback_path") or "").strip()
        if not raw:
            return None
        path = Path(raw)
        return path if path.exists() else None

    def _get_access_token(self) -> str:
        if self._auth_type() == "shared_oauth":
            return get_shared_oauth_access_token(
                self._resolve_shared_oauth_dir(),
                required_scopes=GSC_SCOPES,
            )
        cred_path = self._resolve_credentials_path()
        if cred_path is None:
            raise ConnectorError("GSC service account JSON file not found.")
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_file(
            str(cred_path), scopes=GSC_SCOPES
        )
        creds.refresh(Request())
        if not creds.token:
            raise ConnectorError("Failed to obtain Google OAuth access token for GSC.")
        return str(creds.token)

    @staticmethod
    def _parse_gsc_csv(
        csv_path: Path,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        dimensions: list[str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Parse GSC CSV export preserving multi-dimension keys (`page`, `query`, `date`) & date filtering (`F12`)."""
        rows: list[dict[str, Any]] = []
        requested_dims = [d.lower() for d in (dimensions or [])]
        has_date_col = False
        dims_present: list[str] = []

        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            raw_fields = [str(f).strip().lower() for f in (reader.fieldnames or []) if f]
            page_col = next((c for c in _PAGE_COLS if c in raw_fields), None)
            query_col = next((c for c in _QUERY_COLS if c in raw_fields), None)
            date_col = next((c for c in _DATE_COLS if c in raw_fields), None)
            has_date_col = date_col is not None
            if page_col:
                dims_present.append("page")
            if query_col:
                dims_present.append("query")
            if date_col:
                dims_present.append("date")

            for item in reader:
                norm = {str(k).strip().lower(): (v or "").strip() for k, v in item.items() if k}

                if date_col:
                    row_date = norm.get(date_col, "")[:10]
                    if start_date and row_date and row_date < start_date:
                        continue
                    if end_date and row_date and row_date > end_date:
                        continue

                dim_values: dict[str, str] = {}
                if page_col and norm.get(page_col):
                    dim_values["page"] = norm[page_col]
                if query_col and norm.get(query_col):
                    dim_values["query"] = norm[query_col]
                if date_col and norm.get(date_col):
                    dim_values["date"] = norm[date_col][:10]

                keys: list[str] = []
                if requested_dims:
                    for req_d in requested_dims:
                        if req_d in dim_values:
                            keys.append(dim_values[req_d])
                if not keys:
                    if dim_values:
                        keys = list(dim_values.values())
                    elif norm.get("keys"):
                        keys = [norm["keys"]]

                clicks = float(norm.get("clicks", "0").replace(",", "") or 0)
                impressions = float(norm.get("impressions", "0").replace(",", "") or 0)
                ctr_raw = norm.get("ctr", "0").replace("%", "").strip()
                ctr = float(ctr_raw or 0)
                if "%" in norm.get("ctr", ""):
                    ctr = round(ctr / 100.0, 4)
                position = float(norm.get("position", "0") or 0)

                row = GSCSearchRow(
                    keys=keys,
                    clicks=clicks,
                    impressions=impressions,
                    ctr=ctr,
                    position=position,
                )
                rows.append(row.model_dump(mode="json"))

        meta = {
            "has_date_column": has_date_col,
            "dimensions_available": dims_present,
            "rows_fetched": len(rows),
        }
        return rows, meta

    def _load_csv_for_period(
        self,
        csv_path: Path,
        start_date: str,
        end_date: str,
        dimensions: list[str],
    ) -> list[dict[str, Any]]:
        """Load CSV rows for `(start_date, end_date)` without allowing one undated CSV to fake two periods (`F12`)."""
        prev_csv = self._resolve_prev_csv_fallback_path()
        cfg_curr_start = str(self.config.get("csv_start_date") or "").strip()
        cfg_curr_end = str(self.config.get("csv_end_date") or "").strip()
        cfg_prev_start = str(self.config.get("prev_csv_start_date") or "").strip()
        cfg_prev_end = str(self.config.get("prev_csv_end_date") or "").strip()

        # Peek whether primary CSV carries a per-row `date` column
        parsed_rows, csv_meta = self._parse_gsc_csv(
            csv_path,
            start_date=start_date,
            end_date=end_date,
            dimensions=dimensions,
        )
        if csv_meta["has_date_column"]:
            self.last_query_meta = {
                "source": "csv_dated",
                "rows_fetched": len(parsed_rows),
                "pages_fetched": 1,
                "is_truncated": False,
                "dimensions_available": csv_meta["dimensions_available"],
                "insufficient_comparison_data": False,
            }
            return parsed_rows

        # Explicit manifest dates declared on connector config
        if cfg_curr_start and cfg_curr_end:
            if (start_date, end_date) == (cfg_curr_start, cfg_curr_end):
                self.last_query_meta = {
                    "source": "csv_manifest_current",
                    "rows_fetched": len(parsed_rows),
                    "pages_fetched": 1,
                    "is_truncated": False,
                    "dimensions_available": csv_meta["dimensions_available"],
                    "insufficient_comparison_data": False,
                }
                return parsed_rows
            if prev_csv is not None and (
                not cfg_prev_start or (start_date, end_date) == (cfg_prev_start, cfg_prev_end)
            ):
                p_rows, p_meta = self._parse_gsc_csv(prev_csv, dimensions=dimensions)
                self.last_query_meta = {
                    "source": "csv_manifest_previous",
                    "rows_fetched": len(p_rows),
                    "pages_fetched": 1,
                    "is_truncated": False,
                    "dimensions_available": p_meta["dimensions_available"],
                    "insufficient_comparison_data": False,
                }
                return p_rows
            self.last_query_meta = {
                "source": "csv_manifest_unmatched",
                "rows_fetched": 0,
                "pages_fetched": 0,
                "is_truncated": False,
                "dimensions_available": csv_meta["dimensions_available"],
                "insufficient_comparison_data": True,
            }
            return []

        # Single (or dual) undated CSV without manifest: bind primary CSV to the first period queried;
        # use `prev_csv` for a second period if configured, otherwise return `[]` + `insufficient_comparison_data`!
        period_key = (start_date, end_date)
        if self._bound_undated_csv_period is None:
            self._bound_undated_csv_period = period_key

        if period_key == self._bound_undated_csv_period:
            self.last_query_meta = {
                "source": "csv_single_snapshot",
                "rows_fetched": len(parsed_rows),
                "pages_fetched": 1,
                "is_truncated": False,
                "dimensions_available": csv_meta["dimensions_available"],
                "insufficient_comparison_data": False,
            }
            return parsed_rows

        if prev_csv is not None:
            p_rows, p_meta = self._parse_gsc_csv(prev_csv, dimensions=dimensions)
            self.last_query_meta = {
                "source": "csv_previous_snapshot",
                "rows_fetched": len(p_rows),
                "pages_fetched": 1,
                "is_truncated": False,
                "dimensions_available": p_meta["dimensions_available"],
                "insufficient_comparison_data": False,
            }
            return p_rows

        self.last_query_meta = {
            "source": "csv_missing_comparison_period",
            "rows_fetched": 0,
            "pages_fetched": 0,
            "is_truncated": False,
            "dimensions_available": csv_meta["dimensions_available"],
            "insufficient_comparison_data": True,
        }
        return []

    def _direct_search_analytics(
        self, site_url: str, start_date: str, end_date: str, dimensions: list[str]
    ) -> list[dict[str, Any]]:
        has_live = self._has_live_auth()
        csv_path = self._resolve_csv_fallback_path()
        if not has_live and csv_path is not None:
            return self._load_csv_for_period(csv_path, start_date, end_date, dimensions)

        resolved_site = self.resolve_site_url(site_url)
        token = self._get_access_token()
        encoded_site = urllib.parse.quote(resolved_site, safe="")
        endpoint = f"https://www.googleapis.com/webmasters/v3/sites/{encoded_site}/searchAnalytics/query"

        max_rows = max(1, min(100_000, int(self.config.get("max_rows") or 100_000)))
        collected: list[dict[str, Any]] = []
        start_row = 0
        pages_fetched = 0
        is_truncated = False

        while len(collected) < max_rows:
            page_limit = min(GSC_PAGE_LIMIT, max_rows - len(collected))
            body: dict[str, Any] = {
                "startDate": start_date,
                "endDate": end_date,
                "rowLimit": page_limit,
                "startRow": start_row,
            }
            if dimensions:
                body["dimensions"] = dimensions

            def _req(req_body: dict[str, Any] = body) -> dict[str, Any]:
                with httpx.Client(timeout=30.0) as client:
                    resp = client.post(
                        endpoint,
                        headers={"Authorization": f"Bearer {token}"},
                        json=req_body,
                    )
                    resp.raise_for_status()
                    return resp.json()

            data = self._with_retry(_req)
            pages_fetched += 1
            raw_rows = data.get("rows", []) or []
            for r in raw_rows:
                collected.append(
                    GSCSearchRow(
                        keys=list(r.get("keys", [])),
                        clicks=float(r.get("clicks", 0.0)),
                        impressions=float(r.get("impressions", 0.0)),
                        ctr=float(r.get("ctr", 0.0)),
                        position=float(r.get("position", 0.0)),
                    ).model_dump(mode="json")
                )

            if len(raw_rows) < page_limit:
                break
            start_row += len(raw_rows)
            if len(collected) >= max_rows:
                is_truncated = True
                break

        self.last_query_meta = {
            "source": "api",
            "site_url": resolved_site,
            "rows_fetched": len(collected),
            "pages_fetched": pages_fetched,
            "is_truncated": is_truncated,
            "dimensions_available": list(dimensions),
            "insufficient_comparison_data": False,
        }
        return collected

    def get_search_analytics(
        self,
        site_url: str,
        start_date: str,
        end_date: str,
        dimensions: list[str] | None = None,
        *,
        bypass_cache: bool = False,
        ttl_hours: float | None = None,
    ) -> list[dict[str, Any]]:
        dims = ["query", "page"] if dimensions is None else list(dimensions)
        resolved_site = self.resolve_site_url(site_url)
        has_live = self._has_live_auth()
        csv_path = self._resolve_csv_fallback_path()

        # Do not cache undated single-CSV period binding across calls so period-mismatch detection stays accurate
        if self.mode != "mcp" and not has_live and csv_path is not None:
            return self._direct_search_analytics(resolved_site, start_date, end_date, dims)

        params = {
            "site_url": resolved_site,
            "start_date": start_date,
            "end_date": end_date,
            "dimensions": dims,
        }

        def _produce() -> list[dict[str, Any]]:
            if self.mode == "mcp":
                raw = self._call_mcp(
                    "gsc_search_analytics",
                    {
                        "site_url": resolved_site,
                        "start_date": start_date,
                        "end_date": end_date,
                        "dimensions": dims,
                    },
                )
                rows = raw if isinstance(raw, list) else raw.get("rows", [])
                parsed = [GSCSearchRow.model_validate(r).model_dump(mode="json") for r in rows]
                self.last_query_meta = {
                    "source": "mcp",
                    "site_url": resolved_site,
                    "rows_fetched": len(parsed),
                    "pages_fetched": 1,
                    "is_truncated": len(parsed) >= GSC_PAGE_LIMIT,
                    "dimensions_available": list(dims),
                    "insufficient_comparison_data": False,
                }
                return parsed
            return self._direct_search_analytics(resolved_site, start_date, end_date, dims)

        return self._cached_call(
            "get_search_analytics",
            params,
            _produce,
            ttl_hours=ttl_hours,
            bypass_cache=bypass_cache,
        )

    def get_site_totals(
        self, site_url: str, start_date: str, end_date: str
    ) -> dict[str, float] | None:
        """Fetch true property-level totals (`dimensions=[]`) unaffected by anonymous query filtering (`F13`)."""
        if self.mode != "mcp" and not self._has_live_auth():
            return None
        try:
            rows = self.get_search_analytics(
                site_url=site_url,
                start_date=start_date,
                end_date=end_date,
                dimensions=[],
            )
            if not rows:
                return {"clicks": 0.0, "impressions": 0.0}
            return {
                "clicks": sum(float(r.get("clicks") or 0.0) for r in rows),
                "impressions": sum(float(r.get("impressions") or 0.0) for r in rows),
            }
        except Exception:
            return None

    def inspect_url(self, site_url: str, inspection_url: str) -> dict[str, Any]:
        resolved_site = self.resolve_site_url(site_url)
        params = {"site_url": resolved_site, "inspection_url": inspection_url}

        def _produce() -> dict[str, Any]:
            if self.mode == "mcp":
                raw = self._call_mcp(
                    "gsc_inspect_url",
                    {"site_url": resolved_site, "inspection_url": inspection_url},
                )
                return URLInspectionResult.model_validate(raw).model_dump(mode="json")

            token = self._get_access_token()
            endpoint = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"

            def _req() -> dict[str, Any]:
                with httpx.Client(timeout=30.0) as client:
                    resp = client.post(
                        endpoint,
                        headers={"Authorization": f"Bearer {token}"},
                        json={"inspectionUrl": inspection_url, "siteUrl": resolved_site},
                    )
                    resp.raise_for_status()
                    return resp.json()

            data = self._with_retry(_req)
            idx = (data.get("inspectionResult") or {}).get("indexStatusResult") or {}
            return URLInspectionResult(
                inspection_url=inspection_url,
                verdict=str(idx.get("verdict") or "UNKNOWN"),
                coverage_state=str(idx.get("coverageState") or "Unknown"),
                indexing_state=str(idx.get("indexingState") or "UNKNOWN"),
                google_canonical=idx.get("googleCanonical"),
                user_canonical=idx.get("userCanonical"),
                last_crawl_time=idx.get("lastCrawlTime"),
                mobile_usability_verdict=str(((data.get("inspectionResult") or {}).get("mobileUsabilityResult") or {}).get("verdict") or "UNKNOWN"),
            ).model_dump(mode="json")

        return self._cached_call("inspect_url", params, _produce)

    def list_sitemaps(self, site_url: str) -> list[dict[str, Any]]:
        """Read-only fetch of submitted sitemaps & error/warning counts from Google Search Console."""
        resolved_site = self.resolve_site_url(site_url)
        if self.mode == "mcp":
            raw = self._call_mcp("gsc_list_sitemaps", {"site_url": resolved_site})
            return raw.get("sitemap", []) if isinstance(raw, dict) else raw if isinstance(raw, list) else []

        from urllib.parse import quote
        token = self._get_access_token()
        encoded_site = quote(resolved_site, safe="")
        endpoint = f"https://www.googleapis.com/webmasters/v3/sites/{encoded_site}/sitemaps"

        def _req() -> list[dict[str, Any]]:
            with httpx.Client(timeout=20.0) as client:
                resp = client.get(endpoint, headers={"Authorization": f"Bearer {token}"})
                resp.raise_for_status()
                data = resp.json()
                return data.get("sitemap", []) if isinstance(data, dict) else []

        return self._with_retry(_req)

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
            try:
                token = self._get_access_token()
                sites = list_shared_gsc_sites(token)
                configured_site = self.resolve_site_url("")
                if configured_site and configured_site != "/":
                    matched = next(
                        (s for s in sites if s["site_url"].rstrip("/") == configured_site.rstrip("/")),
                        None,
                    )
                    if matched is None:
                        return HealthCheckResult(
                            component=self.connector_name,
                            category="connector",
                            mode="direct_api",
                            status="ERROR",
                            detail=(
                                f"Shared OAuth hợp lệ ({len(sites)} site) nhưng không có quyền truy cập "
                                f"'{configured_site}'. Hãy chọn đúng website trong danh sách GSC."
                            ),
                            latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                            project_slug=self.project_slug,
                        )
                    return HealthCheckResult(
                        component=self.connector_name,
                        category="connector",
                        mode="direct_api",
                        status="OK",
                        detail=(
                            f"GSC Shared OAuth authenticated (read-only) — "
                            f"{matched['site_url']} ({matched['permission_level']})"
                        ),
                        latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                        project_slug=self.project_slug,
                    )
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="WARN",
                    detail=(
                        f"Shared OAuth OK ({len(sites)} site GSC), hãy chọn địa chỉ website GSC cho dự án."
                    ),
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )
            except Exception as exc:
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="ERROR",
                    detail=f"GSC Shared OAuth failed: {exc}",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )

        if self._resolve_credentials_path() is None:
            csv_path = self._resolve_csv_fallback_path()
            if csv_path is not None:
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="WARN",
                    detail=f"Using GSC CSV fallback: {csv_path}",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )
            return HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="direct_api",
                status="ERROR",
                detail="Missing GSC service account JSON and CSV fallback",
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
                detail="GSC Service Account authenticated (read-only)",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                project_slug=self.project_slug,
            )
        except Exception as exc:
            return HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="direct_api",
                status="ERROR",
                detail=f"GSC authentication failed: {exc}",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                project_slug=self.project_slug,
            )

    def get_cross_audit_data(
        self,
        *,
        site_url: str,
        domain: str,
        start_date: str,
        end_date: str,
        window_days: int = 90,
    ) -> dict[str, Any]:
        """Fetch previous-period page metrics (for Content Decay) and query×page rows (for Cannibalization)."""
        from datetime import date as _date, timedelta as _td
        from urllib.parse import urljoin as _urljoin
        from src.audit.http import allowed_url as _allowed_url, url_key as _url_key

        if window_days < 14 or self.last_query_meta.get("source") not in ("api", "mcp"):
            return {}
        gsc_cross: dict[str, Any] = {}
        try:
            start_d = _date.fromisoformat(start_date)
            prev_end = start_d - _td(days=1)
            prev_start = prev_end - _td(days=window_days - 1)
            prev_rows = self.get_search_analytics(
                site_url=site_url,
                start_date=prev_start.isoformat(),
                end_date=prev_end.isoformat(),
                dimensions=["page"],
            )
            prev_map: dict[str, dict[str, Any]] = {}
            for pr in prev_rows:
                if not pr.get("keys"):
                    continue
                try:
                    pu = _url_key(_urljoin(domain.rstrip("/") + "/", pr["keys"][0]))
                    if _allowed_url(pu, domain):
                        prev_map[pu] = {
                            "clicks": pr.get("clicks", 0),
                            "impressions": pr.get("impressions", 0),
                            "position": pr.get("position", 0),
                        }
                except (ValueError, TypeError):
                    continue
            gsc_cross["prev_page_metrics"] = prev_map
        except Exception:
            pass

        try:
            orig_max = self.config.get("max_rows")
            self.config = {**self.config, "max_rows": 2500}
            qp_raw = self.get_search_analytics(
                site_url=site_url,
                start_date=start_date,
                end_date=end_date,
                dimensions=["query", "page"],
            )
            if orig_max is not None:
                self.config = {**self.config, "max_rows": orig_max}
            qp_clean: list[dict[str, Any]] = []
            for qr in qp_raw[:2500]:
                keys = qr.get("keys") or []
                if len(keys) < 2:
                    continue
                try:
                    qu = _url_key(_urljoin(domain.rstrip("/") + "/", keys[1]))
                    if _allowed_url(qu, domain):
                        qp_clean.append({
                            "query": keys[0],
                            "url": qu,
                            "clicks": qr.get("clicks", 0),
                            "impressions": qr.get("impressions", 0),
                            "position": qr.get("position", 0),
                        })
                except (ValueError, TypeError):
                    continue
            gsc_cross["query_page_rows"] = qp_clean
        except Exception:
            pass
        return gsc_cross
