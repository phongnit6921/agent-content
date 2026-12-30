import { displayLabel } from "@/lib/labels";
import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Code2,
  Download,
  Edit3,
  ExternalLink,
  FileDiff,
  FileText,
  Globe,
  Image as ImageIcon,
  Link2,
  ListTree,
  Loader2,
  Lock,
  Map as MapIcon,
  RefreshCcw,
  Rocket,
  RotateCcw,
  Save,
  Scissors,
  ShieldAlert,
  Undo2,
  XCircle,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Input, Textarea } from "@/components/ui/input";
import { StageContextBar } from "@/components/knowledge/StageContextBar";
import { Module2WorkflowStepper } from "@/components/articles/Module2WorkflowStepper";
import { ArticleExportButtons } from "@/components/articles/ArticleExportButtons";
import {
  getPortalStatusBadgeMeta,
  HanhFeedbackBanner,
} from "@/components/articles/TomecPortalPanel";
import { api } from "@/lib/api";
import type { TomecPortalJobMeta } from "@/types/api";
import {
  buildSandboxedPreviewSrcDoc,
  cn,
  formatDateTime,
} from "@/lib/utils";
import { evaluateMediaAssetsReadiness, getQueueItemStageMeta } from "@/lib/workflow";

interface ApprovalsPageProps {
  selectedProjectId: string | null;
  focusedJobId?: string | null;
  onClearFocusJob?: () => void;
  onOpenInternalLinks?: (jobId?: string) => void;
  onOpenMediaStudio?: (jobId?: string) => void;
  onOpenAudit?: (jobId?: string) => void;
  onNavigateToJobs?: (jobId?: string) => void;
  onNavigateToStrategy?: () => void;
}

type LeftTab = "preview" | "outline" | "editor" | "diff" | "meta" | "links";

function rewriteLocalMediaUrlsInHtml(html: string, jobId: string, version: number): string {
  if (!html) return html;
  const origin = typeof window !== "undefined" ? window.location.origin : "";
  return html.replace(
    /(<img\b[^>]*\bsrc=["'])(?:\.\/)?assets\/([^"']+)(["'])/gi,
    (_m, prefix: string, fname: string, suffix: string) =>
      `${prefix}${origin}${api.getArticleMediaUrl(jobId, fname, version)}${suffix}`
  );
}

const DIFF_SOURCE_LABELS: Record<string, string> = {
  cms_live_backup: "Bản sao lưu toàn văn trên WordPress",
  scraped_full_markdown: "Toàn văn bài đã xuất bản",
  raw_draft: "Bản Nháp Đầu Tiên (02_draft_raw.md)",
  summary_fallback: "Tóm tắt bài cũ (Dự phòng)",
  none: "Chưa có bản cũ",
};

const READINESS_META: Record<
  string,
  { label: string; variant: "success" | "warning" | "destructive" | "info" }
> = {
  PUBLISH_READY: { label: "Đạt kiểm tra trước xuất bản", variant: "success" },
  CMS_DRAFT_READY: { label: "Sẵn sàng lưu bản nháp", variant: "info" },
  NEEDS_DATA_COMPLETION: { label: "CHỜ ĐIỀN [CẦN BỔ SUNG]", variant: "warning" },
  BLOCKED: { label: "ĐANG CHẶN XUẤT BẢN", variant: "destructive" },
};

