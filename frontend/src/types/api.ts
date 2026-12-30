/** TypeScript contracts mirroring Backend FastAPI Pydantic v2 schemas (Module 5). */

export type AIProviderName = "gemini" | "codex";
export type ConnectorName =
  | "dataforseo"
  | "gsc"
  | "ga4"
  | "wordpress"
  | "scraper_psi"
  | "notify";
export type ConnectorMode = "direct_api" | "mcp";
export type GoogleAuthType = "service_account" | "shared_oauth";
export type ProjectStatus = "active" | "archived";

export type OrchestratorJobStatus =
  | "QUEUED"
  | "BRIEFING"
  | "BRIEF_READY"
  | "DRAFTING"
  | "QA_CHECKING"
  | "REVISION_REQUIRED"
  | "AWAITING_APPROVAL"
  | "AWAITING_MEDIA"
  | "MEDIA_APPROVED"
  | "APPROVED"
  | "PUSHING_CMS"
  | "CMS_DRAFT_PUSHED"
  | "DEPLOYED_MONITORING"
  | "REJECTED"
  | "FAILED_NEEDS_HUMAN";

export interface HealthCheckResult {
  component: string;
  category: "ai_provider" | "connector";
  mode: string;
  status: "OK" | "ERROR" | "WARN";
  detail: string;
  latency_ms: number;
  project_slug?: string | null;
}

export interface ProjectRead {
  id: string;
  slug: string;
  name: string;
  domain: string;
  language: string;
  country_code: string;
  location_code: number;
  status: ProjectStatus;
  daily_budget_usd: number;
  workspace_path: string;
  created_at: string;
  updated_at: string;
}

export interface ProjectListItem extends ProjectRead {
  daily_spend_usd: number;
  daily_ai_tokens: number;
  daily_budget_limit_usd: number;
  pending_approvals_count: number;
  connectors_ok: boolean;
  knowledge_base_count: number;
}

export interface SourceContext {
  project_id: string;
  project_slug: string;
  business_name: string;
  domain: string;
  language: string;
  country_code: string;
  location_code: number;
  business_description: string;
  core_products_services: string[];
  target_audience: string;
  usp_and_proofs: string[];
  negative_scope: string[];
  competitor_domains: string[];
  knowledge_base_paths: string[];
}

export interface BrandVoiceConfig {
  project_slug: string;
  tone_of_voice: string;
  pronoun_rules: string;
  forbidden_phrases: string[];
  formatting_rules: string[];
  default_cta_block: string;
  writing_instructions?: string;
  target_word_count_range?: [number, number] | null;
  min_external_sources?: number;
  reference_source_urls?: string[];
  authority_source_domains?: string[];
  require_default_cta?: boolean;
  require_key_takeaways?: boolean;
}

export interface ProjectConnectorRead {
  project_id: string;
  connector_name: ConnectorName;
  mode: ConnectorMode;
  config: Record<string, unknown>;
  credentials_masked: Record<string, string>;
  allow_auto_publish: boolean;
  updated_at: string;
}

export interface KnowledgeBaseFileItem {
  filename: string;
  size_bytes: number;
  extension: string;
  updated_at: string;
}

export interface ProjectDetailResponse {
  project: ProjectRead;
  source_context: SourceContext;
  brand_voice: BrandVoiceConfig;
  connectors: ProjectConnectorRead[];
  knowledge_base_files: KnowledgeBaseFileItem[];
  daily_spend_usd: number;
  daily_budget_limit_usd: number;
}

export interface TestConnectionResponse {
  project_id: string;
  project_slug: string;
  results: HealthCheckResult[];
  all_ok: boolean;
}

export interface SharedGoogleOAuthStatus {
  ready: boolean;
  state: "ok" | "warn" | "expired" | "missing" | "error";
  label: string;
  credentials_dir: string;
  has_client_secret: boolean;
  has_token: boolean;
  has_refresh_token: boolean;
  granted_scopes: string[];
  expiry_date: string | null;
  is_access_token_expired: boolean | null;
  refresh_token_expires_at: string | null;
  refresh_token_expires_in_sec: number | null;
  bridge_url: string;
  reauth_url: string;
  error: string | null;
}

export interface SharedGSCSiteItem {
  site_url: string;
  permission_level: string;
}

export interface SharedGA4PropertyItem {
  property_id: string;
  display_name: string;
  account_name: string;
}

export interface SharedGoogleOAuthResourcesResponse {
  status: SharedGoogleOAuthStatus;
  gsc_sites: SharedGSCSiteItem[];
  ga4_properties: SharedGA4PropertyItem[];
  gsc_error: string | null;
  ga4_error: string | null;
}

// --- DASHBOARD ---
export interface GlobalKPIs {
  active_projects_count: number;
  archived_projects_count: number;
  jobs_running: number;
  jobs_awaiting_approval: number;
  jobs_awaiting_media?: number;
  jobs_media_approved?: number;
  jobs_cms_draft?: number;
  jobs_failed: number;
  jobs_deployed: number;
  qa_first_pass_rate_pct: number;
  qa_evaluated_count: number;
  monthly_ai_cost_usd: number;
  monthly_gemini_cost_usd: number;
  monthly_codex_cost_usd: number;
  monthly_gemini_tokens: number;
  monthly_codex_tokens: number;
  today_spend_usd: number;
  today_ai_tokens: number;
  today_budget_limit_usd: number;
}

export interface AICostDailyPoint {
  date: string;
  gemini_usd: number;
  codex_usd: number;
  gemini_tokens: number;
  codex_tokens: number;
  total_usd: number;
}

export interface ProjectQuickSummary {
  project_id: string;
  slug: string;
  name: string;
  domain: string;
  status: string;
  clicks_28d: number;
  impressions_28d: number;
  clicks_change_pct: number;
  topical_map_done: number;
  topical_map_total: number;
  topical_map_pct: number;
  pending_approvals: number;
  critical_tech_issues: number;
  tech_health_score: number | null;
  tech_health_status?: "MEASURED" | "NOT_SCANNED" | "PARTIAL" | "BLOCKED" | "INSUFFICIENT_DATA";
  tech_audit_date?: string | null;
  today_spend_usd: number;
  daily_budget_usd: number;
}

export interface GlobalDashboardResponse {
  kpis: GlobalKPIs;
  ai_cost_30d: AICostDailyPoint[];
  projects: ProjectQuickSummary[];
}

export interface ProjectKPIs {
  clicks_current: number;
  clicks_prev: number;
  clicks_change_pct: number;
  impressions_current: number;
  impressions_prev: number;
  impressions_change_pct: number;
  avg_position: number;
  avg_position_prev?: number | null;
  avg_ctr_pct: number;
  avg_ctr_prev_pct?: number | null;
  ga4_total_sessions?: number;
  ga4_total_sessions_prev?: number;
  ga4_total_change_pct?: number | null;
  ga4_organic_sessions?: number;
  ga4_organic_sessions_prev?: number;
  ga4_organic_change_pct?: number | null;
  ga4_organic_share_pct?: number;
  ga4_engagement_rate_pct?: number;
  ga4_key_events?: number;
  ga4_organic_key_events?: number;
  ga4_ai_sessions?: number;
  topical_map_done: number;
  topical_map_total: number;
  topical_map_pct: number;
  tech_health_score: number | null;
  tech_health_status?: "MEASURED" | "NOT_SCANNED" | "PARTIAL" | "BLOCKED" | "INSUFFICIENT_DATA";
  tech_audit_date?: string | null;
  content_decay_count: number;
  critical_drop_count: number;
  quick_win_count?: number;
  cannibalization_count?: number;
  pending_approvals_count: number;
  jobs_awaiting_media_count?: number;
  jobs_media_approved_count?: number;
  jobs_cms_draft_count?: number;
  today_spend_usd: number;
  daily_budget_limit_usd: number;
}

export interface GSCTrendPoint {
  date: string;
  clicks: number;
  impressions: number;
  avg_position: number;
  ctr_pct: number;
}

export interface GA4DailyPoint {
  date: string;
  total_sessions: number;
  organic_sessions: number;
  paid_sessions: number;
  direct_sessions: number;
  ai_sessions: number;
  other_sessions: number;
  engaged_sessions: number;
  key_events: number;
}

export interface GA4ChannelPoint {
  channel: string;
  sessions: number;
  engaged_sessions: number;
  engagement_rate_pct: number;
  key_events: number;
  share_pct: number;
}

export interface RankingBucketPoint {
  bucket: string;
  label: string;
  query_count: number;
  clicks: number;
  impressions: number;
}

export interface DeviceBreakdownPoint {
  device: string;
  label: string;
  clicks: number;
  impressions: number;
  ctr_pct: number;
  avg_position: number;
  share_pct: number;
}

export interface TopQueryItem {
  query: string;
  clicks: number;
  impressions: number;
  ctr_pct: number;
  position: number;
}

export interface TopPageItem {
  url: string;
  clicks: number;
  impressions: number;
  ctr_pct: number;
  position: number;
  clicks_change_pct: number | null;
  ga4_sessions: number | null;
  ga4_conversions: number | null;
  flag: string | null;
}

export interface TechPillarPoint {
  id: string;
  name: string;
  short_name: string;
  score: number;
  status: string;
  pass_count: number;
  fail_count: number;
  critical_count: number;
}

