import React, { useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Cpu,
  FolderKanban,
  Layers,
  RefreshCw,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { ProjectSeoDashboard } from "@/components/dashboard/ProjectSeoDashboard";
import { api } from "@/lib/api";
import { cn, formatCompactNumber, formatNumber, formatUsd } from "@/lib/utils";

interface DashboardPageProps {
  selectedProjectId: string | null;
  onSelectProject: (projectId: string) => void;
  onOpenCreateProject: () => void;
  onOpenAutomations?: () => void;
}

export function DashboardPage({
  selectedProjectId,
  onSelectProject,
  onOpenCreateProject,
  onOpenAutomations,
}: DashboardPageProps) {
  const queryClient = useQueryClient();
  const [costMetric, setCostMetric] = useState<"tokens" | "usd">("tokens");
  const [gscRange, setGscRange] = useState<"7d" | "28d" | "90d">("28d");
  const [isRefreshingLive, setIsRefreshingLive] = useState(false);
  const [isRefreshingBriefing, setIsRefreshingBriefing] = useState(false);

  const globalQuery = useQuery({
    queryKey: ["dashboard", "global"],
    queryFn: api.getGlobalDashboard,
    enabled: selectedProjectId === null,
  });

  const automationOverviewQuery = useQuery({
    queryKey: ["automations", "overview", null],
    queryFn: () => api.getAutomationOverview(null, 10),
    enabled: selectedProjectId === null,
    refetchInterval: 30_000,
  });

  const handleRefreshBriefing = async () => {
    if (isRefreshingBriefing) return;
    setIsRefreshingBriefing(true);
    try {
      await api.refreshDailyBriefing(false);
      queryClient.invalidateQueries({ queryKey: ["automations"] });
    } finally {
      setIsRefreshingBriefing(false);
    }
  };

  const projectQuery = useQuery({
    queryKey: ["dashboard", "project", selectedProjectId, gscRange],
    queryFn: () => api.getProjectDashboard(selectedProjectId!, gscRange, false),
    enabled: Boolean(selectedProjectId),
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  });

  const handleRefreshLive = async () => {
    if (!selectedProjectId || isRefreshingLive) return;
    setIsRefreshingLive(true);
    try {
      const fresh = await api.getProjectDashboard(selectedProjectId, gscRange, true);
      queryClient.setQueryData(["dashboard", "project", selectedProjectId, gscRange], fresh);
    } finally {
      setIsRefreshingLive(false);
    }
  };

  // ============================================================================
  // MODE A: GLOBAL AGENT OPS DASHBOARD
  // ============================================================================
  if (selectedProjectId === null) {
    if (globalQuery.isLoading) {
      return (
        <div className="space-y-5 animate-pulse">
          <div className="h-7 w-56 rounded-lg bg-slate-200/80" />
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="h-32 rounded-2xl border border-slate-200/80 bg-white" />
            ))}
          </div>
          <div className="h-80 rounded-2xl border border-slate-200/80 bg-white" />
        </div>
      );
    }
    const data = globalQuery.data;
    if (!data) {
      return (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
          Không thể tải dữ liệu Tổng quan. Hãy kiểm tra máy chủ ứng dụng đang chạy ở cổng 8000.
        </div>
      );
    }

    const { kpis, ai_cost_30d, projects } = data;
    const totalTokens = kpis.monthly_gemini_tokens + kpis.monthly_codex_tokens;
    const geminiShare =
      totalTokens > 0 ? Math.round((kpis.monthly_gemini_tokens / totalTokens) * 100) : 50;
    const codexShare = 100 - geminiShare;

    return (
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-bold tracking-tight text-slate-900">
              Tổng quan Toàn hệ thống
            </h1>
            <p className="text-xs text-slate-500">
              Theo dõi hiệu năng Dual-AI (Gemini &amp; Codex), hàng đợi bài viết và sức khỏe các dự án website cô lập.
            </p>
          </div>
          <Button size="sm" onClick={onOpenCreateProject}>
            + Thêm dự án mới
          </Button>
        </div>

        {/* 4 Global KPI Cards */}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Card>
            <CardHeader className="pb-2">
              <div className="flex items-center justify-between gap-2">
                <CardDescription>Dự án đang hoạt động</CardDescription>
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                  <FolderKanban className="h-4 w-4" />
                </div>
              </div>
              <CardTitle className="text-2xl font-bold">{kpis.active_projects_count}</CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-slate-500">
              {kpis.archived_projects_count} dự án đã lưu trữ · Cô lập dữ liệu 100%
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <div className="flex items-center justify-between gap-2">
                <CardDescription>Trạng thái hàng đợi bài viết</CardDescription>
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
                  <Layers className="h-4 w-4" />
                </div>
              </div>
              <CardTitle className="text-2xl font-bold">
                {kpis.jobs_running +
                  kpis.jobs_awaiting_approval +
                  (kpis.jobs_awaiting_media ?? 0) +
                  (kpis.jobs_media_approved ?? 0) +
                  kpis.jobs_failed}
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-1.5 text-xs">
              <Badge variant="info">Chạy: {kpis.jobs_running}</Badge>
              <Badge variant="warning">Chờ duyệt chữ: {kpis.jobs_awaiting_approval}</Badge>
              {(kpis.jobs_awaiting_media ?? 0) > 0 && (
                <Badge variant="info">Chờ ảnh: {kpis.jobs_awaiting_media}</Badge>
              )}
              {(kpis.jobs_media_approved ?? 0) > 0 && (
                <Badge variant="success">Sẵn sàng đẩy: {kpis.jobs_media_approved}</Badge>
              )}
              {(kpis.jobs_cms_draft ?? 0) > 0 && (
                <Badge variant="secondary">Bản nháp WordPress: {kpis.jobs_cms_draft}</Badge>
              )}
              {kpis.jobs_failed > 0 && (
                <Badge variant="destructive">Lỗi: {kpis.jobs_failed}</Badge>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <div className="flex items-center justify-between gap-2">
                <CardDescription>Tỷ lệ đạt QA kiểm tra</CardDescription>
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600">
                  <CheckCircle2 className="h-4 w-4" />
                </div>
              </div>
              <CardTitle className="text-2xl font-bold">
                {kpis.qa_first_pass_rate_pct.toFixed(1)}%
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-slate-500">
              Bài đạt ≥ 80 điểm ({kpis.qa_evaluated_count} bài đã chấm tùy chọn)
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <div className="flex items-center justify-between gap-2">
                <CardDescription>Chi phí AI tháng này</CardDescription>
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-700">
                  <Cpu className="h-4 w-4" />
                </div>
              </div>
              <div className="flex items-baseline gap-2">
                <CardTitle className="text-2xl font-bold">
                  {formatUsd(kpis.monthly_ai_cost_usd)}
                </CardTitle>
                {kpis.monthly_ai_cost_usd === 0 && totalTokens > 0 && (
                  <Badge variant="success" className="text-[10px]">
                    Gói tài khoản $0
                  </Badge>
                )}
              </div>
            </CardHeader>
            <CardContent className="space-y-1.5 text-xs">
              <div className="flex justify-between">
                <span className="font-medium text-indigo-700">Gemini: {geminiShare}%</span>
                <span className="font-medium text-emerald-700">Codex: {codexShare}%</span>
              </div>
              <div className="flex h-2 overflow-hidden rounded-full bg-slate-100">
                <div className="bg-indigo-600 transition-all" style={{ width: `${geminiShare}%` }} />
                <div className="bg-emerald-500 transition-all" style={{ width: `${codexShare}%` }} />
              </div>
              <p className="text-[11px] text-slate-500">
                {formatCompactNumber(totalTokens)} đơn vị AI xử lý ({formatNumber(totalTokens)})
              </p>
            </CardContent>
          </Card>
        </div>

        {/* Chart 1: 30-day Gemini vs Codex Cost & Tokens */}
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle>Chi phí &amp; Lượng dùng AI 30 ngày gần nhất (Gemini &amp; Codex)</CardTitle>
              <CardDescription>
                Tách biệt hoàn toàn 2 nhà cung cấp AI duy nhất được phép trong hệ thống.
              </CardDescription>
            </div>
            <div className="flex rounded-xl border border-slate-200 bg-slate-100/80 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setCostMetric("tokens")}
                className={cn(
                  "rounded-lg px-3 py-1 font-medium transition",
                  costMetric === "tokens"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                Đơn vị AI xử lý
              </button>
              <button
                type="button"
                onClick={() => setCostMetric("usd")}
                className={cn(
                  "rounded-lg px-3 py-1 font-medium transition",
                  costMetric === "usd"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                Chi phí ($)
              </button>
            </div>
          </CardHeader>
          <CardContent>
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={ai_cost_30d} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                  <XAxis
                    dataKey="date"
                    tickFormatter={(v: string) => v.slice(5)}
                    tick={{ fontSize: 11, fill: "#64748b" }}
                    minTickGap={20}
                  />
                  <YAxis
                    tickFormatter={(v: number) =>
                      costMetric === "tokens" ? formatCompactNumber(v) : `$${v}`
                    }
                    tick={{ fontSize: 11, fill: "#64748b" }}
                    width={52}
                  />
                  <Tooltip
                    formatter={(value: number) =>
                      costMetric === "tokens" ? formatNumber(value) : formatUsd(value)
                    }
                    contentStyle={{
                      borderRadius: "12px",
                      borderColor: "#e2e8f0",
                      fontSize: "12px",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  <Bar
                    dataKey={costMetric === "tokens" ? "gemini_tokens" : "gemini_usd"}
                    name={costMetric === "tokens" ? "Lượng dùng AI Gemini" : "Gemini ($)"}
                    fill="#4f46e5"
                    radius={[5, 5, 0, 0]}
                  />
                  <Bar
                    dataKey={costMetric === "tokens" ? "codex_tokens" : "codex_usd"}
                    name={costMetric === "tokens" ? "Lượng dùng AI Codex" : "Codex ($)"}
                    fill="#10b981"
                    radius={[5, 5, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        {/* Daily Automation Briefing Widget */}
        {(() => {
          const autoData = automationOverviewQuery.data;
          const briefing = autoData?.latest_briefing;
          const st = autoData?.status;
          return (
            <Card className="border-indigo-200/80 bg-gradient-to-r from-indigo-50/50 via-white to-white">
              <CardHeader className="pb-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-100 text-indigo-700">
                      <CalendarClock className="h-4 w-4" />
                    </div>
                    <div>
                      <CardTitle className="text-sm">
                        Bản tin Tự động hóa hôm nay
                        {briefing?.briefing_date ? ` (${briefing.briefing_date})` : ""}
                      </CardTitle>
                      <CardDescription className="text-xs">
                        {st
                          ? `Scheduler: ${st.engine_running ? "Đang chạy" : "Tạm dừng"} · ${st.enabled_schedules_count}/${st.total_schedules_count} lịch bật · Hôm nay: ${st.runs_today_completed} OK / ${st.runs_today_failed} lỗi`
                          : "Đang tải trạng thái tự động hóa..."}
                      </CardDescription>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={handleRefreshBriefing}
                      disabled={isRefreshingBriefing}
                    >
                      <RefreshCw className={cn("mr-1.5 h-3.5 w-3.5", isRefreshingBriefing && "animate-spin")} />
                      Tổng hợp ngay
                    </Button>
                    {onOpenAutomations && (
                      <Button size="sm" onClick={onOpenAutomations}>
                        Mở Tự động hóa
                      </Button>
                    )}
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-2.5 text-xs">
                {briefing ? (
                  <>
                    <p className="font-medium text-slate-800">{briefing.headline}</p>
                    {briefing.action_items.length > 0 && (
                      <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
                        {briefing.action_items.slice(0, 3).map((item, idx) => (
                          <div
                            key={`${item.title}-${idx}`}
                            className={cn(
                              "rounded-xl border p-2.5",
                              item.severity === "critical"
                                ? "border-rose-200 bg-rose-50/70"
                                : item.severity === "warning"
                                ? "border-amber-200 bg-amber-50/70"
                                : "border-slate-200 bg-white"
                            )}
                          >
                            <div className="flex items-center gap-1.5">
                              {item.severity === "critical" || item.severity === "warning" ? (
                                <AlertTriangle
                                  className={cn(
                                    "h-3.5 w-3.5 shrink-0",
                                    item.severity === "critical" ? "text-rose-600" : "text-amber-600"
                                  )}
                                />
                              ) : (
                                <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-indigo-600" />
                              )}
                              <span className="truncate font-semibold text-slate-900">{item.title}</span>
                            </div>
                            {item.detail && (
                              <p className="mt-1 line-clamp-2 text-[11px] text-slate-600">{item.detail}</p>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </>
                ) : (
                  <p className="text-slate-500">
                    Chưa có bản tin hôm nay — bấm "Tổng hợp ngay" hoặc chờ bộ lập lịch tự chạy bù sau khi khởi động.
                  </p>
                )}
              </CardContent>
            </Card>
          );
        })()}

        {/* Chart 2 / Table: Quick Projects Overview */}
        <Card>
          <CardHeader>
            <CardTitle>Danh sách nhanh các dự án</CardTitle>
            <CardDescription>
              Lượt truy cập 28 ngày, tiến độ Bản đồ chủ đề, bài chờ duyệt và lỗi kỹ thuật Nghiêm trọng.
            </CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            {projects.length === 0 ? (
              <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 py-10 text-center">
                <p className="text-sm font-medium text-slate-700">Chưa có dự án website nào</p>
                <p className="mt-1 text-xs text-slate-500">
                  Hãy tạo dự án đầu tiên để khởi tạo thư mục dự án cô lập và chạy Trợ lý tối ưu tìm kiếm.
                </p>
                <Button size="sm" className="mt-4" onClick={onOpenCreateProject}>
                  + Tạo dự án đầu tiên
                </Button>
              </div>
            ) : (
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs font-semibold text-slate-500">
                    <th className="py-2.5 pr-4">Dự án / Tên miền</th>
                    <th className="py-2.5 px-3">Lượt truy cập 28 ngày</th>
                    <th className="py-2.5 px-3">Bản đồ chủ đề</th>
                    <th className="py-2.5 px-3 text-center">Chờ duyệt</th>
                    <th className="py-2.5 px-3 text-center">Lỗi Nghiêm trọng</th>
                    <th className="py-2.5 pl-3 text-right">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-xs">
                  {projects.map((p) => (
                    <tr key={p.project_id} className="hover:bg-slate-50">
                      <td className="py-3 pr-4">
                        <p className="font-semibold text-slate-900">{p.name}</p>
                        <p className="text-[11px] text-slate-500">{p.domain}</p>
                      </td>
                      <td className="py-3 px-3">
                        <p className="font-semibold text-slate-900">
                          {formatNumber(p.clicks_28d)} lượt nhấp
                        </p>
                        <p
                          className={cn(
                            "text-[11px]",
                            p.clicks_change_pct >= 0 ? "text-emerald-600" : "text-rose-600"
                          )}
                        >
                          {p.clicks_change_pct >= 0 ? "+" : ""}
                          {p.clicks_change_pct}% vs kỳ trước
                        </p>
                      </td>
                      <td className="py-3 px-3">
                        <div className="w-36 space-y-1">
                          <div className="flex justify-between text-[11px]">
                            <span>
                              {p.topical_map_done}/{p.topical_map_total} bài
                            </span>
                            <span className="font-medium">{p.topical_map_pct}%</span>
                          </div>
                          <Progress value={p.topical_map_pct} />
                        </div>
                      </td>
                      <td className="py-3 px-3 text-center">
                        <Badge variant={p.pending_approvals > 0 ? "warning" : "secondary"}>
                          {p.pending_approvals}
                        </Badge>
                      </td>
                      <td className="py-3 px-3 text-center">
                        <Badge variant={p.critical_tech_issues > 0 ? "destructive" : "success"}>
                          {p.critical_tech_issues}
                        </Badge>
                      </td>
                      <td className="py-3 pl-3 text-right">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => onSelectProject(p.project_id)}
                        >
                          Mở dự án
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>
      </div>
    );
  }

  // ============================================================================
  // MODE B: SINGLE PROJECT SEO PROGRESS DASHBOARD
  // ============================================================================
  if (projectQuery.isLoading) {
    return (
      <div className="space-y-5 animate-pulse">
        <div className="flex items-center justify-between">
          <div className="h-7 w-64 rounded-lg bg-slate-200/80" />
          <div className="h-8 w-52 rounded-xl bg-slate-200/80" />
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div key={i} className="h-32 rounded-2xl border border-slate-200/80 bg-white" />
          ))}
        </div>
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
          <div className="h-80 rounded-2xl border border-slate-200/80 bg-white" />
          <div className="h-80 rounded-2xl border border-slate-200/80 bg-white" />
        </div>
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-72 rounded-2xl border border-slate-200/80 bg-white" />
          ))}
        </div>
      </div>
    );
  }
  const pData = projectQuery.data;
  if (!pData) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
        Không thể tải dữ liệu của dự án này.
      </div>
    );
  }

  return (
    <ProjectSeoDashboard
      data={pData}
      gscRange={gscRange}
      onChangeRange={setGscRange}
      onRefreshLive={handleRefreshLive}
      isRefreshing={isRefreshingLive || projectQuery.isFetching}
    />
  );
}
