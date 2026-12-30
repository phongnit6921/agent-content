"""Strategy & Topical Map routes (Module 1 artifacts, run trigger & checkpoints)."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from src.api.deps import AppContainer, get_container, resolve_project
from src.api.schemas import (
    CheckpointApproveResponse,
    ProjectKeywordsResponse,
    RoadmapNodeUpdateRequest,
    StrategyLogEntry,
    StrategyRunRequest,
    StrategyRunResponse,
    StrategyStageProgressItem,
    StrategyStatusResponse,
    TopicalMapDraftUpdateRequest,
    TopicalMapResponse,
    UrlHealthInfo,
    URLClassificationRequest,
)
from src.core.db_models import JobORM
from src.core.strategy_lock import strategy_lock
from src.api.strategy_guard import require_strategy_idle
from src.core.strategy_reconciliation import (load_context, build_url_coverage, reconcile_workspace,
    existing_node, save_roadmap, COVERAGE_FILE, same_site)
from src.models.strategy_alignment import URLCoverageArtifact
from src.models.roadmap import TopicalMapMergedArtifact
from src.utils.text_norm import normalize_url
from src.models.inventory import InventoryArtifact
from src.models.keywords import KeywordGroupsArtifact, MasterKeywordsArtifact
from src.models.roadmap import RoadmapArtifact
from src.models.topical_map import TopicalCluster, TopicalMapDraft
from src.stages.strategy_common import (
    ARTIFACT_INVENTORY,
    ARTIFACT_KEYWORD_GROUPS,
    ARTIFACT_MASTER_KEYWORDS,
    ARTIFACT_ROADMAP_CSV,
    ARTIFACT_ROADMAP_JSON,
    ARTIFACT_TOPICAL_MAP_DRAFT,
    STRATEGY_STAGES_META,
)
from src.stages.strategy_pipeline import (
    build_initial_strategy_progress,
    run_strategy_pipeline,
)
from src.utils.exporters import (
    export_roadmap_csv as write_roadmap_csv_file,
    read_json_artifact,
    write_json_artifact,
)

router = APIRouter(prefix="/api/projects/{project_id}", tags=["Strategy"])


@router.get("/topical-map", response_model=TopicalMapResponse)
def get_project_topical_map(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> TopicalMapResponse:
    """Return project-isolated Topical Map Draft (CP1), Roadmap (CP2) & per-node job status."""
    project = resolve_project(project_id, container)
    ws = container.project_service.project_workspace_dir(project.slug)

    draft: TopicalMapDraft | None = None
    draft_path = ws / ARTIFACT_TOPICAL_MAP_DRAFT
    if draft_path.is_file():
        loaded = read_json_artifact(TopicalMapDraft, draft_path)
        if loaded.project_id and loaded.project_id != project.id:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Cross-project artifact mismatch on topical map draft.",
            )
        draft = loaded

    master_keywords: MasterKeywordsArtifact | None = None
    master_kw_path = ws / ARTIFACT_MASTER_KEYWORDS
    if master_kw_path.is_file():
        loaded_mk = read_json_artifact(MasterKeywordsArtifact, master_kw_path)
        if loaded_mk.project_id and loaded_mk.project_id != project.id:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Cross-project artifact mismatch on master keywords.",
            )
        master_keywords = loaded_mk

    keyword_groups: KeywordGroupsArtifact | None = None
    kw_groups_path = ws / ARTIFACT_KEYWORD_GROUPS
    if kw_groups_path.is_file():
        loaded_kg = read_json_artifact(KeywordGroupsArtifact, kw_groups_path)
        if loaded_kg.project_id and loaded_kg.project_id != project.id:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Cross-project artifact mismatch on keyword groups.",
            )
        keyword_groups = loaded_kg

    roadmap: RoadmapArtifact | None = None
    roadmap_path = ws / ARTIFACT_ROADMAP_JSON
    if roadmap_path.is_file():
        loaded_rm = read_json_artifact(RoadmapArtifact, roadmap_path)
        if loaded_rm.project_id and loaded_rm.project_id != project.id:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Cross-project artifact mismatch on roadmap.",
            )
        roadmap = loaded_rm

    jobs = container.orchestrator.store.list_jobs(project.id)
    node_url_map: dict[str, str] = {}
    url_to_node_id: dict[str, str] = {}
    if roadmap is not None:
        for n in roadmap.nodes:
            norm_u = normalize_url(n.target_url)
            node_url_map[n.node_id] = norm_u
            if norm_u and norm_u not in url_to_node_id:
                url_to_node_id[norm_u] = n.node_id

    node_job_statuses: dict[str, dict[str, Any]] = {}
    returned_nodes: set[str] = set()
    for job in jobs:
        job_norm_url = normalize_url(job.target_url)
        effective_node_id: str | None = None
        if roadmap is None:
            effective_node_id = job.node_id
        elif job.node_id in node_url_map and node_url_map[job.node_id] == job_norm_url:
            effective_node_id = job.node_id
        elif job_norm_url and job_norm_url in url_to_node_id:
            effective_node_id = url_to_node_id[job_norm_url]
        elif job.node_id not in node_url_map:
            effective_node_id = job.node_id

        if effective_node_id is None:
            continue

        if (
            job.status.value == "REJECTED"
            and job.metadata.get("reset_action") == "return_to_strategy"
        ):
            if effective_node_id not in node_job_statuses:
                returned_nodes.add(effective_node_id)
            resolved_nid = job.metadata.get("resolved_node_id")
            if isinstance(resolved_nid, str) and resolved_nid not in node_job_statuses:
                returned_nodes.add(resolved_nid)
            continue

        if effective_node_id in returned_nodes:
            continue

        if effective_node_id not in node_job_statuses:
            node_job_statuses[effective_node_id] = {
                "job_id": job.job_id,
                "status": job.status.value,
                "last_qa_score": job.last_qa_score,
                "last_qa_verdict": job.last_qa_verdict,
                "cms_status": job.cms_status,
                "updated_at": job.updated_at.isoformat(),
            }

    url_health_map: dict[str, UrlHealthInfo] = {}
    url_coverage = None
    inv_path = ws / ARTIFACT_INVENTORY
    if inv_path.is_file():
        loaded_inv: InventoryArtifact | None = None
        try:
            candidate_inv = read_json_artifact(InventoryArtifact, inv_path)
            if candidate_inv.project_id and candidate_inv.project_id != project.id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Dữ liệu {ARTIFACT_INVENTORY} không thuộc dự án/website hiện tại.",
                )
            if not same_site(candidate_inv.domain, project.domain):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Dữ liệu {ARTIFACT_INVENTORY} không thuộc dự án/website hiện tại.",
                )
            loaded_inv = candidate_inv
            for inv_u in loaded_inv.urls:
                info = UrlHealthInfo(
                    http_status=inv_u.http_status,
                    initial_http_status=inv_u.initial_http_status,
                    health_status=inv_u.health_status,
                    final_url=inv_u.final_url,
                    is_redirect=inv_u.is_redirect,
                    in_sitemap=inv_u.in_sitemap,
                )
                url_health_map[inv_u.url] = info
                trimmed = inv_u.url.rstrip("/")
                if trimmed:
                    url_health_map.setdefault(trimmed, info)
        except HTTPException:
            raise
        except Exception:
            loaded_inv = None

        if loaded_inv is not None:
            try:
                import yaml
                from src.models.context import SourceContext

                sc_path = ws / "source_context.yaml"
                raw_sc = yaml.safe_load(sc_path.read_text(encoding="utf-8")) if sc_path.is_file() else {}
                ctx = SourceContext.model_validate(raw_sc or {"domain": project.domain})
                if (ctx.project_id and ctx.project_id != project.id) or not same_site(ctx.domain, project.domain):
                    raise ValueError("Source Context không thuộc dự án/website hiện tại.")
                url_coverage = build_url_coverage(loaded_inv, draft, roadmap.nodes if roadmap else [], ctx)
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc

    return TopicalMapResponse(
        project_id=project.id,
        project_slug=project.slug,
        domain=project.domain,
        has_draft=draft is not None,
        has_master_keywords=master_keywords is not None,
        has_keyword_groups=keyword_groups is not None,
        has_roadmap=roadmap is not None,
        checkpoint_1_approved=bool(draft.checkpoint_approved) if draft else False,
        checkpoint_2_approved=bool(roadmap.checkpoint_approved) if roadmap else False,
        draft=draft,
        master_keywords=master_keywords,
        keyword_groups=keyword_groups,
        roadmap=roadmap,
        node_job_statuses=node_job_statuses,
        url_health_map=url_health_map,
        url_coverage=url_coverage,
    )


@router.get("/keywords", response_model=ProjectKeywordsResponse)
def get_project_keywords(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> ProjectKeywordsResponse:
    """Return project-isolated Seed Keywords, Master Keywords (Stage 3) and Keyword Groups (Stage 4)."""
    project = resolve_project(project_id, container)
    ws = container.project_service.project_workspace_dir(project.slug)

    seed_keywords: list[str] = []
    draft_path = ws / ARTIFACT_TOPICAL_MAP_DRAFT
    if draft_path.is_file():
        draft = read_json_artifact(TopicalMapDraft, draft_path)
        seen: set[str] = set()
        for cluster in draft.clusters:
            for kw in cluster.seed_keywords:
                if kw not in seen:
                    seen.add(kw)
                    seed_keywords.append(kw)

    master_keywords: MasterKeywordsArtifact | None = None
    master_kw_path = ws / ARTIFACT_MASTER_KEYWORDS
    if master_kw_path.is_file():
        master_keywords = read_json_artifact(MasterKeywordsArtifact, master_kw_path)

    keyword_groups: KeywordGroupsArtifact | None = None
    kw_groups_path = ws / ARTIFACT_KEYWORD_GROUPS
    if kw_groups_path.is_file():
        keyword_groups = read_json_artifact(KeywordGroupsArtifact, kw_groups_path)

    return ProjectKeywordsResponse(
        project_id=project.id,
        project_slug=project.slug,
        domain=project.domain,
        seed_keywords=seed_keywords,
        master_keywords=master_keywords,
        keyword_groups=keyword_groups,
    )


@router.get("/keywords/export.csv")
def export_master_keywords_csv(
    project_id: str,
    format: Literal["full", "planner"] = Query(
        default="full",
        description="'full' exports all columns; 'planner' exports a clean 1-column Keyword list ready for Google Keyword Planner / Ahrefs.",
    ),
    container: AppContainer = Depends(get_container),
) -> Response:
    """Download `03_master_keywords.json` as UTF-8 BOM CSV for Excel/Sheets or Keyword Planner."""
    project = resolve_project(project_id, container)
    ws = container.project_service.project_workspace_dir(project.slug)
    master_kw_path = ws / ARTIFACT_MASTER_KEYWORDS
    if not master_kw_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="03_master_keywords.json not found. Run Strategy Stage 3 first.",
        )

    artifact = read_json_artifact(MasterKeywordsArtifact, master_kw_path)
    buf = io.StringIO()
    writer = csv.writer(buf)
    if format == "planner":
        writer.writerow(["Keyword"])
        seen: set[str] = set()
        for kw in artifact.keywords:
            text = (kw.keyword or "").strip()
            norm = (kw.normalized_keyword or text.lower()).strip()
            if text and norm not in seen:
                seen.add(norm)
                writer.writerow([text])
        filename = f"{project.slug}_keywords_for_planner.csv"
    else:
        writer.writerow(["keyword", "source", "search_volume", "keyword_difficulty", "cpc", "serp_top10_urls"])
        for kw in artifact.keywords:
            writer.writerow([
                kw.keyword,
                kw.source,
                kw.search_volume,
                "" if kw.keyword_difficulty is None else kw.keyword_difficulty,
                "" if kw.cpc is None else kw.cpc,
                " | ".join(kw.serp_top10_urls),
            ])
        filename = f"{project.slug}_master_keywords.csv"

    csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        },
    )


@router.get("/roadmap/export.csv")
def export_roadmap_csv(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> FileResponse:
    """Download `06_roadmap_export.csv` for the project."""
    project = resolve_project(project_id, container)
    ws = container.project_service.project_workspace_dir(project.slug)
    csv_path = ws / ARTIFACT_ROADMAP_CSV
    if not csv_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="06_roadmap_export.csv not found. Run Strategy Stage 6 first.",
        )
    return FileResponse(
        path=str(csv_path),
        media_type="text/csv; charset=utf-8",
        filename=f"{project.slug}_roadmap_export.csv",
    )


def _parse_stage_number(stage_str: str | None) -> int | None:
    if not stage_str:
        return None
    if stage_str.startswith("checkpoint_1"):
        return 2
    if stage_str.startswith("checkpoint_keywords"):
        return 3
    if stage_str.startswith("checkpoint_2"):
        return 6
    m = re.search(r"stage(\d)", stage_str)
    if m:
        num = int(m.group(1))
        if 1 <= num <= 6:
            return num
    return None


@router.get("/strategy/status", response_model=StrategyStatusResponse)
def get_strategy_status(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> StrategyStatusResponse:
    """Return live stage-by-stage progress (Stages 1..6) for the project's Strategy Pipeline."""
    project = resolve_project(project_id, container)
    ws = container.project_service.project_workspace_dir(project.slug)
    task_key = f"strategy:{project.id}"
    runner_active = container.task_runner.is_running(task_key)

    existing_artifacts: dict[str, bool] = {}
    for num in range(1, 7):
        art_name = STRATEGY_STAGES_META[num]["artifact"]
        existing_artifacts[str(num)] = (ws / art_name).is_file()

    # Determine next suggested stage based on contiguous artifacts on disk
    next_suggested = 1
    for num in range(1, 7):
        if existing_artifacts[str(num)]:
            next_suggested = min(6, num + 1)
        else:
            next_suggested = num
            break
    if all(existing_artifacts.values()):
        next_suggested = 1

    with container.db.session() as sess:
        latest_job = sess.scalar(
            select(JobORM)
            .where(
                JobORM.project_id == project.id,
                JobORM.job_type == "strategy_pipeline",
            )
            .order_by(JobORM.created_at.desc())
            .limit(1)
        )

    if latest_job is None:
        idle_stages = [
            StrategyStageProgressItem(
                stage=num,
                name=STRATEGY_STAGES_META[num]["name"],
                status="completed" if existing_artifacts[str(num)] else "pending",
                detail="Đã có dữ liệu sẵn" if existing_artifacts[str(num)] else "",
                artifact_exists=existing_artifacts[str(num)],
            )
            for num in range(1, 7)
        ]
        done_cnt = sum(1 for v in existing_artifacts.values() if v)
        return StrategyStatusResponse(
            project_id=project.id,
            project_slug=project.slug,
            has_run=False,
            is_running=runner_active,
            status="idle",
            progress_pct=int(round((done_cnt / 6) * 100)),
            next_suggested_stage=next_suggested,
            existing_artifacts=existing_artifacts,
            stages=idle_stages,
            logs=[],
        )

    payload_data = json.loads(latest_job.payload_json or "{}")
    result_data = json.loads(latest_job.result_json or "{}")

    from_stage = int(result_data.get("from_stage") or payload_data.get("from_stage") or 1)
    to_stage = int(result_data.get("to_stage") or payload_data.get("to_stage") or 6)
    raw_status = latest_job.status

    # Detect orphaned running job after server restart
    is_running = runner_active or (raw_status == "running" and runner_active)
    effective_status = raw_status
    error_message = latest_job.error_message
    if raw_status == "running" and not runner_active:
        effective_status = "interrupted"
        if not error_message:
            error_message = (
                "Phiên quét trước đã bị ngắt (có thể do server khởi động lại). "
                "Bạn có thể bấm chạy tiếp từ chặng còn dang dở."
            )

    executed_stages: list[int] = [
        int(s) for s in (result_data.get("executed_stages") or []) if 1 <= int(s) <= 6
    ]
    parsed_stage = _parse_stage_number(latest_job.stage)
    current_stage = result_data.get("current_stage") or parsed_stage
    failed_stage = result_data.get("failed_stage")
    if failed_stage is None and effective_status == "failed":
        failed_stage = parsed_stage

    stages_map = result_data.get("stages") or {}
    stage_items: list[StrategyStageProgressItem] = []
    for num in range(1, 7):
        meta = STRATEGY_STAGES_META[num]
        art_ok = existing_artifacts[str(num)]
        raw_st = stages_map.get(str(num))
        if isinstance(raw_st, dict):
            st_status = raw_st.get("status") or "pending"
            if effective_status == "interrupted" and st_status == "running":
                st_status = "failed"
            stage_items.append(
                StrategyStageProgressItem(
                    stage=num,
                    name=meta["name"],
                    status=st_status,
                    detail=str(raw_st.get("detail") or ""),
                    error=raw_st.get("error"),
                    started_at=raw_st.get("started_at"),
                    finished_at=raw_st.get("finished_at"),
                    duration_sec=raw_st.get("duration_sec"),
                    artifact_exists=art_ok,
                )
            )
        else:
            # Backward-compatible inference for jobs created before structured progress
            if num < from_stage or num > to_stage:
                st_status = "skipped"
                detail = "Đã có dữ liệu sẵn" if art_ok else "Bỏ qua"
            elif failed_stage is not None and num == failed_stage:
                st_status = "failed"
                detail = error_message or "Lỗi"
            elif num in executed_stages or (
                parsed_stage is not None and num < parsed_stage and art_ok
            ):
                st_status = "completed"
                detail = "Hoàn tất"
            elif is_running and parsed_stage == num:
                st_status = "running"
                detail = f"Đang chạy Chặng {num}: {meta['name']}..."
            else:
                st_status = "pending"
                detail = ""
            stage_items.append(
                StrategyStageProgressItem(
                    stage=num,
                    name=meta["name"],
                    status=st_status,
                    detail=detail,
                    error=error_message if st_status == "failed" else None,
                    artifact_exists=art_ok,
                )
            )

    if not executed_stages:
        executed_stages = [
            item.stage for item in stage_items if item.status == "completed"
        ]

    total_in_range = max(1, to_stage - from_stage + 1)
    done_in_range = sum(
        1
        for item in stage_items
        if from_stage <= item.stage <= to_stage and item.status == "completed"
    )
    running_bonus = 0.0
    if is_running:
        active_stage_num = (
            int(current_stage)
            if current_stage is not None
            else next(
                (item.stage for item in stage_items if item.status == "running"),
                None,
            )
        )
        raw_active = stages_map.get(str(active_stage_num)) if active_stage_num else None
        raw_sub_prog = (
            raw_active.get("progress")
            if isinstance(raw_active, dict)
            else None
        )
        if isinstance(raw_sub_prog, (int, float)) and raw_sub_prog > 0:
            running_bonus = max(0.05, min(0.95, float(raw_sub_prog)))
        else:
            running_bonus = 0.25
    progress_pct = min(
        100,
        int(round(((done_in_range + running_bonus) / total_in_range) * 100)),
    )
    if effective_status in ("completed", "awaiting_approval") and done_in_range >= total_in_range:
        progress_pct = 100

    raw_logs = result_data.get("logs") or []
    logs: list[StrategyLogEntry] = []
    for entry in raw_logs[-40:]:
        if isinstance(entry, dict) and entry.get("message"):
            logs.append(
                StrategyLogEntry(
                    time=str(entry.get("time") or ""),
                    stage=entry.get("stage"),
                    level=entry.get("level") or "info",
                    message=str(entry.get("message") or ""),
                )
            )

    current_message = str(result_data.get("current_message") or "")
    if not current_message:
        if effective_status == "failed" and error_message:
            current_message = f"Thất bại tại Chặng {failed_stage or '?'}: {error_message}"
        elif is_running and current_stage:
            current_message = (
                f"Đang chạy Chặng {current_stage}: "
                f"{STRATEGY_STAGES_META.get(int(current_stage), {}).get('name', '')}..."
            )
        elif effective_status in ("completed", "awaiting_approval"):
            current_message = f"Đã hoàn tất Chặng {from_stage} → {to_stage}."

    # Suggest retrying from the failed stage if applicable (and prior artifact exists)
    if failed_stage is not None and 1 <= int(failed_stage) <= 6:
        prev_ok = all(
            existing_artifacts[str(s)] for s in range(1, int(failed_stage))
        )
        if prev_ok:
            next_suggested = int(failed_stage)
    else:
        paused_cp = result_data.get("paused_at_checkpoint")
        if paused_cp == "checkpoint_1":
            next_suggested = 3
        elif paused_cp == "stage_3_keywords":
            next_suggested = 4

    def _as_utc(dt: datetime | None) -> datetime | None:
        if dt is None:
            return None
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt

    return StrategyStatusResponse(
        project_id=project.id,
        project_slug=project.slug,
        has_run=True,
        is_running=is_running,
        job_id=latest_job.id,
        status=effective_status,
        from_stage=from_stage,
        to_stage=to_stage,
        current_stage=int(current_stage) if current_stage is not None else None,
        failed_stage=int(failed_stage) if failed_stage is not None else None,
        completed_stages=sorted(set(executed_stages)),
        paused_at_checkpoint=result_data.get("paused_at_checkpoint"),
        current_message=current_message,
        error_message=error_message,
        progress_pct=progress_pct,
        started_at=_as_utc(latest_job.created_at),
        updated_at=_as_utc(latest_job.updated_at),
        completed_at=_as_utc(latest_job.completed_at),
        next_suggested_stage=next_suggested,
        existing_artifacts=existing_artifacts,
        stages=stage_items,
        logs=logs,
    )


