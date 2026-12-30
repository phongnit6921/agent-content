"""Pydantic schemas for Stage 3 Master Keywords and Stage 4 SERP Keyword Groups (`F18`)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, model_validator

KeywordSource = Literal["API", "AUTOCOMPLETE", "PAA", "GSC", "SEED"]
KeywordMetricType = Literal[
    "MEASURED_MARKET_API",
    "MEASURED_MARKET_CSV",
    "GSC_EXPOSURE_PROXY",
    "UNMEASURED",
]
DemandConfidence = Literal["HIGH", "MEDIUM", "LOW", "NONE"]
GroupDemandMetricType = Literal[
    "MEASURED_MARKET",
    "MIXED_MARKET_AND_GSC",
    "GSC_PROXY_ONLY",
    "UNMEASURED",
]
SearchIntent = Literal[
    "INFORMATIONAL", "COMMERCIAL", "TRANSACTIONAL", "NAVIGATIONAL"
]
PageType = Literal[
    "BLOG_GUIDE",
    "COMPARISON",
    "CATEGORY_PAGE",
    "SERVICE_PRODUCT_PAGE",
    "TOOL_CALCULATOR",
]


class MasterKeywordRecord(BaseModel):
    """Cleaned, deduplicated keyword entry in `03_master_keywords.json` with explicit demand provenance (`F18`)."""

    keyword: str
    normalized_keyword: str
    source: KeywordSource = "API"
    search_volume: int = Field(default=0, ge=0)
    volume_value: int | None = Field(default=None, ge=0)
    gsc_exposure_monthly_proxy: int | None = Field(default=None, ge=0)
    metric_type: KeywordMetricType = "MEASURED_MARKET_API"
    confidence: DemandConfidence = "HIGH"
    metric_provider: str | None = None
    keyword_difficulty: float | None = Field(default=None, ge=0.0, le=100.0)
    cpc: float | None = Field(default=None, ge=0.0)
    cpc_currency: str | None = None
    serp_top10_urls: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def sync_demand_provenance_defaults(self) -> "MasterKeywordRecord":
        """Auto-populate `metric_type`, `volume_value`, and `confidence` when constructed via legacy fields."""
        explicit_metric = "metric_type" in self.model_fields_set
        explicit_vol_val = "volume_value" in self.model_fields_set
        explicit_gsc_proxy = "gsc_exposure_monthly_proxy" in self.model_fields_set
        explicit_conf = "confidence" in self.model_fields_set

        if not explicit_metric:
            if self.source == "GSC":
                self.metric_type = "GSC_EXPOSURE_PROXY"
            elif self.source in ("AUTOCOMPLETE", "SEED", "PAA") and self.search_volume == 0:
                self.metric_type = "UNMEASURED"
            else:
                self.metric_type = "MEASURED_MARKET_API"

        if self.metric_type == "UNMEASURED":
            if not explicit_vol_val:
                self.volume_value = None
            if not explicit_conf:
                self.confidence = "NONE"
        elif self.metric_type == "GSC_EXPOSURE_PROXY":
            if not explicit_vol_val:
                self.volume_value = None
            if not explicit_gsc_proxy:
                self.gsc_exposure_monthly_proxy = self.search_volume
            if not explicit_conf:
                self.confidence = "MEDIUM"
        else:
            if not explicit_vol_val:
                self.volume_value = self.search_volume
            if not explicit_conf:
                self.confidence = (
                    "HIGH" if self.metric_type == "MEASURED_MARKET_API" else "MEDIUM"
                )
        return self


# Explicit alias matching Module 1 guide naming without clashing with `connectors.KeywordRecord`
StrategyKeywordRecord = MasterKeywordRecord


class MasterKeywordsArtifact(BaseModel):
    """Root artifact persisted to `data/projects/{slug}/03_master_keywords.json`."""

    project_id: str
    project_slug: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    total_raw: int = 0
    filtered_negative_count: int = 0
    filtered_noise_count: int = 0
    filtered_irrelevant_count: int = 0
    capped_count: int = 0
    measured_market_count: int = 0
    gsc_proxy_count: int = 0
    unmeasured_count: int = 0
    keywords: list[MasterKeywordRecord] = Field(default_factory=list)


class KeywordRelevanceFilterBatch(BaseModel):
    """Structured LLM batch output for Stage 3 keyword relevance/noise filtering."""

    drop_ids: list[int] = Field(default_factory=list)


class KeywordGroup(BaseModel):
    """One SERP-clustered KeywordGroup representing exactly ONE target URL (`04_keyword_groups.json`)."""

    group_id: str
    main_keyword: str
    secondary_keywords: list[str] = Field(default_factory=list)
    total_search_volume: int = Field(default=0, ge=0)
    measured_market_volume: int | None = Field(default=None, ge=0)
    gsc_exposure_proxy_volume: int | None = Field(default=None, ge=0)
    demand_metric_type: GroupDemandMetricType = "UNMEASURED"
    measured_keyword_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    avg_kd: float | None = None
    avg_cpc: float | None = None
    cpc_currency: str | None = None
    search_intent: SearchIntent = "INFORMATIONAL"
    page_type: PageType = "BLOG_GUIDE"
    representative_serp_urls: list[str] = Field(default_factory=list)
    grouping_method: str = "serp_overlap"


class IntentClassificationItem(BaseModel):
    """LLM classification item for a single KeywordGroup."""

    group_id: str
    search_intent: SearchIntent
    page_type: PageType


class IntentClassificationBatch(BaseModel):
    """Structured LLM batch output for `stage4_intent_classifier` (up to 20 groups/call)."""

    items: list[IntentClassificationItem] = Field(default_factory=list)


class KeywordGroupsArtifact(BaseModel):
    """Root artifact persisted to `data/projects/{slug}/04_keyword_groups.json`."""

    project_id: str
    project_slug: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    serp_overlap_threshold: int = 3
    clustering_method: str = "serp_overlap"
    groups: list[KeywordGroup] = Field(default_factory=list)
