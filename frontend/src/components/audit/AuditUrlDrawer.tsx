import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Check,
  Code2,
  Copy,
  ExternalLink,
  Link2,
  SearchCheck,
  ShieldAlert,
  X,
} from "lucide-react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { RuleCatalogEntry } from "@/types/api";
import { dateText, getRuleInfo, label, Status, text } from "./format";

type DrawerTab = "summary" | "links" | "render_index" | "raw";

export function AuditUrlDrawer({
  projectId,
  runId,
  url,
  ruleCatalog,
  onClose,
  onInspectUrl,
}: {
  projectId: string;
  runId: string;
  url: string;
  ruleCatalog?: Record<string, RuleCatalogEntry>;
  onClose: () => void;
  onInspectUrl: (nextUrl: string) => void;
}) {
  const [tab, setTab] = useState<DrawerTab>("summary");
  const [showPass, setShowPass] = useState(false);
  const [copied, setCopied] = useState(false);

  const evidence = useQuery({
    queryKey: ["audit-evidence", projectId, runId, url],
    queryFn: () => api.getAuditEvidence(projectId, runId, url),
    enabled: Boolean(url && runId),
  });

  useEffect(() => {
    if (!url) return;
    setTab("summary");
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [url, onClose]);

  if (!url) return null;

  const page = evidence.data?.page;
  const meta = (page?.metadata || {}) as Record<string, unknown>;
  const checks = evidence.data?.checks || [];
  const visibleChecks = showPass
    ? checks
    : checks.filter((c) => ["FAIL", "NEEDS_REVIEW", "ERROR"].includes(c.status));
  const hops = (meta.redirect_hops as { url: string; status_code: number; location: string }[]) || [];
  const rawLinks = (meta.links as { url: string; anchor?: string; rel?: string[] }[]) || [];
  const renderData = (meta.render as { status?: string; metadata?: Record<string, unknown> }) || null;
  const inspectData = (meta.inspection as Record<string, unknown>) || null;
  const canonicals = (meta.canonicals as string[]) || [];
  const statusCode = meta.status_code as number | undefined;
  const ttfbMs = meta.ttfb_ms as number | undefined;

  async function copyUrl() {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard failure
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-label="Chi tiết kỹ thuật URL"
      onClick={onClose}
    >
      <div
        className="flex h-full w-full max-w-3xl flex-col bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="border-b border-slate-200 px-6 py-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-base font-semibold text-slate-900">Chi tiết URL</h3>
                {statusCode != null && (
                  <Badge variant={statusCode >= 400 ? "destructive" : statusCode >= 300 ? "warning" : "success"}>
                    HTTP {statusCode}
                  </Badge>
                )}
                {Boolean(meta.is_money_page) && <Badge variant="warning">Money Page</Badge>}
                {ttfbMs != null && (
                  <Badge variant={ttfbMs > 1800 ? "warning" : "secondary"}>TTFB {ttfbMs} ms</Badge>
                )}
              </div>
              <p className="mt-1.5 break-all text-xs font-medium text-indigo-700">{url}</p>
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              <Button size="sm" variant="outline" onClick={copyUrl}>
                {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? "Đã chép" : "Chép"}
              </Button>
              <a
                href={url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex h-8 items-center gap-1 rounded-md border border-slate-200 px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                Mở
              </a>
              <Button aria-label="Đóng" variant="ghost" size="sm" onClick={onClose}>
                <X className="h-4 w-4" />
              </Button>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap gap-1.5">
            {(
              [
                ["summary", "Tổng quan & Lỗi", ShieldAlert],
                ["links", `Liên kết (${page?.inbound_urls.length ?? 0} in / ${rawLinks.length} out)`, Link2],
                ["render_index", "Google Index & Render", SearchCheck],
                ["raw", "JSON (Dev)", Code2],
              ] as const
            ).map(([id, title, Icon]) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  tab === id
                    ? "bg-indigo-600 text-white"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {title}
              </button>
            ))}
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-6">
          {evidence.isLoading && <p className="text-sm text-slate-500">Đang tải chi tiết URL…</p>}
          {evidence.error && (
            <p role="alert" className="rounded-lg bg-rose-50 p-3 text-xs text-rose-700">
              {(evidence.error as Error).message}
            </p>
          )}

          {page && tab === "summary" && (
            <div className="space-y-5">
              <div className="grid gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-xs sm:grid-cols-2">
                <div>
                  <span className="text-slate-500">Trạng thái Index</span>
                  <div className="mt-1">
                    <Status value={page.observed_indexability} />
                  </div>
                </div>
                <div>
                  <span className="text-slate-500">Độ sâu / Inbound</span>
                  <p className="mt-0.5 font-medium text-slate-900">
                    {page.depth != null ? `${page.depth} click` : "Chưa nối"} · {page.inbound_urls.length} inbound
                  </p>
                </div>
                <div>
                  <span className="text-slate-500">Nội dung &amp; Hình ảnh</span>
                  <p className="mt-0.5 font-medium text-slate-900">
                    {text(meta.word_count)} từ
                    {meta.images_count != null ? ` · ${String(meta.images_count)} ảnh` : ""}
                    {Number(meta.images_missing_alt || 0) > 0 ? ` (${String(meta.images_missing_alt)} thiếu alt)` : ""}
                  </p>
                </div>
                <div>
                  <span className="text-slate-500">DOM / Blocking JS</span>
                  <p className="mt-0.5 font-medium text-slate-900">
                    {meta.dom_nodes != null ? `${Number(meta.dom_nodes).toLocaleString("vi-VN")} nodes` : "—"}
                    {meta.blocking_js_count != null ? ` · ${String(meta.blocking_js_count)} blocking JS` : ""}
                  </p>
                </div>
                <div className="sm:col-span-2">
                  <span className="text-slate-500">Title &amp; Meta Description</span>
                  <p className="mt-0.5 font-semibold text-slate-900">{text(meta.title)}</p>
                  <p className="mt-0.5 text-slate-600">
                    {(meta.meta_description as string) || (
                      <span className="italic text-amber-700">Chưa có Meta Description</span>
                    )}
                  </p>
                </div>
                <div className="sm:col-span-2">
                  <span className="text-slate-500">Canonical</span>
                  <p className="mt-0.5 break-all font-mono text-[11px] text-slate-800">
                    {canonicals.length ? canonicals.join(" | ") : "Không khai báo"}
                  </p>
                </div>
              </div>

              {hops.length > 0 && (
                <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4">
                  <h4 className="text-xs font-semibold text-amber-900">
                    Chuỗi chuyển hướng ({hops.length} bước)
                  </h4>
                  <div className="mt-2 space-y-1.5 text-xs">
                    {hops.map((h, i) => (
                      <div key={i} className="flex flex-wrap items-center gap-1.5 break-all">
                        <span className="font-mono text-slate-700">{h.url}</span>
                        <Badge variant="warning">{h.status_code}</Badge>
                        <ArrowRight className="h-3 w-3 shrink-0 text-amber-700" />
                        <span className="font-mono font-medium text-slate-900">{h.location}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-sm font-semibold text-slate-900">
                    Kết quả kiểm tra ({visibleChecks.length}/{checks.length})
                  </h4>
                  <label className="flex cursor-pointer items-center gap-1.5 text-xs text-slate-600">
                    <input
                      type="checkbox"
                      checked={showPass}
                      onChange={(e) => setShowPass(e.target.checked)}
                    />
                    Hiện cả mục đã Đạt
                  </label>
                </div>
                {visibleChecks.length === 0 ? (
                  <p className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-800">
                    Không có lỗi kỹ thuật nào trên URL này.
                  </p>
                ) : (
                  <div className="space-y-2.5">
                    {visibleChecks.map((c, idx) => {
                      const info = getRuleInfo(c.rule_id, ruleCatalog);
                      return (
                        <div
                          key={`${c.rule_id}-${idx}`}
                          className="rounded-xl border border-slate-200 bg-white p-3.5 text-xs"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div>
                              <p className="font-semibold text-slate-900">{info.title}</p>
                              <p className="text-[11px] text-slate-400">{label(info.pillar)}</p>
                            </div>
                            <Status value={c.status} />
                          </div>
                          <div className="mt-2 grid gap-2 rounded-lg bg-slate-50 p-2.5 sm:grid-cols-2">
                            <div>
                              <span className="text-[11px] font-medium text-slate-500">Thực tế:</span>
                              <p className="mt-0.5 max-h-24 overflow-auto break-all font-mono text-[11px] text-slate-800">
                                {text(c.observed)}
                              </p>
                            </div>
                            <div>
                              <span className="text-[11px] font-medium text-slate-500">Kỳ vọng:</span>
                              <p className="mt-0.5 text-slate-700">{text(c.expected)}</p>
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          )}

          {page && tab === "links" && (
            <div className="space-y-5 text-xs">
              <div>
                <h4 className="font-semibold text-slate-900">
                  Trang trỏ tới URL này ({page.inbound_urls.length})
                </h4>
                {page.inbound_urls.length === 0 ? (
                  <p className="mt-2 rounded-lg bg-slate-50 p-3 text-slate-500">
                    Chưa có liên kết nội bộ trỏ tới trang này.
                  </p>
                ) : (
                  <div className="mt-2 max-h-64 space-y-1.5 overflow-y-auto rounded-xl border border-slate-200 p-3">
                    {page.inbound_urls.map((u) => (
                      <button
                        key={u}
                        type="button"
                        onClick={() => onInspectUrl(u)}
                        className="block w-full truncate text-left text-indigo-700 hover:underline"
                      >
                        {u}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <h4 className="font-semibold text-slate-900">Liên kết đi ra ({rawLinks.length})</h4>
                {rawLinks.length === 0 ? (
                  <p className="mt-2 rounded-lg bg-slate-50 p-3 text-slate-500">Không có liên kết đi ra.</p>
                ) : (
                  <div className="mt-2 max-h-72 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200">
                    {rawLinks.slice(0, 150).map((lnk, i) => (
                      <div key={i} className="flex items-start justify-between gap-3 px-3 py-2">
                        <div className="min-w-0">
                          <p className="truncate font-medium text-slate-800">{lnk.anchor || "(Không có anchor)"}</p>
                          <p className="truncate font-mono text-[11px] text-slate-500">{lnk.url}</p>
                        </div>
                        {lnk.rel && lnk.rel.length > 0 && (
                          <Badge variant="outline" className="shrink-0 text-[10px]">
                            {lnk.rel.join(", ")}
                          </Badge>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {page && tab === "render_index" && (
            <div className="space-y-5 text-xs">
              <div className="rounded-xl border border-slate-200 p-4">
                <h4 className="text-sm font-semibold text-slate-900">Google URL Inspection</h4>
                {!inspectData ? (
                  <p className="mt-2 text-slate-500">URL này chưa nằm trong mẫu kiểm tra Google Inspection.</p>
                ) : (
                  <div className="mt-3 grid gap-3 sm:grid-cols-2">
                    <div>
                      <span className="text-slate-500">Trạng thái Google</span>
                      <div className="mt-1">
                        <Status value={String(inspectData.verdict || "UNKNOWN")} />
                      </div>
                    </div>
                    <div>
                      <span className="text-slate-500">Coverage</span>
                      <p className="mt-1 font-medium text-slate-900">{text(inspectData.coverage_state)}</p>
                    </div>
                    <div>
                      <span className="text-slate-500">Google Canonical</span>
                      <p className="mt-1 break-all font-mono text-[11px] text-slate-800">
                        {text(inspectData.google_canonical)}
                      </p>
                    </div>
                    <div>
                      <span className="text-slate-500">Lần crawl gần nhất</span>
                      <p className="mt-1 text-slate-800">{dateText(inspectData.last_crawl_time as string)}</p>
                    </div>
                  </div>
                )}
              </div>

              <div className="rounded-xl border border-slate-200 p-4">
                <h4 className="text-sm font-semibold text-slate-900">So sánh HTML gốc vs DOM sau JS</h4>
                {!renderData || renderData.status !== "MEASURED" ? (
                  <p className="mt-2 text-slate-500">URL này chưa nằm trong mẫu render DOM.</p>
                ) : (
                  <div className="mt-3 grid gap-3 sm:grid-cols-2">
                    <div className="rounded-lg bg-slate-50 p-3">
                      <p className="font-semibold text-slate-700">HTML gốc (SSR)</p>
                      <p className="mt-1">Số từ: <strong>{text(meta.word_count)}</strong></p>
                      <p className="mt-1 break-all">Canonical: {canonicals.join(", ") || "—"}</p>
                    </div>
                    <div className="rounded-lg bg-indigo-50/50 p-3">
                      <p className="font-semibold text-indigo-900">DOM sau JS</p>
                      <p className="mt-1">Số từ: <strong>{text(renderData.metadata?.word_count)}</strong></p>
                      <p className="mt-1 break-all">Canonical: {text(renderData.metadata?.canonicals)}</p>
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

          {page && tab === "raw" && (
            <pre className="overflow-auto whitespace-pre-wrap rounded-xl bg-slate-950 p-4 text-[11px] leading-5 text-slate-100">
              {JSON.stringify(page.metadata, null, 2)}
            </pre>
          )}
        </div>
      </div>
    </div>
  );
}
