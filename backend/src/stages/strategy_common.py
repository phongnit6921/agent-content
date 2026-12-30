"""Shared runtime context and artifact paths for Module 1 (Strategy Agent) stages."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from src.clients.ai_router import AIRouter
from src.clients.factory import ConnectorFactory
from src.core.config import Settings
from src.core.project_service import ProjectService
from src.models.context import SourceContext
from src.models.project import ProjectRead

ARTIFACT_INVENTORY = "01_inventory.json"
ARTIFACT_TOPICAL_MAP_DRAFT = "02_topical_map_draft.json"
ARTIFACT_MASTER_KEYWORDS = "03_master_keywords.json"
ARTIFACT_KEYWORD_GROUPS = "04_keyword_groups.json"
ARTIFACT_TOPICAL_MAP_MERGED = "05_topical_map_merged.json"
ARTIFACT_ROADMAP_JSON = "06_roadmap_and_links.json"
ARTIFACT_ROADMAP_CSV = "06_roadmap_export.csv"
BRIEFS_SUBDIR = "07_briefs"

STRATEGY_STAGES_META: dict[int, dict[str, str]] = {
    1: {"name": "Inventory & GSC", "artifact": ARTIFACT_INVENTORY},
    2: {"name": "Topical Map (AI)", "artifact": ARTIFACT_TOPICAL_MAP_DRAFT},
    3: {"name": "Bộ từ khóa (Autocomplete / API + GSC)", "artifact": ARTIFACT_MASTER_KEYWORDS},
    4: {"name": "Gom nhóm SERP / Embedding & Intent", "artifact": ARTIFACT_KEYWORD_GROUPS},
    5: {"name": "Chống ăn thịt từ khóa", "artifact": ARTIFACT_TOPICAL_MAP_MERGED},
    6: {"name": "Internal Links & Roadmap", "artifact": ARTIFACT_ROADMAP_JSON},
}


@dataclass
class StrategyRuntime:
    """Dependency bundle isolated to a single `project_id`."""

    settings: Settings
    project: ProjectRead
    project_service: ProjectService
    ai_router: AIRouter
    connector_factory: ConnectorFactory
    job_id: str | None = None
    progress_callback: Callable[[int, str, str], None] | None = None

    def report_progress(
        self,
        stage_num: int,
        message: str,
        level: str = "info",
        stage_progress: float | None = None,
    ) -> None:
        """Emit live sub-step progress to the active strategy pipeline tracker."""
        if self.progress_callback is not None:
            try:
                if stage_progress is not None:
                    self.progress_callback(stage_num, message, level, stage_progress)
                else:
                    self.progress_callback(stage_num, message, level)
            except TypeError:
                try:
                    self.progress_callback(stage_num, message, level)
                except Exception:
                    pass
            except Exception:
                pass

    @property
    def workspace_dir(self) -> Path:
        return self.project_service.project_workspace_dir(self.project.slug)

    def artifact_path(self, filename: str) -> Path:
        return self.workspace_dir / filename

    @property
    def briefs_dir(self) -> Path:
        path = self.workspace_dir / BRIEFS_SUBDIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def source_context_path(self) -> Path:
        return self.workspace_dir / "source_context.yaml"

    def load_source_context(self) -> SourceContext:
        """Load and validate `data/projects/{slug}/source_context.yaml` with project defaults."""
        path = self.source_context_path
        raw: dict = {}
        if path.exists():
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

        # Always enforce isolation defaults from the authoritative ProjectRead record
        raw.setdefault("project_id", self.project.id)
        raw.setdefault("project_slug", self.project.slug)
        raw.setdefault("business_name", self.project.name)
        raw.setdefault("domain", self.project.domain)
        raw.setdefault("language", self.project.language)
        raw.setdefault("country_code", self.project.country_code)
        raw.setdefault("location_code", self.project.location_code)

        ctx = SourceContext.model_validate(raw)
        # Guarantee project_id / slug alignment
        ctx.project_id = self.project.id
        ctx.project_slug = self.project.slug
        return ctx


def is_openai_embedding_meta(emb_meta: Any) -> bool:
    """Return True when live semantic embeddings came from OpenAI (`text-embedding-3-*` / `codex`)."""
    if not isinstance(emb_meta, dict):
        return False
    if bool(emb_meta.get("degraded")):
        return False
    provider = str(emb_meta.get("provider", "") or "").strip().lower()
    model = str(emb_meta.get("model", "") or "").strip().lower()
    return provider == "codex" or model.startswith("text-embedding-")


def calibrate_similarity_threshold(
    base_threshold: float,
    emb_meta: Any,
    *,
    openai_delta: float,
    min_value: float = 0.25,
) -> float:
    """Calibrate cosine thresholds for OpenAI embedding spaces (which score lower than Gemini)."""
    if not is_openai_embedding_meta(emb_meta):
        return float(base_threshold)
    return round(max(min_value, float(base_threshold) - float(openai_delta)), 4)
