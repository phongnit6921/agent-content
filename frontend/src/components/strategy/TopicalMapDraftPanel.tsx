import { displayLabel } from "@/lib/labels";
import React, { useEffect, useMemo, useState } from "react";
import {
  CheckCircle2,
  Edit3,
  Layers,
  Play,
  Plus,
  Save,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select, Textarea } from "@/components/ui/input";
import { formatDateTime } from "@/lib/utils";
import type {
  TopicalCluster,
  TopicalMapDraft,
  TopicalMapDraftUpdatePayload,
} from "@/types/api";

interface TopicalMapDraftPanelProps {
  draft: TopicalMapDraft | null;
  checkpointApproved: boolean;
  isSaving: boolean;
  isApproving: boolean;
  isRunningStrategy: boolean;
  onSaveDraft: (
    payload: TopicalMapDraftUpdatePayload,
    opts?: { rerunFromStage3?: boolean }
  ) => void;
  onApproveCp1: () => void;
  onRunFromStage1: () => void;
  onRunFromStage3?: (opts?: { pauseAfterStage3?: boolean }) => void;
}

interface EditableCluster {
  cluster_id: string;
  cluster_name: string;
  section: "CORE" | "OUTER";
  pillar_type: "COMMERCIAL_PILLAR" | "GUIDE_PILLAR";
  pillar_topic: string;
  seed_keywords_text: string;
  planned_subtopics_text: string;
}

function toEditableClusters(clusters: TopicalCluster[]): EditableCluster[] {
  return clusters.map((c) => ({
    cluster_id: c.cluster_id,
    cluster_name: c.cluster_name,
    section: c.section,
    pillar_type:
      c.pillar_type === "GUIDE_PILLAR" ? "GUIDE_PILLAR" : "COMMERCIAL_PILLAR",
    pillar_topic: c.pillar_topic,
    seed_keywords_text: c.seed_keywords.join("\n"),
    planned_subtopics_text: c.planned_subtopics.join("\n"),
  }));
}

function toPayloadClusters(items: EditableCluster[]): TopicalCluster[] {
  return items.map((c) => ({
    cluster_id: c.cluster_id.trim(),
    cluster_name: c.cluster_name.trim(),
    section: c.section,
    pillar_type: c.pillar_type,
    pillar_topic: c.pillar_topic.trim(),
    seed_keywords: c.seed_keywords_text
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean),
    planned_subtopics: c.planned_subtopics_text
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean),
  }));
}

