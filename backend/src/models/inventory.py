"""Pydantic schemas for Stage 1 Site & Competitor Inventory (`01_inventory.json`)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

UrlHealthStatus = Literal["LIVE", "REDIRECT", "NOT_FOUND", "ERROR", "NOINDEX", "UNKNOWN"]


class GSCQueryStat(BaseModel):
    """Aggregated Google Search Console metrics for one query (12 months)."""

    query: str
    clicks: int = Field(default=0, ge=0)
    impressions: int = Field(default=0, ge=0)
    position: float = Field(default=0.0, ge=0.0)


class InventoryURL(BaseModel):
    """Single existing URL on the project's site enriched with HTTP health, HTML metadata, and GSC stats."""

    url: str
    slug: str
    title: str | None = None
    h1: str | None = None
    http_status: int | None = None
    initial_http_status: int | None = None
    final_url: str | None = None
    redirect_chain: list[str] = Field(default_factory=list)
    is_redirect: bool = False
    meta_robots: str | None = None
    canonical: str | None = None
    in_sitemap: bool = True
    crawl_error: str | None = None
    health_status: UrlHealthStatus = "UNKNOWN"
    gsc_clicks_12m: int = Field(default=0, ge=0)
    gsc_impressions_12m: int = Field(default=0, ge=0)
    gsc_avg_position: float | None = None
    top_gsc_queries: list[GSCQueryStat] = Field(default_factory=list)

    @property
    def is_indexable_live(self) -> bool:
        """Return True only if URL is confirmed live (HTTP 2xx), non-redirect, indexable, and not trashed."""
        if "__trashed" in (self.url or "").lower():
            return False
        if self.health_status == "LIVE":
            return True
        if self.health_status in ("REDIRECT", "NOT_FOUND", "ERROR", "NOINDEX"):
            return False
        # Backwards-compatible fallback for legacy 01_inventory.json lacking health_status
        if self.http_status is not None:
            if not (200 <= self.http_status < 300):
                return False
            if self.is_redirect:
                return False
            if "noindex" in (self.meta_robots or "").lower():
                return False
            return True
        return bool(self.title or self.h1) and not self.is_redirect


class CompetitorInventory(BaseModel):
    """Crawled sitemap structure for a benchmark competitor domain."""

    domain: str
    urls: list[str] = Field(default_factory=list)
    slugs: list[str] = Field(default_factory=list)


class InventoryArtifact(BaseModel):
    """Root artifact persisted to `data/projects/{slug}/01_inventory.json`."""

    project_id: str
    project_slug: str
    domain: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status_summary: dict[str, int] = Field(default_factory=dict)
    urls: list[InventoryURL] = Field(default_factory=list)
    competitors: list[CompetitorInventory] = Field(default_factory=list)
    gsc_queries_summary: list[GSCQueryStat] = Field(default_factory=list)