export interface PipelineStagePoint {
  stage: string;
  label: string;
  count: number;
}

export interface DashboardDataSources {
  gsc_source: "live_api" | "snapshot" | "none";
  ga4_source: "live_api" | "snapshot" | "none";
  wordpress_source?: "live_api" | "auth_required" | "none";
  has_tech_audit: boolean;
  has_topical_map: boolean;
  has_wordpress: boolean;
  gsc_start_date: string | null;
  gsc_end_date: string | null;
  ga4_start_date: string | null;
  ga4_end_date: string | null;
  total_ranked_queries: number;
  total_ranked_pages: number;
}

export interface ContentActivityCounts {
  today: number;
  yesterday: number;
  last_7d: number;
  last_28d: number;
}

export interface ContentActivityItem {
  id: number;
  title: string;
  url: string;
  content_type: "post" | "page";
  published_at: string;
  published_date: string;
  modified_at: string;
  modified_date: string;
  bucket: "today" | "yesterday" | "7d" | "28d";
}

export interface ContentActivityDailyPoint {
  date: string;
  published_posts: number;
  published_pages: number;
  edited_posts: number;
  edited_pages: number;
}

export interface ProjectContentActivity {
  source: "wordpress_api" | "auth_required" | "not_configured" | "error";
  error_detail: string | null;
  timezone_label: string;
  reference_date: string;
  published_posts: ContentActivityCounts;
  published_pages: ContentActivityCounts;
  edited_posts: ContentActivityCounts;
  edited_pages: ContentActivityCounts;
  edited_total: ContentActivityCounts;
  daily_trend_28d: ContentActivityDailyPoint[];
  recent_published: ContentActivityItem[];
  recent_edited: ContentActivityItem[];
  is_truncated: boolean;
}

export interface ClusterProgressPoint {
  cluster_id: string;
  cluster_name: string;
  section: string;
  completed: number;
  in_progress: number;
  planned: number;
  total: number;
  completion_pct: number;
}

export interface ChangeLogROIItem {
  entry_id: string;
  url: string;
  action_type: string;
  deployed_date: string;
  baseline_clicks_28d: number;
  baseline_pos_28d: number | null;
  latest_milestone: string | null;
  current_clicks_28d: number | null;
  current_pos_28d: number | null;
  clicks_change_pct: number | null;
  verdict: string;
  notes: string;
}

export interface ProjectDashboardResponse {
  project: ProjectRead;
  range: "7d" | "28d" | "90d";
  kpis: ProjectKPIs;
  data_sources?: DashboardDataSources;
  gsc_trend: GSCTrendPoint[];
  ga4_daily_trend?: GA4DailyPoint[];
  ga4_channel_mix?: GA4ChannelPoint[];
  gsc_position_buckets?: RankingBucketPoint[];
  gsc_devices?: DeviceBreakdownPoint[];
  top_queries?: TopQueryItem[];
  quick_win_queries?: TopQueryItem[];
  top_pages?: TopPageItem[];
  tech_health_pillars?: TechPillarPoint[];
  url_health_flags?: Record<string, number>;
  content_pipeline?: PipelineStagePoint[];
  content_activity?: ProjectContentActivity;
  cluster_progress: ClusterProgressPoint[];
  changelog_roi: ChangeLogROIItem[];
}

// --- STRATEGY ---
export interface TopicalCluster {
  cluster_id: string;
  cluster_name: string;
  section: "CORE" | "OUTER";
  pillar_type: string;
  pillar_topic: string;
  seed_keywords: string[];
  planned_subtopics: string[];
}

export interface TopicalMapDraft {
  project_id: string;
  project_slug: string;
  domain: string;
  central_entity: string;
  central_search_intent: string;
  clusters: TopicalCluster[];
  checkpoint_approved: boolean;
  generated_at: string;
}

export interface InternalLinkOut {
  target_node_id: string;
  target_url: string;
  anchor_texts: string[];
  link_type:
    | "PILLAR_TO_SUPPORTING"
    | "SUPPORTING_TO_PILLAR"
    | "LATERAL"
    | "SERVICE_OR_SPECIALTY"
    | "CONTEXTUAL_RELATED";
}

export interface CannibalEvidence {
  url: string;
  title?: string | null;
  h1?: string | null;
  inferred_page_type: string;
  query_impressions: number;
  query_clicks: number;
  query_position: number | null;
  node_cosine: number;
  pair_cosine: number;
  match_source: string;
  verdict: "MERGE_301" | "DIFFERENTIATE" | "CONTENT_GAP" | "IGNORE";
  reason: string;
}

export interface MergeActionItem {
  node_id: string;
  main_keyword: string;
  target_url: string;
  cannibal_urls: string[];
  keyword_gsc_impressions?: number | null;
  keyword_gsc_clicks?: number | null;
  keyword_gsc_position?: number | null;
  cannibal_evidence?: CannibalEvidence[];
}

export interface RoadmapNode {
  node_id: string;
  cluster_id: string;
  role: "PILLAR" | "SUPPORTING";
  section: "CORE" | "OUTER";
  is_zero_volume_authority: boolean;
  keyword_group_id?: string | null;
  main_keyword: string;
  secondary_keywords: string[];
  search_intent: string;
  page_type: string;
  total_search_volume: number;
  measured_market_volume?: number | null;
  demand_metric_type?: string;
  measured_keyword_ratio?: number;
  business_value_weight?: number;
  zero_volume_editorial_rationale?: string | null;
  avg_kd: number | null;
  avg_cpc?: number | null;
  cpc_currency?: string | null;
  gsc_avg_position: number | null;
  gsc_clicks_12m: number;
  keyword_gsc_impressions?: number | null;
  keyword_gsc_clicks?: number | null;
  keyword_gsc_position?: number | null;
  target_url: string;
  action_tag: "NEW" | "REFRESH" | "MERGE" | "KEEP";
  cannibal_urls: string[];
  cannibal_evidence?: CannibalEvidence[];
  differentiation_notes?: string[];
  internal_links_out?: InternalLinkOut[];
  internal_links_in?: string[];
  priority_score: number;
  sprint_week: number | null;
}

export interface RoadmapArtifact {
  project_id: string;
  project_slug: string;
  domain: string;
  generated_at: string;
  summary_counts: Record<string, number>;
  merge_actions: MergeActionItem[];
  checkpoint_approved: boolean;
  nodes: RoadmapNode[];
}

export interface TopicalMapDraftUpdatePayload {
  central_entity: string;
  central_search_intent: string;
  clusters: TopicalCluster[];
  reset_approval?: boolean;
}

export interface RoadmapNodeUpdatePayload {
  cluster_id?: string;
  role?: "PILLAR" | "SUPPORTING";
  section?: "CORE" | "OUTER";
  is_zero_volume_authority?: boolean;
  main_keyword?: string;
  secondary_keywords?: string[];
  search_intent?: "INFORMATIONAL" | "COMMERCIAL" | "TRANSACTIONAL" | "NAVIGATIONAL";
  page_type?:
    | "BLOG_GUIDE"
    | "COMPARISON"
    | "CATEGORY_PAGE"
    | "SERVICE_PRODUCT_PAGE"
    | "TOOL_CALCULATOR";
  target_url?: string;
  action_tag?: "NEW" | "REFRESH" | "MERGE" | "KEEP";
  cannibal_urls?: string[];
  priority_score?: number;
  sprint_week?: number | null;
  clear_sprint_week?: boolean;
}

export interface MasterKeywordRecord {
  keyword: string;
  normalized_keyword: string;
  source: "API" | "AUTOCOMPLETE" | "PAA" | "GSC" | "SEED";
  search_volume: number;
  volume_value?: number | null;
  gsc_exposure_monthly_proxy?: number | null;
  metric_type?: "MEASURED_MARKET_API" | "MEASURED_MARKET_CSV" | "GSC_EXPOSURE_PROXY" | "UNMEASURED";
  confidence?: "HIGH" | "MEDIUM" | "LOW" | "NONE";
  metric_provider?: string | null;
  keyword_difficulty: number | null;
  cpc: number | null;
  cpc_currency?: string | null;
  serp_top10_urls: string[];
}

export interface MasterKeywordsArtifact {
  project_id: string;
  project_slug: string;
  generated_at: string;
  total_raw: number;
  filtered_negative_count: number;
  keywords: MasterKeywordRecord[];
}

export interface KeywordGroup {
  group_id: string;
  main_keyword: string;
  secondary_keywords: string[];
  total_search_volume: number;
  measured_market_volume?: number | null;
  demand_metric_type?: string;
  measured_keyword_ratio?: number;
  business_value_weight?: number;
  zero_volume_editorial_rationale?: string | null;
  avg_kd: number | null;
  avg_cpc?: number | null;
  cpc_currency?: string | null;
  search_intent: string;
  page_type: string;
  representative_serp_urls: string[];
  grouping_method?: string;
}

export interface KeywordGroupsArtifact {
  project_id: string;
  project_slug: string;
  generated_at: string;
  serp_overlap_threshold: number;
  clustering_method?: string;
  groups: KeywordGroup[];
}

export interface UrlHealthInfo {
  http_status: number | null;
  initial_http_status: number | null;
  health_status: "LIVE" | "REDIRECT" | "NOT_FOUND" | "ERROR" | "NOINDEX" | "UNKNOWN" | string;
  final_url: string | null;
  is_redirect: boolean;
  in_sitemap: boolean;
}