@router.post("/strategy/run", response_model=StrategyRunResponse)
def trigger_strategy_run(
    project_id: str,
    payload: StrategyRunRequest | None = None,
    container: AppContainer = Depends(get_container),
) -> StrategyRunResponse:
    """Run Module 1 Strategy Pipeline (Stages 1..6) for a single isolated project."""
    project = resolve_project(project_id, container)
    req = payload or StrategyRunRequest()
    if req.from_stage > req.to_stage:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="from_stage must be <= to_stage.",
        )

    if req.run_async:
        task_key = f"strategy:{project.id}"
        if container.task_runner.is_running(task_key):
            with container.db.session() as sess:
                active_job = sess.scalar(
                    select(JobORM)
                    .where(
                        JobORM.project_id == project.id,
                        JobORM.job_type == "strategy_pipeline",
                        JobORM.status == "running",
                    )
                    .order_by(JobORM.created_at.desc())
                    .limit(1)
                )
            return StrategyRunResponse(
                project_id=project.id,
                project_slug=project.slug,
                job_id=active_job.id if active_job else task_key,
                status="running",
                executed_stages=[],
                paused_at_checkpoint=None,
                message=f"Dự án '{project.slug}' đang chạy quét Strategy ở nền — đang tiếp tục theo dõi tiến độ.",
            )

        initial_progress = build_initial_strategy_progress(req.from_stage, req.to_stage)
        created_job = container.project_service.create_job(
            project_id=project.id,
            job_type="strategy_pipeline",
            stage=f"stage{req.from_stage}",
            status="running",
            payload={
                "from_stage": req.from_stage,
                "to_stage": req.to_stage,
                "auto_continue": req.auto_continue,
                "pause_after_stage3": req.pause_after_stage3,
            },
        )
        container.project_service.update_job(
            created_job.id,
            stage=f"stage{req.from_stage}",
            status="running",
            result=initial_progress,
        )

        container.task_runner.submit(
            task_key,
            run_strategy_pipeline,
            settings=container.settings,
            project_service=container.project_service,
            ai_router=container.ai_router,
            connector_factory=container.connector_factory,
            project_slug_or_id=project.id,
            from_stage=req.from_stage,
            to_stage=req.to_stage,
            auto_continue=req.auto_continue,
            pause_after_stage3=req.pause_after_stage3,
            job_id=created_job.id,
        )
        return StrategyRunResponse(
            project_id=project.id,
            project_slug=project.slug,
            job_id=created_job.id,
            status="running",
            executed_stages=[],
            paused_at_checkpoint=None,
            message=(
                f"Đã khởi chạy nền Module 1 (Chặng {req.from_stage} → {req.to_stage}) "
                f"cho '{project.slug}'."
            ),
        )

    res = run_strategy_pipeline(
        settings=container.settings,
        project_service=container.project_service,
        ai_router=container.ai_router,
        connector_factory=container.connector_factory,
        project_slug_or_id=project.id,
        from_stage=req.from_stage,
        to_stage=req.to_stage,
        auto_continue=req.auto_continue,
        pause_after_stage3=req.pause_after_stage3,
    )
    return StrategyRunResponse(
        project_id=project.id,
        project_slug=project.slug,
        job_id=res.job_id,
        status="awaiting_approval" if res.paused_at_checkpoint else "completed",
        executed_stages=res.executed_stages,
        paused_at_checkpoint=res.paused_at_checkpoint,
        message=(
            f"Completed Strategy stages {res.executed_stages} for '{project.slug}'"
            + (
                f" (paused at {res.paused_at_checkpoint})."
                if res.paused_at_checkpoint
                else "."
            )
        ),
    )


