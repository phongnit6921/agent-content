import { useState } from "react";
import {
  AlertTriangle,
  Check,
  ClipboardCopy,
  Download,
  Eye,
  FileText,
  History,
  Plus,
  Sparkles,
  TrendingDown,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { cn, formatNumber } from "@/lib/utils";
import type { MonitoringLatestResponse, WebsiteAuditArtifact } from "@/types/api";
import { AuditTable } from "./AuditTable";
import { Status } from "./format";

type PerfSubTab = "decay" | "changelog" | "competitors" | "report";

export function AuditPerformanceTab({
  monitoringData,
  auditArtifact,
  creatingJob,
  creatingLog,
  onQuickAction,
  onCreateChangeLog,
  onOpenUrl,
}: {
  monitoringData?: MonitoringLatestResponse;
  auditArtifact?: WebsiteAuditArtifact | null;
  creatingJob: boolean;
  creatingLog: boolean;
  onQuickAction: (payload: { url: string; action: "REFRESH" | "MERGE" | "NEW_COMPETITOR_GAP"; keyword?: string }) => void;
  onCreateChangeLog: (body: { url: string; action_type: "NEW" | "REFRESH" | "MERGE"; notes?: string }) => void;
  onOpenUrl: (url: string) => void;
}) {
  const [sub, setSub] = useState<PerfSubTab>("decay");
  const [newLogUrl, setNewLogUrl] = useState("");
  const [newLogAction, setNewLogAction] = useState<"NEW" | "REFRESH" | "MERGE">("REFRESH");
  const [newLogNotes, setNewLogNotes] = useState("");
  const [copiedReport, setCopiedReport] = useState(false);

  const perfUrls = monitoringData?.perf_snapshot?.urls || [];
  const compDiffs = monitoringData?.competitor_diffs || [];
  const changeEntries = monitoringData?.change_log?.entries || [];
  const weeklyMd = monitoringData?.weekly_report_markdown || "";
  const weeklyDate = monitoringData?.weekly_report_date;
  const activeAudit = auditArtifact || monitoringData?.tech_audit;

  const techBlockersFor = (url: string) => {
    const clean = url.replace(/\/$/, "");
    return (activeAudit?.issues || []).filter(
      (i) =>
        ["CRITICAL", "HIGH"].includes(i.severity) &&
        (i.check_status || "FAIL") === "FAIL" &&
        ["HTTP_ERROR", "INDEXABILITY", "REDIRECT_CHAIN"].includes(i.category) &&
        i.url.replace(/\/$/, "") === clean
    );
  };

  const flagBadge = (flag: string) => {
    if (flag === "CRITICAL_DROP") return <Badge variant="destructive">Tụt mạnh</Badge>;
    if (flag === "CONTENT_DECAY") return <Badge variant="warning">Giảm hiệu quả</Badge>;
    if (flag === "QUICK_WIN") return <Badge variant="info">Cơ hội tăng nhanh</Badge>;
    if (flag === "CANNIBALIZATION") return <Badge variant="destructive">Trùng từ khóa</Badge>;
    if (flag === "INSUFFICIENT_DATA") return <Badge variant="secondary">Thiếu kỳ trước</Badge>;
    return <Badge variant="success">Ổn định</Badge>;
  };

  function handleLogSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!newLogUrl.trim()) return;
    onCreateChangeLog({ url: newLogUrl.trim(), action_type: newLogAction, notes: newLogNotes.trim() });
    setNewLogUrl("");
    setNewLogNotes("");
  }

  async function copyWeeklyReport() {
    if (!weeklyMd) return;
    try {
      await navigator.clipboard.writeText(weeklyMd);
      setCopiedReport(true);
      setTimeout(() => setCopiedReport(false), 1800);
    } catch {
      // Ignore clipboard failure
    }
  }

  function downloadWeeklyReport() {
    if (!weeklyMd) return;
    const blob = new Blob([weeklyMd], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `seo-weekly-report-${weeklyDate || "latest"}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const totalNewCompUrls = compDiffs.reduce((s, d) => s + d.new_urls_detected.length, 0);

  return (
    <div className="space-y-4">
      {/* 4 Clean Sub-tabs */}
      <div className="flex flex-wrap gap-1.5">
        {(
          [
            ["decay", `Hiệu suất GSC/GA4 (${perfUrls.length})`, TrendingDown],
            ["changelog", `Change Log 14/30/60D (${changeEntries.length})`, History],
            ["competitors", `Radar Đối thủ (${totalNewCompUrls})`, Eye],
            ["report", "Báo cáo tuần", FileText],
          ] as const
        ).map(([id, title, Icon]) => (
          <button
            key={id}
            type="button"
            onClick={() => setSub(id)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
              sub === id
                ? "bg-slate-900 text-white"
                : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            {title}
          </button>
        ))}
      </div>

      {/* 1. PERFORMANCE DECAY & QUICK WINS */}
      {sub === "decay" && (
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Biến động Lượt nhấp &amp; Thứ hạng (GSC / GA4)</CardTitle>
            <CardDescription className="text-xs">
              Tự động cảnh báo nếu URL đang có lỗi kỹ thuật nghiêm trọng (HTTP/Noindex/Redirect) để sửa trước khi tối ưu lại nội dung.
            </CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            {perfUrls.length === 0 ? (
              <p className="py-10 text-center text-xs text-slate-500">
                Chưa có dữ liệu hiệu suất tuần. Chọn <strong>Cập nhật Hiệu suất &amp; Đối thủ tuần</strong> trong menu nút Chạy Audit.
              </p>
            ) : (
              <table className="w-full min-w-[760px] text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 font-semibold text-slate-500">
                    <th className="py-2.5 pr-3">URL</th>
                    <th className="px-2 py-2.5">Trạng thái</th>
                    <th className="px-2 py-2.5 text-right">Clicks (kỳ này / trước)</th>
                    <th className="px-2 py-2.5 text-right">Biến động</th>
                    <th className="px-2 py-2.5 text-right">Vị trí TB</th>
                    <th className="py-2.5 pl-2 text-right">Hành động</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {perfUrls.map((u) => {
                    const blockers = techBlockersFor(u.url);
                    return (
                      <tr key={u.url} className="hover:bg-slate-50">
                        <td className="max-w-sm py-3 pr-3">
                          <button
                            type="button"
                            onClick={() => onOpenUrl(u.url)}
                            className="block max-w-sm truncate text-left font-medium text-indigo-700 hover:underline"
                          >
                            {u.url}
                          </button>
                          {u.is_core_or_pillar && (
                            <Badge variant="outline" className="mt-1 text-[10px]">
                              Trang cốt lõi
                            </Badge>
                          )}
                        </td>
                        <td className="px-2 py-3">{flagBadge(u.flag)}</td>
                        <td className="px-2 py-3 text-right tabular-nums text-slate-700">
                          <strong>{formatNumber(u.current_clicks)}</strong> / {formatNumber(u.prev_clicks)}
                        </td>
                        <td
                          className={cn(
                            "px-2 py-3 text-right font-semibold tabular-nums",
                            u.clicks_change_pct >= 0 ? "text-emerald-600" : "text-rose-600"
                          )}
                        >
                          {u.clicks_change_pct >= 0 ? "+" : ""}
                          {u.clicks_change_pct.toFixed(1)}%
                        </td>
                        <td className="px-2 py-3 text-right tabular-nums text-slate-700">
                          #{u.current_avg_pos.toFixed(1)}{" "}
                          <span className={cn("text-[11px]", u.pos_delta > 0 ? "text-rose-600" : "text-emerald-600")}>
                            ({u.pos_delta > 0 ? `+${u.pos_delta.toFixed(1)}` : u.pos_delta.toFixed(1)})
                          </span>
                        </td>
                        <td className="py-3 pl-2 text-right">
                          {blockers.length > 0 ? (
                            <Button
                              size="sm"
                              variant="outline"
                              className="border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100"
                              onClick={() => onOpenUrl(u.url)}
                            >
                              <AlertTriangle className="h-3.5 w-3.5" />
                              Sửa {blockers.length} lỗi kỹ thuật trước
                            </Button>
                          ) : (
                            u.flag !== "HEALTHY" &&
                            u.flag !== "INSUFFICIENT_DATA" && (
                              <Button
                                size="sm"
                                variant={
                                  u.flag === "CRITICAL_DROP" || u.flag === "CONTENT_DECAY" ? "default" : "outline"
                                }
                                disabled={creatingJob}
                                onClick={() =>
                                  onQuickAction({
                                    url: u.url,
                                    action: u.flag === "CANNIBALIZATION" ? "MERGE" : "REFRESH",
                                  })
                                }
                              >
                                <Sparkles className="h-3.5 w-3.5" />
                                {u.flag === "CANNIBALIZATION" ? "Hợp nhất bài" : "Cập nhật bài"}
                              </Button>
                            )
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>
      )}

      {/* 2. CHANGE LOG 14D / 30D / 60D */}
      {sub === "changelog" && (
        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">Ghi nhận thay đổi để đo hiệu quả 14 / 30 / 60 ngày</CardTitle>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleLogSubmit} className="flex flex-wrap items-center gap-2">
                <Input
                  className="min-w-[260px] flex-1"
                  placeholder="https://domain.vn/bai-viet-vua-cap-nhat/"
                  value={newLogUrl}
                  onChange={(e) => setNewLogUrl(e.target.value)}
                  required
                />
                <Select
                  className="w-36"
                  value={newLogAction}
                  onChange={(e) => setNewLogAction(e.target.value as "NEW" | "REFRESH" | "MERGE")}
                >
                  <option value="REFRESH">REFRESH</option>
                  <option value="NEW">NEW</option>
                  <option value="MERGE">MERGE</option>
                </Select>
                <Input
                  className="w-56"
                  placeholder="Ghi chú thay đổi (tùy chọn)"
                  value={newLogNotes}
                  onChange={(e) => setNewLogNotes(e.target.value)}
                />
                <Button size="sm" type="submit" disabled={creatingLog}>
                  <Plus className="h-3.5 w-3.5" />
                  {creatingLog ? "Đang lưu…" : "Ghi nhận"}
                </Button>
              </form>
            </CardContent>
          </Card>

          <AuditTable
            name="change-log-14-30-60d"
            rows={changeEntries}
            empty="Chưa có URL nào trong Change Log."
            columns={[
              {
                title: "URL & Hành động",
                render: (r) => (
                  <div>
                    <button
                      type="button"
                      onClick={() => onOpenUrl(r.url)}
                      className="break-all text-left font-medium text-indigo-700 hover:underline"
                    >
                      {r.url}
                    </button>
                    <div className="mt-1 flex items-center gap-2">
                      <Badge variant="outline">{r.action_type}</Badge>
                      <span className="text-[11px] text-slate-500">Ngày sửa: {r.deployed_date}</span>
                    </div>
                  </div>
                ),
                value: (r) => `${r.url} ${r.action_type}`,
              },
              {
                title: "Baseline 28 ngày",
                render: (r) => (
                  <div className="tabular-nums">
                    <strong>{r.baseline_clicks_28d}</strong> clicks
                    {r.baseline_pos_28d != null && <p className="text-slate-500">Top #{r.baseline_pos_28d}</p>}
                  </div>
                ),
                value: (r) => r.baseline_clicks_28d,
                align: "right",
              },
              {
                title: "Đánh giá gần nhất",
                render: (r) => {
                  const last = r.evaluations[r.evaluations.length - 1];
                  if (!last) return <Badge variant="secondary">Chờ mốc 14D</Badge>;
                  return (
                    <div className="space-y-1">
                      <div className="flex items-center gap-1.5">
                        <Badge variant="outline">{last.evaluation_milestone}</Badge>
                        <Status value={last.verdict} />
                      </div>
                      <p className="tabular-nums text-slate-600">
                        {last.current_clicks_28d} clicks ({last.clicks_change_pct >= 0 ? "+" : ""}
                        {last.clicks_change_pct.toFixed(1)}%)
                      </p>
                    </div>
                  );
                },
                value: (r) => r.evaluations[r.evaluations.length - 1]?.verdict || "",
              },
              { title: "Ghi chú", render: (r) => r.notes || "—", value: (r) => r.notes },
            ]}
          />
        </div>
      )}

      {/* 3. COMPETITOR RADAR */}
      {sub === "competitors" && (
        <div className="space-y-4">
          {compDiffs.length === 0 ? (
            <Card>
              <CardContent className="py-10 text-center text-xs text-slate-500">
                Chưa có dữ liệu đối thủ. Thêm domain đối thủ ở mục Dự án rồi chạy cập nhật theo dõi tuần.
              </CardContent>
            </Card>
          ) : (
            compDiffs.map((diff) => (
              <Card key={diff.competitor_domain}>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <CardTitle className="text-sm">{diff.competitor_domain}</CardTitle>
                      <CardDescription className="text-xs">
                        Quét ngày {diff.scan_date} · Tổng {diff.total_urls_current} URL sitemap
                      </CardDescription>
                    </div>
                    <Badge variant={diff.new_urls_detected.length > 0 ? "warning" : "secondary"}>
                      +{diff.new_urls_detected.length} bài mới
                    </Badge>
                  </div>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  {diff.new_urls_detected.length === 0 ? (
                    <p className="text-slate-500">Không có bài mới so với lần quét trước.</p>
                  ) : (
                    diff.new_urls_detected.map((url, i) => {
                      const inferred = diff.inferred_new_topics[i] || "";
                      return (
                        <div
                          key={url}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2"
                        >
                          <div className="min-w-0">
                            <p className="truncate font-medium text-slate-900">{url}</p>
                            {inferred && (
                              <p className="text-[11px] text-slate-500">
                                Chủ đề: <strong>{inferred}</strong>
                              </p>
                            )}
                          </div>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={creatingJob}
                            onClick={() =>
                              onQuickAction({
                                url,
                                action: "NEW_COMPETITOR_GAP",
                                keyword: inferred || undefined,
                              })
                            }
                          >
                            <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />
                            Tạo bài đón đầu
                          </Button>
                        </div>
                      );
                    })
                  )}
                </CardContent>
              </Card>
            ))
          )}
        </div>
      )}

      {/* 4. WEEKLY REPORT */}
      {sub === "report" && (
        <Card>
          <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-2 pb-3">
            <div>
              <CardTitle className="text-sm">
                Báo cáo Theo dõi Tuần {weeklyDate ? `(${weeklyDate})` : ""}
              </CardTitle>
              <CardDescription className="text-xs">
                Tổng hợp hiệu suất GSC/GA4, biến động thứ hạng, Change Log và đối thủ trong tuần.
              </CardDescription>
            </div>
            {weeklyMd && (
              <div className="flex items-center gap-2">
                <Button size="sm" variant="outline" onClick={copyWeeklyReport}>
                  {copiedReport ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <ClipboardCopy className="h-3.5 w-3.5" />}
                  {copiedReport ? "Đã chép" : "Chép Markdown"}
                </Button>
                <Button size="sm" variant="outline" onClick={downloadWeeklyReport}>
                  <Download className="h-3.5 w-3.5" />
                  Tải .md
                </Button>
              </div>
            )}
          </CardHeader>
          <CardContent>
            {weeklyMd ? (
              <pre className="max-h-[65vh] overflow-auto whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-50 p-5 font-sans text-xs leading-6 text-slate-800">
                {weeklyMd}
              </pre>
            ) : (
              <p className="py-10 text-center text-xs text-slate-500">
                Chưa có báo cáo tuần. Chọn <strong>Cập nhật Hiệu suất &amp; Đối thủ tuần</strong> ở nút Chạy Audit để tạo báo cáo.
              </p>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
