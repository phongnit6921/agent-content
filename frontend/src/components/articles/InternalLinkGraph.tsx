import React, { useEffect, useMemo, useState } from "react";
import { ArrowRight, ExternalLink, Layers, Network, Target } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type {
  ApprovalDetailResponse,
  ExtractedLinkItem,
  RoadmapNode,
  TopicalCluster,
  TopicalMapResponse,
} from "@/types/api";

export type GraphScope = "pillar" | "topical-map" | "site";

interface InternalLinkGraphProps {
  topicalMap?: TopicalMapResponse | null;
  detail?: ApprovalDetailResponse | null;
  extractedLinks: ExtractedLinkItem[];
  scope: GraphScope;
  onScopeChange: (scope: GraphScope) => void;
}

type NodeKind = "PILLAR" | "SUPPORTING" | "ACTIVE" | "CROSS_PILLAR" | "SERVICE";

interface VisualNode {
  id: string;
  label: string;
  fullTitle: string;
  url: string;
  clusterId: string | null;
  clusterName: string;
  role: "PILLAR" | "SUPPORTING" | "SERVICE";
  kind: NodeKind;
  isActive: boolean;
  isSynthetic?: boolean;
  inRoadmap: boolean;
}

interface VisualEdge {
  id: string;
  from: string;
  to: string;
  type:
    | "ACTUAL_IN_PILLAR"
    | "ACTUAL_CROSS_PILLAR"
    | "ACTUAL_SERVICE"
    | "SUPPORTING_TO_PILLAR"
    | "PILLAR_TO_SUPPORTING"
    | "LATERAL"
    | "SERVICE_OR_SPECIALTY"
    | "CONTEXTUAL_RELATED";
  isActual: boolean;
  anchorText?: string;
  targetUrl?: string;
}

interface ClusterSummary {
  clusterId: string;
  clusterName: string;
  section: "CORE" | "OUTER";
  pillarNode: RoadmapNode | null;
  nodes: RoadmapNode[];
  intraLinks: number;
  crossLinksOut: number;
  serviceLinksOut: number;
  unlinkedCount: number;
  hasActiveArticle: boolean;
  actualLinksFromActive: number;
}

