import { useEffect, useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowDown,
  ArrowRight,
  Check,
  CheckCircle2,
  ClipboardCopy,
  Copy,
  ExternalLink,
  HelpCircle,
  ListChecks,
  RefreshCw,
  Search,
  Sparkles,
  Target,
  UserCheck,
  Wrench,
  XCircle,
} from "lucide-react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import type {
  ChecklistV2Item,
  ReverifyItemResponse,
  WebsiteAuditArtifact,
} from "@/types/api";

const PRIORITY_BADGE: Record<string, string> = {
  P0: "border-rose-300 bg-rose-100 text-rose-800",
  P1: "border-amber-300 bg-amber-100 text-amber-900",
  P2: "border-sky-200 bg-sky-100 text-sky-800",
  INFO: "border-slate-200 bg-slate-100 text-slate-600",
};

const WORKFLOW_LABELS: Record<string, { text: string; cls: string }> = {
  OPEN: { text: "Chưa sửa", cls: "bg-slate-100 text-slate-700" },
  ACKNOWLEDGED: { text: "Đã tiếp nhận", cls: "bg-sky-100 text-sky-800" },
  IN_PROGRESS: { text: "Đang sửa", cls: "bg-indigo-100 text-indigo-800" },
  FIXED_PENDING_VERIFY: { text: "Đã sửa · Chờ check", cls: "bg-amber-100 text-amber-900" },
  VERIFIED_RESOLVED: { text: "Đã xác nhận ĐẠT", cls: "bg-emerald-100 text-emerald-800" },
  REOPENED: { text: "Vẫn còn lỗi", cls: "bg-rose-100 text-rose-800" },
  ACCEPTED_RISK: { text: "Chấp nhận bỏ qua", cls: "bg-slate-200 text-slate-600" },
};

function statusLabelBadgeClass(label?: string | null): string {
  const s = (label || "").toLowerCase();
  if (s.includes("404") || s.includes("410") || s.includes("5xx") || s.includes("lỗi") || s.includes("chết") || s.includes("chặn") || s.includes("rủi ro") || s.includes("sai")) {
    return "border-rose-200 bg-rose-50 text-rose-700";
  }
  if (s.includes("301") || s.includes("302") || s.includes("3xx") || s.includes("chuyển hướng") || s.includes("kb") || s.includes("lazy") || s.includes("dom") || s.includes("trùng")) {
    return "border-amber-200 bg-amber-50 text-amber-800";
  }
  return "border-indigo-200 bg-indigo-50 text-indigo-700";
}

function isHttpUrl(val: string): boolean {
  return /^https?:\/\//i.test(val.trim());
}

