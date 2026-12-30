"""Pytest fixtures providing isolated temporary workspace, SQLite DB, and sample projects."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from src.core.config import Settings
from src.core.database import DatabaseManager
from src.core.project_service import ProjectService
from src.models.project import ProjectCreate, ProjectRead

REAL_REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Create a fresh temporary workspace with copied YAML configs and SQLite DB."""
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REAL_REPO_ROOT / "config" / "ai_routing.yaml", cfg_dir / "ai_routing.yaml")
    shutil.copy2(REAL_REPO_ROOT / "config" / "connectors.yaml", cfg_dir / "connectors.yaml")
    if (REAL_REPO_ROOT / "config" / "brand_voice.yaml").is_file():
        shutil.copy2(REAL_REPO_ROOT / "config" / "brand_voice.yaml", cfg_dir / "brand_voice.yaml")
    if (REAL_REPO_ROOT / "config" / "qa_rubric.yaml").is_file():
        shutil.copy2(REAL_REPO_ROOT / "config" / "qa_rubric.yaml", cfg_dir / "qa_rubric.yaml")

    monkeypatch.setenv("SEO_AGENT_ROOT", str(tmp_path))
    monkeypatch.setenv("AI_ROUTER_MODE", "live")
    monkeypatch.setenv("ALLOW_AUTO_PUBLISH_ON_APPROVE", "false")
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    monkeypatch.delenv("CREDENTIALS_ENCRYPTION_KEY", raising=False)

    settings = Settings(repo_root=tmp_path)
    db = DatabaseManager(settings.database_path)
    db.init_db()
    service = ProjectService(db=db, settings=settings)

    yield settings, db, service

    db.dispose()


@pytest.fixture()
def two_projects(isolated_env) -> tuple[ProjectRead, ProjectRead]:
    """Create two completely isolated projects for multi-tenant verification."""
    _settings, _db, service = isolated_env
    site_a = service.create_project(
        ProjectCreate(
            name="Site Alpha Medical",
            slug="site-alpha",
            domain="https://alpha.example.com",
            language="vi",
            country_code="VN",
            daily_budget_usd=5.0,
        )
    )
    site_b = service.create_project(
        ProjectCreate(
            name="Site Beta Mobility",
            slug="site-beta",
            domain="https://beta.example.com",
            language="vi",
            country_code="VN",
            daily_budget_usd=15.0,
        )
    )
    return site_a, site_b
