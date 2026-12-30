import { displayLabel } from "@/lib/labels";
import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  Image as ImageIcon,
  Link2,
  Loader2,
  Lock,
  RefreshCcw,
  Rocket,
  Sparkles,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select, Textarea } from "@/components/ui/input";
import { api } from "@/lib/api";
import { MediaLibrarySettings } from "@/components/projects/MediaLibrarySettings";
import { StageContextBar } from "@/components/knowledge/StageContextBar";
import { ArticleVisualPreview } from "@/components/articles/ArticleVisualPreview";
import { ArticleExportButtons } from "@/components/articles/ArticleExportButtons";
import { Module2WorkflowStepper } from "@/components/articles/Module2WorkflowStepper";
import { HanhFeedbackBanner } from "@/components/articles/TomecPortalPanel";
import type { TomecPortalJobMeta } from "@/types/api";
import {
  buildSandboxedPreviewSrcDoc,
  cn,
  formatDateTime,
} from "@/lib/utils";
import { evaluateMediaAssetsReadiness, getQueueItemStageMeta } from "@/lib/workflow";
import type { ImageProvider } from "@/types/api";

interface MediaStudioPageProps {
  selectedProjectId: string | null;
  focusedJobId?: string | null;
  onClearFocusJob?: () => void;
  onOpenApprovals?: (jobId?: string) => void;
  onOpenInternalLinks?: (jobId?: string) => void;
  onOpenAudit?: (jobId?: string) => void;
}

type StudioTab = "media" | "preview";

function rewriteLocalMediaUrlsInHtml(html: string, jobId: string, version: number): string {
  if (!html) return html;
  const origin = typeof window !== "undefined" ? window.location.origin : "";
  return html.replace(
    /(<img\b[^>]*\bsrc=["'])(?:\.\/)?assets\/([^"']+)(["'])/gi,
    (_m, prefix: string, fname: string, suffix: string) =>
      `${prefix}${origin}${api.getArticleMediaUrl(jobId, fname, version)}${suffix}`
  );
}

