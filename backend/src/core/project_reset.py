"""Back up and reset generated data (full project or per module) without removing project settings or usage history."""
from __future__ import annotations

import json
import shutil
import sqlite3
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from src.core.project_service import ProjectService
from src.core.strategy_lock import strategy_lock
from src.models.project import ProjectRead

ResetModuleId = Literal[
    "strategy",
    "content",
    "qa",
    "monitoring",
    "knowledge",
    "media_library",
]

STRATEGY_PATHS: tuple[str, ...] = (
    "01_inventory.json",
    "02_topical_map_draft.json",
    "03_master_keywords.json",
    "04_keyword_groups.json",
    "05_topical_map_merged.json",
    "05_url_coverage.json",
    "06_roadmap_and_links.json",
    "06_roadmap_export.csv",
    ".stage3_filter_checkpoint.json",
    ".stage4_intent_checkpoint.json",
)

CONTENT_PATHS: tuple[str, ...] = (
    "07_briefs",
    "08_articles",
    "10_qa_reports",
)

QA_PATHS: tuple[str, ...] = (
    "10_qa_reports",
)

MONITORING_PRESERVED_NAMES: frozenset[str] = frozenset({"audit_config.json"})

GENERATED_PATHS: tuple[str, ...] = (
    *STRATEGY_PATHS,
    "07_briefs",
    "08_articles",
    "09_monitoring",
    "10_qa_reports",
)

IN_FLIGHT: set[str] = {
    "BRIEFING",
    "BRIEF_READY",
    "DRAFTING",
    "QA_CHECKING",
    "REVISION_REQUIRED",
    "APPROVED",
    "PUSHING_CMS",
}

STRATEGY_JOB_TYPES: tuple[str, ...] = ("strategy_pipeline",)
CONTENT_JOB_TYPES: tuple[str, ...] = (
    "orchestrator_lifecycle",
    "strategy_brief",
    "content_production",
    "content_sprint",
    "content_publish_draft",
    "content_quality_verification",
)
QA_JOB_TYPES: tuple[str, ...] = ("content_quality_verification",)
MONITORING_JOB_TYPES: tuple[str, ...] = (
    "monitoring_weekly",
    "monitoring_tech_audit",
    "monitoring_log_change",
    "monitoring_competitor_watch",
)

MODULE_ORDER: tuple[ResetModuleId, ...] = (
    "strategy",
    "content",
    "qa",
    "monitoring",
    "knowledge",
    "media_library",
)

