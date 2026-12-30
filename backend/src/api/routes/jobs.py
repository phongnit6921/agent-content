"""Orchestrator Jobs CRUD, Background Execution, Retry & Realtime SSE Stream."""

from __future__ import annotations

import asyncio
import json
import time

from src.core.job_recovery import (
    JobRecoveryConflictError,
    JobRecoveryInvalidStateError,
    return_job_to_strategy,
    rewrite_job_from_scratch,
)
from src.core.job_strategy import plan_keyword_job, commit_plan_node
from src.core.strategy_lock import strategy_lock
from src.api.strategy_guard import require_strategy_idle
from src.models.strategy_alignment import JobStrategyPlan
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from src.api.deps import AppContainer, get_container, resolve_project
from src.api.security_local import resolve_verified_operator_actor
from src.api.schemas import (
    CreateJobItemRequest,
    CreateJobsRequest,
    CreateJobsResponse,
    JobAuditEntry,
    JobDetailResponse,
    JobListResponse,
    JobRecoveryResponse,
    ReturnJobToStrategyRequest,
    RewriteJobFromScratchRequest,
)
from src.core.db_models import AuditLogORM, JobORM, OrchestratorJobORM, ProjectORM
from src.core.state_machine import PROCESSABLE_JOB_STATUSES, coerce_status
from src.models.monitoring import ActionTicket, ActionTicketsArtifact, TicketAction
from src.models.orchestrator import JobSourceType, OrchestratorJobRecord, OrchestratorJobStatus
from src.models.project import ProjectRead
from src.models.roadmap import RoadmapArtifact
from src.stages.monitoring_common import MONITORING_SUBDIR, TICKETS_SUBDIR
from src.stages.stage7_content_brief import _resolve_brief_slug
from src.stages.stage19_qa_deterministic import load_qa_rubric
from src.stages.strategy_common import ARTIFACT_ROADMAP_JSON
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.text_norm import extract_url_slug, normalize_url, slugify
from src.utils.url_structure import load_project_url_structure

router = APIRouter(prefix="/api/jobs", tags=["Jobs"])

RESTING_STATUSES: frozenset[str] = frozenset(
    {
        OrchestratorJobStatus.AWAITING_APPROVAL.value,
        OrchestratorJobStatus.AWAITING_MEDIA.value,
        OrchestratorJobStatus.MEDIA_APPROVED.value,
        OrchestratorJobStatus.CMS_DRAFT_PUSHED.value,
        OrchestratorJobStatus.DEPLOYED_MONITORING.value,
        OrchestratorJobStatus.REJECTED.value,
        OrchestratorJobStatus.FAILED_NEEDS_HUMAN.value,
    }
)


def _format_sse(event: str, data: dict[str, Any], *, event_id: int | None = None) -> str:
    prefix = f"id: {event_id}\n" if event_id is not None else ""
    return f"{prefix}event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _run_job_with_events(container: AppContainer, job_id: str, project_id: str) -> None:
    """Execute `orchestrator.process_job` while publishing SSE lifecycle updates."""
    container.task_runner.events.publish(
        job_id,
        "status_update",
        {"job_id": job_id, "project_id": project_id, "status": "BRIEFING", "message": "Bắt đầu chạy Orchestrator..."},
    )
    try:
        final_job, qa_res = container.orchestrator.process_job(
            job_id, project_slug_or_id=project_id
        )
        container.task_runner.events.publish(
            job_id,
            "status_update",
            {
                "job_id": final_job.job_id,
                "project_id": final_job.project_id,
                "status": final_job.status.value,
                "last_qa_score": final_job.last_qa_score,
                "last_qa_verdict": final_job.last_qa_verdict,
                "error_message": final_job.error_message,
                "summary": qa_res.summary_for_human if qa_res else "",
            },
        )
    except Exception as exc:
        current = container.orchestrator.store.get_job(job_id)
        container.task_runner.events.publish(
            job_id,
            "status_update",
            {
                "job_id": current.job_id,
                "project_id": current.project_id,
                "status": current.status.value,
                "error_message": str(exc),
            },
        )


