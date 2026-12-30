"""Central Dual-AI Router supporting ONLY `gemini` and `codex`."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal, TypeVar

import yaml
from pydantic import BaseModel
from sqlalchemy import func, select

from src.clients.providers.base_provider import BaseAIProvider, estimate_tokens, estimate_usd
from src.clients.providers.cli_utils import (
    check_agy_account,
    check_codex_account,
    find_agy_binary,
    find_codex_binary,
)
from src.clients.providers.codex_provider import CodexAuthMode, CodexProvider
from src.clients.providers.gemini_provider import GeminiAuthMode, GeminiProvider
from src.core.config import Settings
from src.core.db_models import CostLogORM, JobORM
from src.core.exceptions import (
    AIRetryableError,
    AIRouterError,
    BudgetExceededError,
    InvalidAIProviderError,
    TokenBudgetExceededError,
)
from src.core.project_service import ProjectService
from src.core.security import CredentialCipher
from src.models.ai import AIRoutingConfig, AITaskConfig, AIUsageRecord
from src.models.common import (
    ALLOWED_AI_PROVIDERS,
    AIExecutionMode,
    AIProviderName,
    HealthCheckResult,
)
from src.utils.text_norm import build_lexical_vectors

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)
_token_scope: ContextVar[tuple[str, str, tuple[str, ...]] | None] = ContextVar("ai_token_scope", default=None)


def load_ai_routing_config(path: Path) -> AIRoutingConfig:
    """Load and strictly validate `config/ai_routing.yaml`."""
    if not path.exists():
        raise FileNotFoundError(f"AI routing config file not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return AIRoutingConfig.model_validate(raw)


def save_ai_routing_config(path: Path, config: AIRoutingConfig) -> None:
    """Persist validated `AIRoutingConfig` back to YAML."""
    path.parent.mkdir(parents=True, exist_ok=True)
    dumped = config.model_dump(mode="json", exclude_none=True)
    header = "# Chỉ chấp nhận provider: \"gemini\" hoặc \"codex\"\n"
    path.write_text(
        header + yaml.safe_dump(dumped, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


class AIRouter:
    """Routes all LLM & embedding calls exclusively between `gemini` and `codex`."""

    def __init__(
        self,
        settings: Settings,
        project_service: ProjectService | None = None,
        config_path: Path | None = None,
        mode_override: AIExecutionMode | None = None,
        providers: dict[AIProviderName, BaseAIProvider] | None = None,
    ) -> None:
        self.settings = settings
        self.project_service = project_service
        self.config_path = config_path or settings.ai_routing_path
        self.config: AIRoutingConfig = load_ai_routing_config(self.config_path)

        effective_mode: AIExecutionMode = (
            mode_override
            or settings.ai_router_mode
            or self.config.default_mode
        )
        self.mode: AIExecutionMode = effective_mode

        self._has_injected_providers = providers is not None
        self._account_status_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        if providers is not None:
            invalid = [k for k in providers.keys() if k not in ALLOWED_AI_PROVIDERS]
            if invalid:
                raise InvalidAIProviderError(
                    f"Forbidden AI provider(s) injected: {invalid}. Allowed: {ALLOWED_AI_PROVIDERS}."
                )
            self.providers: dict[AIProviderName, BaseAIProvider] = providers
        else:
            creds = self._resolve_provider_credentials()
            self.providers = {
                "gemini": GeminiProvider(
                    api_key=creds["gemini_api_key"],
                    mode=self.mode,
                    auth_mode=creds["gemini_auth_mode"],  # type: ignore[arg-type]
                    cli_path=creds["antigravity_cli_path"],
                ),
                "codex": CodexProvider(
                    api_key=creds["codex_api_key"],
                    base_url=creds["codex_base_url"],
                    mode=self.mode,
                    auth_mode=creds["codex_auth_mode"],  # type: ignore[arg-type]
                    cli_path=creds["codex_cli_path"],
                ),
            }

        self.last_usage: AIUsageRecord | None = None
        self.last_embedding_meta: dict[str, Any] = {
            "mode": "semantic",
            "provider": "",
            "model": "",
            "degraded": False,
        }
        self._budget_lock = threading.Lock()
        self._embed_cache_lock = threading.Lock()
        self._reserved_usd: dict[str, float] = defaultdict(float)
        self._reserved_tokens: dict[str, int] = defaultdict(int)
        self._provider_cooldown_until: dict[str, float] = {}
        self.quota_cooldown_seconds: float = 45.0
        self.embedding_cache_enabled: bool = not self._has_injected_providers
        self.embedding_batch_size: int = 50

    def _get_cipher(self) -> CredentialCipher:
        return CredentialCipher(
            key=self.settings.credentials_encryption_key,
            key_file=self.settings.secret_key_path,
        )

    def _load_saved_credentials(self) -> dict[str, str]:
        path = self.settings.ai_credentials_path
        if not path.is_file():
            return {}
        try:
            token = path.read_text(encoding="utf-8").strip()
            if not token:
                return {}
            data = self._get_cipher().decrypt_dict(token)
            return {k: str(v).strip() for k, v in data.items() if v is not None}
        except Exception as exc:
            logger.warning("Failed to decrypt saved AI credentials at %s: %s", path, exc)
            return {}

    def _resolve_provider_credentials(self) -> dict[str, str]:
        saved = self._load_saved_credentials()
        gemini_cfg = self.config.providers["gemini"]
        codex_cfg = self.config.providers["codex"]

        def _is_usable(val: str) -> bool:
            return val.strip().lower() not in {
                "",
                "your_gemini_api_key",
                "your_openai_codex_api_key",
                "changeme",
            }

        saved_gemini = saved.get("gemini_api_key", "").strip()
        env_gemini = (
            os.getenv(gemini_cfg.api_key_env, "").strip()
            or self.settings.gemini_api_key.strip()
        )
        if _is_usable(saved_gemini):
            gemini_key, gemini_src = saved_gemini, "saved"
        elif _is_usable(env_gemini):
            gemini_key, gemini_src = env_gemini, "env"
        else:
            gemini_key, gemini_src = "", "none"

        saved_codex = saved.get("codex_api_key", "").strip()
        env_codex = (
            os.getenv(codex_cfg.api_key_env, "").strip()
            or self.settings.codex_api_key.strip()
        )
        if _is_usable(saved_codex):
            codex_key, codex_src = saved_codex, "saved"
        elif _is_usable(env_codex):
            codex_key, codex_src = env_codex, "env"
        else:
            codex_key, codex_src = "", "none"

        saved_base_url = saved.get("codex_base_url", "").strip()
        env_base_url = (
            (os.getenv(codex_cfg.base_url_env, "").strip() if codex_cfg.base_url_env else "")
            or self.settings.codex_base_url.strip()
        )
        codex_base_url = saved_base_url or env_base_url

        raw_gemini_mode = (
            saved.get("gemini_auth_mode", "").strip().lower()
            or os.getenv("GEMINI_AUTH_MODE", "").strip().lower()
            or self.settings.gemini_auth_mode
        )
        gemini_auth_mode: GeminiAuthMode = (
            "antigravity" if raw_gemini_mode == "antigravity" else "api_key"
        )

        raw_codex_mode = (
            saved.get("codex_auth_mode", "").strip().lower()
            or os.getenv("CODEX_AUTH_MODE", "").strip().lower()
            or self.settings.codex_auth_mode
        )
        codex_auth_mode: CodexAuthMode = (
            "chatgpt" if raw_codex_mode == "chatgpt" else "api_key"
        )

        antigravity_cli_path = (
            saved.get("antigravity_cli_path", "").strip()
            or os.getenv("ANTIGRAVITY_CLI_PATH", "").strip()
            or self.settings.antigravity_cli_path.strip()
        )
        codex_cli_path = (
            saved.get("codex_cli_path", "").strip()
            or os.getenv("CODEX_CLI_PATH", "").strip()
            or self.settings.codex_cli_path.strip()
        )

        return {
            "gemini_api_key": gemini_key,
            "gemini_source": gemini_src,
            "gemini_auth_mode": gemini_auth_mode,
            "antigravity_cli_path": antigravity_cli_path,
            "codex_api_key": codex_key,
            "codex_source": codex_src,
            "codex_base_url": codex_base_url,
            "codex_auth_mode": codex_auth_mode,
            "codex_cli_path": codex_cli_path,
        }

    def reload_credentials(self) -> None:
        """Hot-reload Gemini & Codex API keys and CLI account modes without restarting."""
        if self._has_injected_providers:
            return
        self._account_status_cache.clear()
        self._provider_cooldown_until.clear()
        creds = self._resolve_provider_credentials()
        gemini_prov = self.providers.get("gemini")
        codex_prov = self.providers.get("codex")
        if isinstance(gemini_prov, GeminiProvider):
            gemini_prov.api_key = creds["gemini_api_key"]
            gemini_prov.auth_mode = creds["gemini_auth_mode"]  # type: ignore[assignment]
            gemini_prov.cli_path = creds["antigravity_cli_path"]
        if isinstance(codex_prov, CodexProvider):
            codex_prov.api_key = creds["codex_api_key"]
            codex_prov.base_url = creds["codex_base_url"]
            codex_prov.auth_mode = creds["codex_auth_mode"]  # type: ignore[assignment]
            codex_prov.cli_path = creds["codex_cli_path"]

    def update_provider_credentials(
        self,
        *,
        gemini_api_key: str | None = None,
        codex_api_key: str | None = None,
        codex_base_url: str | None = None,
        gemini_auth_mode: Literal["api_key", "antigravity"] | None = None,
        codex_auth_mode: Literal["api_key", "chatgpt"] | None = None,
        antigravity_cli_path: str | None = None,
        codex_cli_path: str | None = None,
        clear_gemini_key: bool = False,
        clear_codex_key: bool = False,
        clear_codex_base_url: bool = False,
    ) -> dict[str, dict[str, object]]:
        """Persist encrypted Gemini/Antigravity & ChatGPT/Codex credentials and hot-reload."""
        saved = self._load_saved_credentials()

        if clear_gemini_key:
            saved.pop("gemini_api_key", None)
        elif gemini_api_key is not None and gemini_api_key.strip():
            saved["gemini_api_key"] = gemini_api_key.strip()

        if clear_codex_key:
            saved.pop("codex_api_key", None)
        elif codex_api_key is not None and codex_api_key.strip():
            saved["codex_api_key"] = codex_api_key.strip()

        if clear_codex_base_url:
            saved.pop("codex_base_url", None)
        elif codex_base_url is not None:
            cleaned_url = codex_base_url.strip()
            if cleaned_url:
                saved["codex_base_url"] = cleaned_url
            else:
                saved.pop("codex_base_url", None)

        if gemini_auth_mode is not None:
            if gemini_auth_mode == "antigravity":
                saved["gemini_auth_mode"] = "antigravity"
            else:
                saved.pop("gemini_auth_mode", None)

        if codex_auth_mode is not None:
            if codex_auth_mode == "chatgpt":
                saved["codex_auth_mode"] = "chatgpt"
            else:
                saved.pop("codex_auth_mode", None)

        if antigravity_cli_path is not None:
            cleaned = antigravity_cli_path.strip()
            if cleaned:
                saved["antigravity_cli_path"] = cleaned
            else:
                saved.pop("antigravity_cli_path", None)

        if codex_cli_path is not None:
            cleaned = codex_cli_path.strip()
            if cleaned:
                saved["codex_cli_path"] = cleaned
            else:
                saved.pop("codex_cli_path", None)

        path = self.settings.ai_credentials_path
        path.parent.mkdir(parents=True, exist_ok=True)
        if saved:
            encrypted = self._get_cipher().encrypt_dict(saved)
            path.write_text(encrypted, encoding="utf-8")
        elif path.exists():
            path.unlink()

        self.reload_credentials()
        return self.get_provider_credential_status(
            check_accounts=(
                gemini_auth_mode == "antigravity" or codex_auth_mode == "chatgpt"
            )
        )

    def _get_cached_account_info(
        self,
        provider: AIProviderName,
        cli_path: str,
        *,
        force_refresh: bool = False,
        include_usage: bool = False,
    ) -> dict[str, Any]:
        cache_key = f"{provider}:{cli_path}:{'u' if include_usage else 's'}"
        now = time.monotonic()
        if not force_refresh and cache_key in self._account_status_cache:
            ts, cached = self._account_status_cache[cache_key]
            if now - ts < 30.0:
                return cached
        if provider == "gemini":
            info = check_agy_account(cli_path, include_usage=include_usage)
        else:
            info = check_codex_account(cli_path)
        self._account_status_cache[cache_key] = (now, info)
        return info

    def get_provider_credential_status(
        self, *, check_accounts: bool = False, include_usage: bool = False
    ) -> dict[str, dict[str, object]]:
        """Return display-safe (strictly masked) connection status for Gemini/Antigravity & Codex/ChatGPT."""
        creds = self._resolve_provider_credentials()
        masked = CredentialCipher.mask_secrets(
            {
                "gemini": creds["gemini_api_key"],
                "codex": creds["codex_api_key"],
            }
        )

        g_mode = creds["gemini_auth_mode"]
        c_mode = creds["codex_auth_mode"]

        if g_mode == "antigravity" or check_accounts:
            g_acct = self._get_cached_account_info(
                "gemini",
                creds["antigravity_cli_path"],
                force_refresh=check_accounts,
                include_usage=include_usage,
            )
        else:
            g_bin = find_agy_binary(creds["antigravity_cli_path"])
            g_acct = {
                "cli_available": bool(g_bin),
                "cli_path": g_bin or creds["antigravity_cli_path"],
                "connected": False,
                "account_label": "",
                "quota_summary": "",
            }

        if c_mode == "chatgpt" or check_accounts:
            c_acct = self._get_cached_account_info(
                "codex",
                creds["codex_cli_path"],
                force_refresh=check_accounts,
            )
        else:
            c_bin = find_codex_binary(creds["codex_cli_path"])
            c_acct = {
                "cli_available": bool(c_bin),
                "cli_path": c_bin or creds["codex_cli_path"],
                "connected": False,
                "account_label": "",
                "quota_summary": "",
            }

        gemini_configured = (
            bool(g_acct["connected"]) if g_mode == "antigravity" else bool(creds["gemini_api_key"])
        )
        gemini_source = "account" if g_mode == "antigravity" else creds["gemini_source"]

        codex_configured = (
            bool(c_acct["connected"]) if c_mode == "chatgpt" else bool(creds["codex_api_key"])
        )
        codex_source = "account" if c_mode == "chatgpt" else creds["codex_source"]

        return {
            "gemini": {
                "provider": "gemini",
                "auth_mode": g_mode,
                "configured": gemini_configured,
                "source": gemini_source,
                "api_key_masked": masked["gemini"],
                "base_url": "",
                "default_model": self.config.providers["gemini"].default_model,
                "account_connected": bool(g_acct["connected"]),
                "account_label": str(g_acct.get("account_label") or ""),
                "account_quota": str(g_acct.get("quota_summary") or ""),
                "cli_available": bool(g_acct["cli_available"]),
                "cli_path": str(g_acct.get("cli_path") or ""),
            },
            "codex": {
                "provider": "codex",
                "auth_mode": c_mode,
                "configured": codex_configured,
                "source": codex_source,
                "api_key_masked": masked["codex"],
                "base_url": creds["codex_base_url"],
                "default_model": self.config.providers["codex"].default_model,
                "account_connected": bool(c_acct["connected"]),
                "account_label": str(c_acct.get("account_label") or ""),
                "account_quota": str(c_acct.get("quota_summary") or ""),
                "cli_available": bool(c_acct["cli_available"]),
                "cli_path": str(c_acct.get("cli_path") or ""),
            },
        }

    @staticmethod
    def _opposite_provider(provider: AIProviderName) -> AIProviderName:
        return "codex" if provider == "gemini" else "gemini"

    def resolve_task(
        self, task_name: str, project_id: str | None = None
    ) -> AITaskConfig:
        """Resolve effective task config (applying per-project DB override if present)."""
        if task_name not in self.config.tasks:
            raise KeyError(
                f"Unknown AI task '{task_name}'. Available tasks: {sorted(self.config.tasks.keys())}"
            )
        base_task = self.config.tasks[task_name]

        if project_id and self.project_service is not None:
            overrides = self.project_service.get_project_ai_overrides(project_id)
            if task_name in overrides:
                ov = overrides[task_name]
                base_task = AITaskConfig(
                    provider=ov["provider"],
                    model=ov["model"],
                    temperature=(
                        ov["temperature"]
                        if ov.get("temperature") is not None
                        else base_task.temperature
                    ),
                    note=f"{base_task.note} [project override]".strip(),
                )
        if task_name == "stage20_qa_judge":
            writer = self.resolve_task("stage9_section_writer", project_id=project_id)
            return self._independent_judge_config(base_task, writer.provider)
        return base_task

    def _independent_judge_config(self, task: AITaskConfig, writer_provider: str) -> AITaskConfig:
        """Prefer the other provider even when a project override accidentally matches the writer."""
        if writer_provider in ALLOWED_AI_PROVIDERS and task.provider == writer_provider:
            other = self._opposite_provider(task.provider)
            return task.model_copy(update={
                "provider": other, "model": self.config.providers[other].default_model,
                "note": f"{task.note} [automatic independent judge]",
            })
        return task

    def get_effective_tasks(
        self, project_id: str | None = None
    ) -> dict[str, AITaskConfig]:
        """Return all configured tasks with optional per-project overrides applied."""
        return {
            name: self.resolve_task(name, project_id=project_id)
            for name in self.config.tasks.keys()
        }

    def update_task_config(
        self,
        task_name: str,
        provider: str,
        model: str,
        temperature: float | None = None,
        project_slug_or_id: str | None = None,
        save: bool = True,
    ) -> AITaskConfig:
        """Update a task's provider/model globally in YAML or for a specific project in DB."""
        if task_name not in self.config.tasks:
            raise KeyError(
                f"Unknown AI task '{task_name}'. Available tasks: {sorted(self.config.tasks.keys())}"
            )

        normalized = provider.strip().lower()
        if normalized not in ALLOWED_AI_PROVIDERS:
            raise InvalidAIProviderError(
                f"Provider '{provider}' is forbidden. Strict Dual-AI Policy allows ONLY {ALLOWED_AI_PROVIDERS}."
            )

        if project_slug_or_id is not None:
            if self.project_service is None:
                raise RuntimeError("ProjectService is required for per-project AI overrides.")
            self.project_service.set_project_ai_override(
                slug_or_id=project_slug_or_id,
                task_name=task_name,
                provider=normalized,
                model=model,
                temperature=temperature,
            )
            project = self.project_service.get_project(project_slug_or_id)
            return self.resolve_task(task_name, project_id=project.id)

        current = self.config.tasks[task_name]
        updated = AITaskConfig(
            provider=normalized,  # type: ignore[arg-type]
            model=model,
            temperature=temperature if temperature is not None else current.temperature,
            note=current.note,
        )
        self.config.tasks[task_name] = updated
        if save:
            save_ai_routing_config(self.config_path, self.config)
        return updated

    @staticmethod
    def _is_quota_or_capacity_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(
            tok in msg
            for tok in (
                "quota",
                "capacity",
                "429",
                "rate limit",
                "rate_limit",
                "resource_exhausted",
                "too many requests",
            )
        )

    def _cooldown_key(
        self,
        provider: str,
        *,
        operation: Literal["structured", "embeddings"] = "structured",
    ) -> str:
        """Isolate quota cooldowns across auth channels (CLI vs API key) and operations."""
        if operation == "embeddings":
            # Embeddings always use API-key endpoints, independent of CLI subscription quotas.
            return f"{provider}:api_key:embeddings"
        prov_obj = self.providers.get(provider)  # type: ignore[arg-type]
        if isinstance(prov_obj, GeminiProvider):
            channel = prov_obj.auth_mode
        elif isinstance(prov_obj, CodexProvider):
            channel = prov_obj.auth_mode
        else:
            channel = "default"
        return f"{provider}:{channel}:structured"

    def _record_provider_quota_cooldown(
        self,
        provider: str,
        exc: Exception,
        *,
        operation: Literal["structured", "embeddings"] = "structured",
    ) -> None:
        if self._is_quota_or_capacity_error(exc) and self.quota_cooldown_seconds > 0:
            key = self._cooldown_key(provider, operation=operation)
            self._provider_cooldown_until[key] = (
                time.monotonic() + self.quota_cooldown_seconds
            )

    def is_provider_in_cooldown(
        self,
        provider: str,
        *,
        operation: Literal["structured", "embeddings"] = "structured",
    ) -> tuple[bool, float]:
        key = self._cooldown_key(provider, operation=operation)
        until = self._provider_cooldown_until.get(key, 0.0)
        if operation == "structured":
            # Backwards compatibility if a legacy bare provider key was written directly.
            until = max(until, self._provider_cooldown_until.get(provider, 0.0))
        rem = until - time.monotonic()
        return (rem > 0.0, round(max(0.0, rem), 1))

    @contextmanager
    def job_token_budget(
        self, project_id: str, system_job_id: str | None, *, legacy_job_ids: tuple[str, ...] = (),
    ) -> Iterator[None]:
        """Keep all child-stage usage on the same durable billing job, isolated per thread."""
        token = _token_scope.set((project_id, system_job_id, legacy_job_ids) if system_job_id else None)
        try:
            yield
        finally:
            _token_scope.reset(token)

    def billing_job_id(self, project_id: str | None, job_id: str | None) -> str | None:
        scope = _token_scope.get()
        if scope is None:
            return job_id
        if scope[0] != project_id:
            raise ValueError("Cross-project AI token budget scope mismatch.")
        return scope[1]

    @contextmanager
    def reserve_job_tokens(
        self, project_id: str | None, job_id: str | None, estimated_tokens: int,
    ) -> Iterator[None]:
        """Reject the next call using persisted usage plus concurrent reservations, even at $0."""
        job_id = self.billing_job_id(project_id, job_id)
        if not project_id or not job_id or self.project_service is None:
            yield
            return
        estimate = max(0, estimated_tokens)
        scope = _token_scope.get()
        billing_ids = (job_id, *(scope[2] if scope else ()))
        with self._budget_lock:
            with self.project_service.db.session() as session:
                job_type = session.scalar(
                    select(JobORM.job_type).where(
                        JobORM.id == job_id, JobORM.project_id == project_id
                    )
                )
                used = int(session.scalar(
                    select(func.coalesce(func.sum(CostLogORM.tokens_in + CostLogORM.tokens_out), 0))
                    .where(CostLogORM.project_id == project_id, CostLogORM.job_id.in_(billing_ids))
                ) or 0)
            reserved = self._reserved_tokens.get(job_id, 0)
            strategy_job = job_type in {"strategy_pipeline", "strategy_brief"}
            limit = (
                self.settings.max_strategy_ai_tokens
                if strategy_job else self.settings.max_job_ai_tokens
            )
            budget_setting = "MAX_STRATEGY_AI_TOKENS" if strategy_job else "MAX_JOB_AI_TOKENS"
            if used + reserved + estimate > limit:
                self.project_service.record_audit_log(
                    project_id=project_id, job_id=job_id, actor="ai_router",
                    action="ai.token_budget_exceeded", target_type="job", target_id=job_id,
                    details={"used_tokens": used, "reserved_tokens": reserved,
                             "estimated_next_tokens": estimate, "limit_tokens": limit,
                             "budget_setting": budget_setting, "job_type": job_type},
                )
                raise TokenBudgetExceededError(
                    f"Dừng job để bảo vệ hạn mức token: đã dùng {used:,}, "
                    f"dự trù lượt kế {estimate:,}, giới hạn {limit:,} token ({budget_setting})."
                )
            self._reserved_tokens[job_id] = reserved + estimate
        try:
            yield
        finally:
            with self._budget_lock:
                remaining = self._reserved_tokens.get(job_id, 0) - estimate
                if remaining > 0:
                    self._reserved_tokens[job_id] = remaining
                else:
                    self._reserved_tokens.pop(job_id, None)

    @contextmanager
    def reserve_project_budget(
        self,
        project_id: str | None,
        estimated_call_usd: float = 0.0,
        *,
        task_name: str = "ai_call",
        job_id: str | None = None,
    ) -> Iterator[None]:
        """Atomically check spent + in-flight reserved USD before issuing parallel AI/Image calls."""
        if not project_id or self.project_service is None:
            yield
            return

        est = max(0.0, float(estimated_call_usd))
        with self._budget_lock:
            project = self.project_service.get_project(project_id)
            limit = min(project.daily_budget_usd, self.settings.max_daily_usd_budget)
            spent = self.project_service.get_daily_spend_usd(project.id)
            in_flight = self._reserved_usd.get(project.id, 0.0)
            if spent + in_flight >= limit or (spent + in_flight + est > limit and spent + in_flight > 0):
                self.project_service.record_audit_log(
                    project_id=project.id,
                    job_id=job_id,
                    actor="ai_router",
                    action="ai.budget_exceeded",
                    target_type="project",
                    target_id=project.id,
                    details={
                        "task_name": task_name,
                        "daily_spent_usd": spent,
                        "reserved_in_flight_usd": round(in_flight, 6),
                        "estimated_next_call_usd": round(est, 6),
                        "daily_limit_usd": limit,
                    },
                )
                raise BudgetExceededError(
                    f"Daily AI budget exceeded for project '{project.slug}': "
                    f"spent=${spent:.4f} + reserved=${in_flight:.4f} / limit=${limit:.2f}"
                )
            self._reserved_usd[project.id] = in_flight + est

        try:
            yield
        finally:
            with self._budget_lock:
                rem = max(0.0, self._reserved_usd.get(project_id, 0.0) - est)
                if rem <= 1e-9:
                    self._reserved_usd.pop(project_id, None)
                else:
                    self._reserved_usd[project_id] = rem

    def _check_budget_guardrail(self, project_id: str | None) -> None:
        with self.reserve_project_budget(project_id, 0.0):
            return

    def _select_fallback_model(
        self, fallback_provider: AIProviderName, primary_task: AITaskConfig, is_embedding: bool = False
    ) -> str:
        fb_settings = self.config.providers[fallback_provider]
        if is_embedding:
            return fb_settings.embedding_model
        primary_settings = self.config.providers[primary_task.provider]
        if primary_task.model == primary_settings.fast_model:
            return fb_settings.fast_model
        return fb_settings.default_model

    def call_structured_with_usage(
        self,
        task_name: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        project_id: str | None = None,
        job_id: str | None = None,
        writer_provider: str | None = None,
        enable_search: bool = False,
    ) -> tuple[T, AIUsageRecord]:
        """Execute a structured LLM call with atomic budget reservation, quota cooldown & cost logging."""
        job_id = self.billing_job_id(project_id, job_id)
        prompt_chars = len(system_prompt) + len(user_prompt)
        if prompt_chars > self.settings.max_ai_prompt_chars:
            raise TokenBudgetExceededError(
                f"Prompt quá lớn ({prompt_chars:,} ký tự / {self.settings.max_ai_prompt_chars:,}); "
                "dừng thay vì cắt mất nội dung hoặc gửi ngữ cảnh quá lớn."
            )
        task_cfg = self.resolve_task(task_name, project_id=project_id)
        if task_name == "stage20_qa_judge" and writer_provider:
            task_cfg = self._independent_judge_config(task_cfg, writer_provider)
        est_in = estimate_tokens(f"{system_prompt}\n{user_prompt}")
        est_usd = estimate_usd(task_cfg.model, est_in, 1200)

        # CLI sessions include provider instructions beyond the application prompt.
        cli_overhead = 20000 if self._any_cli_account_active() else 0
        with self.reserve_job_tokens(project_id, job_id, est_in + cli_overhead + 12000), self.reserve_project_budget(
            project_id, est_usd, task_name=task_name, job_id=job_id
        ):
            if project_id and self.project_service is not None:
                self.project_service.record_audit_log(
                    project_id=project_id, job_id=job_id, actor="ai_router",
                    action="ai.call_started", target_type="ai_task", target_id=task_name,
                    details={"task_name": task_name, "prompt_chars": prompt_chars,
                             "provider": task_cfg.provider, "model": task_cfg.model},
                )
            primary_provider = self.providers[task_cfg.provider]
            in_cooldown, rem_sec = self.is_provider_in_cooldown(task_cfg.provider)

            try:
                if in_cooldown:
                    raise AIRetryableError(
                        f"Provider '{task_cfg.provider}' đang tạm nghỉ backpressure ({rem_sec}s còn lại) do lỗi quota/capacity trước đó."
                    )
                call_kwargs: dict[str, object] = {
                    "model": task_cfg.model,
                    "system_prompt": system_prompt,
                    "user_prompt": user_prompt,
                    "response_model": response_model,
                    "temperature": task_cfg.temperature,
                }
                if enable_search and isinstance(primary_provider, GeminiProvider):
                    call_kwargs["enable_search"] = True
                result, usage = primary_provider.call_structured(**call_kwargs)  # type: ignore[arg-type]
            except (AIRetryableError, AIRouterError) as primary_exc:
                if not in_cooldown:
                    self._record_provider_quota_cooldown(task_cfg.provider, primary_exc)
                if not self.config.default_fallback_enabled:
                    raise
                if task_name == "stage20_qa_judge" and self.config.qa_independence_policy == "strict_block":
                    raise
                fb_name = self._opposite_provider(task_cfg.provider)
                fb_model = self._select_fallback_model(fb_name, task_cfg, is_embedding=False)
                logger.warning(
                    "AI task '%s' failed on %s (%s); falling back to %s (%s).",
                    task_name,
                    task_cfg.provider,
                    primary_exc,
                    fb_name,
                    fb_model,
                )
                fb_provider = self.providers[fb_name]
                fb_in_cd, fb_rem = self.is_provider_in_cooldown(fb_name)
                try:
                    if fb_in_cd:
                        raise AIRetryableError(
                            f"Fallback provider '{fb_name}' cũng đang trong thời gian backpressure ({fb_rem}s)."
                        )
                    fb_kwargs: dict[str, object] = {
                        "model": fb_model,
                        "system_prompt": system_prompt,
                        "user_prompt": user_prompt,
                        "response_model": response_model,
                        "temperature": task_cfg.temperature,
                    }
                    if enable_search and isinstance(fb_provider, GeminiProvider):
                        fb_kwargs["enable_search"] = True
                    result, usage = fb_provider.call_structured(**fb_kwargs)  # type: ignore[arg-type]
                except (AIRetryableError, AIRouterError) as fb_exc:
                    if not fb_in_cd:
                        self._record_provider_quota_cooldown(fb_name, fb_exc)
                    if project_id and self.project_service is not None:
                        self.project_service.record_audit_log(
                            project_id=project_id,
                            job_id=job_id,
                            actor="ai_router",
                            action="ai.call_failed_all_providers",
                            target_type="ai_task",
                            target_id=task_name,
                            details={
                                "primary_provider": task_cfg.provider,
                                "primary_model": task_cfg.model,
                                "primary_error": str(primary_exc),
                                "fallback_provider": fb_name,
                                "fallback_model": fb_model,
                                "fallback_error": str(fb_exc),
                                "quota_exhausted": (
                                    self._is_quota_or_capacity_error(primary_exc)
                                    or self._is_quota_or_capacity_error(fb_exc)
                                ),
                            },
                        )
                    raise AIRouterError(
                        f"Primary AI ({task_cfg.provider}/{task_cfg.model}) failed: {primary_exc} "
                        f"| Fallback AI ({fb_name}/{fb_model}) failed: {fb_exc}"
                    ) from fb_exc
                usage.fallback_used = True
                if project_id and self.project_service is not None:
                    self.project_service.record_audit_log(
                        project_id=project_id,
                        job_id=job_id,
                        actor="ai_router",
                        action="ai.fallback_triggered",
                        target_type="ai_task",
                        target_id=task_name,
                        details={
                            "primary_provider": task_cfg.provider,
                            "primary_model": task_cfg.model,
                            "fallback_provider": fb_name,
                            "fallback_model": fb_model,
                            "reason": str(primary_exc),
                        },
                    )

            self.last_usage = usage
            if project_id and self.project_service is not None:
                self.project_service.record_cost_log(
                    project_id=project_id,
                    task_name=task_name,
                    usage=usage,
                    job_id=job_id,
                )
            if project_id and self.project_service is not None:
                self.project_service.record_audit_log(
                    project_id=project_id, job_id=job_id, actor="ai_router",
                    action="ai.call_completed", target_type="ai_task", target_id=task_name,
                    details={"task_name": task_name, "tokens_in": usage.tokens_in,
                             "tokens_out": usage.tokens_out, "latency_ms": usage.latency_ms},
                )
            return result, usage

    def call_structured(
        self,
        task_name: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        job_id: str | None = None,
        project_id: str | None = None,
    ) -> T:
        """Primary public API matching Module 0 spec: returns validated Pydantic model."""
        result, _usage = self.call_structured_with_usage(
            task_name=task_name,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=response_model,
            project_id=project_id,
            job_id=job_id,
        )
        return result

    def _any_cli_account_active(self) -> bool:
        g = self.providers.get("gemini")
        c = self.providers.get("codex")
        return (
            (isinstance(g, GeminiProvider) and g.auth_mode == "antigravity")
            or (isinstance(c, CodexProvider) and c.auth_mode == "chatgpt")
        )

    def _embedding_cache_path(self) -> Path:
        return self.settings.cache_dir / "embeddings" / "vectors.sqlite"

    def _read_cached_embeddings(
        self, provider: str, model: str, text_hashes: list[str]
    ) -> dict[str, list[float]]:
        if not self.embedding_cache_enabled or not text_hashes:
            return {}
        db_path = self._embedding_cache_path()
        if not db_path.is_file():
            return {}
        found: dict[str, list[float]] = {}
        try:
            with self._embed_cache_lock:
                with sqlite3.connect(db_path, timeout=5.0) as conn:
                    for start in range(0, len(text_hashes), 400):
                        chunk = text_hashes[start : start + 400]
                        placeholders = ",".join("?" for _ in chunk)
                        rows = conn.execute(
                            f"SELECT text_hash, vector_json FROM embedding_cache "
                            f"WHERE provider = ? AND model = ? AND text_hash IN ({placeholders})",
                            [provider, model, *chunk],
                        ).fetchall()
                        for th, vec_json in rows:
                            try:
                                parsed = json.loads(vec_json)
                                if isinstance(parsed, list) and parsed:
                                    found[str(th)] = [float(x) for x in parsed]
                            except Exception:
                                continue
        except Exception as exc:
            logger.debug("Embedding cache read skipped (%s): %s", db_path, exc)
        return found

    def _write_cached_embeddings(
        self, provider: str, model: str, items: dict[str, list[float]]
    ) -> None:
        if not self.embedding_cache_enabled or not items:
            return
        db_path = self._embedding_cache_path()
        try:
            with self._embed_cache_lock:
                db_path.parent.mkdir(parents=True, exist_ok=True)
                now = time.time()
                with sqlite3.connect(db_path, timeout=5.0) as conn:
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS embedding_cache (
                            provider TEXT NOT NULL,
                            model TEXT NOT NULL,
                            text_hash TEXT NOT NULL,
                            vector_json TEXT NOT NULL,
                            updated_at REAL NOT NULL,
                            PRIMARY KEY (provider, model, text_hash)
                        )
                        """
                    )
                    conn.executemany(
                        """
                        INSERT OR REPLACE INTO embedding_cache
                        (provider, model, text_hash, vector_json, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        [
                            (
                                provider,
                                model,
                                th,
                                json.dumps(vec, separators=(",", ":")),
                                now,
                            )
                            for th, vec in items.items()
                        ],
                    )
                    conn.commit()
        except Exception as exc:
            logger.debug("Embedding cache write skipped (%s): %s", db_path, exc)

    def _embed_provider_with_cache(
        self,
        provider_name: AIProviderName,
        model: str,
        texts: list[str],
    ) -> tuple[list[list[float]], AIUsageRecord, bool]:
        """Embed texts via a single provider with per-text disk cache & partial-batch persistence."""
        if not texts:
            return [], AIUsageRecord(provider=provider_name, model=model), True

        provider = self.providers[provider_name]
        if not self.embedding_cache_enabled:
            in_cd, rem = self.is_provider_in_cooldown(provider_name, operation="embeddings")
            if in_cd:
                raise AIRetryableError(
                    f"Embedding provider '{provider_name}' đang tạm nghỉ backpressure ({rem}s còn lại) do lỗi quota/capacity trước đó."
                )
            vectors, usage = provider.embed_texts(model=model, texts=texts)
            return vectors, usage, False

        hashes = [hashlib.sha256(t.encode("utf-8")).hexdigest() for t in texts]
        unique_hashes = list(dict.fromkeys(hashes))
        cached = self._read_cached_embeddings(provider_name, model, unique_hashes)

        missing_pairs: list[tuple[str, str]] = []
        seen_missing: set[str] = set()
        for h, text in zip(hashes, texts):
            if h not in cached and h not in seen_missing:
                seen_missing.add(h)
                missing_pairs.append((h, text))

        if not missing_pairs:
            return (
                [cached[h] for h in hashes],
                AIUsageRecord(
                    provider=provider_name,
                    model=model,
                    tokens_in=0,
                    tokens_out=0,
                    estimated_usd=0.0,
                    latency_ms=1,
                ),
                True,
            )

        in_cd, rem = self.is_provider_in_cooldown(provider_name, operation="embeddings")
        if in_cd:
            raise AIRetryableError(
                f"Embedding provider '{provider_name}' đang tạm nghỉ backpressure ({rem}s còn lại) do lỗi quota/capacity trước đó."
            )

        batch_size = max(1, int(self.embedding_batch_size))
        total_tokens_in = 0
        total_usd = 0.0
        total_latency_ms = 0
        for start in range(0, len(missing_pairs), batch_size):
            batch = missing_pairs[start : start + batch_size]
            batch_texts = [txt for _, txt in batch]
            batch_vecs, batch_usage = provider.embed_texts(model=model, texts=batch_texts)
            if len(batch_vecs) != len(batch):
                raise AIRouterError(
                    f"Embedding provider '{provider_name}' returned {len(batch_vecs)} vectors for {len(batch)} texts."
                )
            newly_cached = {h: vec for (h, _), vec in zip(batch, batch_vecs)}
            cached.update(newly_cached)
            self._write_cached_embeddings(provider_name, model, newly_cached)
            total_tokens_in += int(batch_usage.tokens_in)
            total_usd += float(batch_usage.estimated_usd)
            total_latency_ms += int(batch_usage.latency_ms)

        usage = AIUsageRecord(
            provider=provider_name,
            model=model,
            tokens_in=total_tokens_in,
            tokens_out=0,
            estimated_usd=round(total_usd, 6),
            latency_ms=max(1, total_latency_ms),
        )
        return [cached[h] for h in hashes], usage, False

    def embed_texts_with_meta(
        self,
        texts: list[str],
        project_id: str | None = None,
        job_id: str | None = None,
    ) -> tuple[list[list[float]], dict[str, Any]]:
        """Generate embeddings and return `(vectors, metadata)` flagging degraded lexical fallback."""
        job_id = self.billing_job_id(project_id, job_id)
        task_cfg = self.resolve_task("embeddings", project_id=project_id)
        est_in = sum(estimate_tokens(t) for t in texts)
        est_usd = estimate_usd(task_cfg.model, est_in, 0)

        with self.reserve_job_tokens(project_id, job_id, est_in), self.reserve_project_budget(
            project_id, est_usd, task_name="embeddings", job_id=job_id
        ):
            primary_was_in_cd, _ = self.is_provider_in_cooldown(
                task_cfg.provider, operation="embeddings"
            )
            fully_cached = False
            try:
                vectors, usage, fully_cached = self._embed_provider_with_cache(
                    task_cfg.provider, task_cfg.model, texts
                )
            except (AIRetryableError, AIRouterError) as primary_exc:
                if not primary_was_in_cd:
                    self._record_provider_quota_cooldown(
                        task_cfg.provider, primary_exc, operation="embeddings"
                    )
                if not self.config.default_fallback_enabled:
                    if self._any_cli_account_active():
                        logger.warning(
                            "Embeddings unavailable in CLI account mode (%s); using local lexical vectors.",
                            primary_exc,
                        )
                        meta = {
                            "mode": "lexical_fallback",
                            "provider": "local_lexical",
                            "model": "lexical_hash_v1",
                            "degraded": True,
                        }
                        self.last_embedding_meta = meta
                        return build_lexical_vectors(texts), meta
                    raise
                fb_name = self._opposite_provider(task_cfg.provider)
                fb_model = self._select_fallback_model(fb_name, task_cfg, is_embedding=True)
                logger.warning(
                    "Embeddings failed on %s (%s); falling back to %s (%s).",
                    task_cfg.provider,
                    primary_exc,
                    fb_name,
                    fb_model,
                )
                fb_was_in_cd, _ = self.is_provider_in_cooldown(
                    fb_name, operation="embeddings"
                )
                try:
                    vectors, usage, fully_cached = self._embed_provider_with_cache(
                        fb_name, fb_model, texts
                    )
                except (AIRetryableError, AIRouterError) as fb_exc:
                    if not fb_was_in_cd:
                        self._record_provider_quota_cooldown(
                            fb_name, fb_exc, operation="embeddings"
                        )
                    if self._any_cli_account_active():
                        logger.warning(
                            "Both AI embedding providers unavailable in CLI account mode; "
                            "falling back to deterministic local lexical vectors."
                        )
                        meta = {
                            "mode": "lexical_fallback",
                            "provider": "local_lexical",
                            "model": "lexical_hash_v1",
                            "degraded": True,
                        }
                        self.last_embedding_meta = meta
                        return build_lexical_vectors(texts), meta
                    raise AIRouterError(
                        f"Primary embeddings ({task_cfg.provider}/{task_cfg.model}) failed: {primary_exc} "
                        f"| Fallback embeddings ({fb_name}/{fb_model}) failed: {fb_exc}"
                    ) from fb_exc
                usage.fallback_used = True
                if project_id and self.project_service is not None:
                    self.project_service.record_audit_log(
                        project_id=project_id,
                        job_id=job_id,
                        actor="ai_router",
                        action="ai.fallback_triggered",
                        target_type="ai_task",
                        target_id="embeddings",
                        details={
                            "primary_provider": task_cfg.provider,
                            "fallback_provider": fb_name,
                            "reason": str(primary_exc),
                        },
                    )

            self.last_usage = usage
            if project_id and self.project_service is not None and not fully_cached:
                self.project_service.record_cost_log(
                    project_id=project_id,
                    task_name="embeddings",
                    usage=usage,
                    job_id=job_id,
                )
            meta = {
                "mode": "semantic",
                "provider": usage.provider,
                "model": usage.model,
                "degraded": False,
                "cached": fully_cached,
            }
            self.last_embedding_meta = meta
            return vectors, meta

    def embed_texts(
        self,
        texts: list[str],
        project_id: str | None = None,
        job_id: str | None = None,
    ) -> list[list[float]]:
        """Generate embeddings routed via `embeddings` task with Dual-AI & CLI-account lexical fallback."""
        vectors, _meta = self.embed_texts_with_meta(
            texts, project_id=project_id, job_id=job_id
        )
        return vectors

    def health_check(self) -> list[HealthCheckResult]:
        """Run health checks on both Gemini and Codex providers."""
        return [
            self.providers["gemini"].health_check(
                self.config.providers["gemini"].default_model
            ),
            self.providers["codex"].health_check(
                self.config.providers["codex"].default_model
            ),
        ]
