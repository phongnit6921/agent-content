import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertOctagon,
  ArrowRight,
  CheckCircle2,
  Download,
  FileText,
  Globe,
  Wrench,
} from "lucide-react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type {
  AuditCapabilitiesResponse,
  WebsiteAuditArtifact,
  WebsiteAuditRun,
} from "@/types/api";
import { AuditReportModal } from "./AuditReportModal";
import { label, Status } from "./format";

const PILLAR_STYLES: Record<string, string> = {
  GOOD: "border-emerald-200 bg-emerald-50/40",
  NEEDS_REVIEW: "border-amber-200 bg-amber-50/40",
  FAIL: "border-rose-200 bg-rose-50/40",
  BLOCKED: "border-rose-400 bg-rose-50/80",
  INSUFFICIENT_DATA: "border-slate-200 bg-slate-50/50",
};

const INDEX_SEGMENTS = [
  { key: "indexable", label: "Indexable (200)", color: "#10b981" },
  { key: "non_canonical", label: "Non-canonical", color: "#6366f1" },
  { key: "redirect", label: "Redirect (3xx)", color: "#f59e0b" },
  { key: "noindex", label: "Noindex", color: "#64748b" },
  { key: "error_4xx", label: "Lỗi 4xx", color: "#ef4444" },
  { key: "error_5xx", label: "Lỗi 5xx", color: "#991b1b" },
  { key: "blocked", label: "Bị chặn Robots", color: "#a855f7" },
  { key: "skipped", label: "Ngoài giới hạn", color: "#cbd5e1" },
];

