import React, { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  BookOpenCheck,
  Bot,
  CheckCircle2,
  Database,
  Edit3,
  FilePlus2,
  Globe2,
  Layers,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input, Select, Textarea } from "@/components/ui/input";
import { CATEGORY_META, KnowledgeItemModal } from "@/components/knowledge/KnowledgeItemModal";
import { ModuleResetDialog } from "@/components/projects/ModuleResetDialog";
import { api } from "@/lib/api";
import { cn, formatBytes } from "@/lib/utils";
import type {
  KnowledgeCategory,
  KnowledgeHubItem,
  KnowledgeScope,
  ModuleId,
  ProjectListItem,
} from "@/types/api";

interface KnowledgeHubPageProps {
  selectedProjectId: string | null;
  projects: ProjectListItem[];
  onSelectProject: (projectId: string) => void;
  onNavigateToSettings?: () => void;
}

type HubViewMode = "catalog" | "matrix";

export function KnowledgeHubPage({
  selectedProjectId,
  projects,
  onSelectProject,
  onNavigateToSettings,
}: KnowledgeHubPageProps) {
  const qc = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [viewMode, setViewMode] = useState<HubViewMode>("catalog");
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState<"all" | KnowledgeCategory>("all");
  const [scopeFilter, setScopeFilter] = useState<"all" | KnowledgeScope>("all");
  const [moduleFilter, setModuleFilter] = useState<"all" | ModuleId>("all");

  const [inspectItem, setInspectItem] = useState<KnowledgeHubItem | null>(null);
  const [knowledgeResetOpen, setKnowledgeResetOpen] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; msg: string } | null>(null);

  // Create new .md document form state
  const [newFilename, setNewFilename] = useState("");
  const [newTitle, setNewTitle] = useState("");
  const [newCategory, setNewCategory] = useState<KnowledgeCategory>("knowledge");
  const [newScope, setNewScope] = useState<KnowledgeScope>("project_wide");
  const [newModules, setNewModules] = useState<ModuleId[]>(["module_2"]);
  const [newStages, setNewStages] = useState<number[]>([7, 8, 9]);
  const [newSummary, setNewSummary] = useState("");
  const [newContent, setNewContent] = useState("");

  const hubQuery = useQuery({
    queryKey: ["knowledge-hub", selectedProjectId],
    queryFn: () => api.getKnowledgeHub(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const uploadMutation = useMutation({
    mutationFn: (file: File) => api.uploadKnowledgeBase(selectedProjectId!, file),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["knowledge-hub", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["project-detail", selectedProjectId] });
      setNotice({ type: "ok", msg: `Đã tải lên tài liệu "${res.filename}" vào kho tri thức.` });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: `Tải lên thất bại: ${err.message}` }),
  });

  const deleteKbMutation = useMutation({
    mutationFn: (filename: string) => api.deleteKnowledgeBase(selectedProjectId!, filename),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["knowledge-hub", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["project-detail", selectedProjectId] });
      setNotice({ type: "ok", msg: `Đã xóa tệp "${res.filename}".` });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: `Xóa thất bại: ${err.message}` }),
  });

  const createFileMutation = useMutation({
    mutationFn: () =>
      api.createKBFile(selectedProjectId!, {
        filename: newFilename.trim(),
        title: newTitle.trim() || undefined,
        content: newContent,
        category: newCategory,
        scope: newScope,
        modules: newScope === "project_wide" ? ["module_1", "module_2", "module_3", "module_4"] : newModules,
        stages: newScope === "project_wide" ? Array.from({ length: 20 }, (_, i) => i + 1) : newStages,
        summary: newSummary.trim(),
      }),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["knowledge-hub", selectedProjectId] });
      setCreateOpen(false);
      setNewFilename("");
      setNewTitle("");
      setNewSummary("");
      setNewContent("");
      setNotice({ type: "ok", msg: `Đã tạo mới "${res.item.title}" và gắn phạm vi áp dụng.` });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: `Tạo mới thất bại: ${err.message}` }),
  });

  const hub = hubQuery.data;
  const items = hub?.items || [];
  const modules = hub?.modules || [];
  const stages = hub?.stages || [];

  const filteredItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((it) => {
      if (categoryFilter !== "all" && it.category !== categoryFilter) return false;
      if (scopeFilter !== "all" && it.scope !== scopeFilter) return false;
      if (moduleFilter !== "all" && it.scope === "scoped" && !it.modules.includes(moduleFilter)) {
        return false;
      }
      if (q) {
        const hay = `${it.title} ${it.summary} ${it.filename || ""} ${it.file_path || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [items, search, categoryFilter, scopeFilter, moduleFilter]);

  const stats = useMemo(() => {
    return {
      total: items.length,
      projectWide: items.filter((i) => i.scope === "project_wide").length,
      scoped: items.filter((i) => i.scope === "scoped").length,
      rulesAndSkills: items.filter((i) => i.category === "rule" || i.category === "skill").length,
    };
  }, [items]);

  if (!selectedProjectId) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <BookOpenCheck className="h-5 w-5 text-indigo-600" />
            Chọn một dự án để quản lý Kho tri thức, Kỹ năng &amp; Quy tắc
          </CardTitle>
          <CardDescription>
            Mỗi dự án có kho tri thức, bộ quy tắc viết/chấm bài, kỹ năng AI và dữ liệu nạp vào độc lập, phân rõ dùng toàn dự án hay dùng riêng từng Module/Chặng.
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

  const itemById = new Map(items.map((it) => [it.id, it]));
  const moduleNameMap = new Map(modules.map((m) => [m.id, m.short_name]));

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-bold tracking-tight text-slate-900">
            <BookOpenCheck className="h-5 w-5 text-indigo-600" />
            Kho tri thức, Kỹ năng &amp; Quy tắc — {hub?.project_name || "..."}
          </h1>
          <p className="text-xs text-slate-500">
            Hệ thống hóa toàn bộ tri thức, kỹ năng, rule và dữ liệu nạp vào — phân rõ dùng <strong>Toàn dự án</strong> hay <strong>Dùng riêng theo từng Module &amp; Chặng</strong>.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept=".md,.txt,.pdf"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) uploadMutation.mutate(f);
              e.target.value = "";
            }}
          />
          <Button
            variant="outline"
            size="sm"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploadMutation.isPending}
          >
            <Upload className="h-3.5 w-3.5" />
            Tải file lên (.md/.txt/.pdf)
          </Button>
          <Button size="sm" onClick={() => setCreateOpen(true)}>
            <FilePlus2 className="h-3.5 w-3.5" />
            Tạo mới Tri thức / Rule
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="border-rose-200 text-rose-700 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-800"
            onClick={() => setKnowledgeResetOpen(true)}
            title="Xóa sạch toàn bộ tệp tài liệu nội bộ và chỉ mục tri thức của dự án"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Xóa sạch tài liệu
          </Button>
        </div>
      </div>

      {notice && (
        <div
          className={cn(
            "flex items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs font-medium",
            notice.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-700"
          )}
        >
          <span className="flex items-center gap-2">
            {notice.type === "ok" ? (
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
            ) : (
              <XCircle className="h-4 w-4 text-rose-600" />
            )}
            {notice.msg}
          </span>
          <button
            type="button"
            onClick={() => setNotice(null)}
            className="text-slate-400 hover:text-slate-700"
          >
            ✕
          </button>
        </div>
      )}

      {/* KPI Summary Strip */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Card>
          <CardContent className="flex items-center justify-between p-4">
            <div>
              <p className="text-[11px] font-medium text-slate-500">Tổng mục đã nạp</p>
              <p className="mt-0.5 text-2xl font-bold text-slate-900">{stats.total}</p>
            </div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
              <Layers className="h-5 w-5" />
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="flex items-center justify-between p-4">
            <div>
              <p className="text-[11px] font-medium text-slate-500">Dùng Toàn dự án</p>
              <p className="mt-0.5 text-2xl font-bold text-indigo-700">{stats.projectWide}</p>
            </div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
              <Globe2 className="h-5 w-5" />
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="flex items-center justify-between p-4">
            <div>
              <p className="text-[11px] font-medium text-slate-500">Dùng riêng theo Module/Chặng</p>
              <p className="mt-0.5 text-2xl font-bold text-violet-700">{stats.scoped}</p>
            </div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
              <Sparkles className="h-5 w-5" />
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="flex items-center justify-between p-4">
            <div>
              <p className="text-[11px] font-medium text-slate-500">Quy tắc (Rule) &amp; Kỹ năng</p>
              <p className="mt-0.5 text-2xl font-bold text-amber-700">{stats.rulesAndSkills}</p>
            </div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-amber-50 text-amber-600">
              <ShieldCheck className="h-5 w-5" />
            </div>
          </CardContent>
        </Card>
      </div>

      {/* View Switcher & Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200/90 bg-white p-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
        <div className="flex items-center gap-1 rounded-xl bg-slate-100 p-1">
          <button
            type="button"
            onClick={() => setViewMode("catalog")}
            className={cn(
              "rounded-lg px-3 py-1.5 text-xs font-semibold transition",
              viewMode === "catalog"
                ? "bg-white text-indigo-700 shadow-xs"
                : "text-slate-600 hover:text-slate-900"
            )}
          >
            Danh mục hệ thống hóa ({filteredItems.length})
          </button>
          <button
            type="button"
            onClick={() => setViewMode("matrix")}
            className={cn(
              "rounded-lg px-3 py-1.5 text-xs font-semibold transition",
              viewMode === "matrix"
                ? "bg-white text-indigo-700 shadow-xs"
                : "text-slate-600 hover:text-slate-900"
            )}
          >
            Bản đồ theo Module &amp; Chặng (20 Chặng)
          </button>
        </div>

        {viewMode === "catalog" && (
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Tìm tri thức, rule, kỹ năng..."
                className="h-8 w-52 pl-8 text-xs"
              />
            </div>
            <Select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value as "all" | KnowledgeCategory)}
              className="h-8 w-40 text-xs"
            >
              <option value="all">Tất cả phân loại</option>
              <option value="knowledge">Tri thức</option>
              <option value="skill">Kỹ năng</option>
              <option value="rule">Quy tắc (Rule)</option>
              <option value="input_data">Thông tin nạp vào</option>
            </Select>
            <Select
              value={scopeFilter}
              onChange={(e) => setScopeFilter(e.target.value as "all" | KnowledgeScope)}
              className="h-8 w-44 text-xs"
            >
              <option value="all">Mọi phạm vi</option>
              <option value="project_wide">Toàn dự án</option>
              <option value="scoped">Dùng riêng Module/Chặng</option>
            </Select>
            <Select
              value={moduleFilter}
              onChange={(e) => setModuleFilter(e.target.value as "all" | ModuleId)}
              className="h-8 w-44 text-xs"
            >
              <option value="all">Tất cả Module</option>
              {modules.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.short_name}
                </option>
              ))}
            </Select>
          </div>
        )}
      </div>

      {/* Main Content */}
      {hubQuery.isLoading ? (
        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 xl:grid-cols-3 animate-pulse">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div key={i} className="h-48 rounded-2xl border border-slate-200/80 bg-white" />
          ))}
        </div>
      ) : viewMode === "catalog" && filteredItems.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-12 text-center">
            <Search className="mb-2.5 h-8 w-8 text-slate-300" />
            <p className="text-sm font-semibold text-slate-800">
              Không tìm thấy tài liệu hoặc quy tắc phù hợp
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Thử đổi từ khóa tìm kiếm hoặc đặt lại các bộ lọc đang chọn.
            </p>
            {(search || categoryFilter !== "all" || scopeFilter !== "all" || moduleFilter !== "all") && (
              <Button
                size="sm"
                variant="outline"
                className="mt-3"
                onClick={() => {
                  setSearch("");
                  setCategoryFilter("all");
                  setScopeFilter("all");
                  setModuleFilter("all");
                }}
              >
                Xóa toàn bộ bộ lọc
              </Button>
            )}
          </CardContent>
        </Card>
      ) : viewMode === "catalog" ? (
        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 xl:grid-cols-3">
          {filteredItems.map((it) => {
            const catMeta = CATEGORY_META[it.category];
            const CatIcon = catMeta.icon;
            return (
              <Card
                key={it.id}
                className={cn(
                  "group flex flex-col justify-between transition hover:border-indigo-300 hover:shadow-md",
                  !it.enabled && "opacity-60"
                )}
              >
                <CardHeader className="pb-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={cn(
                          "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold",
                          catMeta.color
                        )}
                      >
                        <CatIcon className="h-3 w-3" />
                        {catMeta.label}
                      </span>
                      {it.scope === "project_wide" ? (
                        <Badge variant="info" className="text-[10px]">
                          <Globe2 className="h-3 w-3" />
                          Toàn dự án
                        </Badge>
                      ) : (
                        <Badge variant="outline" className="text-[10px] text-violet-700 border-violet-200 bg-violet-50/50">
                          Dùng riêng
                        </Badge>
                      )}
                    </div>
                    {!it.enabled && <Badge variant="secondary">Đang tắt</Badge>}
                  </div>
                  <CardTitle className="mt-2 line-clamp-1 text-sm group-hover:text-indigo-700">
                    {it.title}
                  </CardTitle>
                  <CardDescription className="line-clamp-2 text-xs">
                    {it.summary || "Chưa có mô tả"}
                  </CardDescription>
                </CardHeader>

                <CardContent className="space-y-3 pt-1">
                  {/* Scope detail: which modules & stages */}
                  <div className="rounded-xl bg-slate-50/90 p-2.5 text-[11px]">
                    {it.scope === "project_wide" ? (
                      <p className="font-medium text-indigo-700">
                        Áp dụng xuyên suốt: Tất cả 4 Module · Chặng 1 → 20
                      </p>
                    ) : (
                      <div className="space-y-1.5">
                        <div className="flex flex-wrap gap-1">
                          {it.modules.map((m) => (
                            <span
                              key={m}
                              className="rounded-md bg-white px-1.5 py-0.5 text-[10px] font-semibold text-slate-700 ring-1 ring-slate-200"
                            >
                              {moduleNameMap.get(m) || m}
                            </span>
                          ))}
                        </div>
                        <div className="flex flex-wrap gap-1">
                          {it.stages.map((s) => (
                            <span
                              key={s}
                              className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700"
                            >
                              Chặng {s}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Footer meta + Actions */}
                  <div className="flex items-center justify-between gap-2 border-t border-slate-100 pt-2.5">
                    <span
                      className="min-w-0 flex-1 truncate font-mono text-[10.5px] text-slate-400"
                      title={it.filename || it.file_path || it.source_type}
                    >
                      {it.filename || it.file_path || it.source_type}
                      {it.size_bytes ? ` · ${formatBytes(it.size_bytes)}` : ""}
                    </span>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 px-2.5 text-[11px]"
                        onClick={() => setInspectItem(it)}
                      >
                        <Edit3 className="h-3 w-3" />
                        Xem &amp; Sửa
                      </Button>
                      {it.source_type === "kb_file" && it.filename && (
                        <Button
                          size="sm"
                          variant="ghost"
                          className="h-7 w-7 p-0 text-slate-400 hover:text-rose-600"
                          title="Xóa tệp này"
                          onClick={() => {
                            if (window.confirm(`Xóa tài liệu "${it.filename}" khỏi kho tri thức?`)) {
                              deleteKbMutation.mutate(it.filename!);
                            }
                          }}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      )}
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      ) : (
        /* Matrix View: Module 1..4 -> Stages 1..20 */
        <div className="space-y-6">
          {modules.map((mod) => {
            const modStages = stages.filter((s) => s.module_id === mod.id);
            return (
              <Card key={mod.id}>
                <CardHeader className="border-b border-slate-100 pb-3">
                  <CardTitle className="text-base text-indigo-950">{mod.name}</CardTitle>
                  <CardDescription>
                    Chặng {mod.stages[0]} → Chặng {mod.stages[mod.stages.length - 1]} · Bấm vào bất kỳ mục tri thức/rule nào để xem &amp; sửa trực tiếp.
                  </CardDescription>
                </CardHeader>
                <CardContent className="divide-y divide-slate-100 pt-2">
                  {modStages.map((st) => {
                    const stItems = st.applied_item_ids
                      .map((id) => itemById.get(id))
                      .filter(Boolean) as KnowledgeHubItem[];
                    const scopedOnly = stItems.filter((x) => x.scope === "scoped");
                    const globalCount = stItems.length - scopedOnly.length;

                    return (
                      <div key={st.stage_number} className="py-3.5">
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div>
                            <div className="flex items-center gap-2">
                              <span className="inline-flex h-6 items-center rounded-lg bg-slate-900 px-2 text-[11px] font-bold text-white">
                                Chặng {st.stage_number}
                              </span>
                              <h4 className="text-sm font-semibold text-slate-900">{st.name}</h4>
                            </div>
                            <p className="mt-0.5 text-xs text-slate-500">{st.description}</p>
                          </div>

                          {/* AI models for this stage */}
                          <div className="flex flex-wrap items-center gap-1.5">
                            {st.ai_models.length > 0 ? (
                              st.ai_models.map((m) => (
                                <span
                                  key={m.task_key}
                                  className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50/70 px-2.5 py-1 text-[11px] font-medium text-indigo-900"
                                >
                                  <Bot className="h-3.5 w-3.5 text-indigo-600" />
                                  <span>{m.provider}</span>
                                  <code className="rounded bg-white px-1 text-[10px]">{m.model}</code>
                                </span>
                              ))
                            ) : (
                              <Badge variant="secondary">0-token / Tự động</Badge>
                            )}
                          </div>
                        </div>

                        {/* Applied items */}
                        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                          {scopedOnly.map((it) => {
                            const meta = CATEGORY_META[it.category];
                            const Icon = meta.icon;
                            return (
                              <button
                                key={it.id}
                                type="button"
                                onClick={() => setInspectItem(it)}
                                className={cn(
                                  "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition hover:brightness-95",
                                  meta.color
                                )}
                              >
                                <Icon className="h-3 w-3" />
                                {it.title}
                              </button>
                            );
                          })}
                          {globalCount > 0 && (
                            <span className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] text-slate-600">
                              <Globe2 className="h-3 w-3 text-slate-400" />+{globalCount} mục Toàn dự án
                            </span>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {/* Inspector / Editor Modal */}
      <KnowledgeItemModal
        open={Boolean(inspectItem)}
        onClose={() => setInspectItem(null)}
        projectId={selectedProjectId}
        item={inspectItem}
        modules={modules}
        stages={stages}
        onNavigateToSettings={onNavigateToSettings}
      />

      {/* Create New Knowledge / Rule / Skill File Dialog */}
      <Dialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Tạo mới Tri thức / Kỹ năng / Quy tắc (.md)"
        description="Tạo trực tiếp một tài liệu Markdown và gắn phạm vi dùng Toàn dự án hoặc dùng riêng theo Module & Chặng."
        maxWidthClass="max-w-2xl"
      >
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                Tên tệp (ví dụ: quy-tac-bang-gia.md)
              </label>
              <Input
                value={newFilename}
                onChange={(e) => setNewFilename(e.target.value)}
                placeholder="ten-tai-lieu.md"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Tiêu đề hiển thị</label>
              <Input
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="VD: Quy tắc đối chiếu bảng giá dịch vụ"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Phân loại</label>
              <Select
                value={newCategory}
                onChange={(e) => setNewCategory(e.target.value as KnowledgeCategory)}
              >
                <option value="knowledge">Tri thức (Knowledge)</option>
                <option value="skill">Kỹ năng (Skill)</option>
                <option value="rule">Quy tắc (Rule)</option>
                <option value="input_data">Thông tin nạp vào</option>
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Phạm vi áp dụng</label>
              <Select
                value={newScope}
                onChange={(e) => setNewScope(e.target.value as KnowledgeScope)}
              >
                <option value="project_wide">Toàn dự án (Mọi Module &amp; Chặng)</option>
                <option value="scoped">Dùng riêng cho Module / Chặng</option>
              </Select>
            </div>
          </div>

          {newScope === "scoped" && (
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 space-y-2">
              <p className="text-xs font-semibold text-slate-700">Chọn Chặng áp dụng:</p>
              <div className="flex flex-wrap gap-1.5">
                {Array.from({ length: 20 }, (_, i) => i + 1).map((sNum) => {
                  const active = newStages.includes(sNum);
                  return (
                    <button
                      key={sNum}
                      type="button"
                      onClick={() => {
                        const next = active
                          ? newStages.filter((s) => s !== sNum)
                          : [...newStages, sNum].sort((a, b) => a - b);
                        setNewStages(next);
                        const nextMods = modules
                          .filter((m) => m.stages.some((s) => next.includes(s)))
                          .map((m) => m.id);
                        setNewModules(nextMods);
                      }}
                      className={cn(
                        "rounded-lg border px-2 py-0.5 text-[11px] font-medium transition",
                        active
                          ? "border-indigo-500 bg-indigo-600 text-white"
                          : "border-slate-200 bg-white text-slate-600"
                      )}
                    >
                      Chặng {sNum}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Mô tả ngắn</label>
            <Input
              value={newSummary}
              onChange={(e) => setNewSummary(e.target.value)}
              placeholder="Mô tả mục đích sử dụng..."
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Nội dung (Markdown)</label>
            <Textarea
              rows={9}
              value={newContent}
              onChange={(e) => setNewContent(e.target.value)}
              className="font-mono text-xs"
              placeholder="# Tiêu đề tài liệu&#10;&#10;- Nội dung chi tiết..."
            />
          </div>

          <div className="flex items-center justify-end gap-2 border-t border-slate-200 pt-3">
            <Button variant="outline" onClick={() => setCreateOpen(false)}>
              Hủy
            </Button>
            <Button
              onClick={() => createFileMutation.mutate()}
              disabled={!newFilename.trim() || createFileMutation.isPending}
            >
              {createFileMutation.isPending ? "Đang tạo..." : "Tạo mới & Lưu"}
            </Button>
          </div>
        </div>
      </Dialog>

      <ModuleResetDialog
        open={knowledgeResetOpen}
        onClose={() => setKnowledgeResetOpen(false)}
        projectId={selectedProjectId}
        moduleId="knowledge"
        onResetSuccess={(res) => {
          setInspectItem(null);
          setNotice({ type: "ok", msg: res.message });
        }}
      />
    </div>
  );
}
