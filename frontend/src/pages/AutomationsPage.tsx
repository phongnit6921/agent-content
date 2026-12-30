import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Clock,
  Cpu,
  ExternalLink,
  History,
  Link2,
  Newspaper,
  Play,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Wrench,
  XCircle,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { NavSection } from "@/lib/navigation";
import { cn, formatCompactNumber, formatNumber, formatUsd } from "@/lib/utils";
import type {
  AutomationScheduleRead,
  AutomationScheduleUpdatePayload,
  ProjectListItem,
} from "@/types/api";

interface AutomationsPageProps {
  selectedProjectId: string | null;
  projects: ProjectListItem[];
  onSelectProject: (projectId: string | null) => void;
  onNavigate: (nav: NavSection) => void;
}

const WEEKDAY_LABELS = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"];

const CATEGORY_META: Record<
  string,
  { label: string; color: string; icon: React.ComponentType<{ className?: string }> }
> = {
  briefing: { label: "Bản tin", color: "bg-indigo-50 text-indigo-700 border-indigo-200", icon: Newspaper },
  monitoring: { label: "Giám sát", color: "bg-sky-50 text-sky-700 border-sky-200", icon: ShieldAlert },
  production: { label: "Sản xuất", color: "bg-violet-50 text-violet-700 border-violet-200", icon: Sparkles },
  maintenance: { label: "Bảo trì", color: "bg-slate-100 text-slate-700 border-slate-200", icon: Wrench },
};

function formatDateTimeVn(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("vi-VN", {
      hour: "2-digit",
      minute: "2-digit",
      day: "2-digit",
      month: "2-digit",
    });
  } catch {
    return iso;
  }
}

function runStatusBadge(status: string | null | undefined) {
  switch (status) {
    case "completed":
      return <Badge variant="success">Hoàn tất</Badge>;
    case "running":
      return <Badge variant="info">Đang chạy</Badge>;
    case "skipped":
      return <Badge variant="secondary">Bỏ qua</Badge>;
    case "failed":
      return <Badge variant="destructive">Lỗi</Badge>;
    case "queued":
      return <Badge variant="warning">Chờ chạy</Badge>;
    default:
      return <Badge variant="outline">Chưa chạy</Badge>;
  }
}

function triggerLabel(trigger: string): string {
  if (trigger === "misfire_catchup") return "Chạy bù khi mở máy";
  if (trigger === "manual") return "Chạy tay";
  return "Đúng lịch";
}

interface ScheduleCardProps {
  schedule: AutomationScheduleRead;
  onSave: (id: string, patch: AutomationScheduleUpdatePayload) => void;
  onRunNow: (id: string) => void;
  isSaving: boolean;
  isRunningReq: boolean;
}