export function MediaStudioPage({
  selectedProjectId,
  focusedJobId,
  onClearFocusJob,
  onOpenApprovals,
  onOpenInternalLinks,
  onOpenAudit,
}: MediaStudioPageProps) {
  const qc = useQueryClient();
  const [activeJobId, setActiveJobId] = useState<string | null>(focusedJobId || null);
  const [pinnedJobId, setPinnedJobId] = useState<string | null>(focusedJobId || null);
  const [tab, setTab] = useState<StudioTab>("media");
  const [mediaProvider, setMediaProvider] = useState<ImageProvider>("gemini_imagen");
  const [mediaVersion, setMediaVersion] = useState<number>(() => Date.now());
  const [busyAssetId, setBusyAssetId] = useState<string | null>(null);
  const [promptDrafts, setPromptDrafts] = useState<Record<string, string>>({});
  const [headlineDrafts, setHeadlineDrafts] = useState<Record<string, string>>({});
  const [allowMissingRealPhotos, setAllowMissingRealPhotos] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; msg: string } | null>(null);
  const [showReviseBox, setShowReviseBox] = useState(false);
  const [reviseNotes, setReviseNotes] = useState("");
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [rejectReason, setRejectReason] = useState("");

  useEffect(() => {
    if (focusedJobId) {
      setActiveJobId(focusedJobId);
      setPinnedJobId(focusedJobId);
      setFeedback(null);
      onClearFocusJob?.();
    }
  }, [focusedJobId, onClearFocusJob]);

  const queueQuery = useQuery({
    queryKey: ["approvals", selectedProjectId, "media-studio"],
    queryFn: () => api.listApprovals(selectedProjectId),
    refetchInterval: 8_000,
  });

  const allQueue = queueQuery.data || [];
  const step3PendingQueue = allQueue
    .filter((q) => {
      const key = getQueueItemStageMeta(q).stageKey;
      return key === "step3_media_missing" || key === "step3_media_review";
    })
    .sort((a, b) => {
      const rank = (item: (typeof allQueue)[number]) => {
        const key = getQueueItemStageMeta(item).stageKey;
        if (key === "step3_media_review") return 0;
        return 1; // step3_media_missing
      };
      return rank(a) - rank(b);
    });
  const pinnedItem = pinnedJobId
    ? allQueue.find(
        (q) =>
          q.job.job_id === pinnedJobId &&
          !step3PendingQueue.some((item) => item.job.job_id === pinnedJobId)
      )
    : undefined;
  const mediaQueue = pinnedItem ? [pinnedItem, ...step3PendingQueue] : step3PendingQueue;
  const awaitingContentCount = allQueue.filter(
    (q) => q.job.status === "AWAITING_APPROVAL"
  ).length;
  const awaitingLinksCount = allQueue.filter(
    (q) => getQueueItemStageMeta(q).stageKey === "step2_links"
  ).length;
  const readyPublishCount = allQueue.filter(
    (q) => getQueueItemStageMeta(q).stageKey === "step5_ready_publish"
  ).length;

  useEffect(() => {
    if (mediaQueue.length === 0) {
      setActiveJobId(null);
      return;
    }
    if (!activeJobId || !mediaQueue.some((q) => q.job.job_id === activeJobId)) {
      const firstMedia =
        mediaQueue.find((q) => {
          const key = getQueueItemStageMeta(q).stageKey;
          return key === "step3_media_review" || key === "step3_media_missing";
        }) || mediaQueue[0];
      setActiveJobId(firstMedia.job.job_id);
    }
  }, [mediaQueue, activeJobId]);

  const detailQuery = useQuery({
    queryKey: ["approval-detail", activeJobId],
    queryFn: () => api.getApprovalDetail(activeJobId!),
    enabled: Boolean(activeJobId),
  });

  const studioProjectId = detailQuery.data?.job.project_id || selectedProjectId;
  const libraryQuery = useQuery({
    queryKey: ["media-library", studioProjectId],
    queryFn: () => api.getMediaLibrary(studioProjectId!),
    enabled: Boolean(studioProjectId),
  });

  useEffect(() => {
    setPromptDrafts({});
    setHeadlineDrafts({});
    setAllowMissingRealPhotos(false);
    setShowReviseBox(false);
    setShowRejectBox(false);
  }, [detailQuery.data?.job.job_id]);

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ["approvals"] });
    qc.invalidateQueries({ queryKey: ["approval-detail", activeJobId] });
    qc.invalidateQueries({ queryKey: ["jobs"] });
    qc.invalidateQueries({ queryKey: ["dashboard"] });
    qc.invalidateQueries({ queryKey: ["projects"] });
  };

  const generateMediaMutation = useMutation({
    mutationFn: (args: {
      jobId: string;
      assetIds?: string[];
      forceRegenerate?: boolean;
      includeRealPhoto?: boolean;
      promptOverride?: string;
      thumbnailText?: string;
    }) => {
      setBusyAssetId(args.assetIds?.length === 1 ? args.assetIds[0] : "__all__");
      return api.generateArticleMedia(args.jobId, {
        asset_ids: args.assetIds,
        force_regenerate: args.forceRegenerate,
        include_real_photo_placeholder: args.includeRealPhoto,
        provider: mediaProvider,
        prompt_override: args.promptOverride,
        thumbnail_text: args.thumbnailText ?? headlineDrafts[detailQuery.data?.payload?.media_assets.find((asset) => asset.image_type === "HERO")?.asset_id || ""],
      });
    },
    onSuccess: (res) => {
      setBusyAssetId(null);
      setMediaVersion(Date.now());
      invalidateAll();
      if (res.error_count > 0 && res.generated_count === 0) {
        const firstErr =
          res.results.find((r) => r.status === "error")?.error || "Không rõ nguyên nhân";
        setFeedback({ type: "err", msg: `Tạo ảnh AI thất bại: ${firstErr}` });
      } else {
        const modelsUsed = Array.from(
          new Set(
            res.results
              .filter((r) => r.status === "generated" && r.model_used)
              .map((r) => r.model_used)
          )
        ).join(", ");
        const errSuffix =
          res.error_count > 0
            ? ` (${res.error_count} ảnh lỗi: ${res.results
                .filter((r) => r.status === "error")
                .map((r) => `${r.seo_filename}: ${r.error}`)
                .join("; ")})`
            : "";
        setFeedback({
          type: res.error_count > 0 ? "err" : "ok",
          msg: `Đã tạo thành công ${res.generated_count} ảnh .webp${
            modelsUsed ? ` (${modelsUsed})` : ""
          }${res.skipped_count > 0 ? `, giữ nguyên ${res.skipped_count} slot` : ""}${errSuffix}. Kiểm tra ảnh rồi bấm "Xác nhận ảnh đạt yêu cầu" để mở khóa đẩy Web.`,
        });
      }
    },
    onError: (err: Error) => {
      setBusyAssetId(null);
      setFeedback({ type: "err", msg: `Lỗi tạo ảnh AI: ${err.message}` });
    },
  });

  const uploadMediaMutation = useMutation({
    mutationFn: (args: { jobId: string; assetId: string; file: File }) => {
      setBusyAssetId(args.assetId);
      return api.uploadArticleMedia(args.jobId, args.assetId, args.file);
    },
    onSuccess: (res) => {
      setBusyAssetId(null);
      setMediaVersion(Date.now());
      invalidateAll();
      setFeedback({
        type: "ok",
        msg: `Đã tải lên & nén ảnh thật ${res.asset.seo_filename} (${res.file_size_kb} KB) thành công.`,
      });
    },
    onError: (err: Error) => {
      setBusyAssetId(null);
      setFeedback({ type: "err", msg: `Lỗi tải lên ảnh: ${err.message}` });
    },
  });

  const deleteMediaMutation = useMutation({
    mutationFn: (args: { jobId: string; assetId: string }) => {
      setBusyAssetId(args.assetId);
      return api.deleteArticleMedia(args.jobId, args.assetId);
    },
    onSuccess: (res) => {
      setBusyAssetId(null);
      setMediaVersion(Date.now());
      invalidateAll();
      setFeedback({
        type: "ok",
        msg: `Đã xóa file ảnh ${res.asset.seo_filename} và đưa về trạng thái chưa tạo.`,
      });
    },
    onError: (err: Error) => {
      setBusyAssetId(null);
      setFeedback({ type: "err", msg: `Lỗi xóa ảnh: ${err.message}` });
    },
  });

  const replanMutation = useMutation({
    mutationFn: (jobId: string) => api.replanArticleMedia(jobId),
    onSuccess: () => {
      setMediaVersion(Date.now());
      setPromptDrafts({});
      invalidateAll();
      setFeedback({
        type: "ok",
        msg: "Đã lên lại kế hoạch vị trí ảnh theo các tiêu đề mới nhất của bài viết đã duyệt.",
      });
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const approveMediaMutation = useMutation({
    mutationFn: (args: { jobId: string; allowSkipReal: boolean }) =>
      api.approveMedia(args.jobId, {
        allow_missing_real_photos: args.allowSkipReal,
        notes: "Đã kiểm tra & duyệt ảnh trên Xưởng ảnh",
      }),
    onSuccess: (_res, vars) => {
      setPinnedJobId(vars.jobId);
      setFeedback({
        type: "ok",
        msg: 'Ảnh đã được duyệt! Bài viết đã hoàn thiện — mở "4. Hoàn thiện & Xuất bản" để kiểm tra QA, đưa cho Hạnh duyệt hoặc đẩy lên WordPress.',
      });
      invalidateAll();
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const reopenContentMutation = useMutation({
    mutationFn: (jobId: string) =>
      api.reopenContent(jobId, "Quay lại chỉnh sửa nội dung từ Xưởng ảnh"),
    onSuccess: (updatedJob) => {
      invalidateAll();
      onOpenApprovals?.(updatedJob.job_id);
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
        msg: "Đã gửi yêu cầu AI sửa lại bài viết về Phân hệ viết bài.",
      });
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

  const detail = detailQuery.data;
  const payload = detail?.payload;
  const mediaAssets = payload?.media_assets || [];
  const localMediaCount = mediaAssets.filter((a) => Boolean(a.local_path)).length;
  const mediaReadiness = evaluateMediaAssetsReadiness(mediaAssets);
  const generatedMediaCount = mediaReadiness.readyCount;
  const missingAiMediaCount = mediaReadiness.missingAiCount;
  const missingRealPhotoCount = mediaReadiness.missingRealPhotoCount;
  const needsRealPhotoChoice =
    mediaReadiness.heroReady &&
    mediaReadiness.onlyRealPhotoIllustrations &&
    mediaReadiness.readyIllustrationCount === 0 &&
    missingRealPhotoCount > 0;
  const hasMinimumMedia =
    mediaReadiness.hasMinimumMedia || (needsRealPhotoChoice && allowMissingRealPhotos);
  const internalLinksApplied = Boolean(detail?.job.metadata?.internal_links_applied);
  const canApproveMedia =
    detail?.job.status === "AWAITING_MEDIA" &&
    internalLinksApplied &&
    hasMinimumMedia;

  const awaitingMediaMissingCount = step3PendingQueue.filter(
    (q) => getQueueItemStageMeta(q).stageKey === "step3_media_missing"
  ).length;
  const awaitingMediaReviewCount = step3PendingQueue.filter(
    (q) => getQueueItemStageMeta(q).stageKey === "step3_media_review"
  ).length;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-lg font-bold tracking-tight text-slate-900">
            Bước 3: Xưởng Tạo &amp; Duyệt Ảnh
          </h1>
          <p className="text-xs text-slate-500">
            Trình tự chuẩn: <strong>1. Duyệt nội dung</strong> → <strong>2. Liên kết nội bộ</strong> → <strong>3. Tạo &amp; Duyệt ảnh</strong> → <strong>4. Hoàn thiện &amp; Xuất bản</strong>.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="info">{awaitingMediaMissingCount} bài chờ thêm ảnh</Badge>
          {awaitingMediaReviewCount > 0 && (
            <Badge variant="warning">{awaitingMediaReviewCount} bài đủ ảnh · chờ duyệt</Badge>
          )}
          {pinnedItem && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => setPinnedJobId(null)}
            >
              Ẩn bài đang xem lại
            </Button>
          )}
          {readyPublishCount > 0 && onOpenAudit && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => onOpenAudit()}
            >
              <Rocket className="h-3.5 w-3.5" />
              Sang Bước 4 ({readyPublishCount})
            </Button>
          )}
          {awaitingLinksCount > 0 && onOpenInternalLinks && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => onOpenInternalLinks()}
            >
              <Link2 className="h-3.5 w-3.5" />
              {awaitingLinksCount} bài chờ thêm link
            </Button>
          )}
          {awaitingContentCount > 0 && onOpenApprovals && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => onOpenApprovals()}
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              {awaitingContentCount} bài chờ duyệt chữ
            </Button>
          )}
        </div>
      </div>

      <StageContextBar
        projectId={studioProjectId}
        moduleId="module_2"
        stages={[11]}
        stageLabel="Module 2 · Tạo & Duyệt ảnh (Chặng 11)"
      />

      {studioProjectId && (
        <details
          className="rounded-xl border border-slate-200/90 bg-white px-3.5 py-2.5 shadow-2xs"
          open={
            !libraryQuery.isLoading &&
            !(libraryQuery.data?.source_type === "local"
              ? libraryQuery.data.local_folder_path
              : libraryQuery.data?.drive_folder_url)
          }
        >
          <summary className="cursor-pointer text-xs font-semibold text-slate-800">
            Kho ảnh &amp; Cài đặt nguồn ảnh · {libraryQuery.data?.images.length || 0} ảnh nguồn
          </summary>
          <div className="mt-3 border-t border-slate-100 pt-3">
            <MediaLibrarySettings key={studioProjectId} projectId={studioProjectId} />
          </div>
        </details>
      )}

      {feedback && (
        <div
          className={cn(
            "rounded-lg border px-4 py-2.5 text-xs",
            feedback.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-700"
          )}
        >
          {feedback.msg}
        </div>
      )}

      {queueQuery.isLoading ? (
        <p className="text-sm text-slate-500">Đang tải danh sách bài chờ tạo ảnh...</p>
      ) : mediaQueue.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-14 text-center">
            <ImageIcon className="mb-3 h-10 w-10 text-violet-400" />
            <p className="text-sm font-semibold text-slate-800">
              Không có bài viết nào đang chờ làm hoặc duyệt ảnh
            </p>
            <p className="mt-1 max-w-md text-xs text-slate-500">
              Mục này chỉ hiển thị các bài đã đi liên kết nội bộ xong nhưng chưa hoàn tất ảnh. Bài đã duyệt ảnh xong đã chuyển sang <strong>Bước 4: Hoàn thiện &amp; Xuất bản</strong>.
            </p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {awaitingLinksCount > 0 && onOpenInternalLinks && (
                <Button size="sm" variant="outline" onClick={() => onOpenInternalLinks()}>
                  <Link2 className="h-3.5 w-3.5" />
                  Bước 2: Liên kết nội bộ ({awaitingLinksCount})
                </Button>
              )}
              {readyPublishCount > 0 && onOpenAudit && (
                <Button size="sm" onClick={() => onOpenAudit()}>
                  <Rocket className="h-3.5 w-3.5" />
                  Bước 4: Hoàn thiện &amp; Xuất bản ({readyPublishCount}) →
                </Button>
              )}
              {awaitingLinksCount === 0 && readyPublishCount === 0 && onOpenApprovals && (
                <Button size="sm" onClick={() => onOpenApprovals()}>
                  Đi tới Bước 1: Duyệt nội dung ({awaitingContentCount})
                </Button>
              )}
            </div>
          </CardContent>
        </Card>
      ) : (
        <>
          {/* Queue Strip */}
          <div className="flex gap-2.5 overflow-x-auto pb-1">
            {mediaQueue.map((item) => {
              const selected = item.job.job_id === activeJobId;
              const stMeta = getQueueItemStageMeta(item);
              return (
                <button
                  key={item.job.job_id}
                  type="button"
                  onClick={() => {
                    setActiveJobId(item.job.job_id);
                    setFeedback(null);
                  }}
                  className={cn(
                    "min-w-[260px] max-w-[310px] shrink-0 rounded-xl border p-3 text-left transition",
                    selected
                      ? "border-indigo-600 bg-indigo-600 text-white shadow-sm shadow-indigo-600/20"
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
                        "text-[11px] font-semibold",
                        selected ? "text-indigo-100" : "text-indigo-700"
                      )}
                    >
                      Ảnh: {item.media_ready_count ?? 0}/{item.media_total_count ?? 0}
                    </span>
                  </div>
                  <p className="mt-2 truncate text-xs font-semibold">{item.seo_title}</p>
                  <p
                    className={cn(
                      "mt-0.5 truncate text-[11px]",
                      selected ? "text-indigo-100" : "text-slate-500"
                    )}
                  >
                    {item.job.project_slug} · {displayLabel(item.action_tag)} · {item.word_count} từ
                  </p>
                </button>
              );
            })}
          </div>

          {detail && (
            <>
              <Module2WorkflowStepper
                status={detail.job.status}
                internalLinksApplied={internalLinksApplied}
                mediaReadyCount={generatedMediaCount}
                mediaTotalCount={mediaAssets.length}
                mediaMissingAiCount={missingAiMediaCount}
                mediaMinReady={mediaReadiness.hasMinimumMedia}
                qaScore={detail.job.last_qa_score}
                accent="violet"
                onStepClick={(step) => {
                  if (step === 1 && onOpenApprovals) onOpenApprovals(detail.job.job_id);
                  if (step === 2 && onOpenInternalLinks) onOpenInternalLinks(detail.job.job_id);
                  if ((step === 4 || step === 5) && onOpenAudit) onOpenAudit(detail.job.job_id);
                }}
              />

              <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
                {/* LEFT COLUMN: Media Workspace + Complete Article Preview */}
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
                            payload?.html_content || payload?.markdown_content
                          )}
                          imageCount={localMediaCount}
                          compact
                          onError={(msg) => setFeedback({ type: "err", msg })}
                        />
                        <Badge
                          variant={
                            hasMinimumMedia && generatedMediaCount > 0
                              ? "success"
                              : "warning"
                          }
                        >
                          {generatedMediaCount}/{mediaAssets.length} ảnh sẵn sàng
                        </Badge>
                      </div>
                    </div>

                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-100/80 p-1">
                        <button
                          type="button"
                          onClick={() => setTab("media")}
                          className={cn(
                            "inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-medium transition",
                            tab === "media"
                              ? "bg-white text-indigo-700 shadow-xs"
                              : "text-slate-600 hover:text-slate-900"
                          )}
                        >
                          <ImageIcon className="h-3.5 w-3.5" />
                          Tạo &amp; Quản lý ảnh ({generatedMediaCount}/{mediaAssets.length})
                        </button>
                        <button
                          type="button"
                          onClick={() => setTab("preview")}
                          className={cn(
                            "inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-medium transition",
                            tab === "preview"
                              ? "bg-white text-indigo-700 shadow-xs"
                              : "text-slate-600 hover:text-slate-900"
                          )}
                        >
                          <FileText className="h-3.5 w-3.5" />
                          Xem bài viết hoàn chỉnh (kèm ảnh)
                        </button>
                      </div>

                      {tab === "media" && (
                        <div className="flex flex-wrap items-center gap-2">
                          <Select
                            className="h-8 w-44 text-xs"
                            value={mediaProvider}
                            onChange={(e) => setMediaProvider(e.target.value as ImageProvider)}
                            title="AI dùng để tạo ảnh"
                          >
                            <option value="gemini_imagen">Google Gemini (Ưu tiên)</option>
                            <option value="openai_dalle">OpenAI (GPT Image)</option>
                          </Select>

                          <Button
                            size="sm"
                            variant="outline"
                            disabled={
                              replanMutation.isPending || generateMediaMutation.isPending
                            }
                            onClick={() => replanMutation.mutate(detail.job.job_id)}
                            title="Đồng bộ lại danh sách vị trí ảnh theo tiêu đề bài đã duyệt"
                          >
                            {replanMutation.isPending ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <RefreshCcw className="h-3.5 w-3.5" />
                            )}
                            Lên lại vị trí ảnh
                          </Button>

                          <Button
                            size="sm"
                            disabled={
                              generateMediaMutation.isPending || mediaAssets.length === 0
                            }
                            onClick={() =>
                              generateMediaMutation.mutate({
                                jobId: detail.job.job_id,
                                forceRegenerate: missingAiMediaCount === 0,
                              })
                            }
                          >
                            {generateMediaMutation.isPending && busyAssetId === "__all__" ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <Sparkles className="h-3.5 w-3.5" />
                            )}
                            {generateMediaMutation.isPending && busyAssetId === "__all__"
                              ? "Đang tạo ảnh..."
                              : missingAiMediaCount > 0
                              ? `Tạo ${missingAiMediaCount} ảnh AI`
                              : "Tạo lại toàn bộ ảnh AI"}
                          </Button>
                        </div>
                      )}
                    </div>
                  </CardHeader>

                  <CardContent className="pt-5">
                    {((detail.job.metadata as Record<string, unknown> | undefined)
                      ?.tomec_portal as TomecPortalJobMeta | undefined)
                      ?.portal_status === "WAIT_CONTENT_REVISE" && (
                      <div className="mb-4">
                        <HanhFeedbackBanner
                          portal={
                            (detail.job.metadata as Record<string, unknown> | undefined)
                              ?.tomec_portal as TomecPortalJobMeta | undefined
                          }
                          context="media"
                        />
                      </div>
                    )}
                    {tab === "media" ? (
                      mediaAssets.length === 0 ? (
                        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 py-12 text-center">
                          <ImageIcon className="mb-2 h-8 w-8 text-slate-300" />
                          <p className="text-xs font-medium text-slate-700">
                            Bài viết chưa có vị trí ảnh nào được lên kế hoạch.
                          </p>
                          <Button
                            size="sm"
                            className="mt-3"
                            disabled={replanMutation.isPending}
                            onClick={() => replanMutation.mutate(detail.job.job_id)}
                          >
                            <Sparkles className="h-3.5 w-3.5" />
                            Tự động lên kế hoạch vị trí ảnh từ bài viết
                          </Button>
                        </div>
                      ) : (
                        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                          {mediaAssets.map((asset) => {
                            const hasLocal = Boolean(asset.local_path);
                            const imgUrl = hasLocal
                              ? api.getArticleMediaUrl(
                                  detail.job.job_id,
                                  asset.local_path || asset.seo_filename,
                                  mediaVersion
                                )
                              : asset.cms_media_url || null;
                            const isBusy =
                              busyAssetId === asset.asset_id ||
                              (busyAssetId === "__all__" &&
                                asset.image_type !== "REAL_PHOTO_PLACEHOLDER");
                            const isRealSlot = asset.image_type === "REAL_PHOTO_PLACEHOLDER";
                            const draftPrompt =
                              promptDrafts[asset.asset_id] ?? asset.prompt_or_instruction;

                            return (
                              <div
                                key={asset.asset_id}
                                className="flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-white text-xs shadow-2xs"
                              >
                                <div className="relative aspect-video w-full overflow-hidden border-b border-slate-100 bg-slate-100">
                                  {imgUrl ? (
                                    <>
                                      <img
                                        src={imgUrl}
                                        alt={asset.alt_text}
                                        className="h-full w-full object-contain"
                                      />
                                      <a
                                        href={imgUrl}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="absolute right-2 top-2 inline-flex items-center gap-1 rounded-md bg-slate-900/75 px-2 py-1 text-[10px] font-medium text-white backdrop-blur-xs hover:bg-slate-900"
                                      >
                                        <ExternalLink className="h-3 w-3" />
                                        Xem full
                                      </a>
                                    </>
                                  ) : (
                                    <div className="flex h-full flex-col items-center justify-center p-4 text-center text-slate-400">
                                      <ImageIcon className="mb-1.5 h-7 w-7 text-slate-300" />
                                      <p className="text-[11px] font-medium text-slate-500">
                                        {isRealSlot
                                          ? "Ảnh thực tế giúp tăng độ tin cậy"
                                          : "Chưa có file ảnh .webp"}
                                      </p>
                                      <p className="mt-0.5 text-[10px] text-slate-400">
                                        {isRealSlot
                                          ? "Tải lên ảnh chụp thật hoặc bấm Tạo ảnh AI"
                                          : "Bấm Tạo ảnh AI hoặc Tải lên ảnh từ máy"}
                                      </p>
                                    </div>
                                  )}

                                  {isBusy && (
                                    <div className="absolute inset-0 flex flex-col items-center justify-center bg-slate-900/55 text-white backdrop-blur-[1px]">
                                      <Loader2 className="h-6 w-6 animate-spin" />
                                      <span className="mt-1.5 text-[11px] font-medium">
                                        Đang xử lý ảnh .webp...
                                      </span>
                                    </div>
                                  )}
                                </div>

                                <div className="flex flex-1 flex-col p-3">
                                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                                    <span
                                      className="inline-flex min-w-0 items-center gap-1 truncate font-semibold text-slate-800"
                                      title={asset.seo_filename}
                                    >
                                      <ImageIcon className="h-3.5 w-3.5 shrink-0 text-violet-600" />
                                      <span className="truncate">{asset.seo_filename}</span>
                                    </span>
                                    <div className="flex items-center gap-1">
                                      <Badge variant="outline" className="text-[10px]">
                                        {asset.image_type === "HERO"
                                          ? "Ảnh đại diện · 1200×628"
                                          : asset.image_type === "DIAGRAM"
                                          ? "Bảng / Infographic"
                                          : "Ảnh minh họa thực tế"}
                                      </Badge>
                                      {asset.cms_media_url ? (
                                        <Badge variant="success" className="text-[10px]">
                                          WordPress Media
                                        </Badge>
                                      ) : hasLocal ? (
                                        <Badge
                                          variant={
                                            detail.job.status === "MEDIA_APPROVED" ||
                                            detail.job.status === "CMS_DRAFT_PUSHED"
                                              ? "success"
                                              : "info"
                                          }
                                          className="text-[10px]"
                                        >
                                          {detail.job.status === "MEDIA_APPROVED" ||
                                          detail.job.status === "CMS_DRAFT_PUSHED"
                                            ? ".webp Đã duyệt"
                                            : ".webp Chờ duyệt"}
                                        </Badge>
                                      ) : (
                                        <Badge variant="warning" className="text-[10px]">
                                          Chưa tạo
                                        </Badge>
                                      )}
                                    </div>
                                  </div>

                                  <p className="mt-1.5 text-[11px] text-slate-700">
                                    <strong>Mô tả ảnh:</strong> {asset.alt_text}
                                  </p>
                                  <p className="mt-0.5 text-[11px] text-slate-500">
                                    <strong>Vị trí:</strong> {asset.placement_heading}
                                  </p>

                                  {asset.image_type === "HERO" && <p className="mt-2 text-[11px] text-slate-600">Ảnh đại diện dùng prompt cố định; AI chọn một câu ngắn từ tiêu đề bài viết.</p>}
                                  <p className="mt-2 rounded-lg bg-blue-50 p-2 text-[11px] text-blue-800">
                                    AI tự tìm và xem ảnh phù hợp từ kho theo nội dung bài. Bạn chỉ cần bấm Tạo ảnh AI.
                                  </p>
                                  {studioProjectId && !!asset.reference_sha256?.length && <details className="mt-2 text-[11px] text-slate-600">
                                    <summary className="cursor-pointer">Ảnh nguồn AI đã dùng ({asset.reference_image_ids?.length || 0})</summary>
                                    <div className="mt-2 grid grid-cols-3 gap-2">
                                      {(asset.reference_image_ids || []).map((id) => <a key={id} href={api.getSourceImageUrl(studioProjectId, id, true)} target="_blank" rel="noreferrer">
                                        <img loading="lazy" src={api.getSourceImageUrl(studioProjectId, id)} alt={libraryQuery.data?.images.find((image) => image.file_id === id)?.name || "Ảnh nguồn đã dùng"} className="h-20 w-full rounded object-contain" />
                                      </a>)}
                                    </div>
                                  </details>}

                                  <details className="mt-2 rounded-lg border border-slate-100 bg-slate-50/70 p-2">
                                    <summary className="cursor-pointer text-[11px] font-medium text-slate-600">
                                      {asset.image_type === "HERO" ? "Prompt cố định cho ảnh đại diện" : "Sửa Mô tả yêu cầu tạo ảnh / Hướng dẫn chụp"}
                                    </summary>
                                    <Textarea
                                      className="mt-1.5 min-h-[76px] bg-white text-[11px]"
                                      value={asset.image_type === "HERO" ? asset.prompt_or_instruction : draftPrompt}
                                      readOnly={asset.image_type === "HERO"}
                                      onChange={(e) =>
                                        setPromptDrafts((prev) => ({
                                          ...prev,
                                          [asset.asset_id]: e.target.value,
                                        }))
                                      }
                                    />
                                  </details>

                                  <div className="mt-3 flex flex-wrap items-center gap-1.5 pt-1">
                                    <Button
                                      size="sm"
                                      variant={hasLocal ? "outline" : "default"}
                                      className="h-7 px-2.5 text-[11px]"
                                      disabled={
                                        generateMediaMutation.isPending ||
                                        uploadMediaMutation.isPending ||
                                        deleteMediaMutation.isPending
                                      }
                                      onClick={() =>
                                        generateMediaMutation.mutate({
                                          jobId: detail.job.job_id,
                                          assetIds: [asset.asset_id],
                                          forceRegenerate: true,
                                          includeRealPhoto: true,
                                           thumbnailText: asset.image_type === "HERO" ? (headlineDrafts[asset.asset_id] ?? asset.thumbnail_text ?? asset.placement_heading) : undefined,
                                          promptOverride:
                                            draftPrompt !== asset.prompt_or_instruction
                                              ? draftPrompt
                                              : undefined,
                                        })
                                      }
                                    >
                                      <Sparkles className="h-3 w-3" />
                                      {hasLocal ? "Tạo lại AI" : "Tạo ảnh AI"}
                                    </Button>

                                    <label
                                      className={cn(
                                        "inline-flex h-7 cursor-pointer items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 text-[11px] font-medium text-slate-700 transition hover:bg-slate-50",
                                        (uploadMediaMutation.isPending ||
                                          generateMediaMutation.isPending) &&
                                          "pointer-events-none opacity-50"
                                      )}
                                    >
                                      <Upload className="h-3 w-3" />
                                      {isRealSlot ? "Tải lên ảnh thật" : "Tải lên thay thế"}
                                      <input
                                        type="file"
                                        accept="image/png,image/jpeg,image/webp,image/gif"
                                        className="hidden"
                                        onChange={(e) => {
                                          const f = e.target.files?.[0];
                                          if (f) {
                                            uploadMediaMutation.mutate({
                                              jobId: detail.job.job_id,
                                              assetId: asset.asset_id,
                                              file: f,
                                            });
                                          }
                                          e.currentTarget.value = "";
                                        }}
                                      />
                                    </label>

                                    {hasLocal && (
                                      <>
                                        <Button
                                          type="button"
                                          size="sm"
                                          variant="outline"
                                          className="h-7 px-2 text-[11px]"
                                          title="Tải file ảnh .webp gốc"
                                          onClick={() =>
                                            api
                                              .downloadArticleMediaFile(
                                                detail.job.job_id,
                                                asset.local_path || asset.seo_filename,
                                                "original"
                                              )
                                              .catch((err: Error) =>
                                                setFeedback({
                                                  type: "err",
                                                  msg: `Lỗi tải ảnh: ${err.message}`,
                                                })
                                              )
                                          }
                                        >
                                          <Download className="h-3 w-3" />
                                          Tải ảnh
                                        </Button>
                                        <Button
                                          type="button"
                                          size="sm"
                                          variant="ghost"
                                          className="h-7 px-1.5 text-[11px] text-slate-600 hover:bg-slate-100"
                                          title="Chuyển & tải ảnh định dạng PNG"
                                          onClick={() =>
                                            api
                                              .downloadArticleMediaFile(
                                                detail.job.job_id,
                                                asset.local_path || asset.seo_filename,
                                                "png"
                                              )
                                              .catch((err: Error) =>
                                                setFeedback({
                                                  type: "err",
                                                  msg: `Lỗi tải ảnh PNG: ${err.message}`,
                                                })
                                              )
                                          }
                                        >
                                          PNG
                                        </Button>
                                        <Button
                                          size="sm"
                                          variant="ghost"
                                          className="ml-auto h-7 px-2 text-[11px] text-rose-600 hover:bg-rose-50 hover:text-rose-700"
                                          disabled={deleteMediaMutation.isPending}
                                          onClick={() =>
                                            deleteMediaMutation.mutate({
                                              jobId: detail.job.job_id,
                                              assetId: asset.asset_id,
                                            })
                                          }
                                          title="Xóa ảnh trên máy và đưa về chưa tạo"
                                        >
                                          <Trash2 className="h-3 w-3" />
                                        </Button>
                                      </>
                                    )}
                                  </div>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )
                    ) : payload?.html_content ? (
                      <iframe
                        sandbox=""
                        title={`Article preview with images ${detail.job.slug}`}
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
                        Chưa có dữ liệu HTML để xem trước.
                      </p>
                    )}
                  </CardContent>
                </Card>

                {/* RIGHT COLUMN: Media Approval Gate */}
                <div className="space-y-4 lg:col-span-4 lg:sticky lg:top-0 lg:self-start">
                  <Card>
                    <CardHeader className="pb-2">
                      <CardTitle>Kiểm duyệt ảnh (Bước 3)</CardTitle>
                      <CardDescription>
                        Xác nhận ảnh đạt yêu cầu sau khi đã <strong>Thêm liên kết nội bộ (Bước 2)</strong> để chuyển bài sang <strong>Bước 4: Hoàn thiện &amp; Xuất bản</strong>.
                      </CardDescription>
                    </CardHeader>
                    <CardContent className="space-y-3">
                      <div className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
                        <div className="flex items-center justify-between">
                          <span className="text-slate-600">Bước 1 · Nội dung bài viết</span>
                          <Badge variant="success">Đã duyệt</Badge>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-slate-600">Bước 2 · Liên kết nội bộ</span>
                          <Badge variant={internalLinksApplied ? "success" : "destructive"}>
                            {internalLinksApplied ? "Đã chèn link" : "Chưa chèn link"}
                          </Badge>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-slate-600">Bước 3 · Ảnh minh họa</span>
                          <Badge
                            variant={
                              detail.job.status === "MEDIA_APPROVED" ||
                              detail.job.status === "CMS_DRAFT_PUSHED"
                                ? "success"
                                : hasMinimumMedia
                                ? "info"
                                : "warning"
                            }
                          >
                            {generatedMediaCount}/{mediaAssets.length} ảnh sẵn sàng
                          </Badge>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-slate-600">QA bằng code</span>
                          <Badge
                            variant={
                              detail.job.last_qa_score !== null ? "info" : "outline"
                            }
                          >
                            {detail.job.last_qa_score !== null
                              ? `${detail.job.last_qa_score.toFixed(1)}/100`
                              : "Không chấm điểm AI"}
                          </Badge>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-slate-600">Bước 4 · Hoàn thiện &amp; Xuất bản</span>
                          <Badge
                            variant={
                              detail.job.status === "CMS_DRAFT_PUSHED"
                                ? "success"
                                : detail.job.status === "MEDIA_APPROVED" && internalLinksApplied
                                ? "info"
                                : "outline"
                            }
                          >
                            {detail.job.status === "CMS_DRAFT_PUSHED"
                              ? `WP Draft #${detail.job.cms_post_id || "?"}`
                              : detail.job.status === "MEDIA_APPROVED" && internalLinksApplied
                              ? "Đã mở khóa"
                              : "Đang khóa"}
                          </Badge>
                        </div>
                      </div>

                      {!internalLinksApplied && detail.job.status !== "CMS_DRAFT_PUSHED" && (
                        <div className="space-y-2.5 rounded-xl border border-rose-200 bg-rose-50/80 p-3 text-xs text-rose-950">
                          <p className="flex items-center gap-1.5 font-semibold text-rose-800">
                            <Lock className="h-3.5 w-3.5 shrink-0" />
                            Chưa hoàn tất Bước 2: Thêm liên kết nội bộ
                          </p>
                          <p className="text-[11px] leading-relaxed text-rose-800">
                            Theo đúng quy trình, bài viết phải được <strong>chèn liên kết nội bộ xong</strong> trước khi xác nhận ảnh và mở khóa đẩy lên Web.
                          </p>
                          {onOpenInternalLinks && (
                            <Button
                              size="sm"
                              className="w-full"
                              onClick={() => onOpenInternalLinks(detail.job.job_id)}
                            >
                              <Link2 className="h-3.5 w-3.5" />
                              Đi tới Bước 2: Thêm liên kết nội bộ →
                            </Button>
                          )}
                        </div>
                      )}

                      {detail.job.status === "AWAITING_MEDIA" && (
                        <>
                          {!mediaReadiness.hasMinimumMedia && !needsRealPhotoChoice && (
                            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-[11px] text-amber-900">
                              <p className="flex items-center gap-1.5 font-semibold">
                                <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                                {!mediaReadiness.heroReady && !mediaReadiness.hasMinimumIllustrations
                                  ? "Cần tạo ảnh đại diện và tối thiểu 1 ảnh minh họa"
                                  : !mediaReadiness.heroReady
                                  ? "Thiếu ảnh đại diện (bắt buộc)"
                                  : "Thiếu ảnh minh họa (cần tối thiểu 1 ảnh)"}
                              </p>
                              <p className="mt-1">
                                {!mediaReadiness.heroReady && !mediaReadiness.hasMinimumIllustrations
                                  ? `Bắt buộc phải có ảnh đại diện và tối thiểu 1 ảnh minh họa (không cần đủ cả ${mediaReadiness.illustrationTotal} ảnh minh họa) ở khung bên trái trước khi xác nhận duyệt ảnh.`
                                  : !mediaReadiness.heroReady
                                  ? "Bắt buộc phải có ảnh đại diện (1200×628). Hãy tạo ảnh AI hoặc tải ảnh đại diện lên ở khung bên trái."
                                  : `Cần tối thiểu 1 ảnh minh họa (không cần đủ cả ${mediaReadiness.illustrationTotal} ảnh). Hãy tạo hoặc tải lên ít nhất 1 ảnh minh họa ở khung bên trái.`}
                              </p>
                            </div>
                          )}

                          {canApproveMedia && generatedMediaCount > 0 && (
                            <div className="rounded-xl border border-indigo-200 bg-indigo-50 p-3 text-[11px] text-indigo-950">
                              <p className="flex items-center gap-1.5 font-semibold text-indigo-900">
                                <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-indigo-600" />
                                {mediaReadiness.skippedCount === 0
                                  ? `Đã đủ ${generatedMediaCount}/${mediaAssets.length} ảnh — Chờ bạn xác nhận duyệt ảnh`
                                  : `Đã đủ ảnh tối thiểu (${generatedMediaCount}/${mediaAssets.length} ảnh) — Có thể xác nhận ngay`}
                              </p>
                              <p className="mt-1 text-indigo-800">
                                {mediaReadiness.skippedCount === 0 ? (
                                  <>
                                    Hãy kiểm tra các ảnh ở khung bên trái. Nếu đạt yêu cầu, bấm nút xanh bên dưới để chuyển bài sang <strong>Bước 4: Sẵn sàng đẩy Web</strong>.
                                  </>
                                ) : (
                                  <>
                                    Đã có <strong>ảnh đại diện</strong> và{" "}
                                    <strong>
                                      {mediaReadiness.readyIllustrationCount}/{mediaReadiness.illustrationTotal} ảnh minh họa
                                    </strong>
                                    . Bạn có thể bấm nút xanh bên dưới để mở khóa đẩy Web ngay — {mediaReadiness.skippedCount} ảnh chưa tạo sẽ bị bỏ qua hoàn toàn, không để lại dấu vết gì trong bài viết.
                                  </>
                                )}
                              </p>
                            </div>
                          )}

                          {needsRealPhotoChoice && (
                            <label className="flex cursor-pointer items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-2.5 text-[11px] text-amber-950">
                              <input
                                type="checkbox"
                                className="mt-0.5"
                                checked={allowMissingRealPhotos}
                                onChange={(e) => setAllowMissingRealPhotos(e.target.checked)}
                              />
                              <span>
                                Xác nhận tiếp tục khi chưa tải lên ảnh thật cho {missingRealPhotoCount} vị trí dành cho ảnh thực tế (khuyến nghị vẫn tải ảnh thật lên).
                              </span>
                            </label>
                          )}

                          <Button
                            variant="success"
                            size="md"
                            className="h-auto min-h-10 w-full whitespace-normal py-2 text-center text-xs leading-snug"
                            disabled={!canApproveMedia || approveMediaMutation.isPending}
                            onClick={() =>
                              approveMediaMutation.mutate({
                                jobId: detail.job.job_id,
                                allowSkipReal: allowMissingRealPhotos,
                              })
                            }
                          >
                            {approveMediaMutation.isPending ? (
                              <Loader2 className="h-4 w-4 shrink-0 animate-spin" />
                            ) : (
                              <CheckCircle2 className="h-4 w-4 shrink-0" />
                            )}
                            <span>
                              {approveMediaMutation.isPending
                                ? "Đang xác nhận ảnh..."
                                : "Xác nhận ảnh → Sang Bước 4"}
                            </span>
                          </Button>

                          <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-500">
                            <Lock className="h-3.5 w-3.5 shrink-0" />
                            <span>Bước 4 (QA · Đưa Hạnh duyệt · Đẩy Web) đang khóa cho tới khi ảnh được xác nhận đạt yêu cầu.</span>
                          </div>
                        </>
                      )}

                      {(detail.job.status === "MEDIA_APPROVED" ||
                        detail.job.status === "CMS_DRAFT_PUSHED") && (
                        <div className="space-y-2.5 rounded-xl border border-emerald-200 bg-emerald-50/70 p-3.5 text-xs text-emerald-950">
                          <p className="flex items-center gap-1.5 font-semibold text-emerald-900">
                            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                            {detail.job.status === "CMS_DRAFT_PUSHED"
                              ? `Đã đẩy WordPress Bản nháp (Post #${detail.job.cms_post_id || "?"})`
                              : internalLinksApplied
                              ? `Đã hoàn thiện Bước 3 (${generatedMediaCount}/${mediaAssets.length} ảnh)`
                              : "Đang khóa Bước 4 — Cần thêm liên kết nội bộ"}
                          </p>
                          <p className="text-[11px] leading-relaxed text-emerald-800">
                            {detail.job.status === "CMS_DRAFT_PUSHED"
                              ? "Mở Bước 4: Hoàn thiện & Xuất bản để xem trạng thái Hạnh duyệt, chạy QA bằng code hoặc xác nhận xuất bản."
                              : internalLinksApplied
                              ? "Bài đã đủ nội dung, liên kết nội bộ và ảnh. Chuyển sang Bước 4: Hoàn thiện & Xuất bản để kiểm tra QA (tùy chọn), đưa cho Hạnh duyệt hoặc đẩy lên WordPress."
                              : "Hãy quay lại Bước 2 để chèn liên kết nội bộ trước khi đưa bài sang Bước 4."}
                          </p>
                          {onOpenAudit && (
                            <Button
                              variant="success"
                              size="md"
                              className="w-full"
                              disabled={!internalLinksApplied && detail.job.status !== "CMS_DRAFT_PUSHED"}
                              onClick={() => onOpenAudit(detail.job.job_id)}
                            >
                              <Rocket className="h-4 w-4" />
                              Mở Bước 4: Hoàn thiện &amp; Xuất bản
                              <ArrowRight className="h-4 w-4" />
                            </Button>
                          )}
                          <p className="text-[10px] text-emerald-700">
                            Lưu ý: Nếu tạo lại / tải lên / xóa bất kỳ ảnh nào ở đây, bài sẽ tự động quay về trạng thái chờ duyệt ảnh lại.
                          </p>
                        </div>
                      )}

                      {(detail.job.status === "AWAITING_MEDIA" ||
                        detail.job.status === "MEDIA_APPROVED") && (
                        <Button
                          variant="outline"
                          size="sm"
                          className="w-full"
                          disabled={reopenContentMutation.isPending}
                          onClick={() => reopenContentMutation.mutate(detail.job.job_id)}
                        >
                          <ArrowLeft className="h-3.5 w-3.5" />
                          Quay lại Bước 1 để sửa nội dung chữ
                        </Button>
                      )}

                      <Button
                        variant="outline"
                        size="sm"
                        className="w-full border-amber-300 text-amber-900 hover:bg-amber-50"
                        onClick={() => {
                          setShowReviseBox((v) => !v);
                          setShowRejectBox(false);
                        }}
                      >
                        <RefreshCcw className="h-3.5 w-3.5" />
                        Yêu cầu AI viết lại bài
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
                        size="sm"
                        className="w-full"
                        onClick={() => {
                          setShowRejectBox((v) => !v);
                          setShowReviseBox(false);
                        }}
                      >
                        <XCircle className="h-3.5 w-3.5" />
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
                                reason: rejectReason.trim() || "Từ chối từ Xưởng ảnh",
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
                          {detail.approvals.slice(0, 4).map((a) => (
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
            </>
          )}
        </>
      )}
    </div>
  );
}