@router.post(
    "/strategy/checkpoints/{checkpoint}/approve",
    response_model=CheckpointApproveResponse,
)
def approve_strategy_checkpoint(
    project_id: str,
    checkpoint: Literal["checkpoint_1", "checkpoint_2"],
    container: AppContainer = Depends(get_container),
) -> CheckpointApproveResponse:
    """Approve Human-in-the-loop Checkpoint 1 (Topical Map) or Checkpoint 2 (Roadmap)."""
    project = resolve_project(project_id, container)
    with strategy_lock(container.project_service.project_workspace_dir(project.slug)):
        ws = container.project_service.project_workspace_dir(project.slug)

        if checkpoint == "checkpoint_1":
            path = ws / ARTIFACT_TOPICAL_MAP_DRAFT
            if not path.is_file():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="02_topical_map_draft.json not found. Run Strategy Stages 1-2 first.",
                )
            draft = read_json_artifact(TopicalMapDraft, path)
            draft.checkpoint_approved = True
            write_json_artifact(draft, path)
        else:
            path = ws / ARTIFACT_ROADMAP_JSON
            if not path.is_file():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="06_roadmap_and_links.json not found. Run Strategy Stages 3-6 first.",
                )
            roadmap = read_json_artifact(RoadmapArtifact, path)
            roadmap.checkpoint_approved = True
            write_json_artifact(roadmap, path)

        # Sync latest strategy_pipeline job status so UI progress card does not stay stuck on "chờ duyệt"
        with container.db.session() as sess:
            latest_job = sess.scalar(
                select(JobORM)
                .where(
                    JobORM.project_id == project.id,
                    JobORM.job_type == "strategy_pipeline",
                )
                .order_by(JobORM.created_at.desc())
                .limit(1)
            )
        if latest_job is not None and latest_job.status == "awaiting_approval":
            result_data = json.loads(latest_job.result_json or "{}")
            paused_cp = result_data.get("paused_at_checkpoint") or result_data.get("checkpoint")
            if paused_cp == checkpoint:
                now_iso = datetime.now(timezone.utc).isoformat()
                logs = list(result_data.get("logs") or [])
                if checkpoint == "checkpoint_2":
                    msg = "Đã duyệt Checkpoint 2 (Roadmap) — sẵn sàng đẩy bài vào Job Queue."
                    logs.append({"time": now_iso, "stage": 6, "level": "success", "message": msg})
                    result_data["paused_at_checkpoint"] = None
                    result_data["current_message"] = msg
                    result_data["logs"] = logs[-50:]
                    container.project_service.update_job(
                        latest_job.id,
                        stage="checkpoint_2_approved",
                        status="completed",
                        result=result_data,
                        mark_completed=True,
                    )
                else:
                    msg = "Đã duyệt Checkpoint 1 (Topical Map Draft) — có thể chạy tiếp Chặng 3 → 6."
                    logs.append({"time": now_iso, "stage": 2, "level": "success", "message": msg})
                    result_data["paused_at_checkpoint"] = None
                    result_data["current_message"] = msg
                    result_data["logs"] = logs[-50:]
                    container.project_service.update_job(
                        latest_job.id,
                        stage="checkpoint_1_approved",
                        status="completed",
                        result=result_data,
                        mark_completed=True,
                    )

        container.project_service.record_audit_log(
            project_id=project.id,
            actor="web_dashboard",
            action=f"strategy.{checkpoint}_approved",
            target_type="strategy_checkpoint",
            target_id=checkpoint,
            details={"project_slug": project.slug, "checkpoint": checkpoint},
        )
        return CheckpointApproveResponse(
            project_id=project.id,
            checkpoint=checkpoint,
            approved=True,
            message=f"Đã duyệt {checkpoint} cho dự án '{project.slug}'.",
        )


