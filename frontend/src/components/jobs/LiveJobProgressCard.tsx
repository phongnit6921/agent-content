import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  ExternalLink,
  Loader2,
  RefreshCw,
  Sparkles,
  Terminal,
  XCircle,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { diagnosticText, displayLabel } from "@/lib/labels";
import { cn } from "@/lib/utils";
import type { OrchestratorJobRecord } from "@/types/api";

export interface LiveLogEntry {
  id: string;
  time: string;
  timestampMs: number;
  event: string;
  rawText: string;
  actor?: string;
  action?: string;
  status?: string;
  taskName?: string;
  details?: Record<string, unknown>;
  message?: string;
  errorMessage?: string;
}

interface LiveJobProgressCardProps {
  jobId: string | null;
  job: OrchestratorJobRecord | null;
  logs: LiveLogEntry[];
  streamConnected: boolean;
  onOpenApprovals?: (jobId: string) => void;
  onReconnect?: (jobId: string) => void;
}

type StepState = "pending" | "active" | "done" | "error";

interface PipelineStep {
  key: string;
  label: string;
  detail: string;
  state: StepState;
  durationSec?: number | null;
  warning?: string | null;
}

interface FriendlyTimelineItem {
  id: string;
  time: string;
  title: string;
  detail?: string;
  tone: "info" | "success" | "warn" | "error";
}

const ACTIVE_STATUSES = new Set(["QUEUED", "BRIEFING", "BRIEF_READY", "DRAFTING", "QA_CHECKING"]);
const DONE_STATUSES = new Set([
  "AWAITING_APPROVAL",
  "AWAITING_MEDIA",
  "MEDIA_APPROVED",
  "CMS_DRAFT_PUSHED",
  "DEPLOYED_MONITORING",
]);

function formatDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  if (m === 0) return `${rem}s`;
  return `${m}p ${String(rem).padStart(2, "0")}s`;
}

function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

function safeTimestamp(iso?: string | null): number | null {
  if (!iso) return null;
  const parsed = Date.parse(iso);
  return Number.isNaN(parsed) ? null : parsed;
}

