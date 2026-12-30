import React from "react";
import { cn } from "@/lib/utils";
import type { OrchestratorJobStatus } from "@/types/api";

export interface Module2WorkflowStepperProps {
  status: OrchestratorJobStatus;
  internalLinksApplied?: boolean;
  mediaReadyCount?: number;
  mediaTotalCount?: number;
  mediaMissingAiCount?: number;
  mediaMinReady?: boolean;
  qaScore?: number | null;
  accent?: "amber" | "blue" | "violet";
  onStepClick?: (step: 1 | 2 | 3 | 4 | 5) => void;
}

export function Module2WorkflowStepper({
  status,
  internalLinksApplied = false,
  mediaReadyCount = 0,
  mediaTotalCount = 0,
  mediaMissingAiCount = 0,
  mediaMinReady,
  qaScore = null,
  accent = "violet",
  onStepClick,
}: Module2WorkflowStepperProps) {
  const step1Done =
    status === "AWAITING_MEDIA" ||
    status === "MEDIA_APPROVED" ||
    status === "APPROVED" ||
    status === "PUSHING_CMS" ||
    status === "CMS_DRAFT_PUSHED" ||
    status === "DEPLOYED_MONITORING";
  const step2Done = Boolean(internalLinksApplied);
  const step3Done =
    status === "MEDIA_APPROVED" ||
    status === "APPROVED" ||
    status === "PUSHING_CMS" ||
    status === "CMS_DRAFT_PUSHED" ||
    status === "DEPLOYED_MONITORING";
  const step4Done = qaScore !== null;
  const step5Done =
    status === "CMS_DRAFT_PUSHED" || status === "DEPLOYED_MONITORING";

  const hasAllImages =
    mediaTotalCount > 0 &&
    mediaReadyCount >= mediaTotalCount &&
    mediaMissingAiCount === 0;

  const step3Desc = step3Done
    ? "Ảnh đã duyệt"
    : !step1Done
    ? "Khóa — chờ duyệt chữ"
    : !step2Done
    ? "Sau bước thêm link"
    : hasAllImages
    ? `Đủ ${mediaReadyCount}/${mediaTotalCount} ảnh · Chờ duyệt`
    : mediaMinReady
    ? `Đạt tối thiểu (${mediaReadyCount}/${mediaTotalCount}) · Chờ duyệt`
    : mediaTotalCount > 0
    ? `Đã tạo ${mediaReadyCount}/${mediaTotalCount} ảnh`
    : "Chờ tạo & duyệt ảnh";

  const steps: {
    num: 1 | 2 | 3 | 4 | 5;
    title: string;
    desc: string;
    state: "done" | "current" | "locked";
  }[] = [
    {
      num: 1,
      title: "Duyệt nội dung",
      desc: step1Done ? "Đã duyệt" : "Đang kiểm duyệt chữ",
      state: step1Done ? "done" : "current",
    },
    {
      num: 2,
      title: "Liên kết nội bộ",
      desc: step2Done
        ? "Đã chèn link"
        : step1Done
        ? "Đang chờ chèn link"
        : "Khóa — chờ duyệt chữ",
      state: step2Done ? "done" : step1Done ? "current" : "locked",
    },
    {
      num: 3,
      title: "Tạo & Duyệt ảnh",
      desc: step3Desc,
      state: step3Done
        ? "done"
        : step1Done && step2Done && status === "AWAITING_MEDIA"
        ? "current"
        : "locked",
    },
    {
      num: 4,
      title: "Hoàn thiện & Xuất bản",
      desc: step5Done
        ? status === "DEPLOYED_MONITORING"
          ? "Đã xuất bản"
          : "Đã đẩy nháp WordPress"
        : status === "MEDIA_APPROVED" && step2Done
        ? "Sẵn sàng QA · Hạnh · Web"
        : "Khóa — chờ đủ bước",
      state: step5Done
        ? "done"
        : status === "MEDIA_APPROVED" && step2Done
        ? "current"
        : "locked",
    },
  ];

  const currentBoxClass =
    accent === "amber"
      ? "border-amber-300 bg-amber-50 text-amber-950"
      : accent === "blue"
      ? "border-blue-300 bg-blue-50 text-blue-950"
      : "border-violet-300 bg-violet-50 text-violet-950";
  const currentDotClass =
    accent === "amber"
      ? "bg-amber-600 text-white"
      : accent === "blue"
      ? "bg-blue-600 text-white"
      : "bg-violet-600 text-white";

  return (
    <div className="grid grid-cols-2 gap-2 rounded-2xl border border-slate-200/90 bg-white p-2.5 shadow-2xs sm:grid-cols-4">
      {steps.map((s) => {
        const clickable = Boolean(onStepClick && s.state !== "locked");
        const Tag = clickable ? "button" : "div";
        return (
          <Tag
            key={s.num}
            type={clickable ? "button" : undefined}
            onClick={clickable ? () => onStepClick?.(s.num) : undefined}
            className={cn(
              "flex items-center gap-2.5 rounded-xl border px-3 py-2 text-left text-xs transition",
              s.state === "done"
                ? "border-emerald-200/90 bg-emerald-50/70 text-emerald-900"
                : s.state === "current"
                ? currentBoxClass
                : "border-slate-200/80 bg-slate-50/80 text-slate-400",
              clickable && "cursor-pointer hover:shadow-2xs hover:brightness-[0.98]"
            )}
          >
            <span
              className={cn(
                "flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[11px] font-bold",
                s.state === "done"
                  ? "bg-emerald-600 text-white"
                  : s.state === "current"
                  ? currentDotClass
                  : "bg-slate-200 text-slate-500"
              )}
            >
              {s.state === "done" ? "✓" : s.num === 5 ? 4 : s.num}
            </span>
            <div className="min-w-0">
              <p className="truncate font-semibold">{s.title}</p>
              <p className="truncate text-[11px] opacity-80">{s.desc}</p>
            </div>
          </Tag>
        );
      })}
    </div>
  );
}
