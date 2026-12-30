"""Background task executor & realtime SSE event hub for FastAPI (Module 5)."""

from __future__ import annotations

import logging
import threading
from collections import defaultdict, deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


class JobEventHub:
    """Thread-safe in-memory event ring buffer + condition notifier for SSE streaming."""

    def __init__(self, max_events_per_job: int = 200) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._events: dict[str, deque[dict[str, Any]]] = defaultdict(
            lambda: deque(maxlen=max_events_per_job)
        )
        self._seq: dict[str, int] = defaultdict(int)

    def publish(self, job_id: str, event_type: str, data: dict[str, Any]) -> dict[str, Any]:
        with self._cond:
            self._seq[job_id] += 1
            payload = {
                "seq": self._seq[job_id],
                "event": event_type,
                "job_id": job_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": data,
            }
            self._events[job_id].append(payload)
            self._cond.notify_all()
            return payload

    def get_since(self, job_id: str, last_seq: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            return [ev for ev in self._events.get(job_id, ()) if ev["seq"] > last_seq]

    def wait_for_events(
        self, job_id: str, last_seq: int = 0, timeout: float = 1.0
    ) -> list[dict[str, Any]]:
        with self._cond:
            pending = [ev for ev in self._events.get(job_id, ()) if ev["seq"] > last_seq]
            if pending:
                return pending
            self._cond.wait(timeout=timeout)
            return [ev for ev in self._events.get(job_id, ()) if ev["seq"] > last_seq]


class BackgroundTaskRunner:
    """Executes long-running SEO Agent pipelines asynchronously with atomic duplicate-key protection (`F08`)."""

    def __init__(self, max_workers: int = 4) -> None:
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="seo-agent-bg"
        )
        self._lock = threading.Lock()
        self._futures: dict[str, Future[Any]] = {}
        self._active_keys: set[str] = set()
        self.events = JobEventHub()

    def submit(
        self,
        key: str,
        fn: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> Future[Any]:
        """Atomically claim `key` and submit `fn`; if `key` is already running, return a rejected duplicate Future."""
        with self._lock:
            existing = self._futures.get(key)
            if key in self._active_keys or (existing is not None and not existing.done()):
                dup_future: Future[Any] = Future()
                dup_future.set_result(None)
                logger.warning(
                    "Rejected duplicate background task submission for active key '%s'.",
                    key,
                )
                return dup_future

            self._active_keys.add(key)

            def _wrapped() -> Any:
                try:
                    return fn(*args, **kwargs)
                except Exception as exc:  # pragma: no cover - surfaced via DB/event hub
                    logger.exception("Background task '%s' failed: %s", key, exc)
                    self.events.publish(
                        key,
                        "task_error",
                        {"error": str(exc)},
                    )
                    return None
                finally:
                    with self._lock:
                        self._active_keys.discard(key)

            future = self._executor.submit(_wrapped)
            self._futures[key] = future
            return future

    def is_running(self, key: str) -> bool:
        with self._lock:
            if key in self._active_keys:
                return True
            fut = self._futures.get(key)
            return bool(fut is not None and not fut.done())

    def has_running_prefix(self, prefix: str) -> bool:
        with self._lock:
            for k in self._active_keys:
                if k.startswith(prefix):
                    return True
            return any(
                k.startswith(prefix) and not f.done()
                for k, f in self._futures.items()
            )

    def wait_all(self, timeout: float = 30.0) -> None:
        with self._lock:
            futs = list(self._futures.values())
        for fut in futs:
            try:
                fut.result(timeout=timeout)
            except Exception:
                pass

    def shutdown(self, wait: bool = False) -> None:
        self._executor.shutdown(wait=wait, cancel_futures=not wait)
