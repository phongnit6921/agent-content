import React, { useMemo, useState } from "react";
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
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FilePenLine,
  FilePlus2,
  Lock,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { ContentActivityItem, ProjectContentActivity } from "@/types/api";
import { cn, formatNumber } from "@/lib/utils";

interface ContentActivitySectionProps {
  activity?: ProjectContentActivity;
}

type ActivityMode = "published" | "edited";
type WindowFilter = "today" | "yesterday" | "7d" | "28d";
type TypeFilter = "all" | "post" | "page";

const WINDOW_SPECS: Array<{
  key: WindowFilter;
  label: string;
  shortLabel: string;
  countField: "today" | "yesterday" | "last_7d" | "last_28d";
}> = [
  { key: "today", label: "Hôm nay", shortLabel: "Hôm nay", countField: "today" },
  { key: "yesterday", label: "Hôm qua", shortLabel: "Hôm qua", countField: "yesterday" },
  { key: "7d", label: "7 ngày qua", shortLabel: "7 ngày", countField: "last_7d" },
  { key: "28d", label: "28 ngày qua", shortLabel: "28 ngày", countField: "last_28d" },
];

function formatShortDate(iso: string): string {
  if (!iso || iso.length < 10) return iso;
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
}

function formatDateTimeShort(iso: string): string {
  if (!iso || iso.length < 10) return iso || "—";
  const ddmm = `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
  const timePart = iso.length >= 16 ? iso.slice(11, 16) : "";
  return timePart ? `${ddmm} · ${timePart}` : ddmm;
}

function formatDateWithYear(iso: string): string {
  if (!iso || iso.length < 10) return iso || "—";
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`;
}

function matchesWindow(item: ContentActivityItem, win: WindowFilter): boolean {
  if (win === "28d") return true;
  if (win === "today") return item.bucket === "today";
  if (win === "yesterday") return item.bucket === "yesterday";
  return item.bucket === "today" || item.bucket === "yesterday" || item.bucket === "7d";
}

