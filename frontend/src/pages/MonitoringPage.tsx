import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  ChevronDown,
  Database,
  Globe,
  LayoutDashboard,
  ListTodo,
  Pause,
  Play,
  RefreshCw,
  Settings2,
  Square,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { AuditActionCenterTab } from "@/components/audit/AuditActionCenterTab";
import { AuditDashboardTab } from "@/components/audit/AuditDashboardTab";
import { AuditDataExplorerTab } from "@/components/audit/AuditDataExplorerTab";
import { AuditGeoPerformanceTab } from "@/components/audit/AuditGeoPerformanceTab";
import { AuditSettingsDrawer } from "@/components/audit/AuditSettingsDrawer";
import { AuditUrlDrawer } from "@/components/audit/AuditUrlDrawer";
import { dateText } from "@/components/audit/format";
import { ModuleResetDialog } from "@/components/projects/ModuleResetDialog";
import { api } from "@/lib/api";
import type {
  ChecklistV2Item,
  ProjectListItem,
  WebsiteAuditOptions,
  WebsiteAuditRun,
} from "@/types/api";

interface MonitoringPageProps {
  selectedProjectId: string | null;
  projects: ProjectListItem[];
  onSelectProject: (projectId: string) => void;
  onNavigateToJobs: () => void;
  onNavigateToProjects?: () => void;
}

type MainTab = "dashboard" | "actions" | "geo_perf" | "explorer";

const DEFAULT_OPTIONS: WebsiteAuditOptions = {
  max_urls: 5000,
  concurrency: 3,
  request_delay_seconds: 0.25,
  max_query_variants: 20,
  max_depth: 25,
  max_known_urls: 20000,
  seed_urls: [],
  indexation_rules: [],
  with_cwv: false,
  max_cwv_urls: 8,
  collect_connected_sources: true,
  source_window_days: 90,
  source_max_rows: 20000,
  with_inspection: true,
  max_inspection_urls: 10,
  with_render: true,
  max_render_urls: 5,
  with_geo: true,
  site_profile: "custom",
  scan_mode: "standard",
  filter_noise_params: true,
  max_noise_param_samples: 1,
  check_site_foundation: true,
  money_page_patterns: [],
  with_media_audit: true,
  max_media_sample: 100,
  with_asset_waterfall: true,
  max_waterfall_templates: 5,
  with_external_links_audit: true,
  max_external_links_check: 200,
  with_wp_forensics: true,
  with_security_hygiene: true,
};

const PHASE_STEPS = [
  { id: "inventory", label: "1. Đồng bộ GSC/GA4/WP & Sitemap" },
  { id: "crawl", label: "2. Quét URL & Liên kết" },
  { id: "render", label: "3. Render DOM & Ảnh" },
  { id: "inspection", label: "4. Kiểm tra Google Index" },
  { id: "evaluate", label: "5. Chấm 86 hạng mục SEO & GEO" },
] as const;

const isRunBusy = (run?: WebsiteAuditRun) => Boolean(run && ["RUNNING", "QUEUED"].includes(run.status));

