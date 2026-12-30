"""Common enums, literals, health check, and job record schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

ALLOWED_AI_PROVIDERS: tuple[str, ...] = ("gemini", "codex")
AIProviderName = Literal["gemini", "codex"]
AIExecutionMode = Literal["live"]

ALLOWED_CONNECTORS: tuple[str, ...] = (
    "dataforseo",
    "gsc",
    "ga4",
    "wordpress",
    "scraper_psi",
    "notify",
)
ConnectorName = Literal[
    "dataforseo",
    "gsc",
    "ga4",
    "wordpress",
    "scraper_psi",
    "notify",
]
ConnectorMode = Literal["direct_api", "mcp"]
WPSEOPlugin = Literal["rankmath", "yoast", "none"]
ProjectStatus = Literal["active", "archived"]
JobStatus = Literal[
    "pending",
    "running",
    "awaiting_approval",
    "approved",
    "completed",
    "failed",
    "cancelled",
]
HealthStatus = Literal["OK", "ERROR", "WARN"]


class HealthCheckResult(BaseModel):
    """Standardized health check output for AI providers and Shared Connectors."""

    component: str
    category: Literal["ai_provider", "connector"]
    mode: str
    status: HealthStatus
    detail: str
    latency_ms: int = 0
    project_slug: str | None = None


class JobRecord(BaseModel):
    """Standardized job record scoped strictly to a project."""

    id: str
    project_id: str
    job_type: str
    stage: str | None = None
    status: JobStatus = "pending"
    payload: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    qa_revisions: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None
