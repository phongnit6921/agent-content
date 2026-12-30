import { displayLabel } from "@/lib/labels";
import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  Edit3,
  ExternalLink,
  Eye,
  Loader2,
  Save,
  Send,
  Trash2,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input, Select, Textarea } from "@/components/ui/input";
import { cn, formatNumber } from "@/lib/utils";
import type { RoadmapNode, RoadmapNodeUpdatePayload } from "@/types/api";

interface RoadmapNodeDialogProps {
  node: RoadmapNode | null;
  initialTab?: "detail" | "edit";
  allNodes: RoadmapNode[];
  clusters: [string, string][];
  isSaving: boolean;
  isDeleting: boolean;
  isQueuing?: boolean;
  onClose: () => void;
  onSave: (nodeId: string, payload: RoadmapNodeUpdatePayload) => void;
  onDelete: (nodeId: string) => void;
  onQueueNode?: (nodeId: string) => void;
}

const SEARCH_INTENTS = [
  "INFORMATIONAL",
  "COMMERCIAL",
  "TRANSACTIONAL",
  "NAVIGATIONAL",
] as const;

const PAGE_TYPES = [
  "BLOG_GUIDE",
  "COMPARISON",
  "CATEGORY_PAGE",
  "SERVICE_PRODUCT_PAGE",
  "TOOL_CALCULATOR",
] as const;