def _write_manual_ticket_artifact(
    container: AppContainer,
    project: ProjectRead,
    *,
    action_tag: str,
    target_url: str,
    article_slug: str,
    main_keyword: str,
    cannibal_urls: list[str],
) -> tuple[Path, str]:
    """Create a project-isolated ActionTicket JSON so Stage 7 can brief ad-hoc UI jobs."""
    today_str = date.today().isoformat()
    tickets_dir = (
        container.project_service.project_workspace_dir(project.slug)
        / MONITORING_SUBDIR
        / TICKETS_SUBDIR
    )
    tickets_dir.mkdir(parents=True, exist_ok=True)

    suggested: TicketAction = (
        "REFRESH"
        if action_tag == "REFRESH"
        else ("MERGE" if action_tag == "MERGE" else "NEW_COMPETITOR_GAP")
    )
    ticket_id = f"manual_{int(time.time() * 1000)}_{article_slug[:24]}"
    ticket = ActionTicket(
        ticket_id=ticket_id,
        project_id=project.id,
        created_date=today_str,
        url=target_url,
        suggested_action=suggested,
        priority="P1_HIGH",
        reason=f"Created from Web Dashboard ({action_tag}) for keyword '{main_keyword}'",
        supporting_metrics={
            "query": main_keyword,
            "inferred_topic": main_keyword,
            "cannibal_urls": cannibal_urls,
        },
        status="OPEN",
    )
    artifact = ActionTicketsArtifact(
        project_id=project.id,
        project_slug=project.slug,
        domain=project.domain,
        created_date=today_str,
        summary_counts={suggested: 1},
        tickets=[ticket],
    )
    ticket_file = tickets_dir / f"manual_{today_str}_{article_slug[:40]}_action_tickets.json"
    write_json_artifact(artifact, ticket_file)
    return ticket_file.resolve(), ticket_id


def _load_job_audit_logs(
    container: AppContainer, job: OrchestratorJobRecord, limit: int = 80
) -> list[JobAuditEntry]:
    created_floor = job.created_at
    if created_floor.tzinfo is not None:
        created_floor = created_floor.astimezone(timezone.utc).replace(tzinfo=None)
    created_floor = created_floor - timedelta(seconds=5)

    match_clause = AuditLogORM.target_id == job.job_id
    if job.system_job_id:
        match_clause = match_clause | (AuditLogORM.job_id == job.system_job_id)
    if job.slug:
        match_clause = match_clause | (
            (AuditLogORM.target_id == job.slug)
            & (AuditLogORM.created_at >= created_floor)
        )

    with container.db.session() as sess:
        stmt = (
            select(AuditLogORM)
            .where(
                AuditLogORM.project_id == job.project_id,
                match_clause,
            )
            .order_by(AuditLogORM.created_at.asc())
            .limit(limit)
        )
        rows = sess.scalars(stmt).all()
    entries: list[JobAuditEntry] = []
    for r in rows:
        dt = r.created_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        entries.append(
            JobAuditEntry(
                id=r.id,
                actor=r.actor,
                action=r.action,
                target_type=r.target_type,
                target_id=r.target_id,
                details=json.loads(r.details_json or "{}"),
                created_at=dt,
            )
        )
    return entries


@router.get("", response_model=JobListResponse)
def list_jobs(
    project_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    container: AppContainer = Depends(get_container),
) -> JobListResponse:
    """List Orchestrator jobs (and recent system pipeline jobs) filtered by project & status."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    normalized_status: str | None = None
    if status_filter and status_filter.strip().upper() != "ALL":
        try:
            normalized_status = coerce_status(status_filter).value
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid job status filter '{status_filter}'.",
            ) from exc

    with container.db.session() as sess:
        stmt = (
            select(OrchestratorJobORM, ProjectORM.slug)
            .join(ProjectORM, ProjectORM.id == OrchestratorJobORM.project_id)
            .order_by(OrchestratorJobORM.created_at.desc())
        )
        if resolved_pid is not None:
            stmt = stmt.where(OrchestratorJobORM.project_id == resolved_pid)
        all_rows = sess.execute(stmt).all()

        sys_stmt = select(JobORM).order_by(JobORM.created_at.desc()).limit(30)
        if resolved_pid is not None:
            sys_stmt = sys_stmt.where(JobORM.project_id == resolved_pid)
        sys_rows = sess.scalars(sys_stmt).all()

    all_jobs = [
        container.orchestrator.store._to_job_record(orm, project_slug=slug)
        for orm, slug in all_rows
    ]
    counts = Counter(j.status.value for j in all_jobs)

    filtered = (
        [j for j in all_jobs if j.status.value == normalized_status]
        if normalized_status
        else all_jobs
    )[:limit]

    sys_jobs = [container.project_service._to_job_record(r) for r in sys_rows]
    return JobListResponse(
        jobs=filtered,
        system_jobs=sys_jobs,
        total=len(filtered),
        status_counts=dict(counts),
    )


@router.get("/{job_id}", response_model=JobDetailResponse)
def get_job_detail(
    job_id: str,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> JobDetailResponse:
    """Get a single Orchestrator job with its QA report, audit timeline & approval history."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    qa_report = container.orchestrator.load_latest_qa_report(job)
    audit_logs = _load_job_audit_logs(container, job)
    approvals = container.orchestrator.store.list_approvals(job.project_id, job_id=job.job_id)
    return JobDetailResponse(
        job=job,
        qa_report=qa_report,
        audit_logs=audit_logs,
        approvals=approvals,
    )


