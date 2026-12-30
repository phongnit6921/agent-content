import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  Edit3,
  ExternalLink,
  Globe,
  Image as ImageIcon,
  Link2,
  Loader2,
  Lock,
  RefreshCcw,
  RefreshCw,
  Rocket,
  RotateCcw,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StageContextBar } from "@/components/knowledge/StageContextBar";
import { ArticleVisualPreview } from "@/components/articles/ArticleVisualPreview";
import { ArticleExportButtons } from "@/components/articles/ArticleExportButtons";
import { Module2WorkflowStepper } from "@/components/articles/Module2WorkflowStepper";
import {
  getPortalStatusBadgeMeta,
  TomecPortalPanel,
} from "@/components/articles/TomecPortalPanel";
import { ModuleResetDialog } from "@/components/projects/ModuleResetDialog";
import { api } from "@/lib/api";
import { diagnosticText } from "@/lib/labels";
import { cn, formatDateTime } from "@/lib/utils";
import { evaluateMediaAssetsReadiness, getJobRecordStageMeta } from "@/lib/workflow";
import type { OrchestratorJobRecord, TomecPortalJobMeta } from "@/types/api";

interface AuditPageProps {
  selectedProjectId: string | null;
  focusedJobId?: string | null;
  onClearFocusJob?: () => void;
  onOpenApprovals: (jobId: string) => void;
  onOpenInternalLinks?: (jobId: string) => void;
  onOpenMediaStudio?: (jobId: string) => void;
  onNavigateToWriting?: (jobId?: string) => void;
  onNavigateToSettings?: () => void;
}

type ReleaseFilter =
  | "completed"
  | "ready_action"
  | "wait_hanh"
  | "hanh_revise"
  | "boss_ok"
  | "pushed_web";

const VERDICT_META: Record<
  string,
  { label: string; variant: "success" | "warning" | "destructive" | "outline" }
> = {
  PASS: { label: "Đạt", variant: "success" },
  REVISE: { label: "Cần sửa", variant: "warning" },
  FAIL: { label: "Không đạt", variant: "destructive" },
};

function getJobPortalMeta(job: OrchestratorJobRecord): TomecPortalJobMeta | undefined {
  const raw = (job.metadata as Record<string, unknown> | undefined)?.tomec_portal;
  return raw && typeof raw === "object" ? (raw as TomecPortalJobMeta) : undefined;
}

function isArticleCompletedForRelease(job: OrchestratorJobRecord): boolean {
  const portalMeta = getJobPortalMeta(job);
  const linksApplied = Boolean(job.metadata?.internal_links_applied);
  if (job.status === "MEDIA_APPROVED" && linksApplied) return true;
  if (job.status === "CMS_DRAFT_PUSHED" || job.status === "DEPLOYED_MONITORING") return true;
  if (job.status === "APPROVED" || job.status === "PUSHING_CMS") return true;
  if (portalMeta?.code || portalMeta?.article_id) return true;
  return false;
}