def _slugify_cluster_id(section: str, name: str, idx: int) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if not base:
        base = f"cluster_{idx}"
    prefix = "cluster_core_" if section == "CORE" else "cluster_outer_"
    return base if base.startswith("cluster_") else f"{prefix}{base}"


def _recompute_and_persist_roadmap(roadmap: RoadmapArtifact, ws: Path) -> RoadmapArtifact:
    """Recompute summary_counts + merge_actions and atomically persist both JSON and CSV."""
    nodes = roadmap.nodes
    summary_counts = {
        "NEW": sum(1 for n in nodes if n.action_tag == "NEW"),
        "REFRESH": sum(1 for n in nodes if n.action_tag == "REFRESH"),
        "MERGE": sum(1 for n in nodes if n.action_tag == "MERGE"),
        "KEEP": sum(1 for n in nodes if n.action_tag == "KEEP"),
        "ZERO_VOLUME_AUTHORITY": sum(1 for n in nodes if n.is_zero_volume_authority),
        "TOTAL": len(nodes),
    }
    merge_actions: list[dict[str, Any]] = [
        {
            "node_id": n.node_id,
            "main_keyword": n.main_keyword,
            "target_url": n.target_url,
            "cannibal_urls": list(n.cannibal_urls),
            "keyword_gsc_impressions": n.keyword_gsc_impressions,
            "keyword_gsc_clicks": n.keyword_gsc_clicks,
            "keyword_gsc_position": n.keyword_gsc_position,
            "cannibal_evidence": [ev.model_dump(mode="json") for ev in n.cannibal_evidence],
        }
        for n in nodes
        if n.action_tag == "MERGE"
    ]
    updated = roadmap.model_copy(
        update={
            "summary_counts": summary_counts,
            "merge_actions": merge_actions,
        }
    )
    write_json_artifact(updated, ws / ARTIFACT_ROADMAP_JSON)
    write_roadmap_csv_file(updated, ws / ARTIFACT_ROADMAP_CSV)
    return updated


