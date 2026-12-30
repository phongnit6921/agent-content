import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  CheckCircle2,
  Database,
  FileText,
  Globe2,
  Layers,
  Save,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select, Textarea } from "@/components/ui/input";
import { WritingRulesDialog } from "@/components/rules/WritingRulesDialog";
import { GradingRulesDialog } from "@/components/rules/GradingRulesDialog";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import type {
  KnowledgeCategory,
  KnowledgeHubItem,
  KnowledgeHubModuleMeta,
  KnowledgeScope,
  ModuleId,
  StageContextInfo,
} from "@/types/api";

interface KnowledgeItemModalProps {
  open: boolean;
  onClose: () => void;
  projectId: string | null;
  item: KnowledgeHubItem | null;
  modules?: KnowledgeHubModuleMeta[];
  stages?: StageContextInfo[];
  onNavigateToSettings?: () => void;
}

export const CATEGORY_META: Record<
  KnowledgeCategory,
  { label: string; color: string; icon: React.ComponentType<{ className?: string }> }
> = {
  knowledge: {
    label: "Tri thức",
    color: "bg-blue-50 text-blue-700 border-blue-200",
    icon: BookOpen,
  },
  skill: {
    label: "Kỹ năng",
    color: "bg-violet-50 text-violet-700 border-violet-200",
    icon: Sparkles,
  },
  rule: {
    label: "Quy tắc (Rule)",
    color: "bg-amber-50 text-amber-800 border-amber-200",
    icon: ShieldCheck,
  },
  input_data: {
    label: "Thông tin nạp vào",
    color: "bg-emerald-50 text-emerald-700 border-emerald-200",
    icon: Database,
  },
};

const DEFAULT_MODULES: KnowledgeHubModuleMeta[] = [
  { id: "module_1", name: "Module 1 · Chiến lược & Bản đồ chủ đề", short_name: "Module 1 · Chiến lược", stages: [1, 2, 3, 4, 5, 6] },
  { id: "module_2", name: "Module 2 · Sản xuất nội dung", short_name: "Module 2 · Nội dung", stages: [7, 8, 9, 10, 11, 12, 13] },
  { id: "module_3", name: "Module 3 · Giám sát & Kỹ thuật", short_name: "Module 3 · Giám sát", stages: [14, 15, 16, 17, 18] },
  { id: "module_4", name: "Module 4 · Chấm bài (QA)", short_name: "Module 4 · Chấm bài", stages: [19, 20] },
];

const splitLines = (text: string) =>
  text
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);

export function KnowledgeItemModal({
  open,
  onClose,
  projectId,
  item,
  modules = DEFAULT_MODULES,
  stages = [],
  onNavigateToSettings,
}: KnowledgeItemModalProps) {
  const qc = useQueryClient();

  // Delegate directly to specialized rich dialogs for brand_voice and qa_rubric
  if (open && item?.source_type === "brand_voice") {
    return (
      <WritingRulesDialog
        open={open}
        onClose={onClose}
        selectedProjectId={projectId}
        onNavigateToSettings={onNavigateToSettings}
      />
    );
  }
  if (open && item?.source_type === "qa_rubric") {
    return (
      <GradingRulesDialog
        open={open}
        onClose={onClose}
        selectedProjectId={projectId}
        onNavigateToSettings={onNavigateToSettings}
      />
    );
  }

  return (
    <GenericKnowledgeItemDialog
      open={open && Boolean(item)}
      onClose={onClose}
      projectId={projectId}
      item={item}
      modules={modules}
      stages={stages}
      onSaved={() => {
        qc.invalidateQueries({ queryKey: ["knowledge-hub", projectId] });
        qc.invalidateQueries({ queryKey: ["project-detail", projectId] });
      }}
    />
  );
}

