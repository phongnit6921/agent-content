"""OpenAI Codex live provider adapter (`openai` SDK + ChatGPT Account `codex` CLI)."""

from __future__ import annotations

import json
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
    build_strict_json_schema,
    check_codex_account,
    extract_json_object_text,
    find_codex_binary,
    list_codex_account_models,
    run_cli_subprocess,
)
from src.core.exceptions import AIRetryableError, AIRouterError
from src.models.ai import AIUsageRecord
from src.models.common import AIExecutionMode, AIProviderName, HealthCheckResult

T = TypeVar("T", bound=BaseModel)
CodexAuthMode = Literal["api_key", "chatgpt"]

_UNCONFIGURED_KEYS = {"", "your_openai_codex_api_key", "changeme"}


class CodexProvider(BaseAIProvider):
    """Live adapter for OpenAI Codex (OpenAI API Key or ChatGPT Subscription CLI)."""

    provider_name: AIProviderName = "codex"

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "",
        mode: AIExecutionMode = "live",
        auth_mode: CodexAuthMode = "api_key",
        cli_path: str = "",
    ) -> None:
        super().__init__(mode=mode)
        self.api_key = api_key.strip()
        self.base_url = base_url.strip()
        self.auth_mode: CodexAuthMode = auth_mode
        self.cli_path: str = cli_path.strip()

    def _has_usable_api_key(self) -> bool:
        return self.api_key.strip().lower() not in _UNCONFIGURED_KEYS

    def _require_live_client(self):
        if not self._has_usable_api_key():
            raise AIRouterError("CODEX_API_KEY is missing or unconfigured in environment.")
        from openai import OpenAI  # Official OpenAI SDK

        kwargs: dict[str, object] = {"api_key": self.api_key}
        if self.base_url:
            kwargs["base_url"] = self.base_url
        return OpenAI(**kwargs)

    @staticmethod
    def _is_retryable_exception(exc: Exception) -> bool:
        from openai import (
            APIConnectionError,
            APITimeoutError,
            InternalServerError,
            RateLimitError,
        )

        if isinstance(
            exc, (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError)
        ):
            return True
        text = f"{type(exc).__name__}: {exc}".lower()
        return any(m in text for m in ("429", "rate limit", "timeout", "500", "502", "503", "504"))

    def _call_responses_parse(
        self,
        client,
        model: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        temperature: float | None = None,
    ) -> tuple[T, int, int]:
        kwargs: dict[str, object] = {
            "model": model,
            "instructions": system_prompt,
            "input": user_prompt,
            "text_format": response_model,
        }
        if temperature is not None:
            kwargs["temperature"] = temperature
        try:
            resp = client.responses.parse(**kwargs)
        except Exception as exc:
            if "temperature" in str(exc).lower() and "temperature" in kwargs:
                kwargs.pop("temperature", None)
                resp = client.responses.parse(**kwargs)
            else:
                raise

        parsed_obj = getattr(resp, "output_parsed", None)
        if parsed_obj is not None and isinstance(parsed_obj, response_model):
            parsed = parsed_obj
        else:
            raw_text = getattr(resp, "output_text", None) or "{}"
            parsed = response_model.model_validate_json(raw_text)

        raw_usage = getattr(resp, "usage", None)
        tokens_in = int(
            getattr(raw_usage, "input_tokens", 0)
            or (estimate_tokens(system_prompt) + estimate_tokens(user_prompt))
        )
        tokens_out = int(
            getattr(raw_usage, "output_tokens", 0)
            or estimate_tokens(parsed.model_dump_json())
        )
        return parsed, tokens_in, tokens_out

    def _call_structured_via_chatgpt_cli(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
    ) -> tuple[T, AIUsageRecord]:
        started = time.perf_counter()
        binary = find_codex_binary(self.cli_path)
        if not binary:
            raise AIRouterError(
                "Không tìm thấy Codex CLI (`codex`). Hãy cài `@openai/codex` và chạy `codex login`, "
                "hoặc chuyển sang OpenAI API Key."
            )

        combined_prompt = (
            f"<SYSTEM_INSTRUCTIONS>\n{system_prompt.strip()}\n</SYSTEM_INSTRUCTIONS>\n\n"
            f"<USER_REQUEST>\n{user_prompt.strip()}\n</USER_REQUEST>\n\n"
            "IMPORTANT: Do NOT run any shell commands, do NOT inspect or modify files, and do NOT call tools. "
            "Output ONLY the final JSON object conforming strictly to the provided output schema."
        )
        strict_schema = build_strict_json_schema(response_model)

        with tempfile.TemporaryDirectory(prefix="seo_codex_") as tmp_dir:
            schema_path = Path(tmp_dir) / "schema.json"
            out_path = Path(tmp_dir) / "output.json"
            schema_path.write_text(
                json.dumps(strict_schema, ensure_ascii=False),
                encoding="utf-8",
            )
            args = [
                "exec",
                "--output-schema",
                str(schema_path),
                "-o",
                str(out_path),
                "--ephemeral",
                "--skip-git-repo-check",
                "--ignore-user-config",
                "-s",
                "read-only",
                "--json",
                "-",
            ]
            if model and model.strip() and model.strip().lower() != "default":
                args = ["exec", "--model", model.strip(), *args[1:]]

            try:
                proc = run_cli_subprocess(
                    binary,
                    args,
                    stdin_text=combined_prompt,
                    timeout_sec=320,
                    cwd=tmp_dir,
                )
            except subprocess.TimeoutExpired as exc:
                raise AIRetryableError(f"ChatGPT Codex CLI timed out: {exc}") from exc
            except Exception as exc:
                raise AIRouterError(f"ChatGPT Codex CLI invocation error: {exc}") from exc

            file_output = (
                out_path.read_text(encoding="utf-8", errors="replace").strip()
                if out_path.is_file()
                else ""
            )

        tokens_in = 0
        tokens_out = 0
        last_agent_text = ""
        error_messages: list[str] = []

        for raw_line in proc.stdout.splitlines():
            line = raw_line.strip()
            if not line.startswith("{"):
                continue
            try:
                evt = json.loads(line)
            except Exception:
                continue
            if not isinstance(evt, dict):
                continue
            etype = evt.get("type")
            if etype == "turn.completed" and isinstance(evt.get("usage"), dict):
                usage_obj = evt["usage"]
                tokens_in = int(usage_obj.get("input_tokens") or 0)
                tokens_out = int(usage_obj.get("output_tokens") or 0)
            elif etype == "item.completed" and isinstance(evt.get("item"), dict):
                item = evt["item"]
                if item.get("type") == "agent_message" and item.get("text"):
                    last_agent_text = str(item["text"])
            elif etype == "turn.failed" and isinstance(evt.get("error"), dict):
                msg = str(evt["error"].get("message") or "").strip()
                if msg:
                    error_messages.append(msg)
            elif etype == "error" and evt.get("message"):
                error_messages.append(str(evt["message"]).strip())

        if proc.returncode != 0:
            err_msg = " | ".join(error_messages) or (proc.stderr or proc.stdout).strip()
            err_lower = err_msg.lower()
            if "not supported when using codex with a chatgpt account" in err_lower:
                avail = ", ".join(list_codex_account_models()[:4])
                raise AIRouterError(
                    f"Model '{model}' không được hỗ trợ trên tài khoản ChatGPT Codex CLI. "
                    f"Hãy chọn model khả dụng như: {avail}."
                )
            if any(
                m in err_lower
                for m in ("429", "rate limit", "usage limit", "quota", "timeout", "502", "503", "504")
            ):
                raise AIRetryableError(f"ChatGPT Codex CLI transient error: {err_msg[:500]}")
            raise AIRouterError(f"ChatGPT Codex CLI error: {err_msg[:500]}")

        raw_json = file_output or last_agent_text
        if not raw_json.strip():
            raise AIRouterError("ChatGPT Codex CLI returned empty response.")

        try:
            parsed = response_model.model_validate_json(extract_json_object_text(raw_json))
        except Exception as exc:
            raise AIRouterError(
                f"ChatGPT Codex CLI output failed schema validation: {exc}"
            ) from exc

        tokens_in = tokens_in or (estimate_tokens(system_prompt) + estimate_tokens(user_prompt))
        tokens_out = tokens_out or estimate_tokens(parsed.model_dump_json())
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        usage = AIUsageRecord(
            provider=self.provider_name,
            model=model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            estimated_usd=0.0,  # Covered by ChatGPT subscription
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
    ) -> tuple[T, AIUsageRecord]:
        if self.auth_mode == "chatgpt":
            return self._call_structured_via_chatgpt_cli(
                model=model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=response_model,
            )

        started = time.perf_counter()
        client = self._require_live_client()
        use_responses_directly = "codex" in model.lower() and hasattr(
            getattr(client, "responses", None), "parse"
        )

        if use_responses_directly:
            try:
                parsed, tokens_in, tokens_out = self._call_responses_parse(
                    client, model, system_prompt, user_prompt, response_model, temperature
                )
            except Exception as exc:
                if self._is_retryable_exception(exc):
                    raise AIRetryableError(f"Codex transient error: {exc}") from exc
                raise AIRouterError(f"Codex API error: {exc}") from exc
        else:
            kwargs: dict[str, object] = {
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "response_format": response_model,
            }
            if temperature is not None:
                kwargs["temperature"] = temperature

            completion = None
            parsed_from_responses = None
            try:
                completion = client.beta.chat.completions.parse(**kwargs)
            except Exception as exc:
                err_lower = str(exc).lower()
                if "v1/responses" in err_lower and hasattr(
                    getattr(client, "responses", None), "parse"
                ):
                    try:
                        parsed_from_responses = self._call_responses_parse(
                            client, model, system_prompt, user_prompt, response_model, temperature
                        )
                    except Exception as resp_exc:
                        if self._is_retryable_exception(resp_exc):
                            raise AIRetryableError(f"Codex transient error: {resp_exc}") from resp_exc
                        raise AIRouterError(f"Codex API error: {resp_exc}") from resp_exc
                elif "temperature" in err_lower and "temperature" in kwargs:
                    kwargs.pop("temperature", None)
                    try:
                        completion = client.beta.chat.completions.parse(**kwargs)
                    except Exception as retry_exc:
                        if self._is_retryable_exception(retry_exc):
                            raise AIRetryableError(f"Codex transient error: {retry_exc}") from retry_exc
                        raise AIRouterError(f"Codex API error: {retry_exc}") from retry_exc
                else:
                    if self._is_retryable_exception(exc):
                        raise AIRetryableError(f"Codex transient error: {exc}") from exc
                    raise AIRouterError(f"Codex API error: {exc}") from exc

            if parsed_from_responses is not None:
                parsed, tokens_in, tokens_out = parsed_from_responses
            else:
                message = completion.choices[0].message
                if getattr(message, "parsed", None) is not None and isinstance(
                    message.parsed, response_model
                ):
                    parsed = message.parsed
                else:
                    raw_content = getattr(message, "content", None) or "{}"
                    parsed = response_model.model_validate_json(raw_content)

                raw_usage = getattr(completion, "usage", None)
                tokens_in = int(
                    getattr(raw_usage, "prompt_tokens", 0)
                    or (estimate_tokens(system_prompt) + estimate_tokens(user_prompt))
                )
                tokens_out = int(
                    getattr(raw_usage, "completion_tokens", 0)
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

        if self.auth_mode == "chatgpt" and not self._has_usable_api_key():
            raise AIRouterError(
                "Tài khoản ChatGPT (Codex CLI) không hỗ trợ API embedding trực tiếp; "
                "hãy thêm CODEX_API_KEY hoặc để hệ thống tự fallback."
            )
        client = self._require_live_client()
        try:
            res = client.embeddings.create(model=model, input=texts)
            vectors = [list(item.embedding) for item in res.data]
        except Exception as exc:
            if self._is_retryable_exception(exc):
                raise AIRetryableError(f"Codex embedding transient error: {exc}") from exc
            raise AIRouterError(f"Codex embedding error: {exc}") from exc

        raw_usage = getattr(res, "usage", None)
        tokens_in = int(
            getattr(raw_usage, "prompt_tokens", 0) or sum(estimate_tokens(t) for t in texts)
        )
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

        def _img_sort_key(model_id: str) -> tuple[int, int, int, int, str]:
            ml = model_id.lower()
            m = ver_re.search(ml)
            major = int(m.group(1)) if m else 0
            minor = int(m.group(2)) if (m and m.group(2)) else 0
            if ml.startswith("gpt-image"):
                tier = 0
            elif ml.startswith("chatgpt-image"):
                tier = 1
            else:
                tier = 2
            if "sunburst" in ml or "pro" in ml:
                variant = 0
            elif "flare" in ml:
                variant = 1
            elif "mini" in ml or "lite" in ml:
                variant = 3
            else:
                variant = 2
            return (tier, -major, -minor, variant, ml)

        return sorted(models, key=_img_sort_key)

    def _list_api_models_raw(self) -> tuple[list[str], list[str], list[str]]:
        import re

        client = self._require_live_client()
        excluded_chat_tokens = (
            "audio",
            "realtime",
            "transcribe",
            "tts",
            "image",
            "live",
            "whisper",
            "dall-e",
            "search-api",
            "moderation",
            "sora",
            "babbage",
            "davinci",
        )
        excluded_image_tokens = (
            "audio",
            "realtime",
            "transcribe",
            "tts",
            "whisper",
            "search-api",
            "moderation",
            "sora",
            "embedding",
        )
        date_suffix_re = re.compile(r"-\d{4}-\d{2}-\d{2}$")

        chat_aliases: list[str] = []
        chat_dated: list[str] = []
        embedding_models: list[str] = []
        image_aliases: list[str] = []
        image_dated: list[str] = []

        for item in client.models.list().data:
            mid = (getattr(item, "id", "") or "").strip()
            if not mid:
                continue
            ml = mid.lower()
            if "embedding" in ml:
                if mid not in embedding_models:
                    embedding_models.append(mid)
                continue

            is_image_candidate = (
                ml.startswith("gpt-image")
                or ml.startswith("chatgpt-image")
                or ml.startswith("dall-e")
            ) and not any(tok in ml for tok in excluded_image_tokens)
            if is_image_candidate:
                if date_suffix_re.search(ml):
                    if mid not in image_dated:
                        image_dated.append(mid)
                else:
                    if mid not in image_aliases:
                        image_aliases.append(mid)
                continue

            if any(tok in ml for tok in excluded_chat_tokens):
                continue
            if ml.startswith(("gpt-", "o1", "o3", "o4", "chatgpt-")):
                if date_suffix_re.search(ml):
                    if mid not in chat_dated:
                        chat_dated.append(mid)
                else:
                    if mid not in chat_aliases:
                        chat_aliases.append(mid)

        def _sort_key(model_id: str) -> tuple[int, str]:
            ml = model_id.lower()
            if ml.startswith("gpt-6"):
                return (0, ml)
            if ml.startswith("gpt-5.5") or ml.startswith("gpt-5.6"):
                return (1, ml)
            if ml.startswith("gpt-5.4"):
                return (2, ml)
            if ml.startswith("gpt-5.3") or ml.startswith("gpt-5.2") or ml.startswith("gpt-5.1") or ml.startswith("gpt-5"):
                return (3, ml)
            if ml.startswith(("o4", "o3", "o1")):
                return (4, ml)
            if ml.startswith("gpt-4.1"):
                return (5, ml)
            if ml.startswith("gpt-4o"):
                return (6, ml)
            return (7, ml)

        chat_aliases.sort(key=_sort_key)
        chat_dated.sort(key=_sort_key)
        embedding_models.sort(
            key=lambda x: (0 if x == "text-embedding-3-small" else 1 if x == "text-embedding-3-large" else 2, x)
        )
        image_models = self._sort_image_models(image_aliases if image_aliases else image_dated)
        # Prefer clean un-dated aliases first; append dated snapshots only if no alias exists
        return (
            chat_aliases if chat_aliases else chat_dated,
            embedding_models,
            image_models,
        )

    def list_models(self) -> dict[str, list[str]]:
        """List available OpenAI / ChatGPT Codex chat, embedding, and image models."""
        if self.auth_mode == "chatgpt":
            image_models: list[str] = []
            if self._has_usable_api_key():
                try:
                    _c, _e, image_models = self._list_api_models_raw()
                except Exception:
                    image_models = []
            return {
                "chat": list_codex_account_models(),
                "embedding": ["text-embedding-3-small", "text-embedding-3-large"],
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
        if self.auth_mode == "chatgpt":
            info = check_codex_account(self.cli_path)
            latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            if not info["cli_available"] or not info["connected"]:
                return HealthCheckResult(
                    component="codex",
                    category="ai_provider",
                    mode="live",
                    status="ERROR",
                    detail=str(info["detail"]),
                    latency_ms=latency_ms,
                )
            available = list_codex_account_models()
            if available and model and model not in available:
                sample = ", ".join(available[:4])
                return HealthCheckResult(
                    component="codex",
                    category="ai_provider",
                    mode="live",
                    status="WARN",
                    detail=(
                        f"{info['detail']} — Model mặc định '{model}' có thể chưa được hỗ trợ trên gói ChatGPT "
                        f"(khả dụng: {sample}). Hãy bấm 'Tải model' và chọn model ChatGPT phù hợp."
                    ),
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                )
            return HealthCheckResult(
                component="codex",
                category="ai_provider",
                mode="live",
                status="OK",
                detail=f"{info['detail']} (model={model})",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
            )

        if not self._has_usable_api_key():
            return HealthCheckResult(
                component="codex",
                category="ai_provider",
                mode="live",
                status="ERROR",
                detail="Missing CODEX_API_KEY in environment",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
            )

        try:
            client = self._require_live_client()
            try:
                client.models.retrieve(model)
                return HealthCheckResult(
                    component="codex",
                    category="ai_provider",
                    mode="live",
                    status="OK",
                    detail=f"Connected to OpenAI / Codex API (model={model})",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                )
            except Exception as retrieve_exc:
                err_text = str(retrieve_exc).lower()
                if "404" in err_text or "does not exist" in err_text or "not found" in err_text:
                    # API key may still be valid even if default model isn't enabled on the account
                    models_page = client.models.list()
                    sample = [m.id for m in list(models_page.data)[:5]]
                    return HealthCheckResult(
                        component="codex",
                        category="ai_provider",
                        mode="live",
                        status="WARN",
                        detail=(
                            f"OpenAI API Key hợp lệ nhưng model mặc định '{model}' chưa khả dụng "
                            f"trên tài khoản này (ví dụ khả dụng: {', '.join(sample) or 'gpt-4o-mini'}). "
                            "Hãy chọn model phù hợp trong bảng phân bổ tác vụ."
                        ),
                        latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    )
                raise
        except Exception as exc:
            return HealthCheckResult(
                component="codex",
                category="ai_provider",
                mode="live",
                status="ERROR",
                detail=f"Codex API check failed: {exc}",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
            )
