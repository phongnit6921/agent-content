import { displayLabel } from "@/lib/labels";
import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  CheckCircle2,
  Edit3,
  ExternalLink,
  GitMerge,
  Loader2,
  Search,
  Send,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { formatNumber } from "@/lib/utils";
import type {
  CannibalEvidence,
  RoadmapNode,
  RoadmapNodeUpdatePayload,
  UrlHealthInfo,
} from "@/types/api";

interface MergeReviewPanelProps {
  nodes: RoadmapNode[];
  clusterNameMap: Map<string, string>;
  urlHealthMap?: Record<string, UrlHealthInfo>;
  checkpoint2Approved: boolean;
  selectedNodes: string[];
  queuingNodeIds: string[];
  isUpdating: boolean;
  isApproving: boolean;
  onToggleSelectNode: (nodeId: string) => void;
  onQueueNode: (nodeId: string) => void;
  onPatchNode: (nodeId: string, payload: RoadmapNodeUpdatePayload) => void;
  onInspectNode: (node: RoadmapNode, initialTab?: "detail" | "edit") => void;
  onApproveCp2: () => void;
}

function lookupHealth(
  urlHealthMap: Record<string, UrlHealthInfo> | undefined,
  url: string
): UrlHealthInfo | undefined {
  if (!urlHealthMap || !url) return undefined;
  return urlHealthMap[url] ?? urlHealthMap[url.replace(/\/+$/, "")];
}

function UrlStatusBadge({ info }: { info?: UrlHealthInfo }) {
  if (!info) return null;
  if (info.health_status === "LIVE") {
    return (
      <span
        className="inline-flex shrink-0 items-center rounded bg-emerald-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-emerald-800"
        title="Truy cập được, cho phép lập chỉ mục"
      >
        {info.http_status ?? 200}
      </span>
    );
  }
  if (info.health_status === "REDIRECT") {
    const code = info.initial_http_status ?? 301;
    return (
      <span
        className="inline-flex shrink-0 items-center rounded bg-amber-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-amber-800"
        title={info.final_url ? `Đã redirect (${code}) sang: ${info.final_url}` : `Đã redirect (${code})`}
      >
        {code} Đã chuyển hướng
      </span>
    );
  }
  if (info.health_status === "NOT_FOUND") {
    return (
      <span
        className="inline-flex shrink-0 items-center rounded bg-rose-200 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-rose-900"
        title={`đường dẫn lỗi HTTP ${info.http_status ?? 404} — KHÔNG nên giữ làm Target đường dẫn`}
      >
        {info.http_status ?? 404} Lỗi
      </span>
    );
  }
  if (info.health_status === "NOINDEX") {
    return (
      <span
        className="inline-flex shrink-0 items-center rounded bg-purple-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-purple-800"
        title="Trang đang gắn meta robots noindex"
      >
        NOINDEX
      </span>
    );
  }
  if (info.health_status === "ERROR") {
    return (
      <span
        className="inline-flex shrink-0 items-center rounded bg-rose-200 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-rose-900"
        title={`Không thể truy cập (HTTP ${info.http_status ?? 0})`}
      >
        ERR {info.http_status ?? ""}
      </span>
    );
  }
  return null;
}