@router.post("/preflight", response_model=JobStrategyPlan)
def preflight_job(payload: CreateJobsRequest, container: AppContainer = Depends(get_container)) -> JobStrategyPlan:
    project = resolve_project(payload.project_id, container)
    if len(payload.items) != 1:
        raise HTTPException(status_code=400, detail="Đối chiếu từng từ khóa một.")
    require_strategy_idle(container, project.id)
    item = payload.items[0]
    return plan_keyword_job(container.project_service.project_workspace_dir(project.slug), project.id, project.domain,
        main_keyword=item.main_keyword or (item.slug or "").replace("-", " "), action_tag=item.action_tag,
        target_url=item.target_url, cannibal_urls=item.cannibal_urls,
        cluster_id=item.cluster_id, differentiation_reason=item.differentiation_reason)


@router.post("/create", response_model=CreateJobsResponse, status_code=status.HTTP_201_CREATED)
def create_jobs(
    payload: CreateJobsRequest,
    container: AppContainer = Depends(get_container),
) -> CreateJobsResponse:
    """Create jobs after resolving strategy, serialized per project to avoid queue races."""
    project = resolve_project(payload.project_id, container)
    ws = container.project_service.project_workspace_dir(project.slug)
    with strategy_lock(ws):
        require_strategy_idle(container, project.id)
        return _create_jobs_locked(payload, container)


