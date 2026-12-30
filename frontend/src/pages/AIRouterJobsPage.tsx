import { displayLabel, TASK_DESCRIPTIONS, diagnosticText } from "@/lib/labels";
import React, { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  ExternalLink,
  Eye,
  EyeOff,
  Image as ImageIcon,
  KeyRound,
  LogIn,
  Map as MapIcon,
  Pencil,
  Play,
  PlugZap,
  Radio,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Undo2,
  UserCheck,
  XCircle,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { api } from "@/lib/api";
import { JobDiagnostics } from "@/components/jobs/JobDiagnostics";
import { LiveJobProgressCard, type LiveLogEntry } from "@/components/jobs/LiveJobProgressCard";
import { WritingRulesDialog } from "@/components/rules/WritingRulesDialog";
import { ModuleResetDialog } from "@/components/projects/ModuleResetDialog";
import { StageContextBar } from "@/components/knowledge/StageContextBar";
import { ArticleVisualPreview } from "@/components/articles/ArticleVisualPreview";
import { ArticleExportButtons } from "@/components/articles/ArticleExportButtons";
import { cn, formatDateTime, JOB_STATUS_META } from "@/lib/utils";
import { getJobRecordStageMeta } from "@/lib/workflow";
import type {
  AIProviderName,
  AITaskConfig,
  HealthCheckResult,
  ImageGenerationConfig,
  ImageProvider,
  OrchestratorJobRecord,
} from "@/types/api";

interface AIRouterJobsPageProps {
  mode?: "writing" | "settings" | "all";
  selectedProjectId: string | null;
  focusedJobId?: string | null;
  onClearFocusJob?: () => void;
  onOpenApprovals: (jobId: string) => void;
  onNavigateToStrategy?: () => void;
  onNavigateToSettings?: () => void;
}



export function AIRouterJobsPage({
  mode = "all",
  selectedProjectId,
  focusedJobId,
  onClearFocusJob,
  onOpenApprovals,
  onNavigateToStrategy,
  onNavigateToSettings,
}: AIRouterJobsPageProps) {
  const showSettings = mode === "all" || mode === "settings";
  const showWriting = mode === "all" || mode === "writing";
  const qc = useQueryClient();

  // --- PART 0: AI PROVIDER CONNECTIONS (GEMINI/ANTIGRAVITY & CHATGPT/CODEX) ---
  const [geminiTab, setGeminiTab] = useState<"api_key" | "antigravity">("api_key");
  const [codexTab, setCodexTab] = useState<"api_key" | "chatgpt">("api_key");
  const [geminiKeyInput, setGeminiKeyInput] = useState("");
  const [codexKeyInput, setCodexKeyInput] = useState("");
  const [codexBaseUrlInput, setCodexBaseUrlInput] = useState("");
  const [agyCliPathInput, setAgyCliPathInput] = useState("");
  const [codexCliPathInput, setCodexCliPathInput] = useState("");
  const [showGeminiKey, setShowGeminiKey] = useState(false);
  const [showCodexKey, setShowCodexKey] = useState(false);
  const [credNotice, setCredNotice] = useState<{ type: "ok" | "err"; msg: string } | null>(null);
  const [testResults, setTestResults] = useState<Record<string, HealthCheckResult>>({});
  const [testingProvider, setTestingProvider] = useState<AIProviderName | "all" | null>(null);
  const initializedTabsRef = useRef(false);

  // --- PART A: DUAL-AI CONFIG STATE (STRICTLY GEMINI | CODEX) ---
  const [tasksDraft, setTasksDraft] = useState<Record<string, AITaskConfig>>({});
  const [providersDraft, setProvidersDraft] = useState<
    Record<AIProviderName, { default_model: string; fast_model: string; embedding_model: string }>
  >({
    gemini: {
      default_model: "gemini-3.8-flash",
      fast_model: "gemini-3.8-flash",
      embedding_model: "gemini-embedding-001",
    },
    codex: {
      default_model: "gpt-5.4",
      fast_model: "gpt-5.4-mini",
      embedding_model: "text-embedding-3-small",
    },
  });
  const [customModelInputs, setCustomModelInputs] = useState<Record<string, boolean>>({});
  const [fallbackEnabled, setFallbackEnabled] = useState(true);
  const [dailyBudget, setDailyBudget] = useState("10");
  const [imageCfgDraft, setImageCfgDraft] = useState<ImageGenerationConfig>({
    mode: "generate",
    provider: "gemini_imagen",
    gemini_model: "gemini-nano-banana-3",
    openai_model: "gpt-image-2.6-sunburst",
    fallback_enabled: true,
    max_width: 1200,
    quality: 82,
  });
  const [aiNotice, setAiNotice] = useState<{ type: "ok" | "err"; msg: string } | null>(null);

  // --- PART B: JOB MONITOR & SSE STREAM STATE ---
  const [statusFilter, setStatusFilter] = useState("WRITING_QUEUE");
  const [showArchivedResets, setShowArchivedResets] = useState(false);
  const [jobNotice, setJobNotice] = useState<{
    type: "ok" | "err";
    msg: string;
    showStrategyLink?: boolean;
  } | null>(null);
  const [streamingJobId, setStreamingJobId] = useState<string | null>(null);
  const [previewJobId, setPreviewJobId] = useState<string | null>(focusedJobId || null);
  const [streamConnected, setStreamConnected] = useState(false);
  const [liveLogs, setLiveLogs] = useState<LiveLogEntry[]>([]);
  const [writingRulesOpen, setWritingRulesOpen] = useState(false);
  const [contentResetOpen, setContentResetOpen] = useState(false);
  const eventSourceRef = useRef<EventSource | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const logSeqRef = useRef(0);

  const writingRulesQuery = useQuery({
    queryKey: ["writing-rules", selectedProjectId],
    queryFn: () => api.getWritingRules(selectedProjectId),
    enabled: showWriting,
  });

  const aiConfigQuery = useQuery({
    queryKey: ["ai-config", selectedProjectId],
    queryFn: () =>
      api.getAIConfig(selectedProjectId, { checkAccounts: true, includeUsage: true }),
  });

  const jobsQuery = useQuery({
    queryKey: ["jobs", selectedProjectId, statusFilter === "WRITING_QUEUE" ? "ALL" : statusFilter],
    queryFn: () =>
      api.listJobs({
        projectId: selectedProjectId,
        status: statusFilter === "WRITING_QUEUE" ? "ALL" : statusFilter,
      }),
    refetchInterval: 5_000,
  });

  useEffect(() => {
    const cfg = aiConfigQuery.data;
    if (!cfg) return;
    setTasksDraft(cfg.tasks);
    if (cfg.providers?.gemini && cfg.providers?.codex) {
      setProvidersDraft({
        gemini: {
          default_model: cfg.providers.gemini.default_model,
          fast_model: cfg.providers.gemini.fast_model,
          embedding_model: cfg.providers.gemini.embedding_model,
        },
        codex: {
          default_model: cfg.providers.codex.default_model,
          fast_model: cfg.providers.codex.fast_model,
          embedding_model: cfg.providers.codex.embedding_model,
        },
      });
    }
    setFallbackEnabled(cfg.default_fallback_enabled);
    setDailyBudget(String(cfg.max_daily_usd_budget));
    if (cfg.image_generation) {
      setImageCfgDraft(cfg.image_generation);
    }
    setCodexBaseUrlInput(cfg.provider_status?.codex?.base_url || "");
    if (!initializedTabsRef.current && cfg.provider_status) {
      setGeminiTab(
        cfg.provider_status.gemini?.auth_mode === "antigravity" ? "antigravity" : "api_key"
      );
      setCodexTab(
        cfg.provider_status.codex?.auth_mode === "chatgpt" ? "chatgpt" : "api_key"
      );
      initializedTabsRef.current = true;
    }
  }, [aiConfigQuery.data]);

  const saveCredentialsMutation = useMutation({
    mutationFn: (payload: {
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
      test_after?: AIProviderName;
      discover_after?: AIProviderName;
    }) => {
      const { test_after: _t, discover_after: _d, ...apiBody } = payload;
      return api.updateAICredentials(apiBody);
    },
    onSuccess: (_res, variables) => {
      qc.invalidateQueries({ queryKey: ["ai-config"] });
      qc.invalidateQueries({ queryKey: ["health"] });
      if (variables.gemini_api_key) setGeminiKeyInput("");
      if (variables.codex_api_key) setCodexKeyInput("");
      const switchedAccount =
        variables.gemini_auth_mode === "antigravity"
          ? "Đã kích hoạt tài khoản Google Antigravity và đồng bộ mô hình (áp dụng ngay lập tức)."
          : variables.codex_auth_mode === "chatgpt"
          ? "Đã kích hoạt tài khoản ChatGPT (công cụ Codex trên máy) và đồng bộ mô hình (áp dụng ngay lập tức)."
          : "Đã mã hóa & lưu kết nối AI (áp dụng ngay lập tức, không cần khởi động lại máy chủ).";
      setCredNotice({
        type: "ok",
        msg: switchedAccount,
      });
      if (variables.test_after) {
        testConnectionMutation.mutate(variables.test_after);
      }
      if (variables.discover_after) {
        discoverModelsMutation.mutate(variables.discover_after);
      }
    },
    onError: (err: Error) => setCredNotice({ type: "err", msg: `Lỗi lưu kết nối AI: ${err.message}` }),
  });

  const cliLoginMutation = useMutation({
    mutationFn: (provider: AIProviderName) => api.triggerAICliLogin(provider),
    onSuccess: (res) => {
      setCredNotice({
        type: res.started ? "ok" : "err",
        msg: res.message,
      });
    },
    onError: (err: Error) =>
      setCredNotice({ type: "err", msg: `Lỗi mở đăng nhập công cụ dòng lệnh: ${err.message}` }),
  });

  const testConnectionMutation = useMutation({
    mutationFn: (provider: AIProviderName | "all") => {
      setTestingProvider(provider);
      return api.testAIConnection(provider === "all" ? null : provider);
    },
    onSuccess: (res) => {
      setTestResults((prev) => {
        const next = { ...prev };
        res.results.forEach((r) => {
          next[r.component] = r;
        });
        return next;
      });
      setTestingProvider(null);
    },
    onError: (err: Error) => {
      setCredNotice({ type: "err", msg: `Lỗi test kết nối AI: ${err.message}` });
      setTestingProvider(null);
    },
  });

  const discoverModelsMutation = useMutation({
    mutationFn: (provider: AIProviderName | null) => api.discoverAIModels(provider),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["ai-config"] });
      const parts: string[] = [];
      const warnings: string[] = [];
      (["gemini", "codex"] as AIProviderName[]).forEach((prov) => {
        const info = res.providers?.[prov];
        if (!info) return;
        const label = prov === "gemini" ? "Gemini" : "OpenAI/Codex";
        if (info.source === "live") {
          const imgCount = info.image?.length ?? 0;
          parts.push(
            `${label}: ${info.chat.length} chat + ${info.embedding.length} embedding${
              imgCount > 0 ? ` + ${imgCount} ảnh` : ""
            }`
          );
        } else if (info.error) {
          warnings.push(`${label}: ${info.error}`);
        }
      });
      if (parts.length > 0) {
        setAiNotice({
          type: "ok",
          msg: `Đã đồng bộ danh sách mô hình khả dụng từ kết nối dịch vụ (${parts.join(" · ")}).${
            warnings.length ? ` Lưu ý: ${warnings.join(" | ")}` : ""
          }`,
        });
      } else {
        setAiNotice({
          type: "err",
          msg: warnings.join(" | ") || "Không tải được danh sách mô hình hiện có từ kết nối dịch vụ.",
        });
      }
    },
    onError: (err: Error) =>
      setAiNotice({ type: "err", msg: `Lỗi tải danh sách mô hình từ kết nối dịch vụ: ${err.message}` }),
  });

  const saveAiMutation = useMutation({
    mutationFn: () => {
      const payloadTasks: Record<
        string,
        { provider: AIProviderName; model: string; temperature?: number | null }
      > = {};
      Object.entries(tasksDraft).forEach(([k, v]) => {
        payloadTasks[k] = {
          provider: v.provider,
          model: v.model.trim(),
          temperature: v.temperature,
        };
      });
      return api.updateAIConfig({
        default_fallback_enabled: fallbackEnabled,
        max_daily_usd_budget: Number(dailyBudget) || 10,
        project_id: selectedProjectId,
        providers: {
          gemini: {
            default_model: providersDraft.gemini.default_model.trim(),
            fast_model: providersDraft.gemini.fast_model.trim(),
            embedding_model: providersDraft.gemini.embedding_model.trim(),
          },
          codex: {
            default_model: providersDraft.codex.default_model.trim(),
            fast_model: providersDraft.codex.fast_model.trim(),
            embedding_model: providersDraft.codex.embedding_model.trim(),
          },
        },
        tasks: payloadTasks,
        image_generation: {
          mode: imageCfgDraft.mode,
          provider: imageCfgDraft.provider,
          gemini_model: imageCfgDraft.gemini_model.trim(),
          openai_model: imageCfgDraft.openai_model.trim(),
          fallback_enabled: imageCfgDraft.fallback_enabled,
          max_width: imageCfgDraft.max_width,
          quality: imageCfgDraft.quality,
        },
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["ai-config"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      setAiNotice({
        type: "ok",
        msg: selectedProjectId
          ? "Đã lưu cấu hình Hai nhà cung cấp AI, mô hình dự phòng & ngân sách ngày cho dự án hiện tại."
          : "Đã ghi thẳng cấu hình 11 tác vụ Hai nhà cung cấp AI & mô hình dự phòng vào config/ai_routing.yaml!",
      });
    },
    onError: (err: Error) => setAiNotice({ type: "err", msg: err.message }),
  });

  const invalidateJobViews = () => {
    qc.invalidateQueries({ queryKey: ["jobs"] });
    qc.invalidateQueries({ queryKey: ["approvals"] });
    qc.invalidateQueries({ queryKey: ["topical-map"] });
    qc.invalidateQueries({ queryKey: ["dashboard"] });
    qc.invalidateQueries({ queryKey: ["projects"] });
  };

  const retryMutation = useMutation({
    mutationFn: ({ jobId, mode }: { jobId: string; mode: "resume" | "repair" }) => api.retryJob(jobId, true, mode),
    onSuccess: (job) => {
      invalidateJobViews();
      setJobNotice({ type: "ok", msg: `Đang chạy lại bài viết (${job.job_id}).` });
      startStream(job.job_id);
    },
    onError: (error: Error) => setJobNotice({ type: "err", msg: error.message }),
  });

  const rewriteFromScratchMutation = useMutation({
    mutationFn: ({ jobId, autoStart }: { jobId: string; autoStart: boolean }) =>
      api.rewriteJobFromScratch(jobId, { auto_start: autoStart, run_async: true }),
    onSuccess: (res) => {
      invalidateJobViews();
      setJobNotice({ type: "ok", msg: res.message });
      if (res.new_job) {
        startStream(res.new_job.job_id);
      }
    },
    onError: (error: Error) => setJobNotice({ type: "err", msg: error.message }),
  });

  const returnToStrategyMutation = useMutation({
    mutationFn: (jobId: string) => api.returnJobToStrategy(jobId),
    onSuccess: (res) => {
      invalidateJobViews();
      setJobNotice({ type: "ok", msg: res.message, showStrategyLink: true });
    },
    onError: (error: Error) => setJobNotice({ type: "err", msg: error.message }),
  });

  const bulkRecoverMutation = useMutation({
    mutationFn: async ({
      jobIds,
      action,
    }: {
      jobIds: string[];
      action: "queue_rewrite" | "return_to_strategy";
    }) => {
      let ok = 0;
      const errors: string[] = [];
      for (const id of jobIds) {
        try {
          if (action === "queue_rewrite") {
            await api.rewriteJobFromScratch(id, { auto_start: false, run_async: true });
          } else {
            await api.returnJobToStrategy(id);
          }
          ok += 1;
        } catch (err) {
          errors.push(`${id}: ${err instanceof Error ? err.message : String(err)}`);
        }
      }
      return { action, ok, total: jobIds.length, errors };
    },
    onSuccess: ({ action, ok, total, errors }) => {
      invalidateJobViews();
      const baseMsg =
        action === "queue_rewrite"
          ? `Đã đưa ${ok}/${total} bài lỗi về hàng chờ viết lại từ đầu (trạng thái Đang chờ). Bạn có thể bấm "Chạy ngay" từng bài.`
          : `Đã chuyển ${ok}/${total} bài lỗi về lại menu Chiến lược (trạng thái Chưa chạy).`;
      setJobNotice({
        type: errors.length > 0 && ok === 0 ? "err" : "ok",
        msg: errors.length > 0 ? `${baseMsg} Lỗi: ${errors.join("; ")}` : baseMsg,
        showStrategyLink: action === "return_to_strategy" && ok > 0,
      });
    },
    onError: (error: Error) => setJobNotice({ type: "err", msg: error.message }),
  });

  const stopStream = () => {
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
    setStreamConnected(false);
  };

  const startStream = (jobId: string, resumeSeq = 0, retryCount = 0) => {
    stopStream();
    setStreamingJobId(jobId);
    let latestSeq = resumeSeq;
    if (resumeSeq === 0 && retryCount === 0) {
      const now = Date.now();
      logSeqRef.current += 1;
      setLiveLogs([
        {
          id: `connect-${logSeqRef.current}`,
          time: new Date(now).toLocaleTimeString("vi-VN"),
          timestampMs: now,
          event: "connect",
          rawText: `Kết nối SSE /api/jobs/${jobId}/stream ...`,
        },
      ]);
    }

    const qs = resumeSeq > 0 ? `?last_seq=${resumeSeq}` : "";
    const es = new EventSource(`/api/jobs/${encodeURIComponent(jobId)}${`/stream${qs}`}`);
    eventSourceRef.current = es;
    setStreamConnected(true);

    const pushLog = (evName: string, msgEv: MessageEvent) => {
      if (msgEv.lastEventId) {
        const parsedId = Number(msgEv.lastEventId);
        if (!Number.isNaN(parsedId) && parsedId > latestSeq) {
          latestSeq = parsedId;
        }
      }
      const rawData = msgEv.data;
      let rawText = rawData;
      let timestampMs = Date.now();
      let actor: string | undefined;
      let action: string | undefined;
      let status: string | undefined;
      let taskName: string | undefined;
      let details: Record<string, unknown> | undefined;
      let message: string | undefined;
      let errorMessage: string | undefined;

      try {
        const parsed = JSON.parse(rawData);
        if (typeof parsed?.last_seq === "number" && parsed.last_seq > latestSeq) {
          latestSeq = parsed.last_seq;
        }
        const parsedTs = parsed?.created_at || parsed?.updated_at;
        if (typeof parsedTs === "string") {
          const ms = Date.parse(parsedTs);
          if (!Number.isNaN(ms)) timestampMs = ms;
        }
        if (evName === "status_snapshot" || evName === "status_update") {
          status = typeof parsed.status === "string" ? parsed.status : undefined;
          message = typeof parsed.message === "string" ? parsed.message : undefined;
          errorMessage = typeof parsed.error_message === "string" ? parsed.error_message : undefined;
          rawText = `Status: ${parsed.status}${
            parsed.last_qa_score !== null && parsed.last_qa_score !== undefined
              ? ` | QA: ${parsed.last_qa_score}/100 (${parsed.last_qa_verdict || ""})`
              : ""
          }${parsed.message ? ` — ${parsed.message}` : ""}${
            parsed.error_message ? ` [ERR: ${parsed.error_message}]` : ""
          }`;
        } else if (evName === "audit_log") {
          actor = typeof parsed.actor === "string" ? parsed.actor : undefined;
          action = typeof parsed.action === "string" ? parsed.action : undefined;
          details =
            parsed.details && typeof parsed.details === "object"
              ? (parsed.details as Record<string, unknown>)
              : undefined;
          taskName =
            (details && typeof details.task_name === "string" && details.task_name) ||
            (typeof parsed.target_id === "string" && parsed.target_type === "ai_task"
              ? parsed.target_id
              : undefined);
          rawText = `[${parsed.actor}] ${parsed.action} ${JSON.stringify(parsed.details || {})}`;
        } else if (evName === "stream_end") {
          status = typeof parsed.final_status === "string" ? parsed.final_status : undefined;
          rawText = parsed.timeout
            ? `Phiên SSE 60s kết thúc tạm thời (${parsed.final_status}) — tự động nối lại từ seq=${latestSeq}...`
            : `Kết thúc stream — Trạng thái cuối: ${parsed.final_status}`;
        }
      } catch {
        // keep raw text
      }
      logSeqRef.current += 1;
      setLiveLogs((prev) => [
        ...prev.slice(-120),
        {
          id: `${evName}-${logSeqRef.current}`,
          time: new Date(timestampMs).toLocaleTimeString("vi-VN"),
          timestampMs,
          event: evName,
          rawText,
          actor,
          action,
          status,
          taskName,
          details,
          message,
          errorMessage,
        },
      ]);
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["approvals"] });
    };

    es.onopen = () => {
      setStreamConnected(true);
    };
    es.addEventListener("status_snapshot", (e) => pushLog("status_snapshot", e as MessageEvent));
    es.addEventListener("status_update", (e) => pushLog("status_update", e as MessageEvent));
    es.addEventListener("audit_log", (e) => pushLog("audit_log", e as MessageEvent));
    es.addEventListener("stream_end", (e) => {
      const msgEv = e as MessageEvent;
      pushLog("stream_end", msgEv);
      stopStream();
      try {
        const parsed = JSON.parse(msgEv.data);
        if (parsed?.timeout) {
          const nextSeq = typeof parsed.last_seq === "number" ? parsed.last_seq : latestSeq;
          reconnectTimerRef.current = window.setTimeout(() => {
            startStream(jobId, nextSeq, 0);
          }, 300);
        }
      } catch {
        // ignore parse errors on stream end
      }
    });
    es.onerror = () => {
      setStreamConnected(false);
      es.close();
      if (eventSourceRef.current === es) {
        eventSourceRef.current = null;
      }
      if (retryCount < 5) {
        const delayMs = Math.min(2000 * Math.pow(2, retryCount), 15000);
        reconnectTimerRef.current = window.setTimeout(() => {
          startStream(jobId, latestSeq, retryCount + 1);
        }, delayMs);
      }
    };
  };

  useEffect(() => {
    return () => stopStream();
  }, []);

  useEffect(() => {
    if (!focusedJobId) return;
    startStream(focusedJobId);
    const el = document.getElementById("article-progress");
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    onClearFocusJob?.();
  }, [focusedJobId, onClearFocusJob]);

  const cfg = aiConfigQuery.data;
  const geminiStatus = cfg?.provider_status?.gemini;
  const codexStatus = cfg?.provider_status?.codex;
  const allJobs: OrchestratorJobRecord[] = jobsQuery.data?.jobs || [];
  const isResetArchived = (j: OrchestratorJobRecord) =>
    j.status === "REJECTED" &&
    (j.metadata?.reset_action === "rewrite_from_scratch" ||
      j.metadata?.reset_action === "return_to_strategy");
  const WRITING_STAGE_STATUSES = new Set([
    "QUEUED",
    "BRIEFING",
    "DRAFTING",
    "REVISING",
    "QA_CHECKING",
    "FAILED_NEEDS_HUMAN",
  ]);
  const archivedResetsCount = allJobs.filter(isResetArchived).length;
  const jobs: OrchestratorJobRecord[] =
    statusFilter === "WRITING_QUEUE"
      ? allJobs.filter((j) => WRITING_STAGE_STATUSES.has(j.status))
      : statusFilter === "ALL" && !showArchivedResets
      ? allJobs.filter((j) => !isResetArchived(j))
      : allJobs;
  const failedJobs = jobs.filter((j) => j.status === "FAILED_NEEDS_HUMAN");
  const recoveryBusy =
    retryMutation.isPending ||
    rewriteFromScratchMutation.isPending ||
    returnToStrategyMutation.isPending ||
    bulkRecoverMutation.isPending;

  const renderTestResult = (res?: HealthCheckResult) => {
    if (!res) return null;
    const isOk = res.status === "OK";
    const isWarn = res.status === "WARN";
    return (
      <div
        className={cn(
          "mt-3 flex items-start gap-2 rounded-lg border px-3 py-2 text-[11px]",
          isOk
            ? "border-emerald-200 bg-emerald-50 text-emerald-800"
            : isWarn
            ? "border-amber-200 bg-amber-50 text-amber-800"
            : "border-rose-200 bg-rose-50 text-rose-700"
        )}
      >
        {isOk ? (
          <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
        ) : isWarn ? (
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
        ) : (
          <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-600" />
        )}
        <div className="min-w-0 flex-1">
          <p className="font-semibold">
            {isOk ? "Kết nối thành công" : isWarn ? "Khóa hợp lệ (Lưu ý mô hình)" : "Kết nối thất bại"}{" "}
            <span className="font-normal opacity-75">({res.latency_ms} ms)</span>
          </p>
          <p className="mt-0.5 break-words">{res.detail}</p>
        </div>
      </div>
    );
  };

  const sourceLabel = (src?: "saved" | "env" | "account" | "none") => {
    if (src === "account") return "Tài khoản AI (công cụ dòng lệnh)";
    if (src === "saved") return "Khóa kết nối mã hóa";
    if (src === "env") return "Từ file .env";
    return "Chưa kết nối";
  };

  const geminiIsAntigravity = geminiStatus?.auth_mode === "antigravity";
  const codexIsChatgpt = codexStatus?.auth_mode === "chatgpt";

  const getModelOptions = (provider: AIProviderName, isEmbedding: boolean): string[] => {
    if (isEmbedding) {
      return (
        cfg?.available_embedding_models?.[provider] ||
        (provider === "gemini"
          ? ["gemini-embedding-001", "gemini-embedding-2"]
          : ["text-embedding-3-small", "text-embedding-3-large"])
      );
    }
    return cfg?.available_models?.[provider] || [];
  };

  const handleProviderChange = (taskName: string, provider: AIProviderName) => {
    const isEmbedding = taskName === "embeddings";
    const models = getModelOptions(provider, isEmbedding);
    const defaultModel = isEmbedding
      ? providersDraft[provider]?.embedding_model || models[0] || ""
      : providersDraft[provider]?.default_model || models[0] || "";
    setTasksDraft((prev) => ({
      ...prev,
      [taskName]: {
        ...prev[taskName],
        provider,
        model: defaultModel,
      },
    }));
  };

  const applyProviderToAllTasks = (provider: AIProviderName) => {
    const chatModel =
      providersDraft[provider]?.default_model || getModelOptions(provider, false)[0] || "";
    const embModel =
      providersDraft[provider]?.embedding_model || getModelOptions(provider, true)[0] || "";
    setTasksDraft((prev) => {
      const next: Record<string, AITaskConfig> = {};
      Object.entries(prev).forEach(([taskName, taskCfg]) => {
        next[taskName] = {
          ...taskCfg,
          provider,
          model: taskName === "embeddings" ? embModel : chatModel,
        };
      });
      return next;
    });
    setAiNotice({
      type: "ok",
      msg: `Đã gán tạm ${
        provider === "gemini"
          ? geminiIsAntigravity
            ? "Tài khoản Antigravity"
            : "Google Gemini"
          : codexIsChatgpt
          ? "Tài khoản ChatGPT"
          : "OpenAI/Codex"
      } (${chatModel}) cho toàn bộ 11 tác vụ. Bấm "Lưu cấu hình" để áp dụng.`,
    });
  };

  const renderModelPicker = (
    fieldKey: string,
    provider: AIProviderName,
    value: string,
    isEmbedding: boolean,
    onChange: (nextModel: string) => void
  ) => {
    const options = Array.from(
      new Set([value, ...getModelOptions(provider, isEmbedding)].filter(Boolean))
    );
    const isCustom = Boolean(customModelInputs[fieldKey]);

    if (isCustom) {
      return (
        <div className="flex items-center gap-1">
          <Input
            type="text"
            className="h-8 text-xs font-mono"
            placeholder="Nhập mã mô hình (vd: gemini-3.8-flash)"
            value={value}
            onChange={(e) => onChange(e.target.value)}
          />
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="h-8 px-2 text-[11px] text-slate-600"
            title="Quay lại danh sách gợi ý"
            onClick={() =>
              setCustomModelInputs((prev) => ({
                ...prev,
                [fieldKey]: false,
              }))
            }
          >
            Danh sách
          </Button>
        </div>
      );
    }

    return (
      <div className="flex items-center gap-1">
        <Select
          className="h-8 flex-1 text-xs"
          value={value}
          onChange={(e) => {
            if (e.target.value === "__custom__") {
              setCustomModelInputs((prev) => ({
                ...prev,
                [fieldKey]: true,
              }));
              return;
            }
            onChange(e.target.value);
          }}
        >
          {options.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
          <option value="__custom__">✏️ Tự nhập mã mô hình khác...</option>
        </Select>
        <button
          type="button"
          className="inline-flex h-8 w-7 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-500 hover:bg-slate-100 hover:text-slate-700"
          title="Tự nhập tên mô hình bất kỳ"
          onClick={() =>
            setCustomModelInputs((prev) => ({
              ...prev,
              [fieldKey]: true,
            }))
          }
        >
          <Pencil className="h-3.5 w-3.5" />
        </button>
      </div>
    );
  };

  const renderImageModelPicker = (
    fieldKey: string,
    provider: ImageProvider,
    value: string,
    onChange: (nextModel: string) => void
  ) => {
    const fallbackDefaults =
      provider === "gemini_imagen"
        ? [
            "antigravity-nano-banana",
            "gemini-nano-banana-3",
            "gemini-nano-banana-2.1",
            "gemini-3.1-flash-image",
            "gemini-3-pro-image",
          ]
        : [
            "gpt-image-2.6-sunburst",
            "gpt-image-2.6-flare",
            "gpt-image-1.5",
            "gpt-image-1-mini",
          ];
    const options = Array.from(
      new Set(
        [value, ...(cfg?.available_image_models?.[provider] || fallbackDefaults)].filter(Boolean)
      )
    );
    const isCustom = Boolean(customModelInputs[fieldKey]);

    if (isCustom) {
      return (
        <div className="flex items-center gap-1">
          <Input
            type="text"
            className="h-8 text-xs font-mono"
            placeholder={
              provider === "gemini_imagen"
                ? "Nhập mã mô hình (vd: gemini-nano-banana-3)"
                : "Nhập mã mô hình (vd: gpt-image-2.6-sunburst)"
            }
            value={value}
            onChange={(e) => onChange(e.target.value)}
          />
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="h-8 px-2 text-[11px] text-slate-600"
            title="Quay lại danh sách gợi ý"
            onClick={() =>
              setCustomModelInputs((prev) => ({
                ...prev,
                [fieldKey]: false,
              }))
            }
          >
            Danh sách
          </Button>
        </div>
      );
    }

    return (
      <div className="flex items-center gap-1">
        <Select
          className="h-8 flex-1 text-xs"
          value={value}
          onChange={(e) => {
            if (e.target.value === "__custom__") {
              setCustomModelInputs((prev) => ({
                ...prev,
                [fieldKey]: true,
              }));
              return;
            }
            onChange(e.target.value);
          }}
        >
          {options.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
          <option value="__custom__">✏️ Tự nhập mã mô hình mới...</option>
        </Select>
        <button
          type="button"
          className="inline-flex h-8 w-7 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-500 hover:bg-slate-100 hover:text-slate-700"
          title="Tự nhập tên mô hình ảnh bất kỳ"
          onClick={() =>
            setCustomModelInputs((prev) => ({
              ...prev,
              [fieldKey]: true,
            }))
          }
        >
          <Pencil className="h-3.5 w-3.5" />
        </button>
      </div>
    );
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold tracking-tight text-slate-900">
            {mode === "writing"
              ? "Viết bài & Theo dõi tiến độ"
              : mode === "settings"
              ? "Cài đặt AI & Định tuyến mô hình"
              : "Cài đặt AI và tiến độ bài viết"}
          </h1>
          <p className="text-xs text-slate-500">
            {mode === "writing"
              ? "Lập dàn ý, viết bài và theo dõi tiến độ tạo bài viết theo thời gian thực."
              : "Chọn nhà cung cấp (Gemini & Codex), cấu hình mô hình và ngân sách vận hành."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {mode === "writing" && selectedProjectId && (
            <Button
              variant="outline"
              size="sm"
              className="border-rose-200 text-rose-700 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-800"
              onClick={() => setContentResetOpen(true)}
              title="Xóa sạch toàn bộ dữ liệu Module 2 (dàn ý, bài viết, ảnh bài viết, QA, hàng đợi) của dự án đang chọn"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Xóa dữ liệu Module 2
            </Button>
          )}
          {mode === "writing" && onNavigateToSettings && (
            <Button variant="outline" size="sm" onClick={onNavigateToSettings}>
              <Bot className="h-4 w-4" />
              Cài đặt AI
            </Button>
          )}
          {mode === "all" && (
            <a className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-50" href="#article-progress">
              Đến danh sách bài viết ↓
            </a>
          )}
        </div>
      </div>

      {showWriting && (
        <StageContextBar
          projectId={selectedProjectId}
          moduleId="module_2"
          stages={[7, 8, 9, 12]}
          stageLabel="Module 2 · Viết bài (Chặng 7, 8, 9, 12)"
          onNavigateToSettings={onNavigateToSettings}
        />
      )}

      {showWriting && (
        <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-indigo-200/80 bg-indigo-50/45 px-3.5 py-2.5">
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-800">
            <span className="inline-flex items-center gap-1.5 font-semibold text-indigo-900">
              <SlidersHorizontal className="h-3.5 w-3.5 text-indigo-600" />
              Rule viết bài:
            </span>
            {writingRulesQuery.data ? (
              <>
                <Badge variant="info">
                  {writingRulesQuery.data.scope === "project"
                    ? `Dự án: ${writingRulesQuery.data.project_slug}`
                    : "Mặc định hệ thống"}
                </Badge>
                {writingRulesQuery.data.rules.target_word_count_range && (
                  <Badge variant="outline">
                    {writingRulesQuery.data.rules.target_word_count_range[0]}–
                    {writingRulesQuery.data.rules.target_word_count_range[1]} từ
                  </Badge>
                )}
                <Badge variant="outline">
                  Từ cấm: {writingRulesQuery.data.rules.forbidden_phrases?.length || 0}
                </Badge>
                <Badge variant="outline">
                  Nguồn ngoài ≥ {writingRulesQuery.data.rules.min_external_sources ?? 0}
                </Badge>
                <Badge variant={writingRulesQuery.data.rules.require_key_takeaways !== false ? "success" : "secondary"}>
                  {writingRulesQuery.data.rules.require_key_takeaways !== false
                    ? "Key Takeaways"
                    : "Không ép Key Takeaways"}
                </Badge>
                {writingRulesQuery.data.rules.require_default_cta && (
                  <Badge variant="success">CTA cuối bài</Badge>
                )}
              </>
            ) : (
              <span className="text-slate-500">Đang tải rule...</span>
            )}
          </div>
          <Button
            size="sm"
            variant="default"
            className="h-7 px-3 text-xs"
            onClick={() => setWritingRulesOpen(true)}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            Xem &amp; sửa rule
          </Button>
        </div>
      )}
      {showSettings && (
      <>
      {/* ================================================================== */}
      {/* PART 0: CONNECT GEMINI / ANTIGRAVITY & CHATGPT / OPENAI CODEX      */}
      {/* ================================================================== */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <KeyRound className="h-5 w-5 text-indigo-600" />
              <CardTitle className="text-base">
                Kết nối Tài khoản AI &amp; Khóa kết nối (Antigravity / Gemini &amp; ChatGPT / Codex)
              </CardTitle>
            </div>
            <CardDescription className="mt-1">
              Chọn dùng trực tiếp <strong>Tài khoản Antigravity</strong> &amp; <strong>Tài khoản ChatGPT</strong>{" "}
              đã đăng nhập trên máy hoặc nhập <strong>khóa kết nối</strong> của nhà cung cấp. Thông tin đăng nhập được lưu có mã hóa.
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={aiConfigQuery.isFetching}
              onClick={() => aiConfigQuery.refetch()}
              title="Kiểm tra lại trạng thái đăng nhập Antigravity & ChatGPT trên máy"
            >
              <RefreshCw
                className={cn("h-3.5 w-3.5 text-slate-600", aiConfigQuery.isFetching && "animate-spin")}
              />
              {aiConfigQuery.isFetching ? "Đang quét..." : "Quét tài khoản"}
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={testConnectionMutation.isPending}
              onClick={() => testConnectionMutation.mutate("all")}
            >
              <PlugZap className="h-3.5 w-3.5 text-indigo-600" />
              {testingProvider === "all" ? "Đang kiểm tra..." : "Kiểm tra cả hai nhà cung cấp AI"}
            </Button>
          </div>
        </CardHeader>

        <CardContent className="pt-4">
          {credNotice && (
            <div
              className={cn(
                "mb-4 rounded-lg border px-3 py-2 text-xs",
                credNotice.type === "ok"
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : "border-rose-200 bg-rose-50 text-rose-700"
              )}
            >
              {credNotice.msg}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {/* Google Gemini / Antigravity Card */}
            <div className="rounded-xl border border-slate-200 border-t-2 border-t-indigo-500 bg-white p-4 shadow-2xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-semibold text-slate-900">
                      Google Gemini / Antigravity
                    </h3>
                    <Badge variant={geminiStatus?.configured ? "success" : "destructive"}>
                      {geminiStatus?.configured ? "Đang hoạt động" : "Chưa kết nối"}
                    </Badge>
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    Nguồn hiện tại: <strong>{sourceLabel(geminiStatus?.source)}</strong>
                    {geminiIsAntigravity && geminiStatus?.account_label ? (
                      <>
                        {" · "}
                        <span className="font-medium text-indigo-700">{geminiStatus.account_label}</span>
                      </>
                    ) : geminiStatus?.api_key_masked ? (
                      <>
                        {" · "}Khóa: <code>{geminiStatus.api_key_masked}</code>
                      </>
                    ) : null}
                  </p>
                </div>
              </div>

              {/* Mode Switcher Tabs */}
              <div className="mt-3 grid grid-cols-2 gap-1 rounded-xl border border-slate-200 bg-slate-100/80 p-1">
                <button
                  type="button"
                  onClick={() => setGeminiTab("antigravity")}
                  className={cn(
                    "flex items-center justify-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition",
                    geminiTab === "antigravity"
                      ? "bg-white text-indigo-700 shadow-xs"
                      : "text-slate-600 hover:text-slate-900"
                  )}
                >
                  <UserCheck className="h-3.5 w-3.5 shrink-0" />
                  <span>Tài khoản Antigravity</span>
                  {geminiStatus?.account_connected && (
                    <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => setGeminiTab("api_key")}
                  className={cn(
                    "flex items-center justify-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition",
                    geminiTab === "api_key"
                      ? "bg-white text-indigo-700 shadow-xs"
                      : "text-slate-600 hover:text-slate-900"
                  )}
                >
                  <KeyRound className="h-3.5 w-3.5 shrink-0" />
                  <span>Khóa API (AI Studio)</span>
                </button>
              </div>

              {geminiTab === "antigravity" ? (
                <div className="mt-3 space-y-2.5">
                  <div
                    className={cn(
                      "rounded-xl border px-3 py-2.5 text-xs",
                      geminiStatus?.account_connected
                        ? "border-indigo-200/80 bg-indigo-50/50 text-indigo-950"
                        : "border-amber-200 bg-amber-50/70 text-amber-900"
                    )}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">
                        {geminiStatus?.account_connected
                          ? "Đã phát hiện tài khoản Antigravity"
                          : geminiStatus?.cli_available
                          ? "Công cụ Antigravity trên máy chưa đăng nhập"
                          : "Chưa tìm thấy công cụ Antigravity (agy)"}
                      </span>
                      <Badge variant={geminiStatus?.account_connected ? "success" : "warning"}>
                        {geminiStatus?.account_connected ? "Đã đăng nhập" : "Chưa đăng nhập"}
                      </Badge>
                    </div>
                    {geminiStatus?.account_label && (
                      <p className="mt-1 text-[11px]">
                        Tài khoản: <strong>{geminiStatus.account_label}</strong>
                      </p>
                    )}
                    {geminiStatus?.account_quota && (
                      <p className="mt-0.5 text-[11px] text-indigo-800">
                        Hạn mức còn lại: <strong>{geminiStatus.account_quota}</strong>
                      </p>
                    )}
                    {geminiStatus?.cli_path && (
                      <p className="mt-0.5 truncate text-[10px] text-slate-500" title={geminiStatus.cli_path}>
                        Công cụ dòng lệnh: <code>{geminiStatus.cli_path}</code>
                      </p>
                    )}
                    <p className="mt-1.5 text-[10.5px] leading-relaxed text-slate-600">
                      Dùng trực tiếp gói Google Antigravity —{" "}
                      <strong>$0 phí API</strong>. Biểu diễn ý nghĩa tự dùng Khóa API Gemini (nếu có) hoặc đối chiếu dự phòng.
                    </p>
                  </div>

                  <div>
                    <label className="block text-[11px] font-medium text-slate-600">
                      Đường dẫn công cụ <code className="rounded bg-slate-100 px-1 py-0.5 text-[10px]">agy</code> (tùy chọn — để trống để tự phát hiện)
                    </label>
                    <Input
                      type="text"
                      placeholder={geminiStatus?.cli_path || "Tự động phát hiện agy.exe"}
                      value={agyCliPathInput}
                      onChange={(e) => setAgyCliPathInput(e.target.value)}
                      className="mt-1 h-8 text-xs font-mono"
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-0.5">
                    <Button
                      size="sm"
                      disabled={saveCredentialsMutation.isPending}
                      onClick={() =>
                        saveCredentialsMutation.mutate({
                          gemini_auth_mode: "antigravity",
                          ...(agyCliPathInput.trim()
                            ? { antigravity_cli_path: agyCliPathInput.trim() }
                            : {}),
                          sync_recommended_models: true,
                          test_after: "gemini",
                          discover_after: "gemini",
                        })
                      }
                    >
                      <Sparkles className="h-3.5 w-3.5" />
                      {geminiIsAntigravity
                        ? "Đồng bộ lại"
                        : "Kích hoạt Antigravity"}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={testConnectionMutation.isPending}
                      onClick={() => testConnectionMutation.mutate("gemini")}
                    >
                      <PlugZap className="h-3.5 w-3.5 text-indigo-600" />
                      {testingProvider === "gemini" ? "Đang kiểm tra..." : "Kiểm tra kết nối"}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={cliLoginMutation.isPending}
                      onClick={() => cliLoginMutation.mutate("gemini")}
                      title="Mở trình duyệt đăng nhập hoặc đổi tài khoản Google Antigravity"
                    >
                      <LogIn className="h-3.5 w-3.5" />
                      Đăng nhập
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="mt-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <label className="block text-[11px] font-medium text-slate-600">
                      Khóa kết nối Gemini (AIza...)
                    </label>
                    <a
                      href="https://aistudio.google.com/apikey"
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-blue-600 hover:underline"
                    >
                      Lấy Khóa kết nối Gemini
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  </div>
                  <div className="relative">
                    <Input
                      type={showGeminiKey ? "text" : "password"}
                      placeholder={
                        geminiStatus?.api_key_masked
                          ? "Nhập khóa mới để thay thế (để trống nếu giữ khóa cũ)"
                          : "Dán Khóa kết nối Gemini vào đây (ví dụ: AIzaSy...)"
                      }
                      value={geminiKeyInput}
                      onChange={(e) => setGeminiKeyInput(e.target.value)}
                      className="pr-9 text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => setShowGeminiKey((v) => !v)}
                      className="absolute right-2.5 top-2.5 text-slate-400 hover:text-slate-600"
                      title={showGeminiKey ? "Ẩn khóa" : "Hiện khóa"}
                    >
                      {showGeminiKey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <Button
                      size="sm"
                      disabled={
                        (!geminiKeyInput.trim() && !geminiIsAntigravity) ||
                        saveCredentialsMutation.isPending
                      }
                      onClick={() =>
                        saveCredentialsMutation.mutate({
                          gemini_auth_mode: "api_key",
                          ...(geminiKeyInput.trim()
                            ? { gemini_api_key: geminiKeyInput.trim() }
                            : {}),
                          sync_recommended_models: geminiIsAntigravity,
                          test_after: "gemini",
                        })
                      }
                    >
                      <Save className="h-3.5 w-3.5" />
                      {geminiIsAntigravity ? "Dùng khóa kết nối và kiểm tra" : "Lưu và kiểm tra Gemini"}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={testConnectionMutation.isPending}
                      onClick={() => testConnectionMutation.mutate("gemini")}
                    >
                      <PlugZap className="h-3.5 w-3.5 text-blue-600" />
                      {testingProvider === "gemini" ? "Đang kiểm tra..." : "Kiểm tra kết nối"}
                    </Button>
                    {geminiStatus?.api_key_masked && (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="text-rose-600 hover:bg-rose-50 hover:text-rose-700"
                        disabled={saveCredentialsMutation.isPending}
                        onClick={() => saveCredentialsMutation.mutate({ clear_gemini_key: true })}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        Xóa khóa đã lưu
                      </Button>
                    )}
                  </div>
                </div>
              )}

              {renderTestResult(testResults["gemini"])}
            </div>

            {/* ChatGPT / OpenAI Codex Card */}
            <div className="rounded-xl border border-slate-200 border-t-2 border-t-emerald-500 bg-white p-4 shadow-2xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-semibold text-slate-900">
                      ChatGPT / OpenAI Codex
                    </h3>
                    <Badge variant={codexStatus?.configured ? "success" : "destructive"}>
                      {codexStatus?.configured ? "Đang hoạt động" : "Chưa kết nối"}
                    </Badge>
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    Nguồn hiện tại: <strong>{sourceLabel(codexStatus?.source)}</strong>
                    {codexIsChatgpt && codexStatus?.account_label ? (
                      <>
                        {" · "}
                        <span className="font-medium text-emerald-700">{codexStatus.account_label}</span>
                      </>
                    ) : codexStatus?.api_key_masked ? (
                      <>
                        {" · "}Khóa: <code>{codexStatus.api_key_masked}</code>
                      </>
                    ) : null}
                  </p>
                </div>
              </div>

              {/* Mode Switcher Tabs */}
              <div className="mt-3 grid grid-cols-2 gap-1 rounded-xl border border-slate-200 bg-slate-100/80 p-1">
                <button
                  type="button"
                  onClick={() => setCodexTab("chatgpt")}
                  className={cn(
                    "flex items-center justify-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition",
                    codexTab === "chatgpt"
                      ? "bg-white text-emerald-700 shadow-xs"
                      : "text-slate-600 hover:text-slate-900"
                  )}
                >
                  <UserCheck className="h-3.5 w-3.5 shrink-0" />
                  <span>Tài khoản ChatGPT</span>
                  {codexStatus?.account_connected && (
                    <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => setCodexTab("api_key")}
                  className={cn(
                    "flex items-center justify-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition",
                    codexTab === "api_key"
                      ? "bg-white text-emerald-700 shadow-xs"
                      : "text-slate-600 hover:text-slate-900"
                  )}
                >
                  <KeyRound className="h-3.5 w-3.5 shrink-0" />
                  <span>Khóa API (OpenAI)</span>
                </button>
              </div>

              {codexTab === "chatgpt" ? (
                <div className="mt-3 space-y-2.5">
                  <div
                    className={cn(
                      "rounded-xl border px-3 py-2.5 text-xs",
                      codexStatus?.account_connected
                        ? "border-emerald-200/80 bg-emerald-50/50 text-emerald-950"
                        : "border-amber-200 bg-amber-50/70 text-amber-900"
                    )}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">
                        {codexStatus?.account_connected
                          ? "Đã phát hiện tài khoản ChatGPT (Codex)"
                          : codexStatus?.cli_available
                          ? "Công cụ Codex trên máy chưa đăng nhập"
                          : "Chưa tìm thấy công cụ Codex (codex)"}
                      </span>
                      <Badge variant={codexStatus?.account_connected ? "success" : "warning"}>
                        {codexStatus?.account_connected ? "Đã đăng nhập" : "Chưa đăng nhập"}
                      </Badge>
                    </div>
                    {codexStatus?.account_label && (
                      <p className="mt-1 text-[11px]">
                        Trạng thái: <strong>{codexStatus.account_label}</strong>
                      </p>
                    )}
                    {codexStatus?.account_quota && (
                      <p className="mt-0.5 text-[11px] text-emerald-800">
                        {codexStatus.account_quota}
                      </p>
                    )}
                    {codexStatus?.cli_path && (
                      <p className="mt-0.5 truncate text-[10px] text-slate-500" title={codexStatus.cli_path}>
                        Công cụ dòng lệnh: <code>{codexStatus.cli_path}</code>
                      </p>
                    )}
                    <p className="mt-1.5 text-[10.5px] leading-relaxed text-slate-600">
                      Dùng trực tiếp gói ChatGPT Plus/Pro/Team qua công cụ Codex —{" "}
                      <strong>$0 phí API</strong>. Hỗ trợ dữ liệu JSON có cấu trúc cho toàn bộ tác vụ SEO.
                    </p>
                  </div>

                  <div>
                    <label className="block text-[11px] font-medium text-slate-600">
                      Đường dẫn công cụ <code className="rounded bg-slate-100 px-1 py-0.5 text-[10px]">codex</code> (tùy chọn — để trống để tự phát hiện)
                    </label>
                    <Input
                      type="text"
                      placeholder={codexStatus?.cli_path || "Tự động phát hiện codex.cmd / codex.exe"}
                      value={codexCliPathInput}
                      onChange={(e) => setCodexCliPathInput(e.target.value)}
                      className="mt-1 h-8 text-xs font-mono"
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-0.5">
                    <Button
                      size="sm"
                      disabled={saveCredentialsMutation.isPending}
                      onClick={() =>
                        saveCredentialsMutation.mutate({
                          codex_auth_mode: "chatgpt",
                          ...(codexCliPathInput.trim()
                            ? { codex_cli_path: codexCliPathInput.trim() }
                            : {}),
                          sync_recommended_models: true,
                          test_after: "codex",
                          discover_after: "codex",
                        })
                      }
                    >
                      <Sparkles className="h-3.5 w-3.5" />
                      {codexIsChatgpt
                        ? "Đồng bộ lại"
                        : "Kích hoạt ChatGPT"}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={testConnectionMutation.isPending}
                      onClick={() => testConnectionMutation.mutate("codex")}
                    >
                      <PlugZap className="h-3.5 w-3.5 text-emerald-600" />
                      {testingProvider === "codex" ? "Đang kiểm tra..." : "Kiểm tra kết nối"}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={cliLoginMutation.isPending}
                      onClick={() => cliLoginMutation.mutate("codex")}
                      title="Mở trình duyệt đăng nhập hoặc đổi tài khoản ChatGPT"
                    >
                      <LogIn className="h-3.5 w-3.5" />
                      Đăng nhập
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="mt-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <label className="block text-[11px] font-medium text-slate-600">
                      Khóa kết nối OpenAI / ChatGPT (sk-...)
                    </label>
                    <a
                      href="https://platform.openai.com/api-keys"
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 hover:underline"
                    >
                      Lấy Khóa kết nối OpenAI
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  </div>
                  <div className="relative">
                    <Input
                      type={showCodexKey ? "text" : "password"}
                      placeholder={
                        codexStatus?.api_key_masked
                          ? "Nhập khóa mới để thay thế (để trống nếu giữ khóa cũ)"
                          : "Dán Khóa kết nối OpenAI vào đây (ví dụ: sk-proj-...)"
                      }
                      value={codexKeyInput}
                      onChange={(e) => setCodexKeyInput(e.target.value)}
                      className="pr-9 text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => setShowCodexKey((v) => !v)}
                      className="absolute right-2.5 top-2.5 text-slate-400 hover:text-slate-600"
                      title={showCodexKey ? "Ẩn khóa" : "Hiện khóa"}
                    >
                      {showCodexKey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>

                  <div>
                    <label className="block text-[11px] font-medium text-slate-600">
                      Địa chỉ dịch vụ (tùy chọn — để trống để dùng OpenAI chính thức)
                    </label>
                    <Input
                      type="text"
                      placeholder="https://api.openai.com/v1"
                      value={codexBaseUrlInput}
                      onChange={(e) => setCodexBaseUrlInput(e.target.value)}
                      className="mt-1 text-xs"
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <Button
                      size="sm"
                      disabled={
                        (!codexKeyInput.trim() &&
                          !codexIsChatgpt &&
                          codexBaseUrlInput.trim() === (codexStatus?.base_url || "")) ||
                        saveCredentialsMutation.isPending
                      }
                      onClick={() =>
                        saveCredentialsMutation.mutate({
                          codex_auth_mode: "api_key",
                          ...(codexKeyInput.trim()
                            ? { codex_api_key: codexKeyInput.trim() }
                            : {}),
                          codex_base_url: codexBaseUrlInput.trim(),
                          sync_recommended_models: codexIsChatgpt,
                          test_after: "codex",
                        })
                      }
                    >
                      <Save className="h-3.5 w-3.5" />
                      {codexIsChatgpt ? "Dùng khóa kết nối và kiểm tra" : "Lưu và kiểm tra ChatGPT/Codex"}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={testConnectionMutation.isPending}
                      onClick={() => testConnectionMutation.mutate("codex")}
                    >
                      <PlugZap className="h-3.5 w-3.5 text-emerald-600" />
                      {testingProvider === "codex" ? "Đang kiểm tra..." : "Kiểm tra kết nối"}
                    </Button>
                    {codexStatus?.api_key_masked && (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="text-rose-600 hover:bg-rose-50 hover:text-rose-700"
                        disabled={saveCredentialsMutation.isPending}
                        onClick={() =>
                          saveCredentialsMutation.mutate({
                            clear_codex_key: true,
                            clear_codex_base_url: true,
                          })
                        }
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        Xóa khóa đã lưu
                      </Button>
                    )}
                  </div>
                </div>
              )}

              {renderTestResult(testResults["codex"])}
            </div>
          </div>
        </CardContent>
      </Card>

      {/* ================================================================== */}
      {/* PART A: DUAL-AI ROUTER CONFIGURATION (GEMINI vs CODEX ONLY)        */}
      {/* ================================================================== */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <Bot className="h-5 w-5 text-blue-600" />
              <CardTitle className="text-base">
                Điều phối hai nhà cung cấp AI (Chỉ Gemini & Codex)
              </CardTitle>
              <Badge variant="info">
                {selectedProjectId ? "Cài đặt riêng cho dự án" : "Global: config/ai_routing.yaml"}
              </Badge>
            </div>
            <CardDescription className="mt-1">
              Điều phối các tác vụ AI đang sử dụng trực tiếp trên giao diện, không cần mở file YAML.
            </CardDescription>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <Button
              size="sm"
              variant="outline"
              onClick={() => discoverModelsMutation.mutate(null)}
              disabled={discoverModelsMutation.isPending}
              title="Quét danh sách mô hình mới nhất đang bật trên Khóa kết nối của bạn"
            >
              <RefreshCw
                className={cn(
                  "h-3.5 w-3.5 text-indigo-600",
                  discoverModelsMutation.isPending && "animate-spin"
                )}
              />
              {discoverModelsMutation.isPending ? "Đang tải mô hình..." : "Tải mô hình từ kết nối dịch vụ"}
            </Button>

            {/* Auto-Fallback Switch */}
            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={fallbackEnabled}
                onChange={(e) => setFallbackEnabled(e.target.checked)}
                className="h-4 w-4 accent-blue-600"
              />
              Tự động chuyển nhà cung cấp khi lỗi (Gemini ⇄ Codex)
            </label>

            {/* Daily Budget ($) */}
            <div className="flex items-center gap-1.5 text-xs">
              <span className="text-slate-600">Ngân sách ngày ($):</span>
              <Input
                type="number"
                step="0.5"
                min="1"
                className="h-8 w-20"
                value={dailyBudget}
                onChange={(e) => setDailyBudget(e.target.value)}
              />
            </div>

            <Button
              size="sm"
              onClick={() => saveAiMutation.mutate()}
              disabled={saveAiMutation.isPending}
            >
              <Save className="h-3.5 w-3.5" />
              {saveAiMutation.isPending ? "Đang lưu..." : "Lưu cấu hình"}
            </Button>
          </div>
        </CardHeader>

        <CardContent className="pt-4">
          {aiNotice && (
            <div
              className={cn(
                "mb-4 rounded-lg border px-3 py-2 text-xs",
                aiNotice.type === "ok"
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : "border-rose-200 bg-rose-50 text-rose-700"
              )}
            >
              {aiNotice.msg}
            </div>
          )}

          {/* Provider Defaults & Fallback Models */}
          <div className="mb-4 rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
            <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-indigo-600" />
                <span className="text-xs font-semibold text-slate-800">
                  Mô hình mặc định và dự phòng cho từng AI
                </span>
                {cfg?.live_models_source && (
                  <Badge variant="outline" className="text-[10px]">
                    Gemini: {cfg.live_models_source.gemini === "live" ? "Live API" : "Mặc định"} · OpenAI:{" "}
                    {cfg.live_models_source.codex === "live" ? "Live API" : "Mặc định"}
                  </Badge>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                  <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-7 px-2.5 text-[11px]"
                  onClick={() => applyProviderToAllTasks("gemini")}
                >
                  {geminiIsAntigravity
                    ? "Dùng Antigravity cho cả 11 tác vụ"
                    : "Dùng Gemini cho cả 11 tác vụ"}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-7 px-2.5 text-[11px]"
                  onClick={() => applyProviderToAllTasks("codex")}
                >
                  {codexIsChatgpt
                    ? "Dùng ChatGPT cho cả 11 tác vụ"
                    : "Dùng OpenAI cho cả 11 tác vụ"}
                </Button>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
              {(["gemini", "codex"] as AIProviderName[]).map((prov) => (
                <div
                  key={prov}
                  className="rounded-lg border border-slate-200 bg-white p-3"
                >
                  <p className="mb-2 text-xs font-semibold text-slate-800">
                    {prov === "gemini"
                      ? geminiIsAntigravity
                        ? "Tài khoản Antigravity / Gemini (Dự phòng & Mặc định)"
                        : "Google Gemini (Dự phòng & Mặc định)"
                      : codexIsChatgpt
                      ? "Tài khoản ChatGPT / Codex (Dự phòng & Mặc định)"
                      : "OpenAI / Codex (Dự phòng & Mặc định)"}
                  </p>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                    <div>
                      <label className="mb-1 block text-[10px] font-medium text-slate-500">
                        Mô hình chính / Dự phòng
                      </label>
                      {renderModelPicker(
                        `prov_${prov}_default`,
                        prov,
                        providersDraft[prov].default_model,
                        false,
                        (val) =>
                          setProvidersDraft((prev) => ({
                            ...prev,
                            [prov]: { ...prev[prov], default_model: val },
                          }))
                      )}
                    </div>
                    <div>
                      <label className="mb-1 block text-[10px] font-medium text-slate-500">
                        Mô hình xử lý nhanh
                      </label>
                      {renderModelPicker(
                        `prov_${prov}_fast`,
                        prov,
                        providersDraft[prov].fast_model,
                        false,
                        (val) =>
                          setProvidersDraft((prev) => ({
                            ...prev,
                            [prov]: { ...prev[prov], fast_model: val },
                          }))
                      )}
                    </div>
                    <div>
                      <label className="mb-1 block text-[10px] font-medium text-slate-500">
                        Mô hình biểu diễn ý nghĩa
                      </label>
                      {renderModelPicker(
                        `prov_${prov}_embedding`,
                        prov,
                        providersDraft[prov].embedding_model,
                        true,
                        (val) =>
                          setProvidersDraft((prev) => ({
                            ...prev,
                            [prov]: { ...prev[prov], embedding_model: val },
                          }))
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Image Generation Settings (Stage 11 & Approval Queue) */}
          <div className="mb-4 rounded-xl border border-indigo-200/80 bg-indigo-50/40 p-3.5">
            <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ImageIcon className="h-4 w-4 text-indigo-600" />
                <span className="text-xs font-semibold text-slate-900">
                  Cấu hình ảnh AI (tạo riêng tại Trung tâm Duyệt bài)
                </span>
                <Badge variant={imageCfgDraft.mode === "generate" ? "success" : "outline"}>
                  {imageCfgDraft.mode === "generate" ? "Tự động tạo ảnh .webp" : "Chỉ lập kế hoạch"}
                </Badge>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-7 px-2.5 text-[11px]"
                  disabled={discoverModelsMutation.isPending}
                  onClick={() => discoverModelsMutation.mutate(null)}
                  title="Tải danh sách mô hình tạo ảnh mới nhất từ Google Gemini & OpenAI kết nối dịch vụ"
                >
                  <RefreshCw
                    className={cn(
                      "h-3 w-3",
                      discoverModelsMutation.isPending && "animate-spin"
                    )}
                  />
                  Tải mô hình ảnh mới nhất
                </Button>
                <label className="flex cursor-pointer items-center gap-2 text-[11px] font-medium text-slate-700">
                  <input
                    type="checkbox"
                    checked={imageCfgDraft.fallback_enabled}
                    onChange={(e) =>
                      setImageCfgDraft((prev) => ({
                        ...prev,
                        fallback_enabled: e.target.checked,
                      }))
                    }
                    className="h-3.5 w-3.5 accent-indigo-600"
                  />
                  Tự chuyển dự phòng sang AI còn lại nếu lỗi
                </label>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="mb-1 block text-[10px] font-medium text-slate-600">
                  Chế độ Chặng 11
                </label>
                <Select
                  className="h-8 text-xs"
                  value={imageCfgDraft.mode}
                  onChange={(e) =>
                    setImageCfgDraft((prev) => ({
                      ...prev,
                      mode: e.target.value as "placeholder" | "generate",
                    }))
                  }
                >
                  <option value="generate">Tự động sinh ảnh AI (.webp)</option>
                  <option value="placeholder">Chỉ lập kế hoạch (Vị trí chờ ảnh)</option>
                </Select>
              </div>

              <div>
                <label className="mb-1 block text-[10px] font-medium text-slate-600">
                  AI tạo ảnh ưu tiên
                </label>
                <Select
                  className="h-8 text-xs font-medium"
                  value={imageCfgDraft.provider}
                  onChange={(e) =>
                    setImageCfgDraft((prev) => ({
                      ...prev,
                      provider: e.target.value as ImageProvider,
                    }))
                  }
                >
                  <option value="gemini_imagen">Google Gemini (Ưu tiên)</option>
                  <option value="openai_dalle">OpenAI (GPT Image)</option>
                </Select>
              </div>

              <div>
                <div className="mb-1 flex items-center justify-between gap-1">
                  <label className="block text-[10px] font-medium text-slate-600">
                    Mô hình ảnh Gemini (Chọn hoặc tự nhập)
                  </label>
                  <span className="text-[10px] text-slate-400">
                    {cfg?.live_image_models_source?.gemini_imagen === "live"
                      ? "Live API"
                      : "Mặc định"}
                  </span>
                </div>
                {renderImageModelPicker(
                  "image_gemini_model",
                  "gemini_imagen",
                  imageCfgDraft.gemini_model,
                  (val) =>
                    setImageCfgDraft((prev) => ({
                      ...prev,
                      gemini_model: val,
                    }))
                )}
              </div>

              <div>
                <div className="mb-1 flex items-center justify-between gap-1">
                  <label className="block text-[10px] font-medium text-slate-600">
                    Mô hình ảnh OpenAI (Chọn hoặc tự nhập)
                  </label>
                  <span className="text-[10px] text-slate-400">
                    {cfg?.live_image_models_source?.openai_dalle === "live"
                      ? "Live API"
                      : "Mặc định"}
                  </span>
                </div>
                {renderImageModelPicker(
                  "image_openai_model",
                  "openai_dalle",
                  imageCfgDraft.openai_model,
                  (val) =>
                    setImageCfgDraft((prev) => ({
                      ...prev,
                      openai_model: val,
                    }))
                )}
              </div>
            </div>
            <p className="mt-2 text-[10px] text-slate-500">
              Bài viết được viết xong sẽ chuyển thẳng sang <strong>1. Duyệt nội dung</strong>, sau đó sang <strong>2. Liên kết nội bộ</strong>, <strong>3. Tạo &amp; Duyệt ảnh</strong>, <strong>4. Đẩy lên Web</strong>. Ảnh được nén về định dạng <code>.webp</code> (chiều ngang tối đa {imageCfgDraft.max_width}px) và đưa vào thư viện ảnh WordPress khi bạn duyệt. Vị trí <code>Ảnh thực tế đang chờ bổ sung</code> được giữ nguyên để bạn tải lên ảnh thực tế làm bằng chứng (hoặc bấm tạo riêng trong màn Tạo & duyệt ảnh).
            </p>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 font-semibold text-slate-500">
                  <th className="py-2 pr-3">Tác vụ AI (11 tác vụ)</th>
                  <th className="w-36 py-2 px-2">Nhà cung cấp (2 AI)</th>
                  <th className="w-64 py-2 px-2">Mô hình (Chọn hoặc tự nhập)</th>
                  <th className="w-44 py-2 px-2">Mức độ sáng tạo</th>
                  <th className="py-2 pl-2">Vai trò / Ghi chú</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {Object.entries(tasksDraft).filter(([taskName]) => !["stage20_qa_judge", "stage12_meta_schema"].includes(taskName)).map(([taskName, taskCfg]) => {
                  const isEmbedding = taskName === "embeddings";
                  return (
                    <tr key={taskName} className="hover:bg-slate-50">
                      <td className="py-2.5 pr-3">
                        <code className="rounded bg-slate-100 px-1.5 py-0.5 font-semibold text-slate-900">
                          {displayLabel(taskName)}
                        </code>
                      </td>
                      <td className="py-2.5 px-2">
                        <Select
                          className={cn(
                            "h-8 text-xs font-semibold",
                            taskCfg.provider === "gemini"
                              ? "border-blue-200 bg-blue-50/50 text-blue-800"
                              : "border-emerald-200 bg-emerald-50/50 text-emerald-800"
                          )}
                          value={taskCfg.provider}
                          onChange={(e) =>
                            handleProviderChange(taskName, e.target.value as AIProviderName)
                          }
                        >
                          <option value="gemini">
                            {geminiIsAntigravity ? "gemini (Antigravity)" : "gemini (Google API)"}
                          </option>
                          <option value="codex">
                            {codexIsChatgpt ? "codex (ChatGPT Account)" : "codex (OpenAI API)"}
                          </option>
                        </Select>
                      </td>
                      <td className="py-2.5 px-2">
                        {renderModelPicker(
                          `task_${taskName}`,
                          taskCfg.provider,
                          taskCfg.model,
                          isEmbedding,
                          (val) =>
                            setTasksDraft((prev) => ({
                              ...prev,
                              [taskName]: { ...prev[taskName], model: val },
                            }))
                        )}
                      </td>
                      <td className="py-2.5 px-2">
                        {isEmbedding ? (
                          <span className="text-slate-400">Không áp dụng (biểu diễn ý nghĩa)</span>
                        ) : (
                          <div className="flex items-center gap-2">
                            <input
                              type="range"
                              min="0"
                              max="1.2"
                              step="0.1"
                              value={taskCfg.temperature ?? 0.2}
                              onChange={(e) =>
                                setTasksDraft((prev) => ({
                                  ...prev,
                                  [taskName]: {
                                    ...prev[taskName],
                                    temperature: parseFloat(e.target.value),
                                  },
                                }))
                              }
                              className="w-24 accent-slate-900"
                            />
                            <span className="w-7 font-mono text-slate-700">
                              {(taskCfg.temperature ?? 0.2).toFixed(1)}
                            </span>
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 pl-2 text-slate-600">{TASK_DESCRIPTIONS[taskName] || taskCfg.note}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="mt-3 flex items-center gap-2 text-[11px] text-slate-500">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
            Hệ thống chỉ hỗ trợ hai nhà cung cấp:{" "}
            <code>gemini</code> và <code>codex</code>.
          </div>
        </CardContent>
      </Card>
      </>
      )}

      {showWriting && (
      <>
      {/* ================================================================== */}
      {/* PART B: REALTIME JOB MONITOR & SSE LOG CONSOLE                     */}
      {/* ================================================================== */}
      <div id="article-progress" className="grid scroll-mt-4 grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-6 xl:col-span-6">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle className="flex items-center gap-2 text-base">
                <Activity className="h-4 w-4 text-indigo-600" />
                Theo dõi tiến độ bài viết
              </CardTitle>
              <CardDescription>
                Mặc định chỉ hiển thị bài vừa đẩy từ Module 1 sang / đang viết / cần xử lý lỗi. Bài viết xong sẽ tự chuyển sang <strong>1. Duyệt nội dung</strong>.
              </CardDescription>
            </div>
            <Select
              className="w-72"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="WRITING_QUEUE">Khâu Viết bài (Chờ / Đang viết / Lỗi)</option>
              <option value="ALL">Tất cả bài (kể cả đã chuyển bước)</option>
              <option value="QUEUED">Chờ xử lý</option>
              <option value="BRIEFING">Đang lập yêu cầu bài viết</option>
              <option value="DRAFTING">Đang viết bài</option>
              <option value="QA_CHECKING">Đang kiểm tra bằng code</option>
              <option value="AWAITING_APPROVAL">Chờ duyệt nội dung</option>
              <option value="AWAITING_MEDIA">Chờ tạo và duyệt ảnh</option>
              <option value="MEDIA_APPROVED">Ảnh đã duyệt</option>
              <option value="CMS_DRAFT_PUSHED">Đã lưu nháp lên WordPress</option>
              <option value="DEPLOYED_MONITORING">Đã xuất bản, đang theo dõi</option>
              <option value="FAILED_NEEDS_HUMAN">Cần kiểm tra</option>
              <option value="REJECTED">Đã từ chối</option>
            </Select>
          </CardHeader>

          <CardContent className="space-y-3">
            {jobNotice && (
              <div
                className={cn(
                  "flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs",
                  jobNotice.type === "ok"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-rose-200 bg-rose-50 text-rose-700"
                )}
              >
                <span>{jobNotice.msg}</span>
                {jobNotice.showStrategyLink && onNavigateToStrategy && (
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-7 bg-white text-xs"
                    onClick={onNavigateToStrategy}
                  >
                    <MapIcon className="h-3.5 w-3.5" />
                    Mở Chiến lược →
                  </Button>
                )}
              </div>
            )}

            {failedJobs.length >= 2 && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50/70 px-3.5 py-2.5 text-xs text-rose-950">
                <div className="flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 shrink-0 text-rose-600" />
                  <span>
                    Đang có <strong>{failedJobs.length} bài bị lỗi</strong> cần xử lý.
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-7 bg-white text-[11px]"
                    disabled={recoveryBusy}
                    onClick={() => {
                      if (
                        window.confirm(
                          `Sao lưu bản cũ và đưa toàn bộ ${failedJobs.length} bài lỗi về hàng chờ viết lại từ đầu (trạng thái Đang chờ)?`
                        )
                      ) {
                        bulkRecoverMutation.mutate({
                          jobIds: failedJobs.map((j) => j.job_id),
                          action: "queue_rewrite",
                        });
                      }
                    }}
                  >
                    <RotateCcw className="h-3 w-3" />
                    Đưa tất cả về hàng chờ viết lại ({failedJobs.length})
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-7 border-blue-300 bg-white text-[11px] text-blue-800 hover:bg-blue-50"
                    disabled={recoveryBusy}
                    onClick={() => {
                      if (
                        window.confirm(
                          `Sao lưu bản cũ và chuyển toàn bộ ${failedJobs.length} bài lỗi về menu Chiến lược (trạng thái Chưa chạy)?`
                        )
                      ) {
                        bulkRecoverMutation.mutate({
                          jobIds: failedJobs.map((j) => j.job_id),
                          action: "return_to_strategy",
                        });
                      }
                    }}
                  >
                    <MapIcon className="h-3 w-3" />
                    Trả tất cả về Chiến lược ({failedJobs.length})
                  </Button>
                </div>
              </div>
            )}

            {statusFilter === "ALL" && archivedResetsCount > 0 && (
              <div className="flex items-center justify-end text-[11px] text-slate-500">
                <label className="flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={showArchivedResets}
                    onChange={(e) => setShowArchivedResets(e.target.checked)}
                    className="h-3.5 w-3.5 accent-slate-700"
                  />
                  Hiện {archivedResetsCount} bản lỗi cũ đã lưu trữ / đặt lại
                </label>
              </div>
            )}

            {jobs.length === 0 ? (
              <p className="py-10 text-center text-xs text-slate-500">
                {statusFilter === "WRITING_QUEUE"
                  ? "Hiện không có bài nào đang chờ viết hoặc đang viết. Các bài viết xong đã chuyển sang mục 1. Duyệt nội dung."
                  : 'Chưa có bài viết nào. Bấm "+ Tạo bài viết mới" ở thanh công cụ trên cùng hoặc chọn bài từ Bản đồ chủ đề / nội dung giảm hiệu quả.'}
              </p>
            ) : (
              jobs.map((job) => {
                const meta = getJobRecordStageMeta(job);
                const statusStep = JOB_STATUS_META[job.status]?.step ?? 0;
                const pct = Math.min(100, Math.round((statusStep / 10) * 100));
                const isSelected = (previewJobId || streamingJobId || jobs[0]?.job_id) === job.job_id;
                const canReview = [
                  "AWAITING_APPROVAL",
                  "AWAITING_MEDIA",
                  "MEDIA_APPROVED",
                  "CMS_DRAFT_PUSHED",
                ].includes(job.status);
                return (
                  <div
                    key={job.job_id}
                    onClick={() => setPreviewJobId(job.job_id)}
                    className={cn(
                      "cursor-pointer rounded-xl border p-3.5 transition",
                      isSelected ? "border-indigo-400 bg-indigo-50/35 ring-1 ring-indigo-200" : "border-slate-200 bg-white hover:border-slate-300"
                    )}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="break-words text-sm font-semibold text-slate-900">
                            {String(job.metadata.main_keyword || job.slug.replace(/-/g, " "))}
                          </p>
                          <Badge variant="outline">{job.project_slug}</Badge>
                        </div>
                        <p className="mt-1 truncate text-[11px] text-slate-500">
                          {job.target_url ? `${job.target_url} · ` : ""}
                          Cập nhật: {formatDateTime(job.updated_at)}
                        </p>
                      </div>
                      <span
                        className={cn(
                          "shrink-0 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
                          meta.color
                        )}
                      >
                        {meta.label}
                      </span>
                    </div>

                    <div className="mt-2.5 space-y-1.5">
                      <Progress
                        value={pct}
                        barClassName={
                          job.status === "FAILED_NEEDS_HUMAN"
                            ? "bg-rose-500"
                            : job.status === "DEPLOYED_MONITORING"
                            ? "bg-emerald-500"
                            : "bg-indigo-600"
                        }
                      />
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                        <span>
                          QA bằng code: {job.last_qa_verdict ? displayLabel(job.last_qa_verdict) : "Chưa kiểm tra"}{" "}
                          · Lần sửa: {job.revision_count}
                        </span>
                        <div className="flex flex-wrap items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
                          {canReview && (
                            <Button
                              size="sm"
                              variant="default"
                              className="h-7 px-2.5 text-[11px]"
                              onClick={() => onOpenApprovals(job.job_id)}
                            >
                              <ExternalLink className="h-3 w-3" />
                              Mở duyệt bài
                            </Button>
                          )}
                          {(canReview || job.status === "DEPLOYED_MONITORING") && (
                            <ArticleExportButtons
                              jobId={job.job_id}
                              hasContent
                              imageCount={Number(job.metadata?.media_ready_count || 0)}
                              compact
                              onError={(msg) => setJobNotice({ type: "err", msg })}
                            />
                          )}
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 px-2.5 text-[11px]"
                            onClick={() => {
                              setPreviewJobId(job.job_id);
                              startStream(job.job_id);
                            }}
                          >
                            <Radio className="h-3 w-3 text-indigo-600" />
                            Tiến trình
                          </Button>
                          {job.status === "QUEUED" && (
                            <>
                              <Button
                                size="sm"
                                variant="default"
                                disabled={recoveryBusy}
                                onClick={() => retryMutation.mutate({ jobId: job.job_id, mode: "resume" })}
                              >
                                <Play className="h-3 w-3" />
                                Chạy ngay
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                className="border-blue-300 text-blue-800 hover:bg-blue-50"
                                disabled={recoveryBusy}
                                onClick={() => returnToStrategyMutation.mutate(job.job_id)}
                              >
                                <MapIcon className="h-3 w-3" />
                                Trả về Chiến lược
                              </Button>
                            </>
                          )}
                          {job.status === "FAILED_NEEDS_HUMAN" && (
                            <>
                            <Button
                              size="sm"
                              variant="default"
                              disabled={recoveryBusy}
                              onClick={() => retryMutation.mutate({ jobId: job.job_id, mode: "resume" })}
                            >
                              <RotateCcw className="h-3 w-3" />
                              Tiếp tục xử lý bản đã lưu
                            </Button>
                            <Button size="sm" variant="outline" disabled={recoveryBusy}
                              onClick={() => retryMutation.mutate({ jobId: job.job_id, mode: "repair" })}>
                              Tìm nguồn và sửa bài
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              className="border-indigo-300 text-indigo-800 hover:bg-indigo-50"
                              disabled={recoveryBusy}
                              onClick={() =>
                                rewriteFromScratchMutation.mutate({
                                  jobId: job.job_id,
                                  autoStart: true,
                                })
                              }
                            >
                              <Undo2 className="h-3 w-3" />
                              Viết lại từ đầu
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              className="border-blue-300 text-blue-800 hover:bg-blue-50"
                              disabled={recoveryBusy}
                              onClick={() => returnToStrategyMutation.mutate(job.job_id)}
                            >
                              <MapIcon className="h-3 w-3" />
                              Trả về Chiến lược
                            </Button>
                            </>
                          )}
                        </div>
                      </div>
                    </div>

                    {job.status === "FAILED_NEEDS_HUMAN" && <JobDiagnostics job={job} onOpenArticle={onOpenApprovals} />}
                    {job.error_message && (
                      <p className="mt-2 break-words rounded bg-rose-50 px-2.5 py-1.5 text-[11px] text-rose-700">
                        {diagnosticText(job.error_message)}
                      </p>
                    )}
                  </div>
                );
              })
            )}
          </CardContent>
        </Card>

        {/* Right Column: Persistent Visual Article Preview + Live SSE Console */}
        <div className="space-y-5 lg:col-span-6 lg:sticky lg:top-0 lg:self-start xl:col-span-6">
          <ArticleVisualPreview
            jobId={previewJobId || streamingJobId || jobs[0]?.job_id || null}
            title="Xem trực quan nội dung bài viết"
            heightClass="h-[460px]"
          />

          <LiveJobProgressCard
            jobId={streamingJobId}
            job={allJobs.find((j) => j.job_id === streamingJobId) || null}
            logs={liveLogs}
            streamConnected={streamConnected}
            onOpenApprovals={onOpenApprovals}
            onReconnect={(id) => startStream(id, 0, 0)}
          />
        </div>
      </div>
      </>
      )}

      <WritingRulesDialog
        open={writingRulesOpen}
        onClose={() => setWritingRulesOpen(false)}
        selectedProjectId={selectedProjectId}
        onNavigateToSettings={onNavigateToSettings}
      />

      <ModuleResetDialog
        open={contentResetOpen}
        onClose={() => setContentResetOpen(false)}
        projectId={selectedProjectId}
        moduleId="content"
      />
    </div>
  );
}
