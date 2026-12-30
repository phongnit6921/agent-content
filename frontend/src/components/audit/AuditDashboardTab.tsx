import { useState } from "react";
import {
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  FileText,
  Flame,
  Globe,
  Info,
  Layers,
  Wrench,
} from "lucide-react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type {
  ChecklistV2Item,
  WebsiteAuditArtifact,
  WebsiteAuditRun,
} from "@/types/api";
import { AuditReportModal } from "./AuditReportModal";

const PRIORITY_STYLE: Record<string, string> = {
  P0: "border-rose-300 bg-rose-50 text-rose-800",
  P1: "border-amber-300 bg-amber-50 text-amber-800",
  P2: "border-sky-200 bg-sky-50 text-sky-800",
  INFO: "border-slate-200 bg-slate-50 text-slate-600",
};

const PILLAR_CARD_STYLE: Record<string, string> = {
  BLOCKED: "border-rose-300 bg-rose-50/50 hover:border-rose-400",
  FAIL: "border-rose-200 bg-white hover:border-rose-300",
  NEEDS_REVIEW: "border-amber-200 bg-amber-50/20 hover:border-amber-300",
  GOOD: "border-emerald-200 bg-emerald-50/30 hover:border-emerald-300",
  NOT_CHECKED: "border-slate-200 bg-slate-50/40 hover:border-slate-300",
};