MODULE_SPECS: dict[ResetModuleId, dict[str, str]] = {
    "strategy": {
        "module_badge": "Module 1",
        "title": "Chiến lược & Bản đồ chủ đề",
        "description": "Chặng 1–6: Kiểm kê URL, Bản đồ chủ đề, Bộ từ khóa, Gom nhóm, Gộp trùng và Lộ trình nội dung.",
        "deleted_summary": "Xóa toàn bộ tệp chiến lược (Chặng 1–6), checkpoint lọc/gom nhóm và lịch sử lượt chạy chiến lược.",
        "preserved_summary": "Giữ nguyên bài viết Module 2, dữ liệu Giám sát Module 3, Kho tri thức, Kho ảnh, cài đặt dự án và lịch sử chi phí AI.",
        "success_message": "Đã xóa sạch dữ liệu Module 1 (Chiến lược & Bản đồ chủ đề). Bạn có thể chạy lại từ Chặng 1.",
    },
    "content": {
        "module_badge": "Module 2",
        "title": "Sản xuất nội dung & Hàng đợi bài viết",
        "description": "Chặng 7–13: Dàn ý (Brief), bài nháp, liên kết nội bộ, ảnh bài viết, báo cáo QA, hàng đợi và lịch sử duyệt.",
        "deleted_summary": "Xóa toàn bộ dàn ý (07_briefs), bài viết & ảnh bài viết (08_articles), báo cáo QA (10_qa_reports), hàng đợi bài viết và lịch sử duyệt.",
        "preserved_summary": "Giữ nguyên Chiến lược Module 1, Audit/Giám sát Module 3, bài đã đẩy lên WordPress, Kho tri thức, Kho ảnh nguồn và lịch sử chi phí AI.",
        "success_message": "Đã xóa sạch dữ liệu Module 2 (Sản xuất nội dung & Hàng đợi bài viết).",
    },
    "qa": {
        "module_badge": "QA bằng code",
        "title": "Báo cáo QA & Chấm điểm bài viết",
        "description": "Chặng 19–20: Kết quả kiểm tra bằng code, báo cáo QA LLM và bộ nhớ đệm cửa sổ chấm điểm.",
        "deleted_summary": "Xóa toàn bộ báo cáo QA (10_qa_reports), phiên kiểm tra chất lượng và đặt lại điểm/kết luận QA trên các bài viết.",
        "preserved_summary": "Giữ nguyên toàn bộ nội dung bài viết, dàn ý, ảnh bài viết, Chiến lược Module 1 và Giám sát Module 3.",
        "success_message": "Đã xóa sạch báo cáo QA và đặt lại trạng thái chấm điểm bài viết.",
    },
    "monitoring": {
        "module_badge": "Module 3",
        "title": "Audit Kỹ thuật & Giám sát",
        "description": "Chặng 14–18: Lịch sử quét website, cơ sở dữ liệu Website Audit, snapshot GSC/GA4, đối thủ, báo cáo tuần và Action Tickets.",
        "deleted_summary": "Xóa toàn bộ dữ liệu Audit kỹ thuật, CSDL website_audit.sqlite3, snapshot hiệu suất, đối thủ, báo cáo tuần, Action Tickets và Change Log.",
        "preserved_summary": "Giữ nguyên cấu hình quét (audit_config.json), Chiến lược Module 1, Nội dung Module 2, cài đặt dự án và lịch sử chi phí AI.",
        "success_message": "Đã xóa sạch dữ liệu Module 3 (Audit Kỹ thuật & Giám sát).",
    },
    "knowledge": {
        "module_badge": "Nền tảng",
        "title": "Kho tri thức nội bộ",
        "description": "Các tệp tài liệu nội bộ (.pdf, .md, .txt) và chỉ mục phân bổ ngữ cảnh (knowledge_registry.json).",
        "deleted_summary": "Xóa toàn bộ tệp tài liệu trong knowledge_base/ và tệp chỉ mục knowledge_registry.json.",
        "preserved_summary": "Giữ nguyên thông tin doanh nghiệp (source_context.yaml), Giọng văn thương hiệu (brand_voice.yaml) và dữ liệu các Module 1–3.",
        "success_message": "Đã xóa sạch tài liệu trong Kho tri thức nội bộ.",
    },
    "media_library": {
        "module_badge": "Nền tảng",
        "title": "Kho ảnh nguồn & Logo",
        "description": "Ảnh nguồn đã đồng bộ vào dự án, cấu hình nguồn ảnh và logo thương hiệu trong media_library/.",
        "deleted_summary": "Xóa bản đồng bộ ảnh nguồn, cấu hình kho ảnh và logo lưu trong dự án (media_library/).",
        "preserved_summary": "Không xóa thư mục ảnh gốc trên máy tính/Google Drive và giữ nguyên ảnh đã tạo trong các bài viết Module 2.",
        "success_message": "Đã xóa sạch dữ liệu Kho ảnh nguồn & Logo của dự án.",
    },
}


class ProjectResetBlocked(ValueError):
    """Reset cannot proceed safely with the current project state."""


def _is_link(path: Path) -> bool:
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _validated_workspace(service: ProjectService, project: ProjectRead) -> Path:
    base = service.settings.projects_dir.resolve()
    workspace = service.project_workspace_dir(project.slug)
    resolved = workspace.resolve()
    if resolved.parent != base or _is_link(workspace):
        raise ProjectResetBlocked("Thư mục dự án không hợp lệ; chưa thay đổi dữ liệu.")
    return resolved


def _verify_target_tree(resolved_workspace: Path, path: Path) -> None:
    if _is_link(path):
        raise ProjectResetBlocked("Dữ liệu chứa liên kết thư mục; chưa thay đổi dữ liệu.")
    if not path.resolve().is_relative_to(resolved_workspace):
        raise ProjectResetBlocked("Dữ liệu chứa liên kết thư mục; chưa thay đổi dữ liệu.")
    if path.is_dir():
        for item in path.rglob("*"):
            if _is_link(item) or not item.resolve().is_relative_to(resolved_workspace):
                raise ProjectResetBlocked("Dữ liệu chứa liên kết thư mục; chưa thay đổi dữ liệu.")


def _checked_targets(service: ProjectService, project: ProjectRead) -> tuple[Path, list[Path]]:
    resolved = _validated_workspace(service, project)
    targets: list[Path] = []
    for name in GENERATED_PATHS:
        path = resolved / name
        if not path.exists() and not path.is_symlink():
            continue
        _verify_target_tree(resolved, path)
        targets.append(path)
    return resolved, targets