def _create_jobs_locked(payload: CreateJobsRequest, container: AppContainer) -> CreateJobsResponse:
    project = resolve_project(payload.project_id, container)
    orch = container.orchestrator
    rubric = load_qa_rubric(container.settings)
    max_rev = orch._effective_max_revisions(rubric)

    created_jobs: list[OrchestratorJobRecord] = []
    skipped_duplicates: list[dict[str, Any]] = []
    tech_tickets_notified: list[dict[str, Any]] = []

    ws = container.project_service.project_workspace_dir(project.slug)
    for item in payload.items:
        if not item.node_id:
            preview = plan_keyword_job(ws, project.id, project.domain,
                main_keyword=item.main_keyword or (item.slug or "").replace("-", " "), action_tag=item.action_tag,
                target_url=item.target_url, cannibal_urls=item.cannibal_urls,
                cluster_id=item.cluster_id, differentiation_reason=item.differentiation_reason)
            if preview.decision != "READY":
                raise HTTPException(status_code=409, detail=" ".join(preview.messages))

    # Flow 1: Ingest from latest Module 3 action tickets
    if payload.from_latest_tickets:
        ing = orch.ingest_from_m3_tickets(project.id, notify_tech_issues=True)
        created_jobs.extend(ing.created_jobs)
        skipped_duplicates.extend(ing.skipped_duplicates)
        tech_tickets_notified.extend(ing.tech_tickets_notified)

    # Flow 2: Ingest from Module 1 Sprint week
    if payload.sprint_week is not None:
        ing = orch.ingest_from_m1_sprint(project.id, payload.sprint_week)
        created_jobs.extend(ing.created_jobs)
        skipped_duplicates.extend(ing.skipped_duplicates)

    # Flow 3: Queue selected node_ids from Module 1 Roadmap
    if payload.node_ids:
        rm_path = container.project_service.project_workspace_dir(project.slug) / ARTIFACT_ROADMAP_JSON
        if not rm_path.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="06_roadmap_and_links.json not found. Run Strategy Pipeline first.",
            )
        roadmap = read_json_artifact(RoadmapArtifact, rm_path)
        node_map = {n.node_id: n for n in roadmap.nodes}
        for nid in payload.node_ids:
            node = node_map.get(nid)
            if node is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Roadmap node '{nid}' not found for project '{project.slug}'.",
                )
            article_slug = _resolve_brief_slug(node)
            dedup = orch.guardrails.check_url_deduplication(
                project.id, node.target_url, slug=article_slug
            )
            if dedup.is_duplicate:
                skipped_duplicates.append(
                    {
                        "node_id": node.node_id,
                        "url": node.target_url,
                        "reason": dedup.reason,
                        "conflicting_job_id": dedup.conflicting_job_id,
                    }
                )
                continue
            src_type: JobSourceType = (
                "M3_TICKET_REFRESH"
                if node.action_tag == "REFRESH"
                else ("M3_TICKET_MERGE" if node.action_tag == "MERGE" else "ROADMAP_NEW")
            )
            job = orch.store.create_job(
                project_id=project.id,
                source_type=src_type,
                node_id=node.node_id,
                target_url=node.target_url,
                slug=_resolve_brief_slug(node),
                max_revisions=max_rev,
                actor="web_dashboard",
                metadata={
                    "action_tag": node.action_tag,
                    "main_keyword": node.main_keyword,
                    "sprint_week": node.sprint_week,
                    "cannibal_urls": list(node.cannibal_urls),
                },
            )
            created_jobs.append(job)

    # Flow 4: Explicit items (1-click Decay Refresh, manual URL/Keyword job)
    for item in payload.items:
        job_or_dup = _create_single_item_job(
            container=container, project=project, item=item, max_rev=max_rev
        )
        if isinstance(job_or_dup, OrchestratorJobRecord):
            created_jobs.append(job_or_dup)
        else:
            skipped_duplicates.append(job_or_dup)

    bg_started = False
    if payload.auto_process and created_jobs:
        if payload.run_async:
            bg_started = True
            for j in created_jobs:
                container.task_runner.submit(
                    j.job_id, _run_job_with_events, container, j.job_id, project.id
                )
        else:
            updated_list: list[OrchestratorJobRecord] = []
            for j in created_jobs:
                _run_job_with_events(container, j.job_id, project.id)
                updated_list.append(orch.store.get_job(j.job_id, project_id=project.id))
            created_jobs = updated_list

    return CreateJobsResponse(
        project_id=project.id,
        project_slug=project.slug,
        created_jobs=created_jobs,
        skipped_duplicates=skipped_duplicates,
        tech_tickets_notified=tech_tickets_notified,
        background_started=bg_started,
    )


def _create_single_item_job(
    *,
    container: AppContainer,
    project: ProjectRead,
    item: CreateJobItemRequest,
    max_rev: int,
) -> OrchestratorJobRecord | dict[str, Any]:
    orch = container.orchestrator
    ws = container.project_service.project_workspace_dir(project.slug)

    # If node_id references an existing Roadmap node, bind directly
    if item.node_id:
        rm_path = ws / ARTIFACT_ROADMAP_JSON
        if rm_path.is_file():
            roadmap = read_json_artifact(RoadmapArtifact, rm_path)
            node = next((n for n in roadmap.nodes if n.node_id == item.node_id), None)
            if node is not None:
                article_slug = _resolve_brief_slug(node)
                dedup = orch.guardrails.check_url_deduplication(
                    project.id, node.target_url, slug=article_slug
                )
                if dedup.is_duplicate:
                    return {
                        "node_id": node.node_id,
                        "url": node.target_url,
                        "reason": dedup.reason,
                        "conflicting_job_id": dedup.conflicting_job_id,
                    }
                return orch.store.create_job(
                    project_id=project.id,
                    source_type="ROADMAP_NEW",
                    node_id=node.node_id,
                    target_url=node.target_url,
                    slug=_resolve_brief_slug(node),
                    max_revisions=max_rev,
                    actor="web_dashboard",
                    metadata={
                        "action_tag": node.action_tag,
                        "main_keyword": node.main_keyword,
                        "cannibal_urls": list(node.cannibal_urls),
                    },
                )

    plan = plan_keyword_job(ws, project.id, project.domain,
        main_keyword=item.main_keyword or (item.slug or "").replace("-", " "), action_tag=item.action_tag,
        target_url=item.target_url, cannibal_urls=item.cannibal_urls,
        cluster_id=item.cluster_id, differentiation_reason=item.differentiation_reason)
    if plan.decision != "READY" or plan.node is None:
        raise HTTPException(status_code=409, detail=" ".join(plan.messages))
    node = plan.node
    article_slug = _resolve_brief_slug(node)
    dedup = orch.guardrails.check_url_deduplication(
        project.id, node.target_url, slug=article_slug
    )
    if dedup.is_duplicate:
        return {"url": node.target_url, "reason": dedup.reason, "conflicting_job_id": dedup.conflicting_job_id}
    commit_plan_node(plan, ws, project.domain)
    return orch.store.create_job(
        project_id=project.id,
        source_type={"NEW": "ROADMAP_NEW", "REFRESH": "M3_TICKET_REFRESH", "MERGE": "M3_TICKET_MERGE"}[node.action_tag],
        node_id=node.node_id, target_url=node.target_url, slug=_resolve_brief_slug(node),
        max_revisions=max_rev, actor="web_dashboard",
        metadata={"action_tag": node.action_tag, "requested_action": item.action_tag,
            "main_keyword": node.main_keyword, "cannibal_urls": list(node.cannibal_urls),
            "prepared_node": node.model_dump(mode="json"),
            "strategy_alignment": plan.model_dump(mode="json")},
    )


