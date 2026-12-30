import type {
  ApprovalQueueItem,
  MediaAsset,
  OrchestratorJobRecord,
  OrchestratorJobStatus,
} from "@/types/api";
import { JOB_STATUS_META } from "@/lib/utils";

export interface MediaAssetsReadiness {
  totalCount: number;
  readyCount: number;
  heroTotal: number;
  heroReady: boolean;
  illustrationTotal: number;
  readyIllustrationCount: number;
  hasMinimumIllustrations: boolean;
  onlyRealPhotoIllustrations: boolean;
  missingAiCount: number;
  missingRealPhotoCount: number;
  skippedCount: number;
  hasMinimumMedia: boolean;
}

export function evaluateMediaAssetsReadiness(
  mediaAssets: MediaAsset[] | null | undefined
): MediaAssetsReadiness {
  const assets = mediaAssets || [];
  const isReady = (a: MediaAsset) => Boolean(a.local_path || a.cms_media_url);
  const heroAssets = assets.filter((a) => a.image_type === "HERO");
  const illustrationAssets = assets.filter((a) => a.image_type !== "HERO");
  const readyCount = assets.filter(isReady).length;
  const heroReady = heroAssets.length === 0 || heroAssets.some(isReady);
  const readyIllustrationCount = illustrationAssets.filter(isReady).length;
  const hasMinimumIllustrations =
    illustrationAssets.length === 0 || readyIllustrationCount >= 1;
  const onlyRealPhotoIllustrations =
    illustrationAssets.length > 0 &&
    illustrationAssets.every((a) => a.image_type === "REAL_PHOTO_PLACEHOLDER");
  const missingAiCount = assets.filter(
    (a) => a.image_type !== "REAL_PHOTO_PLACEHOLDER" && !isReady(a)
  ).length;
  const missingRealPhotoCount = assets.filter(
    (a) => a.image_type === "REAL_PHOTO_PLACEHOLDER" && !isReady(a)
  ).length;

  return {
    totalCount: assets.length,
    readyCount,
    heroTotal: heroAssets.length,
    heroReady,
    illustrationTotal: illustrationAssets.length,
    readyIllustrationCount,
    hasMinimumIllustrations,
    onlyRealPhotoIllustrations,
    missingAiCount,
    missingRealPhotoCount,
    skippedCount: Math.max(0, assets.length - readyCount),
    hasMinimumMedia: heroReady && hasMinimumIllustrations,
  };
}

export type Module2StageKey =
  | "pre_review"
  | "step1_content"
  | "step2_links"
  | "step3_media_missing"
  | "step3_media_review"
  | "step4_qa"
  | "step5_ready_publish"
  | "step5_cms_draft"
  | "published"
  | "failed"
  | "rejected";

export interface JobStageMeta {
  stageKey: Module2StageKey;
  label: string;
  shortLabel: string;
  color: string;
  step: number;
  nextAction: string;
  internalLinksApplied: boolean;
  mediaReadyCount: number;
  mediaTotalCount: number;
  mediaMissingAiCount: number;
  hasAllImages: boolean;
}

export interface JobStageContext {
  status: OrchestratorJobStatus;
  metadata?: Record<string, unknown> | null;
  mediaReadyCount?: number | null;
  mediaTotalCount?: number | null;
  mediaMissingAiCount?: number | null;
  mediaMinReady?: boolean | null;
}

function readNum(value: unknown, fallback = 0): number {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  return fallback;
}

