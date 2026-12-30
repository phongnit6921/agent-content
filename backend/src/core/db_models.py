"""SQLAlchemy 2.0 ORM models enforcing strict Multi-Project Isolation."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    """Declarative base for all SQLite/PostgreSQL ORM models."""


class ProjectORM(Base):
    """One project = one completely isolated website."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="vi")
    country_code: Mapped[str] = mapped_column(String(8), nullable=False, default="VN")
    location_code: Mapped[int] = mapped_column(Integer, nullable=False, default=2704)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    daily_budget_usd: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')", name="ck_projects_status"),
        CheckConstraint("daily_budget_usd > 0", name="ck_projects_daily_budget_pos"),
    )

    connectors: Mapped[list["ProjectConnectorORM"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    ai_routing_overrides: Mapped[list["ProjectAIRoutingORM"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    jobs: Mapped[list["JobORM"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    cost_logs: Mapped[list["CostLogORM"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list["AuditLogORM"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    orchestrator_jobs: Mapped[list["OrchestratorJobORM"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    job_approvals: Mapped[list["JobApprovalORM"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class ProjectConnectorORM(Base):
    """Isolated per-project connector configuration and encrypted credentials."""

    __tablename__ = "project_connectors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    connector_name: Mapped[str] = mapped_column(String(32), nullable=False)
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="direct_api")
    config_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    credentials_encrypted: Mapped[str] = mapped_column(Text, nullable=False, default="")
    allow_auto_publish: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    __table_args__ = (
        UniqueConstraint("project_id", "connector_name", name="uq_project_connector"),
        CheckConstraint(
            "mode IN ('direct_api', 'mcp')", name="ck_connector_mode"
        ),
        CheckConstraint(
            "connector_name IN ('dataforseo', 'gsc', 'ga4', 'wordpress', 'scraper_psi', 'notify')",
            name="ck_connector_name",
        ),
    )

    project: Mapped[ProjectORM] = relationship(back_populates="connectors")


class ProjectAIRoutingORM(Base):
    """Optional per-project Dual-AI task overrides (strictly gemini | codex)."""

    __tablename__ = "project_ai_routing"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    task_name: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    __table_args__ = (
        UniqueConstraint("project_id", "task_name", name="uq_project_ai_task"),
        CheckConstraint(
            "provider IN ('gemini', 'codex')", name="ck_project_ai_provider"
        ),
    )

    project: Mapped[ProjectORM] = relationship(back_populates="ai_routing_overrides")


class JobORM(Base):
    """Pipeline execution jobs scoped strictly to a project."""

    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    stage: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    qa_revisions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'awaiting_approval', 'approved', 'completed', 'failed', 'cancelled')",
            name="ck_job_status",
        ),
    )

    project: Mapped[ProjectORM] = relationship(back_populates="jobs")


class CostLogORM(Base):
    """Per-project token usage and USD cost tracking for Gemini & Codex calls."""

    __tablename__ = "cost_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    task_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )

    __table_args__ = (
        CheckConstraint("provider IN ('gemini', 'codex')", name="ck_cost_log_provider"),
    )

    project: Mapped[ProjectORM] = relationship(back_populates="cost_logs")


class AuditLogORM(Base):
    """Immutable audit log of sensitive actions, guardrails, and fallbacks per project."""

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
    )
    actor: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False, default="project")
    target_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    details_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )

    project: Mapped[ProjectORM] = relationship(back_populates="audit_logs")


class OrchestratorJobORM(Base):
    """Module 4 crash-safe State Machine Job scoped strictly to `project_id`."""

    __tablename__ = "orchestrator_jobs"

    job_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    system_job_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    node_id: Mapped[str] = mapped_column(String(128), nullable=False)
    target_url: Mapped[str] = mapped_column(String(512), nullable=False)
    normalized_target_url: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="QUEUED", index=True)
    revision_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_revisions: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    last_qa_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_qa_verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    revision_notes_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    cms_post_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cms_edit_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cms_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    claimed_by: Mapped[str | None] = mapped_column(String(96), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    step_receipts_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "source_type IN ('ROADMAP_NEW', 'M3_TICKET_REFRESH', 'M3_TICKET_MERGE', 'M3_TICKET_NEW_GAP')",
            name="ck_orch_job_source_type",
        ),
        CheckConstraint(
            "status IN ("
            "'QUEUED', 'BRIEFING', 'BRIEF_READY', 'DRAFTING', 'QA_CHECKING', "
            "'REVISION_REQUIRED', 'AWAITING_APPROVAL', 'AWAITING_MEDIA', 'MEDIA_APPROVED', "
            "'APPROVED', 'PUSHING_CMS', 'CMS_DRAFT_PUSHED', 'DEPLOYED_MONITORING', "
            "'REJECTED', 'FAILED_NEEDS_HUMAN'"
            ")",
            name="ck_orch_job_status",
        ),
        CheckConstraint("revision_count >= 0", name="ck_orch_job_rev_nonneg"),
        CheckConstraint("max_revisions >= 0", name="ck_orch_job_max_rev_nonneg"),
    )

    project: Mapped[ProjectORM] = relationship(back_populates="orchestrator_jobs")
    approvals: Mapped[list["JobApprovalORM"]] = relationship(
        back_populates="orchestrator_job", cascade="all, delete-orphan"
    )


class JobApprovalORM(Base):
    """Human-in-the-loop approval/revision/rejection records per Orchestrator job."""

    __tablename__ = "job_approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    orchestrator_job_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("orchestrator_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    channel: Mapped[str] = mapped_column(String(20), nullable=False, default="cli")
    actor: Mapped[str] = mapped_column(String(100), nullable=False, default="human")
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    publish_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )

    __table_args__ = (
        CheckConstraint(
            "channel IN ('cli', 'telegram', 'api')", name="ck_job_approval_channel"
        ),
        CheckConstraint(
            "decision IN ('APPROVE_CONTENT', 'APPROVE_MEDIA', 'APPROVE', 'REVISE', 'REJECT')",
            name="ck_job_approval_decision",
        ),
        CheckConstraint(
            "publish_mode IN ('draft', 'publish')", name="ck_job_approval_publish_mode"
        ),
    )

    project: Mapped[ProjectORM] = relationship(back_populates="job_approvals")
    orchestrator_job: Mapped[OrchestratorJobORM] = relationship(back_populates="approvals")


class AutomationScheduleORM(Base):
    """Per-project or global recurring automation schedule stored in SQLite."""

    __tablename__ = "automation_schedules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    task_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="project")
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cadence: Mapped[str] = mapped_column(String(16), nullable=False, default="daily")
    run_time: Mapped[str] = mapped_column(String(8), nullable=False, default="08:30")
    day_of_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Ho_Chi_Minh")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    uses_ai: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    misfire_grace_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=960)
    max_daily_auto_usd: Mapped[float] = mapped_column(Float, nullable=False, default=2.0)
    config_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    last_run_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    __table_args__ = (
        UniqueConstraint("project_id", "task_type", name="uq_automation_project_task"),
        CheckConstraint("scope IN ('project', 'global')", name="ck_auto_scope"),
        CheckConstraint("cadence IN ('daily', 'weekly')", name="ck_auto_cadence"),
        CheckConstraint("misfire_grace_minutes >= 0", name="ck_auto_misfire_nonneg"),
        CheckConstraint("max_daily_auto_usd >= 0", name="ck_auto_budget_nonneg"),
    )

    runs: Mapped[list["AutomationRunORM"]] = relationship(
        back_populates="schedule", cascade="all, delete-orphan"
    )


class AutomationRunORM(Base):
    """Execution history log for every scheduled, catch-up, or manual automation run."""

    __tablename__ = "automation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    schedule_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("automation_schedules.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    task_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    trigger_type: Mapped[str] = mapped_column(String(24), nullable=False, default="scheduled")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="running", index=True)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    metrics_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    tokens_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )

    __table_args__ = (
        CheckConstraint(
            "trigger_type IN ('scheduled', 'misfire_catchup', 'manual')",
            name="ck_auto_run_trigger",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'skipped', 'failed')",
            name="ck_auto_run_status",
        ),
    )

    schedule: Mapped[AutomationScheduleORM] = relationship(back_populates="runs")
