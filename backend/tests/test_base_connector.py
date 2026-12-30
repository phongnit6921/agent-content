"""Tests for BaseConnector Disk Cache (TTL + project isolation) and Exponential Backoff Retry."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from src.clients.base import BaseConnector
from src.core.exceptions import ConnectorRetryableError
from src.models.common import HealthCheckResult
from src.utils.cache import DiskCache


class LocalTestConnector(BaseConnector):
    connector_name = "gsc"
    cache_scope = "project"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.call_count = 0

    def fetch_value(self, key: str) -> dict[str, Any]:
        def _produce() -> dict[str, Any]:
            self.call_count += 1
            return {
                "project": self.project_id,
                "key": key,
                "invocation": self.call_count,
            }

        return self._cached_call("fetch_value", {"key": key}, _produce)

    def health_check(self) -> HealthCheckResult:
        return HealthCheckResult(
            component="gsc", category="connector", mode=self.mode, status="OK", detail="ok"
        )


def test_disk_cache_ttl_hit_and_expiration(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path / ".cache")
    cache.set(
        connector_name="dataforseo",
        method="get_serp_top10",
        params={"kw": "seo"},
        value={"rank1": "https://a.com"},
        ttl_seconds=60.0,
        now_ts=1000.0,
    )

    hit, val = cache.get(
        connector_name="dataforseo",
        method="get_serp_top10",
        params={"kw": "seo"},
        now_ts=1030.0,
    )
    assert hit is True
    assert val == {"rank1": "https://a.com"}

    # After TTL expiry
    hit_expired, val_expired = cache.get(
        connector_name="dataforseo",
        method="get_serp_top10",
        params={"kw": "seo"},
        now_ts=1065.0,
    )
    assert hit_expired is False
    assert val_expired is None


def test_project_scoped_cache_isolation(tmp_path: Path) -> None:
    cache_dir = tmp_path / ".cache"
    conn_a = LocalTestConnector(
        mode="direct_api", cache_dir=cache_dir, cache_ttl_hours=24, project_id="proj-a"
    )
    conn_b = LocalTestConnector(
        mode="direct_api", cache_dir=cache_dir, cache_ttl_hours=24, project_id="proj-b"
    )

    # First call populates cache; second call hits cache
    res_a1 = conn_a.fetch_value("2026-12")
    res_a2 = conn_a.fetch_value("2026-12")
    assert res_a1 == res_a2
    assert conn_a.call_count == 1

    # Project B querying identical key MUST NOT receive Project A's cached value
    res_b1 = conn_b.fetch_value("2026-12")
    assert res_b1["project"] == "proj-b"
    assert conn_b.call_count == 1


def test_exponential_backoff_retry_on_429_and_5xx(tmp_path: Path) -> None:
    slept: list[float] = []
    conn = LocalTestConnector(
        mode="direct_api",
        cache_dir=tmp_path / ".cache",
        max_attempts=3,
        backoff_base_seconds=2.0,
        sleep_fn=slept.append,
    )

    attempts = {"n": 0}
    req = httpx.Request("GET", "https://api.example.com/test")

    def flaky_call() -> str:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise httpx.HTTPStatusError(
                "Too Many Requests",
                request=req,
                response=httpx.Response(429, request=req),
            )
        if attempts["n"] == 2:
            raise httpx.HTTPStatusError(
                "Service Unavailable",
                request=req,
                response=httpx.Response(503, request=req),
            )
        return "SUCCESS_ON_3RD_TRY"

    result = conn._with_retry(flaky_call)
    assert result == "SUCCESS_ON_3RD_TRY"
    assert attempts["n"] == 3
    assert slept == [2.0, 4.0]


def test_retry_stops_after_max_attempts_and_does_not_retry_400(tmp_path: Path) -> None:
    slept: list[float] = []
    conn = LocalTestConnector(
        mode="direct_api",
        cache_dir=tmp_path / ".cache",
        max_attempts=3,
        backoff_base_seconds=2.0,
        sleep_fn=slept.append,
    )

    # Exhaust all 3 attempts on ConnectorRetryableError
    with pytest.raises(ConnectorRetryableError):
        conn._with_retry(lambda: (_ for _ in ()).throw(ConnectorRetryableError("502")))
    assert slept == [2.0, 4.0]

    # HTTP 400 Bad Request must NOT retry
    slept.clear()
    req = httpx.Request("GET", "https://api.example.com/bad")
    with pytest.raises(httpx.HTTPStatusError):
        conn._with_retry(
            lambda: (_ for _ in ()).throw(
                httpx.HTTPStatusError(
                    "Bad Request",
                    request=req,
                    response=httpx.Response(400, request=req),
                )
            )
        )
    assert slept == []
