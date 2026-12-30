import type {
  MediaLibraryConfig,
  ModuleResetPreview,
  ModuleResetResponse,
  ProjectModuleResetOverview,
  ProjectResetPreview, ProjectResetResponse,
  ResetModuleId,
  JobStrategyPlan, JobInput, URLCoverageArtifact,
  AICliLoginResponse,
  AIConfigResponse,
  AIDiscoverModelsResponse,
  AIProviderName,
  AITestConnectionResponse,
  ApprovalDetailResponse,
  ApprovalQueueItem,
  ConnectorMode,
  ConnectorName,
  GenerateArticleMediaResponse,
  GlobalDashboardResponse,
  HealthCheckResult,
  ImageGenerationConfig,
  ImageProvider,
  JobDetailResponse,
  JobListResponse,
  JobRecoveryResponse,
  KnowledgeBaseFileItem,
  MonitoringLatestResponse,
  AuditCapabilitiesResponse,
  WebsiteAuditOptions,
  WebsiteAuditRun,
  WebsiteAuditArtifact,
  WebsiteAuditPage,
  ReverifyItemResponse,
  OrchestratorJobRecord,
  ProjectConnectorRead,
  ProjectDashboardResponse,
  ProjectDetailResponse,
  ProjectListItem,
  RoadmapArtifact,
  RoadmapNodeUpdatePayload,
  SharedGoogleOAuthResourcesResponse,
  SharedGoogleOAuthStatus,
  StrategyStatusResponse,
  TestConnectionResponse,
  TopicalMapDraft,
  TopicalMapDraftUpdatePayload,
  TopicalMapResponse,
  UploadArticleMediaResponse,
  WritingRulesResponse,
  GradingRulesResponse,
  QARubricConfig,
  KnowledgeHubResponse,
  KnowledgeHubItem,
  KBFileDetailResponse,
  KnowledgeCategory,
  KnowledgeScope,
  ModuleId,
  AutomationOverviewResponse,
  AutomationScheduleRead,
  AutomationScheduleUpdatePayload,
  AutomationRunRead,
  AutomationRunNowResponse,
  AutomationCatchupResponse,
  DailyBriefingArtifact,
  ProjectAutomationSignalsResponse,
  HandleHanhFeedbackResponse,
  TomecPortalConfig,
  TomecPortalPushResponse,
  TomecPortalSyncResponse,
  TomecPortalTestResponse,
} from "@/types/api";

const API_BASE = "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {};
  if (!(init?.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }
  const resp = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...headers,
      ...(init?.headers as Record<string, string> | undefined),
    },
  });

  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errBody = await resp.json();
      if (typeof errBody?.detail === "string") {
        detail = errBody.detail;
      } else if (Array.isArray(errBody?.detail)) {
        detail = errBody.detail.map((e: { msg?: string }) => e.msg || JSON.stringify(e)).join("; ");
      }
    } catch {
      detail = resp.statusText || detail;
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

function parseFilenameFromDisposition(headerValue: string | null, fallback: string): string {
  if (!headerValue) return fallback;
  const utf8Match = headerValue.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim());
    } catch {
      // fall through to ascii filename
    }
  }
  const asciiMatch = headerValue.match(/filename="([^"]+)"|filename=([^;]+)/i);
  const raw = (asciiMatch?.[1] || asciiMatch?.[2] || "").trim();
  return raw || fallback;
}

async function downloadBinary(path: string, fallbackFilename: string): Promise<string> {
  const resp = await fetch(`${API_BASE}${path}`);
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errBody = await resp.json();
      if (typeof errBody?.detail === "string") {
        detail = errBody.detail;
      }
    } catch {
      detail = resp.statusText || detail;
    }
    throw new Error(detail);
  }
  const blob = await resp.blob();
  const filename = parseFilenameFromDisposition(
    resp.headers.get("Content-Disposition"),
    fallbackFilename
  );
  const url = window.URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => window.URL.revokeObjectURL(url), 1000);
  return filename;
}

