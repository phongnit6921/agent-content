"""Avoid simultaneous regeneration and editorial changes to strategy artifacts."""
from fastapi import HTTPException
from sqlalchemy import select
from src.core.db_models import JobORM

def require_strategy_idle(container, project_id: str):
    if container.task_runner.is_running(f"strategy:{project_id}"):
        raise HTTPException(status_code=409, detail="Chiến lược đang được cập nhật. Chờ Chặng 1–6 hoàn tất rồi đối chiếu/tạo job.")
    with container.db.session() as sess:
        # Match /strategy/status: a newer run supersedes historical runs whose
        # persisted status may still be "running" after an interrupted process.
        # Check the live runner above regardless of the latest persisted status.
        latest_status = sess.scalar(
            select(JobORM.status)
            .where(JobORM.project_id == project_id, JobORM.job_type == "strategy_pipeline")
            .order_by(JobORM.created_at.desc())
            .limit(1)
        )
    if latest_status == "running":
        raise HTTPException(status_code=409, detail="Có lượt quét chiến lược đang chạy. Chờ hoàn tất trước khi sửa roadmap hoặc tạo bài.")