function buildActionBriefMarkdown(item: ChecklistV2Item, domain: string): string {
  const unit = item.unit_label || "URL";
  const lines = [
    `## [${item.priority}] [${item.code}] ${item.title}`,
    `- **Website:** ${domain}`,
    `- **Người phụ trách:** ${item.owner_label}`,
    `- **Nguồn dữ liệu:** ${item.sources.join(", ")}`,
    `- **Phạm vi ảnh hưởng:** ${item.affected_count} ${unit}`,
    "",
    `### 1. Chuyện gì đang xảy ra?`,
    item.what_happened,
    ...(item.sample_detail ? [`- **Chi tiết đo được:** ${item.sample_detail}`] : []),
    "",
    `### 2. Nguyên nhân gốc`,
    item.root_cause,
    "",
    `### 3. Ảnh hưởng thực tế`,
    `- **Google SEO:** ${item.impact_seo}`,
    `- **Người dùng / Chuyển đổi:** ${item.impact_ux}`,
    `- **AI Search / GEO:** ${item.impact_geo}`,
    "",
    `### 4. Hướng dẫn sửa từng bước`,
    ...item.fix_steps.map((s, i) => `${i + 1}. ${s}`),
    "",
    `### 5. Sửa xong phải đạt như thế nào? (Nghiệm thu)`,
    item.acceptance_criteria,
  ];
  if (item.evidence_rows.length > 0) {
    lines.push("", `### 6. Bằng chứng cụ thể cần xử lý (${item.affected_count} ${unit}, hiển thị tối đa 30 dòng)`);
    item.evidence_rows.slice(0, 30).forEach((r) => {
      const extras: string[] = [];
      if (r.status_label) extras.push(r.status_label);
      if (r.final_url) extras.push(`→ ${r.final_url}`);
      if (r.occurrences) extras.push(`lặp ${r.occurrences.toLocaleString("vi-VN")} lượt`);
      if (r.anchors?.length) extras.push(`anchor: "${r.anchors[0]}"`);
      lines.push(`- ${r.url}${extras.length ? ` (${extras.join(" · ")})` : ""}${r.detail ? ` — ${r.detail}` : ""}`);
      if (r.source_pages?.length) {
        lines.push(`  - Xuất hiện trên: ${r.source_pages.slice(0, 3).join(", ")}`);
      }
      if (r.sub_items?.length) {
        r.sub_items.slice(0, 5).forEach((sub) => {
          lines.push(`  - Link lỗi: ${sub.url}${sub.status_label ? ` [${sub.status_label}]` : ""}${sub.anchor ? ` (anchor: "${sub.anchor}")` : ""}${sub.final_url ? ` → ${sub.final_url}` : ""}`);
        });
      }
    });
  } else if (item.affected_urls.length > 0) {
    lines.push("", `### 6. Danh sách URL cần xử lý (hiển thị tối đa 30 URL)`);
    item.affected_urls.slice(0, 30).forEach((u) => lines.push(`- ${u}`));
  }
  return lines.join("\n");
}

