import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ExternalLink,
  Link2,
  Loader2,
  Network,
  Sparkles,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { StageContextBar } from "@/components/knowledge/StageContextBar";
import { ArticleVisualPreview } from "@/components/articles/ArticleVisualPreview";
import { ArticleExportButtons } from "@/components/articles/ArticleExportButtons";
import { InternalLinkGraph, type GraphScope } from "@/components/articles/InternalLinkGraph";
import { Module2WorkflowStepper } from "@/components/articles/Module2WorkflowStepper";
import { cn } from "@/lib/utils";
import { evaluateMediaAssetsReadiness, getQueueItemStageMeta } from "@/lib/workflow";
import type { ExtractedLinkItem } from "@/types/api";

interface InternalLinksPageProps {
  selectedProjectId: string | null;
  focusedJobId?: string | null;
  onClearFocusJob?: () => void;
  onOpenApprovals?: (jobId?: string) => void;
  onOpenMediaStudio?: (jobId?: string) => void;
  onOpenAudit?: (jobId?: string) => void;
}


export function InternalLinksPage({
  selectedProjectId,
  focusedJobId,
  onClearFocusJob,
  onOpenApprovals,
  onOpenMediaStudio,
  onOpenAudit,
}: InternalLinksPageProps) {
  const qc = useQueryClient();
  const [activeJobId, setActiveJobId] = useState<string | null>(focusedJobId || null);
  const [pinnedJobId, setPinnedJobId] = useState<string | null>(focusedJobId || null);
  const [graphScope, setGraphScope] = useState<GraphScope>("pillar");
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; msg: string } | null>(null);
  const [latestLinks, setLatestLinks] = useState<ExtractedLinkItem[] | null>(null);

  useEffect(() => {
    if (focusedJobId) {
      setActiveJobId(focusedJobId);
      setPinnedJobId(focusedJobId);
      setFeedback(null);
      setLatestLinks(null);
      onClearFocusJob?.();
    }
  }, [focusedJobId, onClearFocusJob]);

  const queueQuery = useQuery({
    queryKey: ["approvals", selectedProjectId, "internal-links"],
    queryFn: () => api.listApprovals(selectedProjectId),
    refetchInterval: 10_000,
  });

  const allQueue = queueQuery.data || [];
  const step2PendingQueue = allQueue.filter(
    (q) => getQueueItemStageMeta(q).stageKey === "step2_links"
  );
  const pinnedItem = pinnedJobId
    ? allQueue.find(
        (q) =>
          q.job.job_id === pinnedJobId &&
          !step2PendingQueue.some((item) => item.job.job_id === pinnedJobId)
      )
    : undefined;
  const eligibleQueue = pinnedItem ? [pinnedItem, ...step2PendingQueue] : step2PendingQueue;
  const awaitingMediaCount = allQueue.filter((q) => {
    const s = getQueueItemStageMeta(q).stageKey;
    return s === "step3_media_missing" || s === "step3_media_review";
  }).length;

  useEffect(() => {
    if (eligibleQueue.length === 0) {
      setActiveJobId(null);
      return;
    }
    if (!activeJobId || !eligibleQueue.some((q) => q.job.job_id === activeJobId)) {
      const preferred =
        eligibleQueue.find(
          (q) => q.job.status === "AWAITING_MEDIA" && !q.job.metadata?.internal_links_applied
        ) ||
        eligibleQueue.find((q) => !q.job.metadata?.internal_links_applied) ||
        eligibleQueue[0];
      setActiveJobId(preferred.job.job_id);
    }
  }, [eligibleQueue, activeJobId]);

  const detailQuery = useQuery({
    queryKey: ["approval-detail", activeJobId],
    queryFn: () => api.getApprovalDetail(activeJobId!),
    enabled: Boolean(activeJobId),
  });

  const activeProjectId = detailQuery.data?.job.project_id || selectedProjectId;
  const topicalMapQuery = useQuery({
    queryKey: ["topical-map", activeProjectId],
    queryFn: () => api.getTopicalMap(activeProjectId!),
    enabled: Boolean(activeProjectId),
  });

  const runLinksMutation = useMutation({
    mutationFn: (jobId: string) => api.runInternalLinks(jobId),
    onSuccess: (res, jobId) => {
      setPinnedJobId(jobId);
      setLatestLinks(res.extracted_links);
      const sp = Number(res.stats.specialty_count ?? 0);
      const sv = Number(res.stats.service_count ?? 0);
      const rel = Number(res.stats.related_article_count ?? 0);
      const errs = Array.isArray(res.stats.requirement_errors)
        ? (res.stats.requirement_errors as string[]).join(" ")
        : "";
      setFeedback({
        type: res.stats.requirements_met === true ? "ok" : "err",
        msg:
          res.stats.requirements_met === true
            ? `Đã chèn ${res.inserted_count} internal link SEO sau H2 đầu tiên (${sp} chuyên khoa, ${sv} dịch vụ, ${rel} bài liên quan). Hãy xem lại ngữ cảnh trước khi chuyển sang bước ảnh.`
            : errs ||
              "Bước Link chưa hoàn tất: cần tối thiểu 2 internal link SEO và có link chuyên khoa/dịch vụ phù hợp sau H2 đầu tiên.",
      });
      qc.invalidateQueries({ queryKey: ["approvals"] });
      qc.invalidateQueries({ queryKey: ["approval-detail", activeJobId] });
      qc.invalidateQueries({ queryKey: ["topical-map"] });
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: `Lỗi đi link nội bộ: ${err.message}` }),
  });

  const detail = detailQuery.data;
  const roadmapNodes = topicalMapQuery.data?.roadmap?.nodes || [];
  const extractedLinks = latestLinks || detail?.internal_links || [];
  const activeUrl = detail?.job.target_url || detail?.payload?.target_url || "";
  const localMediaCount = (detail?.payload?.media_assets || []).filter((a) =>
    Boolean(a.local_path)
  ).length;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-lg font-bold tracking-tight text-slate-900">
            Bước 2: Liên kết nội bộ
          </h1>
          <p className="text-xs text-slate-500">
            Mục tiêu 4–5 liên kết nội bộ SEO (tối thiểu 2 liên kết) sau H2 đầu tiên: 1 chuyên khoa, 1 dịch vụ, 2 bài viết liên quan.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {detail && (
            <ArticleExportButtons
              jobId={detail.job.job_id}
              hasContent={Boolean(
                detail.payload?.html_content || detail.payload?.markdown_content
              )}
              imageCount={localMediaCount}
              compact
              onError={(msg) => setFeedback({ type: "err", msg })}
            />
          )}
          {onOpenApprovals && (
            <Button size="sm" variant="outline" onClick={() => onOpenApprovals(activeJobId || undefined)}>
              <ArrowLeft className="h-3.5 w-3.5" />
              Bước 1: Duyệt nội dung
            </Button>
          )}
          {onOpenMediaStudio && activeJobId && (
            <Button
              size="sm"
              variant={detail?.job.metadata?.internal_links_applied ? "default" : "outline"}
              disabled={!detail?.job.metadata?.internal_links_applied}
              onClick={() => onOpenMediaStudio(activeJobId)}
            >
              Bước 3: Tạo &amp; Duyệt ảnh →
            </Button>
          )}
        </div>
      </div>

      <StageContextBar
        projectId={activeProjectId}
        moduleId="module_2"
        stages={[10]}
        stageLabel="Module 2 · Liên kết nội bộ (Chặng 10)"
      />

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

      {eligibleQueue.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-12 text-center">
            <Link2 className="mb-2 h-9 w-9 text-blue-400" />
            <p className="text-sm font-semibold text-slate-800">
              Không có bài viết nào đang chờ đi liên kết nội bộ
            </p>
            <p className="mt-1 max-w-md text-xs text-slate-500">
              Mục này chỉ hiển thị các bài đã duyệt nội dung ở <strong>Bước 1</strong> nhưng chưa đi link nội bộ. Các bài đã đi link xong tự động chuyển sang <strong>Bước 3: Tạo &amp; Duyệt ảnh</strong>.
            </p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {onOpenApprovals && (
                <Button size="sm" variant="outline" onClick={() => onOpenApprovals()}>
                  Bước 1: Duyệt nội dung
                </Button>
              )}
              {awaitingMediaCount > 0 && onOpenMediaStudio && (
                <Button size="sm" onClick={() => onOpenMediaStudio()}>
                  Bước 3: Tạo &amp; Duyệt ảnh ({awaitingMediaCount}) →
                </Button>
              )}
            </div>
          </CardContent>
        </Card>
      ) : (
        <div className="flex gap-2.5 overflow-x-auto pb-1">
          {eligibleQueue.map((item) => {
            const selected = item.job.job_id === activeJobId;
            const stMeta = getQueueItemStageMeta(item);
            const applied = stMeta.internalLinksApplied;
            return (
              <button
                key={item.job.job_id}
                type="button"
                onClick={() => {
                  setActiveJobId(item.job.job_id);
                  setLatestLinks(null);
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
                  <Badge variant={applied ? "success" : "warning"} className="text-[10px]">
                    {applied ? "Đã đi link" : "Chưa đi link"}
                  </Badge>
                </div>
                <p className="mt-2 truncate text-xs font-semibold">{item.seo_title}</p>
                <p
                  className={cn(
                    "mt-0.5 truncate text-[11px]",
                    selected ? "text-indigo-100" : "text-slate-500"
                  )}
                >
                  {item.job.project_slug} · {item.word_count} từ
                </p>
              </button>
            );
          })}
        </div>
      )}

      {detail && (
        <>
          <Module2WorkflowStepper
            status={detail.job.status}
            internalLinksApplied={Boolean(detail.job.metadata?.internal_links_applied)}
            mediaReadyCount={evaluateMediaAssetsReadiness(detail.payload?.media_assets).readyCount}
            mediaTotalCount={(detail.payload?.media_assets || []).length}
            mediaMissingAiCount={evaluateMediaAssetsReadiness(detail.payload?.media_assets).missingAiCount}
            mediaMinReady={evaluateMediaAssetsReadiness(detail.payload?.media_assets).hasMinimumMedia}
            qaScore={detail.job.last_qa_score}
            accent="blue"
            onStepClick={(step) => {
              if (step === 1 && onOpenApprovals) onOpenApprovals(detail.job.job_id);
              if (step === 3 && onOpenMediaStudio) onOpenMediaStudio(detail.job.job_id);
              if (step === 4 && onOpenAudit) onOpenAudit(detail.job.job_id);
            }}
          />

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <Card className="lg:col-span-5">
            <CardHeader>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <CardTitle className="text-base">{detail.payload?.metadata.seo_title || detail.job.slug}</CardTitle>
                  <CardDescription>{activeUrl}</CardDescription>
                </div>
                <Badge variant={detail.job.metadata?.internal_links_applied ? "success" : "outline"}>
                  {extractedLinks.length} links
                </Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <Button
                className="w-full"
                disabled={runLinksMutation.isPending}
                onClick={() => runLinksMutation.mutate(detail.job.job_id)}
              >
                {runLinksMutation.isPending ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Sparkles className="h-4 w-4" />
                )}
                {runLinksMutation.isPending
                  ? "Đang phân tích & chèn liên kết nội bộ..."
                  : detail.job.metadata?.internal_links_applied
                  ? "Chạy lại đi link nội bộ"
                  : "Chạy đi link nội bộ cho bài này"}
              </Button>

              <div className="space-y-2">
                <p className="text-[11px] text-slate-500">
                  Kiểm tra tự động về URL, anchor và vị trí. Bạn cần xem lại ý nghĩa của câu và trang đích; kết quả không xác nhận toàn bộ chất lượng SEO.
                </p>
                <p className="text-xs font-semibold text-slate-800">
                  Danh sách liên kết trong bài ({extractedLinks.length})
                </p>
                {extractedLinks.length === 0 ? (
                  <p className="rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                    Chưa có liên kết nào được chèn vào bài viết.
                  </p>
                ) : (
                  <div className="max-h-[420px] space-y-2 overflow-y-auto pr-1">
                    {extractedLinks.map((lnk, idx) => (
                      <div
                        key={`${lnk.href}-${idx}`}
                        className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-xs"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span className="font-semibold text-slate-900">
                            “{lnk.anchor_text || "(không có anchor)"}”
                          </span>
                          <Badge variant={lnk.valid && !lnk.in_heading ? "success" : "warning"}>
                            {lnk.in_heading ? "Trong heading" : lnk.valid ? "Đạt kiểm tra tự động" : "Cần xem lại"}
                          </Badge>
                        </div>
                        <a
                          href={lnk.href}
                          target="_blank"
                          rel="noreferrer"
                          className="mt-1 inline-flex max-w-full items-center gap-1 truncate text-[11px] text-blue-700 hover:underline"
                        >
                          <span className="truncate">{lnk.href}</span>
                          <ExternalLink className="h-3 w-3 shrink-0" />
                        </a>
                        {lnk.reason && (
                          <p className="mt-0.5 text-[10px] text-slate-500">{lnk.reason}</p>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </CardContent>
          </Card>

          <Card className="lg:col-span-7">
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="flex items-center gap-2 text-base">
                    <Network className="h-4 w-4 text-indigo-600" />
                    Sơ đồ cấu trúc liên kết nội bộ
                  </CardTitle>
                  <CardDescription>
                    Hiển thị vị trí bài viết trong Pillar, các liên kết thực tế đã chèn và cấu trúc toàn Topical Map / website.
                  </CardDescription>
                </div>
                <div className="flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-100/80 p-1">
                  {([
                    ["pillar", "Trong Pillar"],
                    ["topical-map", "Topical Map"],
                    ["site", "Toàn website"],
                  ] as const).map(([id, label]) => (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setGraphScope(id)}
                      className={cn(
                        "whitespace-nowrap rounded-lg px-2.5 py-1 text-xs font-medium transition",
                        graphScope === id
                          ? "bg-white text-indigo-700 shadow-xs"
                          : "text-slate-600 hover:text-slate-900"
                      )}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              {topicalMapQuery.isLoading ? (
                <p className="text-xs text-slate-500">Đang tải dữ liệu bản đồ liên kết...</p>
              ) : (
                <InternalLinkGraph
                  topicalMap={topicalMapQuery.data}
                  detail={detail}
                  extractedLinks={extractedLinks}
                  scope={graphScope}
                  onScopeChange={setGraphScope}
                />
              )}
              <div className="grid grid-cols-3 gap-3 text-center text-xs">
                <div className="rounded-lg border border-slate-200 bg-white p-2.5">
                  <p className="text-lg font-bold text-slate-900">{roadmapNodes.length}</p>
                  <p className="text-[11px] text-slate-500">Tổng node Roadmap</p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-white p-2.5">
                  <p className="text-lg font-bold text-blue-700">
                    {roadmapNodes.filter((n) => n.role === "PILLAR").length}
                  </p>
                  <p className="text-[11px] text-slate-500">Trang Pillar</p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-white p-2.5">
                  <p className="text-lg font-bold text-emerald-700">
                    {roadmapNodes.reduce(
                      (sum, n) => sum + (n.internal_links_out?.length || 0),
                      0
                    )}
                  </p>
                  <p className="text-[11px] text-slate-500">Liên kết kế hoạch</p>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>

          {/* Persistent Visual Article Preview at Internal Links stage */}
          <ArticleVisualPreview
            jobId={detail.job.job_id}
            detail={detail}
            title="Nội dung trực quan bài viết (kèm liên kết nội bộ)"
            heightClass="h-[560px]"
          />
        </>
      )}
    </div>
  );
}