export function RoadmapNodeDialog({
  node,
  initialTab = "detail",
  allNodes,
  clusters,
  isSaving,
  isDeleting,
  isQueuing = false,
  onClose,
  onSave,
  onDelete,
  onQueueNode,
}: RoadmapNodeDialogProps) {
  const [tab, setTab] = useState<"detail" | "edit">(initialTab);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const [mainKeyword, setMainKeyword] = useState("");
  const [targetUrl, setTargetUrl] = useState("");
  const [clusterId, setClusterId] = useState("");
  const [role, setRole] = useState<"PILLAR" | "SUPPORTING">("SUPPORTING");
  const [section, setSection] = useState<"CORE" | "OUTER">("CORE");
  const [actionTag, setActionTag] = useState<"NEW" | "REFRESH" | "MERGE" | "KEEP">("NEW");
  const [searchIntent, setSearchIntent] = useState<string>("INFORMATIONAL");
  const [pageType, setPageType] = useState<string>("BLOG_GUIDE");
  const [sprintWeek, setSprintWeek] = useState<string>("");
  const [priorityScore, setPriorityScore] = useState<string>("50");
  const [zeroVolAuth, setZeroVolAuth] = useState(false);
  const [secondaryKwText, setSecondaryKwText] = useState("");
  const [cannibalUrlsText, setCannibalUrlsText] = useState("");

  useEffect(() => {
    if (!node) return;
    setTab(initialTab);
    setConfirmDelete(false);
    setMainKeyword(node.main_keyword);
    setTargetUrl(node.target_url);
    setClusterId(node.cluster_id);
    setRole(node.role);
    setSection(node.section);
    setActionTag(node.action_tag);
    setSearchIntent(node.search_intent);
    setPageType(node.page_type);
    setSprintWeek(node.sprint_week !== null ? String(node.sprint_week) : "");
    setPriorityScore(String(node.priority_score));
    setZeroVolAuth(Boolean(node.is_zero_volume_authority));
    setSecondaryKwText(node.secondary_keywords.join("\n"));
    setCannibalUrlsText(node.cannibal_urls.join("\n"));
  }, [node, initialTab]);

  if (!node) return null;

  const nodeById = new Map(allNodes.map((n) => [n.node_id, n]));
  const clusterName = clusters.find(([id]) => id === node.cluster_id)?.[1] || node.cluster_id;
  const linksOut = node.internal_links_out || [];
  const linksIn = node.internal_links_in || [];

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const parsedScore = Number(priorityScore);
    const trimmedSprint = sprintWeek.trim();
    const parsedSprint = trimmedSprint ? Number(trimmedSprint) : null;

    const payload: RoadmapNodeUpdatePayload = {
      main_keyword: mainKeyword.trim(),
      target_url: targetUrl.trim(),
      cluster_id: clusterId,
      role,
      section,
      action_tag: actionTag,
      search_intent: searchIntent as RoadmapNodeUpdatePayload["search_intent"],
      page_type: pageType as RoadmapNodeUpdatePayload["page_type"],
      is_zero_volume_authority: zeroVolAuth,
      secondary_keywords: secondaryKwText
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean),
      cannibal_urls: cannibalUrlsText
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean),
      priority_score: Number.isFinite(parsedScore)
        ? Math.max(0, Math.min(100, parsedScore))
        : node.priority_score,
      sprint_week:
        parsedSprint !== null && Number.isFinite(parsedSprint) && parsedSprint >= 1
          ? Math.floor(parsedSprint)
          : null,
      clear_sprint_week: trimmedSprint === "",
    };
    onSave(node.node_id, payload);
  };

  return (
    <Dialog
      open={Boolean(node)}
      onClose={onClose}
      title={`${node.node_id} — ${node.main_keyword}`}
      description={`Cluster: ${clusterName} · ${node.role} · ${node.section}`}
      maxWidthClass="max-w-4xl"
    >
      <div className="space-y-4">
        {/* Tabs */}
        <div className="flex items-center justify-between border-b border-slate-200 pb-3">
          <div className="flex gap-1.5">
            <button
              type="button"
              onClick={() => setTab("detail")}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition",
                tab === "detail"
                  ? "bg-slate-900 text-white"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              )}
            >
              <Eye className="h-3.5 w-3.5" />
              Chi tiết &amp; Liên kết nội bộ
            </button>
            <button
              type="button"
              onClick={() => setTab("edit")}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition",
                tab === "edit"
                  ? "bg-slate-900 text-white"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              )}
            >
              <Edit3 className="h-3.5 w-3.5" />
              Chỉnh sửa Mục nội dung
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge
              variant={
                node.action_tag === "MERGE"
                  ? "destructive"
                  : node.action_tag === "REFRESH"
                  ? "warning"
                  : node.action_tag === "NEW"
                  ? "info"
                  : "success"
              }
            >
              {displayLabel(node.action_tag)}
            </Badge>
            {node.is_zero_volume_authority && (
              <Badge variant="secondary">Nội dung xây dựng chuyên môn dù ít lượt tìm</Badge>
            )}
            {onQueueNode && node.action_tag !== "KEEP" && (
              <Button
                type="button"
                size="sm"
                variant="default"
                disabled={isQueuing}
                onClick={() => onQueueNode(node.node_id)}
                className="ml-1"
              >
                {isQueuing ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Send className="h-3.5 w-3.5" />
                )}
                {isQueuing ? "Đang đẩy..." : "Đẩy vào hàng đợi bài viết"}
              </Button>
            )}
          </div>
        </div>

        {tab === "detail" ? (
          <div className="space-y-4 text-xs">
            {/* Key metrics grid */}
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5">
                <p className="text-[10px] uppercase text-slate-500">Lượng tìm kiếm</p>
                <p className="mt-0.5 text-base font-bold text-slate-900">
                  {formatNumber(node.total_search_volume)}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5">
                <p className="text-[10px] uppercase text-slate-500">Độ khó trung bình / Vị trí trên Google</p>
                <p className="mt-0.5 text-base font-bold text-slate-900">
                  {node.avg_kd !== null ? node.avg_kd.toFixed(1) : "—"} /{" "}
                  {node.gsc_avg_position !== null ? `#${node.gsc_avg_position.toFixed(1)}` : "—"}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5">
                <p className="text-[10px] uppercase text-slate-500">Google Search Console Lượt nhấp (12m)</p>
                <p className="mt-0.5 text-base font-bold text-slate-900">
                  {formatNumber(node.gsc_clicks_12m)}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5">
                <p className="text-[10px] uppercase text-slate-500">Ưu tiên / Tuần triển khai</p>
                <p className="mt-0.5 text-base font-bold text-slate-900">
                  {node.priority_score.toFixed(1)} ·{" "}
                  {node.sprint_week ? `W${node.sprint_week}` : "—"}
                </p>
              </div>
            </div>

            {/* Target URL + Intent/PageType */}
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-slate-700">
                  {node.action_tag === "NEW" ? "Đường dẫn (URL)" : "Đường dẫn hiện có (URL)"}
                </span>
                <div className="flex items-center gap-1.5">
                  <Badge variant="outline">{displayLabel(node.search_intent)}</Badge>
                  <Badge variant="secondary">{displayLabel(node.page_type)}</Badge>
                </div>
              </div>
              {node.action_tag === "NEW" || !node.target_url ? (
                <p className="text-slate-500 italic">
                  Bài viết mới — không tạo sẵn URL ở bước 1–7.
                </p>
              ) : (
                <a
                  href={node.target_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 break-all font-medium text-blue-600 hover:underline"
                >
                  {node.target_url}
                  <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                </a>
              )}
            </div>

            {/* Secondary Keywords */}
            <div className="rounded-xl border border-slate-200 bg-white p-3.5">
              <p className="mb-2 font-semibold text-slate-700">
                Từ khóa phụ ({node.secondary_keywords.length})
              </p>
              {node.secondary_keywords.length === 0 ? (
                <p className="text-slate-400">Không có từ khóa phụ.</p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {node.secondary_keywords.map((kw) => (
                    <span
                      key={kw}
                      className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] text-slate-700"
                    >
                      {kw}
                    </span>
                  ))}
                </div>
              )}
            </div>

            {/* Cannibal trang */}
            {node.cannibal_urls.length > 0 && (
              <div className="rounded-xl border border-rose-200 bg-rose-50/50 p-3.5">
                <p className="mb-2 inline-flex items-center gap-1.5 font-semibold text-rose-800">
                  <AlertTriangle className="h-4 w-4 text-rose-600" />
                  Cannibal trang cần gộp / Chuyển hướng vĩnh viễn (301) ({node.cannibal_urls.length})
                </p>
                <ul className="space-y-1.5">
                  {node.cannibal_urls.map((u) => (
                    <li key={u} className="break-all">
                      <a
                        href={u}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-rose-900 hover:underline"
                      >
                        {u}
                        <ExternalLink className="h-3 w-3 shrink-0" />
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Internal Links Matrix */}
            {node.action_tag === "NEW" ? (
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-slate-600">
                <p className="font-semibold text-slate-800">Liên kết nội bộ</p>
                <p className="mt-1">
                  Bài viết mới không tạo sẵn liên kết nội bộ đi/đến ở bước lập dàn ý. Bước đi link nội bộ sẽ chạy riêng ở Bước 2 (sau khi duyệt nội dung, trước khi tạo &amp; duyệt ảnh).
                </p>
              </div>
            ) : (
              <div className="rounded-xl border border-slate-200 bg-white p-3.5">
                <p className="mb-2 inline-flex items-center gap-1.5 font-semibold text-slate-800">
                  <ArrowUpRight className="h-4 w-4 text-blue-600" />
                  Liên kết nội bộ đi ({linksOut.length})
                </p>
                {linksOut.length === 0 ? (
                  <p className="text-slate-400">Chưa có liên kết đi ra.</p>
                ) : (
                  <div className="max-h-56 space-y-2 overflow-y-auto pr-1">
                    {linksOut.map((lk, idx) => (
                      <div
                        key={`${lk.target_node_id}-${idx}`}
                        className="rounded-lg border border-slate-100 bg-slate-50/70 p-2"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-mono text-[10px] font-semibold text-slate-600">
                            {lk.target_node_id}
                          </span>
                          <Badge variant="outline" className="text-[10px]">
                            {lk.link_type}
                          </Badge>
                        </div>
                        <p className="mt-0.5 truncate text-[11px] font-medium text-blue-700">
                          {lk.target_url}
                        </p>
                        {lk.anchor_texts.length > 0 && (
                          <p className="mt-1 text-[10px] text-slate-500">
                            Chữ liên kết: {lk.anchor_texts.join(" · ")}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4 text-xs">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Từ khóa chính</label>
                <Input
                  required
                  value={mainKeyword}
                  onChange={(e) => setMainKeyword(e.target.value)}
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Hướng xử lý</label>
                <Select
                  value={actionTag}
                  onChange={(e) =>
                    setActionTag(e.target.value as "NEW" | "REFRESH" | "MERGE" | "KEEP")
                  }
                >
                  <option value="NEW">Viết mới (Viết bài mới)</option>
                  <option value="REFRESH">Cập nhật (Cập nhật bài cũ)</option>
                  <option value="MERGE">Hợp nhất (Gộp bài &amp; 301)</option>
                  <option value="KEEP">Giữ nguyên (Giữ nguyên / Bỏ qua)</option>
                </Select>
              </div>
            </div>

            <div>
              <label className="mb-1 block font-semibold text-slate-700">
                Target đường dẫn (đường dẫn mục tiêu / giữ lại)
              </label>
              <Input
                required
                value={targetUrl}
                onChange={(e) => setTargetUrl(e.target.value)}
              />
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="col-span-2 sm:col-span-2">
                <label className="mb-1 block font-semibold text-slate-700">Cụm chủ đề</label>
                <Select value={clusterId} onChange={(e) => setClusterId(e.target.value)}>
                  {clusters.map(([cid, cname]) => (
                    <option key={cid} value={cid}>
                      {cname}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Vai trò</label>
                <Select
                  value={role}
                  onChange={(e) => setRole(e.target.value as "PILLAR" | "SUPPORTING")}
                >
                  <option value="PILLAR">Bài trụ cột</option>
                  <option value="SUPPORTING">Bài bổ trợ</option>
                </Select>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Nhóm chủ đề</label>
                <Select
                  value={section}
                  onChange={(e) => setSection(e.target.value as "CORE" | "OUTER")}
                >
                  <option value="CORE">Chủ đề cốt lõi</option>
                  <option value="OUTER">Chủ đề mở rộng</option>
                </Select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Nhu cầu tìm kiếm</label>
                <Select
                  value={searchIntent}
                  onChange={(e) => setSearchIntent(e.target.value)}
                >
                  {SEARCH_INTENTS.map((si) => (
                    <option key={si} value={si}>
                      {displayLabel(si)}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Loại trang</label>
                <Select value={pageType} onChange={(e) => setPageType(e.target.value)}>
                  {PAGE_TYPES.map((pt) => (
                    <option key={pt} value={pt}>
                      {displayLabel(pt)}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">
                  Tuần triển khai (để trống = chưa xếp)
                </label>
                <Input
                  type="number"
                  min={1}
                  max={520}
                  value={sprintWeek}
                  onChange={(e) => setSprintWeek(e.target.value)}
                  placeholder="VD: 1"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">
                  Điểm ưu tiên (0-100)
                </label>
                <Input
                  type="number"
                  step="0.1"
                  min={0}
                  max={100}
                  value={priorityScore}
                  onChange={(e) => setPriorityScore(e.target.value)}
                />
              </div>
            </div>

            <label className="inline-flex items-center gap-2 text-slate-700">
              <input
                type="checkbox"
                checked={zeroVolAuth}
                onChange={(e) => setZeroVolAuth(e.target.checked)}
              />
              <span>Đánh dấu Nội dung xây dựng chuyên môn dù ít lượt tìm (bài giúp xây dựng chuyên môn theo chủ đề)</span>
            </label>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block font-semibold text-slate-700">
                  Từ khóa phụ (mỗi dòng 1 từ khóa)
                </label>
                <Textarea
                  rows={5}
                  value={secondaryKwText}
                  onChange={(e) => setSecondaryKwText(e.target.value)}
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">
                  Cannibal trang / Chuyển hướng vĩnh viễn (301) (mỗi dòng 1 đường dẫn)
                </label>
                <Textarea
                  rows={5}
                  value={cannibalUrlsText}
                  onChange={(e) => setCannibalUrlsText(e.target.value)}
                  placeholder="Để trống nếu không cần gộp / Chuyển hướng vĩnh viễn (301)..."
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-3">
              <div>
                {!confirmDelete ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="border-rose-200 text-rose-700 hover:bg-rose-50"
                    onClick={() => setConfirmDelete(true)}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Xóa mục nội dung này khỏi Kế hoạch nội dung
                  </Button>
                ) : (
                  <div className="flex items-center gap-2">
                    <span className="text-rose-700 font-semibold">Xác nhận xóa {node.node_id}?</span>
                    <Button
                      type="button"
                      size="sm"
                      variant="destructive"
                      disabled={isDeleting}
                      onClick={() => onDelete(node.node_id)}
                    >
                      {isDeleting ? "Đang xóa..." : "Xóa vĩnh viễn"}
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => setConfirmDelete(false)}
                    >
                      Hủy
                    </Button>
                  </div>
                )}
              </div>

              <div className="flex items-center gap-2">
                <Button type="button" size="sm" variant="outline" onClick={onClose}>
                  Đóng
                </Button>
                <Button type="submit" size="sm" disabled={isSaving}>
                  <Save className="h-3.5 w-3.5" />
                  {isSaving ? "Đang lưu..." : "Lưu thay đổi (JSON & CSV)"}
                </Button>
              </div>
            </div>
          </form>
        )}
      </div>
    </Dialog>
  );
}
