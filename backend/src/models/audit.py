"""Evidence, configuration and durable run contracts for the read-only website audit."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


CheckStatus = Literal["PASS", "FAIL", "NEEDS_REVIEW", "UNKNOWN", "NOT_APPLICABLE", "ERROR"]
WorkflowStatus = Literal[
    "OPEN", "ACKNOWLEDGED", "IN_PROGRESS", "FIXED_PENDING_VERIFY",
    "VERIFIED_RESOLVED", "REOPENED", "ACCEPTED_RISK",
]


class IndexationRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pattern: str = Field(min_length=1, max_length=500)
    expected: Literal["index", "exclude", "unknown"]


class AuditOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_urls: int = Field(default=5000, ge=1, le=20000)
    concurrency: int = Field(default=3, ge=1, le=5)
    request_delay_seconds: float = Field(default=0.25, ge=0, le=10)
    max_query_variants: int = Field(default=20, ge=1, le=100)
    max_depth: int = Field(default=25, ge=1, le=100)
    max_known_urls: int = Field(default=20000, ge=1, le=100000)
    seed_urls: list[str] = Field(default_factory=list, max_length=2000)
    indexation_rules: list[IndexationRule] = Field(default_factory=list, max_length=100)
    with_cwv: bool = False
    max_cwv_urls: int = Field(default=8, ge=1, le=10)
    collect_connected_sources: bool = True
    source_window_days: int = Field(default=90, ge=1, le=480)
    source_max_rows: int = Field(default=20000, ge=100, le=100000)
    with_inspection: bool = True
    max_inspection_urls: int = Field(default=10, ge=0, le=100)
    with_render: bool = True
    max_render_urls: int = Field(default=5, ge=0, le=50)
    with_geo: bool = True
    site_profile: Literal[
        "custom", "wordpress_elementor", "wordpress_woocommerce", "blog_news", "local_ymyl", "spa_js"
    ] = "custom"
    scan_mode: Literal["quick", "standard", "deep", "custom"] = "standard"
    filter_noise_params: bool = True
    max_noise_param_samples: int = Field(default=1, ge=0, le=10)
    check_site_foundation: bool = True
    money_page_patterns: list[str] = Field(default_factory=list, max_length=100)
    with_media_audit: bool = True
    max_media_sample: int = Field(default=80, ge=0, le=500)
    with_asset_waterfall: bool = True
    max_waterfall_templates: int = Field(default=5, ge=0, le=10)
    with_external_links_audit: bool = True
    max_external_links_check: int = Field(default=150, ge=0, le=2000)
    with_wp_forensics: bool = True
    with_security_hygiene: bool = True

    @field_validator("seed_urls")
    @classmethod
    def public_seed_urls(cls, values):
        from src.audit.http import url_key
        from src.utils.net_safety import assert_safe_public_http_url
        for value in values:
            try:
                assert_safe_public_http_url(url_key(value))
            except Exception as exc:
                raise ValueError("URL bổ sung phải là HTTP(S) công khai, không chứa thông tin đăng nhập.") from exc
        return values


class AuditSource(BaseModel):
    name: str
    status: Literal["AVAILABLE", "MISSING", "PARTIAL", "ERROR"] = "MISSING"
    url_count: int = 0
    observed_at: str = Field(default_factory=utc_now)
    detail: str = ""
    connection_status: str = "NOT_APPLICABLE"
    acquisition: str = "STORED"
    period_start: str | None = None
    period_end: str | None = None
    is_truncated: bool = False


class CollectionError(BaseModel):
    source: str
    url: str = ""
    code: str = "COLLECTION_ERROR"
    detail: str
    retryable: bool = False
    observed_at: str = Field(default_factory=utc_now)


class AuditCheck(BaseModel):
    rule_id: str
    url: str
    status: CheckStatus
    observed: Any = None
    expected: Any = None
    evidence_refs: list[str] = Field(default_factory=list)


class AuditPage(BaseModel):
    url: str
    sources: list[str] = Field(default_factory=list)
    fetch_status: str = "QUEUED"
    depth: int | None = None
    inbound_urls: list[str] = Field(default_factory=list)
    expected_indexation: Literal["index", "exclude", "unknown"] = "unknown"
    expected_indexation_source: str = "unknown"
    observed_indexability: str = "UNKNOWN"
    google_index_status: str = "NOT_CHECKED"
    metadata: dict[str, Any] = Field(default_factory=dict)


class AuditIncident(BaseModel):
    incident_id: str
    rule_id: str
    severity: str
    affected_urls: list[str]
    affected_count: int
    finding_ids: list[str]
    detail: str
    cause_status: str = "HYPOTHESIS"
    template_id: str = ""
    template_label: str = ""
    pillar: str = ""
    title: str = ""
    owner: str = "Technical SEO / Dev"
    recommendation: str = ""
    observed_clicks: float = 0
    observed_sessions: float = 0
    observed_conversions: float = 0


class AuditVerification(BaseModel):
    finding_id: str
    url: str
    rule_id: str
    status: WorkflowStatus
    reason: str


class AuditRun(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def merge_stored_options(cls, value):
        if isinstance(value, dict) and value.get("options_extension"):
            value = {**value, "options": {**value.get("options", {}), **value["options_extension"]}}
        return value

    run_id: str
    project_id: str
    project_slug: str
    domain: str
    audit_date: str
    status: Literal["QUEUED", "RUNNING", "PAUSED", "CANCELLED", "INTERRUPTED", "COMPLETED", "FAILED"] = "QUEUED"
    phase: str = "inventory"
    options: AuditOptions = Field(default_factory=AuditOptions)
    parent_run_id: str | None = None
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)
    known_urls: int = 0
    fetched_urls: int = 0
    blocked_urls: int = 0
    failed_urls: int = 0
    pending_urls: int = 0
    skipped_urls: int = 0
    sources: list[AuditSource] = Field(default_factory=list)
    collection_errors: list[CollectionError] = Field(default_factory=list)
    stop_reasons: list[str] = Field(default_factory=list)
    robots: dict[str, dict[str, Any]] = Field(default_factory=dict)
    artifact_filename: str | None = None
    error: str | None = None
    source_metrics: dict[str, dict[str, Any]] = Field(default_factory=dict)


class AuditLogRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str
    timestamp: datetime
    status: int = Field(ge=100, le=599)
    user_agent: str = Field(default="", max_length=1000)
    requests: int = Field(default=1, ge=1, le=100000000)
    verification: Literal["unverified", "provider_verified"] = "unverified"
    verification_evidence: str = Field(default="", max_length=1000)


class VisibilityObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: str = Field(min_length=1, max_length=100)
    query: str = Field(min_length=1, max_length=2000)
    observed_at: datetime
    surface: str = Field(min_length=1, max_length=200)
    locale: str = Field(default="vi-VN", max_length=50)
    model: str = Field(default="", max_length=100)
    brand_mentioned: bool = False
    citation_urls: list[str] = Field(default_factory=list, max_length=100)
    evidence: str = Field(min_length=1, max_length=10000)


class AuditInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    logs: list[AuditLogRow] = Field(default_factory=list, max_length=10000)
    visibility: list[VisibilityObservation] = Field(default_factory=list, max_length=2000)
