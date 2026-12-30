"""Stage 6: Deterministic Internal Link Matrix, Priority Scoring (0-100), Sprint Plan & Checkpoint 2."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from src.models.roadmap import (
    InternalLinkOut,
    RoadmapArtifact,
    RoadmapNode,
    TopicalMapMergedArtifact,
)
from src.stages.strategy_common import (
    ARTIFACT_ROADMAP_CSV,
    ARTIFACT_ROADMAP_JSON,
    ARTIFACT_TOPICAL_MAP_MERGED,
    StrategyRuntime,
)
from src.utils.exporters import (
    export_roadmap_csv,
    read_json_artifact,
    write_json_artifact,
)
from src.utils.text_norm import build_lexical_vectors, cosine_similarity, normalize_url


def _build_anchor_texts(target: RoadmapNode) -> list[str]:
    """Generate diverse anchor text suggestions from main_keyword + up to 2 secondary_keywords."""
    anchors = [target.main_keyword.strip()]
    for sec in target.secondary_keywords:
        clean = sec.strip()
        if clean and clean not in anchors:
            anchors.append(clean)
        if len(anchors) >= 3:
            break
    return anchors


def compute_priority_scores(nodes: list[RoadmapNode]) -> dict[str, float]:
    """Compute 0-100 Priority Score incorporating demand provenance & `business_value_weight` (`F18`)."""
    if not nodes:
        return {}

    raw_opps: dict[str, float] = {}
    for node in nodes:
        kd = node.avg_kd if node.avg_kd is not None else 25.0
        biz_w = max(0.1, min(5.0, float(node.business_value_weight or 1.0)))
        if node.measured_market_volume is not None and node.measured_market_volume > 0:
            demand_signal = float(node.measured_market_volume)
        elif node.total_search_volume > 0:
            # GSC exposure proxy gets slight conservative discount vs direct market volume
            discount = 0.85 if node.demand_metric_type == "GSC_PROXY_ONLY" else 1.0
            demand_signal = float(node.total_search_volume) * discount
        else:
            # Unmeasured demand: neutral baseline; business_value_weight is applied once below
            demand_signal = 35.0 if node.section == "CORE" else 15.0

        raw_opps[node.node_id] = (math.log(demand_signal + 1.0) / (kd + 10.0)) * biz_w

    max_opp = max(raw_opps.values(), default=0.0)

    # Commercial CPC percentile normalized across mixed VND/USD currencies (excludes NAVIGATIONAL/brand noise)
    _VND_PER_USD_REF = 25_000.0
    eligible_cpc_nodes = [
        n for n in nodes
        if n.avg_cpc is not None and n.avg_cpc > 0 and n.search_intent != "NAVIGATIONAL"
    ]
    distinct_currencies = {
        (n.cpc_currency or ("VND" if float(n.avg_cpc or 0) >= 50 else "USD")).strip().upper()
        for n in eligible_cpc_nodes
    }
    has_mixed_currencies = len(distinct_currencies) > 1

    def _cpc_rank_value(node: RoadmapNode) -> float:
        val = float(node.avg_cpc or 0.0)
        if not has_mixed_currencies:
            return val
        cur = (node.cpc_currency or ("VND" if val >= 50 else "USD")).strip().upper()
        if cur == "VND":
            return val / _VND_PER_USD_REF
        return val

    cpc_eligible = sorted(_cpc_rank_value(n) for n in eligible_cpc_nodes)
    has_cpc_signal = bool(cpc_eligible)

    def _cpc_percentile(node: RoadmapNode) -> float:
        if not has_cpc_signal or node.avg_cpc is None or node.avg_cpc <= 0 or node.search_intent == "NAVIGATIONAL":
            return 0.0
        val = _cpc_rank_value(node)
        rank = sum(1 for x in cpc_eligible if x <= val)
        return (rank / len(cpc_eligible)) * 100.0

    scores: dict[str, float] = {}
    for node in nodes:
        # 1. Section Weight: CORE = 100, OUTER = 40
        section_score = 100.0 if node.section == "CORE" else 40.0

        # 2. Quick Win Weight: REFRESH/MERGE pos 4..15 = 100; NEW or pos > 15 = 50; KEEP = 0
        if node.action_tag == "KEEP":
            quick_win_score = 0.0
        elif (
            node.action_tag in ("REFRESH", "MERGE")
            and node.gsc_avg_position is not None
            and 4.0 <= node.gsc_avg_position <= 15.0
        ):
            quick_win_score = 100.0
        else:
            quick_win_score = 50.0

        # 3. Opportunity Weight: normalized log(volume + 1) / (avg_kd + 10)
        opp_score = (raw_opps[node.node_id] / max_opp) * 100.0 if max_opp > 0 else 0.0

        # 4. Commercial CPC Value Weight (when CPC data exists in project)
        if has_cpc_signal:
            cpc_score = _cpc_percentile(node)
            total = (
                0.30 * section_score
                + 0.25 * quick_win_score
                + 0.30 * opp_score
                + 0.15 * cpc_score
            )
        else:
            total = 0.35 * section_score + 0.30 * quick_win_score + 0.35 * opp_score
        scores[node.node_id] = max(0.0, min(100.0, round(total, 2)))

    return scores


def run_stage6_links_roadmap(
    runtime: StrategyRuntime,
    *,
    lateral_links_per_supporting: int = 3,
    sprint_capacity_per_week: int | None = None,
) -> RoadmapArtifact:
    """Execute Stage 6 (100% deterministic Python) and export JSON + CSV for Checkpoint 2."""
    merged = read_json_artifact(
        TopicalMapMergedArtifact, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_MERGED)
    )
    capacity = (
        sprint_capacity_per_week
        if sprint_capacity_per_week is not None
        else runtime.settings.sprint_capacity_per_week
    )

    nodes = list(merged.nodes)
    from src.core.strategy_reconciliation import load_context, reconcile_nodes, COVERAGE_FILE
    ctx, inv, draft, _ = load_context(runtime.workspace_dir, runtime.project.id, runtime.project.domain)
    if inv is not None:
        nodes, coverage = reconcile_nodes(inv, draft, nodes, ctx)
        write_json_artifact(coverage, runtime.artifact_path(COVERAGE_FILE))
    if not nodes:
        empty = RoadmapArtifact(
            project_id=runtime.project.id,
            project_slug=runtime.project.slug,
            domain=merged.domain,
            summary_counts={"NEW": 0, "REFRESH": 0, "MERGE": 0, "KEEP": 0, "TOTAL": 0},
            merge_actions=[],
            nodes=[],
        )
        write_json_artifact(empty, runtime.artifact_path(ARTIFACT_ROADMAP_JSON))
        export_roadmap_csv(empty, runtime.artifact_path(ARTIFACT_ROADMAP_CSV))
        return empty

    # Deterministic local semantic vectors (pure Python, zero external LLM calls)
    runtime.report_progress(
        6,
        f"Đang tính Internal Links, Priority Score & chia Sprint cho {len(nodes)} bài...",
    )
    node_texts = [
        f"{n.main_keyword} {' '.join(n.secondary_keywords)}" for n in nodes
    ]
    local_vecs = build_lexical_vectors(node_texts, dim=128)
    vec_by_nid = {n.node_id: v for n, v in zip(nodes, local_vecs)}

    # 1. Build Cluster-Scoped Internal Link Matrix
    # Policy:
    # - NEW articles do NOT get pre-generated target_url or internal_links_out/in in Stages 1-7
    #   (internal linking runs as a separate step after image generation).
    # - Existing articles (REFRESH / MERGE / KEEP) keep their existing URL and outgoing links to live URLs.
    nodes_by_cluster: dict[str, list[RoadmapNode]] = defaultdict(list)
    for n in nodes:
        if n.action_tag != "NEW" and (n.target_url or "").strip():
            nodes_by_cluster[n.cluster_id].append(n)

    links_out_map: dict[str, list[InternalLinkOut]] = {n.node_id: [] for n in nodes}
    links_in_map: dict[str, set[str]] = {n.node_id: set() for n in nodes}

    for cluster_id, cluster_nodes in nodes_by_cluster.items():
        pillars = [n for n in cluster_nodes if n.role == "PILLAR"]
        supportings = [n for n in cluster_nodes if n.role == "SUPPORTING"]
        pillar = pillars[0] if pillars else None

        if pillar is not None:
            pillar_norm = normalize_url(pillar.target_url)
            # Pillar -> existing Supporting in same cluster (skip self-links)
            for sup in supportings:
                if normalize_url(sup.target_url) == pillar_norm:
                    continue
                links_out_map[pillar.node_id].append(
                    InternalLinkOut(
                        target_node_id=sup.node_id,
                        target_url=sup.target_url,
                        anchor_texts=_build_anchor_texts(sup),
                        link_type="PILLAR_TO_SUPPORTING",
                    )
                )
                links_in_map[sup.node_id].add(pillar.node_id)

            # Each existing Supporting -> Pillar (skip self-links)
            for sup in supportings:
                if normalize_url(sup.target_url) == pillar_norm:
                    continue
                links_out_map[sup.node_id].append(
                    InternalLinkOut(
                        target_node_id=pillar.node_id,
                        target_url=pillar.target_url,
                        anchor_texts=_build_anchor_texts(pillar),
                        link_type="SUPPORTING_TO_PILLAR",
                    )
                )
                links_in_map[pillar.node_id].add(sup.node_id)

        # Lateral links: Each existing Supporting -> 2-3 most semantically similar existing Supporting peers
        for sup in supportings:
            sup_norm = normalize_url(sup.target_url)
            peers = [
                p for p in supportings
                if p.node_id != sup.node_id and normalize_url(p.target_url) != sup_norm
            ]
            peers.sort(
                key=lambda p: (
                    -cosine_similarity(vec_by_nid[sup.node_id], vec_by_nid[p.node_id]),
                    p.node_id,
                )
            )
            for peer in peers[: max(0, lateral_links_per_supporting)]:
                links_out_map[sup.node_id].append(
                    InternalLinkOut(
                        target_node_id=peer.node_id,
                        target_url=peer.target_url,
                        anchor_texts=_build_anchor_texts(peer),
                        link_type="LATERAL",
                    )
                )
                links_in_map[peer.node_id].add(sup.node_id)

    # 2. Compute Priority Scores (0-100)
    priority_map = compute_priority_scores(nodes)

    # 3. Cluster-First Rolling Sprint Planning (complete top clusters before moving on)
    actionable_by_cluster: dict[str, list[RoadmapNode]] = defaultdict(list)
    for n in nodes:
        if n.action_tag != "KEEP":
            actionable_by_cluster[n.cluster_id].append(n)

    def _cluster_sort_key(cid: str) -> tuple[float, int, str]:
        c_nodes = actionable_by_cluster[cid]
        avg_score = sum(priority_map[x.node_id] for x in c_nodes) / max(1, len(c_nodes))
        has_core = 0 if any(x.section == "CORE" for x in c_nodes) else 1
        return (-round(avg_score, 4), has_core, cid)

    sprint_week_map: dict[str, int | None] = {n.node_id: None for n in nodes}
    slot = 0
    for cid in sorted(actionable_by_cluster.keys(), key=_cluster_sort_key):
        c_nodes = sorted(
            actionable_by_cluster[cid],
            key=lambda x: (
                0 if x.role == "PILLAR" else 1,
                -priority_map[x.node_id],
                x.node_id,
            ),
        )
        for item in c_nodes:
            sprint_week_map[item.node_id] = 1 + (slot // max(1, capacity))
            slot += 1

    # Assemble enriched RoadmapNodes sorted by sprint execution order
    enriched_nodes: list[RoadmapNode] = []
    for n in nodes:
        is_new = n.action_tag == "NEW"
        enriched_nodes.append(
            n.model_copy(
                update={
                    "target_url": "" if is_new else n.target_url,
                    "internal_links_out": [] if is_new else links_out_map[n.node_id],
                    "internal_links_in": [] if is_new else sorted(links_in_map[n.node_id]),
                    "priority_score": priority_map[n.node_id],
                    "sprint_week": sprint_week_map[n.node_id],
                }
            )
        )

    enriched_nodes.sort(
        key=lambda n: (
            n.sprint_week if n.sprint_week is not None else 9999,
            0 if n.role == "PILLAR" else 1,
            -n.priority_score,
            n.node_id,
        )
    )

    summary_counts = {
        "NEW": sum(1 for n in enriched_nodes if n.action_tag == "NEW"),
        "REFRESH": sum(1 for n in enriched_nodes if n.action_tag == "REFRESH"),
        "MERGE": sum(1 for n in enriched_nodes if n.action_tag == "MERGE"),
        "KEEP": sum(1 for n in enriched_nodes if n.action_tag == "KEEP"),
        "ZERO_VOLUME_AUTHORITY": sum(
            1 for n in enriched_nodes if n.is_zero_volume_authority
        ),
        "TOTAL": len(enriched_nodes),
    }
    merge_actions: list[dict[str, Any]] = [
        {
            "node_id": n.node_id,
            "main_keyword": n.main_keyword,
            "target_url": n.target_url,
            "cannibal_urls": list(n.cannibal_urls),
            "keyword_gsc_impressions": n.keyword_gsc_impressions,
            "keyword_gsc_clicks": n.keyword_gsc_clicks,
            "keyword_gsc_position": n.keyword_gsc_position,
            "cannibal_evidence": [ev.model_dump(mode="json") for ev in n.cannibal_evidence],
        }
        for n in enriched_nodes
        if n.action_tag == "MERGE"
    ]

    artifact = RoadmapArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain=merged.domain,
        summary_counts=summary_counts,
        merge_actions=merge_actions,
        checkpoint_approved=False,
        nodes=enriched_nodes,
    )
    write_json_artifact(artifact, runtime.artifact_path(ARTIFACT_ROADMAP_JSON))
    export_roadmap_csv(artifact, runtime.artifact_path(ARTIFACT_ROADMAP_CSV))

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="strategy_stage6",
        action="strategy.checkpoint_2_reached",
        target_type="artifact",
        target_id=ARTIFACT_ROADMAP_JSON,
        details={
            "summary_counts": summary_counts,
            "merge_action_count": len(merge_actions),
        },
    )
    return artifact
