"""Safe recovery for stuck/failed article jobs: rewrite from scratch or return to Strategy."""

from __future__ import annotations

import json
import os
import shutil
import threading
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.core.orchestrator import SEOOrchestrator
from src.core.state_machine import ACTIVE_JOB_STATUSES
from src.core.strategy_lock import strategy_lock
from src.core.strategy_reconciliation import save_roadmap
from src.models.orchestrator import JobSourceType, OrchestratorJobRecord, OrchestratorJobStatus
from src.models.roadmap import RoadmapArtifact, RoadmapNode
from src.stages.content_common import ARTICLES_SUBDIR, BRIEFS_SUBDIR
from src.stages.stage7_content_brief import _resolve_brief_slug
from src.stages.stage19_qa_deterministic import load_qa_rubric
from src.stages.stage20_qa_llm_judge import QA_REPORTS_SUBDIR
from src.stages.strategy_common import ARTIFACT_ROADMAP_JSON
from src.utils.exporters import read_json_artifact
from src.utils.text_norm import normalize_url, normalize_vietnamese_keyword

S = OrchestratorJobStatus

RECOVERABLE_JOB_STATUSES: frozenset[OrchestratorJobStatus] = frozenset(
    {
        S.FAILED_NEEDS_HUMAN,
        S.AWAITING_APPROVAL,
        S.QUEUED,
        S.BRIEF_READY,
        S.REVISION_REQUIRED,
    }
)

_PRESERVED_METADATA_KEYS: tuple[str, ...] = (
    "action_tag",
    "requested_action",
    "main_keyword",
    "sprint_week",
    "cannibal_urls",
    "prepared_node",
    "strategy_alignment",
    "ticket_id",
    "ticket_file",
    "ticket_priority",
    "ticket_reason",
)


class JobRecoveryConflictError(ValueError):
    """Raised when a job is actively running, leased, or conflicts with another active job."""


class JobRecoveryInvalidStateError(ValueError):
    """Raised when a job's status or CMS state does not allow rewrite/return-to-strategy."""


def _is_link(path: Path) -> bool:
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _ensure_safe_subpath(path: Path, workspace_root: Path) -> Path:
    if _is_link(path):
        raise JobRecoveryConflictError("Phát hiện liên kết thư mục không hợp lệ trong workspace.")
    resolved = path.resolve()
    if not resolved.is_relative_to(workspace_root):
        raise JobRecoveryConflictError("Đường dẫn tệp bài viết nằm ngoài phạm vi dự án.")
    if path.is_dir():
        for child in path.rglob("*"):
            if _is_link(child) or not child.resolve().is_relative_to(workspace_root):
                raise JobRecoveryConflictError("Thư mục bài viết chứa liên kết ngoài dự án.")
    return resolved


def resolve_current_roadmap_node(
    ws: Path,
    project_id: str,
    job: OrchestratorJobRecord,
) -> RoadmapNode | None:
    """Resolve the current `RoadmapNode` even if Strategy re-numbered `node_id`s."""
    roadmap_path = ws / ARTIFACT_ROADMAP_JSON
    if not roadmap_path.is_file():
        return None
    try:
        roadmap = read_json_artifact(RoadmapArtifact, roadmap_path)
    except Exception:
        return None
    if roadmap.project_id and roadmap.project_id != project_id:
        return None

    job_url = normalize_url(job.target_url)
    job_kw = normalize_vietnamese_keyword(str(job.metadata.get("main_keyword") or ""))

    # 1. Exact node_id match whose URL or main_keyword still corresponds to this job
    for node in roadmap.nodes:
        if node.node_id != job.node_id:
            continue
        node_url = normalize_url(node.target_url)
        node_kw = normalize_vietnamese_keyword(node.main_keyword)
        if (job_url and node_url == job_url) or (job_kw and node_kw == job_kw):
            return node

    # 2. Exact normalized target_url match (handles re-numbered node_id after roadmap regeneration)
    if job_url:
        for node in roadmap.nodes:
            if normalize_url(node.target_url) == job_url:
                return node

    # 3. Exact normalized main_keyword match
    if job_kw:
        for node in roadmap.nodes:
            if normalize_vietnamese_keyword(node.main_keyword) == job_kw:
                return node

    return None


