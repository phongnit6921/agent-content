"""Dependency Injection container & helpers for FastAPI routes (Module 5)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fastapi import Request

from src.api.task_runner import BackgroundTaskRunner
from src.clients.ai_router import AIRouter
from src.clients.factory import ConnectorFactory
from src.core.automation_engine import AutomationEngine
from src.core.config import Settings, get_settings
from src.core.database import DatabaseManager
from src.core.orchestrator import SEOOrchestrator
from src.core.project_service import ProjectService
from src.models.project import ProjectRead


@dataclass
class AppContainer:
    """Shared application service container bound to `app.state.container`."""

    settings: Settings
    db: DatabaseManager
    project_service: ProjectService
    ai_router: AIRouter
    connector_factory: ConnectorFactory
    orchestrator: SEOOrchestrator
    task_runner: BackgroundTaskRunner
    automation_engine: AutomationEngine

    def close(self) -> None:
        self.automation_engine.stop()
        self.task_runner.shutdown(wait=False)
        self.db.dispose()


def build_container(
    *,
    repo_root: Path | None = None,
    settings: Settings | None = None,
) -> AppContainer:
    """Instantiate isolated Settings, SQLite DB, Dual-AI Router, Connectors & Orchestrator."""
    resolved_settings = settings or get_settings(repo_root=repo_root)
    db = DatabaseManager(resolved_settings.database_path)
    db.init_db()
    project_service = ProjectService(db=db, settings=resolved_settings)
    ai_router = AIRouter(settings=resolved_settings, project_service=project_service)
    connector_factory = ConnectorFactory(
        settings=resolved_settings, project_service=project_service
    )
    orchestrator = SEOOrchestrator(
        settings=resolved_settings,
        db=db,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
    )
    task_runner = BackgroundTaskRunner(max_workers=4)
    automation_engine = AutomationEngine(
        settings=resolved_settings,
        db=db,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
        orchestrator=orchestrator,
    )
    return AppContainer(
        settings=resolved_settings,
        db=db,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
        orchestrator=orchestrator,
        task_runner=task_runner,
        automation_engine=automation_engine,
    )


def get_container(request: Request) -> AppContainer:
    """FastAPI dependency returning the active `AppContainer`."""
    return request.app.state.container


def resolve_project(project_id: str, container: AppContainer) -> ProjectRead:
    """Resolve a project by UUID `id` or `slug` (raises `ProjectNotFoundError`)."""
    return container.project_service.get_project(project_id)
