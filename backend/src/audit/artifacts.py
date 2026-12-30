"""Bounded immutable artifact cache for URL tables and frequent progress/dashboard reads."""
from functools import lru_cache
from pathlib import Path
from src.models.monitoring import TechAuditArtifact


@lru_cache(maxsize=2)
def _parse(path: str, modified_ns: int, size: int):
    return TechAuditArtifact.model_validate_json(Path(path).read_text(encoding="utf-8"))


def load_audit_artifact(path: Path):
    stat = path.stat()
    artifact = _parse(str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    # Finding workflow is projected from SQLite per request. Never mutate the cached graph.
    return artifact.model_copy(update={"issues": [issue.model_copy() for issue in artifact.issues]})
