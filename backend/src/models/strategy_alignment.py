"""Auditable URL coverage and keyword-to-strategy decisions (no provider calls)."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field
from src.models.roadmap import RoadmapNode

CoverageStatus = Literal["MAPPED", "MERGE_SOURCE", "UNCLASSIFIED", "OUT_OF_SCOPE", "STRUCTURAL", "UNHEALTHY"]

class URLCoverageEntry(BaseModel):
    url: str
    title: str = ""
    health_status: str
    status: CoverageStatus
    cluster_id: str | None = None
    suggested_cluster_id: str | None = None
    confidence: float = 0.0
    node_ids: list[str] = Field(default_factory=list)
    reason: str

class URLCoverageArtifact(BaseModel):
    project_id: str
    project_slug: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    inventory_generated_at: datetime
    counts: dict[str, int] = Field(default_factory=dict)
    entries: list[URLCoverageEntry] = Field(default_factory=list)

class AlignmentCandidate(BaseModel):
    url: str
    title: str
    score: float
    reason: str

class JobStrategyPlan(BaseModel):
    project_id: str
    requested_action: str
    effective_action: str | None = None
    decision: Literal["READY", "NEEDS_REVIEW", "BLOCKED"] = "BLOCKED"
    messages: list[str] = Field(default_factory=list)
    candidates: list[AlignmentCandidate] = Field(default_factory=list)
    node: RoadmapNode | None = None
    inventory_generated_at: datetime | None = None
    roadmap_generated_at: datetime | None = None
