"""Tests for Strict Dual-AI Policy (Gemini & Codex only), Live Enforcement, Overrides & Budget Guardrail."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import pytest
import yaml
from pydantic import BaseModel, Field, ValidationError

from src.clients.ai_router import AIRouter, load_ai_routing_config
from src.core.exceptions import (
    AIRouterError,
    BudgetExceededError,
    InvalidAIProviderError,
)
from src.models.ai import AIRoutingConfig, AIUsageRecord


class SampleClusterSchema(BaseModel):
    cluster_title: str
    search_intent: Literal["informational", "commercial", "transactional"]
    priority_score: int = Field(ge=1, le=100)
    sub_keywords: list[str]


def test_load_default_ai_routing_has_all_11_tasks_and_live_mode(isolated_env) -> None:
    settings, _db, _service = isolated_env
    cfg = load_ai_routing_config(settings.ai_routing_path)
    assert cfg.default_mode == "live"
    assert set(cfg.providers.keys()) == {"gemini", "codex"}
    assert len(cfg.tasks) == 11
    assert cfg.tasks["stage2_topical_map"].provider == "gemini"
    assert cfg.tasks["stage20_qa_judge"].provider == "codex"
    assert cfg.tasks["embeddings"].provider == "gemini"


@pytest.mark.parametrize("bad_provider", ["anthropic", "claude", "ollama", "cohere", "mistral"])
def test_strict_dual_ai_policy_rejects_third_party_provider(
    isolated_env, bad_provider: str, tmp_path: Path
) -> None:
    settings, _db, _service = isolated_env
    raw = yaml.safe_load(settings.ai_routing_path.read_text(encoding="utf-8"))

    bad_tasks_cfg = dict(raw)
    bad_tasks_cfg["tasks"] = dict(raw["tasks"])
    bad_tasks_cfg["tasks"]["stage9_section_writer"] = {
        "provider": bad_provider,
        "model": "some-model",
        "temperature": 0.3,
    }
    with pytest.raises(ValidationError):
        AIRoutingConfig.model_validate(bad_tasks_cfg)

    bad_providers_cfg = dict(raw)
    bad_providers_cfg["providers"] = dict(raw["providers"])
    bad_providers_cfg["providers"][bad_provider] = {
        "api_key_env": "BAD_KEY",
        "default_model": "bad",
        "fast_model": "bad-fast",
        "embedding_model": "bad-emb",
    }
    bad_file = tmp_path / f"bad_{bad_provider}.yaml"
    bad_file.write_text(yaml.safe_dump(bad_providers_cfg), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_ai_routing_config(bad_file)


def test_live_providers_fail_explicitly_without_api_keys(
    isolated_env, two_projects, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, _db, service = isolated_env
    site_a, _ = two_projects
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("CODEX_API_KEY", raising=False)
    settings.gemini_api_key = ""
    settings.codex_api_key = ""

    router = AIRouter(settings=settings, project_service=service)
    assert router.mode == "live"

    checks = router.health_check()
    assert len(checks) == 2
    assert all(c.mode == "live" and c.status == "ERROR" for c in checks)

    with pytest.raises(AIRouterError):
        router.call_structured(
            task_name="stage2_topical_map",
            system_prompt="System",
            user_prompt="User",
            response_model=SampleClusterSchema,
            project_id=site_a.id,
        )


def test_project_ai_override_isolation_and_budget_guardrail(
    isolated_env, two_projects
) -> None:
    settings, _db, service = isolated_env
    site_a, site_b = two_projects
    router = AIRouter(settings=settings, project_service=service)

    router.update_task_config(
        task_name="stage9_section_writer",
        provider="codex",
        model="gpt-5-codex",
        project_slug_or_id=site_a.slug,
    )
    assert router.resolve_task("stage9_section_writer", project_id=site_a.id).provider == "codex"
    assert router.resolve_task("stage9_section_writer", project_id=site_b.id).provider == "gemini"

    with pytest.raises(InvalidAIProviderError):
        router.update_task_config(
            task_name="stage9_section_writer",
            provider="anthropic",
            model="claude-3-7",
        )

    service.record_cost_log(
        project_id=site_a.id,
        task_name="stage9_section_writer",
        usage=AIUsageRecord(
            provider="codex",
            model="gpt-5-codex",
            tokens_in=100_000,
            tokens_out=50_000,
            estimated_usd=5.50,
        ),
    )
    with pytest.raises(BudgetExceededError):
        router.call_structured(
            task_name="stage2_topical_map",
            system_prompt="S",
            user_prompt="U",
            response_model=SampleClusterSchema,
            project_id=site_a.id,
        )
