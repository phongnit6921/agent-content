"""Serialize project strategy edits and manual queue creation within the local API worker."""
from __future__ import annotations
from pathlib import Path
import threading
_guard = threading.Lock()
_locks: dict[str, threading.RLock] = {}

def strategy_lock(workspace: Path):
    key = str(workspace.resolve()).casefold()
    with _guard:
        return _locks.setdefault(key, threading.RLock())