def _checked_module_targets(
    service: ProjectService,
    project: ProjectRead,
    module_id: ResetModuleId,
) -> tuple[Path, list[Path]]:
    resolved = _validated_workspace(service, project)
    targets: list[Path] = []

    if module_id == "strategy":
        for name in STRATEGY_PATHS:
            path = resolved / name
            if path.exists() or path.is_symlink():
                _verify_target_tree(resolved, path)
                targets.append(path)
    elif module_id == "content":
        for name in CONTENT_PATHS:
            path = resolved / name
            if path.exists() or path.is_symlink():
                _verify_target_tree(resolved, path)
                targets.append(path)
    elif module_id == "qa":
        for name in QA_PATHS:
            path = resolved / name
            if path.exists() or path.is_symlink():
                _verify_target_tree(resolved, path)
                targets.append(path)
    elif module_id == "monitoring":
        mon_dir = resolved / "09_monitoring"
        if mon_dir.exists() or mon_dir.is_symlink():
            if _is_link(mon_dir) or not mon_dir.resolve().is_relative_to(resolved):
                raise ProjectResetBlocked("Dữ liệu chứa liên kết thư mục; chưa thay đổi dữ liệu.")
            if mon_dir.is_dir():
                for child in sorted(mon_dir.iterdir(), key=lambda p: p.name):
                    if child.name in MONITORING_PRESERVED_NAMES:
                        continue
                    _verify_target_tree(resolved, child)
                    targets.append(child)
    elif module_id == "knowledge":
        kb_dir = resolved / "knowledge_base"
        if kb_dir.exists() or kb_dir.is_symlink():
            if _is_link(kb_dir) or not kb_dir.resolve().is_relative_to(resolved):
                raise ProjectResetBlocked("Dữ liệu chứa liên kết thư mục; chưa thay đổi dữ liệu.")
            if kb_dir.is_dir():
                for child in sorted(kb_dir.iterdir(), key=lambda p: p.name):
                    _verify_target_tree(resolved, child)
                    targets.append(child)
        registry = resolved / "knowledge_registry.json"
        if registry.exists() or registry.is_symlink():
            _verify_target_tree(resolved, registry)
            targets.append(registry)
    elif module_id == "media_library":
        media_dir = resolved / "media_library"
        if media_dir.exists() or media_dir.is_symlink():
            if _is_link(media_dir) or not media_dir.resolve().is_relative_to(resolved):
                raise ProjectResetBlocked("Dữ liệu chứa liên kết thư mục; chưa thay đổi dữ liệu.")
            if media_dir.is_dir():
                for child in sorted(media_dir.iterdir(), key=lambda p: p.name):
                    _verify_target_tree(resolved, child)
                    targets.append(child)
    else:
        raise ProjectResetBlocked(f"Module không hợp lệ: {module_id}")

    return resolved, targets


def _inspect_website_audit_db(workspace: Path, project_id: str) -> tuple[int, bool]:
    """Return `(total_runs, has_active_run)` without creating or mutating the SQLite file."""
    audit_db = workspace / "09_monitoring" / "website_audit.sqlite3"
    if not audit_db.is_file():
        return 0, False
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(str(audit_db), timeout=5)
        rows = conn.execute(
            "SELECT status, updated_at FROM runs WHERE project_id=?",
            (project_id,),
        ).fetchall()
        total = len(rows)
        now = datetime.now(timezone.utc)
        active = False
        for status_val, updated_at in rows:
            if status_val not in ("QUEUED", "RUNNING"):
                continue
            try:
                dt = datetime.fromisoformat(str(updated_at))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if (now - dt).total_seconds() <= 600:
                    active = True
                    break
            except (ValueError, TypeError):
                active = True
                break
        return total, active
    except sqlite3.Error:
        return 0, False
    finally:
        if conn is not None:
            conn.close()


def _count_json_list(workspace: Path, filename: str, key: str) -> int:
    path = workspace / filename
    if not path.is_file():
        return 0
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get(key, [])
        return len(value) if isinstance(value, list) else 0
    except (ValueError, AttributeError, OSError):
        return 0


def _count_files_in_targets(targets: list[Path]) -> int:
    return sum(sum(1 for p in t.rglob("*") if p.is_file()) if t.is_dir() else 1 for t in targets)


def _count_files_in_dir(path: Path) -> int:
    if not path.is_dir():
        return 0
    return sum(1 for p in path.rglob("*") if p.is_file())


