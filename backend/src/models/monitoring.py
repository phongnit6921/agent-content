"""Pydantic data models for Module 3 (Technical Audit & Performance Monitoring Agent)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.models.connectors import CoreWebVitalsRecord as ConnectorCWVRecord
from src.models.audit import (
    AuditCheck, AuditIncident, AuditPage, AuditSource, AuditVerification, CollectionError,
)

# ==============================================================================
# STAGE 14: PERFORMANCE MONITORING & CONTENT DECAY
# ==============================================================================
PerformanceFlag = Literal[
    "CONTENT_DECAY",
    "QUICK_WIN",
    "CANNIBALIZATION",
    "HEALTHY",
    "CRITICAL_DROP",
    "INSUFFICIENT_DATA",
]


class URLPerformanceDelta(BaseModel):
    """Per-URL period-over-period GSC (+ optional GA4) performance delta (Stage 14)."""

    url: str
    current_clicks: int = 0
    prev_clicks: int = 0
    clicks_change_pct: float = 0.0
    current_impressions: int = 0
    prev_impressions: int = 0
    current_avg_pos: float = 0.0
    prev_avg_pos: float = 0.0
    pos_delta: float = 0.0  # Negative = rank improved, Positive = rank dropped
    current_ctr: float = 0.0
    ga4_sessions: int | None = None
    ga4_conversions: int | None = None
    flag: PerformanceFlag = "HEALTHY"
    cannibal_queries: list[dict[str, Any]] = Field(default_factory=list)
    is_core_or_pillar: bool = False
    secondary_flags: list[PerformanceFlag] = Field(default_factory=list)


class PerformanceSnapshotArtifact(BaseModel):
    """Root Stage 14 artifact saved to `09_monitoring/gsc_snapshots/{YYYY-MM-DD}_perf.json`."""

    project_id: str
    project_slug: str
    domain: str
    snapshot_date: str
    compare_mode: Literal["prev", "yoy"] = "prev"
    current_start_date: str
    current_end_date: str
    prev_start_date: str
    prev_end_date: str
    total_current_clicks: int = 0
    total_prev_clicks: int = 0
    site_clicks_change_pct: float = 0.0
    site_critical_drop: bool = False
    total_current_impressions: int = 0
    total_prev_impressions: int = 0
    gsc_property_used: str = ""
    data_lag_days_applied: int = 0
    data_source: str = "api"
    comparison_status: Literal[
        "OK",
        "INSUFFICIENT_PREV_DATA",
        "TRUNCATED_SAMPLE",
        "QUERY_ONLY_CSV",
    ] = "OK"
    curr_rows_fetched: int = 0
    prev_rows_fetched: int = 0
    is_truncated: bool = False
    flag_counts: dict[str, int] = Field(default_factory=dict)
    urls: list[URLPerformanceDelta] = Field(default_factory=list)
    cannibalization_clusters: list[dict[str, Any]] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ==============================================================================
# STAGE 15: TECHNICAL SEO AUDIT & CORE WEB VITALS (READ-ONLY)
# ==============================================================================
TechIssueSeverity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
TechIssueCategory = Literal[
    "HTTP_ERROR",
    "REDIRECT_CHAIN",
    "ORPHAN_PAGE",
    "SUSPECTED_ORPHAN_PAGE",
    "INDEXABILITY",
    "ONPAGE_TECH",
    "SCHEMA_ERROR",
    "CWV_POOR",
    "INTERNAL_LINKS",
    "EXTERNAL_LINKS",
    "MEDIA_PERFORMANCE",
    "SECURITY_HYGIENE",
    "CMS_INFRASTRUCTURE",
    "GEO_READINESS",
    "SITE_FOUNDATION",
]
CWVStrategy = Literal["MOBILE", "DESKTOP"]
CWVStatus = Literal["GOOD", "NEEDS_IMPROVEMENT", "POOR"]


class TechAuditIssue(BaseModel):
    """Single read-only technical SEO audit finding (Stage 15)."""

    url: str
    severity: TechIssueSeverity
    category: TechIssueCategory
    detail: str
    recommendation: str
    finding_id: str = ""
    rule_id: str = ""
    rule_version: str = "1"
    run_id: str = ""
    check_status: str = "FAIL"
    confidence: str = "HIGH"
    evidence_refs: list[str] = Field(default_factory=list)
    observed_value: Any = None
    expected_value: Any = None
    workflow_status: str = "OPEN"
    first_seen: str = ""
    last_seen: str = ""
    verification_steps: str = ""
    discovery_sources: list[str] = Field(default_factory=list)


class CoreWebVitalsRecord(BaseModel):
    """Module 3 standardized Core Web Vitals record separating CrUX Field vs Lighthouse Lab (`F15`)."""

    url: str
    strategy: CWVStrategy = "MOBILE"
    performance_score: int = Field(default=0, ge=0, le=100)
    lcp_ms: float = 0.0
    inp_ms: float | None = None
    cls: float = 0.0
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
    status: CWVStatus = "GOOD"

    @classmethod
    def classify_status(
        cls,
        *,
        lcp_ms: float,
        cls_score: float,
        inp_ms: float | None = None,
        performance_score: int = 100,
    ) -> CWVStatus:
        """Classify Web Vitals per Google CWV thresholds."""
        if (
            lcp_ms > 4000.0
            or cls_score > 0.25
            or (inp_ms is not None and inp_ms > 500.0)
            or performance_score < 50
        ):
            return "POOR"
        if (
            lcp_ms > 2500.0
            or cls_score > 0.1
            or (inp_ms is not None and inp_ms > 200.0)
            or performance_score < 80
        ):
            return "NEEDS_IMPROVEMENT"
        return "GOOD"

    @classmethod
    def from_connector_record(cls, rec: ConnectorCWVRecord) -> "CoreWebVitalsRecord":
        """Convert Module 0 `connectors.CoreWebVitalsRecord` to Module 3 schema."""
        perf_int = max(0, min(100, int(round(rec.performance_score))))
        strategy_upper: CWVStrategy = (
            "DESKTOP" if rec.strategy.lower() == "desktop" else "MOBILE"
        )
        inp_val: float | None = (
            rec.inp_ms if (rec.inp_ms is not None and rec.inp_ms > 0) else None
        )
        status = cls.classify_status(
            lcp_ms=rec.lcp_ms,
            cls_score=rec.cls,
            inp_ms=inp_val,
            performance_score=perf_int,
        )
        return cls(
            url=rec.url,
            strategy=strategy_upper,
            performance_score=perf_int,
            lcp_ms=round(rec.lcp_ms, 1),
            inp_ms=round(inp_val, 1) if inp_val is not None else None,
            cls=round(rec.cls, 4),
            tbt_ms=rec.tbt_ms,
            field_lcp_ms=rec.field_lcp_ms,
            field_inp_ms=rec.field_inp_ms,
            field_cls=rec.field_cls,
            field_overall_category=rec.field_overall_category,
            field_scope=rec.field_scope,
            field_id=rec.field_id,
            lab_lcp_ms=rec.lab_lcp_ms,
            lab_cls=rec.lab_cls,
            lab_diagnostics=rec.lab_diagnostics,
            data_source=rec.data_source,
            status=status,
        )


class TechAuditArtifact(BaseModel):
    """Root Stage 15 artifact saved to `09_monitoring/tech_audits/{YYYY-MM-DD}_audit.json`."""

    project_id: str
    project_slug: str
    domain: str
    audit_date: str
    read_only_enforced: bool = True
    crawled_url_count: int = 0
    sitemap_url_count: int = 0
    crawl_coverage_pct: float = 100.0
    is_partial_crawl: bool = False
    cwv_checked: bool = False
    severity_counts: dict[str, int] = Field(default_factory=dict)
    category_counts: dict[str, int] = Field(default_factory=dict)
    issues: list[TechAuditIssue] = Field(default_factory=list)
    cwv_records: list[CoreWebVitalsRecord] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    schema_version: int = 1
    ruleset_version: str = "legacy"
    run_id: str = ""
    run_status: str = "COMPLETED"
    parent_run_id: str | None = None
    known_url_count: int = 0
    fetched_url_count: int = 0
    blocked_url_count: int = 0
    failed_url_count: int = 0
    skipped_url_count: int = 0
    pending_url_count: int = 0
    graph_complete: bool = False
    coverage_scope: str = "known_urls_only"
    stop_reasons: list[str] = Field(default_factory=list)
    cwv_status: str = "NOT_CHECKED"
    cwv_target_count: int = 0
    cwv_field_count: int = 0
    health_score: int | None = None
    health_status: str = "NOT_SCANNED"
    health_group_scores: dict[str, float] = Field(default_factory=dict)
    health_pillars: list[dict[str, Any]] = Field(default_factory=list)
    site_foundation: dict[str, Any] = Field(default_factory=dict)
    architecture_summary: dict[str, Any] = Field(default_factory=dict)
    sitemap_reconciliation: dict[str, Any] = Field(default_factory=dict)
    media_audit: dict[str, Any] = Field(default_factory=dict)
    asset_waterfall: dict[str, Any] = Field(default_factory=dict)
    links_forensics: dict[str, Any] = Field(default_factory=dict)
    security_hygiene: dict[str, Any] = Field(default_factory=dict)
    wp_forensics: dict[str, Any] = Field(default_factory=dict)
    entity_forensics: dict[str, Any] = Field(default_factory=dict)
    cross_audit: dict[str, Any] = Field(default_factory=dict)
    checklist_v2: dict[str, Any] = Field(default_factory=dict)
    sources: list["AuditSource"] = Field(default_factory=list)
    collection_errors: list["CollectionError"] = Field(default_factory=list)
    pages: list["AuditPage"] = Field(default_factory=list)
    checks: list["AuditCheck"] = Field(default_factory=list)
    incidents: list["AuditIncident"] = Field(default_factory=list)
    verification_results: list["AuditVerification"] = Field(default_factory=list)
    source_coverage_status: str = "NOT_CHECKED"
    diagnostics: dict[str, Any] = Field(default_factory=dict)
    geo: dict[str, Any] = Field(default_factory=dict)
    change_impact: dict[str, Any] = Field(default_factory=dict)
    diagnostic_tickets: list[dict[str, Any]] = Field(default_factory=list)


# ==============================================================================
# STAGE 16: CHANGE LOG & IMPACT TRACKING (14D / 30D / 60D)
# ==============================================================================
ChangeActionType = Literal["NEW", "REFRESH", "MERGE"]
EvaluationMilestone = Literal["14D", "30D", "60D"]
ImpactVerdict = Literal["POSITIVE", "NEUTRAL", "NEGATIVE", "NOT_INDEXED", "UNKNOWN_INDEX"]


class ImpactReport(BaseModel):
    """Evaluation snapshot for a ChangeLogEntry at 14D / 30D / 60D milestone (Section 4.4)."""

    entry_id: str
    url: str
    action_type: ChangeActionType
    deployed_date: str
    baseline_clicks_28d: int = 0
    baseline_pos_28d: float | None = None
    evaluation_milestone: EvaluationMilestone
    evaluation_date: str = ""
    is_indexed: bool | None = None
    index_observation: dict[str, Any] = Field(default_factory=dict)
    current_clicks_28d: int = 0
    current_impressions_28d: int = 0
    current_pos_28d: float | None = None
    clicks_change_pct: float = 0.0
    pos_delta: float | None = None
    verdict: ImpactVerdict = "NEUTRAL"


class ChangeLogEntry(BaseModel):
    """Tracked deployment entry persisted inside `09_monitoring/change_log.json`."""

    entry_id: str
    project_id: str = ""
    url: str
    action_type: ChangeActionType
    deployed_date: str  # YYYY-MM-DD
    baseline_clicks_28d: int = 0
    baseline_pos_28d: float | None = None
    notes: str = ""
    evaluations: list[ImpactReport] = Field(default_factory=list)


class ChangeLogStore(BaseModel):
    """Project-isolated store persisted to `09_monitoring/change_log.json`."""

    project_id: str
    project_slug: str
    domain: str
    entries: list[ChangeLogEntry] = Field(default_factory=list)
    inspection_quota_log: dict[str, int] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ChangeLogImpactSummary(BaseModel):
    """Output summary of a Stage 16 evaluation run."""

    project_id: str
    project_slug: str
    evaluation_date: str
    total_tracked_entries: int = 0
    newly_evaluated_reports: list[ImpactReport] = Field(default_factory=list)
    all_latest_reports: list[ImpactReport] = Field(default_factory=list)
    inspections_used_today: int = 0
    verdict_counts: dict[str, int] = Field(default_factory=dict)


# ==============================================================================
# STAGE 17: COMPETITOR RADAR (SITEMAP DIFF)
# ==============================================================================
class CompetitorDiff(BaseModel):
    """Set-diff between current and previous competitor sitemap snapshots (Section 4.5)."""

    competitor_domain: str
    scan_date: str
    prev_scan_date: str | None = None
    total_urls_current: int = 0
    new_urls_detected: list[str] = Field(default_factory=list)
    removed_urls_detected: list[str] = Field(default_factory=list)
    inferred_new_topics: list[str] = Field(default_factory=list)


class CompetitorSitemapSnapshot(BaseModel):
    """Snapshot saved to `09_monitoring/competitor_sitemaps/{domain}_{YYYY-MM-DD}.json`."""

    project_id: str
    project_slug: str
    competitor_domain: str
    scan_date: str
    urls: list[str] = Field(default_factory=list)
    diff: CompetitorDiff
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CompetitorWatchSummary(BaseModel):
    """Aggregated Stage 17 run result across all `competitor_domains`."""

    project_id: str
    project_slug: str
    scan_date: str
    competitors_scanned: int = 0
    diffs: list[CompetitorDiff] = Field(default_factory=list)
    snapshot_paths: list[str] = Field(default_factory=list)


# ==============================================================================
# STAGE 18: ACTION TICKETS (FEEDBACK LOOP -> MODULE 1) & EXECUTIVE REPORT
# ==============================================================================
TicketAction = Literal[
    "REFRESH",
    "MERGE",
    "CANNIBALIZATION_REVIEW",
    "FIX_TECH",
    "NEW_COMPETITOR_GAP",
]
TicketPriority = Literal["P0_URGENT", "P1_HIGH", "P2_MEDIUM"]
TicketStatus = Literal["OPEN", "SENT_TO_MODULE1", "RESOLVED"]


class ActionTicket(BaseModel):
    """Feedback-loop ticket pushed from Module 3 back to Module 1 / Dev (Section 4.6)."""

    ticket_id: str
    project_id: str = ""
    created_date: str
    url: str
    suggested_action: TicketAction
    priority: TicketPriority
    reason: str
    supporting_metrics: dict[str, Any] = Field(default_factory=dict)
    status: TicketStatus = "OPEN"


class ActionTicketsArtifact(BaseModel):
    """Persisted to `09_monitoring/tickets/{YYYY-MM-DD}_action_tickets.json`."""

    project_id: str
    project_slug: str
    domain: str
    created_date: str
    summary_counts: dict[str, int] = Field(default_factory=dict)
    tickets: list[ActionTicket] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ExecutiveSummaryLLMResponse(BaseModel):
    """Structured Dual-AI output for `stage18_executive_summary`."""

    executive_overview: str
    root_cause_hypotheses: list[str] = Field(default_factory=list)
    top_3_actions: list[str] = Field(default_factory=list)
    risk_assessment: str = ""
