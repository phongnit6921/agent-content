"""Strategy editing follows the current run, not superseded historical runs."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.api.strategy_guard import require_strategy_idle
from src.core.db_models import JobORM


def _container(db, *, running=False):
    return SimpleNamespace(
        db=db,
        task_runner=SimpleNamespace(is_running=lambda _key: running),
    )


@pytest.mark.parametrize("latest_status", ["completed", "awaiting_approval", "failed"])
def test_superseded_running_strategy_does_not_block(isolated_env, two_projects, latest_status):
    _, db, service = isolated_env
    project, _ = two_projects
    old = service.create_job(project.id, "strategy_pipeline", status="running")
    latest = service.create_job(project.id, "strategy_pipeline", status=latest_status)
    with db.session() as sess:
        # Explicit ordering keeps this regression independent of clock resolution.
        sess.get(JobORM, old.id).created_at = sess.get(JobORM, latest.id).created_at - timedelta(days=1)

    require_strategy_idle(_container(db), project.id)


def test_latest_persisted_running_strategy_still_blocks(isolated_env, two_projects):
    _, db, service = isolated_env
    project, _ = two_projects
    service.create_job(project.id, "strategy_pipeline", status="running")
    with pytest.raises(HTTPException) as exc:
        require_strategy_idle(_container(db), project.id)
    assert exc.value.status_code == 409


def test_live_runner_blocks_even_when_latest_job_completed(isolated_env, two_projects):
    _, db, service = isolated_env
    project, _ = two_projects
    service.create_job(project.id, "strategy_pipeline", status="completed")
    with pytest.raises(HTTPException) as exc:
        require_strategy_idle(_container(db, running=True), project.id)
    assert exc.value.status_code == 409


def test_other_project_and_non_strategy_jobs_do_not_block(isolated_env, two_projects):
    _, db, service = isolated_env
    project, other = two_projects
    service.create_job(other.id, "strategy_pipeline", status="running")
    service.create_job(project.id, "content", status="running")
    require_strategy_idle(_container(db), project.id)
