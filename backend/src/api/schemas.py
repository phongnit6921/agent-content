"""Pydantic v2 API Request & Response schemas for Module 5 Web Dashboard."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.models.ai import AITaskConfig, ImageGenerationConfig, ProviderSettings
from src.models.article import BrandVoiceConfig, FactSheet, FinalArticlePayload, MediaAsset
from src.models.brief import ContentBrief
from src.models.common import (
    ALLOWED_AI_PROVIDERS,
    AIExecutionMode,
    AIProviderName,
    ConnectorName,
    HealthCheckResult,
    JobRecord,
)
from src.models.context import SourceContext
from src.models.monitoring import (
    ActionTicketsArtifact,
    ChangeLogStore,
    CompetitorDiff,
    PerformanceSnapshotArtifact,
    TechAuditArtifact,
)
from src.models.orchestrator import (
    ApprovalActionResult,
    ApprovalRecord,
    CMSPublishMode,
    OrchestratorJobRecord,
    QACheckResult,
)
from src.models.project import (
    ProjectConnectorRead,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
)
from src.models.keywords import KeywordGroupsArtifact, MasterKeywordsArtifact, PageType, SearchIntent
from src.models.roadmap import ActionTag, NodeRole, RoadmapArtifact
from src.models.topical_map import SectionType, TopicalCluster, TopicalMapDraft


# ==============================================================================
# PROJECTS, CONTEXT, BRAND VOICE, CONNECTORS & KNOWLEDGE BASE
# ==============================================================================
class KnowledgeBaseFileItem(BaseModel):
    """Metadata of a single file inside `data/projects/{slug}/knowledge_base/`."""

    filename: str
    size_bytes: int = Field(default=0, ge=0)
    extension: str
    updated_at: datetime


class ProjectCreateRequest(ProjectCreate):
    """Create a project + optionally seed `source_context.yaml` business fields."""

    business_description: str = ""
    core_products_services: list[str] = Field(default_factory=list)
    target_audience: str = ""
    usp_and_proofs: list[str] = Field(default_factory=list)
    negative_scope: list[str] = Field(default_factory=list)
    competitor_domains: list[str] = Field(default_factory=list)


class ProjectUpdateRequest(ProjectUpdate):
    """Update project fields and optionally `source_context.yaml` & `brand_voice.yaml`."""

    source_context: dict[str, Any] | None = None
    brand_voice: dict[str, Any] | None = None


class ProjectListItem(ProjectRead):
    """Project summary item enriched with quick connector/budget/approval stats."""

    daily_spend_usd: float = 0.0
    daily_ai_tokens: int = 0
    daily_budget_limit_usd: float = 10.0
    pending_approvals_count: int = 0
    connectors_ok: bool = True
    knowledge_base_count: int = 0


class ProjectDetailResponse(BaseModel):
    """Full isolated configuration for a single website project (secrets strictly masked)."""

    project: ProjectRead
    source_context: SourceContext
    brand_voice: BrandVoiceConfig
    connectors: list[ProjectConnectorRead] = Field(default_factory=list)
    knowledge_base_files: list[KnowledgeBaseFileItem] = Field(default_factory=list)
    daily_spend_usd: float = 0.0
    daily_budget_limit_usd: float = 10.0


class TestConnectionRequest(BaseModel):
    """Test either one specific connector or all 6 connectors for a project."""

    connector_name: ConnectorName | None = None


class TestConnectionResponse(BaseModel):
    """Health check outcomes returned to Project Settings UI."""

    project_id: str
    project_slug: str
    results: list[HealthCheckResult] = Field(default_factory=list)
    all_ok: bool = True


class SharedGoogleOAuthStatus(BaseModel):
    """Non-secret status of local shared Google OAuth credentials (synced with ga4-gsc-mcp)."""

    ready: bool = False
    state: Literal["ok", "warn", "expired", "missing", "error"] = "missing"
    label: str = ""
    credentials_dir: str = ""
    has_client_secret: bool = False
    has_token: bool = False
    has_refresh_token: bool = False
    granted_scopes: list[str] = Field(default_factory=list)
    expiry_date: str | None = None
    is_access_token_expired: bool | None = None
    refresh_token_expires_at: str | None = None
    refresh_token_expires_in_sec: int | None = None
    bridge_url: str = "http://127.0.0.1:43891"
    reauth_url: str = "http://127.0.0.1:43891/auth/start"
    error: str | None = None


class SharedGSCSiteItem(BaseModel):
    site_url: str
    permission_level: str = ""


class SharedGA4PropertyItem(BaseModel):
    property_id: str
    display_name: str
    account_name: str = ""


class SharedGoogleOAuthResourcesResponse(BaseModel):
    """Status + live list of GSC sites & GA4 properties accessible via shared OAuth."""

    status: SharedGoogleOAuthStatus
    gsc_sites: list[SharedGSCSiteItem] = Field(default_factory=list)
    ga4_properties: list[SharedGA4PropertyItem] = Field(default_factory=list)
    gsc_error: str | None = None
    ga4_error: str | None = None


class ProjectDeleteResponse(BaseModel):
    """Outcome of Soft Delete (Archive) or Hard Delete."""

    project_id: str
    slug: str
    action: Literal["archived", "deleted"]
    message: str


class ProjectResetRequest(BaseModel):
    confirm_domain: str = Field(min_length=1, max_length=255)


class ProjectResetPreview(BaseModel):
    project_id: str
    slug: str
    domain: str
    keywords: int
    keyword_groups: int
    roadmap_nodes: int
    articles: int
    system_jobs: int
    article_jobs: int
    generated_files: int
    can_reset: bool
    blocked_reason: str | None = None


class ProjectResetResponse(ProjectResetPreview):
    backup_path: str
    deleted_rows: dict[str, int]
    message: str


ResetModuleId = Literal[
    "strategy",
    "content",
    "qa",
    "monitoring",
    "knowledge",
    "media_library",
]


class ModuleResetMetric(BaseModel):
    key: str
    label: str
    count: int


class ModuleResetPreview(BaseModel):
    project_id: str
    slug: str
    domain: str
    module_id: ResetModuleId
    module_badge: str
    title: str
    description: str
    deleted_summary: str
    preserved_summary: str
    metrics: list[ModuleResetMetric] = Field(default_factory=list)
    generated_files: int
    db_rows_impacted: int
    has_data: bool
    can_reset: bool
    blocked_reason: str | None = None


class ProjectModuleResetOverview(BaseModel):
    project_id: str
    slug: str
    domain: str
    modules: list[ModuleResetPreview] = Field(default_factory=list)


class ModuleResetResponse(ModuleResetPreview):
    backup_path: str
    deleted_rows: dict[str, int] = Field(default_factory=dict)
    updated_rows: dict[str, int] = Field(default_factory=dict)
    message: str


# ==============================================================================
# DASHBOARD (GLOBAL AGENT OPS & SINGLE PROJECT SEO PROGRESS)
# ==============================================================================
class GlobalKPIs(BaseModel):
    active_projects_count: int = 0
    archived_projects_count: int = 0
    jobs_running: int = 0
    jobs_awaiting_approval: int = 0
    jobs_awaiting_media: int = 0
    jobs_media_approved: int = 0
    jobs_cms_draft: int = 0
    jobs_failed: int = 0
    jobs_deployed: int = 0
    qa_first_pass_rate_pct: float = 0.0
    qa_evaluated_count: int = 0
    monthly_ai_cost_usd: float = 0.0
    monthly_gemini_cost_usd: float = 0.0
    monthly_codex_cost_usd: float = 0.0
    monthly_gemini_tokens: int = 0
    monthly_codex_tokens: int = 0
    today_spend_usd: float = 0.0
    today_ai_tokens: int = 0
    today_budget_limit_usd: float = 10.0


class AICostDailyPoint(BaseModel):
    date: str
    gemini_usd: float = 0.0
    codex_usd: float = 0.0
    gemini_tokens: int = 0
    codex_tokens: int = 0
    total_usd: float = 0.0


class ProjectQuickSummary(BaseModel):
    project_id: str
    slug: str
    name: str
    domain: str
    status: str
    clicks_28d: int = 0
    impressions_28d: int = 0
    clicks_change_pct: float = 0.0
    topical_map_done: int = 0
    topical_map_total: int = 0
    topical_map_pct: float = 0.0
    pending_approvals: int = 0
    critical_tech_issues: int = 0
    tech_health_score: int | None = None
    tech_health_status: Literal["MEASURED", "NOT_SCANNED", "PARTIAL", "BLOCKED", "INSUFFICIENT_DATA"] = "NOT_SCANNED"
    tech_audit_date: str | None = None
    today_spend_usd: float = 0.0
    daily_budget_usd: float = 10.0


class GlobalDashboardResponse(BaseModel):
    kpis: GlobalKPIs
    ai_cost_30d: list[AICostDailyPoint] = Field(default_factory=list)
    projects: list[ProjectQuickSummary] = Field(default_factory=list)


class ProjectKPIs(BaseModel):
    clicks_current: int = 0
    clicks_prev: int = 0
    clicks_change_pct: float = 0.0
    impressions_current: int = 0
    impressions_prev: int = 0
    impressions_change_pct: float = 0.0
    avg_position: float = 0.0
    avg_position_prev: float | None = None
    avg_ctr_pct: float = 0.0
    avg_ctr_prev_pct: float | None = None
    # GA4 KPIs
    ga4_total_sessions: int = 0
    ga4_total_sessions_prev: int = 0
    ga4_total_change_pct: float | None = None
    ga4_organic_sessions: int = 0
    ga4_organic_sessions_prev: int = 0
    ga4_organic_change_pct: float | None = None
    ga4_organic_share_pct: float = 0.0
    ga4_engagement_rate_pct: float = 0.0
    ga4_key_events: float = 0.0
    ga4_organic_key_events: float = 0.0
    ga4_ai_sessions: int = 0
    # Topical map & tech health
    topical_map_done: int = 0
    topical_map_total: int = 0
    topical_map_pct: float = 0.0
    tech_health_score: int | None = None
    tech_health_status: Literal["MEASURED", "NOT_SCANNED", "PARTIAL", "BLOCKED", "INSUFFICIENT_DATA"] = "NOT_SCANNED"
    tech_audit_date: str | None = None
    content_decay_count: int = 0
    critical_drop_count: int = 0
    quick_win_count: int = 0
    cannibalization_count: int = 0
    pending_approvals_count: int = 0
    jobs_awaiting_media_count: int = 0
    jobs_media_approved_count: int = 0
    jobs_cms_draft_count: int = 0
    today_spend_usd: float = 0.0
    daily_budget_limit_usd: float = 10.0


class GSCTrendPoint(BaseModel):
    date: str
    clicks: int = 0
    impressions: int = 0
    avg_position: float = 0.0
    ctr_pct: float = 0.0


class GA4DailyPoint(BaseModel):
    date: str
    total_sessions: int = 0
    organic_sessions: int = 0
    paid_sessions: int = 0
    direct_sessions: int = 0
    ai_sessions: int = 0
    other_sessions: int = 0
    engaged_sessions: int = 0
    key_events: float = 0.0


class GA4ChannelPoint(BaseModel):
    channel: str
    sessions: int = 0
    engaged_sessions: int = 0
    engagement_rate_pct: float = 0.0
    key_events: float = 0.0
    share_pct: float = 0.0


class RankingBucketPoint(BaseModel):
    bucket: str
    label: str
    query_count: int = 0
    clicks: int = 0
    impressions: int = 0


class DeviceBreakdownPoint(BaseModel):
    device: str
    label: str
    clicks: int = 0
    impressions: int = 0
    ctr_pct: float = 0.0
    avg_position: float = 0.0
    share_pct: float = 0.0


class TopQueryItem(BaseModel):
    query: str
    clicks: int = 0
    impressions: int = 0
    ctr_pct: float = 0.0
    position: float = 0.0


class TopPageItem(BaseModel):
    url: str
    clicks: int = 0
    impressions: int = 0
    ctr_pct: float = 0.0
    position: float = 0.0
    clicks_change_pct: float | None = None
    ga4_sessions: int | None = None
    ga4_conversions: float | None = None
    flag: str | None = None


class TechPillarPoint(BaseModel):
    id: str
    name: str
    short_name: str
    score: int = 0
    status: str = "UNKNOWN"
    pass_count: int = 0
    fail_count: int = 0
    critical_count: int = 0


class PipelineStagePoint(BaseModel):
    stage: str
    label: str
    count: int = 0


class DashboardDataSources(BaseModel):
    gsc_source: Literal["live_api", "snapshot", "none"] = "none"
    ga4_source: Literal["live_api", "snapshot", "none"] = "none"
    wordpress_source: Literal["live_api", "auth_required", "none"] = "none"
    has_tech_audit: bool = False
    has_topical_map: bool = False
    has_wordpress: bool = False
    gsc_start_date: str | None = None
    gsc_end_date: str | None = None
    ga4_start_date: str | None = None
    ga4_end_date: str | None = None
    total_ranked_queries: int = 0
    total_ranked_pages: int = 0


class ContentActivityCounts(BaseModel):
    today: int = 0
    yesterday: int = 0
    last_7d: int = 0
    last_28d: int = 0


class ContentActivityItem(BaseModel):
    id: int
    title: str
    url: str
    content_type: Literal["post", "page"] = "post"
    published_at: str = ""
    published_date: str = ""
    modified_at: str = ""
    modified_date: str = ""
    bucket: Literal["today", "yesterday", "7d", "28d"] = "28d"


class ContentActivityDailyPoint(BaseModel):
    date: str
    published_posts: int = 0
    published_pages: int = 0
    edited_posts: int = 0
    edited_pages: int = 0


class ProjectContentActivity(BaseModel):
    source: Literal["wordpress_api", "auth_required", "not_configured", "error"] = "not_configured"
    error_detail: str | None = None
    timezone_label: str = ""
    reference_date: str = ""
    published_posts: ContentActivityCounts = Field(default_factory=ContentActivityCounts)
    published_pages: ContentActivityCounts = Field(default_factory=ContentActivityCounts)
    edited_posts: ContentActivityCounts = Field(default_factory=ContentActivityCounts)
    edited_pages: ContentActivityCounts = Field(default_factory=ContentActivityCounts)
    edited_total: ContentActivityCounts = Field(default_factory=ContentActivityCounts)
    daily_trend_28d: list[ContentActivityDailyPoint] = Field(default_factory=list)
    recent_published: list[ContentActivityItem] = Field(default_factory=list)
    recent_edited: list[ContentActivityItem] = Field(default_factory=list)
    is_truncated: bool = False


class ClusterProgressPoint(BaseModel):
    cluster_id: str
    cluster_name: str
    section: str = "CORE"
    completed: int = 0
    in_progress: int = 0
    planned: int = 0
    total: int = 0
    completion_pct: float = 0.0


class ChangeLogROIItem(BaseModel):
    entry_id: str
    url: str
    action_type: str
    deployed_date: str
    baseline_clicks_28d: int = 0
    baseline_pos_28d: float | None = None
    latest_milestone: str | None = None
    current_clicks_28d: int | None = None
    current_pos_28d: float | None = None
    clicks_change_pct: float | None = None
    verdict: str = "PENDING"
    notes: str = ""


class ProjectDashboardResponse(BaseModel):
    project: ProjectRead
    range: Literal["7d", "28d", "90d"] = "28d"
    kpis: ProjectKPIs
    data_sources: DashboardDataSources = Field(default_factory=DashboardDataSources)
    gsc_trend: list[GSCTrendPoint] = Field(default_factory=list)
    ga4_daily_trend: list[GA4DailyPoint] = Field(default_factory=list)
    ga4_channel_mix: list[GA4ChannelPoint] = Field(default_factory=list)
    gsc_position_buckets: list[RankingBucketPoint] = Field(default_factory=list)
    gsc_devices: list[DeviceBreakdownPoint] = Field(default_factory=list)
    top_queries: list[TopQueryItem] = Field(default_factory=list)
    quick_win_queries: list[TopQueryItem] = Field(default_factory=list)
    top_pages: list[TopPageItem] = Field(default_factory=list)
    tech_health_pillars: list[TechPillarPoint] = Field(default_factory=list)
    url_health_flags: dict[str, int] = Field(default_factory=dict)
    content_pipeline: list[PipelineStagePoint] = Field(default_factory=list)
    content_activity: ProjectContentActivity = Field(default_factory=ProjectContentActivity)
    cluster_progress: list[ClusterProgressPoint] = Field(default_factory=list)
    changelog_roi: list[ChangeLogROIItem] = Field(default_factory=list)


# ==============================================================================
# STRATEGY & TOPICAL MAP
# ==============================================================================
class UrlHealthInfo(BaseModel):
    http_status: int | None = None
    initial_http_status: int | None = None
    health_status: str = "UNKNOWN"
    final_url: str | None = None
    is_redirect: bool = False
    in_sitemap: bool = True


from src.models.strategy_alignment import URLCoverageArtifact


class URLClassificationRequest(BaseModel):
    url: str
    cluster_id: str


class TopicalMapResponse(BaseModel):
    project_id: str
    project_slug: str
    domain: str
    has_draft: bool = False
    has_master_keywords: bool = False
    has_keyword_groups: bool = False
    has_roadmap: bool = False
    checkpoint_1_approved: bool = False
    checkpoint_2_approved: bool = False
    draft: TopicalMapDraft | None = None
    master_keywords: MasterKeywordsArtifact | None = None
    keyword_groups: KeywordGroupsArtifact | None = None
    roadmap: RoadmapArtifact | None = None
    node_job_statuses: dict[str, dict[str, Any]] = Field(default_factory=dict)
    url_health_map: dict[str, UrlHealthInfo] = Field(default_factory=dict)
    url_coverage: URLCoverageArtifact | None = None


class ProjectKeywordsResponse(BaseModel):
    project_id: str
    project_slug: str
    domain: str
    seed_keywords: list[str] = Field(default_factory=list)
    master_keywords: MasterKeywordsArtifact | None = None
    keyword_groups: KeywordGroupsArtifact | None = None


class StrategyRunRequest(BaseModel):
    from_stage: int = Field(default=1, ge=1, le=6)
    to_stage: int = Field(default=6, ge=1, le=6)
    auto_continue: bool = True
    pause_after_stage3: bool = False
    run_async: bool = False


class StrategyRunResponse(BaseModel):
    project_id: str
    project_slug: str
    job_id: str
    status: str
    executed_stages: list[int] = Field(default_factory=list)
    paused_at_checkpoint: str | None = None
    message: str


class StrategyStageProgressItem(BaseModel):
    stage: int
    name: str
    status: Literal["pending", "running", "completed", "failed", "skipped"] = "pending"
    detail: str = ""
    error: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    duration_sec: float | None = None
    artifact_exists: bool = False


class StrategyLogEntry(BaseModel):
    time: str
    stage: int | None = None
    level: Literal["info", "success", "warning", "error"] = "info"
    message: str


class StrategyStatusResponse(BaseModel):
    project_id: str
    project_slug: str
    has_run: bool = False
    is_running: bool = False
    job_id: str | None = None
    status: str = "idle"
    from_stage: int = 1
    to_stage: int = 6
    current_stage: int | None = None
    failed_stage: int | None = None
    completed_stages: list[int] = Field(default_factory=list)
    paused_at_checkpoint: str | None = None
    current_message: str = ""
    error_message: str | None = None
    progress_pct: int = 0
    started_at: datetime | None = None
    updated_at: datetime | None = None
    completed_at: datetime | None = None
    next_suggested_stage: int = 1
    existing_artifacts: dict[str, bool] = Field(default_factory=dict)
    stages: list[StrategyStageProgressItem] = Field(default_factory=list)
    logs: list[StrategyLogEntry] = Field(default_factory=list)


class CheckpointApproveResponse(BaseModel):
    project_id: str
    checkpoint: Literal["checkpoint_1", "checkpoint_2"]
    approved: bool = True
    message: str


class TopicalMapDraftUpdateRequest(BaseModel):
    """Update Checkpoint 1 (`02_topical_map_draft.json`) directly from Web Dashboard."""

    central_entity: str = Field(..., min_length=1)
    central_search_intent: str = Field(..., min_length=1)
    clusters: list[TopicalCluster] = Field(default_factory=list)
    reset_approval: bool = True


class RoadmapNodeUpdateRequest(BaseModel):
    """Patch a single RoadmapNode inside Checkpoint 2 (`06_roadmap_and_links.json`)."""

    cluster_id: str | None = None
    role: NodeRole | None = None
    section: SectionType | None = None
    is_zero_volume_authority: bool | None = None
    main_keyword: str | None = None
    secondary_keywords: list[str] | None = None
    search_intent: SearchIntent | None = None
    page_type: PageType | None = None
    target_url: str | None = None
    action_tag: ActionTag | None = None
    cannibal_urls: list[str] | None = None
    priority_score: float | None = Field(default=None, ge=0.0, le=100.0)
    sprint_week: int | None = Field(default=None, ge=1, le=520)
    clear_sprint_week: bool = False


# ==============================================================================
# APPROVAL QUEUE (HUMAN-IN-THE-LOOP SPLIT VIEW)
# ==============================================================================
class ApprovalQueueItem(BaseModel):
    job: OrchestratorJobRecord
    seo_title: str = ""
    main_keyword: str = ""
    action_tag: str = "NEW"
    word_count: int = 0
    placeholder_count: int = 0
    hard_error_count: int = 0
    hallucination_count: int = 0
    unverified_claim_count: int = 0
    media_total_count: int = 0
    media_ready_count: int = 0
    media_missing_ai_count: int = 0
    media_hero_ready: bool = False
    media_min_ready: bool = False
    release_readiness: str = "PUBLISH_READY"
    pass_scope: str = "PUBLISH_READY"
    requires_same_provider_confirm: bool = False
    qa_scores: dict[str, float] = Field(default_factory=dict)
    summary_for_human: str = ""


class ExtractedLinkItem(BaseModel):
    href: str
    anchor_text: str = ""
    in_heading: bool = False
    valid: bool = True
    reason: str = ""


class ApprovalDetailResponse(BaseModel):
    job: OrchestratorJobRecord
    qa_report: QACheckResult | None = None
    payload: FinalArticlePayload | None = None
    fact_sheet: FactSheet | None = None
    content_brief: ContentBrief | None = None
    approvals: list[ApprovalRecord] = Field(default_factory=list)
    diff_old_text: str = ""
    diff_new_text: str = ""
    diff_unified: str = ""
    diff_source: Literal[
        "cms_live_backup",
        "scraped_full_markdown",
        "raw_draft",
        "summary_fallback",
        "none",
    ] = "none"
    sandboxed_preview_srcdoc: str = ""
    internal_links: list[ExtractedLinkItem] = Field(default_factory=list)
    placeholders: list[str] = Field(default_factory=list)
    serp_preview: dict[str, str] = Field(default_factory=dict)


class ApproveContentRequest(BaseModel):
    confirm_same_provider_qa: bool = False
    actor: str = "web_dashboard"
    notes: str = ""


class ReopenContentRequest(BaseModel):
    actor: str = "web_dashboard"
    notes: str = ""


class ApproveMediaRequest(BaseModel):
    allow_missing_real_photos: bool = False
    actor: str = "web_dashboard"
    notes: str = ""


class RunInternalLinksResponse(BaseModel):
    job_id: str
    inserted_count: int = 0
    stats: dict[str, Any] = Field(default_factory=dict)
    extracted_links: list[ExtractedLinkItem] = Field(default_factory=list)


class RunOptionalQAResponse(BaseModel):
    job: OrchestratorJobRecord
    qa_report: QACheckResult


class ApproveJobRequest(BaseModel):
    mode: CMSPublishMode = "draft"
    confirm_live_publish: bool = False
    confirm_same_provider_qa: bool = False
    verify_public_readback: bool = False
    actor: str = "web_dashboard"
    notes: str = ""


class VerifyLivePublicationRequest(BaseModel):
    verify_http: bool = True


class UpdateApprovalContentRequest(BaseModel):
    """Inline Dashboard editor request to fill `[CẦN BỔ SUNG]` tags and re-verify Stage 19 QA (`F01`)."""

    markdown_content: str | None = None
    placeholder_replacements: dict[str, str] = Field(default_factory=dict)
    seo_title: str | None = None
    meta_description: str | None = None
    notes: str = ""


class ReviseJobRequest(BaseModel):
    notes: list[str] = Field(..., min_length=1)
    actor: str = "web_dashboard"
    rerun: bool = True
    run_async: bool = True


class RejectJobRequest(BaseModel):
    reason: str = ""
    actor: str = "web_dashboard"


class ReviseJobResponse(BaseModel):
    result: ApprovalActionResult
    qa_report: QACheckResult | None = None
    background_started: bool = False


class GenerateArticleMediaRequest(BaseModel):
    asset_ids: list[str] | None = None
    include_real_photo_placeholder: bool = False
    force_regenerate: bool = False
    provider: Literal["gemini_imagen", "openai_dalle"] | None = None
    model: str | None = None
    prompt_override: str | None = None
    reference_image_ids: dict[str, list[str]] = Field(default_factory=dict)
    thumbnail_text: str | None = Field(default=None, max_length=200)


class MediaGenerationItemResult(BaseModel):
    asset_id: str
    seo_filename: str
    status: Literal["generated", "skipped", "error"]
    provider_used: str | None = None
    model_used: str | None = None
    local_path: str | None = None
    file_size_kb: float | None = None
    error: str | None = None


class GenerateArticleMediaResponse(BaseModel):
    job_id: str
    generated_count: int = 0
    skipped_count: int = 0
    error_count: int = 0
    results: list[MediaGenerationItemResult] = Field(default_factory=list)
    media_assets: list[MediaAsset] = Field(default_factory=list)


class UploadArticleMediaResponse(BaseModel):
    job_id: str
    asset: MediaAsset
    file_size_kb: float = 0.0
    media_assets: list[MediaAsset] = Field(default_factory=list)


# ==============================================================================
# MONITORING (MODULE 3 READ-ONLY)
# ==============================================================================
class MonitoringLatestResponse(BaseModel):
    project_id: str
    project_slug: str
    domain: str
    has_data: bool = False
    tech_health_score: int | None = None
    tech_health_status: Literal["MEASURED", "NOT_SCANNED", "PARTIAL", "BLOCKED", "INSUFFICIENT_DATA"] = "NOT_SCANNED"
    perf_snapshot: PerformanceSnapshotArtifact | None = None
    tech_audit: TechAuditArtifact | None = None
    change_log: ChangeLogStore | None = None
    competitor_diffs: list[CompetitorDiff] = Field(default_factory=list)
    tickets_artifact: ActionTicketsArtifact | None = None
    weekly_report_markdown: str = ""
    weekly_report_date: str | None = None


class MonitoringRunRequest(BaseModel):
    compare_mode: Literal["prev", "yoy"] = "prev"
    with_cwv: bool = True
    include_ga4: bool = True
    send_notifications: bool = False
    run_async: bool = False


class MonitoringRunResponse(BaseModel):
    project_id: str
    project_slug: str
    job_id: str
    status: str
    run_date: str
    message: str


# ==============================================================================
# DUAL-AI CONFIG (STRICTLY GEMINI | CODEX)
# ==============================================================================
class AITaskUpdateItem(BaseModel):
    """Single task update payload enforcing Strict Dual-AI Policy (`gemini` | `codex`)."""

    model_config = ConfigDict(extra="forbid")

    provider: AIProviderName
    model: str = Field(..., min_length=1)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    note: str | None = None

    @field_validator("provider", mode="before")
    @classmethod
    def enforce_dual_ai_only(cls, value: Any) -> str:
        if not isinstance(value, str) or value.strip().lower() not in ALLOWED_AI_PROVIDERS:
            raise ValueError(
                f"Unsupported AI provider '{value}'. Strict Dual-AI Policy allows ONLY {ALLOWED_AI_PROVIDERS}."
            )
        return value.strip().lower()


class AIProviderCredentialStatus(BaseModel):
    provider: AIProviderName
    auth_mode: Literal["api_key", "antigravity", "chatgpt"] = "api_key"
    configured: bool = False
    source: Literal["saved", "env", "account", "none"] = "none"
    api_key_masked: str = ""
    base_url: str = ""
    default_model: str = ""
    account_connected: bool = False
    account_label: str = ""
    account_quota: str = ""
    cli_available: bool = False
    cli_path: str = ""


class AICredentialsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gemini_api_key: str | None = None
    codex_api_key: str | None = None
    codex_base_url: str | None = None
    gemini_auth_mode: Literal["api_key", "antigravity"] | None = None
    codex_auth_mode: Literal["api_key", "chatgpt"] | None = None
    antigravity_cli_path: str | None = None
    codex_cli_path: str | None = None
    sync_recommended_models: bool = False
    clear_gemini_key: bool = False
    clear_codex_key: bool = False
    clear_codex_base_url: bool = False


class AICliLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: AIProviderName


class AICliLoginResponse(BaseModel):
    provider: AIProviderName
    started: bool = False
    command: str = ""
    message: str = ""


class AITestConnectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: AIProviderName | None = None


class AITestConnectionResponse(BaseModel):
    results: list[HealthCheckResult] = Field(default_factory=list)
    all_ok: bool = False


class AIProviderModelsUpdate(BaseModel):
    """Update default/fast/embedding fallback models for an allowed AI provider."""

    model_config = ConfigDict(extra="forbid")

    default_model: str | None = Field(default=None, min_length=1)
    fast_model: str | None = Field(default=None, min_length=1)
    embedding_model: str | None = Field(default=None, min_length=1)


class AIDiscoverModelsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: AIProviderName | None = None


class AIProviderDiscoveredModels(BaseModel):
    provider: AIProviderName
    chat: list[str] = Field(default_factory=list)
    embedding: list[str] = Field(default_factory=list)
    image: list[str] = Field(default_factory=list)
    source: Literal["live", "curated"] = "curated"
    error: str | None = None


class AIDiscoverModelsResponse(BaseModel):
    providers: dict[str, AIProviderDiscoveredModels] = Field(default_factory=dict)
    available_models: dict[str, list[str]] = Field(default_factory=dict)
    available_embedding_models: dict[str, list[str]] = Field(default_factory=dict)
    available_image_models: dict[str, list[str]] = Field(default_factory=dict)


class ImageGenerationUpdateRequest(BaseModel):
    """Update Stage 11 & Approval-time image generation settings."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["placeholder", "generate"] | None = None
    provider: Literal["gemini_imagen", "openai_dalle"] | None = None
    gemini_model: str | None = Field(default=None, min_length=1)
    openai_model: str | None = Field(default=None, min_length=1)
    fallback_enabled: bool | None = None
    max_width: int | None = Field(default=None, ge=400, le=2400)
    quality: int | None = Field(default=None, ge=50, le=95)