@router.put("/strategy/draft", response_model=TopicalMapDraft)
def update_strategy_draft(
    project_id: str,
    payload: TopicalMapDraftUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> TopicalMapDraft:
    """Edit Checkpoint 1 (`02_topical_map_draft.json`) directly from the Web Dashboard."""
    project = resolve_project(project_id, container)
    with strategy_lock(container.project_service.project_workspace_dir(project.slug)):
        ws = container.project_service.project_workspace_dir(project.slug)
        draft_path = ws / ARTIFACT_TOPICAL_MAP_DRAFT
        if not draft_path.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="02_topical_map_draft.json not found. Run Strategy Stages 1-2 first.",
            )

        existing = read_json_artifact(TopicalMapDraft, draft_path)
        seen_ids: set[str] = set()
        cleaned_clusters: list[TopicalCluster] = []
        for idx, cl in enumerate(payload.clusters, start=1):
            cid = cl.cluster_id.strip() or _slugify_cluster_id(cl.section, cl.cluster_name, idx)
            base_cid = cid
            suffix = 2
            while cid in seen_ids:
                cid = f"{base_cid}_{suffix}"
                suffix += 1
            seen_ids.add(cid)
            cleaned_clusters.append(
                TopicalCluster(
                    cluster_id=cid,
                    cluster_name=cl.cluster_name.strip() or cid,
                    section=cl.section,
                    pillar_type=cl.pillar_type,
                    pillar_topic=cl.pillar_topic.strip(),
                    seed_keywords=[k.strip() for k in cl.seed_keywords if k.strip()],
                    planned_subtopics=[s.strip() for s in cl.planned_subtopics if s.strip()],
                )
            )

        updated = existing.model_copy(
            update={
                "central_entity": payload.central_entity.strip(),
                "central_search_intent": payload.central_search_intent.strip(),
                "clusters": cleaned_clusters,
                "checkpoint_approved": False if payload.reset_approval else existing.checkpoint_approved,
            }
        )
        write_json_artifact(updated, draft_path)

        container.project_service.record_audit_log(
            project_id=project.id,
            actor="web_dashboard",
            action="strategy.draft_updated",
            target_type="artifact",
            target_id=ARTIFACT_TOPICAL_MAP_DRAFT,
            details={
                "project_slug": project.slug,
                "cluster_count": len(cleaned_clusters),
            },
        )
        return updated