export function MonitoringPage({
  selectedProjectId,
  projects,
  onSelectProject,
  onNavigateToProjects,
}: MonitoringPageProps) {
  const qc = useQueryClient();
  const [tab, setTab] = useState<MainTab>("dashboard");
  const [selectedRunId, setSelectedRunId] = useState("");
  const [options, setOptions] = useState<WebsiteAuditOptions>(DEFAULT_OPTIONS);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [moduleResetOpen, setModuleResetOpen] = useState(false);
  const [scanMenuOpen, setScanMenuOpen] = useState(false);
  const [selectedUrl, setSelectedUrl] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  // Action Center deep-link state from Dashboard cards
  const [actionPillar, setActionPillar] = useState("");
  const [actionPriority, setActionPriority] = useState("ACTIVE");
  const [actionSelectedCode, setActionSelectedCode] = useState("");
  const [actionSeed, setActionSeed] = useState(0);

  const menuRef = useRef<HTMLDivElement>(null);
  const projectId = selectedProjectId || "";
  const activeProject = projects.find((p) => p.id === projectId);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setScanMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  useEffect(() => {
    setSelectedRunId("");
    setSelectedUrl("");
    setNotice(null);
    setTab("dashboard");
  }, [projectId]);

  const monQuery = useQuery({
    queryKey: ["monitoring", projectId],
    queryFn: () => api.getMonitoringLatest(projectId),
    enabled: Boolean(projectId),
    refetchInterval: 20000,
  });

  const configQuery = useQuery({
    queryKey: ["audit-config", projectId],
    queryFn: () => api.getAuditConfig(projectId),
    enabled: Boolean(projectId),
  });

  const capQuery = useQuery({
    queryKey: ["audit-capabilities", projectId],
    queryFn: () => api.getAuditCapabilities(projectId),
    enabled: Boolean(projectId),
  });

  const runsQuery = useQuery({
    queryKey: ["website-audits", projectId],
    queryFn: () => api.listWebsiteAudits(projectId),
    enabled: Boolean(projectId),
    refetchInterval: (q) => (q.state.data?.some(isRunBusy) ? 3000 : 15000),
  });

  const runId = selectedRunId || runsQuery.data?.[0]?.run_id || "";

  const detailQuery = useQuery({
    queryKey: ["website-audit", projectId, runId],
    queryFn: () => api.getWebsiteAudit(projectId, runId),
    enabled: Boolean(projectId && runId),
    refetchInterval: (q) => (isRunBusy(q.state.data?.run) ? 2000 : false),
  });

  useEffect(() => {
    if (configQuery.data?.options) {
      setOptions({ ...DEFAULT_OPTIONS, ...configQuery.data.options });
    }
  }, [configQuery.data]);

  const refreshAll = () => {
    ["website-audits", "website-audit", "audit-pages", "monitoring"].forEach((k) =>
      qc.invalidateQueries({ queryKey: [k, projectId] })
    );
    qc.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const run = detailQuery.data?.run;
  const result = detailQuery.data?.artifact;
  const isBusy = runsQuery.data?.some(isRunBusy) || false;

  useEffect(() => {
    if (run?.status === "COMPLETED") refreshAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run?.status]);

  const startAuditMutation = useMutation({
    mutationFn: async (patch?: Partial<WebsiteAuditOptions>) => {
      const merged: WebsiteAuditOptions = { ...options, ...(patch || {}) };
      await api.saveAuditConfig(projectId, merged);
      return api.startWebsiteAudit(projectId, merged);
    },
    onSuccess: (r) => {
      setSelectedRunId(r.run_id);
      setScanMenuOpen(false);
      setTab("dashboard");
      setNotice("Đã khởi chạy Audit Toàn Diện (tự động đồng bộ GSC, GA4, WordPress & Sitemap).");
      refreshAll();
    },
    onError: (e: Error) => setNotice(`Không thể khởi chạy Audit: ${e.message}`),
  });

  const saveConfigMutation = useMutation({
    mutationFn: (next: WebsiteAuditOptions) => api.saveAuditConfig(projectId, next),
    onSuccess: (res) => {
      setOptions({ ...DEFAULT_OPTIONS, ...res.options });
      setSettingsOpen(false);
      setNotice("Đã lưu cấu hình Audit.");
      qc.invalidateQueries({ queryKey: ["audit-config", projectId] });
    },
    onError: (e: Error) => setNotice(`Lỗi lưu cấu hình: ${e.message}`),
  });

  const controlMutation = useMutation({
    mutationFn: (action: "pause" | "cancel" | "resume") => api.controlWebsiteAudit(projectId, runId, action),
    onSuccess: () => {
      setNotice("Đã cập nhật trạng thái lượt chạy.");
      refreshAll();
    },
    onError: (e: Error) => setNotice(e.message),
  });

  const quickJobMutation = useMutation({
    mutationFn: (payload: { url: string; action: "REFRESH" | "MERGE" | "NEW_COMPETITOR_GAP"; keyword?: string }) =>
      api.createJobs({
        project_id: projectId,
        items: [{ action_tag: payload.action, target_url: payload.url, main_keyword: payload.keyword }],
        auto_process: true,
        run_async: true,
      }),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["jobs"] });
      if (res.created_jobs.length > 0) {
        setNotice(`Đã đẩy job "${res.created_jobs[0].job_id}" sang Module 2 (Viết bài).`);
      } else if (res.skipped_duplicates.length > 0) {
        setNotice(`Bỏ qua do trùng 30 ngày: ${res.skipped_duplicates[0].reason}`);
      }
    },
    onError: (e: Error) => setNotice(`Không thể tạo job: ${e.message}`),
  });

  const createChangeLogMutation = useMutation({
    mutationFn: (body: { url: string; action_type: "NEW" | "REFRESH" | "MERGE"; notes?: string }) =>
      api.createChangeLogEntry(projectId, body),
    onSuccess: () => {
      setNotice("Đã ghi mốc Change Log để theo dõi tác động 14/30/60 ngày.");
      refreshAll();
    },
    onError: (e: Error) => setNotice(`Không thể ghi Change Log: ${e.message}`),
  });

  if (!selectedProjectId) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Chọn một dự án để Audit Technical SEO &amp; GEO</CardTitle>
          <CardDescription>
            Kiểm tra toàn diện 86 hạng mục trên 9 trụ cột dựa trên GSC, GA4, WordPress, Sitemap, Crawl &amp; Render — giải thích dễ hiểu từng lỗi và cách sửa.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {projects.map((p) => (
            <Button key={p.id} variant="outline" size="sm" onClick={() => onSelectProject(p.id)}>
              {p.name} ({p.slug})
            </Button>
          ))}
        </CardContent>
      </Card>
    );
  }

  const connectors = capQuery.data?.connectors || [];
  const sources = result?.sources || run?.sources || [];
  const sitemapSource = sources.find((s) => s.name === "sitemap");
  const connectorPills = [
    ...connectors.map((c) => {
      const live = sources.find((s) => s.name === `${c.name}_connected`);
      const ok = live ? live.status === "AVAILABLE" && live.acquisition === "LIVE" : false;
      const configured = c.connection_status === "CONFIGURED";
      return { name: c.name.toUpperCase(), ok, configured };
    }),
    {
      name: "SITEMAP",
      ok: sitemapSource?.status === "AVAILABLE",
      configured: Boolean(sitemapSource && sitemapSource.status !== "MISSING"),
    },
  ];

  const v2Counts = result?.checklist_v2?.summary_counts;
  const urgentCount = (v2Counts?.P0 ?? 0) + (v2Counts?.P1 ?? 0);
  const activePhaseIdx = PHASE_STEPS.findIndex((p) => p.id === run?.phase);

  function jumpToActions(filter: { pillar?: string; priority?: string; code?: string }) {
    setActionPillar(filter.pillar || "");
    setActionPriority(filter.priority || (filter.code ? "ALL" : "ACTIVE"));
    setActionSelectedCode(filter.code || "");
    setActionSeed((s) => s + 1);
    setTab("actions");
  }

  function handleOpenActionItem(item: ChecklistV2Item) {
    jumpToActions({ priority: "ACTIVE", code: item.code });
  }

  return (
    <div className="space-y-5">
      {/* ==================== 1. UNIFIED 1-CLICK HEADER ==================== */}
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Left: Brand & Domain */}
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-bold text-slate-900">
                Audit Technical SEO &amp; GEO
              </h2>
              {activeProject && (
                <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                  <Globe className="h-3 w-3 text-slate-500" />
                  {activeProject.domain}
                </span>
              )}
            </div>
            {/* Live 4-source connection strip */}
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-slate-400">Nguồn dữ liệu:</span>
              {connectorPills.map((b) => (
                <span
                  key={b.name}
                  className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-medium ${
                    b.ok
                      ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                      : b.configured
                        ? "border-amber-200 bg-amber-50 text-amber-800"
                        : "border-slate-200 bg-slate-50 text-slate-400"
                  }`}
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      b.ok ? "bg-emerald-500" : b.configured ? "bg-amber-500" : "bg-slate-300"
                    }`}
                  />
                  {b.name}
                </span>
              ))}
              {onNavigateToProjects && (
                <button
                  type="button"
                  onClick={onNavigateToProjects}
                  className="ml-1 font-medium text-indigo-600 hover:underline"
                >
                  Cấu hình kết nối
                </button>
              )}
            </div>
          </div>

          {/* Right: History + 1-Click Primary Scan + Settings */}
          <div className="flex flex-wrap items-center gap-2">
            {(runsQuery.data?.length || 0) > 0 && (
              <Select
                aria-label="Lịch sử lần quét"
                className="h-9 w-52 text-xs"
                value={runId}
                onChange={(e) => setSelectedRunId(e.target.value)}
              >
                {runsQuery.data?.map((r) => (
                  <option key={r.run_id} value={r.run_id}>
                    {dateText(r.created_at)} · {r.fetched_urls} URL ({r.status === "COMPLETED" ? "Xong" : r.status})
                  </option>
                ))}
              </Select>
            )}

            {/* Split 1-Click Scan Button */}
            <div ref={menuRef} className="relative inline-flex">
              <Button
                size="sm"
                className="rounded-r-none pr-3"
                disabled={isBusy || startAuditMutation.isPending}
                onClick={() =>
                  startAuditMutation.mutate({
                    scan_mode: "standard",
                    max_urls: 5000,
                    with_inspection: true,
                    with_cwv: false,
                    with_geo: true,
                  })
                }
              >
                <RefreshCw className={`h-3.5 w-3.5 ${isBusy || startAuditMutation.isPending ? "animate-spin" : ""}`} />
                {isBusy ? "Đang quét..." : "Quét Audit Toàn Diện"}
              </Button>
              <Button
                size="sm"
                className="rounded-l-none border-l border-indigo-400/40 px-2"
                aria-label="Chọn chế độ quét khác"
                disabled={isBusy || startAuditMutation.isPending}
                onClick={() => setScanMenuOpen((v) => !v)}
              >
                <ChevronDown className="h-3.5 w-3.5" />
              </Button>

              {scanMenuOpen && (
                <div className="absolute right-0 top-full z-40 mt-1.5 w-72 rounded-xl border border-slate-200 bg-white p-1.5 shadow-xl">
                  <button
                    type="button"
                    onClick={() =>
                      startAuditMutation.mutate({
                        scan_mode: "quick",
                        max_urls: 60,
                        with_inspection: false,
                        with_cwv: false,
                        with_geo: true,
                      })
                    }
                    className="w-full rounded-lg p-2.5 text-left hover:bg-slate-50"
                  >
                    <p className="text-xs font-semibold text-slate-900">Quét nhanh (~1–2 phút)</p>
                    <p className="mt-0.5 text-[11px] text-slate-500">Quét 60 URL trọng tâm, nền tảng, ảnh &amp; GEO.</p>
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      startAuditMutation.mutate({
                        scan_mode: "deep",
                        max_urls: 5000,
                        with_inspection: true,
                        with_cwv: true,
                        max_cwv_urls: 8,
                        with_render: true,
                        max_render_urls: 12,
                        with_geo: true,
                      })
                    }
                    className="w-full rounded-lg p-2.5 text-left hover:bg-slate-50"
                  >
                    <p className="text-xs font-semibold text-slate-900">Quét chuyên sâu + PageSpeed (~10–15 phút)</p>
                    <p className="mt-0.5 text-[11px] text-slate-500">Toàn bộ site + mở rộng mẫu Ảnh, Render DOM &amp; CrUX/CWV.</p>
                  </button>
                </div>
              )}
            </div>

            <Button size="sm" variant="outline" onClick={() => setSettingsOpen(true)} title="Cài đặt phạm vi">
              <Settings2 className="h-3.5 w-3.5" />
              Cài đặt
            </Button>
            <Button
              size="sm"
              variant="ghost"
              className="text-slate-500 hover:text-rose-600"
              onClick={() => setModuleResetOpen(true)}
              title="Xóa dữ liệu Module 3"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>

        {/* Live Progress Strip (only when running/paused) */}
        {run && (isRunBusy(run) || run.status === "PAUSED") && (
          <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-3 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2 font-semibold text-indigo-900">
                <RefreshCw className={`h-3.5 w-3.5 ${isRunBusy(run) ? "animate-spin" : ""}`} />
                <span>
                  {run.status === "PAUSED" ? "Đã tạm dừng" : "Đang quét"} · Đã xử lý{" "}
                  <strong>{run.fetched_urls}</strong> / {run.known_urls || "..."} URL
                </span>
              </div>
              <div className="flex items-center gap-1.5">
                {run.status === "PAUSED" ? (
                  <Button size="sm" onClick={() => controlMutation.mutate("resume")}>
                    <Play className="h-3 w-3" /> Tiếp tục
                  </Button>
                ) : (
                  <Button size="sm" variant="outline" onClick={() => controlMutation.mutate("pause")}>
                    <Pause className="h-3 w-3" /> Tạm dừng
                  </Button>
                )}
                <Button size="sm" variant="ghost" className="text-rose-600" onClick={() => controlMutation.mutate("cancel")}>
                  <Square className="h-3 w-3" /> Hủy
                </Button>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-5">
              {PHASE_STEPS.map((st, i) => {
                const done = activePhaseIdx > i;
                const current = activePhaseIdx === i;
                return (
                  <div
                    key={st.id}
                    className={`rounded-lg px-2 py-1 text-[11px] font-medium ${
                      current
                        ? "bg-indigo-600 text-white"
                        : done
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-white/70 text-slate-400"
                    }`}
                  >
                    {st.label}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {notice && (
          <div className="flex items-center justify-between rounded-xl border border-indigo-200 bg-indigo-50/60 px-3.5 py-2 text-xs text-indigo-900">
            <span>{notice}</span>
            <button type="button" onClick={() => setNotice(null)} className="ml-3 text-indigo-600 hover:underline">
              Đóng
            </button>
          </div>
        )}
      </div>

      {/* ==================== 2. CLEAN 4-TAB NAVIGATION ==================== */}
      <div className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-2">
        {(
          [
            { id: "dashboard", label: "1. Bảng điều khiển", icon: LayoutDashboard, badge: null },
            { id: "actions", label: "2. Việc cần sửa", icon: ListTodo, badge: urgentCount > 0 ? urgentCount : null },
            { id: "geo_perf", label: "3. GEO & Hiệu suất GSC×GA4", icon: Bot, badge: null },
            { id: "explorer", label: "4. Dữ liệu thô", icon: Database, badge: null },
          ] as const
        ).map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition ${
                active
                  ? "bg-slate-900 text-white shadow-xs"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{item.label}</span>
              {item.badge !== null && (
                <span
                  className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold tabular-nums ${
                    active ? "bg-rose-500 text-white" : "bg-rose-100 text-rose-700"
                  }`}
                >
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* ==================== 3. ACTIVE TAB WORKSPACE ==================== */}
      {tab === "dashboard" && (
        <AuditDashboardTab
          projectId={projectId}
          runId={runId}
          run={run}
          result={result}
          isBusy={isBusy}
          onOpenActionItem={handleOpenActionItem}
          onFilterActions={(f) => jumpToActions(f)}
          onOpenSettings={() => setSettingsOpen(true)}
          onStartQuickScan={() =>
            startAuditMutation.mutate({
              scan_mode: "standard",
              max_urls: 5000,
              with_inspection: true,
              with_cwv: false,
              with_geo: true,
            })
          }
        />
      )}

      {tab === "actions" && (
        <AuditActionCenterTab
          key={`actions-${runId}-${actionSeed}`}
          projectId={projectId}
          runId={runId}
          domain={activeProject?.domain || ""}
          result={result}
          initialPillar={actionPillar}
          initialPriority={actionPriority}
          initialSelectedCode={actionSelectedCode}
          onOpenUrl={(u) => setSelectedUrl(u)}
          onDataUpdated={refreshAll}
        />
      )}

      {tab === "geo_perf" && (
        <AuditGeoPerformanceTab
          result={result}
          monitoringData={monQuery.data}
          creatingJob={quickJobMutation.isPending}
          onQuickAction={(p) => quickJobMutation.mutate(p)}
          onCreateChangeLog={(b) => createChangeLogMutation.mutate(b)}
          onOpenUrl={(u) => setSelectedUrl(u)}
        />
      )}

      {tab === "explorer" && (
        <AuditDataExplorerTab
          projectId={projectId}
          runId={runId}
          result={result}
          monitoringData={monQuery.data}
          creatingLog={createChangeLogMutation.isPending}
          onCreateChangeLog={(b) => createChangeLogMutation.mutate(b)}
          onQuickAction={(p) => quickJobMutation.mutate(p)}
          onOpenUrl={(u) => setSelectedUrl(u)}
        />
      )}

      {/* ==================== 4. DRAWERS & MODALS ==================== */}
      <AuditUrlDrawer
        projectId={projectId}
        runId={runId}
        url={selectedUrl}
        ruleCatalog={capQuery.data?.rule_catalog}
        onClose={() => setSelectedUrl("")}
        onInspectUrl={(u) => setSelectedUrl(u)}
      />

      <AuditSettingsDrawer
        open={settingsOpen}
        options={options}
        siteProfiles={capQuery.data?.site_profiles || []}
        saving={saveConfigMutation.isPending}
        onClose={() => setSettingsOpen(false)}
        onSave={(next) => saveConfigMutation.mutate(next)}
      />

      {activeProject && (
        <ModuleResetDialog
          open={moduleResetOpen}
          projectId={activeProject.id}
          moduleId="monitoring"
          onClose={() => setModuleResetOpen(false)}
          onResetSuccess={() => {
            setModuleResetOpen(false);
            setSelectedRunId("");
            refreshAll();
          }}
        />
      )}
    </div>
  );
}
