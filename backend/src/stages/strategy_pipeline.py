"""Strategy Agent Pipeline Runner (Pipeline A: Stages 1-6 + Checkpoints 1 & 2, Pipeline B: Stage 7)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import time

from src.clients.ai_router import AIRouter
from src.clients.factory import ConnectorFactory
from src.core.config import Settings
from src.core.project_service import ProjectService
from src.models.brief import ContentBrief
from src.models.inventory import InventoryArtifact
from src.models.keywords import KeywordGroupsArtifact, MasterKeywordsArtifact
from src.models.roadmap import RoadmapArtifact, RoadmapNode, TopicalMapMergedArtifact
from src.models.topical_map import TopicalMapDraft
from src.stages.stage1_inventory import run_stage1_inventory
from src.stages.stage2_topical_map import run_stage2_topical_map
from src.stages.stage3_keyword_research import run_stage3_keyword_research
from src.stages.stage4_serp_clustering import run_stage4_serp_clustering
from src.stages.stage5_merge_cannibalization import run_stage5_merge_cannibalization
from src.stages.stage6_links_roadmap import run_stage6_links_roadmap
from src.stages.stage7_content_brief import run_stage7_content_brief
from src.stages.strategy_common import STRATEGY_STAGES_META, StrategyRuntime


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_initial_strategy_progress(from_stage: int, to_stage: int) -> dict[str, Any]:
    """Create the initial structured progress payload stored in `jobs.result_json`."""
    stages: dict[str, dict[str, Any]] = {}
    for num in range(1, 7):
        meta = STRATEGY_STAGES_META[num]
        if num < from_stage or num > to_stage:
            st_status = "skipped"
        else:
            st_status = "pending"
        stages[str(num)] = {
            "stage": num,
            "name": meta["name"],
            "status": st_status,
            "detail": "",
            "error": None,
            "started_at": None,
            "finished_at": None,
            "duration_sec": None,
            "progress": 0.0,
        }
    return {
        "from_stage": from_stage,
        "to_stage": to_stage,
        "current_stage": from_stage,
        "failed_stage": None,
        "executed_stages": [],
        "paused_at_checkpoint": None,
        "current_message": f"Khởi tạo chạy Module 1 (Chặng {from_stage} → {to_stage})...",
        "stages": stages,
        "logs": [
            {
                "time": _iso_now(),
                "stage": from_stage,
                "level": "info",
                "message": f"Bắt đầu quét Strategy (Chặng {from_stage} → {to_stage})",
            }
        ],
    }


def _summarize_stage_completion(stage_num: int, result: "StrategyPipelineResult") -> str:
    if stage_num == 1 and result.inventory is not None:
        live_cnt = sum(1 for u in result.inventory.urls if u.is_indexable_live)
        dead_cnt = len(result.inventory.urls) - live_cnt
        dead_note = f" (loại {dead_cnt} URL 404/301/noindex/lỗi)" if dead_cnt > 0 else ""
        return (
            f"{live_cnt}/{len(result.inventory.urls)} URL sống{dead_note}, "
            f"{len(result.inventory.competitors)} đối thủ, "
            f"{len(result.inventory.gsc_queries_summary)} truy vấn GSC"
        )
    if stage_num == 2 and result.topical_map_draft is not None:
        return f"{len(result.topical_map_draft.clusters)} Topic Clusters"
    if stage_num == 3 and result.master_keywords is not None:
        mk = result.master_keywords
        parts = [f"{mk.filtered_negative_count} negative"]
        if mk.filtered_noise_count:
            parts.append(f"{mk.filtered_noise_count} rác")
        if mk.filtered_irrelevant_count:
            parts.append(f"{mk.filtered_irrelevant_count} lệch chủ đề")
        if mk.capped_count:
            parts.append(f"cắt trần {mk.capped_count}")
        return f"{len(mk.keywords)} từ khóa (lọc {', '.join(parts)})"
    if stage_num == 4 and result.keyword_groups is not None:
        return f"{len(result.keyword_groups.groups)} nhóm từ khóa theo SERP"
    if stage_num == 5 and result.topical_map_merged is not None:
        return f"{len(result.topical_map_merged.nodes)} bài đã hợp nhất & kiểm tra cannibalization"
    if stage_num == 6 and result.roadmap is not None:
        counts = result.roadmap.summary_counts or {}
        return (
            f"{len(result.roadmap.nodes)} bài "
            f"(NEW: {counts.get('NEW', 0)}, REFRESH: {counts.get('REFRESH', 0)}, "
            f"MERGE: {counts.get('MERGE', 0)})"
        )
    return "Hoàn tất"


@dataclass
class StrategyPipelineResult:
    """Structured result from executing Strategy Pipeline A (Stages 1..6)."""

    project_id: str
    project_slug: str
    job_id: str
    executed_stages: list[int] = field(default_factory=list)
    paused_at_checkpoint: str | None = None
    inventory: InventoryArtifact | None = None
    topical_map_draft: TopicalMapDraft | None = None
    master_keywords: MasterKeywordsArtifact | None = None
    keyword_groups: KeywordGroupsArtifact | None = None
    topical_map_merged: TopicalMapMergedArtifact | None = None
    roadmap: RoadmapArtifact | None = None


def run_strategy_pipeline(
    *,
    settings: Settings,
    project_service: ProjectService,
    ai_router: AIRouter,
    connector_factory: ConnectorFactory,
    project_slug_or_id: str,
    from_stage: int = 1,
    to_stage: int = 6,
    auto_continue: bool = False,
    pause_after_stage3: bool = False,
    job_id: str | None = None,
) -> StrategyPipelineResult:
    """Run Strategy Pipeline A (`from_stage` -> `to_stage`) with Checkpoint 1 & Checkpoint 2 pauses."""
    if not (1 <= from_stage <= 6) or not (1 <= to_stage <= 6) or from_stage > to_stage:
        raise ValueError(
            f"Invalid stage range: from_stage={from_stage}, to_stage={to_stage} (must be 1..6)."
        )

    project = project_service.get_project(project_slug_or_id)
    progress = build_initial_strategy_progress(from_stage, to_stage)

    if job_id is None:
        job = project_service.create_job(
            project_id=project.id,
            job_type="strategy_pipeline",
            stage=f"stage{from_stage}",
            status="running",
            payload={
                "from_stage": from_stage,
                "to_stage": to_stage,
                "auto_continue": auto_continue,
                "pause_after_stage3": pause_after_stage3,
            },
        )
        active_job_id = job.id
    else:
        active_job_id = job_id

    def _append_log(stage_num: int | None, message: str, level: str = "info") -> None:
        logs = progress["logs"]
        logs.append(
            {
                "time": _iso_now(),
                "stage": stage_num,
                "level": level,
                "message": message,
            }
        )
        if len(logs) > 50:
            del logs[:-50]

    def _persist_progress(
        *,
        stage_label: str | None = None,
        status: str = "running",
        error_message: str | None = None,
        mark_completed: bool = False,
    ) -> None:
        project_service.update_job(
            active_job_id,
            stage=stage_label,
            status=status,  # type: ignore[arg-type]
            result=progress,
            error_message=error_message,
            mark_completed=mark_completed,
        )

    def _on_stage_progress(
        stage_num: int,
        message: str,
        level: str = "info",
        stage_progress: float | None = None,
    ) -> None:
        st = progress["stages"].get(str(stage_num))
        if st is not None:
            st["detail"] = message
            if stage_progress is not None:
                st["progress"] = round(max(0.0, min(1.0, float(stage_progress))), 3)
        progress["current_stage"] = stage_num
        progress["current_message"] = message
        _append_log(stage_num, message, level=level)
        _persist_progress(stage_label=f"stage{stage_num}", status="running")

    _persist_progress(stage_label=f"stage{from_stage}", status="running")

    runtime = StrategyRuntime(
        settings=settings,
        project=project,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
        job_id=active_job_id,
        progress_callback=_on_stage_progress,
    )

    result = StrategyPipelineResult(
        project_id=project.id,
        project_slug=project.slug,
        job_id=active_job_id,
    )

    current_stage_num = from_stage
    stage_started_mono = time.perf_counter()

    try:
        for stage_num in range(from_stage, to_stage + 1):
            current_stage_num = stage_num
            stage_started_mono = time.perf_counter()
            stage_meta = STRATEGY_STAGES_META[stage_num]
            st_entry = progress["stages"][str(stage_num)]
            st_entry["status"] = "running"
            st_entry["started_at"] = _iso_now()
            st_entry["progress"] = 0.05
            st_entry["detail"] = f"Đang chạy Chặng {stage_num}: {stage_meta['name']}..."
            progress["current_stage"] = stage_num
            progress["current_message"] = st_entry["detail"]
            _append_log(stage_num, st_entry["detail"], level="info")
            _persist_progress(stage_label=f"stage{stage_num}", status="running")

            if stage_num == 1:
                result.inventory = run_stage1_inventory(runtime)
            elif stage_num == 2:
                result.topical_map_draft = run_stage2_topical_map(runtime)
            elif stage_num == 3:
                result.master_keywords = run_stage3_keyword_research(runtime)
            elif stage_num == 4:
                result.keyword_groups = run_stage4_serp_clustering(runtime)
            elif stage_num == 5:
                result.topical_map_merged = run_stage5_merge_cannibalization(runtime)
            elif stage_num == 6:
                result.roadmap = run_stage6_links_roadmap(runtime)

            result.executed_stages.append(stage_num)
            elapsed = round(time.perf_counter() - stage_started_mono, 1)
            summary = _summarize_stage_completion(stage_num, result)
            st_entry["status"] = "completed"
            st_entry["finished_at"] = _iso_now()
            st_entry["duration_sec"] = elapsed
            st_entry["progress"] = 1.0
            st_entry["detail"] = summary
            progress["executed_stages"] = list(result.executed_stages)
            progress["current_message"] = f"Xong Chặng {stage_num} ({elapsed}s): {summary}"
            _append_log(stage_num, f"Hoàn tất Chặng {stage_num} ({elapsed}s): {summary}", level="success")
            _persist_progress(stage_label=f"stage{stage_num}", status="running")

            # Human-in-the-loop Checkpoint 1 after Stage 2
            if stage_num == 2 and not auto_continue:
                result.paused_at_checkpoint = "checkpoint_1"
                progress["paused_at_checkpoint"] = "checkpoint_1"
                progress["checkpoint"] = "checkpoint_1"
                progress["cluster_count"] = (
                    len(result.topical_map_draft.clusters)
                    if result.topical_map_draft
                    else 0
                )
                progress["current_message"] = "Tạm dừng tại Checkpoint 1 — chờ duyệt Topical Map."
                _append_log(2, progress["current_message"], level="warning")
                _persist_progress(
                    stage_label="checkpoint_1_topical_map",
                    status="awaiting_approval",
                )
                return result

            # Optional pause after Stage 3 so operator can export keywords CSV -> Google Ads/Ahrefs -> re-upload CSV
            if stage_num == 3 and pause_after_stage3 and to_stage > 3:
                result.paused_at_checkpoint = "stage_3_keywords"
                progress["paused_at_checkpoint"] = "stage_3_keywords"
                progress["checkpoint"] = "stage_3_keywords"
                progress["keyword_count"] = (
                    len(result.master_keywords.keywords)
                    if result.master_keywords
                    else 0
                )
                progress["current_message"] = (
                    "Tạm dừng sau Chặng 3 — tải CSV từ khóa lên Google Keyword Planner / Ahrefs lấy Volume & KD, "
                    "sau đó Upload CSV ngược lại và chạy tiếp Chặng 3 → 6."
                )
                _append_log(3, progress["current_message"], level="warning")
                _persist_progress(
                    stage_label="checkpoint_keywords_csv",
                    status="awaiting_approval",
                )
                return result

            # Human-in-the-loop Checkpoint 2 after Stage 6
            if stage_num == 6:
                result.paused_at_checkpoint = "checkpoint_2"
                progress["paused_at_checkpoint"] = "checkpoint_2"
                progress["checkpoint"] = "checkpoint_2"
                progress["summary_counts"] = (
                    result.roadmap.summary_counts if result.roadmap else {}
                )
                progress["merge_action_count"] = (
                    len(result.roadmap.merge_actions) if result.roadmap else 0
                )
                progress["current_message"] = "Hoàn tất Chặng 1 → 6 — chờ duyệt Checkpoint 2 (Roadmap)."
                _append_log(6, progress["current_message"], level="success")
                _persist_progress(
                    stage_label="checkpoint_2_roadmap",
                    status="awaiting_approval",
                )
                return result

        progress["current_message"] = f"Hoàn tất Chặng {from_stage} → {to_stage}."
        _append_log(to_stage, progress["current_message"], level="success")
        _persist_progress(
            stage_label=f"stage{to_stage}_completed",
            status="completed",
            mark_completed=True,
        )
        return result
    except Exception as exc:
        elapsed = round(time.perf_counter() - stage_started_mono, 1)
        st_entry = progress["stages"].get(str(current_stage_num))
        if st_entry is not None:
            st_entry["status"] = "failed"
            st_entry["finished_at"] = _iso_now()
            st_entry["duration_sec"] = elapsed
            st_entry["error"] = str(exc)
            st_entry["detail"] = f"Lỗi ở Chặng {current_stage_num}: {exc}"
        progress["failed_stage"] = current_stage_num
        progress["current_stage"] = current_stage_num
        progress["current_message"] = f"Thất bại tại Chặng {current_stage_num}: {exc}"
        _append_log(current_stage_num, f"LỖI Chặng {current_stage_num}: {exc}", level="error")
        _persist_progress(
            stage_label=f"stage{current_stage_num}",
            status="failed",
            error_message=str(exc),
            mark_completed=True,
        )
        raise


def run_strategy_briefs(
    *,
    settings: Settings,
    project_service: ProjectService,
    ai_router: AIRouter,
    connector_factory: ConnectorFactory,
    project_slug_or_id: str,
    node_id: str | None = None,
    sprint_week: int | None = None,
    node_ids: list[str] | None = None,
    ticket_file: Path | None = None,
    ticket_id: str | None = None,
    prepared_nodes: list[RoadmapNode] | None = None,
    reuse_existing: bool = False,
) -> tuple[str, list[ContentBrief]]:
    """Run Strategy Pipeline B (Stage 7 on-demand) wrapped in a project-isolated Job."""
    project = project_service.get_project(project_slug_or_id)
    job = project_service.create_job(
        project_id=project.id,
        job_type="strategy_brief",
        stage="stage7_content_brief",
        status="running",
        payload={
            "node_id": node_id,
            "sprint_week": sprint_week,
            "node_ids": node_ids,
            "ticket_file": str(ticket_file) if ticket_file is not None else None,
            "ticket_id": ticket_id,
        },
    )

    runtime = StrategyRuntime(
        settings=settings,
        project=project,
        project_service=project_service,
        ai_router=ai_router,
        connector_factory=connector_factory,
        job_id=job.id,
    )

    try:
        briefs = run_stage7_content_brief(
            runtime,
            node_id=node_id,
            sprint_week=sprint_week,
            node_ids=node_ids,
            ticket_file=ticket_file,
            ticket_id=ticket_id,
            prepared_nodes=prepared_nodes,
            reuse_existing=reuse_existing,
        )
        project_service.update_job(
            job.id,
            stage="stage7_completed",
            status="completed",
            result={
                "brief_count": len(briefs),
                "node_ids": [b.node_id for b in briefs],
                "slugs": [b.slug for b in briefs],
            },
            mark_completed=True,
        )
        return job.id, briefs
    except Exception as exc:
        project_service.update_job(
            job.id,
            status="failed",
            error_message=str(exc),
            mark_completed=True,
        )
        raise