@router.patch("/strategy/roadmap/nodes/{node_id}", response_model=RoadmapArtifact)
def update_roadmap_node(
    project_id: str,
    node_id: str,
    payload: RoadmapNodeUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> RoadmapArtifact:
    """Edit a single node in Checkpoint 2 (`06_roadmap_and_links.json`) and re-export CSV."""
    project = resolve_project(project_id, container)
    with strategy_lock(container.project_service.project_workspace_dir(project.slug)):
        ws = container.project_service.project_workspace_dir(project.slug)
        roadmap_path = ws / ARTIFACT_ROADMAP_JSON
        if not roadmap_path.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="06_roadmap_and_links.json not found. Run Strategy Stages 3-6 first.",
            )

        roadmap = read_json_artifact(RoadmapArtifact, roadmap_path)
        target_idx = next((i for i, n in enumerate(roadmap.nodes) if n.node_id == node_id), None)
        if target_idx is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Roadmap node '{node_id}' not found.",
            )

        node = roadmap.nodes[target_idx]
        updates: dict[str, Any] = {}
        if payload.cluster_id is not None and payload.cluster_id.strip():
            updates["cluster_id"] = payload.cluster_id.strip()
        if payload.role is not None:
            updates["role"] = payload.role
        if payload.section is not None:
            updates["section"] = payload.section
        if payload.is_zero_volume_authority is not None:
            updates["is_zero_volume_authority"] = payload.is_zero_volume_authority
        if payload.main_keyword is not None and payload.main_keyword.strip():
            updates["main_keyword"] = payload.main_keyword.strip()
        if payload.secondary_keywords is not None:
            updates["secondary_keywords"] = [
                k.strip() for k in payload.secondary_keywords if k.strip()
            ]
        if payload.search_intent is not None:
            updates["search_intent"] = payload.search_intent
        if payload.page_type is not None:
            updates["page_type"] = payload.page_type
        if payload.target_url is not None and payload.target_url.strip():
            updates["target_url"] = payload.target_url.strip()
        if payload.action_tag is not None:
            updates["action_tag"] = payload.action_tag
        if payload.cannibal_urls is not None:
            deduped_cannibal: list[str] = []
            seen_urls: set[str] = set()
            effective_target = updates.get("target_url", node.target_url).strip().rstrip("/")
            for u in payload.cannibal_urls:
                clean_u = u.strip()
                if clean_u and clean_u.rstrip("/") != effective_target and clean_u not in seen_urls:
                    seen_urls.add(clean_u)
                    deduped_cannibal.append(clean_u)
            updates["cannibal_urls"] = deduped_cannibal
            kept_set = {u.rstrip("/") for u in deduped_cannibal}
            updates["cannibal_evidence"] = [
                ev for ev in node.cannibal_evidence if ev.url.strip().rstrip("/") in kept_set
            ]
        if payload.priority_score is not None:
            updates["priority_score"] = round(float(payload.priority_score), 2)
        if payload.clear_sprint_week:
            updates["sprint_week"] = None
        elif payload.sprint_week is not None:
            updates["sprint_week"] = payload.sprint_week
        elif updates.get("action_tag") == "KEEP":
            updates["sprint_week"] = None

        updated_node = node.model_copy(update=updates)
        new_nodes = list(roadmap.nodes)
        new_nodes[target_idx] = updated_node

        # Keep internal_links_out target_url synced across sibling nodes if target_url changed
        if "target_url" in updates:
            new_url = updated_node.target_url
            for idx, other in enumerate(new_nodes):
                if any(lk.target_node_id == node_id for lk in other.internal_links_out):
                    new_links = [
                        lk.model_copy(update={"target_url": new_url})
                        if lk.target_node_id == node_id
                        else lk
                        for lk in other.internal_links_out
                    ]
                    new_nodes[idx] = other.model_copy(update={"internal_links_out": new_links})

        persisted = _recompute_and_persist_roadmap(
            roadmap.model_copy(update={"nodes": new_nodes}), ws
        )
        container.project_service.record_audit_log(
            project_id=project.id,
            actor="web_dashboard",
            action="strategy.roadmap_node_updated",
            target_type="roadmap_node",
            target_id=node_id,
            details={"project_slug": project.slug, "updated_fields": sorted(updates.keys())},
        )
        return persisted


