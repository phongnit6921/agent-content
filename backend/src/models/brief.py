"""Pydantic schemas for Stage 7 Deep SERP Analysis & Content Brief (`07_briefs/`)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.models.roadmap import ActionTag


class HeadingOutlineItem(BaseModel):
    """Structured heading section inside a ContentBrief."""

    level: Literal["H2", "H3"] = "H2"
    text: str
    key_points: list[str] = Field(default_factory=list)


class CompetitorSnapshot(BaseModel):
    """Deterministic summary extracted from a Top 5 SERP competitor page."""

    url: str
    title: str = ""
    word_count: int = Field(default=0, ge=0)
    headings: list[str] = Field(default_factory=list)


class ContentBriefLLMResponse(BaseModel):
    """Structured LLM output contract for `stage7_content_brief`."""

    recommended_title_options: list[str] = Field(default_factory=list)
    recommended_meta_description: str = ""
    target_word_count_range: tuple[int, int] = (1400, 2200)
    heading_outline: list[HeadingOutlineItem] = Field(default_factory=list)
    required_entities: list[str] = Field(default_factory=list)
    paa_questions_to_answer: list[str] = Field(default_factory=list)
    ai_overview_insights: str | None = None
    information_gain_angles: list[str] = Field(default_factory=list)
    kb_references: list[str] = Field(default_factory=list)
    schema_markup_types: list[str] = Field(default_factory=list)


class ContentBrief(BaseModel):
    """Standardized Content Brief persisted to `07_briefs/{slug}_brief.json` (Module 2 input)."""

    project_id: str
    project_slug: str
    node_id: str
    slug: str
    target_url: str
    action_tag: ActionTag
    cannibal_urls: list[str] = Field(default_factory=list)
    page_type: str
    search_intent: str
    main_keyword: str
    secondary_keywords: list[str] = Field(default_factory=list)
    recommended_title_options: list[str] = Field(default_factory=list)
    recommended_meta_description: str = ""
    target_word_count_range: tuple[int, int] = (1400, 2200)
    heading_outline: list[HeadingOutlineItem] = Field(default_factory=list)
    required_entities: list[str] = Field(default_factory=list)
    paa_questions_to_answer: list[str] = Field(default_factory=list)
    ai_overview_insights: str | None = None
    information_gain_angles: list[str] = Field(default_factory=list)
    kb_references: list[str] = Field(default_factory=list)
    schema_markup_types: list[str] = Field(default_factory=list)
    internal_links_to_insert: list[dict[str, Any]] = Field(default_factory=list)
    competitor_snapshots: list[CompetitorSnapshot] = Field(default_factory=list)
    keyword_research: dict[str, Any] = Field(default_factory=dict)
    input_fingerprint: str = ""
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