def _archive_job_artifacts(
    *,
    orchestrator: SEOOrchestrator,
    job: OrchestratorJobRecord,
    slugs_to_clear: set[str],
    action: str,
    actor: str,
) -> tuple[Path | None, list[tuple[Path, Path]]]:
    """Safely move brief, article dir, and QA reports to a timestamped backup folder."""
    project = orchestrator.project_service.get_project(job.project_id)
    ws = orchestrator.project_service.project_workspace_dir(project.slug)
    ws_root = ws.resolve()

    other_active_slugs = {
        other.slug
        for other in orchestrator.store.list_jobs(job.project_id)
        if other.job_id != job.job_id and other.status in ACTIVE_JOB_STATUSES
    }
    safe_slugs = {s for s in slugs_to_clear if s and s not in other_active_slugs}

    targets: list[Path] = []
    seen_resolved: set[Path] = set()

    def _add_if_exists(candidate: Path) -> None:
        if not candidate.exists() and not _is_link(candidate):
            return
        resolved = _ensure_safe_subpath(candidate, ws_root)
        if resolved not in seen_resolved:
            seen_resolved.add(resolved)
            targets.append(candidate)

    # 1. Always archive this job's QA reports
    qa_dir = ws / QA_REPORTS_SUBDIR
    if qa_dir.is_dir():
        for qa_file in sorted(qa_dir.glob(f"{job.job_id}_rev*_qa.json")):
            _add_if_exists(qa_file)
    for raw_path in job.metadata.get("qa_report_paths") or []:
        if not raw_path:
            continue
        p = Path(str(raw_path))
        if p.exists() and p.resolve().is_relative_to((ws / QA_REPORTS_SUBDIR).resolve()):
            _add_if_exists(p)

    # 2. Archive brief + article directory when not shared with another active job
    for slug in sorted(safe_slugs):
        _add_if_exists(ws / BRIEFS_SUBDIR / f"{slug}_brief.json")
        _add_if_exists(ws / BRIEFS_SUBDIR / f"{slug}_brief.md")
        _add_if_exists(ws / ARTICLES_SUBDIR / slug)

    meta_article_dir = job.metadata.get("article_dir")
    if meta_article_dir and job.slug in safe_slugs:
        art_p = Path(str(meta_article_dir))
        articles_root = (ws / ARTICLES_SUBDIR).resolve()
        if art_p.is_dir() and art_p.resolve().parent == articles_root:
            _add_if_exists(art_p)

    if not targets:
        return None, []

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_root = orchestrator.settings.data_dir / ".backups" / "job-resets" / project.slug
    backup_dir = backup_root / f"{stamp}_{job.job_id[:64]}_{uuid.uuid4().hex[:6]}"
    if not backup_dir.resolve().is_relative_to(orchestrator.settings.data_dir.resolve()):
        raise JobRecoveryConflictError("Đường dẫn sao lưu không hợp lệ.")

    backup_dir.mkdir(parents=True, exist_ok=False)
    moved: list[tuple[Path, Path]] = []
    try:
        for src in targets:
            rel = src.resolve().relative_to(ws_root)
            dst = backup_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            moved.append((src, dst))

        manifest = {
            "action": action,
            "actor": actor,
            "project_id": project.id,
            "project_slug": project.slug,
            "old_job_id": job.job_id,
            "slug": job.slug,
            "archived_at": datetime.now(timezone.utc).isoformat(),
            "moved_files": [str(src.relative_to(ws)) for src, _ in moved],
        }
        (backup_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return backup_dir, moved
    except Exception:
        _restore_archived_artifacts(moved, backup_dir)
        raise


def _restore_archived_artifacts(
    moved: list[tuple[Path, Path]],
    backup_dir: Path | None,
) -> None:
    for src, dst in reversed(moved):
        if dst.exists() and not src.exists():
            src.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dst), str(src))
    if backup_dir is not None and backup_dir.is_dir():
        (backup_dir / "rollback.txt").write_text(
            "Job recovery rolled back; original files restored.\n", encoding="utf-8"
        )


