import {
  AlertTriangle,
  Download,
  FileWarning,
  Image as ImageIcon,
  Layers,
  Link2,
  Server,
  Shield,
  ShieldCheck,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { WebsiteAuditArtifact } from "@/types/api";
import { AuditTable } from "./AuditTable";
import { label, Status } from "./format";

export function AuditMediaView({
  projectId,
  runId,
  result,
  onOpenUrl,
}: {
  projectId: string;
  runId: string;
  result: WebsiteAuditArtifact;
  onOpenUrl: (url: string) => void;
}) {
  const m = result.media_audit;
  if (!m || !m.total_img_tags) {
    return (
      <p className="rounded-xl bg-slate-50 p-6 text-center text-xs text-slate-500">
        Chưa có dữ liệu Media Audit cho lượt này. Bật &quot;Audit ảnh &amp; WebP&quot; trong Cấu hình rồi chạy audit mới.
      </p>
    );
  }
  const csvUrl = api.exportAuditImagesCsvUrl(projectId, runId);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <ImageIcon className="h-4 w-4 text-indigo-600" />
          Audit Hình ảnh &amp; WebP thực đo
        </div>
        <a
          href={csvUrl}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <Download className="h-3.5 w-3.5" />
          Tải 03_Image_Issues.csv
        </a>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardContent className="p-3.5 text-xs">
            <span className="text-slate-500">Tỷ lệ WebP / AVIF thực tế</span>
            <p className="mt-1 text-2xl font-bold tabular-nums text-slate-900">
              {m.real_webp_pct != null ? `${m.real_webp_pct}%` : "—"}
            </p>
            <span className="text-[11px] text-slate-500">
              Đo trực tiếp {m.sampled_count ?? 0} ảnh · {m.unique_images ?? 0} ảnh duy nhất
            </span>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-3.5 text-xs">
            <span className="text-slate-500">Dung lượng ảnh TB / Nặng</span>
            <p className="mt-1 text-2xl font-bold tabular-nums text-slate-900">
              {m.avg_size_kb != null ? `${m.avg_size_kb} KB` : "—"}
            </p>
            <span className="text-[11px] text-rose-600">
              ≥200KB: {m.over_200kb_count ?? 0} · ≥500KB: {m.over_500kb_count ?? 0} · ≥1MB: {m.over_1mb_count ?? 0}
            </span>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-3.5 text-xs">
            <span className="text-slate-500">Ảnh lỗi 404/403 &amp; Hotlink</span>
            <p className="mt-1 text-2xl font-bold tabular-nums text-rose-700">
              {m.broken_count ?? 0}
            </p>
            <span className="text-[11px] text-slate-500">
              Hotlink ngoài: {m.hotlink_unique_count ?? 0} (hỏng: {m.hotlink_broken_count ?? 0})
            </span>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-3.5 text-xs">
            <span className="text-slate-500">LCP bị Lazy-load &amp; Alt/CLS</span>
            <p className="mt-1 text-2xl font-bold tabular-nums text-amber-700">
              {m.lcp_lazy_pages_count ?? 0} trang
            </p>
            <span className="text-[11px] text-slate-500">
              Thiếu alt: {m.missing_alt_occurrences ?? 0} · Rỗng: {m.empty_alt_occurrences ?? 0} · Thiếu W/H: {m.missing_dimensions_occurrences ?? 0}
            </span>
          </CardContent>
        </Card>
      </div>

      {(m.broken_images?.length || 0) > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm text-rose-700">
              Ảnh lỗi HTTP 404/403 ({m.broken_images?.length})
            </CardTitle>
          </CardHeader>
          <CardContent>
            <AuditTable
              name="anh-loi"
              rows={m.broken_images || []}
              columns={[
                { title: "URL Ảnh", render: (r) => <span className="break-all font-mono text-[11px]">{r.image_url}</span>, value: (r) => r.image_url },
                { title: "Nguồn", render: (r) => <Badge variant={r.origin_type === "EXTERNAL_HOTLINK" ? "warning" : "outline"}>{r.origin_type}</Badge>, value: (r) => r.origin_type },
                { title: "HTTP", render: (r) => <Badge variant="destructive">{r.status_code || "ERR"}</Badge>, value: (r) => r.status_code ?? 0, align: "right" },
                { title: "Số lượt", render: (r) => r.occurrences_count, value: (r) => r.occurrences_count, align: "right" },
                {
                  title: "Trang nguồn mẫu",
                  render: (r) => (
                    <div className="space-y-0.5">
                      {(r.sample_source_pages || []).slice(0, 2).map((u) => (
                        <button key={u} type="button" onClick={() => onOpenUrl(u)} className="block max-w-xs truncate text-left text-indigo-700 hover:underline">
                          {u}
                        </button>
                      ))}
                    </div>
                  ),
                  value: (r) => (r.sample_source_pages || []).join(" "),
                },
              ]}
            />
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">Top ảnh nặng nhất (≥ 200 KB)</CardTitle>
        </CardHeader>
        <CardContent>
          <AuditTable
            name="anh-nang"
            rows={m.top_heavy_images || []}
            empty="Không có ảnh mẫu nào vượt ngưỡng 200 KB."
            columns={[
              { title: "URL Ảnh", render: (r) => <span className="break-all font-mono text-[11px]">{r.image_url}</span>, value: (r) => r.image_url },
              { title: "Định dạng", render: (r) => <Badge variant={r.is_webp ? "success" : "warning"}>{r.content_type || r.ext || "?"}</Badge>, value: (r) => r.content_type || r.ext },
              { title: "Dung lượng", render: (r) => <strong className={Number(r.size_kb) >= 1000 ? "text-rose-700" : "text-amber-700"}>{r.size_kb} KB</strong>, value: (r) => r.size_kb ?? 0, align: "right" },
              { title: "Lượt dùng", render: (r) => r.occurrences_count, value: (r) => r.occurrences_count, align: "right" },
              {
                title: "Trang mẫu",
                render: (r) =>
                  r.sample_source_pages?.[0] ? (
                    <button type="button" onClick={() => onOpenUrl(r.sample_source_pages[0])} className="max-w-xs truncate text-left text-indigo-700 hover:underline">
                      {r.sample_source_pages[0]}
                    </button>
                  ) : "—",
                value: (r) => r.sample_source_pages?.[0] || "",
              },
            ]}
          />
        </CardContent>
      </Card>
    </div>
  );
}

export function AuditWaterfallView({
  result,
  onOpenUrl,
}: {
  result: WebsiteAuditArtifact;
  onOpenUrl: (url: string) => void;
}) {
  const wf = result.asset_waterfall;
  const sw = wf?.sitewide;
  const cwvRecords = result.cwv_records || [];

  if (!wf && !cwvRecords.length) {
    return (
      <p className="rounded-xl bg-slate-50 p-6 text-center text-xs text-slate-500">
        Chưa có dữ liệu tốc độ. Chạy lượt audit mới để đo TTFB, Edge Cache và trọng lượng Asset thực tế.
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
        <Layers className="h-4 w-4 text-indigo-600" />
        Tốc độ tải thực đo &amp; Asset Waterfall
      </div>

      {sw && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <CardContent className="p-3.5 text-xs">
              <span className="text-slate-500">TTFB P50 / P90 / Max</span>
              <p className="mt-1 text-lg font-bold tabular-nums text-slate-900">
                {sw.ttfb_p50_ms ?? "—"} / {sw.ttfb_p90_ms ?? "—"} / {sw.ttfb_max_ms ?? "—"} ms
              </p>
              <span className="text-[11px] text-rose-600">
                &gt;800ms: {sw.ttfb_over_800ms_count ?? 0} · &gt;1.8s: {sw.ttfb_over_1800ms_count ?? 0}
              </span>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3.5 text-xs">
              <span className="text-slate-500">Edge Cache (CF-Cache-Status)</span>
              <p className="mt-1 text-lg font-bold tabular-nums text-slate-900">
                {sw.cf_dynamic_pct != null ? `${sw.cf_dynamic_pct}% DYNAMIC` : "Không dùng CF"}
              </p>
              <span className="text-[11px] text-slate-500">
                {Object.entries(sw.cf_cache_counts || {}).slice(0, 3).map(([k, v]) => `${k}: ${v}`).join(" · ") || "—"}
              </span>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3.5 text-xs">
              <span className="text-slate-500">DOM Nodes TB / Quá tải</span>
              <p className="mt-1 text-lg font-bold tabular-nums text-slate-900">
                {(sw.avg_dom_nodes ?? 0).toLocaleString("vi-VN")} nodes
              </p>
              <span className="text-[11px] text-amber-700">
                &gt;1.500 DOM: {sw.dom_over_1500_count ?? 0} trang (Max: {(sw.max_dom_nodes ?? 0).toLocaleString("vi-VN")})
              </span>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-3.5 text-xs">
              <span className="text-slate-500">Blocking JS &amp; Tracking trùng</span>
              <p className="mt-1 text-lg font-bold tabular-nums text-slate-900">
                {sw.avg_blocking_js ?? 0} JS chặn/trang
              </p>
              <span className="text-[11px] text-slate-500">
                {Object.keys(sw.duplicate_trackers || {}).length > 0
                  ? `Trùng: ${Object.entries(sw.duplicate_trackers || {}).map(([k, v]) => `${k} (${v})`).join(", ")}`
                  : "Không thấy tracker tải kép"}
              </span>
            </CardContent>
          </Card>
        </div>
      )}

      {wf && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Trọng lượng tải theo mẫu trang lõi</CardTitle>
          </CardHeader>
          <CardContent>
            <AuditTable
              name="asset-waterfall"
              search={false}
              rows={wf.templates || []}
              empty="Chưa có mẫu trang đo Asset Waterfall."
              columns={[
                {
                  title: "Mẫu trang",
                  render: (r) => (
                    <div>
                      <p className="font-semibold text-slate-900">{r.template_label}</p>
                      <button type="button" onClick={() => onOpenUrl(r.url)} className="max-w-xs truncate text-[11px] text-indigo-700 hover:underline">
                        {r.url}
                      </button>
                    </div>
                  ),
                  value: (r) => `${r.template_label} ${r.url}`,
                },
                { title: "TTFB", render: (r) => (r.ttfb_ms != null ? `${r.ttfb_ms} ms` : "—"), value: (r) => r.ttfb_ms ?? 0, align: "right" },
                { title: "Req", render: (r) => r.total_requests, value: (r) => r.total_requests, align: "right" },
                {
                  title: "Tổng tải",
                  render: (r) => (
                    <strong className={r.total_mb >= 5 ? "text-rose-700" : r.total_mb >= 2.5 ? "text-amber-700" : "text-emerald-700"}>
                      {r.total_mb} MB
                    </strong>
                  ),
                  value: (r) => r.total_mb,
                  align: "right",
                },
                {
                  title: "Ảnh (WebP/Tổng)",
                  render: (r) => `${r.webp_count}/${r.images_count} (${r.images_mb} MB)`,
                  value: (r) => r.images_mb,
                  align: "right",
                },
                { title: "CSS / JS", render: (r) => `${r.css_kb}KB / ${r.js_kb}KB`, value: (r) => r.js_kb, align: "right" },
                { title: "Blocking JS", render: (r) => `${r.blocking_js_count}/${r.js_count}`, value: (r) => r.blocking_js_count, align: "right" },
                { title: "DOM", render: (r) => r.dom_nodes.toLocaleString("vi-VN"), value: (r) => r.dom_nodes, align: "right" },
                { title: "Cache", render: (r) => <Badge variant={r.cf_cache_status === "HIT" ? "success" : "outline"}>{r.cf_cache_status}</Badge>, value: (r) => r.cf_cache_status },
              ]}
            />
          </CardContent>
        </Card>
      )}

      {/* Optional CrUX / PageSpeed table (shown only when actually measured) */}
      {cwvRecords.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Core Web Vitals (PageSpeed / CrUX)</CardTitle>
          </CardHeader>
          <CardContent>
            <AuditTable
              name="hieu-nang-cwv"
              search={false}
              rows={cwvRecords}
              columns={[
                {
                  title: "URL",
                  render: (r) => (
                    <button type="button" onClick={() => onOpenUrl(r.url)} className="break-all text-left font-medium text-indigo-700 hover:underline">
                      {r.url}
                    </button>
                  ),
                  value: (r) => r.url,
                },
                {
                  title: "CrUX Field (LCP / INP / CLS)",
                  render: (r) => `${r.field_lcp_ms ?? "—"} ms / ${r.field_inp_ms ?? "—"} ms / ${r.field_cls ?? "—"}`,
                  value: (r) => [r.field_lcp_ms, r.field_inp_ms, r.field_cls],
                },
                {
                  title: "Lighthouse Lab",
                  render: (r) => (
                    <div>
                      <strong>{r.performance_score}/100</strong>
                      <p className="text-slate-500">
                        LCP {r.lab_lcp_ms ?? "—"} ms · CLS {r.lab_cls ?? "—"} · TBT {r.tbt_ms ?? "—"} ms
                      </p>
                    </div>
                  ),
                  value: (r) => r.performance_score,
                },
              ]}
            />
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export function AuditLinksForensicsView({
  projectId,
  runId,
  result,
  onOpenUrl,
}: {
  projectId: string;
  runId: string;
  result: WebsiteAuditArtifact;
  onOpenUrl: (url: string) => void;
}) {
  const lf = result.links_forensics;
  if (!lf) {
    return (
      <p className="rounded-xl bg-slate-50 p-6 text-center text-xs text-slate-500">
        Chưa có dữ liệu liên kết cho lượt này.
      </p>
    );
  }
  const csvUrl = api.exportAuditLinksCsvUrl(projectId, runId);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Link2 className="h-4 w-4 text-indigo-600" />
          Liên kết Nội bộ (Template vs Thân bài) &amp; Ngoại bộ
        </div>
        <a
          href={csvUrl}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <Download className="h-3.5 w-3.5" />
          Tải 02_Broken_And_Redirect_Links.csv
        </a>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardContent className="p-3.5 text-xs">
            <span className="text-slate-500">Internal Redirect / Hỏng</span>
            <p className="mt-1 text-xl font-bold tabular-nums text-amber-700">
              {(lf.internal_redirect_occurrences ?? 0).toLocaleString("vi-VN")} / {(lf.internal_broken_occurrences ?? 0).toLocaleString("vi-VN")}
            </p>
            <span className="text-[11px] text-slate-500">
              Tổng {(lf.total_internal_occurrences ?? 0).toLocaleString("vi-VN")} lượt nội bộ
            </span>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-3.5 text-xs">
            <span className="text-slate-500">External hỏng thật (đã lọc Bot-block)</span>
            <p className="mt-1 text-xl font-bold tabular-nums text-rose-700">
              {lf.external_broken_real_count ?? 0}
            </p>
            <span className="text-[11px] text-slate-500">
              Kiểm tra {lf.external_checked_count ?? 0} · Bot-block: {lf.external_bot_block_count ?? 0} · 3xx: {lf.external_redirect_count ?? 0}
            </span>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-3.5 text-xs">
            <span className="text-slate-500">UTM / Nofollow / HTTP nội bộ</span>
            <p className="mt-1 text-xl font-bold tabular-nums text-slate-900">
              {lf.internal_utm_total ?? 0} / {lf.internal_nofollow_total ?? 0} / {lf.internal_http_total ?? 0}
            </p>
            <span className="text-[11px] text-slate-500">
              CF email-protection: {(lf.cf_email_protection_occurrences ?? 0).toLocaleString("vi-VN")}
            </span>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-3.5 text-xs">
            <span className="text-slate-500">Chất lượng Anchor &amp; Bảo mật</span>
            <p className="mt-1 text-xl font-bold tabular-nums text-slate-900">
              {(lf.empty_anchor_occurrences ?? 0).toLocaleString("vi-VN")} rỗng
            </p>
            <span className="text-[11px] text-slate-500">
              Chung chung: {lf.generic_anchor_occurrences ?? 0} · Thiếu noopener: {lf.ext_missing_noopener_occurrences ?? 0}
            </span>
          </CardContent>
        </Card>
      </div>

      {(lf.template_issue_rows?.length || 0) > 0 && (
        <Card className="border-amber-200">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm text-amber-900">
              <AlertTriangle className="h-4 w-4 text-amber-600" />
              Liên kết trên Header / Footer / Sidebar gây lỗi hàng loạt ({lf.template_issue_rows?.length})
            </CardTitle>
          </CardHeader>
          <CardContent>
            <AuditTable
              name="template-links"
              rows={lf.template_issue_rows || []}
              columns={[
                { title: "Loại", render: (r) => <Badge variant="outline">{r.link_type}</Badge>, value: (r) => r.link_type },
                { title: "URL Đích đang đặt", render: (r) => <span className="break-all font-mono text-[11px]">{r.target_url}</span>, value: (r) => r.target_url },
                { title: "Trạng thái", render: (r) => <Badge variant={r.classification.includes("BROKEN") ? "destructive" : "warning"}>{r.classification}</Badge>, value: (r) => r.classification },
                { title: "Số lượt", render: (r) => <strong>{r.occurrences_count.toLocaleString("vi-VN")}</strong>, value: (r) => r.occurrences_count, align: "right" },
                { title: "Đích sau Redirect", render: (r) => <span className="break-all text-[11px] text-slate-600">{r.final_url}</span>, value: (r) => r.final_url },
              ]}
            />
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">Toàn bộ Liên kết Nội bộ &amp; Ngoại bộ lỗi / Redirect ({lf.broken_and_redirect_rows?.length || 0})</CardTitle>
        </CardHeader>
        <CardContent>
          <AuditTable
            name="broken-redirect-links"
            rows={lf.broken_and_redirect_rows || []}
            empty="Không ghi nhận liên kết lỗi hoặc chuyển hướng nào."
            columns={[
              { title: "Loại", render: (r) => <Badge variant="outline">{r.link_type}</Badge>, value: (r) => r.link_type },
              { title: "Vùng", render: (r) => <Badge variant={r.zone === "template" ? "warning" : "outline"}>{r.zone}</Badge>, value: (r) => r.zone },
              { title: "URL Đích", render: (r) => <span className="break-all font-mono text-[11px]">{r.target_url}</span>, value: (r) => r.target_url },
              { title: "Phân loại", render: (r) => <Badge variant={r.classification.includes("BROKEN") ? "destructive" : r.classification === "BOT_BLOCK_REVIEW" ? "outline" : "warning"}>{r.classification}</Badge>, value: (r) => r.classification },
              { title: "Lượt", render: (r) => r.occurrences_count, value: (r) => r.occurrences_count, align: "right" },
              {
                title: "Trang nguồn mẫu",
                render: (r) =>
                  r.sample_source_pages?.[0] ? (
                    <button type="button" onClick={() => onOpenUrl(r.sample_source_pages[0])} className="max-w-xs truncate text-left text-indigo-700 hover:underline">
                      {r.sample_source_pages[0]}
                    </button>
                  ) : "—",
                value: (r) => (r.sample_source_pages || []).join(" "),
              },
            ]}
          />
        </CardContent>
      </Card>
    </div>
  );
}

export function AuditInfraSecurityView({
  result,
  onOpenUrl,
}: {
  result: WebsiteAuditArtifact;
  onOpenUrl: (url: string) => void;
}) {
  const sec = result.security_hygiene;
  const wp = result.wp_forensics;
  const sh = sec?.security_headers;
  const ds = wp?.site_health?.directory_sizes || {};
  const foundation = result.site_foundation;
  const sitemapRec = result.sitemap_reconciliation;

  return (
    <div className="space-y-4">
      {/* Row 1: Sitemap 3-Way + Site Foundation */}
      <div className="grid gap-4 lg:grid-cols-2">
        {sitemapRec && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <FileWarning className="h-4 w-4 text-indigo-600" />
                Đối chiếu Sitemap XML (3 chiều)
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div className="grid grid-cols-3 gap-2">
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">URL Sitemap</span>
                  <p className="mt-1 text-base font-bold tabular-nums text-slate-900">{sitemapRec.in_sitemap_total}</p>
                </div>
                <div className="rounded-lg bg-emerald-50/70 p-2.5">
                  <span className="text-emerald-700">Sạch (200)</span>
                  <p className="mt-1 text-base font-bold tabular-nums text-emerald-800">{sitemapRec.in_sitemap_indexable}</p>
                </div>
                <div className="rounded-lg bg-amber-50/70 p-2.5">
                  <span className="text-amber-800">Sót khỏi Sitemap</span>
                  <p className="mt-1 text-base font-bold tabular-nums text-amber-900">{sitemapRec.indexable_missing_from_sitemap}</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Redirect</span>
                  <p className="mt-1 font-semibold tabular-nums">{sitemapRec.in_sitemap_redirect}</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Lỗi HTTP</span>
                  <p className="mt-1 font-semibold tabular-nums text-rose-700">{sitemapRec.in_sitemap_non_200}</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Noindex / Non-canon</span>
                  <p className="mt-1 font-semibold tabular-nums">
                    {sitemapRec.in_sitemap_noindex + sitemapRec.in_sitemap_non_canonical}
                  </p>
                </div>
              </div>
              {((sitemapRec.duplicate_locs_count || 0) > 0 || (sitemapRec.gsc_bad_sitemaps?.length || 0) > 0) && (
                <div className="rounded-lg border border-rose-200 bg-rose-50/70 p-2.5 text-[11px] text-rose-900">
                  {(sitemapRec.duplicate_locs_count || 0) > 0 && (
                    <span>Trùng lặp chéo <code>&lt;loc&gt;</code> giữa sitemap con: <strong>{sitemapRec.duplicate_locs_count}</strong> lượt</span>
                  )}
                  {(sitemapRec.gsc_bad_sitemaps?.length || 0) > 0 && (
                    <span> · Sitemap lỗi trong GSC: <strong>{sitemapRec.gsc_bad_sitemaps?.length}</strong></span>
                  )}
                </div>
              )}
              {(sitemapRec.samples?.missing_from_sitemap?.length || 0) > 0 && (
                <details className="rounded-lg border border-slate-200 p-2.5">
                  <summary className="cursor-pointer font-medium text-indigo-700">
                    Xem mẫu URL sót khỏi Sitemap ({sitemapRec.samples?.missing_from_sitemap?.length})
                  </summary>
                  <div className="mt-2 max-h-36 space-y-1 overflow-auto">
                    {sitemapRec.samples?.missing_from_sitemap?.map((u) => (
                      <button key={u} type="button" onClick={() => onOpenUrl(u)} className="block w-full truncate text-left text-indigo-700 hover:underline">
                        {u}
                      </button>
                    ))}
                  </div>
                </details>
              )}
            </CardContent>
          </Card>
        )}

        {foundation && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <ShieldCheck className="h-4 w-4 text-indigo-600" />
                Nền tảng kỹ thuật &amp; Robots.txt
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-2.5">
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">HTTPS &amp; HSTS</span>
                  <p className="mt-1 font-semibold text-slate-900">
                    {foundation.uses_https ? "HTTPS OK" : "Chưa HTTPS"} · {foundation.has_hsts ? "Có HSTS" : "Thiếu HSTS"}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Nén HTML &amp; TTFB Trang chủ</span>
                  <p className="mt-1 font-semibold text-slate-900">
                    {foundation.compression || "—"} · {foundation.homepage_ttfb_ms != null ? `${foundation.homepage_ttfb_ms} ms` : "—"}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Robots.txt</span>
                  <p className="mt-1 font-semibold text-slate-900">
                    HTTP {foundation.robots_http_status ?? "—"} ·{" "}
                    {foundation.robots_blocks_css_js === true ? "Chặn CSS/JS" : "Không chặn CSS/JS"}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">llms.txt</span>
                  <p className="mt-1 font-semibold text-slate-900">{label(foundation.llms_txt?.status)}</p>
                </div>
              </div>
              {foundation.robots_excerpt && (
                <details className="rounded-lg border border-slate-200 p-2.5">
                  <summary className="cursor-pointer font-medium text-slate-700">
                    Xem nội dung robots.txt ({foundation.robots_sitemaps_declared?.length || 0} dòng Sitemap)
                  </summary>
                  <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap rounded bg-slate-950 p-3 text-[11px] text-slate-100">
                    {foundation.robots_excerpt}
                  </pre>
                </details>
              )}
            </CardContent>
          </Card>
        )}
      </div>

      {/* Row 2: Security Hygiene + WordPress Backend Forensics */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Shield className="h-4 w-4 text-indigo-600" />
              Bảo mật, DNS &amp; Crawl Hygiene
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {sec ? (
              <div className="grid grid-cols-2 gap-2.5">
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">DNS www</span>
                  <p className="mt-1 font-semibold">
                    {sec.www_dns?.checked ? (sec.www_dns.resolved ? "Có DNS" : "Lỗi NXDOMAIN") : "Chưa kiểm tra"}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Trang 404 thực tế</span>
                  <p className="mt-1 font-semibold">
                    {sec.probe_404?.checked
                      ? `HTTP ${sec.probe_404.status_code} (${sec.probe_404.size_bytes ?? 0} B)${sec.probe_404.is_bare_minimal ? " · Quá trần" : ""}`
                      : "Chưa kiểm tra"}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Tìm kiếm nội bộ /?s=</span>
                  <p className="mt-1 font-semibold">
                    {sec.probe_search?.checked
                      ? `HTTP ${sec.probe_search.status_code} · ${sec.probe_search.has_noindex ? "Có noindex" : "Thiếu noindex"}`
                      : "Chưa kiểm tra"}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">RSS /feed/</span>
                  <p className="mt-1 font-semibold">
                    {sec.probe_feed?.checked
                      ? `HTTP ${sec.probe_feed.status_code} · ${sec.probe_feed.has_noindex ? "Có noindex" : "Thiếu X-Robots"}`
                      : "Chưa kiểm tra"}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">xmlrpc.php</span>
                  <p className={`mt-1 font-semibold ${sec.probe_xmlrpc?.exposed ? "text-rose-700" : ""}`}>
                    {sec.probe_xmlrpc?.checked ? (sec.probe_xmlrpc.exposed ? "Đang mở (Cần chặn)" : "Đã chặn") : "Chưa kiểm tra"}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Permissions-Policy</span>
                  <p className="mt-1 font-semibold">
                    {sh?.permissions_policy_syntax_error ? "Sai cú pháp W3C" : sh?.permissions_policy ? "Đạt" : "Chưa đặt"}
                  </p>
                </div>
              </div>
            ) : (
              <p className="text-slate-500">Chưa có dữ liệu bảo mật cho lượt này.</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Server className="h-4 w-4 text-indigo-600" />
              Hạ tầng WordPress (REST API chỉ đọc)
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {wp && (wp.status === "AVAILABLE" || (wp.wp_published_count ?? 0) > 0) ? (
              <>
                <div className="grid grid-cols-2 gap-2.5">
                  <div className="rounded-lg bg-slate-50 p-2.5">
                    <span className="text-slate-500">Published vs Sitemap</span>
                    <p className="mt-1 font-semibold">
                      {wp.wp_published_count ?? 0} bài ·{" "}
                      <span className={(wp.published_missing_from_sitemap_count ?? 0) > 0 ? "text-rose-700" : "text-emerald-700"}>
                        {wp.published_missing_from_sitemap_count ?? 0} rớt Sitemap
                      </span>
                    </p>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5">
                    <span className="text-slate-500">Plugins (Active / Inactive)</span>
                    <p className="mt-1 font-semibold">
                      {wp.active_plugins_count ?? 0} active / {wp.inactive_plugins_count ?? 0} inactive
                    </p>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5">
                    <span className="text-slate-500">Page Cache &amp; Redis</span>
                    <p className="mt-1 font-semibold">
                      {wp.site_health?.page_cache?.status ? <Status value={wp.site_health.page_cache.status} /> : "N/A"}{" "}
                      {wp.redis_inactive ? "· Redis tắt" : ""}
                    </p>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5">
                    <span className="text-slate-500">DB / Uploads / WP Root</span>
                    <p className="mt-1 font-semibold">
                      {ds.database_size?.size || "—"} / {ds.uploads_size?.size || "—"} / {ds.wordpress_size?.size || "—"}
                    </p>
                  </div>
                </div>
                {(wp.published_missing_from_sitemap_samples?.length || 0) > 0 && (
                  <details className="rounded-lg border border-rose-200 bg-rose-50/40 p-2.5">
                    <summary className="cursor-pointer font-medium text-rose-800">
                      Xem {wp.published_missing_from_sitemap_samples?.length} bài Published rớt khỏi Sitemap
                    </summary>
                    <div className="mt-2 max-h-40 space-y-1 overflow-auto">
                      {wp.published_missing_from_sitemap_samples?.map((u) => (
                        <button key={u} type="button" onClick={() => onOpenUrl(u)} className="block w-full truncate text-left text-indigo-700 hover:underline">
                          {u}
                        </button>
                      ))}
                    </div>
                  </details>
                )}
              </>
            ) : (
              <p className="text-slate-500">
                Chưa kết nối WordPress REST API trong dự án này (hoặc không phải site WordPress). Kết nối ở mục Dự án để đối chiếu Published vs Sitemap, Site Health và Plugin.
              </p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