function ScheduleCard({
  schedule,
  onSave,
  onRunNow,
  isSaving,
  isRunningReq,
}: ScheduleCardProps) {
  const [editing, setEditing] = useState(false);
  const [runTime, setRunTime] = useState(schedule.run_time);
  const [dayOfWeek, setDayOfWeek] = useState<number>(schedule.day_of_week ?? 0);
  const [maxBudget, setMaxBudget] = useState(String(schedule.max_daily_auto_usd));
  const [misfireHours, setMisfireHours] = useState(String(Math.round(schedule.misfire_grace_minutes / 60)));

  // Task-specific editable config knobs
  const [maxArticles, setMaxArticles] = useState(String(schedule.config.max_articles_per_day ?? 1));
  const [maxAutoTokens, setMaxAutoTokens] = useState(String(schedule.config.max_daily_auto_tokens ?? 500000));
  const [staleHours, setStaleHours] = useState(String(schedule.config.stale_hours ?? 48));
  const [autoRetry, setAutoRetry] = useState(Boolean(schedule.config.auto_retry_transient ?? true));
  const [canaryLimit, setCanaryLimit] = useState(String(schedule.config.canary_url_limit ?? 20));
  const [useAiSummary, setUseAiSummary] = useState(Boolean(schedule.config.use_ai_summary ?? false));
  const [cacheDays, setCacheDays] = useState(String(schedule.config.cache_max_age_days ?? 7));

  const cat = CATEGORY_META[schedule.category] || CATEGORY_META.monitoring;

  const handleSave = () => {
    const nextConfig: Record<string, unknown> = { ...schedule.config };
    if (schedule.task_type === "daily_auto_write_drip") {
      nextConfig.max_articles_per_day = Math.max(1, Math.min(5, Number(maxArticles) || 1));
      nextConfig.max_daily_auto_tokens = Math.max(50000, Number(maxAutoTokens) || 500000);
    } else if (schedule.task_type === "daily_queue_watchdog") {
      nextConfig.stale_hours = Math.max(1, Number(staleHours) || 48);
      nextConfig.auto_retry_transient = autoRetry;
    } else if (schedule.task_type === "daily_canary_tech_watchdog") {
      nextConfig.canary_url_limit = Math.max(3, Math.min(50, Number(canaryLimit) || 20));
    } else if (schedule.task_type === "daily_morning_briefing") {
      nextConfig.use_ai_summary = useAiSummary;
    } else if (schedule.task_type === "daily_housekeeping") {
      nextConfig.cache_max_age_days = Math.max(1, Number(cacheDays) || 7);
    }

    onSave(schedule.id, {
      run_time: runTime,
      day_of_week: schedule.cadence === "weekly" ? dayOfWeek : undefined,
      max_daily_auto_usd: Math.max(0, Number(maxBudget) || 0),
      misfire_grace_minutes: Math.max(0, Math.round((Number(misfireHours) || 16) * 60)),
      config: nextConfig,
    });
    setEditing(false);
  };

  return (
    <div
      className={cn(
        "rounded-2xl border bg-white p-4 transition",
        schedule.enabled ? "border-slate-200/90 shadow-xs" : "border-slate-200/60 bg-slate-50/70 opacity-80"
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium", cat.color)}>
              {cat.label}
            </span>
            {schedule.scope === "global" ? (
              <Badge variant="outline">Toàn hệ thống</Badge>
            ) : (
              <Badge variant="secondary">{schedule.project_name || schedule.project_slug}</Badge>
            )}
            {schedule.uses_ai ? (
              <Badge variant="warning">Có dùng AI</Badge>
            ) : (
              <Badge variant="success">0 token AI</Badge>
            )}
            {schedule.is_running ? (
              <Badge variant="info">Đang chạy...</Badge>
            ) : (
              runStatusBadge(schedule.last_run_status)
            )}
          </div>
          <h3 className="text-sm font-semibold text-slate-900">{schedule.display_name}</h3>
          <p className="text-xs leading-relaxed text-slate-500">{schedule.description}</p>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            disabled={isSaving}
            onClick={() => onSave(schedule.id, { enabled: !schedule.enabled })}
            className={cn(
              "relative inline-flex h-6 w-11 items-center rounded-full transition-colors",
              schedule.enabled ? "bg-indigo-600" : "bg-slate-300"
            )}
            title={schedule.enabled ? "Đang bật — bấm để tắt" : "Đang tắt — bấm để bật"}
          >
            <span
              className={cn(
                "inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform",
                schedule.enabled ? "translate-x-6" : "translate-x-1"
              )}
            />
          </button>
          <Button
            size="sm"
            variant="outline"
            disabled={schedule.is_running || isRunningReq}
            onClick={() => onRunNow(schedule.id)}
          >
            <Play className="mr-1 h-3.5 w-3.5" />
            Chạy ngay
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setEditing((v) => !v)}>
            {editing ? "Đóng" : "Cấu hình"}
          </Button>
        </div>
      </div>

      {/* Schedule Timing & Last Run Summary */}
      <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1.5 border-t border-slate-100 pt-2.5 text-[11.5px] text-slate-600">
        <span className="inline-flex items-center gap-1">
          <Clock className="h-3.5 w-3.5 text-slate-400" />
          Lịch:{" "}
          <strong className="text-slate-800">
            {schedule.cadence === "weekly"
              ? `${WEEKDAY_LABELS[schedule.day_of_week ?? 0]} lúc ${schedule.run_time}`
              : `Hàng ngày lúc ${schedule.run_time}`}
          </strong>
        </span>
        <span>
          Chạy bù: <strong className="text-slate-800">{Math.round(schedule.misfire_grace_minutes / 60)} giờ</strong>
        </span>
        <span>
          Kế tiếp: <strong className="text-slate-800">{schedule.enabled ? formatDateTimeVn(schedule.next_run_at) : "Đã tắt"}</strong>
        </span>
        <span>
          Gần nhất: <strong className="text-slate-800">{formatDateTimeVn(schedule.last_run_at)}</strong>
        </span>
        {schedule.task_type === "daily_auto_write_drip" && (
          <span>
            Hạn mức: <strong className="text-indigo-700">{String(schedule.config.max_articles_per_day ?? 1)} bài/ngày · trần {formatUsd(schedule.max_daily_auto_usd)}</strong>
          </span>
        )}
      </div>

      {schedule.last_run_summary && (
        <p className="mt-2 rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11.5px] text-slate-700">
          {schedule.last_run_summary}
        </p>
      )}

      {/* Inline Editor */}
      {editing && (
        <div className="mt-3 space-y-3 rounded-xl border border-indigo-100 bg-indigo-50/40 p-3 text-xs">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block font-medium text-slate-700">Giờ chạy (HH:MM)</label>
              <Input
                type="time"
                value={runTime}
                onChange={(e) => setRunTime(e.target.value)}
                className="h-8 bg-white text-xs"
              />
            </div>
            {schedule.cadence === "weekly" && (
              <div>
                <label className="mb-1 block font-medium text-slate-700">Ngày trong tuần</label>
                <select
                  value={dayOfWeek}
                  onChange={(e) => setDayOfWeek(Number(e.target.value))}
                  className="h-8 w-full rounded-md border border-slate-200 bg-white px-2 text-xs"
                >
                  {WEEKDAY_LABELS.map((lbl, idx) => (
                    <option key={lbl} value={idx}>
                      {lbl}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div>
              <label className="mb-1 block font-medium text-slate-700">Cửa sổ tự chạy bù (giờ)</label>
              <Input
                type="number"
                min={1}
                max={72}
                value={misfireHours}
                onChange={(e) => setMisfireHours(e.target.value)}
                className="h-8 bg-white text-xs"
              />
            </div>
          </div>

          {schedule.task_type === "daily_auto_write_drip" && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label className="mb-1 block font-medium text-slate-700">Tối đa số bài/ngày</label>
                <Input
                  type="number"
                  min={1}
                  max={5}
                  value={maxArticles}
                  onChange={(e) => setMaxArticles(e.target.value)}
                  className="h-8 bg-white text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block font-medium text-slate-700">Trần chi phí tự động ($/ngày)</label>
                <Input
                  type="number"
                  step="0.5"
                  min={0}
                  value={maxBudget}
                  onChange={(e) => setMaxBudget(e.target.value)}
                  className="h-8 bg-white text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block font-medium text-slate-700">Trần Token tự động/ngày</label>
                <Input
                  type="number"
                  step="50000"
                  min={50000}
                  value={maxAutoTokens}
                  onChange={(e) => setMaxAutoTokens(e.target.value)}
                  className="h-8 bg-white text-xs"
                />
              </div>
            </div>
          )}

          {schedule.task_type === "daily_queue_watchdog" && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block font-medium text-slate-700">Nhắc bài tồn lâu hơn (giờ)</label>
                <Input
                  type="number"
                  min={1}
                  value={staleHours}
                  onChange={(e) => setStaleHours(e.target.value)}
                  className="h-8 bg-white text-xs"
                />
              </div>
              <label className="flex items-center gap-2 pt-5 text-slate-700">
                <input
                  type="checkbox"
                  checked={autoRetry}
                  onChange={(e) => setAutoRetry(e.target.checked)}
                />
                Tự retry tối đa 1 lần nếu lỗi mạng / timeout tạm thời
              </label>
            </div>
          )}

          {schedule.task_type === "daily_canary_tech_watchdog" && (
            <div className="max-w-xs">
              <label className="mb-1 block font-medium text-slate-700">Số URL quan trọng kiểm tra mỗi ngày</label>
              <Input
                type="number"
                min={3}
                max={50}
                value={canaryLimit}
                onChange={(e) => setCanaryLimit(e.target.value)}
                className="h-8 bg-white text-xs"
              />
            </div>
          )}

          {schedule.task_type === "daily_morning_briefing" && (
            <label className="flex items-center gap-2 text-slate-700">
              <input
                type="checkbox"
                checked={useAiSummary}
                onChange={(e) => setUseAiSummary(e.target.checked)}
              />
              Dùng AI nhanh tóm tắt 3 việc ưu tiên nhất trong Bản tin (tốn ~1.000 token)
            </label>
          )}

          {schedule.task_type === "daily_housekeeping" && (
            <div className="max-w-xs">
              <label className="mb-1 block font-medium text-slate-700">Xóa file cache cũ hơn (ngày)</label>
              <Input
                type="number"
                min={1}
                max={90}
                value={cacheDays}
                onChange={(e) => setCacheDays(e.target.value)}
                className="h-8 bg-white text-xs"
              />
            </div>
          )}

          <div className="flex justify-end gap-2">
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Hủy
            </Button>
            <Button size="sm" onClick={handleSave} disabled={isSaving}>
              Lưu lịch
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

export function AutomationsPage({
  selectedProjectId,
  projects,
  onSelectProject,
  onNavigate,
}: AutomationsPageProps) {
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<"briefing" | "schedules" | "signals" | "runs">("briefing");
  const [runStatusFilter, setRunStatusFilter] = useState<string>("all");
  const [toastMsg, setToastMsg] = useState<string | null>(null);

  const overviewQuery = useQuery({
    queryKey: ["automations", "overview", selectedProjectId],
    queryFn: () => api.getAutomationOverview(selectedProjectId, 80),
    refetchInterval: 8_000,
  });

  const activeSignalProjectId = selectedProjectId || projects[0]?.id || null;
  const signalsQuery = useQuery({
    queryKey: ["automations", "signals", activeSignalProjectId],
    queryFn: () => api.getProjectAutomationSignals(activeSignalProjectId!),
    enabled: activeTab === "signals" && Boolean(activeSignalProjectId),
    refetchInterval: 15_000,
  });

  const notifyToast = (msg: string) => {
    setToastMsg(msg);
    window.setTimeout(() => setToastMsg(null), 5000);
  };

  const updateMutation = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: AutomationScheduleUpdatePayload }) =>
      api.updateAutomationSchedule(id, patch),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["automations"] });
      notifyToast("Đã lưu cấu hình lịch tự động.");
    },
    onError: (err: Error) => notifyToast(`Lỗi cập nhật lịch: ${err.message}`),
  });

  const runNowMutation = useMutation({
    mutationFn: (id: string) => api.runAutomationNow(id),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["automations"] });
      notifyToast(res.message);
    },
    onError: (err: Error) => notifyToast(`Lỗi chạy tác vụ: ${err.message}`),
  });

  const catchupMutation = useMutation({
    mutationFn: () => api.triggerDueAutomations(selectedProjectId),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["automations"] });
      notifyToast(res.message);
    },
    onError: (err: Error) => notifyToast(`Lỗi chạy bù: ${err.message}`),
  });

  const refreshBriefingMutation = useMutation({
    mutationFn: () => api.refreshDailyBriefing(false),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["automations"] });
      notifyToast("Đã tổng hợp lại Bản tin SEO hôm nay.");
    },
    onError: (err: Error) => notifyToast(`Lỗi tạo bản tin: ${err.message}`),
  });

  const data = overviewQuery.data;
  const status = data?.status;
  const schedules = data?.schedules || [];
  const briefing = data?.latest_briefing || null;
  const recentRuns = useMemo(() => {
    const raw = data?.recent_runs || [];
    if (runStatusFilter === "all") return raw;
    return raw.filter((r) => r.status === runStatusFilter);
  }, [data?.recent_runs, runStatusFilter]);

  const globalSchedules = schedules.filter((s) => s.scope === "global");
  const projectSchedules = schedules.filter((s) => s.scope === "project");

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-bold tracking-tight text-slate-900">
            <CalendarClock className="h-5 w-5 text-indigo-600" />
            Tự động hóa hàng ngày &amp; Bản tin SEO
          </h1>
          <p className="text-xs text-slate-500">
            Chạy tự động bên trong máy chủ khi mở Start_SEO_Agent.bat (tự chạy bù các lịch bị lỡ khi mở máy ban ngày). Xem trực tiếp trên Web Dashboard.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => catchupMutation.mutate()}
            disabled={catchupMutation.isPending}
          >
            <Play className="mr-1.5 h-3.5 w-3.5" />
            Chạy bù lịch đến hạn
          </Button>
          <Button
            size="sm"
            onClick={() => refreshBriefingMutation.mutate()}
            disabled={refreshBriefingMutation.isPending}
          >
            <RefreshCw className={cn("mr-1.5 h-3.5 w-3.5", refreshBriefingMutation.isPending && "animate-spin")} />
            Cập nhật Bản tin ngay
          </Button>
        </div>
      </div>

      {toastMsg && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-xs font-medium text-indigo-800">
          {toastMsg}
        </div>
      )}

      {/* 4 KPI Status Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Bộ lập lịch (FastAPI Scheduler)</CardDescription>
            <CardTitle className="flex items-center gap-2 text-xl">
              <span
                className={cn(
                  "h-2.5 w-2.5 rounded-full",
                  status?.engine_running ? "bg-emerald-500" : "bg-amber-400"
                )}
              />
              {status?.engine_running ? "Đang hoạt động" : "Tạm dừng"}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-slate-500">
            Múi giờ {status?.timezone || "Asia/Ho_Chi_Minh"} · Đang chạy nền: {status?.active_run_count ?? 0}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Lịch tự động đang bật</CardDescription>
            <CardTitle className="text-xl">
              {status?.enabled_schedules_count ?? 0}/{status?.total_schedules_count ?? 0}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-slate-500">
            Ưu tiên 0-token AI · Tự viết bài luôn giữ Draft-Only
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Kết quả chạy hôm nay</CardDescription>
            <CardTitle className="text-xl">
              {(status?.runs_today_completed ?? 0) + (status?.runs_today_skipped ?? 0) + (status?.runs_today_failed ?? 0)} lượt
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-1.5 text-xs">
            <Badge variant="success">OK: {status?.runs_today_completed ?? 0}</Badge>
            <Badge variant="secondary">Bỏ qua: {status?.runs_today_skipped ?? 0}</Badge>
            {(status?.runs_today_failed ?? 0) > 0 && (
              <Badge variant="destructive">Lỗi: {status?.runs_today_failed ?? 0}</Badge>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Chi phí AI tự động hôm nay</CardDescription>
            <CardTitle className="text-xl">
              {formatCompactNumber(status?.auto_tokens_today ?? 0)} token
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-slate-500">
            Ước tính {formatUsd(status?.auto_spend_today_usd ?? 0)} · Tách trần riêng với chạy tay
          </CardContent>
        </Card>
      </div>

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2">
        {[
          { id: "briefing" as const, label: "Bản tin hôm nay", icon: Newspaper },
          { id: "schedules" as const, label: `Lịch tự động (${schedules.length})`, icon: CalendarClock },
          { id: "signals" as const, label: "Canary & Gợi ý Internal Link", icon: Link2 },
          { id: "runs" as const, label: `Lịch sử chạy (${data?.recent_runs.length ?? 0})`, icon: History },
        ].map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition",
                active
                  ? "bg-indigo-600 text-white shadow-xs"
                  : "bg-white text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              )}
            >
              <Icon className="h-3.5 w-3.5" />
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* TAB 1: DAILY BRIEFING */}
      {activeTab === "briefing" && (
        <div className="space-y-5">
          {!briefing ? (
            <Card>
              <CardContent className="flex flex-col items-center justify-center py-12 text-center">
                <Newspaper className="h-10 w-10 text-slate-300" />
                <p className="mt-3 text-sm font-semibold text-slate-800">
                  Chưa có Bản tin SEO hôm nay
                </p>
                <p className="mt-1 max-w-md text-xs text-slate-500">
                  Bấm nút bên dưới để hệ thống tổng hợp ngay tình hình tất cả dự án (0 token AI).
                </p>
                <Button
                  size="sm"
                  className="mt-4"
                  onClick={() => refreshBriefingMutation.mutate()}
                  disabled={refreshBriefingMutation.isPending}
                >
                  Tạo Bản tin ngay
                </Button>
              </CardContent>
            </Card>
          ) : (
            <>
              <Card className="border-indigo-200/80 bg-gradient-to-br from-indigo-50/60 via-white to-white">
                <CardHeader className="pb-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge variant="info">Bản tin ngày {briefing.briefing_date}</Badge>
                      {briefing.ai_summary_used && <Badge variant="warning">Có tóm tắt AI</Badge>}
                    </div>
                    <span className="text-[11px] text-slate-500">
                      Cập nhật lúc {formatDateTimeVn(briefing.generated_at)}
                    </span>
                  </div>
                  <CardTitle className="mt-1 text-base text-slate-900">
                    {briefing.headline}
                  </CardTitle>
                  {briefing.executive_summary && briefing.executive_summary !== briefing.headline && (
                    <CardDescription className="whitespace-pre-line text-xs text-slate-700">
                      {briefing.executive_summary}
                    </CardDescription>
                  )}
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  {briefing.housekeeping_summary && (
                    <p className="rounded-lg bg-slate-100/80 px-3 py-2 text-slate-600">
                      <strong>Bảo trì hệ thống:</strong> {briefing.housekeeping_summary}
                    </p>
                  )}

                  {briefing.action_items.length > 0 ? (
                    <div className="space-y-2">
                      <p className="font-semibold text-slate-800">
                        Việc cần chú ý hôm nay ({briefing.action_items.length})
                      </p>
                      <div className="grid grid-cols-1 gap-2 lg:grid-cols-2">
                        {briefing.action_items.map((item, idx) => (
                          <div
                            key={`${item.category}-${idx}`}
                            className={cn(
                              "flex items-start justify-between gap-3 rounded-xl border p-3",
                              item.severity === "critical"
                                ? "border-rose-200 bg-rose-50/70"
                                : item.severity === "warning"
                                ? "border-amber-200 bg-amber-50/70"
                                : "border-slate-200 bg-white"
                            )}
                          >
                            <div className="min-w-0 space-y-0.5">
                              <div className="flex items-center gap-1.5">
                                {item.severity === "critical" ? (
                                  <XCircle className="h-3.5 w-3.5 shrink-0 text-rose-600" />
                                ) : item.severity === "warning" ? (
                                  <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                                ) : (
                                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-indigo-600" />
                                )}
                                <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                                  {item.category}
                                </span>
                              </div>
                              <p className="font-semibold text-slate-900">{item.title}</p>
                              {item.detail && <p className="text-[11.5px] text-slate-600">{item.detail}</p>}
                            </div>
                            <Button
                              size="sm"
                              variant="outline"
                              className="shrink-0"
                              onClick={() => {
                                if (item.project_slug) {
                                  const match = projects.find((p) => p.slug === item.project_slug);
                                  if (match) onSelectProject(match.id);
                                }
                                if (item.suggested_nav === "automations") {
                                  setActiveTab("signals");
                                } else {
                                  onNavigate(item.suggested_nav as NavSection);
                                }
                              }}
                            >
                              Mở
                            </Button>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : (
                    <p className="text-emerald-700">
                      Không có cảnh báo bất thường nào cần xử lý gấp hôm nay.
                    </p>
                  )}
                </CardContent>
              </Card>

              {/* Per-project Briefing Table */}
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm">Tổng hợp sức khỏe theo từng dự án</CardTitle>
                </CardHeader>
                <CardContent className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500">
                        <th className="py-2 pr-3">Dự án</th>
                        <th className="py-2 px-2">GSC 28 ngày</th>
                        <th className="py-2 px-2 text-center">Canary Kỹ thuật</th>
                        <th className="py-2 px-2 text-center">Đối thủ mới</th>
                        <th className="py-2 px-2 text-center">Hàng đợi bài</th>
                        <th className="py-2 px-2 text-center">Internal Link</th>
                        <th className="py-2 pl-2 text-right">AI hôm nay</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {briefing.projects.map((p) => (
                        <tr key={p.project_id} className="hover:bg-slate-50">
                          <td className="py-2.5 pr-3">
                            <p className="font-semibold text-slate-900">{p.project_name}</p>
                            <p className="text-[11px] text-slate-500">{p.domain}</p>
                          </td>
                          <td className="py-2.5 px-2">
                            {p.gsc_clicks_28d !== null ? (
                              <>
                                <p className="font-semibold text-slate-900">
                                  {formatNumber(p.gsc_clicks_28d)} clicks
                                </p>
                                <p
                                  className={cn(
                                    "text-[11px]",
                                    (p.gsc_clicks_change_pct ?? 0) >= 0 ? "text-emerald-600" : "text-rose-600"
                                  )}
                                >
                                  {(p.gsc_clicks_change_pct ?? 0) >= 0 ? "+" : ""}
                                  {p.gsc_clicks_change_pct ?? 0}% · Decay: {p.content_decay_count} · QW: {p.quick_win_count}
                                </p>
                              </>
                            ) : (
                              <span className="text-slate-400">Chưa có snapshot</span>
                            )}
                          </td>
                          <td className="py-2.5 px-2 text-center">
                            {p.canary_status === "OK" && <Badge variant="success">OK</Badge>}
                            {p.canary_status === "WARN" && (
                              <Badge variant="warning">Cảnh báo ({p.canary_issues_count})</Badge>
                            )}
                            {p.canary_status === "CRITICAL" && (
                              <Badge variant="destructive">Nghiêm trọng ({p.canary_issues_count})</Badge>
                            )}
                            {p.canary_status === "NOT_RUN" && <Badge variant="outline">Chưa quét</Badge>}
                          </td>
                          <td className="py-2.5 px-2 text-center">
                            <Badge variant={p.competitor_new_urls > 0 ? "info" : "secondary"}>
                              +{p.competitor_new_urls} bài
                            </Badge>
                          </td>
                          <td className="py-2.5 px-2 text-center">
                            <div className="flex flex-wrap justify-center gap-1">
                              <Badge variant={p.pending_approval_count > 0 ? "warning" : "secondary"}>
                                Duyệt: {p.pending_approval_count}
                              </Badge>
                              {p.pending_media_count > 0 && (
                                <Badge variant="info">Ảnh: {p.pending_media_count}</Badge>
                              )}
                              {p.stale_jobs_count > 0 && (
                                <Badge variant="destructive">Tồn: {p.stale_jobs_count}</Badge>
                              )}
                            </div>
                          </td>
                          <td className="py-2.5 px-2 text-center">
                            <Badge variant={p.internal_link_opportunities_count > 0 ? "info" : "secondary"}>
                              {p.internal_link_opportunities_count} gợi ý
                            </Badge>
                          </td>
                          <td className="py-2.5 pl-2 text-right">
                            <p className="font-medium text-slate-800">
                              {formatCompactNumber(p.today_tokens)} tk
                            </p>
                            <p className="text-[11px] text-slate-500">{formatUsd(p.today_spend_usd)}</p>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </CardContent>
              </Card>
            </>
          )}
        </div>
      )}

      {/* TAB 2: SCHEDULES */}
      {activeTab === "schedules" && (
        <div className="space-y-6">
          <div className="space-y-3">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Tác vụ Toàn hệ thống ({globalSchedules.length})
            </h2>
            <div className="space-y-3">
              {globalSchedules.map((sched) => (
                <ScheduleCard
                  key={sched.id}
                  schedule={sched}
                  onSave={(id, patch) => updateMutation.mutate({ id, patch })}
                  onRunNow={(id) => runNowMutation.mutate(id)}
                  isSaving={updateMutation.isPending}
                  isRunningReq={runNowMutation.isPending}
                />
              ))}
            </div>
          </div>

          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Tác vụ theo Dự án ({projectSchedules.length})
              </h2>
              <p className="text-[11px] text-slate-500">
                Dùng bộ chọn dự án ở góc trên bên trái để lọc riêng 1 website.
              </p>
            </div>
            <div className="space-y-3">
              {projectSchedules.map((sched) => (
                <ScheduleCard
                  key={sched.id}
                  schedule={sched}
                  onSave={(id, patch) => updateMutation.mutate({ id, patch })}
                  onRunNow={(id) => runNowMutation.mutate(id)}
                  isSaving={updateMutation.isPending}
                  isRunningReq={runNowMutation.isPending}
                />
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: CANARY & INTERNAL LINK SIGNALS */}
      {activeTab === "signals" && (
        <div className="space-y-5">
          {!selectedProjectId && projects.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs">
              <span className="font-medium text-slate-600">Đang xem tín hiệu dự án:</span>
              {projects.map((p) => (
                <Button
                  key={p.id}
                  size="sm"
                  variant={activeSignalProjectId === p.id ? "default" : "outline"}
                  onClick={() => onSelectProject(p.id)}
                >
                  {p.name}
                </Button>
              ))}
            </div>
          )}

          {/* Canary Watchdog */}
          <Card>
            <CardHeader className="pb-2">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-sm">Canary Kỹ thuật khẩn cấp (Hàng ngày)</CardTitle>
                  <CardDescription>
                    Kiểm tra nhanh Trang chủ, robots.txt, sitemap.xml, chứng chỉ SSL và Top URL quan trọng.
                  </CardDescription>
                </div>
                {signalsQuery.data?.canary_check?.status && (
                  <Badge
                    variant={
                      signalsQuery.data.canary_check.status === "CRITICAL"
                        ? "destructive"
                        : signalsQuery.data.canary_check.status === "WARN"
                        ? "warning"
                        : "success"
                    }
                  >
                    {signalsQuery.data.canary_check.status}
                  </Badge>
                )}
              </div>
            </CardHeader>
            <CardContent className="text-xs">
              {!signalsQuery.data?.canary_check ? (
                <p className="text-slate-500">
                  Chưa có kết quả Canary. Hãy sang tab Lịch tự động và bấm "Chạy ngay" cho tác vụ Canary Watchdog.
                </p>
              ) : (
                <div className="space-y-3">
                  <div className="flex flex-wrap gap-4 text-slate-600">
                    <span>
                      Kiểm tra lúc: <strong>{formatDateTimeVn(signalsQuery.data.canary_check.checked_at)}</strong>
                    </span>
                    <span>
                      Số URL: <strong>{signalsQuery.data.canary_check.urls_checked ?? 0}</strong>
                    </span>
                    <span>
                      SSL còn lại:{" "}
                      <strong>
                        {signalsQuery.data.canary_check.ssl_days_remaining != null
                          ? `${signalsQuery.data.canary_check.ssl_days_remaining} ngày`
                          : "—"}
                      </strong>
                    </span>
                  </div>
                  {(signalsQuery.data.canary_check.issues || []).length === 0 ? (
                    <p className="rounded-lg bg-emerald-50 px-3 py-2 text-emerald-700">
                      Không phát hiện lỗi 4xx/5xx, noindex, robots hay SSL bất thường.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {(signalsQuery.data.canary_check.issues || []).map((iss, idx) => (
                        <div
                          key={`${iss.url}-${idx}`}
                          className="rounded-xl border border-slate-200 bg-slate-50/70 p-2.5"
                        >
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge variant={iss.severity === "CRITICAL" ? "destructive" : "warning"}>
                              {iss.severity}
                            </Badge>
                            <Badge variant="outline">{iss.category}</Badge>
                            <a
                              href={iss.url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 truncate font-medium text-indigo-700 hover:underline"
                            >
                              {iss.url}
                              <ExternalLink className="h-3 w-3" />
                            </a>
                          </div>
                          <p className="mt-1 text-slate-700">{iss.detail}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Internal Link Opportunities */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Gợi ý gắn Internal Link cho bài mới xuất bản</CardTitle>
              <CardDescription>
                Danh sách bài cũ cùng cụm chủ đề nên trỏ link nội bộ về bài mới (chống trang mồ côi).
              </CardDescription>
            </CardHeader>
            <CardContent className="text-xs">
              {!signalsQuery.data?.internal_link_opportunities?.opportunities?.length ? (
                <p className="text-slate-500">
                  Chưa có gợi ý Internal Link nào (hoặc chưa chạy tác vụ Gợi ý gắn Internal Link).
                </p>
              ) : (
                <div className="space-y-4">
                  {signalsQuery.data.internal_link_opportunities.opportunities.map((opp) => (
                    <div key={opp.target_url} className="rounded-xl border border-slate-200 p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <p className="font-semibold text-slate-900">
                            Bài đích mới: {opp.target_title || opp.target_slug}
                          </p>
                          <a
                            href={opp.target_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-[11px] text-indigo-600 hover:underline"
                          >
                            {opp.target_url}
                          </a>
                        </div>
                        <Badge variant="secondary">Xuất bản: {opp.published_date || "—"}</Badge>
                      </div>
                      <div className="mt-2.5 space-y-1.5">
                        {opp.source_candidates.map((cand, idx) => (
                          <div
                            key={`${cand.source_url}-${idx}`}
                            className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-50 px-2.5 py-2"
                          >
                            <div className="min-w-0 flex-1">
                              <p className="truncate font-medium text-slate-800">{cand.source_title}</p>
                              <p className="truncate text-[11px] text-slate-500">{cand.source_url}</p>
                              <p className="text-[11px] text-slate-600">{cand.reason}</p>
                            </div>
                            <div className="text-right">
                              <p className="text-[11px] text-slate-500">Anchor gợi ý:</p>
                              <Badge variant="info">{cand.suggested_anchor}</Badge>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* TAB 4: EXECUTION HISTORY */}
      {activeTab === "runs" && (
        <Card>
          <CardHeader className="pb-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle className="text-sm">Lịch sử chạy tự động</CardTitle>
                <CardDescription>
                  Ghi nhận đầy đủ mọi lần chạy đúng lịch, chạy bù khi mở máy và chạy tay.
                </CardDescription>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {[
                  { id: "all", label: "Tất cả" },
                  { id: "completed", label: "Hoàn tất" },
                  { id: "skipped", label: "Bỏ qua" },
                  { id: "failed", label: "Lỗi" },
                ].map((f) => (
                  <Button
                    key={f.id}
                    size="sm"
                    variant={runStatusFilter === f.id ? "default" : "outline"}
                    onClick={() => setRunStatusFilter(f.id)}
                  >
                    {f.label}
                  </Button>
                ))}
              </div>
            </div>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            {recentRuns.length === 0 ? (
              <p className="py-8 text-center text-xs text-slate-500">
                Chưa có lượt chạy tự động nào.
              </p>
            ) : (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-2 pr-3">Thời gian</th>
                    <th className="py-2 px-2">Tác vụ / Dự án</th>
                    <th className="py-2 px-2">Kiểu chạy</th>
                    <th className="py-2 px-2 text-center">Trạng thái</th>
                    <th className="py-2 px-2">Tóm tắt kết quả</th>
                    <th className="py-2 pl-2 text-right">AI / Thời lượng</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {recentRuns.map((run) => (
                    <tr key={run.id} className="hover:bg-slate-50">
                      <td className="whitespace-nowrap py-2.5 pr-3 text-slate-600">
                        {formatDateTimeVn(run.started_at)}
                      </td>
                      <td className="py-2.5 px-2">
                        <p className="font-semibold text-slate-900">{run.display_name}</p>
                        <p className="text-[11px] text-slate-500">
                          {run.project_name || run.project_slug || "Toàn hệ thống"}
                        </p>
                      </td>
                      <td className="whitespace-nowrap py-2.5 px-2 text-slate-600">
                        {triggerLabel(run.trigger_type)}
                      </td>
                      <td className="py-2.5 px-2 text-center">{runStatusBadge(run.status)}</td>
                      <td className="max-w-md py-2.5 px-2 text-slate-700">
                        <p>{run.summary_text}</p>
                        {run.error_message && (
                          <p className="mt-0.5 text-[11px] text-rose-600">{run.error_message}</p>
                        )}
                      </td>
                      <td className="whitespace-nowrap py-2.5 pl-2 text-right text-slate-600">
                        <p className="inline-flex items-center gap-1">
                          <Cpu className="h-3 w-3 text-slate-400" />
                          {formatCompactNumber(run.tokens_used)} tk ({formatUsd(run.cost_usd)})
                        </p>
                        <p className="text-[11px] text-slate-400">
                          {run.duration_seconds != null ? `${run.duration_seconds}s` : "..."}
                        </p>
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
  );
}
