"""Pydantic schemas for Stage 2 Top-Down Topical Map Draft (`02_topical_map_draft.json`)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

SectionType = Literal["CORE", "OUTER"]
PillarType = Literal["COMMERCIAL_PILLAR", "GUIDE_PILLAR"]


class TopicalCluster(BaseModel):
    """One semantic topic cluster in the Top-Down Topical Map."""

    cluster_id: str
    cluster_name: str
    section: SectionType
    pillar_type: PillarType
    pillar_topic: str
    seed_keywords: list[str] = Field(default_factory=list)
    planned_subtopics: list[str] = Field(default_factory=list)


class TopicalMapLLMResponse(BaseModel):
    """Structured LLM output contract for `stage2_topical_map`."""

    central_entity: str
    central_search_intent: str
    clusters: list[TopicalCluster] = Field(default_factory=list)


class TopicalMapDraft(BaseModel):
    """Root artifact persisted to `data/projects/{slug}/02_topical_map_draft.json` (Checkpoint 1)."""

    project_id: str
    project_slug: str
    domain: str
    central_entity: str
    central_search_intent: str
    clusters: list[TopicalCluster] = Field(default_factory=list)
    checkpoint_approved: bool = False
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
