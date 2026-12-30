"""CLI entrypoint for Multi-Project SEO Agent Platform (Module 0)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src.approvals.cli_approval import run_cli_review_session
from src.approvals.telegram_approval import TelegramApprovalBot
from src.clients.ai_router import AIRouter
from src.clients.factory import ConnectorFactory
from src.core.config import Settings, get_settings
from src.core.database import DatabaseManager
from src.core.exceptions import (
    InvalidAIProviderError,
    ProjectAlreadyExistsError,
    ProjectNotFoundError,
    SEOAgentError,
)
from src.core.orchestrator import SEOOrchestrator
from src.core.project_service import ProjectService
from src.core.state_machine import PROCESSABLE_JOB_STATUSES
from src.models.common import ALLOWED_CONNECTORS, ConnectorMode, ConnectorName, JobRecord
from src.models.connectors import FinalArticlePayload
from src.models.orchestrator import OrchestratorJobStatus
from src.models.project import ProjectConnectorUpsert, ProjectCreate, ProjectUpdate
from src.stages.content_pipeline import (
    ContentPipelineResult,
    run_content_pipeline,
    run_content_sprint,
    run_publish_draft,
)
from src.stages.monitoring_pipeline import (
    run_competitor_watch_pipeline,
    run_log_change_pipeline,
    run_monitoring_pipeline,
    run_tech_audit_pipeline,
)
from src.stages.strategy_common import (
    ARTIFACT_ROADMAP_CSV,
    ARTIFACT_ROADMAP_JSON,
    ARTIFACT_TOPICAL_MAP_DRAFT,
    BRIEFS_SUBDIR,
)
from src.stages.strategy_pipeline import run_strategy_briefs, run_strategy_pipeline

app = typer.Typer(
    name="seo-agent",
    help="Multi-Project Autonomous SEO Agent Platform (Dual-AI: Gemini & Codex).",
    no_args_is_help=True,
)
project_app = typer.Typer(help="Manage isolated SEO website projects (Multi-Project CRUD).")
connector_app = typer.Typer(help="Inspect, configure, and smoke-test Shared Connectors.")

app.add_typer(project_app, name="project")
app.add_typer(connector_app, name="connector")

console = Console()


def _bootstrap() -> tuple[Settings, DatabaseManager, ProjectService]:
    settings = get_settings()
    db = DatabaseManager(settings.database_path)
    db.init_db()
    project_service = ProjectService(db=db, settings=settings)
    return settings, db, project_service


def _status_style(status: str) -> str:
    return {
        "OK": "[bold green]OK[/bold green]",
        "WARN": "[bold yellow]WARN[/bold yellow]",
        "ERROR": "[bold red]ERROR[/bold red]",
    }.get(status, status)


def _parse_kv_list(items: list[str] | None) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw in items or []:
        if "=" not in raw:
            raise typer.BadParameter(f"Expected key=value format, got '{raw}'.")
        key, val = raw.split("=", 1)
        parsed[key.strip()] = val.strip()
    return parsed


# ==============================================================================
# DUAL-AI ROUTER COMMANDS
# ==============================================================================
@app.command("ai-config")
def ai_config(
    project: str | None = typer.Option(
        None, "--project", "-p", help="Optional project slug/ID to inspect per-project overrides."
    ),
) -> None:
    """Display the Dual-AI task routing table (strictly Gemini & Codex)."""
    settings, db, project_service = _bootstrap()
    try:
        router = AIRouter(settings=settings, project_service=project_service)
        project_id: str | None = None
        scope_label = f"Global ({router.config_path.name})"
        if project:
            proj = project_service.get_project(project)
            project_id = proj.id
            scope_label = f"Project: {proj.slug} (overrides + global defaults)"

        tasks = router.get_effective_tasks(project_id=project_id)
        table = Table(
            title=f"Dual-AI Routing Table — {scope_label} | mode={router.mode} | fallback={router.config.default_fallback_enabled}",
            show_lines=True,
        )
        table.add_column("#", justify="right", style="dim", no_wrap=True)
        table.add_column("Task Name", style="bold", no_wrap=True)
        table.add_column("Provider", justify="center", no_wrap=True)
        table.add_column("Model", style="magenta", no_wrap=True)
        table.add_column("Temp", justify="right", no_wrap=True)
        table.add_column("Note")

        for idx, (task_name, cfg) in enumerate(tasks.items(), start=1):
            prov_badge = (
                "[bold blue]gemini[/bold blue]"
                if cfg.provider == "gemini"
                else "[bold green]codex[/bold green]"
            )
            temp_str = f"{cfg.temperature:.1f}" if cfg.temperature is not None else "-"
            table.add_row(str(idx), task_name, prov_badge, cfg.model, temp_str, cfg.note)

        console.print(table)
    except (ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("ai-set")
def ai_set(
    task: str = typer.Option(..., "--task", "-t", help="Task name in config/ai_routing.yaml."),
    provider: str = typer.Option(
        ..., "--provider", help="Strictly 'gemini' or 'codex' only."
    ),
    model: str = typer.Option(..., "--model", "-m", help="Target model name."),
    temperature: float | None = typer.Option(
        None, "--temperature", help="Optional temperature override (0.0 - 2.0)."
    ),
    project: str | None = typer.Option(
        None, "--project", "-p", help="Apply override only to this project slug/ID."
    ),
) -> None:
    """Update AI provider/model for a task (rejects any provider other than gemini/codex)."""
    settings, db, project_service = _bootstrap()
    try:
        router = AIRouter(settings=settings, project_service=project_service)
        updated = router.update_task_config(
            task_name=task,
            provider=provider,
            model=model,
            temperature=temperature,
            project_slug_or_id=project,
            save=True,
        )
        scope = f"project '{project}'" if project else str(router.config_path)
        console.print(
            f"[bold green]Updated[/bold green] task [bold]{task}[/bold] in {scope}: "
            f"provider=[bold]{updated.provider}[/bold], model=[bold]{updated.model}[/bold], "
            f"temperature={updated.temperature}"
        )
    except (InvalidAIProviderError, KeyError, ProjectNotFoundError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


# ==============================================================================
# HEALTH CHECK (`doctor`)
# ==============================================================================
@app.command("doctor")
def doctor(
    project: str | None = typer.Option(
        None, "--project", "-p", help="Run health check using a specific project's isolated config."
    ),
) -> None:
    """Verify health of Dual-AI providers (Gemini, Codex) and all 6 Shared Connectors."""
    settings, db, project_service = _bootstrap()
    try:
        if project:
            # Ensure project exists before probing
            proj = project_service.get_project(project)
            scope_title = f"System Doctor — Project '{proj.slug}' ({proj.domain})"
        else:
            scope_title = "System Doctor — Global Infrastructure"

        router = AIRouter(settings=settings, project_service=project_service)
        factory = ConnectorFactory(settings=settings, project_service=project_service)

        results = router.health_check() + factory.health_check_all(project_slug_or_id=project)

        table = Table(title=scope_title, show_lines=True)
        table.add_column("Category", style="dim", no_wrap=True)
        table.add_column("Component", style="bold", no_wrap=True)
        table.add_column("Mode", justify="center", no_wrap=True)
        table.add_column("Status", justify="center", no_wrap=True)
        table.add_column("Latency", justify="right", no_wrap=True)
        table.add_column("Detail")

        has_error = False
        for r in results:
            if r.status == "ERROR":
                has_error = True
            table.add_row(
                r.category,
                r.component,
                r.mode,
                _status_style(r.status),
                f"{r.latency_ms} ms",
                r.detail,
            )

        console.print(table)
        if has_error:
            raise typer.Exit(code=1)
    except ProjectNotFoundError as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


# ==============================================================================
# MULTI-PROJECT CRUD COMMANDS (`project ...`)
# ==============================================================================
@project_app.command("create")
def project_create(
    name: str = typer.Option(..., "--name", "-n", help="Display name of the website/project."),
    slug: str = typer.Option(..., "--slug", "-s", help="Unique URL-safe slug (e.g. my-site)."),
    domain: str = typer.Option(..., "--domain", "-d", help="Primary website domain URL."),
    language: str = typer.Option("vi", "--language", help="Target language code."),
    country: str = typer.Option("VN", "--country", help="Country code (e.g. VN, US)."),
    location_code: int = typer.Option(2704, "--location-code", help="DataForSEO location code."),
    budget: float = typer.Option(10.0, "--budget", help="Daily USD AI budget limit."),
) -> None:
    """Create a new isolated website project and scaffold `data/projects/{slug}/`."""
    _settings, db, project_service = _bootstrap()
    try:
        created = project_service.create_project(
            ProjectCreate(
                name=name,
                slug=slug,
                domain=domain,
                language=language,
                country_code=country,
                location_code=location_code,
                daily_budget_usd=budget,
            )
        )
        console.print(
            Panel.fit(
                f"ID: [bold]{created.id}[/bold]\n"
                f"Slug: [bold cyan]{created.slug}[/bold cyan]\n"
                f"Name: {created.name}\n"
                f"Domain: {created.domain}\n"
                f"Daily Budget: ${created.daily_budget_usd:.2f}\n"
                f"Workspace: {created.workspace_path}",
                title="Project Created (Isolated)",
                border_style="green",
            )
        )
    except (ProjectAlreadyExistsError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@project_app.command("list")
def project_list(
    include_archived: bool = typer.Option(
        False, "--all", help="Include archived projects."
    ),
) -> None:
    """List all managed SEO projects."""
    _settings, db, project_service = _bootstrap()
    try:
        projects = project_service.list_projects(include_archived=include_archived)
        if not projects:
            console.print("[yellow]No projects found. Create one with `project create`.[/yellow]")
            return

        table = Table(title=f"SEO Projects ({len(projects)})", show_lines=True)
        table.add_column("Slug", style="bold cyan", no_wrap=True)
        table.add_column("Name")
        table.add_column("Domain", no_wrap=True)
        table.add_column("Locale", justify="center", no_wrap=True)
        table.add_column("Budget/day", justify="right", no_wrap=True)
        table.add_column("Status", justify="center", no_wrap=True)
        table.add_column("ID", style="dim", no_wrap=True)

        for p in projects:
            table.add_row(
                p.slug,
                p.name,
                p.domain,
                f"{p.language}/{p.country_code}",
                f"${p.daily_budget_usd:.2f}",
                p.status,
                p.id[:8],
            )
        console.print(table)
    finally:
        db.dispose()


@project_app.command("show")
def project_show(
    slug: str = typer.Argument(..., help="Project slug or ID."),
) -> None:
    """Show detailed info and isolated connector settings for a project."""
    _settings, db, project_service = _bootstrap()
    try:
        proj = project_service.get_project(slug)
        connectors = project_service.list_project_connectors(proj.id)
        console.print(
            Panel.fit(
                f"ID: [bold]{proj.id}[/bold]\n"
                f"Slug: [bold cyan]{proj.slug}[/bold cyan]\n"
                f"Name: {proj.name}\n"
                f"Domain: {proj.domain}\n"
                f"Locale: {proj.language} / {proj.country_code} (loc={proj.location_code})\n"
                f"Status: {proj.status} | Daily Budget: ${proj.daily_budget_usd:.2f}\n"
                f"Workspace: {proj.workspace_path}",
                title=f"Project Details: {proj.slug}",
                border_style="cyan",
            )
        )
        table = Table(title="Isolated Connectors", show_lines=True)
        table.add_column("Connector", style="bold")
        table.add_column("Mode", justify="center")
        table.add_column("Auto-Publish", justify="center")
        table.add_column("Config")
        table.add_column("Credentials (Masked)")
        for c in connectors:
            table.add_row(
                c.connector_name,
                c.mode,
                "YES" if c.allow_auto_publish else "NO (draft-only)",
                str(c.config),
                str(c.credentials_masked) if c.credentials_masked else "-",
            )
        console.print(table)
    except ProjectNotFoundError as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@project_app.command("update")
def project_update(
    slug: str = typer.Argument(..., help="Project slug or ID."),
    name: str | None = typer.Option(None, "--name"),
    domain: str | None = typer.Option(None, "--domain"),
    status: str | None = typer.Option(None, "--status", help="active | archived"),
    budget: float | None = typer.Option(None, "--budget"),
) -> None:
    """Update metadata for an existing project."""
    _settings, db, project_service = _bootstrap()
    try:
        updated = project_service.update_project(
            slug,
            ProjectUpdate(
                name=name,
                domain=domain,
                status=status,  # type: ignore[arg-type]
                daily_budget_usd=budget,
            ),
        )
        console.print(
            f"[bold green]Updated project[/bold green] [cyan]{updated.slug}[/cyan] "
            f"(name={updated.name}, domain={updated.domain}, status={updated.status}, budget=${updated.daily_budget_usd:.2f})"
        )
    except (ProjectNotFoundError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@project_app.command("delete")
def project_delete(
    slug: str = typer.Argument(..., help="Project slug or ID."),
    remove_files: bool = typer.Option(
        False, "--remove-files", help="Also delete `data/projects/{slug}/` on disk."
    ),
) -> None:
    """Delete a project and cascade-delete all isolated DB records."""
    _settings, db, project_service = _bootstrap()
    try:
        deleted_slug = project_service.delete_project(slug, remove_files=remove_files)
        console.print(
            f"[bold green]Deleted project[/bold green] [cyan]{deleted_slug}[/cyan] "
            f"(files_removed={remove_files})"
        )
    except ProjectNotFoundError as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


# ==============================================================================
# CONNECTOR COMMANDS (`connector ...`)
# ==============================================================================
@connector_app.command("list")
def connector_list(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
) -> None:
    """List isolated connector configurations for a project."""
    _settings, db, project_service = _bootstrap()
    try:
        connectors = project_service.list_project_connectors(project)
        table = Table(title=f"Connectors for Project '{project}'", show_lines=True)
        table.add_column("Connector", style="bold")
        table.add_column("Mode", justify="center")
        table.add_column("Config")
        table.add_column("Credentials (Masked)")
        for c in connectors:
            table.add_row(
                c.connector_name,
                c.mode,
                str(c.config),
                str(c.credentials_masked) if c.credentials_masked else "-",
            )
        console.print(table)
    except ProjectNotFoundError as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@connector_app.command("set")
def connector_set(
    connector_name: str = typer.Argument(
        ..., help=f"Connector name: {', '.join(ALLOWED_CONNECTORS)}"
    ),
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    mode: str | None = typer.Option(None, "--mode", help="direct_api | mcp"),
    config: list[str] | None = typer.Option(
        None, "--config", "-c", help="Repeatable key=value non-secret config entries."
    ),
    secret: list[str] | None = typer.Option(
        None, "--secret", "-s", help="Repeatable key=value encrypted credential entries."
    ),
) -> None:
    """Configure mode, non-secret settings, and encrypted credentials for one project connector."""
    _settings, db, project_service = _bootstrap()
    try:
        cfg_map = _parse_kv_list(config) if config else None
        sec_map = _parse_kv_list(secret) if secret else None
        updated = project_service.upsert_connector_config(
            slug_or_id=project,
            connector_name=connector_name,  # type: ignore[arg-type]
            payload=ProjectConnectorUpsert(
                mode=mode,  # type: ignore[arg-type]
                config=cfg_map,
                credentials=sec_map,
            ),
        )
        console.print(
            f"[bold green]Saved[/bold green] connector [bold]{updated.connector_name}[/bold] "
            f"for project [cyan]{project}[/cyan]: mode={updated.mode}, "
            f"credentials={updated.credentials_masked}"
        )
    except (ProjectNotFoundError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@connector_app.command("test")
def connector_test(
    connector_name: str = typer.Argument(
        ..., help=f"Connector name ({', '.join(ALLOWED_CONNECTORS)}) or 'all'."
    ),
    project: str | None = typer.Option(
        None, "--project", "-p", help="Optional project slug or ID."
    ),
) -> None:
    """Run a safe functional smoke test on one or all Shared Connectors."""
    settings, db, project_service = _bootstrap()
    try:
        domain = "https://example.com"
        project_id = "global-smoke-test"
        if project:
            proj = project_service.get_project(project)
            domain = proj.domain
            project_id = proj.id

        factory = ConnectorFactory(settings=settings, project_service=project_service)
        targets: list[ConnectorName] = (
            list(ALLOWED_CONNECTORS)  # type: ignore[arg-type]
            if connector_name == "all"
            else [connector_name]  # type: ignore[list-item]
        )

        table = Table(
            title=f"Connector Smoke Test ({project or 'global'})", show_lines=True
        )
        table.add_column("Connector", style="bold")
        table.add_column("Mode", justify="center")
        table.add_column("Result", justify="center")
        table.add_column("Summary")

        for name in targets:
            conn: Any = factory.create(name, project_slug_or_id=project)
            if name == "dataforseo":
                kws = conn.get_keyword_ideas(["dich vu seo"])
                serp = conn.get_serp_top10(["dich vu seo"])
                summary = f"{len(kws)} keyword ideas, {len(serp['dich vu seo'].organic_results)} SERP results"
            elif name == "gsc":
                rows = conn.get_search_analytics(f"{domain}/", "2026-11-01", "2026-12-01")
                insp = conn.inspect_url(f"{domain}/", f"{domain}/")
                summary = f"{len(rows)} analytics rows, index verdict={insp['verdict']}"
            elif name == "ga4":
                metrics = conn.get_page_metrics("2026-11-01", "2026-12-01")
                summary = f"{len(metrics)} page paths fetched"
            elif name == "wordpress":
                post = conn.upsert_post(
                    FinalArticlePayload(
                        slug="smoke-test-draft",
                        title="Smoke Test Draft Article",
                        content_html="<p>Safe draft-only smoke test.</p>",
                        focus_keyword="smoke test seo",
                    ),
                    status="draft",
                )
                summary = f"Upserted post id={post['id']} status={post['status']} plugin={post['seo_plugin']}"
            elif name == "scraper_psi":
                urls = conn.crawl_sitemap(domain)
                cwv = conn.get_pagespeed_cwv(domain, strategy="mobile")
                summary = f"{len(urls)} sitemap URLs, mobile perf={cwv.performance_score}, LCP={cwv.lcp_ms}ms"
            elif name == "notify":
                res = conn.send_approval_request(
                    JobRecord(
                        id="smoke-job-001",
                        project_id=project_id,
                        job_type="smoke_test",
                        status="awaiting_approval",
                    ),
                    qa_summary="QA passed 92/100 (smoke test)",
                )
                summary = f"channel={res.channel}, delivered={res.delivered}"
            else:
                raise ValueError(f"Unknown connector '{name}'.")

            table.add_row(name, conn.mode, "[bold green]PASS[/bold green]", summary)

        console.print(table)
    except (ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


# ==============================================================================
# MODULE 1: SEO STRATEGY AGENT COMMANDS (`init`, `run`, `brief`)
# ==============================================================================
@app.command("init")
def strategy_init(
    project: str = typer.Option(
        ..., "--project", "-p", help="Project slug to initialize (e.g. my-site)."
    ),
    name: str | None = typer.Option(
        None, "--name", "-n", help="Display name (defaults to formatted project slug)."
    ),
    domain: str | None = typer.Option(
        None, "--domain", "-d", help="Primary website domain URL."
    ),
    language: str = typer.Option("vi", "--language", help="Target language code."),
    country: str = typer.Option("VN", "--country", help="Target country code."),
    location_code: int = typer.Option(2704, "--location-code", help="DataForSEO location code."),
) -> None:
    """Initialize an isolated project workspace & starter `source_context.yaml` for Strategy Agent."""
    _settings, db, project_service = _bootstrap()
    try:
        normalized_slug = project.strip().lower().replace("_", "-")
        try:
            proj = project_service.get_project(normalized_slug)
            status_note = "Existing project verified"
        except ProjectNotFoundError:
            if not domain:
                console.print("[bold red]Error:[/bold red] --domain is required when creating a new project.")
                raise typer.Exit(code=1)
            display_name = name or normalized_slug.replace("-", " ").title()
            proj = project_service.create_project(
                ProjectCreate(
                    name=display_name,
                    slug=normalized_slug,
                    domain=domain,
                    language=language,
                    country_code=country,
                    location_code=location_code,
                )
            )
            status_note = "New project initialized"

        ws = Path(proj.workspace_path)
        source_ctx_file = ws / "source_context.yaml"
        console.print(
            Panel.fit(
                f"Status: [bold green]{status_note}[/bold green]\n"
                f"Project ID: [bold]{proj.id}[/bold]\n"
                f"Slug: [bold cyan]{proj.slug}[/bold cyan]\n"
                f"Domain: {proj.domain}\n"
                f"Workspace: {ws}\n"
                f"Source Context: {source_ctx_file}\n\n"
                f"Bước tiếp theo: Điền thông tin doanh nghiệp trong `source_context.yaml`, rồi chạy:\n"
                f"  python -m src.main run --project {proj.slug} --to-stage 2",
                title="Strategy Agent Project Init",
                border_style="green",
            )
        )
    except (SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("run")
def strategy_run(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    from_stage: int = typer.Option(
        1, "--from-stage", min=1, max=6, help="Starting stage (1..6)."
    ),
    to_stage: int = typer.Option(
        6, "--to-stage", min=1, max=6, help="Ending stage (1..6)."
    ),
    auto_continue: bool = typer.Option(
        False,
        "--auto-continue",
        help="Skip pausing at Checkpoint 1 (Stage 2) when running past Stage 2.",
    ),
) -> None:
    """Run Strategy Agent Pipeline A (Stages 1 -> 6) with Human-in-the-Loop Checkpoints 1 & 2."""
    settings, db, project_service = _bootstrap()
    try:
        ai_router = AIRouter(settings=settings, project_service=project_service)
        factory = ConnectorFactory(settings=settings, project_service=project_service)

        res = run_strategy_pipeline(
            settings=settings,
            project_service=project_service,
            ai_router=ai_router,
            connector_factory=factory,
            project_slug_or_id=project,
            from_stage=from_stage,
            to_stage=to_stage,
            auto_continue=auto_continue,
        )
        ws = project_service.project_workspace_dir(res.project_slug)

        # Print Checkpoint 1 summary table (after Stage 2)
        if res.topical_map_draft is not None:
            draft = res.topical_map_draft
            tbl = Table(
                title=(
                    f"Checkpoint 1 — Topical Map Draft ({res.project_slug}) | "
                    f"Central Entity: {draft.central_entity}"
                ),
                show_lines=True,
            )
            tbl.add_column("Cluster ID", style="bold cyan", no_wrap=True)
            tbl.add_column("Section", justify="center", no_wrap=True)
            tbl.add_column("Pillar Type", justify="center", no_wrap=True)
            tbl.add_column("Cluster Name")
            tbl.add_column("Seeds", justify="right", no_wrap=True)
            tbl.add_column("Subtopics", justify="right", no_wrap=True)
            for cl in draft.clusters:
                tbl.add_row(
                    cl.cluster_id,
                    cl.section,
                    cl.pillar_type,
                    cl.cluster_name,
                    str(len(cl.seed_keywords)),
                    str(len(cl.planned_subtopics)),
                )
            console.print(tbl)

        if res.paused_at_checkpoint == "checkpoint_1":
            draft_path = ws / ARTIFACT_TOPICAL_MAP_DRAFT
            console.print(
                Panel.fit(
                    f"[bold yellow]CHECKPOINT 1 (HUMAN-IN-THE-LOOP)[/bold yellow]\n"
                    f"File cần duyệt/chỉnh sửa: {draft_path}\n"
                    f"Vui lòng kiểm tra và chỉnh sửa {ARTIFACT_TOPICAL_MAP_DRAFT} (nếu cần), sau đó chạy lệnh:\n"
                    f"  python -m src.main run --project {res.project_slug} --from-stage 3 --to-stage 6",
                    title=f"Job {res.job_id[:8]} — Awaiting Approval",
                    border_style="yellow",
                )
            )

        # Print Checkpoint 2 summary & MERGE list (after Stage 6)
        if res.roadmap is not None:
            rm = res.roadmap
            counts = rm.summary_counts
            summary_tbl = Table(
                title=f"Checkpoint 2 — SEO Roadmap Summary ({res.project_slug})",
                show_lines=True,
            )
            summary_tbl.add_column("Metric", style="bold")
            summary_tbl.add_column("Count", justify="right")
            for label in ("TOTAL", "NEW", "REFRESH", "MERGE", "KEEP", "ZERO_VOLUME_AUTHORITY"):
                summary_tbl.add_row(label, str(counts.get(label, 0)))
            console.print(summary_tbl)

            if rm.merge_actions:
                merge_tbl = Table(
                    title="Danh sách URL có lệnh MERGE / 301 Redirect (Cần người duyệt)",
                    show_lines=True,
                )
                merge_tbl.add_column("Node ID", style="bold red", no_wrap=True)
                merge_tbl.add_column("Main Keyword")
                merge_tbl.add_column("Target URL (Giữ lại)")
                merge_tbl.add_column("Cannibal URLs (301 Redirect)")
                for item in rm.merge_actions:
                    merge_tbl.add_row(
                        str(item["node_id"]),
                        str(item["main_keyword"]),
                        str(item["target_url"]),
                        "\n".join(item.get("cannibal_urls") or []),
                    )
                console.print(merge_tbl)

            console.print(
                Panel.fit(
                    f"[bold yellow]CHECKPOINT 2 (HUMAN-IN-THE-LOOP)[/bold yellow]\n"
                    f"Roadmap JSON: {ws / ARTIFACT_ROADMAP_JSON}\n"
                    f"Roadmap CSV:  {ws / ARTIFACT_ROADMAP_CSV}\n"
                    f"Sau khi duyệt Roadmap & các lệnh MERGE, xuất Content Brief cho Sprint 1 bằng lệnh:\n"
                    f"  python -m src.main brief --project {res.project_slug} --sprint 1",
                    title=f"Job {res.job_id[:8]} — Awaiting Approval",
                    border_style="yellow",
                )
            )
        elif res.paused_at_checkpoint is None:
            console.print(
                f"[bold green]Completed stages {res.executed_stages}[/bold green] "
                f"for project [cyan]{res.project_slug}[/cyan] (job={res.job_id[:8]})."
            )
    except (FileNotFoundError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("brief")
def strategy_brief(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    sprint: int | None = typer.Option(
        None, "--sprint", help="Generate briefs for all nodes in a given sprint week."
    ),
    node_id: str | None = typer.Option(
        None, "--node-id", help="Generate brief for a single specific node_id (e.g. node_001)."
    ),
    from_tickets: Path | None = typer.Option(
        None,
        "--from-tickets",
        help="Optional path to Module 3 `{date}_action_tickets.json` to generate REFRESH/MERGE/NEW briefs.",
    ),
) -> None:
    """Run Strategy Agent Pipeline B (Stage 7 on-demand) to generate JSON + Markdown Content Briefs."""
    settings, db, project_service = _bootstrap()
    try:
        ai_router = AIRouter(settings=settings, project_service=project_service)
        factory = ConnectorFactory(settings=settings, project_service=project_service)

        job_id, briefs = run_strategy_briefs(
            settings=settings,
            project_service=project_service,
            ai_router=ai_router,
            connector_factory=factory,
            project_slug_or_id=project,
            node_id=node_id,
            sprint_week=sprint,
            ticket_file=from_tickets,
        )
        proj = project_service.get_project(project)
        briefs_dir = project_service.project_workspace_dir(proj.slug) / BRIEFS_SUBDIR

        tbl = Table(
            title=f"Stage 7 Content Briefs Generated ({proj.slug}) | Job {job_id[:8]}",
            show_lines=True,
        )
        tbl.add_column("Node ID", style="bold cyan", no_wrap=True)
        tbl.add_column("Action", justify="center", no_wrap=True)
        tbl.add_column("Main Keyword")
        tbl.add_column("Word Range", justify="center", no_wrap=True)
        tbl.add_column("KB Refs", justify="right", no_wrap=True)
        tbl.add_column("Output Files")

        for b in briefs:
            min_w, max_w = b.target_word_count_range
            tbl.add_row(
                b.node_id,
                b.action_tag,
                b.main_keyword,
                f"{min_w}-{max_w}",
                str(len(b.kb_references)),
                f"{briefs_dir / f'{b.slug}_brief.json'}\n{briefs_dir / f'{b.slug}_brief.md'}",
            )
        console.print(tbl)
    except (FileNotFoundError, KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


# ==============================================================================
# MODULE 2: CONTENT & GEO/AEO AGENT COMMANDS (`write`, `write-sprint`, `publish-draft`)
# ==============================================================================
def _render_pre_qa_table(results: list[ContentPipelineResult], title: str) -> None:
    tbl = Table(title=title, show_lines=True)
    tbl.add_column("Slug", style="bold cyan")
    tbl.add_column("Action", justify="center")
    tbl.add_column("Pre-QA", justify="center")
    tbl.add_column("Words", justify="right")
    tbl.add_column("GEO", justify="right")
    tbl.add_column("Links", justify="right")
    tbl.add_column("TODO", justify="right")
    tbl.add_column("CMS Status", justify="center")

    for r in results:
        qa = r.pre_qa_report
        qa_badge = "[bold green]PASS[/bold green]" if qa.passed else "[bold yellow]WARN[/bold yellow]"
        cms_cell = (
            f"[bold green]{r.final_payload.cms_status}[/bold green] (#{r.final_payload.cms_post_id})"
            if r.final_payload.cms_post_id is not None
            else "local"
        )
        tbl.add_row(
            r.slug,
            r.action_tag,
            qa_badge,
            str(qa.word_count),
            f"{qa.geo_readiness_score}/100",
            str(qa.internal_links_injected),
            str(qa.placeholder_count),
            cms_cell,
        )
    console.print(tbl)

    for r in results:
        cms_line = (
            f"CMS Draft Edit URL: {r.final_payload.cms_edit_url} (status={r.final_payload.cms_status})\n"
            if r.final_payload.cms_edit_url
            else "CMS Draft: Chưa đẩy (chạy thêm `--push-cms` hoặc `publish-draft`)\n"
        )
        console.print(
            f"[bold cyan]{r.slug}[/bold cyan] -> {r.article_dir / 'final_payload.json'} | {cms_line.strip()}"
        )


@app.command("write")
def content_write(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    slug: str = typer.Option(..., "--slug", "-s", help="Article slug matching `{slug}_brief.json`."),
    push_cms: bool = typer.Option(
        False,
        "--push-cms",
        help="Push packaged article to WordPress strictly as DRAFT after Pre-QA.",
    ),
    image_mode: str | None = typer.Option(
        None,
        "--image-mode",
        help="Override IMAGE_MODE: 'placeholder' or 'generate'.",
    ),
) -> None:
    """Run Module 2 Content & GEO/AEO Agent (Stages 8 -> 13) for a single article slug."""
    settings, db, project_service = _bootstrap()
    try:
        if image_mode is not None and image_mode not in ("placeholder", "generate"):
            raise typer.BadParameter("`--image-mode` must be 'placeholder' or 'generate'.")
        ai_router = AIRouter(settings=settings, project_service=project_service)
        factory = ConnectorFactory(settings=settings, project_service=project_service)

        res = run_content_pipeline(
            settings=settings,
            project_service=project_service,
            ai_router=ai_router,
            connector_factory=factory,
            project_slug_or_id=project,
            slug=slug,
            push_cms=push_cms,
            image_mode=image_mode,  # type: ignore[arg-type]
        )
        _render_pre_qa_table(
            [res],
            title=f"Module 2 Pre-QA Summary ({res.project_slug}) | Job {res.job_id[:8]}",
        )
        if res.pre_qa_report.warnings:
            console.print(
                Panel.fit(
                    "\n".join(f"- {w}" for w in res.pre_qa_report.warnings),
                    title="Pre-QA Warnings / Editor Checklist",
                    border_style="yellow",
                )
            )
    except (FileNotFoundError, KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("write-sprint")
def content_write_sprint(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    sprint: int = typer.Option(..., "--sprint", min=1, help="Sprint week number to produce."),
    push_cms: bool = typer.Option(
        False,
        "--push-cms",
        help="Push each produced article to WordPress strictly as DRAFT.",
    ),
    image_mode: str | None = typer.Option(
        None,
        "--image-mode",
        help="Override IMAGE_MODE: 'placeholder' or 'generate'.",
    ),
) -> None:
    """Run Module 2 (Stages 8 -> 13) sequentially for all briefed articles in a Sprint week."""
    settings, db, project_service = _bootstrap()
    try:
        if image_mode is not None and image_mode not in ("placeholder", "generate"):
            raise typer.BadParameter("`--image-mode` must be 'placeholder' or 'generate'.")
        ai_router = AIRouter(settings=settings, project_service=project_service)
        factory = ConnectorFactory(settings=settings, project_service=project_service)

        batch_job_id, results = run_content_sprint(
            settings=settings,
            project_service=project_service,
            ai_router=ai_router,
            connector_factory=factory,
            project_slug_or_id=project,
            sprint_week=sprint,
            push_cms=push_cms,
            image_mode=image_mode,  # type: ignore[arg-type]
        )
        _render_pre_qa_table(
            results,
            title=f"Module 2 Sprint {sprint} Produced ({len(results)} articles) | Job {batch_job_id[:8]}",
        )
    except (FileNotFoundError, KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("publish-draft")
def content_publish_draft(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    slug: str = typer.Option(
        ..., "--slug", "-s", help="Article slug matching `08_articles/{slug}/final_payload.json`."
    ),
) -> None:
    """Push an existing `final_payload.json` (after human edits) to WordPress strictly as DRAFT."""
    settings, db, project_service = _bootstrap()
    try:
        ai_router = AIRouter(settings=settings, project_service=project_service)
        factory = ConnectorFactory(settings=settings, project_service=project_service)

        job_id, updated = run_publish_draft(
            settings=settings,
            project_service=project_service,
            ai_router=ai_router,
            connector_factory=factory,
            project_slug_or_id=project,
            slug=slug,
        )
        console.print(
            Panel.fit(
                f"Project: [bold cyan]{updated.project_slug}[/bold cyan]\n"
                f"Slug: [bold]{updated.slug}[/bold]\n"
                f"CMS Post ID: [bold green]{updated.cms_post_id}[/bold green]\n"
                f"CMS Status: [bold yellow]{updated.cms_status}[/bold yellow] (Draft-Only Guardrail)\n"
                f"Edit URL: {updated.cms_edit_url}\n"
                f"Job ID: {job_id[:8]}",
                title="WordPress Draft Pushed Safely",
                border_style="green",
            )
        )
    except (FileNotFoundError, KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


# ==============================================================================
# MODULE 3: TECHNICAL AUDIT & PERFORMANCE MONITORING COMMANDS
# (`monitor`, `audit`, `log-change`, `watch-competitors`)
# ==============================================================================
def _parse_optional_iso_date(raw: str | None) -> date | None:
    if raw is None or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise typer.BadParameter(f"Expected ISO date YYYY-MM-DD, got '{raw}'.") from exc


@app.command("monitor")
def monitoring_run(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    run_date: str | None = typer.Option(
        None, "--date", help="Optional snapshot/report date (YYYY-MM-DD, defaults to today)."
    ),
    compare: str = typer.Option(
        "prev", "--compare", help="Comparison window mode: 'prev' (prior 28d) or 'yoy'."
    ),
    with_cwv: bool = typer.Option(
        True,
        "--with-cwv/--no-cwv",
        help="Include Mobile Core Web Vitals checks in Stage 15 (capped 5-10 URLs).",
    ),
    send_notify: bool = typer.Option(
        True,
        "--notify/--no-notify",
        help="Dispatch urgent/weekly alerts via NotifyConnector.",
    ),
    max_cwv_urls: int = typer.Option(
        8, "--max-cwv-urls", min=1, max=10, help="Max representative URLs checked by PSI."
    ),
) -> None:
    """Run full read-only Module 3 Monitoring pipeline (Stages 14 -> 18) for a project."""
    settings, db, project_service = _bootstrap()
    try:
        if compare not in ("prev", "yoy"):
            raise typer.BadParameter("`--compare` must be 'prev' or 'yoy'.")
        parsed_date = _parse_optional_iso_date(run_date)
        ai_router = AIRouter(settings=settings, project_service=project_service)
        factory = ConnectorFactory(settings=settings, project_service=project_service)

        res = run_monitoring_pipeline(
            settings=settings,
            project_service=project_service,
            ai_router=ai_router,
            connector_factory=factory,
            project_slug_or_id=project,
            run_date=parsed_date,
            compare_mode=compare,  # type: ignore[arg-type]
            with_cwv=with_cwv,
            send_notifications=send_notify,
            max_cwv_urls=max_cwv_urls,
        )

        perf = res.perf_snapshot
        audit = res.tech_audit
        tkts = res.tickets_artifact

        summary_tbl = Table(
            title=f"Module 3 Monitoring Summary ({res.project_slug}) | {res.run_date} | Job {res.job_id[:8]}",
            show_lines=True,
        )
        summary_tbl.add_column("Stage / Metric", style="bold")
        summary_tbl.add_column("Value")
        summary_tbl.add_row(
            "Stage 14 — GSC Clicks",
            f"{perf.total_current_clicks:,} vs {perf.total_prev_clicks:,} ({perf.site_clicks_change_pct:+.1f}%)",
        )
        summary_tbl.add_row("Stage 14 — URL Flags", str(perf.flag_counts))
        summary_tbl.add_row(
            "Stage 15 — Tech Audit (Read-Only)",
            f"Crawled={audit.crawled_url_count} | Issues={len(audit.issues)} | Severity={audit.severity_counts}",
        )
        summary_tbl.add_row(
            "Stage 16 — Change Log Impact",
            f"Tracked={res.changelog_summary.total_tracked_entries} | Verdicts={res.changelog_summary.verdict_counts}",
        )
        summary_tbl.add_row(
            "Stage 17 — Competitor Radar",
            f"Competitors={res.competitor_summary.competitors_scanned} | "
            f"New URLs={sum(len(d.new_urls_detected) for d in res.competitor_summary.diffs)}",
        )
        summary_tbl.add_row(
            "Stage 18 — Action Tickets",
            f"Total={tkts.summary_counts.get('TOTAL', 0)} "
            f"(P0={tkts.summary_counts.get('P0_URGENT', 0)}, "
            f"P1={tkts.summary_counts.get('P1_HIGH', 0)}, "
            f"P2={tkts.summary_counts.get('P2_MEDIUM', 0)})",
        )
        summary_tbl.add_row(
            "Stage 18 — Alerts",
            f"Urgent={'SENT' if res.urgent_alert and res.urgent_alert.delivered else 'NONE'} | "
            f"Weekly={'SENT' if res.weekly_alert and res.weekly_alert.delivered else 'SKIPPED'}",
        )
        console.print(summary_tbl)

        console.print(
            Panel.fit(
                f"{res.executive_summary.executive_overview}\n\n"
                f"Tickets JSON: {res.tickets_path}\n"
                f"Weekly Report: {res.report_path}",
                title="Executive Summary (Read-Only)",
                border_style="cyan",
            )
        )
    except (FileNotFoundError, KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("audit")
def monitoring_audit(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    with_cwv: bool = typer.Option(
        False, "--with-cwv", help="Also measure Mobile Core Web Vitals via PageSpeed Insights API."
    ),
    audit_date: str | None = typer.Option(
        None, "--date", help="Optional audit date (YYYY-MM-DD, defaults to today)."
    ),
    max_cwv_urls: int = typer.Option(
        8, "--max-cwv-urls", min=1, max=10, help="Max representative URLs checked by PSI."
    ),
) -> None:
    """Run Stage 15 Read-Only Technical SEO Audit (+ optional Mobile CWV)."""
    settings, db, project_service = _bootstrap()
    try:
        parsed_date = _parse_optional_iso_date(audit_date)
        ai_router = AIRouter(settings=settings, project_service=project_service)
        factory = ConnectorFactory(settings=settings, project_service=project_service)

        job_id, audit = run_tech_audit_pipeline(
            settings=settings,
            project_service=project_service,
            ai_router=ai_router,
            connector_factory=factory,
            project_slug_or_id=project,
            audit_date=parsed_date,
            with_cwv=with_cwv,
            max_cwv_urls=max_cwv_urls,
        )

        tbl = Table(
            title=f"Stage 15 Tech Audit ({audit.project_slug}) | Read-Only | Job {job_id[:8]}",
            show_lines=True,
        )
        tbl.add_column("Severity", justify="center", no_wrap=True)
        tbl.add_column("Category", no_wrap=True)
        tbl.add_column("URL")
        tbl.add_column("Detail")
        for issue in audit.issues[:25]:
            tbl.add_row(issue.severity, issue.category, issue.url, issue.detail)
        console.print(tbl)

        if audit.cwv_records:
            cwv_tbl = Table(title="Core Web Vitals (Mobile)", show_lines=True)
            cwv_tbl.add_column("URL")
            cwv_tbl.add_column("Score", justify="right")
            cwv_tbl.add_column("LCP (ms)", justify="right")
            cwv_tbl.add_column("CLS", justify="right")
            cwv_tbl.add_column("Status", justify="center")
            for r in audit.cwv_records:
                cwv_tbl.add_row(
                    r.url,
                    f"{r.performance_score}/100",
                    f"{r.lcp_ms:.0f}",
                    f"{r.cls:.3f}",
                    r.status,
                )
            console.print(cwv_tbl)

        console.print(
            f"[bold green]Tech audit completed[/bold green] "
            f"(crawled={audit.crawled_url_count}, issues={len(audit.issues)}, severity={audit.severity_counts})"
        )
    except (FileNotFoundError, KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("log-change")
def monitoring_log_change(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    url: str = typer.Option(..., "--url", "-u", help="Published / refreshed / merged URL."),
    action: str = typer.Option(
        ..., "--action", "-a", help="Action type: NEW | REFRESH | MERGE."
    ),
    deployed_date: str | None = typer.Option(
        None, "--date", help="Deployment date YYYY-MM-DD (defaults to today)."
    ),
    baseline_clicks: int | None = typer.Option(
        None, "--baseline-clicks", help="Optional manual 28d baseline clicks override."
    ),
    baseline_pos: float | None = typer.Option(
        None, "--baseline-pos", help="Optional manual 28d baseline avg position override."
    ),
    notes: str = typer.Option("", "--notes", help="Optional change notes."),
) -> None:
    """Record a published/refreshed URL into `09_monitoring/change_log.json` for 14/30/60d tracking."""
    settings, db, project_service = _bootstrap()
    try:
        action_upper = action.strip().upper()
        if action_upper not in ("NEW", "REFRESH", "MERGE"):
            raise typer.BadParameter("`--action` must be one of NEW, REFRESH, MERGE.")
        parsed_date = _parse_optional_iso_date(deployed_date)
        ai_router = AIRouter(settings=settings, project_service=project_service)
        factory = ConnectorFactory(settings=settings, project_service=project_service)

        job_id, entry = run_log_change_pipeline(
            settings=settings,
            project_service=project_service,
            ai_router=ai_router,
            connector_factory=factory,
            project_slug_or_id=project,
            url=url,
            action_type=action_upper,  # type: ignore[arg-type]
            deployed_date=parsed_date,
            baseline_clicks_28d=baseline_clicks,
            baseline_pos_28d=baseline_pos,
            notes=notes,
        )
        console.print(
            Panel.fit(
                f"Entry ID: [bold cyan]{entry.entry_id}[/bold cyan]\n"
                f"URL: {entry.url}\n"
                f"Action: [bold]{entry.action_type}[/bold]\n"
                f"Deployed Date: {entry.deployed_date}\n"
                f"Baseline 28d Clicks: {entry.baseline_clicks_28d} | Pos: {entry.baseline_pos_28d}\n"
                f"Job ID: {job_id[:8]}",
                title="Change Log Recorded (14D / 30D / 60D Tracking)",
                border_style="green",
            )
        )
    except (FileNotFoundError, KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("watch-competitors")
def monitoring_watch_competitors(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    scan_date: str | None = typer.Option(
        None, "--date", help="Optional scan date (YYYY-MM-DD, defaults to today)."
    ),
) -> None:
    """Run Stage 17 Competitor Sitemap Diff Watch to detect newly published competitor topics."""
    settings, db, project_service = _bootstrap()
    try:
        parsed_date = _parse_optional_iso_date(scan_date)
        ai_router = AIRouter(settings=settings, project_service=project_service)
        factory = ConnectorFactory(settings=settings, project_service=project_service)

        job_id, summary = run_competitor_watch_pipeline(
            settings=settings,
            project_service=project_service,
            ai_router=ai_router,
            connector_factory=factory,
            project_slug_or_id=project,
            scan_date=parsed_date,
        )

        tbl = Table(
            title=f"Stage 17 Competitor Radar ({summary.project_slug}) | {summary.scan_date} | Job {job_id[:8]}",
            show_lines=True,
        )
        tbl.add_column("Competitor Domain", style="bold cyan", overflow="fold")
        tbl.add_column("Prev Scan", justify="center")
        tbl.add_column("Total URLs", justify="right")
        tbl.add_column("New URLs", justify="right")
        tbl.add_column("Removed", justify="right")
        tbl.add_column("Inferred New Topics", overflow="fold")
        for d in summary.diffs:
            tbl.add_row(
                d.competitor_domain,
                d.prev_scan_date or "baseline",
                str(d.total_urls_current),
                str(len(d.new_urls_detected)),
                str(len(d.removed_urls_detected)),
                ", ".join(d.inferred_new_topics[:5]) or "-",
            )
        console.print(tbl)
        console.print(
            f"[bold green]Competitor watch completed[/bold green] "
            f"(competitors={summary.competitors_scanned}, snapshots={len(summary.snapshot_paths)})"
        )
    except (FileNotFoundError, KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


# ==============================================================================
# MODULE 4: QA GATEKEEPER & ORCHESTRATOR COMMANDS
# (`orchestrate`, `status`, `review`, `approve`, `reject`, `bot`)
# ==============================================================================
def _build_orchestrator(
    settings: Settings, db: DatabaseManager, project_service: ProjectService
) -> SEOOrchestrator:
    ai_router = AIRouter(settings=settings, project_service=project_service)
    factory = ConnectorFactory(settings=settings, project_service=project_service)
    return SEOOrchestrator(
        settings=settings,
        db=db,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=factory,
    )


def _orch_status_badge(status: OrchestratorJobStatus) -> str:
    palette = {
        OrchestratorJobStatus.QUEUED: "[dim]QUEUED[/dim]",
        OrchestratorJobStatus.BRIEFING: "[cyan]BRIEFING[/cyan]",
        OrchestratorJobStatus.BRIEF_READY: "[cyan]BRIEF_READY[/cyan]",
        OrchestratorJobStatus.DRAFTING: "[blue]DRAFTING[/blue]",
        OrchestratorJobStatus.QA_CHECKING: "[magenta]QA_CHECKING[/magenta]",
        OrchestratorJobStatus.REVISION_REQUIRED: "[yellow]REVISION_REQUIRED[/yellow]",
        OrchestratorJobStatus.AWAITING_APPROVAL: "[bold yellow]AWAITING_APPROVAL[/bold yellow]",
        OrchestratorJobStatus.AWAITING_MEDIA: "[bold magenta]AWAITING_MEDIA[/bold magenta]",
        OrchestratorJobStatus.MEDIA_APPROVED: "[bold cyan]MEDIA_APPROVED[/bold cyan]",
        OrchestratorJobStatus.APPROVED: "[green]APPROVED[/green]",
        OrchestratorJobStatus.PUSHING_CMS: "[green]PUSHING_CMS[/green]",
        OrchestratorJobStatus.DEPLOYED_MONITORING: "[bold green]DEPLOYED_MONITORING[/bold green]",
        OrchestratorJobStatus.REJECTED: "[red]REJECTED[/red]",
        OrchestratorJobStatus.FAILED_NEEDS_HUMAN: "[bold red]FAILED_NEEDS_HUMAN[/bold red]",
    }
    return palette.get(status, status.value)


@app.command("orchestrate")
def orchestrate_run(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    ingest_tickets: bool = typer.Option(
        False,
        "--ingest-tickets",
        help="Read latest Module 3 `action_tickets.json`, alert FIX_TECH & queue REFRESH/MERGE/GAP jobs.",
    ),
    ticket_file: Path | None = typer.Option(
        None,
        "--ticket-file",
        help="Optional explicit path to Module 3 `{date}_action_tickets.json`.",
    ),
    sprint: int | None = typer.Option(
        None, "--sprint", min=1, help="Ingest actionable nodes for a Module 1 Sprint week."
    ),
    job_id: str | None = typer.Option(
        None, "--job-id", help="Process/resume one specific Orchestrator job ID."
    ),
    no_run: bool = typer.Option(
        False,
        "--no-run",
        help="Only ingest jobs into SQLite queue without immediately executing them.",
    ),
    image_mode: str | None = typer.Option(
        None, "--image-mode", help="Optional IMAGE_MODE override: 'placeholder' or 'generate'."
    ),
) -> None:
    """Ingest jobs from M3/M1 and run the closed-loop M1 -> M2 -> QA Gatekeeper State Machine."""
    settings, db, project_service = _bootstrap()
    try:
        if image_mode is not None and image_mode not in ("placeholder", "generate"):
            raise typer.BadParameter("`--image-mode` must be 'placeholder' or 'generate'.")

        proj = project_service.get_project(project)
        orch = _build_orchestrator(settings, db, project_service)
        target_job_ids: list[str] = []

        if ingest_tickets or ticket_file is not None:
            ing = orch.ingest_from_m3_tickets(proj.id, ticket_file=ticket_file)
            console.print(
                f"[bold cyan]Ingested M3 Tickets[/bold cyan] ({ing.source}): "
                f"created={len(ing.created_jobs)}, skipped_duplicates={len(ing.skipped_duplicates)}, "
                f"tech_alerts={len(ing.tech_tickets_notified)}"
            )
            target_job_ids.extend(j.job_id for j in ing.created_jobs)

        if sprint is not None:
            ing = orch.ingest_from_m1_sprint(proj.id, sprint_week=sprint)
            console.print(
                f"[bold cyan]Ingested M1 Sprint {sprint}[/bold cyan]: "
                f"created={len(ing.created_jobs)}, skipped_duplicates={len(ing.skipped_duplicates)}"
            )
            target_job_ids.extend(j.job_id for j in ing.created_jobs)

        if job_id is not None:
            if job_id not in target_job_ids:
                target_job_ids.append(job_id)

        # If neither ingest nor explicit job_id was passed, resume all pending processable jobs
        if not ingest_tickets and ticket_file is None and sprint is None and job_id is None:
            pending = orch.store.list_jobs(proj.id, statuses=list(PROCESSABLE_JOB_STATUSES))
            target_job_ids.extend(j.job_id for j in pending)

        if no_run:
            console.print(
                f"[yellow]Queued {len(target_job_ids)} job(s) (--no-run enabled). "
                f"Chạy `status --project {proj.slug}` để xem hàng đợi.[/yellow]"
            )
            return

        if not target_job_ids:
            console.print(
                f"[yellow]Không có job mới hoặc job đang chờ xử lý cho dự án '{proj.slug}'.[/yellow]"
            )
            return

        tbl = Table(
            title=f"Orchestrator Execution Summary ({proj.slug})", show_lines=True
        )
        tbl.add_column("Job ID", style="bold cyan", overflow="fold")
        tbl.add_column("Source", overflow="fold")
        tbl.add_column("Slug", overflow="fold")
        tbl.add_column("Status", justify="center")
        tbl.add_column("Rev", justify="center")
        tbl.add_column("QA Score", justify="right")
        tbl.add_column("Verdict", justify="center")

        processed_jobs = []
        for jid in target_job_ids:
            final_job, _qa = orch.process_job(
                jid,
                project_slug_or_id=proj.id,
                image_mode=image_mode,  # type: ignore[arg-type]
            )
            processed_jobs.append(final_job)
            score_str = (
                f"{final_job.last_qa_score:.1f}/100"
                if final_job.last_qa_score is not None
                else "-"
            )
            tbl.add_row(
                final_job.job_id,
                final_job.source_type,
                final_job.slug,
                _orch_status_badge(final_job.status),
                f"{final_job.revision_count}/{final_job.max_revisions}",
                score_str,
                final_job.last_qa_verdict or "-",
            )

        console.print(tbl)
        for fj in processed_jobs:
            score_txt = f"{fj.last_qa_score:.1f}/100" if fj.last_qa_score is not None else "-"
            console.print(
                f"[bold cyan]{fj.job_id}[/bold cyan] | status={fj.status.value} | "
                f"qa={score_txt} ({fj.last_qa_verdict or '-'}) | rev={fj.revision_count}/{fj.max_revisions}"
            )
        console.print(
            f"Bước tiếp theo: Duyệt các bài đạt QA bằng `python -m src.main review --project {proj.slug}` "
            f"hoặc `approve --project {proj.slug} --job-id <JOB_ID>`."
        )
    except (FileNotFoundError, KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("status")
def orchestrator_status(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    status_filter: str | None = typer.Option(
        None, "--status", help="Optional filter by OrchestratorJobStatus (e.g. AWAITING_APPROVAL)."
    ),
) -> None:
    """Display Rich table of all Orchestrator jobs, QA scores, and today's AI spend."""
    settings, db, project_service = _bootstrap()
    try:
        proj = project_service.get_project(project)
        orch = _build_orchestrator(settings, db, project_service)
        jobs = orch.store.list_jobs(proj.id, status=status_filter)
        spent, limit = orch.guardrails.get_daily_budget_status(proj.id)

        tbl = Table(
            title=(
                f"Orchestrator Job Queue — {proj.slug} | "
                f"Daily AI Spend: ${spent:.4f} / ${limit:.2f}"
            ),
            show_lines=True,
        )
        tbl.add_column("Job ID", style="bold cyan", overflow="fold")
        tbl.add_column("Source", overflow="fold")
        tbl.add_column("Slug", overflow="fold")
        tbl.add_column("Status", justify="center")
        tbl.add_column("Rev", justify="center")
        tbl.add_column("QA Score", justify="right")
        tbl.add_column("CMS Post", justify="center")

        if not jobs:
            console.print(
                f"[yellow]Chưa có Orchestrator job nào cho dự án '{proj.slug}' "
                f"(Daily AI Spend: ${spent:.4f} / ${limit:.2f}).[/yellow]"
            )
            return

        for j in jobs:
            score_str = f"{j.last_qa_score:.1f}" if j.last_qa_score is not None else "-"
            cms_str = (
                f"{j.cms_status} (#{j.cms_post_id})"
                if j.cms_post_id is not None
                else "-"
            )
            tbl.add_row(
                j.job_id,
                j.source_type,
                j.slug,
                _orch_status_badge(j.status),
                f"{j.revision_count}/{j.max_revisions}",
                score_str,
                cms_str,
            )
        console.print(tbl)
        for j in jobs:
            console.print(f"- {j.job_id}: {j.status.value} (qa={j.last_qa_score})")
    except (ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("review")
def orchestrator_review(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
) -> None:
    """Open interactive Rich CLI review queue for jobs in `AWAITING_APPROVAL`."""
    settings, db, project_service = _bootstrap()
    try:
        orch = _build_orchestrator(settings, db, project_service)
        run_cli_review_session(orch, project, console=console)
    except (FileNotFoundError, KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("approve")
def orchestrator_approve(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    job_id: str = typer.Option(..., "--job-id", help="Orchestrator job_id to approve."),
    mode: str = typer.Option(
        "draft", "--mode", help="CMS mode: 'draft' (Safe-by-Default) or 'publish'."
    ),
    confirm_publish: bool = typer.Option(
        False,
        "--confirm-publish",
        help="Explicit human confirmation required together with ALLOW_AUTO_PUBLISH_ON_APPROVE=true for live publish.",
    ),
    notes: str = typer.Option("", "--notes", help="Optional reviewer approval notes."),
) -> None:
    """Approve an `AWAITING_APPROVAL` job -> push WordPress Draft -> record Module 3 Change Log."""
    settings, db, project_service = _bootstrap()
    try:
        orch = _build_orchestrator(settings, db, project_service)
        res = orch.approve_job(
            job_id,
            project_slug_or_id=project,
            mode=mode,
            confirm_live_publish=confirm_publish,
            actor="human_cli",
            channel="cli",
            notes=notes,
        )
        console.print(
            Panel.fit(
                f"Job ID: [bold cyan]{res.job.job_id}[/bold cyan]\n"
                f"Status: [bold green]{res.job.status.value}[/bold green]\n"
                f"WordPress: [bold]{res.cms_status}[/bold] (Post #{res.cms_post_id})\n"
                f"Edit URL: {res.cms_edit_url}\n"
                f"Module 3 Change Log Entry: [bold cyan]{res.changelog_entry_id}[/bold cyan]",
                title="Job Approved, Pushed to CMS & Handed Off to Module 3",
                border_style="green",
            )
        )
    except (FileNotFoundError, KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("reject")
def orchestrator_reject(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    job_id: str = typer.Option(..., "--job-id", help="Orchestrator job_id to reject."),
    reason: str = typer.Option("", "--reason", help="Optional rejection reason."),
) -> None:
    """Reject and cancel an Orchestrator job."""
    settings, db, project_service = _bootstrap()
    try:
        orch = _build_orchestrator(settings, db, project_service)
        res = orch.reject_job(
            job_id,
            reason=reason,
            project_slug_or_id=project,
            actor="human_cli",
            channel="cli",
        )
        console.print(
            f"[bold red]REJECTED[/bold red] job [cyan]{res.job.job_id}[/cyan] "
            f"(reason={reason or 'n/a'})."
        )
    except (KeyError, ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


@app.command("bot")
def orchestrator_bot(
    project: str = typer.Option(..., "--project", "-p", help="Project slug or ID."),
    once: bool = typer.Option(
        False, "--once", help="Poll Telegram updates once and exit (useful for cron/tests)."
    ),
    poll_interval: float = typer.Option(
        2.0, "--poll-interval", min=0.5, help="Polling interval in seconds."
    ),
) -> None:
    """Run Telegram Approval Bot listening for `/status`, `/approve`, `/revise`, `/reject`."""
    settings, db, project_service = _bootstrap()
    try:
        orch = _build_orchestrator(settings, db, project_service)
        bot = TelegramApprovalBot(orchestrator=orch, project_slug_or_id=project)
        console.print(
            f"[bold cyan]Telegram Approval Bot[/bold cyan] for project '{bot.project_slug}' "
            f"(mode={bot.connector_mode}, token_configured={bool(bot.bot_token)})"
        )
        if once:
            _offset, replies = bot.poll_once()
            console.print(f"Processed single poll: {len(replies)} reply(ies) sent.")
        else:
            bot.run_polling(poll_interval=poll_interval)
    except (ProjectNotFoundError, SEOAgentError, ValueError) as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=1)
    finally:
        db.dispose()


if __name__ == "__main__":
    app()
