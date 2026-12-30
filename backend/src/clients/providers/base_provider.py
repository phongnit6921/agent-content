"""Abstract base class and token/cost helpers for Dual-AI providers (`gemini` & `codex`)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel

from src.models.ai import AIUsageRecord
from src.models.common import AIExecutionMode, AIProviderName, HealthCheckResult

T = TypeVar("T", bound=BaseModel)

# Approximate pricing USD per 1M tokens (input, output)
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    # Google Gemini
    "gemini-4-neon": (2.50, 15.00),
    "gemini-4-carbon": (1.50, 10.00),
    "gemini-4-hydrogen": (0.60, 3.00),
    "gemini-4-argon": (0.30, 1.50),
    "gemini-4-helium": (0.20, 1.00),
    "gemini-3.8-flash": (0.20, 0.80),
    "gemini-3.7-flash": (0.20, 0.80),
    "gemini-3.6-flash": (0.20, 0.80),
    "gemini-3.5-flash": (0.15, 0.60),
    "gemini-3.5-flash-lite": (0.08, 0.30),
    "gemini-3.1-pro-preview": (1.25, 10.00),
    "gemini-3.1-flash-lite": (0.08, 0.30),
    "gemini-3-flash-preview": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-embedding-001": (0.02, 0.0),
    "gemini-embedding-2": (0.02, 0.0),
    "text-embedding-004": (0.02, 0.0),
    # OpenAI / Codex
    "gpt-6.3-astra": (3.00, 15.00),
    "gpt-6.2-astra": (2.50, 12.00),
    "gpt-6.2-sol": (1.50, 8.00),
    "gpt-6.1-sol": (1.50, 8.00),
    "gpt-6-astra": (2.50, 12.00),
    "gpt-6-luna": (1.00, 5.00),
    "gpt-6-sol": (1.50, 8.00),
    "gpt-5.5": (2.50, 12.00),
    "gpt-5.5-pro": (5.00, 25.00),
    "gpt-5.4": (2.00, 10.00),
    "gpt-5.4-mini": (0.40, 1.60),
    "gpt-5.4-nano": (0.10, 0.40),
    "gpt-5.4-pro": (4.00, 20.00),
    "gpt-5.3-codex": (2.50, 10.00),
    "gpt-5.2": (2.00, 10.00),
    "gpt-5.1": (1.75, 8.00),
    "gpt-5-codex": (2.50, 10.00),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "text-embedding-3-small": (0.02, 0.0),
    "text-embedding-3-large": (0.13, 0.0),
}

# Approximate per-image USD cost for live image generation models
IMAGE_PRICING_PER_ASSET: dict[str, float] = {
    "antigravity-nano-banana": 0.0,
    "gemini-nano-banana-3": 0.06,
    "gemini-nano-banana-2.1": 0.039,
    "gemini-3.1-flash-image": 0.039,
    "gemini-3.1-flash-lite-image": 0.02,
    "gemini-3-pro-image": 0.08,
    "gemini-2.5-flash-image": 0.039,
    "imagen-4.0-generate-001": 0.04,
    "imagen-3.0-generate-002": 0.04,
    "gpt-image-2.6-sunburst": 0.06,
    "gpt-image-2.6-flare": 0.035,
    "gpt-image-1": 0.042,
    "gpt-image-1.5": 0.05,
    "gpt-image-1-mini": 0.015,
    "dall-e-3": 0.08,
}

_TIER_SUFFIXES: tuple[str, ...] = (
    "-xhigh",
    "-high",
    "-medium",
    "-low",
    "-preview",
    "-latest",
)


def resolve_model_pricing(model: str) -> tuple[tuple[float, float], bool]:
    """Resolve `(in_rate, out_rate)` per 1M tokens and whether an exact/family match was found."""
    clean = (model or "").strip().lower().removeprefix("models/")
    if clean in MODEL_PRICING_PER_1M:
        return MODEL_PRICING_PER_1M[clean], True

    # Strip reasoning/effort suffixes such as `-high`, `-medium`, `-low`, `-preview`
    candidate = clean
    for _ in range(2):
        changed = False
        for suf in _TIER_SUFFIXES:
            if candidate.endswith(suf):
                candidate = candidate[: -len(suf)]
                changed = True
                break
        if candidate in MODEL_PRICING_PER_1M:
            return MODEL_PRICING_PER_1M[candidate], True
        if not changed:
            break

    # Longest-prefix family fallback before generic default
    prefix_matches = [
        (k, rates)
        for k, rates in MODEL_PRICING_PER_1M.items()
        if clean.startswith(k + "-")
    ]
    if prefix_matches:
        prefix_matches.sort(key=lambda item: len(item[0]), reverse=True)
        return prefix_matches[0][1], True

    return (1.0, 4.0), False


def estimate_image_usd(model: str, *, is_cli_subscription: bool = False) -> float:
    """Estimate USD cost for a single generated image asset."""
    if is_cli_subscription:
        return 0.0
    clean = (model or "").strip().lower().removeprefix("models/")
    if clean in IMAGE_PRICING_PER_ASSET:
        return IMAGE_PRICING_PER_ASSET[clean]
    for suf in _TIER_SUFFIXES:
        if clean.endswith(suf) and clean[: -len(suf)] in IMAGE_PRICING_PER_ASSET:
            return IMAGE_PRICING_PER_ASSET[clean[: -len(suf)]]
    return 0.04


def estimate_tokens(text: str) -> int:
    """Rough deterministic token estimator (~4 chars/token)."""
    if not text:
        return 0
    return max(1, len(text) // 4)


def estimate_usd(model: str, tokens_in: int, tokens_out: int) -> float:
    """Estimate USD cost for a live AI provider call (supports model effort/tier suffixes)."""
    (in_rate, out_rate), _matched = resolve_model_pricing(model)
    cost = (tokens_in / 1_000_000.0) * in_rate + (tokens_out / 1_000_000.0) * out_rate
    return round(cost, 6)


class BaseAIProvider(ABC):
    """Unified interface implemented exclusively by GeminiProvider and CodexProvider."""

    provider_name: AIProviderName

    def __init__(self, mode: AIExecutionMode = "live") -> None:
        self.mode: AIExecutionMode = mode

    @abstractmethod
    def call_structured(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        temperature: float | None = None,
    ) -> tuple[T, AIUsageRecord]:
        """Call the LLM and return a validated Pydantic model alongside token/cost usage."""

    @abstractmethod
    def embed_texts(
        self, model: str, texts: list[str]
    ) -> tuple[list[list[float]], AIUsageRecord]:
        """Generate vector embeddings for a list of strings."""

    @abstractmethod
    def health_check(self, model: str) -> HealthCheckResult:
        """Check connectivity / credential readiness for this AI provider."""

    def list_models(self) -> dict[str, list[str]]:
        """Discover available chat, embedding, and image models from this provider API."""
        return {"chat": [], "embedding": [], "image": []}
