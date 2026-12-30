"""Shared runtime context, isolated paths & loaders for Module 3 (Technical & Data Agent)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from src.clients.ai_router import AIRouter
from src.clients.factory import ConnectorFactory
from src.core.config import Settings
from src.core.project_service import ProjectService
from src.models.context import SourceContext
from src.models.project import ProjectRead
from src.models.roadmap import RoadmapArtifact
from src.stages.strategy_common import ARTIFACT_ROADMAP_JSON
from src.utils.exporters import read_json_artifact
from src.utils.text_norm import normalize_url, slugify

MONITORING_SUBDIR = "09_monitoring"
CHANGELOG_FILENAME = "change_log.json"
GSC_SNAPSHOTS_SUBDIR = "gsc_snapshots"
TECH_AUDITS_SUBDIR = "tech_audits"
COMPETITOR_SITEMAPS_SUBDIR = "competitor_sitemaps"
TICKETS_SUBDIR = "tickets"
REPORTS_SUBDIR = "reports"

DEFAULT_MONEY_PATH_HINTS: tuple[str, ...] = (
    "/dich-vu",
    "/san-pham",
    "/bang-gia",
    "/pricing",
    "/services",
    "/products",
)


def domain_to_filename_slug(domain: str) -> str:
    """Convert a domain or URL into a clean, filesystem-safe filename prefix."""
    raw = (domain or "").strip()
    parsed = urlsplit(raw if "://" in raw else f"https://{raw}")
    host = (parsed.netloc or parsed.path).strip().lower()
    host = host.split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return slugify(host.replace(".", "-"))


def normalize_url_path(url_or_path: str) -> str:
    """Extract and normalize a URL path (e.g., 'https://a.com/bang-gia/' -> '/bang-gia')."""
    raw = (url_or_path or "").strip()
    if not raw:
        return "/"
    parsed = urlsplit(raw)
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return path if path.startswith("/") else f"/{path}"


@dataclass
class MonitoringRuntime:
    """Dependency bundle strictly isolated to a single `project_id` for Module 3 (Read-Only)."""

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
    def monitoring_dir(self) -> Path:
        path = self.workspace_dir / MONITORING_SUBDIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def change_log_path(self) -> Path:
        return self.monitoring_dir / CHANGELOG_FILENAME

    @property
    def gsc_snapshots_dir(self) -> Path:
        path = self.monitoring_dir / GSC_SNAPSHOTS_SUBDIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def tech_audits_dir(self) -> Path:
        path = self.monitoring_dir / TECH_AUDITS_SUBDIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def competitor_sitemaps_dir(self) -> Path:
        path = self.monitoring_dir / COMPETITOR_SITEMAPS_SUBDIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def tickets_dir(self) -> Path:
        path = self.monitoring_dir / TICKETS_SUBDIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def reports_dir(self) -> Path:
        path = self.monitoring_dir / REPORTS_SUBDIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def source_context_path(self) -> Path:
        return self.workspace_dir / "source_context.yaml"

    @property
    def roadmap_path(self) -> Path:
        return self.workspace_dir / ARTIFACT_ROADMAP_JSON

    def enforce_project_isolation(self, artifact_project_id: str, label: str) -> None:
        """Guarantee loaded artifact belongs exclusively to this runtime's `project_id`."""
        if artifact_project_id and artifact_project_id != self.project.id:
            raise ValueError(
                f"Cross-project isolation violation on {label}: "
                f"found project_id='{artifact_project_id}', expected '{self.project.id}'."
            )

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

    def load_roadmap_if_exists(self) -> RoadmapArtifact | None:
        """Load Module 1 `06_roadmap_and_links.json` if available, enforcing project isolation."""
        if not self.roadmap_path.is_file():
            return None
        roadmap = read_json_artifact(RoadmapArtifact, self.roadmap_path)
        self.enforce_project_isolation(roadmap.project_id, ARTIFACT_ROADMAP_JSON)
        return roadmap

    def load_core_and_pillar_urls(self, source_ctx: SourceContext | None = None) -> set[str]:
        """Return normalized Core/Pillar/Money URLs (homepage + Module 1 Pillars + money hints)."""
        ctx = source_ctx or self.load_source_context()
        base = normalize_url(ctx.domain)
        core_urls: set[str] = {base} if base else set()

        roadmap = self.load_roadmap_if_exists()
        if roadmap is not None:
            for node in roadmap.nodes:
                if (
                    node.role == "PILLAR"
                    or node.section == "CORE"
                    or node.page_type == "SERVICE_PRODUCT_PAGE"
                ):
                    norm = normalize_url(node.target_url)
                    if norm:
                        core_urls.add(norm)
        return core_urls

    def load_core_and_pillar_seed_urls(self, source_ctx: SourceContext | None = None) -> set[str]:
        """Return slash-preserving Core/Pillar/Money URLs for HTTP crawl seeding.

        Unlike `load_core_and_pillar_urls()` (which strips trailing slashes for
        normalized membership checks), crawl seeds preserve the exact path and
        trailing slash stored in the project roadmap so the crawler does not
        synthesize artificial trailing-slash 301 redirects.
        """
        ctx = source_ctx or self.load_source_context()
        raw_domain = (ctx.domain or "").strip()
        if raw_domain and not raw_domain.lower().startswith(("http://", "https://")):
            raw_domain = f"https://{raw_domain}"
        seed_urls: set[str] = {raw_domain} if raw_domain else set()

        roadmap = self.load_roadmap_if_exists()
        if roadmap is not None:
            for node in roadmap.nodes:
                if (
                    node.role == "PILLAR"
                    or node.section == "CORE"
                    or node.page_type == "SERVICE_PRODUCT_PAGE"
                ):
                    raw_url = (node.target_url or "").strip()
                    if not raw_url:
                        continue
                    if not raw_url.lower().startswith(("http://", "https://")):
                        if raw_url.startswith("/") and raw_domain:
                            raw_url = f"{raw_domain.rstrip('/')}{raw_url}"
                        else:
                            raw_url = f"https://{raw_url}"
                    seed_urls.add(raw_url)
        return seed_urls

    @staticmethod
    def is_core_or_money_url(url: str, core_urls: set[str]) -> bool:
        """Determine whether a URL is a Pillar/Core/Money page."""
        norm = normalize_url(url)
        if norm in core_urls:
            return True
        path = normalize_url_path(norm).lower()
        return any(path == hint or path.startswith(f"{hint}/") for hint in DEFAULT_MONEY_PATH_HINTS)
