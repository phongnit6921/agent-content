"""Pydantic schemas for Stage 5 Merged Topical Map & Stage 6 Links/Roadmap."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.models.keywords import GroupDemandMetricType, PageType, SearchIntent
from src.models.topical_map import SectionType

NodeRole = Literal["PILLAR", "SUPPORTING"]
ActionTag = Literal["NEW", "REFRESH", "MERGE", "KEEP"]
LinkType = Literal[
    "PILLAR_TO_SUPPORTING",
    "SUPPORTING_TO_PILLAR",
    "LATERAL",
    "SERVICE_OR_SPECIALTY",
    "CONTEXTUAL_RELATED",
]
CannibalizationVerdict = Literal["MERGE_301", "DIFFERENTIATE", "CONTENT_GAP", "IGNORE"]


class CannibalEvidence(BaseModel):
    """Structured SEO + GEO evidence explaining why a competing URL was flagged (or differentiated)."""

    url: str
    title: str | None = None
    h1: str | None = None
    inferred_page_type: str = "BLOG_GUIDE"
    query_impressions: int = Field(default=0, ge=0)
    query_clicks: int = Field(default=0, ge=0)
    query_position: float | None = None
    node_cosine: float = Field(default=0.0, ge=-1.0, le=1.0)
    pair_cosine: float = Field(default=0.0, ge=-1.0, le=1.0)
    match_source: str = "semantic"
    verdict: CannibalizationVerdict = "MERGE_301"
    reason: str = ""


class InternalLinkOut(BaseModel):
    """Outgoing internal link directive for a RoadmapNode."""

    target_node_id: str
    target_url: str
    anchor_texts: list[str] = Field(default_factory=list)
    link_type: LinkType = "LATERAL"


class RoadmapNode(BaseModel):
    """Unified Topical Map & Roadmap node (Output of Stage 5 and enriched in Stage 6)."""

    node_id: str
    cluster_id: str
    role: NodeRole
    section: SectionType
    is_zero_volume_authority: bool = False
    keyword_group_id: str | None = None
    main_keyword: str
    secondary_keywords: list[str] = Field(default_factory=list)
    search_intent: SearchIntent = "INFORMATIONAL"
    page_type: PageType = "BLOG_GUIDE"
    total_search_volume: int = Field(default=0, ge=0)
    measured_market_volume: int | None = Field(default=None, ge=0)
    demand_metric_type: GroupDemandMetricType = "UNMEASURED"
    measured_keyword_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    business_value_weight: float = Field(default=1.0, ge=0.1, le=5.0)
    zero_volume_editorial_rationale: str | None = None
    avg_kd: float | None = None
    avg_cpc: float | None = None
    cpc_currency: str | None = None
    gsc_avg_position: float | None = None
    gsc_clicks_12m: int = Field(default=0, ge=0)
    keyword_gsc_impressions: int | None = None
    keyword_gsc_clicks: int | None = None
    keyword_gsc_position: float | None = None
    target_url: str
    action_tag: ActionTag
    cannibal_urls: list[str] = Field(default_factory=list)
    cannibal_evidence: list[CannibalEvidence] = Field(default_factory=list)
    differentiation_notes: list[str] = Field(default_factory=list)
    internal_links_out: list[InternalLinkOut] = Field(default_factory=list)
    internal_links_in: list[str] = Field(default_factory=list)
    priority_score: float = Field(default=0.0, ge=0.0, le=100.0)
    sprint_week: int | None = None


class TopicalMapMergedArtifact(BaseModel):
    """Root artifact persisted to `data/projects/{slug}/05_topical_map_merged.json`."""

    project_id: str
    project_slug: str
    domain: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    nodes: list[RoadmapNode] = Field(default_factory=list)


class RoadmapArtifact(BaseModel):
    """Root artifact persisted to `data/projects/{slug}/06_roadmap_and_links.json` (Checkpoint 2)."""

    project_id: str
    project_slug: str
    domain: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    summary_counts: dict[str, int] = Field(default_factory=dict)
    merge_actions: list[dict[str, Any]] = Field(default_factory=list)
    checkpoint_approved: bool = False
    nodes: list[RoadmapNode] = Field(default_factory=list)