def _snapshot(
    connection: sqlite3.Connection,
    project: ProjectRead,
    workspace: Path,
    targets: list[Path],
    is_running: Callable[[str], bool],
) -> dict[str, Any]:
    pid = project.id
    jobs = connection.execute("SELECT id,status FROM jobs WHERE project_id=?", (pid,)).fetchall()
    articles = connection.execute(
        "SELECT job_id,status,claimed_by FROM orchestrator_jobs WHERE project_id=?",
        (pid,),
    ).fetchall()
    _, audit_active = _inspect_website_audit_db(workspace, pid)
    busy = any(
        is_running(key)
        for key in (
            f"strategy:{pid}",
            f"monitoring:{pid}",
            *(row[0] for row in jobs),
            *(row[0] for row in articles),
        )
    )
    busy = busy or audit_active
    busy = busy or any(row[1] == "running" for row in jobs)
    busy = busy or any(row[1] in IN_FLIGHT or row[2] for row in articles)

    article_dir = workspace / "08_articles"
    return {
        "project_id": pid,
        "slug": project.slug,
        "domain": project.domain,
        "keywords": _count_json_list(workspace, "03_master_keywords.json", "keywords"),
        "keyword_groups": _count_json_list(workspace, "04_keyword_groups.json", "groups"),
        "roadmap_nodes": _count_json_list(workspace, "06_roadmap_and_links.json", "nodes"),
        "articles": sum(p.is_dir() for p in article_dir.iterdir()) if article_dir.is_dir() else 0,
        "system_jobs": len(jobs),
        "article_jobs": len(articles),
        "generated_files": _count_files_in_targets(targets),
        "can_reset": not busy,
        "blocked_reason": "Dự án đang có job chạy hoặc đang xử lý. Chờ hoàn tất rồi đặt lại dữ liệu." if busy else None,
    }


