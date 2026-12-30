"""Tests for Module 4 State Machine, SQLite OrchestratorStore, and Safety Guardrails."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.core.db_models import JobApprovalORM, OrchestratorJobORM
from src.core.exceptions import (
    BudgetExceededError,
    InvalidStateTransitionError,
    PublishGuardrailError,
)
from src.core.guardrails import OrchestratorGuardrails
from src.core.orchestrator_store import OrchestratorStore
from src.core.state_machine import assert_valid_transition, can_transition
from src.models.ai import AIUsageRecord
from src.models.orchestrator import OrchestratorJobStatus
from src.models.project import ProjectConnectorUpsert

S = OrchestratorJobStatus


def test_state_machine_valid_and_invalid_transitions() -> None:
    # Happy path transitions
    assert can_transition(S.QUEUED, S.BRIEFING)
    assert can_transition(S.BRIEFING, S.BRIEF_READY)
    assert can_transition(S.BRIEF_READY, S.DRAFTING)
    assert can_transition(S.DRAFTING, S.QA_CHECKING)
    assert can_transition(S.QA_CHECKING, S.AWAITING_APPROVAL)
    assert can_transition(S.QA_CHECKING, S.REVISION_REQUIRED)
    assert can_transition(S.REVISION_REQUIRED, S.DRAFTING)
    assert can_transition(S.AWAITING_APPROVAL, S.AWAITING_MEDIA)
    assert can_transition(S.AWAITING_MEDIA, S.MEDIA_APPROVED)
    assert can_transition(S.MEDIA_APPROVED, S.APPROVED)
    assert can_transition(S.APPROVED, S.PUSHING_CMS)
    assert can_transition(S.PUSHING_CMS, S.DEPLOYED_MONITORING)

    # Illegal shortcuts must be blocked (cannot skip content/media approval gates)
    assert not can_transition(S.AWAITING_APPROVAL, S.APPROVED)
    assert not can_transition(S.AWAITING_APPROVAL, S.MEDIA_APPROVED)
    assert not can_transition(S.AWAITING_MEDIA, S.APPROVED)
    assert not can_transition(S.QUEUED, S.PUSHING_CMS)
    assert not can_transition(S.DRAFTING, S.DEPLOYED_MONITORING)
    assert not can_transition(S.DEPLOYED_MONITORING, S.DRAFTING)
    assert not can_transition(S.REJECTED, S.QUEUED)

    with pytest.raises(InvalidStateTransitionError):
        assert_valid_transition(S.QUEUED, S.APPROVED, job_id="job_test_001")


def test_store_crud_project_isolation_and_cascade_delete(isolated_env, two_projects) -> None:
    _settings, db, service = isolated_env
    site_a, site_b = two_projects
    store = OrchestratorStore(db=db, project_service=service)

    job_a = store.create_job(
        project_id=site_a.id,
        source_type="ROADMAP_NEW",
        node_id="node_001",
        target_url="https://alpha.example.com/kham-tong-quat/",
        slug="kham-tong-quat",
    )
    job_b = store.create_job(
        project_id=site_b.id,
        source_type="M3_TICKET_REFRESH",
        node_id="ticket_tkt_001",
        target_url="https://beta.example.com/bang-gia/",
        slug="bang-gia",
    )

    # Strict project isolation
    assert [j.job_id for j in store.list_jobs(site_a.id)] == [job_a.job_id]
    assert [j.job_id for j in store.list_jobs(site_b.id)] == [job_b.job_id]
    with pytest.raises(KeyError):
        store.get_job(job_a.job_id, project_id=site_b.id)

    # Record approval on site A
    store.record_approval(
        project_id=site_a.id,
        job_id=job_a.job_id,
        decision="REJECT",
        channel="cli",
        actor="tester",
        notes="Testing cascade",
    )
    assert len(store.list_approvals(site_a.id)) == 1
    assert store.list_approvals(site_b.id) == []

    # Deleting site A cascades cleanly without touching site B
    service.delete_project(site_a.slug, remove_files=True)
    with db.session() as sess:
        assert (
            sess.scalars(
                select(OrchestratorJobORM).where(OrchestratorJobORM.project_id == site_a.id)
            ).all()
            == []
        )
        assert (
            sess.scalars(
                select(JobApprovalORM).where(JobApprovalORM.project_id == site_a.id)
            ).all()
            == []
        )
        assert (
            len(
                sess.scalars(
                    select(OrchestratorJobORM).where(OrchestratorJobORM.project_id == site_b.id)
                ).all()
            )
            == 1
        )


def test_db_check_constraint_enforces_orchestrator_status(isolated_env, two_projects) -> None:
    _settings, db, _service = isolated_env
    site_a, _ = two_projects

    with pytest.raises(IntegrityError):
        with db.session() as sess:
            sess.add(
                OrchestratorJobORM(
                    job_id="job_bad_status",
                    project_id=site_a.id,
                    source_type="ROADMAP_NEW",
                    node_id="node_1",
                    target_url="https://alpha.example.com/test/",
                    normalized_target_url="https://alpha.example.com/test",
                    slug="test",
                    status="UNKNOWN_STATE",
                )
            )
            sess.flush()


def test_url_deduplication_active_cooldown_and_project_isolation(
    isolated_env, two_projects
) -> None:
    settings, db, service = isolated_env
    site_a, site_b = two_projects
    store = OrchestratorStore(db=db, project_service=service)
    guardrails = OrchestratorGuardrails(settings=settings, project_service=service, store=store)

    url = "https://alpha.example.com/dich-vu/kham-tong-quat/"
    job = store.create_job(
        project_id=site_a.id,
        source_type="M3_TICKET_REFRESH",
        node_id="ticket_001",
        target_url=url,
        slug="kham-tong-quat",
    )

    # 1. Active job blocks duplicate (even with trailing slash / query differences normalized)
    dup_active = guardrails.check_url_deduplication(
        site_a.id, "https://alpha.example.com/dich-vu/kham-tong-quat"
    )
    assert dup_active.is_duplicate is True
    assert dup_active.conflicting_job_id == job.job_id

    # 2. Different project is NEVER blocked by site_a's job
    dup_other_proj = guardrails.check_url_deduplication(site_b.id, url)
    assert dup_other_proj.is_duplicate is False

    # 3. Advance job to DEPLOYED_MONITORING -> blocked within 30 days, allowed after 31 days
    for st in (
        S.BRIEFING,
        S.BRIEF_READY,
        S.DRAFTING,
        S.QA_CHECKING,
        S.AWAITING_APPROVAL,
        S.AWAITING_MEDIA,
        S.MEDIA_APPROVED,
        S.APPROVED,
        S.PUSHING_CMS,
        S.DEPLOYED_MONITORING,
    ):
        store.transition_status(job.job_id, st)

    dup_within_30d = guardrails.check_url_deduplication(site_a.id, url, cooldown_days=30)
    assert dup_within_30d.is_duplicate is True
    assert "30-day cooldown" in dup_within_30d.reason

    future_31d = datetime.now(timezone.utc) + timedelta(days=31)
    dup_after_31d = guardrails.check_url_deduplication(
        site_a.id, url, cooldown_days=30, now=future_31d
    )
    assert dup_after_31d.is_duplicate is False


def test_daily_budget_and_publish_safety_guardrails(
    isolated_env, two_projects, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, db, service = isolated_env
    site_a, _ = two_projects
    store = OrchestratorStore(db=db, project_service=service)
    guardrails = OrchestratorGuardrails(settings=settings, project_service=service, store=store)

    # 1. Under budget passes (site_a budget = $5.0)
    spent, limit = guardrails.check_daily_budget(site_a.id)
    assert spent == 0.0
    assert limit == 5.0

    # Record live spend reaching $5.05 -> BudgetExceededError
    service.record_cost_log(
        project_id=site_a.id,
        task_name="stage20_qa_judge",
        usage=AIUsageRecord(
            provider="codex",
            model="gpt-5-codex",
            tokens_in=50000,
            tokens_out=10000,
            estimated_usd=5.05,
        ),
    )
    with pytest.raises(BudgetExceededError):
        guardrails.check_daily_budget(site_a.id)

    # 2. Safe-by-Default Publish Guardrail
    assert guardrails.validate_publish_mode(project_id=site_a.id) == "draft"

    # Attempting publish without all 3 locks raises PublishGuardrailError
    with pytest.raises(PublishGuardrailError):
        guardrails.validate_publish_mode(
            project_id=site_a.id, requested_mode="publish", explicit_human_confirm=True
        )

    # Enabling env + project flag + explicit confirmation unlocks publish
    monkeypatch.setenv("ALLOW_AUTO_PUBLISH_ON_APPROVE", "true")
    service.upsert_connector_config(
        site_a.slug,
        "wordpress",
        ProjectConnectorUpsert(allow_auto_publish=True),
    )
    with pytest.raises(PublishGuardrailError):
        guardrails.validate_publish_mode(
            project_id=site_a.id, requested_mode="publish", explicit_human_confirm=False
        )
    assert (
        guardrails.validate_publish_mode(
            project_id=site_a.id, requested_mode="publish", explicit_human_confirm=True
        )
        == "publish"
    )
