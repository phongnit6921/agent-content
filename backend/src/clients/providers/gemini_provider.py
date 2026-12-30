"""Google Gemini live provider adapter (`google-genai` SDK + Google Antigravity `agy` CLI)."""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Literal, TypeVar

from pydantic import BaseModel

from src.clients.providers.base_provider import (
    BaseAIProvider,
    estimate_tokens,
    estimate_usd,
)
from src.clients.providers.cli_utils import (
    ANTIGRAVITY_ACCOUNT_MODELS,
    build_antigravity_json_schema,
    check_agy_account,
    extract_json_object_text,
    find_agy_binary,
    list_agy_models,
    run_cli_subprocess,
)
from src.core.exceptions import AIRetryableError, AIRouterError
from src.models.ai import AIUsageRecord
from src.models.common import AIExecutionMode, AIProviderName, HealthCheckResult

T = TypeVar("T", bound=BaseModel)
GeminiAuthMode = Literal["api_key", "antigravity"]

logger = logging.getLogger(__name__)
_UNCONFIGURED_KEYS = {"", "your_gemini_api_key", "changeme"}
_ANTIGRAVITY_INVALID_MODEL_MARKERS = (
    "invalid model selection",
    "is not recognized as a known model",
)


class GeminiProvider(BaseAIProvider):
    """Live adapter for Google Gemini (AI Studio API Key or Antigravity Account CLI)."""

    provider_name: AIProviderName = "gemini"

    def __init__(
        self,
        api_key: str = "",
        mode: AIExecutionMode = "live",
        auth_mode: GeminiAuthMode = "api_key",
        cli_path: str = "",
    ) -> None:
        super().__init__(mode=mode)
        self.api_key = api_key.strip()
        self.auth_mode: GeminiAuthMode = auth_mode
        self.cli_path: str = cli_path.strip()
        self._agy_models_cache: list[str] | None = None

    def _has_usable_api_key(self) -> bool:
        return self.api_key.strip().lower() not in _UNCONFIGURED_KEYS

    def _require_live_client(self):
        if not self._has_usable_api_key():
            raise AIRouterError("GEMINI_API_KEY is missing or unconfigured in environment.")
        from google import genai  # Official Google GenAI SDK

        return genai.Client(api_key=self.api_key)

    @staticmethod
    def _is_retryable_exception(exc: Exception) -> bool:
        text = f"{type(exc).__name__}: {exc}".lower()
        retry_markers = (
            "429",
            "rate limit",
            "resource_exhausted",
            "quota",
            "timeout",
            "503",
            "500",
            "502",
            "504",
            "unavailable",
        )
        return any(m in text for m in retry_markers)

    @staticmethod
    def _is_invalid_antigravity_model_error(err_msg: str) -> bool:
        lower = (err_msg or "").lower()
        return any(marker in lower for marker in _ANTIGRAVITY_INVALID_MODEL_MARKERS)

    def _get_antigravity_models(self, *, refresh: bool = False) -> list[str]:
        if refresh or self._agy_models_cache is None:
            try:
                live = list_agy_models(self.cli_path)
                if live:
                    self._agy_models_cache = live
            except Exception:
                if refresh:
                    self._agy_models_cache = None
        return list(self._agy_models_cache or ANTIGRAVITY_ACCOUNT_MODELS)

    @staticmethod
    def _pick_antigravity_fallback(requested_model: str, available: list[str]) -> str:
        raw = (requested_model or "").strip()
        avail = available or list(ANTIGRAVITY_ACCOUNT_MODELS)
        if raw:
            for suffix in ("-high", "-medium"):
                candidate = f"{raw}{suffix}"
                if candidate in avail:
                    return candidate

        lower = raw.lower()
        if any(tok in lower for tok in ("flash", "lite", "hydrogen")):
            for candidate in (
                "gemini-4-hydrogen-medium",
                "gemini-4-hydrogen-low",
                "gemini-4-hydrogen-high",
                "gemini-4-carbon-medium",
            ):
                if candidate in avail:
                    return candidate

        for candidate in (
            "gemini-4-neon-high",
            "gemini-4-neon-medium",
            "gemini-4-carbon-high",
        ):
            if candidate in avail:
                return candidate
        return avail[0]

    def _resolve_antigravity_model(self, model: str) -> str:
        """Ensure the requested model is valid for Antigravity CLI, auto-mapping legacy API slugs."""
        raw = (model or "").strip()
        if not raw or raw.lower() == "default":
            return ""
        if raw in ANTIGRAVITY_ACCOUNT_MODELS and (
            self._agy_models_cache is None or raw in self._agy_models_cache
        ):
            return raw

        avail = self._get_antigravity_models()
        if raw in avail:
            return raw

        mapped = self._pick_antigravity_fallback(raw, avail)
        logger.warning(
            "Model '%s' không tương thích với Antigravity CLI; tự động chuyển sang '%s'.",
            raw,
            mapped,
        )
        return mapped

    def _call_structured_via_antigravity(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        enable_search: bool = False,
    ) -> tuple[T, AIUsageRecord]:
        started = time.perf_counter()
        binary = find_agy_binary(self.cli_path)
        if not binary:
            raise AIRouterError(
                "Không tìm thấy Antigravity CLI (`agy`). Hãy cài Antigravity CLI hoặc chuyển sang API Key."
            )

        effective_model = self._resolve_antigravity_model(model)

        tool_guard = (
            "IMPORTANT: Do NOT read, create, or modify any local files, and do NOT run shell commands. "
            "You MAY use web search/browsing if available to verify real sources and SERP top results. "
            "Never invent URLs. "
            "Respond ONLY with valid JSON conforming strictly to the enforced JSON schema."
            if enable_search
            else (
                "IMPORTANT: Do NOT call any tools, do NOT read or modify any files, and do NOT run commands. "
                "Respond ONLY with valid JSON conforming strictly to the enforced JSON schema."
            )
        )
        combined_prompt = (
            f"<SYSTEM_INSTRUCTIONS>\n{system_prompt.strip()}\n</SYSTEM_INSTRUCTIONS>\n\n"
            f"<USER_REQUEST>\n{user_prompt.strip()}\n</USER_REQUEST>\n\n"
            f"{tool_guard}"
        )
        ndjson_input = (
            json.dumps(
                {"event": "user", "message": {"content": combined_prompt}},
                ensure_ascii=False,
            )
            + "\n"
        )

        agy_schema = build_antigravity_json_schema(response_model)

        def _invoke_agy(target_model: str) -> tuple[subprocess.CompletedProcess[str], dict | None]:
            with tempfile.TemporaryDirectory(prefix="seo_agy_", ignore_cleanup_errors=True) as tmp_dir:
                schema_path = Path(tmp_dir) / "schema.json"
                schema_path.write_text(
                    json.dumps(agy_schema, ensure_ascii=False),
                    encoding="utf-8",
                )
                args = [
                    "--json-schema",
                    str(schema_path),
                    "--input-format",
                    "stream-json",
                    "--output-format",
                    "stream-json",
                    "--disable-slash-commands",
                    "--print-timeout",
                    "300s",
                ]
                if target_model and target_model.strip() and target_model.strip().lower() != "default":
                    args = ["--model", target_model.strip(), *args]

                try:
                    proc_res = run_cli_subprocess(
                        binary,
                        args,
                        stdin_text=ndjson_input,
                        timeout_sec=320,
                        cwd=tmp_dir,
                    )
                except subprocess.TimeoutExpired as exc:
                    raise AIRetryableError(f"Antigravity CLI timed out: {exc}") from exc
                except Exception as exc:
                    raise AIRouterError(f"Antigravity CLI invocation error: {exc}") from exc

            payload: dict | None = None
            for raw_line in proc_res.stdout.splitlines():
                line = raw_line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    evt = json.loads(line)
                except Exception:
                    continue
                if isinstance(evt, dict) and evt.get("event") == "result" and isinstance(
                    evt.get("result"), dict
                ):
                    payload = evt["result"]
            return proc_res, payload

        proc, result_payload = _invoke_agy(effective_model)

        # If Antigravity CLI still rejects the model (e.g., stale account catalog),
        # refresh live models once and retry with a guaranteed compatible model.
        initial_err = ""
        if result_payload is None:
            initial_err = (proc.stderr or proc.stdout or f"Exit code {proc.returncode}").strip()
        elif str(result_payload.get("status", "")).upper() != "SUCCESS":
            initial_err = str(
                result_payload.get("error")
                or proc.stderr
                or f"Antigravity status={result_payload.get('status', '')}"
            ).strip()

        if initial_err and self._is_invalid_antigravity_model_error(initial_err):
            live_models = self._get_antigravity_models(refresh=True)
            retry_model = self._pick_antigravity_fallback(model, live_models)
            if retry_model and retry_model != effective_model:
                logger.warning(
                    "Antigravity CLI từ chối model '%s'; thử lại với model khả dụng '%s'.",
                    effective_model or model,
                    retry_model,
                )
                effective_model = retry_model
                proc, result_payload = _invoke_agy(effective_model)

        if result_payload is None:
            err_msg = (proc.stderr or proc.stdout or f"Exit code {proc.returncode}").strip()
            if self._is_invalid_antigravity_model_error(err_msg):
                sample = ", ".join(self._get_antigravity_models()[:5])
                raise AIRouterError(
                    f"Model '{effective_model or model}' không được hỗ trợ trên tài khoản Antigravity CLI "
                    f"(khả dụng: {sample}). Chi tiết: {err_msg[:300]}"
                )
            if self._is_retryable_exception(RuntimeError(err_msg)):
                raise AIRetryableError(f"Antigravity transient error: {err_msg[:500]}")
            raise AIRouterError(f"Antigravity CLI error: {err_msg[:500]}")

        status_val = str(result_payload.get("status", "")).upper()
        if status_val != "SUCCESS":
            err_msg = str(
                result_payload.get("error") or proc.stderr or f"Antigravity status={status_val}"
            ).strip()
            if self._is_invalid_antigravity_model_error(err_msg):
                sample = ", ".join(self._get_antigravity_models()[:5])
                raise AIRouterError(
                    f"Model '{effective_model or model}' không được hỗ trợ trên tài khoản Antigravity CLI "
                    f"(khả dụng: {sample}). Chi tiết: {err_msg[:300]}"
                )
            if self._is_retryable_exception(RuntimeError(err_msg)):
                raise AIRetryableError(f"Antigravity transient error: {err_msg[:500]}")
            raise AIRouterError(f"Antigravity CLI error: {err_msg[:500]}")

        structured = result_payload.get("structured_output")
        try:
            if structured is not None:
                parsed = response_model.model_validate(structured)
            else:
                raw_resp = str(result_payload.get("response") or "")
                parsed = response_model.model_validate_json(
                    extract_json_object_text(raw_resp)
                )
        except Exception as exc:
            raise AIRouterError(
                f"Antigravity structured output failed schema validation: {exc}"
            ) from exc

        usage_raw = result_payload.get("usage") or {}
        tokens_in = int(
            usage_raw.get("input_tokens")
            or (estimate_tokens(system_prompt) + estimate_tokens(user_prompt))
        )
        tokens_out = int(
            usage_raw.get("output_tokens") or estimate_tokens(parsed.model_dump_json())
        )
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        usage = AIUsageRecord(
            provider=self.provider_name,
            model=effective_model or model or "default",
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            estimated_usd=0.0,  # Covered by Antigravity account subscription/quota
            latency_ms=latency_ms,
            fallback_used=False,
        )
        return parsed, usage

    def call_structured(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        temperature: float | None = None,
        enable_search: bool = False,
    ) -> tuple[T, AIUsageRecord]:
        if self.auth_mode == "antigravity":
            return self._call_structured_via_antigravity(
                model=model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=response_model,
                enable_search=enable_search,
            )

        started = time.perf_counter()
        client = self._require_live_client()
        from google.genai import types

        config_kwargs: dict[str, object] = {
            "system_instruction": system_prompt,
            "response_mime_type": "application/json",
            "response_schema": response_model,
        }
        if temperature is not None:
            config_kwargs["temperature"] = temperature
        if enable_search:
            config_kwargs["tools"] = [{"google_search": {}}]

        try:
            response = client.models.generate_content(
                model=model,
                contents=user_prompt,
                config=types.GenerateContentConfig(**config_kwargs),
            )
        except Exception as exc:
            if self._is_retryable_exception(exc):
                raise AIRetryableError(f"Gemini transient error: {exc}") from exc
            raise AIRouterError(f"Gemini API error: {exc}") from exc

        if getattr(response, "parsed", None) is not None and isinstance(
            response.parsed, response_model
        ):
            parsed = response.parsed
        else:
            raw_text = getattr(response, "text", None) or "{}"
            parsed = response_model.model_validate_json(raw_text)

        meta = getattr(response, "usage_metadata", None)
        tokens_in = int(
            getattr(meta, "prompt_token_count", 0)
            or (estimate_tokens(system_prompt) + estimate_tokens(user_prompt))
        )
        tokens_out = int(
            getattr(meta, "candidates_token_count", 0)
            or estimate_tokens(parsed.model_dump_json())
        )
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        usage = AIUsageRecord(
            provider=self.provider_name,
            model=model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            estimated_usd=estimate_usd(model, tokens_in, tokens_out),
            latency_ms=latency_ms,
            fallback_used=False,
        )
        return parsed, usage

    def embed_texts(
        self, model: str, texts: list[str]
    ) -> tuple[list[list[float]], AIUsageRecord]:
        started = time.perf_counter()
        if not texts:
            return [], AIUsageRecord(provider=self.provider_name, model=model)

        if self.auth_mode == "antigravity" and not self._has_usable_api_key():
            raise AIRouterError(
                "Tài khoản Antigravity CLI không hỗ trợ API embedding trực tiếp; "
                "hãy thêm GEMINI_API_KEY hoặc để hệ thống tự fallback."
            )
        client = self._require_live_client()
        vectors: list[list[float]] = []
        max_batch_size = 100  # Gemini BatchEmbedContentsRequest limit is 100 items per call
        try:
            for start in range(0, len(texts), max_batch_size):
                chunk = texts[start : start + max_batch_size]
                res = client.models.embed_content(model=model, contents=chunk)
                vectors.extend(list(emb.values) for emb in res.embeddings)
        except Exception as exc:
            if self._is_retryable_exception(exc):
                raise AIRetryableError(f"Gemini embedding transient error: {exc}") from exc
            raise AIRouterError(f"Gemini embedding error: {exc}") from exc

        tokens_in = sum(estimate_tokens(t) for t in texts)
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        return vectors, AIUsageRecord(
            provider=self.provider_name,
            model=model,
            tokens_in=tokens_in,
            tokens_out=0,
            estimated_usd=estimate_usd(model, tokens_in, 0),
            latency_ms=latency_ms,
        )

    @staticmethod
    def _sort_image_models(models: list[str]) -> list[str]:
        import re

        ver_re = re.compile(r"(\d+)(?:\.(\d+))?")

        def _img_sort_key(model_id: str) -> tuple[int, int, int, int, int, str]:
            ml = model_id.lower()
            if ml == "antigravity-nano-banana":
                return (0, 0, 0, 0, 0, ml)
            is_preview = 1 if ("preview" in ml or "exp" in ml) else 0
            is_lite = 1 if ("lite" in ml or "mini" in ml) else 0
            m = ver_re.search(ml)
            major = int(m.group(1)) if m else 0
            minor = int(m.group(2)) if (m and m.group(2)) else 0
            if "nano-banana" in ml:
                tier = 1
            elif ml.startswith("gemini-"):
                tier = 2
            else:
                tier = 3
            return (tier, -major, -minor, is_preview, is_lite, ml)

        return sorted(models, key=_img_sort_key)

    def _list_api_models_raw(self) -> tuple[list[str], list[str], list[str]]:
        client = self._require_live_client()
        excluded_chat_tokens = (
            "tts",
            "image",
            "imagen",
            "veo",
            "lyria",
            "nano-banana",
            "robotics",
            "computer-use",
            "transcribe",
            "audio",
            "live",
            "realtime",
            "aqa",
            "decision",
            "omni",
            "deep-research",
            "antigravity",
        )
        excluded_image_tokens = (
            "tts",
            "veo",
            "lyria",
            "robotics",
            "computer-use",
            "transcribe",
            "audio",
            "live",
            "realtime",
            "aqa",
            "decision",
            "deep-research",
            "embedding",
            "embed",
            "vision",
        )
        chat_models: list[str] = []
        embedding_models: list[str] = []
        image_models: list[str] = []
        for m in client.models.list():
            raw_name = getattr(m, "name", "") or ""
            name = raw_name.removeprefix("models/").strip()
            if not name:
                continue
            actions = set(getattr(m, "supported_actions", None) or [])
            lower = name.lower()
            if "embedContent" in actions or "embedding" in lower:
                if name not in embedding_models:
                    embedding_models.append(name)
                continue

            is_image_candidate = (
                "nano-banana" in lower
                or "image" in lower
                or lower.startswith("imagen-")
            ) and not any(tok in lower for tok in excluded_image_tokens)
            if is_image_candidate:
                can_generate = (
                    not actions
                    or "generateContent" in actions
                    or "generateImages" in actions
                    or "predict" in actions
                )
                if can_generate and name not in image_models:
                    image_models.append(name)
                continue

            if "generateContent" in actions and (
                lower.startswith("gemini-") or lower.startswith("gemma-")
            ):
                if any(tok in lower for tok in excluded_chat_tokens):
                    continue
                if name not in chat_models:
                    chat_models.append(name)

        # Put newer / recommended models first while keeping deterministic ordering
        def _sort_key(model_id: str) -> tuple[int, str]:
            ml = model_id.lower()
            if ml.startswith("gemini-3.8"):
                return (0, ml)
            if ml.startswith("gemini-3.7") or ml.startswith("gemini-3.6"):
                return (1, ml)
            if ml.startswith("gemini-3.5"):
                return (2, ml)
            if ml.startswith("gemini-4"):
                return (3, ml)
            if ml.startswith("gemini-3.1") or ml.startswith("gemini-3-"):
                return (4, ml)
            if ml.startswith("gemini-flash-latest") or ml.startswith("gemini-pro-latest"):
                return (5, ml)
            if ml.startswith("gemini-2.5"):
                return (6, ml)
            return (7, ml)

        chat_models.sort(key=_sort_key)
        embedding_models.sort(
            key=lambda x: (0 if x == "gemini-embedding-001" else 1 if x == "gemini-embedding-2" else 2, x)
        )
        image_models = self._sort_image_models(image_models)
        return chat_models, embedding_models, image_models

    def list_models(self) -> dict[str, list[str]]:
        """List available Gemini text, embedding, and image models for the active auth mode."""
        if self.auth_mode == "antigravity":
            live_models = list_agy_models(self.cli_path)
            image_models = ["antigravity-nano-banana"]
            if self._has_usable_api_key():
                try:
                    _c, _e, api_images = self._list_api_models_raw()
                    for m in api_images:
                        if m not in image_models:
                            image_models.append(m)
                except Exception:
                    pass
            return {
                "chat": live_models if live_models else list(ANTIGRAVITY_ACCOUNT_MODELS),
                "embedding": ["gemini-embedding-001", "gemini-embedding-2"],
                "image": image_models,
            }

        chat_models, embedding_models, image_models = self._list_api_models_raw()
        return {
            "chat": chat_models,
            "embedding": embedding_models,
            "image": image_models,
        }

    def health_check(self, model: str) -> HealthCheckResult:
        started = time.perf_counter()
        if self.auth_mode == "antigravity":
            info = check_agy_account(self.cli_path, include_usage=True)
            latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            if not info["cli_available"] or not info["connected"]:
                return HealthCheckResult(
                    component="gemini",
                    category="ai_provider",
                    mode="live",
                    status="ERROR",
                    detail=str(info["detail"]),
                    latency_ms=latency_ms,
                )
            try:
                available = list_agy_models(self.cli_path)
            except Exception:
                available = []
            if available and model and model not in available:
                sample = ", ".join(available[:4])
                return HealthCheckResult(
                    component="gemini",
                    category="ai_provider",
                    mode="live",
                    status="WARN",
                    detail=(
                        f"{info['detail']} — Model mặc định '{model}' chưa có trong danh sách Antigravity CLI "
                        f"(khả dụng: {sample}). Hãy bấm 'Tải model' và chọn model Antigravity phù hợp."
                    ),
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                )
            return HealthCheckResult(
                component="gemini",
                category="ai_provider",
                mode="live",
                status="OK",
                detail=f"{info['detail']} (model={model})",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
            )

        if not self._has_usable_api_key():
            return HealthCheckResult(
                component="gemini",
                category="ai_provider",
                mode="live",
                status="ERROR",
                detail="Missing GEMINI_API_KEY in environment",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
            )

        try:
            client = self._require_live_client()
            try:
                client.models.get(model=model)
                return HealthCheckResult(
                    component="gemini",
                    category="ai_provider",
                    mode="live",
                    status="OK",
                    detail=f"Connected to Google Gemini API (model={model})",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                )
            except Exception as get_exc:
                err_text = str(get_exc).lower()
                if "404" in err_text or "not found" in err_text:
                    # Verify key via models.list()
                    first_model = next(iter(client.models.list()), None)
                    if first_model is not None:
                        return HealthCheckResult(
                            component="gemini",
                            category="ai_provider",
                            mode="live",
                            status="WARN",
                            detail=(
                                f"Gemini API Key hợp lệ nhưng model '{model}' chưa khả dụng. "
                                "Hãy chọn model khác như gemini-3.8-flash hoặc gemini-3.5-flash."
                            ),
                            latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                        )
                raise
        except Exception as exc:
            return HealthCheckResult(
                component="gemini",
                category="ai_provider",
                mode="live",
                status="ERROR",
                detail=f"Gemini API check failed: {exc}",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
            )