def _module_snapshot(
    connection: sqlite3.Connection,
    project: ProjectRead,
    workspace: Path,
    module_id: ResetModuleId,
    targets: list[Path],
    is_running: Callable[[str], bool],
) -> dict[str, Any]:
    pid = project.id
    spec = MODULE_SPECS[module_id]
    jobs = connection.execute(
        "SELECT id,job_type,status FROM jobs WHERE project_id=?",
        (pid,),
    ).fetchall()
    orch_rows = connection.execute(
        "SELECT job_id,status,claimed_by,system_job_id,last_qa_score,last_qa_verdict FROM orchestrator_jobs WHERE project_id=?",
        (pid,),
    ).fetchall()
    approvals_count = int(
        connection.execute(
            "SELECT COUNT(*) FROM job_approvals WHERE project_id=?",
            (pid,),
        ).fetchone()[0]
    )

    strategy_jobs = [r for r in jobs if r[1] in STRATEGY_JOB_TYPES]
    orch_system_ids = {r[3] for r in orch_rows if r[3]}
    content_jobs = [r for r in jobs if r[1] in CONTENT_JOB_TYPES or r[0] in orch_system_ids]
    qa_jobs = [r for r in jobs if r[1] in QA_JOB_TYPES]
    monitoring_jobs = [r for r in jobs if r[1] in MONITORING_JOB_TYPES]

    strategy_busy = (
        is_running(f"strategy:{pid}")
        or any(r[2] == "running" or is_running(r[0]) for r in strategy_jobs)
    )
    content_busy = (
        any(r[1] in IN_FLIGHT or r[2] or is_running(r[0]) for r in orch_rows)
        or any(r[2] == "running" or is_running(r[0]) for r in content_jobs)
    )
    qa_busy = (
        any(r[1] == "QA_CHECKING" or r[2] or is_running(r[0]) for r in orch_rows)
        or any(r[2] == "running" or is_running(r[0]) for r in qa_jobs)
    )
    audit_runs_count, audit_active = _inspect_website_audit_db(workspace, pid)
    monitoring_busy = (
        is_running(f"monitoring:{pid}")
        or audit_active
        or any(r[2] == "running" or is_running(r[0]) for r in monitoring_jobs)
    )

    generated_files = _count_files_in_targets(targets)
    metrics: list[dict[str, Any]] = []
    db_rows_impacted = 0
    busy = False
    blocked_reason: str | None = None

    if module_id == "strategy":
        busy = strategy_busy
        if busy:
            blocked_reason = "Module 1 (Chiến lược) đang chạy. Chờ hoàn tất rồi xóa dữ liệu."
        keywords = _count_json_list(workspace, "03_master_keywords.json", "keywords")
        groups = _count_json_list(workspace, "04_keyword_groups.json", "groups")
        nodes = _count_json_list(workspace, "06_roadmap_and_links.json", "nodes")
        db_rows_impacted = len(strategy_jobs)
        metrics = [
            {"key": "keywords", "label": "Từ khóa", "count": keywords},
            {"key": "keyword_groups", "label": "Nhóm từ khóa", "count": groups},
            {"key": "roadmap_nodes", "label": "Mục lộ trình", "count": nodes},
            {"key": "system_jobs", "label": "Lượt chạy chiến lược", "count": len(strategy_jobs)},
            {"key": "generated_files", "label": "Tệp dữ liệu", "count": generated_files},
        ]
    elif module_id == "content":
        busy = content_busy
        if busy:
            blocked_reason = "Module 2 đang có bài viết chạy hoặc đang xử lý. Chờ hoàn tất rồi xóa dữ liệu."
        article_dir = workspace / "08_articles"
        articles_count = sum(p.is_dir() for p in article_dir.iterdir()) if article_dir.is_dir() else 0
        briefs_count = _count_files_in_dir(workspace / "07_briefs")
        qa_reports_count = _count_files_in_dir(workspace / "10_qa_reports")
        db_rows_impacted = len(orch_rows) + approvals_count + len(content_jobs)
        metrics = [
            {"key": "articles", "label": "Bài viết", "count": articles_count},
            {"key": "article_jobs", "label": "Hàng đợi bài viết", "count": len(orch_rows)},
            {"key": "briefs", "label": "Tệp dàn ý (Brief)", "count": briefs_count},
            {"key": "qa_reports", "label": "Báo cáo QA", "count": qa_reports_count},
            {"key": "approvals", "label": "Lịch sử duyệt", "count": approvals_count},
            {"key": "generated_files", "label": "Tệp dữ liệu", "count": generated_files},
        ]
    elif module_id == "qa":
        busy = qa_busy
        if busy:
            blocked_reason = "Đang có phiên kiểm tra QA chạy. Chờ hoàn tất rồi xóa dữ liệu."
        qa_reports_count = _count_files_in_dir(workspace / "10_qa_reports")
        scored_jobs = sum(1 for r in orch_rows if r[4] is not None or r[5] is not None)
        db_rows_impacted = len(qa_jobs) + scored_jobs
        metrics = [
            {"key": "qa_reports", "label": "Báo cáo QA", "count": qa_reports_count},
            {"key": "scored_jobs", "label": "Bài đã chấm điểm", "count": scored_jobs},
            {"key": "qa_jobs", "label": "Phiên kiểm tra QA", "count": len(qa_jobs)},
            {"key": "generated_files", "label": "Tệp dữ liệu", "count": generated_files},
        ]
    elif module_id == "monitoring":
        busy = monitoring_busy
        if busy:
            blocked_reason = "Module 3 (Audit & Giám sát) đang quét website hoặc chạy báo cáo. Chờ hoàn tất rồi xóa."
        mon_dir = workspace / "09_monitoring"
        tech_audits_count = _count_files_in_dir(mon_dir / "tech_audits")
        snapshots_count = _count_files_in_dir(mon_dir / "gsc_snapshots")
        tickets_count = _count_files_in_dir(mon_dir / "tickets")
        reports_count = _count_files_in_dir(mon_dir / "reports")
        db_rows_impacted = len(monitoring_jobs) + audit_runs_count
        metrics = [
            {"key": "audit_runs", "label": "Lượt Audit Web", "count": audit_runs_count},
            {"key": "tech_audits", "label": "Báo cáo kỹ thuật", "count": tech_audits_count},
            {"key": "gsc_snapshots", "label": "Snapshot hiệu suất", "count": snapshots_count},
            {"key": "tickets", "label": "Action Tickets", "count": tickets_count},
            {"key": "reports", "label": "Báo cáo tuần", "count": reports_count},
            {"key": "generated_files", "label": "Tệp dữ liệu", "count": generated_files},
        ]
    elif module_id == "knowledge":
        busy = strategy_busy or content_busy
        if busy:
            blocked_reason = "Chiến lược hoặc Sản xuất nội dung đang chạy và có thể đang đọc Kho tri thức. Chờ hoàn tất rồi xóa."
        kb_dir = workspace / "knowledge_base"
        kb_files_count = _count_files_in_dir(kb_dir)
        has_registry = 1 if (workspace / "knowledge_registry.json").is_file() else 0
        metrics = [
            {"key": "kb_files", "label": "Tệp tài liệu nội bộ", "count": kb_files_count},
            {"key": "registry", "label": "Chỉ mục tri thức", "count": has_registry},
            {"key": "generated_files", "label": "Tổng số tệp", "count": generated_files},
        ]
    elif module_id == "media_library":
        busy = content_busy
        if busy:
            blocked_reason = "Module 2 đang xử lý bài viết/ảnh. Chờ hoàn tất rồi xóa Kho ảnh nguồn."
        media_dir = workspace / "media_library"
        logo_count = 1 if (media_dir / "logo.png").is_file() else 0
        synced_images = (
            sum(
                1
                for p in media_dir.iterdir()
                if p.is_file() and p.name not in ("config.json", "logo.png")
            )
            if media_dir.is_dir()
            else 0
        )
        metrics = [
            {"key": "synced_images", "label": "Ảnh nguồn đã đồng bộ", "count": synced_images},
            {"key": "logo", "label": "Logo thương hiệu", "count": logo_count},
            {"key": "generated_files", "label": "Tổng số tệp", "count": generated_files},
        ]

    has_data = generated_files > 0 or db_rows_impacted > 0
    return {
        "project_id": pid,
        "slug": project.slug,
        "domain": project.domain,
        "module_id": module_id,
        "module_badge": spec["module_badge"],
        "title": spec["title"],
        "description": spec["description"],
        "deleted_summary": spec["deleted_summary"],
        "preserved_summary": spec["preserved_summary"],
        "metrics": metrics,
        "generated_files": generated_files,
        "db_rows_impacted": db_rows_impacted,
        "has_data": has_data,
        "can_reset": not busy,
        "blocked_reason": blocked_reason,
    }