export function AuditOverviewTab({
  projectId,
  runId,
  run,
  result,
  capabilities,
  isBusy,
  onSelectPillar,
  onJumpToExplorer,
  onNavigateToProjects,
  onOpenSettings,
}: {
  projectId: string;
  runId: string;
  run?: WebsiteAuditRun;
  result?: WebsiteAuditArtifact | null;
  capabilities?: AuditCapabilitiesResponse;
  isBusy: boolean;
  onSelectPillar: (pillarId: string, checkFilter?: string) => void;
  onJumpToExplorer: (section: "urls" | "media" | "waterfall" | "links" | "infra") => void;
  onNavigateToProjects?: () => void;
  onOpenSettings: () => void;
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
      title: isReport
        ? "Báo cáo Audit Technical SEO & GEO"
        : "Ticket IT / Server (Bảo mật, Cache & Hạ tầng)",
      filename: "",
      markdown: "",
      loading: true,
      downloadUrl,
    });
    try {
      const data = isReport
        ? await api.getAuditReportMd(projectId, runId)
        : await api.getAuditItTicketMd(projectId, runId);
      setReportModal((prev) => ({
        ...prev,
        filename: data.filename,
        markdown: data.markdown,
        loading: false,
      }));
    } catch (e) {
      setReportModal((prev) => ({
        ...prev,
        markdown: `Không tải được báo cáo: ${(e as Error).message}`,
        loading: false,
      }));
    }
  }

  const connectors = capabilities?.connectors || [];
  const sources = result?.sources || run?.sources || [];
  const pillars = result?.health_pillars || [];
  const grouped = result?.diagnostics?.grouped_issues || [];
  const sitemapRec = result?.sitemap_reconciliation;
  const arch = result?.architecture_summary;
  const hygiene = result?.diagnostics?.parameter_hygiene;

  const failCount = (result?.issues || []).filter((i) => i.check_status === "FAIL").length;
  const failGroups = grouped.filter((g) => g.check_status === "FAIL").length;
  const idxBreakdown = arch?.indexability_breakdown || {};
  const idxTotal = Object.values(idxBreakdown).reduce((a, b) => a + b, 0);
  const depthData = arch?.depth_histogram || [];

  const connectedBadges = connectors.map((c) => {
    const live = sources.find((s) => s.name === `${c.name}_connected`);
    const ok = live ? live.status === "AVAILABLE" && live.acquisition === "LIVE" : false;
    const configured = c.connection_status === "CONFIGURED";
    return { name: c.name.toUpperCase(), ok, configured };
  });

  if (!result) {
    return (
      <Card>
        <CardContent className="flex flex-col items-center justify-center py-14 text-center">
          <Globe className="mb-3 h-10 w-10 text-slate-300" />
          <p className="text-sm font-semibold text-slate-800">
            {isBusy ? "Đang quét và phân tích website..." : "Chưa có dữ liệu Audit cho dự án này"}
          </p>
          <p className="mt-1 max-w-md text-xs text-slate-500">
            Nhấn <strong>Chạy Audit</strong> ở góc trên để quét toàn bộ URL, ảnh, tốc độ tải, liên kết, bảo mật và GEO.
          </p>
          {!isBusy && (
            <Button size="sm" variant="outline" className="mt-4" onClick={onOpenSettings}>
              Thiết lập phạm vi & Trang tiền
            </Button>
          )}
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-5">
      {/* 1. Compact Export & Report Bar + Subtle Connected Sources */}
      <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-slate-200/90 bg-white px-4 py-2.5 shadow-2xs">
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            size="sm"
            variant="outline"
            className="border-indigo-200 bg-indigo-50/70 text-indigo-700 hover:border-indigo-300 hover:bg-indigo-100/70"
            onClick={() => openMarkdownDeliverable("report")}
          >
            <FileText className="h-3.5 w-3.5" />
            Báo cáo Audit (.md)
          </Button>
          <Button size="sm" variant="outline" onClick={() => openMarkdownDeliverable("it_ticket")}>
            <Wrench className="h-3.5 w-3.5" />
            Ticket IT (.md)
          </Button>
          <div className="mx-0.5 hidden h-4 w-px bg-slate-200 sm:block" />
          <a
            href={api.exportAuditPagesCsvUrl(projectId, runId)}
            className="inline-flex h-8 shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border border-slate-200 bg-slate-50/70 px-2.5 text-xs font-medium text-slate-700 transition hover:bg-slate-100"
          >
            <Download className="h-3 w-3" />
            Pages CSV
          </a>
          <a
            href={api.exportAuditLinksCsvUrl(projectId, runId)}
            className="inline-flex h-8 shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border border-slate-200 bg-slate-50/70 px-2.5 text-xs font-medium text-slate-700 transition hover:bg-slate-100"
          >
            <Download className="h-3 w-3" />
            Links CSV
          </a>
          <a
            href={api.exportAuditImagesCsvUrl(projectId, runId)}
            className="inline-flex h-8 shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border border-slate-200 bg-slate-50/70 px-2.5 text-xs font-medium text-slate-700 transition hover:bg-slate-100"
          >
            <Download className="h-3 w-3" />
            Images CSV
          </a>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-1.5 text-[11px]">
          {connectedBadges.map((b) => (
            <span
              key={b.name}
              className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 font-medium ${
                b.ok
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : b.configured
                    ? "border-amber-200 bg-amber-50 text-amber-800"
                    : "border-slate-200 bg-slate-50 text-slate-400"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  b.ok ? "bg-emerald-500" : b.configured ? "bg-amber-500" : "bg-slate-300"
                }`}
              />
              {b.name}
            </span>
          ))}
          {onNavigateToProjects && (
            <button
              type="button"
              onClick={onNavigateToProjects}
              className="ml-1 shrink-0 whitespace-nowrap font-medium text-indigo-600 hover:underline"
            >
              Kết nối
            </button>
          )}
        </div>
      </div>

      {/* Critical Alert: GSC 404 Traffic Bleed (only if > 0) */}
      {(sitemapRec?.gsc_404_bleed?.url_count || 0) > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-xs text-rose-950">
          <div>
            <strong className="text-rose-800">
              Chảy máu Traffic GSC 404: {sitemapRec?.gsc_404_bleed?.url_count} URL
            </strong>{" "}
            đang có{" "}
            <strong>{(sitemapRec?.gsc_404_bleed?.total_impressions || 0).toLocaleString("vi-VN")} hiển thị</strong>{" "}
            &amp;{" "}
            <strong>{(sitemapRec?.gsc_404_bleed?.total_clicks || 0).toLocaleString("vi-VN")} lượt nhấp</strong>{" "}
            nhưng trả lỗi 404/5xx.
          </div>
          <Button size="sm" variant="outline" onClick={() => onSelectPillar("crawl_index", "FAIL")}>
            Xem danh sách &amp; lập 301 →
          </Button>
        </div>
      )}

      {/* 2. 4 Clear Executive KPI Cards (One clean row — no duplicate metrics) */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <button
          type="button"
          onClick={() => onSelectPillar("", "FAIL")}
          className="rounded-xl border border-slate-200 bg-white p-4 text-left transition hover:border-indigo-300 hover:shadow-sm"
        >
          <p className="text-xs text-slate-500">Lỗi cần sửa</p>
          <div className="mt-1.5 flex items-baseline justify-between">
            <span className={`text-2xl font-bold tabular-nums ${failCount > 0 ? "text-rose-600" : "text-emerald-600"}`}>
              {failCount.toLocaleString("vi-VN")}
            </span>
            <span className="text-xs font-medium text-indigo-600">Chi tiết →</span>
          </div>
          <p className="mt-1 text-[11px] text-slate-500">
            {failGroups} nhóm lỗi · {result.entity_forensics?.money_pages_with_issues ?? 0} trang tiền bị lỗi
          </p>
        </button>

        <button
          type="button"
          onClick={() => onJumpToExplorer("urls")}
          className="rounded-xl border border-slate-200 bg-white p-4 text-left transition hover:border-indigo-300 hover:shadow-sm"
        >
          <p className="text-xs text-slate-500">URL đã quét</p>
          <div className="mt-1.5 flex items-baseline gap-1.5">
            <span className="text-2xl font-bold tabular-nums text-slate-900">
              {(result.fetched_url_count ?? 0).toLocaleString("vi-VN")}
            </span>
            <span className="text-xs text-slate-400">
              / {(result.known_url_count ?? 0).toLocaleString("vi-VN")}
            </span>
          </div>
          <p className="mt-1 text-[11px] text-slate-500">
            {hygiene && hygiene.collapsed_noise_urls > 0
              ? `Đã lọc gọn ${hygiene.collapsed_noise_urls.toLocaleString("vi-VN")} URL rác tham số`
              : `Độ phủ ${result.crawl_coverage_pct ?? 0}% · ${result.entity_forensics?.money_pages_count ?? 0} trang tiền`}
          </p>
        </button>

        <button
          type="button"
          onClick={() => onJumpToExplorer("waterfall")}
          className="rounded-xl border border-slate-200 bg-white p-4 text-left transition hover:border-indigo-300 hover:shadow-sm"
        >
          <p className="text-xs text-slate-500">Tốc độ (TTFB &amp; Cache)</p>
          <div className="mt-1.5 flex items-baseline gap-2">
            <span className="text-2xl font-bold tabular-nums text-slate-900">
              {arch?.ttfb_summary?.avg_ms != null ? `${arch.ttfb_summary.avg_ms} ms` : "—"}
            </span>
            {arch?.ttfb_summary?.p95_ms != null && (
              <span className="text-xs text-slate-500">P95: {arch.ttfb_summary.p95_ms} ms</span>
            )}
          </div>
          <p className="mt-1 text-[11px] text-slate-500">
            {result.asset_waterfall?.sitewide?.cf_dynamic_pct != null
              ? `CF Cache: ${result.asset_waterfall.sitewide.cf_dynamic_pct}% DYNAMIC`
              : `${arch?.ttfb_summary?.slow_count || 0} URL phản hồi chậm >1.8s`}
          </p>
        </button>

        <button
          type="button"
          onClick={() => onJumpToExplorer("media")}
          className="rounded-xl border border-slate-200 bg-white p-4 text-left transition hover:border-indigo-300 hover:shadow-sm"
        >
          <p className="text-xs text-slate-500">Ảnh WebP &amp; Liên kết</p>
          <div className="mt-1.5 flex items-baseline justify-between">
            <span className="text-2xl font-bold tabular-nums text-slate-900">
              {result.media_audit?.real_webp_pct != null
                ? `${result.media_audit.real_webp_pct}%`
                : `${result.media_audit?.unique_images ?? 0} ảnh`}
            </span>
            <Badge variant="outline" className="text-[10px]">
              WebP thực
            </Badge>
          </div>
          <p className="mt-1 text-[11px] text-slate-500">
            Nặng ≥200KB: {result.media_audit?.over_200kb_count ?? 0} · Link ngoài hỏng: {result.links_forensics?.external_broken_real_count ?? 0}
          </p>
        </button>
      </div>

      {/* 3. 6-Pillar Technical SEO & GEO Scorecard */}
      {pillars.length > 0 && (
        <section className="space-y-2.5">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">
              Sức khỏe theo 6 trụ cột Technical SEO &amp; GEO
            </h3>
            <span className="text-xs text-slate-500">Nhấn vào từng trụ cột để xem lỗi chi tiết</span>
          </div>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {pillars.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => onSelectPillar(p.id)}
                className={`group rounded-xl border p-3.5 text-left transition hover:shadow-sm ${
                  PILLAR_STYLES[p.status] || "border-slate-200 bg-white"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <p className="text-sm font-semibold text-slate-900 group-hover:text-indigo-700">
                    {p.name}
                  </p>
                  <Status value={p.status} />
                </div>
                <p className="mt-1 line-clamp-2 text-[11px] leading-4 text-slate-600">
                  {p.description}
                </p>
                <div className="mt-3 flex items-center justify-between border-t border-slate-200/70 pt-2 text-xs">
                  <div className="flex items-center gap-3 tabular-nums">
                    <span className={p.fail_count > 0 ? "font-semibold text-rose-700" : "text-slate-600"}>
                      {p.fail_count} lỗi
                    </span>
                    {p.review_count > 0 && (
                      <span className="text-amber-700">{p.review_count} cần kiểm tra</span>
                    )}
                  </div>
                  <ArrowRight className="h-3.5 w-3.5 text-indigo-600 transition-transform group-hover:translate-x-0.5" />
                </div>
              </button>
            ))}
          </div>
        </section>
      )}

      {/* 4. Top 5 Priority Issues (Actionable right away) */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-3">
          <CardTitle className="flex items-center gap-2 text-sm">
            <AlertOctagon className="h-4 w-4 text-rose-600" />
            Top ưu tiên xử lý ({Math.min(5, grouped.length)} / {grouped.length} nhóm)
          </CardTitle>
          <Button size="sm" variant="outline" onClick={() => onSelectPillar("")}>
            Xem tất cả lỗi →
          </Button>
        </CardHeader>
        <CardContent>
          {grouped.length === 0 ? (
            <div className="flex items-center gap-2 rounded-xl bg-emerald-50 p-4 text-xs text-emerald-800">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              Website không ghi nhận lỗi kỹ thuật nào trong phạm vi đã quét.
            </div>
          ) : (
            <div className="divide-y divide-slate-100 rounded-xl border border-slate-200">
              {grouped.slice(0, 5).map((g) => (
                <div
                  key={g.group_key}
                  className="flex flex-wrap items-center justify-between gap-3 p-3.5 text-xs hover:bg-slate-50"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Status value={g.severity} />
                      <span className="font-semibold text-slate-900">{g.title}</span>
                    </div>
                    <p className="text-slate-500">
                      <strong>{g.affected_count} URL</strong> · Phụ trách: {g.owner}
                      {g.observed_clicks > 0 && (
                        <> · {g.observed_clicks.toLocaleString("vi-VN")} clicks GSC</>
                      )}
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => onSelectPillar(g.pillar, g.check_status)}
                  >
                    Xem lỗi →
                  </Button>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* 5. Charts Row: Indexability & Click Depth */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Trạng thái Indexability</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {idxTotal > 0 ? (
              <>
                <div className="flex h-3.5 w-full overflow-hidden rounded-full bg-slate-100">
                  {INDEX_SEGMENTS.map((seg) => {
                    const val = idxBreakdown[seg.key] || 0;
                    if (!val) return null;
                    const pct = (val / idxTotal) * 100;
                    return (
                      <div
                        key={seg.key}
                        style={{ width: `${pct}%`, backgroundColor: seg.color }}
                        title={`${seg.label}: ${val} (${pct.toFixed(1)}%)`}
                      />
                    );
                  })}
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                  {INDEX_SEGMENTS.filter((seg) => (idxBreakdown[seg.key] || 0) > 0 || seg.key === "indexable").map((seg) => (
                    <div key={seg.key} className="rounded-lg bg-slate-50 p-2">
                      <div className="flex items-center gap-1.5 text-[11px] text-slate-600">
                        <span className="h-2 w-2 rounded-full" style={{ backgroundColor: seg.color }} />
                        <span className="truncate">{seg.label}</span>
                      </div>
                      <p className="mt-0.5 font-semibold tabular-nums text-slate-900">
                        {(idxBreakdown[seg.key] || 0).toLocaleString("vi-VN")}
                      </p>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="py-8 text-center text-xs text-slate-500">Chưa có dữ liệu Indexability.</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Độ sâu liên kết (Click Depth)</CardTitle>
          </CardHeader>
          <CardContent>
            {depthData.some((d) => d.count > 0) ? (
              <div className="h-44 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={depthData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis dataKey="bucket" tick={{ fontSize: 11, fill: "#475569" }} />
                    <YAxis tick={{ fontSize: 11, fill: "#64748b" }} allowDecimals={false} />
                    <Tooltip contentStyle={{ fontSize: 12, borderRadius: 10, borderColor: "#e2e8f0" }} />
                    <Bar dataKey="count" name="Số URL" radius={[6, 6, 0, 0]}>
                      {depthData.map((entry) => (
                        <Cell
                          key={entry.key}
                          fill={
                            entry.key === "4+"
                              ? "#f59e0b"
                              : entry.key === "unreachable"
                                ? "#ef4444"
                                : "#5b4bef"
                          }
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <p className="py-10 text-center text-xs text-slate-500">Chưa có dữ liệu Click Depth.</p>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Quick jump footer strip for Infra/Sitemap */}
      {(sitemapRec || result.wp_forensics || result.security_hygiene) && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50/70 px-4 py-2.5 text-xs text-slate-700">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span>
              <strong>Sitemap:</strong> {sitemapRec?.in_sitemap_total ?? 0} URL ({sitemapRec?.indexable_missing_from_sitemap ?? 0} trang sót)
            </span>
            {(sitemapRec?.duplicate_locs_count || 0) > 0 && (
              <span className="font-medium text-rose-700">
                · Trùng chéo Sitemap: {sitemapRec?.duplicate_locs_count}
              </span>
            )}
            {(result.wp_forensics?.published_missing_from_sitemap_count || 0) > 0 && (
              <span className="font-medium text-rose-700">
                · WP rớt Sitemap: {result.wp_forensics?.published_missing_from_sitemap_count}
              </span>
            )}
            {result.security_hygiene?.probe_xmlrpc?.exposed && (
              <span className="font-medium text-rose-700">· xmlrpc.php đang mở</span>
            )}
          </div>
          <button
            type="button"
            onClick={() => onJumpToExplorer("infra")}
            className="font-medium text-indigo-600 hover:underline"
          >
            Xem Hạ tầng, Sitemap &amp; Bảo mật →
          </button>
        </div>
      )}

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
