"""TTL-based Local Disk Cache with strict shared vs per-project namespace isolation."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class DiskCache:
    """JSON disk cache stored in `data/.cache/{connector_name}/[scope_id]/`."""

    def __init__(self, cache_root: Path) -> None:
        self.cache_root = Path(cache_root)
        self.cache_root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _hash_key(connector_name: str, method: str, params: dict[str, Any], scope_id: str | None) -> str:
        canonical = json.dumps(
            {
                "connector": connector_name,
                "scope": scope_id or "__shared__",
                "method": method,
                "params": params,
            },
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _entry_path(
        self,
        connector_name: str,
        method: str,
        params: dict[str, Any],
        scope_id: str | None = None,
    ) -> Path:
        digest = self._hash_key(connector_name, method, params, scope_id)
        if scope_id:
            return self.cache_root / connector_name / scope_id / f"{digest}.json"
        return self.cache_root / connector_name / f"{digest}.json"

    def get(
        self,
        connector_name: str,
        method: str,
        params: dict[str, Any],
        scope_id: str | None = None,
        now_ts: float | None = None,
    ) -> tuple[bool, Any]:
        path = self._entry_path(connector_name, method, params, scope_id=scope_id)
        if not path.exists():
            return False, None

        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            path.unlink(missing_ok=True)
            return False, None

        current = now_ts if now_ts is not None else time.time()
        expires_at = float(raw.get("expires_at", 0.0))
        if current >= expires_at:
            path.unlink(missing_ok=True)
            return False, None

        return True, raw.get("value")

    def set(
        self,
        connector_name: str,
        method: str,
        params: dict[str, Any],
        value: Any,
        ttl_seconds: float,
        scope_id: str | None = None,
        now_ts: float | None = None,
    ) -> Path | None:
        if ttl_seconds <= 0:
            return None

        path = self._entry_path(connector_name, method, params, scope_id=scope_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        current = now_ts if now_ts is not None else time.time()
        payload = {
            "connector": connector_name,
            "method": method,
            "scope": scope_id or "__shared__",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": current + ttl_seconds,
            "value": value,
        }
        tmp_path = path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        tmp_path.replace(path)
        return path

    def clear(self, connector_name: str | None = None, scope_id: str | None = None) -> int:
        target = self.cache_root
        if connector_name:
            target = target / connector_name
            if scope_id:
                target = target / scope_id
        if not target.exists():
            return 0
        removed = 0
        for file_path in target.rglob("*.json"):
            file_path.unlink(missing_ok=True)
            removed += 1
        return removed