def preview_project_reset(
    service: ProjectService,
    project: ProjectRead,
    is_running: Callable[[str], bool],
) -> dict[str, Any]:
    with strategy_lock(service.project_workspace_dir(project.slug)):
        workspace, targets = _checked_targets(service, project)
        with sqlite3.connect(service.settings.database_path) as connection:
            return _snapshot(connection, project, workspace, targets, is_running)


def preview_module_resets(
    service: ProjectService,
    project: ProjectRead,
    is_running: Callable[[str], bool],
) -> dict[str, Any]:
    with strategy_lock(service.project_workspace_dir(project.slug)):
        with sqlite3.connect(service.settings.database_path) as connection:
            modules: list[dict[str, Any]] = []
            for module_id in MODULE_ORDER:
                workspace, targets = _checked_module_targets(service, project, module_id)
                modules.append(
                    _module_snapshot(connection, project, workspace, module_id, targets, is_running)
                )
        return {
            "project_id": project.id,
            "slug": project.slug,
            "domain": project.domain,
            "modules": modules,
        }


def preview_module_reset(
    service: ProjectService,
    project: ProjectRead,
    module_id: ResetModuleId,
    is_running: Callable[[str], bool],
) -> dict[str, Any]:
    if module_id not in MODULE_SPECS:
        raise ProjectResetBlocked(f"Module không hợp lệ: {module_id}")
    with strategy_lock(service.project_workspace_dir(project.slug)):
        workspace, targets = _checked_module_targets(service, project, module_id)
        with sqlite3.connect(service.settings.database_path) as connection:
            return _module_snapshot(connection, project, workspace, module_id, targets, is_running)


def _backup_sqlite_db(source_path: Path, backup_file: Path) -> None:
    with sqlite3.connect(source_path) as source:
        with sqlite3.connect(backup_file) as destination:
            source.backup(destination)
            if destination.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ProjectResetBlocked("Không xác minh được bản sao lưu; chưa xóa dữ liệu.")


def _restore_moved_files(
    moved: list[tuple[Path, Path]],
    workspace: Path,
    backup: Path,
) -> None:
    resolved_backup = backup.resolve()
    for source, destination in reversed(moved):
        if destination.exists() and not source.exists():
            if not source.resolve().is_relative_to(workspace) or not destination.resolve().is_relative_to(resolved_backup):
                raise ProjectResetBlocked("Không thể khôi phục tự động; kiểm tra bản sao lưu dự án.")
            source.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(destination), str(source))


