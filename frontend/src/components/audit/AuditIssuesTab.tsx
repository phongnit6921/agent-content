import { useMemo, useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronRight,
  ClipboardCopy,
  Layers,
  List,
  Search,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import type {
  GroupedAuditIssue,
  RuleCatalogEntry,
  WebsiteAuditArtifact,
} from "@/types/api";
import { AuditTable } from "./AuditTable";
import { buildDevBriefMarkdown, getRuleInfo, label, Status } from "./format";

export function AuditIssuesTab({
  domain,
  result,
  ruleCatalog,
  initialPillar = "",
  initialCheckFilter = "",
  onOpenUrl,
}: {
  domain: string;
  result?: WebsiteAuditArtifact | null;
  ruleCatalog?: Record<string, RuleCatalogEntry>;
  initialPillar?: string;
  initialCheckFilter?: string;
  onOpenUrl: (url: string) => void;
}) {
  const [viewMode, setViewMode] = useState<"grouped" | "flat">("grouped");
  const [pillar, setPillar] = useState(initialPillar);
  const [checkFilter, setCheckFilter] = useState(initialCheckFilter);
  const [severity, setSeverity] = useState("");
  const [searchText, setSearchText] = useState("");
  const [expandedKey, setExpandedKey] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const grouped = result?.diagnostics?.grouped_issues || [];
  const allIssues = result?.issues || [];

  const filteredGroups = useMemo(() => {
    const q = searchText.trim().toLocaleLowerCase();
    return grouped.filter((g) => {
      if (pillar && g.pillar !== pillar) return false;
      if (checkFilter && g.check_status !== checkFilter) return false;
      if (severity && g.severity !== severity) return false;
      if (q) {
        const hay = `${g.title} ${g.rule_id} ${g.owner} ${g.sample_detail}`.toLocaleLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [grouped, pillar, checkFilter, severity, searchText]);

  const filteredFlat = useMemo(() => {
    const q = searchText.trim().toLocaleLowerCase();
    return allIssues.filter((i) => {
      const info = getRuleInfo(i.rule_id, ruleCatalog);
      if (pillar && info.pillar !== pillar) return false;
      if (checkFilter && i.check_status !== checkFilter) return false;
      if (severity && i.severity !== severity) return false;
      if (q) {
        const hay = `${i.url} ${info.title} ${i.rule_id || ""} ${i.detail}`.toLocaleLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [allIssues, ruleCatalog, pillar, checkFilter, severity, searchText]);

  const failGroupsCount = grouped.filter((g) => g.check_status === "FAIL").length;
  const reviewGroupsCount = grouped.filter((g) => g.check_status === "NEEDS_REVIEW").length;

  async function copyBrief(group: GroupedAuditIssue) {
    try {
      await navigator.clipboard.writeText(buildDevBriefMarkdown(group, domain));
      setCopiedKey(group.group_key);
      setTimeout(() => setCopiedKey(null), 2000);
    } catch {
      // Ignore clipboard failure
    }
  }

  if (!result) {
    return (
      <p className="rounded-xl bg-slate-50 p-8 text-center text-sm text-slate-500">
        Chưa có kết quả audit để hiển thị danh sách lỗi.
      </p>
    );
  }

  return (
    <div className="space-y-4">
      {/* Top Bar: Status Filter + Grouped/Flat Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: "", text: `Tất cả (${grouped.length} nhóm)` },
            { id: "FAIL", text: `Lỗi cần sửa (${failGroupsCount})` },
            { id: "NEEDS_REVIEW", text: `Cần kiểm tra thêm (${reviewGroupsCount})` },
          ].map((pill) => (
            <button
              key={pill.id}
              type="button"
              onClick={() => setCheckFilter(pill.id)}
              className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition ${
                checkFilter === pill.id
                  ? "bg-indigo-600 text-white"
                  : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
              }`}
            >
              {pill.text}
            </button>
          ))}
        </div>

        <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setViewMode("grouped")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition ${
              viewMode === "grouped" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
            }`}
          >
            <Layers className="h-3.5 w-3.5" />
            Theo nhóm ({filteredGroups.length})
          </button>
          <button
            type="button"
            onClick={() => setViewMode("flat")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition ${
              viewMode === "flat" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
            }`}
          >
            <List className="h-3.5 w-3.5" />
            Từng URL ({filteredFlat.length})
          </button>
        </div>
      </div>

      {/* Filter Row */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[220px] flex-1 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          <Input
            className="pl-8"
            placeholder="Tìm tên lỗi, URL, bộ phận phụ trách…"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
          />
        </div>
        <Select aria-label="Lọc theo trụ cột" className="w-48" value={pillar} onChange={(e) => setPillar(e.target.value)}>
          <option value="">Mọi trụ cột SEO/GEO</option>
          {["crawl_index", "architecture", "onpage", "schema_entity", "performance", "geo_ai"].map((p) => (
            <option key={p} value={p}>
              {label(p)}
            </option>
          ))}
        </Select>
        <Select aria-label="Lọc mức độ" className="w-40" value={severity} onChange={(e) => setSeverity(e.target.value)}>
          <option value="">Mọi mức độ</option>
          {["CRITICAL", "HIGH", "MEDIUM", "LOW"].map((s) => (
            <option key={s} value={s}>
              {label(s)}
            </option>
          ))}
        </Select>
        {(pillar || checkFilter || severity || searchText) && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setPillar("");
              setCheckFilter("");
              setSeverity("");
              setSearchText("");
            }}
          >
            Xóa bộ lọc
          </Button>
        )}
      </div>

      {/* GROUPED VIEW */}
      {viewMode === "grouped" ? (
        filteredGroups.length === 0 ? (
          <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
            Không có nhóm lỗi nào khớp với bộ lọc hiện tại.
          </div>
        ) : (
          <div className="space-y-3">
            {filteredGroups.map((g) => {
              const expanded = expandedKey === g.group_key;
              return (
                <div
                  key={g.group_key}
                  className="overflow-hidden rounded-xl border border-slate-200 bg-white transition hover:border-slate-300"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3 p-4">
                    <button
                      type="button"
                      onClick={() => setExpandedKey(expanded ? null : g.group_key)}
                      className="flex min-w-0 flex-1 items-start gap-2.5 text-left"
                    >
                      {expanded ? (
                        <ChevronDown className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                      ) : (
                        <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                      )}
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Status value={g.severity} />
                          <Badge variant="outline">{label(g.pillar)}</Badge>
                          <h4 className="text-sm font-semibold text-slate-900">{g.title}</h4>
                        </div>
                        <p className="text-xs text-slate-600">{g.impact}</p>
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-500">
                          <span>
                            Ảnh hưởng: <strong className="text-slate-900">{g.affected_count} URL</strong>
                          </span>
                          <span>
                            Phụ trách: <strong className="text-slate-800">{g.owner}</strong>
                          </span>
                          {(g.observed_clicks > 0 || g.observed_sessions > 0) && (
                            <span>
                              GSC/GA4: {g.observed_clicks.toLocaleString("vi-VN")} clicks ·{" "}
                              {g.observed_sessions.toLocaleString("vi-VN")} sessions
                            </span>
                          )}
                        </div>
                      </div>
                    </button>

                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      <Button size="sm" variant="outline" onClick={() => copyBrief(g)}>
                        {copiedKey === g.group_key ? (
                          <Check className="h-3.5 w-3.5 text-emerald-600" />
                        ) : (
                          <ClipboardCopy className="h-3.5 w-3.5" />
                        )}
                        {copiedKey === g.group_key ? "Đã chép Brief" : "Chép Brief Dev"}
                      </Button>
                      <Button
                        size="sm"
                        variant={expanded ? "secondary" : "default"}
                        onClick={() => setExpandedKey(expanded ? null : g.group_key)}
                      >
                        {expanded ? "Thu gọn" : `Xem ${g.affected_count} URL`}
                      </Button>
                    </div>
                  </div>

                  {expanded && (
                    <div className="space-y-4 border-t border-slate-100 bg-slate-50/70 p-4 text-xs">
                      <div className="grid gap-3 md:grid-cols-2">
                        <div className="rounded-lg border border-slate-200 bg-white p-3">
                          <p className="font-semibold text-slate-900">Cách khắc phục</p>
                          <p className="mt-1 leading-5 text-slate-700">{g.fix_steps || g.recommendation}</p>
                        </div>
                        <div className="rounded-lg border border-slate-200 bg-white p-3">
                          <p className="font-semibold text-slate-900">Bằng chứng mẫu</p>
                          <p className="mt-1 leading-5 text-slate-600">{g.sample_detail}</p>
                        </div>
                      </div>

                      <div>
                        <p className="mb-2 font-semibold text-slate-800">
                          URL bị ảnh hưởng ({g.affected_urls.length}/{g.affected_count}):
                        </p>
                        <div className="max-h-60 divide-y divide-slate-100 overflow-y-auto rounded-lg border border-slate-200 bg-white">
                          {g.affected_urls.map((u) => (
                            <div key={u} className="flex items-center justify-between gap-2 px-3 py-2 hover:bg-indigo-50/40">
                              <button
                                type="button"
                                onClick={() => onOpenUrl(u)}
                                className="min-w-0 flex-1 truncate text-left font-medium text-indigo-700 hover:underline"
                              >
                                {u}
                              </button>
                              <Button size="sm" variant="ghost" onClick={() => onOpenUrl(u)}>
                                Chi tiết
                              </Button>
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )
      ) : (
        /* FLAT PER-URL VIEW */
        <AuditTable
          name="danh-sach-loi-theo-url"
          rows={filteredFlat}
          search={false}
          columns={[
            {
              title: "Mức độ",
              render: (r) => <Status value={r.severity} />,
              value: (r) => r.severity,
              sortValue: (r) => ({ CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3 }[r.severity] ?? 9),
            },
            {
              title: "Lỗi & URL",
              render: (r) => {
                const info = getRuleInfo(r.rule_id, ruleCatalog);
                return (
                  <div className="min-w-60 space-y-1">
                    <p className="font-semibold text-slate-900">{info.title}</p>
                    <button
                      type="button"
                      onClick={() => onOpenUrl(r.url)}
                      className="break-all text-left font-medium text-indigo-700 hover:underline"
                    >
                      {r.url}
                    </button>
                  </div>
                );
              },
              value: (r) => `${r.url} ${r.rule_id}`,
              sortValue: (r) => r.url,
            },
            {
              title: "Chi tiết & Khuyến nghị",
              render: (r) => (
                <div className="min-w-64 space-y-1">
                  <p className="text-slate-800">{r.detail}</p>
                  <p className="text-slate-500">{r.recommendation}</p>
                </div>
              ),
              value: (r) => `${r.detail} ${r.recommendation}`,
            },
          ]}
        />
      )}
    </div>
  );
}