@router.post("/{job_id}/retry", response_model=OrchestratorJobRecord)
def retry_job(
    job_id: str,
    request: Request,
    run_async: bool = Query(default=True),
    mode: Literal["resume", "repair"] = Query(default="resume"),
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> OrchestratorJobRecord:
    """Retry a FAILED_NEEDS_HUMAN or queued Orchestrator job safely without duplicate execution (`F08`)."""
    if container.task_runner.is_running(job_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Job '{job_id}' đang chạy trong tiến trình nền; từ chối retry trùng.",
        )

    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    actor = resolve_verified_operator_actor(request)
    if job.status == OrchestratorJobStatus.FAILED_NEEDS_HUMAN:
        # Resume the interrupted stage, retaining durable usage and revision count.
        resume = job.metadata.get("resume_from_status")
        if not resume:
            with container.db.session() as session:
                rows = session.scalars(select(AuditLogORM).where(
                    AuditLogORM.project_id == job.project_id,
                    AuditLogORM.job_id == job.system_job_id,
                    AuditLogORM.action == "orchestrator.state_transition",
                ).order_by(AuditLogORM.created_at.desc()).limit(5)).all()
                for row in rows:
                    details = json.loads(row.details_json or "{}")
                    if details.get("to_status") == "FAILED_NEEDS_HUMAN":
                        resume = details.get("from_status")
                        break
        repair_saved = False
        payload_path = (container.project_service.project_workspace_dir(job.project_slug)
                        / "08_articles" / job.slug / "final_payload.json")
        if resume == "QA_CHECKING" or (mode == "repair" and payload_path.is_file()):
            from src.models.article import FinalArticlePayload
            payload_path = (container.project_service.project_workspace_dir(job.project_slug)
                            / "08_articles" / job.slug / "final_payload.json")
            try:
                saved = read_json_artifact(FinalArticlePayload, payload_path)
                if saved.project_id != job.project_id or saved.slug != job.slug:
                    raise ValueError("Saved article belongs to another job/project")
            except (OSError, ValueError) as exc:
                raise HTTPException(status_code=409, detail="Không thể tiếp tục QA: bản bài đã lưu không hợp lệ.") from exc
            repair_saved = mode == "repair"
            retry_status = (OrchestratorJobStatus.REVISION_REQUIRED if repair_saved
                            else OrchestratorJobStatus.QA_CHECKING)
        elif resume in ("DRAFTING", "BRIEF_READY", "REVISION_REQUIRED"):
            retry_status = OrchestratorJobStatus.BRIEF_READY
        else:
            retry_status = OrchestratorJobStatus.QUEUED
        job = container.orchestrator.store.transition_status(
            job.job_id,
            retry_status,
            actor=actor,
            clear_error=True,
            revision_notes=(list(job.revision_notes) or ["Đối chiếu nguồn, sửa các lỗi của bản đã lưu và giữ nội dung đúng."])
                           if repair_saved else job.revision_notes,
            revision_count=job.revision_count + (1 if repair_saved else 0),
            metadata_updates={"stop_reason": None, "resume_from_status": None, "pass_scope": "NONE",
                              "refresh_grounding": mode == "repair",
                              "release_readiness": "BLOCKED"},
        )
    elif job.status not in PROCESSABLE_JOB_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Job '{job.job_id}' in status '{job.status.value}' cannot be retried.",
        )

    if run_async:
        container.task_runner.submit(
            job.job_id, _run_job_with_events, container, job.job_id, job.project_id
        )
        return job

    _run_job_with_events(container, job.job_id, job.project_id)
    return container.orchestrator.store.get_job(job.job_id, project_id=job.project_id)


