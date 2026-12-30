"""SQLite/SQLAlchemy persistence layer for Module 4 Orchestrator Jobs, Atomic Leases & Approvals."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select, update

from src.core.database import DatabaseManager
from src.core.db_models import (
    AuditLogORM,
    JobApprovalORM,
    JobORM,
    OrchestratorJobORM,
    ProjectORM,
)
from src.core.project_service import ProjectService
from src.core.state_machine import assert_valid_transition, coerce_status
from src.models.orchestrator import (
    ApprovalChannel,
    ApprovalDecision,
    ApprovalRecord,
    CMSPublishMode,
    JobSourceType,
    OrchestratorJobRecord,
    OrchestratorJobStatus,
    QAVerdict,
)
from src.utils.text_norm import normalize_url, slugify


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def build_orchestrator_job_id(
    slug: str,
    *,
    run_date: date | None = None,
    suffix: int | None = None,
) -> str:
    """Build readable crash-safe job ID: `job_YYYYMMDD_{slug}` (+ optional suffix)."""
    d = run_date or date.today()
    clean_slug = slugify(slug)[:64] or "article"
    base = f"job_{d.strftime('%Y%m%d')}_{clean_slug}"
    if suffix is not None and suffix > 1:
        return f"{base}_{suffix:02d}"
    return base


class OrchestratorStore:
    """Project-isolated repository for `orchestrator_jobs` and `job_approvals` in `system.db`."""

    def __init__(self, db: DatabaseManager, project_service: ProjectService) -> None:
        self.db = db
        self.project_service = project_service

    @staticmethod
    def _to_job_record(orm: OrchestratorJobORM, project_slug: str = "") -> OrchestratorJobRecord:
        meta = json.loads(orm.metadata_json or "{}")
        receipts = json.loads(getattr(orm, "step_receipts_json", "{}") or "{}")
        if receipts:
            meta.setdefault("_step_receipts", receipts)
        return OrchestratorJobRecord(
            job_id=orm.job_id,
            project_id=orm.project_id,
            project_slug=project_slug,
            system_job_id=orm.system_job_id,
            source_type=orm.source_type,  # type: ignore[arg-type]
            node_id=orm.node_id,
            target_url=orm.target_url,
            slug=orm.slug,
            status=OrchestratorJobStatus(orm.status),
            revision_count=orm.revision_count,
            max_revisions=orm.max_revisions,
            last_qa_score=orm.last_qa_score,
            last_qa_verdict=orm.last_qa_verdict,  # type: ignore[arg-type]
            revision_notes=json.loads(orm.revision_notes_json or "[]"),
            cms_post_id=orm.cms_post_id,
            cms_edit_url=orm.cms_edit_url,
            cms_status=orm.cms_status,
            error_message=orm.error_message,
            metadata=meta,
            created_at=_ensure_utc(orm.created_at) or datetime.now(timezone.utc),
            updated_at=_ensure_utc(orm.updated_at) or datetime.now(timezone.utc),
            completed_at=_ensure_utc(orm.completed_at),
        )

    @staticmethod
    def _to_approval_record(orm: JobApprovalORM) -> ApprovalRecord:
        return ApprovalRecord(
            id=orm.id,
            project_id=orm.project_id,
            job_id=orm.orchestrator_job_id,
            channel=orm.channel,  # type: ignore[arg-type]
            actor=orm.actor,
            decision=orm.decision,  # type: ignore[arg-type]
            publish_mode=orm.publish_mode,  # type: ignore[arg-type]
            notes=orm.notes,
            created_at=_ensure_utc(orm.created_at) or datetime.now(timezone.utc),
        )

    def create_job(
        self,
        *,
        project_id: str,
        source_type: JobSourceType,
        node_id: str,
        target_url: str,
        slug: str,
        max_revisions: int = 2,
        metadata: dict[str, Any] | None = None,
        job_id: str | None = None,
        run_date: date | None = None,
        actor: str = "orchestrator",
    ) -> OrchestratorJobRecord:
        """Atomically create a `QUEUED` Orchestrator job, linked `jobs` row & audit log in one transaction."""
        project = self.project_service.get_project(project_id)
        norm_url = normalize_url(target_url) or target_url.strip().lower()
        clean_slug = slugify(slug) or "article"

        with self.db.session() as sess:
            sys_job = JobORM(
                project_id=project.id,
                job_type="orchestrator_lifecycle",
                stage=OrchestratorJobStatus.QUEUED.value,
                status="pending",
                payload_json=json.dumps(
                    {
                        "source_type": source_type,
                        "node_id": node_id,
                        "target_url": target_url,
                        "slug": clean_slug,
                    },
                    ensure_ascii=False,
                    default=str,
                ),
                result_json="{}",
            )
            sess.add(sys_job)
            sess.flush()

            resolved_id = job_id
            if not resolved_id:
                suffix = 1
                while True:
                    candidate = build_orchestrator_job_id(
                        clean_slug, run_date=run_date, suffix=suffix if suffix > 1 else None
                    )
                    exists = sess.scalar(
                        select(OrchestratorJobORM.job_id).where(
                            OrchestratorJobORM.job_id == candidate
                        )
                    )
                    if exists is None:
                        resolved_id = candidate
                        break
                    suffix += 1

            orm = OrchestratorJobORM(
                job_id=resolved_id,
                project_id=project.id,
                system_job_id=sys_job.id,
                source_type=source_type,
                node_id=node_id,
                target_url=target_url.strip(),
                normalized_target_url=norm_url,
                slug=clean_slug,
                status=OrchestratorJobStatus.QUEUED.value,
                revision_count=0,
                max_revisions=max(0, int(max_revisions)),
                revision_notes_json="[]",
                metadata_json=json.dumps(metadata or {}, ensure_ascii=False, default=str),
                step_receipts_json="{}",
            )
            sess.add(orm)
            sess.add(
                AuditLogORM(
                    project_id=project.id,
                    job_id=sys_job.id,
                    actor=actor,
                    action="orchestrator.job_created",
                    target_type="orchestrator_job",
                    target_id=resolved_id,
                    details_json=json.dumps(
                        {
                            "orchestrator_job_id": resolved_id,
                            "source_type": source_type,
                            "node_id": node_id,
                            "target_url": target_url,
                            "slug": clean_slug,
                            "max_revisions": orm.max_revisions,
                        },
                        ensure_ascii=False,
                    ),
                )
            )
            sess.flush()
            return self._to_job_record(orm, project_slug=project.slug)

    def acquire_job_lease(
        self,
        job_id: str,
        worker_id: str,
        *,
        lease_seconds: int = 900,
    ) -> bool:
        """Atomically claim an exclusive execution lease on `job_id` in SQLite (`F08`)."""
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=max(10, lease_seconds))
        with self.db.session() as sess:
            stmt = (
                update(OrchestratorJobORM)
                .where(
                    OrchestratorJobORM.job_id == job_id,
                    or_(
                        OrchestratorJobORM.claimed_by.is_(None),
                        OrchestratorJobORM.claimed_by == worker_id,
                        OrchestratorJobORM.lease_expires_at.is_(None),
                        OrchestratorJobORM.lease_expires_at < now,
                    ),
                )
                .values(claimed_by=worker_id, lease_expires_at=expires)
            )
            res = sess.execute(stmt)
            return int(res.rowcount or 0) == 1

    def release_job_lease(self, job_id: str, worker_id: str | None = None) -> None:
        """Release execution lease on `job_id`."""
        with self.db.session() as sess:
            stmt = update(OrchestratorJobORM).where(OrchestratorJobORM.job_id == job_id)
            if worker_id is not None:
                stmt = stmt.where(OrchestratorJobORM.claimed_by == worker_id)
            sess.execute(stmt.values(claimed_by=None, lease_expires_at=None))

    def record_step_receipt(
        self,
        job_id: str,
        receipt_key: str,
        receipt_value: Any,
        *,
        cms_post_id: int | None = None,
        cms_edit_url: str | None = None,
        cms_status: str | None = None,
    ) -> dict[str, Any]:
        """Persist an idempotency receipt immediately after a remote side effect completes (`F08`)."""
        with self.db.session() as sess:
            orm = sess.scalar(
                select(OrchestratorJobORM).where(OrchestratorJobORM.job_id == job_id)
            )
            if orm is None:
                raise KeyError(f"Orchestrator job '{job_id}' not found.")
            receipts = json.loads(orm.step_receipts_json or "{}")
            receipts[receipt_key] = receipt_value
            orm.step_receipts_json = json.dumps(receipts, ensure_ascii=False, default=str)
            if cms_post_id is not None:
                orm.cms_post_id = cms_post_id
            if cms_edit_url is not None:
                orm.cms_edit_url = cms_edit_url
            if cms_status is not None:
                orm.cms_status = cms_status
            orm.updated_at = datetime.now(timezone.utc)
            sess.flush()
            return receipts

    def get_step_receipts(self, job_id: str) -> dict[str, Any]:
        with self.db.session() as sess:
            raw = sess.scalar(
                select(OrchestratorJobORM.step_receipts_json).where(
                    OrchestratorJobORM.job_id == job_id
                )
            )
            return json.loads(raw or "{}") if raw else {}

    def list_interrupted_jobs(self) -> list[OrchestratorJobRecord]:
        """Find jobs left in mid-flight transient states after an unexpected process exit (`F08`)."""
        transient = [
            OrchestratorJobStatus.BRIEFING.value,
            OrchestratorJobStatus.DRAFTING.value,
            OrchestratorJobStatus.QA_CHECKING.value,
            OrchestratorJobStatus.APPROVED.value,
            OrchestratorJobStatus.PUSHING_CMS.value,
        ]
        with self.db.session() as sess:
            stmt = (
                select(OrchestratorJobORM, ProjectORM.slug)
                .join(ProjectORM, ProjectORM.id == OrchestratorJobORM.project_id)
                .where(OrchestratorJobORM.status.in_(transient))
                .order_by(OrchestratorJobORM.updated_at.asc())
            )
            rows = sess.execute(stmt).all()
            return [self._to_job_record(orm, project_slug=slug) for orm, slug in rows]

    def get_job(
        self, job_id: str, *, project_id: str | None = None
    ) -> OrchestratorJobRecord:
        """Fetch an Orchestrator job; enforces `project_id` isolation when provided."""
        with self.db.session() as sess:
            stmt = (
                select(OrchestratorJobORM, ProjectORM.slug)
                .join(ProjectORM, ProjectORM.id == OrchestratorJobORM.project_id)
                .where(OrchestratorJobORM.job_id == job_id)
            )
            if project_id is not None:
                stmt = stmt.where(OrchestratorJobORM.project_id == project_id)
            row = sess.execute(stmt).first()
            if row is None:
                scope = f" in project '{project_id}'" if project_id else ""
                raise KeyError(f"Orchestrator job '{job_id}' not found{scope}.")
            orm, proj_slug = row
            return self._to_job_record(orm, project_slug=proj_slug)

    def list_jobs(
        self,
        project_id: str,
        *,
        status: OrchestratorJobStatus | str | None = None,
        statuses: list[OrchestratorJobStatus | str] | None = None,
    ) -> list[OrchestratorJobRecord]:
        """List Orchestrator jobs strictly filtered by `project_id`."""
        with self.db.session() as sess:
            stmt = (
                select(OrchestratorJobORM, ProjectORM.slug)
                .join(ProjectORM, ProjectORM.id == OrchestratorJobORM.project_id)
                .where(OrchestratorJobORM.project_id == project_id)
                .order_by(OrchestratorJobORM.created_at.desc())
            )
            if status is not None:
                stmt = stmt.where(OrchestratorJobORM.status == coerce_status(status).value)
            if statuses:
                allowed_vals = [coerce_status(s).value for s in statuses]
                stmt = stmt.where(OrchestratorJobORM.status.in_(allowed_vals))
            rows = sess.execute(stmt).all()
            return [self._to_job_record(orm, project_slug=proj_slug) for orm, proj_slug in rows]

    def find_jobs_by_url(
        self, project_id: str, target_url: str
    ) -> list[OrchestratorJobRecord]:
        """Find all jobs matching a normalized URL strictly within `project_id`."""
        norm = normalize_url(target_url) or target_url.strip().lower()
        if not norm:
            return []
        with self.db.session() as sess:
            stmt = (
                select(OrchestratorJobORM, ProjectORM.slug)
                .join(ProjectORM, ProjectORM.id == OrchestratorJobORM.project_id)
                .where(
                    OrchestratorJobORM.project_id == project_id,
                    OrchestratorJobORM.normalized_target_url == norm,
                )
                .order_by(OrchestratorJobORM.updated_at.desc())
            )
            rows = sess.execute(stmt).all()
            return [self._to_job_record(orm, project_slug=proj_slug) for orm, proj_slug in rows]

    def find_jobs_by_slug(
        self, project_id: str, slug: str
    ) -> list[OrchestratorJobRecord]:
        """Find all jobs matching a slug strictly within `project_id` (used for NEW articles without URL)."""
        clean_slug = (slug or "").strip().lower()
        if not clean_slug:
            return []
        with self.db.session() as sess:
            stmt = (
                select(OrchestratorJobORM, ProjectORM.slug)
                .join(ProjectORM, ProjectORM.id == OrchestratorJobORM.project_id)
                .where(
                    OrchestratorJobORM.project_id == project_id,
                    OrchestratorJobORM.slug == clean_slug,
                )
                .order_by(OrchestratorJobORM.updated_at.desc())
            )
            rows = sess.execute(stmt).all()
            return [self._to_job_record(orm, project_slug=proj_slug) for orm, proj_slug in rows]

    @staticmethod
    def _map_to_system_job_status(status: OrchestratorJobStatus) -> str:
        mapping = {
            OrchestratorJobStatus.QUEUED: "pending",
            OrchestratorJobStatus.BRIEFING: "running",
            OrchestratorJobStatus.BRIEF_READY: "running",
            OrchestratorJobStatus.DRAFTING: "running",
            OrchestratorJobStatus.QA_CHECKING: "running",
            OrchestratorJobStatus.REVISION_REQUIRED: "running",
            OrchestratorJobStatus.AWAITING_APPROVAL: "awaiting_approval",
            OrchestratorJobStatus.AWAITING_MEDIA: "awaiting_approval",
            OrchestratorJobStatus.MEDIA_APPROVED: "approved",
            OrchestratorJobStatus.APPROVED: "approved",
            OrchestratorJobStatus.PUSHING_CMS: "running",
            OrchestratorJobStatus.CMS_DRAFT_PUSHED: "approved",
            OrchestratorJobStatus.DEPLOYED_MONITORING: "completed",
            OrchestratorJobStatus.REJECTED: "cancelled",
            OrchestratorJobStatus.FAILED_NEEDS_HUMAN: "failed",
        }
        return mapping[status]

    def transition_status(
        self,
        job_id: str,
        new_status: OrchestratorJobStatus | str,
        *,
        project_id: str | None = None,
        actor: str = "orchestrator",
        revision_count: int | None = None,
        last_qa_score: float | None = None,
        clear_qa_score: bool = False,
        last_qa_verdict: QAVerdict | None = None,
        revision_notes: list[str] | None = None,
        cms_post_id: int | None = None,
        cms_edit_url: str | None = None,
        cms_status: str | None = None,
        error_message: str | None = None,
        clear_error: bool = False,
        metadata_updates: dict[str, Any] | None = None,
        audit_detail: dict[str, Any] | None = None,
    ) -> OrchestratorJobRecord:
        """Validate FSM transition and commit `orchestrator_jobs`, `jobs`, and `audit_logs` in ONE transaction (`F08`)."""
        with self.db.session() as sess:
            stmt = (
                select(OrchestratorJobORM, ProjectORM.slug)
                .join(ProjectORM, ProjectORM.id == OrchestratorJobORM.project_id)
                .where(OrchestratorJobORM.job_id == job_id)
            )
            if project_id is not None:
                stmt = stmt.where(OrchestratorJobORM.project_id == project_id)
            row = sess.execute(stmt).first()
            if row is None:
                raise KeyError(f"Orchestrator job '{job_id}' not found.")
            orm, proj_slug = row

            prev_status, target_status = assert_valid_transition(
                orm.status, new_status, job_id=job_id
            )
            now = datetime.now(timezone.utc)
            orm.status = target_status.value
            orm.updated_at = now

            if revision_count is not None:
                orm.revision_count = revision_count
            if clear_qa_score:
                orm.last_qa_score = None
            elif last_qa_score is not None:
                orm.last_qa_score = round(float(last_qa_score), 2)
            if last_qa_verdict is not None:
                orm.last_qa_verdict = last_qa_verdict
            if revision_notes is not None:
                orm.revision_notes_json = json.dumps(revision_notes, ensure_ascii=False)
            if cms_post_id is not None:
                orm.cms_post_id = cms_post_id
            if cms_edit_url is not None:
                orm.cms_edit_url = cms_edit_url
            if cms_status is not None:
                orm.cms_status = cms_status
            if clear_error:
                orm.error_message = None
            elif error_message is not None:
                orm.error_message = error_message
            if metadata_updates:
                existing_meta = json.loads(orm.metadata_json or "{}")
                existing_meta.update(metadata_updates)
                orm.metadata_json = json.dumps(existing_meta, ensure_ascii=False, default=str)

            if target_status in (
                OrchestratorJobStatus.DEPLOYED_MONITORING,
                OrchestratorJobStatus.REJECTED,
            ):
                orm.completed_at = now

            # Mirror status to linked `jobs` row inside the exact same DB transaction
            if orm.system_job_id:
                sys_job = sess.scalar(
                    select(JobORM).where(JobORM.id == orm.system_job_id)
                )
                if sys_job is not None:
                    sys_status = self._map_to_system_job_status(target_status)
                    sys_job.stage = target_status.value
                    sys_job.status = sys_status
                    sys_job.result_json = json.dumps(
                        {
                            "orchestrator_job_id": orm.job_id,
                            "status": target_status.value,
                            "revision_count": orm.revision_count,
                            "last_qa_score": orm.last_qa_score,
                            "last_qa_verdict": orm.last_qa_verdict,
                            "cms_post_id": orm.cms_post_id,
                            "cms_status": orm.cms_status,
                        },
                        ensure_ascii=False,
                        default=str,
                    )
                    if orm.error_message is not None or clear_error:
                        sys_job.error_message = orm.error_message
                    sys_job.updated_at = now
                    if target_status in (
                        OrchestratorJobStatus.DEPLOYED_MONITORING,
                        OrchestratorJobStatus.REJECTED,
                        OrchestratorJobStatus.FAILED_NEEDS_HUMAN,
                    ):
                        sys_job.completed_at = now

            details = {
                "orchestrator_job_id": orm.job_id,
                "from_status": prev_status.value,
                "to_status": target_status.value,
                "revision_count": orm.revision_count,
                "last_qa_score": orm.last_qa_score,
            }
            if audit_detail:
                details.update(audit_detail)

            sess.add(
                AuditLogORM(
                    project_id=orm.project_id,
                    job_id=orm.system_job_id,
                    actor=actor,
                    action="orchestrator.state_transition",
                    target_type="orchestrator_job",
                    target_id=orm.job_id,
                    details_json=json.dumps(details, ensure_ascii=False, default=str),
                )
            )
            sess.flush()
            return self._to_job_record(orm, project_slug=proj_slug)

    def update_metadata(
        self,
        job_id: str,
        updates: dict[str, Any],
        *,
        slug: str | None = None,
        target_url: str | None = None,
    ) -> OrchestratorJobRecord:
        """Update non-state metadata (e.g., resolved brief slug, artifact paths)."""
        with self.db.session() as sess:
            stmt = (
                select(OrchestratorJobORM, ProjectORM.slug)
                .join(ProjectORM, ProjectORM.id == OrchestratorJobORM.project_id)
                .where(OrchestratorJobORM.job_id == job_id)
            )
            row = sess.execute(stmt).first()
            if row is None:
                raise KeyError(f"Orchestrator job '{job_id}' not found.")
            orm, proj_slug = row
            existing_meta = json.loads(orm.metadata_json or "{}")
            existing_meta.update(updates)
            orm.metadata_json = json.dumps(existing_meta, ensure_ascii=False, default=str)
            if slug:
                orm.slug = slugify(slug) or orm.slug
            if target_url:
                orm.target_url = target_url.strip()
                orm.normalized_target_url = normalize_url(target_url) or target_url.strip().lower()
            orm.updated_at = datetime.now(timezone.utc)
            sess.flush()
            return self._to_job_record(orm, project_slug=proj_slug)

    def record_approval(
        self,
        *,
        project_id: str,
        job_id: str,
        decision: ApprovalDecision,
        channel: ApprovalChannel = "cli",
        actor: str = "human",
        publish_mode: CMSPublishMode = "draft",
        notes: str = "",
        system_job_id: str | None = None,
    ) -> ApprovalRecord:
        """Persist an immutable human approval decision and emit an audit log in one transaction."""
        with self.db.session() as sess:
            orm = JobApprovalORM(
                project_id=project_id,
                orchestrator_job_id=job_id,
                channel=channel,
                actor=actor,
                decision=decision,
                publish_mode=publish_mode,
                notes=notes.strip(),
            )
            sess.add(orm)
            sess.flush()
            sess.add(
                AuditLogORM(
                    project_id=project_id,
                    job_id=system_job_id,
                    actor=actor,
                    action=f"orchestrator.approval_{decision.lower()}",
                    target_type="orchestrator_job",
                    target_id=job_id,
                    details_json=json.dumps(
                        {
                            "approval_id": orm.id,
                            "channel": channel,
                            "decision": decision,
                            "publish_mode": publish_mode,
                            "notes": orm.notes,
                        },
                        ensure_ascii=False,
                    ),
                )
            )
            sess.flush()
            return self._to_approval_record(orm)

    def list_approvals(self, project_id: str, job_id: str | None = None) -> list[ApprovalRecord]:
        """List human approval records strictly scoped to `project_id`."""
        with self.db.session() as sess:
            stmt = (
                select(JobApprovalORM)
                .where(JobApprovalORM.project_id == project_id)
                .order_by(JobApprovalORM.created_at.desc())
            )
            if job_id is not None:
                stmt = stmt.where(JobApprovalORM.orchestrator_job_id == job_id)
            rows = sess.scalars(stmt).all()
            return [self._to_approval_record(r) for r in rows]