export interface URLCoverageEntry {
  url: string; title: string; health_status: string;
  status: "MAPPED" | "MERGE_SOURCE" | "UNCLASSIFIED" | "OUT_OF_SCOPE" | "STRUCTURAL" | "UNHEALTHY";
  cluster_id: string | null; suggested_cluster_id: string | null;
  confidence: number; node_ids: string[]; reason: string;
}
export interface URLCoverageArtifact {
  project_id: string; project_slug: string; generated_at: string; inventory_generated_at: string;
  counts: Record<string, number>; entries: URLCoverageEntry[];
}
export interface JobStrategyPlan {
  project_id: string; requested_action: string; effective_action: string | null;
  decision: "READY" | "NEEDS_REVIEW" | "BLOCKED"; messages: string[];
  candidates: { url: string; title: string; score: number; reason: string }[];
  node: RoadmapNode | null;
  inventory_generated_at?: string | null;
  roadmap_generated_at?: string | null;
}
export interface JobInput {
  action_tag?: "NEW" | "REFRESH" | "MERGE" | "NEW_COMPETITOR_GAP";
  node_id?: string; ticket_id?: string; target_url?: string; slug?: string; main_keyword?: string;
  cannibal_urls?: string[]; cluster_id?: string; differentiation_reason?: string;
}

export interface TopicalMapResponse {
  project_id: string;
  project_slug: string;
  domain: string;
  has_draft: boolean;
  has_master_keywords: boolean;
  has_keyword_groups: boolean;
  has_roadmap: boolean;
  checkpoint_1_approved: boolean;
  checkpoint_2_approved: boolean;
  draft: TopicalMapDraft | null;
  master_keywords: MasterKeywordsArtifact | null;
  keyword_groups: KeywordGroupsArtifact | null;
  roadmap: RoadmapArtifact | null;
  node_job_statuses: Record<
    string,
    {
      job_id: string;
      status: OrchestratorJobStatus;
      last_qa_score: number | null;
      last_qa_verdict: string | null;
      cms_status: string | null;
      updated_at: string;
    }
  >;
  url_health_map?: Record<string, UrlHealthInfo>;
  url_coverage?: URLCoverageArtifact | null;
}

export interface StrategyStageProgressItem {
  stage: number;
  name: string;
  status: "pending" | "running" | "completed" | "failed" | "skipped";
  detail: string;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  duration_sec: number | null;
  artifact_exists: boolean;
}

export interface StrategyLogEntry {
  time: string;
  stage: number | null;
  level: "info" | "success" | "warning" | "error";
  message: string;
}

export interface StrategyStatusResponse {
  project_id: string;
  project_slug: string;
  has_run: boolean;
  is_running: boolean;
  job_id: string | null;
  status: string;
  from_stage: number;
  to_stage: number;
  current_stage: number | null;
  failed_stage: number | null;
  completed_stages: number[];
  paused_at_checkpoint: string | null;
  current_message: string;
  error_message: string | null;
  progress_pct: number;
  started_at: string | null;
  updated_at: string | null;
  completed_at: string | null;
  next_suggested_stage: number;
  existing_artifacts: Record<string, boolean>;
  stages: StrategyStageProgressItem[];
  logs: StrategyLogEntry[];
}

