import React, { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Code2,
  Eye,
  FileText,
  Maximize2,
  Minimize2,
  Sparkles,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ArticleExportButtons } from "@/components/articles/ArticleExportButtons";
import { api } from "@/lib/api";
import {
  buildSandboxedPreviewSrcDoc,
  cn,
} from "@/lib/utils";
import { evaluateMediaAssetsReadiness, getJobStageMeta } from "@/lib/workflow";
import type { ApprovalDetailResponse } from "@/types/api";

interface ArticleVisualPreviewProps {
  jobId: string | null;
  detail?: ApprovalDetailResponse | null;
  mediaVersion?: number;
  title?: string;
  heightClass?: string;
  className?: string;
}

function rewriteLocalMediaUrls(html: string, jobId: string, version: number): string {
  if (!html) return html;
  const origin = typeof window !== "undefined" ? window.location.origin : "";
  return html.replace(
    /(<img\b[^>]*\bsrc=["'])(?:\.\/)?assets\/([^"']+)(["'])/gi,
    (_m, prefix: string, fname: string, suffix: string) =>
      `${prefix}${origin}${api.getArticleMediaUrl(jobId, fname, version)}${suffix}`
  );
}

export function ArticleVisualPreview({
  jobId,
  detail: providedDetail,
  mediaVersion = 0,
  title = "Xem trực quan nội dung bài viết",
  heightClass = "h-[640px]",
  className,
}: ArticleVisualPreviewProps) {
  const [viewMode, setViewMode] = useState<"html" | "markdown">("html");
  const [fullscreen, setFullscreen] = useState(false);

  const fetchedQuery = useQuery({
    queryKey: ["approval-detail", jobId],
    queryFn: () => api.getApprovalDetail(jobId!),
    enabled: Boolean(jobId) && providedDetail === undefined,
    retry: false,
  });

  const detail = providedDetail !== undefined ? providedDetail : fetchedQuery.data;
  const payload = detail?.payload;
  const job = detail?.job;
  const articleLabel =
    payload?.metadata.seo_title ||
    (job ? String(job.metadata?.main_keyword || job.slug.replace(/-/g, " ")) : "");

  const wordCount =
    payload?.pre_qa_report?.word_count ??
    (payload?.markdown_content
      ? payload.markdown_content.trim().split(/\s+/).filter(Boolean).length
      : 0);

  const srcDoc = useMemo(() => {
    if (!jobId || !payload?.html_content) return "";
    const rewritten = rewriteLocalMediaUrls(payload.html_content, jobId, mediaVersion);
    return buildSandboxedPreviewSrcDoc(rewritten);
  }, [jobId, payload?.html_content, mediaVersion]);

  const mediaAssets = payload?.media_assets || [];
  const localMediaCount = mediaAssets.filter((a) => Boolean(a.local_path)).length;
  const mediaReadiness = evaluateMediaAssetsReadiness(mediaAssets);
  const mediaReadyCount = mediaReadiness.readyCount;
  const hasExportableContent = Boolean(
    payload?.html_content || payload?.markdown_content || job?.status === "FAILED_NEEDS_HUMAN"
  );
  const mediaMissingAiCount = mediaReadiness.missingAiCount;
  const statusMeta = job
    ? getJobStageMeta({
        status: job.status,
        metadata: job.metadata,
        mediaReadyCount: mediaAssets.length > 0 ? mediaReadyCount : undefined,
        mediaTotalCount: mediaAssets.length > 0 ? mediaAssets.length : undefined,
        mediaMissingAiCount: mediaAssets.length > 0 ? mediaMissingAiCount : undefined,
        mediaMinReady: mediaAssets.length > 0 ? mediaReadiness.hasMinimumMedia : undefined,
      })
    : null;

  const renderBody = (frameHeightClass: string) => {
    if (!jobId) {
      return (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/70 px-6 py-16 text-center">
          <Eye className="mb-2.5 h-8 w-8 text-slate-300" />
          <p className="text-sm font-semibold text-slate-700">Chưa chọn bài viết</p>
          <p className="mt-1 max-w-xs text-xs text-slate-500">
            Chọn một bài viết ở danh sách để xem nội dung trực quan ngay tại chặng này.
          </p>
        </div>
      );
    }

    if (fetchedQuery.isLoading) {
      return (
        <div className="flex items-center justify-center py-16 text-xs text-slate-500">
          Đang tải nội dung trực quan bài viết...
        </div>
      );
    }

    if (!payload || (!payload.html_content && !payload.markdown_content)) {
      return (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-indigo-200 bg-indigo-50/30 px-6 py-14 text-center">
          <Sparkles className="mb-2.5 h-8 w-8 text-indigo-400" />
          <p className="text-sm font-semibold text-slate-800">
            {articleLabel || job?.job_id || "Bài viết đang xử lý"}
          </p>
          <p className="mt-1 max-w-sm text-xs text-slate-500">
            Bài viết chưa có bản thảo hoàn chỉnh (trạng thái:{" "}
            <strong>{statusMeta?.label || job?.status || "Đang khởi tạo"}</strong>). Nội dung trực quan sẽ tự động hiển thị ngay sau khi AI hoàn tất viết nháp.
          </p>
        </div>
      );
    }

    return (
      <div className="space-y-3">
        {/* Compact SEO Snippet Header */}
        <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 px-3.5 py-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="line-clamp-1 text-xs font-bold text-indigo-900">
              {payload.metadata.seo_title || articleLabel || "Chưa có tiêu đề SEO"}
            </p>
            <div className="flex items-center gap-1.5">
              <Badge variant="outline" className="text-[10px]">
                {wordCount.toLocaleString("vi-VN")} từ
              </Badge>
              {statusMeta && (
                <span
                  className={cn(
                    "inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold",
                    statusMeta.color
                  )}
                >
                  {statusMeta.label}
                </span>
              )}
            </div>
          </div>
          {payload.metadata.meta_description && (
            <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-slate-600">
              {payload.metadata.meta_description}
            </p>
          )}
        </div>

        {/* Visual HTML or Raw Markdown */}
        {viewMode === "html" && srcDoc ? (
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-inner">
            <iframe
              key={`${jobId}-${mediaVersion}`}
              title={`Xem trực quan ${articleLabel || jobId}`}
              srcDoc={srcDoc}
              sandbox="allow-same-origin"
              className={cn("w-full bg-white", frameHeightClass)}
            />
          </div>
        ) : (
          <pre
            className={cn(
              "overflow-auto whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-950 p-4 font-mono text-xs leading-relaxed text-slate-100",
              frameHeightClass
            )}
          >
            {payload.markdown_content || "Không có nội dung Markdown."}
          </pre>
        )}
      </div>
    );
  };

  return (
    <>
      <Card className={cn("overflow-hidden", className)}>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/50 py-3">
          <div className="flex min-w-0 items-center gap-2">
            <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-indigo-100 text-indigo-600">
              <FileText className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <CardTitle className="truncate text-sm">{title}</CardTitle>
              {articleLabel && (
                <p className="truncate text-[11px] text-slate-500">{articleLabel}</p>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {jobId && (hasExportableContent || localMediaCount > 0) && (
              <ArticleExportButtons
                jobId={jobId}
                hasContent={hasExportableContent}
                imageCount={localMediaCount}
                compact
              />
            )}
            <div className="flex items-center rounded-lg bg-slate-200/70 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setViewMode("html")}
                className={cn(
                  "inline-flex items-center gap-1 rounded-md px-2 py-1 font-medium transition",
                  viewMode === "html"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                <Eye className="h-3 w-3" />
                Trực quan
              </button>
              <button
                type="button"
                onClick={() => setViewMode("markdown")}
                className={cn(
                  "inline-flex items-center gap-1 rounded-md px-2 py-1 font-medium transition",
                  viewMode === "markdown"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                <Code2 className="h-3 w-3" />
                Markdown
              </button>
            </div>
            <Button
              size="icon"
              variant="outline"
              className="h-7 w-7"
              title="Phóng to toàn màn hình"
              onClick={() => setFullscreen(true)}
            >
              <Maximize2 className="h-3.5 w-3.5" />
            </Button>
          </div>
        </CardHeader>
        <CardContent className="pt-3">{renderBody(heightClass)}</CardContent>
      </Card>

      <Dialog
        open={fullscreen}
        onClose={() => setFullscreen(false)}
        title={articleLabel || title}
        description="Chế độ xem bài viết toàn màn hình"
        maxWidthClass="max-w-6xl"
      >
        <div className="space-y-3">
          <div className="flex justify-end">
            <Button size="sm" variant="outline" onClick={() => setFullscreen(false)}>
              <Minimize2 className="h-3.5 w-3.5" />
              Thu nhỏ
            </Button>
          </div>
          {renderBody("h-[72vh]")}
        </div>
      </Dialog>
    </>
  );
}
