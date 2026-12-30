"""Shared runtime context, isolated paths & loaders for Module 2 (Content & GEO Agent)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from src.clients.ai_router import AIRouter
from src.clients.factory import ConnectorFactory
from src.core.config import Settings
from src.core.project_service import ProjectService
from src.models.article import BrandVoiceConfig
from src.models.brief import ContentBrief
from src.models.context import SourceContext
from src.models.project import ProjectRead
from src.stages.strategy_common import ARTIFACT_ROADMAP_JSON, BRIEFS_SUBDIR
from src.utils.exporters import read_json_artifact
from src.utils.text_norm import slugify

ARTICLES_SUBDIR = "08_articles"
ASSETS_SUBDIR = "assets"

ARTIFACT_FACT_SHEET = "01_fact_sheet.json"
ARTIFACT_DRAFT_RAW = "02_draft_raw.md"
ARTIFACT_OPTIMIZED_ARTICLE = "03_optimized_article.md"
ARTIFACT_MEDIA_MANIFEST = "04_media_manifest.json"
ARTIFACT_SCHEMA_JSONLD = "05_schema.jsonld"
ARTIFACT_PRE_QA_REPORT = "06_pre_qa_report.json"
ARTIFACT_FINAL_PAYLOAD = "final_payload.json"
ARTIFACT_HTML_EXPORT = "article.html"


def atomic_write_text(content: str, path: Path) -> Path:
    """Atomically write UTF-8 text content to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(f"{path.suffix}.tmp")
    tmp_path.write_text(content, encoding="utf-8")
    tmp_path.replace(path)
    return path


@dataclass
class ContentRuntime:
    """Dependency bundle strictly isolated to a single `project_id` for Module 2."""

    settings: Settings
    project: ProjectRead
    project_service: ProjectService
    ai_router: AIRouter
    connector_factory: ConnectorFactory
    job_id: str | None = None

    @property
    def workspace_dir(self) -> Path:
        return self.project_service.project_workspace_dir(self.project.slug)

    @property
    def briefs_dir(self) -> Path:
        path = self.workspace_dir / BRIEFS_SUBDIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def articles_dir(self) -> Path:
        path = self.workspace_dir / ARTICLES_SUBDIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def roadmap_path(self) -> Path:
        return self.workspace_dir / ARTIFACT_ROADMAP_JSON

    @property
    def source_context_path(self) -> Path:
        return self.workspace_dir / "source_context.yaml"

    @property
    def brand_voice_path(self) -> Path:
        return self.workspace_dir / "brand_voice.yaml"

    def article_dir(self, slug: str) -> Path:
        """Return isolated directory `data/projects/{project_slug}/08_articles/{slug}/`."""
        clean_slug = slugify(slug)
        base = self.articles_dir.resolve()
        target = (base / clean_slug).resolve()
        try:
            target.relative_to(base)
        except ValueError as exc:
            raise ValueError(f"Invalid article slug '{slug}': escapes project workspace.") from exc
        target.mkdir(parents=True, exist_ok=True)
        return target

    def assets_dir(self, slug: str) -> Path:
        path = self.article_dir(slug) / ASSETS_SUBDIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    def load_source_context(self) -> SourceContext:
        """Load and validate project-isolated `source_context.yaml`."""
        raw: dict = {}
        if self.source_context_path.exists():
            raw = yaml.safe_load(self.source_context_path.read_text(encoding="utf-8")) or {}

        raw.setdefault("project_id", self.project.id)
        raw.setdefault("project_slug", self.project.slug)
        raw.setdefault("business_name", self.project.name)
        raw.setdefault("domain", self.project.domain)
        raw.setdefault("language", self.project.language)
        raw.setdefault("country_code", self.project.country_code)
        raw.setdefault("location_code", self.project.location_code)

        ctx = SourceContext.model_validate(raw)
        ctx.project_id = self.project.id
        ctx.project_slug = self.project.slug
        return ctx

    def load_brand_voice(self, source_ctx: SourceContext | None = None) -> BrandVoiceConfig:
        """Load per-project `brand_voice.yaml` (fallback to global `config/brand_voice.yaml`)."""
        raw: dict = {}
        if self.brand_voice_path.exists():
            raw = yaml.safe_load(self.brand_voice_path.read_text(encoding="utf-8")) or {}
        elif self.settings.default_brand_voice_path.exists():
            raw = (
                yaml.safe_load(
                    self.settings.default_brand_voice_path.read_text(encoding="utf-8")
                )
                or {}
            )

        voice = BrandVoiceConfig.model_validate(raw)
        voice.project_slug = self.project.slug

        if not voice.default_cta_block and source_ctx and source_ctx.cta_defaults:
            voice.default_cta_block = source_ctx.cta_defaults[0]
        return voice

    def load_brief(self, slug: str) -> ContentBrief:
        """Load `07_briefs/{slug}_brief.json` and verify strict project isolation."""
        clean_slug = slugify(slug)
        candidates = [
            self.briefs_dir / f"{slug}_brief.json",
            self.briefs_dir / f"{clean_slug}_brief.json",
        ]
        brief_path = next((p for p in candidates if p.is_file()), None)
        if brief_path is None:
            raise FileNotFoundError(
                f"ContentBrief not found for slug '{slug}' in {self.briefs_dir}. "
                f"Hãy chạy Stage 7 (`brief --project {self.project.slug}`) trước."
            )

        brief = read_json_artifact(ContentBrief, brief_path)
        if brief.project_id and brief.project_id != self.project.id:
            raise ValueError(
                f"Cross-project isolation violation: brief '{brief_path.name}' belongs to "
                f"project_id='{brief.project_id}', expected '{self.project.id}'."
            )
        return brief
