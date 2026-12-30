import { displayLabel } from "@/lib/labels";
import React, { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Download,
  Edit3,
  ExternalLink,
  Eye,
  FolderTree,
  GitMerge,
  KeyRound,
  Layers,
  Link2,
  Loader2,
  Map as MapIcon,
  Play,
  RefreshCw,
  Search,
  Send,
  Table as TableIcon,
  Terminal,
  Trash2,
  Upload,
  X,
  XCircle,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { MergeReviewPanel } from "@/components/strategy/MergeReviewPanel";
import { RoadmapNodeDialog } from "@/components/strategy/RoadmapNodeDialog";
import { URLCoveragePanel } from "@/components/strategy/URLCoveragePanel";
import { TopicalMapDraftPanel } from "@/components/strategy/TopicalMapDraftPanel";
import { StageContextBar } from "@/components/knowledge/StageContextBar";
import { ModuleResetDialog } from "@/components/projects/ModuleResetDialog";
import { api } from "@/lib/api";
import { cn, formatNumber } from "@/lib/utils";
import { getJobRecordStageMeta } from "@/lib/workflow";
import type {
  KeywordGroup,
  MasterKeywordRecord,
  ProjectListItem,
  RoadmapNode,
  RoadmapNodeUpdatePayload,
  TopicalMapDraftUpdatePayload,
} from "@/types/api";

import type { StrategyViewMode } from "@/lib/navigation";
export type { StrategyViewMode } from "@/lib/navigation";

interface StrategyPageProps {
  selectedProjectId: string | null;
  projects: ProjectListItem[];
  onSelectProject: (projectId: string) => void;
  onNavigateToJobs: () => void;
  onNavigateToSettings?: () => void;
  viewMode: StrategyViewMode;
  onViewModeChange: (view: StrategyViewMode) => void;
}

export function StrategyPage({
  selectedProjectId,
  projects,
  onSelectProject,
  onNavigateToJobs,
  onNavigateToSettings,
  viewMode,
  onViewModeChange: setViewMode,
}: StrategyPageProps) {
  const qc = useQueryClient();
  const [clusterFilter, setClusterFilter] = useState("ALL");
  const [sectionFilter, setSectionFilter] = useState("ALL");
  const [actionFilter, setActionFilter] = useState("ALL");
  const [sprintFilter, setSprintFilter] = useState("ALL");
  const [pushedFilter, setPushedFilter] = useState<"ALL" | "PUSHED" | "UNPUSHED">("ALL");
  const [roadmapSearch, setRoadmapSearch] = useState("");
  const [keywordSearch, setKeywordSearch] = useState("");
  const [keywordSourceFilter, setKeywordSourceFilter] = useState("ALL");
  const [expandedKeyword, setExpandedKeyword] = useState<string | null>(null);
  const [roadmapPage, setRoadmapPage] = useState(1);
  const [roadmapPageSize, setRoadmapPageSize] = useState(50);
  const [kwPage, setKwPage] = useState(1);
  const [kwPageSize, setKwPageSize] = useState(50);
  const [groupPage, setGroupPage] = useState(1);
  const [groupPageSize, setGroupPageSize] = useState(50);
  const [selectedNodes, setSelectedNodes] = useState<string[]>([]);
  const [queuingNodeIds, setQueuingNodeIds] = useState<string[]>([]);
  const [inspectedNodeId, setInspectedNodeId] = useState<string | null>(null);
  const [inspectedTab, setInspectedTab] = useState<"detail" | "edit">("detail");
  const [notice, setNotice] = useState<{
    message: string;
    variant?: "success" | "error" | "info";
    showJobsLink?: boolean;
  } | null>(null);
  const [showProgressLogs, setShowProgressLogs] = useState(true);
  const [progressExpanded, setProgressExpanded] = useState(false);
  const [stageRunnerOpen, setStageRunnerOpen] = useState(false);
  const [advancedStageRangeOpen, setAdvancedStageRangeOpen] = useState(false);
  const [moduleResetOpen, setModuleResetOpen] = useState(false);
  const [customFromStage, setCustomFromStage] = useState(4);
  const [customToStage, setCustomToStage] = useState(6);
  const [customAutoContinue, setCustomAutoContinue] = useState(true);
  const [elapsedSec, setElapsedSec] = useState(0);
  const prevRunningRef = useRef(false);
  const prevCompletedCountRef = useRef(0);

  const mapQuery = useQuery({
    queryKey: ["topical-map", selectedProjectId],
    queryFn: () => api.getTopicalMap(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const strategyStatusQuery = useQuery({
    queryKey: ["strategy-status", selectedProjectId],
    queryFn: () => api.getStrategyStatus(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
    refetchInterval: (query) => (query.state.data?.is_running ? 1500 : false),
  });

  const projectDetailQuery = useQuery({
    queryKey: ["project-detail", selectedProjectId],
    queryFn: () => api.getProject(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });

  const hasKeywordCsvUploaded = Boolean(
    projectDetailQuery.data?.connectors.find((c) => c.connector_name === "dataforseo")?.config
      ?.csv_fallback_path
  );

  const stageArtifactExists = useMemo(() => {
    const map: Record<number, boolean> = {};
    for (const st of strategyStatusQuery.data?.stages ?? []) {
      map[st.stage] = Boolean(st.artifact_exists);
    }
    if (mapQuery.data?.has_draft) map[2] = true;
    if (mapQuery.data?.master_keywords) map[3] = true;
    if (mapQuery.data?.keyword_groups) map[4] = true;
    if (mapQuery.data?.has_roadmap) {
      map[5] = true;
      map[6] = true;
    }
    return map;
  }, [strategyStatusQuery.data?.stages, mapQuery.data]);

  const getStagePrereqIssue = (stage: number): string | null => {
    if (stage <= 1) return null;
    if (stage === 2 && !stageArtifactExists[1]) {
      return "Cần hoàn tất Chặng 1 (Inventory) trước khi chạy Chặng 2.";
    }
    if (stage === 3 && !stageArtifactExists[2]) {
      return "Cần hoàn tất Chặng 2 (Bản đồ chủ đề) trước khi chạy Chặng 3.";
    }
    if (stage === 4 && !stageArtifactExists[3]) {
      return "Cần hoàn tất Chặng 3 (Nghiên cứu từ khóa) trước khi chạy Chặng 4.";
    }
    if (stage === 5 && (!stageArtifactExists[2] || !stageArtifactExists[4])) {
      return "Cần có dữ liệu Chặng 2 và Chặng 4 trước khi chạy Chặng 5.";
    }
    if (stage === 6 && !stageArtifactExists[5]) {
      return "Cần hoàn tất Chặng 5 (Hợp nhất & Gộp trùng) trước khi chạy Chặng 6.";
    }
    return null;
  };

  const STAGE_SHORT_NAMES: Record<number, string> = {
    1: "Chặng 1 · Quét Inventory & GSC",
    2: "Chặng 2 · Bản đồ chủ đề (CP1)",
    3: "Chặng 3 · Nghiên cứu từ khóa",
    4: "Chặng 4 · Gom nhóm SERP & Intent",
    5: "Chặng 5 · Hợp nhất & Gộp trùng",
    6: "Chặng 6 · Internal Link & Roadmap",
  };
  const customFromPrereqIssue = getStagePrereqIssue(customFromStage);

  const strategyStatus = strategyStatusQuery.data;
  const isStrategyRunning = Boolean(strategyStatus?.is_running);

  // Auto-refresh Topical Map & Dashboard as stages finish or when run completes
  useEffect(() => {
    if (!strategyStatus || !selectedProjectId) return;
    const completedCount = strategyStatus.completed_stages.length;
    if (
      completedCount > prevCompletedCountRef.current ||
      (prevRunningRef.current && !strategyStatus.is_running)
    ) {
      qc.invalidateQueries({ queryKey: ["topical-map", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    }
    if (
      strategyStatus.is_running ||
      strategyStatus.status === "failed" ||
      strategyStatus.status === "interrupted" ||
      strategyStatus.paused_at_checkpoint === "checkpoint_1" ||
      strategyStatus.paused_at_checkpoint === "stage_3_keywords"
    ) {
      setProgressExpanded(true);
    }
    prevRunningRef.current = strategyStatus.is_running;
    prevCompletedCountRef.current = completedCount;
  }, [strategyStatus, selectedProjectId, qc]);

  const parseUtcIsoMs = (iso: string | null | undefined): number => {
    if (!iso) return Number.NaN;
    const normalized = iso.trim().replace(" ", "T");
    const hasTz = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(normalized);
    return new Date(hasTz ? normalized : `${normalized}Z`).getTime();
  };

  // Live elapsed timer while strategy pipeline is running (normalize naive UTC timestamps)
  useEffect(() => {
    if (!isStrategyRunning || !strategyStatus?.started_at) {
      setElapsedSec(0);
      return;
    }
    const startMs = parseUtcIsoMs(strategyStatus.started_at);
    const tick = () => {
      if (!Number.isNaN(startMs)) {
        setElapsedSec(Math.max(0, Math.floor((Date.now() - startMs) / 1000)));
      }
    };
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [isStrategyRunning, strategyStatus?.started_at]);

  // Auto-dismiss transient toast notifications so they don't linger on screen
  useEffect(() => {
    if (!notice) return;
    const timeoutMs =
      notice.variant === "error" ? 12000 : notice.showJobsLink ? 10000 : 6000;
    const timer = window.setTimeout(() => setNotice(null), timeoutMs);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const showNotice = (
    message: string,
    opts?: { variant?: "success" | "error" | "info"; showJobsLink?: boolean }
  ) => {
    const inferredVariant =
      opts?.variant ?? (message.startsWith("Lỗi") ? "error" : "success");
    setNotice({
      message,
      variant: inferredVariant,
      showJobsLink: Boolean(opts?.showJobsLink),
    });
  };

  const runStrategyMutation = useMutation({
    mutationFn: (opts?: {
      from_stage?: number;
      to_stage?: number;
      auto_continue?: boolean;
      pause_after_stage3?: boolean;
    }) =>
      api.runStrategy(selectedProjectId!, {
        from_stage: opts?.from_stage ?? 1,
        to_stage: opts?.to_stage ?? 6,
        auto_continue: opts?.auto_continue ?? false,
        pause_after_stage3: opts?.pause_after_stage3 ?? false,
        run_async: true,
      }),
    onSuccess: (res) => {
      showNotice(res.message, { variant: "info", showJobsLink: false });
      setProgressExpanded(true);
      setShowProgressLogs(true);
      qc.invalidateQueries({ queryKey: ["strategy-status", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["topical-map", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (err: Error) => showNotice(`Lỗi chạy Strategy: ${err.message}`, { variant: "error" }),
  });

  const uploadKeywordCsvMutation = useMutation({
    mutationFn: (file: File) =>
      api.uploadConnectorCredentials(selectedProjectId!, "dataforseo", file).then((res) => ({
        res,
        filename: file.name,
      })),
    onSuccess: ({ filename }) => {
      showNotice(
        `Đã tải lên file CSV lượng tìm kiếm / độ khó từ khóa "${filename}". Bấm "Nạp CSV & Chạy lại Chặng 3 → 6" để cập nhật lượng tìm kiếm / độ khó từ khóa và tính lại Kế hoạch nội dung.`
      );
      qc.invalidateQueries({ queryKey: ["project-detail", selectedProjectId] });
    },
    onError: (err: Error) =>
      showNotice(`Lỗi tải lên CSV từ khóa: ${err.message}`, { variant: "error" }),
  });

  const approveCpMutation = useMutation({
    mutationFn: (cp: "checkpoint_1" | "checkpoint_2") =>
      api.approveCheckpoint(selectedProjectId!, cp),
    onSuccess: (res) => {
      showNotice(res.message);
      qc.invalidateQueries({ queryKey: ["topical-map", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["strategy-status", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (err: Error) =>
      showNotice(`Lỗi duyệt Điểm duyệt: ${err.message}`, { variant: "error" }),
  });

  const updateDraftMutation = useMutation({
    mutationFn: async ({
      payload,
      rerunFromStage3,
    }: {
      payload: TopicalMapDraftUpdatePayload;
      rerunFromStage3?: boolean;
    }) => {
      const updated = await api.updateStrategyDraft(selectedProjectId!, payload);
      return { updated, rerunFromStage3 };
    },
    onSuccess: ({ updated, rerunFromStage3 }) => {
      qc.invalidateQueries({ queryKey: ["topical-map", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      if (rerunFromStage3) {
        showNotice(
          `Đã lưu Điểm duyệt 1 (${updated.clusters.length} cụm chủ đề) — đang chạy lại Chặng 3 → 6...`,
          { variant: "info" }
        );
        runStrategyMutation.mutate({ from_stage: 3, to_stage: 6, auto_continue: true });
      } else {
        showNotice(
          `Đã lưu Điểm duyệt 1 (${updated.clusters.length} cụm chủ đề) vào 02_topical_map_draft.json.`
        );
      }
    },
    onError: (err: Error) =>
      showNotice(`Lỗi lưu Điểm duyệt 1: ${err.message}`, { variant: "error" }),
  });

  const updateNodeMutation = useMutation({
    mutationFn: ({
      nodeId,
      payload,
      closeOnSuccess,
    }: {
      nodeId: string;
      payload: RoadmapNodeUpdatePayload;
      closeOnSuccess?: boolean;
    }) =>
      api.updateRoadmapNode(selectedProjectId!, nodeId, payload).then((roadmap) => ({
        roadmap,
        nodeId,
        closeOnSuccess,
      })),
    onSuccess: ({ nodeId, closeOnSuccess }) => {
      showNotice(`Đã cập nhật mục nội dung ${nodeId} (đồng bộ cả 06_roadmap_and_links.json & CSV).`);
      if (closeOnSuccess) {
        setInspectedNodeId(null);
      }
      qc.invalidateQueries({ queryKey: ["topical-map", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (err: Error) =>
      showNotice(`Lỗi cập nhật mục nội dung: ${err.message}`, { variant: "error" }),
  });

  const deleteNodeMutation = useMutation({
    mutationFn: (nodeId: string) =>
      api.deleteRoadmapNode(selectedProjectId!, nodeId).then((roadmap) => ({ roadmap, nodeId })),
    onSuccess: ({ nodeId }) => {
      setSelectedNodes((prev) => prev.filter((id) => id !== nodeId));
      setInspectedNodeId(null);
      showNotice(`Đã xóa mục nội dung ${nodeId} khỏi Kế hoạch nội dung (đã cập nhật JSON & CSV).`);
      qc.invalidateQueries({ queryKey: ["topical-map", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (err: Error) =>
      showNotice(`Lỗi xóa mục nội dung: ${err.message}`, { variant: "error" }),
  });

  const queueNodesMutation = useMutation({
    mutationFn: (nodeIds: string[]) =>
      api.createJobs({
        project_id: selectedProjectId!,
        node_ids: nodeIds,
        auto_process: true,
        run_async: true,
      }),
    onMutate: (nodeIds) => {
      setQueuingNodeIds((prev) => Array.from(new Set([...prev, ...nodeIds])));
    },
    onSuccess: (res, nodeIds) => {
      const queuedSet = new Set(nodeIds);
      setSelectedNodes((prev) => prev.filter((id) => !queuedSet.has(id)));
      showNotice(
        `Đã đẩy ${res.created_jobs.length} bài vào hàng đợi bài viết` +
          (res.skipped_duplicates.length > 0
            ? ` (bỏ qua ${res.skipped_duplicates.length} đường dẫn trùng 30 ngày).`
            : "."),
        { variant: "success", showJobsLink: true }
      );
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["topical-map", selectedProjectId] });
      qc.invalidateQueries({ queryKey: ["approvals"] });
    },
    onError: (err: Error) =>
      showNotice(`Lỗi đẩy hàng đợi bài viết: ${err.message}`, { variant: "error" }),
    onSettled: (_data, _err, nodeIds) => {
      const doneSet = new Set(nodeIds);
      setQueuingNodeIds((prev) => prev.filter((id) => !doneSet.has(id)));
    },
  });

  const handleQueueSingleNode = (nodeId: string) => {
    queueNodesMutation.mutate([nodeId]);
  };

  const handleQueueSelectedNodes = () => {
    if (selectedNodes.length === 0) return;
    queueNodesMutation.mutate(selectedNodes);
  };

  const data = mapQuery.data;
  const nodes: RoadmapNode[] = data?.roadmap?.nodes || [];
  const masterKeywords: MasterKeywordRecord[] = data?.master_keywords?.keywords || [];
  const keywordGroups: KeywordGroup[] = data?.keyword_groups?.groups || [];
  const projectKey = data?.project_slug || selectedProjectId || "";

  const mergeCount = useMemo(
    () => nodes.filter((n) => n.action_tag === "MERGE" || n.cannibal_urls.length > 0).length,
    [nodes]
  );

  const inspectedNode = useMemo(
    () => (inspectedNodeId ? nodes.find((n) => n.node_id === inspectedNodeId) || null : null),
    [nodes, inspectedNodeId]
  );

  const filteredMasterKeywords = useMemo(() => {
    const q = keywordSearch.trim().toLowerCase();
    return masterKeywords.filter((kw) => {
      if (keywordSourceFilter !== "ALL" && kw.source !== keywordSourceFilter) return false;
      if (
        q &&
        !kw.keyword.toLowerCase().includes(q) &&
        !kw.normalized_keyword.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [masterKeywords, keywordSearch, keywordSourceFilter]);

  const filteredKeywordGroups = useMemo(() => {
    const q = keywordSearch.trim().toLowerCase();
    if (!q) return keywordGroups;
    return keywordGroups.filter(
      (g) =>
        g.main_keyword.toLowerCase().includes(q) ||
        g.group_id.toLowerCase().includes(q) ||
        g.secondary_keywords.some((sk) => sk.toLowerCase().includes(q))
    );
  }, [keywordGroups, keywordSearch]);

  const clusters = useMemo(() => {
    const map = new Map<string, string>();
    (data?.draft?.clusters || []).forEach((c) => map.set(c.cluster_id, c.cluster_name));
    nodes.forEach((n) => {
      if (!map.has(n.cluster_id)) map.set(n.cluster_id, n.cluster_id);
    });
    return Array.from(map.entries());
  }, [data, nodes]);

  const clusterNameMap = useMemo(() => new Map(clusters), [clusters]);

  const sprints = useMemo(() => {
    const s = new Set<number>();
    nodes.forEach((n) => {
      if (n.sprint_week !== null) s.add(n.sprint_week);
    });
    return Array.from(s).sort((a, b) => a - b);
  }, [nodes]);

  const pushedCount = useMemo(() => {
    const statuses = data?.node_job_statuses || {};
    return nodes.filter((n) => Boolean(statuses[n.node_id])).length;
  }, [nodes, data?.node_job_statuses]);

  const filteredNodes = useMemo(() => {
    const q = roadmapSearch.trim().toLowerCase();
    const statuses = data?.node_job_statuses || {};
    return nodes.filter((n) => {
      if (clusterFilter !== "ALL" && n.cluster_id !== clusterFilter) return false;
      if (sectionFilter !== "ALL" && n.section !== sectionFilter) return false;
      if (actionFilter !== "ALL" && n.action_tag !== actionFilter) return false;
      if (sprintFilter !== "ALL" && String(n.sprint_week ?? "") !== sprintFilter) return false;
      if (pushedFilter === "PUSHED" && !statuses[n.node_id]) return false;
      if (pushedFilter === "UNPUSHED" && statuses[n.node_id]) return false;
      if (q) {
        const hit =
          n.node_id.toLowerCase().includes(q) ||
          n.main_keyword.toLowerCase().includes(q) ||
          n.target_url.toLowerCase().includes(q) ||
          n.secondary_keywords.some((k) => k.toLowerCase().includes(q)) ||
          n.cannibal_urls.some((u) => u.toLowerCase().includes(q));
        if (!hit) return false;
      }
      return true;
    });
  }, [nodes, data?.node_job_statuses, clusterFilter, sectionFilter, actionFilter, sprintFilter, pushedFilter, roadmapSearch]);

  useEffect(() => {
    setRoadmapPage(1);
  }, [selectedProjectId, clusterFilter, sectionFilter, actionFilter, sprintFilter, pushedFilter, roadmapSearch, roadmapPageSize]);

  useEffect(() => {
    setKwPage(1);
  }, [selectedProjectId, keywordSearch, keywordSourceFilter, kwPageSize]);

  useEffect(() => {
    setGroupPage(1);
  }, [selectedProjectId, keywordSearch, groupPageSize]);

  const roadmapTotalPages = Math.max(
    1,
    roadmapPageSize <= 0 ? 1 : Math.ceil(filteredNodes.length / roadmapPageSize)
  );
  const safeRoadmapPage = Math.min(roadmapPage, roadmapTotalPages);
  const paginatedNodes = useMemo(() => {
    if (roadmapPageSize <= 0) return filteredNodes;
    const start = (safeRoadmapPage - 1) * roadmapPageSize;
    return filteredNodes.slice(start, start + roadmapPageSize);
  }, [filteredNodes, safeRoadmapPage, roadmapPageSize]);

  const kwTotalPages = Math.max(
    1,
    kwPageSize <= 0 ? 1 : Math.ceil(filteredMasterKeywords.length / kwPageSize)
  );
  const safeKwPage = Math.min(kwPage, kwTotalPages);
  const paginatedMasterKeywords = useMemo(() => {
    if (kwPageSize <= 0) return filteredMasterKeywords;
    const start = (safeKwPage - 1) * kwPageSize;
    return filteredMasterKeywords.slice(start, start + kwPageSize);
  }, [filteredMasterKeywords, safeKwPage, kwPageSize]);

  const groupTotalPages = Math.max(
    1,
    groupPageSize <= 0 ? 1 : Math.ceil(filteredKeywordGroups.length / groupPageSize)
  );
  const safeGroupPage = Math.min(groupPage, groupTotalPages);
  const paginatedKeywordGroups = useMemo(() => {
    if (groupPageSize <= 0) return filteredKeywordGroups;
    const start = (safeGroupPage - 1) * groupPageSize;
    return filteredKeywordGroups.slice(start, start + groupPageSize);
  }, [filteredKeywordGroups, safeGroupPage, groupPageSize]);

  const groupedByCluster = useMemo(() => {
    const groups = new Map<string, RoadmapNode[]>();
    filteredNodes.forEach((n) => {
      const list = groups.get(n.cluster_id) || [];
      list.push(n);
      groups.set(n.cluster_id, list);
    });
    return Array.from(groups.entries());
  }, [filteredNodes]);

  const filteredActionableIds = useMemo(
    () => filteredNodes.filter((n) => n.action_tag !== "KEEP").map((n) => n.node_id),
    [filteredNodes]
  );

  const selectedBreakdown = useMemo(() => {
    const selectedSet = new Set(selectedNodes);
    const counts = { NEW: 0, REFRESH: 0, MERGE: 0 };
    nodes.forEach((n) => {
      if (!selectedSet.has(n.node_id)) return;
      if (n.action_tag === "NEW") counts.NEW += 1;
      else if (n.action_tag === "REFRESH") counts.REFRESH += 1;
      else if (n.action_tag === "MERGE") counts.MERGE += 1;
    });
    return counts;
  }, [nodes, selectedNodes]);

  if (!selectedProjectId) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Chọn một dự án để xem Chiến lược &amp; Bản đồ chủ đề</CardTitle>
          <CardDescription>
            Bản đồ chủ đề, từ khóa và Kế hoạch theo tuần được quản lý cô lập theo từng website.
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

  const toggleNode = (nodeId: string) => {
    setSelectedNodes((prev) =>
      prev.includes(nodeId) ? prev.filter((id) => id !== nodeId) : [...prev, nodeId]
    );
  };

  const openNodeModal = (node: RoadmapNode, tab: "detail" | "edit" = "detail") => {
    setInspectedTab(tab);
    setInspectedNodeId(node.node_id);
  };

  const actionVariant = (tag: string) => {
    if (tag === "NEW") return "info";
    if (tag === "REFRESH") return "warning";
    if (tag === "MERGE") return "destructive";
    return "success";
  };

  const formatElapsed = (sec: number) => {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  };

  const formatLogTime = (iso: string) => {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleTimeString("vi-VN", { hour12: false });
  };

  const isAiKeyError = Boolean(
    strategyStatus?.error_message &&
      /(api_key|gemini|codex|openai|unconfigured|401|unauthorized|model_not_found|deprecated|404|429|quota)/i.test(
        strategyStatus.error_message
      )
  );

  const canResumeFromStage =
    Boolean(strategyStatus) &&
    !isStrategyRunning &&
    (strategyStatus?.next_suggested_stage ?? 1) > 1 &&
    (strategyStatus?.next_suggested_stage ?? 1) <= 6;

  const summaryCounts = data?.roadmap?.summary_counts || {};
  const draftClusterCount = data?.draft?.clusters.length ?? 0;
  const draftSeedCount = (data?.draft?.clusters || []).reduce(
    (acc, c) => acc + c.seed_keywords.length,
    0
  );

  return (
    <div className={cn("space-y-5", selectedNodes.length > 0 && "pb-24")}>
      {/* Header & Direct Actions */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold tracking-tight text-slate-900">
            Chiến lược &amp; Bản đồ chủ đề
          </h1>
          <p className="text-xs text-slate-500">
            Module 1 (Chặng 1 → 6): Xem, chỉnh sửa và duyệt trực tiếp Điểm duyệt 1 &amp; Điểm duyệt 2 ngay trên giao diện.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {canResumeFromStage && strategyStatus && (
            <Button
              size="sm"
              variant="default"
              onClick={() =>
                runStrategyMutation.mutate({
                  from_stage: strategyStatus.next_suggested_stage,
                  to_stage: 6,
                  auto_continue: true,
                })
              }
              disabled={runStrategyMutation.isPending || isStrategyRunning}
            >
              <Play className="h-3.5 w-3.5" />
              Chạy tiếp Chặng {strategyStatus.next_suggested_stage}→6
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            onClick={() =>
              runStrategyMutation.mutate({
                from_stage: 1,
                to_stage: 6,
                auto_continue: false,
              })
            }
            disabled={runStrategyMutation.isPending || isStrategyRunning}
            title="Chạy Chặng 1 → 2 rồi tạm dừng tại Điểm duyệt 1 để bạn duyệt Bản đồ chủ đề trước khi sang Chặng 3"
          >
            <RefreshCw
              className={cn(
                "h-3.5 w-3.5",
                (runStrategyMutation.isPending || isStrategyRunning) && "animate-spin"
              )}
            />
            {isStrategyRunning
              ? `Đang chạy Chặng ${strategyStatus?.current_stage ?? 1}/6...`
              : runStrategyMutation.isPending
              ? "Đang khởi chạy..."
              : "Chạy quét (dừng ở Điểm duyệt 1)"}
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => setStageRunnerOpen((v) => !v)}
            disabled={runStrategyMutation.isPending || isStrategyRunning}
            title="Chạy lại dây chuyền từ chặng bất kỳ đến Chặng 6 để đồng bộ toàn bộ Kế hoạch nội dung"
          >
            <Layers className="h-3.5 w-3.5" />
            Chạy lại từ chặng
            <ChevronDown
              className={cn("h-3.5 w-3.5 transition-transform", stageRunnerOpen && "rotate-180")}
            />
          </Button>
          {data?.has_roadmap && (
            <a
              href={`/api/projects/${encodeURIComponent(projectKey)}/roadmap/export.csv`}
              download
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              Tải CSV Kế hoạch nội dung
            </a>
          )}
          {selectedNodes.length > 0 && (
            <Button
              size="sm"
              variant="success"
              disabled={queueNodesMutation.isPending}
              onClick={handleQueueSelectedNodes}
            >
              <Send className="h-3.5 w-3.5" />
              Đẩy vào hàng đợi bài viết ({selectedNodes.length})
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            className="border-rose-200 text-rose-700 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-800"
            disabled={runStrategyMutation.isPending || isStrategyRunning}
            onClick={() => setModuleResetOpen(true)}
            title="Xóa sạch toàn bộ dữ liệu Module 1 (Chặng 1–6) của dự án hiện tại (có tự sao lưu)"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Xóa dữ liệu Module 1
          </Button>
        </div>
      </div>

      {/* Stage AI & Knowledge Context Bar — dynamically tracks active Strategy stage */}
      {stageRunnerOpen && (
        <Card className="border-indigo-200 bg-indigo-50/40">
          <CardContent className="space-y-3 py-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-xs font-semibold text-indigo-950">
                  Chạy lại dây chuyền đồng bộ (Chặng X → 6)
                </p>
                <p className="text-[11px] text-indigo-800/80">
                  Mỗi chặng dùng đầu ra của chặng trước — nên chạy dây chuyền đến Chặng 6 để Bảng Kế hoạch &amp; Bản đồ chủ đề luôn đồng bộ.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setStageRunnerOpen(false)}
                className="rounded-md p-1 text-slate-400 hover:bg-white hover:text-slate-600"
                title="Đóng"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Primary recommended chained rerun pills */}
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] font-medium text-slate-600">
                Chạy lại đồng bộ:
              </span>
              {[
                {
                  key: "1-2",
                  from: 1,
                  to: 6,
                  autoContinue: false,
                  label: "Chặng 1 → 2 (dừng ĐD1)",
                  tip: "Quét lại Inventory + dựng Bản đồ chủ đề mới rồi dừng ở Điểm duyệt 1",
                },
                {
                  key: "2-cp1",
                  from: 2,
                  to: 6,
                  autoContinue: false,
                  label: "Chặng 2 (dừng ĐD1)",
                  tip: "Dựng lại Bản đồ chủ đề từ Inventory sẵn có rồi dừng ở Điểm duyệt 1",
                },
                {
                  key: "3-6",
                  from: 3,
                  to: 6,
                  autoContinue: true,
                  label: "Chặng 3 → 6",
                  tip: "Lấy lại bộ từ khóa → Gom nhóm → Kiểm định ăn thịt → Xuất Roadmap",
                },
                {
                  key: "4-6",
                  from: 4,
                  to: 6,
                  autoContinue: true,
                  label: "Chặng 4 → 6",
                  tip: "Gom nhóm SERP/Embedding lại → Kiểm định ăn thịt → Xuất Roadmap",
                },
                {
                  key: "5-6",
                  from: 5,
                  to: 6,
                  autoContinue: true,
                  label: "Chặng 5 → 6",
                  tip: "Chạy lại kiểm định ăn thịt & phân loại NEW/REFRESH/MERGE → Xuất Roadmap",
                },
                {
                  key: "6-6",
                  from: 6,
                  to: 6,
                  autoContinue: true,
                  label: "Chỉ Chặng 6",
                  tip: "Tính lại Internal Links, điểm ưu tiên & lịch tuần (Chặng cuối cùng)",
                },
              ].map((preset) => {
                const issue = getStagePrereqIssue(preset.from);
                return (
                  <button
                    key={preset.key}
                    type="button"
                    disabled={Boolean(issue) || runStrategyMutation.isPending || isStrategyRunning}
                    title={issue || preset.tip}
                    onClick={() => {
                      setStageRunnerOpen(false);
                      runStrategyMutation.mutate({
                        from_stage: preset.from,
                        to_stage: preset.to,
                        auto_continue: preset.autoContinue,
                      });
                    }}
                    className={cn(
                      "inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[11px] font-medium transition",
                      issue
                        ? "cursor-not-allowed border-slate-200 bg-slate-100 text-slate-400"
                        : "border-indigo-200 bg-white text-indigo-800 hover:border-indigo-400 hover:bg-indigo-50"
                    )}
                  >
                    <Play className="h-3 w-3" />
                    {preset.label}
                  </button>
                );
              })}
            </div>

            {/* Collapsible advanced custom range / single-stage debug option */}
            <div className="border-t border-indigo-200/70 pt-2">
              <button
                type="button"
                onClick={() => setAdvancedStageRangeOpen((v) => !v)}
                className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-800/80 hover:text-indigo-950"
              >
                {advancedStageRangeOpen ? (
                  <ChevronDown className="h-3.5 w-3.5" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5" />
                )}
                Tùy chọn nâng cao (chọn phạm vi tùy ý / chạy dừng giữa chừng để kiểm tra)
              </button>

              {advancedStageRangeOpen && (
                <div className="mt-2.5 space-y-2.5">
                  <div className="flex flex-wrap items-end gap-2.5">
                    <div className="min-w-[210px] flex-1">
                      <label className="mb-1 block text-[11px] font-medium text-slate-700">
                        Từ chặng
                      </label>
                      <Select
                        value={String(customFromStage)}
                        onChange={(e) => {
                          const nextFrom = Number(e.target.value);
                          setCustomFromStage(nextFrom);
                          if (customToStage < nextFrom) setCustomToStage(nextFrom);
                        }}
                      >
                        {[1, 2, 3, 4, 5, 6].map((num) => (
                          <option key={num} value={num}>
                            {STAGE_SHORT_NAMES[num]}
                            {getStagePrereqIssue(num) ? " (thiếu chặng trước)" : ""}
                          </option>
                        ))}
                      </Select>
                    </div>
                    <div className="min-w-[210px] flex-1">
                      <label className="mb-1 block text-[11px] font-medium text-slate-700">
                        Đến chặng
                      </label>
                      <Select
                        value={String(customToStage)}
                        onChange={(e) => setCustomToStage(Number(e.target.value))}
                      >
                        {[1, 2, 3, 4, 5, 6]
                          .filter((num) => num >= customFromStage)
                          .map((num) => (
                            <option key={num} value={num}>
                              {STAGE_SHORT_NAMES[num]}
                            </option>
                          ))}
                      </Select>
                    </div>
                    {customFromStage <= 2 && customToStage >= 3 && (
                      <label className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 text-[11px] text-slate-700">
                        <input
                          type="checkbox"
                          checked={customAutoContinue}
                          onChange={(e) => setCustomAutoContinue(e.target.checked)}
                          className="h-3.5 w-3.5 rounded border-slate-300"
                        />
                        Chạy thẳng qua Điểm duyệt 1
                      </label>
                    )}
                    <Button
                      size="sm"
                      variant="default"
                      disabled={
                        Boolean(customFromPrereqIssue) ||
                        runStrategyMutation.isPending ||
                        isStrategyRunning
                      }
                      title={
                        customFromPrereqIssue ||
                        `Chạy Chặng ${customFromStage} → ${customToStage}`
                      }
                      onClick={() => {
                        setStageRunnerOpen(false);
                        runStrategyMutation.mutate({
                          from_stage: customFromStage,
                          to_stage: customToStage,
                          auto_continue:
                            customFromStage <= 2 && customToStage >= 3 ? customAutoContinue : true,
                        });
                      }}
                    >
                      <Play className="h-3.5 w-3.5" />
                      {customFromStage === customToStage
                        ? `Chạy lẻ Chặng ${customFromStage}`
                        : `Chạy Chặng ${customFromStage} → ${customToStage}`}
                    </Button>
                  </div>
                  {customFromPrereqIssue && (
                    <p className="text-[11px] text-amber-800">{customFromPrereqIssue}</p>
                  )}
                  {customToStage < 6 && !customFromPrereqIssue && (
                    <p className="rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900">
                      Cảnh báo lệch dữ liệu: Dừng ở Chặng {customToStage} sẽ giữ nguyên dữ liệu cũ
                      của Chặng {customToStage + 1} → 6 (Bảng Kế hoạch chưa được cập nhật cho đến khi
                      bạn chạy tiếp).
                    </p>
                  )}
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      )}

      <StageContextBar
        projectId={selectedProjectId}
        moduleId="module_1"
        stages={
          viewMode === "draft"
            ? [2]
            : viewMode === "keywords"
            ? [3]
            : viewMode === "groups"
            ? [4]
            : viewMode === "merges" || viewMode === "coverage"
            ? [5]
            : [1, 2, 3, 4, 5, 6]
        }
        stageLabel={
          viewMode === "draft"
            ? "Module 1 · Chặng 2: Dựng Bản đồ chủ đề"
            : viewMode === "keywords"
            ? "Module 1 · Chặng 3: Nghiên cứu từ khóa"
            : viewMode === "groups"
            ? "Module 1 · Chặng 4: Phân cụm SERP & Intent"
            : viewMode === "merges" || viewMode === "coverage"
            ? "Module 1 · Chặng 5: Gộp trùng & Phủ URL"
            : "Module 1 · Chiến lược & Bản đồ chủ đề (Chặng 1 → 6)"
        }
      />

      {/* Human-in-the-Loop Checkpoint 1 & Checkpoint 2 Status Bar */}
      {(data?.has_draft || data?.has_roadmap) && (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {/* Checkpoint 1 Card */}
          <Card
            className={cn(
              "border",
              data?.checkpoint_1_approved
                ? "border-emerald-200 bg-emerald-50/20"
                : "border-amber-200 bg-amber-50/25"
            )}
          >
            <CardContent className="flex flex-wrap items-center justify-between gap-3 py-3.5">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-bold text-slate-900">
                    Điểm duyệt 1 · Bản đồ chủ đề dự thảo
                  </span>
                  <Badge variant={data?.checkpoint_1_approved ? "success" : "warning"}>
                    {data?.checkpoint_1_approved ? "Đã duyệt" : "Chờ duyệt"}
                  </Badge>
                </div>
                <p className="mt-1 text-[11px] text-slate-600">
                  {data?.has_draft
                    ? `${draftClusterCount} cụm chủ đề · ${draftSeedCount} seed keywords · Entity: ${data.draft?.central_entity}`
                    : "Chưa chạy Chặng 2."}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <Button
                  size="sm"
                  variant={viewMode === "draft" ? "default" : "outline"}
                  disabled={!data?.has_draft}
                  onClick={() => setViewMode("draft")}
                >
                  <MapIcon className="h-3.5 w-3.5" />
                  Xem &amp; Sửa Điểm duyệt 1
                </Button>
                <Button
                  size="sm"
                  variant={data?.checkpoint_1_approved ? "secondary" : "success"}
                  disabled={
                    !data?.has_draft ||
                    data?.checkpoint_1_approved ||
                    approveCpMutation.isPending
                  }
                  onClick={() => approveCpMutation.mutate("checkpoint_1")}
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {data?.checkpoint_1_approved ? "Điểm duyệt 1 đã duyệt" : "Duyệt Điểm duyệt 1"}
                </Button>
                {data?.has_draft && !isStrategyRunning && (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={runStrategyMutation.isPending}
                    onClick={() =>
                      runStrategyMutation.mutate({
                        from_stage: 3,
                        to_stage: 6,
                        auto_continue: true,
                        pause_after_stage3: true,
                      })
                    }
                    title="Chạy Chặng 3 lấy bộ từ khóa rồi tạm dừng để tải CSV lên Google Ads / Ahrefs lấy lượng tìm kiếm & độ khó từ khóa"
                  >
                    <Play className="h-3.5 w-3.5" />
                    Chạy Chặng 3 (lấy CSV)
                  </Button>
                )}
              </div>
            </CardContent>
          </Card>

          {/* Checkpoint 2 Card */}
          <Card
            className={cn(
              "border",
              data?.checkpoint_2_approved
                ? "border-emerald-200 bg-emerald-50/20"
                : "border-amber-200 bg-amber-50/25"
            )}
          >
            <CardContent className="flex flex-wrap items-center justify-between gap-3 py-3.5">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-bold text-slate-900">
                    Điểm duyệt 2 · Kế hoạch nội dung &amp; Hợp nhất
                  </span>
                  <Badge variant={data?.checkpoint_2_approved ? "success" : "warning"}>
                    {data?.checkpoint_2_approved ? "Đã duyệt" : "Chờ duyệt"}
                  </Badge>
                </div>
                <p className="mt-1 text-[11px] text-slate-600">
                  {data?.has_roadmap
                    ? `Tổng ${nodes.length} bài · Viết mới: ${summaryCounts.NEW ?? 0} · Cập nhật: ${
                        summaryCounts.REFRESH ?? 0
                      } · Hợp nhất: ${summaryCounts.MERGE ?? 0} · Giữ nguyên: ${summaryCounts.KEEP ?? 0}`
                    : "Chưa chạy Chặng 6."}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <Button
                  size="sm"
                  variant={viewMode === "merges" ? "default" : "outline"}
                  className={
                    mergeCount > 0 && viewMode !== "merges"
                      ? "border-rose-300 text-rose-700 hover:bg-rose-50"
                      : undefined
                  }
                  disabled={!data?.has_roadmap}
                  onClick={() => setViewMode("merges")}
                >
                  <GitMerge className="h-3.5 w-3.5" />
                  Rà soát hợp nhất và chuyển hướng ({mergeCount})
                </Button>
                <Button
                  size="sm"
                  variant={data?.checkpoint_2_approved ? "secondary" : "success"}
                  disabled={
                    !data?.has_roadmap ||
                    data?.checkpoint_2_approved ||
                    approveCpMutation.isPending
                  }
                  onClick={() => approveCpMutation.mutate("checkpoint_2")}
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {data?.checkpoint_2_approved ? "Điểm duyệt 2 đã duyệt" : "Duyệt Điểm duyệt 2"}
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Live Stage 1 -> 6 Progress Panel */}
      {strategyStatus && (strategyStatus.has_run || isStrategyRunning) && (
        <Card
          className={cn(
            "overflow-hidden border",
            isStrategyRunning
              ? "border-blue-300 bg-blue-50/20"
              : strategyStatus.status === "failed" || strategyStatus.status === "interrupted"
              ? "border-rose-300 bg-rose-50/20"
              : "border-emerald-200 bg-emerald-50/15"
          )}
        >
          <CardHeader className="pb-3 pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                {isStrategyRunning ? (
                  <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                ) : strategyStatus.status === "failed" ||
                  strategyStatus.status === "interrupted" ? (
                  <XCircle className="h-4 w-4 text-rose-600" />
                ) : (
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                )}
                <CardTitle className="text-sm">
                  Tiến độ quét Phân hệ chiến lược (Chặng {strategyStatus.from_stage} →{" "}
                  {strategyStatus.to_stage})
                </CardTitle>
                <Badge
                  variant={
                    isStrategyRunning
                      ? "info"
                      : strategyStatus.status === "failed" ||
                        strategyStatus.status === "interrupted"
                      ? "destructive"
                      : strategyStatus.status === "awaiting_approval"
                      ? "warning"
                      : "success"
                  }
                >
                  {isStrategyRunning
                    ? `Đang chạy Chặng ${strategyStatus.current_stage ?? 1}/6`
                    : strategyStatus.status === "failed"
                    ? `Lỗi tại Chặng ${strategyStatus.failed_stage ?? "?"}`
                    : strategyStatus.status === "interrupted"
                    ? "Bị gián đoạn"
                    : strategyStatus.status === "awaiting_approval"
                    ? "Hoàn tất · Chờ duyệt"
                    : "Hoàn tất"}
                </Badge>
                {isStrategyRunning && (
                  <>
                    <span className="inline-flex items-center gap-1 rounded-md bg-white px-2 py-0.5 font-mono text-[11px] text-slate-600 shadow-2xs ring-1 ring-slate-200">
                      <Clock className="h-3 w-3 text-blue-600" />
                      {formatElapsed(elapsedSec)}
                    </span>
                    {strategyStatus.updated_at && (
                      <span
                        className="inline-flex items-center gap-1 rounded-md bg-blue-50/80 px-2 py-0.5 text-[11px] text-blue-700 ring-1 ring-blue-200/70"
                        title="Thời điểm nhận tín hiệu tiến độ gần nhất từ backend"
                      >
                        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-blue-500" />
                        Cập nhật{" "}
                        {new Date(parseUtcIsoMs(strategyStatus.updated_at)).toLocaleTimeString(
                          "vi-VN",
                          { hour12: false }
                        )}
                      </span>
                    )}
                  </>
                )}
              </div>

              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-slate-700">
                  {strategyStatus.progress_pct}%
                </span>
                <button
                  type="button"
                  onClick={() => setProgressExpanded((v) => !v)}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-50"
                >
                  {progressExpanded ? (
                    <>
                      <ChevronDown className="h-3.5 w-3.5" /> Thu gọn
                    </>
                  ) : (
                    <>
                      <ChevronRight className="h-3.5 w-3.5" /> Chi tiết
                    </>
                  )}
                </button>
              </div>
            </div>

            <div className="mt-2.5 space-y-1.5">
              <Progress
                value={strategyStatus.progress_pct}
                barClassName={
                  strategyStatus.status === "failed" || strategyStatus.status === "interrupted"
                    ? "bg-rose-500"
                    : isStrategyRunning
                    ? "bg-blue-600"
                    : "bg-emerald-500"
                }
              />
              {strategyStatus.current_message && (
                <p className="text-xs text-slate-600">{strategyStatus.current_message}</p>
              )}
              {!isStrategyRunning && strategyStatus.paused_at_checkpoint === "checkpoint_1" && (
                <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-amber-200 bg-amber-50/70 p-2.5 text-xs">
                  <span className="font-semibold text-amber-900">
                    Đang dừng ở Điểm duyệt 1:
                  </span>
                  <Button size="sm" variant="outline" onClick={() => setViewMode("draft")}>
                    <MapIcon className="h-3.5 w-3.5" />
                    Xem &amp; Sửa Điểm duyệt 1
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={approveCpMutation.isPending || runStrategyMutation.isPending}
                    onClick={async () => {
                      if (!data?.checkpoint_1_approved) {
                        await approveCpMutation.mutateAsync("checkpoint_1");
                      }
                      runStrategyMutation.mutate({
                        from_stage: 3,
                        to_stage: 6,
                        auto_continue: true,
                        pause_after_stage3: true,
                      });
                    }}
                  >
                    <Play className="h-3.5 w-3.5" />
                    Duyệt Điểm duyệt 1 &amp; Chạy Chặng 3 (lấy CSV)
                  </Button>
                  <Button
                    size="sm"
                    variant="success"
                    disabled={approveCpMutation.isPending || runStrategyMutation.isPending}
                    onClick={async () => {
                      if (!data?.checkpoint_1_approved) {
                        await approveCpMutation.mutateAsync("checkpoint_1");
                      }
                      runStrategyMutation.mutate({
                        from_stage: 3,
                        to_stage: 6,
                        auto_continue: true,
                        pause_after_stage3: false,
                      });
                    }}
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Duyệt Điểm duyệt 1 &amp; Chạy tiếp Chặng 3→6
                  </Button>
                </div>
              )}
              {!isStrategyRunning && strategyStatus.paused_at_checkpoint === "stage_3_keywords" && (
                <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-blue-200 bg-blue-50/70 p-2.5 text-xs">
                  <span className="font-semibold text-blue-900">
                    Đang dừng sau Chặng 3 (Bổ sung lượng tìm kiếm / độ khó từ khóa):
                  </span>
                  <a
                    href={`/api/projects/${encodeURIComponent(projectKey)}/keywords/export.csv?format=planner`}
                    download
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-blue-200 bg-white px-3 text-xs font-medium text-blue-800 hover:bg-blue-50"
                  >
                    <Download className="h-3.5 w-3.5" />
                    1. Tải CSV 1 cột (Google Ads / Ahrefs)
                  </a>
                  <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50">
                    <Upload className="h-3.5 w-3.5" />
                    {uploadKeywordCsvMutation.isPending
                      ? "Đang tải lên..."
                      : "2. Upload CSV Volume/KD"}
                    <input
                      type="file"
                      accept=".csv"
                      className="hidden"
                      disabled={uploadKeywordCsvMutation.isPending}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) uploadKeywordCsvMutation.mutate(f);
                        e.target.value = "";
                      }}
                    />
                  </label>
                  <Button
                    size="sm"
                    variant="default"
                    disabled={runStrategyMutation.isPending}
                    onClick={() =>
                      runStrategyMutation.mutate({
                        from_stage: 3,
                        to_stage: 6,
                        auto_continue: true,
                        pause_after_stage3: false,
                      })
                    }
                  >
                    <Play className="h-3.5 w-3.5" />
                    3. Nạp CSV &amp; Chạy lại Chặng 3→6
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={runStrategyMutation.isPending}
                    onClick={() =>
                      runStrategyMutation.mutate({
                        from_stage: 4,
                        to_stage: 6,
                        auto_continue: true,
                        pause_after_stage3: false,
                      })
                    }
                  >
                    Bỏ qua CSV, chạy tiếp Chặng 4→6
                  </Button>
                </div>
              )}
            </div>
          </CardHeader>

          {progressExpanded && (
            <CardContent className="space-y-3 pt-0">
              {/* 6-Stage Stepper Grid */}
              <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
                {strategyStatus.stages.map((st) => {
                  const isRunningSt = st.status === "running";
                  const isDoneSt = st.status === "completed";
                  const isFailedSt = st.status === "failed";
                  return (
                    <div
                      key={st.stage}
                      className={cn(
                        "rounded-lg border p-2.5 text-xs transition",
                        isRunningSt
                          ? "border-blue-400 bg-white shadow-xs ring-1 ring-blue-100"
                          : isDoneSt
                          ? "border-emerald-200 bg-white"
                          : isFailedSt
                          ? "border-rose-300 bg-rose-50/70"
                          : "border-slate-200 bg-white/70 opacity-80"
                      )}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-semibold text-slate-800">Chặng {st.stage}</span>
                        {isRunningSt ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" />
                        ) : isDoneSt ? (
                          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                        ) : isFailedSt ? (
                          <XCircle className="h-3.5 w-3.5 text-rose-600" />
                        ) : st.artifact_exists ? (
                          <span className="rounded bg-slate-100 px-1 py-0.5 text-[10px] text-slate-500">
                            Có sẵn
                          </span>
                        ) : (
                          <Clock className="h-3.5 w-3.5 text-slate-300" />
                        )}
                      </div>
                      <p className="mt-0.5 truncate text-[11px] font-medium text-slate-600">
                        {st.name}
                      </p>
                      <p
                        className={cn(
                          "mt-1 line-clamp-2 text-[10px] leading-snug",
                          isFailedSt
                            ? "text-rose-700"
                            : isRunningSt
                            ? "text-blue-700"
                            : "text-slate-500"
                        )}
                        title={st.error || st.detail}
                      >
                        {st.error || st.detail || (st.status === "skipped" ? "Bỏ qua" : "Chờ chạy")}
                      </p>
                      {st.duration_sec !== null && (
                        <p className="mt-1 font-mono text-[10px] text-slate-400">
                          {st.duration_sec.toFixed(1)}s
                        </p>
                      )}
                      {!isStrategyRunning && (
                        <div className="mt-2 flex items-center gap-1 border-t border-slate-100 pt-1.5">
                          {(() => {
                            const issue = getStagePrereqIssue(st.stage);
                            const disabled = Boolean(issue) || runStrategyMutation.isPending;
                            return (
                              <>
                                <button
                                  type="button"
                                  disabled={disabled}
                                  title={issue || `Chỉ chạy lại Chặng ${st.stage}`}
                                  onClick={() =>
                                    runStrategyMutation.mutate({
                                      from_stage: st.stage,
                                      to_stage: st.stage,
                                      auto_continue: true,
                                    })
                                  }
                                  className={cn(
                                    "inline-flex flex-1 items-center justify-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-medium transition",
                                    disabled
                                      ? "cursor-not-allowed border-slate-100 bg-slate-50 text-slate-300"
                                      : "border-slate-200 bg-slate-50 text-slate-700 hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
                                  )}
                                >
                                  <RefreshCw className="h-2.5 w-2.5" />
                                  Chạy lại
                                </button>
                                {st.stage < 6 && (
                                  <button
                                    type="button"
                                    disabled={disabled}
                                    title={
                                      issue ||
                                      `Chạy lại từ Chặng ${st.stage} và tự động chạy tiếp đến Chặng 6`
                                    }
                                    onClick={() =>
                                      runStrategyMutation.mutate({
                                        from_stage: st.stage,
                                        to_stage: 6,
                                        auto_continue: true,
                                      })
                                    }
                                    className={cn(
                                      "inline-flex items-center justify-center rounded border px-1.5 py-0.5 text-[10px] font-medium transition",
                                      disabled
                                        ? "cursor-not-allowed border-slate-100 bg-slate-50 text-slate-300"
                                        : "border-indigo-200 bg-indigo-50/70 text-indigo-700 hover:border-indigo-400 hover:bg-indigo-100"
                                    )}
                                  >
                                    → 6
                                  </button>
                                )}
                              </>
                            );
                          })()}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>

              {/* Error Action Bar */}
              {(strategyStatus.status === "failed" ||
                strategyStatus.status === "interrupted") &&
                strategyStatus.error_message && (
                  <div className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800">
                    <div className="flex min-w-0 flex-1 items-start gap-2">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                      <div className="min-w-0">
                        <p className="font-semibold">
                          Chi tiết lỗi tại Chặng{" "}
                          {strategyStatus.failed_stage ?? strategyStatus.current_stage ?? "?"}:
                        </p>
                        <p className="mt-0.5 break-words font-mono text-[11px]">
                          {strategyStatus.error_message}
                        </p>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {isAiKeyError && (
                        <Button
                          size="sm"
                          variant="default"
                          onClick={onNavigateToSettings || onNavigateToJobs}
                        >
                          <KeyRound className="h-3.5 w-3.5" />
                          Đổi Mô hình / Kết nối AI →
                        </Button>
                      )}
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={runStrategyMutation.isPending || isStrategyRunning}
                        onClick={() =>
                          runStrategyMutation.mutate({
                            from_stage: strategyStatus.next_suggested_stage,
                            to_stage: 6,
                          })
                        }
                      >
                        <Play className="h-3.5 w-3.5" />
                        Chạy lại từ Chặng {strategyStatus.next_suggested_stage}
                      </Button>
                    </div>
                  </div>
                )}

              {/* Live Sub-Step Log Box */}
              {strategyStatus.logs.length > 0 && (
                <div>
                  <button
                    type="button"
                    onClick={() => setShowProgressLogs((v) => !v)}
                    className="inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-600 hover:text-slate-900"
                  >
                    <Terminal className="h-3.5 w-3.5" />
                    {showProgressLogs ? "Ẩn nhật ký chi tiết" : "Xem nhật ký chi tiết"} (
                    {strategyStatus.logs.length} dòng)
                  </button>
                  {showProgressLogs && (
                    <div className="mt-1.5 max-h-40 overflow-y-auto rounded-lg bg-slate-950 p-3 font-mono text-[11px] leading-relaxed text-slate-200">
                      {strategyStatus.logs.map((log, idx) => (
                        <div key={`${log.time}-${idx}`} className="mb-0.5">
                          <span className="text-slate-500">[{formatLogTime(log.time)}]</span>{" "}
                          {log.stage !== null && (
                            <span className="text-sky-400">[Chặng {log.stage}]</span>
                          )}{" "}
                          <span
                            className={cn(
                              log.level === "error"
                                ? "text-rose-400"
                                : log.level === "success"
                                ? "text-emerald-400"
                                : log.level === "warning"
                                ? "text-amber-300"
                                : "text-slate-200"
                            )}
                          >
                            {log.message}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </CardContent>
          )}
        </Card>
      )}

      {/* View Mode Switch & Filters */}
      <Card>
        <CardContent className="space-y-3 pt-4">
          {/* Primary 7-Tab Single-Row Scrollable Strip */}
          <div className="overflow-x-auto no-scrollbar pb-0.5">
            <div className="inline-flex min-w-full items-center gap-1 rounded-xl border border-slate-200 bg-slate-100/80 p-1 text-xs sm:min-w-0">
              <button
                type="button"
                onClick={() => setViewMode("coverage")}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 font-medium transition",
                  viewMode === "coverage"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                Toàn bộ URL ({data?.url_coverage?.counts.TOTAL || 0})
              </button>
              <button
                type="button"
                onClick={() => setViewMode("draft")}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 font-medium transition",
                  viewMode === "draft"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                <MapIcon className="h-3.5 w-3.5" />
                Bản đồ chủ đề ({draftClusterCount})
              </button>
              <button
                type="button"
                onClick={() => setViewMode("table")}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 font-medium transition",
                  viewMode === "table"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                <TableIcon className="h-3.5 w-3.5" />
                Bảng Kế hoạch ({nodes.length})
              </button>
              <button
                type="button"
                onClick={() => setViewMode("merges")}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 font-medium transition",
                  viewMode === "merges"
                    ? "bg-white text-rose-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                <GitMerge className="h-3.5 w-3.5 text-rose-500" />
                Hợp nhất 301 ({mergeCount})
              </button>
              <button
                type="button"
                onClick={() => setViewMode("tree")}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 font-medium transition",
                  viewMode === "tree"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                <FolderTree className="h-3.5 w-3.5" />
                Cây thư mục
              </button>
              <button
                type="button"
                onClick={() => setViewMode("keywords")}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 font-medium transition",
                  viewMode === "keywords"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                <KeyRound className="h-3.5 w-3.5" />
                Bộ từ khóa ({masterKeywords.length})
              </button>
              <button
                type="button"
                onClick={() => setViewMode("groups")}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 font-medium transition",
                  viewMode === "groups"
                    ? "bg-white text-indigo-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                )}
              >
                <Layers className="h-3.5 w-3.5" />
                Nhóm từ khóa ({keywordGroups.length})
              </button>
            </div>
          </div>

          {/* Context-specific Filters */}
          {(viewMode === "keywords" || viewMode === "groups") && (
            <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
              <div className="relative w-64">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
                <Input
                  className="pl-8 text-xs"
                  placeholder="Tìm kiếm từ khóa..."
                  value={keywordSearch}
                  onChange={(e) => setKeywordSearch(e.target.value)}
                />
              </div>
              {viewMode === "keywords" && (
                <Select
                  className="w-36"
                  value={keywordSourceFilter}
                  onChange={(e) => setKeywordSourceFilter(e.target.value)}
                >
                  <option value="ALL">Nguồn: Tất cả</option>
                  <option value="API">kết nối dịch vụ</option>
                  <option value="GSC">Google Search Console</option>
                  <option value="SEED">Từ khóa gốc</option>
                  <option value="PAA">Câu hỏi liên quan</option>
                  <option value="AUTOCOMPLETE">Gợi ý tìm kiếm tự động</option>
                </Select>
              )}
              {data?.has_master_keywords && (
                <>
                  <a
                    href={`/api/projects/${encodeURIComponent(projectKey)}/keywords/export.csv?format=planner`}
                    download
                    className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50/70 px-3 text-xs font-medium text-blue-800 hover:bg-blue-100/70"
                    title="Tải file CSV 1 cột sạch để tải lên thẳng lên Google Keyword Planner / Ahrefs / Semrush"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Tải CSV 1 cột (Google Ads / Ahrefs)
                  </a>
                  <a
                    href={`/api/projects/${encodeURIComponent(projectKey)}/keywords/export.csv`}
                    download
                    className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Tải CSV đầy đủ
                  </a>
                </>
              )}
              <a
                href={`/api/projects/${encodeURIComponent(projectKey)}/keywords`}
                target="_blank"
                rel="noreferrer"
                className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-blue-700 hover:bg-blue-50"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                JSON kết nối dịch vụ
              </a>
            </div>
          )}

          {(viewMode === "table" || viewMode === "tree") && (
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative w-64">
                  <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
                  <Input
                    className="h-8 pl-8 text-xs"
                    placeholder="Tìm từ khóa, URL, mã bài..."
                    value={roadmapSearch}
                    onChange={(e) => setRoadmapSearch(e.target.value)}
                  />
                </div>

                <Select
                  className="h-8 w-48 text-xs"
                  value={clusterFilter}
                  onChange={(e) => setClusterFilter(e.target.value)}
                >
                  <option value="ALL">Tất cả Cụm chủ đề</option>
                  {clusters.map(([cid, cname]) => (
                    <option key={cid} value={cid}>
                      {cname}
                    </option>
                  ))}
                </Select>

                <Select
                  className="h-8 w-36 text-xs"
                  value={sectionFilter}
                  onChange={(e) => setSectionFilter(e.target.value)}
                >
                  <option value="ALL">Phân vùng: Tất cả</option>
                  <option value="CORE">Chủ đề cốt lõi</option>
                  <option value="OUTER">Chủ đề mở rộng</option>
                </Select>

                <Select
                  className="h-8 w-40 text-xs"
                  value={actionFilter}
                  onChange={(e) => setActionFilter(e.target.value)}
                >
                  <option value="ALL">Hướng xử lý: Tất cả</option>
                  <option value="NEW">Viết mới</option>
                  <option value="REFRESH">Cập nhật</option>
                  <option value="MERGE">Hợp nhất</option>
                  <option value="KEEP">Giữ nguyên</option>
                </Select>

                <Select
                  className="h-8 w-32 text-xs"
                  value={sprintFilter}
                  onChange={(e) => setSprintFilter(e.target.value)}
                >
                  <option value="ALL">Tuần: Tất cả</option>
                  {sprints.map((sp) => (
                    <option key={sp} value={String(sp)}>
                      Tuần {sp}
                    </option>
                  ))}
                </Select>

                <Select
                  className="h-8 w-44 text-xs"
                  value={pushedFilter}
                  onChange={(e) => setPushedFilter(e.target.value as "ALL" | "PUSHED" | "UNPUSHED")}
                >
                  <option value="ALL">Tiến độ: Tất cả</option>
                  <option value="PUSHED">Đã đẩy viết ({pushedCount})</option>
                  <option value="UNPUSHED">Chưa đẩy ({Math.max(0, nodes.length - pushedCount)})</option>
                </Select>
              </div>
              <span className="text-xs text-slate-500">
                Hiển thị <strong className="text-slate-800">{filteredNodes.length}</strong>/{nodes.length} bài · Đã đẩy viết:{" "}
                <strong className="text-emerald-700">{pushedCount}</strong>
              </span>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Main Content */}
      {mapQuery.isLoading ? (
        <p className="text-sm text-slate-500">Đang tải Bản đồ chủ đề &amp; Bộ từ khóa...</p>
      ) : viewMode === "draft" ? (
        <TopicalMapDraftPanel
          draft={data?.draft || null}
          checkpointApproved={Boolean(data?.checkpoint_1_approved)}
          isSaving={updateDraftMutation.isPending}
          isApproving={approveCpMutation.isPending}
          isRunningStrategy={isStrategyRunning || runStrategyMutation.isPending}
          onSaveDraft={(payload, opts) =>
            updateDraftMutation.mutate({
              payload,
              rerunFromStage3: opts?.rerunFromStage3,
            })
          }
          onApproveCp1={() => approveCpMutation.mutate("checkpoint_1")}
          onRunFromStage1={() =>
            runStrategyMutation.mutate({ from_stage: 1, to_stage: 6, auto_continue: false })
          }
          onRunFromStage3={(opts) =>
            runStrategyMutation.mutate({
              from_stage: 3,
              to_stage: 6,
              auto_continue: true,
              pause_after_stage3: opts?.pauseAfterStage3 ?? false,
            })
          }
        />
      ) : viewMode === "coverage" ? (
        <URLCoveragePanel key={selectedProjectId} projectId={selectedProjectId!} coverage={data?.url_coverage} clusters={data?.draft?.clusters || []} />
      ) : viewMode === "merges" ? (
        !data?.has_roadmap ? (
          <Card>
            <CardContent className="flex flex-col items-center justify-center py-14 text-center">
              <p className="text-sm font-semibold text-slate-800">
                Chưa có Kế hoạch nội dung (Chặng 6) để rà soát Hợp nhất và chuyển hướng
              </p>
              <Button
                size="sm"
                className="mt-4"
                onClick={() =>
                  runStrategyMutation.mutate({
                    from_stage: strategyStatus?.next_suggested_stage ?? 1,
                    to_stage: 6,
                  })
                }
                disabled={runStrategyMutation.isPending || isStrategyRunning}
              >
                <Play className="h-3.5 w-3.5" />
                Chạy Phân hệ chiến lược ngay
              </Button>
            </CardContent>
          </Card>
        ) : (
          <MergeReviewPanel
            nodes={nodes}
            clusterNameMap={clusterNameMap}
            urlHealthMap={data?.url_health_map ?? {}}
            checkpoint2Approved={Boolean(data?.checkpoint_2_approved)}
            selectedNodes={selectedNodes}
            queuingNodeIds={queuingNodeIds}
            isUpdating={updateNodeMutation.isPending}
            isApproving={approveCpMutation.isPending}
            onToggleSelectNode={toggleNode}
            onQueueNode={handleQueueSingleNode}
            onPatchNode={(nodeId, payload) =>
              updateNodeMutation.mutate({ nodeId, payload, closeOnSuccess: false })
            }
            onInspectNode={openNodeModal}
            onApproveCp2={() => approveCpMutation.mutate("checkpoint_2")}
          />
        )
      ) : viewMode === "keywords" ? (
        !data?.has_master_keywords ? (
          <Card>
            <CardContent className="flex flex-col items-center justify-center py-14 text-center">
              <p className="text-sm font-semibold text-slate-800">
                Chưa có bộ từ khóa (03_master_keywords.json)
              </p>
              <p className="mt-1 max-w-md text-xs text-slate-500">
                Nhấn "Chạy quét lại Bản đồ chủ đề" để tạo bộ từ khóa cho dự án này.
              </p>
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-4">
            {/* CSV Volume & KD Enrichment Workflow Card */}
            <Card className="border-blue-200 bg-blue-50/25">
              <CardContent className="flex flex-col gap-3 py-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-semibold text-slate-900">
                        Bổ sung Lượng tìm kiếm &amp; Độ khó từ khóa qua file CSV (Google Keyword Planner / Ahrefs / Semrush)
                      </p>
                      {hasKeywordCsvUploaded && (
                        <Badge variant="success">Đã có CSV lượng tìm kiếm / độ khó từ khóa</Badge>
                      )}
                    </div>
                    <p className="mt-0.5 text-xs text-slate-600">
                      Không cần tra từng từ một — tải danh sách {masterKeywords.length} từ khóa dạng 1 cột,
                      tải lên hàng loạt lên Google Keyword Planner / Ahrefs, xuất CSV có lượng tìm kiếm / độ khó từ khóa rồi nạp ngược lại tại đây.
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <a
                    href={`/api/projects/${encodeURIComponent(projectKey)}/keywords/export.csv?format=planner`}
                    download
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-blue-200 bg-white px-3 text-xs font-medium text-blue-800 hover:bg-blue-50"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Bước 1: Tải CSV 1 cột ({masterKeywords.length} từ khóa)
                  </a>
                  <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50">
                    <Upload className="h-3.5 w-3.5" />
                    {uploadKeywordCsvMutation.isPending
                      ? "Đang tải CSV lên..."
                      : "Bước 2: Tải lên CSV có lượng tìm kiếm / độ khó từ khóa"}
                    <input
                      type="file"
                      accept=".csv"
                      className="hidden"
                      disabled={uploadKeywordCsvMutation.isPending}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) uploadKeywordCsvMutation.mutate(f);
                        e.target.value = "";
                      }}
                    />
                  </label>
                  <Button
                    size="sm"
                    variant="default"
                    disabled={isStrategyRunning || runStrategyMutation.isPending}
                    onClick={() =>
                      runStrategyMutation.mutate({
                        from_stage: 3,
                        to_stage: 6,
                        auto_continue: true,
                        pause_after_stage3: false,
                      })
                    }
                  >
                    <Play className="h-3.5 w-3.5" />
                    Bước 3: Nạp CSV &amp; Chạy lại Chặng 3 → 6
                  </Button>
                </div>
              </CardContent>
            </Card>

            <Card>
            <CardHeader className="pb-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-sm">
                    Bộ từ khóa tổng (03_master_keywords.json)
                  </CardTitle>
                  <CardDescription>
                    Hiển thị {filteredMasterKeywords.length}/{masterKeywords.length} từ khóa
                    {data.master_keywords
                      ? ` · Raw: ${data.master_keywords.total_raw} · Đã lọc negative: ${data.master_keywords.filtered_negative_count}`
                      : ""}
                  </CardDescription>
                </div>
              </div>
            </CardHeader>
            <CardContent className="overflow-x-auto pt-2">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 font-semibold text-slate-500">
                    <th className="w-8 py-2.5">#</th>
                    <th className="py-2.5 px-2">Từ khóa</th>
                    <th className="py-2.5 px-2">Nguồn</th>
                    <th className="py-2.5 px-2 text-right">Lượng tìm kiếm</th>
                    <th className="py-2.5 px-2 text-right">Độ khó từ khóa</th>
                    <th className="py-2.5 px-2 text-right">Giá mỗi lượt nhấp ($)</th>
                    <th className="py-2.5 pl-2 text-right">Kết quả tìm kiếm hàng đầu 10</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {paginatedMasterKeywords.map((kw, idx) => {
                    const rowNum =
                      kwPageSize > 0 ? (safeKwPage - 1) * kwPageSize + idx + 1 : idx + 1;
                    const isExpanded = expandedKeyword === kw.normalized_keyword;
                    return (
                      <React.Fragment key={kw.normalized_keyword}>
                        <tr className="hover:bg-slate-50">
                          <td className="py-2.5 text-slate-400">{rowNum}</td>
                          <td className="py-2.5 px-2">
                            <p className="font-medium text-slate-900">{kw.keyword}</p>
                          </td>
                          <td className="py-2.5 px-2">
                            <Badge
                              variant={
                                kw.source === "GSC"
                                  ? "success"
                                  : kw.source === "API"
                                  ? "info"
                                  : "secondary"
                              }
                            >
                              {kw.metric_provider === "GOOGLE_ADS" ? "Google Ads" : displayLabel(kw.source)}
                            </Badge>
                          </td>
                          <td className="py-2.5 px-2 text-right font-semibold text-slate-800">
                            {formatNumber(kw.search_volume)}
                          </td>
                          <td className="py-2.5 px-2 text-right text-slate-600">
                            {kw.keyword_difficulty !== null
                              ? kw.keyword_difficulty.toFixed(1)
                              : "—"}
                          </td>
                          <td className="py-2.5 px-2 text-right text-slate-600">
                            {kw.cpc !== null
                              ? (kw.cpc_currency === "VND" || (!kw.cpc_currency && kw.cpc >= 50))
                                ? `${formatNumber(Math.round(kw.cpc))} ₫`
                                : `$${kw.cpc.toFixed(2)}`
                              : "—"}
                          </td>
                          <td className="py-2.5 pl-2 text-right">
                            {kw.serp_top10_urls.length > 0 ? (
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedKeyword(isExpanded ? null : kw.normalized_keyword)
                                }
                                className="inline-flex items-center gap-1 text-blue-600 hover:underline"
                              >
                                {isExpanded ? (
                                  <ChevronDown className="h-3.5 w-3.5" />
                                ) : (
                                  <ChevronRight className="h-3.5 w-3.5" />
                                )}
                                {kw.serp_top10_urls.length} đường dẫn
                              </button>
                            ) : (
                              <span className="text-slate-400">—</span>
                            )}
                          </td>
                        </tr>
                        {isExpanded && (
                          <tr className="bg-slate-50/80">
                            <td colSpan={7} className="px-6 py-3">
                              <p className="mb-1.5 text-[11px] font-semibold text-slate-600">
                                Kết quả tìm kiếm hàng đầu {kw.serp_top10_urls.length} trang:
                              </p>
                              <ol className="list-decimal space-y-0.5 pl-4 text-[11px] text-slate-600">
                                {kw.serp_top10_urls.map((u) => (
                                  <li key={u} className="break-all">
                                    <a
                                      href={u}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="text-blue-600 hover:underline"
                                    >
                                      {u}
                                    </a>
                                  </li>
                                ))}
                              </ol>
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
              {filteredMasterKeywords.length > 25 && (
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3 text-xs text-slate-600">
                  <div className="flex items-center gap-2">
                    <span>
                      Trang <strong>{safeKwPage}</strong> / {kwTotalPages} ({filteredMasterKeywords.length} từ khóa)
                    </span>
                    <Select
                      className="h-7 w-28 text-xs"
                      value={String(kwPageSize)}
                      onChange={(e) => setKwPageSize(Number(e.target.value))}
                    >
                      <option value="25">25 / trang</option>
                      <option value="50">50 / trang</option>
                      <option value="100">100 / trang</option>
                      <option value="0">Tất cả</option>
                    </Select>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-7 px-2.5"
                      disabled={safeKwPage <= 1}
                      onClick={() => setKwPage((p) => Math.max(1, p - 1))}
                    >
                      ← Trước
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-7 px-2.5"
                      disabled={safeKwPage >= kwTotalPages}
                      onClick={() => setKwPage((p) => Math.min(kwTotalPages, p + 1))}
                    >
                      Sau →
                    </Button>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
          </div>
        )
      ) : viewMode === "groups" ? (
        !data?.has_keyword_groups ? (
          <Card>
            <CardContent className="flex flex-col items-center justify-center py-14 text-center">
              <p className="text-sm font-semibold text-slate-800">
                Chưa có nhóm từ khóa (04_keyword_groups.json)
              </p>
              <p className="mt-1 max-w-md text-xs text-slate-500">
                Nhấn "Chạy quét lại Bản đồ chủ đề" để gom nhóm từ khóa theo độ trùng kết quả tìm kiếm.
              </p>
            </CardContent>
          </Card>
        ) : (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">
                Nhóm từ khóa theo Kết quả tìm kiếm (04_keyword_groups.json)
              </CardTitle>
              <CardDescription>
                {filteredKeywordGroups.length}/{keywordGroups.length} nhóm · Ngưỡng trùng Kết quả tìm kiếm:{" "}
                {data.keyword_groups?.serp_overlap_threshold ?? 3} trang
              </CardDescription>
            </CardHeader>
            <CardContent className="overflow-x-auto pt-2">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 font-semibold text-slate-500">
                    <th className="py-2.5 pr-2">Mã nhóm</th>
                    <th className="py-2.5 px-2">Từ khóa chính &amp; Từ khóa phụ</th>
                    <th className="py-2.5 px-2">Nhu cầu tìm kiếm</th>
                    <th className="py-2.5 px-2">Loại trang</th>
                    <th className="py-2.5 px-2 text-right">Tổng lượng tìm kiếm</th>
                    <th className="py-2.5 pl-2 text-right">Độ khó trung bình</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {paginatedKeywordGroups.map((g) => (
                    <tr key={g.group_id} className="hover:bg-slate-50 align-top">
                      <td className="py-2.5 pr-2 font-mono text-[11px] text-slate-500">
                        {g.group_id}
                      </td>
                      <td className="py-2.5 px-2">
                        <p className="font-semibold text-slate-900">{g.main_keyword}</p>
                        {g.secondary_keywords.length > 0 && (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {g.secondary_keywords.map((sk) => (
                              <span
                                key={sk}
                                className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600"
                              >
                                {sk}
                              </span>
                            ))}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-2">
                        <Badge variant="outline">{displayLabel(g.search_intent)}</Badge>
                      </td>
                      <td className="py-2.5 px-2">
                        <Badge variant="secondary">{displayLabel(g.page_type)}</Badge>
                      </td>
                      <td className="py-2.5 px-2 text-right font-semibold text-slate-800">
                        {formatNumber(g.total_search_volume)}
                      </td>
                      <td className="py-2.5 pl-2 text-right text-slate-600">
                        {g.avg_kd !== null ? g.avg_kd.toFixed(1) : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {filteredKeywordGroups.length > 25 && (
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3 text-xs text-slate-600">
                  <div className="flex items-center gap-2">
                    <span>
                      Trang <strong>{safeGroupPage}</strong> / {groupTotalPages} ({filteredKeywordGroups.length} nhóm)
                    </span>
                    <Select
                      className="h-7 w-28 text-xs"
                      value={String(groupPageSize)}
                      onChange={(e) => setGroupPageSize(Number(e.target.value))}
                    >
                      <option value="25">25 / trang</option>
                      <option value="50">50 / trang</option>
                      <option value="100">100 / trang</option>
                      <option value="0">Tất cả</option>
                    </Select>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-7 px-2.5"
                      disabled={safeGroupPage <= 1}
                      onClick={() => setGroupPage((p) => Math.max(1, p - 1))}
                    >
                      ← Trước
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-7 px-2.5"
                      disabled={safeGroupPage >= groupTotalPages}
                      onClick={() => setGroupPage((p) => Math.min(groupTotalPages, p + 1))}
                    >
                      Sau →
                    </Button>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        )
      ) : !data?.has_roadmap ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-14 text-center">
            <p className="text-sm font-semibold text-slate-800">
              Dự án chưa có Kế hoạch nội dung (06_roadmap_and_links.json)
            </p>
            <p className="mt-1 max-w-md text-xs text-slate-500">
              Nhấn "Chạy quét lại Bản đồ chủ đề" để Agent chạy toàn bộ Phân hệ chiến lược (Chặng 1 → 6) với kết nối dịch vụ
              thật.
            </p>
            <Button
              size="sm"
              className="mt-4"
              onClick={() =>
                runStrategyMutation.mutate({
                  from_stage: strategyStatus?.next_suggested_stage ?? 1,
                  to_stage: 6,
                })
              }
              disabled={runStrategyMutation.isPending || isStrategyRunning}
            >
              <Play className="h-3.5 w-3.5" />
              {canResumeFromStage && strategyStatus
                ? `Chạy tiếp Chặng ${strategyStatus.next_suggested_stage} → 6`
                : "Chạy Phân hệ chiến lược ngay"}
            </Button>
          </CardContent>
        </Card>
      ) : viewMode === "table" ? (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/70 px-4 py-2 text-[11px] text-slate-600">
            <span>
              Bấm <strong className="text-slate-900">Đẩy Bài viết</strong> ngay trên từng dòng để chạy lẻ 1 bài, hoặc tích chọn nhiều bài để đẩy hàng loạt ở thanh nổi phía dưới.
            </span>
            {selectedNodes.length > 0 && (
              <span className="font-semibold text-blue-700">
                Đang chọn {selectedNodes.length} bài
              </span>
            )}
          </div>
          <CardContent className="overflow-x-auto pt-2">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 font-semibold text-slate-500">
                  <th className="w-8 py-2.5">
                    <input
                      type="checkbox"
                      className="h-4 w-4 cursor-pointer rounded border-slate-300 accent-blue-600"
                      title="Chọn / bỏ chọn tất cả bài đang hiển thị (trừ Giữ nguyên)"
                      checked={
                        filteredActionableIds.length > 0 &&
                        filteredActionableIds.every((id) => selectedNodes.includes(id))
                      }
                      onChange={(e) => {
                        if (e.target.checked) {
                          setSelectedNodes((prev) =>
                            Array.from(new Set([...prev, ...filteredActionableIds]))
                          );
                        } else {
                          const removeSet = new Set(filteredActionableIds);
                          setSelectedNodes((prev) => prev.filter((id) => !removeSet.has(id)));
                        }
                      }}
                    />
                  </th>
                  <th className="py-2.5 pr-2">Vai trò</th>
                  <th className="py-2.5 px-1.5">Từ khóa chính &amp; URL</th>
                  <th className="py-2.5 px-1.5">Hướng xử lý</th>
                  <th className="py-2.5 px-1.5 text-right">Volume</th>
                  <th className="py-2.5 px-1.5 text-center">Link</th>
                  <th className="py-2.5 px-1.5 text-right">Điểm</th>
                  <th className="py-2.5 px-1.5 text-center">Tuần</th>
                  <th className="py-2.5 px-1.5">Trạng thái</th>
                  <th className="py-2.5 pl-1.5 text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {paginatedNodes.map((node) => {
                  const liveJob = data.node_job_statuses[node.node_id];
                  const jobMeta = liveJob ? getJobRecordStageMeta(liveJob) : null;
                  const outCount = node.internal_links_out?.length ?? 0;
                  const inCount = node.internal_links_in?.length ?? 0;
                  const isSelected = selectedNodes.includes(node.node_id);
                  const isQueuing = queuingNodeIds.includes(node.node_id);
                  const canQueue = node.action_tag !== "KEEP";
                  return (
                    <tr
                      key={node.node_id}
                      className={cn(
                        "align-top transition-colors",
                        isSelected
                          ? "bg-blue-50/70 hover:bg-blue-50"
                          : liveJob
                          ? "bg-emerald-50/40 hover:bg-emerald-50/70"
                          : "hover:bg-slate-50"
                      )}
                    >
                      <td className="py-2.5">
                        <input
                          type="checkbox"
                          className="h-4 w-4 cursor-pointer rounded border-slate-300 accent-blue-600 disabled:cursor-not-allowed"
                          disabled={!canQueue}
                          checked={isSelected}
                          onChange={() => toggleNode(node.node_id)}
                          title={
                            canQueue
                              ? "Chọn để đẩy hàng loạt vào hàng đợi bài viết"
                              : "Bài Giữ nguyên (giữ nguyên) không cần đẩy vào Bài viết"
                          }
                        />
                      </td>
                      <td className="py-2.5 pr-2">
                        <div className="flex flex-wrap items-center gap-1">
                          <span className="font-mono text-[10px] font-semibold text-slate-500">
                            {node.node_id}
                          </span>
                          <Badge variant={node.role === "PILLAR" ? "default" : "outline"} className="px-1.5 py-0 text-[10px]">
                            {displayLabel(node.role)}
                          </Badge>
                          <Badge variant={node.section === "CORE" ? "info" : "secondary"} className="px-1.5 py-0 text-[10px]">
                            {displayLabel(node.section)}
                          </Badge>
                        </div>
                        <p className="mt-1 max-w-[175px] truncate text-[10px] text-slate-400" title={`${displayLabel(node.search_intent)} · ${displayLabel(node.page_type)}`}>
                          {displayLabel(node.search_intent)} · {displayLabel(node.page_type)}
                        </p>
                      </td>
                      <td className="max-w-[270px] py-2.5 px-1.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => openNodeModal(node, "detail")}
                            className="text-left font-semibold text-slate-900 hover:text-indigo-700 hover:underline"
                          >
                            {node.main_keyword}
                          </button>
                          {liveJob && (
                            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-100 px-1.5 py-0 text-[10px] font-semibold text-emerald-800">
                              <CheckCircle2 className="h-2.5 w-2.5" />
                              Đã đẩy
                            </span>
                          )}
                        </div>
                        {node.action_tag === "NEW" || !node.target_url ? (
                          <p className="mt-0.5 text-[11px] italic text-slate-400">
                            Bài viết mới — chưa cần URL sẵn
                          </p>
                        ) : (
                          <div className="mt-0.5 flex items-center gap-1">
                            <a
                              href={node.target_url}
                              target="_blank"
                              rel="noreferrer"
                              className="max-w-[230px] truncate text-[11px] text-indigo-600 hover:underline"
                            >
                              {node.target_url}
                            </a>
                            <ExternalLink className="h-3 w-3 shrink-0 text-slate-400" />
                          </div>
                        )}
                        {node.secondary_keywords.length > 0 && (
                          <p className="mt-0.5 max-w-[250px] truncate text-[10.5px] text-slate-400">
                            Phụ ({node.secondary_keywords.length}):{" "}
                            {node.secondary_keywords.join(" · ")}
                          </p>
                        )}
                        {node.cannibal_urls.length > 0 && (
                          <button
                            type="button"
                            onClick={() => openNodeModal(node, "edit")}
                            className="mt-1 inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2 py-0.5 text-[10px] font-semibold text-rose-700 hover:bg-rose-100"
                          >
                            <AlertTriangle className="h-3 w-3" />
                            {node.cannibal_urls.length} Trang trùng chủ đề (301) — Bấm để xem/gỡ
                          </button>
                        )}
                      </td>
                      <td className="py-2.5 px-2">
                        <Badge variant={actionVariant(node.action_tag)}>{displayLabel(node.action_tag)}</Badge>
                      </td>
                      <td className="py-2.5 px-2 text-right">
                        <p className="font-medium text-slate-800">
                          {formatNumber(node.total_search_volume)}
                        </p>
                        <p className="text-[10px] text-slate-400">
                          {node.gsc_avg_position !== null
                            ? `Pos #${node.gsc_avg_position.toFixed(1)}`
                            : node.avg_kd !== null
                            ? `KD ${node.avg_kd.toFixed(0)}`
                            : "—"}
                        </p>
                      </td>
                      <td className="py-2.5 px-2 text-center">
                        {node.action_tag === "NEW" ? (
                          <span
                            className="text-[11px] text-slate-400"
                            title="Bài mới không tạo sẵn liên kết nội bộ — đi link riêng ở Bước 2 sau khi duyệt nội dung"
                          >
                            —
                          </span>
                        ) : (
                          <button
                            type="button"
                            onClick={() => openNodeModal(node, "detail")}
                            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-600 hover:border-blue-300 hover:text-blue-700"
                            title="Xem danh sách Liên kết nội bộ đi hiện có"
                          >
                            <Link2 className="h-3 w-3" />
                            {outCount} đi
                          </button>
                        )}
                      </td>
                      <td className="py-2.5 px-2 text-right font-semibold text-slate-900">
                        {node.priority_score.toFixed(1)}
                      </td>
                      <td className="py-2.5 px-2 text-center text-slate-600">
                        {node.sprint_week ? `W${node.sprint_week}` : "—"}
                      </td>
                      <td className="py-2.5 px-2">
                        {jobMeta ? (
                          <span
                            className={cn(
                              "inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium",
                              jobMeta.color
                            )}
                          >
                            {jobMeta.label}
                          </span>
                        ) : (
                          <span className="text-slate-400">Chưa chạy</span>
                        )}
                      </td>
                      <td className="py-2.5 pl-2 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1 whitespace-nowrap">
                          {canQueue && (
                            <button
                              type="button"
                              disabled={isQueuing}
                              onClick={() => handleQueueSingleNode(node.node_id)}
                              className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-md bg-slate-900 px-2.5 py-1 text-[11px] font-medium text-white shadow-2xs transition hover:bg-blue-700 disabled:opacity-50"
                              title="Đẩy ngay bài này vào hàng đợi bài viết để Agent viết / tối ưu"
                            >
                              {isQueuing ? (
                                <Loader2 className="h-3 w-3 animate-spin" />
                              ) : (
                                <Send className="h-3 w-3" />
                              )}
                              <span>{isQueuing ? "Đang đẩy..." : liveJob ? "Chạy lại" : "Đẩy Bài viết"}</span>
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => openNodeModal(node, "detail")}
                            className="rounded-md border border-slate-200 bg-white p-1.5 text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                            title="Xem chi tiết & Liên kết nội bộ"
                          >
                            <Eye className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => openNodeModal(node, "edit")}
                            className="rounded-md border border-slate-200 bg-white p-1.5 text-slate-600 hover:bg-blue-50 hover:text-blue-700"
                            title="Chỉnh sửa Mục nội dung / Hướng xử lý / Trang trùng chủ đề cần chuyển hướng"
                          >
                            <Edit3 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {filteredNodes.length > 25 && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3 text-xs text-slate-600">
                <div className="flex items-center gap-2">
                  <span>
                    Hiển thị{" "}
                    <strong>
                      {roadmapPageSize > 0
                        ? `${(safeRoadmapPage - 1) * roadmapPageSize + 1}–${Math.min(
                            safeRoadmapPage * roadmapPageSize,
                            filteredNodes.length
                          )}`
                        : `1–${filteredNodes.length}`}
                    </strong>{" "}
                    / {filteredNodes.length} bài (Trang {safeRoadmapPage}/{roadmapTotalPages})
                  </span>
                  <Select
                    className="h-7 w-28 text-xs"
                    value={String(roadmapPageSize)}
                    onChange={(e) => setRoadmapPageSize(Number(e.target.value))}
                  >
                    <option value="25">25 / trang</option>
                    <option value="50">50 / trang</option>
                    <option value="100">100 / trang</option>
                    <option value="0">Tất cả</option>
                  </Select>
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-7 px-2.5"
                    disabled={safeRoadmapPage <= 1}
                    onClick={() => setRoadmapPage((p) => Math.max(1, p - 1))}
                  >
                    ← Trang trước
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-7 px-2.5"
                    disabled={safeRoadmapPage >= roadmapTotalPages}
                    onClick={() => setRoadmapPage((p) => Math.min(roadmapTotalPages, p + 1))}
                  >
                    Trang sau →
                  </Button>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-4">
          {groupedByCluster.map(([cid, cNodes]) => {
            const clusterLabel = clusterNameMap.get(cid) || cid;
            const pillars = cNodes.filter((n) => n.role === "PILLAR");
            const supporting = cNodes.filter((n) => n.role !== "PILLAR");
            const clusterActionableIds = cNodes
              .filter((n) => n.action_tag !== "KEEP")
              .map((n) => n.node_id);
            const allClusterSelected =
              clusterActionableIds.length > 0 &&
              clusterActionableIds.every((id) => selectedNodes.includes(id));
            return (
              <Card key={cid}>
                <CardHeader className="pb-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <CardTitle>{clusterLabel}</CardTitle>
                      <Badge variant="secondary">{cNodes.length} bài</Badge>
                    </div>
                    {clusterActionableIds.length > 0 && (
                      <Button
                        type="button"
                        size="sm"
                        variant={allClusterSelected ? "secondary" : "outline"}
                        onClick={() => {
                          if (allClusterSelected) {
                            const removeSet = new Set(clusterActionableIds);
                            setSelectedNodes((prev) => prev.filter((id) => !removeSet.has(id)));
                          } else {
                            setSelectedNodes((prev) =>
                              Array.from(new Set([...prev, ...clusterActionableIds]))
                            );
                          }
                        }}
                      >
                        {allClusterSelected
                          ? `Bỏ chọn cụm (${clusterActionableIds.length})`
                          : `Chọn cả cụm (${clusterActionableIds.length})`}
                      </Button>
                    )}
                  </div>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  {pillars.map((p) => {
                    const isSelected = selectedNodes.includes(p.node_id);
                    const isQueuing = queuingNodeIds.includes(p.node_id);
                    const canQueue = p.action_tag !== "KEEP";
                    return (
                    <div
                      key={p.node_id}
                      className={cn(
                        "flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 transition-colors",
                        isSelected
                          ? "border-blue-400 bg-blue-100/60 ring-1 ring-blue-200"
                          : "border-blue-200 bg-blue-50/50"
                      )}
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          type="checkbox"
                          className="h-4 w-4 cursor-pointer rounded border-slate-300 accent-blue-600 disabled:cursor-not-allowed"
                          disabled={!canQueue}
                          checked={isSelected}
                          onChange={() => toggleNode(p.node_id)}
                          title={
                            canQueue
                              ? "Chọn để đẩy hàng loạt vào hàng đợi bài viết"
                              : "Bài Giữ nguyên không cần đẩy vào Bài viết"
                          }
                        />
                        <Badge variant="default">Bài trụ cột</Badge>
                        <button
                          type="button"
                          onClick={() => openNodeModal(p, "detail")}
                          className="font-semibold text-slate-900 hover:text-blue-700 hover:underline"
                        >
                          {p.main_keyword}
                        </button>
                        {p.cannibal_urls.length > 0 && (
                          <Badge variant="destructive">{p.cannibal_urls.length} đường dẫn 301</Badge>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge variant={actionVariant(p.action_tag)}>{displayLabel(p.action_tag)}</Badge>
                        <span className="text-slate-600">
                          Lượng tìm kiếm: {formatNumber(p.total_search_volume)}
                        </span>
                        <span className="font-semibold">Điểm: {p.priority_score.toFixed(0)}</span>
                        {canQueue && (
                          <button
                            type="button"
                            disabled={isQueuing}
                            onClick={() => handleQueueSingleNode(p.node_id)}
                            className="inline-flex items-center gap-1 rounded-md bg-slate-900 px-2 py-1 text-[11px] font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                            title="Đẩy ngay bài này vào hàng đợi bài viết"
                          >
                            {isQueuing ? (
                              <Loader2 className="h-3 w-3 animate-spin" />
                            ) : (
                              <Send className="h-3 w-3" />
                            )}
                            <span>{isQueuing ? "Đang đẩy..." : "Đẩy Bài viết"}</span>
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => openNodeModal(p, "edit")}
                          className="rounded border border-slate-200 bg-white p-1 text-slate-600 hover:text-blue-700"
                          title="Xem / Sửa mục nội dung"
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                    );
                  })}
                  <div className="ml-6 space-y-1.5 border-l-2 border-slate-200 pl-3">
                    {supporting.map((s) => {
                      const isSelected = selectedNodes.includes(s.node_id);
                      const isQueuing = queuingNodeIds.includes(s.node_id);
                      const canQueue = s.action_tag !== "KEEP";
                      return (
                      <div
                        key={s.node_id}
                        className={cn(
                          "flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 transition-colors",
                          isSelected
                            ? "border-blue-400 bg-blue-50/70 ring-1 ring-blue-200"
                            : "border-slate-200 bg-white"
                        )}
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <input
                            type="checkbox"
                            className="h-4 w-4 cursor-pointer rounded border-slate-300 accent-blue-600 disabled:cursor-not-allowed"
                            disabled={!canQueue}
                            checked={isSelected}
                            onChange={() => toggleNode(s.node_id)}
                            title={
                              canQueue
                                ? "Chọn để đẩy hàng loạt vào hàng đợi bài viết"
                                : "Bài Giữ nguyên không cần đẩy vào Bài viết"
                            }
                          />
                          <Badge variant="outline">Bài bổ trợ</Badge>
                          <button
                            type="button"
                            onClick={() => openNodeModal(s, "detail")}
                            className="font-medium text-slate-800 hover:text-blue-700 hover:underline"
                          >
                            {s.main_keyword}
                          </button>
                          {s.cannibal_urls.length > 0 && (
                            <Badge variant="destructive">{s.cannibal_urls.length} đường dẫn 301</Badge>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge variant={actionVariant(s.action_tag)}>{displayLabel(s.action_tag)}</Badge>
                          <span className="text-slate-500">
                            Lượng tìm kiếm: {formatNumber(s.total_search_volume)}
                          </span>
                          <span className="font-medium">Điểm: {s.priority_score.toFixed(0)}</span>
                          {canQueue && (
                            <button
                              type="button"
                              disabled={isQueuing}
                              onClick={() => handleQueueSingleNode(s.node_id)}
                              className="inline-flex items-center gap-1 rounded-md bg-slate-900 px-2 py-1 text-[11px] font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                              title="Đẩy ngay bài này vào hàng đợi bài viết"
                            >
                              {isQueuing ? (
                                <Loader2 className="h-3 w-3 animate-spin" />
                              ) : (
                                <Send className="h-3 w-3" />
                              )}
                              <span>{isQueuing ? "Đang đẩy..." : "Đẩy Bài viết"}</span>
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => openNodeModal(s, "edit")}
                            className="rounded border border-slate-200 bg-white p-1 text-slate-600 hover:text-blue-700"
                            title="Xem / Sửa mục nội dung"
                          >
                            <Edit3 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                      );
                    })}
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {/* Sticky Floating Bulk Action Bar — always visible when >= 1 node selected */}
      {selectedNodes.length > 0 && (
        <div
          role="region"
          aria-label="Thanh thao tác hàng loạt"
          className="sticky bottom-4 z-30 mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-700/80 bg-slate-900/95 px-4 py-3 text-white shadow-2xl backdrop-blur-sm"
        >
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex h-7 min-w-7 items-center justify-center rounded-full bg-blue-500 px-2 text-xs font-bold text-white">
              {selectedNodes.length}
            </span>
            <div>
              <p className="text-xs font-semibold text-white">
                Đã chọn {selectedNodes.length} bài viết để xử lý
              </p>
              <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-300">
                {selectedBreakdown.NEW > 0 && (
                  <span className="rounded bg-sky-500/20 px-1.5 py-0.5 text-sky-200">
                    {selectedBreakdown.NEW} Viết mới
                  </span>
                )}
                {selectedBreakdown.REFRESH > 0 && (
                  <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-amber-200">
                    {selectedBreakdown.REFRESH} Cập nhật
                  </span>
                )}
                {selectedBreakdown.MERGE > 0 && (
                  <span className="rounded bg-rose-500/20 px-1.5 py-0.5 text-rose-200">
                    {selectedBreakdown.MERGE} Hợp nhất
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="text-slate-300 hover:bg-slate-800 hover:text-white"
              disabled={queueNodesMutation.isPending}
              onClick={() => setSelectedNodes([])}
            >
              <X className="h-3.5 w-3.5" />
              Bỏ chọn tất cả
            </Button>
            <Button
              type="button"
              size="sm"
              variant="success"
              className="font-semibold shadow-md"
              disabled={queueNodesMutation.isPending}
              onClick={handleQueueSelectedNodes}
            >
              {queueNodesMutation.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Send className="h-3.5 w-3.5" />
              )}
              {queueNodesMutation.isPending
                ? "Đang đẩy vào hàng đợi bài viết..."
                : `Đẩy ${selectedNodes.length} bài vào hàng đợi bài viết`}
            </Button>
          </div>
        </div>
      )}

      {/* Floating Toast Notification — always visible regardless of scroll position */}
      {notice && (
        <div
          role="status"
          className={cn(
            "fixed right-6 z-50 flex max-w-md items-start gap-3 rounded-xl border px-4 py-3 text-xs shadow-xl backdrop-blur-sm transition-all",
            selectedNodes.length > 0 ? "bottom-24" : "bottom-6",
            notice.variant === "error"
              ? "border-rose-200 bg-rose-50/95 text-rose-900"
              : notice.variant === "info"
              ? "border-blue-200 bg-white/95 text-slate-800 ring-1 ring-blue-500/20"
              : "border-emerald-200 bg-white/95 text-slate-800 ring-1 ring-emerald-500/20"
          )}
        >
          {notice.variant === "error" ? (
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
          ) : (
            <CheckCircle2
              className={cn(
                "mt-0.5 h-4 w-4 shrink-0",
                notice.variant === "info" ? "text-blue-600" : "text-emerald-600"
              )}
            />
          )}
          <div className="min-w-0 flex-1 space-y-1.5">
            <p className="font-medium leading-snug">{notice.message}</p>
            {notice.showJobsLink && (
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setNotice(null);
                    onNavigateToJobs();
                  }}
                  className="font-semibold text-blue-700 underline hover:text-blue-900"
                >
                  Theo dõi tiến độ bài viết →
                </button>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => setNotice(null)}
            className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            title="Đóng thông báo"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Full Node Detail & Editor Modal */}
      <RoadmapNodeDialog
        node={inspectedNode}
        initialTab={inspectedTab}
        allNodes={nodes}
        clusters={clusters}
        isSaving={updateNodeMutation.isPending}
        isDeleting={deleteNodeMutation.isPending}
        isQueuing={Boolean(inspectedNode && queuingNodeIds.includes(inspectedNode.node_id))}
        onClose={() => setInspectedNodeId(null)}
        onSave={(nodeId, payload) =>
          updateNodeMutation.mutate({ nodeId, payload, closeOnSuccess: true })
        }
        onDelete={(nodeId) => deleteNodeMutation.mutate(nodeId)}
        onQueueNode={handleQueueSingleNode}
      />

      <ModuleResetDialog
        open={moduleResetOpen}
        onClose={() => setModuleResetOpen(false)}
        projectId={selectedProjectId}
        moduleId="strategy"
        onResetSuccess={(res) => {
          setSelectedNodes([]);
          setInspectedNodeId(null);
          showNotice(res.message);
        }}
      />
    </div>
  );
}
