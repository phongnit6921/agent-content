"""Standardized Pydantic data contracts for all 6 Shared Connectors."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.models.common import ConnectorMode, WPSEOPlugin


class RetrySettings(BaseModel):
    max_attempts: int = Field(default=3, ge=1, le=10)
    backoff_base_seconds: float = Field(default=2.0, gt=0.0)


class ConnectorConfigItem(BaseModel):
    mode: ConnectorMode = "direct_api"
    cache_ttl_hours: float = Field(default=24.0, ge=0.0)
    keyword_ideas_cache_ttl_hours: float | None = Field(default=None, ge=0.0)
    default_status: str | None = None
    seo_plugin: WPSEOPlugin | None = None
    concurrency: int | None = Field(default=None, ge=1, le=50)
    timeout_seconds: float | None = Field(default=None, gt=0.0)
    mcp_server_command: str | None = None
    mcp_server_args: list[str] = Field(default_factory=list)
    mcp_server_url: str | None = None


class ConnectorsFileConfig(BaseModel):
    retry: RetrySettings = Field(default_factory=RetrySettings)
    connectors: dict[str, ConnectorConfigItem] = Field(default_factory=dict)


# --- 1. DataForSEO ---
class KeywordRecord(BaseModel):
    keyword: str
    search_volume: int = Field(default=0, ge=0)
    cpc: float = Field(default=0.0, ge=0.0)
    competition: float = Field(default=0.0, ge=0.0, le=1.0)
    keyword_difficulty: int = Field(default=0, ge=0, le=100)
    intent: str = "informational"
    location_code: int = 2704
    language: str = "vi"


class SERPOrganicItem(BaseModel):
    position: int = Field(..., ge=1)
    url: str
    domain: str
    title: str
    description: str = ""


class SERPResult(BaseModel):
    keyword: str
    location_code: int = 2704
    language: str = "vi"
    organic_results: list[SERPOrganicItem] = Field(default_factory=list)
    paa_questions: list[str] = Field(default_factory=list)
    ai_overview_text: str | None = None
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# --- 2. Google Search Console (GSC) ---
class GSCSearchRow(BaseModel):
    keys: list[str] = Field(default_factory=list)
    clicks: float = 0.0
    impressions: float = 0.0
    ctr: float = 0.0
    position: float = 0.0


class URLInspectionResult(BaseModel):
    inspection_url: str
    verdict: str = "UNKNOWN"
    coverage_state: str = "Unknown"
    indexing_state: str = "UNKNOWN"
    google_canonical: str | None = None
    user_canonical: str | None = None
    last_crawl_time: str | None = None
    mobile_usability_verdict: str = "UNKNOWN"


# --- 3. Google Analytics 4 (GA4) ---
class GA4PageMetric(BaseModel):
    page_path: str
    sessions: int = 0
    engaged_sessions: int = 0
    engagement_rate: float = 0.0
    conversions: float = 0.0
    avg_engagement_time_sec: float = 0.0


# --- 4. WordPress CMS ---
class FinalArticlePayload(BaseModel):
    """Article payload pushed to WordPress (default status is ALWAYS draft)."""

    slug: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    content_html: str = Field(..., min_length=1)
    excerpt: str = ""
    meta_title: str = ""
    meta_description: str = ""
    focus_keyword: str = ""
    canonical_url: str | None = None
    featured_media_id: int | None = None
    categories: list[int] = Field(default_factory=list)
    tags: list[int] = Field(default_factory=list)
    schema_json_ld: dict[str, Any] | list[dict[str, Any]] | None = None
    post_id: int | None = None


class WPMediaResult(BaseModel):
    id: int
    source_url: str
    filename: str
    alt_text: str = ""


class WPPostResult(BaseModel):
    id: int
    link: str
    slug: str
    status: str
    seo_plugin: WPSEOPlugin = "rankmath"
    meta_mapped: dict[str, Any] = Field(default_factory=dict)


# --- 5. Scraper & PageSpeed Insights (PSI) ---
class PageMetadataRecord(BaseModel):
    url: str
    status_code: int = 200
    initial_status_code: int | None = None
    final_url: str = ""
    redirect_chain: list[str] = Field(default_factory=list)
    title: str = ""
    h1: list[str] = Field(default_factory=list)
    canonical: str | None = None
    meta_robots: str | None = None
    internal_links: list[str] = Field(default_factory=list)
    external_links: list[str] = Field(default_factory=list)
    json_ld: list[dict[str, Any]] = Field(default_factory=list)
    json_ld_errors: list[str] = Field(default_factory=list)
    word_count: int = 0
    error: str | None = None


class CoreWebVitalsRecord(BaseModel):
    url: str
    strategy: Literal["mobile", "desktop"] = "mobile"
    performance_score: float = Field(default=0.0, ge=0.0, le=100.0)
    lcp_ms: float = 0.0
    inp_ms: float | None = None
    cls: float = 0.0
    fcp_ms: float = 0.0
    ttfb_ms: float = 0.0
    tbt_ms: float | None = None
    field_lcp_ms: float | None = None
    field_inp_ms: float | None = None
    field_cls: float | None = None
    field_overall_category: str | None = None
    field_scope: str = "UNKNOWN"
    field_id: str | None = None
    lab_lcp_ms: float | None = None
    lab_cls: float | None = None
    lab_diagnostics: list[dict[str, Any]] = Field(default_factory=list)
    data_source: Literal["crux_and_lab", "lab_only"] = "lab_only"
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# --- 6. Notify (Telegram / Slack) ---
class NotifyResult(BaseModel):
    channel: Literal["telegram", "slack", "console"]
    delivered: bool
    status_code: int = 200
    detail: str = ""