export function AuditDashboardTab({
  projectId,
  runId,
  run,
  result,
  isBusy,
  onOpenActionItem,
  onFilterActions,
  onOpenSettings,
  onStartQuickScan,
}: {
  projectId: string;
  runId: string;
  run?: WebsiteAuditRun;
  result?: WebsiteAuditArtifact | null;
  isBusy: boolean;
  onOpenActionItem: (item: ChecklistV2Item) => void;
  onFilterActions: (filter: { pillar?: string; priority?: string }) => void;
  onOpenSettings: () => void;
  onStartQuickScan: () => void;
}) {
  const [reportModal, setReportModal] = useState<{
    open: boolean;
    title: string;
    filename: string;
    markdown: string;
    loading: boolean;
    downloadUrl: string;
  }>({ open: false, title: "", filename: "", markdown: "", loading: false, downloadUrl: "" });

  async function openMarkdownDeliverable(kind: "report" | "it_ticket") {
    if (!projectId || !runId) return;
    const isReport = kind === "report";
    const downloadUrl = isReport
      ? api.exportAuditReportMdUrl(projectId, runId)
      : api.exportAuditItTicketMdUrl(projectId, runId);
    setReportModal({
      open: true,
      title: isReport ? "Báo cáo Audit Technical SEO & GEO" : "Ticket giao IT / Server (Bảo mật & Cache)",
      filename: "",
      markdown: "",
      loading: true,
      downloadUrl,
    });
    try {
      const data = isReport
        ? await api.getAuditReportMd(projectId, runId)
        : await api.getAuditItTicketMd(projectId, runId);
      setReportModal((prev) => ({ ...prev, filename: data.filename, markdown: data.markdown, loading: false }));
    } catch (e) {
      setReportModal((prev) => ({
        ...prev,
        markdown: `Không tải được báo cáo: ${(e as Error).message}`,
        loading: false,
      }));
    }
  }

  if (!result) {
    return (
      <Card className="border-dashed">
        <CardContent className="flex flex-col items-center justify-center py-16 text-center">
          <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">
            <Globe className="h-7 w-7" />
          </div>
          <h3 className="text-base font-semibold text-slate-900">
            {isBusy ? "Đang quét & đối chiếu dữ liệu website..." : "Sẵn sàng Audit Technical SEO & GEO toàn diện"}
          </h3>
          <p className="mt-1.5 max-w-lg text-xs leading-5 text-slate-500">
            Hệ thống sẽ tự động đối chiếu chéo <strong>GSC, GA4 (gồm AI Referral), WordPress, XML Sitemap, HTTP Crawl, Render DOM & Ảnh</strong> qua{" "}
            <strong>86 hạng mục / 9 trụ cột</strong>, kèm giải thích nguyên nhân, ảnh hưởng, cách sửa và tiêu chuẩn ĐẠT dễ hiểu nhất.
          </p>
          {!isBusy && (
            <div className="mt-5 flex flex-wrap justify-center gap-2.5">
              <Button size="sm" onClick={onStartQuickScan}>
                Quét Audit Toàn Diện ngay
              </Button>
              <Button size="sm" variant="outline" onClick={onOpenSettings}>
                Cài đặt phạm vi &amp; Trang trọng điểm
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    );
  }

  const v2 = result.checklist_v2;
  const counts = v2?.summary_counts || { P0: 0, P1: 0, P2: 0, INFO: 0, PASS: 0, NOT_CHECKED: 0 };
  const pillars = v2?.pillars || [];
  const topActions = v2?.top_actions || [];
  const funnel = v2?.reconciliation_funnel;
  const totalChecks = v2?.total_checks || 86;
  const score = result.health_score;
  const scoreColor =
    score == null
      ? "text-slate-500"
      : score >= 80
        ? "text-emerald-600"
        : score >= 55
          ? "text-amber-600"
          : "text-rose-600";

  const funnelSteps = funnel
    ? [
        { label: "WP Publish", value: funnel.wp_published, color: "bg-indigo-600", hint: "Bài/trang đang đăng trên WordPress" },
        { label: "XML Sitemap", value: funnel.in_sitemap, color: "bg-sky-500", hint: "URL khai báo trong Sitemap" },
        { label: "Crawl 200 Indexable", value: funnel.crawl_indexable, color: "bg-emerald-500", hint: "Sống HTTP 200, không noindex/redirect" },
        { label: "GSC Có hiển thị", value: funnel.gsc_active, color: "bg-violet-500", hint: "URL có lượt hiển thị trên Google" },
        { label: "GA4 Có phiên", value: funnel.ga4_active, color: "bg-teal-500", hint: "URL có khách vào đo được trên GA4" },
      ]
    : [];
  const funnelMax = Math.max(1, ...funnelSteps.map((s) => s.value));

  return (
    <div className="space-y-5">
      {/* Row 1: Health Score + 4 Actionable Priority Cards */}
      <div className="grid gap-3 md:grid-cols-5">
        <Card className="border-slate-200 bg-gradient-to-br from-white to-slate-50/70">
          <CardContent className="flex h-full flex-col justify-between p-4">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>Điểm Sức khỏe</span>
              <Badge variant="outline" className="text-[10px]">
                {result.fetched_url_count ?? result.crawled_url_count} URL
              </Badge>
            </div>
            <div className="mt-2 flex items-baseline gap-1.5">
              <span className={`text-4xl font-bold tabular-nums ${scoreColor}`}>
                {score != null ? score : "—"}
              </span>
              <span className="text-xs font-medium text-slate-400">/ 100</span>
            </div>
            <p className="mt-2 text-[11px] text-slate-500">
              Độ phủ crawl: <strong>{result.crawl_coverage_pct}%</strong> · {run?.audit_date || result.audit_date}
            </p>
          </CardContent>
        </Card>

        <button
          type="button"
          onClick={() => onFilterActions({ priority: "P0" })}
          className="flex flex-col justify-between rounded-xl border border-rose-200 bg-rose-50/50 p-4 text-left transition hover:border-rose-400 hover:bg-rose-50"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-rose-800">P0 · Nguy cấp</span>
            <AlertOctagon className="h-4 w-4 text-rose-600" />
          </div>
          <p className="mt-2 text-3xl font-bold tabular-nums text-rose-700">{counts.P0}</p>
          <p className="mt-1 text-[11px] text-rose-700/80">Chặn SEO / mất traffic — sửa ngay</p>
        </button>

        <button
          type="button"
          onClick={() => onFilterActions({ priority: "P1" })}
          className="flex flex-col justify-between rounded-xl border border-amber-200 bg-amber-50/50 p-4 text-left transition hover:border-amber-400 hover:bg-amber-50"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-amber-900">P1 · Quan trọng</span>
            <AlertTriangle className="h-4 w-4 text-amber-600" />
          </div>
          <p className="mt-2 text-3xl font-bold tabular-nums text-amber-700">{counts.P1}</p>
          <p className="mt-1 text-[11px] text-amber-800/80">Kéo tụt top, tốc độ hoặc GEO</p>
        </button>

        <button
          type="button"
          onClick={() => onFilterActions({ priority: "P2" })}
          className="flex flex-col justify-between rounded-xl border border-sky-200 bg-sky-50/40 p-4 text-left transition hover:border-sky-400 hover:bg-sky-50"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-sky-900">P2 · Nên tối ưu</span>
            <Info className="h-4 w-4 text-sky-600" />
          </div>
          <p className="mt-2 text-3xl font-bold tabular-nums text-sky-700">{counts.P2}</p>
          <p className="mt-1 text-[11px] text-sky-800/80">Tăng CTR, cấu trúc &amp; độ sạch</p>
        </button>

        <button
          type="button"
          onClick={() => onFilterActions({ priority: "PASS" })}
          className="flex flex-col justify-between rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 text-left transition hover:border-emerald-400 hover:bg-emerald-50"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-emerald-900">Đạt chuẩn</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          </div>
          <div className="mt-2 flex items-baseline gap-1">
            <span className="text-3xl font-bold tabular-nums text-emerald-700">{counts.PASS}</span>
            <span className="text-xs text-emerald-700/70">/ {totalChecks}</span>
          </div>
          <p className="mt-1 text-[11px] text-emerald-800/80">
            {counts.NOT_CHECKED > 0 ? `${counts.NOT_CHECKED} mục chưa đủ nguồn` : "Đã kiểm tra đủ 86 mục"}
          </p>
        </button>
      </div>

      {/* Row 2: Top 5 Quick Actions (Left) + 4-Way Reconciliation Funnel (Right) */}
      <div className="grid gap-4 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardHeader className="pb-2.5">
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <Flame className="h-4 w-4 text-rose-500" />
                Top 5 việc ưu tiên làm NGAY HÔM NAY
              </CardTitle>
              <Button size="sm" variant="ghost" className="h-7 text-xs text-indigo-600" onClick={() => onFilterActions({})}>
                Xem tất cả việc cần sửa →
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-2">
            {topActions.length === 0 ? (
              <div className="flex items-center gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 text-xs text-emerald-800">
                <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" />
                <span>Tuyệt vời! Không có lỗi nghiêm trọng nào đang tồn đọng trong lượt quét này.</span>
              </div>
            ) : (
              topActions.map((item, idx) => (
                <button
                  key={item.code}
                  type="button"
                  onClick={() => onOpenActionItem(item)}
                  className="group flex w-full items-start justify-between gap-3 rounded-xl border border-slate-200/90 bg-white p-3 text-left transition hover:border-indigo-300 hover:bg-indigo-50/30"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-slate-900 text-[10px] font-bold text-white">
                        {idx + 1}
                      </span>
                      <span className={`rounded-md border px-1.5 py-0.5 text-[10px] font-bold ${PRIORITY_STYLE[item.priority]}`}>
                        {item.priority}
                      </span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-600">
                        {item.code}
                      </span>
                      <span className="text-xs font-semibold text-slate-900 group-hover:text-indigo-700">
                        {item.title}
                      </span>
                    </div>
                    <p className="line-clamp-2 text-[11px] leading-4 text-slate-600">{item.what_happened}</p>
                    <div className="flex flex-wrap items-center gap-2 pt-0.5 text-[10px] text-slate-500">
                      <span className="font-medium text-slate-700">{item.affected_count} {item.unit_label || "URL"}</span>
                      <span>·</span>
                      <span>Phụ trách: <strong>{item.owner_label}</strong></span>
                      {item.observed_impressions > 0 && (
                        <>
                          <span>·</span>
                          <span className="text-rose-700 font-medium">
                            {item.observed_impressions.toLocaleString("vi-VN")} hiển thị GSC
                          </span>
                        </>
                      )}
                    </div>
                  </div>
                  <span className="mt-1 inline-flex shrink-0 items-center gap-1 text-xs font-medium text-indigo-600 group-hover:translate-x-0.5 transition">
                    Cách sửa <ArrowRight className="h-3.5 w-3.5" />
                  </span>
                </button>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-5">
          <CardHeader className="pb-2.5">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Layers className="h-4 w-4 text-indigo-600" />
              Phễu đối chiếu 4 nguồn (WP ↔ Sitemap ↔ Crawl ↔ GSC/GA4)
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="space-y-2.5">
              {funnelSteps.map((step) => {
                const pct = Math.max(step.value > 0 ? 6 : 0, Math.round((step.value / funnelMax) * 100));
                return (
                  <div key={step.label} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-slate-700" title={step.hint}>
                        {step.label}
                      </span>
                      <span className="font-bold tabular-nums text-slate-900">
                        {step.value.toLocaleString("vi-VN")} URL
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                      <div className={`h-full rounded-full transition-all ${step.color}`} style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>

            {funnel && (
              <div className="grid grid-cols-3 gap-2 pt-2 border-t border-slate-100 text-center text-[11px]">
                <div className={`rounded-lg p-2 ${funnel.wp_missing_sitemap > 0 ? "bg-amber-50 text-amber-900" : "bg-slate-50 text-slate-600"}`}>
                  <p className="font-bold text-sm tabular-nums">{funnel.wp_missing_sitemap}</p>
                  <p className="mt-0.5 leading-3">WP rớt Sitemap</p>
                </div>
                <div className={`rounded-lg p-2 ${funnel.sitemap_non_200_or_redirect > 0 ? "bg-amber-50 text-amber-900" : "bg-slate-50 text-slate-600"}`}>
                  <p className="font-bold text-sm tabular-nums">{funnel.sitemap_non_200_or_redirect}</p>
                  <p className="mt-0.5 leading-3">Sitemap 3xx/4xx</p>
                </div>
                <div className={`rounded-lg p-2 ${funnel.gsc_404_bleed > 0 ? "bg-rose-50 text-rose-900" : "bg-slate-50 text-slate-600"}`}>
                  <p className="font-bold text-sm tabular-nums">{funnel.gsc_404_bleed}</p>
                  <p className="mt-0.5 leading-3">GSC chảy máu 404</p>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Row 3: 9 Pillars Scorecard Grid */}
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-900">9 Trụ cột Audit Technical SEO &amp; GEO</h3>
          <span className="text-xs text-slate-500">Bấm vào bất kỳ trụ cột nào để xem hướng dẫn sửa chi tiết</span>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {pillars.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => onFilterActions({ pillar: p.id })}
              className={`flex flex-col justify-between rounded-xl border p-4 text-left transition ${PILLAR_CARD_STYLE[p.status] || PILLAR_CARD_STYLE.NOT_CHECKED}`}
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <h4 className="text-xs font-bold text-slate-900">{p.name}</h4>
                  <span className="shrink-0 text-sm font-bold tabular-nums text-slate-800">
                    {p.score != null ? `${p.score}%` : "—"}
                  </span>
                </div>
                <p className="mt-1 line-clamp-2 text-[11px] leading-4 text-slate-500">{p.description}</p>
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[10px] font-semibold">
                {p.p0 > 0 && <span className="rounded-md bg-rose-100 px-1.5 py-0.5 text-rose-800">{p.p0} P0</span>}
                {p.p1 > 0 && <span className="rounded-md bg-amber-100 px-1.5 py-0.5 text-amber-800">{p.p1} P1</span>}
                {p.p2 > 0 && <span className="rounded-md bg-sky-100 px-1.5 py-0.5 text-sky-800">{p.p2} P2</span>}
                <span className="rounded-md bg-emerald-100/80 px-1.5 py-0.5 text-emerald-800">
                  {p.pass}/{p.total} đạt
                </span>
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* Row 4: Clean Export Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3">
        <span className="text-xs font-semibold text-slate-700">Xuất báo cáo &amp; Bàn giao công việc:</span>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" className="border-indigo-200 bg-indigo-50/70 text-indigo-700" onClick={() => openMarkdownDeliverable("report")}>
            <FileText className="h-3.5 w-3.5" /> Báo cáo Audit (.md)
          </Button>
          <Button size="sm" variant="outline" onClick={() => openMarkdownDeliverable("it_ticket")}>
            <Wrench className="h-3.5 w-3.5" /> Ticket IT / Server (.md)
          </Button>
          <a
            href={api.exportAuditChecklistCsvUrl(projectId, runId)}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50/70 px-3 text-xs font-medium text-emerald-800 hover:bg-emerald-100/70"
          >
            <FileSpreadsheet className="h-3.5 w-3.5" /> Checklist 86 mục (Excel/CSV)
          </a>
          <a href={api.exportAuditPagesCsvUrl(projectId, runId)} className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-100">
            <Download className="h-3 w-3" /> Pages CSV
          </a>
          <a href={api.exportAuditLinksCsvUrl(projectId, runId)} className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-100">
            <Download className="h-3 w-3" /> Links CSV
          </a>
          <a href={api.exportAuditImagesCsvUrl(projectId, runId)} className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-100">
            <Download className="h-3 w-3" /> Images CSV
          </a>
        </div>
      </div>

      <AuditReportModal
        open={reportModal.open}
        title={reportModal.title}
        filename={reportModal.filename}
        markdown={reportModal.markdown}
        loading={reportModal.loading}
        downloadUrl={reportModal.downloadUrl}
        onClose={() => setReportModal((prev) => ({ ...prev, open: false }))}
      />
    </div>
  );
}
