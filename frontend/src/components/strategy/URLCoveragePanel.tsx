import { displayLabel } from "@/lib/labels";
import React, { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import type { URLCoverageArtifact, TopicalCluster } from "@/types/api";

const labels: Record<string, string> = {
  MAPPED: "Đã gắn cụm", MERGE_SOURCE: "Nguồn đề xuất gộp", UNCLASSIFIED: "Chưa phân loại",
  OUT_OF_SCOPE: "Ngoài phạm vi", STRUCTURAL: "Trang cấu trúc / tin cậy", UNHEALTHY: "đường dẫn lỗi / chuyển hướng / noindex",
};
export function URLCoveragePanel({ projectId, coverage, clusters }: { projectId: string; coverage?: URLCoverageArtifact | null; clusters: TopicalCluster[] }) {
  const qc = useQueryClient();
  const [status, setStatus] = useState("ALL");
  const [query, setQuery] = useState("");
  const [selection, setSelection] = useState<Record<string, string>>({});
  const [page, setPage] = useState(0);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const refresh = () => { qc.invalidateQueries({ queryKey: ["topical-map", projectId] }); qc.invalidateQueries({ queryKey: ["dashboard"] }); };
  const sync = useMutation({ mutationFn: () => api.reconcileURLs(projectId), onSuccess: c => { setNotice("Đã đồng bộ " + c.counts.TOTAL + " đường dẫn; đường dẫn chưa chắc chắn vẫn giữ ở mục Chưa phân loại."); setError(""); refresh(); }, onError: (e: Error) => setError(e.message) });
  const classify = useMutation({ mutationFn: ({ url, cluster }: { url: string; cluster: string }) => api.classifyURL(projectId, url, cluster), onSuccess: () => { setNotice("Đã gắn đường dẫn vào cụm với hành động Giữ nguyên."); setError(""); refresh(); }, onError: (e: Error) => setError(e.message) });
  const busy = sync.isPending || classify.isPending;
  if (!coverage) return <div className="rounded-lg border bg-white p-5 text-sm">Chưa có inventory đường dẫn. Chạy Chặng 1 để lập danh sách website.</div>;
  const filtered = coverage.entries.filter(e => (status === "ALL" || e.status === status) && (e.title + " " + e.url).toLocaleLowerCase().includes(query.toLocaleLowerCase()));
  const pages = Math.max(1, Math.ceil(filtered.length / 25));
  const currentPage = Math.min(page, pages - 1);
  const names = new Map(clusters.map(c => [c.cluster_id, c.cluster_name]));
  return <div className="space-y-4 rounded-lg border bg-white p-4">
    <div className="flex flex-wrap items-start justify-between gap-3"><div>
      <h3 className="font-semibold">Quản lý toàn bộ đường dẫn đã quét ({coverage.counts.TOTAL})</h3>
      <p className="mt-1 text-xs text-slate-600">Mỗi đường dẫn có trạng thái và lý do. đường dẫn chưa phân loại vẫn được theo dõi; không tự ép vào cụm hoặc tự gộp.</p>
      <p className="mt-1 text-xs text-slate-500">Inventory: {new Date(coverage.inventory_generated_at).toLocaleString("vi-VN")}. Đồng bộ dùng dữ liệu đã lưu, không quét lại website.</p>
    </div><Button variant="outline" disabled={busy} onClick={() => sync.mutate()}>{sync.isPending ? "Đang đồng bộ..." : "Đồng bộ đường dẫn vào bản đồ chủ đề"}</Button></div>
    <div className="flex flex-wrap gap-2">{Object.entries(labels).map(([key, label]) => <button key={key} type="button" onClick={() => { setStatus(key); setPage(0); }} className={"rounded-lg border px-3 py-2 text-xs " + (status === key ? "border-blue-400 bg-blue-50" : "bg-slate-50")}>
      {label}: <b>{coverage.counts[key] || 0}</b>
    </button>)}</div>
    <div className="flex gap-2"><Input value={query} onChange={e => { setQuery(e.target.value); setPage(0); }} placeholder="Tìm tiêu đề hoặc đường dẫn..." />
      <Select value={status} onChange={e => { setStatus(e.target.value); setPage(0); }}><option value="ALL">Tất cả trạng thái</option>{Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</Select>
    </div>
    {error && <p role="alert" className="text-xs text-rose-700">{error}</p>}{notice && <p role="status" className="text-xs text-emerald-700">{notice}</p>}
    <div className="overflow-x-auto"><table className="w-full text-left text-xs"><thead><tr className="border-b text-slate-500"><th className="p-2">Bài / đường dẫn</th><th className="p-2">Trạng thái</th><th className="p-2">Cụm / Phân loại</th><th className="p-2">Lý do</th></tr></thead>
      <tbody>{filtered.slice(currentPage * 25, currentPage * 25 + 25).map(e => <tr key={e.url} className="border-b align-top">
        <td className="max-w-md p-2"><p className="font-medium">{e.title}</p><a href={e.url} target="_blank" rel="noreferrer" className="mt-1 block break-all text-blue-700 underline">{e.url}</a></td>
        <td className="p-2">{labels[e.status]}<p className="mt-1 text-slate-500">{displayLabel(e.health_status)}</p></td>
        <td className="min-w-56 p-2">{e.cluster_id ? names.get(e.cluster_id) || e.cluster_id : "Chưa gắn cụm"}
          {e.status === "UNCLASSIFIED" && <div className="mt-2 space-y-2">
            {e.suggested_cluster_id && <p className="text-slate-500">Gợi ý: {names.get(e.suggested_cluster_id)} (độ trùng từ ngữ {Math.round(e.confidence * 100)}%)</p>}
            <Select value={selection[e.url] || ""} onChange={event => setSelection(old => ({ ...old, [e.url]: event.target.value }))} disabled={busy}>
              <option value="">Chọn cụm...</option>{clusters.map(c => <option key={c.cluster_id} value={c.cluster_id}>{c.cluster_name}</option>)}
            </Select><Button variant="outline" disabled={busy || !selection[e.url]} onClick={() => classify.mutate({ url: e.url, cluster: selection[e.url] })}>Gắn cụm · Giữ nguyên</Button>
          </div>}
        </td><td className="max-w-sm p-2">{e.reason}</td>
      </tr>)}</tbody></table></div>
    <div className="flex items-center justify-between text-xs"><p>{filtered.length} đường dẫn · Trang {currentPage + 1}/{pages}</p><div className="flex gap-2"><Button variant="outline" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>Trước</Button><Button variant="outline" disabled={currentPage + 1 >= pages} onClick={() => setPage(currentPage + 1)}>Sau</Button></div></div>
  </div>;
}