def _validate_recoverable_job(
    job: OrchestratorJobRecord,
    *,
    is_running: Callable[[str], bool],
) -> None:
    if is_running(job.job_id):
        raise JobRecoveryConflictError(
            f"Bài viết '{job.job_id}' đang chạy trong tiến trình nền; vui lòng chờ hoàn tất trước khi đặt lại."
        )
    if job.cms_post_id is not None:
        raise JobRecoveryInvalidStateError(
            f"Bài viết '{job.job_id}' đã được đẩy lên WordPress (Post #{job.cms_post_id}); "
            "không thể tự động xóa nháp để viết lại từ đầu."
        )
    if job.status not in RECOVERABLE_JOB_STATUSES:
        raise JobRecoveryInvalidStateError(
            f"Bài viết '{job.job_id}' ở trạng thái '{job.status.value}' không hỗ trợ viết lại từ đầu hoặc trả về Chiến lược."
        )


def rewrite_job_from_scratch(
    *,
    orchestrator: SEOOrchestrator,
    job_id: str,
    project_id: str | None = None,
    actor: str = "web_dashboard",
    reason: str = "",
    is_running: Callable[[str], bool] = lambda _key: False,
) -> dict[str, Any]:
    """Archive broken artifacts, close the failed job, and create a fresh QUEUED job from Stage 7."""
    job = orchestrator.store.get_job(job_id, project_id=project_id)
    _validate_recoverable_job(job, is_running=is_running)

    worker_id = f"rewrite_{os.getpid()}_t{threading.get_ident()}_{uuid.uuid4().hex[:6]}"
    if not orchestrator.store.acquire_job_lease(job.job_id, worker_id, lease_seconds=120):
        raise JobRecoveryConflictError(
            f"Bài viết '{job.job_id}' đang được tiến trình khác xử lý; vui lòng thử lại sau."
        )

    backup_dir: Path | None = None
    moved: list[tuple[Path, Path]] = []
    try:
        # Re-read under lease to avoid TOCTOU races
        job = orchestrator.store.get_job(job.job_id, project_id=job.project_id)
        _validate_recoverable_job(job, is_running=is_running)

        project = orchestrator.project_service.get_project(job.project_id)
        ws = orchestrator.project_service.project_workspace_dir(project.slug)
        matched_node = resolve_current_roadmap_node(ws, project.id, job)

        if matched_node is not None:
            new_node_id = matched_node.node_id
            new_target_url = matched_node.target_url
            new_slug = _resolve_brief_slug(matched_node)
            new_source_type: JobSourceType = (
                "M3_TICKET_REFRESH"
                if matched_node.action_tag == "REFRESH"
                else ("M3_TICKET_MERGE" if matched_node.action_tag == "MERGE" else "ROADMAP_NEW")
            )
            new_meta: dict[str, Any] = {
                "action_tag": matched_node.action_tag,
                "main_keyword": matched_node.main_keyword,
                "sprint_week": matched_node.sprint_week,
                "cannibal_urls": list(matched_node.cannibal_urls),
            }
        else:
            new_node_id = job.node_id
            new_target_url = job.target_url
            new_slug = job.slug
            new_source_type = job.source_type
            new_meta = {
                k: job.metadata[k]
                for k in _PRESERVED_METADATA_KEYS
                if k in job.metadata and job.metadata[k] is not None
            }

        # Check deduplication against OTHER active jobs for the same URL
        dedup = orchestrator.guardrails.check_url_deduplication(project.id, new_target_url)
        if dedup.is_duplicate and dedup.conflicting_job_id != job.job_id:
            raise JobRecoveryConflictError(
                f"URL '{new_target_url}' đã có bài viết khác đang chạy ({dedup.conflicting_job_id})."
            )

        backup_dir, moved = _archive_job_artifacts(
            orchestrator=orchestrator,
            job=job,
            slugs_to_clear={job.slug, new_slug},
            action="rewrite_from_scratch",
            actor=actor,
        )
        backup_rel = (
            backup_dir.relative_to(orchestrator.settings.repo_root).as_posix()
            if backup_dir is not None
            and backup_dir.resolve().is_relative_to(orchestrator.settings.repo_root.resolve())
            else (str(backup_dir) if backup_dir is not None else None)
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        rubric = load_qa_rubric(orchestrator.settings)
        max_rev = orchestrator._effective_max_revisions(rubric)

        try:
            closed_old = orchestrator.store.transition_status(
                job.job_id,
                S.REJECTED,
                project_id=project.id,
                actor=actor,
                error_message=reason.strip() or "Đã hủy bản lỗi để viết lại từ đầu.",
                metadata_updates={
                    "reset_action": "rewrite_from_scratch",
                    "reset_at": now_iso,
                    "reset_by": actor,
                    "backup_path": backup_rel,
                    "resolved_node_id": new_node_id,
                },
                audit_detail={
                    "reset_action": "rewrite_from_scratch",
                    "backup_path": backup_rel,
                    "resolved_node_id": new_node_id,
                },
            )

            new_meta["rewritten_from_job_id"] = job.job_id
            if backup_rel:
                new_meta["previous_backup_path"] = backup_rel

            new_job = orchestrator.store.create_job(
                project_id=project.id,
                source_type=new_source_type,
                node_id=new_node_id,
                target_url=new_target_url,
                slug=new_slug,
                max_revisions=max_rev,
                actor=actor,
                metadata=new_meta,
            )

            closed_old = orchestrator.store.update_metadata(
                closed_old.job_id,
                {"replaced_by_job_id": new_job.job_id},
            )
            orchestrator.project_service.record_audit_log(
                project_id=project.id,
                job_id=new_job.system_job_id,
                actor=actor,
                action="orchestrator.job_rewrite_from_scratch",
                target_type="orchestrator_job",
                target_id=new_job.job_id,
                details={
                    "old_job_id": job.job_id,
                    "new_job_id": new_job.job_id,
                    "resolved_node_id": new_node_id,
                    "in_roadmap": matched_node is not None,
                    "backup_path": backup_rel,
                    "reason": reason.strip(),
                },
            )
        except Exception:
            _restore_archived_artifacts(moved, backup_dir)
            raise

        return {
            "old_job": closed_old,
            "new_job": new_job,
            "resolved_node_id": new_node_id,
            "in_roadmap": matched_node is not None,
            "backup_path": backup_rel,
        }
    finally:
        orchestrator.store.release_job_lease(job.job_id, worker_id)


def return_job_to_strategy(
    *,
    orchestrator: SEOOrchestrator,
    job_id: str,
    project_id: str | None = None,
    actor: str = "web_dashboard",
    reason: str = "",
    is_running: Callable[[str], bool] = lambda _key: False,
) -> dict[str, Any]:
    """Archive broken artifacts, close the failed job, and reset its Roadmap node back to 'Chưa chạy'."""
    job = orchestrator.store.get_job(job_id, project_id=project_id)
    _validate_recoverable_job(job, is_running=is_running)

    worker_id = f"return_strategy_{os.getpid()}_t{threading.get_ident()}_{uuid.uuid4().hex[:6]}"
    if not orchestrator.store.acquire_job_lease(job.job_id, worker_id, lease_seconds=120):
        raise JobRecoveryConflictError(
            f"Bài viết '{job.job_id}' đang được tiến trình khác xử lý; vui lòng thử lại sau."
        )

    backup_dir: Path | None = None
    moved: list[tuple[Path, Path]] = []
    try:
        job = orchestrator.store.get_job(job.job_id, project_id=job.project_id)
        _validate_recoverable_job(job, is_running=is_running)

        project = orchestrator.project_service.get_project(job.project_id)
        ws = orchestrator.project_service.project_workspace_dir(project.slug)
        matched_node = resolve_current_roadmap_node(ws, project.id, job)

        # If this was a manual job with a prepared_node that is missing from roadmap, restore it to roadmap
        if matched_node is None and job.metadata.get("prepared_node"):
            roadmap_path = ws / ARTIFACT_ROADMAP_JSON
            if roadmap_path.is_file():
                with strategy_lock(ws):
                    roadmap = read_json_artifact(RoadmapArtifact, roadmap_path)
                    if not roadmap.project_id or roadmap.project_id == project.id:
                        candidate_node = RoadmapNode.model_validate(job.metadata["prepared_node"])
                        existing = next(
                            (
                                n
                                for n in roadmap.nodes
                                if n.node_id == candidate_node.node_id
                                or normalize_url(n.target_url) == normalize_url(candidate_node.target_url)
                            ),
                            None,
                        )
                        if existing is not None:
                            matched_node = existing
                        else:
                            roadmap.nodes.append(candidate_node)
                            save_roadmap(roadmap, ws)
                            matched_node = candidate_node

        resolved_node_id = matched_node.node_id if matched_node is not None else job.node_id
        slugs_to_clear = {job.slug}
        if matched_node is not None:
            slugs_to_clear.add(_resolve_brief_slug(matched_node))

        backup_dir, moved = _archive_job_artifacts(
            orchestrator=orchestrator,
            job=job,
            slugs_to_clear=slugs_to_clear,
            action="return_to_strategy",
            actor=actor,
        )
        backup_rel = (
            backup_dir.relative_to(orchestrator.settings.repo_root).as_posix()
            if backup_dir is not None
            and backup_dir.resolve().is_relative_to(orchestrator.settings.repo_root.resolve())
            else (str(backup_dir) if backup_dir is not None else None)
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        try:
            closed_old = orchestrator.store.transition_status(
                job.job_id,
                S.REJECTED,
                project_id=project.id,
                actor=actor,
                error_message=reason.strip()
                or "Đã chuyển trả về menu Chiến lược để lập kế hoạch lại.",
                metadata_updates={
                    "reset_action": "return_to_strategy",
                    "reset_at": now_iso,
                    "reset_by": actor,
                    "backup_path": backup_rel,
                    "resolved_node_id": resolved_node_id,
                },
                audit_detail={
                    "reset_action": "return_to_strategy",
                    "backup_path": backup_rel,
                    "resolved_node_id": resolved_node_id,
                    "in_roadmap": matched_node is not None,
                },
            )
            orchestrator.project_service.record_audit_log(
                project_id=project.id,
                job_id=job.system_job_id,
                actor=actor,
                action="orchestrator.job_returned_to_strategy",
                target_type="orchestrator_job",
                target_id=job.job_id,
                details={
                    "old_job_id": job.job_id,
                    "resolved_node_id": resolved_node_id,
                    "in_roadmap": matched_node is not None,
                    "backup_path": backup_rel,
                    "reason": reason.strip(),
                },
            )
        except Exception:
            _restore_archived_artifacts(moved, backup_dir)
            raise

        return {
            "old_job": closed_old,
            "new_job": None,
            "resolved_node_id": resolved_node_id,
            "in_roadmap": matched_node is not None,
            "backup_path": backup_rel,
        }
    finally:
        orchestrator.store.release_job_lease(job.job_id, worker_id)