export function getJobStageMeta(ctx: JobStageContext): JobStageMeta {
  const meta = ctx.metadata || {};
  const internalLinksApplied = Boolean(meta.internal_links_applied);
  const mediaReadyCount =
    ctx.mediaReadyCount ?? readNum(meta.media_ready_count, 0);
  const mediaTotalCount =
    ctx.mediaTotalCount ?? readNum(meta.media_total_count, 0);
  const mediaMissingAiCount =
    ctx.mediaMissingAiCount ??
    readNum(
      meta.media_missing_ai_count,
      mediaTotalCount > 0 ? Math.max(0, mediaTotalCount - mediaReadyCount) : 0
    );
  const hasAllImages =
    mediaTotalCount > 0 &&
    mediaReadyCount >= mediaTotalCount &&
    mediaMissingAiCount === 0;
  const readyForMediaApproval =
    ctx.mediaMinReady !== undefined && ctx.mediaMinReady !== null
      ? Boolean(ctx.mediaMinReady)
      : typeof meta.media_min_ready === "boolean"
      ? meta.media_min_ready
      : mediaTotalCount > 0 &&
        mediaMissingAiCount === 0 &&
        mediaReadyCount > 0;

  const base = JOB_STATUS_META[ctx.status] || JOB_STATUS_META.QUEUED;

  if (ctx.status === "AWAITING_APPROVAL") {
    return {
      stageKey: "step1_content",
      label: "1. Chờ duyệt nội dung",
      shortLabel: "Chờ duyệt nội dung",
      color: "bg-amber-100 text-amber-900 border-amber-300",
      step: 1,
      nextAction: "Kiểm tra bài viết và bấm Duyệt nội dung",
      internalLinksApplied,
      mediaReadyCount,
      mediaTotalCount,
      mediaMissingAiCount,
      hasAllImages,
    };
  }

  if (ctx.status === "AWAITING_MEDIA") {
    if (!internalLinksApplied) {
      return {
        stageKey: "step2_links",
        label: "2. Chờ thêm link nội bộ",
        shortLabel: "Chờ thêm link",
        color: "bg-blue-100 text-blue-900 border-blue-300",
        step: 2,
        nextAction: "Vào bước Liên kết nội bộ để chèn link trước khi duyệt ảnh",
        internalLinksApplied,
        mediaReadyCount,
        mediaTotalCount,
        mediaMissingAiCount,
        hasAllImages,
      };
    }

    if (hasAllImages) {
      return {
        stageKey: "step3_media_review",
        label: "3. Đã đủ ảnh · Chờ duyệt",
        shortLabel: "Chờ duyệt ảnh",
        color: "bg-indigo-100 text-indigo-900 border-indigo-300",
        step: 3,
        nextAction: "Kiểm tra ảnh đã tạo và bấm Xác nhận ảnh đạt yêu cầu",
        internalLinksApplied,
        mediaReadyCount,
        mediaTotalCount,
        mediaMissingAiCount,
        hasAllImages,
      };
    }

    if (readyForMediaApproval) {
      return {
        stageKey: "step3_media_review",
        label: "3. Đủ ảnh tối thiểu · Chờ duyệt",
        shortLabel: "Chờ duyệt ảnh",
        color: "bg-indigo-100 text-indigo-900 border-indigo-300",
        step: 3,
        nextAction:
          "Đã có ảnh đại diện và ít nhất 1 ảnh minh họa — có thể tạo thêm hoặc bấm Xác nhận ảnh đạt yêu cầu",
        internalLinksApplied,
        mediaReadyCount,
        mediaTotalCount,
        mediaMissingAiCount,
        hasAllImages,
      };
    }

    return {
      stageKey: "step3_media_missing",
      label: "3. Chờ thêm ảnh",
      shortLabel: "Chờ thêm ảnh",
      color: "bg-violet-100 text-violet-900 border-violet-300",
      step: 3,
      nextAction: "Cần có ảnh đại diện (bắt buộc) và tối thiểu 1 ảnh minh họa",
      internalLinksApplied,
      mediaReadyCount,
      mediaTotalCount,
      mediaMissingAiCount,
      hasAllImages,
    };
  }

  if (ctx.status === "MEDIA_APPROVED") {
    if (!internalLinksApplied) {
      return {
        stageKey: "step2_links",
        label: "2. Thiếu link nội bộ",
        shortLabel: "Thiếu link nội bộ",
        color: "bg-rose-100 text-rose-900 border-rose-300",
        step: 2,
        nextAction: "Chèn liên kết nội bộ để mở khóa đẩy lên WordPress",
        internalLinksApplied,
        mediaReadyCount,
        mediaTotalCount,
        mediaMissingAiCount,
        hasAllImages,
      };
    }
    return {
      stageKey: "step5_ready_publish",
      label: "4. Sẵn sàng đẩy Web",
      shortLabel: "Sẵn sàng đẩy Web",
      color: "bg-emerald-100 text-emerald-900 border-emerald-300",
      step: 4,
      nextAction: "Kiểm tra kỹ thuật và đẩy lên WordPress (Bản nháp)",
      internalLinksApplied,
      mediaReadyCount,
      mediaTotalCount,
      mediaMissingAiCount,
      hasAllImages,
    };
  }

  if (ctx.status === "QA_CHECKING") {
    return {
      stageKey: "step4_qa",
      label: "Đang kiểm tra QA",
      shortLabel: "Đang kiểm tra QA",
      color: "bg-purple-100 text-purple-800 border-purple-200",
      step: 4,
      nextAction: "Đợi hệ thống kiểm tra hoàn tất",
      internalLinksApplied,
      mediaReadyCount,
      mediaTotalCount,
      mediaMissingAiCount,
      hasAllImages,
    };
  }

  if (ctx.status === "APPROVED" || ctx.status === "PUSHING_CMS") {
    return {
      stageKey: "step5_ready_publish",
      label: "4. Đang đẩy WordPress",
      shortLabel: "Đang đẩy Web",
      color: "bg-teal-100 text-teal-800 border-teal-200",
      step: 4,
      nextAction: "Đợi hệ thống tải ảnh và tạo bản nháp WordPress",
      internalLinksApplied,
      mediaReadyCount,
      mediaTotalCount,
      mediaMissingAiCount,
      hasAllImages,
    };
  }

  if (ctx.status === "CMS_DRAFT_PUSHED") {
    return {
      stageKey: "step5_cms_draft",
      label: "4. Đã đẩy nháp WordPress",
      shortLabel: "Đã đẩy nháp WP",
      color: "bg-teal-100 text-teal-900 border-teal-300",
      step: 4,
      nextAction: "Xuất bản bài trên WordPress rồi bấm Xác nhận đã xuất bản",
      internalLinksApplied,
      mediaReadyCount,
      mediaTotalCount,
      mediaMissingAiCount,
      hasAllImages,
    };
  }

  if (ctx.status === "DEPLOYED_MONITORING") {
    return {
      stageKey: "published",
      label: "Đã xuất bản & Giám sát",
      shortLabel: "Đã xuất bản",
      color: "bg-emerald-100 text-emerald-900 border-emerald-300",
      step: 6,
      nextAction: "Đang theo dõi hiệu quả SEO trên Module 3",
      internalLinksApplied,
      mediaReadyCount,
      mediaTotalCount,
      mediaMissingAiCount,
      hasAllImages,
    };
  }

  if (ctx.status === "FAILED_NEEDS_HUMAN") {
    return {
      stageKey: "failed",
      label: "Cần xử lý",
      shortLabel: "Cần xử lý",
      color: "bg-rose-100 text-rose-800 border-rose-300",
      step: 0,
      nextAction: "Kiểm tra lỗi và thử chạy lại",
      internalLinksApplied,
      mediaReadyCount,
      mediaTotalCount,
      mediaMissingAiCount,
      hasAllImages,
    };
  }

  if (ctx.status === "REJECTED") {
    return {
      stageKey: "rejected",
      label: "Đã từ chối",
      shortLabel: "Đã từ chối",
      color: "bg-slate-200 text-slate-700 border-slate-300",
      step: 0,
      nextAction: "Bài viết đã bị hủy",
      internalLinksApplied,
      mediaReadyCount,
      mediaTotalCount,
      mediaMissingAiCount,
      hasAllImages,
    };
  }

  return {
    stageKey: "pre_review",
    label: base.label,
    shortLabel: base.label,
    color: base.color,
    step: 0,
    nextAction: "Đợi AI hoàn tất viết nháp",
    internalLinksApplied,
    mediaReadyCount,
    mediaTotalCount,
    mediaMissingAiCount,
    hasAllImages,
  };
}

export function getQueueItemStageMeta(item: ApprovalQueueItem): JobStageMeta {
  return getJobStageMeta({
    status: item.job.status,
    metadata: item.job.metadata,
    mediaReadyCount: item.media_ready_count,
    mediaTotalCount: item.media_total_count,
    mediaMissingAiCount: item.media_missing_ai_count,
    mediaMinReady: item.media_min_ready,
  });
}

export function getJobRecordStageMeta(
  job: Pick<OrchestratorJobRecord, "status"> & {
    metadata?: Record<string, unknown> | null;
  }
): JobStageMeta {
  return getJobStageMeta({
    status: job.status,
    metadata: job.metadata ?? null,
  });
}
