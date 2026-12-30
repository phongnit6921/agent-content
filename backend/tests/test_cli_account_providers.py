"""Unit & API tests for Antigravity (`agy` CLI) and ChatGPT (`codex` CLI) account integration."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Literal

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from src.api.deps import build_container
from src.api.server import create_app
from src.clients.ai_router import AIRouter
from src.clients.providers.codex_provider import CodexProvider
from src.clients.providers.gemini_provider import GeminiProvider
from src.core.exceptions import AIRetryableError, AIRouterError


class DemoOutput(BaseModel):
    title: str
    score: int = Field(ge=0, le=100)
    intent: Literal["informational", "commercial"]


def test_gemini_antigravity_structured_output_and_zero_usd(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "src.clients.providers.gemini_provider.find_agy_binary",
        lambda custom="": "/usr/bin/agy",
    )

    ndjson_stdout = "\n".join(
        [
            json.dumps({"event": "init", "conversation_id": "conv-1"}),
            json.dumps(
                {
                    "event": "result",
                    "result": {
                        "conversation_id": "conv-1",
                        "status": "SUCCESS",
                        "response": '{"title":"SEO Guide","score":92,"intent":"informational"}',
                        "structured_output": {
                            "title": "SEO Guide",
                            "score": 92,
                            "intent": "informational",
                        },
                        "usage": {"input_tokens": 1200, "output_tokens": 85},
                    },
                }
            ),
        ]
    )

    captured_stdin: list[str] = []

    def fake_run(binary, args, *, stdin_text=None, timeout_sec=300, cwd=None):
        captured_stdin.append(stdin_text or "")
        assert "--input-format" in args and "stream-json" in args
        assert "--json-schema" in args
        return subprocess.CompletedProcess(
            args=[binary, *args], returncode=0, stdout=ndjson_stdout, stderr=""
        )

    monkeypatch.setattr("src.clients.providers.gemini_provider.run_cli_subprocess", fake_run)

    prov = GeminiProvider(auth_mode="antigravity")
    parsed, usage = prov.call_structured(
        model="gemini-4-neon-high",
        system_prompt="You are an SEO strategist.",
        user_prompt="Analyze topic X.",
        response_model=DemoOutput,
    )
    assert parsed.title == "SEO Guide"
    assert parsed.score == 92
    assert parsed.intent == "informational"
    assert usage.provider == "gemini"
    assert usage.tokens_in == 1200
    assert usage.tokens_out == 85
    assert usage.estimated_usd == 0.0
    assert captured_stdin and '"event": "user"' in captured_stdin[0]


def test_gemini_antigravity_retryable_quota_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "src.clients.providers.gemini_provider.find_agy_binary",
        lambda custom="": "/usr/bin/agy",
    )
    err_stdout = json.dumps(
        {
            "event": "result",
            "result": {"status": "ERROR", "error": "429 quota exceeded"},
        }
    )
    monkeypatch.setattr(
        "src.clients.providers.gemini_provider.run_cli_subprocess",
        lambda *a, **kw: subprocess.CompletedProcess(
            args=["agy"], returncode=1, stdout=err_stdout, stderr=""
        ),
    )
    prov = GeminiProvider(auth_mode="antigravity")
    with pytest.raises(AIRetryableError):
        prov.call_structured(
            model="gemini-4-neon-high",
            system_prompt="S",
            user_prompt="U",
            response_model=DemoOutput,
        )


def test_codex_chatgpt_structured_output_and_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "src.clients.providers.codex_provider.find_codex_binary",
        lambda custom="": "/usr/bin/codex",
    )

    def fake_run(binary, args, *, stdin_text=None, timeout_sec=300, cwd=None):
        assert "exec" in args
        assert "--output-schema" in args
        out_idx = args.index("-o") + 1
        Path(args[out_idx]).write_text(
            json.dumps({"title": "Vespa Review", "score": 88, "intent": "commercial"}),
            encoding="utf-8",
        )
        jsonl_stdout = "\n".join(
            [
                json.dumps({"type": "thread.started", "thread_id": "t1"}),
                json.dumps(
                    {
                        "type": "turn.completed",
                        "usage": {"input_tokens": 2400, "output_tokens": 110},
                    }
                ),
            ]
        )
        return subprocess.CompletedProcess(
            args=[binary, *args], returncode=0, stdout=jsonl_stdout, stderr=""
        )

    monkeypatch.setattr("src.clients.providers.codex_provider.run_cli_subprocess", fake_run)

    prov = CodexProvider(auth_mode="chatgpt")
    parsed, usage = prov.call_structured(
        model="gpt-6.1-sol",
        system_prompt="You are an SEO editor.",
        user_prompt="Score Vespa article.",
        response_model=DemoOutput,
    )
    assert parsed.title == "Vespa Review"
    assert parsed.score == 88
    assert parsed.intent == "commercial"
    assert usage.provider == "codex"
    assert usage.tokens_in == 2400
    assert usage.tokens_out == 110
    assert usage.estimated_usd == 0.0


def test_codex_chatgpt_unsupported_model_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "src.clients.providers.codex_provider.find_codex_binary",
        lambda custom="": "/usr/bin/codex",
    )
    monkeypatch.setattr(
        "src.clients.providers.codex_provider.list_codex_account_models",
        lambda: ["gpt-6.1-sol", "gpt-6.2-sol"],
    )
    err_jsonl = json.dumps(
        {
            "type": "turn.failed",
            "error": {
                "message": "The 'gpt-5.4' model is not supported when using Codex with a ChatGPT account."
            },
        }
    )
    monkeypatch.setattr(
        "src.clients.providers.codex_provider.run_cli_subprocess",
        lambda *a, **kw: subprocess.CompletedProcess(
            args=["codex"], returncode=1, stdout=err_jsonl, stderr=""
        ),
    )
    prov = CodexProvider(auth_mode="chatgpt")
    with pytest.raises(AIRouterError, match="gpt-6.1-sol"):
        prov.call_structured(
            model="gpt-5.4",
            system_prompt="S",
            user_prompt="U",
            response_model=DemoOutput,
        )


@pytest.mark.parametrize("sdk_available", [True, False])
def test_codex_content_brief_schema_defines_tuple_items(
    monkeypatch: pytest.MonkeyPatch, sdk_available: bool,
) -> None:
    from openai.lib import _pydantic

    from src.clients.providers.cli_utils import build_strict_json_schema
    from src.models.brief import ContentBriefLLMResponse

    if not sdk_available:
        def unavailable(_model):
            raise ImportError("SDK schema helper unavailable")

        monkeypatch.setattr(_pydantic, "to_strict_json_schema", unavailable)

    schema = build_strict_json_schema(ContentBriefLLMResponse)
    word_range = schema["properties"]["target_word_count_range"]
    assert word_range["items"] == {"type": "integer"}
    assert word_range["minItems"] == word_range["maxItems"] == 2
    assert "prefixItems" not in word_range
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])


def test_codex_chatgpt_passes_normalized_content_brief_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.models.brief import ContentBriefLLMResponse

    monkeypatch.setattr(
        "src.clients.providers.codex_provider.find_codex_binary",
        lambda custom="": "/usr/bin/codex",
    )
    captured_schemas: list[dict] = []

    def fake_run(binary, args, *, stdin_text=None, timeout_sec=300, cwd=None):
        schema_path = Path(args[args.index("--output-schema") + 1])
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        captured_schemas.append(schema)
        word_range = schema["properties"]["target_word_count_range"]
        assert word_range["items"] == {"type": "integer"}
        assert "prefixItems" not in word_range
        out_path = Path(args[args.index("-o") + 1])
        out_path.write_text(
            ContentBriefLLMResponse(target_word_count_range=(1600, 2400)).model_dump_json(),
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(
            args=[binary, *args], returncode=0, stdout="", stderr=""
        )

    monkeypatch.setattr("src.clients.providers.codex_provider.run_cli_subprocess", fake_run)
    parsed, usage = CodexProvider(auth_mode="chatgpt").call_structured(
        model="gpt-6.1-sol",
        system_prompt="Build content brief.",
        user_prompt="Topic: osteoporosis",
        response_model=ContentBriefLLMResponse,
    )
    assert len(captured_schemas) == 1
    assert parsed.target_word_count_range == (1600, 2400)
    assert usage.provider == "codex"


def test_ai_router_account_mode_persistence_and_lexical_embedding_fallback(
    isolated_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, _db, service = isolated_env
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("CODEX_API_KEY", raising=False)
    settings.gemini_api_key = ""
    settings.codex_api_key = ""

    monkeypatch.setattr(
        "src.clients.ai_router.check_agy_account",
        lambda custom="", include_usage=False: {
            "cli_available": True,
            "cli_path": "/usr/bin/agy",
            "connected": True,
            "account_label": "user@example.com (Google OAuth)",
            "quota_summary": "Gemini (5h: 95%, weekly: 40%)",
            "detail": "ok",
        },
    )
    monkeypatch.setattr(
        "src.clients.ai_router.check_codex_account",
        lambda custom="": {
            "cli_available": True,
            "cli_path": "/usr/bin/codex",
            "connected": True,
            "account_label": "ChatGPT Account (Codex CLI)",
            "quota_summary": "Model mặc định: gpt-6.1-sol",
            "detail": "ok",
        },
    )

    router = AIRouter(settings=settings, project_service=service)
    status = router.update_provider_credentials(
        gemini_auth_mode="antigravity",
        codex_auth_mode="chatgpt",
    )
    assert status["gemini"]["auth_mode"] == "antigravity"
    assert status["gemini"]["configured"] is True
    assert status["gemini"]["source"] == "account"
    assert status["codex"]["auth_mode"] == "chatgpt"
    assert status["codex"]["configured"] is True
    assert status["codex"]["source"] == "account"

    # Re-instantiate fresh AIRouter from encrypted file -> auth modes persist
    router2 = AIRouter(settings=settings, project_service=service)
    assert isinstance(router2.providers["gemini"], GeminiProvider)
    assert isinstance(router2.providers["codex"], CodexProvider)
    assert router2.providers["gemini"].auth_mode == "antigravity"
    assert router2.providers["codex"].auth_mode == "chatgpt"

    # Embeddings degrade smoothly to deterministic lexical vectors when no API keys exist
    vecs = router2.embed_texts(["khám tổng quát tomec", "xe máy vespa sprint"])
    assert len(vecs) == 2
    assert len(vecs[0]) == 128


def test_api_switch_to_antigravity_and_chatgpt_accounts_syncs_models(
    isolated_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, db, _service = isolated_env
    db.dispose()

    monkeypatch.setattr(
        "src.clients.ai_router.check_agy_account",
        lambda custom="", include_usage=False: {
            "cli_available": True,
            "cli_path": "/usr/bin/agy",
            "connected": True,
            "account_label": "demo@gmail.com (Google OAuth)",
            "quota_summary": "Gemini (5h: 98%)",
            "detail": "Đã đăng nhập Antigravity: demo@gmail.com",
        },
    )
    monkeypatch.setattr(
        "src.clients.ai_router.check_codex_account",
        lambda custom="": {
            "cli_available": True,
            "cli_path": "/usr/bin/codex",
            "connected": True,
            "account_label": "ChatGPT Account (Codex CLI)",
            "quota_summary": "Model mặc định: gpt-6.1-sol",
            "detail": "Đã đăng nhập ChatGPT Account (Codex CLI)",
        },
    )
    monkeypatch.setattr(
        "src.api.routes.ai_config.list_agy_models",
        lambda custom="": ["gemini-4-neon-high", "gemini-4-hydrogen-medium"],
    )
    monkeypatch.setattr(
        "src.api.routes.ai_config.list_codex_account_models",
        lambda: ["gpt-6.1-sol", "gpt-6.2-sol", "gpt-6.3-astra"],
    )

    container = build_container(settings=settings)
    app = create_app(container=container)
    try:
        with TestClient(app) as client:
            r = client.put(
                "/api/ai-config/credentials",
                json={
                    "gemini_auth_mode": "antigravity",
                    "codex_auth_mode": "chatgpt",
                    "sync_recommended_models": True,
                },
            )
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["provider_status"]["gemini"]["auth_mode"] == "antigravity"
            assert body["provider_status"]["gemini"]["account_connected"] is True
            assert body["provider_status"]["codex"]["auth_mode"] == "chatgpt"
            assert body["provider_status"]["codex"]["account_connected"] is True
            assert body["providers"]["gemini"]["default_model"] == "gemini-4-neon-high"
            assert body["providers"]["codex"]["default_model"] == "gpt-6.1-sol"
            assert "gemini-4-neon-high" in body["available_models"]["gemini"]
            assert "gpt-6.1-sol" in body["available_models"]["codex"]
    finally:
        container.close()


def test_gemini_antigravity_auto_maps_legacy_api_models(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "src.clients.providers.gemini_provider.find_agy_binary",
        lambda custom="": "/usr/bin/agy",
    )
    monkeypatch.setattr(
        "src.clients.providers.gemini_provider.list_agy_models",
        lambda custom="": ["gemini-4-neon-high", "gemini-4-hydrogen-medium"],
    )

    ndjson_stdout = json.dumps(
        {
            "event": "result",
            "result": {
                "status": "SUCCESS",
                "structured_output": {
                    "title": "Mapped OK",
                    "score": 90,
                    "intent": "informational",
                },
                "usage": {"input_tokens": 500, "output_tokens": 40},
            },
        }
    )

    called_models: list[str] = []

    def fake_run(binary, args, *, stdin_text=None, timeout_sec=300, cwd=None):
        idx = args.index("--model") + 1
        called_models.append(args[idx])
        return subprocess.CompletedProcess(
            args=[binary, *args], returncode=0, stdout=ndjson_stdout, stderr=""
        )

    monkeypatch.setattr("src.clients.providers.gemini_provider.run_cli_subprocess", fake_run)

    prov = GeminiProvider(auth_mode="antigravity")
    parsed_fast, usage_fast = prov.call_structured(
        model="gemini-3.8-flash",
        system_prompt="Classify intent",
        user_prompt="Batch 1",
        response_model=DemoOutput,
    )
    assert parsed_fast.title == "Mapped OK"
    assert called_models[-1] == "gemini-4-hydrogen-medium"
    assert usage_fast.model == "gemini-4-hydrogen-medium"

    parsed_pro, usage_pro = prov.call_structured(
        model="gemini-3.1-pro-preview",
        system_prompt="Write brief",
        user_prompt="Topic 1",
        response_model=DemoOutput,
    )
    assert parsed_pro.title == "Mapped OK"
    assert called_models[-1] == "gemini-4-neon-high"
    assert usage_pro.model == "gemini-4-neon-high"


def test_gemini_antigravity_retries_once_on_invalid_model_selection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "src.clients.providers.gemini_provider.find_agy_binary",
        lambda custom="": "/usr/bin/agy",
    )
    monkeypatch.setattr(
        "src.clients.providers.gemini_provider.list_agy_models",
        lambda custom="": ["gemini-4-carbon-high"],
    )

    seen_models: list[str] = []

    def fake_run(binary, args, *, stdin_text=None, timeout_sec=300, cwd=None):
        idx = args.index("--model") + 1
        chosen = args[idx]
        seen_models.append(chosen)
        if chosen != "gemini-4-carbon-high":
            return subprocess.CompletedProcess(
                args=[binary, *args],
                returncode=1,
                stdout="",
                stderr=(
                    f'invalid model selection (--model "{chosen}" --effort ""): '
                    f"model {chosen} is not recognized as a known model or custom model in settings"
                ),
            )
        ok_stdout = json.dumps(
            {
                "event": "result",
                "result": {
                    "status": "SUCCESS",
                    "structured_output": {
                        "title": "Retried OK",
                        "score": 85,
                        "intent": "commercial",
                    },
                    "usage": {"input_tokens": 300, "output_tokens": 30},
                },
            }
        )
        return subprocess.CompletedProcess(
            args=[binary, *args], returncode=0, stdout=ok_stdout, stderr=""
        )

    monkeypatch.setattr("src.clients.providers.gemini_provider.run_cli_subprocess", fake_run)

    prov = GeminiProvider(auth_mode="antigravity")
    parsed, usage = prov.call_structured(
        model="gemini-4-neon-high",
        system_prompt="S",
        user_prompt="U",
        response_model=DemoOutput,
    )
    assert parsed.title == "Retried OK"
    assert seen_models == ["gemini-4-neon-high", "gemini-4-carbon-high"]
    assert usage.model == "gemini-4-carbon-high"


def test_api_auth_mode_switch_syncs_project_overrides(
    isolated_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.models.project import ProjectCreate

    settings, db, _service = isolated_env
    db.dispose()

    monkeypatch.setattr(
        "src.clients.ai_router.check_agy_account",
        lambda custom="", include_usage=False: {
            "cli_available": True,
            "cli_path": "/usr/bin/agy",
            "connected": True,
            "account_label": "demo@gmail.com (Google OAuth)",
            "quota_summary": "Gemini (5h: 98%)",
            "detail": "ok",
        },
    )
    monkeypatch.setattr(
        "src.clients.ai_router.check_codex_account",
        lambda custom="": {
            "cli_available": True,
            "cli_path": "/usr/bin/codex",
            "connected": True,
            "account_label": "ChatGPT Account (Codex CLI)",
            "quota_summary": "Model mặc định: gpt-6.1-sol",
            "detail": "ok",
        },
    )
    monkeypatch.setattr(
        "src.api.routes.ai_config.list_agy_models",
        lambda custom="": ["gemini-4-neon-high", "gemini-4-hydrogen-medium", "gemini-4-carbon-high"],
    )
    monkeypatch.setattr(
        "src.api.routes.ai_config.list_codex_account_models",
        lambda: ["gpt-6.1-sol", "gpt-6.2-sol", "gpt-6.3-astra"],
    )

    container = build_container(settings=settings)
    app = create_app(container=container)
    try:
        proj = container.project_service.create_project(
            ProjectCreate(slug="tomec-test", name="Tomec Test", domain="https://tomec.vn")
        )
        # Seed legacy API-key project overrides (like Tomec had)
        container.project_service.set_project_ai_override(
            proj.id, "stage4_intent_classifier", "gemini", "gemini-3.8-flash", 0.0
        )
        container.project_service.set_project_ai_override(
            proj.id, "stage9_section_writer", "gemini", "gemini-3.8-flash", 0.5
        )
        container.project_service.set_project_ai_override(
            proj.id, "stage20_qa_judge", "codex", "gpt-5.4", 0.0
        )
        container.project_service.set_project_ai_override(
            proj.id, "embeddings", "gemini", "gemini-embedding-001", None
        )

        with TestClient(app) as client:
            r = client.put(
                "/api/ai-config/credentials",
                json={
                    "gemini_auth_mode": "antigravity",
                    "codex_auth_mode": "chatgpt",
                    "sync_recommended_models": True,
                },
            )
            assert r.status_code == 200, r.text

            overrides = container.project_service.get_project_ai_overrides(proj.id)
            assert overrides["stage4_intent_classifier"]["model"] == "gemini-4-hydrogen-medium"
            assert overrides["stage9_section_writer"]["model"] == "gemini-4-neon-high"
            assert overrides["stage20_qa_judge"]["model"] == "gpt-6.1-sol"
            # Embeddings override must remain untouched
            assert overrides["embeddings"]["model"] == "gemini-embedding-001"

            # Switching back to api_key should also re-sync project overrides cleanly
            r2 = client.put(
                "/api/ai-config/credentials",
                json={
                    "gemini_auth_mode": "api_key",
                    "codex_auth_mode": "api_key",
                    "sync_recommended_models": True,
                },
            )
            assert r2.status_code == 200, r2.text

            overrides_back = container.project_service.get_project_ai_overrides(proj.id)
            assert overrides_back["stage4_intent_classifier"]["model"] == "gemini-3.8-flash"
            assert overrides_back["stage9_section_writer"]["model"] == "gemini-3.8-flash"
            assert overrides_back["stage20_qa_judge"]["model"] == "gpt-5.4"
            assert overrides_back["embeddings"]["model"] == "gemini-embedding-001"
    finally:
        container.close()


def _assert_gemini_compatible_schema(node: object, path: str = "$") -> None:
    if isinstance(node, list):
        for idx, item in enumerate(node):
            _assert_gemini_compatible_schema(item, f"{path}[{idx}]")
        return
    if not isinstance(node, dict):
        return
    assert "prefixItems" not in node, f"prefixItems unsupported by Gemini at {path}"
    assert "$defs" not in node, f"$defs should be inlined at {path}"
    assert "$ref" not in node, f"$ref should be inlined at {path}"
    assert "const" not in node, f"const should be converted to enum at {path}"
    if node.get("type") == "array":
        assert isinstance(node.get("items"), dict), f"array missing items dict at {path}"
    for key, val in node.items():
        _assert_gemini_compatible_schema(val, f"{path}.{key}")


def test_build_antigravity_json_schema_normalizes_all_llm_models() -> None:
    from src.clients.providers.cli_utils import build_antigravity_json_schema
    from src.models.article import (
        EditorialPolishLLMResponse,
        FAQConclusionLLMResponse,
        IntroDraftLLMResponse,
        LinkInjectionLLMResponse,
        MediaPlanLLMResponse,
        MetaSchemaLLMResponse,
        SectionDraftLLMResponse,
    )
    from src.models.brief import ContentBriefLLMResponse
    from src.models.keywords import IntentClassificationBatch
    from src.models.monitoring import ExecutiveSummaryLLMResponse
    from src.models.orchestrator import QAJudgeLLMResponse
    from src.models.topical_map import TopicalMapLLMResponse

    all_llm_models = [
        TopicalMapLLMResponse,
        IntentClassificationBatch,
        ContentBriefLLMResponse,
        IntroDraftLLMResponse,
        SectionDraftLLMResponse,
        FAQConclusionLLMResponse,
        EditorialPolishLLMResponse,
        LinkInjectionLLMResponse,
        MediaPlanLLMResponse,
        MetaSchemaLLMResponse,
        ExecutiveSummaryLLMResponse,
        QAJudgeLLMResponse,
    ]
    for model_cls in all_llm_models:
        schema = build_antigravity_json_schema(model_cls)
        _assert_gemini_compatible_schema(schema, model_cls.__name__)

    brief_schema = build_antigravity_json_schema(ContentBriefLLMResponse)
    twcr = brief_schema["properties"]["target_word_count_range"]
    assert twcr["type"] == "array"
    assert twcr["items"] == {"type": "integer"}
    assert twcr["minItems"] == 2
    assert twcr["maxItems"] == 2
    assert "prefixItems" not in twcr

    heading_items = brief_schema["properties"]["heading_outline"]["items"]
    assert heading_items["type"] == "object"
    assert "text" in heading_items["properties"]


def test_gemini_antigravity_passes_normalized_schema_for_content_brief(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.models.brief import ContentBriefLLMResponse

    monkeypatch.setattr(
        "src.clients.providers.gemini_provider.find_agy_binary",
        lambda custom="": "/usr/bin/agy",
    )

    captured_schemas: list[dict] = []

    def fake_run(binary, args, *, stdin_text=None, timeout_sec=300, cwd=None):
        schema_idx = args.index("--json-schema") + 1
        captured_schemas.append(json.loads(Path(args[schema_idx]).read_text(encoding="utf-8")))
        ok_stdout = json.dumps(
            {
                "event": "result",
                "result": {
                    "status": "SUCCESS",
                    "structured_output": {
                        "recommended_title_options": ["Nội soi đại tràng không đau giá bao nhiêu?"],
                        "recommended_meta_description": "Bảng giá nội soi đại tràng không đau mới nhất.",
                        "target_word_count_range": [1600, 2400],
                        "heading_outline": [
                            {"level": "H2", "text": "Chi phí nội soi đại tràng không đau", "key_points": ["Giá"]}
                        ],
                        "required_entities": ["nội soi đại tràng không đau"],
                        "paa_questions_to_answer": ["Nội soi đại tràng không đau bao nhiêu tiền?"],
                        "ai_overview_insights": None,
                        "information_gain_angles": ["So sánh chi phí có và không gây mê"],
                        "kb_references": [],
                        "schema_markup_types": ["Article", "FAQPage"],
                    },
                    "usage": {"input_tokens": 900, "output_tokens": 220},
                },
            }
        )
        return subprocess.CompletedProcess(
            args=[binary, *args], returncode=0, stdout=ok_stdout, stderr=""
        )

    monkeypatch.setattr("src.clients.providers.gemini_provider.run_cli_subprocess", fake_run)

    prov = GeminiProvider(auth_mode="antigravity")
    parsed, usage = prov.call_structured(
        model="gemini-4-neon-medium",
        system_prompt="Build content brief.",
        user_prompt="Topic: noi soi dai trang khong dau gia bao nhieu",
        response_model=ContentBriefLLMResponse,
    )
    assert len(captured_schemas) == 1
    _assert_gemini_compatible_schema(captured_schemas[0], "ContentBriefLLMResponse")
    assert captured_schemas[0]["properties"]["target_word_count_range"]["items"] == {
        "type": "integer"
    }
    assert parsed.target_word_count_range == (1600, 2400)
    assert parsed.ai_overview_insights is None
    assert usage.model == "gemini-4-neon-medium"


def test_embedding_429_does_not_cooldown_antigravity_structured_calls(
    isolated_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression: Gemini API-key embedding 429 must never block Antigravity CLI calls."""
    from src.core.exceptions import AIRetryableError, AIRouterError
    from src.models.ai import AIUsageRecord

    settings, _db, service = isolated_env
    settings.gemini_auth_mode = "antigravity"
    settings.codex_auth_mode = "chatgpt"
    settings.gemini_api_key = "fake-free-tier-key"
    settings.codex_api_key = "fake-invalid-openai-key"

    router = AIRouter(settings=settings, project_service=service)
    gemini_prov = router.providers["gemini"]
    codex_prov = router.providers["codex"]
    assert isinstance(gemini_prov, GeminiProvider)
    assert isinstance(codex_prov, CodexProvider)

    def fail_gemini_embed(*, model: str, texts: list[str]):
        raise AIRetryableError(
            "Gemini embedding transient error: 429 RESOURCE_EXHAUSTED. "
            "Quota exceeded for metric: embed_content_free_tier_requests, limit: 100"
        )

    def fail_codex_embed(*, model: str, texts: list[str]):
        raise AIRouterError("Codex embedding error: Error code: 401 - invalid_api_key")

    structured_calls: list[str] = []

    def ok_antigravity_structured(
        *, model: str, system_prompt: str, user_prompt: str, response_model, temperature=None
    ):
        structured_calls.append(model)
        return (
            response_model(title="OK via Antigravity", score=95, intent="informational"),
            AIUsageRecord(
                provider="gemini",
                model=model,
                tokens_in=500,
                tokens_out=60,
                estimated_usd=0.0,
                latency_ms=120,
            ),
        )

    def fail_codex_structured(**_kwargs):
        raise AssertionError("Codex fallback must not be called when Antigravity is healthy!")

    monkeypatch.setattr(gemini_prov, "embed_texts", fail_gemini_embed)
    monkeypatch.setattr(codex_prov, "embed_texts", fail_codex_embed)
    monkeypatch.setattr(gemini_prov, "call_structured", ok_antigravity_structured)
    monkeypatch.setattr(codex_prov, "call_structured", fail_codex_structured)

    # 1. Embeddings hit 429 on Gemini API Key -> falls back smoothly to local_lexical
    vecs, emb_meta = router.embed_texts_with_meta(["chunk 1", "chunk 2"])
    assert len(vecs) == 2
    assert emb_meta["mode"] == "lexical_fallback"

    # 2. Only the embeddings channel is in cooldown; Antigravity structured channel is NOT!
    emb_cd, emb_rem = router.is_provider_in_cooldown("gemini", operation="embeddings")
    llm_cd, llm_rem = router.is_provider_in_cooldown("gemini", operation="structured")
    assert emb_cd is True and emb_rem > 0
    assert llm_cd is False and llm_rem == 0.0

    # 3. Subsequent structured LLM call on Gemini (Antigravity) succeeds immediately
    parsed, usage = router.call_structured_with_usage(
        task_name="stage7_content_brief",
        system_prompt="System",
        user_prompt="User",
        response_model=DemoOutput,
    )
    assert parsed.title == "OK via Antigravity"
    assert usage.fallback_used is False
    assert len(structured_calls) == 1