def reset_project_data(
    service: ProjectService,
    project: ProjectRead,
    *,
    actor: str,
    is_running: Callable[[str], bool],
) -> dict[str, Any]:
    """Keep a consistent DB backup; restore moved files and roll back on failure."""
    with strategy_lock(service.project_workspace_dir(project.slug)):
        workspace, targets = _checked_targets(service, project)
        backup_root = service.settings.data_dir / ".backups" / "project-resets"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = backup_root / project.slug / f"{stamp}-{uuid.uuid4().hex[:8]}"
        if not backup.resolve().is_relative_to(service.settings.data_dir.resolve()):
            raise ProjectResetBlocked("Đường dẫn sao lưu không hợp lệ.")
        moved: list[tuple[Path, Path]] = []
        committed = False
        connection = sqlite3.connect(service.settings.database_path, timeout=15)
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")  # Serialize against job creation and lease acquisition.
            preview = _snapshot(connection, project, workspace, targets, is_running)
            if not preview["can_reset"]:
                raise ProjectResetBlocked(preview["blocked_reason"])
            backup.mkdir(parents=True, exist_ok=False)
            _backup_sqlite_db(service.settings.database_path, backup / "system.db.bak")
            manifest: dict[str, Any] = {
                "project_id": project.id,
                "slug": project.slug,
                "state": "prepared",
                "generated_paths": [t.name for t in targets],
                "before": preview,
            }
            manifest_path = backup / "manifest.json"
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            for source in targets:
                destination = backup / "generated" / source.name
                if not source.resolve().is_relative_to(workspace) or not destination.resolve().is_relative_to(backup.resolve()):
                    raise ProjectResetBlocked("Đường dẫn dữ liệu đã thay đổi; hủy thao tác.")
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(destination))
                moved.append((source, destination))
            deleted = {}
            for table in ("job_approvals", "orchestrator_jobs", "jobs"):
                deleted[table] = connection.execute(
                    f"DELETE FROM {table} WHERE project_id=?",
                    (project.id,),
                ).rowcount
            if connection.execute("PRAGMA foreign_key_check").fetchall():
                raise ProjectResetBlocked("Kiểm tra liên kết dữ liệu thất bại; hủy thao tác.")
            result = {
                **preview,
                "backup_path": backup.relative_to(service.settings.repo_root).as_posix(),
                "deleted_rows": deleted,
                "message": "Đã đặt lại dữ liệu. Bạn có thể chạy chiến lược từ Chặng 1.",
            }
            connection.execute(
                "INSERT INTO audit_logs (id,project_id,job_id,actor,action,target_type,target_id,details_json,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    str(uuid.uuid4()),
                    project.id,
                    None,
                    actor,
                    "project.generated_content_reset",
                    "project",
                    project.id,
                    json.dumps(result, ensure_ascii=False),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            manifest.update(state="completed", result=result)
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            connection.commit()
            committed = True
            return result
        except Exception:
            if not committed:
                connection.rollback()
                _restore_moved_files(moved, workspace, backup)
                if backup.is_dir():
                    if (backup / "manifest.json").is_file():
                        manifest["state"] = "rolled_back"
                        (backup / "manifest.json").write_text(
                            json.dumps(manifest, ensure_ascii=False, indent=2),
                            encoding="utf-8",
                        )
                    (backup / "reset_failed.txt").write_text(
                        "Reset rolled back. Original files restored.\n",
                        encoding="utf-8",
                    )
            raise
        finally:
            connection.close()


def _delete_jobs_by_types(
    connection: sqlite3.Connection,
    project_id: str,
    job_types: tuple[str, ...],
    extra_ids: set[str] | None = None,
) -> int:
    clauses: list[str] = []
    params: list[Any] = [project_id]
    if job_types:
        placeholders = ",".join("?" for _ in job_types)
        clauses.append(f"job_type IN ({placeholders})")
        params.extend(job_types)
    if extra_ids:
        sorted_ids = sorted(extra_ids)
        placeholders = ",".join("?" for _ in sorted_ids)
        clauses.append(f"id IN ({placeholders})")
        params.extend(sorted_ids)
    if not clauses:
        return 0
    where_sql = " OR ".join(clauses)
    return connection.execute(
        f"DELETE FROM jobs WHERE project_id=? AND ({where_sql})",
        params,
    ).rowcount


def reset_module_data(
    service: ProjectService,
    project: ProjectRead,
    module_id: ResetModuleId,
    *,
    actor: str,
    is_running: Callable[[str], bool],
) -> dict[str, Any]:
    """Back up and wipe data for a single module with full DB + file rollback on failure."""
    if module_id not in MODULE_SPECS:
        raise ProjectResetBlocked(f"Module không hợp lệ: {module_id}")

    with strategy_lock(service.project_workspace_dir(project.slug)):
        workspace, targets = _checked_module_targets(service, project, module_id)
        backup_root = service.settings.data_dir / ".backups" / "module-resets"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = backup_root / project.slug / module_id / f"{stamp}-{uuid.uuid4().hex[:8]}"
        if not backup.resolve().is_relative_to(service.settings.data_dir.resolve()):
            raise ProjectResetBlocked("Đường dẫn sao lưu không hợp lệ.")

        moved: list[tuple[Path, Path]] = []
        committed = False
        manifest: dict[str, Any] = {}
        connection = sqlite3.connect(service.settings.database_path, timeout=15)
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")
            preview = _module_snapshot(connection, project, workspace, module_id, targets, is_running)
            if not preview["can_reset"]:
                raise ProjectResetBlocked(preview["blocked_reason"])

            backup.mkdir(parents=True, exist_ok=False)
            _backup_sqlite_db(service.settings.database_path, backup / "system.db.bak")

            rel_paths = [t.relative_to(workspace).as_posix() for t in targets]
            manifest = {
                "project_id": project.id,
                "slug": project.slug,
                "module_id": module_id,
                "state": "prepared",
                "target_paths": rel_paths,
                "before": preview,
            }
            manifest_path = backup / "manifest.json"
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

            resolved_backup = backup.resolve()
            for source in targets:
                rel = source.relative_to(workspace)
                destination = backup / "generated" / rel
                if not source.resolve().is_relative_to(workspace) or not destination.resolve().is_relative_to(resolved_backup):
                    raise ProjectResetBlocked("Đường dẫn dữ liệu đã thay đổi; hủy thao tác.")
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(destination))
                moved.append((source, destination))

            deleted_rows: dict[str, int] = {}
            updated_rows: dict[str, int] = {}

            if module_id == "strategy":
                deleted_rows["jobs"] = _delete_jobs_by_types(connection, project.id, STRATEGY_JOB_TYPES)
            elif module_id == "content":
                linked_sys_ids = {
                    row[0]
                    for row in connection.execute(
                        "SELECT system_job_id FROM orchestrator_jobs WHERE project_id=? AND system_job_id IS NOT NULL",
                        (project.id,),
                    ).fetchall()
                    if row[0]
                }
                deleted_rows["job_approvals"] = connection.execute(
                    "DELETE FROM job_approvals WHERE project_id=?",
                    (project.id,),
                ).rowcount
                deleted_rows["orchestrator_jobs"] = connection.execute(
                    "DELETE FROM orchestrator_jobs WHERE project_id=?",
                    (project.id,),
                ).rowcount
                deleted_rows["jobs"] = _delete_jobs_by_types(
                    connection,
                    project.id,
                    CONTENT_JOB_TYPES,
                    extra_ids=linked_sys_ids,
                )
            elif module_id == "qa":
                deleted_rows["jobs"] = _delete_jobs_by_types(connection, project.id, QA_JOB_TYPES)
                updated_rows["orchestrator_jobs"] = connection.execute(
                    "UPDATE orchestrator_jobs SET last_qa_score=NULL, last_qa_verdict=NULL "
                    "WHERE project_id=? AND (last_qa_score IS NOT NULL OR last_qa_verdict IS NOT NULL)",
                    (project.id,),
                ).rowcount
            elif module_id == "monitoring":
                deleted_rows["jobs"] = _delete_jobs_by_types(connection, project.id, MONITORING_JOB_TYPES)
            elif module_id in ("knowledge", "media_library"):
                pass

            if connection.execute("PRAGMA foreign_key_check").fetchall():
                raise ProjectResetBlocked("Kiểm tra liên kết dữ liệu thất bại; hủy thao tác.")

            result = {
                **preview,
                "backup_path": backup.relative_to(service.settings.repo_root).as_posix(),
                "deleted_rows": deleted_rows,
                "updated_rows": updated_rows,
                "message": MODULE_SPECS[module_id]["success_message"],
            }
            connection.execute(
                "INSERT INTO audit_logs (id,project_id,job_id,actor,action,target_type,target_id,details_json,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    str(uuid.uuid4()),
                    project.id,
                    None,
                    actor,
                    f"project.module_reset.{module_id}",
                    "project",
                    project.id,
                    json.dumps(result, ensure_ascii=False),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            manifest.update(state="completed", result=result)
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            connection.commit()
            committed = True
            return result
        except Exception:
            if not committed:
                connection.rollback()
                _restore_moved_files(moved, workspace, backup)
                if backup.is_dir():
                    if (backup / "manifest.json").is_file() and manifest:
                        manifest["state"] = "rolled_back"
                        (backup / "manifest.json").write_text(
                            json.dumps(manifest, ensure_ascii=False, indent=2),
                            encoding="utf-8",
                        )
                    (backup / "reset_failed.txt").write_text(
                        "Module reset rolled back. Original files restored.\n",
                        encoding="utf-8",
                    )
            raise
        finally:
            connection.close()
