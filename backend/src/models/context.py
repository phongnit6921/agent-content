"""Pydantic schema for per-project `source_context.yaml` (Module 1 Stage 1 input)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _normalize_domain_url(value: str) -> str:
    clean = value.strip().rstrip("/")
    if not clean:
        return clean
    if not clean.lower().startswith(("http://", "https://")):
        clean = f"https://{clean}"
    return clean


class SourceContext(BaseModel):
    """Business & SEO scope profile stored in `data/projects/{slug}/source_context.yaml`."""

    model_config = ConfigDict(extra="allow")

    # Project metadata (backward-compatible with Phase 1 scaffold)
    project_id: str = ""
    project_slug: str = ""
    business_name: str = ""

    # Core Module 1 specification fields
    domain: str = Field(..., min_length=4)
    language: str = Field(default="vi", min_length=2)
    country_code: str = Field(default="VN", min_length=2)
    location_code: int = Field(default=2704, ge=1)
    business_description: str = ""
    core_products_services: list[str] = Field(default_factory=list)
    target_audience: str = ""
    usp_and_proofs: list[str] = Field(default_factory=list)
    negative_scope: list[str] = Field(default_factory=list)
    competitor_domains: list[str] = Field(default_factory=list)
    knowledge_base_paths: list[str] = Field(default_factory=lambda: ["knowledge_base"])
    url_prefixes: dict[str, str] = Field(default_factory=dict)
    service_business_weights: dict[str, float] = Field(default_factory=dict)

    # Phase 1 compatibility fields
    core_entities: list[str] = Field(default_factory=list)
    value_proposition: str = ""
    cta_defaults: list[str] = Field(default_factory=list)

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, value: str) -> str:
        normalized = _normalize_domain_url(value)
        if len(normalized) < 4:
            raise ValueError("SourceContext.domain must be a valid domain or URL.")
        return normalized

    @field_validator("competitor_domains", mode="before")
    @classmethod
    def normalize_competitors(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        result: list[str] = []
        for item in value:  # type: ignore[union-attr]
            s = _normalize_domain_url(str(item))
            if s and s not in result:
                result.append(s)
        return result

    @field_validator(
        "core_products_services",
        "usp_and_proofs",
        "negative_scope",
        "knowledge_base_paths",
        "core_entities",
        "cta_defaults",
        mode="before",
    )
    @classmethod
    def normalize_str_list(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value.strip()] if value.strip() else []
        return [str(v).strip() for v in value if str(v).strip()]  # type: ignore[union-attr]

    @model_validator(mode="after")
    def populate_compat_fallbacks(self) -> "SourceContext":
        if not self.core_products_services and self.core_entities:
            self.core_products_services = list(self.core_entities)
        if not self.business_description:
            self.business_description = (
                self.value_proposition or self.business_name or self.domain
            )
        if not self.usp_and_proofs and self.value_proposition:
            self.usp_and_proofs = [self.value_proposition]
        if not self.knowledge_base_paths:
            self.knowledge_base_paths = ["knowledge_base"]
        return self