@router.post("/{job_id}/rewrite-from-scratch", response_model=JobRecoveryResponse)
def rewrite_job_from_scratch_endpoint(
    job_id: str,
    request: Request,
    payload: RewriteJobFromScratchRequest | None = None,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> JobRecoveryResponse:
    """Archive failed brief/draft/QA artifacts, close the old job, and create a fresh QUEUED job."""
    req = payload or RewriteJobFromScratchRequest()
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    actor = resolve_verified_operator_actor(request)

    try:
        res = rewrite_job_from_scratch(
            orchestrator=container.orchestrator,
            job_id=job_id,
            project_id=resolved_pid,
            actor=actor,
            reason=req.reason,
            is_running=container.task_runner.is_running,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except JobRecoveryConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except JobRecoveryInvalidStateError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    old_job: OrchestratorJobRecord = res["old_job"]
    new_job: OrchestratorJobRecord = res["new_job"]

    container.task_runner.events.publish(
        old_job.job_id,
        "status_update",
        {
            "job_id": old_job.job_id,
            "project_id": old_job.project_id,
            "status": old_job.status.value,
            "replaced_by_job_id": new_job.job_id,
            "message": f"Đã chuyển sang viết lại từ đầu ({new_job.job_id}).",
        },
    )

    bg_started = False
    if req.auto_start:
        if req.run_async:
            bg_started = True
            container.task_runner.submit(
                new_job.job_id,
                _run_job_with_events,
                container,
                new_job.job_id,
                new_job.project_id,
            )
        else:
            _run_job_with_events(container, new_job.job_id, new_job.project_id)
            new_job = container.orchestrator.store.get_job(
                new_job.job_id, project_id=new_job.project_id
            )

    msg = (
        f"Đã lưu bản cũ và khởi chạy viết lại từ đầu trong menu Bài viết ({new_job.job_id})."
        if req.auto_start
        else f"Đã lưu bản cũ và đưa bài về hàng chờ viết lại từ đầu trong menu Bài viết ({new_job.job_id})."
    )
    return JobRecoveryResponse(
        action="rewrite_from_scratch",
        old_job=old_job,
        new_job=new_job,
        resolved_node_id=res["resolved_node_id"],
        in_roadmap=bool(res["in_roadmap"]),
        backup_path=res["backup_path"],
        background_started=bg_started,
        message=msg,
    )


@router.post("/{job_id}/return-to-strategy", response_model=JobRecoveryResponse)
def return_job_to_strategy_endpoint(
    job_id: str,
    request: Request,
    payload: ReturnJobToStrategyRequest | None = None,
    project_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> JobRecoveryResponse:
    """Archive failed brief/draft/QA artifacts, close the job, and reset its Strategy Roadmap node to 'Chưa chạy'."""
    req = payload or ReturnJobToStrategyRequest()
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    actor = resolve_verified_operator_actor(request)

    try:
        res = return_job_to_strategy(
            orchestrator=container.orchestrator,
            job_id=job_id,
            project_id=resolved_pid,
            actor=actor,
            reason=req.reason,
            is_running=container.task_runner.is_running,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except JobRecoveryConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except JobRecoveryInvalidStateError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    old_job: OrchestratorJobRecord = res["old_job"]
    container.task_runner.events.publish(
        old_job.job_id,
        "status_update",
        {
            "job_id": old_job.job_id,
            "project_id": old_job.project_id,
            "status": old_job.status.value,
            "message": "Đã chuyển trả bài về menu Chiến lược (trạng thái Chưa chạy).",
        },
    )

    msg = (
        f"Đã lưu bản cũ và chuyển bài về lại menu Chiến lược ({res['resolved_node_id']}) ở trạng thái Chưa chạy."
        if res["in_roadmap"]
        else "Đã lưu bản cũ và gỡ bài lỗi khỏi hàng đợi. Bạn có thể chọn hoặc tạo lại trong menu Chiến lược."
    )
    return JobRecoveryResponse(
        action="return_to_strategy",
        old_job=old_job,
        new_job=None,
        resolved_node_id=res["resolved_node_id"],
        in_roadmap=bool(res["in_roadmap"]),
        backup_path=res["backup_path"],
        background_started=False,
        message=msg,
    )


@router.get("/{job_id}/stream")
async def stream_job_progress(
    job_id: str,
    request: Request,
    project_id: str | None = Query(default=None),
    last_seq: int = Query(default=0, ge=0),
    container: AppContainer = Depends(get_container),
) -> StreamingResponse:
    """Server-Sent Events (SSE) stream supporting `last_seq` / `Last-Event-ID` resume after 60s timeout."""
    resolved_pid = resolve_project(project_id, container).id if project_id else None
    try:
        initial_job = container.orchestrator.store.get_job(job_id, project_id=resolved_pid)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    raw_last_id = (request.headers.get("last-event-id") or "").strip()
    header_seq = int(raw_last_id) if raw_last_id.isdigit() else 0
    initial_cursor = max(last_seq, header_seq)

    async def event_generator():
        last_status = initial_job.status.value
        seen_audit_ids: set[str] = set()
        cursor_seq = initial_cursor

        # 1. Initial snapshot
        yield _format_sse(
            "status_snapshot",
            {
                "job_id": initial_job.job_id,
                "project_id": initial_job.project_id,
                "project_slug": initial_job.project_slug,
                "slug": initial_job.slug,
                "status": initial_job.status.value,
                "revision_count": initial_job.revision_count,
                "max_revisions": initial_job.max_revisions,
                "last_qa_score": initial_job.last_qa_score,
                "last_qa_verdict": initial_job.last_qa_verdict,
                "error_message": initial_job.error_message,
                "updated_at": initial_job.updated_at.isoformat(),
                "last_seq": cursor_seq,
            },
        )

        # Emit existing audit logs (skip replaying full history when reconnecting with cursor_seq > 0)
        existing_entries = _load_job_audit_logs(container, initial_job)
        for entry in existing_entries:
            seen_audit_ids.add(entry.id)
            if initial_cursor == 0:
                yield _format_sse("audit_log", entry.model_dump(mode="json"))

        if (
            last_status in RESTING_STATUSES
            and not container.task_runner.is_running(initial_job.job_id)
        ):
            yield _format_sse(
                "stream_end",
                {
                    "job_id": initial_job.job_id,
                    "final_status": last_status,
                    "last_seq": cursor_seq,
                },
            )
            return

        # 2. Live streaming loop until job reaches resting state or timeout (60s)
        deadline = time.monotonic() + 60.0
        while time.monotonic() < deadline:
            if await request.is_disconnected():
                break

            events = container.task_runner.events.get_since(initial_job.job_id, cursor_seq)
            for ev in events:
                cursor_seq = int(ev["seq"])
                yield _format_sse(ev["event"], ev["data"], event_id=cursor_seq)

            current = container.orchestrator.store.get_job(initial_job.job_id)
            if current.status.value != last_status:
                last_status = current.status.value
                yield _format_sse(
                    "status_update",
                    {
                        "job_id": current.job_id,
                        "project_id": current.project_id,
                        "status": current.status.value,
                        "revision_count": current.revision_count,
                        "last_qa_score": current.last_qa_score,
                        "last_qa_verdict": current.last_qa_verdict,
                        "error_message": current.error_message,
                        "updated_at": current.updated_at.isoformat(),
                    },
                )

            for entry in _load_job_audit_logs(container, current):
                if entry.id not in seen_audit_ids:
                    seen_audit_ids.add(entry.id)
                    yield _format_sse("audit_log", entry.model_dump(mode="json"))

            if (
                current.status.value in RESTING_STATUSES
                and not container.task_runner.is_running(initial_job.job_id)
            ):
                yield _format_sse(
                    "stream_end",
                    {
                        "job_id": current.job_id,
                        "final_status": current.status.value,
                        "last_seq": cursor_seq,
                    },
                )
                return

            await asyncio.sleep(0.25)

        yield _format_sse(
            "stream_end",
            {
                "job_id": initial_job.job_id,
                "final_status": last_status,
                "timeout": True,
                "last_seq": cursor_seq,
            },
        )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