export function AuditPage({
  selectedProjectId,
  focusedJobId,
  onClearFocusJob,
  onOpenApprovals,
  onOpenInternalLinks,
  onOpenMediaStudio,
  onNavigateToWriting,
  onNavigateToSettings,
}: AuditPageProps) {
  const qc = useQueryClient();
  const [filter, setFilter] = useState<ReleaseFilter>("completed");
  const [activeJobId, setActiveJobId] = useState<string | null>(focusedJobId || null);
  const [pinnedJobId, setPinnedJobId] = useState<string | null>(focusedJobId || null);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; msg: string } | null>(null);
  const [qaResetOpen, setQaResetOpen] = useState(false);

  const jobsQuery = useQuery({
    queryKey: ["jobs", selectedProjectId, "ALL"],
    queryFn: () => api.listJobs({ projectId: selectedProjectId, status: "ALL" }),
    refetchInterval: 6_000,
  });

  const allJobs: OrchestratorJobRecord[] = (jobsQuery.data?.jobs || []).filter(
    (j) =>
      !(
        j.status === "REJECTED" &&
        (j.metadata?.reset_action === "rewrite_from_scratch" ||
          j.metadata?.reset_action === "return_to_strategy")
      )
  );

  useEffect(() => {
    if (!focusedJobId) return;
    setActiveJobId(focusedJobId);
    setPinnedJobId(focusedJobId);
    setFilter("completed");
    onClearFocusJob?.();
  }, [focusedJobId, onClearFocusJob]);

  const completedJobs = allJobs.filter(isArticleCompletedForRelease);
  const pinnedIncompleteJob =
    pinnedJobId && filter === "completed"
      ? allJobs.find(
          (j) => j.job_id === pinnedJobId && !isArticleCompletedForRelease(j)
        )
      : undefined;

  const baseFilteredJobs = completedJobs.filter((j) => {
    const pm = getJobPortalMeta(j);
    const linksApplied = Boolean(j.metadata?.internal_links_applied);
    if (filter === "completed") return true;
    if (filter === "ready_action") {
      return j.status === "MEDIA_APPROVED" && linksApplied && !pm?.code && !pm?.article_id;
    }
    if (filter === "wait_hanh") {
      return pm?.portal_status === "WAIT_HANH" || pm?.portal_status === "WAIT_BOSS";
    }
    if (filter === "hanh_revise") {
      return pm?.portal_status === "WAIT_CONTENT_REVISE";
    }
    if (filter === "boss_ok") {
      return pm?.portal_status === "WAIT_SEO";
    }
    if (filter === "pushed_web") {
      return j.status === "CMS_DRAFT_PUSHED" || j.status === "DEPLOYED_MONITORING";
    }
    return true;
  });
  const filteredJobs = pinnedIncompleteJob
    ? [pinnedIncompleteJob, ...baseFilteredJobs]
    : baseFilteredJobs;

  useEffect(() => {
    if (filteredJobs.length === 0) {
      setActiveJobId(null);
      return;
    }
    if (!activeJobId || !filteredJobs.some((j) => j.job_id === activeJobId)) {
      const preferred =
        filteredJobs.find((j) => getJobPortalMeta(j)?.portal_status === "WAIT_CONTENT_REVISE") ||
        filteredJobs.find((j) => getJobPortalMeta(j)?.portal_status === "WAIT_SEO") ||
        filteredJobs.find(
          (j) =>
            j.status === "MEDIA_APPROVED" &&
            Boolean(j.metadata?.internal_links_applied) &&
            !getJobPortalMeta(j)?.code
        ) ||
        filteredJobs.find((j) => j.status === "MEDIA_APPROVED") ||
        filteredJobs[0];
      setActiveJobId(preferred.job_id);
    }
  }, [filteredJobs, activeJobId]);

  const detailQuery = useQuery({
    queryKey: ["approval-detail", activeJobId],
    queryFn: () => api.getApprovalDetail(activeJobId!),
    enabled: Boolean(activeJobId),
  });

  const activeDetail = detailQuery.data;
  const activePortalProjectId = activeDetail?.job.project_id || selectedProjectId;

  const tomecPortalConfigQuery = useQuery({
    queryKey: ["tomec-portal-config", activePortalProjectId],
    queryFn: () => api.getTomecPortalConfig(activePortalProjectId!),
    enabled: Boolean(activePortalProjectId),
    staleTime: 60_000,
    retry: false,
  });
  const tomecPortalConfig = tomecPortalConfigQuery.data;

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ["jobs"] });
    qc.invalidateQueries({ queryKey: ["approvals"] });
    if (activeJobId) {
      qc.invalidateQueries({ queryKey: ["approval-detail", activeJobId] });
      qc.invalidateQueries({ queryKey: ["job-detail", activeJobId] });
    }
  };

  const syncProjectPortalMutation = useMutation({
    mutationFn: () => api.syncProjectTomecPortal(activePortalProjectId!, { force: true }),
    onSuccess: (res) => {
      invalidateAll();
      const revCnt = res.counts?.WAIT_CONTENT_REVISE || 0;
      const seoCnt = res.counts?.WAIT_SEO || 0;
      setNotice({
        type: "ok",
        msg:
          res.synced_count === 0
            ? "Chưa có bài nào được đẩy sang Portal hanhtomec để đồng bộ."
            : `Đã đồng bộ ${res.synced_count} bài từ Portal Hạnh (${res.changed_count} bài cập nhật mới` +
              `${revCnt > 0 ? ` · ${revCnt} bài Hạnh trả sửa` : ""}` +
              `${seoCnt > 0 ? ` · ${seoCnt} bài Sếp đã duyệt OK` : ""}).`,
      });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: err.message }),
  });

  const runOptionalQaMutation = useMutation({
    mutationFn: (jobId: string) => api.runOptionalQa(jobId),
    onSuccess: (res) => {
      invalidateAll();
      setNotice({
        type: "ok",
        msg: res.qa_report.summary_for_human || "Đã chạy kiểm tra QA bằng code thành công.",
      });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: err.message }),
  });

  const pushCmsMutation = useMutation({
    mutationFn: (jobId: string) => api.approveJob(jobId, { mode: "draft" }),
    onSuccess: (res) => {
      invalidateAll();
      setNotice({
        type: "ok",
        msg: `Đã đẩy bài (nội dung + ảnh .webp + JSON-LD) lên WordPress ở trạng thái ${
          res.cms_status || "draft"
        } (Post #${res.cms_post_id || "?"})!`,
      });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: err.message }),
  });

  const verifyLiveMutation = useMutation({
    mutationFn: (jobId: string) => api.verifyLivePublication(jobId, true),
    onSuccess: (updatedJob) => {
      invalidateAll();
      const clId =
        typeof updatedJob.metadata?.changelog_entry_id === "string"
          ? updatedJob.metadata.changelog_entry_id
          : "OK";
      setNotice({
        type: "ok",
        msg: `Đã xác minh bài viết đã xuất bản (HTTP 200, không noindex) và kích hoạt Nhật ký thay đổi (${clId})!`,
      });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: err.message }),
  });

  const rerunMutation = useMutation({
    mutationFn: ({ jobId, mode }: { jobId: string; mode: "resume" | "repair" }) =>
      api.retryJob(jobId, true, mode),
    onSuccess: (job) => {
      invalidateAll();
      setNotice({
        type: "ok",
        msg: `Đã kích hoạt chạy lại bài viết (${job.job_id}).`,
      });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: err.message }),
  });

  const qaReport = activeDetail?.qa_report;
  const payload = activeDetail?.payload;
  const mediaAssets = payload?.media_assets || [];
  const mediaReadiness = evaluateMediaAssetsReadiness(mediaAssets);
  const localMediaCount = mediaAssets.filter((a) => Boolean(a.local_path)).length;
  const internalLinksApplied = Boolean(activeDetail?.job.metadata?.internal_links_applied);
  const hasPlaceholders = (activeDetail?.placeholders.length ?? 0) > 0;
  const activePortalMeta = activeDetail ? getJobPortalMeta(activeDetail.job) : undefined;
  const activeIsCompleted = activeDetail ? isArticleCompletedForRelease(activeDetail.job) : false;
  const activeStageMeta = activeDetail ? getJobRecordStageMeta(activeDetail.job) : null;

  const counts = {
    completed: completedJobs.length,
    ready_action: allJobs.filter(
      (j) =>
        j.status === "MEDIA_APPROVED" &&
        Boolean(j.metadata?.internal_links_applied) &&
        !getJobPortalMeta(j)?.code &&
        !getJobPortalMeta(j)?.article_id
    ).length,
    wait_hanh: allJobs.filter((j) => {
      const s = getJobPortalMeta(j)?.portal_status;
      return s === "WAIT_HANH" || s === "WAIT_BOSS";
    }).length,
    hanh_revise: allJobs.filter(
      (j) => getJobPortalMeta(j)?.portal_status === "WAIT_CONTENT_REVISE"
    ).length,
    boss_ok: allJobs.filter((j) => getJobPortalMeta(j)?.portal_status === "WAIT_SEO").length,
    pushed_web: completedJobs.filter(
      (j) => j.status === "CMS_DRAFT_PUSHED" || j.status === "DEPLOYED_MONITORING"
    ).length,
  };

  const showPortalFilters =
    Boolean(tomecPortalConfig?.enabled) ||
    counts.wait_hanh > 0 ||
    counts.hanh_revise > 0 ||
    counts.boss_ok > 0;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-bold tracking-tight text-slate-900">
            <Rocket className="h-5 w-5 text-emerald-600" />
            4. Hoàn thiện &amp; Xuất bản
          </h1>
          <p className="text-xs text-slate-500">
            Tập trung các bài đã hoàn thiện đủ <strong>nội dung</strong>, <strong>liên kết nội bộ</strong> và <strong>ảnh</strong>. Tại đây anh có thể kiểm tra QA bằng code (tùy chọn), <strong>đưa cho Hạnh duyệt</strong> hoặc <strong>đẩy thẳng lên WordPress</strong>.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {tomecPortalConfig?.enabled && activePortalProjectId && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="border-amber-300 bg-amber-50 text-amber-900 hover:bg-amber-100"
              disabled={syncProjectPortalMutation.isPending}
              onClick={() => syncProjectPortalMutation.mutate()}
            >
              <RefreshCcw
                className={cn(
                  "h-3.5 w-3.5",
                  syncProjectPortalMutation.isPending && "animate-spin"
                )}
              />
              Đồng bộ Hạnh
            </Button>
          )}
          {selectedProjectId && (
            <Button
              variant="outline"
              size="sm"
              className="border-rose-200 text-rose-700 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-800"
              onClick={() => setQaResetOpen(true)}
              title="Xóa sạch toàn bộ báo cáo QA và đặt lại điểm chấm trên các bài viết của dự án"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Xóa dữ liệu QA
            </Button>
          )}
          {onNavigateToSettings && (
            <Button variant="outline" size="sm" onClick={onNavigateToSettings}>
              <Bot className="h-4 w-4" />
              Cài đặt AI
            </Button>
          )}
        </div>
      </div>

      <StageContextBar
        projectId={activeDetail?.job.project_id || selectedProjectId}
        moduleId="module_4"
        stages={[19]}
        stageLabel="Module 2 · 4. Hoàn thiện & Xuất bản (QA · Hạnh · WordPress)"
        onNavigateToSettings={onNavigateToSettings}
      />

      {notice && (
        <div
          className={cn(
            "rounded-xl border px-3.5 py-2.5 text-xs",
            notice.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-700"
          )}
        >
          {notice.msg}
        </div>
      )}

      {/* Filter Pills */}
      <div className="flex flex-wrap gap-1.5">
        {(
          [
            { id: "completed", label: `Đã hoàn thiện (${counts.completed})` },
            { id: "ready_action", label: `Chưa đẩy Web / Hạnh (${counts.ready_action})` },
            ...(showPortalFilters
              ? [
                  { id: "wait_hanh" as ReleaseFilter, label: `👀 Chờ Hạnh / Sếp (${counts.wait_hanh})` },
                  { id: "hanh_revise" as ReleaseFilter, label: `🔁 Hạnh trả sửa (${counts.hanh_revise})` },
                  { id: "boss_ok" as ReleaseFilter, label: `🚀 Sếp OK (${counts.boss_ok})` },
                ]
              : []),
            { id: "pushed_web", label: `Đã đẩy Web (${counts.pushed_web})` },
          ] as { id: ReleaseFilter; label: string }[]
        ).map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => setFilter(item.id)}
            className={cn(
              "whitespace-nowrap rounded-full border px-3 py-1 text-xs font-medium transition",
              filter === item.id
                ? "border-indigo-600 bg-indigo-600 text-white shadow-2xs"
                : item.id === "hanh_revise" && counts.hanh_revise > 0
                ? "border-rose-300 bg-rose-50 text-rose-800 hover:bg-rose-100"
                : item.id === "boss_ok" && counts.boss_ok > 0
                ? "border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100"
                : "border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50"
            )}
          >
            {item.label}
          </button>
        ))}
      </div>

      {/* Workflow Stepper for Active Article */}
      {activeDetail && (
        <Module2WorkflowStepper
          status={activeDetail.job.status}
          internalLinksApplied={internalLinksApplied}
          mediaReadyCount={mediaReadiness.readyCount}
          mediaTotalCount={mediaAssets.length}
          mediaMissingAiCount={mediaReadiness.missingAiCount}
          mediaMinReady={mediaReadiness.hasMinimumMedia}
          qaScore={activeDetail.job.last_qa_score}
          accent="blue"
          onStepClick={(step) => {
            if (step === 1) onOpenApprovals(activeDetail.job.job_id);
            if (step === 2 && onOpenInternalLinks) onOpenInternalLinks(activeDetail.job.job_id);
            if (step === 3 && onOpenMediaStudio) onOpenMediaStudio(activeDetail.job.job_id);
          }}
        />
      )}

      {/* Main Split View */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Left: Completed Articles Queue */}
        <Card className="lg:col-span-4">
          <CardHeader className="pb-3">
            <CardTitle className="text-base">
              Danh sách bài viết ({filteredJobs.length})
            </CardTitle>
            <CardDescription>
              Các bài đã xong chữ, link nội bộ và ảnh — sẵn sàng QA, gửi Hạnh duyệt hoặc đẩy Web.
            </CardDescription>
          </CardHeader>
          <CardContent className="max-h-[75vh] space-y-2.5 overflow-y-auto">
            {filteredJobs.length === 0 ? (
              <div className="space-y-2 py-10 text-center text-xs text-slate-500">
                <p>Chưa có bài viết nào trong mục này.</p>
                <p className="text-[11px] text-slate-400">
                  Hoàn tất duyệt chữ (Bước 1), chèn link (Bước 2) và duyệt ảnh (Bước 3) để bài xuất hiện tại đây.
                </p>
              </div>
            ) : (
              filteredJobs.map((job) => {
                const selected = activeJobId === job.job_id;
                const statusMeta = getJobRecordStageMeta(job);
                const vMeta = job.last_qa_verdict ? VERDICT_META[job.last_qa_verdict] : null;
                const pm = getJobPortalMeta(job);
                const portalBadge = pm?.portal_status
                  ? getPortalStatusBadgeMeta(pm.portal_status)
                  : null;
                return (
                  <button
                    key={job.job_id}
                    type="button"
                    onClick={() => {
                      setActiveJobId(job.job_id);
                      setNotice(null);
                    }}
                    className={cn(
                      "w-full rounded-xl border p-3 text-left transition",
                      selected
                        ? "border-indigo-600 bg-indigo-50/50 shadow-xs ring-1 ring-indigo-500/30"
                        : "border-slate-200 bg-white hover:bg-slate-50"
                    )}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="break-words text-sm font-semibold text-slate-900">
                          {String(job.metadata.main_keyword || job.slug.replace(/-/g, " "))}
                        </p>
                        <p className="mt-0.5 truncate text-[11px] text-slate-500">
                          {job.project_slug} · {formatDateTime(job.updated_at)}
                        </p>
                      </div>
                      {vMeta && (
                        <Badge variant={vMeta.variant} className="shrink-0 text-[10px]">
                          QA: {vMeta.label}
                        </Badge>
                      )}
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10.5px]">
                      <span
                        className={cn(
                          "rounded-full border px-2 py-0.5 font-medium",
                          statusMeta.color
                        )}
                      >
                        {statusMeta.label}
                      </span>
                      {portalBadge && (
                        <span
                          className={cn(
                            "rounded-full border px-2 py-0.5 font-semibold",
                            portalBadge.className
                          )}
                        >
                          {pm?.code ? `[${pm.code}] ` : ""}
                          {portalBadge.label}
                        </span>
                      )}
                    </div>
                  </button>
                );
              })
            )}
          </CardContent>
        </Card>

        {/* Right: Release Hub (Push Web, Push Hanh, Optional Code QA) */}
        <div className="space-y-4 lg:col-span-8">
          <Card>
            <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4">
              <div className="min-w-0 flex-1">
                <CardTitle className="text-base">
                  {activeDetail
                    ? payload?.metadata.seo_title ||
                      String(activeDetail.job.metadata.main_keyword || activeDetail.job.slug)
                    : "Chọn một bài viết hoàn thiện"}
                </CardTitle>
                <CardDescription className="truncate">
                  {activeDetail
                    ? `${activeDetail.job.target_url} · Mã: ${activeDetail.job.job_id}`
                    : "Chọn bài ở cột trái để kiểm tra QA, gửi Hạnh duyệt hoặc đẩy lên WordPress."}
                </CardDescription>
              </div>
              {activeDetail && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <ArticleExportButtons
                    jobId={activeDetail.job.job_id}
                    hasContent={Boolean(payload?.html_content || payload?.markdown_content)}
                    imageCount={localMediaCount}
                    compact
                    onError={(msg) => setNotice({ type: "err", msg })}
                  />
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => onOpenApprovals(activeDetail.job.job_id)}
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                    Bước 1 (Chữ)
                  </Button>
                  {onOpenMediaStudio && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => onOpenMediaStudio(activeDetail.job.job_id)}
                    >
                      <ImageIcon className="h-3.5 w-3.5" />
                      Bước 3 (Ảnh)
                    </Button>
                  )}
                </div>
              )}
            </CardHeader>

            <CardContent className="space-y-5 pt-4">
              {!activeJobId ? (
                <p className="py-16 text-center text-xs text-slate-500">
                  Chưa chọn bài viết nào.
                </p>
              ) : detailQuery.isLoading ? (
                <div className="flex items-center justify-center gap-2 py-16 text-xs text-slate-500">
                  <RefreshCw className="h-4 w-4 animate-spin" />
                  Đang tải chi tiết bài viết...
                </div>
              ) : !activeDetail ? (
                <p className="py-12 text-center text-xs text-slate-500">
                  Không tải được chi tiết bài viết.
                </p>
              ) : (
                <>
                  {/* SECTION 1: Release & Review Actions */}
                  {!activeIsCompleted ? (
                    <div className="space-y-3 rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-950">
                      <div className="flex items-start gap-2.5">
                        <Lock className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                        <div className="space-y-1">
                          <p className="font-semibold text-amber-900">
                            Bài viết chưa hoàn thiện Bước 1–3 ({activeStageMeta?.label || activeDetail.job.status})
                          </p>
                          <p className="text-[11px] leading-relaxed text-amber-800">
                            Chỉ các bài đã <strong>duyệt nội dung (Bước 1)</strong>, <strong>chèn liên kết nội bộ (Bước 2)</strong> và <strong>duyệt ảnh (Bước 3)</strong> mới có thể đưa cho Hạnh duyệt hoặc đẩy lên WordPress.
                          </p>
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2 pt-1">
                        {activeDetail.job.status === "AWAITING_APPROVAL" ||
                        activeDetail.job.status === "FAILED_NEEDS_HUMAN" ? (
                          <Button
                            size="sm"
                            onClick={() => onOpenApprovals(activeDetail.job.job_id)}
                          >
                            Mở Bước 1: Duyệt nội dung
                            <ArrowRight className="h-3.5 w-3.5" />
                          </Button>
                        ) : !internalLinksApplied && onOpenInternalLinks ? (
                          <Button
                            size="sm"
                            onClick={() => onOpenInternalLinks(activeDetail.job.job_id)}
                          >
                            <Link2 className="h-3.5 w-3.5" />
                            Mở Bước 2: Liên kết nội bộ
                            <ArrowRight className="h-3.5 w-3.5" />
                          </Button>
                        ) : onOpenMediaStudio ? (
                          <Button
                            size="sm"
                            onClick={() => onOpenMediaStudio(activeDetail.job.job_id)}
                          >
                            <ImageIcon className="h-3.5 w-3.5" />
                            Mở Bước 3: Tạo &amp; Duyệt ảnh
                            <ArrowRight className="h-3.5 w-3.5" />
                          </Button>
                        ) : null}
                        {onNavigateToWriting && (
                          <Button
                            size="sm"
                            variant="outline"
                            className="bg-white"
                            onClick={() => onNavigateToWriting(activeDetail.job.job_id)}
                          >
                            Xem tiến độ viết
                          </Button>
                        )}
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {hasPlaceholders && (
                        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                          <strong>Đang khóa xuất bản:</strong> Bài còn{" "}
                          <strong>{activeDetail.placeholders.length}</strong> vị trí{" "}
                          <code>[CẦN BỔ SUNG]</code>. Hãy quay lại Bước 1 để điền số liệu thật trước khi gửi Hạnh hoặc đẩy Web.
                        </div>
                      )}

                      <div
                        className={cn(
                          "grid grid-cols-1 gap-4",
                          tomecPortalConfig?.enabled ? "xl:grid-cols-2" : ""
                        )}
                      >
                        {/* Pathway 1: Push to Hạnh (Portal) */}
                        {tomecPortalConfig?.enabled && (
                          <TomecPortalPanel
                            jobId={activeDetail.job.job_id}
                            jobStatus={activeDetail.job.status}
                            internalLinksApplied={internalLinksApplied}
                            hasPlaceholders={hasPlaceholders}
                            hasReadyImages={mediaReadiness.readyCount > 0}
                            portalConfig={tomecPortalConfig}
                            portalMeta={activePortalMeta}
                            onNotice={(n) => setNotice(n)}
                            onSwitchToEditor={() => onOpenApprovals(activeDetail.job.job_id)}
                            onOpenMediaStudio={(jid) => onOpenMediaStudio?.(jid)}
                          />
                        )}

                        {/* Pathway 2: Push directly to WordPress */}
                        <div className="flex flex-col justify-between space-y-3 rounded-xl border border-emerald-200 bg-emerald-50/60 p-3.5 text-xs text-emerald-950">
                          <div className="space-y-2">
                            <div className="flex items-center justify-between gap-2">
                              <p className="flex items-center gap-1.5 font-semibold text-emerald-950">
                                <Globe className="h-4 w-4 text-emerald-600" />
                                Đẩy lên WordPress (Web)
                              </p>
                              <Badge
                                variant={
                                  activeDetail.job.status === "DEPLOYED_MONITORING" ||
                                  activeDetail.job.status === "CMS_DRAFT_PUSHED"
                                    ? "success"
                                    : "info"
                                }
                              >
                                {activeDetail.job.status === "DEPLOYED_MONITORING"
                                  ? "Đã xuất bản"
                                  : activeDetail.job.status === "CMS_DRAFT_PUSHED"
                                  ? `WP Draft #${activeDetail.job.cms_post_id || "?"}`
                                  : `${mediaReadiness.readyCount}/${mediaAssets.length} ảnh sẵn sàng`}
                              </Badge>
                            </div>

                            {activeDetail.job.status === "MEDIA_APPROVED" ? (
                              <p className="text-[11px] leading-relaxed text-emerald-800">
                                Bài viết đã hoàn thiện đầy đủ chữ, liên kết nội bộ và{" "}
                                <strong>{mediaReadiness.readyCount} ảnh .webp</strong>. Hệ thống sẽ tự tải ảnh lên WordPress Media, gắn JSON-LD và lưu ở trạng thái <strong>Bản nháp an toàn</strong>.
                              </p>
                            ) : activeDetail.job.status === "CMS_DRAFT_PUSHED" ? (
                              <div className="space-y-1.5 text-[11px] text-teal-900">
                                <p>
                                  Bài đã đẩy lên WordPress Bản nháp (Post #{activeDetail.job.cms_post_id || "?"}). Sau khi bấm Publish trên WordPress, bấm nút bên dưới để xác nhận và kích hoạt theo dõi SEO.
                                </p>
                                {activeDetail.job.cms_edit_url && (
                                  <a
                                    href={activeDetail.job.cms_edit_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1 font-semibold text-teal-700 underline hover:text-teal-950"
                                  >
                                    Mở trình sửa bài trên WordPress Admin{" "}
                                    <ExternalLink className="h-3 w-3" />
                                  </a>
                                )}
                              </div>
                            ) : activeDetail.job.status === "DEPLOYED_MONITORING" ? (
                              <div className="space-y-1.5 text-[11px] text-emerald-900">
                                <p className="flex items-center gap-1.5 font-medium">
                                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                                  Bài đã xuất bản live và đang được theo dõi hiệu quả SEO ở Module 3.
                                </p>
                                {activeDetail.job.target_url && (
                                  <a
                                    href={activeDetail.job.target_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1 font-semibold text-emerald-700 underline"
                                  >
                                    {activeDetail.job.target_url}{" "}
                                    <ExternalLink className="h-3 w-3" />
                                  </a>
                                )}
                              </div>
                            ) : (
                              <p className="text-[11px] text-amber-900">
                                Bài đang mở lại để chỉnh sửa ({activeStageMeta?.label}). Sau khi sửa và duyệt lại ở Bước 1/3, nút đẩy lên WordPress sẽ tự mở lại tại đây.
                              </p>
                            )}
                          </div>

                          <div className="space-y-2 pt-1">
                            {activeDetail.job.status === "MEDIA_APPROVED" && (
                              <Button
                                variant="success"
                                size="md"
                                className="w-full"
                                disabled={
                                  !internalLinksApplied ||
                                  hasPlaceholders ||
                                  pushCmsMutation.isPending
                                }
                                onClick={() => pushCmsMutation.mutate(activeDetail.job.job_id)}
                              >
                                {pushCmsMutation.isPending ? (
                                  <Loader2 className="h-4 w-4 animate-spin" />
                                ) : (
                                  <Globe className="h-4 w-4" />
                                )}
                                {pushCmsMutation.isPending
                                  ? "Đang đẩy bài & ảnh lên WordPress..."
                                  : !internalLinksApplied
                                  ? "Khóa — Chưa chèn liên kết nội bộ"
                                  : "Đẩy lên WordPress (Bản nháp)"}
                              </Button>
                            )}

                            {activeDetail.job.status === "CMS_DRAFT_PUSHED" && (
                              <Button
                                variant="success"
                                size="md"
                                className="h-auto min-h-10 w-full whitespace-normal py-2 text-center text-xs leading-snug"
                                disabled={verifyLiveMutation.isPending}
                                onClick={() => verifyLiveMutation.mutate(activeDetail.job.job_id)}
                              >
                                {verifyLiveMutation.isPending ? (
                                  <Loader2 className="h-4 w-4 shrink-0 animate-spin" />
                                ) : (
                                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                                )}
                                <span>
                                  {verifyLiveMutation.isPending
                                    ? "Đang kiểm tra trang đã xuất bản..."
                                    : "Xác nhận đã xuất bản & Theo dõi SEO"}
                                </span>
                              </Button>
                            )}
                          </div>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* SECTION 2: Optional Code QA Check */}
                  <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                          <ClipboardCheck className="h-4 w-4 text-emerald-600" />
                          Kiểm tra QA bằng code (Tùy chọn)
                        </p>
                        <p className="text-[11px] text-slate-500">
                          Chạy kiểm tra kỹ thuật nhanh không tốn token AI trước khi đẩy Web hoặc gửi Hạnh duyệt.
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        {["MEDIA_APPROVED", "AWAITING_MEDIA", "AWAITING_APPROVAL", "CMS_DRAFT_PUSHED"].includes(
                          activeDetail.job.status
                        ) && (
                          <Button
                            size="sm"
                            variant="outline"
                            className="bg-white"
                            disabled={runOptionalQaMutation.isPending}
                            onClick={() => runOptionalQaMutation.mutate(activeDetail.job.job_id)}
                          >
                            <ClipboardCheck className="h-3.5 w-3.5" />
                            {runOptionalQaMutation.isPending
                              ? "Đang kiểm tra..."
                              : qaReport
                              ? "Kiểm tra lại bằng code"
                              : "Chạy kiểm tra bằng code"}
                          </Button>
                        )}
                        {(activeDetail.job.status === "FAILED_NEEDS_HUMAN" ||
                          activeDetail.job.status === "QUEUED") && (
                          <Button
                            size="sm"
                            variant="default"
                            disabled={rerunMutation.isPending}
                            onClick={() =>
                              rerunMutation.mutate({
                                jobId: activeDetail.job.job_id,
                                mode: "resume",
                              })
                            }
                          >
                            <RotateCcw className="h-3.5 w-3.5" />
                            Chạy lại bản đã lưu
                          </Button>
                        )}
                      </div>
                    </div>

                    {!qaReport ? (
                      <div className="space-y-2 rounded-lg border border-dashed border-slate-200 bg-white px-4 py-4 text-center">
                        <p className="text-xs text-slate-600">
                          Bài viết này chưa chạy lại QA bằng code (không bắt buộc — anh vẫn có thể gửi Hạnh duyệt hoặc đẩy Web ngay).
                        </p>
                        {activeDetail.job.error_message && (
                          <p className="mx-auto max-w-xl rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                            {diagnosticText(activeDetail.job.error_message)}
                          </p>
                        )}
                      </div>
                    ) : (
                      <div className="space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white p-3 text-xs">
                          <div>
                            <strong className="text-slate-900">
                              Kết quả kỹ thuật:{" "}
                              <span
                                className={
                                  qaReport.deterministic_passed
                                    ? "text-emerald-700"
                                    : "text-amber-700"
                                }
                              >
                                {qaReport.deterministic_passed ? "Đạt" : "Có mục cần lưu ý"}
                              </span>
                            </strong>
                            {qaReport.review_method !== "code" && (
                              <p className="mt-0.5 text-[11px] text-amber-800">
                                Báo cáo cũ — bấm “Kiểm tra lại bằng code” để cập nhật theo bản bài mới nhất.
                              </p>
                            )}
                          </div>
                          <Badge
                            variant={qaReport.deterministic_passed ? "success" : "warning"}
                          >
                            {qaReport.hard_errors.length} lỗi cứng · {qaReport.soft_warnings.length} cảnh báo nhẹ
                          </Badge>
                        </div>

                        {qaReport.summary_for_human && (
                          <div className="rounded-xl border border-blue-100 bg-blue-50/60 px-3.5 py-2.5 text-xs leading-relaxed text-slate-800">
                            <p className="mb-1 font-semibold text-blue-900">Nhận xét tổng quan:</p>
                            {diagnosticText(qaReport.summary_for_human)}
                          </div>
                        )}

                        {qaReport.hard_errors.length > 0 && (
                          <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-3">
                            <p className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-rose-900">
                              <ShieldAlert className="h-4 w-4 text-rose-600" />
                              Lỗi cần chú ý ({qaReport.hard_errors.length})
                            </p>
                            <ul className="list-disc space-y-1 pl-5 text-xs text-rose-800">
                              {qaReport.hard_errors.map((err, i) => (
                                <li key={i}>{diagnosticText(err)}</li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {qaReport.hallucination_flags.length > 0 && (
                          <div className="rounded-xl border border-rose-200 bg-rose-50/50 p-3">
                            <p className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-rose-900">
                              <AlertTriangle className="h-4 w-4 text-rose-600" />
                              Cảnh báo thông tin nghi bịa đặt ({qaReport.hallucination_flags.length})
                            </p>
                            <ul className="space-y-1.5 text-xs text-rose-800">
                              {qaReport.hallucination_flags.map((h, i) => (
                                <li key={i} className="rounded bg-white/80 px-2.5 py-1.5">
                                  <strong>{String(h.claim_in_article || "")}</strong>
                                  {h.issue ? ` — ${String(h.issue)}` : ""}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {qaReport.actionable_revision_notes.length > 0 && (
                          <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-3">
                            <p className="mb-1.5 text-xs font-semibold text-amber-900">
                              Gợi ý chỉnh sửa ({qaReport.actionable_revision_notes.length})
                            </p>
                            <ul className="list-disc space-y-1 pl-5 text-xs text-amber-950">
                              {qaReport.actionable_revision_notes.map((n, i) => (
                                <li key={i}>{diagnosticText(n)}</li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {qaReport.soft_warnings.length > 0 && (
                          <details className="rounded-xl border border-slate-200 bg-white p-3">
                            <summary className="cursor-pointer text-xs font-semibold text-slate-800">
                              Cảnh báo nhẹ ({qaReport.soft_warnings.length})
                            </summary>
                            <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-slate-700">
                              {qaReport.soft_warnings.map((w, i) => (
                                <li key={i}>{diagnosticText(w)}</li>
                              ))}
                            </ul>
                          </details>
                        )}
                      </div>
                    )}
                  </div>
                </>
              )}
            </CardContent>
          </Card>

          {/* Persistent Visual Article Preview */}
          <ArticleVisualPreview
            jobId={activeJobId}
            title="Xem trước bài viết hoàn chỉnh (chữ + link + ảnh)"
            heightClass="h-[580px]"
          />
        </div>
      </div>

      <ModuleResetDialog
        open={qaResetOpen}
        onClose={() => setQaResetOpen(false)}
        projectId={selectedProjectId}
        moduleId="qa"
        onResetSuccess={(res) => setNotice({ type: "ok", msg: res.message })}
      />
    </div>
  );
}
