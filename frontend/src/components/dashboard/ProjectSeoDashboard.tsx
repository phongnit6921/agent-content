import React, { useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  ExternalLink,
  Globe,
  Layers,
  Monitor,
  MousePointerClick,
  RefreshCw,
  Search,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Tablet,
  Target,
  TrendingUp,
  Zap,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { ContentActivitySection } from "@/components/dashboard/ContentActivitySection";
import type { ProjectDashboardResponse } from "@/types/api";
import { cn, formatCompactNumber, formatNumber } from "@/lib/utils";

interface ProjectSeoDashboardProps {
  data: ProjectDashboardResponse;
  gscRange: "7d" | "28d" | "90d";
  onChangeRange: (range: "7d" | "28d" | "90d") => void;
  onRefreshLive: () => void;
  isRefreshing: boolean;
}

const CHANNEL_COLORS: Record<string, string> = {
  "Organic Search": "#10b981",
  "Paid Search": "#4f46e5",
  Direct: "#f59e0b",
  "Organic Social": "#0ea5e9",
  Referral: "#8b5cf6",
  "Cross-network": "#6366f1",
  "AI Assistant": "#ec4899",
  "Paid Social": "#f97316",
  Unassigned: "#94a3b8",
};

const CHANNEL_LABELS_VI: Record<string, string> = {
  "Organic Search": "SEO Tự nhiên",
  "Paid Search": "Quảng cáo Search",
  Direct: "Trực tiếp",
  "Organic Social": "MXH Tự nhiên",
  Referral: "Giới thiệu",
  "Cross-network": "Đa mạng (PMax)",
  "AI Assistant": "Trợ lý AI (GEO)",
  "Paid Social": "Quảng cáo MXH",
  Unassigned: "Chưa phân loại",
};

const BUCKET_COLORS: Record<string, string> = {
  top_1_3: "#10b981",
  top_4_10: "#4f46e5",
  top_11_20: "#f59e0b",
  beyond_20: "#94a3b8",
};

const FLAG_META: Record<
  string,
  { label: string; variant: "success" | "info" | "warning" | "destructive" | "secondary" }
> = {
  HEALTHY: { label: "Ổn định", variant: "success" },
  QUICK_WIN: { label: "Cơ hội nhanh", variant: "info" },
  CANNIBALIZATION: { label: "Ăn thịt từ khóa", variant: "warning" },
  CONTENT_DECAY: { label: "Suy giảm", variant: "destructive" },
  CRITICAL_DROP: { label: "Tụt mạnh", variant: "destructive" },
  INSUFFICIENT_DATA: { label: "Ít dữ liệu", variant: "secondary" },
};

function formatShortDate(iso: string): string {
  if (!iso || iso.length < 10) return iso;
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
}

function shortenPath(url: string): string {
  try {
    const u = new URL(url);
    const p = u.pathname === "/" ? "/ (Trang chủ)" : u.pathname;
    return p.length > 52 ? `${p.slice(0, 50)}…` : p;
  } catch {
    return url.length > 52 ? `${url.slice(0, 50)}…` : url;
  }
}

function positionBadgeClass(pos: number): string {
  if (pos <= 3.5) return "bg-emerald-50 text-emerald-700 border-emerald-200";
  if (pos <= 10.5) return "bg-indigo-50 text-indigo-700 border-indigo-200";
  if (pos <= 20.5) return "bg-amber-50 text-amber-700 border-amber-200";
  return "bg-slate-100 text-slate-600 border-slate-200";
}

function DeltaPill({
  value,
  invertGood = false,
  suffix = "%",
}: {
  value: number | null | undefined;
  invertGood?: boolean;
  suffix?: string;
}) {
  if (value === null || value === undefined || Number.isNaN(value)) return null;
  const isGood = invertGood ? value <= 0 : value >= 0;
  const isPositiveSign = value > 0;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-[11px] font-semibold",
        isGood ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"
      )}
    >
      {value >= 0 ? (
        <ArrowUpRight className="h-3 w-3" />
      ) : (
        <ArrowDownRight className="h-3 w-3" />
      )}
      {isPositiveSign ? "+" : ""}
      {value}
      {suffix}
    </span>
  );
}