export function ApprovalsPage({
  selectedProjectId,
  focusedJobId,
  onClearFocusJob,
  onOpenInternalLinks,
  onOpenMediaStudio,
  onOpenAudit,
  onNavigateToJobs,
  onNavigateToStrategy,
}: ApprovalsPageProps) {
  const qc = useQueryClient();
  const [activeJobId, setActiveJobId] = useState<string | null>(focusedJobId || null);
  const [pinnedJobId, setPinnedJobId] = useState<string | null>(focusedJobId || null);
  const [leftTab, setLeftTab] = useState<LeftTab>("preview");
  const [showReviseBox, setShowReviseBox] = useState(false);
  const [reviseNotes, setReviseNotes] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [feedback, setFeedback] = useState<{
    type: "ok" | "err";
    msg: string;
    actionLabel?: string;
    onAction?: () => void;
  } | null>(null);
  const [mediaVersion] = useState<number>(() => Date.now());

  // Inline Placeholder Fill & Markdown Editor state (`F01`)
  const [placeholderValues, setPlaceholderValues] = useState<Record<string, string>>({});
  const [editorMarkdown, setEditorMarkdown] = useState("");
  const [editorSeoTitle, setEditorSeoTitle] = useState("");
  const [editorMetaDesc, setEditorMetaDesc] = useState("");

  // Dual-AI same-provider manual confirmation (`F04`)
  const [confirmSameProviderQa, setConfirmSameProviderQa] = useState(false);

  useEffect(() => {
    if (focusedJobId) {
      setActiveJobId(focusedJobId);
      setPinnedJobId(focusedJobId);
      setFeedback(null);
      onClearFocusJob?.();
    }
  }, [focusedJobId, onClearFocusJob]);

  const queueQuery = useQuery({
    queryKey: ["approvals", selectedProjectId],
    queryFn: () => api.listApprovals(selectedProjectId),
    refetchInterval: 8_000,
  });

  const allQueue = queueQuery.data || [];
  const getItemPortalMeta = (item: (typeof allQueue)[number]): TomecPortalJobMeta | undefined => {
    const raw = (item.job.metadata as Record<string, unknown> | undefined)?.tomec_portal;
    return raw && typeof raw === "object" ? (raw as TomecPortalJobMeta) : undefined;
  };
  const step1Queue = allQueue.filter((item) => {
    const stage = getQueueItemStageMeta(item).stageKey;
    return stage === "step1_content" || stage === "failed";
  });
  const pendingLinksCount = allQueue.filter(
    (item) => getQueueItemStageMeta(item).stageKey === "step2_links"
  ).length;
  const pinnedItem = pinnedJobId
    ? allQueue.find(
        (item) =>
          item.job.job_id === pinnedJobId &&
          !step1Queue.some((q) => q.job.job_id === pinnedJobId)
      )
    : undefined;
  const queue = pinnedItem ? [pinnedItem, ...step1Queue] : step1Queue;

  useEffect(() => {
    if (queue.length === 0) {
      setActiveJobId(null);
      return;
    }
    if (!activeJobId || !queue.some((q) => q.job.job_id === activeJobId)) {
      const firstContent =
        queue.find((q) => q.job.status === "AWAITING_APPROVAL") || queue[0];
      setActiveJobId(firstContent.job.job_id);
    }
  }, [queue, activeJobId]);

  const detailQuery = useQuery({
    queryKey: ["approval-detail", activeJobId],
    queryFn: () => api.getApprovalDetail(activeJobId!),
    enabled: Boolean(activeJobId),
  });

  useEffect(() => {
    const d = detailQuery.data;
    if (!d) return;
    setPlaceholderValues({});
    setConfirmSameProviderQa(false);
    setEditorMarkdown(d.payload?.markdown_content || "");
    setEditorSeoTitle(d.payload?.metadata.seo_title || "");
    setEditorMetaDesc(d.payload?.metadata.meta_description || "");
  }, [detailQuery.data?.job.job_id, detailQuery.data?.job.updated_at]);

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ["approvals"] });
    qc.invalidateQueries({ queryKey: ["approval-detail", activeJobId] });
    qc.invalidateQueries({ queryKey: ["jobs"] });
    qc.invalidateQueries({ queryKey: ["topical-map"] });
    qc.invalidateQueries({ queryKey: ["dashboard"] });
    qc.invalidateQueries({ queryKey: ["projects"] });
  };

  const approveContentMutation = useMutation({
    mutationFn: (args: { jobId: string; confirmSameProvider: boolean }) =>
      api.approveContent(args.jobId, {
        confirm_same_provider_qa: args.confirmSameProvider,
        notes: "Đã duyệt nội dung Đã duyệt trên Tổng quan",
      }),
    onSuccess: (res) => {
      setFeedback({
        type: "ok",
        msg: "Đã duyệt nội dung! Bài viết đã mở khóa và chuyển sang Bước 2: Liên kết nội bộ.",
      });
      invalidateAll();
      if (onOpenInternalLinks) {
        onOpenInternalLinks(res.job.job_id);
      } else if (onOpenMediaStudio) {
        onOpenMediaStudio(res.job.job_id);
      }
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const reopenContentMutation = useMutation({
    mutationFn: (jobId: string) =>
      api.reopenContent(jobId, "Mở lại chỉnh sửa nội dung từ Trung tâm Duyệt bài"),
    onSuccess: () => {
      setFeedback({
        type: "ok",
        msg: "Đã đưa bài về Bước 1 (Chờ duyệt nội dung) để bạn chỉnh sửa chữ.",
      });
      invalidateAll();
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const updateContentMutation = useMutation({
    mutationFn: (args: {
      jobId: string;
      placeholder_replacements?: Record<string, string>;
      markdown_content?: string;
      seo_title?: string;
      meta_description?: string;
      notes?: string;
    }) => {
      const { jobId, ...body } = args;
      return api.updateApprovalContent(jobId, body);
    },
    onSuccess: (updated) => {
      setPlaceholderValues({});
      setEditorMarkdown(updated.payload?.markdown_content || "");
      setEditorSeoTitle(updated.payload?.metadata.seo_title || "");
      setEditorMetaDesc(updated.payload?.metadata.meta_description || "");
      const rem = updated.placeholders.length;
      setFeedback({
        type: "ok",
        msg:
          rem === 0
            ? "Đã lưu nội dung & chạy lại kiểm tra tự động (không gọi AI): Không còn thẻ [CẦN BỔ SUNG] — bạn có thể bấm Duyệt nội dung để sang Bước 2 (Liên kết nội bộ)!"
            : `Đã cập nhật nội dung & chạy lại kiểm tra tự động: còn ${rem} thẻ [CẦN BỔ SUNG] cần điền nốt.`,
      });
      invalidateAll();
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const reviseMutation = useMutation({
    mutationFn: ({ jobId, notes }: { jobId: string; notes: string[] }) =>
      api.reviseJob(jobId, { notes, rerun: true, run_async: true }),
    onSuccess: () => {
      setShowReviseBox(false);
      setReviseNotes("");
      setFeedback({
        type: "ok",
        msg: "Đã đẩy ngược bài viết về mục Viết bài để AI viết lại theo ghi chú và gửi lại cho bạn duyệt.",
      });
      invalidateAll();
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const shortenMutation = useMutation({
    mutationFn: ({ jobId, warnings }: { jobId: string; warnings: string[] }) =>
      api.reviseJob(jobId, {
        notes: [
          "Rút gọn bài viết hiện tại về khoảng mục tiêu trong cảnh báo độ dài bên dưới. Cắt ý trùng lặp và diễn đạt dài dòng; giữ ý chính, dữ kiện đã có nguồn, lưu ý chuyên môn, liên kết, cấu trúc và khối liên hệ bắt buộc. Không thêm thông tin mới.",
          ...warnings,
        ],
        rerun: true,
        run_async: true,
      }),
    onSuccess: () => {
      setFeedback({ type: "ok", msg: "Đã gửi yêu cầu AI rút gọn bài viết. Bản sau khi sửa sẽ được gửi lại để bạn duyệt." });
      invalidateAll();
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const rejectMutation = useMutation({
    mutationFn: ({ jobId, reason }: { jobId: string; reason: string }) =>
      api.rejectJob(jobId, reason),
    onSuccess: () => {
      setShowRejectBox(false);
      setRejectReason("");
      setFeedback({ type: "ok", msg: "Đã từ chối và hủy Bài viết." });
      invalidateAll();
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const rewriteFromScratchMutation = useMutation({
    mutationFn: ({ jobId, autoStart }: { jobId: string; autoStart: boolean }) =>
      api.rewriteJobFromScratch(jobId, { auto_start: autoStart, run_async: true }),
    onSuccess: (res) => {
      const newJobId = res.new_job?.job_id;
      invalidateAll();
      setFeedback({
        type: "ok",
        msg: res.message,
        actionLabel: onNavigateToJobs ? "Mở menu Job theo dõi →" : undefined,
        onAction: onNavigateToJobs ? () => onNavigateToJobs(newJobId) : undefined,
      });
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const returnToStrategyMutation = useMutation({
    mutationFn: (jobId: string) => api.returnJobToStrategy(jobId),
    onSuccess: (res) => {
      invalidateAll();
      setFeedback({
        type: "ok",
        msg: res.message,
        actionLabel: onNavigateToStrategy ? "Mở menu Chiến lược →" : undefined,
        onAction: onNavigateToStrategy,
      });
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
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
      invalidateAll();
      const baseMsg =
        action === "queue_rewrite"
          ? `Đã đưa ${ok}/${total} bài lỗi về hàng chờ viết lại từ đầu trong menu Job (Đang chờ).`
          : `Đã chuyển ${ok}/${total} bài lỗi về lại menu Chiến lược (Chưa chạy).`;
      setFeedback({
        type: errors.length > 0 && ok === 0 ? "err" : "ok",
        msg: errors.length > 0 ? `${baseMsg} Lỗi: ${errors.join("; ")}` : baseMsg,
        actionLabel:
          action === "queue_rewrite"
            ? onNavigateToJobs
              ? "Mở menu Job →"
              : undefined
            : onNavigateToStrategy
            ? "Mở Chiến lược →"
            : undefined,
        onAction:
          action === "queue_rewrite"
            ? onNavigateToJobs
              ? () => onNavigateToJobs()
              : undefined
            : onNavigateToStrategy,
      });
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const failedQueueItems = allQueue.filter((i) => i.job.status === "FAILED_NEEDS_HUMAN");

  const detail = detailQuery.data;
  const activePortalMeta = (detail?.job.metadata as Record<string, unknown> | undefined)
    ?.tomec_portal as TomecPortalJobMeta | undefined;
  const qa = detail?.qa_report;
  const overlengthWarnings = (qa?.soft_warnings || []).filter(
    (warning) => warning.startsWith("[WORD_COUNT]") && warning.includes("vượt")
  );
  const payload = detail?.payload;
  const editorDirty = Boolean(payload && (
    editorMarkdown !== payload.markdown_content ||
    editorSeoTitle !== payload.metadata.seo_title ||
    editorMetaDesc !== payload.metadata.meta_description ||
    Object.values(placeholderValues).some((value) => value.trim())
  ));
  const mediaAssets = payload?.media_assets || [];
  const localMediaCount = mediaAssets.filter((a) => Boolean(a.local_path)).length;
  const mediaReadiness = evaluateMediaAssetsReadiness(mediaAssets);
  const generatedMediaCount = mediaReadiness.readyCount;
  const missingAiMediaCount = mediaReadiness.missingAiCount;
  const contentLockedForMedia =
    detail?.job.status === "AWAITING_MEDIA" || detail?.job.status === "MEDIA_APPROVED";

  const hasPlaceholders = (detail?.placeholders.length ?? 0) > 0;
  const needsSameProviderConfirm = false;
  const readinessKey = hasPlaceholders
    ? "NEEDS_DATA_COMPLETION"
    : qa?.release_readiness || "PUBLISH_READY";
  const readinessMeta = READINESS_META[readinessKey] || READINESS_META.PUBLISH_READY;

  const filledReplacementEntries = Object.entries(placeholderValues).filter(
    ([, val]) => val.trim().length > 0
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold tracking-tight text-slate-900">
            Bước 1: Duyệt nội dung bài viết
          </h1>
          <p className="text-xs text-slate-500">
            Chỉ hiển thị các bài vừa viết xong chưa duyệt nội dung. Sau khi duyệt chữ, bài sẽ chuyển sang <strong>2. Liên kết nội bộ</strong>.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={step1Queue.length > 0 ? "warning" : "success"}>
            {step1Queue.length} bài chờ duyệt chữ
          </Badge>
          {pinnedItem && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setPinnedJobId(null)}
            >
              Ẩn bài đang xem lại
            </Button>
          )}
          {pendingLinksCount > 0 && onOpenInternalLinks && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => onOpenInternalLinks()}
            >
              <Link2 className="h-3.5 w-3.5" />
              Sang Bước 2: Liên kết nội bộ ({pendingLinksCount})
            </Button>
          )}
        </div>
      </div>

      <StageContextBar
        projectId={detailQuery.data?.job.project_id || selectedProjectId}
        moduleId="module_2"
        stages={[7, 8, 9, 12, 13]}
        stageLabel="Module 2 · 1. Duyệt nội dung (Chặng 7–9, 12–13)"
      />

      {feedback && (
        <div
          className={cn(
            "flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-xs",
            feedback.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-700"
          )}
        >
          <span>{feedback.msg}</span>
          {feedback.actionLabel && feedback.onAction && (
            <Button size="sm" variant="outline" className="h-7 bg-white text-xs" onClick={feedback.onAction}>
              {feedback.actionLabel}
            </Button>
          )}
        </div>
      )}

      {failedQueueItems.length >= 2 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50/70 px-4 py-2.5 text-xs text-rose-950">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-600" />
            <span>
              Đang có <strong>{failedQueueItems.length} bài bị lỗi</strong> trong hàng duyệt.
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              className="h-7 bg-white text-[11px]"
              disabled={bulkRecoverMutation.isPending}
              onClick={() => {
                if (
                  window.confirm(
                    `Sao lưu bản cũ và đưa toàn bộ ${failedQueueItems.length} bài lỗi về hàng chờ viết lại từ đầu trong menu Job?`
                  )
                ) {
                  bulkRecoverMutation.mutate({
                    jobIds: failedQueueItems.map((i) => i.job.job_id),
                    action: "queue_rewrite",
                  });
                }
              }}
            >
              <RotateCcw className="h-3 w-3" />
              Đưa tất cả về hàng chờ Job ({failedQueueItems.length})
            </Button>
            <Button
              size="sm"
              variant="outline"
              className="h-7 border-blue-300 bg-white text-[11px] text-blue-800 hover:bg-blue-50"
              disabled={bulkRecoverMutation.isPending}
              onClick={() => {
                if (
                  window.confirm(
                    `Sao lưu bản cũ và chuyển toàn bộ ${failedQueueItems.length} bài lỗi về menu Chiến lược (Chưa chạy)?`
                  )
                ) {
                  bulkRecoverMutation.mutate({
                    jobIds: failedQueueItems.map((i) => i.job.job_id),
                    action: "return_to_strategy",
                  });
                }
              }}
            >
              <MapIcon className="h-3 w-3" />
              Trả tất cả về Chiến lược ({failedQueueItems.length})
            </Button>
          </div>
        </div>
      )}

      {queueQuery.isLoading ? (
        <p className="text-sm text-slate-500">Đang tải hàng đợi duyệt bài...</p>
      ) : queue.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-14 text-center">
            <CheckCircle2 className="mb-3 h-10 w-10 text-emerald-500" />
            <p className="text-sm font-semibold text-slate-800">
              Không có bài viết nào đang chờ duyệt nội dung
            </p>
            <p className="mt-1 max-w-md text-xs text-slate-500">
              Các bài vừa viết xong từ mục <strong>Viết bài</strong> sẽ xuất hiện tại đây để đọc và duyệt chữ. Bài đã duyệt xong sẽ tự chuyển sang <strong>2. Liên kết nội bộ</strong>.
            </p>
            {pendingLinksCount > 0 && onOpenInternalLinks && (
              <Button className="mt-4" size="sm" onClick={() => onOpenInternalLinks()}>
                <Link2 className="h-3.5 w-3.5" />
                Đi tới Bước 2: Liên kết nội bộ ({pendingLinksCount})
              </Button>
            )}
          </CardContent>
        </Card>
      ) : (
        <>
          {/* Horizontal Queue Selector Strip */}
          <div className="flex gap-2.5 overflow-x-auto pb-1">
            {queue.map((item) => {
              const selected = item.job.job_id === activeJobId;
              const stMeta = getQueueItemStageMeta(item);
              const itemPortal = getItemPortalMeta(item);
              const itemPortalBadge = itemPortal?.portal_status
                ? getPortalStatusBadgeMeta(itemPortal.portal_status)
                : null;
              return (
                <button
                  key={item.job.job_id}
                  type="button"
                  onClick={() => {
                    setActiveJobId(item.job.job_id);
                    setFeedback(null);
                    setShowReviseBox(false);
                    setShowRejectBox(false);
                  }}
                  className={cn(
                    "min-w-[250px] max-w-[290px] shrink-0 rounded-xl border p-3 text-left transition",
                    selected
                      ? "border-indigo-600 bg-indigo-600 text-white shadow-sm shadow-indigo-600/20"
                      : itemPortal?.portal_status === "WAIT_CONTENT_REVISE"
                      ? "border-rose-300 bg-rose-50/40 text-slate-800 hover:border-rose-400"
                      : "border-slate-200 bg-white text-slate-800 hover:border-indigo-200 hover:bg-indigo-50/20"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={cn(
                        "whitespace-nowrap rounded-full border px-2 py-0.5 text-[10px] font-semibold",
                        selected ? "border-white/30 bg-white/15 text-white" : stMeta.color
                      )}
                    >
                      {stMeta.label}
                    </span>
                    <span
                      className={cn(
                        "text-xs font-bold",
                        selected ? "text-amber-200" : "text-slate-900"
                      )}
                    >
                      {item.job.last_qa_score !== null ? `${item.job.last_qa_score}/100` : ""}
                    </span>
                  </div>
                  {itemPortal?.code && itemPortalBadge && (
                    <div className="mt-1.5 flex items-center gap-1.5">
                      <span
                        className={cn(
                          "rounded px-1.5 py-0.5 font-mono text-[10px] font-bold",
                          selected
                            ? "bg-white/20 text-white"
                            : "bg-amber-100 text-amber-900"
                        )}
                      >
                        {itemPortal.code}
                      </span>
                      <span
                        className={cn(
                          "truncate rounded-full border px-1.5 py-0.5 text-[10px] font-semibold",
                          selected
                            ? "border-white/30 bg-white/15 text-white"
                            : itemPortalBadge.className
                        )}
                      >
                        {itemPortalBadge.label}
                      </span>
                    </div>
                  )}
                  <p className="mt-2 truncate text-xs font-semibold">{item.seo_title}</p>
                  <p
                    className={cn(
                      "mt-0.5 truncate text-[11px]",
                      selected ? "text-indigo-100" : "text-slate-500"
                    )}
                  >
                    {item.job.project_slug} · {displayLabel(item.action_tag)} · {item.word_count} từ
                    {item.placeholder_count > 0 ? ` · ${item.placeholder_count} [CẦN BỔ SUNG]` : ""}
                  </p>
                </button>
              );
            })}
          </div>

          {/* 5-Step Module 2 Gate Progress Bar */}
          {detail && (
            <Module2WorkflowStepper
              status={detail.job.status}
              internalLinksApplied={Boolean(detail.job.metadata?.internal_links_applied)}
              mediaReadyCount={generatedMediaCount}
              mediaTotalCount={mediaAssets.length}
              mediaMissingAiCount={missingAiMediaCount}
              mediaMinReady={mediaReadiness.hasMinimumMedia}
              qaScore={detail.job.last_qa_score}
              accent="amber"
              onStepClick={(step) => {
                if (step === 2 && onOpenInternalLinks) onOpenInternalLinks(detail.job.job_id);
                if (step === 3 && onOpenMediaStudio) onOpenMediaStudio(detail.job.job_id);
                if ((step === 4 || step === 5) && onOpenAudit) onOpenAudit(detail.job.job_id);
              }}
            />
          )}

          {/* 65% / 35% Split View */}
          {detail && (
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
              {/* LEFT COLUMN (65% -> 8/12) */}
              <Card className="lg:col-span-8">
                <CardHeader className="border-b border-slate-100 pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <CardTitle className="text-base">
                        {payload?.metadata.seo_title || detail.job.slug}
                      </CardTitle>
                      <CardDescription className="truncate">
                        Mã bài: <code>{detail.job.job_id}</code>
                        {detail.job.target_url ? ` · URL: ${detail.job.target_url}` : ""}
                      </CardDescription>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <ArticleExportButtons
                        jobId={detail.job.job_id}
                        hasContent={Boolean(
                          payload?.html_content ||
                            payload?.markdown_content ||
                            detail.job.status === "FAILED_NEEDS_HUMAN"
                        )}
                        imageCount={localMediaCount}
                        compact
                        onError={(msg) => setFeedback({ type: "err", msg })}
                      />
                      <Badge variant={readinessMeta.variant}>{readinessMeta.label}</Badge>
                      {detail.placeholders.length > 0 && (
                        <Badge variant="warning">
                          <AlertTriangle className="h-3 w-3" />
                          {detail.placeholders.length} thẻ [CẦN BỔ SUNG]
                        </Badge>
                      )}
                    </div>
                  </div>

                  {/* 6 Left Content Tabs — clean single-row scrollable bar */}
                  <div className="mt-3 overflow-x-auto no-scrollbar">
                    <div className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-100/80 p-1">
                      {(
                        [
                          { id: "preview", label: "Xem trước", icon: FileText },
                          { id: "outline", label: "Dàn ý", icon: ListTree },
                          {
                            id: "editor",
                            label:
                              detail.placeholders.length > 0
                                ? `Điền & Sửa (${detail.placeholders.length})`
                                : "Sửa nội dung",
                            icon: Edit3,
                          },
                          { id: "diff", label: "So sánh", icon: FileDiff },
                          { id: "meta", label: "Meta & Schema", icon: Code2 },
                          { id: "links", label: "Link & Ảnh", icon: Link2 },
                        ] as {
                          id: LeftTab;
                          label: string;
                          icon: React.ComponentType<{ className?: string }>;
                        }[]
                      ).map((t) => {
                        const Icon = t.icon;
                        return (
                          <button
                            key={t.id}
                            type="button"
                            onClick={() => setLeftTab(t.id)}
                            className={cn(
                              "inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg px-2.5 py-1 text-[11.5px] font-medium transition",
                              leftTab === t.id
                                ? "bg-white text-indigo-700 shadow-xs"
                                : "text-slate-600 hover:text-slate-900"
                            )}
                          >
                            <Icon className="h-3.5 w-3.5" />
                            {t.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </CardHeader>

                <CardContent className="pt-5">
                  {activePortalMeta?.portal_status === "WAIT_CONTENT_REVISE" && (
                    <div className="mb-4">
                      <HanhFeedbackBanner portal={activePortalMeta} context="editor" />
                    </div>
                  )}
                  {/* Tab: Dàn ý (Outline) */}
                  {leftTab === "outline" && (
                    <div className="space-y-4">
                      {!detail.content_brief ? (
                        <div className="rounded-xl border border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-500">
                          Chưa tìm thấy file dàn ý (<code>07_briefs/{detail.job.slug}_brief.json</code>) cho bài viết này.
                        </div>
                      ) : (
                        <>
                          <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm sm:grid-cols-2">
                            <div>
                              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                                Từ khóa chính
                              </p>
                              <p className="mt-0.5 font-semibold text-slate-900">
                                {detail.content_brief.main_keyword}
                              </p>
                            </div>
                            <div>
                              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                                Search Intent &amp; Ngân sách từ
                              </p>
                              <p className="mt-0.5 text-slate-800">
                                {detail.content_brief.search_intent || "—"}
                                {detail.content_brief.page_type
                                  ? ` · ${detail.content_brief.page_type}`
                                  : ""}
                                {detail.content_brief.target_word_count_range
                                  ? ` · ${detail.content_brief.target_word_count_range[0]}–${detail.content_brief.target_word_count_range[1]} từ`
                                  : ""}
                              </p>
                            </div>
                            {detail.content_brief.secondary_keywords &&
                              detail.content_brief.secondary_keywords.length > 0 && (
                                <div className="sm:col-span-2">
                                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                                    Từ khóa phụ
                                  </p>
                                  <div className="mt-1 flex flex-wrap gap-1.5">
                                    {detail.content_brief.secondary_keywords.map((kw, i) => (
                                      <Badge key={i} variant="secondary">
                                        {kw}
                                      </Badge>
                                    ))}
                                  </div>
                                </div>
                              )}
                          </div>

                          {detail.content_brief.recommended_title_options &&
                            detail.content_brief.recommended_title_options.length > 0 && (
                              <div className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
                                <p className="text-xs font-semibold uppercase tracking-wide text-blue-800">
                                  Tiêu đề đề xuất (SEO &amp; GEO)
                                </p>
                                <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm text-slate-800">
                                  {detail.content_brief.recommended_title_options.map((t, i) => (
                                    <li key={i} className={i === 0 ? "font-semibold text-blue-950" : ""}>
                                      {t}
                                      {i === 0 && (
                                        <Badge variant="info" className="ml-2 text-[10px]">
                                          Đã chốt H1
                                        </Badge>
                                      )}
                                    </li>
                                  ))}
                                </ol>
                              </div>
                            )}

                          {detail.content_brief.information_gain_angles &&
                            detail.content_brief.information_gain_angles.length > 0 && (
                              <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4">
                                <p className="text-xs font-semibold uppercase tracking-wide text-emerald-800">
                                  Khoảng trống nội dung &amp; Information Gain
                                </p>
                                <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-800">
                                  {detail.content_brief.information_gain_angles.map((ang, i) => (
                                    <li key={i}>{ang}</li>
                                  ))}
                                </ul>
                              </div>
                            )}

                          <div className="rounded-xl border border-slate-200 bg-white p-4">
                            <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
                              Cấu trúc Dàn ý chi tiết (H2 / H3 / H4)
                            </p>
                            {detail.content_brief.heading_outline &&
                            detail.content_brief.heading_outline.length > 0 ? (
                              <div className="space-y-2.5">
                                {detail.content_brief.heading_outline.map((item, idx) => {
                                  const lvl = (item.level || "H2").toUpperCase();
                                  const indent =
                                    lvl === "H4"
                                      ? "pl-10 border-l-2 border-slate-200"
                                      : lvl === "H3"
                                      ? "pl-5 border-l-2 border-blue-200"
                                      : "bg-slate-50 rounded-lg p-3 border border-slate-200";
                                  return (
                                    <div key={idx} className={indent}>
                                      <div className="flex items-center gap-2">
                                        <span
                                          className={cn(
                                            "inline-flex shrink-0 rounded px-1.5 py-0.5 font-mono text-[10px] font-bold",
                                            lvl === "H2"
                                              ? "bg-slate-900 text-white"
                                              : lvl === "H3"
                                              ? "bg-blue-100 text-blue-800"
                                              : "bg-slate-200 text-slate-700"
                                          )}
                                        >
                                          {lvl}
                                        </span>
                                        <span
                                          className={cn(
                                            "text-slate-900",
                                            lvl === "H2"
                                              ? "font-semibold text-sm"
                                              : "font-medium text-sm"
                                          )}
                                        >
                                          {item.text}
                                        </span>
                                      </div>
                                      {item.key_points && item.key_points.length > 0 && (
                                        <ul className="mt-1.5 list-disc space-y-0.5 pl-6 text-xs text-slate-600">
                                          {item.key_points.map((kp, kpi) => (
                                            <li key={kpi}>{kp}</li>
                                          ))}
                                        </ul>
                                      )}
                                    </div>
                                  );
                                })}
                              </div>
                            ) : (
                              <p className="text-sm text-slate-500">Không có dữ liệu heading_outline.</p>
                            )}
                          </div>

                          {detail.content_brief.paa_questions_to_answer &&
                            detail.content_brief.paa_questions_to_answer.length > 0 && (
                              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                                  Câu hỏi thường gặp (FAQ) dự kiến
                                </p>
                                <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-800">
                                  {detail.content_brief.paa_questions_to_answer.map((q, i) => (
                                    <li key={i}>{q}</li>
                                  ))}
                                </ul>
                              </div>
                            )}

                          {detail.content_brief.required_entities &&
                            detail.content_brief.required_entities.length > 0 && (
                              <div className="rounded-xl border border-slate-200 bg-white p-4">
                                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                                  Thực thể (Entities) cần phủ
                                </p>
                                <div className="mt-2 flex flex-wrap gap-1.5">
                                  {detail.content_brief.required_entities.map((ent, i) => (
                                    <Badge key={i} variant="outline">
                                      {ent}
                                    </Badge>
                                  ))}
                                </div>
                              </div>
                            )}
                        </>
                      )}
                    </div>
                  )}

                  {/* Tab 1: Sandboxed Article Preview + Quick Placeholder Fill */}
                  {leftTab === "preview" && (
                    <div className="space-y-4">
                      {detail.placeholders.length > 0 && (
                        <div className="space-y-3 rounded-xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <p className="font-semibold">
                              Chặn đẩy WordPress cho tới khi điền đủ {detail.placeholders.length} thẻ{" "}
                              <code>[CẦN BỔ SUNG]</code> dưới đây:
                            </p>
                            <Button
                              size="sm"
                              variant="outline"
                              className="h-7 bg-white text-[11px]"
                              onClick={() => setLeftTab("editor")}
                            >
                              <Edit3 className="h-3 w-3" />
                              Mở trình sửa Markdown toàn bài
                            </Button>
                          </div>

                          <div className="space-y-2">
                            {detail.placeholders.map((ph, idx) => (
                              <div
                                key={`${ph}-${idx}`}
                                className="rounded-lg border border-amber-200 bg-white p-2.5"
                              >
                                <label className="block font-mono text-[11px] font-semibold text-amber-900">
                                  {ph}
                                </label>
                                <Input
                                  type="text"
                                  className="mt-1.5 h-8 text-xs"
                                  placeholder="Nhập số liệu / thông tin xác thực thay thế cho thẻ này..."
                                  value={placeholderValues[ph] || ""}
                                  onChange={(e) =>
                                    setPlaceholderValues((prev) => ({
                                      ...prev,
                                      [ph]: e.target.value,
                                    }))
                                  }
                                />
                              </div>
                            ))}
                          </div>

                          <div className="flex justify-end">
                            <Button
                              size="sm"
                              disabled={
                                filledReplacementEntries.length === 0 ||
                                updateContentMutation.isPending
                              }
                              onClick={() =>
                                updateContentMutation.mutate({
                                  jobId: detail.job.job_id,
                                  placeholder_replacements: Object.fromEntries(
                                    filledReplacementEntries
                                  ),
                                  notes: "Điền dữ liệu [CẦN BỔ SUNG] trên Tổng quan",
                                })
                              }
                            >
                              {updateContentMutation.isPending ? (
                                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                              ) : (
                                <Save className="h-3.5 w-3.5" />
                              )}
                              Điền dữ liệu &amp; Chấm lại kiểm tra tự động (không gọi AI)
                            </Button>
                          </div>
                        </div>
                      )}

                      {detail.job.status === "AWAITING_APPROVAL" && (
                        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-700">
                          <div className="flex items-center gap-2">
                            <Lock className="h-4 w-4 text-slate-500" />
                            <span>
                              <strong>Quy trình tách bước:</strong> Hãy đọc kỹ và bấm{" "}
                              <strong>&ldquo;Duyệt nội dung&rdquo;</strong> ở cột bên phải để mở khóa{" "}
                              <strong>Bước 2: Liên kết nội bộ</strong>, sau đó mới sang{" "}
                              <strong>Bước 3: Tạo &amp; duyệt ảnh</strong> ({mediaAssets.length} vị trí ảnh đã lên kế hoạch).
                            </span>
                          </div>
                        </div>
                      )}

                      {detail.job.status === "AWAITING_MEDIA" && (
                        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-violet-200 bg-violet-50/70 px-3.5 py-2.5 text-xs text-violet-950">
                          <div className="flex items-center gap-2">
                            {Boolean(detail.job.metadata?.internal_links_applied) ? (
                              <ImageIcon className="h-4 w-4 text-violet-600" />
                            ) : (
                              <Link2 className="h-4 w-4 text-blue-600" />
                            )}
                            <span>
                              {Boolean(detail.job.metadata?.internal_links_applied)
                                ? mediaReadiness.hasMinimumMedia && generatedMediaCount > 0
                                  ? `Đã chèn link & đạt ảnh tối thiểu (${generatedMediaCount}/${mediaAssets.length} ảnh) — sang Bước 3 để xác nhận duyệt ảnh.`
                                  : `Đã chèn liên kết nội bộ — đang ở Bước 3: Tạo & duyệt ảnh (${generatedMediaCount}/${mediaAssets.length} ảnh sẵn sàng).`
                                : "Nội dung đã duyệt — bước tiếp theo là Bước 2: Thêm liên kết nội bộ."}
                            </span>
                          </div>
                          {!Boolean(detail.job.metadata?.internal_links_applied) && onOpenInternalLinks ? (
                            <Button
                              size="sm"
                              onClick={() => onOpenInternalLinks(detail.job.job_id)}
                            >
                              Mở Bước 2: Liên kết nội bộ
                            </Button>
                          ) : onOpenMediaStudio ? (
                            <Button
                              size="sm"
                              onClick={() => onOpenMediaStudio(detail.job.job_id)}
                            >
                              Mở Bước 3: Tạo &amp; duyệt ảnh
                              <ArrowRight className="h-3.5 w-3.5" />
                            </Button>
                          ) : null}
                        </div>
                      )}

                      {payload?.html_content ? (
                        <iframe
                          sandbox=""
                          title={`Sandboxed preview ${detail.job.slug}`}
                          className="h-[68vh] w-full rounded-xl border border-slate-200 bg-white"
                          srcDoc={buildSandboxedPreviewSrcDoc(
                            rewriteLocalMediaUrlsInHtml(
                              payload.html_content,
                              detail.job.job_id,
                              mediaVersion
                            )
                          )}
                        />
                      ) : (
                        <p className="text-xs text-slate-500">
                          Chưa có file <code>final_payload.json</code> cho bài viết này (lỗi có thể xảy ra trước Chặng 13).
                        </p>
                      )}
                    </div>
                  )}

                  {/* Tab 2: Direct Markdown & Meta Editor */}
                  {leftTab === "editor" && (
                    <div className="space-y-4">
                      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                        <div>
                          <label className="mb-1 block text-xs font-semibold text-slate-700">
                            Tiêu đề trên Google ({editorSeoTitle.length} ký tự)
                          </label>
                          <Input
                            type="text"
                            value={editorSeoTitle}
                            onChange={(e) => setEditorSeoTitle(e.target.value)}
                            className="text-xs"
                          />
                        </div>
                        <div>
                          <label className="mb-1 block text-xs font-semibold text-slate-700">
                            Mô tả trên Google ({editorMetaDesc.length} ký tự)
                          </label>
                          <Input
                            type="text"
                            value={editorMetaDesc}
                            onChange={(e) => setEditorMetaDesc(e.target.value)}
                            className="text-xs"
                          />
                        </div>
                      </div>

                      <div>
                        <label className="mb-1 block text-xs font-semibold text-slate-700">
                          Nội dung bài viết (định dạng Markdown) (tự động xuất HTML sạch &amp; kiểm tra lại kiểm tra tự động)
                        </label>
                        <Textarea
                          value={editorMarkdown}
                          onChange={(e) => setEditorMarkdown(e.target.value)}
                          className="min-h-[52vh] font-mono text-xs leading-relaxed"
                        />
                      </div>

                      {contentLockedForMedia && (
                        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                          <span>
                            Nội dung bài viết đã được khóa ở bước tạo/duyệt ảnh. Bấm{" "}
                            <strong>&ldquo;Quay lại mở sửa nội dung&rdquo;</strong> nếu bạn muốn chỉnh sửa chữ và duyệt lại.
                          </span>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={reopenContentMutation.isPending}
                            onClick={() => reopenContentMutation.mutate(detail.job.job_id)}
                          >
                            Quay lại mở sửa nội dung
                          </Button>
                        </div>
                      )}

                      <div className="flex items-center justify-between gap-3">
                        <span className="text-[11px] text-slate-500">
                          Mọi thẻ HTML lạ / script đều được bộ lọc Allowlist làm sạch tự động khi lưu.
                        </span>
                        <Button
                          size="sm"
                          disabled={
                            updateContentMutation.isPending || !payload || contentLockedForMedia
                          }
                          onClick={() =>
                            updateContentMutation.mutate({
                              jobId: detail.job.job_id,
                              markdown_content: editorMarkdown,
                              seo_title: editorSeoTitle,
                              meta_description: editorMetaDesc,
                              notes: "Biên tập trực tiếp Markdown & Thông tin hiển thị tìm kiếm trên Tổng quan",
                            })
                          }
                        >
                          {updateContentMutation.isPending ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <Save className="h-3.5 w-3.5" />
                          )}
                          Lưu bài viết &amp; Cập nhật kiểm tra tự động
                        </Button>
                      </div>
                    </div>
                  )}

                  {/* Tab 3: Real Full-Text Diff View */}
                  {leftTab === "diff" && (
                    <div className="space-y-3">
                      <div className="flex items-center justify-between text-xs text-slate-500">
                        <span>
                          Nguồn bản gốc so sánh:{" "}
                          <strong className="text-slate-800">
                            {DIFF_SOURCE_LABELS[detail.diff_source || "none"] || detail.diff_source}
                          </strong>
                        </span>
                      </div>
                      {detail.diff_unified ? (
                        <pre className="max-h-[65vh] overflow-auto rounded-xl bg-slate-950 p-4 font-mono text-xs leading-relaxed text-slate-200">
                          {detail.diff_unified.split("\n").map((line, i) => (
                            <div
                              key={i}
                              className={cn(
                                line.startsWith("+") && !line.startsWith("+++")
                                  ? "bg-emerald-950/70 text-emerald-300"
                                  : line.startsWith("-") && !line.startsWith("---")
                                  ? "bg-rose-950/70 text-rose-300"
                                  : line.startsWith("@@")
                                  ? "text-sky-300"
                                  : ""
                              )}
                            >
                              {line || " "}
                            </div>
                          ))}
                        </pre>
                      ) : (
                        <p className="rounded-xl border border-dashed border-slate-200 py-10 text-center text-xs text-slate-500">
                          Không có khác biệt hoặc bài viết mới chưa có bản cũ để đối chiếu.
                        </p>
                      )}
                    </div>
                  )}

                  {/* Tab 4: Meta & JSON-LD Schema */}
                  {leftTab === "meta" && (
                    <div className="space-y-5">
                      <div>
                        <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                          Xem trước kết quả hiển thị trên Google
                        </p>
                        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
                          <p className="truncate text-xs text-emerald-700">
                            {detail.serp_preview.url}
                          </p>
                          <p className="mt-1 text-lg font-medium text-blue-700">
                            {detail.serp_preview.title}
                          </p>
                          <p className="mt-1 text-xs leading-5 text-slate-600">
                            {detail.serp_preview.description}
                          </p>
                          <div className="mt-2 flex gap-3 text-[11px] text-slate-400">
                            <span>Tiêu đề: {detail.serp_preview.title.length} ký tự</span>
                            <span>Mô tả trên Google: {detail.serp_preview.description.length} ký tự</span>
                          </div>
                        </div>
                      </div>

                      <div>
                        <div className="mb-2 flex items-center justify-between">
                          <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                            Dữ liệu có cấu trúc (JSON-LD) — tự động nhúng{" "}
                            <code>&lt;script type=&quot;application/ld+json&quot;&gt;</code> khi đẩy WordPress (
                            {payload?.schema_bundle.json_ld_schemas.length || 0} blocks)
                          </p>
                          <Badge
                            variant={payload?.schema_bundle.schema_valid ? "success" : "destructive"}
                          >
                            {payload?.schema_bundle.schema_valid ? "Schema hợp lệ" : "Schema lỗi"}
                          </Badge>
                        </div>
                        <pre className="max-h-96 overflow-auto rounded-xl bg-slate-950 p-4 font-mono text-xs text-emerald-200">
                          {JSON.stringify(payload?.schema_bundle.json_ld_schemas || [], null, 2)}
                        </pre>
                      </div>
                    </div>
                  )}

                  {/* Tab 5: Internal Links & Media */}
                  {leftTab === "links" && (
                    <div className="space-y-6">
                      <div>
                        <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                          Liên kết nội bộ đã chèn ({detail.internal_links.length})
                        </p>
                        {detail.internal_links.length === 0 ? (
                          <p className="text-xs text-slate-500">Chưa có liên kết nội bộ nào trong HTML.</p>
                        ) : (
                          <div className="space-y-1.5">
                            {detail.internal_links.map((lk, idx) => (
                              <div
                                key={idx}
                                className={cn(
                                  "flex items-center justify-between rounded-lg border px-3 py-2 text-xs",
                                  lk.valid
                                    ? "border-slate-200 bg-white"
                                    : "border-rose-300 bg-rose-50"
                                )}
                              >
                                <div className="min-w-0">
                                  <p className="font-medium text-slate-900">
                                    {lk.anchor_text || "(Không có chữ liên kết)"}
                                  </p>
                                  <p className="truncate text-[11px] text-blue-600">{lk.href}</p>
                                </div>
                                <Badge variant={lk.valid ? "success" : "destructive"}>
                                  {lk.valid ? "Hợp lệ" : lk.reason || "Lỗi"}
                                </Badge>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>

                      <div>
                        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                              Kế hoạch vị trí ảnh ({generatedMediaCount}/{mediaAssets.length} đã có ảnh)
                            </p>
                            <Badge
                              variant={
                                detail.job.status === "MEDIA_APPROVED" ||
                                detail.job.status === "CMS_DRAFT_PUSHED"
                                  ? "success"
                                  : detail.job.status === "AWAITING_MEDIA"
                                  ? "info"
                                  : "outline"
                              }
                            >
                              {detail.job.status === "AWAITING_APPROVAL"
                                ? "Khóa tạo ảnh — chờ duyệt nội dung"
                                : detail.job.status === "AWAITING_MEDIA"
                                ? "Đã mở khóa ở Xưởng ảnh"
                                : "Ảnh đã duyệt"}
                            </Badge>
                          </div>

                          {(detail.job.status === "AWAITING_MEDIA" ||
                            detail.job.status === "MEDIA_APPROVED" ||
                            detail.job.status === "CMS_DRAFT_PUSHED") &&
                            onOpenMediaStudio && (
                              <Button
                                size="sm"
                                onClick={() => onOpenMediaStudio(detail.job.job_id)}
                              >
                                <ImageIcon className="h-3.5 w-3.5" />
                                Mở xưởng Tạo &amp; duyệt ảnh
                              </Button>
                            )}
                        </div>

                        {detail.job.status === "AWAITING_APPROVAL" && (
                          <div className="mb-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
                            Chỉ hiển thị kế hoạch vị trí ảnh dự kiến. Sau khi bạn bấm{" "}
                            <strong>&ldquo;Duyệt nội dung&rdquo;</strong>, hệ thống sẽ chuyển sang trang{" "}
                            <strong>Tạo &amp; duyệt ảnh</strong> để tạo ảnh AI / tải ảnh thật lên.
                          </div>
                        )}

                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                          {mediaAssets.map((asset) => {
                            const hasLocal = Boolean(asset.local_path);
                            const imgUrl = hasLocal
                              ? api.getArticleMediaUrl(
                                  detail.job.job_id,
                                  asset.local_path || asset.seo_filename,
                                  mediaVersion
                                )
                              : asset.cms_media_url || null;
                            return (
                              <div
                                key={asset.asset_id}
                                className="flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-white p-3 text-xs"
                              >
                                {imgUrl && (
                                  <div className="mb-2 aspect-video w-full overflow-hidden rounded-lg border border-slate-100 bg-slate-100">
                                    <img
                                      src={imgUrl}
                                      alt={asset.alt_text}
                                      className="h-full w-full object-cover"
                                    />
                                  </div>
                                )}
                                <div className="flex items-center justify-between gap-1.5">
                                  <span className="truncate font-semibold text-slate-800">
                                    {asset.seo_filename}
                                  </span>
                                  <div className="flex items-center gap-1">
                                    <Badge variant="outline" className="text-[10px]">
                                      {displayLabel(asset.image_type)}
                                    </Badge>
                                    <Badge
                                      variant={imgUrl ? "success" : "secondary"}
                                      className="text-[10px]"
                                    >
                                      {imgUrl ? "Đã có ảnh" : "Chưa tạo"}
                                    </Badge>
                                  </div>
                                </div>
                                <p className="mt-1 text-[11px] text-slate-700">
                                  <strong>Mô tả ảnh:</strong> {asset.alt_text}
                                </p>
                                <p className="mt-0.5 text-[11px] text-slate-500">
                                  <strong>Vị trí:</strong> {asset.placement_heading}
                                </p>
                                {hasLocal && (
                                  <div className="mt-2 flex flex-wrap items-center gap-1.5 pt-1">
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="outline"
                                      className="h-7 px-2 text-[11px]"
                                      onClick={() =>
                                        api
                                          .downloadArticleMediaFile(
                                            detail.job.job_id,
                                            asset.local_path || asset.seo_filename,
                                            "original"
                                          )
                                          .catch((err: Error) =>
                                            setFeedback({ type: "err", msg: `Lỗi tải ảnh: ${err.message}` })
                                          )
                                      }
                                    >
                                      <Download className="h-3 w-3" />
                                      Tải ảnh (.webp)
                                    </Button>
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="ghost"
                                      className="h-7 px-2 text-[11px] text-slate-600"
                                      title="Chuyển và tải ảnh định dạng PNG"
                                      onClick={() =>
                                        api
                                          .downloadArticleMediaFile(
                                            detail.job.job_id,
                                            asset.local_path || asset.seo_filename,
                                            "png"
                                          )
                                          .catch((err: Error) =>
                                            setFeedback({ type: "err", msg: `Lỗi tải ảnh PNG: ${err.message}` })
                                          )
                                      }
                                    >
                                      PNG
                                    </Button>
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>

              {/* RIGHT COLUMN (35% -> 4/12): STICKY QA & ACTIONS */}
              <div className="space-y-4 lg:col-span-4 lg:sticky lg:top-0 lg:self-start">
                {!qa ? (
                  <Card className="border-dashed border-slate-300 bg-slate-50/60">
                    <CardHeader className="pb-2">
                      <CardTitle className="text-sm text-slate-800">
                        QA bằng code trước khi duyệt
                      </CardTitle>
                      <CardDescription className="text-xs">
                        Bài được viết một lượt và kiểm tra bằng code trước khi người duyệt đọc bài. Chỉ sửa bằng AI khi bạn chủ động yêu cầu.
                      </CardDescription>
                    </CardHeader>
                    {detail.job.error_message && (
                      <CardContent className="pt-0">
                        <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
                          <strong>Lý do cần người xử lý:</strong> {detail.job.error_message}
                        </div>
                      </CardContent>
                    )}
                  </Card>
                ) : (
                <Card>
                  <CardHeader>
                    <div className="flex items-center justify-between gap-2">
                      <CardTitle>{qa.review_phase === "content" ? "Kiểm tra nội dung trước duyệt" : "Kết quả kiểm tra bài viết"}</CardTitle>
                      <Badge
                        variant={
                          qa.stale ? "warning" : qa.verdict === "PASS"
                            ? "success"
                            : qa.verdict === "REVISE"
                            ? "warning"
                            : "destructive"
                        }
                      >
                        {qa.stale ? "Cần kiểm tra lại" : displayLabel(qa.verdict)}
                      </Badge>
                    </div>
                    <CardDescription>
                      {qa.review_method === "code"
                        ? "QA bằng code; người duyệt chịu trách nhiệm kiểm tra nội dung và nguồn."
                        : "Báo cáo cũ — chạy lại QA bằng code để cập nhật kết quả."}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    {qa.stale && (
                      <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                        Báo cáo này chưa xác nhận bản nội dung và quy tắc hiện tại. Các phát hiện dưới đây thuộc lần kiểm tra trước; hãy kiểm tra lại sau khi sửa bài hoặc bổ sung nguồn.
                      </p>
                    )}
                    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                      <strong>Kiểm tra kỹ thuật: {qa.deterministic_passed ? "Đạt" : "Cần sửa"}</strong>
                      <p className="mt-1 text-slate-600">Chưa kiểm chứng chuyên sâu. Không có điểm chấm AI.</p>
                    </div>

                    {qa.summary_for_human && (
                      <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-700">
                        {qa.summary_for_human}
                      </div>
                    )}

                    {/* Hard Errors */}
                    {qa.hard_errors.length > 0 && (
                      <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                        <p className="mb-1 flex items-center gap-1.5 font-semibold">
                          <AlertOctagon className="h-3.5 w-3.5" />
                          Lỗi bắt buộc sửa ({qa.hard_errors.length})
                        </p>
                        <ul className="list-disc space-y-0.5 pl-4">
                          {qa.hard_errors.map((e, i) => (
                            <li key={i}>{e}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {qa.soft_warnings.length > 0 && (
                      <div className="space-y-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                        <p className="flex items-center gap-1.5 font-semibold">
                          <AlertTriangle className="h-3.5 w-3.5" />
                          Cảnh báo &amp; gợi ý sửa ({qa.soft_warnings.length})
                        </p>
                        <ul className="list-disc space-y-1 pl-4">
                          {qa.soft_warnings.map((warning, i) => <li key={i}>{warning}</li>)}
                        </ul>
                        {overlengthWarnings.length > 0 && (
                          <>
                            <p>Độ dài bài là gợi ý sửa tùy chọn. Bạn có thể giữ nguyên và duyệt nội dung để sang bước Liên kết nội bộ, hoặc yêu cầu AI rút gọn rồi duyệt lại.</p>
                            {detail.job.status === "AWAITING_APPROVAL" && (
                              <Button
                                variant="outline"
                                size="sm"
                                disabled={shortenMutation.isPending || reviseMutation.isPending || approveContentMutation.isPending || updateContentMutation.isPending || editorDirty}
                                onClick={() => shortenMutation.mutate({ jobId: detail.job.job_id, warnings: overlengthWarnings })}
                              >
                                {shortenMutation.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Scissors className="h-3.5 w-3.5" />}
                                {shortenMutation.isPending ? "Đang gửi yêu cầu..." : "Rút gọn bài viết"}
                              </Button>
                            )}
                            {editorDirty && <p>Hãy lưu nội dung đang chỉnh sửa trước khi yêu cầu rút gọn.</p>}
                          </>
                        )}
                      </div>
                    )}

                    {(qa.issues?.length ?? 0) > 0 && (
                      <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
                        <p className="font-semibold">Các khẳng định cần xử lý ({qa.issues!.length})</p>
                        <p className="mt-1 text-amber-800">Đã gộp các phát hiện trùng giữa hai lớp kiểm tra. Thiếu chứng cứ chưa có nghĩa là thông tin sai.</p>
                        <div className="mt-3 space-y-3">
                          {qa.issues!.map((issue, i) => (
                            <details key={i} className="rounded border border-amber-200 bg-white/70 p-2">
                              <summary className="cursor-pointer font-medium">
                                {issue.evidence_status === "contradicted" ? "Mâu thuẫn với nguồn" : "Chưa đủ chứng cứ"}: {issue.claim}
                              </summary>
                              <div className="mt-2 space-y-1">
                                {issue.sections.length > 0 && <p>Vị trí: {issue.sections.join("; ")}</p>}
                                {issue.reasons.map((reason, j) => <p key={j}>{reason}</p>)}
                                {issue.evidence.map((evidence, j) => <blockquote key={j} className="border-l-2 border-amber-300 pl-2">{evidence}</blockquote>)}
                                {issue.suggested_fix && <p className="font-medium">Cách sửa: {issue.suggested_fix}</p>}
                              </div>
                            </details>
                          ))}
                        </div>
                      </div>
                    )}

                    {qa.actionable_revision_notes.length > 0 && (
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-800">
                        <p className="mb-2 font-semibold">Các nhóm sửa ưu tiên</p>
                        <ol className="list-decimal space-y-2 pl-4">
                          {qa.actionable_revision_notes.slice(0, 5).map((note, i) => <li key={i}>{note}</li>)}
                        </ol>
                      </div>
                    )}

                    {/* Compatibility with servers that predate unified QA issues. */}
                    {!(qa.issues?.length) && qa.hallucination_flags.length > 0 && (
                      <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
                        <p className="mb-1 flex items-center gap-1.5 font-semibold">
                          <ShieldAlert className="h-3.5 w-3.5" />
                          Khẳng định có dấu hiệu thiếu căn cứ ({qa.hallucination_flags.length})
                        </p>
                        <ul className="list-disc space-y-1 pl-4">
                          {qa.hallucination_flags.map((h, i) => (
                            <li key={i}>
                              <strong>{h.claim_in_article}:</strong> {h.issue}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {detail.fact_sheet?.verification_attempted_at && (
                      <details className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                        <summary className="cursor-pointer font-semibold">Kết quả AI tự đối chiếu nguồn</summary>
                        {detail.fact_sheet.verification_warnings?.map((warning, i) => (
                          <p key={i} className="mt-2 text-amber-800">{warning}</p>
                        ))}
                        <div className="mt-2 max-h-64 space-y-3 overflow-y-auto">
                          {detail.fact_sheet.claim_verifications?.filter((record) => detail.payload?.markdown_content.includes(record.claim_text)).map((record, i) => (
                            <div key={i}>
                              <p className="font-medium">{record.status === "supported" ? "Đã có bằng chứng" : record.status === "contradicted" ? "Mâu thuẫn với nguồn" : "Chưa đủ bằng chứng"}: {record.claim_text}</p>
                              <p>{record.reason}</p>
                              {record.source_url.startsWith("https://") || record.source_url.startsWith("http://") ? (
                                <a className="break-all text-blue-700 underline" href={record.source_url} target="_blank" rel="noreferrer">Mở nguồn đối chiếu</a>
                              ) : record.source_url && <p>Nguồn: {record.source_url}</p>}
                              {record.source_quote && <blockquote className="mt-1 border-l-2 border-slate-300 pl-2">{record.source_quote}</blockquote>}
                            </div>
                          ))}
                        </div>
                      </details>
                    )}

                    {/* Claim-Evidence Unverified Claims (`F03`) */}
                    {!(qa.issues?.length) && (qa.unverified_claims?.length ?? 0) > 0 && (
                      <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-xs text-amber-950">
                        <p className="mb-1 flex items-center gap-1.5 font-semibold">
                          <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
                          Khẳng định cần đối chiếu nguồn ({qa.unverified_claims!.length})
                        </p>
                        <ul className="max-h-36 list-disc space-y-1 overflow-y-auto pl-4 text-[11px]">
                          {qa.unverified_claims!.map((c, i) => (
                            <li key={i}>
                              <span className="font-semibold">[{c.category}/{c.risk_level}]</span>{" "}
                              {c.claim_text}
                              {c.reason && <p className="mt-0.5 text-amber-800">{c.reason}</p>}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {detail.job.error_message && (
                      <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
                        <strong>Lý do cần người kiểm tra:</strong> {detail.job.error_message}
                      </div>
                    )}
                  </CardContent>
                </Card>
                )}

                {/* Decision & 5-Step Gated Lifecycle Card */}
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle>Duyệt nội dung và hoàn tất bài</CardTitle>
                    <CardDescription>
                      <strong>1. Duyệt nội dung</strong> → <strong>2. Liên kết nội bộ</strong> →{" "}
                      <strong>3. Tạo &amp; duyệt ảnh</strong> → <strong>4. Đẩy lên Web</strong>.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    {/* Blocking Placeholder Notice (`F01`) */}
                    {hasPlaceholders && (
                      <div className="rounded-xl border border-rose-200 bg-rose-50 p-2.5 text-[11px] text-rose-800">
                        <strong>Đang khóa duyệt nội dung:</strong> Bài còn{" "}
                        <strong>{detail.placeholders.length}</strong> vị trí <code>[CẦN BỔ SUNG]</code>. Hãy điền số liệu thật ở khung bên trái trước.
                      </div>
                    )}

                    {detail.job.status === "CMS_DRAFT_PUSHED" ? (
                      <div className="space-y-2.5 rounded-xl border border-teal-200 bg-teal-50/70 p-3 text-xs text-teal-950">
                        <p className="font-semibold">
                          Bài đã đẩy lên WordPress Bản nháp (Post #{detail.job.cms_post_id || "?"})
                        </p>
                        <p className="text-[11px] text-teal-800">
                          Mở <strong>Bước 4: Hoàn thiện &amp; Xuất bản</strong> để kiểm tra QA, theo dõi trạng thái Hạnh duyệt hoặc xác nhận đã xuất bản.
                        </p>
                        {onOpenAudit && (
                          <Button
                            variant="success"
                            size="md"
                            className="w-full"
                            onClick={() => onOpenAudit(detail.job.job_id)}
                          >
                            <Rocket className="h-4 w-4" />
                            Mở Bước 4: Hoàn thiện &amp; Xuất bản
                            <ArrowRight className="h-4 w-4" />
                          </Button>
                        )}
                      </div>
                    ) : detail.job.status === "MEDIA_APPROVED" ? (
                      <div className="space-y-2.5 rounded-xl border border-emerald-200 bg-emerald-50/70 p-3 text-xs text-emerald-950">
                        <p className="font-semibold">
                          {Boolean(detail.job.metadata?.internal_links_applied)
                            ? `Bài đã hoàn thiện đủ chữ, link & ảnh (${generatedMediaCount}/${mediaAssets.length} ảnh)`
                            : "Chưa hoàn tất Bước 2: Thêm liên kết nội bộ"}
                        </p>
                        <p className="text-[11px] text-emerald-800">
                          {Boolean(detail.job.metadata?.internal_links_applied)
                            ? "Chuyển sang Bước 4: Hoàn thiện & Xuất bản để kiểm tra QA bằng code (tùy chọn), đưa cho Hạnh duyệt hoặc đẩy lên WordPress."
                            : "Vui lòng chạy chèn liên kết nội bộ (Bước 2) trước khi chuyển sang Bước 4."}
                        </p>
                        {!Boolean(detail.job.metadata?.internal_links_applied) && onOpenInternalLinks ? (
                          <Button
                            size="sm"
                            className="w-full"
                            onClick={() => onOpenInternalLinks(detail.job.job_id)}
                          >
                            <Link2 className="h-3.5 w-3.5" />
                            Đi tới Bước 2: Thêm liên kết nội bộ →
                          </Button>
                        ) : onOpenAudit ? (
                          <Button
                            variant="success"
                            size="md"
                            className="w-full"
                            onClick={() => onOpenAudit(detail.job.job_id)}
                          >
                            <Rocket className="h-4 w-4" />
                            Mở Bước 4: Hoàn thiện &amp; Xuất bản
                            <ArrowRight className="h-4 w-4" />
                          </Button>
                        ) : null}
                        {onOpenMediaStudio && (
                          <Button
                            variant="outline"
                            size="sm"
                            className="w-full bg-white"
                            onClick={() => onOpenMediaStudio(detail.job.job_id)}
                          >
                            <ImageIcon className="h-3.5 w-3.5" />
                            Xem / chỉnh ảnh ở Bước 3
                          </Button>
                        )}
                      </div>
                    ) : detail.job.status === "AWAITING_MEDIA" ? (
                      <div className="space-y-2.5 rounded-xl border border-violet-200 bg-violet-50/70 p-3 text-xs text-violet-950">
                        <p className="font-semibold">
                          {Boolean(detail.job.metadata?.internal_links_applied)
                            ? "Đã xong Bước 2 (Link) — Đang chờ Bước 3: Tạo & duyệt ảnh"
                            : "Đã duyệt nội dung — Bước tiếp theo: Thêm liên kết nội bộ (Bước 2)"}
                        </p>
                        <p className="text-[11px] text-violet-800">
                          {Boolean(detail.job.metadata?.internal_links_applied) ? (
                            <>
                              Ảnh sẵn sàng: <strong>{generatedMediaCount}/{mediaAssets.length}</strong>
                              {mediaReadiness.hasMinimumMedia
                                ? " (đã đạt tối thiểu: ảnh đại diện + ít nhất 1 ảnh minh họa)"
                                : missingAiMediaCount > 0
                                ? ` (còn ${missingAiMediaCount} ảnh AI chưa tạo)`
                                : ""}
                              . Cần xác nhận ảnh đạt yêu cầu ở Bước 3 trước khi đẩy lên Web.
                            </>
                          ) : (
                            "Chèn liên kết nội bộ trước (Bước 2), sau đó mới tạo & duyệt ảnh (Bước 3), kiểm tra kỹ thuật và đẩy lên Web."
                          )}
                        </p>
                        {!Boolean(detail.job.metadata?.internal_links_applied) && onOpenInternalLinks && (
                          <Button
                            size="lg"
                            className="w-full"
                            onClick={() => onOpenInternalLinks(detail.job.job_id)}
                          >
                            <Link2 className="h-4 w-4" />
                            Mở Bước 2: Thêm liên kết nội bộ
                            <ArrowRight className="h-4 w-4" />
                          </Button>
                        )}
                        {Boolean(detail.job.metadata?.internal_links_applied) && onOpenMediaStudio && (
                          <Button
                            size="lg"
                            className="w-full"
                            onClick={() => onOpenMediaStudio(detail.job.job_id)}
                          >
                            <ImageIcon className="h-4 w-4" />
                            Mở Bước 3: Tạo &amp; duyệt ảnh
                            <ArrowRight className="h-4 w-4" />
                          </Button>
                        )}
                        <Button
                          variant="outline"
                          size="sm"
                          className="w-full bg-white"
                          disabled={reopenContentMutation.isPending}
                          onClick={() => reopenContentMutation.mutate(detail.job.job_id)}
                        >
                          Quay lại sửa nội dung chữ
                        </Button>
                        <div className="flex items-center gap-2 rounded-lg border border-violet-200/80 bg-white/70 px-2.5 py-2 text-[11px] text-slate-500">
                          <Lock className="h-3.5 w-3.5 shrink-0" />
                          <span>Đẩy lên WordPress đang khóa cho tới khi duyệt ảnh.</span>
                        </div>
                      </div>
                    ) : detail.job.status === "FAILED_NEEDS_HUMAN" ? (
                      <div className="space-y-2.5 rounded-xl border border-rose-200 bg-rose-50/70 p-3 text-xs text-rose-950">
                        <p className="font-semibold">
                          Bài viết đang bị lỗi — Chọn hướng đặt lại
                        </p>
                        <p className="text-[11px] leading-relaxed text-rose-800">
                          Bản dàn ý, bài nháp và báo cáo kiểm tra cũ sẽ được sao lưu an toàn trước khi đặt lại.
                        </p>
                        <Button
                          size="lg"
                          className="w-full"
                          disabled={
                            rewriteFromScratchMutation.isPending ||
                            returnToStrategyMutation.isPending
                          }
                          onClick={() =>
                            rewriteFromScratchMutation.mutate({
                              jobId: detail.job.job_id,
                              autoStart: true,
                            })
                          }
                        >
                          {rewriteFromScratchMutation.isPending ? (
                            <Loader2 className="h-4 w-4 animate-spin" />
                          ) : (
                            <RotateCcw className="h-4 w-4" />
                          )}
                          Viết lại từ đầu → Chạy ở menu Job
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          className="w-full bg-white"
                          disabled={
                            rewriteFromScratchMutation.isPending ||
                            returnToStrategyMutation.isPending
                          }
                          onClick={() =>
                            rewriteFromScratchMutation.mutate({
                              jobId: detail.job.job_id,
                              autoStart: false,
                            })
                          }
                        >
                          <Undo2 className="h-3.5 w-3.5" />
                          Đưa về hàng chờ Job (chưa chạy ngay)
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          className="w-full border-blue-300 bg-white text-blue-800 hover:bg-blue-50"
                          disabled={
                            rewriteFromScratchMutation.isPending ||
                            returnToStrategyMutation.isPending
                          }
                          onClick={() => returnToStrategyMutation.mutate(detail.job.job_id)}
                        >
                          {returnToStrategyMutation.isPending ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <MapIcon className="h-3.5 w-3.5" />
                          )}
                          Chuyển hẳn về menu Chiến lược (Chưa chạy)
                        </Button>
                      </div>
                    ) : (
                      <div className="space-y-2.5">
                        <Button
                          variant="success"
                          size="md"
                          className="h-auto min-h-10 w-full whitespace-normal py-2 text-center text-xs leading-snug"
                          disabled={
                            detail.job.status !== "AWAITING_APPROVAL" ||
                            hasPlaceholders ||
                            (needsSameProviderConfirm && !confirmSameProviderQa) ||
                            approveContentMutation.isPending || shortenMutation.isPending || reviseMutation.isPending
                          }
                          onClick={() =>
                            approveContentMutation.mutate({
                              jobId: detail.job.job_id,
                              confirmSameProvider: confirmSameProviderQa,
                            })
                          }
                        >
                          {approveContentMutation.isPending ? (
                            <Loader2 className="h-4 w-4 shrink-0 animate-spin" />
                          ) : (
                            <CheckCircle2 className="h-4 w-4 shrink-0" />
                          )}
                          <span>
                            {approveContentMutation.isPending
                              ? "Đang duyệt nội dung..."
                              : overlengthWarnings.length > 0
                              ? "Giữ độ dài → Duyệt sang Bước 2 (Link)"
                              : "Duyệt nội dung → Bước 2 (Link)"}
                          </span>
                        </Button>
                        {detail.job.status === "AWAITING_APPROVAL" && (
                          <div className="grid grid-cols-2 gap-2">
                            <Button
                              variant="outline"
                              size="sm"
                              disabled={
                                rewriteFromScratchMutation.isPending ||
                                returnToStrategyMutation.isPending
                              }
                              onClick={() => {
                                if (
                                  window.confirm(
                                    "Sao lưu bản hiện tại và viết lại bài này từ đầu ở menu Job?"
                                  )
                                ) {
                                  rewriteFromScratchMutation.mutate({
                                    jobId: detail.job.job_id,
                                    autoStart: true,
                                  });
                                }
                              }}
                            >
                              <RotateCcw className="h-3.5 w-3.5" />
                              Viết lại từ đầu
                            </Button>
                            <Button
                              variant="outline"
                              size="sm"
                              disabled={
                                rewriteFromScratchMutation.isPending ||
                                returnToStrategyMutation.isPending
                              }
                              onClick={() => {
                                if (
                                  window.confirm(
                                    "Sao lưu bản hiện tại và chuyển bài về menu Chiến lược (Chưa chạy)?"
                                  )
                                ) {
                                  returnToStrategyMutation.mutate(detail.job.job_id);
                                }
                              }}
                            >
                              <MapIcon className="h-3.5 w-3.5" />
                              Về Chiến lược
                            </Button>
                          </div>
                        )}
                        <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-500">
                          <Lock className="h-3.5 w-3.5 shrink-0" />
                          <span>
                            Liên kết nội bộ, Tạo ảnh &amp; Đẩy lên Web đang khóa cho tới khi nội dung được duyệt.
                          </span>
                        </div>
                      </div>
                    )}

                    <Button
                      variant="outline"
                      size="lg"
                      className="w-full border-amber-300 text-amber-900 hover:bg-amber-50"
                      onClick={() => {
                        setShowReviseBox((v) => !v);
                        setShowRejectBox(false);
                      }}
                    >
                      <RefreshCcw className="h-4 w-4" />
                      Yêu cầu AI sửa lại
                    </Button>

                    {showReviseBox && (
                      <div className="space-y-2 rounded-xl border border-amber-200 bg-amber-50/70 p-3">
                        <Textarea
                          placeholder="Nhập ghi chú sửa cụ thể (mỗi dòng 1 yêu cầu)..."
                          value={reviseNotes}
                          onChange={(e) => setReviseNotes(e.target.value)}
                        />
                        <Button
                          size="sm"
                          className="w-full"
                          disabled={!reviseNotes.trim() || reviseMutation.isPending}
                          onClick={() =>
                            reviseMutation.mutate({
                              jobId: detail.job.job_id,
                              notes: reviseNotes
                                .split(/\r?\n/)
                                .map((s) => s.trim())
                                .filter(Boolean),
                            })
                          }
                        >
                          Gửi yêu cầu sửa về Phân hệ viết bài
                        </Button>
                      </div>
                    )}

                    <Button
                      variant="destructive"
                      size="lg"
                      className="w-full"
                      onClick={() => {
                        setShowRejectBox((v) => !v);
                        setShowReviseBox(false);
                      }}
                    >
                      <XCircle className="h-4 w-4" />
                      Từ chối / Hủy Bài viết
                    </Button>

                    {showRejectBox && (
                      <div className="space-y-2 rounded-xl border border-rose-200 bg-rose-50/70 p-3">
                        <Textarea
                          placeholder="Lý do từ chối / hủy bài viết..."
                          value={rejectReason}
                          onChange={(e) => setRejectReason(e.target.value)}
                        />
                        <Button
                          size="sm"
                          variant="destructive"
                          className="w-full"
                          disabled={rejectMutation.isPending}
                          onClick={() =>
                            rejectMutation.mutate({
                              jobId: detail.job.job_id,
                              reason: rejectReason.trim() || "Từ chối từ trang quản lý",
                            })
                          }
                        >
                          Xác nhận từ chối Bài viết
                        </Button>
                      </div>
                    )}

                    {detail.approvals.length > 0 && (
                      <div className="mt-3 border-t border-slate-100 pt-3 text-[11px] text-slate-500">
                        <p className="mb-1 font-semibold text-slate-700">Lịch sử duyệt:</p>
                        {detail.approvals.slice(0, 3).map((a) => (
                          <p key={a.id}>
                            [{formatDateTime(a.created_at)}] <strong>{a.decision}</strong> bởi{" "}
                            {a.actor} {a.notes ? `— ${a.notes}` : ""}
                          </p>
                        ))}
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