@router.delete("/strategy/roadmap/nodes/{node_id}", response_model=RoadmapArtifact)
def delete_roadmap_node(
    project_id: str,
    node_id: str,
    container: AppContainer = Depends(get_container),
) -> RoadmapArtifact:
    """Remove a RoadmapNode from Checkpoint 2 (`06_roadmap_and_links.json`) and re-export CSV."""
    project = resolve_project(project_id, container)
    with strategy_lock(container.project_service.project_workspace_dir(project.slug)):
        ws = container.project_service.project_workspace_dir(project.slug)
        roadmap_path = ws / ARTIFACT_ROADMAP_JSON
        if not roadmap_path.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="06_roadmap_and_links.json not found.",
            )

        roadmap = read_json_artifact(RoadmapArtifact, roadmap_path)
        if not any(n.node_id == node_id for n in roadmap.nodes):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Roadmap node '{node_id}' not found.",
            )

        remaining = []
        for n in roadmap.nodes:
            if n.node_id == node_id:
                continue
            cleaned_out = [lk for lk in n.internal_links_out if lk.target_node_id != node_id]
            cleaned_in = [nid for nid in n.internal_links_in if nid != node_id]
            remaining.append(
                n.model_copy(
                    update={
                        "internal_links_out": cleaned_out,
                        "internal_links_in": cleaned_in,
                    }
                )
            )

        persisted = _recompute_and_persist_roadmap(
            roadmap.model_copy(update={"nodes": remaining}), ws
        )
        container.project_service.record_audit_log(
            project_id=project.id,
            actor="web_dashboard",
            action="strategy.roadmap_node_deleted",
            target_type="roadmap_node",
            target_id=node_id,
            details={"project_slug": project.slug, "remaining_nodes": len(remaining)},
        )
        return persisted