export function ProjectSeoDashboard({
  data,
  gscRange,
  onChangeRange,
  onRefreshLive,
  isRefreshing,
}: ProjectSeoDashboardProps) {
  const [gscChartMode, setGscChartMode] = useState<"traffic" | "rank_ctr">("traffic");
  const [ga4ChartMode, setGa4ChartMode] = useState<"channels" | "conversions">("channels");
  const [bucketMetric, setBucketMetric] = useState<"query_count" | "clicks">("query_count");
  const [queryTab, setQueryTab] = useState<"top" | "quick_wins">("top");

  const {
    kpis,
    data_sources: sources,
    gsc_trend,
    ga4_daily_trend = [],
    ga4_channel_mix = [],
    gsc_position_buckets = [],
    gsc_devices = [],
    top_queries = [],
    quick_win_queries = [],
    top_pages = [],
    tech_health_pillars = [],
    url_health_flags = {},
    content_pipeline = [],
    content_activity,
    cluster_progress,
    changelog_roi,
  } = data;

  const clusterChartHeight = Math.max(260, cluster_progress.length * 36);
  const rangeLabel = gscRange === "7d" ? "7 ngày" : gscRange === "28d" ? "28 ngày" : "90 ngày";

  const posDelta =
    kpis.avg_position_prev !== null &&
    kpis.avg_position_prev !== undefined &&
    kpis.avg_position_prev > 0
      ? Number((kpis.avg_position - kpis.avg_position_prev).toFixed(1))
      : null;

  const channelChartData = useMemo(() => {
    const top = ga4_channel_mix.slice(0, 6).map((c) => ({
      ...c,
      displayName: CHANNEL_LABELS_VI[c.channel] || c.channel,
      color: CHANNEL_COLORS[c.channel] || "#64748b",
    }));
    const rest = ga4_channel_mix.slice(6);
    if (rest.length > 0) {
      const restSessions = rest.reduce((s, r) => s + r.sessions, 0);
      const restEngaged = rest.reduce((s, r) => s + r.engaged_sessions, 0);
      const restEvents = rest.reduce((s, r) => s + r.key_events, 0);
      const restShare = Number(rest.reduce((s, r) => s + r.share_pct, 0).toFixed(1));
      top.push({
        channel: "Other",
        displayName: "Kênh khác",
        sessions: restSessions,
        engaged_sessions: restEngaged,
        engagement_rate_pct:
          restSessions > 0 ? Number(((restEngaged / restSessions) * 100).toFixed(1)) : 0,
        key_events: Number(restEvents.toFixed(1)),
        share_pct: restShare,
        color: "#cbd5e1",
      });
    }
    return top;
  }, [ga4_channel_mix]);

  const radarData = useMemo(
    () =>
      tech_health_pillars.map((p) => ({
        subject: p.short_name || p.name,
        fullName: p.name,
        score: p.score,
        fullMark: 100,
      })),
    [tech_health_pillars]
  );

  const activeQueries = queryTab === "top" ? top_queries : quick_win_queries;
  const totalPipelineJobs = content_pipeline.reduce((sum, s) => sum + s.count, 0);

  return (
    <div className="space-y-6">
      {/* =================================================================== */}
      {/* HEADER + DATA SOURCES + RANGE CONTROLS                              */}
      {/* =================================================================== */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-lg font-bold tracking-tight text-slate-900">
              Tổng quan SEO: {data.project.name}
            </h1>
            <a
              href={data.project.domain}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-xs font-medium text-slate-600 transition hover:border-indigo-300 hover:text-indigo-700"
            >
              <Globe className="h-3 w-3" />
              {data.project.domain.replace(/^https?:\/\//, "")}
              <ExternalLink className="h-3 w-3 opacity-60" />
            </a>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <Badge variant={sources?.gsc_source === "live_api" ? "success" : sources?.gsc_source === "snapshot" ? "warning" : "secondary"}>
              GSC: {sources?.gsc_source === "live_api" ? "Dữ liệu trực tiếp" : sources?.gsc_source === "snapshot" ? "Snapshot" : "Chưa kết nối"}
            </Badge>
            <Badge variant={sources?.ga4_source === "live_api" ? "success" : "secondary"}>
              GA4: {sources?.ga4_source === "live_api" ? "Dữ liệu trực tiếp" : "Chưa kết nối"}
            </Badge>
            <Badge variant={sources?.has_tech_audit ? "info" : "secondary"}>
              Audit: {kpis.tech_audit_date ? formatShortDate(kpis.tech_audit_date) : "Chưa quét"}
            </Badge>
            {sources?.wordpress_source === "live_api" ? (
              <Badge variant="success">WordPress: Dữ liệu trực tiếp</Badge>
            ) : sources?.wordpress_source === "auth_required" ? (
              <Badge variant="warning">WordPress: Cần xác thực</Badge>
            ) : (
              sources?.has_wordpress && <Badge variant="secondary">WordPress</Badge>
            )}
            {sources?.gsc_start_date && sources?.gsc_end_date && (
              <span className="ml-1 text-slate-500">
                Kỳ GSC: {formatShortDate(sources.gsc_start_date)} – {formatShortDate(sources.gsc_end_date)}
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-xl border border-slate-200 bg-slate-100/80 p-0.5 text-xs">
            {(["7d", "28d", "90d"] as const).map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => onChangeRange(r)}
                className={cn(
                  "rounded-lg px-3 py-1.5 font-medium transition",
                  gscRange === r
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                {r === "7d" ? "7 ngày" : r === "28d" ? "28 ngày" : "90 ngày"}
              </button>
            ))}
          </div>
          <Button
            size="sm"
            variant="outline"
            onClick={onRefreshLive}
            disabled={isRefreshing}
            title="Kéo dữ liệu mới nhất trực tiếp từ GSC & GA4 (bỏ qua cache)"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", isRefreshing && "animate-spin")} />
            {isRefreshing ? "Đang đồng bộ..." : "Làm mới"}
          </Button>
        </div>
      </div>

      {/* =================================================================== */}
      {/* ROW 1: 6 CORE SEO KPI CARDS (GSC + GA4 + TOPICAL MAP + TECH AUDIT)  */}
      {/* =================================================================== */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {/* KPI 1: GSC Clicks & Impressions */}
        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <CardDescription>Lượt nhấp Tự nhiên · GSC ({rangeLabel})</CardDescription>
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                <MousePointerClick className="h-4 w-4" />
              </div>
            </div>
            <div className="flex items-baseline gap-2.5">
              <CardTitle className="text-2xl font-bold">
                {formatNumber(kpis.clicks_current)}
              </CardTitle>
              <DeltaPill value={kpis.clicks_change_pct} />
            </div>
          </CardHeader>
          <CardContent className="flex items-center justify-between text-xs text-slate-500">
            <span>
              <strong className="text-slate-800">{formatNumber(kpis.impressions_current)}</strong> hiển thị
            </span>
            <span
              className={cn(
                "font-medium",
                kpis.impressions_change_pct >= 0 ? "text-emerald-600" : "text-rose-600"
              )}
            >
              {kpis.impressions_change_pct >= 0 ? "+" : ""}
              {kpis.impressions_change_pct}% hiển thị
            </span>
          </CardContent>
        </Card>

        {/* KPI 2: GSC Avg Position, CTR & Ranked Queries */}
        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <CardDescription>Vị trí &amp; Tỷ lệ nhấp TB · GSC</CardDescription>
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-sky-50 text-sky-600">
                <TrendingUp className="h-4 w-4" />
              </div>
            </div>
            <div className="flex items-baseline gap-2.5">
              <CardTitle className="text-2xl font-bold">
                {kpis.avg_position > 0 ? `#${kpis.avg_position.toFixed(1)}` : "—"}
              </CardTitle>
              {posDelta !== null && (
                <DeltaPill value={posDelta} invertGood suffix=" bậc" />
              )}
              <span className="ml-auto text-sm font-semibold text-slate-700">
                CTR {kpis.avg_ctr_pct}%
              </span>
            </div>
          </CardHeader>
          <CardContent className="flex items-center justify-between text-xs text-slate-500">
            <span>
              <strong className="text-slate-800">
                {formatNumber(sources?.total_ranked_queries || 0)}
              </strong>{" "}
              từ khóa xếp hạng
            </span>
            <span>
              <strong className="text-slate-800">
                {formatNumber(sources?.total_ranked_pages || 0)}
              </strong>{" "}
              trang có hiển thị
            </span>
          </CardContent>
        </Card>

        {/* KPI 3: GA4 Organic Search & AI Assistant (GEO) */}
        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <CardDescription>Phiên Tự nhiên &amp; GEO AI · GA4 ({rangeLabel})</CardDescription>
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600">
                <Search className="h-4 w-4" />
              </div>
            </div>
            <div className="flex items-baseline gap-2.5">
              <CardTitle className="text-2xl font-bold">
                {sources?.ga4_source === "live_api"
                  ? formatNumber(kpis.ga4_organic_sessions || 0)
                  : "—"}
              </CardTitle>
              <DeltaPill value={kpis.ga4_organic_change_pct} />
              {(kpis.ga4_ai_sessions || 0) > 0 && (
                <Badge variant="info" className="ml-auto bg-fuchsia-50 text-fuchsia-700 border-fuchsia-200">
                  <Sparkles className="h-3 w-3" />
                  {formatNumber(kpis.ga4_ai_sessions || 0)} AI
                </Badge>
              )}
            </div>
          </CardHeader>
          <CardContent className="flex items-center justify-between text-xs text-slate-500">
            <span>
              Chiếm <strong className="text-slate-800">{kpis.ga4_organic_share_pct || 0}%</strong> tổng lưu lượng
            </span>
            <span>
              <strong className="text-emerald-700">{formatNumber(kpis.ga4_organic_key_events || 0)}</strong> chuyển đổi SEO
            </span>
          </CardContent>
        </Card>

        {/* KPI 4: GA4 Total Sessions, Engagement Rate & Conversions */}
        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <CardDescription>Tổng phiên &amp; Chuyển đổi · GA4</CardDescription>
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
                <Activity className="h-4 w-4" />
              </div>
            </div>
            <div className="flex items-baseline gap-2.5">
              <CardTitle className="text-2xl font-bold">
                {sources?.ga4_source === "live_api"
                  ? formatNumber(kpis.ga4_total_sessions || 0)
                  : "—"}
              </CardTitle>
              <DeltaPill value={kpis.ga4_total_change_pct} />
            </div>
          </CardHeader>
          <CardContent className="flex items-center justify-between text-xs text-slate-500">
            <span>
              Tương tác: <strong className="text-slate-800">{kpis.ga4_engagement_rate_pct || 0}%</strong>
            </span>
            <span>
              <strong className="text-indigo-700">{formatNumber(kpis.ga4_key_events || 0)}</strong> sự kiện chuyển đổi
            </span>
          </CardContent>
        </Card>

        {/* KPI 5: Topical Map Coverage */}
        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <CardDescription>Tiến độ Bản đồ chủ đề</CardDescription>
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-teal-50 text-teal-600">
                <Layers className="h-4 w-4" />
              </div>
            </div>
            <div className="flex items-baseline justify-between gap-2">
              <CardTitle className="text-2xl font-bold">
                {kpis.topical_map_done} / {kpis.topical_map_total}
              </CardTitle>
              <span className="text-xs font-semibold text-emerald-700">
                {kpis.topical_map_pct}%
              </span>
            </div>
          </CardHeader>
          <CardContent className="space-y-1.5">
            <Progress value={kpis.topical_map_pct} barClassName="bg-emerald-600" />
            <div className="flex items-center justify-between text-[11px] text-slate-500">
              <span>{cluster_progress.length} cụm chủ đề</span>
              <span>
                {kpis.pending_approvals_count > 0
                  ? `${kpis.pending_approvals_count} bài chờ xử lý`
                  : `${kpis.jobs_cms_draft_count || 0} bản nháp WP`}
              </span>
            </div>
          </CardContent>
        </Card>

        {/* KPI 6: Tech Health & Content Health Signals */}
        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <CardDescription>Chất lượng Kỹ thuật &amp; Cảnh báo SEO</CardDescription>
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-amber-50 text-amber-600">
                <ShieldCheck className="h-4 w-4" />
              </div>
            </div>
            <div className="flex items-baseline gap-2.5">
              <CardTitle className="text-2xl font-bold">
                {kpis.tech_health_score !== null ? `${kpis.tech_health_score} / 100` : "Chưa quét"}
              </CardTitle>
              {kpis.tech_health_score !== null && (
                <Badge
                  variant={
                    kpis.tech_health_score >= 80
                      ? "success"
                      : kpis.tech_health_score >= 60
                      ? "warning"
                      : "destructive"
                  }
                >
                  {kpis.tech_health_score >= 80
                    ? "Tốt"
                    : kpis.tech_health_score >= 60
                    ? "Cần tối ưu"
                    : "Cần sửa lỗi"}
                </Badge>
              )}
            </div>
          </CardHeader>
          <CardContent className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <Badge variant={(kpis.quick_win_count || 0) > 0 ? "info" : "secondary"}>
              <Zap className="h-3 w-3" />
              {kpis.quick_win_count || 0} Quick Win
            </Badge>
            <Badge variant={(kpis.cannibalization_count || 0) > 0 ? "warning" : "secondary"}>
              {kpis.cannibalization_count || 0} Ăn thịt
            </Badge>
            <Badge
              variant={
                kpis.content_decay_count + kpis.critical_drop_count > 0
                  ? "destructive"
                  : "success"
              }
            >
              <AlertTriangle className="h-3 w-3" />
              {kpis.content_decay_count + kpis.critical_drop_count} Suy giảm
            </Badge>
          </CardContent>
        </Card>
      </div>

      {/* =================================================================== */}
      {/* ROW 1.5: WORDPRESS CONTENT ACTIVITY (NEWLY PUBLISHED & EDITED)      */}
      {/* =================================================================== */}
      <ContentActivitySection activity={content_activity} />

      {/* =================================================================== */}
      {/* ROW 2: PRIMARY TIME-SERIES TREND CHARTS (GSC DAILY + GA4 DAILY)     */}
      {/* =================================================================== */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        {/* CHART 1: GSC Daily Trend (Traffic vs Position/CTR toggle) */}
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 pb-3">
            <div>
              <CardTitle>Xu hướng Google Search Console ({rangeLabel})</CardTitle>
              <CardDescription>
                {gscChartMode === "traffic"
                  ? "Diễn biến Lượt nhấp và Lượt hiển thị tìm kiếm tự nhiên theo từng ngày."
                  : "Diễn biến Vị trí trung bình (càng cao càng tốt) và Tỷ lệ nhấp CTR (%)."}
              </CardDescription>
            </div>
            <div className="flex rounded-xl border border-slate-200 bg-slate-100/80 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setGscChartMode("traffic")}
                className={cn(
                  "rounded-lg px-2.5 py-1 font-medium transition",
                  gscChartMode === "traffic"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                Nhấp &amp; Hiển thị
              </button>
              <button
                type="button"
                onClick={() => setGscChartMode("rank_ctr")}
                className={cn(
                  "rounded-lg px-2.5 py-1 font-medium transition",
                  gscChartMode === "rank_ctr"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                Vị trí &amp; CTR
              </button>
            </div>
          </CardHeader>
          <CardContent>
            {gsc_trend.length === 0 ? (
              <div className="flex h-72 items-center justify-center rounded-xl border border-dashed border-slate-200 px-4 text-center text-xs text-slate-500">
                Chưa có dữ liệu Google Search Console. Hãy kiểm tra kết nối GSC trong Cài đặt dự án.
              </div>
            ) : gscChartMode === "traffic" ? (
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={gsc_trend} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                    <defs>
                      <linearGradient id="gscClicksGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.25} />
                        <stop offset="95%" stopColor="#4f46e5" stopOpacity={0.0} />
                      </linearGradient>
                      <linearGradient id="gscImprGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#0ea5e9" stopOpacity={0.2} />
                        <stop offset="95%" stopColor="#0ea5e9" stopOpacity={0.0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis
                      dataKey="date"
                      tickFormatter={formatShortDate}
                      tick={{ fontSize: 11, fill: "#64748b" }}
                      minTickGap={18}
                    />
                    <YAxis
                      yAxisId="left"
                      tickFormatter={(v: number) => formatCompactNumber(v)}
                      tick={{ fontSize: 11, fill: "#4f46e5" }}
                      width={42}
                    />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      tickFormatter={(v: number) => formatCompactNumber(v)}
                      tick={{ fontSize: 11, fill: "#0ea5e9" }}
                      width={44}
                    />
                    <Tooltip
                      labelFormatter={(label: string) => `Ngày ${formatShortDate(label)} (${label})`}
                      formatter={(value: number, name: string) => [formatNumber(value), name]}
                      contentStyle={{
                        borderRadius: "12px",
                        borderColor: "#e2e8f0",
                        fontSize: "12px",
                        boxShadow: "0 6px 18px rgba(15,23,42,0.08)",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "12px" }} />
                    <Area
                      yAxisId="left"
                      type="monotone"
                      dataKey="clicks"
                      name="Lượt nhấp"
                      stroke="#4f46e5"
                      strokeWidth={2.4}
                      fill="url(#gscClicksGrad)"
                      dot={gsc_trend.length <= 10 ? { r: 3, fill: "#4f46e5" } : false}
                      activeDot={{ r: 5 }}
                    />
                    <Area
                      yAxisId="right"
                      type="monotone"
                      dataKey="impressions"
                      name="Lượt hiển thị"
                      stroke="#0ea5e9"
                      strokeWidth={2}
                      fill="url(#gscImprGrad)"
                      dot={gsc_trend.length <= 10 ? { r: 3, fill: "#0ea5e9" } : false}
                      activeDot={{ r: 5 }}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={gsc_trend} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis
                      dataKey="date"
                      tickFormatter={formatShortDate}
                      tick={{ fontSize: 11, fill: "#64748b" }}
                      minTickGap={18}
                    />
                    <YAxis
                      yAxisId="left"
                      reversed
                      domain={["auto", "auto"]}
                      tickFormatter={(v: number) => `#${v}`}
                      tick={{ fontSize: 11, fill: "#f59e0b" }}
                      width={42}
                    />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      tickFormatter={(v: number) => `${v}%`}
                      tick={{ fontSize: 11, fill: "#10b981" }}
                      width={44}
                    />
                    <Tooltip
                      labelFormatter={(label: string) => `Ngày ${formatShortDate(label)} (${label})`}
                      formatter={(value: number, name: string) =>
                        name.includes("Vị trí") ? [`#${value}`, name] : [`${value}%`, name]
                      }
                      contentStyle={{
                        borderRadius: "12px",
                        borderColor: "#e2e8f0",
                        fontSize: "12px",
                        boxShadow: "0 6px 18px rgba(15,23,42,0.08)",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "12px" }} />
                    <Line
                      yAxisId="left"
                      type="monotone"
                      dataKey="avg_position"
                      name="Vị trí trung bình"
                      stroke="#f59e0b"
                      strokeWidth={2.4}
                      dot={gsc_trend.length <= 10 ? { r: 3, fill: "#f59e0b" } : false}
                      activeDot={{ r: 5 }}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="ctr_pct"
                      name="CTR (%)"
                      stroke="#10b981"
                      strokeWidth={2.4}
                      dot={gsc_trend.length <= 10 ? { r: 3, fill: "#10b981" } : false}
                      activeDot={{ r: 5 }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>

        {/* CHART 2: GA4 Daily Traffic Trend (Organic vs Paid vs Direct vs AI + Conversions) */}
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 pb-3">
            <div>
              <CardTitle>Xu hướng Lưu lượng &amp; Chuyển đổi GA4 ({rangeLabel})</CardTitle>
              <CardDescription>
                {ga4ChartMode === "channels"
                  ? "So sánh phiên Tự nhiên (SEO) với Trả phí, Trực tiếp & AI theo ngày."
                  : "Theo dõi phiên Organic Search cùng Chuyển đổi (Key Events) & AI Assistant."}
              </CardDescription>
            </div>
            <div className="flex rounded-xl border border-slate-200 bg-slate-100/80 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setGa4ChartMode("channels")}
                className={cn(
                  "rounded-lg px-2.5 py-1 font-medium transition",
                  ga4ChartMode === "channels"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                Theo kênh
              </button>
              <button
                type="button"
                onClick={() => setGa4ChartMode("conversions")}
                className={cn(
                  "rounded-lg px-2.5 py-1 font-medium transition",
                  ga4ChartMode === "conversions"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                SEO &amp; Chuyển đổi
              </button>
            </div>
          </CardHeader>
          <CardContent>
            {ga4_daily_trend.length === 0 ? (
              <div className="flex h-72 items-center justify-center rounded-xl border border-dashed border-slate-200 px-4 text-center text-xs text-slate-500">
                Chưa có dữ liệu GA4 theo ngày. Hãy cấu hình GA4 Property ID và quyền truy cập trong Dự án &amp; Cài đặt.
              </div>
            ) : ga4ChartMode === "channels" ? (
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={ga4_daily_trend} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis
                      dataKey="date"
                      tickFormatter={formatShortDate}
                      tick={{ fontSize: 11, fill: "#64748b" }}
                      minTickGap={18}
                    />
                    <YAxis
                      tickFormatter={(v: number) => formatCompactNumber(v)}
                      tick={{ fontSize: 11, fill: "#64748b" }}
                      width={42}
                    />
                    <Tooltip
                      labelFormatter={(label: string) => `Ngày ${formatShortDate(label)} (${label})`}
                      formatter={(value: number, name: string) => [formatNumber(value), name]}
                      contentStyle={{
                        borderRadius: "12px",
                        borderColor: "#e2e8f0",
                        fontSize: "12px",
                        boxShadow: "0 6px 18px rgba(15,23,42,0.08)",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "12px" }} />
                    <Area
                      type="monotone"
                      dataKey="organic_sessions"
                      name="Tìm kiếm tự nhiên"
                      stackId="1"
                      stroke="#10b981"
                      fill="#10b981"
                      fillOpacity={0.75}
                    />
                    <Area
                      type="monotone"
                      dataKey="paid_sessions"
                      name="Quảng cáo trả phí"
                      stackId="1"
                      stroke="#6366f1"
                      fill="#6366f1"
                      fillOpacity={0.45}
                    />
                    <Area
                      type="monotone"
                      dataKey="direct_sessions"
                      name="Trực tiếp"
                      stackId="1"
                      stroke="#f59e0b"
                      fill="#f59e0b"
                      fillOpacity={0.45}
                    />
                    <Area
                      type="monotone"
                      dataKey="other_sessions"
                      name="MXH & Giới thiệu"
                      stackId="1"
                      stroke="#0ea5e9"
                      fill="#0ea5e9"
                      fillOpacity={0.35}
                    />
                    <Area
                      type="monotone"
                      dataKey="ai_sessions"
                      name="Trợ lý AI (GEO)"
                      stackId="1"
                      stroke="#ec4899"
                      fill="#ec4899"
                      fillOpacity={0.8}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={ga4_daily_trend} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis
                      dataKey="date"
                      tickFormatter={formatShortDate}
                      tick={{ fontSize: 11, fill: "#64748b" }}
                      minTickGap={18}
                    />
                    <YAxis
                      yAxisId="left"
                      tickFormatter={(v: number) => formatCompactNumber(v)}
                      tick={{ fontSize: 11, fill: "#10b981" }}
                      width={42}
                    />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      tick={{ fontSize: 11, fill: "#e11d48" }}
                      width={36}
                    />
                    <Tooltip
                      labelFormatter={(label: string) => `Ngày ${formatShortDate(label)} (${label})`}
                      formatter={(value: number, name: string) => [formatNumber(value), name]}
                      contentStyle={{
                        borderRadius: "12px",
                        borderColor: "#e2e8f0",
                        fontSize: "12px",
                        boxShadow: "0 6px 18px rgba(15,23,42,0.08)",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "12px" }} />
                    <Bar
                      yAxisId="left"
                      dataKey="organic_sessions"
                      name="Phiên Tự nhiên (Organic)"
                      fill="#10b981"
                      fillOpacity={0.8}
                      radius={[4, 4, 0, 0]}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="key_events"
                      name="Chuyển đổi (Key Events)"
                      stroke="#e11d48"
                      strokeWidth={2.4}
                      dot={{ r: 2.5, fill: "#e11d48" }}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="ai_sessions"
                      name="Phiên Trợ lý AI"
                      stroke="#ec4899"
                      strokeWidth={2}
                      strokeDasharray="4 3"
                      dot={false}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* =================================================================== */}
      {/* ROW 3: 3 SEO DEPTH CHARTS (RANK BUCKETS + CHANNEL MIX + DEVICES)    */}
      {/* =================================================================== */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* CHART 3: Keyword Ranking Position Distribution */}
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2 pb-2">
            <div className="min-w-0">
              <CardTitle className="text-sm">Phân bổ Thứ hạng Từ khóa</CardTitle>
              <CardDescription>
                {formatNumber(sources?.total_ranked_queries || 0)} từ khóa đang có hiển thị GSC
              </CardDescription>
            </div>
            <div className="flex shrink-0 rounded-lg border border-slate-200 bg-slate-100/80 p-0.5 text-[10.5px]">
              <button
                type="button"
                onClick={() => setBucketMetric("query_count")}
                className={cn(
                  "whitespace-nowrap rounded-md px-2 py-0.5 font-medium transition",
                  bucketMetric === "query_count"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600"
                )}
              >
                Từ khóa
              </button>
              <button
                type="button"
                onClick={() => setBucketMetric("clicks")}
                className={cn(
                  "whitespace-nowrap rounded-md px-2 py-0.5 font-medium transition",
                  bucketMetric === "clicks"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600"
                )}
              >
                Lượt nhấp
              </button>
            </div>
          </CardHeader>
          <CardContent>
            {gsc_position_buckets.length === 0 ? (
              <div className="flex h-56 items-center justify-center rounded-xl border border-dashed border-slate-200 text-xs text-slate-500">
                Chưa có dữ liệu phân bổ thứ hạng từ khóa.
              </div>
            ) : (
              <div className="space-y-3">
                <div className="h-52 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={gsc_position_buckets.map((b) => ({
                        ...b,
                        shortLabel: b.bucket === "beyond_20" ? "> Top 20" : b.label,
                      }))}
                      margin={{ top: 8, right: 8, left: -12, bottom: 0 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                      <XAxis
                        dataKey="shortLabel"
                        interval={0}
                        tick={{ fontSize: 10.5, fill: "#475569" }}
                      />
                      <YAxis
                        tickFormatter={(v: number) => formatCompactNumber(v)}
                        tick={{ fontSize: 11, fill: "#64748b" }}
                      />
                      <Tooltip
                        formatter={(value: number) => [
                          formatNumber(value),
                          bucketMetric === "query_count" ? "Số từ khóa" : "Lượt nhấp",
                        ]}
                        contentStyle={{
                          borderRadius: "10px",
                          borderColor: "#e2e8f0",
                          fontSize: "12px",
                        }}
                      />
                      <Bar dataKey={bucketMetric} radius={[6, 6, 0, 0]} maxBarSize={42}>
                        {gsc_position_buckets.map((entry) => (
                          <Cell
                            key={entry.bucket}
                            fill={BUCKET_COLORS[entry.bucket] || "#6366f1"}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  {gsc_position_buckets.map((b) => (
                    <div
                      key={b.bucket}
                      className="flex items-center justify-between gap-1.5 rounded-lg border border-slate-100 bg-slate-50/80 px-2.5 py-1.5"
                    >
                      <span className="flex min-w-0 items-center gap-1.5 whitespace-nowrap font-medium text-slate-700">
                        <span
                          className="h-2 w-2 shrink-0 rounded-full"
                          style={{ backgroundColor: BUCKET_COLORS[b.bucket] || "#6366f1" }}
                        />
                        {b.bucket === "beyond_20" ? "> Top 20" : b.label}
                      </span>
                      <span className="shrink-0 font-semibold text-slate-900">
                        {formatNumber(b.query_count)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* CHART 4: GA4 Channel Mix Donut */}
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Cơ cấu Kênh Lưu lượng (GA4)</CardTitle>
            <CardDescription>
              Tỷ trọng phiên &amp; chuyển đổi giữa các kênh trong {rangeLabel}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {channelChartData.length === 0 ? (
              <div className="flex h-56 items-center justify-center rounded-xl border border-dashed border-slate-200 text-xs text-slate-500">
                Chưa có dữ liệu phân bổ kênh từ GA4.
              </div>
            ) : (
              <div className="space-y-3">
                <div className="relative h-48 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={channelChartData}
                        dataKey="sessions"
                        nameKey="displayName"
                        cx="50%"
                        cy="50%"
                        innerRadius={52}
                        outerRadius={78}
                        paddingAngle={2}
                      >
                        {channelChartData.map((item) => (
                          <Cell key={item.channel} fill={item.color} />
                        ))}
                      </Pie>
                      <Tooltip
                        formatter={(value: number, name: string) => [
                          `${formatNumber(value)} phiên`,
                          name,
                        ]}
                        contentStyle={{
                          borderRadius: "10px",
                          borderColor: "#e2e8f0",
                          fontSize: "12px",
                        }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                  <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                    <span className="text-base font-bold text-slate-900">
                      {formatCompactNumber(kpis.ga4_total_sessions || 0)}
                    </span>
                    <span className="text-[10px] font-medium text-slate-500">tổng phiên</span>
                  </div>
                </div>
                <div className="space-y-1 text-[11px]">
                  {channelChartData.map((ch) => (
                    <div
                      key={ch.channel}
                      className="flex items-center justify-between gap-2 rounded-lg px-2 py-1 hover:bg-slate-50"
                    >
                      <span className="flex min-w-0 items-center gap-1.5 font-medium text-slate-700">
                        <span
                          className="h-2.5 w-2.5 shrink-0 rounded-full"
                          style={{ backgroundColor: ch.color }}
                        />
                        <span className="truncate">{ch.displayName}</span>
                      </span>
                      <span className="shrink-0 whitespace-nowrap text-slate-500">
                        <strong className="text-slate-900">{formatNumber(ch.sessions)}</strong>{" "}
                        ({ch.share_pct}%)
                        {ch.key_events > 0 && (
                          <span className="ml-1 font-semibold text-emerald-700">
                            · {ch.key_events} CV
                          </span>
                        )}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* CHART 5: GSC Device Breakdown */}
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Hiệu quả theo Thiết bị (GSC)</CardTitle>
            <CardDescription>
              So sánh Lượt nhấp, Hiển thị, CTR &amp; Vị trí giữa Mobile và Desktop
            </CardDescription>
          </CardHeader>
          <CardContent>
            {gsc_devices.length === 0 ? (
              <div className="flex h-56 items-center justify-center rounded-xl border border-dashed border-slate-200 text-xs text-slate-500">
                Chưa có dữ liệu thiết bị từ Google Search Console.
              </div>
            ) : (
              <div className="space-y-4">
                {/* Stacked proportional bar */}
                <div className="space-y-1.5">
                  <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-100">
                    {gsc_devices.map((d) => {
                      const color =
                        d.device === "MOBILE"
                          ? "bg-indigo-600"
                          : d.device === "DESKTOP"
                          ? "bg-emerald-500"
                          : "bg-amber-400";
                      return (
                        <div
                          key={d.device}
                          className={cn("h-full transition-all", color)}
                          style={{ width: `${Math.max(2, d.share_pct)}%` }}
                          title={`${d.label}: ${d.share_pct}%`}
                        />
                      );
                    })}
                  </div>
                  <div className="flex flex-wrap justify-between gap-2 text-[11px] text-slate-500">
                    {gsc_devices.map((d) => (
                      <span key={d.device} className="font-medium">
                        {d.label}: <strong className="text-slate-800">{d.share_pct}%</strong>
                      </span>
                    ))}
                  </div>
                </div>

                {/* Device Detail Cards */}
                <div className="space-y-2.5">
                  {gsc_devices.map((d) => {
                    const Icon =
                      d.device === "MOBILE"
                        ? Smartphone
                        : d.device === "DESKTOP"
                        ? Monitor
                        : Tablet;
                    const accent =
                      d.device === "MOBILE"
                        ? "bg-indigo-50 text-indigo-600"
                        : d.device === "DESKTOP"
                        ? "bg-emerald-50 text-emerald-600"
                        : "bg-amber-50 text-amber-600";
                    return (
                      <div
                        key={d.device}
                        className="rounded-xl border border-slate-200/80 bg-slate-50/60 p-3"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <div
                              className={cn(
                                "flex h-7 w-7 items-center justify-center rounded-lg",
                                accent
                              )}
                            >
                              <Icon className="h-3.5 w-3.5" />
                            </div>
                            <div>
                              <p className="text-xs font-semibold text-slate-900">{d.label}</p>
                              <p className="text-[11px] text-slate-500">
                                {formatNumber(d.impressions)} hiển thị
                              </p>
                            </div>
                          </div>
                          <div className="text-right">
                            <p className="text-sm font-bold text-slate-900">
                              {formatNumber(d.clicks)} nhấp
                            </p>
                            <p className="text-[11px] text-slate-500">
                              CTR <strong className="text-slate-700">{d.ctr_pct}%</strong> · #
                              {d.avg_position}
                            </p>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* =================================================================== */}
      {/* ROW 4: ACTIONABLE SEO TABLES (TOP QUERIES / QUICK WINS + TOP PAGES) */}
      {/* =================================================================== */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        {/* TABLE 1: Top Queries & Striking Distance Quick Wins */}
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 pb-3">
            <div>
              <CardTitle className="flex items-center gap-2 text-sm">
                <Target className="h-4 w-4 text-indigo-600" />
                Hiệu quả Từ khóa (GSC · {rangeLabel})
              </CardTitle>
              <CardDescription>
                {queryTab === "top"
                  ? "Các truy vấn mang về nhiều lượt nhấp tự nhiên nhất."
                  : "Từ khóa ở vị trí 4–20 có lượng hiển thị lớn — ưu tiên tối ưu để bứt lên Top 3."}
              </CardDescription>
            </div>
            <div className="flex rounded-xl border border-slate-200 bg-slate-100/80 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setQueryTab("top")}
                className={cn(
                  "rounded-lg px-2.5 py-1 font-medium transition",
                  queryTab === "top"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                Top Từ khóa ({top_queries.length})
              </button>
              <button
                type="button"
                onClick={() => setQueryTab("quick_wins")}
                className={cn(
                  "rounded-lg px-2.5 py-1 font-medium transition",
                  queryTab === "quick_wins"
                    ? "bg-white text-amber-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                Cơ hội Top 4–20 ({quick_win_queries.length})
              </button>
            </div>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            {activeQueries.length === 0 ? (
              <p className="py-10 text-center text-xs text-slate-500">
                Chưa có dữ liệu từ khóa trong khoảng thời gian này.
              </p>
            ) : (
              <div className="max-h-[360px] overflow-y-auto pr-1">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 bg-white">
                    <tr className="border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                      <th className="py-2 pr-2">Truy vấn tìm kiếm</th>
                      <th className="py-2 px-2 text-right">Nhấp</th>
                      <th className="py-2 px-2 text-right">Hiển thị</th>
                      <th className="py-2 px-2 text-right">CTR</th>
                      <th className="py-2 pl-2 text-right">Vị trí</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {activeQueries.map((q) => (
                      <tr key={q.query} className="hover:bg-slate-50/80">
                        <td className="max-w-[260px] truncate py-2 pr-2 font-medium text-slate-800" title={q.query}>
                          {q.query}
                        </td>
                        <td className="py-2 px-2 text-right font-semibold text-slate-900">
                          {formatNumber(q.clicks)}
                        </td>
                        <td className="py-2 px-2 text-right text-slate-600">
                          {formatNumber(q.impressions)}
                        </td>
                        <td className="py-2 px-2 text-right text-slate-600">{q.ctr_pct}%</td>
                        <td className="py-2 pl-2 text-right">
                          <span
                            className={cn(
                              "inline-flex rounded-md border px-1.5 py-0.5 text-[11px] font-semibold",
                              positionBadgeClass(q.position)
                            )}
                          >
                            #{q.position}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>

        {/* TABLE 2: Top Pages (GSC + GA4 blended) */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">Trang Hút Lưu lượng Cao nhất (GSC + GA4)</CardTitle>
            <CardDescription>
              Kết hợp lượt nhấp GSC, vị trí trung bình, phiên GA4 và cảnh báo hiệu suất URL.
            </CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            {top_pages.length === 0 ? (
              <p className="py-10 text-center text-xs text-slate-500">
                Chưa có dữ liệu hiệu suất từng trang.
              </p>
            ) : (
              <div className="max-h-[360px] overflow-y-auto pr-1">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 bg-white">
                    <tr className="border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                      <th className="py-2 pr-2">Đường dẫn</th>
                      <th className="py-2 px-2 text-right">Nhấp GSC</th>
                      <th className="py-2 px-2 text-right">Vị trí</th>
                      <th className="py-2 px-2 text-right">GA4</th>
                      <th className="py-2 pl-2 text-right">Trạng thái</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {top_pages.map((pg) => {
                      const fMeta = pg.flag ? FLAG_META[pg.flag] : null;
                      return (
                        <tr key={pg.url} className="hover:bg-slate-50/80">
                          <td className="max-w-[240px] py-2 pr-2">
                            <a
                              href={pg.url}
                              target="_blank"
                              rel="noreferrer"
                              title={pg.url}
                              className="block truncate font-medium text-slate-800 hover:text-indigo-700 hover:underline"
                            >
                              {shortenPath(pg.url)}
                            </a>
                            <span className="text-[10.5px] text-slate-400">
                              {formatNumber(pg.impressions)} hiển thị · CTR {pg.ctr_pct}%
                            </span>
                          </td>
                          <td className="py-2 px-2 text-right">
                            <p className="font-semibold text-slate-900">
                              {formatNumber(pg.clicks)}
                            </p>
                            {pg.clicks_change_pct !== null && pg.clicks_change_pct !== undefined && (
                              <p
                                className={cn(
                                  "text-[10.5px] font-medium",
                                  pg.clicks_change_pct >= 0
                                    ? "text-emerald-600"
                                    : "text-rose-600"
                                )}
                              >
                                {pg.clicks_change_pct >= 0 ? "+" : ""}
                                {pg.clicks_change_pct}%
                              </p>
                            )}
                          </td>
                          <td className="py-2 px-2 text-right">
                            <span
                              className={cn(
                                "inline-flex rounded-md border px-1.5 py-0.5 text-[11px] font-semibold",
                                positionBadgeClass(pg.position)
                              )}
                            >
                              #{pg.position}
                            </span>
                          </td>
                          <td className="py-2 px-2 text-right text-slate-600">
                            {pg.ga4_sessions !== null ? (
                              <div>
                                <p className="font-medium text-slate-800">
                                  {formatNumber(pg.ga4_sessions)}
                                </p>
                                {(pg.ga4_conversions || 0) > 0 && (
                                  <p className="text-[10.5px] font-semibold text-emerald-700">
                                    {pg.ga4_conversions} CV
                                  </p>
                                )}
                              </div>
                            ) : (
                              "—"
                            )}
                          </td>
                          <td className="py-2 pl-2 text-right">
                            {fMeta ? (
                              <Badge variant={fMeta.variant} className="text-[10px]">
                                {fMeta.label}
                              </Badge>
                            ) : (
                              <span className="text-slate-400">—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* =================================================================== */}
      {/* ROW 5: TECH AUDIT 6-PILLAR RADAR + TOPICAL MAP & CONTENT PIPELINE   */}
      {/* =================================================================== */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* CHART 6: 6-Pillar Technical SEO & GEO Radar */}
        <Card className="xl:col-span-5">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Biểu đồ 6 Trụ cột Kỹ thuật &amp; GEO</CardTitle>
            <CardDescription>
              Đánh giá từ lần Audit mới nhất{" "}
              {kpis.tech_audit_date ? `(${kpis.tech_audit_date})` : ""} · Tổng điểm{" "}
              {kpis.tech_health_score !== null ? `${kpis.tech_health_score}/100` : "chưa có"}.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {radarData.length === 0 ? (
              <div className="flex h-64 items-center justify-center rounded-xl border border-dashed border-slate-200 px-4 text-center text-xs text-slate-500">
                Chưa có kết quả Audit kỹ thuật. Hãy vào mục "Audit Kỹ thuật &amp; Giám sát" để chạy quét toàn site.
              </div>
            ) : (
              <div className="space-y-3">
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <RadarChart cx="50%" cy="50%" outerRadius="68%" data={radarData}>
                      <PolarGrid stroke="#e2e8f0" />
                      <PolarAngleAxis
                        dataKey="subject"
                        tick={{ fontSize: 10.5, fill: "#334155" }}
                      />
                      <PolarRadiusAxis
                        angle={90}
                        domain={[0, 100]}
                        tick={false}
                        axisLine={false}
                      />
                      <Radar
                        name="Điểm trụ cột"
                        dataKey="score"
                        stroke="#4f46e5"
                        fill="#4f46e5"
                        fillOpacity={0.25}
                        strokeWidth={2}
                      />
                      <Tooltip
                        formatter={(value: number) => [`${value} / 100`, "Điểm"]}
                        contentStyle={{
                          borderRadius: "10px",
                          borderColor: "#e2e8f0",
                          fontSize: "12px",
                        }}
                      />
                    </RadarChart>
                  </ResponsiveContainer>
                </div>

                {/* Pillar score breakdown */}
                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  {tech_health_pillars.map((pil) => (
                    <div
                      key={pil.id}
                      className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50/70 px-2.5 py-1.5"
                    >
                      <span className="truncate font-medium text-slate-700" title={pil.name}>
                        {pil.short_name || pil.name}
                      </span>
                      <span
                        className={cn(
                          "ml-2 shrink-0 font-bold",
                          pil.score >= 85
                            ? "text-emerald-700"
                            : pil.score >= 60
                            ? "text-amber-600"
                            : "text-rose-600"
                        )}
                      >
                        {pil.score}
                      </span>
                    </div>
                  ))}
                </div>

                {/* URL Health Flags from Stage 14 */}
                {Object.keys(url_health_flags).length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-2.5 text-[11px]">
                    <span className="font-medium text-slate-500">Sức khỏe URL:</span>
                    {Object.entries(url_health_flags)
                      .filter(([, count]) => count > 0)
                      .map(([flag, count]) => {
                        const fm = FLAG_META[flag] || { label: flag, variant: "secondary" as const };
                        return (
                          <Badge key={flag} variant={fm.variant} className="text-[10px]">
                            {fm.label}: {count}
                          </Badge>
                        );
                      })}
                  </div>
                )}
              </div>
            )}
          </CardContent>
        </Card>

        {/* CHART 7: Topical Map Cluster Coverage + Module 2 Content Pipeline */}
        <Card className="xl:col-span-7">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">
              Tiến độ phủ nội dung theo Cụm chủ đề &amp; Luồng sản xuất
            </CardTitle>
            <CardDescription>
              Số bài đã hoàn thành so với kế hoạch ({cluster_progress.length} cụm ·{" "}
              {kpis.topical_map_done}/{kpis.topical_map_total} bài).
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {/* Compact Module 2 Pipeline Strip */}
            {totalPipelineJobs > 0 && (
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
                {content_pipeline.map((st) => (
                  <div
                    key={st.stage}
                    className="rounded-xl border border-slate-200/80 bg-slate-50/70 px-2.5 py-2 text-center"
                  >
                    <p className="text-base font-bold text-slate-900">{st.count}</p>
                    <p className="truncate text-[10.5px] font-medium text-slate-500" title={st.label}>
                      {st.label}
                    </p>
                  </div>
                ))}
              </div>
            )}

            {cluster_progress.length === 0 ? (
              <div className="flex h-60 items-center justify-center rounded-xl border border-dashed border-slate-200 text-xs text-slate-500">
                Chưa có dữ liệu Bản đồ chủ đề. Hãy vào mục "Chiến lược &amp; Topical Map" để quét.
              </div>
            ) : (
              <div className="max-h-[320px] w-full overflow-y-auto pr-1">
                <div style={{ height: clusterChartHeight, width: "100%" }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={cluster_progress}
                      layout="vertical"
                      margin={{ top: 4, right: 16, left: 4, bottom: 4 }}
                      barSize={16}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" horizontal={false} />
                      <XAxis type="number" tick={{ fontSize: 11, fill: "#64748b" }} />
                      <YAxis
                        type="category"
                        dataKey="cluster_name"
                        width={165}
                        interval={0}
                        tickFormatter={(val: string) =>
                          val.length > 25 ? `${val.slice(0, 23)}…` : val
                        }
                        tick={{ fontSize: 11, fill: "#334155" }}
                      />
                      <Tooltip
                        contentStyle={{
                          borderRadius: "10px",
                          borderColor: "#e2e8f0",
                          fontSize: "12px",
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: "12px" }} />
                      <Bar dataKey="completed" name="Hoàn thành" stackId="a" fill="#10b981" />
                      <Bar dataKey="in_progress" name="Đang chạy" stackId="a" fill="#f59e0b" />
                      <Bar
                        dataKey="planned"
                        name="Kế hoạch"
                        stackId="a"
                        fill="#cbd5e1"
                        radius={[0, 4, 4, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* =================================================================== */}
      {/* ROW 6: CHANGE LOG ROI TABLE (14D / 30D / 60D)                       */}
      {/* =================================================================== */}
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">
            Bảng Nhật ký hiệu quả thay đổi (Mốc đánh giá 14 – 30 – 60 ngày)
          </CardTitle>
          <CardDescription>
            Tự động ghi nhận mỗi khi bài viết được duyệt đẩy bản nháp WordPress qua bộ điều phối.
          </CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          {changelog_roi.length === 0 ? (
            <p className="py-5 text-center text-xs text-slate-500">
              Chưa có lịch sử xuất bản nào trong nhật ký theo dõi của dự án này.
            </p>
          ) : (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 font-semibold text-slate-500">
                  <th className="py-2 pr-3">Đường dẫn</th>
                  <th className="py-2 px-2">Hành động</th>
                  <th className="py-2 px-2">Ngày triển khai</th>
                  <th className="py-2 px-2">Mốc đánh giá</th>
                  <th className="py-2 px-2">Lượt nhấp trước → sau</th>
                  <th className="py-2 pl-2 text-right">Kết quả ROI</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {changelog_roi.map((item) => (
                  <tr key={item.entry_id} className="hover:bg-slate-50">
                    <td className="max-w-xs truncate py-2.5 pr-3 font-medium text-slate-900">
                      {item.url}
                    </td>
                    <td className="py-2.5 px-2">
                      <Badge variant="info">{item.action_type}</Badge>
                    </td>
                    <td className="py-2.5 px-2 text-slate-600">{item.deployed_date}</td>
                    <td className="py-2.5 px-2 text-slate-600">
                      {item.latest_milestone || "Chờ mốc 14D"}
                    </td>
                    <td className="py-2.5 px-2 text-slate-700">
                      {item.baseline_clicks_28d} →{" "}
                      {item.current_clicks_28d !== null ? item.current_clicks_28d : "—"}
                      {item.clicks_change_pct !== null && (
                        <span
                          className={cn(
                            "ml-1 font-semibold",
                            item.clicks_change_pct >= 0 ? "text-emerald-600" : "text-rose-600"
                          )}
                        >
                          ({item.clicks_change_pct >= 0 ? "+" : ""}
                          {item.clicks_change_pct}%)
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 pl-2 text-right">
                      <Badge
                        variant={
                          item.verdict === "POSITIVE"
                            ? "success"
                            : item.verdict === "NEGATIVE" || item.verdict === "NOT_INDEXED"
                            ? "destructive"
                            : "secondary"
                        }
                      >
                        {item.verdict}
                      </Badge>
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