export function MergeReviewPanel({
  nodes,
  clusterNameMap,
  urlHealthMap,
  checkpoint2Approved,
  selectedNodes,
  queuingNodeIds,
  isUpdating,
  isApproving,
  onToggleSelectNode,
  onQueueNode,
  onPatchNode,
  onInspectNode,
  onApproveCp2,
}: MergeReviewPanelProps) {
  const [search, setSearch] = useState("");

  const mergeNodes = useMemo(
    () => nodes.filter((n) => n.action_tag === "MERGE" || n.cannibal_urls.length > 0),
    [nodes]
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return mergeNodes;
    return mergeNodes.filter(
      (n) =>
        n.node_id.toLowerCase().includes(q) ||
        n.main_keyword.toLowerCase().includes(q) ||
        n.target_url.toLowerCase().includes(q) ||
        n.cannibal_urls.some((u) => u.toLowerCase().includes(q))
    );
  }, [mergeNodes, search]);

  const totalCannibalUrls = useMemo(
    () => mergeNodes.reduce((acc, n) => acc + n.cannibal_urls.length, 0),
    [mergeNodes]
  );

  const handleRemoveCannibalUrl = (node: RoadmapNode, urlToRemove: string) => {
    const remaining = node.cannibal_urls.filter((u) => u !== urlToRemove);
    const payload: RoadmapNodeUpdatePayload = {
      cannibal_urls: remaining,
    };
    if (remaining.length === 0 && node.action_tag === "MERGE") {
      payload.action_tag = "REFRESH";
    }
    onPatchNode(node.node_id, payload);
  };

  const handleSwapPrimaryUrl = (node: RoadmapNode, newPrimaryUrl: string) => {
    const nextCannibal = [
      node.target_url,
      ...node.cannibal_urls.filter((u) => u !== newPrimaryUrl),
    ].filter((u) => u && u !== newPrimaryUrl);
    onPatchNode(node.node_id, {
      target_url: newPrimaryUrl,
      cannibal_urls: nextCannibal,
    });
  };

  return (
    <div className="space-y-4">
      <Card className="border-rose-200 bg-rose-50/25">
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <GitMerge className="h-4 w-4 text-rose-600" />
                <CardTitle className="text-base">
                  Điểm duyệt 2 — Rà soát lệnh Hợp nhất / Chuyển hướng vĩnh viễn (301) ({mergeNodes.length} nhóm ·{" "}
                  {totalCannibalUrls} đường dẫn bị trùng)
                </CardTitle>
                <Badge variant={checkpoint2Approved ? "success" : "warning"}>
                  {checkpoint2Approved ? "Điểm duyệt 2 đã duyệt" : "Chờ duyệt Điểm duyệt 2"}
                </Badge>
              </div>
              <CardDescription className="mt-1">
                Kiểm tra từng cặp đường dẫn cạnh tranh từ khóa trong cùng website trước khi duyệt Điểm duyệt 2. Bạn có thể
                gỡ từng đường dẫn không nên 301 (như trang Giới thiệu, Liên hệ, Đặt lịch), đổi đường dẫn giữ
                lại, hoặc chuyển nhanh sang <strong>Cập nhật</strong> / <strong>Giữ nguyên</strong> ngay
                tại đây. Mọi chỉnh sửa sẽ tự động cập nhật cả JSON &amp; CSV.
              </CardDescription>
            </div>
            <Button
              size="sm"
              variant={checkpoint2Approved ? "secondary" : "success"}
              disabled={checkpoint2Approved || isApproving}
              onClick={onApproveCp2}
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              {checkpoint2Approved ? "Điểm duyệt 2 đã duyệt" : "Duyệt Điểm duyệt 2"}
            </Button>
          </div>
        </CardHeader>
      </Card>

      {mergeNodes.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-12 text-center">
            <CheckCircle2 className="mb-2.5 h-9 w-9 text-emerald-500" />
            <p className="text-sm font-semibold text-slate-800">
              Không còn lệnh Hợp nhất / Chuyển hướng vĩnh viễn (301) nào cần xử lý
            </p>
            <p className="mt-1 max-w-md text-xs text-slate-500">
              Tất cả các mục nội dung trùng lặp đã được xử lý sạch. Bạn có thể duyệt Điểm duyệt 2 và đẩy
              các bài viết vào hàng đợi bài viết.
            </p>
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="relative w-80">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
              <Input
                className="pl-8 text-xs"
                placeholder="Tìm theo mã mục nội dung, từ khóa hoặc đường dẫn..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <span className="text-xs text-slate-500">
              Hiển thị {filtered.length}/{mergeNodes.length} nhóm Hợp nhất
            </span>
          </div>

          <div className="space-y-3">
            {filtered.map((node) => {
              const clusterName = clusterNameMap.get(node.cluster_id) || node.cluster_id;
              const isSelected = selectedNodes.includes(node.node_id);
              const isQueuing = queuingNodeIds.includes(node.node_id);
              return (
                <Card
                  key={node.node_id}
                  className={
                    isSelected
                      ? "border-blue-400 bg-blue-50/30 ring-1 ring-blue-200"
                      : "border-slate-200"
                  }
                >
                  <CardContent className="space-y-3 pt-4 text-xs">
                    {/* Top row */}
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="flex items-start gap-2.5">
                        <input
                          type="checkbox"
                          className="mt-1 h-4 w-4 cursor-pointer rounded border-slate-300 accent-blue-600 disabled:cursor-not-allowed"
                          disabled={node.action_tag === "KEEP"}
                          checked={isSelected}
                          onChange={() => onToggleSelectNode(node.node_id)}
                          title={
                            node.action_tag === "KEEP"
                              ? "Bài Giữ nguyên không cần đẩy vào hàng đợi bài viết"
                              : "Chọn để đẩy hàng loạt vào hàng đợi bài viết"
                          }
                        />
                        <div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-slate-700">
                              {node.node_id}
                            </span>
                            <Badge variant="destructive">{displayLabel(node.action_tag)}</Badge>
                            <Badge variant={node.role === "PILLAR" ? "default" : "outline"}>
                              {displayLabel(node.role)}
                            </Badge>
                            <Badge variant={node.section === "CORE" ? "info" : "secondary"}>
                              {displayLabel(node.section)}
                            </Badge>
                            {node.sprint_week && (
                              <Badge variant="outline">Tuần{node.sprint_week}</Badge>
                            )}
                          </div>
                          <p className="mt-1.5 text-sm font-semibold text-slate-900">
                            {node.main_keyword}
                          </p>
                          <p className="mt-0.5 text-[11px] text-slate-500">
                            Cluster: <strong>{clusterName}</strong> · Lượng tìm kiếm:{" "}
                            <strong>{formatNumber(node.total_search_volume)}</strong> · Priority:{" "}
                            <strong>{node.priority_score.toFixed(1)}</strong>
                            {node.keyword_gsc_impressions !== undefined &&
                            node.keyword_gsc_impressions !== null
                              ? ` · Từ khóa Google Search Console: ${formatNumber(node.keyword_gsc_impressions)} imp / ${formatNumber(node.keyword_gsc_clicks ?? 0)} clk${node.keyword_gsc_position ? ` · Pos ${node.keyword_gsc_position.toFixed(1)}` : ""}`
                              : node.gsc_avg_position !== null
                                ? ` · GSC Pos: ${node.gsc_avg_position.toFixed(1)}`
                                : ""}
                          </p>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={isUpdating}
                          onClick={() =>
                            onPatchNode(node.node_id, {
                              action_tag: "REFRESH",
                              cannibal_urls: [],
                            })
                          }
                          title="Bỏ 301 tất cả đường dẫn trùng và giữ bài này ở chế độ Cập nhật"
                        >
                          Đổi sang Cập nhật (Không 301)
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={isUpdating}
                          onClick={() =>
                            onPatchNode(node.node_id, {
                              action_tag: "KEEP",
                              cannibal_urls: [],
                              clear_sprint_week: true,
                            })
                          }
                          title="Bỏ qua mục nội dung này, không sửa và không 301"
                        >
                          Đổi sang Giữ nguyên (Bỏ qua)
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => onInspectNode(node, "edit")}
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                          Sửa chi tiết
                        </Button>
                        {node.action_tag !== "KEEP" && (
                          <Button
                            size="sm"
                            variant="default"
                            disabled={isQueuing}
                            onClick={() => onQueueNode(node.node_id)}
                            title="Đẩy ngay bài này vào hàng đợi bài viết"
                          >
                            {isQueuing ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <Send className="h-3.5 w-3.5" />
                            )}
                            {isQueuing ? "Đang đẩy..." : "Đẩy Bài viết"}
                          </Button>
                        )}
                      </div>
                    </div>

                    {/* Primary URL vs Cannibal trang */}
                    {(() => {
                      const targetHealth = lookupHealth(urlHealthMap, node.target_url);
                      const targetBad =
                        targetHealth &&
                        targetHealth.health_status !== "LIVE" &&
                        targetHealth.health_status !== "UNKNOWN";
                      return (
                        <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
                          <div
                            className={`rounded-lg border p-3 lg:col-span-5 ${
                              targetBad
                                ? "border-rose-300 bg-rose-50/70"
                                : "border-emerald-200 bg-emerald-50/50"
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <p
                                className={`text-[10px] font-semibold uppercase tracking-wider ${
                                  targetBad ? "text-rose-700" : "text-emerald-700"
                                }`}
                              >
                                đường dẫn giữ lại (Target đường dẫn)
                              </p>
                              <UrlStatusBadge info={targetHealth} />
                            </div>
                            <a
                              href={node.target_url}
                              target="_blank"
                              rel="noreferrer"
                              className={`mt-1 inline-flex items-center gap-1 break-all font-medium hover:underline ${
                                targetBad ? "text-rose-900" : "text-emerald-900"
                              }`}
                            >
                              {node.target_url}
                              <ExternalLink className="h-3 w-3 shrink-0" />
                            </a>
                            {targetHealth?.is_redirect && targetHealth.final_url && (
                              <p className="mt-1 break-all text-[10px] text-amber-800">
                                Đang 301 → {targetHealth.final_url}
                              </p>
                            )}
                          </div>

                          <div className="rounded-lg border border-rose-200 bg-rose-50/40 p-3 lg:col-span-7">
                            <div className="mb-1.5 flex items-center justify-between">
                              <p className="inline-flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-rose-700">
                                <AlertTriangle className="h-3 w-3" />
                                Cannibal trang đề xuất Chuyển hướng vĩnh viễn (301) ({node.cannibal_urls.length})
                              </p>
                            </div>
                            {node.cannibal_urls.length === 0 ? (
                              <p className="text-[11px] italic text-slate-500">
                                Chưa có đường dẫn trùng — nên đổi sang Cập nhật hoặc Giữ nguyên.
                              </p>
                            ) : (
                              <div className="space-y-1.5">
                                {node.cannibal_urls.map((curl) => {
                                  const curlHealth = lookupHealth(urlHealthMap, curl);
                                  const ev: CannibalEvidence | undefined = (
                                    node.cannibal_evidence ?? []
                                  ).find(
                                    (item) =>
                                      item.url === curl ||
                                      item.url.replace(/\/+$/, "") === curl.replace(/\/+$/, "")
                                  );
                                  return (
                                    <div
                                      key={curl}
                                      className="rounded-md border border-rose-200/80 bg-white px-2.5 py-2"
                                    >
                                      <div className="flex flex-wrap items-center justify-between gap-2">
                                        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
                                          <UrlStatusBadge info={curlHealth} />
                                          {ev?.inferred_page_type && (
                                            <span className="inline-flex shrink-0 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-medium text-slate-700">
                                              {ev.inferred_page_type}
                                            </span>
                                          )}
                                          <a
                                            href={curl}
                                            target="_blank"
                                            rel="noreferrer"
                                            className="inline-flex min-w-0 items-center gap-1 break-all text-[11px] font-medium text-rose-900 hover:underline"
                                          >
                                            {curl}
                                            <ExternalLink className="h-3 w-3 shrink-0 text-slate-400" />
                                          </a>
                                        </div>
                                        <div className="flex shrink-0 items-center gap-1">
                                          <button
                                            type="button"
                                            disabled={isUpdating}
                                            onClick={() => handleSwapPrimaryUrl(node, curl)}
                                            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
                                            title="Giữ đường dẫn này làm đường dẫn chính và đưa đường dẫn chính cũ vào danh sách gộp"
                                          >
                                            <ArrowLeftRight className="h-3 w-3" />
                                            Đặt làm đường dẫn chính
                                          </button>
                                          <button
                                            type="button"
                                            disabled={isUpdating}
                                            onClick={() => handleRemoveCannibalUrl(node, curl)}
                                            className="inline-flex items-center gap-0.5 rounded border border-rose-200 bg-rose-50 px-2 py-0.5 text-[10px] font-medium text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                                            title="Gỡ đường dẫn này khỏi danh sách 301"
                                          >
                                            <X className="h-3 w-3" />
                                            Gỡ 301
                                          </button>
                                        </div>
                                      </div>
                                      {ev && (
                                        <div className="mt-1.5 space-y-0.5 border-t border-rose-100 pt-1 text-[10px] text-slate-600">
                                          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5">
                                            <span>
                                              Tương đồng cặp:{" "}
                                              <strong className="text-slate-800">
                                                {(ev.pair_cosine * 100).toFixed(0)}%
                                              </strong>
                                            </span>
                                            <span>
                                              Google Search Console từ khóa:{" "}
                                              <strong className="text-slate-800">
                                                {formatNumber(ev.query_impressions)} imp /{" "}
                                                {formatNumber(ev.query_clicks)} clk
                                              </strong>
                                              {ev.query_position
                                                ? ` (Pos ${ev.query_position.toFixed(1)})`
                                                : ""}
                                            </span>
                                            <span className="rounded bg-rose-50 px-1 py-0.2 font-mono text-[9px] text-rose-700">
                                              {ev.match_source}
                                            </span>
                                          </div>
                                          {ev.reason && (
                                            <p className="text-[11px] text-slate-700">
                                              Lý do: {ev.reason}
                                            </p>
                                          )}
                                        </div>
                                      )}
                                    </div>
                                  );
                                })}
                              </div>
                            )}
                          </div>
                        </div>
                      );
                    })()}
                  </CardContent>
                </Card>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