function getNum(obj: Record<string, unknown> | undefined, key: string): number | null {
  const v = obj?.[key];
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function getBool(obj: Record<string, unknown> | undefined, key: string): boolean {
  return obj?.[key] === true;
}

function getStr(obj: Record<string, unknown> | undefined, key: string): string | null {
  const v = obj?.[key];
  return typeof v === "string" && v.trim() ? v.trim() : null;
}

function translateAuditLog(entry: LiveLogEntry): FriendlyTimelineItem | null {
  if (entry.event === "connect" || entry.event === "stream_end" || entry.event === "reconnect") {
    return null;
  }

  if (entry.event === "status_snapshot") {
    return null;
  }

  if (entry.event === "status_update") {
    if (entry.errorMessage) {
      return {
        id: entry.id,
        time: entry.time,
        title: "Phát sinh lỗi khi xử lý",
        detail: diagnosticText(entry.errorMessage),
        tone: "error",
      };
    }
    if (entry.status && DONE_STATUSES.has(entry.status)) {
      return {
        id: entry.id,
        time: entry.time,
        title: displayLabel(entry.status),
        detail: entry.message || "Bản thảo đã sẵn sàng để bạn kiểm tra.",
        tone: "success",
      };
    }
    return null;
  }

  if (entry.event !== "audit_log") return null;

  const action = entry.action || "";
  const details = entry.details || {};
  const taskName = entry.taskName || getStr(details, "task_name") || "";
  const latencyMs = getNum(details, "latency_ms");
  const durText = latencyMs !== null ? ` (${formatDuration(latencyMs / 1000)})` : "";

  if (action === "orchestrator.job_created") {
    return {
      id: entry.id,
      time: entry.time,
      title: "Đã khởi tạo yêu cầu viết bài",
      tone: "info",
    };
  }

  if (action === "ai.call_started") {
    if (taskName === "stage7_content_brief") {
      return {
        id: entry.id,
        time: entry.time,
        title: "AI đang lập dàn ý & yêu cầu bài viết",
        detail: "Thường mất 1–2 phút",
        tone: "info",
      };
    }
    if (taskName === "stage9_section_writer") {
      return {
        id: entry.id,
        time: entry.time,
        title: "AI đang viết bản thảo chi tiết",
        detail: "Thường mất 1–3 phút",
        tone: "info",
      };
    }
    if (taskName === "stage9_editor_polish") {
      return {
        id: entry.id,
        time: entry.time,
        title: "AI đang biên tập & chuẩn hóa văn phong",
        detail: "Kiểm tra độ dài, cấu trúc và quy tắc viết",
        tone: "info",
      };
    }
    if (taskName === "stage20_qa_judge") {
      return {
        id: entry.id,
        time: entry.time,
        title: "AI đang chấm điểm chất lượng bài viết",
        tone: "info",
      };
    }
    if (taskName) {
      return {
        id: entry.id,
        time: entry.time,
        title: `Đang chạy: ${displayLabel(taskName)}`,
        tone: "info",
      };
    }
  }

  if (action === "ai.call_completed") {
    if (taskName === "stage7_content_brief") {
      return {
        id: entry.id,
        time: entry.time,
        title: `Đã lập xong dàn ý bài viết${durText}`,
        tone: "success",
      };
    }
    if (taskName === "stage9_section_writer") {
      return {
        id: entry.id,
        time: entry.time,
        title: `Đã viết xong bản thảo nháp${durText}`,
        tone: "success",
      };
    }
    if (taskName === "stage9_editor_polish") {
      return {
        id: entry.id,
        time: entry.time,
        title: `Đã biên tập & chuẩn hóa xong${durText}`,
        tone: "success",
      };
    }
    if (taskName === "stage20_qa_judge") {
      return {
        id: entry.id,
        time: entry.time,
        title: `Đã chấm điểm bài viết xong${durText}`,
        tone: "success",
      };
    }
  }

  if (action === "ai.call_failed" || action.includes("failed") || action.includes("error")) {
    const err = getStr(details, "error") || getStr(details, "message") || "Tác vụ AI gặp sự cố";
    return {
      id: entry.id,
      time: entry.time,
      title: `Sự cố ở bước ${taskName ? displayLabel(taskName) : "xử lý"}`,
      detail: diagnosticText(err),
      tone: "error",
    };
  }

  if (action === "content.stage8_fact_sheet_created") {
    const facts = getNum(details, "verified_facts_count");
    const degraded = getBool(details, "degraded_retrieval");
    return {
      id: entry.id,
      time: entry.time,
      title: `Đã tổng hợp ${facts ?? 0} dữ kiện từ Kho tri thức`,
      detail: degraded ? "Dùng chế độ tra cứu dự phòng (lexical)" : undefined,
      tone: degraded ? "warn" : "success",
    };
  }

  if (action === "content.stage9_draft_generated") {
    const wc = getNum(details, "word_count");
    return {
      id: entry.id,
      time: entry.time,
      title: wc ? `Hoàn tất bản thảo (${wc.toLocaleString("vi-VN")} từ)` : "Hoàn tất bản thảo",
      tone: "success",
    };
  }

  if (action === "content.stage12_meta_schema_generated") {
    const schemas = Array.isArray(details.schema_types) ? details.schema_types.join(", ") : "";
    return {
      id: entry.id,
      time: entry.time,
      title: "Đã tạo Meta SEO & Schema",
      detail: schemas ? `Schema: ${schemas}` : undefined,
      tone: "success",
    };
  }

  if (action === "content.stage13_pre_qa_completed") {
    const geo = getNum(details, "geo_readiness_score");
    const warns = getNum(details, "warnings_count");
    return {
      id: entry.id,
      time: entry.time,
      title: "Đã kiểm tra nhanh trước khi duyệt",
      detail: [
        geo !== null ? `GEO ${geo}/100` : null,
        warns !== null && warns > 0 ? `${warns} lưu ý nhỏ` : null,
      ]
        .filter(Boolean)
        .join(" · "),
      tone: "info",
    };
  }

  return null;
}

export function LiveJobProgressCard({
  jobId,
  job,
  logs,
  streamConnected,
  onOpenApprovals,
  onReconnect,
}: LiveJobProgressCardProps) {
  const [viewMode, setViewMode] = useState<"progress" | "technical">("progress");
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [copied, setCopied] = useState(false);

  const effectiveStatus = useMemo(() => {
    for (let i = logs.length - 1; i >= 0; i--) {
      const l = logs[i];
      if ((l.event === "status_update" || l.event === "status_snapshot") && l.status) {
        return l.status;
      }
    }
    return job?.status || null;
  }, [logs, job?.status]);

  const isRunning = Boolean(effectiveStatus && ACTIVE_STATUSES.has(effectiveStatus));
  const isDone = Boolean(effectiveStatus && DONE_STATUSES.has(effectiveStatus));
  const isFailed = effectiveStatus === "FAILED_NEEDS_HUMAN" || effectiveStatus === "REJECTED";

  useEffect(() => {
    if (!jobId || !isRunning) return;
    setNowMs(Date.now());
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [jobId, isRunning]);

  const analysis = useMemo(() => {
    let briefStartedAt: number | null = null;
    let briefDone = false;
    let briefDurationSec: number | null = null;

    let factDone = false;
    let factCount: number | null = null;
    let factDegraded = false;
    let draftPhaseStartedAt: number | null = null;

    let writerStartedAt: number | null = null;
    let writerDone = false;
    let writerDurationSec: number | null = null;
    let polishStartedAt: number | null = null;
    let polishDone = false;
    let polishDurationSec: number | null = null;
    let wordCount: number | null = null;

    let seoDone = false;
    let geoScore: number | null = null;
    let schemaTypes: string[] = [];

    let lastActiveStepStartMs: number | null = null;

    for (const entry of logs) {
      const details = entry.details || {};
      const taskName = entry.taskName || getStr(details, "task_name") || "";

      if (entry.event === "audit_log") {
        if (entry.action === "orchestrator.state_transition") {
          const toStatus = getStr(details, "to_status");
          if (toStatus === "BRIEFING" && !briefStartedAt) {
            briefStartedAt = entry.timestampMs;
            lastActiveStepStartMs = entry.timestampMs;
          }
          if (toStatus === "BRIEF_READY" || toStatus === "DRAFTING") {
            briefDone = true;
            if (toStatus === "DRAFTING" && !draftPhaseStartedAt) {
              draftPhaseStartedAt = entry.timestampMs;
              lastActiveStepStartMs = entry.timestampMs;
            }
          }
        }

        if (entry.action === "ai.call_started") {
          if (taskName === "stage7_content_brief") {
            briefStartedAt = entry.timestampMs;
            lastActiveStepStartMs = entry.timestampMs;
          } else if (taskName === "stage9_section_writer") {
            briefDone = true;
            factDone = true;
            writerStartedAt = entry.timestampMs;
            lastActiveStepStartMs = entry.timestampMs;
          } else if (taskName === "stage9_editor_polish") {
            briefDone = true;
            factDone = true;
            writerDone = true;
            polishStartedAt = entry.timestampMs;
            lastActiveStepStartMs = entry.timestampMs;
          }
        }

        if (entry.action === "ai.call_completed") {
          const lat = getNum(details, "latency_ms");
          if (taskName === "stage7_content_brief") {
            briefDone = true;
            if (lat !== null) briefDurationSec = lat / 1000;
          } else if (taskName === "stage9_section_writer") {
            writerDone = true;
            if (lat !== null) writerDurationSec = lat / 1000;
          } else if (taskName === "stage9_editor_polish") {
            polishDone = true;
            if (lat !== null) polishDurationSec = lat / 1000;
          }
        }

        if (entry.action === "content.stage8_fact_sheet_created") {
          briefDone = true;
          factDone = true;
          factCount = getNum(details, "verified_facts_count");
          factDegraded = getBool(details, "degraded_retrieval");
        }

        if (entry.action === "content.stage9_draft_generated") {
          briefDone = true;
          factDone = true;
          writerDone = true;
          polishDone = true;
          wordCount = getNum(details, "word_count");
        }

        if (entry.action === "content.stage12_meta_schema_generated") {
          seoDone = true;
          if (Array.isArray(details.schema_types)) {
            schemaTypes = details.schema_types.map(String);
          }
        }

        if (entry.action === "content.stage13_pre_qa_completed") {
          seoDone = true;
          geoScore = getNum(details, "geo_readiness_score");
          if (wordCount === null) wordCount = getNum(details, "word_count");
        }
      }
    }

    // Infer progress from job status when reconnecting mid-run or viewing finished job
    if (effectiveStatus === "BRIEF_READY" || effectiveStatus === "DRAFTING") {
      briefDone = true;
    }
    if (isDone || effectiveStatus === "QA_CHECKING") {
      briefDone = true;
      factDone = true;
      writerDone = true;
      polishDone = true;
      seoDone = true;
    }

    const totalWriteDuration =
      writerDurationSec !== null || polishDurationSec !== null
        ? (writerDurationSec || 0) + (polishDurationSec || 0)
        : null;

    const steps: PipelineStep[] = [
      {
        key: "brief",
        label: "1. Lập dàn ý & yêu cầu bài viết",
        detail: briefDone
          ? "Đã hoàn tất dàn ý theo quy tắc dự án"
          : effectiveStatus === "BRIEFING"
            ? "AI đang phân tích chủ đề và lập cấu trúc bài..."
            : "Đang chờ bắt đầu",
        state: briefDone
          ? "done"
          : effectiveStatus === "BRIEFING"
            ? "active"
            : isFailed
              ? "error"
              : "pending",
        durationSec: briefDurationSec,
      },
      {
        key: "facts",
        label: "2. Tra cứu Kho tri thức & dữ kiện",
        detail: factDone
          ? factCount !== null
            ? `Đã tổng hợp ${factCount} dữ kiện xác thực`
            : "Đã hoàn tất tra cứu dữ kiện"
          : briefDone && effectiveStatus === "DRAFTING" && !writerStartedAt
            ? "Đang tìm tài liệu và trích xuất dữ kiện từ Kho tri thức..."
            : "Chờ bước lập dàn ý xong",
        state: factDone
          ? "done"
          : briefDone && effectiveStatus === "DRAFTING" && !writerStartedAt
            ? "active"
            : isFailed && briefDone && !factDone
              ? "error"
              : "pending",
        warning: factDegraded ? "Dùng chế độ tra cứu dự phòng" : null,
      },
      {
        key: "draft",
        label: "3. Viết bản thảo & biên tập",
        detail:
          writerDone && polishDone
            ? wordCount
              ? `Hoàn tất bản thảo ${wordCount.toLocaleString("vi-VN")} từ`
              : "Đã viết và biên tập hoàn chỉnh"
            : polishStartedAt && !polishDone
              ? "Đã viết xong nháp — AI đang biên tập & chuốt văn phong..."
              : writerStartedAt && !writerDone
                ? "AI đang viết nội dung chi tiết từng phần..."
                : "Chờ bước tra cứu dữ kiện xong",
        state:
          writerDone && polishDone
            ? "done"
            : writerStartedAt || polishStartedAt
              ? "active"
              : isFailed && factDone && !polishDone
                ? "error"
                : "pending",
        durationSec: totalWriteDuration,
      },
      {
        key: "finalize",
        label: "4. Hoàn thiện SEO & sẵn sàng duyệt",
        detail: isDone
          ? [
              geoScore !== null ? `GEO ${geoScore}/100` : null,
              schemaTypes.length > 0 ? `Schema: ${schemaTypes.join(", ")}` : null,
              job?.last_qa_score !== null && job?.last_qa_score !== undefined
                ? `Điểm QA: ${job.last_qa_score}/100`
                : null,
            ]
              .filter(Boolean)
              .join(" · ") || displayLabel(effectiveStatus)
          : effectiveStatus === "QA_CHECKING"
            ? "Đang chấm điểm chất lượng bài viết..."
            : seoDone
              ? "Đã tạo Meta SEO & Schema"
              : "Tạo Meta SEO, Schema và kiểm tra nhanh",
        state: isDone
          ? "done"
          : effectiveStatus === "QA_CHECKING"
            ? "active"
            : isFailed && polishDone
              ? "error"
              : "pending",
      },
    ];

    let currentHeadline = "Đang chuẩn bị xử lý...";
    let currentSubtext = "";
    if (isDone) {
      currentHeadline = displayLabel(effectiveStatus);
      currentSubtext = wordCount
        ? `Hoàn tất bản thảo ${wordCount.toLocaleString("vi-VN")} từ — bạn có thể mở duyệt ngay.`
        : "Bài viết đã xử lý xong và sẵn sàng chuyển sang bước tiếp theo.";
    } else if (isFailed) {
      currentHeadline = displayLabel(effectiveStatus);
      currentSubtext = job?.error_message
        ? diagnosticText(job.error_message)
        : "Quá trình xử lý gặp sự cố, vui lòng kiểm tra chi tiết.";
    } else if (polishStartedAt && !polishDone) {
      currentHeadline = "AI đang biên tập & chuẩn hóa bài viết";
      currentSubtext = "Bước cuối cùng trước khi hoàn tất bản thảo (thường mất 1–3 phút).";
    } else if (writerStartedAt && !writerDone) {
      currentHeadline = "AI đang viết nội dung bài viết";
      currentSubtext = "Đang triển khai từng mục theo dàn ý và Kho tri thức (thường mất 1–3 phút).";
    } else if (briefDone && effectiveStatus === "DRAFTING" && !factDone) {
      currentHeadline = "Đang tra cứu Kho tri thức";
      currentSubtext = "Hệ thống đang lọc dữ kiện liên quan để đảm bảo nội dung chính xác.";
    } else if (effectiveStatus === "BRIEFING") {
      currentHeadline = "AI đang lập dàn ý & yêu cầu bài viết";
      currentSubtext = "Đang phân tích từ khóa, ý định tìm kiếm và quy tắc viết của dự án.";
    } else if (effectiveStatus === "QA_CHECKING") {
      currentHeadline = "AI đang chấm điểm chất lượng bài viết";
      currentSubtext = "Đang đối chiếu với bộ tiêu chí SEO/GEO của dự án.";
    } else if (effectiveStatus === "QUEUED") {
      currentHeadline = "Đang trong hàng chờ xử lý";
      currentSubtext = "Hệ thống sẽ tự động bắt đầu ngay khi sẵn sàng.";
    }

    const timeline = logs
      .map(translateAuditLog)
      .filter((item): item is FriendlyTimelineItem => item !== null)
      .slice(-8)
      .reverse();

    return {
      steps,
      currentHeadline,
      currentSubtext,
      timeline,
      lastActiveStepStartMs,
      wordCount,
      geoScore,
    };
  }, [logs, effectiveStatus, isDone, isFailed, job?.error_message, job?.last_qa_score]);

  const jobCreatedMs = safeTimestamp(job?.created_at);
  const totalElapsedSec =
    jobCreatedMs && isRunning ? Math.max(0, Math.floor((nowMs - jobCreatedMs) / 1000)) : null;
  const stepElapsedSec =
    analysis.lastActiveStepStartMs && isRunning
      ? Math.max(0, Math.floor((nowMs - analysis.lastActiveStepStartMs) / 1000))
      : totalElapsedSec;

  const articleTitle =
    (typeof job?.metadata?.main_keyword === "string" && job.metadata.main_keyword.trim()) ||
    job?.slug ||
    jobId ||
    "";

  const handleCopyLogs = async () => {
    const content = logs.map((l) => `[${l.time}] ${l.event} ${l.rawText}`).join("\n");
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0 flex-1">
            <CardTitle className="flex items-center gap-2 text-base">
              <Activity className="h-4 w-4 text-blue-600" />
              Tiến trình xử lý trực tiếp
              {jobId && isRunning && streamConnected && (
                <Badge variant="success" className="ml-1">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500" />
                  Đang chạy
                </Badge>
              )}
              {jobId && isRunning && !streamConnected && (
                <Badge variant="warning" className="ml-1">
                  Đang nối lại...
                </Badge>
              )}
              {jobId && isDone && (
                <Badge variant="success" className="ml-1">
                  Hoàn tất
                </Badge>
              )}
              {jobId && isFailed && (
                <Badge variant="destructive" className="ml-1">
                  Cần kiểm tra
                </Badge>
              )}
            </CardTitle>
            <CardDescription className="mt-1 line-clamp-2">
              {jobId
                ? articleTitle
                : "Chọn 'Theo dõi tiến trình' ở một bài viết để xem AI đang xử lý tới bước nào."}
            </CardDescription>
          </div>

          {jobId && (
            <div className="inline-flex shrink-0 items-center rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-[11px] font-medium">
              <button
                type="button"
                onClick={() => setViewMode("progress")}
                className={cn(
                  "rounded-md px-2.5 py-1 transition-colors",
                  viewMode === "progress"
                    ? "bg-white text-slate-900 shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                Tiến trình
              </button>
              <button
                type="button"
                onClick={() => setViewMode("technical")}
                className={cn(
                  "inline-flex items-center gap-1 rounded-md px-2.5 py-1 transition-colors",
                  viewMode === "technical"
                    ? "bg-white text-slate-900 shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                <Terminal className="h-3 w-3" />
                Kỹ thuật
              </button>
            </div>
          )}
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {!jobId ? (
          <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/70 px-4 py-10 text-center">
            <Sparkles className="mb-2 h-6 w-6 text-slate-400" />
            <p className="text-sm font-medium text-slate-700">Chưa chọn bài viết để theo dõi</p>
            <p className="mt-1 max-w-xs text-xs text-slate-500">
              Bấm <strong>Theo dõi tiến trình</strong> ở bất kỳ bài viết nào bên trái để xem tiến độ từng bước theo thời gian thực.
            </p>
          </div>
        ) : viewMode === "progress" ? (
          <>
            {/* Top Status Highlight Banner */}
            <div
              className={cn(
                "rounded-xl border px-3.5 py-3",
                isDone
                  ? "border-emerald-200 bg-emerald-50/70"
                  : isFailed
                    ? "border-rose-200 bg-rose-50/70"
                    : "border-blue-200 bg-blue-50/60"
              )}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-2.5">
                  {isDone ? (
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                  ) : isFailed ? (
                    <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                  ) : (
                    <Loader2 className="mt-0.5 h-4 w-4 shrink-0 animate-spin text-blue-600" />
                  )}
                  <div>
                    <p
                      className={cn(
                        "text-sm font-semibold",
                        isDone ? "text-emerald-900" : isFailed ? "text-rose-900" : "text-blue-950"
                      )}
                    >
                      {analysis.currentHeadline}
                    </p>
                    {analysis.currentSubtext && (
                      <p
                        className={cn(
                          "mt-0.5 text-xs",
                          isDone ? "text-emerald-800" : isFailed ? "text-rose-800" : "text-blue-800"
                        )}
                      >
                        {analysis.currentSubtext}
                      </p>
                    )}
                  </div>
                </div>

                {isRunning && totalElapsedSec !== null && (
                  <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-white/90 px-2.5 py-1 font-mono text-[11px] font-semibold text-blue-900 shadow-sm ring-1 ring-blue-200">
                    <Clock className="h-3 w-3 text-blue-600" />
                    {formatClock(totalElapsedSec)}
                  </span>
                )}
              </div>

              {isRunning && stepElapsedSec !== null && stepElapsedSec >= 90 && (
                <div className="mt-2.5 flex items-center gap-1.5 rounded-lg bg-white/80 px-2.5 py-1.5 text-[11px] text-amber-800 ring-1 ring-amber-200">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                  <span>
                    Bước hiện tại đang xử lý dữ liệu dài hơn bình thường ({formatDuration(stepElapsedSec)}), hệ thống vẫn đang chờ AI phản hồi...
                  </span>
                </div>
              )}

              {isRunning && !streamConnected && onReconnect && (
                <div className="mt-2.5 flex items-center justify-between gap-2 rounded-lg bg-white/80 px-2.5 py-1.5 text-[11px] text-slate-700 ring-1 ring-slate-200">
                  <span>Kết nối trực tiếp tạm gián đoạn (vẫn tự cập nhật mỗi 5s).</span>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-6 px-2 text-[11px]"
                    onClick={() => onReconnect(jobId)}
                  >
                    <RefreshCw className="h-3 w-3" />
                    Nối lại
                  </Button>
                </div>
              )}

              {isDone && onOpenApprovals && (
                <div className="mt-2.5 flex items-center justify-end">
                  <Button
                    size="sm"
                    variant="default"
                    className="h-7 text-xs"
                    onClick={() => onOpenApprovals(jobId)}
                  >
                    <ExternalLink className="h-3 w-3" />
                    Mở duyệt nội dung
                  </Button>
                </div>
              )}
            </div>

            {/* 4-Step Visual Pipeline Stepper */}
            <div className="space-y-2">
              {analysis.steps.map((step) => (
                <div
                  key={step.key}
                  className={cn(
                    "flex items-start gap-3 rounded-lg border px-3 py-2.5 transition-colors",
                    step.state === "active"
                      ? "border-blue-200 bg-blue-50/40"
                      : step.state === "done"
                        ? "border-emerald-100 bg-emerald-50/30"
                        : step.state === "error"
                          ? "border-rose-200 bg-rose-50/40"
                          : "border-slate-100 bg-slate-50/40 opacity-75"
                  )}
                >
                  <div className="mt-0.5 shrink-0">
                    {step.state === "done" ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                    ) : step.state === "active" ? (
                      <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                    ) : step.state === "error" ? (
                      <XCircle className="h-4 w-4 text-rose-600" />
                    ) : (
                      <span className="mt-0.5 block h-3.5 w-3.5 rounded-full border-2 border-slate-300 bg-white" />
                    )}
                  </div>

                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <p
                        className={cn(
                          "text-xs font-semibold",
                          step.state === "active"
                            ? "text-blue-950"
                            : step.state === "done"
                              ? "text-slate-800"
                              : step.state === "error"
                                ? "text-rose-900"
                                : "text-slate-500"
                        )}
                      >
                        {step.label}
                      </p>
                      {step.durationSec !== null && step.durationSec !== undefined && (
                        <span className="shrink-0 rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-500 ring-1 ring-slate-200">
                          {formatDuration(step.durationSec)}
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 text-[11px] text-slate-600">{step.detail}</p>
                    {step.warning && (
                      <p className="mt-1 inline-flex items-center gap-1 rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 ring-1 ring-amber-200">
                        <AlertTriangle className="h-2.5 w-2.5" />
                        {step.warning}
                      </p>
                    )}
                  </div>
                </div>
              ))}
            </div>

            {/* Clean Recent Milestones */}
            {analysis.timeline.length > 0 && (
              <div className="border-t border-slate-100 pt-3">
                <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                  Mốc cập nhật gần nhất
                </p>
                <div className="max-h-[150px] space-y-1.5 overflow-y-auto pr-1">
                  {analysis.timeline.map((item) => (
                    <div key={item.id} className="flex items-start gap-2 text-xs">
                      <span className="shrink-0 font-mono text-[11px] text-slate-400">
                        {item.time}
                      </span>
                      <span
                        className={cn(
                          "mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full",
                          item.tone === "success"
                            ? "bg-emerald-500"
                            : item.tone === "warn"
                              ? "bg-amber-500"
                              : item.tone === "error"
                                ? "bg-rose-500"
                                : "bg-blue-500"
                        )}
                      />
                      <div className="min-w-0 flex-1">
                        <span className="font-medium text-slate-700">{item.title}</span>
                        {item.detail && (
                          <span className="ml-1.5 text-[11px] text-slate-500">— {item.detail}</span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        ) : (
          <div className="space-y-2">
            <div className="flex items-center justify-between text-[11px] text-slate-500">
              <span className="truncate font-mono">Mã bài: {jobId}</span>
              <Button
                size="sm"
                variant="outline"
                className="h-7 gap-1 px-2 text-[11px]"
                onClick={handleCopyLogs}
                disabled={logs.length === 0}
              >
                {copied ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
                {copied ? "Đã chép" : "Sao chép log"}
              </Button>
            </div>
            <div className="h-[320px] overflow-y-auto rounded-xl bg-slate-950 p-4 font-mono text-[11px] leading-relaxed text-slate-200">
              {logs.length === 0 ? (
                <p className="text-slate-500">Chưa có dòng nhật ký kỹ thuật nào.</p>
              ) : (
                logs.map((l) => (
                  <div key={l.id} className="mb-1.5 break-all">
                    <span className="text-slate-500">[{l.time}]</span>{" "}
                    <span className="font-semibold text-sky-400">{l.event}</span>{" "}
                    <span className="text-slate-200">{l.rawText}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