export function ContentActivitySection({ activity }: ContentActivitySectionProps) {
  const [mode, setMode] = useState<ActivityMode>("published");
  const [windowFilter, setWindowFilter] = useState<WindowFilter>("7d");
  const [typeFilter, setTypeFilter] = useState<TypeFilter>("all");
  const [showDetails, setShowDetails] = useState<boolean>(true);

  const source = activity?.source ?? "not_configured";

  const chartData = useMemo(() => {
    if (!activity?.daily_trend_28d?.length) return [];
    return activity.daily_trend_28d.map((pt) => ({
      ...pt,
      published_total: pt.published_posts + pt.published_pages,
      edited_total: pt.edited_posts + pt.edited_pages,
    }));
  }, [activity?.daily_trend_28d]);

  const activeRawItems = useMemo(() => {
    if (!activity) return [];
    return mode === "published" ? activity.recent_published : activity.recent_edited;
  }, [activity, mode]);

  const filteredItems = useMemo(() => {
    return activeRawItems.filter((item) => {
      if (!matchesWindow(item, windowFilter)) return false;
      if (typeFilter !== "all" && item.content_type !== typeFilter) return false;
      return true;
    });
  }, [activeRawItems, windowFilter, typeFilter]);

  const hasBothTypes = useMemo(() => {
    let hasPost = false;
    let hasPage = false;
    for (const item of activeRawItems) {
      if (item.content_type === "post") hasPost = true;
      if (item.content_type === "page") hasPage = true;
      if (hasPost && hasPage) return true;
    }
    return false;
  }, [activeRawItems]);

  const handleTileClick = (nextMode: ActivityMode, nextWindow: WindowFilter) => {
    setMode(nextMode);
    setWindowFilter(nextWindow);
    setTypeFilter("all");
    setShowDetails(true);
  };

  // Graceful non-connected / auth-required / error states
  if (source !== "wordpress_api" || !activity) {
    const isAuth = source === "auth_required";
    const isError = source === "error";
    return (
      <Card
        className={cn(
          isAuth
            ? "border-amber-200/90 bg-amber-50/40"
            : isError
            ? "border-rose-200/90 bg-rose-50/40"
            : "border-dashed border-slate-200 bg-slate-50/40"
        )}
      >
        <CardContent className="flex flex-wrap items-center justify-between gap-3 py-4">
          <div className="flex items-start gap-3">
            <div
              className={cn(
                "mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl",
                isAuth
                  ? "bg-amber-100 text-amber-700"
                  : isError
                  ? "bg-rose-100 text-rose-700"
                  : "bg-slate-200/80 text-slate-600"
              )}
            >
              {isAuth ? (
                <Lock className="h-4 w-4" />
              ) : isError ? (
                <AlertTriangle className="h-4 w-4" />
              ) : (
                <FilePlus2 className="h-4 w-4" />
              )}
            </div>
            <div>
              <p className="text-sm font-semibold text-slate-900">
                Thống kê Bài viết mới đăng &amp; Trang/Bài viết đã chỉnh sửa (WordPress)
              </p>
              <p className="mt-0.5 text-xs text-slate-600">
                {activity?.error_detail ||
                  "Cấu hình kết nối WordPress (Site URL, Username & Application Password) trong Dự án & Cài đặt để theo dõi số lượng bài mới đăng và nội dung đã chỉnh sửa theo hôm nay / hôm qua / 7 ngày / 28 ngày."}
              </p>
            </div>
          </div>
          <Badge variant={isAuth ? "warning" : isError ? "destructive" : "secondary"}>
            {isAuth ? "Cần đăng nhập WP API" : isError ? "Lỗi đồng bộ WP" : "Chưa kết nối WP"}
          </Badge>
        </CardContent>
      </Card>
    );
  }

  const pubPosts = activity.published_posts;
  const pubPages = activity.published_pages;
  const editPosts = activity.edited_posts;
  const editPages = activity.edited_pages;
  const editTotal = activity.edited_total;

  const selectedWindowSpec = WINDOW_SPECS.find((w) => w.key === windowFilter) ?? WINDOW_SPECS[2];
  const selectedTotalCount =
    mode === "published"
      ? pubPosts[selectedWindowSpec.countField] + pubPages[selectedWindowSpec.countField]
      : editTotal[selectedWindowSpec.countField];

  return (
    <div className="space-y-4">
      {/* 2 SUMMARY CARDS: NEWLY PUBLISHED POSTS + EDITED POSTS & PAGES */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {/* CARD A: Newly Published Posts */}
        <Card>
          <CardHeader className="pb-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <CardTitle className="text-sm">Bài viết mới đăng</CardTitle>
                  {pubPages.last_28d > 0 && (
                    <Badge variant="secondary" className="text-[10.5px]">
                      +{formatNumber(pubPages.last_28d)} trang (28N)
                    </Badge>
                  )}
                </div>
                <CardDescription className="mt-0.5">
                  Số bài viết xuất bản mới trên WordPress · Tính đến{" "}
                  {activity.reference_date ? formatShortDate(activity.reference_date) : "hôm nay"}
                  {activity.timezone_label ? ` (${activity.timezone_label})` : ""}
                </CardDescription>
              </div>
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600">
                <FilePlus2 className="h-4 w-4" />
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              {WINDOW_SPECS.map((spec) => {
                const count = pubPosts[spec.countField];
                const pageCount = pubPages[spec.countField];
                const isSelected = showDetails && mode === "published" && windowFilter === spec.key;
                return (
                  <button
                    key={spec.key}
                    type="button"
                    onClick={() => handleTileClick("published", spec.key)}
                    className={cn(
                      "group rounded-xl border px-3 py-2.5 text-left transition",
                      isSelected
                        ? "border-emerald-400 bg-emerald-50/80 ring-1 ring-emerald-300"
                        : "border-slate-200/80 bg-slate-50/60 hover:border-emerald-300 hover:bg-emerald-50/40"
                    )}
                    title={`Xem danh sách bài mới đăng trong ${spec.label.toLowerCase()}`}
                  >
                    <p className="text-[11px] font-medium text-slate-500">{spec.label}</p>
                    <p
                      className={cn(
                        "mt-1 text-2xl font-bold tracking-tight",
                        count > 0 ? "text-emerald-700" : "text-slate-400"
                      )}
                    >
                      {formatNumber(count)}
                    </p>
                    <p className="mt-0.5 truncate text-[10.5px] text-slate-500">
                      {pageCount > 0 ? `bài · +${pageCount} trang` : "bài viết"}
                    </p>
                  </button>
                );
              })}
            </div>
          </CardContent>
        </Card>

        {/* CARD B: Edited Posts & Pages */}
        <Card>
          <CardHeader className="pb-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <CardTitle className="text-sm">Trang / Bài viết đã chỉnh sửa nội dung</CardTitle>
                  <Badge variant="info" className="text-[10.5px]">
                    {formatNumber(editPosts.last_28d)} bài · {formatNumber(editPages.last_28d)} trang
                  </Badge>
                </div>
                <CardDescription className="mt-0.5">
                  Bài viết &amp; trang có cập nhật nội dung sau thời điểm đăng gốc (≥ 5 phút)
                </CardDescription>
              </div>
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-amber-50 text-amber-600">
                <FilePenLine className="h-4 w-4" />
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              {WINDOW_SPECS.map((spec) => {
                const total = editTotal[spec.countField];
                const pCnt = editPosts[spec.countField];
                const gCnt = editPages[spec.countField];
                const isSelected = showDetails && mode === "edited" && windowFilter === spec.key;
                return (
                  <button
                    key={spec.key}
                    type="button"
                    onClick={() => handleTileClick("edited", spec.key)}
                    className={cn(
                      "group rounded-xl border px-3 py-2.5 text-left transition",
                      isSelected
                        ? "border-amber-400 bg-amber-50/80 ring-1 ring-amber-300"
                        : "border-slate-200/80 bg-slate-50/60 hover:border-amber-300 hover:bg-amber-50/40"
                    )}
                    title={`Xem danh sách trang/bài viết đã chỉnh sửa trong ${spec.label.toLowerCase()}`}
                  >
                    <p className="text-[11px] font-medium text-slate-500">{spec.label}</p>
                    <p
                      className={cn(
                        "mt-1 text-2xl font-bold tracking-tight",
                        total > 0 ? "text-amber-700" : "text-slate-400"
                      )}
                    >
                      {formatNumber(total)}
                    </p>
                    <p className="mt-0.5 truncate text-[10.5px] text-slate-500">
                      {total > 0 ? `${pCnt} bài · ${gCnt} trang` : "chưa có sửa"}
                    </p>
                  </button>
                );
              })}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* EXPANDABLE DETAIL PANEL: 28-DAY CADENCE CHART + FILTERABLE RECENT LIST */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 py-3">
          <div className="min-w-0">
            <CardTitle className="text-sm">
              Chi tiết Nhịp độ Đăng bài &amp; Chỉnh sửa Nội dung (28 ngày)
            </CardTitle>
            <CardDescription>
              Nhấn vào các ô chỉ số ở trên để lọc nhanh danh sách bài viết / trang theo mốc thời gian.
            </CardDescription>
          </div>
          <button
            type="button"
            onClick={() => setShowDetails((prev) => !prev)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-600 transition hover:border-slate-300 hover:text-slate-900"
          >
            {showDetails ? (
              <>
                Thu gọn <ChevronUp className="h-3.5 w-3.5" />
              </>
            ) : (
              <>
                Xem biểu đồ &amp; danh sách <ChevronDown className="h-3.5 w-3.5" />
              </>
            )}
          </button>
        </CardHeader>

        {showDetails && (
          <CardContent className="border-t border-slate-100 pt-4">
            <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
              {/* LEFT: 28-Day Daily Cadence Chart */}
              <div className="xl:col-span-5">
                <p className="mb-2 text-xs font-semibold text-slate-700">
                  Biểu đồ số lượng theo ngày (28 ngày qua)
                </p>
                {chartData.length === 0 ? (
                  <div className="flex h-60 items-center justify-center rounded-xl border border-dashed border-slate-200 text-xs text-slate-500">
                    Chưa có dữ liệu theo ngày.
                  </div>
                ) : (
                  <div className="h-60 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={chartData} margin={{ top: 6, right: 8, left: -16, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                        <XAxis
                          dataKey="date"
                          tickFormatter={formatShortDate}
                          tick={{ fontSize: 10.5, fill: "#64748b" }}
                          minTickGap={14}
                        />
                        <YAxis
                          allowDecimals={false}
                          tick={{ fontSize: 10.5, fill: "#64748b" }}
                        />
                        <Tooltip
                          labelFormatter={(label: string) =>
                            `Ngày ${formatShortDate(label)} (${label})`
                          }
                          formatter={(value: number, name: string) => [formatNumber(value), name]}
                          contentStyle={{
                            borderRadius: "10px",
                            borderColor: "#e2e8f0",
                            fontSize: "12px",
                            boxShadow: "0 6px 18px rgba(15,23,42,0.08)",
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: "11.5px" }} />
                        <Bar
                          dataKey="published_total"
                          name="Mới đăng"
                          fill="#10b981"
                          radius={[4, 4, 0, 0]}
                          maxBarSize={14}
                        />
                        <Bar
                          dataKey="edited_total"
                          name="Đã chỉnh sửa"
                          fill="#f59e0b"
                          radius={[4, 4, 0, 0]}
                          maxBarSize={14}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>

              {/* RIGHT: Filterable List of Newly Published / Edited Items */}
              <div className="space-y-3 xl:col-span-7">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  {/* Mode Switcher */}
                  <div className="flex rounded-xl border border-slate-200 bg-slate-100/80 p-0.5 text-[11px]">
                    <button
                      type="button"
                      onClick={() => {
                        setMode("published");
                        setTypeFilter("all");
                      }}
                      className={cn(
                        "rounded-lg px-2.5 py-1 font-medium transition",
                        mode === "published"
                          ? "bg-white text-emerald-700 shadow-xs"
                          : "text-slate-600 hover:text-slate-900"
                      )}
                    >
                      Mới đăng ({formatNumber(pubPosts.last_28d + pubPages.last_28d)})
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setMode("edited");
                        setTypeFilter("all");
                      }}
                      className={cn(
                        "rounded-lg px-2.5 py-1 font-medium transition",
                        mode === "edited"
                          ? "bg-white text-amber-700 shadow-xs"
                          : "text-slate-600 hover:text-slate-900"
                      )}
                    >
                      Đã chỉnh sửa ({formatNumber(editTotal.last_28d)})
                    </button>
                  </div>

                  {/* Window Filter Pills */}
                  <div className="flex flex-wrap items-center gap-1 text-[11px]">
                    {WINDOW_SPECS.map((spec) => (
                      <button
                        key={spec.key}
                        type="button"
                        onClick={() => setWindowFilter(spec.key)}
                        className={cn(
                          "rounded-lg border px-2 py-0.5 font-medium transition",
                          windowFilter === spec.key
                            ? "border-indigo-300 bg-indigo-50 text-indigo-700"
                            : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                        )}
                      >
                        {spec.shortLabel}
                      </button>
                    ))}

                    {hasBothTypes && (
                      <div className="ml-1 flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
                        {(
                          [
                            ["all", "Tất cả"],
                            ["post", "Bài viết"],
                            ["page", "Trang"],
                          ] as const
                        ).map(([val, lbl]) => (
                          <button
                            key={val}
                            type="button"
                            onClick={() => setTypeFilter(val)}
                            className={cn(
                              "rounded-md px-1.5 py-0.5 text-[10.5px] font-medium transition",
                              typeFilter === val
                                ? "bg-white text-slate-900 shadow-xs"
                                : "text-slate-500 hover:text-slate-800"
                            )}
                          >
                            {lbl}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                {/* Table */}
                {filteredItems.length === 0 ? (
                  <div className="flex h-48 items-center justify-center rounded-xl border border-dashed border-slate-200 px-4 text-center text-xs text-slate-500">
                    Không có {mode === "published" ? "bài viết mới đăng" : "trang/bài viết nào được chỉnh sửa"}{" "}
                    trong mốc {selectedWindowSpec.label.toLowerCase()}.
                  </div>
                ) : (
                  <div className="max-h-[250px] overflow-y-auto rounded-xl border border-slate-200/80">
                    <table className="w-full text-left text-xs">
                      <thead className="sticky top-0 bg-slate-50/95 backdrop-blur-xs">
                        <tr className="border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                          <th className="py-2 pl-3 pr-2">Loại</th>
                          <th className="py-2 px-2">Tiêu đề</th>
                          <th className="py-2 pl-2 pr-3 text-right">
                            {mode === "published" ? "Đăng lúc" : "Sửa gần nhất"}
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 bg-white">
                        {filteredItems.map((item) => (
                          <tr
                            key={`${item.content_type}-${item.id}`}
                            className="hover:bg-slate-50/80"
                          >
                            <td className="whitespace-nowrap py-2 pl-3 pr-2">
                              <Badge
                                variant={item.content_type === "page" ? "info" : "secondary"}
                                className="text-[10px]"
                              >
                                {item.content_type === "page" ? "Trang" : "Bài viết"}
                              </Badge>
                            </td>
                            <td className="max-w-[320px] py-2 px-2">
                              <a
                                href={item.url}
                                target="_blank"
                                rel="noreferrer"
                                title={item.title}
                                className="inline-flex max-w-full items-center gap-1 font-medium text-slate-800 hover:text-indigo-700 hover:underline"
                              >
                                <span className="truncate">{item.title}</span>
                                <ExternalLink className="h-3 w-3 shrink-0 opacity-50" />
                              </a>
                            </td>
                            <td className="whitespace-nowrap py-2 pl-2 pr-3 text-right">
                              {mode === "published" ? (
                                <span className="font-medium text-slate-700">
                                  {formatDateTimeShort(item.published_at)}
                                </span>
                              ) : (
                                <div>
                                  <p className="font-medium text-amber-700">
                                    {formatDateTimeShort(item.modified_at)}
                                  </p>
                                  <p className="text-[10px] text-slate-400">
                                    Đăng {formatDateWithYear(item.published_date)}
                                  </p>
                                </div>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {(selectedTotalCount > filteredItems.length || activity.is_truncated) && (
                  <p className="text-[11px] text-slate-400">
                    Đang hiển thị {formatNumber(filteredItems.length)} mục gần nhất
                    {typeFilter === "all" && selectedTotalCount > filteredItems.length
                      ? ` / tổng ${formatNumber(selectedTotalCount)} mục trong ${selectedWindowSpec.label.toLowerCase()}`
                      : ""}
                    {activity.is_truncated ? " (dữ liệu nguồn vượt ngưỡng phân trang tối đa)" : ""}.
                  </p>
                )}
              </div>
            </div>
          </CardContent>
        )}
      </Card>
    </div>
  );
}