def test_embedding_disk_cache_persists_partial_batches_and_avoids_reembedding(
    isolated_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cached chunks are reused across runs, and partial batch progress survives 429."""
    from src.core.exceptions import AIRetryableError, AIRouterError
    from src.models.ai import AIUsageRecord

    settings, _db, service = isolated_env
    settings.gemini_auth_mode = "antigravity"
    settings.codex_auth_mode = "chatgpt"
    settings.gemini_api_key = "fake-free-tier-key"
    settings.codex_api_key = ""

    router = AIRouter(settings=settings, project_service=service)
    router.embedding_batch_size = 2
    router.quota_cooldown_seconds = 60.0

    gemini_prov = router.providers["gemini"]
    codex_prov = router.providers["codex"]
    assert isinstance(gemini_prov, GeminiProvider)
    assert isinstance(codex_prov, CodexProvider)

    api_batches: list[list[str]] = []
    should_fail_second_batch = True

    def fake_gemini_embed(*, model: str, texts: list[str]):
        api_batches.append(list(texts))
        if should_fail_second_batch and len(api_batches) == 2:
            raise AIRetryableError("429 RESOURCE_EXHAUSTED: limit 100")
        vecs = [[float(len(t)), 1.0] for t in texts]
        return vecs, AIUsageRecord(
            provider="gemini", model=model, tokens_in=len(texts) * 10, latency_ms=20
        )

    def fail_codex_embed(*, model: str, texts: list[str]):
        raise AIRouterError("No codex key")

    monkeypatch.setattr(gemini_prov, "embed_texts", fake_gemini_embed)
    monkeypatch.setattr(codex_prov, "embed_texts", fail_codex_embed)

    # Run 1: 3 texts with batch_size=2 -> batch 1 (2 texts) succeeds & caches; batch 2 hits 429
    vecs1, meta1 = router.embed_texts_with_meta(["kb-1", "kb-2", "kb-3"])
    assert len(vecs1) == 3
    assert meta1["mode"] == "lexical_fallback"
    assert api_batches == [["kb-1", "kb-2"], ["kb-3"]]

    # While embedding cooldown is active, another embed call skips hitting Gemini API again
    vecs_cd, meta_cd = router.embed_texts_with_meta(["kb-1", "kb-2", "kb-3"])
    assert len(vecs_cd) == 3
    assert meta_cd["mode"] == "lexical_fallback"
    assert len(api_batches) == 2  # No extra API call during cooldown

    # Simulate cooldown expiry -> Run 2 only embeds the 1 remaining uncached text ("kb-3")
    should_fail_second_batch = False
    router._provider_cooldown_until.clear()
    vecs2, meta2 = router.embed_texts_with_meta(["kb-1", "kb-2", "kb-3"])
    assert meta2["mode"] == "semantic"
    assert meta2["degraded"] is False
    assert api_batches[-1] == ["kb-3"]
    assert vecs2 == [[4.0, 1.0], [4.0, 1.0], [4.0, 1.0]]

    # Run 3: All 3 KB texts + 1 new query -> only the new query hits the API!
    vecs3, meta3 = router.embed_texts_with_meta(["new-query", "kb-1", "kb-2", "kb-3"])
    assert meta3["mode"] == "semantic"
    assert api_batches[-1] == ["new-query"]
    assert vecs3[0] == [9.0, 1.0]

    # Run 4: All texts cached -> zero API calls!
    prev_call_count = len(api_batches)
    vecs4, meta4 = router.embed_texts_with_meta(["new-query", "kb-1", "kb-2"])
    assert meta4["mode"] == "semantic"
    assert meta4["cached"] is True
    assert len(api_batches) == prev_call_count
    assert len(vecs4) == 3