export function TopicalMapDraftPanel({
  draft,
  checkpointApproved,
  isSaving,
  isApproving,
  isRunningStrategy,
  onSaveDraft,
  onApproveCp1,
  onRunFromStage1,
  onRunFromStage3,
}: TopicalMapDraftPanelProps) {
  const [editMode, setEditMode] = useState(false);
  const [search, setSearch] = useState("");
  const [sectionFilter, setSectionFilter] = useState<"ALL" | "CORE" | "OUTER">("ALL");

  const [centralEntity, setCentralEntity] = useState("");
  const [centralIntent, setCentralIntent] = useState("");
  const [editableClusters, setEditableClusters] = useState<EditableCluster[]>([]);

  useEffect(() => {
    if (!draft) return;
    setCentralEntity(draft.central_entity);
    setCentralIntent(draft.central_search_intent);
    setEditableClusters(toEditableClusters(draft.clusters));
  }, [draft]);

  const stats = useMemo(() => {
    const clusters = draft?.clusters || [];
    const core = clusters.filter((c) => c.section === "CORE").length;
    const outer = clusters.filter((c) => c.section === "OUTER").length;
    const totalSeeds = clusters.reduce((acc, c) => acc + c.seed_keywords.length, 0);
    const totalSubtopics = clusters.reduce((acc, c) => acc + c.planned_subtopics.length, 0);
    return { total: clusters.length, core, outer, totalSeeds, totalSubtopics };
  }, [draft]);

  const filteredClusters = useMemo(() => {
    const clusters = draft?.clusters || [];
    const q = search.trim().toLowerCase();
    return clusters.filter((c) => {
      if (sectionFilter !== "ALL" && c.section !== sectionFilter) return false;
      if (!q) return true;
      return (
        c.cluster_name.toLowerCase().includes(q) ||
        c.cluster_id.toLowerCase().includes(q) ||
        c.pillar_topic.toLowerCase().includes(q) ||
        c.seed_keywords.some((k) => k.toLowerCase().includes(q)) ||
        c.planned_subtopics.some((s) => s.toLowerCase().includes(q))
      );
    });
  }, [draft, search, sectionFilter]);

  if (!draft) {
    return (
      <Card>
        <CardContent className="flex flex-col items-center justify-center py-14 text-center">
          <Sparkles className="mb-3 h-9 w-9 text-slate-300" />
          <p className="text-sm font-semibold text-slate-800">
            Chưa có bản nháp Bản đồ chủ đề (Điểm duyệt 1 — Chặng 2)
          </p>
          <p className="mt-1 max-w-md text-xs text-slate-500">
            Hãy chạy Phân hệ chiến lược (Chặng 1 → 6) để hệ thống sinh Chủ thể trung tâm, Cụm chủ đề,
            Từ khóa gốc và Chủ đề nhánh cho dự án này.
          </p>
          <Button
            size="sm"
            className="mt-4"
            onClick={onRunFromStage1}
            disabled={isRunningStrategy}
          >
            <Play className="h-3.5 w-3.5" />
            Chạy Phân hệ chiến lược ngay
          </Button>
        </CardContent>
      </Card>
    );
  }

  const handleEnterEdit = () => {
    setCentralEntity(draft.central_entity);
    setCentralIntent(draft.central_search_intent);
    setEditableClusters(toEditableClusters(draft.clusters));
    setEditMode(true);
  };

  const handleUpdateCluster = (idx: number, patch: Partial<EditableCluster>) => {
    setEditableClusters((prev) =>
      prev.map((item, i) => (i === idx ? { ...item, ...patch } : item))
    );
  };

  const handleAddCluster = () => {
    setEditableClusters((prev) => [
      ...prev,
      {
        cluster_id: "",
        cluster_name: "Cụm chủ đề mới",
        section: "CORE",
        pillar_type: "COMMERCIAL_PILLAR",
        pillar_topic: "",
        seed_keywords_text: "",
        planned_subtopics_text: "",
      },
    ]);
  };

  const handleRemoveCluster = (idx: number) => {
    setEditableClusters((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleSave = (rerunFromStage3 = false) => {
    if (!centralEntity.trim() || !centralIntent.trim()) return;
    onSaveDraft(
      {
        central_entity: centralEntity.trim(),
        central_search_intent: centralIntent.trim(),
        clusters: toPayloadClusters(editableClusters),
        reset_approval: true,
      },
      { rerunFromStage3 }
    );
    setEditMode(false);
  };

  return (
    <div className="space-y-4">
      {/* Central Entity & CP1 Control Card */}
      <Card className="border-slate-200">
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <CardTitle className="text-base">
                  Điểm duyệt 1 — Bản nháp Bản đồ chủ đề (Chặng 2)
                </CardTitle>
                <Badge variant={checkpointApproved ? "success" : "warning"}>
                  {checkpointApproved ? "Điểm duyệt 1 đã duyệt" : "Chờ duyệt Điểm duyệt 1"}
                </Badge>
              </div>
              <CardDescription>
                Khung chiến lược gốc (Chủ thể trung tâm, cụm chủ đề Chủ đề cốt lõi/Chủ đề mở rộng, Từ khóa gốc &
                Chủ đề nhánh) dùng làm đầu vào cho Chặng 3 → 6. Tạo lúc{" "}
                {formatDateTime(draft.generated_at)}.
              </CardDescription>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {!editMode ? (
                <>
                  <Button size="sm" variant="outline" onClick={handleEnterEdit}>
                    <Edit3 className="h-3.5 w-3.5" />
                    Chỉnh sửa Điểm duyệt 1
                  </Button>
                  <Button
                    size="sm"
                    variant={checkpointApproved ? "secondary" : "success"}
                    disabled={checkpointApproved || isApproving}
                    onClick={onApproveCp1}
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    {checkpointApproved ? "Đã duyệt Điểm duyệt 1" : "Duyệt Điểm duyệt 1"}
                  </Button>
                  {onRunFromStage3 && (
                    <>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={isRunningStrategy}
                        onClick={() => onRunFromStage3({ pauseAfterStage3: true })}
                        title="Chạy Chặng 3 để lấy danh sách từ khóa CSV rồi tạm dừng cho bạn tra lượng tìm kiếm / độ khó từ khóa"
                      >
                        <Play className="h-3.5 w-3.5" />
                        Chạy Chặng 3 (lấy CSV)
                      </Button>
                      <Button
                        size="sm"
                        variant="default"
                        disabled={isRunningStrategy}
                        onClick={() => onRunFromStage3({ pauseAfterStage3: false })}
                      >
                        <Play className="h-3.5 w-3.5" />
                        Chạy tiếp Chặng 3 → 6
                      </Button>
                    </>
                  )}
                </>
              ) : (
                <>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setEditMode(false)}
                    disabled={isSaving}
                  >
                    <X className="h-3.5 w-3.5" />
                    Hủy
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => handleSave(false)}
                    disabled={isSaving || !centralEntity.trim() || !centralIntent.trim()}
                  >
                    <Save className="h-3.5 w-3.5" />
                    {isSaving ? "Đang lưu..." : "Lưu thay đổi Điểm duyệt 1"}
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => handleSave(true)}
                    disabled={
                      isSaving ||
                      isRunningStrategy ||
                      !centralEntity.trim() ||
                      !centralIntent.trim()
                    }
                  >
                    <Play className="h-3.5 w-3.5" />
                    Lưu & Chạy lại Chặng 3 → 6
                  </Button>
                </>
              )}
            </div>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {!editMode ? (
            <>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Chủ thể trung tâm (Thực thể trung tâm)
                  </p>
                  <p className="mt-1 text-sm font-semibold text-slate-900">
                    {draft.central_entity}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Nhu cầu tìm kiếm cốt lõi
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-slate-700">
                    {draft.central_search_intent}
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
                <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
                  <p className="text-[11px] text-slate-500">Tổng Cụm chủ đề</p>
                  <p className="text-lg font-bold text-slate-900">{stats.total}</p>
                </div>
                <div className="rounded-lg border border-blue-200 bg-blue-50/40 px-3 py-2">
                  <p className="text-[11px] text-blue-700">Cụm chủ đề cốt lõi</p>
                  <p className="text-lg font-bold text-blue-900">{stats.core}</p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50/60 px-3 py-2">
                  <p className="text-[11px] text-slate-600">Cụm chủ đề mở rộng</p>
                  <p className="text-lg font-bold text-slate-800">{stats.outer}</p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
                  <p className="text-[11px] text-slate-500">Từ khóa gốc</p>
                  <p className="text-lg font-bold text-slate-900">{stats.totalSeeds}</p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
                  <p className="text-[11px] text-slate-500">Planned Chủ đề nhánh</p>
                  <p className="text-lg font-bold text-slate-900">{stats.totalSubtopics}</p>
                </div>
              </div>
            </>
          ) : (
            <div className="space-y-3 rounded-xl border border-blue-200 bg-blue-50/30 p-4">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Chủ thể trung tâm (Thực thể trung tâm)
                </label>
                <Input
                  value={centralEntity}
                  onChange={(e) => setCentralEntity(e.target.value)}
                  placeholder="VD: Thương hiệu / Doanh nghiệp của bạn"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Nhu cầu tìm kiếm cốt lõi
                </label>
                <Textarea
                  rows={2}
                  value={centralIntent}
                  onChange={(e) => setCentralIntent(e.target.value)}
                  placeholder="Mô tả ý định tìm kiếm trọng tâm của website..."
                />
              </div>
              <p className="text-[11px] text-blue-800">
                Mẹo: Sau khi thêm/sửa cụm chủ đề hoặc Từ khóa gốc, bấm{" "}
                <strong>"Lưu &amp; Chạy lại Chặng 3 → 6"</strong> để hệ thống tự quét lại bộ từ
                khóa và Kế hoạch nội dung theo khung mới.
              </p>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Filter bar (read mode) or Add Cluster button (edit mode) */}
      {!editMode ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative w-72">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
              <Input
                className="pl-8 text-xs"
                placeholder="Tìm cụm chủ đề, seed keyword, subtopic..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <Select
              className="w-40"
              value={sectionFilter}
              onChange={(e) =>
                setSectionFilter(e.target.value as "ALL" | "CORE" | "OUTER")
              }
            >
              <option value="ALL">Nhóm chủ đề: Tất cả</option>
              <option value="CORE">Chủ đề cốt lõi</option>
              <option value="OUTER">Chủ đề mở rộng</option>
            </Select>
          </div>
          <span className="text-xs text-slate-500">
            Đang hiển thị {filteredClusters.length}/{draft.clusters.length} cụm chủ đề
          </span>
        </div>
      ) : (
        <div className="flex items-center justify-between">
          <p className="text-xs font-semibold text-slate-700">
            Danh sách Cụm chủ đề ({editableClusters.length} cụm)
          </p>
          <Button size="sm" variant="outline" onClick={handleAddCluster}>
            <Plus className="h-3.5 w-3.5" />
            Thêm Cụm chủ đề
          </Button>
        </div>
      )}

      {/* Cluster Cards */}
      {!editMode ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {filteredClusters.map((cluster, idx) => (
            <Card key={cluster.cluster_id} className="flex flex-col">
              <CardHeader className="pb-2.5">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-900 text-[10px] font-bold text-white">
                        {idx + 1}
                      </span>
                      <CardTitle className="text-sm">{cluster.cluster_name}</CardTitle>
                    </div>
                    <p className="mt-1 font-mono text-[11px] text-slate-400">
                      {cluster.cluster_id}
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Badge variant={cluster.section === "CORE" ? "info" : "secondary"}>
                      {displayLabel(cluster.section)}
                    </Badge>
                    <Badge variant="outline">{cluster.pillar_type}</Badge>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="flex-1 space-y-3 pt-0 text-xs">
                <div className="rounded-lg border border-blue-100 bg-blue-50/40 p-2.5">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-blue-700">
                    Pillar Topic
                  </p>
                  <p className="mt-0.5 font-medium text-slate-900">{cluster.pillar_topic}</p>
                </div>

                <div>
                  <p className="mb-1.5 text-[11px] font-semibold text-slate-600">
                    Từ khóa gốc ({cluster.seed_keywords.length})
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {cluster.seed_keywords.map((kw) => (
                      <span
                        key={kw}
                        className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] text-slate-700"
                      >
                        {kw}
                      </span>
                    ))}
                  </div>
                </div>

                <div>
                  <p className="mb-1.5 text-[11px] font-semibold text-slate-600">
                    Planned Chủ đề nhánh ({cluster.planned_subtopics.length})
                  </p>
                  <ol className="list-decimal space-y-1 pl-4 text-slate-700">
                    {cluster.planned_subtopics.map((st, i) => (
                      <li key={i} className="leading-snug">
                        {st}
                      </li>
                    ))}
                  </ol>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : (
        <div className="space-y-4">
          {editableClusters.map((cl, idx) => (
            <Card key={`${cl.cluster_id}-${idx}`} className="border-slate-300">
              <CardHeader className="pb-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Layers className="h-4 w-4 text-blue-600" />
                    <CardTitle className="text-sm">
                      Cluster #{idx + 1}: {cl.cluster_name || "(Chưa đặt tên)"}
                    </CardTitle>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    className="border-rose-200 text-rose-700 hover:bg-rose-50"
                    onClick={() => handleRemoveCluster(idx)}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Xóa cụm
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
                  <div className="md:col-span-2">
                    <label className="mb-1 block font-medium text-slate-600">Tên cụm</label>
                    <Input
                      value={cl.cluster_name}
                      onChange={(e) =>
                        handleUpdateCluster(idx, { cluster_name: e.target.value })
                      }
                    />
                  </div>
                  <div>
                    <label className="mb-1 block font-medium text-slate-600">Nhóm chủ đề</label>
                    <Select
                      value={cl.section}
                      onChange={(e) =>
                        handleUpdateCluster(idx, {
                          section: e.target.value as "CORE" | "OUTER",
                        })
                      }
                    >
                      <option value="CORE">Chủ đề cốt lõi</option>
                      <option value="OUTER">Chủ đề mở rộng</option>
                    </Select>
                  </div>
                  <div>
                    <label className="mb-1 block font-medium text-slate-600">Pillar Type</label>
                    <Select
                      value={cl.pillar_type}
                      onChange={(e) =>
                        handleUpdateCluster(idx, {
                          pillar_type: e.target.value as
                            | "COMMERCIAL_PILLAR"
                            | "GUIDE_PILLAR",
                        })
                      }
                    >
                      <option value="COMMERCIAL_PILLAR">COMMERCIAL_PILLAR</option>
                      <option value="GUIDE_PILLAR">GUIDE_PILLAR</option>
                    </Select>
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  <div>
                    <label className="mb-1 block font-medium text-slate-600">
                      Cluster ID (để trống tự sinh)
                    </label>
                    <Input
                      className="font-mono text-xs"
                      value={cl.cluster_id}
                      onChange={(e) =>
                        handleUpdateCluster(idx, { cluster_id: e.target.value })
                      }
                      placeholder="cluster_core_..."
                    />
                  </div>
                  <div className="md:col-span-2">
                    <label className="mb-1 block font-medium text-slate-600">Pillar Topic</label>
                    <Input
                      value={cl.pillar_topic}
                      onChange={(e) =>
                        handleUpdateCluster(idx, { pillar_topic: e.target.value })
                      }
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div>
                    <label className="mb-1 block font-medium text-slate-600">
                      Từ khóa gốc (mỗi dòng 1 từ khóa)
                    </label>
                    <Textarea
                      rows={5}
                      value={cl.seed_keywords_text}
                      onChange={(e) =>
                        handleUpdateCluster(idx, { seed_keywords_text: e.target.value })
                      }
                    />
                  </div>
                  <div>
                    <label className="mb-1 block font-medium text-slate-600">
                      Planned Chủ đề nhánh (mỗi dòng 1 chủ đề con)
                    </label>
                    <Textarea
                      rows={5}
                      value={cl.planned_subtopics_text}
                      onChange={(e) =>
                        handleUpdateCluster(idx, {
                          planned_subtopics_text: e.target.value,
                        })
                      }
                    />
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