// --- ORCHESTRATOR JOBS & APPROVALS ---
export interface OrchestratorJobRecord {
  job_id: string;
  project_id: string;
  project_slug: string;
  system_job_id: string | null;
  source_type: string;
  node_id: string;
  target_url: string;
  slug: string;
  status: OrchestratorJobStatus;
  revision_count: number;
  max_revisions: number;
  last_qa_score: number | null;
  last_qa_verdict: "PASS" | "REVISE" | "FAIL" | null;
  revision_notes: string[];
  cms_post_id: number | null;
  cms_edit_url: string | null;
  cms_status: string | null;
  error_message: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface QACheckResult {
  review_method?: "code" | "legacy_ai";
  review_phase?: "content" | "final";
  content_fingerprint?: string;
  stale?: boolean;
  issues?: {
    claim: string;
    evidence_status: "contradicted" | "unsupported";
    reasons: string[];
    sections: string[];
    evidence: string[];
    suggested_fix: string;
  }[];
  job_id: string;
  project_id: string;
  project_slug: string;
  slug: string;
  revision_number: number;
  deterministic_passed: boolean;
  hard_errors: string[];
  soft_warnings: string[];
  placeholders_found: string[];
  scores: Record<string, number>;
  overall_score: number | null;
  evidence_version?: string;
  verdict: "PASS" | "REVISE" | "FAIL";
  release_readiness?: "BLOCKED" | "NEEDS_DATA_COMPLETION" | "CMS_DRAFT_READY" | "PUBLISH_READY";
  pass_scope?: "NONE" | "STRUCTURAL_DRAFT_ONLY" | "CMS_DRAFT_READY" | "PUBLISH_READY";
  intent_aligned: boolean;
  hallucination_flags: {
    claim_in_article?: string;
    issue?: string;
    kb_evidence?: string;
    section_heading?: string;
  }[];
  unverified_claims?: {
    claim_text: string;
    section_heading: string;
    category: string;
    risk_level: "HIGH" | "MEDIUM";
    reason: string;
  }[];
  actionable_revision_notes: string[];
  summary_for_human: string;
  writer_provider?: string;
  writer_model?: string;
  judge_provider: string;
  judge_model: string;
  judge_independent?: boolean;
  judge_independence_status?: string;
  requires_same_provider_confirm?: boolean;
  fallback_used: boolean;
  evaluated_char_count?: number;
  total_char_count?: number;
  coverage_ratio?: number;
  sections_evaluated_count?: number;
  chunk_count?: number;
  evaluated_at: string;
}

export interface MediaAsset {
  asset_id: string;
  placement_heading: string;
  image_type: string;
  prompt_or_instruction: string;
  seo_filename: string;
  alt_text: string;
  thumbnail_text?: string;
  reference_image_ids?: string[];
  reference_sources?: string[];
  reference_sha256?: string[];
  caption?: string | null;
  local_path?: string | null;
  cms_media_id?: number | null;
  cms_media_url?: string | null;
}

export interface SourceImage {
  file_id: string;
  name: string;
  source_url: string;
  local_relative_path?: string | null;
}

export interface MediaLibraryConfig {
  source_type: "google_drive" | "local";
  drive_folder_url: string;
  local_folder_path: string;
  illustration_count: number;
  logo_filename: string | null;
  logo_sha256: string | null;
  synced_at: string | null;
  images: SourceImage[];
}

export type ImageProvider = "gemini_imagen" | "openai_dalle";

export interface ImageGenerationConfig {
  mode: "placeholder" | "generate";
  provider: ImageProvider;
  gemini_model: string;
  openai_model: string;
  fallback_enabled: boolean;
  max_width: number;
  quality: number;
}

export interface MediaGenerationItemResult {
  asset_id: string;
  seo_filename: string;
  status: "generated" | "skipped" | "error";
  provider_used?: string | null;
  model_used?: string | null;
  local_path?: string | null;
  file_size_kb?: number | null;
  error?: string | null;
}

export interface GenerateArticleMediaResponse {
  job_id: string;
  generated_count: number;
  skipped_count: number;
  error_count: number;
  results: MediaGenerationItemResult[];
  media_assets: MediaAsset[];
}

export interface UploadArticleMediaResponse {
  job_id: string;
  asset: MediaAsset;
  file_size_kb: number;
  media_assets: MediaAsset[];
}

export interface FinalArticlePayload {
  project_id: string;
  project_slug: string;
  node_id: string;
  slug: string;
  action_tag: string;
  target_url: string;
  metadata: {
    seo_title: string;
    meta_description: string;
    url_slug: string;
    focus_keyword: string;
    key_takeaways_box: string[];
    faq_items: { question: string; answer: string }[];
  };
  markdown_content: string;
  html_content: string;
  media_assets: MediaAsset[];
  schema_bundle: {
    json_ld_schemas: Record<string, unknown>[];
    schema_valid: boolean;
    validation_errors: string[];
  };
  pre_qa_report: {
    passed: boolean;
    word_count: number;
    geo_readiness_score: number;
    internal_links_injected: number;
    placeholder_count: number;
  };
  cms_post_id?: number | null;
  cms_edit_url?: string | null;
  cms_status?: string | null;
}

export interface ApprovalQueueItem {
  job: OrchestratorJobRecord;
  seo_title: string;
  main_keyword: string;
  action_tag: string;
  word_count: number;
  placeholder_count: number;
  hard_error_count: number;
  hallucination_count: number;
  unverified_claim_count?: number;
  media_total_count?: number;
  media_ready_count?: number;
  media_missing_ai_count?: number;
  media_hero_ready?: boolean;
  media_min_ready?: boolean;
  release_readiness?: string;
  pass_scope?: string;
  requires_same_provider_confirm?: boolean;
  qa_scores: Record<string, number>;
  summary_for_human: string;
}

export interface ExtractedLinkItem {
  href: string;
  anchor_text: string;
  in_heading: boolean;
  valid: boolean;
  reason: string;
}

export interface ApprovalRecord {
  id: string;
  project_id: string;
  job_id: string;
  channel: string;
  actor: string;
  decision: "APPROVE_CONTENT" | "APPROVE_MEDIA" | "APPROVE" | "REVISE" | "REJECT";
  publish_mode: "draft" | "publish";
  notes: string;
  created_at: string;
}

export interface ContentBriefOutlineItem {
  level: "H2" | "H3" | "H4" | string;
  text: string;
  key_points?: string[];
}

export interface ContentBriefSummary {
  node_id: string;
  slug: string;
  main_keyword: string;
  secondary_keywords?: string[];
  search_intent?: string;
  page_type?: string;
  recommended_title_options?: string[];
  target_word_count_range?: [number, number];
  heading_outline?: ContentBriefOutlineItem[];
  required_entities?: string[];
  information_gain_angles?: string[];
  paa_questions_to_answer?: string[];
  kb_references?: string[];
}

export interface ApprovalDetailResponse {
  job: OrchestratorJobRecord;
  qa_report: QACheckResult | null;
  payload: FinalArticlePayload | null;
  content_brief?: ContentBriefSummary | null;
  fact_sheet?: {
    verification_attempted_at?: string | null;
    verification_warnings?: string[];
    claim_verifications?: {
      claim_text: string;
      status: "supported" | "contradicted" | "insufficient";
      source_url: string;
      source_quote: string;
      reason: string;
    }[];
  } | null;
  approvals: ApprovalRecord[];
  diff_old_text: string;
  diff_new_text: string;
  diff_unified: string;
  diff_source?: "cms_live_backup" | "scraped_full_markdown" | "raw_draft" | "summary_fallback" | "none";
  sandboxed_preview_srcdoc?: string;
  internal_links: ExtractedLinkItem[];
  placeholders: string[];
  serp_preview: {
    title: string;
    url: string;
    description: string;
  };
}

// --- MONITORING (MODULE 3) ---
export interface URLPerformanceDelta {
  url: string;
  current_clicks: number;
  prev_clicks: number;
  clicks_change_pct: number;
  current_impressions: number;
  prev_impressions: number;
  current_avg_pos: number;
  prev_avg_pos: number;
  pos_delta: number;
  current_ctr: number;
  ga4_sessions: number | null;
  ga4_conversions: number | null;
  flag:
    | "CONTENT_DECAY"
    | "QUICK_WIN"
    | "CANNIBALIZATION"
    | "HEALTHY"
    | "CRITICAL_DROP"
    | "INSUFFICIENT_DATA";
  is_core_or_pillar: boolean;
}

export interface TechAuditIssue {
  url: string;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
  category: string;
  detail: string;
  recommendation: string;
  finding_id?: string;
  rule_id?: string;
  check_status?: string;
  confidence?: string;
  workflow_status?: string;
  evidence_refs?: string[];
  observed_value?: unknown;
  expected_value?: unknown;
  verification_steps?: string;
  discovery_sources?: string[];
}

export interface WebsiteAuditOptions {
  max_urls: number;
  concurrency: number;
  request_delay_seconds: number;
  max_query_variants: number;
  max_depth: number;
  max_known_urls: number;
  seed_urls: string[];
  indexation_rules: { pattern: string; expected: "index" | "exclude" | "unknown" }[];
  with_cwv: boolean;
  max_cwv_urls: number;
  collect_connected_sources: boolean;
  source_window_days: number;
  source_max_rows: number;
  with_inspection: boolean;
  max_inspection_urls: number;
  with_render: boolean;
  max_render_urls: number;
  with_geo: boolean;
  site_profile?: "custom" | "wordpress_elementor" | "wordpress_woocommerce" | "blog_news" | "local_ymyl" | "spa_js";
  scan_mode?: "quick" | "standard" | "deep" | "custom";
  filter_noise_params?: boolean;
  max_noise_param_samples?: number;
  check_site_foundation?: boolean;
  money_page_patterns?: string[];
  with_media_audit?: boolean;
  max_media_sample?: number;
  with_asset_waterfall?: boolean;
  max_waterfall_templates?: number;
  with_external_links_audit?: boolean;
  max_external_links_check?: number;
  with_wp_forensics?: boolean;
  with_security_hygiene?: boolean;
}

export interface AuditPillarScore {
  id: string;
  name: string;
  short_name: string;
  description: string;
  score: number | null;
  status: "GOOD" | "NEEDS_REVIEW" | "FAIL" | "BLOCKED" | "INSUFFICIENT_DATA";
  pass_count: number;
  fail_count: number;
  review_count: number;
  unknown_count: number;
  critical_count: number;
  high_count: number;
  evaluated_count: number;
}

export interface GroupedAuditIssue {
  group_key: string;
  rule_id: string;
  title: string;
  pillar: string;
  owner: string;
  impact: string;
  fix_steps: string;
  check_status: "FAIL" | "NEEDS_REVIEW";
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
  category: string;
  affected_count: number;
  affected_urls: string[];
  finding_ids: string[];
  sample_detail: string;
  recommendation: string;
  top_templates: { label: string; count: number }[];
  observed_clicks: number;
  observed_sessions: number;
  observed_conversions: number;
  workflow_counts: Record<string, number>;
}

export interface SiteProfilePreset {
  id: NonNullable<WebsiteAuditOptions["site_profile"]>;
  label: string;
  description: string;
  indexation_rules: { pattern: string; expected: "index" | "exclude" | "unknown" }[];
  recommended_options: Partial<WebsiteAuditOptions>;
}

export interface ScanModePreset {
  id: "quick" | "standard" | "deep";
  label: string;
  duration_hint: string;
  description: string;
  options_patch: Partial<WebsiteAuditOptions>;
}

export interface RuleCatalogEntry {
  title: string;
  pillar: string;
  owner: string;
  impact: string;
  fix_steps: string;
}

export interface AuditCapabilitiesResponse {
  connectors: { name: string; connection_status: string; detail: string }[];
  render_available: boolean;
  logs: string;
  visibility: string;
  site_profiles?: SiteProfilePreset[];
  scan_modes?: ScanModePreset[];
  pillars?: { id: string; name: string; short_name: string; description: string }[];
  rule_catalog?: Record<string, RuleCatalogEntry>;
}

export interface WebsiteAuditSource {
  name: string;
  status: string;
  url_count: number;
  observed_at: string;
  detail: string;
  connection_status?: string;
  acquisition?: string;
  period_start?: string | null;
  period_end?: string | null;
  is_truncated?: boolean;
}

export interface WebsiteAuditArtifact {
  audit_date: string;
  run_id?: string;
  schema_version?: number;
  crawled_url_count: number;
  sitemap_url_count: number;
  known_url_count?: number;
  fetched_url_count?: number;
  failed_url_count?: number;
  blocked_url_count?: number;
  skipped_url_count?: number;
  pending_url_count?: number;
  crawl_coverage_pct?: number;
  is_partial_crawl?: boolean;
  graph_complete?: boolean;
  stop_reasons?: string[];
  health_score?: number | null;
  health_status?: string;
  health_group_scores?: Record<string, number>;
  health_pillars?: AuditPillarScore[];
  site_foundation?: {
    domain?: string;
    uses_https?: boolean;
    has_hsts?: boolean;
    compression?: string;
    homepage_status?: number | null;
    homepage_ttfb_ms?: number | null;
    homepage_redirects?: { url: string; status_code: number; location: string }[];
    robots_status?: string;
    robots_http_status?: number | null;
    robots_sitemaps_declared?: string[];
    robots_blocks_css_js?: boolean | null;
    robots_excerpt?: string;
    llms_txt?: { url?: string; status: string; http_status?: number; bytes?: number; informational_only?: boolean; note?: string };
  };
  architecture_summary?: {
    indexability_breakdown?: Record<string, number>;
    depth_histogram?: { bucket: string; key: string; count: number }[];
    broken_internal_link_pages?: number;
    redirect_internal_link_pages?: number;
    ttfb_summary?: { sample_count: number; avg_ms: number | null; p95_ms: number | null; slow_count: number };
  };
  sitemap_reconciliation?: {
    in_sitemap_total: number;
    in_sitemap_indexable: number;
    in_sitemap_non_200: number;
    in_sitemap_redirect: number;
    in_sitemap_noindex: number;
    in_sitemap_non_canonical: number;
    indexable_missing_from_sitemap: number;
    samples?: Record<string, string[]>;
    raw_locs_total?: number;
    unique_locs_total?: number;
    duplicate_locs_count?: number;
    duplicate_locs_samples?: { url: string; first_sitemap: string; dup_sitemap: string }[];
    child_sitemaps?: { url: string; loc_count: number; status_code: number; ttfb_ms?: number | null }[];
    gsc_sitemaps?: { path?: string; errors?: number; warnings?: number }[];
    gsc_bad_sitemaps?: { path?: string; errors: number; warnings: number }[];
    gsc_404_bleed?: {
      url_count: number;
      total_impressions: number;
      total_clicks: number;
      patterns: { pattern: string; count: number; impressions: number; clicks: number; samples: string[] }[];
      top_urls: { url: string; status_code: number; impressions: number; clicks: number }[];
    };
  };
  media_audit?: {
    total_img_tags?: number;
    unique_images?: number;
    sampled_count?: number;
    sampled_ok?: number;
    avg_size_kb?: number | null;
    over_200kb_count?: number;
    over_500kb_count?: number;
    over_1mb_count?: number;
    real_webp_pct?: number | null;
    html_webp_pct?: number | null;
    ext_counts?: Record<string, number>;
    broken_count?: number;
    hotlink_unique_count?: number;
    hotlink_broken_count?: number;
    missing_alt_occurrences?: number;
    empty_alt_occurrences?: number;
    garbage_alt_occurrences?: number;
    missing_dimensions_occurrences?: number;
    mixed_http_occurrences?: number;
    lcp_lazy_pages_count?: number;
    lcp_lazy_sample_pages?: string[];
    top_heavy_images?: { image_url: string; origin_type: string; ext: string; status_code: number | null; content_type: string; size_kb: number | null; is_webp: boolean; occurrences_count: number; issue_flags: string[]; sample_source_pages: string[]; sample_alts: string[] }[];
    broken_images?: { image_url: string; origin_type: string; ext: string; status_code: number | null; content_type: string; size_kb: number | null; is_webp: boolean; occurrences_count: number; issue_flags: string[]; sample_source_pages: string[]; error?: string }[];
    image_issue_rows?: { image_url: string; origin_type: string; ext: string; status_code: number | null; content_type: string; size_kb: number | null; is_webp: boolean; occurrences_count: number; issue_flags: string[]; sample_source_pages: string[]; sample_alts: string[] }[];
  };
  asset_waterfall?: {
    templates?: {
      url: string;
      template_id: string;
      template_label: string;
      ttfb_ms?: number | null;
      cf_cache_status: string;
      html_kb: number;
      total_requests: number;
      total_mb: number;
      images_count: number;
      images_mb: number;
      webp_count: number;
      non_webp_count: number;
      css_count: number;
      css_kb: number;
      js_count: number;
      js_kb: number;
      blocking_js_count: number;
      blocking_js_kb: number;
      dom_nodes: number;
      duplicate_trackers: Record<string, number>;
      heavy_libs: string[];
      heavy_assets: { url: string; kb: number }[];
      measured_live: boolean;
    }[];
    sitewide?: {
      html_pages_count?: number;
      ttfb_min_ms?: number | null;
      ttfb_p50_ms?: number | null;
      ttfb_p75_ms?: number | null;
      ttfb_p90_ms?: number | null;
      ttfb_p95_ms?: number | null;
      ttfb_max_ms?: number | null;
      ttfb_over_800ms_count?: number;
      ttfb_over_1800ms_count?: number;
      cf_cache_counts?: Record<string, number>;
      cf_dynamic_pct?: number | null;
      avg_html_kb?: number | null;
      max_html_kb?: number | null;
      avg_dom_nodes?: number | null;
      max_dom_nodes?: number | null;
      dom_over_1500_count?: number;
      avg_blocking_js?: number | null;
      duplicate_trackers?: Record<string, number>;
      heavy_libs?: Record<string, number>;
      static_low_cache_assets?: { url: string; cache_control: string; max_age_sec: number }[];
    };
  };
  links_forensics?: {
    total_internal_occurrences?: number;
    unique_internal_targets?: number;
    internal_redirect_occurrences?: number;
    internal_broken_occurrences?: number;
    total_external_occurrences?: number;
    unique_external_targets?: number;
    external_checked_count?: number;
    external_ok_count?: number;
    external_broken_real_count?: number;
    external_bot_block_count?: number;
    external_redirect_count?: number;
    top_external_domains?: { domain: string; occurrences: number }[];
    template_issue_rows?: { link_type: string; zone: string; target_url: string; status_code: number; redirect_count: number; final_url: string; occurrences_count: number; classification: string; error?: string; sample_source_pages: string[]; sample_anchors: string[] }[];
    external_broken_rows?: { link_type: string; zone: string; target_url: string; status_code: number; redirect_count: number; final_url: string; occurrences_count: number; classification: string; error?: string; sample_source_pages: string[]; sample_anchors: string[] }[];
    external_bot_block_rows?: { link_type: string; zone: string; target_url: string; status_code: number; redirect_count: number; final_url: string; occurrences_count: number; classification: string; sample_source_pages: string[] }[];
    external_redirect_rows?: { link_type: string; zone: string; target_url: string; status_code: number; redirect_count: number; final_url: string; occurrences_count: number; classification: string; sample_source_pages: string[] }[];
    internal_utm_pages_count?: number;
    internal_utm_total?: number;
    internal_nofollow_pages_count?: number;
    internal_nofollow_total?: number;
    internal_http_pages_count?: number;
    internal_http_total?: number;
    cf_email_protection_occurrences?: number;
    ext_missing_noopener_occurrences?: number;
    empty_anchor_occurrences?: number;
    generic_anchor_occurrences?: number;
    broken_and_redirect_rows?: { link_type: string; zone: string; target_url: string; status_code: number; redirect_count: number; final_url: string; occurrences_count: number; classification: string; error?: string; sample_source_pages: string[]; sample_anchors: string[] }[];
  };
  security_hygiene?: {
    security_headers?: {
      strict_transport_security?: string | null;
      x_content_type_options?: string | null;
      x_frame_options?: string | null;
      referrer_policy?: string | null;
      content_security_policy?: string | null;
      permissions_policy?: string | null;
      permissions_policy_syntax_error?: boolean;
      deprecated_headers?: string[];
    };
    www_dns?: { hostname?: string; checked?: boolean; resolved?: boolean; addresses?: string[]; error?: string };
    http_to_https?: { checked?: boolean; initial_status?: number; final_status?: number; final_url?: string; hops?: number; ok?: boolean };
    probe_404?: { checked?: boolean; url?: string; status_code?: number; size_bytes?: number; is_soft_404?: boolean; is_bare_minimal?: boolean };
    probe_search?: { checked?: boolean; url?: string; status_code?: number; has_noindex?: boolean; error?: string };
    probe_feed?: { checked?: boolean; url?: string; status_code?: number; x_robots_tag?: string; has_noindex?: boolean };
    probe_xmlrpc?: { checked?: boolean; url?: string; status_code?: number; exposed?: boolean };
    probe_readme?: { checked?: boolean; url?: string; status_code?: number; exposed?: boolean };
  };
  wp_forensics?: {
    status?: string;
    wp_published_count?: number;
    published_missing_from_sitemap_count?: number;
    published_missing_from_sitemap_samples?: string[];
    active_plugins_count?: number;
    inactive_plugins_count?: number;
    redirect_plugins_found?: string[];
    has_page_cache_plugin?: boolean;
    redis_inactive?: boolean;
    risky_active_plugins?: string[];
    media_total?: number | null;
    settings?: { title?: string; timezone?: string; email?: string; posts_per_page?: number };
    site_health?: {
      access?: string;
      directory_sizes?: Record<string, { size?: string; raw?: number }>;
      page_cache?: { status?: string; label?: string } | null;
      background_updates?: { status?: string; label?: string } | null;
    };
    users?: { count?: number; public_unauth_exposed?: boolean; public_usernames?: string[] };
    categories?: { count?: number; empty_or_thin?: { name: string; slug: string; count: number; link: string }[] };
  };
  entity_forensics?: {
    money_pages_count?: number;
    money_pages_with_issues?: number;
    money_pages?: { url: string; title: string; h1_count: number; h1_text: string; meta_desc_len: number; word_count: number; ttfb_ms?: number | null; inbound_count: number; issues: string[] }[];
    misclassified_person_org_count?: number;
    misclassified_person_org_samples?: { url: string; types: string[]; id: string; name: string }[];
    duplicate_schema_count?: number;
    duplicate_schema_samples?: { url: string; duplicates: Record<string, number> }[];
    wrong_article_on_money_pages?: string[];
    same_as_pages_count?: number;
    same_as_coverage_pct?: number;
    nap_conflict?: boolean;
    footer_phones?: Record<string, number>;
    schema_phones?: Record<string, number>;
    author_total?: number;
    generic_author_pct?: number | null;
    top_authors?: { name: string; count: number }[];
    llms_txt_quality?: { status?: string; js_polluted?: boolean; js_markers?: string[] };
    onpage_deep_counts?: Record<string, number>;
  };
  cwv_status?: string;
  severity_counts: Record<string, number>;
  category_counts: Record<string, number>;
  issues: TechAuditIssue[];
  cwv_records: CoreWebVitalsRecord[];
  sources?: WebsiteAuditSource[];
  collection_errors?: { source: string; url: string; code: string; detail: string }[];
  incidents?: { incident_id: string; rule_id: string; title?: string; pillar?: string; owner?: string; severity: string; affected_urls: string[]; affected_count: number; detail: string; template_id?: string; template_label?: string; recommendation?: string; observed_clicks?: number; observed_sessions?: number; observed_conversions?: number }[];
  verification_results?: { finding_id: string; url: string; rule_id: string; status: string; reason: string }[];
  source_coverage_status?: string;
  diagnostics?: {
    templates: { template_id: string; label?: string; hint: string; url_count: number; urls: string[]; representative_url: string; rendered_count: number; method: string }[];
    duplicates: { kind: string; urls: string[]; similarity: number }[];
    parameters: { path: string; keys: string[]; kind?: string; count: number; urls: string[]; status: string }[];
    parameter_hygiene?: { enabled: boolean; collapsed_noise_urls: number; noise_groups: { path: string; keys: string[]; kind: string; sample_urls: string[] }[] };
    grouped_issues?: GroupedAuditIssue[];
    schema: { url: string; nodes: number; types: string[]; status: string; unresolved_local_ids: string[]; conflicting_ids: string[]; missing_properties?: { type: string; missing: string[] }[] }[];
    render: { url: string; status: string; raw_words?: number; dom_words?: number; added_links?: string[]; canonical_changed?: boolean; limited_resources?: number }[];
    inspection: { url?: string; status?: string; verdict?: string; coverage_state?: string; google_canonical?: string; last_crawl_time?: string; observed_at?: string; detail?: string }[];
    duplicate_coverage: string;
  };
  geo?: {
    status: string;
    bot_matrix?: { bot: string; group?: "search" | "user_fetch" | "training"; purpose: string; allowed_urls: number; blocked_urls: number; unknown_urls: number; blocked_examples: string[]; actual_bot_access: string; log_requests_claiming_ua: number; provider_attested_requests: number; reference: string; interpretation: string }[];
    extractability?: { indexable_html_count: number; ssr_ready_count: number; ssr_ready_pct: number; js_shell_count: number; snippet_restricted_count: number; pages_with_tables: number; clean_heading_hierarchy_pct: number; avg_text_to_html_pct: number | null; note: string };
    eeat_signals?: { evaluated_pages: number; pages_with_author: number; pages_with_reviewer: number; pages_with_dates: number; pages_with_same_as: number; same_as_profiles: string[]; entity_count: number; entity_conflict_count: number; note: string };
    llms_txt?: { url?: string; status: string; http_status?: number; bytes?: number; informational_only?: boolean; note?: string };
    entity_conflicts?: { entity_id: string; field: string; status: string; observations: Record<string, unknown>[] }[];
    visibility?: { status: string; samples: { platform: string; surface: string; locale: string; sample_size: number; brand_mentions: number; domain_citations: number; citation_rate_in_sample: number }[]; observations: { platform: string; query: string; observed_at: string; surface: string; locale: string; model: string; brand_mentioned: boolean; domain_cited: boolean; matched_citations: string[]; evidence: string }[]; limitation: string };
    logs?: { status: string; row_count: number; request_count: number; http_statuses: Record<string, number>; verification: string; rows?: { url: string; status: number; user_agent: string; requests: number; last_seen: string; verification: string; verification_evidence: string }[] };
  };
  change_impact?: { status: string; baseline_run_id?: string; same_ruleset?: boolean; scope_added?: number; scope_not_reobserved?: number; new_finding_ids?: string[]; verified_clear_finding_ids?: string[]; changes: { url: string; field: string; before: unknown; after: unknown }[]; causality?: string };
  diagnostic_tickets?: { ticket_id: string; action: string; owner: string; priority: string; rule_id: string; title?: string; pillar?: string; template_id: string; template_label?: string; affected_urls: string[]; finding_ids: string[]; recommendation: string; cause_status: string; observed_clicks: number; observed_sessions: number; observed_conversions: number }[];
  cross_audit?: CrossAuditData;
  checklist_v2?: ChecklistV2Report;
}

export interface ChecklistV2EvidenceSubItem {
  url: string;
  final_url?: string | null;
  anchor?: string;
  status_label?: string;
}

export interface ChecklistV2EvidenceRow {
  url: string;
  detail: string;
  observed: unknown;
  expected: unknown;
  severity: string;
  workflow_status: string;
  finding_id: string;
  status_label?: string | null;
  zone?: string | null;
  final_url?: string | null;
  occurrences?: number | null;
  anchors?: string[];
  source_pages?: string[];
  is_external?: boolean;
  sub_items?: ChecklistV2EvidenceSubItem[];
}

export interface ChecklistV2Item {
  code: string;
  rule_id: string;
  title: string;
  pillar: string;
  priority: "P0" | "P1" | "P2" | "INFO";
  status: "FAIL" | "NEEDS_REVIEW" | "INFO" | "PASS" | "NOT_CHECKED";
  owner_role: "SEO" | "Content" | "Dev" | "IT";
  owner_label: string;
  sources: string[];
  affected_count: number;
  unit_label?: string;
  affected_urls: string[];
  finding_ids: string[];
  workflow_status: string;
  workflow_counts: Record<string, number>;
  what_happened: string;
  sample_detail: string;
  root_cause: string;
  impact_seo: string;
  impact_ux: string;
  impact_geo: string;
  fix_steps: string[];
  acceptance_criteria: string;
  reverify_mode: "http_page" | "site_foundation" | "sitemap" | "manual";
  observed_clicks: number;
  observed_impressions: number;
  observed_sessions: number;
  observed_conversions: number;
  evidence_rows: ChecklistV2EvidenceRow[];
}

export interface ChecklistV2Pillar {
  id: string;
  name: string;
  short_name: string;
  description: string;
  score: number | null;
  status: "GOOD" | "NEEDS_REVIEW" | "FAIL" | "BLOCKED" | "NOT_CHECKED";
  total: number;
  pass: number;
  fail: number;
  review: number;
  info: number;
  not_checked: number;
  p0: number;
  p1: number;
  p2: number;
}

export interface ReconciliationFunnel {
  wp_published: number;
  in_sitemap: number;
  crawl_indexable: number;
  gsc_active: number;
  ga4_active: number;
  wp_missing_sitemap: number;
  sitemap_non_200_or_redirect: number;
  gsc_404_bleed: number;
}

export interface ChecklistV2Report {
  version: string;
  total_checks: number;
  summary_counts: {
    P0: number;
    P1: number;
    P2: number;
    INFO: number;
    PASS: number;
    NOT_CHECKED: number;
  };
  pillars: ChecklistV2Pillar[];
  top_actions: ChecklistV2Item[];
  reconciliation_funnel: ReconciliationFunnel;
  items: ChecklistV2Item[];
}

export interface CrossAuditData {
  sources_available?: { gsc: boolean; ga4: boolean; wordpress: boolean };
  reconciliation_funnel?: ReconciliationFunnel;
  ai_referrals?: {
    status: string;
    total_sessions: number;
    total_conversions: number;
    by_platform: {
      platform: string;
      sessions: number;
      engaged_sessions: number;
      engagement_rate_pct: number;
      conversions: number;
      landing_pages_count: number;
    }[];
    top_landings: {
      platform: string;
      source_raw: string;
      url: string;
      sessions: number;
      engaged_sessions: number;
      engagement_rate_pct: number;
      conversions: number;
      http_status: number | null;
      ttfb_ms: number | null;
      has_schema: boolean | null;
      problems: string[];
    }[];
    landings_with_issues: number;
  };
  cannibalization?: {
    query: string;
    total_impressions: number;
    total_clicks: number;
    primary_url: string;
    competing_url: string;
    secondary_share_pct: number;
  }[];
  content_decay?: {
    url: string;
    current_clicks: number;
    prev_clicks: number;
    clicks_change_pct: number;
    current_pos: number | null;
    prev_pos: number | null;
    pos_delta: number;
  }[];
  low_ctr_opportunities?: {
    url: string;
    title: string;
    impressions: number;
    clicks: number;
    ctr_pct: number;
    expected_ctr_pct: number;
    position: number;
  }[];
  zombie_pages?: {
    url: string;
    wp_type: string;
    modified_at: string | null;
    age_days: number | null;
    gsc_impressions: number;
    ga4_sessions: number;
    word_count: number;
  }[];
  low_engagement_pages?: {
    url: string;
    sessions: number;
    engagement_rate_pct: number;
    conversions: number;
    ttfb_ms: number | null;
  }[];
  tracking_gaps?: {
    url: string;
    gsc_clicks: number;
    gsc_impressions: number;
    ga4_sessions: number;
  }[];
  stale_content?: {
    url: string;
    modified_at: string;
    age_days: number;
    gsc_clicks: number;
    is_money_page: boolean;
  }[];
}

export interface ReverifyItemResponse {
  code: string;
  title: string;
  checked_count: number;
  passed_count: number;
  failed_count: number;
  all_passed: boolean;
  updated_findings: number;
  results: {
    url: string;
    passed: boolean;
    status_code?: number | null;
    ttfb_ms?: number | null;
    detail: string;
  }[];
}

export interface WebsiteAuditRun {
  run_id: string;
  project_id: string;
  audit_date: string;
  created_at: string;
  status: string;
  phase: string;
  known_urls: number;
  fetched_urls: number;
  failed_urls: number;
  blocked_urls: number;
  skipped_urls: number;
  pending_urls: number;
  error?: string | null;
  stop_reasons: string[];
  collection_errors: { source: string; detail: string }[];
  sources: WebsiteAuditSource[];
  options: WebsiteAuditOptions;
}

export interface WebsiteAuditPage {
  url: string;
  sources: string[];
  fetch_status: string;
  expected_indexation: string;
  expected_indexation_source: string;
  observed_indexability: string;
  google_index_status: string;
  depth: number | null;
  inbound_urls: string[];
  metadata: Record<string, unknown>;
}

export interface CoreWebVitalsRecord {
  url: string;
  strategy: string;
  performance_score: number;
  lcp_ms: number;
  inp_ms: number | null;
  tbt_ms?: number | null;
  cls: number;
  data_source?: "crux_and_lab" | "lab_only";
  field_scope?: string;
  field_lcp_ms?: number | null;
  field_inp_ms?: number | null;
  field_cls?: number | null;
  lab_lcp_ms?: number | null;
  lab_cls?: number | null;
  status: "GOOD" | "NEEDS_IMPROVEMENT" | "POOR";
}

export interface CompetitorDiff {
  competitor_domain: string;
  scan_date: string;
  prev_scan_date: string | null;
  total_urls_current: number;
  new_urls_detected: string[];
  removed_urls_detected: string[];
  inferred_new_topics: string[];
}

export interface ActionTicket {
  ticket_id: string;
  created_date: string;
  url: string;
  suggested_action:
    | "REFRESH"
    | "MERGE"
    | "CANNIBALIZATION_REVIEW"
    | "FIX_TECH"
    | "NEW_COMPETITOR_GAP";
  priority: "P0_URGENT" | "P1_HIGH" | "P2_MEDIUM";
  reason: string;
  supporting_metrics: Record<string, unknown>;
  status: string;
}

export interface MonitoringLatestResponse {
  project_id: string;
  project_slug: string;
  domain: string;
  has_data: boolean;
  tech_health_score: number | null;
  tech_health_status?: "MEASURED" | "NOT_SCANNED" | "PARTIAL" | "BLOCKED" | "INSUFFICIENT_DATA";
  perf_snapshot: {
    snapshot_date: string;
    total_current_clicks: number;
    total_prev_clicks: number;
    site_clicks_change_pct: number;
    site_critical_drop: boolean;
    comparison_status?: string;
    flag_counts: Record<string, number>;
    urls: URLPerformanceDelta[];
  } | null;
  tech_audit: WebsiteAuditArtifact | null;
  change_log?: {
    entries: {
      entry_id: string;
      url: string;
      action_type: "NEW" | "REFRESH" | "MERGE";
      deployed_date: string;
      baseline_clicks_28d: number;
      baseline_pos_28d: number | null;
      notes: string;
      evaluations: {
        evaluation_milestone: "14D" | "30D" | "60D";
        evaluation_date: string;
        is_indexed: boolean | null;
        current_clicks_28d: number;
        current_impressions_28d: number;
        current_pos_28d: number | null;
        clicks_change_pct: number;
        verdict: string;
      }[];
    }[];
  } | null;
  competitor_diffs: CompetitorDiff[];
  tickets_artifact: {
    created_date: string;
    summary_counts: Record<string, number>;
    tickets: ActionTicket[];
  } | null;
  weekly_report_markdown: string;
  weekly_report_date: string | null;
}

// --- AI ROUTER CONFIG ---
export interface AITaskConfig {
  provider: AIProviderName;
  model: string;
  temperature: number | null;
  note: string;
}

export type AIAuthMode = "api_key" | "antigravity" | "chatgpt";

export interface AIProviderCredentialStatus {
  provider: AIProviderName;
  auth_mode: AIAuthMode;
  configured: boolean;
  source: "saved" | "env" | "account" | "none";
  api_key_masked: string;
  base_url: string;
  default_model: string;
  account_connected: boolean;
  account_label: string;
  account_quota: string;
  cli_available: boolean;
  cli_path: string;
}

export interface AICliLoginResponse {
  provider: AIProviderName;
  started: boolean;
  command: string;
  message: string;
}

export interface AITestConnectionResponse {
  results: HealthCheckResult[];
  all_ok: boolean;
}

export interface AIProviderDiscoveredModels {
  provider: AIProviderName;
  chat: string[];
  embedding: string[];
  image?: string[];
  source: "live" | "curated";
  error?: string | null;
}

export interface AIDiscoverModelsResponse {
  providers: Record<AIProviderName, AIProviderDiscoveredModels>;
  available_models: Record<AIProviderName, string[]>;
  available_embedding_models: Record<AIProviderName, string[]>;
  available_image_models?: Record<ImageProvider, string[]>;
}

export interface AIConfigResponse {
  default_mode: "live";
  default_fallback_enabled: boolean;
  max_daily_usd_budget: number;
  providers: Record<
    AIProviderName,
    {
      api_key_env: string;
      base_url_env?: string | null;
      default_model: string;
      fast_model: string;
      embedding_model: string;
    }
  >;
  provider_status: Record<AIProviderName, AIProviderCredentialStatus>;
  tasks: Record<string, AITaskConfig>;
  image_generation?: ImageGenerationConfig;
  available_image_models?: Record<ImageProvider, string[]>;
  available_models: Record<AIProviderName, string[]>;
  available_embedding_models?: Record<AIProviderName, string[]>;
  live_models_source?: Record<AIProviderName, "live" | "curated">;
  live_image_models_source?: Record<ImageProvider, "live" | "curated">;
  project_id: string | null;
  project_overrides: Record<string, unknown>;
}

export interface JobAuditEntry {
  id: string;
  actor: string;
  action: string;
  target_type: string;
  target_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface JobListResponse {
  jobs: OrchestratorJobRecord[];
  total: number;
  status_counts: Record<string, number>;
}

export interface JobDetailResponse {
  job: OrchestratorJobRecord;
  qa_report: QACheckResult | null;
  audit_logs: JobAuditEntry[];
  approvals: ApprovalRecord[];
}

export interface JobRecoveryResponse {
  action: "rewrite_from_scratch" | "return_to_strategy";
  old_job: OrchestratorJobRecord;
  new_job: OrchestratorJobRecord | null;
  resolved_node_id: string | null;
  in_roadmap: boolean;
  backup_path: string | null;
  background_started: boolean;
  message: string;
}
export interface ProjectResetPreview {
  project_id: string;
  slug: string;
  domain: string;
  keywords: number;
  keyword_groups: number;
  roadmap_nodes: number;
  articles: number;
  system_jobs: number;
  article_jobs: number;
  generated_files: number;
  can_reset: boolean;
  blocked_reason: string | null;
}

export interface ProjectResetResponse extends ProjectResetPreview {
  backup_path: string;
  deleted_rows: Record<string, number>;
  message: string;
}

export type ResetModuleId =
  | "strategy"
  | "content"
  | "qa"
  | "monitoring"
  | "knowledge"
  | "media_library";

export interface ModuleResetMetric {
  key: string;
  label: string;
  count: number;
}

export interface ModuleResetPreview {
  project_id: string;
  slug: string;
  domain: string;
  module_id: ResetModuleId;
  module_badge: string;
  title: string;
  description: string;
  deleted_summary: string;
  preserved_summary: string;
  metrics: ModuleResetMetric[];
  generated_files: number;
  db_rows_impacted: number;
  has_data: boolean;
  can_reset: boolean;
  blocked_reason: string | null;
}

export interface ProjectModuleResetOverview {
  project_id: string;
  slug: string;
  domain: string;
  modules: ModuleResetPreview[];
}

export interface ModuleResetResponse extends ModuleResetPreview {
  backup_path: string;
  deleted_rows: Record<string, number>;
  updated_rows: Record<string, number>;
  message: string;
}

// --- WRITING & GRADING RULES ---
export interface WritingRulesResponse {
  scope: "global" | "project";
  project_id: string | null;
  project_slug: string | null;
  file_path: string;
  is_project_override: boolean;
  rules: BrandVoiceConfig;
}

export interface QARubricWeights {
  fact_accuracy: number;
  eeat_info_gain: number;
  geo_structure: number;
  brand_voice: number;
}

export interface QARubricThresholds {
  pass_threshold: number;
  revise_threshold: number;
}

export interface QARevisionGuardrails {
  max_qa_revisions: number;
  require_zero_hallucinations_for_pass: boolean;
  require_deterministic_pass: boolean;
  block_publish_with_placeholders: boolean;
  block_publish_on_unverified_high_risk_claims: boolean;
  require_independent_judge_for_publish: boolean;
}

export interface QADeterministicRules {
  max_title_len: number;
  max_meta_desc_len: number;
  word_count_tolerance_pct: number;
  forbid_links_in_headings: boolean;
  require_single_h1: boolean;
  require_valid_heading_hierarchy: boolean;
  forbid_production_notes_in_html: boolean;
  forbid_placeholders_in_meta_or_schema: boolean;
}

export interface QARubricConfig {
  weights: QARubricWeights;
  thresholds: QARubricThresholds;
  revision_guardrails: QARevisionGuardrails;
  deterministic_rules: QADeterministicRules;
}

export interface GradingRulesResponse {
  file_path: string;
  rubric: QARubricConfig;
  normalized_weights: Record<string, number>;
}

// ============================================================================
// Knowledge Hub, Skills, Rules & Stage Context
// ============================================================================
export type KnowledgeCategory = "knowledge" | "skill" | "rule" | "input_data";
export type KnowledgeScope = "project_wide" | "scoped";
export type ModuleId = "module_1" | "module_2" | "module_3" | "module_4";
export type KnowledgeSourceType =
  | "kb_file"
  | "brand_voice"
  | "qa_rubric"
  | "source_context"
  | "media_library"
  | "connector"
  | "system_skill";

export interface KnowledgeHubItem {
  id: string;
  title: string;
  category: KnowledgeCategory;
  source_type: KnowledgeSourceType;
  scope: KnowledgeScope;
  modules: ModuleId[];
  stages: number[];
  summary: string;
  file_path: string | null;
  filename: string | null;
  extension: string | null;
  size_bytes: number | null;
  editable: boolean;
  enabled: boolean;
  updated_at: string | null;
}

export interface StageAIModelInfo {
  task_key: string;
  label: string;
  provider: string;
  model: string;
  temperature: number | null;
  note: string;
  is_image_model: boolean;
}

export interface StageContextInfo {
  stage_number: number;
  module_id: ModuleId;
  module_name: string;
  name: string;
  description: string;
  ai_models: StageAIModelInfo[];
  applied_item_ids: string[];
}

export interface KnowledgeHubModuleMeta {
  id: ModuleId;
  name: string;
  short_name: string;
  stages: number[];
}

export interface KnowledgeHubResponse {
  project_id: string;
  project_slug: string;
  project_name: string;
  modules: KnowledgeHubModuleMeta[];
  items: KnowledgeHubItem[];
  stages: StageContextInfo[];
}

export interface KBFileDetailResponse {
  item: KnowledgeHubItem;
  content: string;
  is_binary_extracted: boolean;
}

// ============================================================================
// DAILY / WEEKLY AUTOMATIONS & WEB DASHBOARD BRIEFING
// ============================================================================

export type AutomationScope = "project" | "global";
export type AutomationCadence = "daily" | "weekly";
export type AutomationCategory = "monitoring" | "production" | "maintenance" | "briefing";
export type AutomationRunStatus = "queued" | "running" | "completed" | "skipped" | "failed";
export type AutomationTriggerType = "scheduled" | "misfire_catchup" | "manual";

export interface AutomationScheduleRead {
  id: string;
  project_id: string | null;
  project_slug: string | null;
  project_name: string | null;
  task_type: string;
  scope: AutomationScope;
  category: AutomationCategory;
  display_name: string;
  description: string;
  cadence: AutomationCadence;
  run_time: string;
  day_of_week: number | null;
  timezone: string;
  enabled: boolean;
  uses_ai: boolean;
  misfire_grace_minutes: number;
  max_daily_auto_usd: number;
  config: Record<string, unknown>;
  is_running: boolean;
  last_run_at: string | null;
  last_run_status: string | null;
  last_run_summary: string | null;
  next_run_at: string | null;
  updated_at: string;
}

export interface AutomationScheduleUpdatePayload {
  enabled?: boolean;
  cadence?: AutomationCadence;
  run_time?: string;
  day_of_week?: number | null;
  misfire_grace_minutes?: number;
  max_daily_auto_usd?: number;
  config?: Record<string, unknown>;
}

export interface AutomationRunRead {
  id: string;
  schedule_id: string;
  project_id: string | null;
  project_slug: string | null;
  project_name: string | null;
  task_type: string;
  display_name: string;
  trigger_type: AutomationTriggerType;
  status: AutomationRunStatus;
  summary_text: string;
  metrics: Record<string, unknown>;
  error_message: string | null;
  cost_usd: number;
  tokens_used: number;
  started_at: string;
  finished_at: string | null;
  duration_seconds: number | null;
}

export interface BriefingActionItem {
  severity: "critical" | "warning" | "info" | "success";
  project_slug: string | null;
  project_name: string | null;
  category: string;
  title: string;
  detail: string;
  suggested_nav: string;
}

export interface ProjectBriefingSummary {
  project_id: string;
  project_slug: string;
  project_name: string;
  domain: string;
  gsc_clicks_28d: number | null;
  gsc_clicks_change_pct: number | null;
  gsc_snapshot_date: string | null;
  critical_drop_count: number;
  content_decay_count: number;
  quick_win_count: number;
  cannibalization_count: number;
  canary_status: "OK" | "WARN" | "CRITICAL" | "NOT_RUN";
  canary_issues_count: number;
  canary_checked_at: string | null;
  competitor_new_urls: number;
  competitor_new_topics: string[];
  wp_published_synced_today: number;
  changelog_not_indexed_count: number;
  changelog_negative_count: number;
  pending_approval_count: number;
  pending_media_count: number;
  ready_to_push_count: number;
  stale_jobs_count: number;
  failed_jobs_count: number;
  internal_link_opportunities_count: number;
  today_spend_usd: number;
  today_tokens: number;
}

export interface DailyBriefingArtifact {
  generated_at: string;
  briefing_date: string;
  timezone: string;
  headline: string;
  executive_summary: string;
  ai_summary_used: boolean;
  total_projects: number;
  runs_today_total: number;
  runs_today_completed: number;
  runs_today_failed: number;
  runs_today_skipped: number;
  total_today_spend_usd: number;
  total_today_tokens: number;
  housekeeping_summary: string;
  connector_warnings: string[];
  action_items: BriefingActionItem[];
  projects: ProjectBriefingSummary[];
}

export interface AutomationSchedulerStatus {
  engine_running: boolean;
  timezone: string;
  active_run_count: number;
  enabled_schedules_count: number;
  total_schedules_count: number;
  runs_today_completed: number;
  runs_today_failed: number;
  runs_today_skipped: number;
  auto_spend_today_usd: number;
  auto_tokens_today: number;
  last_tick_at: string | null;
}

export interface AutomationOverviewResponse {
  status: AutomationSchedulerStatus;
  schedules: AutomationScheduleRead[];
  recent_runs: AutomationRunRead[];
  latest_briefing: DailyBriefingArtifact | null;
}

export interface AutomationRunNowResponse {
  schedule_id: string;
  task_type: string;
  started: boolean;
  message: string;
}

export interface AutomationCatchupResponse {
  triggered_count: number;
  schedule_ids: string[];
  message: string;
}

export interface ProjectAutomationSignalsResponse {
  project_id: string;
  project_slug: string;
  canary_check: {
    checked_at?: string;
    status?: string;
    ssl_days_remaining?: number | null;
    urls_checked?: number;
    critical_count?: number;
    high_count?: number;
    total_issues?: number;
    issues?: { severity: string; category: string; url: string; detail: string }[];
  } | null;
  queue_watchdog: {
    checked_at?: string;
    stale_hours_threshold?: number;
    stale_count?: number;
    stale_items?: { job_id: string; slug: string; status: string; age_hours: number }[];
    failed_count?: number;
    auto_retried_job_ids?: string[];
  } | null;
  internal_link_opportunities: {
    generated_at?: string;
    total_targets_scanned?: number;
    total_suggestions?: number;
    opportunities?: {
      target_url: string;
      target_slug: string;
      target_title: string;
      target_keyword: string;
      published_date: string;
      source_candidates: {
        source_url: string;
        source_title: string;
        suggested_anchor: string;
        relevance_score: number;
        reason: string;
      }[];
    }[];
  } | null;
}

// --- TOMEC APPROVAL PORTAL (hanhtomec.truongdx.id.vn) ---
export interface TomecGoogleDriveStatus {
  connected: boolean;
  has_client_secret: boolean;
  email: string;
  scopes: string[];
  has_refresh_token: boolean;
  expiry_date: string | null;
  error: string | null;
}

export interface TomecPortalConfig {
  project_id: string;
  project_slug: string;
  enabled: boolean;
  portal_base_url: string;
  default_writer: string;
  default_designer: string;
  drive_folder_id_or_path: string;
  doc_share_role: "reader" | "commenter";
  local_export_dir: string;
  auto_sync_published: boolean;
  last_portal_version: number | null;
  has_agent_token: boolean;
  agent_token_masked: string;
  google_drive: TomecGoogleDriveStatus;
}

export interface TomecPortalJobMeta {
  article_id?: number;
  code?: string;
  portal_status?:
    | "WAIT_DESIGN"
    | "WAIT_DESIGN_FIX"
    | "WAIT_CONTENT_PDF"
    | "WAIT_CONTENT_REVISE"
    | "WAIT_HANH"
    | "WAIT_BOSS"
    | "WAIT_SEO"
    | "PUBLISHED"
    | "CANCELLED"
    | string;
  portal_status_label?: string;
  portal_base_url?: string;
  writer?: string;
  designer?: string;
  review_round?: number;
  revision_count?: number;
  hanh_feedback?: string;
  hanh_fix_type?: "content" | "image" | "both" | "";
  design_note?: string;
  approved_at?: string;
  web_link?: string;
  published_date?: string;
  doc_link?: string;
  pdf_link?: string;
  image_link?: string;
  folder_link?: string;
  local_mirror_path?: string;
  pushed_at?: string;
  portal_updated_at?: string;
  last_synced_at?: string;
  feedback_handling?: string;
  publish_sync_error?: string;
  recent_logs?: {
    id: number;
    actor_role: string;
    actor_name: string;
    action: string;
    from_status: string;
    to_status: string;
    note: string;
    created_at: string;
  }[];
}

export interface TomecPortalTestResponse {
  ok: boolean;
  portal: { ok: boolean; detail: string; version?: number; last_code_num?: number };
  google_drive: { ok: boolean; detail: string; email?: string };
}

export interface TomecPortalPushResponse {
  ok: boolean;
  resubmitted: boolean;
  job: OrchestratorJobRecord;
  portal: TomecPortalJobMeta;
}

export interface TomecPortalSyncResponse {
  ok: boolean;
  enabled: boolean;
  unchanged?: boolean;
  version?: number;
  synced_count: number;
  changed_count: number;
  counts: Record<string, number>;
  items: {
    job_id: string;
    slug: string;
    portal: TomecPortalJobMeta;
    changed: boolean;
  }[];
}

export interface HandleHanhFeedbackResponse {
  ok: boolean;
  action: "ai_revise" | "manual_edit" | "fix_image";
  background_started: boolean;
  revision_notes?: string;
  job: OrchestratorJobRecord;
}




