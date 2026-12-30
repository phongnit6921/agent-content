import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, Search } from "lucide-react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import type { WebsiteAuditArtifact } from "@/types/api";
import {
  AuditInfraSecurityView,
  AuditLinksForensicsView,
  AuditMediaView,
  AuditWaterfallView,
} from "./AuditForensicsViews";
import { AuditTable } from "./AuditTable";
import { label, Status, text } from "./format";

export type ExplorerSection = "urls" | "media" | "waterfall" | "links" | "infra";

export function AuditExplorerTab({
  projectId,
  runId,
  result,
  section,
  onSectionChange,
  onOpenUrl,
}: {
  projectId: string;
  runId: string;
  result?: WebsiteAuditArtifact | null;
  section: ExplorerSection;
  onSectionChange: (sec: ExplorerSection) => void;
  onOpenUrl: (url: string) => void;
}) {
  const [offset, setOffset] = useState(0);
  const [urlQuery, setUrlQuery] = useState("");
  const [urlSource, setUrlSource] = useState("");
  const [urlState, setUrlState] = useState("");
  const [urlTemplate, setUrlTemplate] = useState("");
  const [urlSort, setUrlSort] = useState("");

  useEffect(() => {
    setOffset(0);
  }, [runId, urlQuery, urlSource, urlState, urlTemplate, urlSort]);

  const pages = useQuery({
    queryKey: ["audit-pages", projectId, runId, offset, urlQuery, urlSource, urlState, urlTemplate, urlSort],
    queryFn: () =>
      api.getAuditPages(projectId, runId, offset, urlQuery, urlSource, urlState, urlTemplate, urlSort),
    enabled: Boolean(result && runId && section === "urls"),
  });

  if (!result) {
    return (
      <p className="rounded-xl bg-slate-50 p-8 text-center text-sm text-slate-500">
        Chưa có dữ liệu. Chạy lượt audit mới để xem chi tiết kỹ thuật website.
      </p>
    );
  }

  const sources = result.sources || [];
  const templates = result.diagnostics?.templates || [];

  const exportUrl = api.exportAuditPagesCsvUrl(
    projectId,
    runId,
    urlQuery,
    urlSource,
    urlState,
    urlTemplate
  );

  return (
    <div className="space-y-4">
      {/* 5 Clean Sub-tabs (down from 11) */}
      <div className="flex flex-wrap gap-1.5">
        {(
          [
            ["urls", `Danh sách URL (${result.known_url_count ?? 0})`],
            ["media", `Ảnh & Media (${result.media_audit?.unique_images ?? 0})`],
            ["waterfall", "Tốc độ & Asset"],
            ["links", `Liên kết (${result.links_forensics?.broken_and_redirect_rows?.length ?? 0})`],
            ["infra", "Hạ tầng, Sitemap & Bảo mật"],
          ] as [ExplorerSection, string][]
        ).map(([id, title]) => (
          <button
            key={id}
            type="button"
            onClick={() => onSectionChange(id)}
            className={`rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
              section === id
                ? "bg-slate-900 text-white"
                : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
            }`}
          >
            {title}
          </button>
        ))}
      </div>

      {/* 1. URL LIST */}
      {section === "urls" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[220px] flex-1 max-w-sm">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <Input
                aria-label="Tìm URL hoặc tiêu đề"
                className="pl-8"
                placeholder="Tìm URL hoặc Title…"
                value={urlQuery}
                onChange={(e) => setUrlQuery(e.target.value)}
              />
            </div>
            <Select aria-label="Lọc trạng thái" className="w-40" value={urlState} onChange={(e) => setUrlState(e.target.value)}>
              <option value="">Mọi trạng thái</option>
              {["INDEXABLE", "REDIRECT", "NOINDEX", "ERROR_4XX", "ERROR_5XX", "BLOCKED", "FAILED"].map((v) => (
                <option key={v} value={v}>
                  {label(v)}
                </option>
              ))}
            </Select>
            <Select aria-label="Lọc nguồn" className="w-44" value={urlSource} onChange={(e) => setUrlSource(e.target.value)}>
              <option value="">Mọi nguồn</option>
              {[...new Set(["sitemap", "internal_link", ...sources.map((s) => s.name)])].map((v) => (
                <option key={v} value={v}>
                  {label(v)}
                </option>
              ))}
            </Select>
            {templates.length > 0 && (
              <Select aria-label="Lọc nhóm trang" className="w-44" value={urlTemplate} onChange={(e) => setUrlTemplate(e.target.value)}>
                <option value="">Mọi nhóm trang</option>
                {templates.slice(0, 30).map((t) => (
                  <option key={t.template_id} value={t.template_id}>
                    {t.label || t.template_id} ({t.url_count})
                  </option>
                ))}
              </Select>
            )}
            <Select aria-label="Sắp xếp" className="w-44" value={urlSort} onChange={(e) => setUrlSort(e.target.value)}>
              <option value="">Sắp xếp mặc định</option>
              <option value="inbound_desc">Inbound nhiều nhất</option>
              <option value="depth_desc">Click sâu nhất</option>
              <option value="ttfb_desc">TTFB chậm nhất</option>
              <option value="words_asc">Ít chữ nhất</option>
            </Select>
            <a
              href={exportUrl}
              className="ml-auto inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              Xuất CSV ({pages.data?.total ?? 0})
            </a>
          </div>

          <AuditTable
            name="url-danh-muc"
            rows={pages.data?.items || []}
            search={false}
            pageSize={50}
            empty={pages.isLoading ? "Đang tải danh sách URL…" : "Không có URL khớp bộ lọc."}
            columns={[
              {
                title: "URL & Tiêu đề",
                render: (r) => (
                  <div className="min-w-64">
                    <button
                      type="button"
                      className="break-all text-left font-medium text-indigo-700 hover:underline"
                      onClick={() => onOpenUrl(r.url)}
                    >
                      {r.url}
                    </button>
                    <p className="mt-0.5 line-clamp-1 text-slate-500">{text(r.metadata.title)}</p>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {Boolean(r.metadata.is_money_page) && (
                        <Badge variant="warning" className="text-[10px]">
                          Money Page
                        </Badge>
                      )}
                      {typeof r.metadata.template_label === "string" && (
                        <Badge variant="outline" className="text-[10px]">
                          {r.metadata.template_label}
                        </Badge>
                      )}
                    </div>
                  </div>
                ),
                value: (r) => r.url,
              },
              {
                title: "HTTP / TTFB",
                render: (r) => {
                  const hops = Array.isArray(r.metadata.redirect_hops) ? r.metadata.redirect_hops.length : 0;
                  return (
                    <div className="space-y-0.5">
                      <div className="font-semibold tabular-nums text-slate-900">
                        {hops > 0
                          ? `${text(r.metadata.initial_status_code)} → ${text(r.metadata.status_code)}`
                          : text(r.metadata.status_code)}
                      </div>
                      {r.metadata.ttfb_ms != null && (
                        <div className="text-[11px] text-slate-500">{String(r.metadata.ttfb_ms)} ms</div>
                      )}
                    </div>
                  );
                },
                value: (r) => r.metadata.status_code,
              },
              {
                title: "Indexability",
                render: (r) => (
                  <div className="space-y-1">
                    <Status value={r.observed_indexability} />
                    {r.google_index_status && r.google_index_status !== "NOT_CHECKED" && (
                      <div className="text-[11px] text-slate-500">Google: {label(r.google_index_status)}</div>
                    )}
                  </div>
                ),
                value: (r) => r.observed_indexability,
              },
              {
                title: "Inbound / Depth",
                render: (r) => (
                  <div className="tabular-nums">
                    <div><strong>{r.inbound_urls.length}</strong> in</div>
                    <div className="text-[11px] text-slate-500">
                      Depth: {r.depth != null ? r.depth : "—"}
                    </div>
                  </div>
                ),
                value: (r) => r.depth,
                align: "right",
              },
              {
                title: "Nội dung / Ảnh",
                render: (r) => (
                  <div className="space-y-0.5 text-[11px] text-slate-600 tabular-nums">
                    <div className="font-medium text-slate-900">{text(r.metadata.word_count)} từ</div>
                    {r.metadata.images_count != null && (
                      <div>{String(r.metadata.images_count)} ảnh</div>
                    )}
                  </div>
                ),
                value: (r) => r.metadata.word_count,
                align: "right",
              },
            ]}
          />

          <div className="flex items-center justify-between text-xs text-slate-600">
            <span>
              Hiển thị {pages.data?.total ? offset + 1 : 0}–
              {Math.min(offset + 50, pages.data?.total || 0)} / {(pages.data?.total || 0).toLocaleString("vi-VN")} URL
            </span>
            <div className="flex items-center gap-2">
              <Button size="sm" variant="outline" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 50))}>
                Trang trước
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={offset + 50 >= (pages.data?.total || 0)}
                onClick={() => setOffset(offset + 50)}
              >
                Trang sau
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* 2. MEDIA & IMAGES */}
      {section === "media" && (
        <AuditMediaView projectId={projectId} runId={runId} result={result} onOpenUrl={onOpenUrl} />
      )}

      {/* 3. SPEED & ASSET WATERFALL (merged with CrUX/PSI) */}
      {section === "waterfall" && (
        <AuditWaterfallView result={result} onOpenUrl={onOpenUrl} />
      )}

      {/* 4. INTERNAL & EXTERNAL LINKS */}
      {section === "links" && (
        <AuditLinksForensicsView projectId={projectId} runId={runId} result={result} onOpenUrl={onOpenUrl} />
      )}

      {/* 5. INFRASTRUCTURE, SITEMAP & SECURITY */}
      {section === "infra" && (
        <AuditInfraSecurityView result={result} onOpenUrl={onOpenUrl} />
      )}
    </div>
  );
}