function normalizeUrl(raw?: string | null): string {
  if (!raw) return "";
  try {
    const trimmed = raw.trim().toLowerCase();
    if (!trimmed) return "";
    const withProto = /^https?:\/\//.test(trimmed) ? trimmed : `https://${trimmed}`;
    const u = new URL(withProto);
    const host = u.hostname.replace(/^www\./, "");
    const path = u.pathname.replace(/\/+$/, "");
    return `${host}${path}`;
  } catch {
    return raw
      .trim()
      .toLowerCase()
      .replace(/^https?:\/\/(www\.)?/, "")
      .replace(/[?#].*$/, "")
      .replace(/\/+$/, "");
  }
}

function extractSlug(raw?: string | null): string {
  if (!raw) return "";
  const norm = normalizeUrl(raw);
  const parts = norm.split("/").filter(Boolean);
  // parts[0] is host if full url
  if (parts.length <= 1) return "";
  return parts[parts.length - 1] || "";
}

function normalizeText(raw?: string | null): string {
  if (!raw) return "";
  return raw
    .trim()
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/[^a-z0-9\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function isServiceOrSpecialtyUrl(rawUrl: string, pageType?: string): boolean {
  if (pageType === "SERVICE_PRODUCT_PAGE") return true;
  const norm = normalizeUrl(rawUrl);
  const slug = extractSlug(rawUrl);
  if (
    slug.startsWith("dich-vu-") ||
    slug.startsWith("chuyen-khoa-") ||
    slug.startsWith("goi-") ||
    slug.startsWith("san-pham-") ||
    slug.startsWith("giai-phap-")
  ) {
    return true;
  }
  return (
    norm.includes("/chuyen-khoa/") ||
    norm.includes("/dich-vu/") ||
    norm.includes("/goi-kham/")
  );
}

function truncateLabel(text: string, max = 24): string {
  const clean = text.trim();
  if (clean.length <= max) return clean;
  return `${clean.slice(0, max - 1)}…`;
}

function humanizeUrl(rawUrl: string): string {
  const slug = extractSlug(rawUrl);
  if (!slug) return rawUrl;
  return slug.replace(/-/g, " ");
}

function resolveActiveRoadmapNode(
  nodes: RoadmapNode[],
  detail?: ApprovalDetailResponse | null
): RoadmapNode | null {
  if (!detail || nodes.length === 0) return null;

  const candidateNodeIds = [
    detail.job.node_id,
    detail.payload?.node_id,
    detail.content_brief?.node_id,
  ].filter((v): v is string => Boolean(v && v.trim()));

  for (const nid of candidateNodeIds) {
    const byId = nodes.find((n) => n.node_id === nid);
    if (byId) return byId;
  }

  const candidateUrls = [
    detail.job.target_url,
    detail.payload?.target_url,
    detail.serp_preview?.url,
  ]
    .map((u) => normalizeUrl(u))
    .filter(Boolean);

  for (const url of candidateUrls) {
    const byUrl = nodes.find((n) => n.target_url && normalizeUrl(n.target_url) === url);
    if (byUrl) return byUrl;
  }

  const candidateSlugs = [
    detail.job.slug,
    detail.payload?.slug,
    detail.payload?.metadata?.url_slug,
    detail.content_brief?.slug,
  ]
    .map((s) => (s || "").trim().toLowerCase().replace(/^\/+|\/+$/g, ""))
    .filter(Boolean);

  for (const slug of candidateSlugs) {
    const bySlug = nodes.find((n) => n.target_url && extractSlug(n.target_url) === slug);
    if (bySlug) return bySlug;
  }

  const candidateKeywords = [
    detail.content_brief?.main_keyword,
    detail.payload?.metadata?.focus_keyword,
    detail.payload?.metadata?.seo_title,
  ]
    .map((k) => normalizeText(k))
    .filter((k) => k.length >= 6);

  for (const kw of candidateKeywords) {
    const byKw = nodes.find((n) => normalizeText(n.main_keyword) === kw);
    if (byKw) return byKw;
  }

  return null;
}

export function InternalLinkGraph({
  topicalMap,
  detail,
  extractedLinks,
  scope,
  onScopeChange,
}: InternalLinkGraphProps) {
  const roadmapNodes = topicalMap?.roadmap?.nodes || [];
  const draftClusters = topicalMap?.draft?.clusters || [];

  const clusterMetaMap = useMemo(() => {
    const map = new Map<string, TopicalCluster>();
    for (const c of draftClusters) {
      map.set(c.cluster_id, c);
    }
    return map;
  }, [draftClusters]);

  const nodeById = useMemo(
    () => new Map(roadmapNodes.map((n) => [n.node_id, n])),
    [roadmapNodes]
  );

  const nodeByNormUrl = useMemo(() => {
    const map = new Map<string, RoadmapNode>();
    for (const n of roadmapNodes) {
      const norm = normalizeUrl(n.target_url);
      if (norm && !map.has(norm)) map.set(norm, n);
    }
    return map;
  }, [roadmapNodes]);

  const nodeBySlug = useMemo(() => {
    const map = new Map<string, RoadmapNode>();
    for (const n of roadmapNodes) {
      const slug = extractSlug(n.target_url);
      if (slug && !map.has(slug)) map.set(slug, n);
    }
    return map;
  }, [roadmapNodes]);

  const activeRoadmapNode = useMemo(
    () => resolveActiveRoadmapNode(roadmapNodes, detail),
    [roadmapNodes, detail]
  );

  const activeArticleTitle =
    detail?.payload?.metadata?.seo_title ||
    detail?.content_brief?.main_keyword ||
    activeRoadmapNode?.main_keyword ||
    detail?.job.slug ||
    "Bài viết đang chọn";

  const activeArticleUrl =
    detail?.job.target_url ||
    detail?.payload?.target_url ||
    activeRoadmapNode?.target_url ||
    "";

  const activeNodeId =
    activeRoadmapNode?.node_id ||
    detail?.job.node_id ||
    detail?.payload?.node_id ||
    "active_article_node";

  // Resolve each actual extracted link to a roadmap node (if present) or synthetic target
  const resolvedActualLinks = useMemo(() => {
    const seen = new Set<string>();
    return extractedLinks
      .filter((lnk) => Boolean(lnk.href && lnk.href.trim()))
      .map((lnk, idx) => {
        const norm = normalizeUrl(lnk.href);
        const slug = extractSlug(lnk.href);
        const matchedNode =
          (norm ? nodeByNormUrl.get(norm) : undefined) ||
          (slug ? nodeBySlug.get(slug) : undefined) ||
          null;
        const targetId = matchedNode ? matchedNode.node_id : `ext_link_${norm || idx}`;
        const isService = isServiceOrSpecialtyUrl(lnk.href, matchedNode?.page_type);
        const dedupKey = `${targetId}`;
        if (seen.has(dedupKey)) return null;
        seen.add(dedupKey);
        return {
          link: lnk,
          normUrl: norm,
          matchedNode,
          targetId,
          isService,
        };
      })
      .filter((item): item is NonNullable<typeof item> => item !== null);
  }, [extractedLinks, nodeByNormUrl, nodeBySlug]);

  // Determine the active article's cluster: prefer roadmap node's cluster, fallback to majority cluster of matched links
  const inferredActiveClusterId = useMemo(() => {
    if (activeRoadmapNode?.cluster_id) return activeRoadmapNode.cluster_id;
    const counts = new Map<string, number>();
    for (const item of resolvedActualLinks) {
      const cid = item.matchedNode?.cluster_id;
      if (cid) counts.set(cid, (counts.get(cid) || 0) + 1);
    }
    let best: string | null = null;
    let bestCount = 0;
    for (const [cid, cnt] of counts.entries()) {
      if (cnt > bestCount) {
        best = cid;
        bestCount = cnt;
      }
    }
    return best;
  }, [activeRoadmapNode, resolvedActualLinks]);

  const [manualClusterId, setManualClusterId] = useState<string | null>(null);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [selectedClusterId, setSelectedClusterId] = useState<string | null>(null);

  // Reset manual overrides when switching active article
  useEffect(() => {
    setManualClusterId(null);
    setSelectedNodeId(null);
    setHoveredNodeId(null);
    setSelectedClusterId(inferredActiveClusterId);
  }, [detail?.job.job_id, inferredActiveClusterId]);

  const currentPillarClusterId = manualClusterId ?? inferredActiveClusterId;

  // Build summaries for ALL clusters across the Topical Map
  const clusterSummaries = useMemo<ClusterSummary[]>(() => {
    const grouped = new Map<string, RoadmapNode[]>();
    for (const n of roadmapNodes) {
      const cid = n.cluster_id || "unassigned";
      const arr = grouped.get(cid) || [];
      arr.push(n);
      grouped.set(cid, arr);
    }
    for (const c of draftClusters) {
      if (!grouped.has(c.cluster_id)) grouped.set(c.cluster_id, []);
    }

    const actualToCluster = new Map<string, number>();
    for (const item of resolvedActualLinks) {
      const cid = item.matchedNode?.cluster_id;
      if (cid) actualToCluster.set(cid, (actualToCluster.get(cid) || 0) + 1);
    }

    const list: ClusterSummary[] = [];
    for (const [cid, cnodes] of grouped.entries()) {
      const meta = clusterMetaMap.get(cid);
      const pillarNode = cnodes.find((n) => n.role === "PILLAR") || null;
      const section: "CORE" | "OUTER" =
        meta?.section || (cnodes[0]?.section === "OUTER" ? "OUTER" : "CORE");
      const clusterName =
        meta?.cluster_name || pillarNode?.main_keyword || cid;

      let intraLinks = 0;
      let crossLinksOut = 0;
      let serviceLinksOut = 0;
      let unlinkedCount = 0;

      for (const n of cnodes) {
        const outs = n.internal_links_out || [];
        const ins = n.internal_links_in || [];
        const isCurrentActive = n.node_id === activeNodeId;
        const effectiveOutCount =
          outs.length + (isCurrentActive ? resolvedActualLinks.length : 0);
        if (effectiveOutCount === 0 && ins.length === 0) {
          unlinkedCount += 1;
        }
        for (const l of outs) {
          const target = nodeById.get(l.target_node_id);
          if (
            l.link_type === "SERVICE_OR_SPECIALTY" ||
            isServiceOrSpecialtyUrl(l.target_url, target?.page_type)
          ) {
            serviceLinksOut += 1;
          } else if (target && target.cluster_id === cid) {
            intraLinks += 1;
          } else {
            crossLinksOut += 1;
          }
        }
      }

      list.push({
        clusterId: cid,
        clusterName,
        section,
        pillarNode,
        nodes: cnodes,
        intraLinks,
        crossLinksOut,
        serviceLinksOut,
        unlinkedCount,
        hasActiveArticle: cid === inferredActiveClusterId,
        actualLinksFromActive: actualToCluster.get(cid) || 0,
      });
    }

    // Sort: CORE first, then OUTER; active cluster stays easy to find
    return list.sort((a, b) => {
      if (a.section !== b.section) return a.section === "CORE" ? -1 : 1;
      return a.clusterId.localeCompare(b.clusterId);
    });
  }, [
    roadmapNodes,
    draftClusters,
    clusterMetaMap,
    nodeById,
    activeNodeId,
    inferredActiveClusterId,
    resolvedActualLinks,
  ]);

  const activeClusterSummary = useMemo(
    () =>
      clusterSummaries.find((c) => c.clusterId === currentPillarClusterId) ||
      null,
    [clusterSummaries, currentPillarClusterId]
  );

  // =========================================================================
  // VIEW 1: PILLAR GRAPH DATA
  // =========================================================================
  const pillarGraph = useMemo(() => {
    const clusterNodes = currentPillarClusterId
      ? roadmapNodes.filter((n) => n.cluster_id === currentPillarClusterId)
      : [];

    const clusterNodeIds = new Set(clusterNodes.map((n) => n.node_id));
    const visualNodes: VisualNode[] = [];
    const edges: VisualEdge[] = [];

    const getClusterLabel = (cid: string | null) => {
      if (!cid) return "Ngoài Topical Map";
      return clusterMetaMap.get(cid)?.cluster_name || cid;
    };

    // Add all roadmap nodes in the selected cluster
    for (const n of clusterNodes) {
      const isAct = n.node_id === activeNodeId;
      visualNodes.push({
        id: n.node_id,
        label: truncateLabel(n.main_keyword, n.role === "PILLAR" ? 26 : 22),
        fullTitle: n.main_keyword,
        url: n.target_url || "",
        clusterId: n.cluster_id,
        clusterName: getClusterLabel(n.cluster_id),
        role: n.role,
        kind: isAct ? "ACTIVE" : n.role === "PILLAR" ? "PILLAR" : "SUPPORTING",
        isActive: isAct,
        inRoadmap: true,
      });
    }

    // If viewing the active article's cluster (or no cluster matched) and active article isn't in clusterNodes yet, add it synthetically
    const showingActiveCluster =
      currentPillarClusterId === inferredActiveClusterId;
    if (showingActiveCluster && detail && !clusterNodeIds.has(activeNodeId)) {
      visualNodes.push({
        id: activeNodeId,
        label: truncateLabel(activeArticleTitle, 24),
        fullTitle: activeArticleTitle,
        url: activeArticleUrl,
        clusterId: inferredActiveClusterId,
        clusterName: getClusterLabel(inferredActiveClusterId),
        role: "SUPPORTING",
        kind: "ACTIVE",
        isActive: true,
        isSynthetic: true,
        inRoadmap: false,
      });
      clusterNodeIds.add(activeNodeId);
    }

    // Planned roadmap edges between nodes inside this Pillar
    const plannedPairSet = new Set<string>();
    for (const n of clusterNodes) {
      for (const link of n.internal_links_out || []) {
        if (
          clusterNodeIds.has(link.target_node_id) &&
          link.target_node_id !== n.node_id
        ) {
          const edgeKey = `${n.node_id}->${link.target_node_id}`;
          if (plannedPairSet.has(edgeKey)) continue;
          plannedPairSet.add(edgeKey);
          edges.push({
            id: `plan-${edgeKey}`,
            from: n.node_id,
            to: link.target_node_id,
            type: link.link_type,
            isActual: false,
            anchorText: link.anchor_texts?.[0],
            targetUrl: link.target_url,
          });
        }
      }
    }

    // Overlay ACTUAL extracted links from the active article when viewing its cluster
    const externalNodes: VisualNode[] = [];
    const addedExternalIds = new Set<string>();
    let actualInPillarCount = 0;
    let actualCrossPillarCount = 0;
    let actualServiceCount = 0;

    if (showingActiveCluster && detail) {
      for (const item of resolvedActualLinks) {
        if (item.targetId === activeNodeId) continue;

        const inSameCluster =
          item.matchedNode &&
          currentPillarClusterId &&
          item.matchedNode.cluster_id === currentPillarClusterId;

        if (inSameCluster && item.matchedNode) {
          actualInPillarCount += 1;
          edges.push({
            id: `actual-${activeNodeId}-${item.targetId}`,
            from: activeNodeId,
            to: item.targetId,
            type: "ACTUAL_IN_PILLAR",
            isActual: true,
            anchorText: item.link.anchor_text,
            targetUrl: item.link.href,
          });
        } else {
          if (item.isService) {
            actualServiceCount += 1;
          } else {
            actualCrossPillarCount += 1;
          }
          if (!addedExternalIds.has(item.targetId)) {
            addedExternalIds.add(item.targetId);
            const matched = item.matchedNode;
            const title =
              matched?.main_keyword ||
              item.link.anchor_text ||
              humanizeUrl(item.link.href);
            externalNodes.push({
              id: item.targetId,
              label: truncateLabel(title, 24),
              fullTitle: title,
              url: item.link.href,
              clusterId: matched?.cluster_id || null,
              clusterName: item.isService
                ? "Dịch vụ / Chuyên khoa"
                : matched
                ? getClusterLabel(matched.cluster_id)
                : "Trang nội bộ trên website",
              role: item.isService
                ? "SERVICE"
                : matched?.role || "SUPPORTING",
              kind: item.isService ? "SERVICE" : "CROSS_PILLAR",
              isActive: false,
              isSynthetic: !matched,
              inRoadmap: Boolean(matched),
            });
          }
          edges.push({
            id: `actual-${activeNodeId}-${item.targetId}`,
            from: activeNodeId,
            to: item.targetId,
            type: item.isService ? "ACTUAL_SERVICE" : "ACTUAL_CROSS_PILLAR",
            isActual: true,
            anchorText: item.link.anchor_text,
            targetUrl: item.link.href,
          });
        }
      }
    }

    const allNodes = [...visualNodes, ...externalNodes];
    const hasExternals = externalNodes.length > 0;

    // Layout geometry
    const mainWidth = hasExternals ? 640 : 840;
    const totalWidth = hasExternals ? 900 : 840;
    const pillars = visualNodes.filter((n) => n.role === "PILLAR");
    const supporting = visualNodes.filter((n) => n.role !== "PILLAR");

    const ringRadiusY = Math.max(
      145,
      Math.min(255, 110 + supporting.length * 8)
    );
    const ringRadiusX = hasExternals
      ? Math.min(225, mainWidth / 2 - 92)
      : Math.min(315, mainWidth / 2 - 96);

    const extHeight = hasExternals ? externalNodes.length * 66 + 110 : 0;
    const height = Math.max(400, ringRadiusY * 2 + 120, extHeight);
    const cx = mainWidth / 2;
    const cy = height / 2;

    const positions = new Map<string, { x: number; y: number }>();

    if (pillars.length > 0) {
      pillars.forEach((p, i) => {
        const offset =
          pillars.length === 1 ? 0 : (i - (pillars.length - 1) / 2) * 155;
        positions.set(p.id, { x: cx + offset, y: cy });
      });

      // Place active article on the right side of the ring (angle ~ 0) when externals exist so arrows don't cross the whole graph!
      const orderedSupporting = [...supporting];
      const activeIdx = orderedSupporting.findIndex((n) => n.isActive);
      if (hasExternals && activeIdx > 0) {
        const [act] = orderedSupporting.splice(activeIdx, 1);
        orderedSupporting.unshift(act);
      }
      const startAngle = hasExternals ? 0 : -Math.PI / 2;
      orderedSupporting.forEach((s, i) => {
        const angle =
          startAngle + (2 * Math.PI * i) / Math.max(1, orderedSupporting.length);
        positions.set(s.id, {
          x: cx + ringRadiusX * Math.cos(angle),
          y: cy + ringRadiusY * Math.sin(angle),
        });
      });
    } else {
      // No pillar in cluster (e.g., standalone article): place active article at center
      const activeOnly = visualNodes.find((n) => n.isActive);
      if (activeOnly) {
        positions.set(activeOnly.id, { x: cx, y: cy });
      }
      const others = visualNodes.filter((n) => !n.isActive);
      others.forEach((s, i) => {
        const angle = (2 * Math.PI * i) / Math.max(1, others.length) - Math.PI / 2;
        positions.set(s.id, {
          x: cx + ringRadiusX * 0.8 * Math.cos(angle),
          y: cy + ringRadiusY * 0.8 * Math.sin(angle),
        });
      });
    }

    if (hasExternals) {
      const extX = mainWidth + (totalWidth - mainWidth) / 2;
      const spacing = Math.min(68, (height - 110) / Math.max(1, externalNodes.length));
      const startY =
        cy - ((externalNodes.length - 1) * spacing) / 2 + 12;
      externalNodes.forEach((ext, i) => {
        positions.set(ext.id, { x: extX, y: startY + i * spacing });
      });
    }

    return {
      allNodes,
      externalNodes,
      edges,
      positions,
      totalWidth,
      mainWidth,
      height,
      hasExternals,
      actualInPillarCount,
      actualCrossPillarCount,
      actualServiceCount,
      plannedIntraCount: edges.filter((e) => !e.isActual).length,
    };
  }, [
    currentPillarClusterId,
    inferredActiveClusterId,
    roadmapNodes,
    clusterMetaMap,
    activeNodeId,
    activeArticleTitle,
    activeArticleUrl,
    detail,
    resolvedActualLinks,
  ]);

  // =========================================================================
  // VIEW 2: TOPICAL MAP (CLUSTER-LEVEL ARCHITECTURE & CROSS-CLUSTER EDGES)
  // =========================================================================
  const topicalMapGraph = useMemo(() => {
    const coreClusters = clusterSummaries.filter((c) => c.section === "CORE");
    const outerClusters = clusterSummaries.filter((c) => c.section === "OUTER");

    const width = 920;
    const cols = 4;
    const cardW = 196;
    const cardH = 54;
    const gapX = 20;
    const gapY = 22;
    const marginX = (width - (cols * cardW + (cols - 1) * gapX)) / 2;

    const positions = new Map<string, { x: number; y: number }>();
    const hubPos = { x: width / 2, y: 44 };

    const coreStartY = 122;
    coreClusters.forEach((c, i) => {
      const col = i % cols;
      const row = Math.floor(i / cols);
      positions.set(c.clusterId, {
        x: marginX + col * (cardW + gapX) + cardW / 2,
        y: coreStartY + row * (cardH + gapY) + cardH / 2,
      });
    });

    const coreRows = Math.max(1, Math.ceil(coreClusters.length / cols));
    const outerLabelY = coreStartY + coreRows * (cardH + gapY) + 26;
    const outerStartY = outerLabelY + 26;

    outerClusters.forEach((c, i) => {
      const col = i % cols;
      const row = Math.floor(i / cols);
      positions.set(c.clusterId, {
        x: marginX + col * (cardW + gapX) + cardW / 2,
        y: outerStartY + row * (cardH + gapY) + cardH / 2,
      });
    });

    const outerRows = Math.ceil(outerClusters.length / cols);
    const height = Math.max(
      380,
      outerRows > 0
        ? outerStartY + outerRows * (cardH + gapY) + 36
        : outerLabelY + 24
    );

    // Aggregate cross-cluster links from roadmap + actual links from active article
    const crossEdgeMap = new Map<
      string,
      { from: string; to: string; plannedCount: number; actualCount: number }
    >();

    for (const n of roadmapNodes) {
      if (!n.cluster_id) continue;
      for (const l of n.internal_links_out || []) {
        const target = nodeById.get(l.target_node_id);
        if (!target || !target.cluster_id || target.cluster_id === n.cluster_id) {
          continue;
        }
        const key = `${n.cluster_id}->${target.cluster_id}`;
        const cur = crossEdgeMap.get(key) || {
          from: n.cluster_id,
          to: target.cluster_id,
          plannedCount: 0,
          actualCount: 0,
        };
        cur.plannedCount += 1;
        crossEdgeMap.set(key, cur);
      }
    }

    if (inferredActiveClusterId) {
      for (const item of resolvedActualLinks) {
        const targetCid = item.matchedNode?.cluster_id;
        if (!targetCid || targetCid === inferredActiveClusterId) continue;
        const key = `${inferredActiveClusterId}->${targetCid}`;
        const cur = crossEdgeMap.get(key) || {
          from: inferredActiveClusterId,
          to: targetCid,
          plannedCount: 0,
          actualCount: 0,
        };
        cur.actualCount += 1;
        crossEdgeMap.set(key, cur);
      }
    }

    return {
      coreClusters,
      outerClusters,
      positions,
      hubPos,
      cardW,
      cardH,
      width,
      height,
      outerLabelY,
      crossEdges: Array.from(crossEdgeMap.values()),
    };
  }, [clusterSummaries, roadmapNodes, nodeById, inferredActiveClusterId, resolvedActualLinks]);

  // =========================================================================
  // VIEW 3: SITE-WIDE ARCHITECTURE METRICS
  // =========================================================================
  const siteStats = useMemo(() => {
    let totalSupportingToPillar = 0;
    let totalPillarToSupporting = 0;
    let totalLateral = 0;
    let totalCrossCluster = 0;
    let totalServiceLinks = 0;
    let totalUnlinkedNodes = 0;

    const serviceUrls = new Set<string>();

    for (const n of roadmapNodes) {
      const outs = n.internal_links_out || [];
      const ins = n.internal_links_in || [];
      if (n.page_type === "SERVICE_PRODUCT_PAGE" || isServiceOrSpecialtyUrl(n.target_url, n.page_type)) {
        if (n.target_url) serviceUrls.add(normalizeUrl(n.target_url));
      }
      if (outs.length === 0 && ins.length === 0 && n.node_id !== activeNodeId) {
        totalUnlinkedNodes += 1;
      }
      for (const l of outs) {
        const target = nodeById.get(l.target_node_id);
        if (l.link_type === "SUPPORTING_TO_PILLAR") totalSupportingToPillar += 1;
        else if (l.link_type === "PILLAR_TO_SUPPORTING") totalPillarToSupporting += 1;
        else if (l.link_type === "SERVICE_OR_SPECIALTY" || isServiceOrSpecialtyUrl(l.target_url, target?.page_type)) {
          totalServiceLinks += 1;
          if (l.target_url) serviceUrls.add(normalizeUrl(l.target_url));
        } else if (target && target.cluster_id !== n.cluster_id) {
          totalCrossCluster += 1;
        } else {
          totalLateral += 1;
        }
      }
    }

    for (const item of resolvedActualLinks) {
      if (item.isService && item.normUrl) serviceUrls.add(item.normUrl);
    }

    const coreCount = clusterSummaries.filter((c) => c.section === "CORE").length;
    const outerCount = clusterSummaries.filter((c) => c.section === "OUTER").length;
    const pillarNodesCount = roadmapNodes.filter((n) => n.role === "PILLAR").length;
    const supportingNodesCount = roadmapNodes.length - pillarNodesCount;
    const liveCoverageTotal = topicalMap?.url_coverage?.entries?.length || 0;

    return {
      coreCount,
      outerCount,
      pillarNodesCount,
      supportingNodesCount,
      servicePagesCount: serviceUrls.size,
      totalSupportingToPillar,
      totalPillarToSupporting,
      totalLateral,
      totalCrossCluster,
      totalServiceLinks,
      totalUnlinkedNodes,
      liveCoverageTotal,
    };
  }, [roadmapNodes, nodeById, activeNodeId, resolvedActualLinks, clusterSummaries, topicalMap]);

  if (roadmapNodes.length === 0 && resolvedActualLinks.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 py-12 text-center text-xs text-slate-500">
        <Network className="mb-2 h-8 w-8 text-slate-300" />
        Chưa có dữ liệu Roadmap / Topical Map từ Module 1 để vẽ sơ đồ liên kết.
      </div>
    );
  }

  const focusedNodeId = hoveredNodeId || selectedNodeId;
  const inspectedNode =
    pillarGraph.allNodes.find((n) => n.id === (selectedNodeId || hoveredNodeId || activeNodeId)) ||
    null;

  const inspectedOutEdges = inspectedNode
    ? pillarGraph.edges.filter((e) => e.from === inspectedNode.id)
    : [];
  const inspectedInEdges = inspectedNode
    ? pillarGraph.edges.filter((e) => e.to === inspectedNode.id)
    : [];

  const inspectedCluster =
    clusterSummaries.find((c) => c.clusterId === (selectedClusterId || inferredActiveClusterId)) ||
    clusterSummaries[0] ||
    null;

  return (
    <div className="space-y-3">
      {/* Context Strip showing exact Pillar & Article mapping */}
      <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1 font-semibold text-slate-900">
                <Target className="h-3.5 w-3.5 text-orange-600" />
                Bài đang chọn:
              </span>
              <span className="truncate font-medium text-slate-800">
                {activeArticleTitle}
              </span>
              {activeRoadmapNode ? (
                <Badge variant="outline" className="text-[10px]">
                  {activeRoadmapNode.node_id} · {activeRoadmapNode.role}
                </Badge>
              ) : (
                <Badge variant="warning" className="text-[10px]">
                  Chưa khớp node Roadmap
                </Badge>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-600">
              <span>
                Thuộc Pillar:{" "}
                <strong className="text-slate-900">
                  {inferredActiveClusterId
                    ? clusterMetaMap.get(inferredActiveClusterId)?.cluster_name ||
                      inferredActiveClusterId
                    : "Chưa xác định trong Topical Map"}
                </strong>
              </span>
              {inferredActiveClusterId &&
                clusterSummaries.find((c) => c.clusterId === inferredActiveClusterId)
                  ?.pillarNode && (
                  <span className="text-slate-500">
                    (Trang trụ cột:{" "}
                    <span className="font-medium text-blue-700">
                      {
                        clusterSummaries.find(
                          (c) => c.clusterId === inferredActiveClusterId
                        )?.pillarNode?.main_keyword
                      }
                    </span>
                    )
                  </span>
                )}
            </div>
          </div>

          {scope === "pillar" && clusterSummaries.length > 0 && (
            <div className="flex items-center gap-1.5">
              <select
                value={currentPillarClusterId || ""}
                onChange={(e) => {
                  setManualClusterId(e.target.value || null);
                  setSelectedNodeId(null);
                }}
                className="max-w-[240px] rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-medium text-slate-700 focus:border-blue-500 focus:outline-none"
              >
                {clusterSummaries.map((c) => (
                  <option key={c.clusterId} value={c.clusterId}>
                    [{c.section}] {c.clusterName} ({c.nodes.length} bài)
                    {c.hasActiveArticle ? " ★" : ""}
                  </option>
                ))}
              </select>
              {manualClusterId &&
                inferredActiveClusterId &&
                manualClusterId !== inferredActiveClusterId && (
                  <button
                    type="button"
                    onClick={() => {
                      setManualClusterId(null);
                      setSelectedNodeId(null);
                    }}
                    className="rounded-lg border border-orange-200 bg-orange-50 px-2 py-1.5 text-[11px] font-medium text-orange-700 hover:bg-orange-100"
                  >
                    Về Pillar bài đang chọn
                  </button>
                )}
            </div>
          )}
        </div>

        {scope === "pillar" && (
          <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-slate-200/80 pt-2 text-[11px]">
            <Badge variant="outline" className="bg-white text-[10px]">
              {activeClusterSummary?.nodes.length || 0} bài trong Pillar này
            </Badge>
            <Badge variant="outline" className="bg-white text-[10px]">
              {pillarGraph.plannedIntraCount} link kế hoạch nội cụm
            </Badge>
            <Badge
              variant={resolvedActualLinks.length > 0 ? "success" : "outline"}
              className="text-[10px]"
            >
              {resolvedActualLinks.length} link thực tế từ bài đang chọn
              {resolvedActualLinks.length > 0 &&
                ` (${pillarGraph.actualInPillarCount} cùng Pillar · ${pillarGraph.actualCrossPillarCount} Pillar khác · ${pillarGraph.actualServiceCount} Dịch vụ)`}
            </Badge>
          </div>
        )}
      </div>

      {/* ================================================================= */}
      {/* TAB 1: TRONG PILLAR                                                */}
      {/* ================================================================= */}
      {scope === "pillar" && (
        <>
          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-slate-50/70 p-2">
            <svg
              viewBox={`0 0 ${pillarGraph.totalWidth} ${pillarGraph.height}`}
              className="h-auto w-full min-w-[680px]"
            >
              <defs>
                <marker
                  id="arrow-actual"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#ea580c" />
                </marker>
                <marker
                  id="arrow-blue"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="5"
                  markerHeight="5"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#2563eb" />
                </marker>
                <marker
                  id="arrow-emerald"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="5"
                  markerHeight="5"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#059669" />
                </marker>
                <marker
                  id="arrow-slate"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="5"
                  markerHeight="5"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#64748b" />
                </marker>
              </defs>

              {/* Zone divider when actual links go outside this Pillar */}
              {pillarGraph.hasExternals && (
                <g>
                  <rect
                    x={pillarGraph.mainWidth + 10}
                    y={14}
                    width={pillarGraph.totalWidth - pillarGraph.mainWidth - 22}
                    height={pillarGraph.height - 28}
                    rx={12}
                    fill="#fff7ed"
                    fillOpacity={0.55}
                    stroke="#fdba74"
                    strokeDasharray="5 4"
                  />
                  <text
                    x={pillarGraph.mainWidth + (pillarGraph.totalWidth - pillarGraph.mainWidth) / 2}
                    y={34}
                    textAnchor="middle"
                    fontSize={10}
                    fontWeight={700}
                    fill="#9a3412"
                  >
                    Đích link ngoài Pillar (từ bài đang chọn)
                  </text>
                </g>
              )}

              {/* Edges: planned first, actual on top */}
              {[
                ...pillarGraph.edges.filter((e) => !e.isActual),
                ...pillarGraph.edges.filter((e) => e.isActual),
              ].map((e) => {
                const p1 = pillarGraph.positions.get(e.from);
                const p2 = pillarGraph.positions.get(e.to);
                if (!p1 || !p2) return null;

                const isHighlighted =
                  !focusedNodeId ||
                  e.from === focusedNodeId ||
                  e.to === focusedNodeId;

                const color = e.isActual
                  ? "#ea580c"
                  : e.type === "SUPPORTING_TO_PILLAR"
                  ? "#2563eb"
                  : e.type === "PILLAR_TO_SUPPORTING"
                  ? "#059669"
                  : e.type === "SERVICE_OR_SPECIALTY"
                  ? "#7c3aed"
                  : "#94a3b8";

                const marker = e.isActual
                  ? "url(#arrow-actual)"
                  : e.type === "SUPPORTING_TO_PILLAR"
                  ? "url(#arrow-blue)"
                  : e.type === "PILLAR_TO_SUPPORTING"
                  ? "url(#arrow-emerald)"
                  : "url(#arrow-slate)";

                // Slight curve for actual edges so they stand out cleanly
                if (e.isActual) {
                  const mx = (p1.x + p2.x) / 2;
                  const my = (p1.y + p2.y) / 2 - 18;
                  return (
                    <path
                      key={e.id}
                      d={`M ${p1.x} ${p1.y} Q ${mx} ${my} ${p2.x} ${p2.y}`}
                      fill="none"
                      stroke={color}
                      strokeOpacity={isHighlighted ? 0.95 : 0.2}
                      strokeWidth={2.4}
                      markerEnd={marker}
                    >
                      {e.anchorText && <title>Anchor: “{e.anchorText}” → {e.targetUrl}</title>}
                    </path>
                  );
                }

                return (
                  <line
                    key={e.id}
                    x1={p1.x}
                    y1={p1.y}
                    x2={p2.x}
                    y2={p2.y}
                    stroke={color}
                    strokeOpacity={isHighlighted ? 0.55 : 0.1}
                    strokeWidth={e.type === "SUPPORTING_TO_PILLAR" ? 1.6 : 1.15}
                    strokeDasharray={e.type === "LATERAL" ? "4 3" : undefined}
                    markerEnd={marker}
                  />
                );
              })}

              {/* Nodes */}
              {pillarGraph.allNodes.map((n) => {
                const p = pillarGraph.positions.get(n.id);
                if (!p) return null;
                const isPillar = n.role === "PILLAR";
                const isSelected = selectedNodeId === n.id;
                const isDimmed =
                  Boolean(focusedNodeId) &&
                  focusedNodeId !== n.id &&
                  !pillarGraph.edges.some(
                    (e) =>
                      (e.from === focusedNodeId && e.to === n.id) ||
                      (e.to === focusedNodeId && e.from === n.id)
                  );

                const w = isPillar ? 156 : n.kind === "SERVICE" || n.kind === "CROSS_PILLAR" ? 196 : 138;
                const h = isPillar ? 42 : n.kind === "SERVICE" || n.kind === "CROSS_PILLAR" ? 42 : 32;

                const fill = n.isActive
                  ? "#0f172a"
                  : isPillar
                  ? "#dbeafe"
                  : n.kind === "SERVICE"
                  ? "#f3e8ff"
                  : n.kind === "CROSS_PILLAR"
                  ? "#ecfeff"
                  : "#ffffff";

                const stroke = n.isActive
                  ? "#f97316"
                  : isSelected
                  ? "#0f172a"
                  : isPillar
                  ? "#2563eb"
                  : n.kind === "SERVICE"
                  ? "#7c3aed"
                  : n.kind === "CROSS_PILLAR"
                  ? "#0891b2"
                  : "#cbd5e1";

                const textFill = n.isActive
                  ? "#ffffff"
                  : isPillar
                  ? "#1e3a8a"
                  : n.kind === "SERVICE"
                  ? "#581c87"
                  : n.kind === "CROSS_PILLAR"
                  ? "#155e75"
                  : "#334155";

                return (
                  <g
                    key={n.id}
                    transform={`translate(${p.x}, ${p.y})`}
                    opacity={isDimmed ? 0.32 : 1}
                    className="cursor-pointer transition-opacity"
                    onMouseEnter={() => setHoveredNodeId(n.id)}
                    onMouseLeave={() => setHoveredNodeId(null)}
                    onClick={() =>
                      setSelectedNodeId((prev) => (prev === n.id ? null : n.id))
                    }
                  >
                    <title>
                      {n.fullTitle}
                      {n.clusterName ? ` (${n.clusterName})` : ""}
                      {n.url ? `\n${n.url}` : ""}
                    </title>
                    {n.isActive && (
                      <rect
                        x={-w / 2 - 4}
                        y={-h / 2 - 4}
                        width={w + 8}
                        height={h + 8}
                        rx={11}
                        fill="none"
                        stroke="#fb923c"
                        strokeWidth={2}
                        strokeDasharray="4 2"
                      />
                    )}
                    <rect
                      x={-w / 2}
                      y={-h / 2}
                      width={w}
                      height={h}
                      rx={isPillar ? 10 : 7}
                      fill={fill}
                      stroke={stroke}
                      strokeWidth={n.isActive || isPillar || isSelected ? 2 : 1}
                    />
                    <text
                      textAnchor="middle"
                      dominantBaseline="central"
                      y={n.kind === "SERVICE" || n.kind === "CROSS_PILLAR" ? -6 : 0}
                      fontSize={isPillar ? 10 : 9}
                      fontWeight={isPillar || n.isActive ? 700 : 500}
                      fill={textFill}
                    >
                      {n.label}
                    </text>
                    {(n.kind === "SERVICE" || n.kind === "CROSS_PILLAR") && (
                      <text
                        textAnchor="middle"
                        dominantBaseline="central"
                        y={10}
                        fontSize={8}
                        fill={n.kind === "SERVICE" ? "#7c3aed" : "#0e7490"}
                      >
                        {truncateLabel(n.clusterName, 26)}
                      </text>
                    )}
                  </g>
                );
              })}
            </svg>
          </div>

          {/* Legend */}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] text-slate-600">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-xs border-2 border-orange-500 bg-slate-900" />
              Bài đang chọn
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-xs border border-blue-600 bg-blue-100" />
              Pillar (Trang trụ cột)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-xs border border-slate-300 bg-white" />
              Supporting trong Pillar
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-xs border border-cyan-600 bg-cyan-50" />
              Bài Pillar khác
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-xs border border-violet-600 bg-violet-100" />
              Dịch vụ / Chuyên khoa
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-0.5 w-4 bg-orange-600" /> Link thực tế đã chèn
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-0.5 w-4 bg-blue-600" /> Supporting → Pillar
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-0.5 w-4 bg-emerald-600" /> Pillar → Supporting
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-0.5 w-4 border-t border-dashed border-slate-500" /> Liên kết ngang
            </span>
          </div>

          {/* Interactive Node Inspector */}
          {inspectedNode && (
            <div className="rounded-xl border border-slate-200 bg-white p-3 text-xs">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="font-semibold text-slate-900">
                    {inspectedNode.fullTitle}
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    Cụm: {inspectedNode.clusterName} · Vai trò: {inspectedNode.role}
                    {inspectedNode.url && (
                      <>
                        {" "}
                        ·{" "}
                        <a
                          href={inspectedNode.url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-0.5 text-blue-700 hover:underline"
                        >
                          {inspectedNode.url}
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      </>
                    )}
                  </p>
                </div>
                <div className="flex items-center gap-1.5">
                  <Badge variant="outline" className="text-[10px]">
                    Trỏ đi: {inspectedOutEdges.length}
                  </Badge>
                  <Badge variant="outline" className="text-[10px]">
                    Trỏ về: {inspectedInEdges.length}
                  </Badge>
                </div>
              </div>
              {inspectedOutEdges.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {inspectedOutEdges.map((e) => {
                    const target = pillarGraph.allNodes.find((n) => n.id === e.to);
                    return (
                      <span
                        key={e.id}
                        className={cn(
                          "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10px]",
                          e.isActual
                            ? "border-orange-200 bg-orange-50 text-orange-800"
                            : "border-slate-200 bg-slate-50 text-slate-700"
                        )}
                      >
                        <ArrowRight className="h-2.5 w-2.5" />
                        {target?.label || e.to}
                        {e.isActual && " (đã chèn)"}
                      </span>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </>
      )}

      {/* ================================================================= */}
      {/* TAB 2: TOPICAL MAP (ALL CLUSTERS & CROSS-PILLAR FLOWS)             */}
      {/* ================================================================= */}
      {scope === "topical-map" && (
        <>
          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-slate-50/70 p-2">
            <svg
              viewBox={`0 0 ${topicalMapGraph.width} ${topicalMapGraph.height}`}
              className="h-auto w-full min-w-[740px]"
            >
              <defs>
                <marker
                  id="tm-arrow-actual"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#ea580c" />
                </marker>
                <marker
                  id="tm-arrow-plan"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="5"
                  markerHeight="5"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#64748b" />
                </marker>
              </defs>

              {/* Central Entity Hub */}
              <g transform={`translate(${topicalMapGraph.hubPos.x}, ${topicalMapGraph.hubPos.y})`}>
                <rect
                  x={-175}
                  y={-22}
                  width={350}
                  height={44}
                  rx={12}
                  fill="#0f172a"
                  stroke="#334155"
                  strokeWidth={1.5}
                />
                <text
                  textAnchor="middle"
                  dominantBaseline="central"
                  y={-5}
                  fontSize={11}
                  fontWeight={700}
                  fill="#ffffff"
                >
                  {truncateLabel(
                    topicalMap?.draft?.central_entity ||
                      topicalMap?.domain ||
                      "Topical Map Trung Tâm",
                    48
                  )}
                </text>
                <text
                  textAnchor="middle"
                  dominantBaseline="central"
                  y={10}
                  fontSize={9}
                  fill="#cbd5e1"
                >
                  {clusterSummaries.length} cụm Pillar · {roadmapNodes.length} bài viết Roadmap
                </text>
              </g>

              {/* Section labels */}
              <text x={32} y={108} fontSize={10} fontWeight={700} fill="#1d4ed8">
                CORE PILLARS ({topicalMapGraph.coreClusters.length})
              </text>
              {topicalMapGraph.outerClusters.length > 0 && (
                <text
                  x={32}
                  y={topicalMapGraph.outerLabelY}
                  fontSize={10}
                  fontWeight={700}
                  fill="#0f766e"
                >
                  OUTER PILLARS ({topicalMapGraph.outerClusters.length})
                </text>
              )}

              {/* Subtle hub-to-core connectors */}
              {topicalMapGraph.coreClusters.map((c) => {
                const pos = topicalMapGraph.positions.get(c.clusterId);
                if (!pos) return null;
                return (
                  <line
                    key={`hub-${c.clusterId}`}
                    x1={topicalMapGraph.hubPos.x}
                    y1={topicalMapGraph.hubPos.y + 22}
                    x2={pos.x}
                    y2={pos.y - topicalMapGraph.cardH / 2}
                    stroke="#cbd5e1"
                    strokeWidth={1}
                    strokeOpacity={0.5}
                  />
                );
              })}

              {/* Cross-cluster link arcs */}
              {topicalMapGraph.crossEdges.map((edge) => {
                const p1 = topicalMapGraph.positions.get(edge.from);
                const p2 = topicalMapGraph.positions.get(edge.to);
                if (!p1 || !p2) return null;
                const isActual = edge.actualCount > 0;
                const isSelectedRel =
                  !selectedClusterId ||
                  edge.from === selectedClusterId ||
                  edge.to === selectedClusterId ||
                  isActual;
                const mx = (p1.x + p2.x) / 2;
                const my = (p1.y + p2.y) / 2 - 26;
                return (
                  <g key={`cross-${edge.from}-${edge.to}`}>
                    <path
                      d={`M ${p1.x} ${p1.y} Q ${mx} ${my} ${p2.x} ${p2.y}`}
                      fill="none"
                      stroke={isActual ? "#ea580c" : "#64748b"}
                      strokeOpacity={isActual ? 0.95 : isSelectedRel ? 0.45 : 0.12}
                      strokeWidth={isActual ? 2.4 : Math.min(2.2, 1 + edge.plannedCount * 0.2)}
                      strokeDasharray={isActual ? undefined : "4 3"}
                      markerEnd={isActual ? "url(#tm-arrow-actual)" : "url(#tm-arrow-plan)"}
                    />
                    {(isActual || isSelectedRel) && (
                      <g transform={`translate(${mx}, ${my + 6})`}>
                        <rect
                          x={-14}
                          y={-9}
                          width={28}
                          height={16}
                          rx={8}
                          fill={isActual ? "#ea580c" : "#f1f5f9"}
                          stroke={isActual ? "#ea580c" : "#cbd5e1"}
                        />
                        <text
                          textAnchor="middle"
                          dominantBaseline="central"
                          y={-1}
                          fontSize={8.5}
                          fontWeight={700}
                          fill={isActual ? "#ffffff" : "#475569"}
                        >
                          {isActual ? `+${edge.actualCount}` : edge.plannedCount}
                        </text>
                      </g>
                    )}
                  </g>
                );
              })}

              {/* Cluster cards */}
              {clusterSummaries.map((c) => {
                const pos = topicalMapGraph.positions.get(c.clusterId);
                if (!pos) return null;
                const isSelected = selectedClusterId === c.clusterId;
                const isActualTarget = c.actualLinksFromActive > 0 && !c.hasActiveArticle;
                const fill = c.hasActiveArticle
                  ? "#0f172a"
                  : isActualTarget
                  ? "#fff7ed"
                  : c.section === "CORE"
                  ? "#eff6ff"
                  : "#f0fdfa";
                const stroke = c.hasActiveArticle
                  ? "#f97316"
                  : isActualTarget
                  ? "#ea580c"
                  : isSelected
                  ? "#0f172a"
                  : c.section === "CORE"
                  ? "#3b82f6"
                  : "#14b8a6";

                return (
                  <g
                    key={c.clusterId}
                    transform={`translate(${pos.x}, ${pos.y})`}
                    className="cursor-pointer"
                    onClick={() => setSelectedClusterId(c.clusterId)}
                  >
                    <title>
                      {c.clusterName} ({c.nodes.length} bài, {c.intraLinks} link nội cụm,{" "}
                      {c.crossLinksOut} link chéo cụm)
                    </title>
                    <rect
                      x={-topicalMapGraph.cardW / 2}
                      y={-topicalMapGraph.cardH / 2}
                      width={topicalMapGraph.cardW}
                      height={topicalMapGraph.cardH}
                      rx={9}
                      fill={fill}
                      stroke={stroke}
                      strokeWidth={c.hasActiveArticle || isActualTarget || isSelected ? 2 : 1.2}
                    />
                    <text
                      textAnchor="middle"
                      dominantBaseline="central"
                      y={-8}
                      fontSize={9.5}
                      fontWeight={700}
                      fill={c.hasActiveArticle ? "#ffffff" : "#0f172a"}
                    >
                      {truncateLabel(c.clusterName, 26)}
                    </text>
                    <text
                      textAnchor="middle"
                      dominantBaseline="central"
                      y={10}
                      fontSize={8.5}
                      fill={c.hasActiveArticle ? "#fdba74" : "#475569"}
                    >
                      {c.nodes.length} bài · {c.intraLinks} link
                      {c.hasActiveArticle
                        ? " · ★ Đang chọn"
                        : isActualTarget
                        ? ` · ← ${c.actualLinksFromActive} link`
                        : ""}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          {inspectedCluster && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-3 text-xs">
              <div className="min-w-0 space-y-0.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge variant="outline" className="text-[10px]">
                    {inspectedCluster.section}
                  </Badge>
                  <span className="font-semibold text-slate-900">
                    {inspectedCluster.clusterName}
                  </span>
                  {inspectedCluster.hasActiveArticle && (
                    <Badge variant="warning" className="text-[10px]">
                      Chứa bài đang chọn
                    </Badge>
                  )}
                </div>
                <p className="text-[11px] text-slate-500">
                  Trang Pillar:{" "}
                  <strong className="text-slate-700">
                    {inspectedCluster.pillarNode?.main_keyword || "Chưa gán"}
                  </strong>{" "}
                  · {inspectedCluster.nodes.length} bài · {inspectedCluster.intraLinks} link nội
                  cụm · {inspectedCluster.crossLinksOut} link chéo Pillar ·{" "}
                  {inspectedCluster.unlinkedCount} bài chưa có link
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setManualClusterId(inspectedCluster.clusterId);
                  onScopeChange("pillar");
                }}
                className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 text-[11px] font-medium text-white hover:bg-slate-800"
              >
                Mở sơ đồ Pillar này
                <ArrowRight className="h-3 w-3" />
              </button>
            </div>
          )}
        </>
      )}

      {/* ================================================================= */}
      {/* TAB 3: TOÀN WEBSITE (SITE-WIDE SILO ARCHITECTURE + CLUSTER MATRIX) */}
      {/* ================================================================= */}
      {scope === "site" && (
        <div className="space-y-3">
          {/* 3-Tier Macro Architecture Diagram */}
          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-slate-50/70 p-2">
            <svg viewBox="0 0 880 310" className="h-auto w-full min-w-[680px]">
              <defs>
                <marker
                  id="site-arrow-blue"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="5"
                  markerHeight="5"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#2563eb" />
                </marker>
                <marker
                  id="site-arrow-violet"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="5"
                  markerHeight="5"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#7c3aed" />
                </marker>
                <marker
                  id="site-arrow-orange"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#ea580c" />
                </marker>
              </defs>

              {/* Tier 1: Homepage */}
              <g transform="translate(440, 38)">
                <rect x={-165} y={-24} width={330} height={48} rx={12} fill="#0f172a" />
                <text textAnchor="middle" y={-4} fontSize={11} fontWeight={700} fill="#ffffff">
                  Trang chủ · {topicalMap?.domain || "Website"}
                </text>
                <text textAnchor="middle" y={12} fontSize={9} fill="#cbd5e1">
                  {siteStats.liveCoverageTotal > 0
                    ? `${siteStats.liveCoverageTotal} URL toàn site · `
                    : ""}
                  {roadmapNodes.length} node Roadmap · {clusterSummaries.length} cụm Pillar
                </text>
              </g>

              {/* Tier 1 -> Tier 2 arrows */}
              <line x1={350} y1={62} x2={165} y2={116} stroke="#94a3b8" strokeWidth={1.4} />
              <line x1={440} y1={62} x2={440} y2={116} stroke="#94a3b8" strokeWidth={1.4} />
              <line x1={530} y1={62} x2={715} y2={116} stroke="#94a3b8" strokeWidth={1.4} />

              {/* Tier 2: CORE Pillars, OUTER Pillars, Service/Specialty Pages */}
              <g transform="translate(165, 146)">
                <rect x={-120} y={-30} width={240} height={60} rx={10} fill="#dbeafe" stroke="#2563eb" strokeWidth={1.6} />
                <text textAnchor="middle" y={-8} fontSize={11} fontWeight={700} fill="#1e3a8a">
                  CORE Pillars ({siteStats.coreCount} cụm)
                </text>
                <text textAnchor="middle" y={10} fontSize={9.5} fill="#1e40af">
                  Nhóm dịch vụ & chủ đề trọng tâm
                </text>
              </g>

              <g transform="translate(440, 146)">
                <rect x={-120} y={-30} width={240} height={60} rx={10} fill="#ccfbf1" stroke="#0d9488" strokeWidth={1.6} />
                <text textAnchor="middle" y={-8} fontSize={11} fontWeight={700} fill="#115e59">
                  OUTER Pillars ({siteStats.outerCount} cụm)
                </text>
                <text textAnchor="middle" y={10} fontSize={9.5} fill="#0f766e">
                  Cẩm nang, mở rộng Topical Authority
                </text>
              </g>

              <g transform="translate(715, 146)">
                <rect x={-120} y={-30} width={240} height={60} rx={10} fill="#f3e8ff" stroke="#7c3aed" strokeWidth={1.6} />
                <text textAnchor="middle" y={-8} fontSize={11} fontWeight={700} fill="#581c87">
                  Dịch vụ / Chuyên khoa ({siteStats.servicePagesCount} trang)
                </text>
                <text textAnchor="middle" y={10} fontSize={9.5} fill="#6b21a8">
                  Trang chuyển đổi đích (Money Pages)
                </text>
              </g>

              {/* Tier 2 <-> Tier 3 flow arrows */}
              <path
                d="M 275 232 L 185 178"
                fill="none"
                stroke="#2563eb"
                strokeWidth={2}
                markerEnd="url(#site-arrow-blue)"
              />
              <text x={156} y={208} fontSize={9} fontWeight={600} fill="#1d4ed8">
                {siteStats.totalSupportingToPillar} Supporting → Pillar
              </text>

              <path
                d="M 415 178 L 415 230"
                fill="none"
                stroke="#059669"
                strokeWidth={1.8}
                markerEnd="url(#site-arrow-blue)"
              />
              <text x={426} y={208} fontSize={9} fontWeight={600} fill="#047857">
                {siteStats.totalPillarToSupporting} Pillar → Supporting · {siteStats.totalLateral} ngang
              </text>

              <path
                d="M 595 232 L 700 178"
                fill="none"
                stroke="#7c3aed"
                strokeWidth={2}
                markerEnd="url(#site-arrow-violet)"
              />
              <text x={662} y={214} fontSize={9} fontWeight={600} fill="#6d28d9">
                {siteStats.totalServiceLinks + pillarGraph.actualServiceCount} → Dịch vụ
              </text>

              {/* Tier 3: Supporting Articles Layer + Active Article Highlight */}
              <g transform="translate(440, 262)">
                <rect x={-360} y={-28} width={720} height={56} rx={10} fill="#ffffff" stroke="#cbd5e1" strokeWidth={1.5} />
                <text textAnchor="middle" y={-7} fontSize={10.5} fontWeight={700} fill="#0f172a">
                  Tầng bài viết Supporting ({siteStats.supportingNodesCount} bài) ·{" "}
                  {siteStats.totalCrossCluster} liên kết chéo Pillar ·{" "}
                  {siteStats.totalUnlinkedNodes} bài chưa có link
                </text>
                <text textAnchor="middle" y={11} fontSize={9.5} fill="#c2410c" fontWeight={600}>
                  ★ Bài đang chọn: {truncateLabel(activeArticleTitle, 52)} (
                  {resolvedActualLinks.length} link thực tế đã chèn)
                </text>
              </g>
            </svg>
          </div>

          {/* Cluster Health & Link Distribution Table */}
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            <div className="flex items-center justify-between border-b border-slate-100 bg-slate-50/70 px-3 py-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-800">
                <Layers className="h-3.5 w-3.5 text-blue-600" />
                Phân bổ liên kết nội bộ theo từng Pillar toàn website ({clusterSummaries.length} cụm)
              </span>
              <span className="text-[10px] text-slate-500">Bấm vào 1 cụm để xem sơ đồ chi tiết</span>
            </div>
            <div className="max-h-[260px] overflow-y-auto">
              <table className="w-full text-left text-[11px]">
                <thead className="sticky top-0 bg-white text-[10px] uppercase text-slate-500 shadow-[inset_0_-1px_0_#e2e8f0]">
                  <tr>
                    <th className="px-3 py-2">Cụm Pillar</th>
                    <th className="px-2 py-2 text-center">Nhóm</th>
                    <th className="px-2 py-2 text-right">Số bài</th>
                    <th className="px-2 py-2 text-right">Link nội cụm</th>
                    <th className="px-2 py-2 text-right">Link chéo</th>
                    <th className="px-2 py-2 text-right">Chưa link</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {clusterSummaries.map((c) => (
                    <tr
                      key={c.clusterId}
                      onClick={() => {
                        setManualClusterId(c.clusterId);
                        onScopeChange("pillar");
                      }}
                      className={cn(
                        "cursor-pointer transition hover:bg-slate-50",
                        c.hasActiveArticle && "bg-orange-50/70 font-medium"
                      )}
                    >
                      <td className="px-3 py-2 text-slate-800">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate max-w-[260px]">{c.clusterName}</span>
                          {c.hasActiveArticle && (
                            <Badge variant="warning" className="text-[9px]">
                              Đang chọn
                            </Badge>
                          )}
                        </div>
                      </td>
                      <td className="px-2 py-2 text-center">
                        <span
                          className={cn(
                            "rounded px-1.5 py-0.5 text-[9px] font-semibold",
                            c.section === "CORE"
                              ? "bg-blue-100 text-blue-700"
                              : "bg-teal-100 text-teal-700"
                          )}
                        >
                          {c.section}
                        </span>
                      </td>
                      <td className="px-2 py-2 text-right tabular-nums text-slate-700">
                        {c.nodes.length}
                      </td>
                      <td className="px-2 py-2 text-right tabular-nums text-blue-700">
                        {c.intraLinks}
                      </td>
                      <td className="px-2 py-2 text-right tabular-nums text-slate-600">
                        {c.crossLinksOut + c.serviceLinksOut}
                      </td>
                      <td className="px-2 py-2 text-right tabular-nums">
                        <span
                          className={
                            c.unlinkedCount > 0 ? "text-amber-700" : "text-emerald-700"
                          }
                        >
                          {c.unlinkedCount}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