@router.post("/strategy/url-coverage/reconcile", response_model=URLCoverageArtifact)
def reconcile_project_urls(project_id: str, container: AppContainer = Depends(get_container)):
    project = resolve_project(project_id, container)
    with strategy_lock(container.project_service.project_workspace_dir(project.slug)):
        require_strategy_idle(container, project.id)
        try:
            coverage = reconcile_workspace(container.project_service.project_workspace_dir(project.slug), project.id, project.domain)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        container.project_service.record_audit_log(project_id=project.id, actor="web_dashboard",
            action="strategy.urls_reconciled", target_type="artifact", target_id=COVERAGE_FILE,
            details={"counts": coverage.counts})
        return coverage


@router.put("/strategy/url-coverage/classify", response_model=URLCoverageArtifact)
def classify_project_url(project_id: str, payload: URLClassificationRequest, container: AppContainer = Depends(get_container)):
    project = resolve_project(project_id, container)
    with strategy_lock(container.project_service.project_workspace_dir(project.slug)):
        require_strategy_idle(container, project.id)
        ws = container.project_service.project_workspace_dir(project.slug)
        try:
            ctx, inv, draft, roadmap = load_context(ws, project.id, project.domain, required=True)
            coverage = build_url_coverage(inv, draft, roadmap.nodes, ctx)
            entry = next((e for e in coverage.entries if normalize_url(e.url) == normalize_url(payload.url)), None)
            cluster = next((c for c in draft.clusters if c.cluster_id == payload.cluster_id), None)
            if entry is None or entry.status != "UNCLASSIFIED" or cluster is None:
                raise ValueError("Chỉ phân loại URL chưa có cụm; URL và cụm phải thuộc dự án.")
            u = next(u for u in inv.urls if normalize_url(u.url) == normalize_url(payload.url))
            node = existing_node(u, cluster)
            node.differentiation_notes.append("Cụm do người dùng phân loại trực tiếp.")
            if any(n.node_id == node.node_id for n in roadmap.nodes):
                roadmap.nodes = [node if n.node_id == node.node_id else n for n in roadmap.nodes]
            else:
                roadmap.nodes.append(node)
            save_roadmap(roadmap, ws)
            from src.core.strategy_reconciliation import checked_artifact
            merged = checked_artifact(TopicalMapMergedArtifact, ws, "05_topical_map_merged.json", project.id, project.domain)
            if merged:
                if any(n.node_id == node.node_id for n in merged.nodes):
                    merged.nodes = [node.model_copy(deep=True) if n.node_id == node.node_id else n for n in merged.nodes]
                else:
                    merged.nodes.append(node.model_copy(deep=True))
                write_json_artifact(merged, ws / "05_topical_map_merged.json")
            coverage = build_url_coverage(inv, draft, roadmap.nodes, ctx)
            write_json_artifact(coverage, ws / COVERAGE_FILE)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        container.project_service.record_audit_log(project_id=project.id, actor="web_dashboard",
            action="strategy.url_classified", target_type="url", target_id=payload.url,
            details={"cluster_id": cluster.cluster_id, "node_id": node.node_id, "action": "KEEP"})
        return coverage

