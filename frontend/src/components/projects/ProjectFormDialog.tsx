import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileText,
  Plug,
  RefreshCw,
  RotateCcw,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { MediaLibrarySettings } from "@/components/projects/MediaLibrarySettings";
import { TomecPortalSettings } from "@/components/projects/TomecPortalSettings";
import { ModuleResetDialog } from "@/components/projects/ModuleResetDialog";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input, Select, Textarea } from "@/components/ui/input";
import { api } from "@/lib/api";
import { cn, extractDomainHost, formatBytes } from "@/lib/utils";
import type {
  ConnectorMode,
  ConnectorName,
  GoogleAuthType,
  HealthCheckResult,
  ResetModuleId,
} from "@/types/api";

interface ProjectFormDialogProps {
  open: boolean;
  onClose: () => void;
  editingProjectId: string | null; // null = Create Mode
  onSaved?: (projectId: string) => void;
  onDeleted?: (projectId: string) => void;
}

type SettingsTab = "basic" | "connectors" | "kb" | "images" | "tomec_portal" | "danger";

const splitLines = (text: string) =>
  text
    .split(/\r?\n/)
    .map((s) => s.replace(/^\s*[-•*]\s+/, "").trim())
    .filter(Boolean);

export function ProjectFormDialog({
  open,
  onClose,
  editingProjectId,
  onSaved,
  onDeleted,
}: ProjectFormDialogProps) {
  const qc = useQueryClient();
  const [createdProjectId, setCreatedProjectId] = useState<string | null>(null);
  const activeProjectId = editingProjectId ?? createdProjectId;
  const isEdit = Boolean(activeProjectId);
  const [tab, setTab] = useState<SettingsTab>("basic");
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; msg: string } | null>(null);
  const [saveNotice, setSaveNotice] = useState<{
    section: "basic" | "connectors" | "kb";
    type: "ok" | "err";
    msg: string;
  } | null>(null);

  // Tab 1: Basic + Source Context
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [domain, setDomain] = useState("");
  const [language, setLanguage] = useState("vi");
  const [countryCode, setCountryCode] = useState("VN");
  const [dailyBudget, setDailyBudget] = useState("10");
  const [businessDesc, setBusinessDesc] = useState("");
  const [coreProducts, setCoreProducts] = useState("");
  const [targetAudience, setTargetAudience] = useState("");
  const [negativeScope, setNegativeScope] = useState("");
  const [competitors, setCompetitors] = useState("");

  // Tab 2: Connectors (Credentials)
  const [gscMode, setGscMode] = useState<ConnectorMode>("direct_api");
  const [gscAuthType, setGscAuthType] = useState<GoogleAuthType>("service_account");
  const [gscSiteUrl, setGscSiteUrl] = useState("");
  const [ga4Mode, setGa4Mode] = useState<ConnectorMode>("direct_api");
  const [ga4AuthType, setGa4AuthType] = useState<GoogleAuthType>("service_account");
  const [ga4PropertyId, setGa4PropertyId] = useState("");
  const [wpMode, setWpMode] = useState<ConnectorMode>("direct_api");
  const [wpSiteUrl, setWpSiteUrl] = useState("");
  const [wpUsername, setWpUsername] = useState("");
  const [wpAppPassword, setWpAppPassword] = useState("");
  const [wpSeoPlugin, setWpSeoPlugin] = useState("rankmath");
  const [serpMode, setSerpMode] = useState<ConnectorMode>("direct_api");
  const [serperApiKey, setSerperApiKey] = useState("");
  const [dfsLogin, setDfsLogin] = useState("");
  const [dfsPassword, setDfsPassword] = useState("");
  const [testResults, setTestResults] = useState<Record<string, HealthCheckResult>>({});

  // Tab 3: Brand Voice + KB
  const [toneOfVoice, setToneOfVoice] = useState("");
  const [pronounRules, setPronounRules] = useState("");
  const [forbiddenPhrases, setForbiddenPhrases] = useState("");
  const [defaultCta, setDefaultCta] = useState("");
  const [writingInstructions, setWritingInstructions] = useState("");
  const [minWords, setMinWords] = useState("");
  const [maxWords, setMaxWords] = useState("");
  const [minSources, setMinSources] = useState("0");
  const [referenceSources, setReferenceSources] = useState("");
  const [dragActive, setDragActive] = useState(false);

  // Tab 4: Danger Zone
  const [confirmDomainInput, setConfirmDomainInput] = useState("");
  const [resetDomainInput, setResetDomainInput] = useState("");
  const [resetBackupPath, setResetBackupPath] = useState<string | null>(null);
  const [resettingModuleId, setResettingModuleId] = useState<ResetModuleId | null>(null);

  const detailQuery = useQuery({
    queryKey: ["project-detail", activeProjectId],
    queryFn: () => api.getProject(activeProjectId!),
    enabled: open && Boolean(activeProjectId),
  });

  const sharedOAuthQuery = useQuery({
    queryKey: ["shared-google-oauth-resources"],
    queryFn: () => api.getSharedGoogleOAuthResources(),
    enabled: open && tab === "connectors",
    staleTime: 60_000,
    retry: false,
  });

  useEffect(() => {
    if (!open) {
      setCreatedProjectId(null);
      return;
    }
    setCreatedProjectId(null);
    setTab("basic");
    setFeedback(null);
    setSaveNotice(null);
    setTestResults({});
    setConfirmDomainInput("");
    setResetDomainInput("");
    setResetBackupPath(null);
    setResettingModuleId(null);
    setWpAppPassword("");
    setSerperApiKey("");
    setDfsPassword("");

    if (!editingProjectId) {
      setName("");
      setSlug("");
      setDomain("");
      setLanguage("vi");
      setCountryCode("VN");
      setDailyBudget("10");
      setBusinessDesc("");
      setCoreProducts("");
      setTargetAudience("");
      setNegativeScope("");
      setCompetitors("");

      setGscMode("direct_api");
      setGscAuthType("service_account");
      setGscSiteUrl("");
      setGa4Mode("direct_api");
      setGa4AuthType("service_account");
      setGa4PropertyId("");
      setWpMode("direct_api");
      setWpSiteUrl("");
      setWpUsername("");
      setWpSeoPlugin("rankmath");
      setSerpMode("direct_api");
      setSerperApiKey("");
      setDfsLogin("");
      setDfsPassword("");

      setToneOfVoice("");
      setPronounRules("");
      setForbiddenPhrases("");
      setDefaultCta("");
      setWritingInstructions("");
      setMinWords("");
      setMaxWords("");
      setMinSources("0");
      setReferenceSources("");
    }
  }, [open, editingProjectId]);

  useEffect(() => {
    const d = detailQuery.data;
    if (!d || !isEdit) return;
    setName(d.project.name);
    setSlug(d.project.slug);
    setDomain(d.project.domain);
    setLanguage(d.project.language);
    setCountryCode(d.project.country_code);
    setDailyBudget(String(d.project.daily_budget_usd));
    setBusinessDesc(d.source_context.business_description || "");
    setCoreProducts((d.source_context.core_products_services || []).join("\n"));
    setTargetAudience(d.source_context.target_audience || "");
    setNegativeScope((d.source_context.negative_scope || []).join("\n"));
    setCompetitors((d.source_context.competitor_domains || []).join("\n"));

    setToneOfVoice(d.brand_voice.tone_of_voice || "");
    setPronounRules(d.brand_voice.pronoun_rules || "");
    setForbiddenPhrases((d.brand_voice.forbidden_phrases || []).join("\n"));
    setDefaultCta(d.brand_voice.default_cta_block || "");
    setWritingInstructions(d.brand_voice.writing_instructions || "");
    setMinWords(d.brand_voice.target_word_count_range ? String(d.brand_voice.target_word_count_range[0]) : "");
    setMaxWords(d.brand_voice.target_word_count_range ? String(d.brand_voice.target_word_count_range[1]) : "");
    setMinSources(String(d.brand_voice.min_external_sources || 0));
    setReferenceSources((d.brand_voice.reference_source_urls || []).join("\n"));

    const gsc = d.connectors.find((c) => c.connector_name === "gsc");
    if (gsc) {
      setGscMode(gsc.mode);
      setGscAuthType(
        gsc.config.auth_type === "shared_oauth" ? "shared_oauth" : "service_account"
      );
      setGscSiteUrl(String(gsc.config.site_url || gsc.config.gsc_property || ""));
    }
    const ga4 = d.connectors.find((c) => c.connector_name === "ga4");
    if (ga4) {
      setGa4Mode(ga4.mode);
      setGa4AuthType(
        ga4.config.auth_type === "shared_oauth" ? "shared_oauth" : "service_account"
      );
      setGa4PropertyId(String(ga4.config.property_id || ""));
    }
    const wp = d.connectors.find((c) => c.connector_name === "wordpress");
    if (wp) {
      setWpMode(wp.mode);
      setWpSiteUrl(String(wp.config.site_url || d.project.domain));
      setWpSeoPlugin(String(wp.config.seo_plugin || "rankmath"));
      setWpUsername(String(wp.credentials_masked.username || ""));
    }
    const dfs = d.connectors.find((c) => c.connector_name === "dataforseo");
    if (dfs) {
      setSerpMode(dfs.mode);
      setDfsLogin(String(dfs.credentials_masked.login || ""));
    }
  }, [detailQuery.data, isEdit]);

  const invalidateAll = (projectIdOverride?: string) => {
    const pid = projectIdOverride ?? activeProjectId;
    qc.invalidateQueries({ queryKey: ["projects"] });
    if (pid) {
      qc.invalidateQueries({ queryKey: ["project-detail", pid] });
    }
    qc.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const saveBasicMutation = useMutation({
    mutationFn: async () => {
      if (!isEdit) {
        return api.createProject({
          name: name.trim(),
          slug: slug.trim().toLowerCase(),
          domain: domain.trim(),
          language: language.trim() || "vi",
          country_code: countryCode.trim().toUpperCase() || "VN",
          daily_budget_usd: Number(dailyBudget) || 10,
          business_description: businessDesc.trim(),
          core_products_services: splitLines(coreProducts),
          target_audience: targetAudience.trim(),
          negative_scope: splitLines(negativeScope),
          competitor_domains: splitLines(competitors),
        });
      }
      return api.updateProject(activeProjectId!, {
        name: name.trim(),
        domain: domain.trim(),
        language: language.trim() || "vi",
        country_code: countryCode.trim().toUpperCase() || "VN",
        daily_budget_usd: Number(dailyBudget) || 10,
        source_context: {
          business_name: name.trim(),
          business_description: businessDesc.trim(),
          core_products_services: splitLines(coreProducts),
          target_audience: targetAudience.trim(),
          negative_scope: splitLines(negativeScope),
          competitor_domains: splitLines(competitors),
        },
      });
    },
    onSuccess: (res) => {
      const wasCreate = !isEdit;
      qc.setQueryData(["project-detail", res.project.id], res);
      invalidateAll(res.project.id);
      onSaved?.(res.project.id);
      if (wasCreate) {
        setCreatedProjectId(res.project.id);
        setTab("connectors");
        setSaveNotice(null);
        setFeedback({
          type: "ok",
          msg: `Đã tạo dự án "${res.project.name}"! Các tab Kết nối dịch vụ và Kho tài liệu đã mở khóa — bạn có thể điền tiếp ngay bên dưới.`,
        });
      } else {
        setFeedback(null);
        setSaveNotice({
          section: "basic",
          type: "ok",
          msg: "Đã lưu thông tin dự án.",
        });
      }
    },
    onError: (err: Error) =>
      setSaveNotice({ section: "basic", type: "err", msg: err.message }),
  });

  const persistConnectors = async (targetConnector?: ConnectorName) => {
    const pid = activeProjectId!;
    if (!targetConnector || targetConnector === "gsc") {
      await api.upsertConnector(pid, "gsc", {
        mode: gscMode,
        config: { auth_type: gscAuthType, site_url: gscSiteUrl.trim() },
      });
    }
    if (!targetConnector || targetConnector === "ga4") {
      await api.upsertConnector(pid, "ga4", {
        mode: ga4Mode,
        config: { auth_type: ga4AuthType, property_id: ga4PropertyId.trim() },
      });
    }
    if (!targetConnector || targetConnector === "wordpress") {
      const wpCreds: Record<string, string> = {};
      if (wpUsername.trim() && !wpUsername.includes("***")) {
        wpCreds.username = wpUsername.trim();
      }
      if (wpAppPassword.trim()) {
        wpCreds.app_password = wpAppPassword.trim();
      }
      await api.upsertConnector(pid, "wordpress", {
        mode: wpMode,
        config: { site_url: wpSiteUrl.trim(), seo_plugin: wpSeoPlugin },
        credentials: Object.keys(wpCreds).length ? wpCreds : undefined,
      });
      if (wpCreds.app_password) {
        setWpAppPassword("");
      }
    }
    if (!targetConnector || targetConnector === "dataforseo") {
      const serpCreds: Record<string, string> = {};
      if (serperApiKey.trim()) {
        serpCreds.serper_api_key = serperApiKey.trim();
      }
      if (dfsLogin.trim() && !dfsLogin.includes("***")) {
        serpCreds.login = dfsLogin.trim();
      }
      if (dfsPassword.trim()) {
        serpCreds.password = dfsPassword.trim();
      }
      await api.upsertConnector(pid, "dataforseo", {
        mode: serpMode,
        credentials: Object.keys(serpCreds).length ? serpCreds : undefined,
      });
      if (serpCreds.serper_api_key) {
        setSerperApiKey("");
      }
      if (serpCreds.password) {
        setDfsPassword("");
      }
    }
  };

  const saveConnectorsMutation = useMutation({
    mutationFn: () => persistConnectors(),
    onSuccess: () => {
      invalidateAll();
      setSaveNotice({
        section: "connectors",
        type: "ok",
        msg: "Đã mã hóa và lưu cấu hình kết nối.",
      });
    },
    onError: (err: Error) =>
      setSaveNotice({ section: "connectors", type: "err", msg: err.message }),
  });

  const testConnMutation = useMutation({
    mutationFn: async (connector?: ConnectorName) => {
      // Save on-screen connector values directly before testing so fresh passwords/IDs are used immediately.
      await persistConnectors(connector);
      return api.testConnection(activeProjectId!, connector);
    },
    onSuccess: (res) => {
      invalidateAll();
      setTestResults((prev) => {
        const map: Record<string, HealthCheckResult> = { ...prev };
        res.results.forEach((r) => {
          map[r.component] = r;
        });
        return map;
      });
      setFeedback({
        type: res.all_ok ? "ok" : "err",
        msg: res.all_ok
          ? "Kiểm tra kết nối thành công! Toàn bộ kết nối hoạt động bình thường."
          : "Một số kết nối trả về trạng thái Lỗi — xem chi tiết bên dưới.",
      });
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const saveBrandVoiceMutation = useMutation({
    mutationFn: () =>
      api.updateProject(activeProjectId!, {
        brand_voice: {
          tone_of_voice: toneOfVoice.trim(),
          pronoun_rules: pronounRules.trim(),
          forbidden_phrases: splitLines(forbiddenPhrases),
          default_cta_block: defaultCta.trim(),
          writing_instructions: writingInstructions.trim(),
          target_word_count_range: minWords || maxWords ? [Number(minWords), Number(maxWords)] : null,
          min_external_sources: Number(minSources),
          reference_source_urls: referenceSources.split(/\r?\n/).map(s => s.trim()).filter(Boolean),
        },
      }),
    onSuccess: () => {
      invalidateAll();
      setSaveNotice({
        section: "kb",
        type: "ok",
        msg: "Đã lưu Giọng văn thương hiệu.",
      });
    },
    onError: (err: Error) =>
      setSaveNotice({ section: "kb", type: "err", msg: err.message }),
  });

  const uploadKbMutation = useMutation({
    mutationFn: (file: File) => api.uploadKnowledgeBase(activeProjectId!, file),
    onSuccess: (item) => {
      invalidateAll();
      setFeedback({
        type: "ok",
        msg: `Đã tải tài liệu "${item.filename}" vào knowledge_base/ riêng của dự án.`,
      });
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const deleteKbMutation = useMutation({
    mutationFn: (filename: string) => api.deleteKnowledgeBase(activeProjectId!, filename),
    onSuccess: () => {
      invalidateAll();
      setFeedback({ type: "ok", msg: "Đã xóa tài liệu khỏi Kho tài liệu." });
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const uploadCredMutation = useMutation({
    mutationFn: async ({ conn, file }: { conn: "gsc" | "ga4" | "dataforseo"; file: File }) => {
      // Persist unsaved form fields (e.g. GA4 Property ID, GSC Site URL) before uploading,
      // otherwise invalidating project-detail overwrites unsaved inputs with stale DB values.
      await persistConnectors(conn);
      return api.uploadConnectorCredentials(activeProjectId!, conn, file);
    },
    onSuccess: (res) => {
      invalidateAll();
      setFeedback({
        type: "ok",
        msg: `Đã lưu file Service Account / CSV cho ${res.connector_name.toUpperCase()}.`,
      });
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const resetPreviewQuery = useQuery({
    queryKey: ["project-reset-preview", activeProjectId],
    queryFn: () => api.previewProjectReset(activeProjectId!),
    enabled: open && tab === "danger" && Boolean(activeProjectId),
    refetchInterval: 5_000,
  });

  const moduleResetOverviewQuery = useQuery({
    queryKey: ["project-module-reset-overview", activeProjectId],
    queryFn: () => api.previewModuleResets(activeProjectId!),
    enabled: open && tab === "danger" && Boolean(activeProjectId),
    refetchInterval: 5_000,
  });

  const resetMutation = useMutation({
    mutationFn: () => api.resetProjectData(activeProjectId!, resetDomainInput.trim()),
    onSuccess: async (res) => {
      setResetDomainInput("");
      setResetBackupPath(res.backup_path);
      setFeedback({ type: "ok", msg: res.message });
      await qc.cancelQueries();
      await qc.invalidateQueries();
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const deleteProjectMutation = useMutation({
    mutationFn: (hard: boolean) =>
      api.deleteProject(activeProjectId!, {
        hard,
        confirmDomain: hard ? confirmDomainInput.trim() : undefined,
      }),
    onSuccess: (res) => {
      invalidateAll();
      onDeleted?.(res.project_id);
      onClose();
    },
    onError: (err: Error) => setFeedback({ type: "err", msg: err.message }),
  });

  const expectedHost = extractDomainHost(detailQuery.data?.project.domain || domain);

  const renderConnStatus = (nameKey: string) => {
    const r = testResults[nameKey];
    if (!r) return null;
    const isErr = r.status === "ERROR";
    return (
      <div
        className={cn(
          "mt-2 flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs",
          isErr
            ? "border-rose-200 bg-rose-50 text-rose-700"
            : "border-emerald-200 bg-emerald-50 text-emerald-700"
        )}
      >
        {isErr ? <XCircle className="h-4 w-4 shrink-0" /> : <CheckCircle2 className="h-4 w-4 shrink-0" />}
        <span className="font-semibold">{r.status}</span>
        <span className="truncate">{r.detail}</span>
      </div>
    );
  };

  const renderSaveNotice = (section: "basic" | "connectors" | "kb") => {
    if (!saveNotice || saveNotice.section !== section) return null;
    const isOk = saveNotice.type === "ok";
    return (
      <span
        role="status"
        className={cn(
          "inline-flex items-center gap-1.5 text-xs font-medium",
          isOk ? "text-emerald-700" : "text-rose-600"
        )}
      >
        {isOk ? (
          <CheckCircle2 className="h-4 w-4 shrink-0" />
        ) : (
          <XCircle className="h-4 w-4 shrink-0" />
        )}
        <span>{saveNotice.msg}</span>
      </span>
    );
  };

  return (
    <Dialog
      open={open}
      onClose={() => { if (!resetMutation.isPending) onClose(); }}
      title={isEdit ? `Cài đặt dự án: ${detailQuery.data?.project.name || "..."}` : "Thêm dự án website mới"}
      description="Mỗi dự án có thư mục data/projects/{mã đường dẫn}/, Thông tin đăng nhập mã hóa và Kho tài liệu hoàn toàn tách biệt."
      maxWidthClass="max-w-3xl"
    >
      {/* 4 Tabs Navigation */}
      <div className="mb-5 flex flex-wrap gap-1.5 border-b border-slate-200 pb-3">
        {(
          [
            { id: "basic", label: "1. Thông tin cơ bản", disabled: false },
            { id: "connectors", label: "2. Kết nối dịch vụ", disabled: !isEdit },
            { id: "kb", label: "3. Tài liệu & Giọng văn", disabled: !isEdit },
            { id: "images", label: "4. Kho ảnh", disabled: !isEdit },
            { id: "tomec_portal", label: "5. Portal Duyệt bài", disabled: !isEdit },
            { id: "danger", label: "6. Đặt lại / Lưu trữ / Xóa", disabled: !isEdit },
          ] as { id: SettingsTab; label: string; disabled: boolean }[]
        ).map((t) => (
          <button
            key={t.id}
            type="button"
            disabled={t.disabled || resetMutation.isPending}
            title={
              t.disabled
                ? "Hãy bấm 'Tạo dự án & tiếp tục' ở thẻ 1 để tạo dự án trước khi mở bước này"
                : undefined
            }
            onClick={() => {
              setTab(t.id);
              setFeedback(null);
              setSaveNotice(null);
            }}
            className={cn(
              "rounded-lg px-3 py-1.5 text-xs font-medium transition",
              tab === t.id
                ? "bg-slate-900 text-white"
                : "text-slate-600 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40"
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "images" && activeProjectId && <MediaLibrarySettings key={activeProjectId} projectId={activeProjectId} />}
      {tab === "tomec_portal" && activeProjectId && <TomecPortalSettings key={activeProjectId} projectId={activeProjectId} />}

      {!isEdit && (
        <div className="mb-4 rounded-lg border border-blue-200 bg-blue-50/70 px-3 py-2 text-xs text-blue-800">
          Điền xong <strong>1. Thông tin cơ bản</strong> rồi bấm{" "}
          <strong>Tạo dự án &amp; tiếp tục →</strong> để tự động mở khóa{" "}
          <strong>2. Kết nối dịch vụ</strong> và <strong>3. Tài liệu &amp; Giọng văn</strong>.
        </div>
      )}

      {feedback && (
        <div
          className={cn(
            "mb-4 rounded-lg border px-3 py-2 text-xs",
            feedback.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-700"
          )}
        >
          {feedback.msg}
        </div>
      )}

      {/* TAB 1: BASIC & SOURCE CONTEXT */}
      {tab === "basic" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Tên dự án *</label>
              <Input
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  if (!isEdit && !slug) {
                    const auto = e.target.value
                      .toLowerCase()
                      .normalize("NFD")
                      .replace(/[\u0300-\u036f]/g, "")
                      .replace(/[^a-z0-9]+/g, "-")
                      .replace(/^-|-$/g, "");
                    if (auto.length >= 2) setSlug(auto);
                  }
                }}
                placeholder="VD: Thương hiệu ABC"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Mã đường dẫn định danh (tạo thư mục cô lập) *
              </label>
              <Input
                value={slug}
                disabled={isEdit}
                onChange={(e) => setSlug(e.target.value)}
                placeholder="vd: my-website"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Tên miền chính *</label>
              <Input
                value={domain}
                onChange={(e) => setDomain(e.target.value)}
                placeholder="https://example.com"
              />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Ngôn ngữ</label>
                <Input value={language} onChange={(e) => setLanguage(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Thị trường</label>
                <Input value={countryCode} onChange={(e) => setCountryCode(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Ngân sách/ngày ($)</label>
                <Input
                  type="number"
                  step="0.5"
                  min="1"
                  value={dailyBudget}
                  onChange={(e) => setDailyBudget(e.target.value)}
                />
              </div>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Mô tả kinh doanh</label>
            <Textarea
              value={businessDesc}
              onChange={(e) => setBusinessDesc(e.target.value)}
              placeholder="Mô tả ngắn gọn lĩnh vực hoạt động, Điểm khác biệt và giá trị cốt lõi..."
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Sản phẩm / Dịch vụ chủ lực (mỗi dòng 1 mục)
              </label>
              <Textarea
                value={coreProducts}
                onChange={(e) => setCoreProducts(e.target.value)}
                placeholder="Sản phẩm / Dịch vụ A&#10;Sản phẩm / Dịch vụ B"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Từ khóa / Chủ đề loại trừ (mỗi dòng 1 cụm từ ngắn)
              </label>
              <Textarea
                value={negativeScope}
                onChange={(e) => setNegativeScope(e.target.value)}
                placeholder="fpt polytechnic&#10;y dược&#10;sư phạm"
              />
              <p className="mt-1 text-[11px] text-slate-500">
                Dùng để lọc từ khóa ở Chặng 3. Chỉ nhập cụm từ ngắn (không viết câu dài); quy tắc biên tập dài hãy điền ở Kho tri thức → Quy tắc viết bài.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Đối tượng khách hàng mục tiêu
              </label>
              <Input
                value={targetAudience}
                onChange={(e) => setTargetAudience(e.target.value)}
                placeholder="Doanh nghiệp vừa và nhỏ, gia đình trẻ..."
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Danh sách đối thủ (mỗi dòng 1 tên miền)
              </label>
              <Textarea
                value={competitors}
                onChange={(e) => setCompetitors(e.target.value)}
                placeholder="https://competitor1.com&#10;https://competitor2.com"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-3 pt-2">
            {renderSaveNotice("basic")}
            <Button variant="outline" onClick={onClose}>
              Đóng
            </Button>
            <Button
              onClick={() => {
                setSaveNotice(null);
                saveBasicMutation.mutate();
              }}
              disabled={saveBasicMutation.isPending}
            >
              {saveBasicMutation.isPending
                ? "Đang lưu..."
                : isEdit
                ? "Lưu thông tin dự án"
                : "Tạo dự án & tiếp tục →"}
            </Button>
          </div>
        </div>
      )}

      {/* TAB 2: CONNECTORS & CREDENTIALS */}
      {tab === "connectors" && isEdit && (
        <div className="space-y-4">
          <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
            <div>
              <p className="text-xs font-semibold text-slate-900">
                Kiểm tra toàn bộ 6 kết nối dịch vụ của dự án
              </p>
              <p className="text-[11px] text-slate-500">
                Thông tin đăng nhập được mã hóa và luôn được che bằng dấu sao (****).
              </p>
            </div>
            <Button
              size="sm"
              variant="outline"
              onClick={() => testConnMutation.mutate(undefined)}
              disabled={testConnMutation.isPending}
            >
              <Plug className="h-3.5 w-3.5" />
              Kiểm tra tất cả
            </Button>
          </div>

          {/* Shared Google OAuth Banner (synced with Quota Monitor / ga4-gsc-mcp) */}
          {(() => {
            const oauth = sharedOAuthQuery.data;
            const st = oauth?.status;
            const hostHint = extractDomainHost(domain || detailQuery.data?.project.domain || "");
            const secsLeft = st?.refresh_token_expires_in_sec ?? null;
            const expiryText =
              secsLeft !== null && secsLeft > 0
                ? secsLeft >= 86400
                  ? `còn ~${Math.floor(secsLeft / 86400)} ngày`
                  : `còn ~${Math.max(1, Math.floor(secsLeft / 3600))} giờ`
                : null;

            const applySharedOAuthToBoth = () => {
              setGscMode("direct_api");
              setGscAuthType("shared_oauth");
              setGa4Mode("direct_api");
              setGa4AuthType("shared_oauth");
              if (oauth && hostHint) {
                if (!gscSiteUrl.trim()) {
                  const matchedSite = oauth.gsc_sites.find((s) =>
                    s.site_url.toLowerCase().includes(hostHint)
                  );
                  if (matchedSite) setGscSiteUrl(matchedSite.site_url);
                }
                if (!ga4PropertyId.trim()) {
                  const matchedProp = oauth.ga4_properties.find(
                    (p) =>
                      p.display_name.toLowerCase().includes(hostHint) ||
                      p.account_name.toLowerCase().includes(hostHint)
                  );
                  if (matchedProp) setGa4PropertyId(matchedProp.property_id);
                }
              }
            };

            return (
              <div className="rounded-xl border border-indigo-200 bg-indigo-50/60 p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-xs font-semibold text-indigo-950">
                        Đồng bộ Google OAuth dùng chung (Quota Monitor / GA4-GSC)
                      </p>
                      {sharedOAuthQuery.isLoading ? (
                        <Badge variant="info">Đang kiểm tra...</Badge>
                      ) : st?.state === "ok" ? (
                        <Badge variant="success">
                          {st.label}
                          {expiryText ? ` · ${expiryText}` : ""}
                        </Badge>
                      ) : st?.state === "warn" ? (
                        <Badge variant="warning">
                          {st.label}
                          {expiryText ? ` · ${expiryText}` : ""}
                        </Badge>
                      ) : (
                        <Badge variant="destructive">{st?.label || "Chưa kết nối"}</Badge>
                      )}
                    </div>
                    <p className="text-[11px] text-indigo-900/80">
                      {st?.ready
                        ? `Dùng chung tài khoản Google đã đăng nhập (${oauth?.gsc_sites.length ?? 0} site GSC · ${oauth?.ga4_properties.length ?? 0} thuộc tính GA4) — không cần tệp JSON tài khoản dịch vụ.`
                        : st?.error ||
                          "Kết nối OAuth trên quota.truongdx.id.vn để chọn nhanh website GSC & GA4 cho dự án."}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {st?.ready && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={applySharedOAuthToBoth}
                      >
                        Dùng OAuth chung cho GSC & GA4
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => sharedOAuthQuery.refetch()}
                      disabled={sharedOAuthQuery.isFetching}
                    >
                      <RefreshCw
                        className={cn(
                          "h-3.5 w-3.5",
                          sharedOAuthQuery.isFetching && "animate-spin"
                        )}
                      />
                      Tải lại
                    </Button>
                    <a
                      href={st?.reauth_url || "https://quota.truongdx.id.vn/"}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-indigo-200 bg-white px-2.5 text-xs font-medium text-indigo-700 hover:bg-indigo-50"
                      title="Mở trang xác thực lại Google OAuth (đồng bộ với quota.truongdx.id.vn)"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                      Kết nối lại
                    </a>
                  </div>
                </div>
              </div>
            );
          })()}

          {/* GSC */}
          <div className="rounded-xl border border-slate-200 p-4">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <p className="text-sm font-semibold text-slate-900">Google Search Console — hiệu quả tìm kiếm</p>
                {gscAuthType === "shared_oauth" && gscMode === "direct_api" && (
                  <Badge variant="success">OAuth dùng chung</Badge>
                )}
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() => testConnMutation.mutate("gsc")}
                disabled={testConnMutation.isPending}
              >
                Kiểm tra kết nối
              </Button>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs text-slate-600">Chế độ</label>
                <Select
                  value={gscMode}
                  onChange={(e) => setGscMode(e.target.value as ConnectorMode)}
                >
                  <option value="direct_api">Kết nối trực tiếp</option>
                  <option value="mcp">Qua công cụ trung gian</option>
                </Select>
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs text-slate-600">Phương thức xác thực</label>
                <Select
                  value={gscAuthType}
                  onChange={(e) => setGscAuthType(e.target.value as GoogleAuthType)}
                  disabled={gscMode !== "direct_api"}
                >
                  <option value="service_account">Tệp JSON tài khoản dịch vụ (Service Account)</option>
                  <option value="shared_oauth">OAuth dùng chung (Quota Monitor — không cần file JSON)</option>
                </Select>
              </div>
            </div>

            {gscAuthType === "shared_oauth" && gscMode === "direct_api" && (
              <div className="mt-3">
                <label className="mb-1 block text-xs text-slate-600">
                  Chọn website từ tài khoản Google Search Console đã đồng bộ
                </label>
                <Select
                  value={
                    sharedOAuthQuery.data?.gsc_sites.some((s) => s.site_url === gscSiteUrl)
                      ? gscSiteUrl
                      : ""
                  }
                  onChange={(e) => {
                    if (e.target.value) setGscSiteUrl(e.target.value);
                  }}
                >
                  <option value="">
                    {sharedOAuthQuery.isLoading
                      ? "-- Đang tải danh sách Search Console... --"
                      : sharedOAuthQuery.data?.gsc_sites.length
                        ? `-- Chọn 1 trong ${sharedOAuthQuery.data.gsc_sites.length} website GSC --`
                        : "-- Chưa tải được danh sách GSC (nhập tay bên dưới hoặc bấm Tải lại) --"}
                  </option>
                  {(sharedOAuthQuery.data?.gsc_sites || []).map((site) => (
                    <option key={site.site_url} value={site.site_url}>
                      {site.site_url} ({site.permission_level || "viewer"})
                    </option>
                  ))}
                </Select>
                {sharedOAuthQuery.data?.gsc_error && (
                  <p className="mt-1 text-[11px] text-rose-600">
                    {sharedOAuthQuery.data.gsc_error}
                  </p>
                )}
              </div>
            )}

            <div className="mt-3">
              <label className="mb-1 block text-xs text-slate-600">
                Địa chỉ website đã xác minh trên Google Search Console
              </label>
              <Input
                value={gscSiteUrl}
                onChange={(e) => setGscSiteUrl(e.target.value)}
                placeholder="https://example.com/ hoặc sc-domain:example.com"
              />
            </div>

            <div className="mt-3 flex flex-wrap items-center gap-3 text-xs">
              {gscAuthType === "service_account" ? (
                <>
                  <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-100">
                    <Upload className="h-3.5 w-3.5" />
                    Tải lên Tệp JSON tài khoản dịch vụ / Tệp CSV dự phòng
                    <input
                      type="file"
                      accept=".json,.csv"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) uploadCredMutation.mutate({ conn: "gsc", file: f });
                        e.target.value = "";
                      }}
                    />
                  </label>
                  {detailQuery.data?.connectors.find((c) => c.connector_name === "gsc")
                    ?.credentials_masked.credentials_path && (
                    <Badge variant="success">
                      Khóa tài khoản dịch vụ:{" "}
                      {
                        detailQuery.data.connectors.find((c) => c.connector_name === "gsc")
                          ?.credentials_masked.credentials_path
                      }
                    </Badge>
                  )}
                </>
              ) : (
                <Badge variant="info">
                  Không cần tải tệp JSON — tự dùng OAuth token đồng bộ từ Quota Monitor
                </Badge>
              )}
              {Boolean(
                detailQuery.data?.connectors.find((c) => c.connector_name === "gsc")?.config
                  .csv_fallback_path
              ) && <Badge variant="info">Tệp CSV dự phòng đã tải lên</Badge>}
            </div>
            {renderConnStatus("gsc")}
          </div>

          {/* GA4 */}
          <div className="rounded-xl border border-slate-200 p-4">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <p className="text-sm font-semibold text-slate-900">Google Analytics 4 — truy cập website</p>
                {ga4AuthType === "shared_oauth" && ga4Mode === "direct_api" && (
                  <Badge variant="success">OAuth dùng chung</Badge>
                )}
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() => testConnMutation.mutate("ga4")}
                disabled={testConnMutation.isPending}
              >
                Kiểm tra kết nối
              </Button>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs text-slate-600">Chế độ</label>
                <Select
                  value={ga4Mode}
                  onChange={(e) => setGa4Mode(e.target.value as ConnectorMode)}
                >
                  <option value="direct_api">Kết nối trực tiếp</option>
                  <option value="mcp">Qua công cụ trung gian</option>
                </Select>
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs text-slate-600">Phương thức xác thực</label>
                <Select
                  value={ga4AuthType}
                  onChange={(e) => setGa4AuthType(e.target.value as GoogleAuthType)}
                  disabled={ga4Mode !== "direct_api"}
                >
                  <option value="service_account">Tệp JSON tài khoản dịch vụ (Service Account)</option>
                  <option value="shared_oauth">OAuth dùng chung (Quota Monitor — không cần file JSON)</option>
                </Select>
              </div>
            </div>

            {ga4AuthType === "shared_oauth" && ga4Mode === "direct_api" && (
              <div className="mt-3">
                <label className="mb-1 block text-xs text-slate-600">
                  Chọn thuộc tính Google Analytics 4 đã đồng bộ
                </label>
                <Select
                  value={
                    sharedOAuthQuery.data?.ga4_properties.some(
                      (p) => p.property_id === ga4PropertyId
                    )
                      ? ga4PropertyId
                      : ""
                  }
                  onChange={(e) => {
                    if (e.target.value) setGa4PropertyId(e.target.value);
                  }}
                >
                  <option value="">
                    {sharedOAuthQuery.isLoading
                      ? "-- Đang tải danh sách GA4... --"
                      : sharedOAuthQuery.data?.ga4_properties.length
                        ? `-- Chọn 1 trong ${sharedOAuthQuery.data.ga4_properties.length} thuộc tính GA4 --`
                        : "-- Chưa tải được danh sách GA4 (nhập Property ID bên dưới hoặc bấm Tải lại) --"}
                  </option>
                  {(sharedOAuthQuery.data?.ga4_properties || []).map((prop) => (
                    <option key={prop.property_id} value={prop.property_id}>
                      {prop.account_name ? `[${prop.account_name}] ` : ""}
                      {prop.display_name} ({prop.property_id})
                    </option>
                  ))}
                </Select>
                {sharedOAuthQuery.data?.ga4_error && (
                  <p className="mt-1 text-[11px] text-rose-600">
                    {sharedOAuthQuery.data.ga4_error}
                  </p>
                )}
              </div>
            )}

            <div className="mt-3">
              <label className="mb-1 block text-xs text-slate-600">
                Mã thuộc tính Google Analytics 4 (Property ID)
              </label>
              <Input
                value={ga4PropertyId}
                onChange={(e) => setGa4PropertyId(e.target.value)}
                placeholder="VD: 354537968"
              />
            </div>

            <div className="mt-3 flex flex-wrap items-center gap-3 text-xs">
              {ga4AuthType === "service_account" ? (
                <>
                  <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-100">
                    <Upload className="h-3.5 w-3.5" />
                    Tải lên Tệp JSON tài khoản dịch vụ / Tệp CSV dự phòng
                    <input
                      type="file"
                      accept=".json,.csv"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) uploadCredMutation.mutate({ conn: "ga4", file: f });
                        e.target.value = "";
                      }}
                    />
                  </label>
                  {detailQuery.data?.connectors.find((c) => c.connector_name === "ga4")
                    ?.credentials_masked.credentials_path && (
                    <Badge variant="success">
                      Khóa tài khoản dịch vụ:{" "}
                      {
                        detailQuery.data.connectors.find((c) => c.connector_name === "ga4")
                          ?.credentials_masked.credentials_path
                      }
                    </Badge>
                  )}
                </>
              ) : (
                <Badge variant="info">
                  Không cần tải tệp JSON — tự dùng OAuth token đồng bộ từ Quota Monitor
                </Badge>
              )}
              {Boolean(
                detailQuery.data?.connectors.find((c) => c.connector_name === "ga4")?.config
                  .csv_fallback_path
              ) && <Badge variant="info">Tệp CSV dự phòng đã tải lên</Badge>}
            </div>
            {renderConnStatus("ga4")}
          </div>

          {/* WordPress */}
          <div className="rounded-xl border border-slate-200 p-4">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <p className="text-sm font-semibold text-slate-900">WordPress</p>
                <Badge variant="info">Chỉ lưu bản nháp</Badge>
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() => testConnMutation.mutate("wordpress")}
                disabled={testConnMutation.isPending}
              >
                Kiểm tra kết nối
              </Button>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs text-slate-600">Chế độ</label>
                <Select
                  value={wpMode}
                  onChange={(e) => setWpMode(e.target.value as ConnectorMode)}
                >
                  <option value="direct_api">Kết nối trực tiếp</option>
                  <option value="mcp">Qua công cụ trung gian</option>
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-600">Tiện ích tối ưu tìm kiếm</label>
                <Select value={wpSeoPlugin} onChange={(e) => setWpSeoPlugin(e.target.value)}>
                  <option value="rankmath">RankMath SEO</option>
                  <option value="yoast">Yoast SEO</option>
                  <option value="none">Không dùng tiện ích</option>
                </Select>
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs text-slate-600">Địa chỉ website WordPress</label>
                <Input
                  value={wpSiteUrl}
                  onChange={(e) => setWpSiteUrl(e.target.value)}
                  placeholder="https://example.com"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-600">Tên đăng nhập</label>
                <Input
                  value={wpUsername}
                  onChange={(e) => setWpUsername(e.target.value)}
                  placeholder="admin"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-600">
                  Mật khẩu ứng dụng{" "}
                  {detailQuery.data?.connectors.find((c) => c.connector_name === "wordpress")
                    ?.credentials_masked.app_password && (
                    <span className="text-emerald-600">
                      (đã lưu:{" "}
                      {
                        detailQuery.data.connectors.find((c) => c.connector_name === "wordpress")
                          ?.credentials_masked.app_password
                      }
                      )
                    </span>
                  )}
                </label>
                <Input
                  type="password"
                  value={wpAppPassword}
                  onChange={(e) => setWpAppPassword(e.target.value)}
                  placeholder="Nhập để cập nhật mới..."
                />
              </div>
            </div>
            {renderConnStatus("wordpress")}
          </div>

          {/* Từ khóa & SERP (Serper.dev / DataForSEO / Free Fallback) */}
          <div className="rounded-xl border border-slate-200 p-4">
            <div className="mb-2 flex items-center justify-between">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-semibold text-slate-900">
                  Từ khóa &amp; Kết quả tìm kiếm (Serper.dev / DataForSEO)
                </p>
                <Badge variant="success">Có chế độ Miễn phí tự động</Badge>
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() => testConnMutation.mutate("dataforseo")}
                disabled={testConnMutation.isPending || saveConnectorsMutation.isPending}
              >
                Kiểm tra kết nối
              </Button>
            </div>
            <p className="mb-3 rounded-lg bg-slate-50 px-3 py-2 text-[11px] leading-relaxed text-slate-600">
              <strong>Tự động dự phòng 0đ:</strong> Không điền khóa vẫn có thể nghiên cứu từ khóa ở Chặng 3→7 — Chặng 3 dùng{" "}
              <strong>Gợi ý tìm kiếm của Google + Google Search Console (và tải tệp CSV từ khóa trực tiếp ở Chặng 3)</strong>, Chặng 4 dùng{" "}
              <strong>gom nhóm theo ý nghĩa bằng AI</strong>. Điền <strong>Khóa kết nối Serper.dev</strong> (xem hạn mức trong tài khoản Serper.dev) để bật <strong>10 kết quả tìm kiếm đầu tiên &amp; câu hỏi liên quan</strong> cho Chặng 4 &amp; Chặng 7.
            </p>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs text-slate-600">Chế độ</label>
                <Select
                  value={serpMode}
                  onChange={(e) => setSerpMode(e.target.value as ConnectorMode)}
                >
                  <option value="direct_api">Kết nối trực tiếp</option>
                  <option value="mcp">Qua công cụ trung gian</option>
                </Select>
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs text-slate-600">
                  Khóa kết nối Serper.dev (khuyên dùng để tìm nguồn tham khảo){" "}
                  {detailQuery.data?.connectors.find((c) => c.connector_name === "dataforseo")
                    ?.credentials_masked.serper_api_key && (
                    <span className="text-emerald-600">
                      (đã lưu:{" "}
                      {
                        detailQuery.data.connectors.find((c) => c.connector_name === "dataforseo")
                          ?.credentials_masked.serper_api_key
                      }
                      )
                    </span>
                  )}
                </label>
                <Input
                  type="password"
                  value={serperApiKey}
                  onChange={(e) => setSerperApiKey(e.target.value)}
                  placeholder="Nhập khóa Serper.dev (tùy chọn)..."
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-600">
                  Tên đăng nhập DataForTối ưu tìm kiếm (tùy chọn)
                </label>
                <Input
                  value={dfsLogin}
                  onChange={(e) => setDfsLogin(e.target.value)}
                  placeholder="email@example.com"
                />
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-xs text-slate-600">
                  Mật khẩu kết nối DataForTối ưu tìm kiếm (tùy chọn){" "}
                  {detailQuery.data?.connectors.find((c) => c.connector_name === "dataforseo")
                    ?.credentials_masked.password && (
                    <span className="text-emerald-600">
                      (đã lưu:{" "}
                      {
                        detailQuery.data.connectors.find((c) => c.connector_name === "dataforseo")
                          ?.credentials_masked.password
                      }
                      )
                    </span>
                  )}
                </label>
                <Input
                  type="password"
                  value={dfsPassword}
                  onChange={(e) => setDfsPassword(e.target.value)}
                  placeholder="Chỉ điền nếu dùng tài khoản DataForSEO..."
                />
              </div>
            </div>
            {renderConnStatus("dataforseo")}
          </div>

          <div className="flex flex-wrap items-center justify-end gap-3">
            {renderSaveNotice("connectors")}
            <Button variant="outline" onClick={onClose}>
              Đóng
            </Button>
            <Button
              onClick={() => {
                setSaveNotice(null);
                saveConnectorsMutation.mutate();
              }}
              disabled={saveConnectorsMutation.isPending}
            >
              {saveConnectorsMutation.isPending ? "Đang lưu..." : "Lưu cấu hình kết nối"}
            </Button>
          </div>
        </div>
      )}

      {/* TAB 3: KNOWLEDGE BASE & BRAND VOICE */}
      {tab === "kb" && isEdit && (
        <div className="space-y-5">
          {/* Drag & Drop Knowledge Base */}
          <div>
            <p className="mb-2 text-sm font-semibold text-slate-900">
              Kho tài liệu nội bộ (.md, .txt, .pdf)
            </p>
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                const file = e.dataTransfer.files?.[0];
                if (file) uploadKbMutation.mutate(file);
              }}
              className={cn(
                "flex flex-col items-center justify-center rounded-xl border-2 border-dashed p-6 text-center transition",
                dragActive
                  ? "border-blue-500 bg-blue-50"
                  : "border-slate-300 bg-slate-50/70 hover:border-slate-400"
              )}
            >
              <Upload className="mb-2 h-6 w-6 text-slate-400" />
              <p className="text-xs font-medium text-slate-700">
                Kéo-thả tài liệu vào đây hoặc chọn file từ máy tính
              </p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                Lưu cô lập tại data/projects/{detailQuery.data?.project.slug}/knowledge_base/
              </p>
              <label className="mt-3 inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800">
                Chọn tài liệu (.md, .txt, .pdf)
                <input
                  type="file"
                  accept=".md,.txt,.pdf"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) uploadKbMutation.mutate(f);
                    e.target.value = "";
                  }}
                />
              </label>
            </div>

            <div className="mt-3 space-y-1.5">
              {(detailQuery.data?.knowledge_base_files || []).map((f) => (
                <div
                  key={f.filename}
                  className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs"
                >
                  <div className="flex items-center gap-2 truncate">
                    <FileText className="h-4 w-4 shrink-0 text-blue-600" />
                    <span className="truncate font-medium text-slate-800">{f.filename}</span>
                    <span className="text-slate-400">{formatBytes(f.size_bytes)}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => deleteKbMutation.mutate(f.filename)}
                    className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    title="Xóa file"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>

          {/* Brand Voice Editor */}
          <div className="space-y-3 border-t border-slate-200 pt-4">
            <p className="text-sm font-semibold text-slate-900">Cấu hình Giọng văn thương hiệu riêng</p>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Chỉ dẫn viết riêng của dự án</label>
              <Textarea value={writingInstructions} onChange={(e) => setWritingInstructions(e.target.value)} rows={12} maxLength={20000} />
              <p className="mt-1 text-xs text-slate-500">Áp dụng khi lập dàn ý, viết và chấm bài. Đặt thông tin dịch vụ, thiết bị và bảng giá trong tài liệu phía trên.</p>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <label className="text-xs text-slate-700">Số từ tối thiểu
                <Input type="number" min={100} max={20000} value={minWords} onChange={(e) => setMinWords(e.target.value)} placeholder="Theo đối thủ" />
              </label>
              <label className="text-xs text-slate-700">Số từ tối đa
                <Input type="number" min={100} max={20000} value={maxWords} onChange={(e) => setMaxWords(e.target.value)} placeholder="Theo đối thủ" />
              </label>
              <label className="text-xs text-slate-700">Số nguồn ngoài tối thiểu
                <Input type="number" min={0} max={6} value={minSources} onChange={(e) => setMinSources(e.target.value)} />
              </label>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700" htmlFor="reference-source-urls">Nguồn tham khảo ưu tiên (mỗi dòng một đường dẫn)</label>
              <Textarea id="reference-source-urls" value={referenceSources} onChange={(e) => setReferenceSources(e.target.value)} rows={4} placeholder="https://example.gov.vn/..." />
              <p className="mt-1 text-xs text-slate-500">Hệ thống đọc nội dung thật trước khi viết. Hỗ trợ các trang chính thống (.gov.vn, .edu, tổ chức tiêu chuẩn, tài liệu chính hãng, hiệp hội ngành) và PDF chứa văn bản. Đường dẫn bị chặn hoặc không đọc được sẽ được báo rõ; nguồn tham khảo không tự xác nhận năng lực riêng của doanh nghiệp.</p>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Giọng văn</label>
              <Input value={toneOfVoice} onChange={(e) => setToneOfVoice(e.target.value)} />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Quy tắc xưng hô</label>
              <Input value={pronounRules} onChange={(e) => setPronounRules(e.target.value)} />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Danh sách từ/cụm từ cấm (mỗi dòng 1 cụm)
              </label>
              <Textarea
                value={forbiddenPhrases}
                onChange={(e) => setForbiddenPhrases(e.target.value)}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Khối liên hệ mặc định cuối bài</label>
              <Textarea value={defaultCta} onChange={(e) => setDefaultCta(e.target.value)} />
            </div>
            <div className="flex flex-wrap items-center justify-end gap-3">
              {renderSaveNotice("kb")}
              <Button
                onClick={() => {
                  setSaveNotice(null);
                  saveBrandVoiceMutation.mutate();
                }}
                disabled={saveBrandVoiceMutation.isPending}
              >
                {saveBrandVoiceMutation.isPending ? "Đang lưu..." : "Lưu Giọng văn thương hiệu"}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* TAB 4: SAFE ARCHIVE / HARD DELETE */}
      {tab === "danger" && isEdit && (
        <div className="space-y-4">
          {/* Per-module wipe section */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-slate-900">
                <Trash2 className="h-4 w-4 text-rose-600" />
                <p className="text-sm font-semibold">Xóa sạch dữ liệu từng module</p>
              </div>
              <Badge variant="outline">Tự sao lưu trước khi xóa</Badge>
            </div>
            <p className="mt-1.5 text-xs text-slate-600">
              Chọn xóa sạch dữ liệu riêng từng module mà không ảnh hưởng các module khác, cài đặt dự án hay lịch sử chi phí AI.
            </p>

            {moduleResetOverviewQuery.isPending ? (
              <p className="mt-3 text-xs text-slate-500">Đang kiểm tra dữ liệu từng module...</p>
            ) : moduleResetOverviewQuery.isError ? (
              <p role="alert" className="mt-3 text-xs text-rose-700">
                {moduleResetOverviewQuery.error.message}
              </p>
            ) : (
              <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                {(moduleResetOverviewQuery.data?.modules || []).map((mod) => (
                  <div
                    key={mod.module_id}
                    className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-3 shadow-2xs"
                  >
                    <div className="space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <span className="inline-block rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600">
                            {mod.module_badge}
                          </span>
                          <p className="mt-1 text-xs font-semibold text-slate-900">
                            {mod.title}
                          </p>
                        </div>
                        {!mod.can_reset ? (
                          <Badge variant="warning" className="shrink-0 text-[10px]">
                            Đang bận
                          </Badge>
                        ) : mod.has_data ? (
                          <Badge variant="info" className="shrink-0 text-[10px]">
                            {mod.generated_files} tệp
                          </Badge>
                        ) : (
                          <Badge variant="secondary" className="shrink-0 text-[10px]">
                            Trống
                          </Badge>
                        )}
                      </div>

                      <div className="flex flex-wrap gap-1.5 text-[11px] text-slate-600">
                        {mod.metrics.slice(0, 4).map((m) => (
                          <span
                            key={m.key}
                            className="rounded-md bg-slate-50 px-1.5 py-0.5 border border-slate-100"
                          >
                            <strong className="text-slate-900">{m.count}</strong> {m.label}
                          </span>
                        ))}
                      </div>

                      {!mod.can_reset && mod.blocked_reason && (
                        <p className="text-[11px] font-medium text-amber-800">
                          {mod.blocked_reason}
                        </p>
                      )}
                    </div>

                    <div className="mt-3 flex items-center justify-end border-t border-slate-100 pt-2.5">
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 border-rose-200 px-2.5 text-[11px] text-rose-700 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-800"
                        disabled={!mod.can_reset || resetMutation.isPending || deleteProjectMutation.isPending}
                        onClick={() => setResettingModuleId(mod.module_id)}
                      >
                        <Trash2 className="h-3 w-3" />
                        Xóa sạch
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-blue-200 bg-blue-50 p-4">
            <div className="flex items-center gap-2 text-blue-900">
              <RotateCcw className="h-4 w-4" />
              <p className="text-sm font-semibold">Đặt lại dữ liệu để chạy từ đầu</p>
            </div>
            <p className="mt-2 text-xs text-blue-900">
              Xóa dữ liệu đã sinh: từ khóa, bản đồ chủ đề, kế hoạch nội dung, yêu cầu bài viết, bài viết, báo cáo và hàng đợi bài viết.
              Giữ nguyên dự án, cấu hình, kết nối dịch vụ, Kho tài liệu, Giọng văn thương hiệu và lịch sử chi phí.
              Bài trên WordPress được giữ nguyên. Hệ thống tự sao lưu trước khi xóa.
            </p>
            {resetPreviewQuery.isPending ? (
              <p className="mt-3 text-xs text-slate-600">Đang kiểm tra dữ liệu...</p>
            ) : resetPreviewQuery.isError ? (
              <p role="alert" className="mt-3 text-xs text-rose-700">{resetPreviewQuery.error.message}</p>
            ) : resetPreviewQuery.data && (
              <div className="mt-3 space-y-2 text-xs text-blue-950">
                <p>
                  <strong>{resetPreviewQuery.data.keywords}</strong> từ khóa · {resetPreviewQuery.data.keyword_groups} nhóm · {resetPreviewQuery.data.roadmap_nodes} mục nội dung ·{" "}
                  <strong>{resetPreviewQuery.data.articles}</strong> bài viết · {resetPreviewQuery.data.system_jobs} bài viết · {resetPreviewQuery.data.generated_files} file
                </p>
                {!resetPreviewQuery.data.can_reset && (
                  <p role="alert" className="font-medium text-amber-800">{resetPreviewQuery.data.blocked_reason}</p>
                )}
              </div>
            )}
            <label htmlFor="reset-project-domain" className="mt-3 block text-xs font-medium text-blue-950">
              Nhập tên miền {expectedHost} để xác nhận đặt lại dự án này:
            </label>
            <div className="mt-2 flex flex-col gap-2 sm:flex-row">
              <Input id="reset-project-domain" value={resetDomainInput}
                onChange={(e) => setResetDomainInput(e.target.value)}
                disabled={resetMutation.isPending} placeholder={expectedHost} autoComplete="off" />
              <Button variant="destructive"
                disabled={resetMutation.isPending || deleteProjectMutation.isPending || !resetPreviewQuery.data?.can_reset ||
                  !expectedHost || extractDomainHost(resetDomainInput) !== expectedHost}
                onClick={() => resetMutation.mutate()}>
                <RotateCcw className="h-4 w-4" />
                {resetMutation.isPending ? "Đang sao lưu và đặt lại..." : "Đặt lại dữ liệu"}
              </Button>
            </div>
            {resetBackupPath && (
              <p role="status" className="mt-3 break-all text-xs text-blue-950">Bản sao lưu: {resetBackupPath}</p>
            )}
          </div>
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
            <p className="text-sm font-semibold text-amber-900">Lưu trữ tạm thời</p>
            <p className="mt-1 text-xs text-amber-800">
              Ẩn dự án khỏi danh sách đang hoạt động nhưng vẫn giữ nguyên lịch sử Bài viết, Lịch sử chi phí và thư mục tệp kết quả trên đĩa.
            </p>
            <Button
              variant="outline"
              size="sm"
              className="mt-3 border-amber-300 text-amber-900 hover:bg-amber-100"
              onClick={() => deleteProjectMutation.mutate(false)}
              disabled={deleteProjectMutation.isPending || resetMutation.isPending}
            >
              Lưu trữ dự án
            </Button>
          </div>

          <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4">
            <div className="flex items-center gap-2 text-rose-800">
              <AlertTriangle className="h-4 w-4" />
              <p className="text-sm font-semibold">Xóa vĩnh viễn dự án & toàn bộ dữ liệu</p>
            </div>
            <p className="mt-1 text-xs text-rose-700">
              Hành động này xóa vĩnh viễn bản ghi dự án, thông tin đăng nhập, bài viết và thư mục{" "}
              <code className="rounded bg-rose-100 px-1">data/projects/{slug}/</code>. Hãy nhập chính xác tên miền{" "}
              <strong className="font-mono">{expectedHost}</strong> để xác nhận:
            </p>
            <div className="mt-3 flex flex-col gap-2 sm:flex-row">
              <Input
                value={confirmDomainInput}
                onChange={(e) => setConfirmDomainInput(e.target.value)}
                placeholder={`Gõ "${expectedHost}" để xác nhận`}
              />
              <Button
                variant="destructive"
                disabled={
                  deleteProjectMutation.isPending || resetMutation.isPending ||
                  extractDomainHost(confirmDomainInput) !== expectedHost
                }
                onClick={() => deleteProjectMutation.mutate(true)}
              >
                Xóa vĩnh viễn
              </Button>
            </div>
          </div>
        </div>
      )}
      <ModuleResetDialog
        open={Boolean(resettingModuleId)}
        onClose={() => setResettingModuleId(null)}
        projectId={activeProjectId}
        moduleId={resettingModuleId}
        onResetSuccess={(res) => {
          setResetBackupPath(res.backup_path);
          setFeedback({ type: "ok", msg: res.message });
        }}
      />
    </Dialog>
  );
}
