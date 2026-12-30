"""Pydantic models for Multi-Project CRUD and per-project connector configs."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.models.common import ConnectorMode, ConnectorName, ProjectStatus

SLUG_REGEX = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")


class ProjectCreate(BaseModel):
    """Input schema for creating an isolated website project."""

    name: str = Field(..., min_length=2, max_length=200)
    slug: str = Field(..., min_length=2, max_length=63)
    domain: str = Field(..., min_length=4, max_length=255)
    language: str = Field(default="vi", min_length=2, max_length=16)
    country_code: str = Field(default="VN", min_length=2, max_length=8)
    location_code: int = Field(default=2704, ge=1)
    daily_budget_usd: float = Field(default=10.0, gt=0)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not SLUG_REGEX.match(normalized):
            raise ValueError(
                "Project slug must be lowercase alphanumeric + hyphens (2-63 chars, e.g. 'my-website')."
            )
        return normalized

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, value: str) -> str:
        v = value.strip().rstrip("/")
        if not (v.startswith("http://") or v.startswith("https://")):
            v = f"https://{v}"
        return v

    @field_validator("country_code")
    @classmethod
    def normalize_country(cls, value: str) -> str:
        return value.strip().upper()


class ProjectUpdate(BaseModel):
    """Partial update schema for an existing project."""

    name: str | None = Field(default=None, min_length=2, max_length=200)
    domain: str | None = Field(default=None, min_length=4, max_length=255)
    language: str | None = Field(default=None, min_length=2, max_length=16)
    country_code: str | None = Field(default=None, min_length=2, max_length=8)
    location_code: int | None = Field(default=None, ge=1)
    status: ProjectStatus | None = None
    daily_budget_usd: float | None = Field(default=None, gt=0)

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, value: str | None) -> str | None:
        if value is None:
            return None
        v = value.strip().rstrip("/")
        if not (v.startswith("http://") or v.startswith("https://")):
            v = f"https://{v}"
        return v


class ProjectRead(BaseModel):
    """Public representation of a project."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    name: str
    domain: str
    language: str
    country_code: str
    location_code: int
    status: ProjectStatus
    daily_budget_usd: float
    workspace_path: str = ""
    created_at: datetime
    updated_at: datetime


class ProjectConnectorUpsert(BaseModel):
    """Update connector mode, non-secret config, and encrypted credentials for a project."""

    mode: ConnectorMode | None = None
    config: dict[str, Any] | None = None
    credentials: dict[str, Any] | None = None
    allow_auto_publish: bool | None = None


class ProjectConnectorRead(BaseModel):
    """Safe display representation of a project connector (credentials masked)."""

    project_id: str
    connector_name: ConnectorName
    mode: ConnectorMode
    config: dict[str, Any] = Field(default_factory=dict)
    credentials_masked: dict[str, str] = Field(default_factory=dict)
    allow_auto_publish: bool = False
    updated_at: datetime
