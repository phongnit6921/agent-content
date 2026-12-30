"""FastAPI server entrypoint wrapping Multi-Project SEO Agent Platform (Module 5)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import os
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from src.api.deps import AppContainer, build_container
from src.api.routes import (
    ai_config,
    approvals,
    automations,
    dashboard,
    jobs,
    knowledge,
    monitoring,
    media_library,
    projects,
    rules,
    strategy,
    tomec_portal,
)
from src.api.security_local import LocalOperatorSecurityMiddleware
from src.core.config import Settings
from src.core.exceptions import (
    BudgetExceededError,
    DuplicateJobLeaseError,
    InvalidAIProviderError,
    InvalidStateTransitionError,
    ProjectAlreadyExistsError,
    ProjectNotFoundError,
    PublishGuardrailError,
    SEOAgentError,
)


def create_app(
    *,
    repo_root: Path | None = None,
    settings: Settings | None = None,
    container: AppContainer | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    owned_container = container is None
    app_container = container or build_container(repo_root=repo_root, settings=settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            app_container.orchestrator.recover_interrupted_jobs()
        except Exception:
            pass
        sched_env = (os.getenv("ENABLE_AUTOMATION_SCHEDULER") or "true").strip().lower()
        in_pytest = bool(os.getenv("PYTEST_CURRENT_TEST"))
        try:
            app_container.automation_engine.ensure_default_schedules()
            if sched_env not in ("0", "false", "no", "off") and not in_pytest:
                app_container.automation_engine.start()
        except Exception:
            pass
        yield
        try:
            app_container.automation_engine.stop()
        except Exception:
            pass
        if owned_container:
            app_container.close()

    fastapi_app = FastAPI(
        title="Multi-Project SEO Agent Platform API",
        description=(
            "FastAPI Backend for Autonomous Multi-Project SEO Agent "
            "(Strict Multi-Project Isolation, Dual-AI: Gemini & Codex, Safe-by-Default)."
        ),
        version="0.6.0",
        lifespan=lifespan,
    )
    fastapi_app.state.container = app_container

    fastapi_app.add_middleware(
        LocalOperatorSecurityMiddleware,
        configured_api_token=app_container.settings.local_api_token,
    )
    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ==========================================================================
    # DOMAIN EXCEPTION HANDLERS
    # ==========================================================================
    @fastapi_app.exception_handler(ProjectNotFoundError)
    async def _handle_not_found(_req: Request, exc: ProjectNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})

    @fastapi_app.exception_handler(ProjectAlreadyExistsError)
    async def _handle_conflict(_req: Request, exc: ProjectAlreadyExistsError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})

    @fastapi_app.exception_handler(InvalidAIProviderError)
    async def _handle_invalid_provider(
        _req: Request, exc: InvalidAIProviderError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, content={"detail": str(exc)}
        )

    @fastapi_app.exception_handler(PublishGuardrailError)
    async def _handle_publish_guardrail(
        _req: Request, exc: PublishGuardrailError
    ) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": str(exc)})

    @fastapi_app.exception_handler(BudgetExceededError)
    async def _handle_budget_exceeded(_req: Request, exc: BudgetExceededError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_402_PAYMENT_REQUIRED, content={"detail": str(exc)}
        )

    @fastapi_app.exception_handler(InvalidStateTransitionError)
    async def _handle_invalid_transition(
        _req: Request, exc: InvalidStateTransitionError
    ) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})

    @fastapi_app.exception_handler(DuplicateJobLeaseError)
    async def _handle_duplicate_lease(
        _req: Request, exc: DuplicateJobLeaseError
    ) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})

    @fastapi_app.exception_handler(FileNotFoundError)
    async def _handle_file_not_found(_req: Request, exc: FileNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})

    @fastapi_app.exception_handler(ValueError)
    async def _handle_value_error(_req: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})

    @fastapi_app.exception_handler(SEOAgentError)
    async def _handle_seo_error(_req: Request, exc: SEOAgentError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})

    # ==========================================================================
    # HEALTH & ROUTERS
    # ==========================================================================
    @fastapi_app.get("/api/health", tags=["System"])
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "ai_mode": app_container.ai_router.mode,
            "version": "0.6.0",
        }

    fastapi_app.include_router(projects.router)
    fastapi_app.include_router(knowledge.router)
    fastapi_app.include_router(media_library.router)
    fastapi_app.include_router(dashboard.router)
    fastapi_app.include_router(strategy.router)
    fastapi_app.include_router(approvals.router)
    fastapi_app.include_router(monitoring.router)
    fastapi_app.include_router(automations.router)
    fastapi_app.include_router(ai_config.router)
    fastapi_app.include_router(jobs.router)
    fastapi_app.include_router(rules.router)
    fastapi_app.include_router(tomec_portal.router)

    # ==========================================================================
    # OPTIONAL STATIC FRONTEND MOUNT (PRODUCTION BUILD `frontend/dist`)
    # ==========================================================================
    frontend_dist = app_container.settings.repo_root / "frontend" / "dist"
    if frontend_dist.is_dir():
        assets_dir = frontend_dist / "assets"
        if assets_dir.is_dir():
            fastapi_app.mount(
                "/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets"
            )

        index_html = frontend_dist / "index.html"
        if index_html.is_file():
            @fastapi_app.get("/{full_path:path}", include_in_schema=False)
            async def _serve_spa(full_path: str):
                if full_path.startswith("api/") or full_path in ("docs", "redoc", "openapi.json"):
                    return JSONResponse(
                        status_code=status.HTTP_404_NOT_FOUND,
                        content={"detail": "Not found"},
                    )
                candidate = (frontend_dist / full_path).resolve()
                try:
                    candidate.relative_to(frontend_dist.resolve())
                    if candidate.is_file():
                        return FileResponse(candidate)
                except ValueError:
                    pass
                return FileResponse(
                    index_html,
                    headers={
                        "Cache-Control": "no-cache, no-store, must-revalidate",
                        "Pragma": "no-cache",
                        "Expires": "0",
                    },
                )

    return fastapi_app


# Default ASGI application for `uvicorn src.api.server:app --reload --port 8000`
app = create_app()