class AIConfigResponse(BaseModel):
    default_mode: AIExecutionMode
    default_fallback_enabled: bool
    max_daily_usd_budget: float
    providers: dict[str, ProviderSettings]
    provider_status: dict[str, AIProviderCredentialStatus] = Field(default_factory=dict)
    tasks: dict[str, AITaskConfig]
    image_generation: ImageGenerationConfig = Field(default_factory=ImageGenerationConfig)
    available_image_models: dict[str, list[str]] = Field(default_factory=dict)
    available_models: dict[str, list[str]]
    available_embedding_models: dict[str, list[str]] = Field(default_factory=dict)
    live_models_source: dict[str, Literal["live", "curated"]] = Field(default_factory=dict)
    live_image_models_source: dict[str, Literal["live", "curated"]] = Field(default_factory=dict)
    project_id: str | None = None
    project_overrides: dict[str, dict[str, Any]] = Field(default_factory=dict)


class AIConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_fallback_enabled: bool | None = None
    max_daily_usd_budget: float | None = Field(default=None, gt=0.0, le=10000.0)
    project_id: str | None = None
    providers: dict[str, AIProviderModelsUpdate] | None = None
    tasks: dict[str, AITaskUpdateItem] = Field(default_factory=dict)
    image_generation: ImageGenerationUpdateRequest | None = None

    @field_validator("providers", mode="before")
    @classmethod
    def enforce_dual_ai_providers_dict(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, dict):
            return value
        normalized: dict[str, Any] = {}
        for k, v in value.items():
            key = str(k).strip().lower()
            if key not in ALLOWED_AI_PROVIDERS:
                raise ValueError(
                    f"Unsupported AI provider '{k}'. Strict Dual-AI Policy allows ONLY {ALLOWED_AI_PROVIDERS}."
                )
            normalized[key] = v
        return normalized


