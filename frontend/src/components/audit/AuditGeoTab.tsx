import { useState } from "react";
import { Bot, Code2, ShieldCheck, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { WebsiteAuditArtifact } from "@/types/api";
import { AuditTable } from "./AuditTable";
import { Status } from "./format";

export function AuditGeoTab({
  result,
  onOpenUrl,
}: {
  result?: WebsiteAuditArtifact | null;
  onOpenUrl: (url: string) => void;
}) {
  const [botGroup, setBotGroup] = useState<string>("all");
  const geo = result?.geo;

  if (!result || !geo) {
    return (
      <p className="rounded-xl bg-slate-50 p-8 text-center text-sm text-slate-500">
        Chưa có dữ liệu GEO &amp; Schema. Chạy lượt audit mới để phân tích AI Bot, SSR và thực thể Schema.
      </p>
    );
  }

  const bots = (geo.bot_matrix || []).filter(
    (b) => botGroup === "all" || (b.group || "search") === botGroup
  );
  const ext = geo.extractability;
  const eeat = geo.eeat_signals;
  const ef = result.entity_forensics;
  const schemaRows = result.diagnostics?.schema || [];

  const urlList = (urls: string[]) => (
    <details>
      <summary className="cursor-pointer font-medium text-indigo-700">{urls.length} URL</summary>
      <div className="mt-2 max-h-44 space-y-1 overflow-auto">
        {urls.map((u) => (
          <button
            key={u}
            type="button"
            onClick={() => onOpenUrl(u)}
            className="block w-full truncate text-left text-indigo-700 hover:underline"
          >
            {u}
          </button>
        ))}
      </div>
    </details>
  );

  return (
    <div className="space-y-5">
      {/* Row 1: AI Extractability (SSR) + Entity / Schema / E-E-A-T */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Sparkles className="h-4 w-4 text-indigo-600" />
              Khả năng AI đọc nội dung (HTML SSR)
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {ext ? (
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
                <div className="rounded-lg bg-emerald-50/70 p-2.5">
                  <span className="text-emerald-800">Sẵn sàng HTML (SSR)</span>
                  <p className="mt-1 text-lg font-bold tabular-nums text-emerald-900">
                    {ext.ssr_ready_pct}%
                  </p>
                  <span className="text-[11px] text-emerald-700">
                    {ext.ssr_ready_count}/{ext.indexable_html_count} trang
                  </span>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Phụ thuộc JS</span>
                  <p className="mt-1 text-lg font-bold tabular-nums text-slate-900">
                    {ext.js_shell_count}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Chặn Snippet/AI</span>
                  <p className="mt-1 text-lg font-bold tabular-nums text-amber-700">
                    {ext.snippet_restricted_count}
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Heading chuẩn cấp</span>
                  <p className="mt-1 font-bold tabular-nums text-slate-900">
                    {ext.clean_heading_hierarchy_pct}%
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">Có bảng HTML</span>
                  <p className="mt-1 font-bold tabular-nums text-slate-900">
                    {ext.pages_with_tables} trang
                  </p>
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <span className="text-slate-500">llms.txt</span>
                  <p className="mt-1 font-bold text-slate-900">
                    {ef?.llms_txt_quality?.js_polluted
                      ? "Lẫn mã JS"
                      : ef?.llms_txt_quality?.status || geo.llms_txt?.status || "—"}
                  </p>
                </div>
              </div>
            ) : (
              <p className="text-slate-500">Chưa có dữ liệu đo SSR Extractability.</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <ShieldCheck className="h-4 w-4 text-indigo-600" />
              Thực thể, Schema &amp; Tín hiệu E-E-A-T
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
              <div className={`rounded-lg p-2.5 ${(ef?.misclassified_person_org_count || 0) > 0 ? "bg-rose-50 text-rose-900" : "bg-slate-50"}`}>
                <span className="text-slate-500">Sai #person / Admin</span>
                <p className="mt-1 text-base font-bold tabular-nums">
                  {ef?.misclassified_person_org_count ?? 0} trang
                </p>
              </div>
              <div className={`rounded-lg p-2.5 ${(ef?.duplicate_schema_count || 0) > 0 ? "bg-amber-50 text-amber-900" : "bg-slate-50"}`}>
                <span className="text-slate-500">Trùng block Schema</span>
                <p className="mt-1 text-base font-bold tabular-nums">
                  {ef?.duplicate_schema_count ?? 0} trang
                </p>
              </div>
              <div className={`rounded-lg p-2.5 ${ef?.nap_conflict ? "bg-rose-50 text-rose-900" : "bg-slate-50"}`}>
                <span className="text-slate-500">Hotline NAP</span>
                <p className="mt-1 text-base font-bold">
                  {ef?.nap_conflict ? "Xung đột" : "Nhất quán"}
                </p>
              </div>
              <div className="rounded-lg bg-slate-50 p-2.5">
                <span className="text-slate-500">Phủ sameAs</span>
                <p className="mt-1 font-bold tabular-nums">
                  {ef?.same_as_coverage_pct != null
                    ? `${ef.same_as_coverage_pct}%`
                    : `${eeat?.same_as_profiles.length ?? 0} hồ sơ`}
                </p>
              </div>
              <div className="rounded-lg bg-slate-50 p-2.5">
                <span className="text-slate-500">Tác giả / Kiểm duyệt</span>
                <p className="mt-1 font-bold tabular-nums">
                  {eeat?.pages_with_author ?? 0} / {eeat?.pages_with_reviewer ?? 0}
                </p>
              </div>
              <div className={`rounded-lg p-2.5 ${(ef?.generic_author_pct || 0) >= 60 ? "bg-amber-50 text-amber-900" : "bg-slate-50"}`}>
                <span className="text-slate-500">Tác giả chung / mã NV</span>
                <p className="mt-1 font-bold tabular-nums">
                  {ef?.generic_author_pct != null ? `${ef.generic_author_pct}%` : "—"}
                </p>
              </div>
            </div>
            {(ef?.top_authors?.length || 0) > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-600">
                <span className="font-semibold text-slate-700">Top tác giả:</span>
                {ef?.top_authors?.slice(0, 6).map((a) => (
                  <Badge key={a.name} variant="outline">
                    {a.name} ({a.count})
                  </Badge>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Row 2: 3-Tier AI Bot Matrix (clean — no manual log verification clutter) */}
      <Card>
        <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-2 pb-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-sm">
              <Bot className="h-4 w-4 text-indigo-600" />
              Quyền truy cập Bot Tìm kiếm &amp; AI (Robots.txt)
            </CardTitle>
            <p className="mt-0.5 text-xs text-slate-500">
              Chặn bot <strong>Training</strong> là quyền của chủ site và không bị trừ điểm SEO/GEO.
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {[
              ["all", "Tất cả"],
              ["search", "Search & AI Search"],
              ["user_fetch", "Live Fetch"],
              ["training", "Training"],
            ].map(([id, name]) => (
              <button
                key={id}
                type="button"
                onClick={() => setBotGroup(id)}
                className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                  botGroup === id
                    ? "bg-indigo-600 text-white"
                    : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                }`}
              >
                {name}
              </button>
            ))}
          </div>
        </CardHeader>
        <CardContent>
          <AuditTable
            name="ma-tran-bot-geo"
            search={false}
            rows={bots}
            columns={[
              {
                title: "Bot & Nhóm",
                render: (r) => (
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                      <strong className="text-slate-900">{r.bot}</strong>
                      <Status value={r.group || "search"} />
                    </div>
                    <p className="text-slate-500">{r.purpose}</p>
                  </div>
                ),
                value: (r) => `${r.bot} ${r.purpose}`,
              },
              {
                title: "Cho phép / Chặn",
                render: (r) => (
                  <div className="tabular-nums">
                    <span className="font-semibold text-emerald-700">{r.allowed_urls}</span> /{" "}
                    <span className={r.blocked_urls > 0 ? "font-semibold text-rose-700" : "text-slate-500"}>
                      {r.blocked_urls}
                    </span>
                  </div>
                ),
                value: (r) => [r.allowed_urls, r.blocked_urls],
              },
              {
                title: "URL bị chặn",
                render: (r) => (r.blocked_examples.length ? urlList(r.blocked_examples) : "—"),
                value: (r) => r.blocked_examples,
              },
            ]}
          />
        </CardContent>
      </Card>

      {/* Row 3 (Conditional): Entity Conflicts — only shown if there actually are conflicts */}
      {(geo.entity_conflicts?.length || 0) > 0 && (
        <Card className="border-amber-200">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm text-amber-900">
              Xung đột Thực thể dùng chung @id ({(geo.entity_conflicts || []).length})
            </CardTitle>
          </CardHeader>
          <CardContent>
            <AuditTable
              name="entity-conflicts"
              search={false}
              rows={geo.entity_conflicts || []}
              columns={[
                { title: "Entity @id", render: (r) => <span className="break-all font-mono">{r.entity_id}</span>, value: (r) => r.entity_id },
                { title: "Trường xung đột", render: (r) => <Badge variant="warning">{r.field}</Badge>, value: (r) => r.field },
                {
                  title: "Giá trị khác nhau",
                  render: (r) => (
                    <details>
                      <summary className="cursor-pointer text-indigo-700">Xem ({r.observations.length})</summary>
                      <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap rounded bg-slate-50 p-2 text-[11px]">
                        {JSON.stringify(r.observations, null, 2)}
                      </pre>
                    </details>
                  ),
                  value: (r) => r.observations,
                },
              ]}
            />
          </CardContent>
        </Card>
      )}

      {/* Row 4: Schema JSON-LD per page (moved from Explorer for clean IA) */}
      {schemaRows.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Code2 className="h-4 w-4 text-indigo-600" />
              Danh sách Schema JSON-LD theo trang ({schemaRows.length})
            </CardTitle>
          </CardHeader>
          <CardContent>
            <AuditTable
              name="schema-json-ld"
              rows={schemaRows}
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
                  title: "Loại Schema",
                  render: (r) => (
                    <div>
                      <strong>{r.nodes} node</strong>
                      <p className="text-slate-500">{r.types.join(", ") || "Không có Schema"}</p>
                    </div>
                  ),
                  value: (r) => r.types,
                  sortValue: (r) => r.nodes,
                },
                { title: "Trạng thái", render: (r) => <Status value={r.status} />, value: (r) => r.status },
                {
                  title: "Thiếu / Lỗi @id",
                  render: (r) => {
                    const idIssues = [...r.conflicting_ids, ...r.unresolved_local_ids];
                    const propIssues = (r.missing_properties || []).map((m) => `${m.type}: thiếu ${m.missing.join(", ")}`);
                    const all = [...idIssues, ...propIssues];
                    return all.length ? all.join(" · ") : "—";
                  },
                  value: (r) => [...r.conflicting_ids, ...r.unresolved_local_ids, ...(r.missing_properties || [])],
                },
              ]}
            />
          </CardContent>
        </Card>
      )}
    </div>
  );
}