export function AuditActionCenterTab({
  projectId,
  runId,
  domain,
  result,
  initialPillar = "",
  initialPriority = "ACTIVE",
  initialSelectedCode = "",
  onOpenUrl,
  onDataUpdated,
}: {
  projectId: string;
  runId: string;
  domain: string;
  result?: WebsiteAuditArtifact | null;
  initialPillar?: string;
  initialPriority?: string;
  initialSelectedCode?: string;
  onOpenUrl: (url: string) => void;
  onDataUpdated: () => void;
}) {
  const [priorityFilter, setPriorityFilter] = useState(initialPriority || "ACTIVE");
  const [ownerFilter, setOwnerFilter] = useState("");
  const [pillarFilter, setPillarFilter] = useState(initialPillar || "");
  const [searchText, setSearchText] = useState("");
  const [selectedCode, setSelectedCode] = useState(initialSelectedCode || "");
  const [copiedCode, setCopiedCode] = useState("");
  const [copiedUrl, setCopiedUrl] = useState("");
  const [reverifyResult, setReverifyResult] = useState<ReverifyItemResponse | null>(null);
  const [urlSearch, setUrlSearch] = useState("");

  useEffect(() => {
    if (initialPillar !== undefined) setPillarFilter(initialPillar);
  }, [initialPillar]);

  useEffect(() => {
    if (initialPriority) setPriorityFilter(initialPriority);
  }, [initialPriority]);

  useEffect(() => {
    if (initialSelectedCode) setSelectedCode(initialSelectedCode);
  }, [initialSelectedCode]);

  const v2 = result?.checklist_v2;
  const allItems = useMemo(() => v2?.items || [], [v2]);
  const pillars = v2?.pillars || [];
  const pillarNameMap = useMemo(
    () => Object.fromEntries(pillars.map((p) => [p.id, p.short_name])),
    [pillars]
  );

  const filteredItems = useMemo(() => {
    const q = searchText.trim().toLocaleLowerCase();
    return allItems.filter((item) => {
      if (priorityFilter === "ACTIVE") {
        if (!["FAIL", "NEEDS_REVIEW"].includes(item.status)) return false;
      } else if (priorityFilter === "PASS") {
        if (item.status !== "PASS") return false;
      } else if (priorityFilter === "INFO") {
        if (item.priority !== "INFO") return false;
      } else if (["P0", "P1", "P2"].includes(priorityFilter)) {
        if (!["FAIL", "NEEDS_REVIEW"].includes(item.status) || item.priority !== priorityFilter) return false;
      }
      if (ownerFilter && item.owner_role !== ownerFilter) return false;
      if (pillarFilter && item.pillar !== pillarFilter) return false;
      if (q) {
        const hay = `${item.code} ${item.title} ${item.what_happened} ${item.owner_label} ${item.affected_urls.slice(0, 10).join(" ")}`.toLocaleLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [allItems, priorityFilter, ownerFilter, pillarFilter, searchText]);

  const selectedItem = useMemo(() => {
    if (!filteredItems.length) return null;
    return filteredItems.find((i) => i.code === selectedCode) || filteredItems[0];
  }, [filteredItems, selectedCode]);

  useEffect(() => {
    setReverifyResult(null);
    setUrlSearch("");
  }, [selectedItem?.code]);

  const reverifyMutation = useMutation({
    mutationFn: (item: ChecklistV2Item) =>
      api.reverifyAuditItem(projectId, runId, {
        code: item.code,
        urls: item.affected_urls.slice(0, 20),
        max_urls: 20,
      }),
    onSuccess: (res) => {
      setReverifyResult(res);
      onDataUpdated();
    },
  });

  const statusMutation = useMutation({
    mutationFn: (payload: { findingIds: string[]; status: "OPEN" | "ACKNOWLEDGED" | "IN_PROGRESS" | "FIXED_PENDING_VERIFY" | "ACCEPTED_RISK" }) =>
      api.bulkUpdateAuditFindings(projectId, runId, {
        finding_ids: payload.findingIds,
        status: payload.status,
      }),
    onSuccess: () => onDataUpdated(),
  });

  async function copyBrief(item: ChecklistV2Item) {
    try {
      await navigator.clipboard.writeText(buildActionBriefMarkdown(item, domain));
      setCopiedCode(item.code);
      setTimeout(() => setCopiedCode(""), 2000);
    } catch {
      // Ignore clipboard failure
    }
  }

  async function copySingleUrl(val: string) {
    try {
      await navigator.clipboard.writeText(val);
      setCopiedUrl(val);
      setTimeout(() => setCopiedUrl(""), 1500);
    } catch {
      // Ignore clipboard failure
    }
  }

  if (!result || !v2) {
    return (
      <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/50 p-10 text-center text-sm text-slate-500">
        Chưa có kết quả quét để hiển thị danh sách việc cần sửa.
      </div>
    );
  }

  const activeTotal = allItems.filter((i) => ["FAIL", "NEEDS_REVIEW"].includes(i.status)).length;
  const p0Total = allItems.filter((i) => ["FAIL", "NEEDS_REVIEW"].includes(i.status) && i.priority === "P0").length;
  const p1Total = allItems.filter((i) => ["FAIL", "NEEDS_REVIEW"].includes(i.status) && i.priority === "P1").length;
  const p2Total = allItems.filter((i) => ["FAIL", "NEEDS_REVIEW"].includes(i.status) && i.priority === "P2").length;
  const passTotal = allItems.filter((i) => i.status === "PASS").length;

  const filteredEvidence = selectedItem
    ? selectedItem.evidence_rows.filter((r) =>
        !urlSearch.trim() ? true : `${r.url} ${r.detail}`.toLocaleLowerCase().includes(urlSearch.trim().toLocaleLowerCase())
      )
    : [];

  return (
    <div className="space-y-4">
      {/* Row 1: Priority Filter Pills + Team Owner Filter */}
      <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-slate-200 bg-white p-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: "ACTIVE", label: `Cần sửa (${activeTotal})` },
            { id: "P0", label: `P0 Nguy cấp (${p0Total})` },
            { id: "P1", label: `P1 Quan trọng (${p1Total})` },
            { id: "P2", label: `P2 Tối ưu (${p2Total})` },
            { id: "PASS", label: `Đạt (${passTotal})` },
            { id: "ALL", label: `Tất cả (${allItems.length})` },
          ].map((pill) => (
            <button
              key={pill.id}
              type="button"
              onClick={() => setPriorityFilter(pill.id)}
              className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                priorityFilter === pill.id
                  ? "bg-slate-900 text-white"
                  : "border border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100"
              }`}
            >
              {pill.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium text-slate-500">Người làm:</span>
          {[
            { id: "", label: "Tất cả" },
            { id: "SEO", label: "SEO" },
            { id: "Content", label: "Content" },
            { id: "Dev", label: "Dev" },
            { id: "IT", label: "IT" },
          ].map((role) => (
            <button
              key={role.id || "all"}
              type="button"
              onClick={() => setOwnerFilter(role.id)}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                ownerFilter === role.id
                  ? "bg-indigo-600 text-white"
                  : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
              }`}
            >
              {role.label}
            </button>
          ))}
        </div>
      </div>

      {/* Row 2: Search + Pillar Dropdown */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[240px] flex-1 max-w-md">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          <Input
            className="pl-8"
            placeholder="Tìm theo mã (D01, C01...), tên lỗi, hoặc URL..."
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
          />
        </div>
        <Select className="w-64" value={pillarFilter} onChange={(e) => setPillarFilter(e.target.value)}>
          <option value="">Tất cả 9 trụ cột</option>
          {pillars.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </Select>
        {(pillarFilter || ownerFilter || searchText || priorityFilter !== "ACTIVE") && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setPriorityFilter("ACTIVE");
              setOwnerFilter("");
              setPillarFilter("");
              setSearchText("");
            }}
          >
            Đặt lại bộ lọc
          </Button>
        )}
      </div>

      {/* Row 3: Master-Detail 2-Column Workspace */}
      {filteredItems.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-12 text-center text-sm text-slate-500">
          Không có hạng mục nào khớp bộ lọc hiện tại.
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-12 items-start">
          {/* LEFT MASTER LIST */}
          <div className="space-y-2 lg:col-span-5 max-h-[78vh] overflow-y-auto pr-1">
            {filteredItems.map((item) => {
              const active = selectedItem?.code === item.code;
              const isPass = item.status === "PASS" || item.workflow_status === "VERIFIED_RESOLVED";
              const isUnchecked = item.status === "NOT_CHECKED";
              const wf = WORKFLOW_LABELS[item.workflow_status] || WORKFLOW_LABELS.OPEN;
              return (
                <button
                  key={item.code}
                  type="button"
                  onClick={() => setSelectedCode(item.code)}
                  className={`w-full rounded-xl border p-3.5 text-left transition ${
                    active
                      ? "border-indigo-500 bg-indigo-50/50 ring-1 ring-indigo-500 shadow-xs"
                      : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/70"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] font-bold text-white">
                        {item.code}
                      </span>
                      {isPass ? (
                        <span className="inline-flex items-center gap-0.5 rounded-md border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-[10px] font-bold text-emerald-700">
                          <CheckCircle2 className="h-3 w-3" /> ĐẠT
                        </span>
                      ) : isUnchecked ? (
                        <span className="rounded-md border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] font-medium text-slate-500">
                          Chưa quét
                        </span>
                      ) : (
                        <span className={`rounded-md border px-1.5 py-0.5 text-[10px] font-bold ${PRIORITY_BADGE[item.priority]}`}>
                          {item.priority}
                        </span>
                      )}
                      <span className="text-[10px] font-medium text-slate-500">
                        {pillarNameMap[item.pillar] || item.pillar}
                      </span>
                    </div>
                    {item.affected_count > 0 && (
                      <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-bold tabular-nums text-slate-800">
                        {item.affected_count} {item.unit_label || "URL"}
                      </span>
                    )}
                  </div>

                  <h4 className="mt-1.5 text-xs font-semibold leading-snug text-slate-900">{item.title}</h4>

                  <div className="mt-2 flex flex-wrap items-center justify-between gap-1.5 text-[10px]">
                    <div className="flex flex-wrap items-center gap-1">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-700">
                        {item.owner_label}
                      </span>
                      {item.sources.slice(0, 3).map((s) => (
                        <span key={s} className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-slate-500">
                          {s}
                        </span>
                      ))}
                    </div>
                    {["FAIL", "NEEDS_REVIEW"].includes(item.status) && (
                      <span className={`rounded-full px-2 py-0.5 font-medium ${wf.cls}`}>{wf.text}</span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>

          {/* RIGHT DETAIL CARD (7-PART HUMAN-READABLE EXPLANATION) */}
          {selectedItem && (
            <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-7 lg:sticky lg:top-4 max-h-[82vh] overflow-y-auto">
              {/* Header */}
              <div className="space-y-2 border-b border-slate-100 pb-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-md bg-slate-900 px-2 py-0.5 font-mono text-xs font-bold text-white">
                      {selectedItem.code}
                    </span>
                    <span className={`rounded-md border px-2 py-0.5 text-xs font-bold ${PRIORITY_BADGE[selectedItem.priority]}`}>
                      {selectedItem.priority}
                    </span>
                    <Badge variant="outline">{pillarNameMap[selectedItem.pillar] || selectedItem.pillar}</Badge>
                    <Badge variant="secondary" className="gap-1">
                      <UserCheck className="h-3 w-3" /> {selectedItem.owner_label}
                    </Badge>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Button size="sm" variant="outline" onClick={() => copyBrief(selectedItem)}>
                      {copiedCode === selectedItem.code ? (
                        <Check className="h-3.5 w-3.5 text-emerald-600" />
                      ) : (
                        <ClipboardCopy className="h-3.5 w-3.5" />
                      )}
                      {copiedCode === selectedItem.code ? "Đã chép Brief" : "Chép giao việc"}
                    </Button>
                    {selectedItem.reverify_mode !== "manual" && (
                      <Button
                        size="sm"
                        disabled={reverifyMutation.isPending}
                        onClick={() => reverifyMutation.mutate(selectedItem)}
                      >
                        <RefreshCw className={`h-3.5 w-3.5 ${reverifyMutation.isPending ? "animate-spin" : ""}`} />
                        {reverifyMutation.isPending ? "Đang kiểm tra..." : "Kiểm tra lại riêng lỗi này"}
                      </Button>
                    )}
                  </div>
                </div>

                <h3 className="text-base font-bold text-slate-900">{selectedItem.title}</h3>
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                  <span>Nguồn đối chiếu:</span>
                  {selectedItem.sources.map((s) => (
                    <span key={s} className="rounded bg-slate-100 px-1.5 py-0.5 font-semibold text-slate-700">
                      {s}
                    </span>
                  ))}
                  {selectedItem.observed_clicks > 0 && (
                    <span className="ml-auto font-semibold text-indigo-700">
                      {selectedItem.observed_clicks.toLocaleString("vi-VN")} clicks GSC · {selectedItem.observed_sessions.toLocaleString("vi-VN")} sessions GA4
                    </span>
                  )}
                </div>
              </div>

              {/* Live Re-verify Feedback Banner */}
              {reverifyResult && (
                <div
                  className={`rounded-xl border p-3.5 text-xs ${
                    reverifyResult.all_passed
                      ? "border-emerald-300 bg-emerald-50 text-emerald-950"
                      : "border-amber-300 bg-amber-50 text-amber-950"
                  }`}
                >
                  <div className="flex items-center gap-2 font-bold">
                    {reverifyResult.all_passed ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                    ) : (
                      <XCircle className="h-4 w-4 text-rose-600" />
                    )}
                    <span>
                      Kết quả kiểm tra lại trực tiếp ({reverifyResult.passed_count}/{reverifyResult.checked_count} URL ĐẠT)
                    </span>
                  </div>
                  <div className="mt-2 max-h-36 space-y-1 overflow-y-auto">
                    {reverifyResult.results.map((r) => (
                      <div key={r.url} className="flex items-start gap-2 text-[11px]">
                        <span className={r.passed ? "font-bold text-emerald-700" : "font-bold text-rose-700"}>
                          {r.passed ? "PASS" : "CÒN LỖI"}
                        </span>
                        <span className="truncate font-mono text-slate-700">{r.url}</span>
                        <span className="text-slate-600">— {r.detail}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* PART 1: WHAT HAPPENED */}
              <section className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-700">
                    <AlertCircle className="h-3.5 w-3.5 text-rose-600" />
                    1. Chuyện gì đang xảy ra?
                  </h4>
                  {selectedItem.evidence_rows.length > 0 && (
                    <a
                      href="#audit-evidence-section"
                      className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-100"
                    >
                      Xem ngay {selectedItem.affected_count} {selectedItem.unit_label || "URL"} cụ thể
                      <ArrowDown className="h-3 w-3" />
                    </a>
                  )}
                </div>
                <p className="mt-1.5 text-xs leading-5 text-slate-800">{selectedItem.what_happened}</p>
                {selectedItem.sample_detail && (
                  <p className="mt-1.5 rounded-lg bg-white px-2.5 py-1.5 text-[11px] leading-5 text-slate-700 border border-slate-200/70 break-words">
                    <strong>Chi tiết mẫu đo được:</strong> {selectedItem.sample_detail}
                  </p>
                )}
              </section>

              {/* PART 2: ROOT CAUSE */}
              <section className="space-y-1">
                <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-700">
                  <HelpCircle className="h-3.5 w-3.5 text-amber-600" />
                  2. Nguyên nhân gốc thường gặp
                </h4>
                <p className="text-xs leading-5 text-slate-700">{selectedItem.root_cause}</p>
              </section>

              {/* PART 3: IMPACT (SEO / UX / GEO) */}
              <section className="space-y-2">
                <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-700">
                  <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
                  3. Ảnh hưởng thực tế như thế nào?
                </h4>
                <div className="grid gap-2 sm:grid-cols-3">
                  <div className="rounded-xl border border-slate-200 bg-white p-3">
                    <p className="text-[11px] font-bold text-indigo-700">Google SEO</p>
                    <p className="mt-1 text-[11px] leading-4 text-slate-600">{selectedItem.impact_seo}</p>
                  </div>
                  <div className="rounded-xl border border-slate-200 bg-white p-3">
                    <p className="text-[11px] font-bold text-amber-700">Khách hàng &amp; Chuyển đổi</p>
                    <p className="mt-1 text-[11px] leading-4 text-slate-600">{selectedItem.impact_ux}</p>
                  </div>
                  <div className="rounded-xl border border-slate-200 bg-white p-3">
                    <p className="text-[11px] font-bold text-emerald-700">Tìm kiếm AI (GEO)</p>
                    <p className="mt-1 text-[11px] leading-4 text-slate-600">{selectedItem.impact_geo}</p>
                  </div>
                </div>
              </section>

              {/* PART 4: STEP-BY-STEP FIX */}
              <section className="space-y-2">
                <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-700">
                  <Wrench className="h-3.5 w-3.5 text-slate-700" />
                  4. Cách sửa từng bước ({selectedItem.owner_label})
                </h4>
                <ol className="space-y-1.5">
                  {selectedItem.fix_steps.map((step, idx) => (
                    <li key={idx} className="flex items-start gap-2.5 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-800">
                      <span className="mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-indigo-600 text-[10px] font-bold text-white">
                        {idx + 1}
                      </span>
                      <span className="leading-5">{step}</span>
                    </li>
                  ))}
                </ol>
              </section>

              {/* PART 5: ACCEPTANCE CRITERIA (SỬA XONG PHẢI ĐẠT NHƯ THẾ NÀO?) */}
              <section className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3.5">
                <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-emerald-900">
                  <Target className="h-3.5 w-3.5 text-emerald-700" />
                  5. Sửa xong phải đạt như thế nào? (Tiêu chuẩn nghiệm thu)
                </h4>
                <p className="mt-1.5 text-xs font-medium leading-5 text-emerald-950">
                  {selectedItem.acceptance_criteria}
                </p>
              </section>

              {/* PART 6: WORKFLOW STATUS BAR */}
              {selectedItem.finding_ids.length > 0 && (
                <section className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50/60 px-3.5 py-2.5">
                  <span className="text-xs font-semibold text-slate-700">Trạng thái xử lý nhóm lỗi này:</span>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {(
                      [
                        ["OPEN", "Chưa sửa"],
                        ["IN_PROGRESS", "Đang sửa"],
                        ["FIXED_PENDING_VERIFY", "Đã sửa (chờ check)"],
                        ["ACCEPTED_RISK", "Bỏ qua"],
                      ] as const
                    ).map(([st, labelText]) => (
                      <button
                        key={st}
                        type="button"
                        disabled={statusMutation.isPending}
                        onClick={() => statusMutation.mutate({ findingIds: selectedItem.finding_ids, status: st })}
                        className={`rounded-lg px-2.5 py-1 text-[11px] font-medium transition ${
                          selectedItem.workflow_status === st
                            ? "bg-indigo-600 text-white"
                            : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-100"
                        }`}
                      >
                        {labelText}
                      </button>
                    ))}
                  </div>
                </section>
              )}

              {/* PART 7: EVIDENCE LIST */}
              {selectedItem.evidence_rows.length > 0 && (
                <section id="audit-evidence-section" className="space-y-2 pt-1 scroll-mt-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-700">
                      <ListChecks className="h-3.5 w-3.5 text-indigo-600" />
                      6. Bằng chứng cụ thể ({selectedItem.affected_count} {selectedItem.unit_label || "URL"})
                    </h4>
                    {selectedItem.evidence_rows.length > 5 && (
                      <Input
                        className="h-7 w-52 text-xs"
                        placeholder="Lọc nhanh URL / chi tiết..."
                        value={urlSearch}
                        onChange={(e) => setUrlSearch(e.target.value)}
                      />
                    )}
                  </div>
                  <div className="max-h-96 overflow-auto rounded-xl border border-slate-200">
                    <table className="w-full text-left text-xs">
                      <thead className="sticky top-0 z-10 bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                        <tr>
                          <th className="px-3 py-2">Đối tượng / URL cần sửa</th>
                          <th className="px-3 py-2">Chi tiết đo được &amp; Vị trí</th>
                          <th className="px-3 py-2 text-right">Trạng thái</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {filteredEvidence.slice(0, 60).map((row, idx) => {
                          const rwf = WORKFLOW_LABELS[row.workflow_status] || WORKFLOW_LABELS.OPEN;
                          const urlIsLink = isHttpUrl(row.url);
                          return (
                            <tr key={`${row.finding_id || row.url}-${idx}`} className="align-top hover:bg-slate-50/80">
                              <td className="max-w-xs px-3 py-2.5 space-y-1">
                                <div className="flex items-start gap-1.5">
                                  {urlIsLink ? (
                                    row.is_external ? (
                                      <a
                                        href={row.url}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="inline-flex items-start gap-1 break-all text-left font-medium text-indigo-700 hover:underline"
                                      >
                                        <span>{row.url}</span>
                                        <ExternalLink className="mt-0.5 h-3 w-3 shrink-0 opacity-60" />
                                      </a>
                                    ) : (
                                      <button
                                        type="button"
                                        onClick={() => onOpenUrl(row.url)}
                                        className="inline-flex items-start gap-1 break-all text-left font-medium text-indigo-700 hover:underline"
                                      >
                                        <span>{row.url}</span>
                                      </button>
                                    )
                                  ) : (
                                    <span className="break-words font-semibold text-slate-900">{row.url}</span>
                                  )}
                                  {urlIsLink && (
                                    <div className="flex shrink-0 items-center gap-0.5">
                                      <button
                                        type="button"
                                        title="Sao chép URL"
                                        onClick={() => copySingleUrl(row.url)}
                                        className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                                      >
                                        {copiedUrl === row.url ? (
                                          <Check className="h-3 w-3 text-emerald-600" />
                                        ) : (
                                          <Copy className="h-3 w-3" />
                                        )}
                                      </button>
                                      {!row.is_external && (
                                        <a
                                          href={row.url}
                                          target="_blank"
                                          rel="noreferrer"
                                          title="Mở URL trong tab mới"
                                          className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                                        >
                                          <ExternalLink className="h-3 w-3" />
                                        </a>
                                      )}
                                    </div>
                                  )}
                                </div>

                                {(row.status_label || row.zone || row.occurrences) && (
                                  <div className="flex flex-wrap items-center gap-1 pt-0.5">
                                    {row.status_label && (
                                      <span className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${statusLabelBadgeClass(row.status_label)}`}>
                                        {row.status_label}
                                      </span>
                                    )}
                                    {row.zone && (
                                      <span className="rounded border border-slate-200 bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-700">
                                        {row.zone}
                                      </span>
                                    )}
                                    {row.occurrences && (
                                      <span className="rounded border border-rose-200 bg-rose-50 px-1.5 py-0.5 text-[10px] font-semibold tabular-nums text-rose-700">
                                        Lặp {row.occurrences.toLocaleString("vi-VN")} lượt
                                      </span>
                                    )}
                                  </div>
                                )}

                                {row.final_url && (
                                  <div className="flex items-start gap-1 rounded bg-amber-50/70 px-2 py-1 text-[10px] text-amber-900">
                                    <ArrowRight className="mt-0.5 h-3 w-3 shrink-0 text-amber-600" />
                                    <span className="break-all">
                                      <strong>Đích hiện tại:</strong> {row.final_url}
                                    </span>
                                  </div>
                                )}
                              </td>

                              <td className="px-3 py-2.5 space-y-1.5 text-[11px] text-slate-600">
                                <p className="leading-4 text-slate-700">{row.detail}</p>

                                {row.anchors && row.anchors.length > 0 && (
                                  <div className="text-[10px] text-slate-600">
                                    <span className="font-semibold text-slate-700">Chữ hiển thị (Anchor): </span>
                                    {row.anchors.map((a, ai) => (
                                      <span key={ai} className="mr-1 inline-block rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-800">
                                        “{a}”
                                      </span>
                                    ))}
                                  </div>
                                )}

                                {row.source_pages && row.source_pages.length > 0 && (
                                  <div className="text-[10px] text-slate-500 space-y-0.5">
                                    <span className="font-semibold text-slate-700">Xuất hiện trên trang mẫu:</span>
                                    <div className="flex flex-wrap gap-1">
                                      {row.source_pages.slice(0, 3).map((sp) => (
                                        <button
                                          key={sp}
                                          type="button"
                                          onClick={() => onOpenUrl(sp)}
                                          className="max-w-[240px] truncate rounded border border-slate-200 bg-white px-1.5 py-0.5 text-left text-indigo-700 hover:bg-indigo-50"
                                          title={sp}
                                        >
                                          {sp.replace(/^https?:\/\/[^/]+/, "") || "/"}
                                        </button>
                                      ))}
                                    </div>
                                  </div>
                                )}

                                {row.sub_items && row.sub_items.length > 0 && (
                                  <div className="space-y-1 rounded-lg border border-slate-200/80 bg-slate-50/70 p-2">
                                    <p className="text-[10px] font-semibold text-slate-700">
                                      Chi tiết các liên kết / mục lỗi bên trong:
                                    </p>
                                    {row.sub_items.slice(0, 6).map((sub, si) => (
                                      <div key={si} className="flex flex-wrap items-center gap-1 text-[10px] break-all">
                                        {sub.status_label && (
                                          <span className={`rounded border px-1 py-0.5 font-semibold ${statusLabelBadgeClass(sub.status_label)}`}>
                                            {sub.status_label}
                                          </span>
                                        )}
                                        <span className="font-mono text-slate-800">{sub.url}</span>
                                        {sub.anchor && <span className="text-slate-500">(“{sub.anchor}”)</span>}
                                        {sub.final_url && sub.final_url !== sub.url && (
                                          <span className="text-amber-700">→ {sub.final_url}</span>
                                        )}
                                      </div>
                                    ))}
                                  </div>
                                )}
                              </td>

                              <td className="px-3 py-2.5 text-right">
                                <span className={`inline-block whitespace-nowrap rounded-full px-2 py-0.5 text-[10px] font-medium ${rwf.cls}`}>
                                  {rwf.text}
                                </span>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
