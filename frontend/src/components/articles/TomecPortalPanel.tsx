import React, { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Edit3,
  ExternalLink,
  FileText,
  FolderOpen,
  Image as ImageIcon,
  Loader2,
  RefreshCcw,
  Send,
  Sparkles,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { cn, formatDateTime } from "@/lib/utils";
import type { TomecPortalConfig, TomecPortalJobMeta } from "@/types/api";

export function getPortalStatusBadgeMeta(status?: string): {
  label: string;
  className: string;
} {
  switch (status) {
    case "WAIT_HANH":
      return {
        label: "👀 Chờ Hạnh duyệt",
        className: "border-amber-300 bg-amber-50 text-amber-900",
      };
    case "WAIT_BOSS":
      return {
        label: "👔 Đã gửi Sếp đọc",
        className: "border-indigo-300 bg-indigo-50 text-indigo-900",
      };
    case "WAIT_CONTENT_REVISE":
      return {
        label: "🔁 Hạnh trả sửa",
        className: "border-rose-300 bg-rose-100 text-rose-900",
      };
    case "WAIT_SEO":
      return {
        label: "🚀 Sếp OK — Chờ đăng web",
        className: "border-emerald-300 bg-emerald-100 text-emerald-900",
      };
    case "PUBLISHED":
      return {
        label: "✅ Đã đăng web",
        className: "border-teal-300 bg-teal-50 text-teal-900",
      };
    case "CANCELLED":
      return {
        label: "⛔ Đã hủy / Bỏ",
        className: "border-slate-300 bg-slate-100 text-slate-700",
      };
    default:
      return {
        label: status || "Chưa gửi Portal",
        className: "border-slate-200 bg-slate-50 text-slate-600",
      };
  }
}

export function getHanhFixTypeLabel(fixType?: string): string {
  if (fixType === "image") return "🖼️ Yêu cầu sửa ảnh";
  if (fixType === "both") return "⚠️ Yêu cầu sửa cả nội dung + ảnh";
  if (fixType === "content") return "✏️ Yêu cầu sửa nội dung";
  return "🔁 Yêu cầu chỉnh sửa";
}

interface HanhFeedbackBannerProps {
  portal: TomecPortalJobMeta | undefined;
  context?: "editor" | "media";
}

export function HanhFeedbackBanner({ portal, context = "editor" }: HanhFeedbackBannerProps) {
  if (!portal || portal.portal_status !== "WAIT_CONTENT_REVISE") return null;
  const hasNote = Boolean(portal.hanh_feedback || portal.design_note);
  if (!hasNote) return null;

  return (
    <div className="rounded-xl border border-rose-300 bg-rose-50/90 p-3 text-xs text-rose-950">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-rose-900">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-600" />
          <span>
            {portal.code ? `[${portal.code}] ` : ""}
            {getHanhFixTypeLabel(portal.hanh_fix_type)} · Phản hồi từ Hạnh (Lần{" "}
            {portal.revision_count || 1})
          </span>
        </div>
        <span className="text-[11px] text-rose-700">
          {context === "media"
            ? "Sửa xong ảnh → Duyệt ảnh → Vào '4. Hoàn thiện & Xuất bản' bấm 'Gửi lại Hạnh duyệt'"
            : "Sửa xong bài → Duyệt lại nội dung → Vào '4. Hoàn thiện & Xuất bản' bấm 'Gửi lại Hạnh duyệt'"}
        </span>
      </div>
      {portal.hanh_feedback && (
        <p className="mt-1.5 whitespace-pre-wrap rounded-lg border border-rose-200 bg-white/85 px-2.5 py-2 text-xs text-slate-800">
          {portal.hanh_feedback}
        </p>
      )}
      {portal.design_note && portal.design_note !== portal.hanh_feedback && (
        <p className="mt-1.5 whitespace-pre-wrap rounded-lg border border-violet-200 bg-violet-50/80 px-2.5 py-2 text-xs text-violet-950">
          <strong>🎨 Yêu cầu sửa ảnh:</strong> {portal.design_note}
        </p>
      )}
    </div>
  );
}

interface TomecPortalPanelProps {
  jobId: string;
  jobStatus: string;
  internalLinksApplied: boolean;
  hasPlaceholders: boolean;
  hasReadyImages: boolean;
  portalConfig: TomecPortalConfig;
  portalMeta?: TomecPortalJobMeta;
  onNotice?: (notice: { type: "ok" | "err"; msg: string }) => void;
  onSwitchToEditor?: () => void;
  onOpenMediaStudio?: (jobId: string) => void;
}

export function TomecPortalPanel({
  jobId,
  jobStatus,
  internalLinksApplied,
  hasPlaceholders,
  hasReadyImages,
  portalConfig,
  portalMeta,
  onNotice,
  onSwitchToEditor,
  onOpenMediaStudio,
}: TomecPortalPanelProps) {
  const qc = useQueryClient();
  const [pushNote, setPushNote] = useState("");
  const [extraReviseNotes, setExtraReviseNotes] = useState("");

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["approvals"] });
    qc.invalidateQueries({ queryKey: ["approval-detail", jobId] });
    qc.invalidateQueries({ queryKey: ["job-detail", jobId] });
    qc.invalidateQueries({ queryKey: ["jobs"] });
  };

  const pushMutation = useMutation({
    mutationFn: () =>
      api.pushJobToTomecPortal(jobId, {
        note: pushNote.trim() || undefined,
      }),
    onSuccess: (res) => {
      setPushNote("");
      invalidate();
      onNotice?.({
        type: "ok",
        msg: res.resubmitted
          ? `Đã cập nhật bài ${res.portal.code} và gửi lại Hạnh duyệt (Vòng ${res.portal.review_round || 2}) trên hanhtomec.truongdx.id.vn!`
          : `Đã sinh mã ${res.portal.code}, upload Google Docs + PDF + Ảnh lên Drive và đẩy sang Hạnh duyệt thành công!`,
      });
    },
    onError: (err: Error) => onNotice?.({ type: "err", msg: err.message }),
  });

  const syncMutation = useMutation({
    mutationFn: () => api.syncJobTomecPortal(jobId, true),
    onSuccess: (res) => {
      invalidate();
      const first = res.items?.[0]?.portal;
      onNotice?.({
        type: "ok",
        msg: first
          ? `Đã đồng bộ ${first.code || "bài"}: ${getPortalStatusBadgeMeta(first.portal_status).label}`
          : "Đã đồng bộ trạng thái mới nhất từ Portal TOMEC.",
      });
    },
    onError: (err: Error) => onNotice?.({ type: "err", msg: err.message }),
  });

  const handleFeedbackMutation = useMutation({
    mutationFn: (action: "ai_revise" | "manual_edit" | "fix_image") =>
      api.handleHanhFeedback(jobId, {
        action,
        extra_notes: extraReviseNotes.trim(),
      }),
    onSuccess: (res) => {
      setExtraReviseNotes("");
      invalidate();
      if (res.action === "ai_revise") {
        onNotice?.({
          type: "ok",
          msg: "Đã mở lại bài và gửi ghi chú của Hạnh cho AI sửa tự động (exact patches). Kiểm tra lại khi chạy xong rồi gửi lại Hạnh!",
        });
      } else if (res.action === "manual_edit") {
        onNotice?.({
          type: "ok",
          msg: "Đã mở lại trình soạn thảo nội dung kèm ghi chú của Hạnh. Anh chỉnh xong bấm Lưu → Duyệt nội dung → Gửi lại Hạnh.",
        });
        onSwitchToEditor?.();
      } else if (res.action === "fix_image") {
        onNotice?.({
          type: "ok",
          msg: "Đã mở khóa Xưởng ảnh để sửa ảnh theo góp ý của Hạnh.",
        });
        onOpenMediaStudio?.(jobId);
      }
    },
    onError: (err: Error) => onNotice?.({ type: "err", msg: err.message }),
  });

  const isPushed = Boolean(portalMeta?.article_id || portalMeta?.code);
  const canPushStage = jobStatus === "MEDIA_APPROVED" || jobStatus === "CMS_DRAFT_PUSHED";
  const driveConnected = Boolean(portalConfig.google_drive?.connected);
  const tokenConfigured = Boolean(portalConfig.has_agent_token);
  const canPushNow =
    canPushStage &&
    internalLinksApplied &&
    !hasPlaceholders &&
    hasReadyImages &&
    driveConnected &&
    tokenConfigured;

  const statusMeta = getPortalStatusBadgeMeta(portalMeta?.portal_status);
  const isReviseRequested = portalMeta?.portal_status === "WAIT_CONTENT_REVISE";
  const isBossApproved = portalMeta?.portal_status === "WAIT_SEO";
  const isPublished = portalMeta?.portal_status === "PUBLISHED";
  const nextRound = isPushed ? (portalMeta?.review_round || 1) + 1 : 1;

  return (
    <div className="space-y-3 rounded-xl border border-amber-200 bg-amber-50/60 p-3 text-xs text-amber-950">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-amber-950">
          <Send className="h-3.5 w-3.5 text-amber-700" />
          <span>Portal Hạnh duyệt (hanhtomec)</span>
        </div>
        <div className="flex items-center gap-1.5">
          {portalMeta?.code && (
            <span className="rounded-md border border-amber-300 bg-white px-2 py-0.5 font-mono text-[11px] font-bold text-amber-950">
              {portalMeta.code}
            </span>
          )}
          {isPushed && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="h-6 bg-white px-2 text-[11px]"
              disabled={syncMutation.isPending}
              onClick={() => syncMutation.mutate()}
            >
              <RefreshCcw
                className={cn("h-3 w-3", syncMutation.isPending && "animate-spin")}
              />
              Đồng bộ
            </Button>
          )}
        </div>
      </div>

      {/* Current Portal Status & Links */}
      {isPushed && portalMeta && (
        <div className="space-y-2 rounded-lg border border-amber-200/80 bg-white/90 p-2.5">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <span
              className={cn(
                "inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
                statusMeta.className
              )}
            >
              {statusMeta.label}
            </span>
            <span className="text-[11px] text-slate-500">
              Vòng {portalMeta.review_round || 1}
              {portalMeta.revision_count ? ` · ${portalMeta.revision_count} lần sửa` : ""}
            </span>
          </div>

          <div className="flex flex-wrap gap-1.5 pt-0.5">
            {portalMeta.pdf_link && (
              <a
                href={portalMeta.pdf_link}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-md border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-900 hover:bg-amber-100"
              >
                <FileText className="h-3 w-3" />
                PDF <ExternalLink className="h-2.5 w-2.5" />
              </a>
            )}
            {portalMeta.image_link && (
              <a
                href={portalMeta.image_link}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-md border border-violet-200 bg-violet-50 px-2 py-1 text-[11px] font-medium text-violet-900 hover:bg-violet-100"
              >
                <ImageIcon className="h-3 w-3" />
                Ảnh ĐD <ExternalLink className="h-2.5 w-2.5" />
              </a>
            )}
            {portalMeta.doc_link && (
              <a
                href={portalMeta.doc_link}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2 py-1 text-[11px] font-medium text-blue-900 hover:bg-blue-100"
              >
                <FileText className="h-3 w-3" />
                GG Docs <ExternalLink className="h-2.5 w-2.5" />
              </a>
            )}
            {portalMeta.folder_link && (
              <a
                href={portalMeta.folder_link}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
              >
                <FolderOpen className="h-3 w-3" />
                Folder Drive <ExternalLink className="h-2.5 w-2.5" />
              </a>
            )}
            <a
              href={portalMeta.portal_base_url || portalConfig.portal_base_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
            >
              Mở Portal <ExternalLink className="h-2.5 w-2.5" />
            </a>
          </div>

          {portalMeta.last_synced_at && (
            <p className="text-[10px] text-slate-400">
              Đồng bộ gần nhất: {formatDateTime(portalMeta.last_synced_at)}
            </p>
          )}
        </div>
      )}

      {/* Boss OK Banner -> Ready to Push WordPress */}
      {isBossApproved && (
        <div className="rounded-lg border border-emerald-300 bg-emerald-50 p-2.5 text-[11px] text-emerald-950">
          <p className="flex items-center gap-1.5 font-semibold text-emerald-900">
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
            Sếp đã duyệt OK — Sẵn sàng đăng web!
          </p>
          <p className="mt-1 text-emerald-800">
            Anh có thể bấm <strong>Đẩy lên WordPress</strong> ngay phía trên (khi xác nhận đã xuất bản, Agent sẽ tự đồng bộ trạng thái{" "}
            <strong>Đã đăng web</strong> + link bài lên <code>seotomec.truongdx.id.vn</code>), hoặc bấm đăng bên{" "}
            <code>seotomec.truongdx.id.vn</code>.
          </p>
          {portalMeta?.hanh_feedback && (
            <p className="mt-1 text-emerald-900">
              <strong>Ghi chú duyệt:</strong> {portalMeta.hanh_feedback}
            </p>
          )}
        </div>
      )}

      {/* Published on Portal */}
      {isPublished && portalMeta?.web_link && (
        <div className="rounded-lg border border-teal-200 bg-teal-50 p-2.5 text-[11px] text-teal-900">
          <p className="font-semibold">✅ Portal đã ghi nhận Đã đăng web</p>
          <a
            href={portalMeta.web_link}
            target="_blank"
            rel="noreferrer"
            className="mt-0.5 inline-flex items-center gap-1 font-medium underline"
          >
            {portalMeta.web_link} <ExternalLink className="h-3 w-3" />
          </a>
        </div>
      )}

      {/* Hạnh Revision Feedback + 1-Click Actions */}
      {isReviseRequested && portalMeta && (
        <div className="space-y-2 rounded-lg border border-rose-300 bg-rose-50 p-2.5 text-[11px] text-rose-950">
          <p className="flex items-center gap-1.5 font-semibold text-rose-900">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-rose-600" />
            {getHanhFixTypeLabel(portalMeta.hanh_fix_type)} (Lần {portalMeta.revision_count || 1})
          </p>
          {portalMeta.hanh_feedback && (
            <p className="whitespace-pre-wrap rounded border border-rose-200 bg-white px-2 py-1.5 text-slate-800">
              {portalMeta.hanh_feedback}
            </p>
          )}
          {portalMeta.design_note && portalMeta.design_note !== portalMeta.hanh_feedback && (
            <p className="whitespace-pre-wrap rounded border border-violet-200 bg-violet-50 px-2 py-1.5 text-violet-950">
              <strong>🎨 Yêu cầu ảnh:</strong> {portalMeta.design_note}
            </p>
          )}

          <Input
            value={extraReviseNotes}
            onChange={(e) => setExtraReviseNotes(e.target.value)}
            placeholder="Ghi chú thêm cho AI khi sửa (không bắt buộc)..."
            className="h-8 bg-white text-[11px]"
          />

          <div className="flex flex-col gap-1.5">
            {(portalMeta.hanh_fix_type !== "image" || Boolean(portalMeta.hanh_feedback)) && (
              <>
                <Button
                  type="button"
                  size="sm"
                  className="w-full justify-center bg-rose-600 text-white hover:bg-rose-700"
                  disabled={handleFeedbackMutation.isPending}
                  onClick={() => handleFeedbackMutation.mutate("ai_revise")}
                >
                  {handleFeedbackMutation.isPending ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="h-3.5 w-3.5" />
                  )}
                  AI sửa nội dung theo note Hạnh
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="w-full justify-center bg-white"
                  disabled={handleFeedbackMutation.isPending}
                  onClick={() => handleFeedbackMutation.mutate("manual_edit")}
                >
                  <Edit3 className="h-3.5 w-3.5" />
                  Mở sửa nội dung thủ công
                </Button>
              </>
            )}
            {(portalMeta.hanh_fix_type === "image" ||
              portalMeta.hanh_fix_type === "both" ||
              Boolean(portalMeta.design_note)) && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="w-full justify-center border-violet-300 bg-white text-violet-800 hover:bg-violet-50"
                disabled={handleFeedbackMutation.isPending}
                onClick={() => handleFeedbackMutation.mutate("fix_image")}
              >
                <ImageIcon className="h-3.5 w-3.5" />
                Mở Xưởng ảnh sửa theo note Hạnh
              </Button>
            )}
          </div>
        </div>
      )}

      {/* Prerequisites warning when Drive or Token is missing */}
      {canPushStage && (!driveConnected || !tokenConfigured) && (
        <div className="rounded-lg border border-amber-300 bg-white/90 px-2.5 py-2 text-[11px] text-amber-900">
          {!tokenConfigured && (
            <p>• Thiếu Agent Token — vào <strong>Cài đặt dự án → Portal Duyệt bài</strong> để nhập.</p>
          )}
          {!driveConnected && (
            <p>• Chưa kết nối Google Drive — vào <strong>Cài đặt dự án → Portal Duyệt bài</strong> bấm <strong>Kết nối Google Drive (OAuth 1 lần)</strong>.</p>
          )}
        </div>
      )}

      {/* Push / Resubmit Button */}
      {canPushStage && (
        <div className="space-y-2 pt-0.5">
          <Input
            value={pushNote}
            onChange={(e) => setPushNote(e.target.value)}
            placeholder={
              isPushed
                ? `Ghi chú gửi lại Hạnh (Vòng ${nextRound}, không bắt buộc)...`
                : "Ghi chú gửi Hạnh duyệt (không bắt buộc)..."
            }
            className="h-8 bg-white text-[11px]"
          />
          <Button
            type="button"
            size="md"
            className="w-full bg-amber-600 text-white hover:bg-amber-700"
            disabled={!canPushNow || pushMutation.isPending}
            onClick={() => pushMutation.mutate()}
          >
            {pushMutation.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Send className="h-4 w-4" />
            )}
            {pushMutation.isPending
              ? "Đang sinh mã, upload Drive & đẩy sang Hạnh..."
              : isPushed
              ? `Gửi lại Hạnh duyệt (${portalMeta?.code} · Vòng ${nextRound})`
              : "Đẩy sang Hạnh duyệt (hanhtomec)"}
          </Button>
          {!isPushed && (
            <p className="text-[10.5px] leading-snug text-amber-800/90">
              Tự sinh mã <code>Bxxx</code>, upload Google Docs + PDF + Ảnh vào{" "}
              <code>{portalConfig.drive_folder_id_or_path}</code> và đưa thẳng vào tab{" "}
              <strong>Chờ Hạnh duyệt</strong>.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
