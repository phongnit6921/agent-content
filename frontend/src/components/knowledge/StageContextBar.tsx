import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cpu,
  Globe2,
  Layers,
  Save,
  XCircle,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input, Select } from "@/components/ui/input";
import { KnowledgeItemModal, CATEGORY_META } from "@/components/knowledge/KnowledgeItemModal";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import type {
  AIProviderName,
  KnowledgeHubItem,
  ModuleId,
  StageAIModelInfo,
} from "@/types/api";

interface StageContextBarProps {
  projectId: string | null;
  moduleId: ModuleId;
  stages: number[];
  stageLabel: string;
  onNavigateToSettings?: () => void;
  defaultExpanded?: boolean;
}

function formatProviderDisplay(provider: string): string {
  if (provider === "gemini" || provider === "gemini_imagen") return "Gemini";
  if (provider === "codex" || provider === "openai_dalle") return "Codex / OpenAI";
  return provider;
}

export function StageContextBar({
  projectId,
  moduleId,
  stages,
  stageLabel,
  onNavigateToSettings,
  defaultExpanded = false,
}: StageContextBarProps) {
  const qc = useQueryClient();
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [inspectItem, setInspectItem] = useState<KnowledgeHubItem | null>(null);
  const [editingAI, setEditingAI] = useState<StageAIModelInfo | null>(null);

  const hubQuery = useQuery({
    queryKey: ["knowledge-hub", projectId],
    queryFn: () => api.getKnowledgeHub(projectId!),
    enabled: Boolean(projectId),
    staleTime: 15_000,
  });

  const aiConfigQuery = useQuery({
    queryKey: ["ai-config", projectId],
    queryFn: () => api.getAIConfig(projectId),
    enabled: Boolean(editingAI),
  });

  const { activeModels, scopedItems, globalItems } = useMemo(() => {
    const hub = hubQuery.data;
    if (!hub) return { activeModels: [], scopedItems: [], globalItems: [] };

    const stageSet = new Set(stages);
    const matchingStages = hub.stages.filter(
      (s) => s.module_id === moduleId && stageSet.has(s.stage_number)
    );

    const modelMap = new Map<string, StageAIModelInfo>();
    const appliedIds = new Set<string>();
    for (const st of matchingStages) {
      for (const m of st.ai_models) {
        if (!modelMap.has(m.task_key)) modelMap.set(m.task_key, m);
      }
      for (const id of st.applied_item_ids) {
        appliedIds.add(id);
      }
    }

    const appliedItems = hub.items.filter((it) => appliedIds.has(it.id));
    const scoped = appliedItems.filter((it) => it.scope === "scoped");
    const global = appliedItems.filter((it) => it.scope === "project_wide");

    return {
      activeModels: Array.from(modelMap.values()),
      scopedItems: scoped,
      globalItems: global,
    };
  }, [hubQuery.data, moduleId, stages]);

  if (!projectId) return null;

  const totalItems = scopedItems.length + globalItems.length;
  const visibleModels = expanded ? activeModels : activeModels.slice(0, 2);
  const hiddenModelCount = Math.max(0, activeModels.length - visibleModels.length);

  return (
    <>
      <div className="rounded-xl border border-slate-200/90 bg-white/95 px-3.5 py-2 shadow-2xs">
        {/* Compact Single-Line Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <span className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-indigo-50 px-2.5 py-1 text-[11px] font-semibold text-indigo-700 ring-1 ring-inset ring-indigo-200/70">
              <Cpu className="h-3.5 w-3.5 text-indigo-600" />
              {stageLabel}
            </span>

            {activeModels.length > 0 ? (
              <div className="flex flex-wrap items-center gap-1.5">
                {visibleModels.map((m) => (
                  <button
                    key={m.task_key}
                    type="button"
                    onClick={() => setEditingAI(m)}
                    title={`Bấm để xem & đổi mô hình AI cho "${m.label}"`}
                    className="group inline-flex items-center gap-1.5 rounded-lg border border-slate-200/90 bg-slate-50/70 px-2 py-0.5 text-[11px] font-medium text-slate-700 transition hover:border-indigo-300 hover:bg-indigo-50/60"
                  >
                    <Bot className="h-3 w-3 shrink-0 text-indigo-600" />
                    <span className="hidden text-slate-500 xl:inline">{m.label}:</span>
                    <strong className="font-semibold text-indigo-700">
                      {formatProviderDisplay(m.provider)}
                    </strong>
                    <code className="rounded bg-white px-1 py-0.5 text-[10px] text-slate-600 ring-1 ring-slate-200/70">
                      {m.model}
                    </code>
                  </button>
                ))}
                {!expanded && hiddenModelCount > 0 && (
                  <button
                    type="button"
                    onClick={() => setExpanded(true)}
                    className="rounded-lg border border-dashed border-slate-300 px-2 py-0.5 text-[11px] font-medium text-slate-500 hover:border-indigo-300 hover:text-indigo-700"
                  >
                    +{hiddenModelCount} AI khác
                  </button>
                )}
              </div>
            ) : (
              <span className="text-[11px] text-slate-500">
                Xử lý tự động bằng code (0-token / không gọi LLM)
              </span>
            )}
          </div>

          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className={cn(
              "inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition",
              expanded
                ? "border-indigo-200 bg-indigo-50 text-indigo-700"
                : "border-slate-200 bg-white text-slate-600 hover:border-indigo-300 hover:text-indigo-700"
            )}
          >
            <Layers className="h-3.5 w-3.5 text-indigo-500" />
            <span>{totalItems} tri thức &amp; rule</span>
            {expanded ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </button>
        </div>

        {/* Collapsible Details Panel — hidden by default so main workspace stays above the fold */}
        {expanded && totalItems > 0 && (
          <div className="mt-2.5 space-y-2 border-t border-slate-100 pt-2.5 animate-fade-in">
            {scopedItems.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[10.5px] font-semibold uppercase tracking-wide text-slate-400">
                  Dùng riêng chặng:
                </span>
                {scopedItems.map((it) => {
                  const meta = CATEGORY_META[it.category];
                  const Icon = meta.icon;
                  return (
                    <button
                      key={it.id}
                      type="button"
                      onClick={() => setInspectItem(it)}
                      title={`${meta.label} (Dùng riêng) — ${it.summary}\nBấm để xem chi tiết & sửa`}
                      className={cn(
                        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition hover:shadow-2xs hover:brightness-95",
                        meta.color
                      )}
                    >
                      <Icon className="h-3 w-3 shrink-0" />
                      <span className="max-w-[200px] truncate">{it.title}</span>
                    </button>
                  );
                })}
              </div>
            )}

            {globalItems.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[10.5px] font-semibold uppercase tracking-wide text-slate-400">
                  Toàn dự án:
                </span>
                {globalItems.map((it) => {
                  const meta = CATEGORY_META[it.category];
                  return (
                    <button
                      key={it.id}
                      type="button"
                      onClick={() => setInspectItem(it)}
                      title={`${meta.label} (Toàn dự án) — ${it.summary}\nBấm để xem chi tiết & sửa`}
                      className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50/70 px-2.5 py-0.5 text-[11px] font-medium text-slate-600 transition hover:border-indigo-300 hover:bg-indigo-50/50 hover:text-indigo-700"
                    >
                      <Globe2 className="h-3 w-3 shrink-0 text-slate-400" />
                      <span className="max-w-[180px] truncate">{it.title}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Click-to-Inspect & Edit Knowledge/Skill/Rule Modal */}
      <KnowledgeItemModal
        open={Boolean(inspectItem)}
        onClose={() => setInspectItem(null)}
        projectId={projectId}
        item={inspectItem}
        modules={hubQuery.data?.modules}
        stages={hubQuery.data?.stages}
        onNavigateToSettings={onNavigateToSettings}
      />

      {/* Quick Inline AI Model Editor Dialog */}
      {editingAI && (
        <QuickAIModelDialog
          open={Boolean(editingAI)}
          onClose={() => setEditingAI(null)}
          projectId={projectId}
          aiModel={editingAI}
          aiConfig={aiConfigQuery.data}
          onNavigateToSettings={onNavigateToSettings}
          onSaved={() => {
            qc.invalidateQueries({ queryKey: ["knowledge-hub", projectId] });
            qc.invalidateQueries({ queryKey: ["ai-config"] });
          }}
        />
      )}
    </>
  );
}

function QuickAIModelDialog({
  open,
  onClose,
  projectId,
  aiModel,
  aiConfig,
  onNavigateToSettings,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  projectId: string | null;
  aiModel: StageAIModelInfo;
  aiConfig: Awaited<ReturnType<typeof api.getAIConfig>> | undefined;
  onNavigateToSettings?: () => void;
  onSaved: () => void;
}) {
  const [provider, setProvider] = useState<string>(aiModel.provider);
  const [model, setModel] = useState<string>(aiModel.model);
  const [temperature, setTemperature] = useState<string>(
    aiModel.temperature !== null && aiModel.temperature !== undefined
      ? String(aiModel.temperature)
      : "0.3"
  );
  const [notice, setNotice] = useState<{ type: "ok" | "err"; msg: string } | null>(null);

  const availableModels = useMemo(() => {
    if (!aiConfig) return [model];
    if (aiModel.is_image_model) {
      const list =
        provider === "gemini_imagen"
          ? aiConfig.available_image_models?.gemini_imagen || []
          : aiConfig.available_image_models?.openai_dalle || [];
      return Array.from(new Set([model, ...list].filter(Boolean)));
    }
    const isEmb = aiModel.task_key === "embeddings";
    const provKey = provider as AIProviderName;
    const list = isEmb
      ? aiConfig.available_embedding_models?.[provKey] || []
      : aiConfig.available_models?.[provKey] || [];
    return Array.from(new Set([model, ...list].filter(Boolean)));
  }, [aiConfig, aiModel, provider, model]);

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (aiModel.is_image_model) {
        const imgProvider = provider as "gemini_imagen" | "openai_dalle";
        return api.updateAIConfig({
          project_id: projectId,
          image_generation: {
            provider: imgProvider,
            ...(imgProvider === "gemini_imagen"
              ? { gemini_model: model }
              : { openai_model: model }),
          },
        });
      }
      return api.updateAIConfig({
        project_id: projectId,
        tasks: {
          [aiModel.task_key]: {
            provider: provider as AIProviderName,
            model,
            temperature: Number(temperature) || 0,
          },
        },
      });
    },
    onSuccess: () => {
      setNotice({
        type: "ok",
        msg: `Đã cập nhật mô hình AI (${formatProviderDisplay(provider)} · ${model}) cho tác vụ này.`,
      });
      onSaved();
    },
    onError: (err: Error) => {
      setNotice({ type: "err", msg: `Lỗi cập nhật AI: ${err.message}` });
    },
  });

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Cấu hình AI · ${aiModel.label}`}
      description={aiModel.note || "Xem và đổi nhanh mô hình AI phụ trách chặng này."}
      maxWidthClass="max-w-lg"
    >
      <div className="space-y-4">
        {notice && (
          <div
            className={cn(
              "flex items-center gap-2 rounded-xl border px-3 py-2 text-xs font-medium",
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

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Nhà cung cấp AI</label>
            <Select
              value={provider}
              onChange={(e) => {
                const nextProv = e.target.value;
                setProvider(nextProv);
                if (aiConfig) {
                  if (aiModel.is_image_model) {
                    const nextList =
                      nextProv === "gemini_imagen"
                        ? aiConfig.available_image_models?.gemini_imagen || []
                        : aiConfig.available_image_models?.openai_dalle || [];
                    if (nextList[0]) setModel(nextList[0]);
                  } else {
                    const nextList =
                      aiModel.task_key === "embeddings"
                        ? aiConfig.available_embedding_models?.[nextProv as AIProviderName] || []
                        : aiConfig.available_models?.[nextProv as AIProviderName] || [];
                    if (nextList[0]) setModel(nextList[0]);
                  }
                }
              }}
            >
              {aiModel.is_image_model ? (
                <>
                  <option value="gemini_imagen">Google Gemini (Imagen / Nano Banana)</option>
                  <option value="openai_dalle">OpenAI Codex (GPT Image)</option>
                </>
              ) : (
                <>
                  <option value="gemini">Google Gemini / Antigravity</option>
                  <option value="codex">OpenAI ChatGPT / Codex</option>
                </>
              )}
            </Select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Mô hình (Model)</label>
            <Select value={model} onChange={(e) => setModel(e.target.value)}>
              {availableModels.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </Select>
          </div>
        </div>

        {!aiModel.is_image_model && aiModel.task_key !== "embeddings" && (
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Độ sáng tạo (Temperature: 0.0 – 1.0)
            </label>
            <Input
              type="number"
              min="0"
              max="1"
              step="0.1"
              value={temperature}
              onChange={(e) => setTemperature(e.target.value)}
            />
          </div>
        )}

        <div className="flex items-center justify-between border-t border-slate-100 pt-3">
          {onNavigateToSettings ? (
            <button
              type="button"
              onClick={() => {
                onClose();
                onNavigateToSettings();
              }}
              className="text-xs font-medium text-indigo-600 hover:underline"
            >
              Mở trang Cài đặt AI đầy đủ →
            </button>
          ) : (
            <span />
          )}
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={onClose}>
              Đóng
            </Button>
            <Button size="sm" onClick={() => saveMutation.mutate()} disabled={saveMutation.isPending}>
              <Save className="h-3.5 w-3.5" />
              {saveMutation.isPending ? "Đang lưu..." : "Lưu cấu hình AI"}
            </Button>
          </div>
        </div>
      </div>
    </Dialog>
  );
}