function GenericKnowledgeItemDialog({
  open,
  onClose,
  projectId,
  item,
  modules,
  stages,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  projectId: string | null;
  item: KnowledgeHubItem | null;
  modules: KnowledgeHubModuleMeta[];
  stages: StageContextInfo[];
  onSaved: () => void;
}) {
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<KnowledgeCategory>("knowledge");
  const [scope, setScope] = useState<KnowledgeScope>("project_wide");
  const [selectedModules, setSelectedModules] = useState<ModuleId[]>([]);
  const [selectedStages, setSelectedStages] = useState<number[]>([]);
  const [summary, setSummary] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [fileContent, setFileContent] = useState("");
  const [notice, setNotice] = useState<{ type: "ok" | "err"; msg: string } | null>(null);

  // Source Context editor fields
  const [businessDesc, setBusinessDesc] = useState("");
  const [coreProducts, setCoreProducts] = useState("");
  const [targetAudience, setTargetAudience] = useState("");
  const [uspProofs, setUspProofs] = useState("");
  const [negativeScope, setNegativeScope] = useState("");
  const [competitors, setCompetitors] = useState("");

  const isKbFile = item?.source_type === "kb_file" && Boolean(item.filename);
  const isSourceContext = item?.source_type === "source_context";

  const kbFileQuery = useQuery({
    queryKey: ["kb-file-detail", projectId, item?.filename],
    queryFn: () => api.getKBFileDetail(projectId!, item!.filename!),
    enabled: open && Boolean(projectId) && isKbFile,
  });

  const projectDetailQuery = useQuery({
    queryKey: ["project-detail", projectId],
    queryFn: () => api.getProject(projectId!),
    enabled: open && Boolean(projectId) && isSourceContext,
  });

  useEffect(() => {
    if (!item || !open) return;
    setTitle(item.title);
    setCategory(item.category);
    setScope(item.scope);
    setSelectedModules(item.modules);
    setSelectedStages(item.stages);
    setSummary(item.summary || "");
    setEnabled(item.enabled);
    setNotice(null);
  }, [item, open]);

  useEffect(() => {
    if (kbFileQuery.data) {
      setFileContent(kbFileQuery.data.content);
    }
  }, [kbFileQuery.data]);

  useEffect(() => {
    const sc = projectDetailQuery.data?.source_context;
    if (!sc) return;
    setBusinessDesc(sc.business_description || "");
    setCoreProducts((sc.core_products_services || []).join("\n"));
    setTargetAudience(sc.target_audience || "");
    setUspProofs((sc.usp_and_proofs || []).join("\n"));
    setNegativeScope((sc.negative_scope || []).join("\n"));
    setCompetitors((sc.competitor_domains || []).join("\n"));
  }, [projectDetailQuery.data]);

  const toggleModule = (modId: ModuleId) => {
    const mod = modules.find((m) => m.id === modId);
    if (!mod) return;
    const exists = selectedModules.includes(modId);
    if (exists) {
      setSelectedModules((prev) => prev.filter((m) => m !== modId));
      setSelectedStages((prev) => prev.filter((s) => !mod.stages.includes(s)));
    } else {
      setSelectedModules((prev) => [...prev, modId]);
      setSelectedStages((prev) => Array.from(new Set([...prev, ...mod.stages])).sort((a, b) => a - b));
    }
  };

  const toggleStage = (stageNum: number, modId: ModuleId) => {
    setSelectedStages((prev) => {
      const next = prev.includes(stageNum)
        ? prev.filter((s) => s !== stageNum)
        : [...prev, stageNum].sort((a, b) => a - b);
      // Sync module selection based on stages
      const mod = modules.find((m) => m.id === modId);
      if (mod) {
        const hasAny = mod.stages.some((s) => next.includes(s));
        setSelectedModules((mPrev) =>
          hasAny ? Array.from(new Set([...mPrev, modId])) : mPrev.filter((m) => m !== modId)
        );
      }
      return next;
    });
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!projectId || !item) return;
      if (isKbFile && item.filename) {
        await api.updateKBFile(projectId, item.filename, {
          content: item.editable ? fileContent : undefined,
          title: title.trim() || item.title,
          category,
          scope,
          modules: scope === "project_wide" ? ["module_1", "module_2", "module_3", "module_4"] : selectedModules,
          stages: scope === "project_wide" ? Array.from({ length: 20 }, (_, i) => i + 1) : selectedStages,
          summary: summary.trim(),
          enabled,
        });
      } else if (isSourceContext) {
        await api.updateProject(projectId, {
          source_context: {
            business_description: businessDesc.trim(),
            core_products_services: splitLines(coreProducts),
            target_audience: targetAudience.trim(),
            usp_and_proofs: splitLines(uspProofs),
            negative_scope: splitLines(negativeScope),
            competitor_domains: splitLines(competitors),
          },
        });
        await api.updateKnowledgeItemMetadata(projectId, item.id, {
          title: title.trim() || item.title,
          category,
          scope,
          modules: scope === "project_wide" ? ["module_1", "module_2", "module_3", "module_4"] : selectedModules,
          stages: scope === "project_wide" ? Array.from({ length: 20 }, (_, i) => i + 1) : selectedStages,
          summary: summary.trim(),
          enabled,
        });
      } else {
        await api.updateKnowledgeItemMetadata(projectId, item.id, {
          title: title.trim() || item.title,
          category,
          scope,
          modules: scope === "project_wide" ? ["module_1", "module_2", "module_3", "module_4"] : selectedModules,
          stages: scope === "project_wide" ? Array.from({ length: 20 }, (_, i) => i + 1) : selectedStages,
          summary: summary.trim(),
          enabled,
        });
      }
    },
    onSuccess: () => {
      setNotice({ type: "ok", msg: "Đã lưu thay đổi và cập nhật phạm vi áp dụng ngay lập tức." });
      onSaved();
    },
    onError: (err: Error) => {
      setNotice({ type: "err", msg: `Lưu thất bại: ${err.message}` });
    },
  });

  if (!item) return null;

  const stageNameMap = new Map(stages.map((s) => [s.stage_number, s.name]));

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={item.title}
      description={item.file_path ? `Nguồn: ${item.file_path}` : item.summary}
      maxWidthClass="max-w-4xl"
    >
      <div className="space-y-5">
        {notice && (
          <div
            className={cn(
              "flex items-center gap-2 rounded-xl border px-3.5 py-2.5 text-xs font-medium",
              notice.type === "ok"
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-rose-200 bg-rose-50 text-rose-700"
            )}
          >
            {notice.type === "ok" ? (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
            ) : (
              <XCircle className="h-4 w-4 shrink-0 text-rose-600" />
            )}
            <span>{notice.msg}</span>
          </div>
        )}

        {/* Section 1: Classification & Scope */}
        <div className="rounded-2xl border border-slate-200/90 bg-slate-50/70 p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-600">
              <Layers className="h-3.5 w-3.5 text-indigo-600" />
              Phân loại &amp; Phạm vi áp dụng
            </h4>
            <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
                className="h-4 w-4 rounded accent-indigo-600"
              />
              Đang bật (AI được phép sử dụng)
            </label>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Tên hiển thị</label>
              <Input value={title} onChange={(e) => setTitle(e.target.value)} />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Phân loại</label>
              <Select
                value={category}
                onChange={(e) => setCategory(e.target.value as KnowledgeCategory)}
              >
                <option value="knowledge">Tri thức (Knowledge)</option>
                <option value="skill">Kỹ năng (Skill)</option>
                <option value="rule">Quy tắc (Rule)</option>
                <option value="input_data">Thông tin nạp vào</option>
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Phạm vi dùng</label>
              <Select
                value={scope}
                onChange={(e) => setScope(e.target.value as KnowledgeScope)}
              >
                <option value="project_wide">Toàn dự án (Mọi Module &amp; Chặng)</option>
                <option value="scoped">Dùng riêng cho Module / Chặng cụ thể</option>
              </Select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Mô tả ngắn / Mục đích dùng</label>
            <Input
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              placeholder="Mô tả ngắn gọn nội dung và cách AI nên dùng mục này..."
            />
          </div>

          {scope === "project_wide" ? (
            <div className="flex items-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50/70 px-3.5 py-2.5 text-xs text-indigo-800">
              <Globe2 className="h-4 w-4 shrink-0 text-indigo-600" />
              Mục này đang được gắn phạm vi <strong>Toàn dự án</strong> — tự động nạp vào tất cả các Module và Chặng (1 → 20).
            </div>
          ) : (
            <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-3.5">
              <p className="text-xs font-semibold text-slate-700">
                Chọn Module &amp; Chặng áp dụng riêng:
              </p>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {modules.map((mod) => {
                  const modChecked = selectedModules.includes(mod.id);
                  return (
                    <div
                      key={mod.id}
                      className={cn(
                        "rounded-xl border p-3 transition",
                        modChecked
                          ? "border-indigo-200 bg-indigo-50/30"
                          : "border-slate-200/80 bg-slate-50/40"
                      )}
                    >
                      <label className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-slate-900">
                        <input
                          type="checkbox"
                          checked={modChecked}
                          onChange={() => toggleModule(mod.id)}
                          className="h-3.5 w-3.5 accent-indigo-600"
                        />
                        {mod.name}
                      </label>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {mod.stages.map((sNum) => {
                          const active = selectedStages.includes(sNum);
                          const sName = stageNameMap.get(sNum);
                          return (
                            <button
                              key={sNum}
                              type="button"
                              title={sName ? `Chặng ${sNum}: ${sName}` : `Chặng ${sNum}`}
                              onClick={() => toggleStage(sNum, mod.id)}
                              className={cn(
                                "rounded-lg border px-2 py-0.5 text-[11px] font-medium transition",
                                active
                                  ? "border-indigo-500 bg-indigo-600 text-white"
                                  : "border-slate-200 bg-white text-slate-600 hover:border-indigo-300"
                              )}
                            >
                              Chặng {sNum}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Section 2: Content Editor (for KB files or Source Context) */}
        {isKbFile && (
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <label className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-600">
                <FileText className="h-3.5 w-3.5 text-indigo-600" />
                Nội dung tài liệu ({item.filename})
              </label>
              {kbFileQuery.data?.is_binary_extracted && (
                <Badge variant="warning">PDF chỉ xem văn bản trích xuất (không sửa trực tiếp)</Badge>
              )}
            </div>
            {kbFileQuery.isLoading ? (
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-8 text-center text-xs text-slate-500">
                Đang tải nội dung tài liệu...
              </div>
            ) : (
              <Textarea
                rows={14}
                value={fileContent}
                readOnly={!item.editable}
                onChange={(e) => setFileContent(e.target.value)}
                className="font-mono text-xs leading-relaxed"
                placeholder="Nhập nội dung Markdown / văn bản..."
              />
            )}
          </div>
        )}

        {isSourceContext && (
          <div className="space-y-3 rounded-2xl border border-slate-200/90 bg-white p-4">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-600">
              Nội dung Hồ sơ doanh nghiệp (source_context.yaml)
            </h4>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Mô tả doanh nghiệp</label>
              <Textarea rows={3} value={businessDesc} onChange={(e) => setBusinessDesc(e.target.value)} />
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Sản phẩm / Dịch vụ cốt lõi (mỗi dòng 1 mục)
                </label>
                <Textarea rows={4} value={coreProducts} onChange={(e) => setCoreProducts(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Đối tượng khách hàng mục tiêu
                </label>
                <Textarea rows={4} value={targetAudience} onChange={(e) => setTargetAudience(e.target.value)} />
              </div>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Lợi thế cạnh tranh / USP (mỗi dòng 1 mục)
                </label>
                <Textarea rows={3} value={uspProofs} onChange={(e) => setUspProofs(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Phạm vi loại trừ (Negative Scope)
                </label>
                <Textarea rows={3} value={negativeScope} onChange={(e) => setNegativeScope(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Tên miền đối thủ (mỗi dòng 1 domain)
                </label>
                <Textarea rows={3} value={competitors} onChange={(e) => setCompetitors(e.target.value)} />
              </div>
            </div>
          </div>
        )}

        <div className="flex items-center justify-end gap-2 border-t border-slate-200 pt-4">
          <Button variant="outline" onClick={onClose}>
            Đóng
          </Button>
          <Button onClick={() => saveMutation.mutate()} disabled={saveMutation.isPending}>
            <Save className="h-4 w-4" />
            {saveMutation.isPending ? "Đang lưu..." : "Lưu thay đổi"}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
