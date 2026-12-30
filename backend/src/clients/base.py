"""BaseConnector providing Disk Cache (TTL), Exponential Backoff Retry, and Mode routing."""

from __future__ import annotations

import asyncio
import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Literal, TypeVar

import httpx

from src.clients.mcp_bridge import MCPBridge
from src.core.exceptions import ConnectorError, ConnectorRetryableError
from src.models.common import ConnectorMode, ConnectorName, HealthCheckResult
from src.utils.cache import DiskCache

logger = logging.getLogger(__name__)
T = TypeVar("T")


class BaseConnector(ABC):
    """Abstract base class for all 6 Shared Connectors in Module 0."""

    connector_name: ConnectorName
    cache_scope: Literal["shared", "project"] = "project"

    def __init__(
        self,
        mode: ConnectorMode = "direct_api",
        cache_dir: Path | None = None,
        cache_ttl_hours: float = 24.0,
        project_id: str | None = None,
        project_slug: str | None = None,
        config: dict[str, Any] | None = None,
        credentials: dict[str, Any] | None = None,
        mcp_bridge: MCPBridge | None = None,
        max_attempts: int = 3,
        backoff_base_seconds: float = 2.0,
        sleep_fn: Callable[[float], None] | None = None,
        async_sleep_fn: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self.mode: ConnectorMode = mode
        self.cache_ttl_hours = cache_ttl_hours
        self.project_id = project_id
        self.project_slug = project_slug
        self.config: dict[str, Any] = config or {}
        self.credentials: dict[str, Any] = credentials or {}
        self.mcp_bridge = mcp_bridge
        self.max_attempts = max(1, max_attempts)
        self.backoff_base_seconds = backoff_base_seconds
        self._sleep_fn = sleep_fn or time.sleep
        self._async_sleep_fn = async_sleep_fn or asyncio.sleep
        self.cache = DiskCache(cache_dir) if cache_dir is not None else None
        self.retry_delays_recorded: list[float] = []

    def _effective_scope_id(self) -> str | None:
        if self.cache_scope == "project":
            return self.project_id or self.project_slug or "__default_project__"
        return None

    @staticmethod
    def _is_retryable_error(exc: Exception) -> bool:
        if isinstance(exc, ConnectorRetryableError):
            return True
        if isinstance(exc, (httpx.TimeoutException, httpx.NetworkError)):
            return True
        if isinstance(exc, httpx.HTTPStatusError):
            code = exc.response.status_code
            return code == 429 or 500 <= code < 600
        return False

    def _with_retry(self, fn: Callable[[], T]) -> T:
        """Execute `fn` with exponential backoff (2s, 4s, 8s) on 429/5xx/transient errors."""
        last_exc: Exception | None = None
        for attempt in range(self.max_attempts):
            try:
                return fn()
            except Exception as exc:
                last_exc = exc
                if not self._is_retryable_error(exc) or attempt >= self.max_attempts - 1:
                    raise
                delay = self.backoff_base_seconds * (2 ** attempt)
                self.retry_delays_recorded.append(delay)
                logger.warning(
                    "Connector '%s' transient error (attempt %d/%d): %s. Retrying in %.1fs...",
                    self.connector_name,
                    attempt + 1,
                    self.max_attempts,
                    exc,
                    delay,
                )
                self._sleep_fn(delay)
        assert last_exc is not None
        raise last_exc

    async def _with_retry_async(self, fn: Callable[[], Awaitable[T]]) -> T:
        """Async exponential backoff retry (2s, 4s, 8s) on 429/5xx/transient errors."""
        last_exc: Exception | None = None
        for attempt in range(self.max_attempts):
            try:
                return await fn()
            except Exception as exc:
                last_exc = exc
                if not self._is_retryable_error(exc) or attempt >= self.max_attempts - 1:
                    raise
                delay = self.backoff_base_seconds * (2 ** attempt)
                self.retry_delays_recorded.append(delay)
                logger.warning(
                    "Connector '%s' async transient error (attempt %d/%d): %s. Retrying in %.1fs...",
                    self.connector_name,
                    attempt + 1,
                    self.max_attempts,
                    exc,
                    delay,
                )
                await self._async_sleep_fn(delay)
        assert last_exc is not None
        raise last_exc

    def _cached_call(
        self,
        method_name: str,
        params: dict[str, Any],
        producer: Callable[[], Any],
        ttl_hours: float | None = None,
        bypass_cache: bool = False,
    ) -> Any:
        """Read from Local Disk Cache if valid; otherwise run `producer` and store."""
        effective_ttl = self.cache_ttl_hours if ttl_hours is None else ttl_hours
        scope_id = self._effective_scope_id()
        cache_params = {"mode": self.mode, **params}

        if not bypass_cache and self.cache is not None and effective_ttl > 0:
            hit, cached_val = self.cache.get(
                connector_name=self.connector_name,
                method=method_name,
                params=cache_params,
                scope_id=scope_id,
            )
            if hit:
                return cached_val

        value = producer()

        if self.cache is not None and effective_ttl > 0:
            self.cache.set(
                connector_name=self.connector_name,
                method=method_name,
                params=cache_params,
                value=value,
                ttl_seconds=effective_ttl * 3600.0,
                scope_id=scope_id,
            )
        return value

    def _call_mcp(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        if self.mcp_bridge is None:
            raise ConnectorError(
                f"Connector '{self.connector_name}' is in 'mcp' mode but no MCPBridge is attached."
            )
        return self._with_retry(
            lambda: self.mcp_bridge.call_tool(self.connector_name, tool_name, arguments)  # type: ignore[union-attr]
        )

    @abstractmethod
    def health_check(self) -> HealthCheckResult:
        """Inspect connector readiness and return standardized HealthCheckResult."""
