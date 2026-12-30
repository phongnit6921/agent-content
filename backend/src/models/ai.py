"""Pydantic schemas & strict Dual-AI Policy validators for `config/ai_routing.yaml`."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.models.common import (
    ALLOWED_AI_PROVIDERS,
    AIExecutionMode,
    AIProviderName,
)


class ProviderSettings(BaseModel):
    """Configuration for one allowed AI provider (`gemini` or `codex`)."""

    model_config = ConfigDict(extra="forbid")

    api_key_env: str = Field(..., min_length=1)
    base_url_env: str | None = None
    default_model: str = Field(..., min_length=1)
    fast_model: str = Field(..., min_length=1)
    embedding_model: str = Field(..., min_length=1)


class AITaskConfig(BaseModel):
    """Per-task AI assignment (strictly `gemini` or `codex`)."""

    model_config = ConfigDict(extra="forbid")

    provider: AIProviderName
    model: str = Field(..., min_length=1)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    note: str = ""

    @field_validator("provider", mode="before")
    @classmethod
    def enforce_dual_ai_provider(cls, value: Any) -> str:
        if not isinstance(value, str) or value.strip().lower() not in ALLOWED_AI_PROVIDERS:
            raise ValueError(
                f"Unsupported AI provider '{value}'. Strict Dual-AI Policy allows ONLY {ALLOWED_AI_PROVIDERS}."
            )
        return value.strip().lower()


class ImageGenerationConfig(BaseModel):
    """Configuration for Stage 11 & Approval-time SEO image generation (Gemini | OpenAI)."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["placeholder", "generate"] = "generate"
    provider: Literal["gemini_imagen", "openai_dalle"] = "gemini_imagen"
    gemini_model: str = Field(default="gemini-nano-banana-3", min_length=1)
    openai_model: str = Field(default="gpt-image-2.6-sunburst", min_length=1)
    fallback_enabled: bool = True
    max_width: int = Field(default=1200, ge=400, le=2400)
    quality: int = Field(default=82, ge=50, le=95)


class AIRoutingConfig(BaseModel):
    """Root schema for `config/ai_routing.yaml` enforcing Strict Dual-AI Policy."""

    model_config = ConfigDict(extra="forbid")

    default_mode: AIExecutionMode = "live"
    default_fallback_enabled: bool = True
    qa_independence_policy: Literal["warn_require_confirm", "strict_block"] = "warn_require_confirm"
    providers: dict[str, ProviderSettings]
    tasks: dict[str, AITaskConfig]
    image_generation: ImageGenerationConfig = Field(default_factory=ImageGenerationConfig)

    @model_validator(mode="before")
    @classmethod
    def reject_third_party_providers(cls, data: Any) -> Any:
        if isinstance(data, dict):
            providers = data.get("providers")
            if isinstance(providers, dict):
                invalid = [k for k in providers.keys() if k not in ALLOWED_AI_PROVIDERS]
                if invalid:
                    raise ValueError(
                        f"Forbidden AI provider(s) in providers section: {invalid}. "
                        f"Strict Dual-AI Policy allows ONLY {ALLOWED_AI_PROVIDERS}."
                    )
        return data

    @model_validator(mode="after")
    def verify_both_providers_present(self) -> "AIRoutingConfig":
        missing = [p for p in ALLOWED_AI_PROVIDERS if p not in self.providers]
        if missing:
            raise ValueError(
                f"Missing required Dual-AI provider configuration(s): {missing}."
            )
        return self


class AIUsageRecord(BaseModel):
    """Token and cost metadata returned by AI provider calls."""

    provider: AIProviderName
    model: str
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    estimated_usd: float = Field(default=0.0, ge=0.0)
    latency_ms: int = Field(default=0, ge=0)
    fallback_used: bool = False