export const api = {
  getMediaLibrary: (projectId: string) =>
    request<MediaLibraryConfig>(`/api/projects/${encodeURIComponent(projectId)}/media-library`),
  saveMediaLibrary: (projectId: string, body: { source_type: "google_drive" | "local"; drive_folder_url: string; local_folder_path: string; illustration_count: number }) =>
    request<MediaLibraryConfig>(`/api/projects/${encodeURIComponent(projectId)}/media-library`, { method: "PUT", body: JSON.stringify(body) }),
  syncMediaLibrary: (projectId: string) =>
    request<MediaLibraryConfig>(`/api/projects/${encodeURIComponent(projectId)}/media-library/sync`, { method: "POST" }),
  uploadMediaLogo: (projectId: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<MediaLibraryConfig>(`/api/projects/${encodeURIComponent(projectId)}/media-library/logo`, { method: "POST", body });
  },
  getSourceImageUrl: (projectId: string, fileId: string, original = false, download = false) => {
    const sp = new URLSearchParams();
    if (original) sp.set("original", "true");
    if (download) sp.set("download", "true");
    const qs = sp.toString() ? `?${sp.toString()}` : "";
    return `/api/projects/${encodeURIComponent(projectId)}/media-library/images/${encodeURIComponent(fileId)}${qs}`;
  },
  getMediaLogoUrl: (projectId: string, version?: string | null) =>
    `/api/projects/${encodeURIComponent(projectId)}/media-library/logo?v=${encodeURIComponent(version || "")}`,
  // Health
  health: () => request<{ status: string; ai_mode: string; version: string }>("/api/health"),

  // Projects CRUD
  listProjects: (includeArchived = false) =>
    request<ProjectListItem[]>(`/api/projects?include_archived=${includeArchived}`),

  getProject: (projectId: string) =>
    request<ProjectDetailResponse>(`/api/projects/${encodeURIComponent(projectId)}`),

  createProject: (body: {
    name: string;
    slug: string;
    domain: string;
    language?: string;
    country_code?: string;
    location_code?: number;
    daily_budget_usd?: number;
    business_description?: string;
    core_products_services?: string[];
    target_audience?: string;
    usp_and_proofs?: string[];
    negative_scope?: string[];
    competitor_domains?: string[];
  }) =>
    request<ProjectDetailResponse>("/api/projects", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateProject: (
    projectId: string,
    body: {
      name?: string;
      domain?: string;
      language?: string;
      country_code?: string;
      location_code?: number;
      status?: "active" | "archived";
      daily_budget_usd?: number;
      source_context?: Record<string, unknown>;
      brand_voice?: Record<string, unknown>;
    }
  ) =>
    request<ProjectDetailResponse>(`/api/projects/${encodeURIComponent(projectId)}`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  deleteProject: (projectId: string, opts?: { hard?: boolean; confirmDomain?: string }) => {
    const params = new URLSearchParams();
    if (opts?.hard) params.set("hard", "true");
    if (opts?.confirmDomain !== undefined) params.set("confirm_domain", opts.confirmDomain);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<{ project_id: string; slug: string; action: string; message: string }>(
      `/api/projects/${encodeURIComponent(projectId)}${qs}`,
      { method: "DELETE" }
    );
  },

  previewProjectReset: (projectId: string) =>
    request<ProjectResetPreview>(`/api/projects/${encodeURIComponent(projectId)}/reset-data`),

  resetProjectData: (projectId: string, confirmDomain: string) =>
    request<ProjectResetResponse>(`/api/projects/${encodeURIComponent(projectId)}/reset-data`, {
      method: "POST",
      body: JSON.stringify({ confirm_domain: confirmDomain }),
    }),

  previewModuleResets: (projectId: string) =>
    request<ProjectModuleResetOverview>(
      `/api/projects/${encodeURIComponent(projectId)}/reset-modules`
    ),

  previewModuleReset: (projectId: string, moduleId: ResetModuleId) =>
    request<ModuleResetPreview>(
      `/api/projects/${encodeURIComponent(projectId)}/reset-modules/${encodeURIComponent(moduleId)}`
    ),

  resetModuleData: (projectId: string, moduleId: ResetModuleId, confirmDomain: string) =>
    request<ModuleResetResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/reset-modules/${encodeURIComponent(moduleId)}`,
      {
        method: "POST",
        body: JSON.stringify({ confirm_domain: confirmDomain }),
      }
    ),

  upsertConnector: (
    projectId: string,
    connectorName: ConnectorName,
    body: {
      mode?: ConnectorMode;
      config?: Record<string, unknown>;
      credentials?: Record<string, unknown>;
      allow_auto_publish?: boolean;
    }
  ) =>
    request<ProjectConnectorRead>(
      `/api/projects/${encodeURIComponent(projectId)}/connectors/${connectorName}`,
      { method: "PUT", body: JSON.stringify(body) }
    ),

  uploadConnectorCredentials: (
    projectId: string,
    connectorName: "gsc" | "ga4" | "dataforseo",
    file: File
  ) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<ProjectConnectorRead>(
      `/api/projects/${encodeURIComponent(projectId)}/connectors/${connectorName}/upload-credentials`,
      { method: "POST", body: fd }
    );
  },

  testGoogleAds: (projectId: string) =>
    request<HealthCheckResult>(
      `/api/projects/${encodeURIComponent(projectId)}/connectors/dataforseo/google-ads/test`,
      { method: "POST" }
    ),

  testConnection: (projectId: string, connectorName?: ConnectorName) =>
    request<TestConnectionResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/test-connection`,
      {
        method: "POST",
        body: JSON.stringify(connectorName ? { connector_name: connectorName } : {}),
      }
    ),

  getSharedGoogleOAuthStatus: () =>
    request<SharedGoogleOAuthStatus>("/api/projects/shared-google-oauth/status"),

  getSharedGoogleOAuthResources: () =>
    request<SharedGoogleOAuthResourcesResponse>("/api/projects/shared-google-oauth/resources"),

  uploadKnowledgeBase: (projectId: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<KnowledgeBaseFileItem>(
      `/api/projects/${encodeURIComponent(projectId)}/knowledge-base/upload`,
      { method: "POST", body: fd }
    );
  },

  deleteKnowledgeBase: (projectId: string, filename: string) =>
    request<{ deleted: boolean; filename: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/knowledge-base/${encodeURIComponent(filename)}`,
      { method: "DELETE" }
    ),

  // Dashboard
  getGlobalDashboard: () => request<GlobalDashboardResponse>("/api/dashboard/global"),

  getProjectDashboard: (projectId: string, range: "7d" | "28d" | "90d" = "28d", refresh = false) =>
    request<ProjectDashboardResponse>(
      `/api/dashboard/projects/${encodeURIComponent(projectId)}?range=${range}${refresh ? "&refresh=true" : ""}`
    ),

  // Strategy
  getTopicalMap: (projectId: string) =>
    request<TopicalMapResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/topical-map`
    ),

  getStrategyStatus: (projectId: string) =>
    request<StrategyStatusResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/strategy/status`
    ),

  runStrategy: (
    projectId: string,
    body?: {
      from_stage?: number;
      to_stage?: number;
      auto_continue?: boolean;
      pause_after_stage3?: boolean;
      run_async?: boolean;
    }
  ) =>
    request<{
      project_id: string;
      job_id: string;
      status: string;
      executed_stages: number[];
      paused_at_checkpoint: string | null;
      message: string;
    }>(`/api/projects/${encodeURIComponent(projectId)}/strategy/run`, {
      method: "POST",
      body: JSON.stringify(
        body || { from_stage: 1, to_stage: 6, auto_continue: false, run_async: true }
      ),
    }),

  approveCheckpoint: (projectId: string, checkpoint: "checkpoint_1" | "checkpoint_2") =>
    request<{ project_id: string; checkpoint: string; approved: boolean; message: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/strategy/checkpoints/${checkpoint}/approve`,
      { method: "POST" }
    ),

  updateStrategyDraft: (projectId: string, body: TopicalMapDraftUpdatePayload) =>
    request<TopicalMapDraft>(
      `/api/projects/${encodeURIComponent(projectId)}/strategy/draft`,
      { method: "PUT", body: JSON.stringify(body) }
    ),

  updateRoadmapNode: (projectId: string, nodeId: string, body: RoadmapNodeUpdatePayload) =>
    request<RoadmapArtifact>(
      `/api/projects/${encodeURIComponent(projectId)}/strategy/roadmap/nodes/${encodeURIComponent(nodeId)}`,
      { method: "PATCH", body: JSON.stringify(body) }
    ),

  deleteRoadmapNode: (projectId: string, nodeId: string) =>
    request<RoadmapArtifact>(
      `/api/projects/${encodeURIComponent(projectId)}/strategy/roadmap/nodes/${encodeURIComponent(nodeId)}`,
      { method: "DELETE" }
    ),

  // Monitoring
  getAuditConfig: (projectId: string) =>
    request<{ project_id: string; options: WebsiteAuditOptions }>(`/api/projects/${encodeURIComponent(projectId)}/monitoring/audit-config`),
  saveAuditConfig: (projectId: string, options: WebsiteAuditOptions) =>
    request<{ options: WebsiteAuditOptions }>(`/api/projects/${encodeURIComponent(projectId)}/monitoring/audit-config`, { method: "PUT", body: JSON.stringify(options) }),
  listWebsiteAudits: (projectId: string) =>
    request<WebsiteAuditRun[]>(`/api/projects/${encodeURIComponent(projectId)}/monitoring/audits`),
  startWebsiteAudit: (projectId: string, options: WebsiteAuditOptions) =>
    request<WebsiteAuditRun>(`/api/projects/${encodeURIComponent(projectId)}/monitoring/audits`, { method: "POST", body: JSON.stringify(options) }),
  getWebsiteAudit: (projectId: string, runId: string) =>
    request<{ run: WebsiteAuditRun; artifact: WebsiteAuditArtifact | null }>(`/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}`),
  controlWebsiteAudit: (projectId: string, runId: string, action: "pause" | "cancel" | "resume") =>
    request<WebsiteAuditRun>(`/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/control?action=${action}`, { method: "POST" }),
  getAuditEvidence: (projectId: string, runId: string, url: string) =>
    request<{ page: WebsiteAuditPage; checks: { rule_id: string; status: string; observed: unknown; expected: unknown }[] }>(`/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/evidence?url=${encodeURIComponent(url)}`),
  getAuditPages: (projectId: string, runId: string, offset = 0, q = "", source = "", state = "", template = "", sort = "") =>
    request<{ total: number; items: WebsiteAuditPage[] }>(
      `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/pages?${new URLSearchParams({ offset: String(offset), q, source, state, template, sort })}`
    ),
  exportAuditPagesCsvUrl: (projectId: string, runId: string, q = "", source = "", state = "", template = "") =>
    `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/pages/export.csv?${new URLSearchParams({ q, source, state, template })}`,
  exportAuditLinksCsvUrl: (projectId: string, runId: string) =>
    `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/exports/links.csv`,
  exportAuditImagesCsvUrl: (projectId: string, runId: string) =>
    `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/exports/images.csv`,
  exportAuditChecklistCsvUrl: (projectId: string, runId: string) =>
    `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/exports/checklist.csv`,
  exportAuditReportMdUrl: (projectId: string, runId: string) =>
    `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/exports/report.md`,
  exportAuditItTicketMdUrl: (projectId: string, runId: string) =>
    `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/exports/it-ticket.md`,
  getAuditReportMd: (projectId: string, runId: string) =>
    request<{ filename: string; markdown: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/exports/report.md?as_json=true`
    ),
  getAuditItTicketMd: (projectId: string, runId: string) =>
    request<{ filename: string; markdown: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/exports/it-ticket.md?as_json=true`
    ),
  getAuditCapabilities: (projectId: string) =>
    request<AuditCapabilitiesResponse>(`/api/projects/${encodeURIComponent(projectId)}/monitoring/audit-capabilities`),
  reverifyAuditItem: (projectId: string, runId: string, body: { code: string; urls?: string[]; max_urls?: number }) =>
    request<ReverifyItemResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/reverify`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  bulkUpdateAuditFindings: (
    projectId: string,
    runId: string,
    body: { finding_ids: string[]; status: "OPEN" | "ACKNOWLEDGED" | "IN_PROGRESS" | "FIXED_PENDING_VERIFY" | "ACCEPTED_RISK" }
  ) =>
    request<{ updated: number; skipped: number; status: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/findings-bulk`,
      { method: "PATCH", body: JSON.stringify(body) }
    ),
  recheckWebsiteAudit: (projectId: string, runId: string) =>
    request<WebsiteAuditRun>(
      `/api/projects/${encodeURIComponent(projectId)}/monitoring/audits/${encodeURIComponent(runId)}/recheck`,
      { method: "POST" }
    ),
  createChangeLogEntry: (projectId: string, body: { url: string; action_type: "NEW" | "REFRESH" | "MERGE"; deployed_date?: string; notes?: string }) =>
    request<unknown>(`/api/projects/${encodeURIComponent(projectId)}/monitoring/changelog`, { method: "POST", body: JSON.stringify(body) }),
  getMonitoringLatest: (projectId: string) =>
    request<MonitoringLatestResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/monitoring/latest`
    ),

  runMonitoring: (
    projectId: string,
    body?: { compare_mode?: "prev" | "yoy"; with_cwv?: boolean; include_ga4?: boolean; send_notifications?: boolean; run_async?: boolean }
  ) =>
    request<{
      project_id: string;
      job_id: string;
      status: string;
      run_date: string;
      message: string;
    }>(`/api/projects/${encodeURIComponent(projectId)}/monitoring/run`, {
      method: "POST",
      body: JSON.stringify(body || { compare_mode: "prev", with_cwv: true, include_ga4: true, send_notifications: false, run_async: false }),
    }),

  // Approvals (3-step gated workflow: Content -> Media -> CMS Push)
  listApprovals: (
    projectId?: string | null,
    stage?: "all" | "content" | "media" | "publish"
  ) => {
    const sp = new URLSearchParams();
    if (projectId) sp.set("project_id", projectId);
    if (stage && stage !== "all") sp.set("stage", stage);
    const qs = sp.toString() ? `?${sp.toString()}` : "";
    return request<ApprovalQueueItem[]>(`/api/approvals${qs}`);
  },

  getApprovalDetail: (jobId: string) =>
    request<ApprovalDetailResponse>(`/api/approvals/${encodeURIComponent(jobId)}`),

  approveContent: (
    jobId: string,
    body?: {
      confirm_same_provider_qa?: boolean;
      notes?: string;
    }
  ) =>
    request<{ job: OrchestratorJobRecord }>(
      `/api/approvals/${encodeURIComponent(jobId)}/approve-content`,
      {
        method: "POST",
        body: JSON.stringify(body || {}),
      }
    ),

  reopenContent: (jobId: string, notes = "") =>
    request<OrchestratorJobRecord>(
      `/api/approvals/${encodeURIComponent(jobId)}/reopen-content`,
      {
        method: "POST",
        body: JSON.stringify({ notes }),
      }
    ),

  approveMedia: (
    jobId: string,
    body?: {
      allow_missing_real_photos?: boolean;
      notes?: string;
    }
  ) =>
    request<{ job: OrchestratorJobRecord }>(
      `/api/approvals/${encodeURIComponent(jobId)}/approve-media`,
      {
        method: "POST",
        body: JSON.stringify(body || {}),
      }
    ),

  runInternalLinks: (jobId: string) =>
    request<{
      job_id: string;
      inserted_count: number;
      stats: Record<string, unknown>;
      extracted_links: Array<{
        href: string;
        anchor_text: string;
        in_heading: boolean;
        valid: boolean;
        reason: string;
      }>;
    }>(`/api/approvals/${encodeURIComponent(jobId)}/internal-links`, {
      method: "POST",
    }),

  runOptionalQa: (jobId: string) =>
    request<{
      job: OrchestratorJobRecord;
      qa_report: NonNullable<ApprovalDetailResponse["qa_report"]>;
    }>(`/api/approvals/${encodeURIComponent(jobId)}/run-qa`, {
      method: "POST",
    }),

  replanArticleMedia: (jobId: string) =>
    request<ApprovalDetailResponse>(
      `/api/approvals/${encodeURIComponent(jobId)}/media/replan`,
      { method: "POST" }
    ),

  approveJob: (
    jobId: string,
    body?: {
      mode?: "draft" | "publish";
      confirm_live_publish?: boolean;
      confirm_same_provider_qa?: boolean;
      verify_public_readback?: boolean;
      notes?: string;
    }
  ) =>
    request<{
      job: OrchestratorJobRecord;
      changelog_entry_id: string | null;
      cms_post_id: number | null;
      cms_edit_url: string | null;
      cms_status: string | null;
    }>(`/api/approvals/${encodeURIComponent(jobId)}/approve`, {
      method: "POST",
      body: JSON.stringify(body || { mode: "draft" }),
    }),

  updateApprovalContent: (
    jobId: string,
    body: {
      markdown_content?: string;
      placeholder_replacements?: Record<string, string>;
      seo_title?: string;
      meta_description?: string;
      notes?: string;
    }
  ) =>
    request<ApprovalDetailResponse>(
      `/api/approvals/${encodeURIComponent(jobId)}/content`,
      {
        method: "PUT",
        body: JSON.stringify(body),
      }
    ),

  verifyLivePublication: (jobId: string, verifyHttp = true) =>
    request<OrchestratorJobRecord>(
      `/api/approvals/${encodeURIComponent(jobId)}/verify-live`,
      {
        method: "POST",
        body: JSON.stringify({ verify_http: verifyHttp }),
      }
    ),

  reviseJob: (jobId: string, body: { notes: string[]; rerun?: boolean; run_async?: boolean }) =>
    request<{ result: { job: OrchestratorJobRecord }; background_started: boolean }>(
      `/api/approvals/${encodeURIComponent(jobId)}/revise`,
      { method: "POST", body: JSON.stringify(body) }
    ),

  rejectJob: (jobId: string, reason: string) =>
    request<{ job: OrchestratorJobRecord }>(
      `/api/approvals/${encodeURIComponent(jobId)}/reject`,
      { method: "POST", body: JSON.stringify({ reason }) }
    ),

  getArticleMediaUrl: (jobId: string, filename: string, version?: number | string) => {
    const cleanName = filename.split("/").pop() || filename;
    const qs = version ? `?v=${encodeURIComponent(String(version))}` : "";
    return `${API_BASE}/api/approvals/${encodeURIComponent(jobId)}/media/file/${encodeURIComponent(cleanName)}${qs}`;
  },

  getArticleExportUrl: (
    jobId: string,
    format: "docx" | "pdf",
    includeMetadata = true
  ) =>
    `${API_BASE}/api/approvals/${encodeURIComponent(jobId)}/export?format=${format}&include_metadata=${includeMetadata ? "true" : "false"}`,

  downloadArticleExport: (
    jobId: string,
    format: "docx" | "pdf",
    includeMetadata = true
  ) =>
    downloadBinary(
      `/api/approvals/${encodeURIComponent(jobId)}/export?format=${format}&include_metadata=${includeMetadata ? "true" : "false"}`,
      `${jobId}.${format}`
    ),

  downloadArticleMediaFile: (
    jobId: string,
    filename: string,
    format: "original" | "png" | "jpg" = "original"
  ) => {
    const cleanName = filename.split("/").pop() || filename;
    const sp = new URLSearchParams({ download: "true", format });
    const fallback =
      format === "original"
        ? cleanName
        : `${cleanName.replace(/\.[^.]+$/, "")}.${format}`;
    return downloadBinary(
      `/api/approvals/${encodeURIComponent(jobId)}/media/file/${encodeURIComponent(cleanName)}?${sp.toString()}`,
      fallback
    );
  },

  downloadAllArticleMedia: (
    jobId: string,
    format: "original" | "png" | "jpg" = "original"
  ) => {
    const sp = new URLSearchParams({ format });
    return downloadBinary(
      `/api/approvals/${encodeURIComponent(jobId)}/media/download-all?${sp.toString()}`,
      `${jobId}-images.zip`
    );
  },

  generateArticleMedia: (
    jobId: string,
    body?: {
      asset_ids?: string[];
      include_real_photo_placeholder?: boolean;
      force_regenerate?: boolean;
      provider?: ImageProvider | null;
      model?: string | null;
      prompt_override?: string | null;
      reference_image_ids?: Record<string, string[]>;
      thumbnail_text?: string | null;
    }
  ) =>
    request<GenerateArticleMediaResponse>(
      `/api/approvals/${encodeURIComponent(jobId)}/media/generate`,
      { method: "POST", body: JSON.stringify(body || {}) }
    ),

  uploadArticleMedia: (jobId: string, assetId: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<UploadArticleMediaResponse>(
      `/api/approvals/${encodeURIComponent(jobId)}/media/${encodeURIComponent(assetId)}/upload`,
      { method: "POST", body: fd }
    );
  },

  deleteArticleMedia: (jobId: string, assetId: string) =>
    request<UploadArticleMediaResponse>(
      `/api/approvals/${encodeURIComponent(jobId)}/media/${encodeURIComponent(assetId)}`,
      { method: "DELETE" }
    ),

  reconcileURLs: (id: string) => request<URLCoverageArtifact>(`/api/projects/${encodeURIComponent(id)}/strategy/url-coverage/reconcile`, { method: "POST" }),
  classifyURL: (id: string, url: string, cluster_id: string) => request<URLCoverageArtifact>(`/api/projects/${encodeURIComponent(id)}/strategy/url-coverage/classify`, { method: "PUT", body: JSON.stringify({ url, cluster_id }) }),
  preflightJob: (body: { project_id: string; items: JobInput[] }) => request<JobStrategyPlan>("/api/jobs/preflight", { method: "POST", body: JSON.stringify(body) }),

  // Jobs
  listJobs: (params?: { projectId?: string | null; status?: string | null }) => {
    const sp = new URLSearchParams();
    if (params?.projectId) sp.set("project_id", params.projectId);
    if (params?.status && params.status !== "ALL") sp.set("status", params.status);
    const qs = sp.toString() ? `?${sp.toString()}` : "";
    return request<JobListResponse>(`/api/jobs${qs}`);
  },

  getJobDetail: (jobId: string) =>
    request<JobDetailResponse>(`/api/jobs/${encodeURIComponent(jobId)}`),

  createJobs: (body: {
    project_id: string;
    items?: JobInput[];
    node_ids?: string[];
    sprint_week?: number;
    from_latest_tickets?: boolean;
    auto_process?: boolean;
    run_async?: boolean;
  }) =>
    request<{
      project_id: string;
      created_jobs: OrchestratorJobRecord[];
      skipped_duplicates: { url?: string; reason?: string; conflicting_job_id?: string }[];
      background_started: boolean;
    }>("/api/jobs/create", { method: "POST", body: JSON.stringify(body) }),

  retryJob: (jobId: string, runAsync = true, mode: "resume" | "repair" = "resume") =>
    request<OrchestratorJobRecord>(
      `/api/jobs/${encodeURIComponent(jobId)}/retry?run_async=${runAsync}&mode=${mode}`,
      { method: "POST" }
    ),

  rewriteJobFromScratch: (
    jobId: string,
    body?: { auto_start?: boolean; run_async?: boolean; reason?: string }
  ) =>
    request<JobRecoveryResponse>(
      `/api/jobs/${encodeURIComponent(jobId)}/rewrite-from-scratch`,
      {
        method: "POST",
        body: JSON.stringify(body || { auto_start: true, run_async: true }),
      }
    ),

  returnJobToStrategy: (jobId: string, body?: { reason?: string }) =>
    request<JobRecoveryResponse>(
      `/api/jobs/${encodeURIComponent(jobId)}/return-to-strategy`,
      {
        method: "POST",
        body: JSON.stringify(body || {}),
      }
    ),

  // AI Router Config (STRICTLY gemini | codex)
  getAIConfig: (
    projectId?: string | null,
    opts?: { checkAccounts?: boolean; includeUsage?: boolean }
  ) => {
    const sp = new URLSearchParams();
    if (projectId) sp.set("project_id", projectId);
    if (opts?.checkAccounts) sp.set("check_accounts", "true");
    if (opts?.includeUsage) sp.set("include_usage", "true");
    const qs = sp.toString() ? `?${sp.toString()}` : "";
    return request<AIConfigResponse>(`/api/ai-config${qs}`);
  },

  updateAIConfig: (body: {
    default_fallback_enabled?: boolean;
    max_daily_usd_budget?: number;
    project_id?: string | null;
    providers?: Partial<
      Record<
        AIProviderName,
        {
          default_model?: string;
          fast_model?: string;
          embedding_model?: string;
        }
      >
    >;
    tasks?: Record<
      string,
      {
        provider: AIProviderName;
        model: string;
        temperature?: number | null;
      }
    >;
    image_generation?: Partial<ImageGenerationConfig>;
  }) =>
    request<AIConfigResponse>("/api/ai-config", {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  updateAICredentials: (body: {
    gemini_api_key?: string | null;
    codex_api_key?: string | null;
    codex_base_url?: string | null;
    gemini_auth_mode?: "api_key" | "antigravity" | null;
    codex_auth_mode?: "api_key" | "chatgpt" | null;
    antigravity_cli_path?: string | null;
    codex_cli_path?: string | null;
    sync_recommended_models?: boolean;
    clear_gemini_key?: boolean;
    clear_codex_key?: boolean;
    clear_codex_base_url?: boolean;
  }) =>
    request<AIConfigResponse>("/api/ai-config/credentials", {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  triggerAICliLogin: (provider: AIProviderName) =>
    request<AICliLoginResponse>("/api/ai-config/cli-login", {
      method: "POST",
      body: JSON.stringify({ provider }),
    }),

  testAIConnection: (provider?: AIProviderName | null) =>
    request<AITestConnectionResponse>("/api/ai-config/test-connection", {
      method: "POST",
      body: JSON.stringify(provider ? { provider } : {}),
    }),

  discoverAIModels: (provider?: AIProviderName | null) =>
    request<AIDiscoverModelsResponse>("/api/ai-config/discover-models", {
      method: "POST",
      body: JSON.stringify(provider ? { provider } : {}),
    }),

  // Writing & Grading Rules
  getWritingRules: (projectId?: string | null) => {
    const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
    return request<WritingRulesResponse>(`/api/rules/writing${qs}`);
  },

  updateWritingRules: (body: { project_id?: string | null; rules: Record<string, unknown> }) =>
    request<WritingRulesResponse>("/api/rules/writing", {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  getGradingRules: () => request<GradingRulesResponse>("/api/rules/grading"),

  updateGradingRules: (rubric: QARubricConfig) =>
    request<GradingRulesResponse>("/api/rules/grading", {
      method: "PUT",
      body: JSON.stringify({ rubric }),
    }),

  // Knowledge Hub, Skills, Rules & Stage Context
  getKnowledgeHub: (projectId: string) =>
    request<KnowledgeHubResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/knowledge-hub`
    ),

  getKBFileDetail: (projectId: string, filename: string) =>
    request<KBFileDetailResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/knowledge-hub/files/${encodeURIComponent(filename)}`
    ),

  updateKBFile: (
    projectId: string,
    filename: string,
    body: {
      content?: string;
      title?: string;
      category?: KnowledgeCategory;
      scope?: KnowledgeScope;
      modules?: ModuleId[];
      stages?: number[];
      summary?: string;
      enabled?: boolean;
    }
  ) =>
    request<KBFileDetailResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/knowledge-hub/files/${encodeURIComponent(filename)}`,
      { method: "PUT", body: JSON.stringify(body) }
    ),

  createKBFile: (
    projectId: string,
    body: {
      filename: string;
      title?: string;
      content: string;
      category: KnowledgeCategory;
      scope: KnowledgeScope;
      modules: ModuleId[];
      stages: number[];
      summary?: string;
    }
  ) =>
    request<KBFileDetailResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/knowledge-hub/files`,
      { method: "POST", body: JSON.stringify(body) }
    ),

  updateKnowledgeItemMetadata: (
    projectId: string,
    itemId: string,
    body: {
      title?: string;
      category?: KnowledgeCategory;
      scope?: KnowledgeScope;
      modules?: ModuleId[];
      stages?: number[];
      summary?: string;
      enabled?: boolean;
    }
  ) =>
    request<KnowledgeHubItem>(
      `/api/projects/${encodeURIComponent(projectId)}/knowledge-hub/items/${encodeURIComponent(itemId)}`,
      { method: "PUT", body: JSON.stringify(body) }
    ),

  // Daily / Weekly Automations & Web Dashboard Briefing
  getAutomationOverview: (projectId: string | null = null, runsLimit = 60) => {
    const sp = new URLSearchParams({ runs_limit: String(runsLimit) });
    if (projectId) sp.set("project_id", projectId);
    return request<AutomationOverviewResponse>(`/api/automations/overview?${sp.toString()}`);
  },

  updateAutomationSchedule: (scheduleId: string, body: AutomationScheduleUpdatePayload) =>
    request<AutomationScheduleRead>(`/api/automations/schedules/${encodeURIComponent(scheduleId)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  runAutomationNow: (scheduleId: string) =>
    request<AutomationRunNowResponse>(
      `/api/automations/schedules/${encodeURIComponent(scheduleId)}/run-now`,
      { method: "POST" }
    ),

  triggerDueAutomations: (projectId: string | null = null) => {
    const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
    return request<AutomationCatchupResponse>(`/api/automations/run-due${qs}`, {
      method: "POST",
    });
  },

  listAutomationRuns: (projectId: string | null = null, statusFilter = "all", limit = 80) => {
    const sp = new URLSearchParams({ limit: String(limit) });
    if (projectId) sp.set("project_id", projectId);
    if (statusFilter && statusFilter !== "all") sp.set("status", statusFilter);
    return request<AutomationRunRead[]>(`/api/automations/runs?${sp.toString()}`);
  },

  getLatestBriefing: () => request<DailyBriefingArtifact | null>("/api/automations/briefing/latest"),

  refreshDailyBriefing: (useAiSummary = false) =>
    request<DailyBriefingArtifact>(
      `/api/automations/briefing/refresh?use_ai_summary=${useAiSummary ? "true" : "false"}`,
      { method: "POST" }
    ),

  getProjectAutomationSignals: (projectId: string) =>
    request<ProjectAutomationSignalsResponse>(
      `/api/automations/projects/${encodeURIComponent(projectId)}/signals`
    ),

  // TOMEC Approval Portal (hanhtomec.truongdx.id.vn) & Google Drive OAuth
  getTomecPortalConfig: (projectId: string) =>
    request<TomecPortalConfig>(
      `/api/projects/${encodeURIComponent(projectId)}/tomec-portal/config`
    ),

  updateTomecPortalConfig: (
    projectId: string,
    body: {
      enabled?: boolean;
      portal_base_url?: string;
      default_writer?: string;
      default_designer?: string;
      drive_folder_id_or_path?: string;
      doc_share_role?: "reader" | "commenter";
      local_export_dir?: string;
      auto_sync_published?: boolean;
      agent_token?: string;
    }
  ) =>
    request<TomecPortalConfig>(
      `/api/projects/${encodeURIComponent(projectId)}/tomec-portal/config`,
      { method: "PUT", body: JSON.stringify(body) }
    ),

  testTomecPortalConnection: (projectId: string) =>
    request<TomecPortalTestResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/tomec-portal/test`,
      { method: "POST" }
    ),

  getTomecGoogleDriveAuthUrl: (projectId: string) =>
    request<{ auth_url: string; redirect_uri: string; project_id: string }>(
      `/api/projects/${encodeURIComponent(projectId)}/tomec-portal/google-drive/auth-url`
    ),

  disconnectTomecGoogleDrive: (projectId: string) =>
    request<{ ok: boolean; disconnected: boolean }>(
      `/api/projects/${encodeURIComponent(projectId)}/tomec-portal/google-drive/disconnect`,
      { method: "POST" }
    ),

  syncProjectTomecPortal: (
    projectId: string,
    body?: { job_ids?: string[]; include_logs?: boolean; force?: boolean }
  ) =>
    request<TomecPortalSyncResponse>(
      `/api/projects/${encodeURIComponent(projectId)}/tomec-portal/sync`,
      { method: "POST", body: JSON.stringify(body || { force: true }) }
    ),

  pushJobToTomecPortal: (
    jobId: string,
    body?: { writer?: string; designer?: string; note?: string }
  ) =>
    request<TomecPortalPushResponse>(
      `/api/approvals/${encodeURIComponent(jobId)}/push-tomec-portal`,
      { method: "POST", body: JSON.stringify(body || {}) }
    ),

  syncJobTomecPortal: (jobId: string, includeLogs = true) =>
    request<TomecPortalSyncResponse>(
      `/api/approvals/${encodeURIComponent(jobId)}/sync-tomec-portal?include_logs=${includeLogs ? "true" : "false"}`,
      { method: "POST" }
    ),

  handleHanhFeedback: (
    jobId: string,
    body: { action: "ai_revise" | "manual_edit" | "fix_image"; extra_notes?: string }
  ) =>
    request<HandleHanhFeedbackResponse>(
      `/api/approvals/${encodeURIComponent(jobId)}/handle-hanh-feedback`,
      { method: "POST", body: JSON.stringify(body) }
    ),
};
