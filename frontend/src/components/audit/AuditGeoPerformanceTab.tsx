import { useState } from "react";
import {
  AlertTriangle,
  Bot,
  ExternalLink,
  Flame,
  History,
  ShieldCheck,
  Sparkles,
  TrendingDown,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { MonitoringLatestResponse, WebsiteAuditArtifact } from "@/types/api";
import { AuditTable } from "./AuditTable";
import { Status } from "./format";

type BusinessView =
  | "bleed"
  | "cannibal"
  | "decay"
  | "low_ctr"
  | "zombie"
  | "low_eng"
  | "tracking_gap"
  | "stale";

export function AuditGeoPerformanceTab({
  result,
  monitoringData,
  creatingJob,
  onQuickAction,
  onCreateChangeLog,
  onOpenUrl,
}: {
  result?: WebsiteAuditArtifact | null;
  monitoringData?: MonitoringLatestResponse;
  creatingJob: boolean;
  onQuickAction: (payload: { url: string; action: "REFRESH" | "MERGE"; keyword?: string }) => void;
  onCreateChangeLog: (body: { url: string; action_type: "NEW" | "REFRESH" | "MERGE"; notes?: string }) => void;
  onOpenUrl: (url: string) => void;
}) {
  const [botGroup, setBotGroup] = useState("all");
  const [bizView, setBizView] = useState<BusinessView>("bleed");

  if (!result) {
    return (
      <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/50 p-10 text-center text-sm text-slate-500">
        Chưa có dữ liệu GEO &amp; Hiệu suất. Nhấn <strong>Quét Audit Toàn Diện</strong> để phân tích AI Search, AI Referral (GA4) và đối chiếu GSC × GA4.
      </div>
    );
  }

  const geo = result.geo;
  const ef = result.entity_forensics;
  const cross = result.cross_audit;
  const aiRef = cross?.ai_referrals;
  const bleedRows = result.sitemap_reconciliation?.gsc_404_bleed?.top_urls || [];
  const cannibalRows = cross?.cannibalization || [];
  const decayRows = cross?.content_decay || [];
  const lowCtrRows = cross?.low_ctr_opportunities || [];
  const zombieRows = cross?.zombie_pages || [];
  const lowEngRows = cross?.low_engagement_pages || [];
  const gapRows = cross?.tracking_gaps || [];
  const staleRows = cross?.stale_content || [];
  const legacyPerfUrls = monitoringData?.perf_snapshot?.urls || [];

  const bots = (geo?.bot_matrix || []).filter(
    (b) => botGroup === "all" || (b.group || "search") === botGroup
  );
  const ext = geo?.extractability;
  const eeat = geo?.eeat_signals;

  return (
    <div className="space-y-6">
      {/* ==================== SECTION A: GEO & AI SEARCH READINESS ==================== */}
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
              <Sparkles className="h-4 w-4 text-indigo-600" />
              A. Sẵn sàng cho Tìm kiếm AI (GEO) &amp; Lưu lượng AI thực tế từ GA4
            </h3>
            <p className="text-xs text-slate-500">
              Tách biệt rõ AI Search (cần mở) vs AI Training (chủ site tự chọn), đo khả năng trích xuất SSR và đối chiếu khách đến từ ChatGPT, Perplexity, Gemini, Claude.
            </p>
          </div>
        </div>

        {/* Row A1: SSR Extractability + Entity/E-E-A-T + AI Referral GA4 Summary */}
        <div className="grid gap-4 lg:grid-cols-3">
          {/* Card 1: AI Extractability */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-xs font-bold uppercase tracking-wide text-slate-600">
                Khả năng AI đọc HTML (SSR)
              </CardTitle>
            </CardHeader>
            <CardContent className="grid grid-cols-2 gap-2 text-xs">
              <div className="rounded-lg bg-emerald-50/70 p-2.5">
                <span className="text-[11px] text-emerald-800">Sẵn sàng SSR</span>
                <p className="mt-0.5 text-xl font-bold tabular-nums text-emerald-900">
                  {ext ? `${ext.ssr_ready_pct}%` : "—"}
                </p>
                <span className="text-[10px] text-emerald-700">
                  {ext ? `${ext.ssr_ready_count}/${ext.indexable_html_count} trang` : ""}
                </span>
              </div>
              <div className={`rounded-lg p-2.5 ${(ext?.js_shell_count || 0) > 0 ? "bg-rose-50 text-rose-900" : "bg-slate-50"}`}>
                <span className="text-[11px] text-slate-500">Trang JS Shell</span>
                <p className="mt-0.5 text-xl font-bold tabular-nums">{ext?.js_shell_count ?? 0}</p>
                <span className="text-[10px] text-slate-500">AI bot khó đọc</span>
              </div>
              <div className="rounded-lg bg-slate-50 p-2.5">
                <span className="text-[11px] text-slate-500">Chặn Snippet/AI</span>
                <p className="mt-0.5 font-bold tabular-nums text-amber-700">{ext?.snippet_restricted_count ?? 0} trang</p>
              </div>
              <div className="rounded-lg bg-slate-50 p-2.5">
                <span className="text-[11px] text-slate-500">File /llms.txt</span>
                <p className="mt-0.5 font-bold text-slate-900">
                  {ef?.llms_txt_quality?.js_polluted ? "Lẫn mã JS" : ef?.llms_txt_quality?.status || geo?.llms_txt?.status || "—"}
                </p>
              </div>
            </CardContent>
          </Card>

          {/* Card 2: Entity & E-E-A-T */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-600">
                <ShieldCheck className="h-3.5 w-3.5 text-indigo-600" />
                Thực thể, NAP &amp; Tín hiệu E-E-A-T
              </CardTitle>
            </CardHeader>
            <CardContent className="grid grid-cols-2 gap-2 text-xs">
              <div className={`rounded-lg p-2.5 ${(ef?.misclassified_person_org_count || 0) > 0 ? "bg-rose-50 text-rose-900" : "bg-slate-50"}`}>
                <span className="text-[11px] text-slate-500">Sai #person / Admin</span>
                <p className="mt-0.5 text-lg font-bold tabular-nums">{ef?.misclassified_person_org_count ?? 0}</p>
              </div>
              <div className={`rounded-lg p-2.5 ${ef?.nap_conflict ? "bg-rose-50 text-rose-900" : "bg-emerald-50/50 text-emerald-900"}`}>
                <span className="text-[11px] text-slate-500">Hotline NAP</span>
                <p className="mt-0.5 text-base font-bold">{ef?.nap_conflict ? "Xung đột" : "Nhất quán"}</p>
              </div>
              <div className="rounded-lg bg-slate-50 p-2.5">
                <span className="text-[11px] text-slate-500">Tác giả / Kiểm duyệt</span>
                <p className="mt-0.5 font-bold tabular-nums">
                  {eeat?.pages_with_author ?? 0} / {eeat?.pages_with_reviewer ?? 0}
                </p>
              </div>
              <div className={`rounded-lg p-2.5 ${(ef?.generic_author_pct || 0) >= 60 ? "bg-amber-50 text-amber-900" : "bg-slate-50"}`}>
                <span className="text-[11px] text-slate-500">Tác giả chung (admin)</span>
                <p className="mt-0.5 font-bold tabular-nums">
                  {ef?.generic_author_pct != null ? `${ef.generic_author_pct}%` : "—"}
                </p>
              </div>
            </CardContent>
          </Card>

          {/* Card 3: GA4 AI Referral Traffic */}
          <Card className="border-indigo-200/80 bg-gradient-to-br from-indigo-50/40 to-white">
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-indigo-800">
                <Bot className="h-3.5 w-3.5 text-indigo-600" />
                Khách từ AI Search thực tế (GA4)
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2.5 text-xs">
              {aiRef && aiRef.total_sessions > 0 ? (
                <>
                  <div className="flex items-baseline justify-between">
                    <div>
                      <p className="text-2xl font-bold tabular-nums text-indigo-900">
                        {aiRef.total_sessions.toLocaleString("vi-VN")}
                      </p>
                      <span className="text-[11px] text-slate-500">phiên truy cập từ AI (kỳ audit)</span>
                    </div>
                    <div className="text-right">
                      <p className="text-base font-bold tabular-nums text-emerald-700">{aiRef.total_conversions}</p>
                      <span className="text-[11px] text-slate-500">chuyển đổi</span>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {aiRef.by_platform.map((p) => (
                      <Badge key={p.platform} variant="outline" className="bg-white text-[10px]">
                        {p.platform}: <strong className="ml-1">{p.sessions}</strong>
                      </Badge>
                    ))}
                  </div>
                  {aiRef.landings_with_issues > 0 && (
                    <p className="rounded-lg bg-rose-50 px-2.5 py-1.5 text-[11px] font-medium text-rose-800">
                      Có {aiRef.landings_with_issues} trang đích nhận khách AI đang dính lỗi kỹ thuật/thiếu Schema!
                    </p>
                  )}
                </>
              ) : (
                <p className="py-4 text-xs leading-5 text-slate-500">
                  {aiRef?.status === "GA4_NOT_CONNECTED"
                    ? "Kết nối GA4 cho dự án để tự động theo dõi khách từ ChatGPT, Perplexity, Gemini, Claude & Copilot."
                    : "Chưa ghi nhận phiên truy cập từ ChatGPT / Perplexity / Gemini trong kỳ dữ liệu GA4 vừa quét."}
                </p>
              )}
            </CardContent>
          </Card>
        </div>

        {/* AI Referral Landing Pages Table (if available) */}
        {aiRef && aiRef.top_landings.length > 0 && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Trang đích đang nhận khách từ AI Search (GA4 × Kiểm tra kỹ thuật)</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <table className="w-full min-w-[680px] text-left text-xs">
                <thead className="border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Nền tảng AI</th>
                    <th className="px-2 py-2">Trang đích</th>
                    <th className="px-2 py-2 text-right">Phiên</th>
                    <th className="px-2 py-2 text-right">Tương tác</th>
                    <th className="px-2 py-2 text-right">HTTP / TTFB</th>
                    <th className="py-2 pl-2">Tình trạng kỹ thuật</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {aiRef.top_landings.slice(0, 20).map((row, idx) => (
                    <tr key={`${row.platform}-${row.url}-${idx}`} className="hover:bg-slate-50">
                      <td className="py-2.5 pr-3 font-semibold text-slate-800">{row.platform}</td>
                      <td className="max-w-xs px-2 py-2.5">
                        <button type="button" onClick={() => onOpenUrl(row.url)} className="truncate block max-w-xs text-indigo-700 hover:underline">
                          {row.url}
                        </button>
                      </td>
                      <td className="px-2 py-2.5 text-right font-bold tabular-nums">{row.sessions}</td>
                      <td className="px-2 py-2.5 text-right tabular-nums">{row.engagement_rate_pct}%</td>
                      <td className="px-2 py-2.5 text-right tabular-nums text-slate-600">
                        {row.http_status ?? "—"} {row.ttfb_ms ? `· ${Math.round(row.ttfb_ms)}ms` : ""}
                      </td>
                      <td className="py-2.5 pl-2">
                        {row.problems.length === 0 ? (
                          <Badge variant="success" className="text-[10px]">Sẵn sàng tốt</Badge>
                        ) : (
                          <div className="flex flex-wrap gap-1">
                            {row.problems.map((pr) => (
                              <Badge key={pr} variant="destructive" className="text-[10px]">{pr}</Badge>
                            ))}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        )}

        {/* 3-Tier AI Bot Matrix */}
        {geo && (geo.bot_matrix?.length || 0) > 0 && (
          <Card>
            <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-3">
              <div>
                <CardTitle className="flex items-center gap-2 text-sm">
                  <Bot className="h-4 w-4 text-indigo-600" />
                  Ma trận 3 tầng AI Crawler (Robots.txt)
                </CardTitle>
                <p className="mt-0.5 text-xs text-slate-500">
                  Mở nhóm <strong>Search &amp; Live Fetch</strong> để lên AI Search; nhóm <strong>Training</strong> do chủ site tự quyết (không trừ điểm).
                </p>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {[
                  ["all", "Tất cả"],
                  ["search", "Tầng 1 · Search"],
                  ["user_fetch", "Tầng 2 · Live Fetch"],
                  ["training", "Tầng 3 · Training"],
                ].map(([id, name]) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setBotGroup(id)}
                    className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                      botGroup === id ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                    }`}
                  >
                    {name}
                  </button>
                ))}
              </div>
            </CardHeader>
            <CardContent>
              <AuditTable
                name="geo-bots"
                rows={bots}
                search={false}
                pageSize={20}
                columns={[
                  {
                    title: "Bot",
                    render: (r) => (
                      <div>
                        <span className="font-semibold text-slate-900">{r.bot}</span>
                        <span className="ml-1.5 text-[11px] text-slate-500">({r.purpose})</span>
                      </div>
                    ),
                    value: (r) => r.bot,
                  },
                  {
                    title: "Phân tầng",
                    render: (r) => (
                      <Badge variant={r.group === "training" ? "secondary" : "info"}>
                        {r.group === "training" ? "Training (Tự chọn)" : r.group === "user_fetch" ? "Live Fetch" : "Search & AI"}
                      </Badge>
                    ),
                    value: (r) => r.group || "search",
                  },
                  {
                    title: "Trạng thái Robots.txt",
                    render: (r) =>
                      r.blocked_urls > 0 ? (
                        <Badge variant={r.group === "training" ? "outline" : "destructive"}>
                          Bị chặn {r.blocked_urls} URL
                        </Badge>
                      ) : r.allowed_urls > 0 ? (
                        <Badge variant="success">Cho phép ({r.allowed_urls} URL)</Badge>
                      ) : (
                        <Status value="UNKNOWN" />
                      ),
                    value: (r) => r.blocked_urls,
                  },
                  {
                    title: "Ý nghĩa",
                    render: (r) => <span className="text-[11px] text-slate-600">{r.interpretation}</span>,
                    value: (r) => r.interpretation,
                  },
                ]}
              />
            </CardContent>
          </Card>
        )}
      </div>

      {/* ==================== SECTION B: GSC × GA4 BUSINESS CROSS-AUDIT ==================== */}
      <div className="space-y-4 border-t border-slate-200 pt-6">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <TrendingDown className="h-4 w-4 text-rose-600" />
            B. Chẩn đoán Hiệu suất &amp; Cơ hội kinh doanh (Đối chiếu GSC × GA4 × WordPress)
          </h3>
          <p className="text-xs text-slate-500">
            Phát hiện trực tiếp chỗ đang mất traffic/chuyển đổi và cơ hội tăng click nhanh nhất mà không cần viết bài mới.
          </p>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {(
            [
              ["bleed", `404 Chảy máu Traffic (${bleedRows.length})`],
              ["cannibal", `Ăn thịt từ khóa (${cannibalRows.length})`],
              ["decay", `Tụt hạng sâu (${decayRows.length || legacyPerfUrls.length})`],
              ["low_ctr", `Top 10 CTR thấp (${lowCtrRows.length})`],
              ["zombie", `Zombie Pages (${zombieRows.length})`],
              ["low_eng", `Tương tác thấp GA4 (${lowEngRows.length})`],
              ["tracking_gap", `Thiếu mã GA4 (${gapRows.length})`],
              ["stale", `Bài lâu chưa cập nhật (${staleRows.length})`],
            ] as [BusinessView, string][]
          ).map(([id, labelText]) => (
            <button
              key={id}
              type="button"
              onClick={() => setBizView(id)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                bizView === id
                  ? "bg-slate-900 text-white"
                  : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
              }`}
            >
              {labelText}
            </button>
          ))}
        </div>

        {/* 1. 404 Traffic Bleed */}
        {bizView === "bleed" && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <Flame className="h-4 w-4 text-rose-600" />
                URL đang có hiển thị / lượt bấm trên Google nhưng trả 404/5xx (Cứu ngay!)
              </CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {bleedRows.length === 0 ? (
                <p className="py-8 text-center text-xs text-slate-500">Không phát hiện URL nào đang có traffic GSC bị lỗi 404/5xx.</p>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-[11px] text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">URL bị lỗi</th>
                      <th className="px-2 py-2">HTTP</th>
                      <th className="px-2 py-2 text-right">Hiển thị GSC</th>
                      <th className="px-2 py-2 text-right">Clicks GSC</th>
                      <th className="py-2 pl-2 text-right">Chi tiết</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {bleedRows.map((r) => (
                      <tr key={r.url} className="hover:bg-slate-50">
                        <td className="max-w-md py-2.5 pr-3">
                          <button type="button" onClick={() => onOpenUrl(r.url)} className="break-all text-left font-medium text-indigo-700 hover:underline">
                            {r.url}
                          </button>
                        </td>
                        <td className="px-2 py-2.5"><Badge variant="destructive">{r.status_code}</Badge></td>
                        <td className="px-2 py-2.5 text-right font-bold tabular-nums">{r.impressions.toLocaleString("vi-VN")}</td>
                        <td className="px-2 py-2.5 text-right font-bold tabular-nums text-rose-700">{r.clicks.toLocaleString("vi-VN")}</td>
                        <td className="py-2.5 pl-2 text-right">
                          <Button size="sm" variant="outline" onClick={() => onOpenUrl(r.url)}>Xem URL</Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        )}

        {/* 2. Cannibalization */}
        {bizView === "cannibal" && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Cụm từ khóa bị nhiều URL tự cạnh tranh trên GSC</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {cannibalRows.length === 0 ? (
                <p className="py-8 text-center text-xs text-slate-500">Không phát hiện cụm từ khóa bị ăn thịt đáng kể (hoặc chưa kết nối GSC API live).</p>
              ) : (
                <table className="w-full min-w-[720px] text-left text-xs">
                  <thead className="border-b border-slate-200 text-[11px] text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">Từ khóa GSC</th>
                      <th className="px-2 py-2">URL Chính (Top 1)</th>
                      <th className="px-2 py-2">URL Cạnh tranh (Top 2)</th>
                      <th className="px-2 py-2 text-right">Tổng hiển thị</th>
                      <th className="py-2 pl-2 text-right">Hành động</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {cannibalRows.map((c, idx) => (
                      <tr key={`${c.query}-${idx}`} className="hover:bg-slate-50">
                        <td className="py-2.5 pr-3 font-semibold text-slate-900">{c.query}</td>
                        <td className="max-w-xs px-2 py-2.5">
                          <button type="button" onClick={() => onOpenUrl(c.primary_url)} className="truncate block max-w-xs text-indigo-700 hover:underline">
                            {c.primary_url}
                          </button>
                        </td>
                        <td className="max-w-xs px-2 py-2.5">
                          <button type="button" onClick={() => onOpenUrl(c.competing_url)} className="truncate block max-w-xs text-rose-700 hover:underline">
                            {c.competing_url}
                          </button>
                          <span className="text-[10px] text-slate-500">chiếm {c.secondary_share_pct}% hiển thị</span>
                        </td>
                        <td className="px-2 py-2.5 text-right font-bold tabular-nums">{c.total_impressions.toLocaleString("vi-VN")}</td>
                        <td className="py-2.5 pl-2 text-right">
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={creatingJob}
                            onClick={() => onQuickAction({ url: c.primary_url, action: "MERGE", keyword: c.query })}
                          >
                            Gộp ở Module 2
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        )}

        {/* 3. Content Decay */}
        {bizView === "decay" && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Bài viết bị suy giảm Clicks / Tụt thứ hạng so với kỳ trước</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {decayRows.length === 0 ? (
                <p className="py-8 text-center text-xs text-slate-500">Chưa phát hiện trang tụt hạng sâu trong kỳ đối chiếu GSC.</p>
              ) : (
                <table className="w-full min-w-[700px] text-left text-xs">
                  <thead className="border-b border-slate-200 text-[11px] text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">URL</th>
                      <th className="px-2 py-2 text-right">Clicks (Kỳ trước → Nay)</th>
                      <th className="px-2 py-2 text-right">Biến động</th>
                      <th className="px-2 py-2 text-right">Vị trí TB</th>
                      <th className="py-2 pl-2 text-right">Hành động</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {decayRows.map((r) => (
                      <tr key={r.url} className="hover:bg-slate-50">
                        <td className="max-w-sm py-2.5 pr-3">
                          <button type="button" onClick={() => onOpenUrl(r.url)} className="truncate block max-w-sm font-medium text-indigo-700 hover:underline">
                            {r.url}
                          </button>
                        </td>
                        <td className="px-2 py-2.5 text-right tabular-nums">
                          {r.prev_clicks} → <strong>{r.current_clicks}</strong>
                        </td>
                        <td className="px-2 py-2.5 text-right font-bold tabular-nums text-rose-600">{r.clicks_change_pct}%</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">
                          {r.current_pos ? `#${r.current_pos}` : "—"}{" "}
                          {r.pos_delta > 0 && <span className="text-rose-600">(+{r.pos_delta})</span>}
                        </td>
                        <td className="py-2.5 pl-2 text-right space-x-1.5">
                          <Button size="sm" variant="outline" disabled={creatingJob} onClick={() => onQuickAction({ url: r.url, action: "REFRESH" })}>
                            Làm mới (M2)
                          </Button>
                          <Button size="sm" variant="ghost" onClick={() => onCreateChangeLog({ url: r.url, action_type: "REFRESH", notes: `Decay ${r.clicks_change_pct}%` })}>
                            <History className="h-3.5 w-3.5" />
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        )}

        {/* 4. High Imp Low CTR */}
        {bizView === "low_ctr" && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Cơ hội Quick Win: Đứng Top 10 nhiều hiển thị nhưng CTR thấp</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {lowCtrRows.length === 0 ? (
                <p className="py-8 text-center text-xs text-slate-500">Không có URL Top 10 nào bị CTR thấp bất thường.</p>
              ) : (
                <table className="w-full min-w-[680px] text-left text-xs">
                  <thead className="border-b border-slate-200 text-[11px] text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">URL &amp; Title hiện tại</th>
                      <th className="px-2 py-2 text-right">Vị trí</th>
                      <th className="px-2 py-2 text-right">Hiển thị</th>
                      <th className="px-2 py-2 text-right">CTR thực / Chuẩn</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {lowCtrRows.map((r) => (
                      <tr key={r.url} className="hover:bg-slate-50">
                        <td className="max-w-md py-2.5 pr-3">
                          <button type="button" onClick={() => onOpenUrl(r.url)} className="truncate block max-w-md font-medium text-indigo-700 hover:underline">
                            {r.url}
                          </button>
                          <p className="mt-0.5 truncate text-[11px] text-slate-500">{r.title || "—"}</p>
                        </td>
                        <td className="px-2 py-2.5 text-right font-bold tabular-nums">#{r.position}</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">{r.impressions.toLocaleString("vi-VN")}</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">
                          <span className="font-bold text-amber-700">{r.ctr_pct}%</span>
                          <span className="text-slate-400"> / ≥ {r.expected_ctr_pct}%</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        )}

        {/* 5. Zombie Pages */}
        {bizView === "zombie" && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Trang 'Xác sống' (Đăng &gt; 6 tháng, 0 Click GSC &amp; ≤ 5 phiên GA4)</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {zombieRows.length === 0 ? (
                <p className="py-8 text-center text-xs text-slate-500">Chưa phát hiện nhóm Zombie Pages đáng lo ngại.</p>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-[11px] text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">URL</th>
                      <th className="px-2 py-2">Loại WP</th>
                      <th className="px-2 py-2 text-right">Tuổi bài</th>
                      <th className="px-2 py-2 text-right">Số từ</th>
                      <th className="px-2 py-2 text-right">GA4 / GSC Imp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {zombieRows.map((r) => (
                      <tr key={r.url} className="hover:bg-slate-50">
                        <td className="max-w-md py-2.5 pr-3">
                          <button type="button" onClick={() => onOpenUrl(r.url)} className="truncate block max-w-md text-indigo-700 hover:underline">
                            {r.url}
                          </button>
                        </td>
                        <td className="px-2 py-2.5 text-slate-600">{r.wp_type}</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">{r.age_days ? `${r.age_days} ngày` : ">180 ngày"}</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">{r.word_count} từ</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">{r.ga4_sessions} phiên · {r.gsc_impressions} imp</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        )}

        {/* 6. Low Engagement */}
        {bizView === "low_eng" && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Trang nhiều Traffic nhưng Engagement Rate thấp (&lt; 30% trên GA4)</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {lowEngRows.length === 0 ? (
                <p className="py-8 text-center text-xs text-slate-500">Không có trang traffic cao nào bị Engagement Rate dưới 30%.</p>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-[11px] text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">URL</th>
                      <th className="px-2 py-2 text-right">Phiên GA4</th>
                      <th className="px-2 py-2 text-right">Engagement Rate</th>
                      <th className="px-2 py-2 text-right">TTFB</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {lowEngRows.map((r) => (
                      <tr key={r.url} className="hover:bg-slate-50">
                        <td className="max-w-md py-2.5 pr-3">
                          <button type="button" onClick={() => onOpenUrl(r.url)} className="truncate block max-w-md text-indigo-700 hover:underline">
                            {r.url}
                          </button>
                        </td>
                        <td className="px-2 py-2.5 text-right font-bold tabular-nums">{r.sessions.toLocaleString("vi-VN")}</td>
                        <td className="px-2 py-2.5 text-right font-bold tabular-nums text-rose-600">{r.engagement_rate_pct}%</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">{r.ttfb_ms ? `${Math.round(r.ttfb_ms)} ms` : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        )}

        {/* 7. GA4 Tracking Gap */}
        {bizView === "tracking_gap" && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <AlertTriangle className="h-4 w-4 text-amber-600" />
                Lỗ hổng đo lường GA4 (Có Click GSC nhưng 0 phiên GA4)
              </CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {gapRows.length === 0 ? (
                <p className="py-8 text-center text-xs text-slate-500">Không phát hiện trang có click GSC bị mất dấu trên GA4.</p>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-[11px] text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">URL</th>
                      <th className="px-2 py-2 text-right">Clicks GSC</th>
                      <th className="px-2 py-2 text-right">Hiển thị GSC</th>
                      <th className="px-2 py-2 text-right">Phiên GA4</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {gapRows.map((r) => (
                      <tr key={r.url} className="hover:bg-slate-50">
                        <td className="max-w-md py-2.5 pr-3">
                          <button type="button" onClick={() => onOpenUrl(r.url)} className="inline-flex items-center gap-1 text-indigo-700 hover:underline">
                            {r.url} <ExternalLink className="h-3 w-3 opacity-50" />
                          </button>
                        </td>
                        <td className="px-2 py-2.5 text-right font-bold tabular-nums">{r.gsc_clicks}</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">{r.gsc_impressions}</td>
                        <td className="px-2 py-2.5 text-right font-bold text-rose-600">0</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        )}

        {/* 8. Stale Content */}
        {bizView === "stale" && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Trang quan trọng đã hơn 12 tháng chưa cập nhật (WordPress dateModified)</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {staleRows.length === 0 ? (
                <p className="py-8 text-center text-xs text-slate-500">Không có trang trụ cột nào quá 12 tháng chưa cập nhật.</p>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-[11px] text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">URL</th>
                      <th className="px-2 py-2">Cập nhật cuối</th>
                      <th className="px-2 py-2 text-right">Tuổi nội dung</th>
                      <th className="px-2 py-2 text-right">Clicks GSC</th>
                      <th className="py-2 pl-2 text-right">Hành động</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {staleRows.map((r) => (
                      <tr key={r.url} className="hover:bg-slate-50">
                        <td className="max-w-md py-2.5 pr-3">
                          <button type="button" onClick={() => onOpenUrl(r.url)} className="truncate block max-w-md text-indigo-700 hover:underline">
                            {r.url}
                          </button>
                          {r.is_money_page && <Badge variant="warning" className="mt-0.5 text-[10px]">Money Page</Badge>}
                        </td>
                        <td className="px-2 py-2.5 tabular-nums text-slate-600">{r.modified_at}</td>
                        <td className="px-2 py-2.5 text-right font-semibold tabular-nums text-amber-700">{r.age_days} ngày</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">{r.gsc_clicks}</td>
                        <td className="py-2.5 pl-2 text-right">
                          <Button size="sm" variant="outline" disabled={creatingJob} onClick={() => onQuickAction({ url: r.url, action: "REFRESH" })}>
                            Cập nhật (M2)
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}