# ==============================================================================
# ORCHESTRATOR JOBS & REALTIME MONITOR
# ==============================================================================
class CreateJobItemRequest(BaseModel):
    action_tag: Literal["NEW", "REFRESH", "MERGE", "NEW_COMPETITOR_GAP"] = "NEW"
    node_id: str | None = None
    ticket_id: str | None = None
    target_url: str | None = None
    slug: str | None = None
    main_keyword: str | None = None
    cannibal_urls: list[str] = Field(default_factory=list)
    cluster_id: str | None = None
    differentiation_reason: str = ""


class CreateJobsRequest(BaseModel):
    project_id: str
    items: list[CreateJobItemRequest] = Field(default_factory=list)
    node_ids: list[str] = Field(default_factory=list)
    sprint_week: int | None = None
    from_latest_tickets: bool = False
    auto_process: bool = True
    run_async: bool = True


class CreateJobsResponse(BaseModel):
    project_id: str
    project_slug: str
    created_jobs: list[OrchestratorJobRecord] = Field(default_factory=list)
    skipped_duplicates: list[dict[str, Any]] = Field(default_factory=list)
    tech_tickets_notified: list[dict[str, Any]] = Field(default_factory=list)
    background_started: bool = False


class JobAuditEntry(BaseModel):
    id: str
    actor: str
    action: str
    target_type: str
    target_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class JobListResponse(BaseModel):
    jobs: list[OrchestratorJobRecord] = Field(default_factory=list)
    system_jobs: list[JobRecord] = Field(default_factory=list)
    total: int = 0
    status_counts: dict[str, int] = Field(default_factory=dict)


class JobDetailResponse(BaseModel):
    job: OrchestratorJobRecord
    qa_report: QACheckResult | None = None
    audit_logs: list[JobAuditEntry] = Field(default_factory=list)
    approvals: list[ApprovalRecord] = Field(default_factory=list)


class RewriteJobFromScratchRequest(BaseModel):
    auto_start: bool = True
    run_async: bool = True
    reason: str = ""


class ReturnJobToStrategyRequest(BaseModel):
    reason: str = ""


class JobRecoveryResponse(BaseModel):
    action: Literal["rewrite_from_scratch", "return_to_strategy"]
    old_job: OrchestratorJobRecord
    new_job: OrchestratorJobRecord | None = None
    resolved_node_id: str | None = None
    in_roadmap: bool = False
    backup_path: str | None = None
    background_started: bool = False
    message: str
