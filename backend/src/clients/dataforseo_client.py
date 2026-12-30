"""Keyword & SERP Shared Connector (DataForSEO, Serper.dev, and Free Google Autocomplete)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
import threading
import time
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx

from src.clients.base import BaseConnector
from src.core.exceptions import ConnectorError
from src.models.common import ConnectorName, HealthCheckResult
from src.models.connectors import KeywordRecord, SERPOrganicItem, SERPResult

logger = logging.getLogger(__name__)


class SerperQuotaExhaustedError(ConnectorError):
    """Raised when Serper.dev rejects requests due to exhausted credits/quota."""

    def __init__(self, message: str, *, partial_results: dict[str, SERPResult] | None = None) -> None:
        super().__init__(message)
        self.partial_results: dict[str, SERPResult] = partial_results or {}


def _is_serper_quota_error(exc: httpx.HTTPStatusError) -> bool:
    resp = exc.response
    if resp is None:
        return False
    if resp.status_code == 402:
        return True
    if resp.status_code in (400, 403, 429):
        body = ""
        try:
            body = (resp.text or "").lower()
        except Exception:
            body = ""
        if any(tok in body for tok in ("not enough credits", "insufficient credit", "out of credits", "quota", "credit limit", "plan limit")):
            return True
    return False

DATAFORSEO_BASE_URL = "https://api.dataforseo.com/v3"
SERPER_SEARCH_URL = "https://google.serper.dev/search"
GOOGLE_SUGGEST_URL = "https://suggestqueries.google.com/complete/search"

LOCATION_CODE_TO_GL: dict[int, str] = {
    2704: "vn",
    2840: "us",
    2826: "gb",
    2702: "sg",
    2036: "au",
    2124: "ca",
    2392: "jp",
    2410: "kr",
    2764: "th",
    2360: "id",
    2458: "my",
    2608: "ph",
    2276: "de",
    2250: "fr",
}


def location_code_to_gl(location_code: int, lang: str = "vi") -> str:
    """Convert DataForSEO numeric location_code to Google 2-letter `gl` country code."""
    if location_code in LOCATION_CODE_TO_GL:
        return LOCATION_CODE_TO_GL[location_code]
    lang_norm = (lang or "").strip().lower()
    if lang_norm == "vi":
        return "vn"
    if len(lang_norm) == 2 and lang_norm.isalpha():
        return lang_norm
    return "us"


class DataForSEOConnector(BaseConnector):
    """Unified Keyword & SERP Connector supporting DataForSEO, Serper.dev, Google Autocomplete & MCP."""

    connector_name: ConnectorName = "dataforseo"
    cache_scope = "shared"

    def has_dataforseo_credentials(self) -> bool:
        login = str(self.credentials.get("login", "")).strip()
        password = str(self.credentials.get("password", "")).strip()
        return bool(login and password)

    def google_ads_client(self):
        from src.clients.google_ads_client import GoogleAdsKeywordClient
        return GoogleAdsKeywordClient(
            mode="direct_api", config=self.config, credentials=self.credentials,
            cache_dir=self.cache.cache_root if self.cache else None,
            project_id=self.project_id, project_slug=self.project_slug,
            max_attempts=self.max_attempts, backoff_base_seconds=self.backoff_base_seconds,
            sleep_fn=self._sleep_fn,
        )

    def has_serper_credentials(self) -> bool:
        return bool(str(self.credentials.get("serper_api_key", "")).strip())

    def active_keyword_provider(self) -> Literal["mcp", "dataforseo", "autocomplete"]:
        if self.mode == "mcp":
            return "mcp"
        if self.has_dataforseo_credentials():
            return "dataforseo"
        return "autocomplete"

    def active_serp_provider(self) -> Literal["mcp", "dataforseo", "serper", "none"]:
        if self.mode == "mcp":
            return "mcp"
        if self.has_dataforseo_credentials():
            return "dataforseo"
        if self.has_serper_credentials():
            return "serper"
        return "none"

    def has_live_serp_provider(self) -> bool:
        return self.active_serp_provider() != "none"

    def _auth_tuple(self) -> tuple[str, str]:
        login = str(self.credentials.get("login", "")).strip()
        password = str(self.credentials.get("password", "")).strip()
        if not login or not password:
            raise ConnectorError(
                "DataForSEO direct_api requires DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD."
            )
        return (login, password)

    def _serper_api_key(self) -> str:
        api_key = str(self.credentials.get("serper_api_key", "")).strip()
        if not api_key:
            raise ConnectorError("Serper.dev requires SERPER_API_KEY.")
        return api_key

    def _direct_get_keyword_ideas(
        self, seeds: list[str], location_code: int, lang: str
    ) -> list[dict[str, Any]]:
        auth = self._auth_tuple()
        payload = [
            {
                "keywords": seeds,
                "location_code": location_code,
                "language_code": lang,
                "limit": 100,
            }
        ]

        def _req() -> dict[str, Any]:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(
                    f"{DATAFORSEO_BASE_URL}/dataforseo_labs/google/keyword_ideas/live",
                    auth=auth,
                    json=payload,
                )
                resp.raise_for_status()
                return resp.json()

        raw = self._with_retry(_req)
        records: list[dict[str, Any]] = []
        for task in raw.get("tasks", []):
            for res in task.get("result") or []:
                for item in res.get("items") or []:
                    kw_info = item.get("keyword_info") or {}
                    kw_props = item.get("keyword_properties") or {}
                    intent_info = item.get("search_intent_info") or {}
                    rec = KeywordRecord(
                        keyword=item.get("keyword", ""),
                        search_volume=int(kw_info.get("search_volume") or 0),
                        cpc=float(kw_info.get("cpc") or 0.0),
                        competition=float(kw_info.get("competition") or 0.0),
                        keyword_difficulty=int(kw_props.get("keyword_difficulty") or 0),
                        intent=str(intent_info.get("main_intent") or "informational"),
                        location_code=location_code,
                        language=lang,
                    )
                    if rec.keyword:
                        records.append(rec.model_dump(mode="json"))
        return records

    def _autocomplete_get_keyword_ideas(
        self,
        seeds: list[str],
        location_code: int,
        lang: str,
        max_per_seed: int = 10,
    ) -> list[dict[str, Any]]:
        """Expand seeds via free Google Autocomplete Suggest endpoint (0 API cost)."""
        gl = location_code_to_gl(location_code, lang)
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
        }
        records: list[dict[str, Any]] = []
        seen: set[str] = set()

        with httpx.Client(timeout=12.0, headers=headers, follow_redirects=True) as client:
            for idx, seed in enumerate(seeds):
                clean_seed = (seed or "").strip()
                if not clean_seed:
                    continue
                try:
                    resp = client.get(
                        GOOGLE_SUGGEST_URL,
                        params={
                            "client": "firefox",
                            "hl": lang,
                            "gl": gl,
                            "q": clean_seed,
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    suggestions = (
                        data[1]
                        if isinstance(data, list) and len(data) >= 2 and isinstance(data[1], list)
                        else []
                    )
                except Exception as exc:
                    logger.warning(
                        "Google Autocomplete failed for seed '%s': %s", clean_seed, exc
                    )
                    suggestions = []

                for raw_sug in suggestions[: max(1, max_per_seed)]:
                    kw = str(raw_sug or "").strip()
                    if not kw:
                        continue
                    key = kw.lower()
                    if key in seen:
                        continue
                    seen.add(key)
                    rec = KeywordRecord(
                        keyword=kw,
                        search_volume=0,
                        cpc=0.0,
                        competition=0.0,
                        keyword_difficulty=0,
                        intent="informational",
                        location_code=location_code,
                        language=lang,
                    )
                    records.append(rec.model_dump(mode="json"))

                # Gentle pacing to avoid rate-limits on large batches
                if idx + 1 < len(seeds):
                    self._sleep_fn(0.15)

        return records

    def _direct_get_serp_top10(
        self, keywords: list[str], location_code: int, lang: str
    ) -> dict[str, dict[str, Any]]:
        auth = self._auth_tuple()
        output: dict[str, dict[str, Any]] = {}
        for kw in keywords:
            payload = [
                {
                    "keyword": kw,
                    "location_code": location_code,
                    "language_code": lang,
                    "depth": 10,
                }
            ]

            def _req(body=payload) -> dict[str, Any]:
                with httpx.Client(timeout=30.0) as client:
                    resp = client.post(
                        f"{DATAFORSEO_BASE_URL}/serp/google/organic/live/advanced",
                        auth=auth,
                        json=body,
                    )
                    resp.raise_for_status()
                    return resp.json()

            raw = self._with_retry(_req)
            organic: list[SERPOrganicItem] = []
            paa: list[str] = []
            ai_overview: str | None = None
            for task in raw.get("tasks", []):
                for res in task.get("result") or []:
                    for item in res.get("items") or []:
                        item_type = item.get("type")
                        if item_type == "organic" and len(organic) < 10:
                            organic.append(
                                SERPOrganicItem(
                                    position=int(item.get("rank_group") or len(organic) + 1),
                                    url=str(item.get("url") or ""),
                                    domain=str(item.get("domain") or ""),
                                    title=str(item.get("title") or ""),
                                    description=str(item.get("description") or ""),
                                )
                            )
                        elif item_type == "people_also_ask":
                            for sub in item.get("items") or []:
                                if sub.get("title"):
                                    paa.append(str(sub["title"]))
                        elif item_type == "ai_overview":
                            ai_overview = str(item.get("text") or item.get("markdown") or "") or None
            output[kw] = SERPResult(
                keyword=kw,
                location_code=location_code,
                language=lang,
                organic_results=organic,
                paa_questions=paa,
                ai_overview_text=ai_overview,
            ).model_dump(mode="json")
        return output

    def _serper_fetch_single_keyword(
        self, kw: str, location_code: int, lang: str
    ) -> dict[str, Any]:
        """Fetch Top 10 Google organic results + PAA for a single keyword via Serper.dev."""
        api_key = self._serper_api_key()
        gl = location_code_to_gl(location_code, lang)
        headers = {
            "X-API-KEY": api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "q": kw,
            "gl": gl,
            "hl": lang,
            "num": 10,
        }

        def _req() -> dict[str, Any]:
            with httpx.Client(timeout=25.0) as client:
                resp = client.post(SERPER_SEARCH_URL, headers=headers, json=payload)
                resp.raise_for_status()
                return resp.json()

        raw = self._with_retry(_req)
        organic: list[SERPOrganicItem] = []
        for item in (raw.get("organic") or [])[:10]:
            link = str(item.get("link") or "").strip()
            if not link:
                continue
            domain = urlsplit(link).netloc.lower().removeprefix("www.")
            organic.append(
                SERPOrganicItem(
                    position=int(item.get("position") or len(organic) + 1),
                    url=link,
                    domain=domain,
                    title=str(item.get("title") or ""),
                    description=str(item.get("snippet") or ""),
                )
            )

        paa: list[str] = []
        for p_item in raw.get("peopleAlsoAsk") or []:
            question = str(p_item.get("question") or "").strip()
            if question and question not in paa:
                paa.append(question)

        ai_overview: str | None = None
        answer_box = raw.get("answerBox")
        if isinstance(answer_box, dict):
            ab_text = str(
                answer_box.get("answer")
                or answer_box.get("snippet")
                or ""
            ).strip()
            if ab_text:
                ai_overview = ab_text

        return SERPResult(
            keyword=kw,
            location_code=location_code,
            language=lang,
            organic_results=organic,
            paa_questions=paa,
            ai_overview_text=ai_overview,
        ).model_dump(mode="json")

    def _serper_get_serp_top10(
        self, keywords: list[str], location_code: int, lang: str
    ) -> dict[str, dict[str, Any]]:
        """Fetch Top 10 Google organic results + PAA via Serper.dev API (kept for compatibility)."""
        output: dict[str, dict[str, Any]] = {}
        for kw in keywords:
            output[kw] = self._serper_fetch_single_keyword(kw, location_code, lang)
        return output

    def get_autocomplete_ideas(
        self,
        seeds: list[str],
        location_code: int = 2704,
        lang: str = "vi",
        max_per_seed: int = 10,
    ) -> list[KeywordRecord]:
        """Expand seed keywords using free Google Autocomplete (disk-cached 30 days)."""
        ttl_hours = float(self.config.get("keyword_ideas_cache_ttl_hours", 720.0))
        params = {
            "seeds": sorted(seeds),
            "location_code": location_code,
            "lang": lang,
            "max_per_seed": max_per_seed,
        }

        def _produce() -> list[dict[str, Any]]:
            return self._autocomplete_get_keyword_ideas(
                seeds, location_code, lang, max_per_seed=max_per_seed
            )

        cached = self._cached_call(
            "get_autocomplete_ideas", params, _produce, ttl_hours=ttl_hours
        )
        return [KeywordRecord.model_validate(item) for item in cached]

    def get_keyword_ideas(
        self, seeds: list[str], location_code: int = 2704, lang: str = "vi"
    ) -> list[KeywordRecord]:
        ttl_hours = float(self.config.get("keyword_ideas_cache_ttl_hours", 720.0))
        params = {"seeds": sorted(seeds), "location_code": location_code, "lang": lang}

        def _produce() -> list[dict[str, Any]]:
            if self.mode == "mcp":
                raw = self._call_mcp(
                    "get_keyword_ideas",
                    {"seeds": seeds, "location_code": location_code, "lang": lang},
                )
                items = raw if isinstance(raw, list) else raw.get("items", [])
                return [KeywordRecord.model_validate(it).model_dump(mode="json") for it in items]
            return self._direct_get_keyword_ideas(seeds, location_code, lang)

        cached = self._cached_call("get_keyword_ideas", params, _produce, ttl_hours=ttl_hours)
        return [KeywordRecord.model_validate(item) for item in cached]

    def get_serp_top10(
        self,
        keywords: list[str],
        location_code: int = 2704,
        lang: str = "vi",
        *,
        concurrency: int = 5,
    ) -> dict[str, SERPResult]:
        ttl_hours = float(self.config.get("cache_ttl_hours", 168.0))
        provider = self.active_serp_provider()
        if provider == "none":
            raise ConnectorError(
                "SERP lookup requires DataForSEO (DATAFORSEO_LOGIN/DATAFORSEO_PASSWORD) "
                "or Serper.dev (SERPER_API_KEY)."
            )

        if provider == "mcp":
            params = {"keywords": sorted(keywords), "location_code": location_code, "lang": lang}

            def _produce_mcp() -> dict[str, dict[str, Any]]:
                raw = self._call_mcp(
                    "get_serp_top10",
                    {"keywords": keywords, "location_code": location_code, "lang": lang},
                )
                return {
                    k: SERPResult.model_validate(v).model_dump(mode="json")
                    for k, v in (raw or {}).items()
                }

            cached = self._cached_call("get_serp_top10", params, _produce_mcp, ttl_hours=ttl_hours)
            return {k: SERPResult.model_validate(v) for k, v in cached.items()}

        # Per-keyword caching + bounded concurrency (Serper / DataForSEO)
        # Prevents a single bad keyword (e.g. HTTP 400) from wiping out the whole batch cache,
        # while failing fast on Serper credit exhaustion instead of silently returning empty SERPs.
        method_key = "get_serp_single" if provider == "dataforseo" else "get_serper_serp_single"
        unique_kws = list(dict.fromkeys(k for k in keywords if k and k.strip()))
        max_workers = max(1, min(int(concurrency), len(unique_kws) or 1, 12 if provider == "serper" else 6))
        quota_stop = threading.Event()
        quota_error_msg: list[str] = []

        def _fetch_one(kw: str) -> tuple[str, SERPResult]:
            if quota_stop.is_set():
                return kw, SERPResult(keyword=kw, location_code=location_code, language=lang)
            params = {"keyword": kw.strip().lower(), "location_code": location_code, "lang": lang}

            def _produce_one() -> dict[str, Any]:
                if provider == "dataforseo":
                    return self._direct_get_serp_top10([kw], location_code, lang)[kw]
                return self._serper_fetch_single_keyword(kw, location_code, lang)

            try:
                raw_single = self._cached_call(method_key, params, _produce_one, ttl_hours=ttl_hours)
                return kw, SERPResult.model_validate(raw_single)
            except httpx.HTTPStatusError as exc:
                if provider == "serper" and _is_serper_quota_error(exc):
                    quota_stop.set()
                    if not quota_error_msg:
                        quota_error_msg.append(str(exc))
                    return kw, SERPResult(keyword=kw, location_code=location_code, language=lang)
                # Fail fast on auth errors; isolate single-keyword 400/404/422 so batch finishes cleanly.
                if exc.response is not None and exc.response.status_code in (401, 403):
                    raise
                logger.warning("SERP lookup failed for keyword '%s' (%s); skipping keyword.", kw, exc)
                return kw, SERPResult(keyword=kw, location_code=location_code, language=lang)
            except Exception as exc:
                logger.warning("SERP lookup failed for keyword '%s' (%s); skipping keyword.", kw, exc)
                return kw, SERPResult(keyword=kw, location_code=location_code, language=lang)

        results: dict[str, SERPResult] = {}
        if max_workers == 1 or len(unique_kws) <= 1:
            for kw in unique_kws:
                if quota_stop.is_set():
                    break
                k, res = _fetch_one(kw)
                results[k] = res
        else:
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = [executor.submit(_fetch_one, kw) for kw in unique_kws]
                for fut in as_completed(futures):
                    k, res = fut.result()
                    results[k] = res
        if quota_stop.is_set():
            raise SerperQuotaExhaustedError(
                f"Serper.dev đã hết hạn mức credit: {quota_error_msg[0] if quota_error_msg else 'quota exceeded'}",
                partial_results=results,
            )
        return results

    def health_check(self) -> HealthCheckResult:
        started = time.perf_counter()
        if self.mode == "mcp":
            res = (
                self.mcp_bridge.health_check(self.connector_name)
                if self.mcp_bridge
                else HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="mcp",
                    status="ERROR",
                    detail="MCP bridge unavailable",
                )
            )
            res.project_slug = self.project_slug
            return res

        if self.has_dataforseo_credentials():
            try:
                auth = self._auth_tuple()
                with httpx.Client(timeout=15.0) as client:
                    resp = client.get(f"{DATAFORSEO_BASE_URL}/appendix/user_data", auth=auth)
                    resp.raise_for_status()
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="OK",
                    detail="Connected to DataForSEO API v3",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )
            except Exception as exc:
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="ERROR",
                    detail=f"DataForSEO health check failed: {exc}",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )

        if self.has_serper_credentials():
            try:
                api_key = self._serper_api_key()
                with httpx.Client(timeout=15.0) as client:
                    resp = client.post(
                        SERPER_SEARCH_URL,
                        headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                        json={"q": "google", "gl": "vn", "hl": "vi", "num": 1},
                    )
                    resp.raise_for_status()
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="OK",
                    detail=(
                        "Connected to Serper.dev SERP API "
                        "(Chặng 3: Google Autocomplete + GSC; Chặng 4 & 7: Serper.dev Top 10 + PAA)"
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
                    detail=f"Serper.dev health check failed: {exc}",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )

        return HealthCheckResult(
            component=self.connector_name,
            category="connector",
            mode="direct_api",
            status="ERROR",
            detail=(
                "Chưa cấu hình DataForSEO hoặc Serper.dev "
                "(Pipeline vẫn chạy miễn phí: Chặng 3 dùng Google Autocomplete + GSC, "
                "Chặng 4 dùng AI Embedding Clustering; thêm SERPER_API_KEY để bật SERP Top 10 & PAA)."
            ),
            latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
            project_slug=self.project_slug,
        )
