import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import type { OrchestratorJobStatus } from "@/types/api";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "0";
  return new Intl.NumberFormat("vi-VN").format(n);
}

export function formatCompactNumber(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "0";
  const abs = Math.abs(n);
  if (abs >= 1_000_000_000) return `${(n / 1_000_000_000).toFixed(1).replace(/\.0$/, "")}B`;
  if (abs >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  if (abs >= 1_000) return `${(n / 1_000).toFixed(1).replace(/\.0$/, "")}K`;
  return String(Math.round(n));
}

export function formatUsd(n: number | null | undefined): string {
  const val = n ?? 0;
  return `$${val.toFixed(2)}`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function extractDomainHost(url: string): string {
  try {
    const u = new URL(url.includes("://") ? url : `https://${url}`);
    return u.hostname.replace(/^www\./, "");
  } catch {
    return url.replace(/^https?:\/\//, "").replace(/^www\./, "").split("/")[0];
  }
}

export const JOB_STATUS_META: Record<
  OrchestratorJobStatus,
  { label: string; color: string; step: number }
> = {
  QUEUED: { label: "Đang chờ", color: "bg-slate-100 text-slate-700 border-slate-200", step: 1 },
  BRIEFING: { label: "Đang lập dàn ý", color: "bg-sky-100 text-sky-800 border-sky-200", step: 2 },
  BRIEF_READY: { label: "Đã có dàn ý", color: "bg-sky-100 text-sky-800 border-sky-200", step: 3 },
  DRAFTING: { label: "Đang viết bài", color: "bg-indigo-100 text-indigo-800 border-indigo-200", step: 4 },
  QA_CHECKING: { label: "Đang kiểm tra QA", color: "bg-purple-100 text-purple-800 border-purple-200", step: 8 },
  REVISION_REQUIRED: { label: "AI viết lại theo yêu cầu", color: "bg-amber-100 text-amber-800 border-amber-200", step: 4 },
  AWAITING_APPROVAL: { label: "1. Chờ duyệt nội dung", color: "bg-amber-100 text-amber-900 border-amber-300", step: 5 },
  AWAITING_MEDIA: { label: "3. Chờ thêm & duyệt ảnh", color: "bg-violet-100 text-violet-900 border-violet-300", step: 6 },
  MEDIA_APPROVED: { label: "4. Sẵn sàng đẩy Web", color: "bg-emerald-100 text-emerald-900 border-emerald-300", step: 8 },
  APPROVED: { label: "4. Đang chuẩn bị đẩy", color: "bg-emerald-100 text-emerald-800 border-emerald-200", step: 9 },
  PUSHING_CMS: { label: "4. Đang đẩy WordPress", color: "bg-teal-100 text-teal-800 border-teal-200", step: 9 },
  CMS_DRAFT_PUSHED: { label: "4. Đã đẩy nháp WordPress", color: "bg-teal-100 text-teal-900 border-teal-300", step: 9 },
  DEPLOYED_MONITORING: { label: "Đã xuất bản & Giám sát", color: "bg-emerald-100 text-emerald-900 border-emerald-300", step: 10 },
  REJECTED: { label: "Đã từ chối", color: "bg-slate-200 text-slate-700 border-slate-300", step: 0 },
  FAILED_NEEDS_HUMAN: { label: "Cần xử lý", color: "bg-rose-100 text-rose-800 border-rose-300", step: 6 },
};

export function highlightPlaceholdersInHtml(html: string): string {
  return html.replace(
    /(\[CẦN BỔ SUNG[^\]]*\])/gi,
    '<mark class="placeholder-highlight">$1</mark>'
  );
}

export function buildSandboxedPreviewSrcDoc(bodyHtml: string): string {
  const baseHref = typeof window !== "undefined" ? `${window.location.origin}/` : "/";
  return `<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <base href="${baseHref}" />
  <style>
    body {
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      color: #0f172a;
      background: #ffffff;
      line-height: 1.7;
      font-size: 14px;
      margin: 0;
      padding: 20px 24px;
    }
    h1 { font-size: 1.5rem; line-height: 1.3; margin: 0 0 0.85rem; color: #0f172a; }
    h2 { font-size: 1.2rem; line-height: 1.35; margin: 1.5rem 0 0.6rem; color: #0f172a; border-bottom: 1px solid #f1f5f9; padding-bottom: 0.3rem; }
    h3 { font-size: 1.05rem; line-height: 1.4; margin: 1.1rem 0 0.45rem; color: #1e293b; }
    p, li { margin: 0.5rem 0; }
    ul, ol { padding-left: 1.35rem; }
    a { color: #4f46e5; text-decoration: underline; }
    blockquote { border-left: 3px solid #6366f1; background: #f8fafc; margin: 1rem 0; padding: 0.65rem 1rem; border-radius: 0 8px 8px 0; }
    table { width: 100%; border-collapse: collapse; margin: 1rem 0; font-size: 13px; }
    th, td { border: 1px solid #e2e8f0; padding: 8px 10px; text-align: left; }
    th { background: #f8fafc; font-weight: 600; }
    figure { margin: 1.1rem 0; }
    img { max-width: 100%; height: auto; border-radius: 10px; border: 1px solid #e2e8f0; }
    figcaption { font-size: 12px; color: #64748b; margin-top: 6px; text-align: center; }
    mark.placeholder-highlight { background: #fef08a; color: #854d0e; padding: 2px 6px; border-radius: 4px; font-weight: 600; border: 1px solid #facc15; }
  </style>
</head>
<body>${highlightPlaceholdersInHtml(bodyHtml)}</body>
</html>`;
}
