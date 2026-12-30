"""Read-only Google Ads historical search volume, using project-owned OAuth.

Google advertising competition is never treated as organic keyword difficulty.
Only metrics, not OAuth tokens or credentials, enter the project-scoped cache.
"""
from __future__ import annotations

import re
import time
from typing import Any

import httpx

from src.clients.base import BaseConnector
from src.core.exceptions import ConnectorError
from src.models.common import HealthCheckResult
from src.models.keywords import MasterKeywordRecord
from src.utils.text_norm import normalize_vietnamese_keyword


LANGUAGE_IDS = {"vi": "1040", "en": "1000", "ja": "1005", "ko": "1012",
                "th": "1044", "id": "1025", "fr": "1002", "de": "1001"}


class GoogleAdsKeywordClient(BaseConnector):
    """Volume provider inside the existing Keyword & SERP project connector."""

    connector_name = "dataforseo"
    cache_scope = "project"

    @property
    def enabled(self) -> bool:
        return self.config.get("google_ads_enabled") is True

    def _customer_id(self, field: str, required: bool = True) -> str:
        value = str(self.config.get(field) or "").strip().replace("-", "")
        if not value and not required:
            return ""
        if not re.fullmatch(r"[0-9]{10}", value):
            raise ConnectorError(f"{field}: nhập Google Ads Customer ID gồm 10 chữ số.")
        return value

    def _options(self, location_code: int, lang: str) -> tuple[str, str, str, str]:
        customer = self._customer_id("google_ads_customer_id")
        manager = self._customer_id("google_ads_login_customer_id", required=False)
        version = str(self.config.get("google_ads_api_version") or "v26").strip()
        if not re.fullmatch(r"v[0-9]+", version):
            raise ConnectorError("Google Ads API version phải có dạng v26.")
        language_id = str(self.config.get("google_ads_language_id") or LANGUAGE_IDS.get(lang.lower()) or "")
        if not language_id.isdigit() or location_code <= 0:
            raise ConnectorError("Cần Google Ads language ID và mã vị trí hợp lệ cho ngôn ngữ này.")
        for field in ("google_ads_client_id", "google_ads_client_secret", "google_ads_refresh_token"):
            if not str(self.credentials.get(field) or "").strip():
                raise ConnectorError(f"Chưa cấu hình {field} trong Kết nối → Google Ads.")
        return customer, manager, version, language_id

    @staticmethod
    def _safe_failure(response: httpx.Response, oauth: bool = False) -> ConnectorError:
        # Never echo Google response bodies: they may contain submitted credentials.
        if oauth:
            return ConnectorError("Google OAuth không cấp access token; kiểm tra Client ID, Client Secret và Refresh Token (scope adwords).")
        if response.status_code == 403:
            return ConnectorError("Google Ads từ chối truy cập. Kiểm tra quyền tài khoản, API Basic/Standard và quyền Keyword Planning; Explorer chưa đủ.")
        if response.status_code == 401:
            return ConnectorError("Google Ads chưa xác thực được tài khoản OAuth; kiểm tra quyền và cấp lại Refresh Token.")
        if response.status_code == 404:
            return ConnectorError("Google Ads không tìm thấy tài nguyên; kiểm tra Customer ID và phiên bản API.")
        return ConnectorError(f"Google Ads yêu cầu thất bại (HTTP {response.status_code}); kiểm tra cấu hình tài khoản và Keyword Planning.")

    def get_historical_metrics(
        self, keywords: list[str], location_code: int = 2704, lang: str = "vi", *, use_cache: bool = True,
    ) -> list[MasterKeywordRecord]:
        if not self.enabled:
            return []
        customer, manager, version, language_id = self._options(location_code, lang)
        by_norm = {normalize_vietnamese_keyword(k): k.strip() for k in keywords if k.strip()}
        by_norm.pop("", None)
        ordered = [by_norm[k] for k in sorted(by_norm)]
        if not ordered:
            return []
        output: list[MasterKeywordRecord] = []
        access_token: str | None = None
        # A batch is one KeywordPlanIdeaService request; Google permits up to 10,000.
        for start in range(0, len(ordered), 10_000):
            batch = ordered[start:start + 10_000]
            params = {"customer": customer, "manager": manager, "version": version,
                      "language_id": language_id, "geo": location_code,
                      "network": "GOOGLE_SEARCH", "keywords": batch}

            def produce() -> list[dict[str, Any]]:
                nonlocal access_token
                with httpx.Client(timeout=45.0) as client:
                    if access_token is None:
                        def refresh() -> str:
                            resp = client.post("https://oauth2.googleapis.com/token", data={
                                "grant_type": "refresh_token",
                                "client_id": self.credentials["google_ads_client_id"],
                                "client_secret": self.credentials["google_ads_client_secret"],
                                "refresh_token": self.credentials["google_ads_refresh_token"],
                            })
                            if resp.status_code == 429 or resp.status_code >= 500:
                                resp.raise_for_status()
                            if resp.is_error:
                                raise self._safe_failure(resp, oauth=True)
                            token = resp.json().get("access_token")
                            if not isinstance(token, str) or not token:
                                raise ConnectorError("Google OAuth không trả access token hợp lệ.")
                            return token
                        access_token = self._with_retry(refresh)
                    headers = {"Authorization": f"Bearer {access_token}"}
                    if manager:
                        headers["login-customer-id"] = manager
                    # Optional for legacy Google Ads setups; new Cloud-project access does not need it.
                    developer_token = str(self.credentials.get("google_ads_developer_token") or "").strip()
                    if developer_token:
                        headers["developer-token"] = developer_token

                    def request_metrics() -> dict[str, Any]:
                        resp = client.post(
                            f"https://googleads.googleapis.com/{version}/customers/{customer}:generateKeywordHistoricalMetrics",
                            headers=headers,
                            json={"keywords": batch, "language": f"languageConstants/{language_id}",
                                  "geoTargetConstants": [f"geoTargetConstants/{location_code}"],
                                  "keywordPlanNetwork": "GOOGLE_SEARCH"},
                        )
                        if resp.status_code == 429 or resp.status_code >= 500:
                            resp.raise_for_status()
                        if resp.is_error:
                            raise self._safe_failure(resp)
                        return resp.json()
                    raw = self._with_retry(request_metrics)

                requested = {normalize_vietnamese_keyword(k): k for k in batch}
                records: list[dict[str, Any]] = []
                assigned: set[str] = set()
                for item in raw.get("results", []):
                    metrics = item.get("keywordMetrics") or {}
                    volume = metrics.get("avgMonthlySearches")
                    # Missing is unknown; an explicit zero is measured zero.
                    if volume is None:
                        continue
                    aliases = [item.get("text", ""), *(item.get("closeVariants") or [])]
                    match = next((normalize_vietnamese_keyword(a) for a in aliases
                                  if normalize_vietnamese_keyword(a) in requested
                                  and normalize_vietnamese_keyword(a) not in assigned), None)
                    if match is None:
                        continue
                    # A result combines close variants. Assign its volume once, not to every alias.
                    assigned.update(normalize_vietnamese_keyword(a) for a in aliases)
                    try:
                        numeric_volume = int(volume)
                    except (TypeError, ValueError):
                        continue
                    if numeric_volume < 0:
                        continue
                    rec = MasterKeywordRecord(
                        keyword=requested[match], normalized_keyword=match, source="API",
                        search_volume=numeric_volume, volume_value=numeric_volume,
                        metric_type="MEASURED_MARKET_API", metric_provider="GOOGLE_ADS",
                        confidence="HIGH", keyword_difficulty=None, cpc=None,
                    )
                    records.append(rec.model_dump(mode="json"))
                return records

            rows = self._cached_call("google_ads_historical_metrics", params, produce,
                                     ttl_hours=720.0 if use_cache else 0.0)
            output.extend(MasterKeywordRecord.model_validate(r) for r in rows)
        return output

    def health_check(self, location_code: int = 2704, lang: str = "vi") -> HealthCheckResult:
        started = time.perf_counter()
        try:
            if not self.enabled:
                raise ConnectorError("Google Ads đang tắt. Bật và lưu cấu hình trước khi kiểm tra.")
            records = self.get_historical_metrics(["google"], location_code, lang, use_cache=False)
            detail = ("Đã gọi Google Ads Keyword Planning thành công. "
                      f"Trả về {len(records)} từ khóa có volume; Google Ads không cung cấp KD SEO.")
            result_status = "OK"
        except ConnectorError as exc:
            detail, result_status = str(exc), "ERROR"
        except Exception:
            detail, result_status = "Không gọi được Google Ads; kiểm tra mạng và thử lại.", "ERROR"
        return HealthCheckResult(component="google_ads", category="connector", mode="direct_api",
                                 status=result_status, detail=detail, project_slug=self.project_slug,
                                 latency_ms=int((time.perf_counter() - started) * 1000))
