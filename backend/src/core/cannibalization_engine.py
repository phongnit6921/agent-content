"""Shared 4-Layer Cannibalization Guard Engine for Stage 5 & Stage 18 Monitoring (`F14`).

Prevents naive GSC query-share alerts in Stage 18 from emitting destructive `MERGE` (301) tickets on:
1. Brand or Navigational queries (where sitelinks / multi-page ranking is natural).
2. Protected E-E-A-T / structural URLs (Homepage `/`, `/gioi-thieu`, `/lien-he`, doctor profiles, policies, categories).
3. Planned Hub-and-Spoke pairs (`PILLAR` <-> `SUPPORTING` in `06_roadmap_and_links.json`).
4. Commercial Service/Package pages vs Editorial Blog Guides (`COMMERCIAL` vs `EDITORIAL` funnel split).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from src.models.inventory import InventoryArtifact, InventoryURL
from src.models.keywords import KeywordGroup
from src.models.monitoring import TicketPriority
from src.models.roadmap import RoadmapArtifact, RoadmapNode
from src.stages.stage5_merge_cannibalization import (
    _extract_brand_tokens,
    _infer_url_page_type,
    _is_non_cannibalizable_query,
    _is_protected_url,
    _pair_editorial_overlap,
    _page_type_bucket,
)
from src.utils.text_norm import extract_url_slug, normalize_url

MonitoringCannibalDecision = Literal["SKIP", "CANNIBALIZATION_REVIEW", "MERGE"]


@dataclass(frozen=True)
class MonitoringCannibalEvaluation:
    """Outcome of evaluating a Stage 14 GSC cannibalization cluster against 4-layer SEO+GEO rules."""

    decision: MonitoringCannibalDecision
    priority: TicketPriority
    primary_url: str
    cannibal_urls: list[str]
    reason: str
    guard_layer: str
    page_types: dict[str, str]


def _build_or_lookup_inventory_url(
    raw_url: str,
    inv_by_norm: dict[str, InventoryURL],
    node_by_norm: dict[str, RoadmapNode],
) -> InventoryURL:
    norm = normalize_url(raw_url)
    if norm and norm in inv_by_norm:
        return inv_by_norm[norm]

    parsed = urlsplit(raw_url.strip())
    path = parsed.path.strip("/")
    slug = "" if not path else extract_url_slug(raw_url)
    node = node_by_norm.get(norm) if norm else None
    inferred_title = node.main_keyword if node is not None else slug.replace("-", " ")
    return InventoryURL(
        url=raw_url,
        slug=slug,
        title=inferred_title or None,
        h1=inferred_title or None,
    )


def _is_planned_hub_spoke_pair(
    norm_urls: list[str],
    node_by_norm: dict[str, RoadmapNode],
) -> tuple[bool, str]:
    matched_nodes = [node_by_norm[u] for u in norm_urls if u in node_by_norm]
    if len(matched_nodes) < 2:
        return False, ""

    clusters = {n.cluster_id for n in matched_nodes if n.cluster_id}
    roles = {n.role for n in matched_nodes}
    if len(clusters) == 1 and "PILLAR" in roles and "SUPPORTING" in roles:
        cid = next(iter(clusters))
        return (
            True,
            f"Cấu trúc Hub & Spoke chủ đích trong cụm '{cid}' (Pillar + Supporting cùng lên top) — "
            "chỉ cần rà soát anchor text & phạm vi H1/H2, KHÔNG gộp 301.",
        )

    matched_ids = {n.node_id for n in matched_nodes}
    for node in matched_nodes:
        for link in node.internal_links_out:
            if link.target_node_id in matched_ids and link.link_type in (
                "PILLAR_TO_SUPPORTING",
                "SUPPORTING_TO_PILLAR",
            ):
                return (
                    True,
                    f"Hai URL có liên kết phân tầng {link.link_type} trong Roadmap — cần phân tách góc độ nội dung thay vì gộp 301.",
                )
    return False, ""


def evaluate_monitoring_cannibalization_cluster(
    *,
    query: str,
    competing_urls: list[str],
    total_impressions: int,
    domain: str,
    business_name: str = "",
    project_slug: str = "",
    central_entity: str = "",
    inventory: InventoryArtifact | None = None,
    roadmap: RoadmapArtifact | None = None,
) -> MonitoringCannibalEvaluation:
    """Evaluate a raw GSC query-level cannibalization cluster with the same guardrails as Stage 5."""
    cleaned_urls = [str(u).strip() for u in competing_urls if str(u).strip()]
    primary_url = cleaned_urls[0] if cleaned_urls else ""
    cannibal_urls = cleaned_urls[1:] if len(cleaned_urls) > 1 else []

    if len(cleaned_urls) < 2:
        return MonitoringCannibalEvaluation(
            decision="SKIP",
            priority="P2_MEDIUM",
            primary_url=primary_url,
            cannibal_urls=[],
            reason="Chưa đủ 2 URL cạnh tranh.",
            guard_layer="input_validation",
            page_types={},
        )

    # Layer 0a: Brand & Navigational Query Guard
    brand_tokens = _extract_brand_tokens(
        domain=domain,
        business_name=business_name,
        project_slug=project_slug,
        central_entity=central_entity,
    )
    probe_group = KeywordGroup(group_id="mon_probe", main_keyword=query)
    is_non_cannibal, non_cannibal_reason = _is_non_cannibalizable_query(
        probe_group, brand_tokens
    )
    if is_non_cannibal:
        return MonitoringCannibalEvaluation(
            decision="SKIP",
            priority="P2_MEDIUM",
            primary_url=primary_url,
            cannibal_urls=cannibal_urls,
            reason=non_cannibal_reason,
            guard_layer="layer0_brand_navigational",
            page_types={},
        )

    inv_by_norm: dict[str, InventoryURL] = {}
    if inventory is not None:
        for u in inventory.urls:
            nu = normalize_url(u.url)
            if nu:
                inv_by_norm[nu] = u

    node_by_norm: dict[str, RoadmapNode] = {}
    if roadmap is not None:
        for n in roadmap.nodes:
            nu = normalize_url(n.target_url)
            if nu:
                node_by_norm[nu] = n

    inv_records: list[InventoryURL] = []
    norm_urls: list[str] = []
    page_types: dict[str, str] = {}
    protected_urls: list[str] = []

    for u in cleaned_urls:
        nu = normalize_url(u)
        norm_urls.append(nu)
        inv_u = _build_or_lookup_inventory_url(u, inv_by_norm, node_by_norm)
        inv_records.append(inv_u)

        if _is_protected_url(inv_u):
            pt = "PROTECTED"
            protected_urls.append(u)
        elif nu in node_by_norm:
            pt = node_by_norm[nu].page_type
        else:
            pt = _infer_url_page_type(inv_u)
        page_types[u] = pt

    # Layer 0b: Protected E-E-A-T / Structural URLs (never 301 merge)
    if protected_urls:
        return MonitoringCannibalEvaluation(
            decision="CANNIBALIZATION_REVIEW",
            priority="P2_MEDIUM",
            primary_url=primary_url,
            cannibal_urls=cannibal_urls,
            reason=(
                f"CANNIBALIZATION_REVIEW trên '{query}' ({total_impressions} impressions): "
                f"liên quan trang bảo vệ E-E-A-T/cấu trúc ({', '.join(protected_urls[:2])}) — "
                "cần điều chỉnh internal link/title để phân hóa intent, KHÔNG tự động MERGE 301."
            ),
            guard_layer="layer0_protected_url",
            page_types=page_types,
        )

    # Layer 1: Planned Hub-and-Spoke (Pillar <-> Supporting) in Roadmap
    is_hub_spoke, hub_spoke_reason = _is_planned_hub_spoke_pair(norm_urls, node_by_norm)
    if is_hub_spoke:
        return MonitoringCannibalEvaluation(
            decision="CANNIBALIZATION_REVIEW",
            priority="P2_MEDIUM",
            primary_url=primary_url,
            cannibal_urls=cannibal_urls,
            reason=(
                f"CANNIBALIZATION_REVIEW trên '{query}' ({total_impressions} impressions): {hub_spoke_reason}"
            ),
            guard_layer="layer1_hub_spoke",
            page_types=page_types,
        )

    # Layer 2a: Funnel Bucket Split (Commercial Service/Category vs Editorial Guide)
    buckets = {_page_type_bucket(pt) for pt in page_types.values()}
    if "COMMERCIAL" in buckets and "EDITORIAL" in buckets:
        return MonitoringCannibalEvaluation(
            decision="CANNIBALIZATION_REVIEW",
            priority="P2_MEDIUM",
            primary_url=primary_url,
            cannibal_urls=cannibal_urls,
            reason=(
                f"CANNIBALIZATION_REVIEW trên '{query}' ({total_impressions} impressions): "
                "trang Dịch vụ/Thương mại và bài Kiến thức/Blog đang cùng hiển thị — "
                "cần phân tách rõ Search Intent (DIFFERENTIATE) thay vì MERGE 301."
            ),
            guard_layer="layer2_funnel_bucket_mismatch",
            page_types=page_types,
        )

    # Layer 2b: Low editorial topic overlap -> review before merging distinct subtopics
    max_pair_overlap = max(
        (_pair_editorial_overlap(inv_records[0], other) for other in inv_records[1:]),
        default=0.0,
    )
    if max_pair_overlap < 0.25:
        return MonitoringCannibalEvaluation(
            decision="CANNIBALIZATION_REVIEW",
            priority="P2_MEDIUM",
            primary_url=primary_url,
            cannibal_urls=cannibal_urls,
            reason=(
                f"CANNIBALIZATION_REVIEW trên '{query}' ({total_impressions} impressions): "
                f"độ trùng chủ đề biên tập thấp ({max_pair_overlap:.0%}) giữa {len(cleaned_urls)} URL — "
                "cần biên tập viên xem xét phân tách từ khóa phụ trước khi quyết định gộp."
            ),
            guard_layer="layer2_low_editorial_overlap",
            page_types=page_types,
        )

    merge_prio: TicketPriority = "P0_URGENT" if total_impressions >= 2000 else "P1_HIGH"
    return MonitoringCannibalEvaluation(
        decision="MERGE",
        priority=merge_prio,
        primary_url=primary_url,
        cannibal_urls=cannibal_urls,
        reason=(
            f"CANNIBALIZATION trên truy vấn '{query}' ({total_impressions} impressions, "
            f"trùng chủ đề {max_pair_overlap:.0%}): {len(cleaned_urls)} URL cùng nhóm '{next(iter(buckets))}' đang tranh thứ hạng."
        ),
        guard_layer="confirmed_same_intent_merge",
        page_types=page_types,
    )
