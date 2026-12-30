"""Hub-and-Spoke Central Orchestrator connecting M1, M2, M3 & M4 QA Gatekeeper."""

from __future__ import annotations

import logging
import os
import threading
import uuid
from collections.abc import Callable
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import func, select

from src.core.db_models import JobORM

from src.clients.ai_router import AIRouter
from src.clients.cms_wordpress import FORCED_DRAFT_STATUS, WordPressCMSAdapter
from src.clients.factory import ConnectorFactory
from src.clients.notify_client import NotifyConnector
from src.clients.wordpress_client import WordPressConnector
from src.core.config import Settings
from src.core.database import DatabaseManager
from src.core.exceptions import (
    BudgetExceededError,
    DuplicateJobLeaseError,
    InvalidStateTransitionError,
    PublishGuardrailError,
    SEOAgentError,
)
from src.core.guardrails import OrchestratorGuardrails
from src.core.orchestrator_store import OrchestratorStore
from src.core.project_service import ProjectService
from src.core.state_machine import can_transition
from src.models.article import FactSheet, FinalArticlePayload, MediaManifest
from src.models.common import JobRecord
from src.models.monitoring import ActionTicketsArtifact, ChangeActionType
from src.models.orchestrator import (
    ApprovalActionResult,
    ApprovalChannel,
    IngestResult,
    JobSourceType,
    OrchestratorJobRecord,
    OrchestratorJobStatus,
    QACheckResult,
    QARubricConfig,
)
from src.models.roadmap import RoadmapArtifact, RoadmapNode
from src.core.job_strategy import plan_keyword_job
from src.stages.content_common import (
    ARTIFACT_FACT_SHEET,
    ARTIFACT_FINAL_PAYLOAD,
    ARTIFACT_HTML_EXPORT,
    ARTIFACT_MEDIA_MANIFEST,
    ARTIFACT_OPTIMIZED_ARTICLE,
    ContentRuntime,
    atomic_write_text,
)
from src.stages.content_pipeline import run_content_pipeline
from src.stages.monitoring_common import MONITORING_SUBDIR, TICKETS_SUBDIR, MonitoringRuntime
from src.stages.stage7_content_brief import _resolve_brief_slug
from src.stages.stage16_changelog_impact import record_change_log_entry
from src.stages.stage19_qa_deterministic import (
    load_qa_rubric,
    run_stage19_qa_deterministic,
    scan_payload_placeholders_and_leaks,
)
QA_REPORTS_SUBDIR = "10_qa_reports"
from src.stages.qa_reporting import code_review_fingerprint, normalize_qa_report, review_fingerprint
from src.stages.strategy_common import ARTIFACT_ROADMAP_JSON
from src.stages.strategy_pipeline import run_strategy_briefs
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.text_norm import extract_url_slug, slugify
from src.utils.url_structure import load_project_url_structure

logger = logging.getLogger(__name__)
S = OrchestratorJobStatus


class SEOOrchestrator:
    """Hub-and-Spoke Control Plane orchestrating M3 -> M1 -> M2 -> QA -> Approve -> CMS -> M3."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseManager,
        project_service: ProjectService,
        ai_router: AIRouter,
        connector_factory: ConnectorFactory,
        store: OrchestratorStore | None = None,
        guardrails: OrchestratorGuardrails | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.project_service = project_service
        self.ai_router = ai_router
        self.connector_factory = connector_factory
        self.store = store or OrchestratorStore(db=db, project_service=project_service)
        self.guardrails = guardrails or OrchestratorGuardrails(
            settings=settings,
            project_service=project_service,
            store=self.store,
        )

    def _effective_max_revisions(self, rubric: QARubricConfig) -> int:
        return min(
            int(self.settings.max_qa_revisions),
            int(rubric.revision_guardrails.max_qa_revisions),
        )

    def _get_notify_connector(self, project_id: str) -> NotifyConnector:
        conn: Any = self.connector_factory.create("notify", project_slug_or_id=project_id)
        assert isinstance(conn, NotifyConnector)
        return conn

    def _safe_send_approval_request(
        self, project_id: str, job_record: JobRecord, qa_summary: str
    ) -> None:
        try:
            notify = self._get_notify_connector(project_id)
            notify.send_approval_request(job_record, qa_summary=qa_summary)
        except Exception as exc:
            logger.warning(
                "Skipped approval notification for job %s (project %s): %s",
                job_record.id,
                project_id,
                exc,
            )

    def _safe_send_alert(
        self, project_id: str, *, title: str, message: str, severity: str = "info"
    ) -> None:
        try:
            notify = self._get_notify_connector(project_id)
            notify.send_alert(title=title, message=message, severity=severity)
        except Exception as exc:
            logger.warning(
                "Skipped alert notification '%s' (project %s): %s",
                title,
                project_id,
                exc,
            )

    def _latest_tickets_file(self, project_slug: str) -> Path:
        tickets_dir = (
            self.project_service.project_workspace_dir(project_slug)
            / MONITORING_SUBDIR
            / TICKETS_SUBDIR
        )
        if not tickets_dir.is_dir():
            raise FileNotFoundError(
                f"Module 3 tickets directory not found: {tickets_dir}. "
                f"Hãy chạy `monitor --project {project_slug}` trước."
            )
        candidates = sorted(tickets_dir.glob("*_action_tickets.json"))
        if not candidates:
            raise FileNotFoundError(
                f"No `*_action_tickets.json` files found in {tickets_dir}. "
                f"Hãy chạy `monitor --project {project_slug}` trước."
            )
        return candidates[-1]

    # ==========================================================================
    # 1. INGEST & DEDUPLICATION (FROM M3 ACTION TICKETS & M1 SPRINT ROADMAP)
    # ==========================================================================
    def ingest_from_m3_tickets(
        self,
        project_slug_or_id: str,
        ticket_file: Path | None = None,
        *,
        run_date: date | None = None,
        notify_tech_issues: bool = True,
    ) -> IngestResult:
        """Read Module 3 `action_tickets.json`, alert FIX_TECH/CANNIBALIZATION_REVIEW, deduplicate & queue content jobs."""
        project = self.project_service.get_project(project_slug_or_id)
        resolved_file = Path(ticket_file) if ticket_file is not None else self._latest_tickets_file(project.slug)
        artifact = read_json_artifact(ActionTicketsArtifact, resolved_file)

        if artifact.project_id and artifact.project_id != project.id:
            raise ValueError(
                f"Cross-project isolation violation: ticket file '{resolved_file.name}' belongs to "
                f"project_id='{artifact.project_id}', expected '{project.id}'."
            )

        rubric = load_qa_rubric(self.settings)
        max_rev = self._effective_max_revisions(rubric)
        ws = self.project_service.project_workspace_dir(project.slug)
        url_structure = load_project_url_structure(ws, project.domain)

        created_jobs: list[OrchestratorJobRecord] = []
        skipped_duplicates: list[dict[str, Any]] = []
        tech_tickets_notified: list[dict[str, Any]] = []

        for ticket in artifact.tickets:
            if ticket.status != "OPEN":
                continue

            if ticket.suggested_action in ("FIX_TECH", "CANNIBALIZATION_REVIEW"):
                tech_tickets_notified.append(
                    {
                        "ticket_id": ticket.ticket_id,
                        "action": ticket.suggested_action,
                        "priority": ticket.priority,
                        "url": ticket.url,
                        "reason": ticket.reason,
                    }
                )
                continue

            source_map: dict[str, JobSourceType] = {
                "REFRESH": "M3_TICKET_REFRESH",
                "MERGE": "M3_TICKET_MERGE",
                "NEW_COMPETITOR_GAP": "M3_TICKET_NEW_GAP",
            }
            source_type = source_map.get(ticket.suggested_action)
            if source_type is None:
                continue

            metrics = ticket.supporting_metrics or {}
            if ticket.suggested_action == "NEW_COMPETITOR_GAP":
                topic_hint = (
                    str(metrics.get("inferred_topic") or "").strip()
                    or extract_url_slug(ticket.url).replace("-", " ").strip()
                    or ticket.ticket_id
                )
                article_slug = slugify(topic_hint)
                target_url = ""
                mapped_action = "NEW"
            else:
                target_url = ticket.url
                article_slug = extract_url_slug(ticket.url)
                if not article_slug or article_slug == "home":
                    article_slug = slugify(
                        str(metrics.get("query") or ticket.ticket_id)
                    )
                mapped_action = ticket.suggested_action

            dedup = self.guardrails.check_url_deduplication(
                project.id, target_url, slug=article_slug
            )
            if dedup.is_duplicate:
                skipped_duplicates.append(
                    {
                        "ticket_id": ticket.ticket_id,
                        "url": target_url,
                        "reason": dedup.reason,
                        "conflicting_job_id": dedup.conflicting_job_id,
                    }
                )
                continue

            job = self.store.create_job(
                project_id=project.id,
                source_type=source_type,
                node_id=f"ticket_{ticket.ticket_id}",
                target_url=target_url,
                slug=article_slug,
                max_revisions=max_rev,
                run_date=run_date,
                metadata={
                    "ticket_id": ticket.ticket_id,
                    "ticket_file": str(resolved_file.resolve()),
                    "ticket_priority": ticket.priority,
                    "ticket_reason": ticket.reason,
                    "action_tag": mapped_action,
                    "cannibal_urls": list(metrics.get("cannibal_urls") or []),
                },
            )
            created_jobs.append(job)

        if tech_tickets_notified:
            if notify_tech_issues:
                lines = "\n".join(
                    f"- [{t['priority']}][{t.get('action', 'FIX_TECH')}] {t['url']}: {t['reason']}"
                    for t in tech_tickets_notified[:10]
                )
                self._safe_send_alert(
                    project.id,
                    title=f"SEO Human Review Required ({project.slug}) — {len(tech_tickets_notified)} ticket(s)",
                    message=(
                        "Module 4 Orchestrator phát hiện ticket kỹ thuật / cần SEO review thủ công:\n"
                        + lines
                    ),
                    severity="warning",
                )
            self.project_service.record_audit_log(
                project_id=project.id,
                actor="orchestrator",
                action="orchestrator.tech_tickets_dispatched",
                target_type="ticket_file",
                target_id=resolved_file.name,
                details={
                    "count": len(tech_tickets_notified),
                    "ticket_ids": [t["ticket_id"] for t in tech_tickets_notified],
                },
            )

        return IngestResult(
            project_id=project.id,
            project_slug=project.slug,
            source=f"m3_tickets:{resolved_file.name}",
            created_jobs=created_jobs,
            skipped_duplicates=skipped_duplicates,
            tech_tickets_notified=tech_tickets_notified,
        )

    def ingest_from_m1_sprint(
        self,
        project_slug_or_id: str,
        sprint_week: int,
        *,
        run_date: date | None = None,
    ) -> IngestResult:
        """Read Module 1 `06_roadmap_and_links.json`, deduplicate & queue Sprint week nodes."""
        project = self.project_service.get_project(project_slug_or_id)
        roadmap_path = (
            self.project_service.project_workspace_dir(project.slug) / ARTIFACT_ROADMAP_JSON
        )
        roadmap = read_json_artifact(RoadmapArtifact, roadmap_path)
        if roadmap.project_id and roadmap.project_id != project.id:
            raise ValueError(
                f"Cross-project isolation violation: roadmap belongs to "
                f"project_id='{roadmap.project_id}', expected '{project.id}'."
            )

        nodes = [
            n
            for n in roadmap.nodes
            if n.sprint_week == sprint_week and n.action_tag != "KEEP"
        ]
        if not nodes:
            raise ValueError(
                f"No actionable nodes scheduled in sprint_week={sprint_week} for project '{project.slug}'."
            )

        rubric = load_qa_rubric(self.settings)
        max_rev = self._effective_max_revisions(rubric)

        created_jobs: list[OrchestratorJobRecord] = []
        skipped_duplicates: list[dict[str, Any]] = []

        for node in nodes:
            article_slug = _resolve_brief_slug(node)
            dedup = self.guardrails.check_url_deduplication(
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

            job = self.store.create_job(
                project_id=project.id,
                source_type="ROADMAP_NEW",
                node_id=node.node_id,
                target_url=node.target_url,
                slug=article_slug,
                max_revisions=max_rev,
                run_date=run_date,
                metadata={
                    "sprint_week": sprint_week,
                    "action_tag": node.action_tag,
                    "main_keyword": node.main_keyword,
                    "cannibal_urls": list(node.cannibal_urls),
                },
            )
            created_jobs.append(job)

        return IngestResult(
            project_id=project.id,
            project_slug=project.slug,
            source=f"m1_sprint:{sprint_week}",
            created_jobs=created_jobs,
            skipped_duplicates=skipped_duplicates,
            tech_tickets_notified=[],
        )

    # ==========================================================================
    # 2. CRASH-SAFE STATE MACHINE EXECUTION LOOP (`process_job` & Startup Recovery)
    # ==========================================================================
    def _run_stage7_for_job(self, job: OrchestratorJobRecord) -> OrchestratorJobRecord:
        ticket_file_str = job.metadata.get("ticket_file")
        ticket_id = job.metadata.get("ticket_id")

        if job.metadata.get("prepared_node"):
            saved = RoadmapNode.model_validate(job.metadata["prepared_node"])
            project = self.project_service.get_project(job.project_id)
            plan = plan_keyword_job(self.project_service.project_workspace_dir(project.slug), project.id, project.domain,
                main_keyword=saved.main_keyword, action_tag=saved.action_tag, target_url=saved.target_url,
                cannibal_urls=saved.cannibal_urls, cluster_id=saved.cluster_id,
                differentiation_reason=" ".join(saved.differentiation_notes))
            if plan.decision != "READY" or plan.node is None:
                raise ValueError("Cần duyệt lại chiến lược trước khi viết: " + " ".join(plan.messages))
            _sys_id, briefs = run_strategy_briefs(
                settings=self.settings, project_service=self.project_service,
                ai_router=self.ai_router, connector_factory=self.connector_factory,
                project_slug_or_id=job.project_id, prepared_nodes=[plan.node], reuse_existing=True,
            )
        elif ticket_file_str and ticket_id:
            _sys_id, briefs = run_strategy_briefs(
                settings=self.settings,
                project_service=self.project_service,
                ai_router=self.ai_router,
                connector_factory=self.connector_factory,
                project_slug_or_id=job.project_id,
                ticket_file=Path(str(ticket_file_str)),
                ticket_id=str(ticket_id),
                reuse_existing=True,
            )
        else:
            _sys_id, briefs = run_strategy_briefs(
                settings=self.settings,
                project_service=self.project_service,
                ai_router=self.ai_router,
                connector_factory=self.connector_factory,
                project_slug_or_id=job.project_id,
                node_id=job.node_id,
                reuse_existing=True,
            )

        if not briefs:
            raise RuntimeError(
                f"Module 1 Stage 7 produced no ContentBrief for job '{job.job_id}' (node_id='{job.node_id}')."
            )

        brief = briefs[0]
        return self.store.update_metadata(
            job.job_id,
            {
                "brief_node_id": brief.node_id,
                "brief_slug": brief.slug,
                "main_keyword": brief.main_keyword,
                "action_tag": brief.action_tag,
            },
            slug=brief.slug,
            target_url=brief.target_url or job.target_url,
        )

    def _run_qa_for_job(
        self,
        job: OrchestratorJobRecord,
        *,
        verify_live_http: bool = False,
        http_head_checker: Callable[[str], int] | None = None,
    ) -> QACheckResult:
        project = self.project_service.get_project(job.project_id)
        runtime = ContentRuntime(
            settings=self.settings,
            project=project,
            project_service=self.project_service,
            ai_router=self.ai_router,
            connector_factory=self.connector_factory,
            job_id=job.system_job_id,
        )
        source_ctx = runtime.load_source_context()
        brand_voice = runtime.load_brand_voice(source_ctx)
        brief = runtime.load_brief(job.slug)

        article_dir = runtime.article_dir(job.slug)
        payload = read_json_artifact(FinalArticlePayload, article_dir / ARTIFACT_FINAL_PAYLOAD)
        rubric = load_qa_rubric(self.settings)

        stage19 = run_stage19_qa_deterministic(
            job_id=job.job_id,
            payload=payload,
            brief=brief,
            brand_voice=brand_voice,
            rubric=rubric,
            project_domain=project.domain,
            workspace_dir=runtime.workspace_dir,
            verify_live_http=verify_live_http,
            http_head_checker=http_head_checker,
            content_only=bool(job.metadata.get("content_review_pending")) or not job.metadata.get("media_approved_at"),
            competitor_domains=source_ctx.competitor_domains,
        )

        # Code QA describes technical readiness only. It does not certify facts,
        # source content, medical accuracy or E-E-A-T and never calls an AI.
        stage19.deterministic_passed = not stage19.hard_errors
        passed = stage19.deterministic_passed and not stage19.placeholders_found and not stage19.core_answer_missing
        readiness = ("CMS_DRAFT_READY" if passed else
                     "NEEDS_DATA_COMPLETION" if stage19.placeholders_found or stage19.core_answer_missing else "BLOCKED")
        rules_path = runtime.workspace_dir / "knowledge_base" / "writing-rules.md"
        project_rules = rules_path.read_text(encoding="utf8") if rules_path.is_file() else ""
        report_path = runtime.workspace_dir / QA_REPORTS_SUBDIR / f"{job.job_id}_rev{job.revision_count}_qa.json"
        result = QACheckResult(
            job_id=job.job_id, project_id=project.id, project_slug=project.slug,
            slug=job.slug, revision_number=job.revision_count, review_method="code",
            review_phase="content" if job.metadata.get("content_review_pending") else "final",
            content_fingerprint=code_review_fingerprint(payload, brief, brand_voice, rubric,
                project.domain, source_ctx.competitor_domains, project_rules),
            deterministic_passed=stage19.deterministic_passed,
            release_readiness=readiness, pass_scope="CMS_DRAFT_READY" if passed else "NONE",
            core_answer_missing=stage19.core_answer_missing,
            placeholders_found=stage19.placeholders_found,
            production_artifacts_found=stage19.production_artifacts_found,
            hard_errors=stage19.hard_errors, soft_warnings=stage19.soft_warnings,
            verdict="PASS" if passed else "REVISE", overall_score=None, scores={},
            actionable_revision_notes=list(dict.fromkeys([
                *stage19.hard_errors,
                *(["Điền dữ liệu thật vào các vị trí còn thiếu."] if stage19.placeholders_found else []),
            ])),
            summary_for_human=(
                "Đạt kiểm tra kỹ thuật — chưa kiểm chứng chuyên sâu. Người duyệt cần đọc nội dung và kiểm tra nguồn."
                if passed else
                "Bản nháp đã lưu; cần người duyệt xử lý các lỗi kỹ thuật hoặc dữ liệu còn thiếu. Chưa kiểm chứng chuyên sâu."
            ),
            writer_provider=payload.writer_provider, writer_model=payload.writer_model,
            judge_independent=False, requires_same_provider_confirm=False,
            coverage_ratio=0, sections_evaluated_count=0,
            total_char_count=len(payload.markdown_content), evaluated_char_count=0,
            report_path=str(report_path),
        )
        write_json_artifact(result, report_path)
        self.project_service.record_audit_log(
            project_id=project.id, job_id=job.system_job_id, actor="orchestrator",
            action="qa.code_checked", target_type="job", target_id=job.job_id,
            details={"ai_calls": 0, "hard_errors": len(result.hard_errors), "verdict": result.verdict},
        )
        return result

    def recover_interrupted_jobs(self) -> list[dict[str, str]]:
        """Startup recovery sweep reconciling jobs interrupted by process crash/exit (`F08`)."""
        recovered: list[dict[str, str]] = []
        for job in self.store.list_interrupted_jobs():
            self.store.release_job_lease(job.job_id)
            receipts = self.store.get_step_receipts(job.job_id)

            if job.status in (S.APPROVED, S.PUSHING_CMS):
                cms_receipt = receipts.get("cms_push")
                if isinstance(cms_receipt, dict) and cms_receipt.get("cms_post_id"):
                    mode = str(cms_receipt.get("publish_mode") or "draft")
                    if mode == "draft":
                        # Ensure transition comes through PUSHING_CMS if crashed right at APPROVED
                        cur = job
                        if cur.status == S.APPROVED:
                            cur = self.store.transition_status(cur.job_id, S.PUSHING_CMS, actor="startup_recovery")
                        self.store.transition_status(
                            cur.job_id,
                            S.CMS_DRAFT_PUSHED,
                            actor="startup_recovery",
                            cms_post_id=int(cms_receipt["cms_post_id"]),
                            cms_edit_url=str(cms_receipt.get("cms_edit_url") or ""),
                            cms_status=str(cms_receipt.get("cms_status") or "draft"),
                        )
                        recovered.append({"job_id": job.job_id, "action": "reconciled_cms_draft_pushed"})
                        continue
                self.store.transition_status(
                    job.job_id,
                    S.FAILED_NEEDS_HUMAN,
                    actor="startup_recovery",
                    error_message=(
                        f"Tiến trình bị ngắt khi đang ở bước '{job.status.value}'. "
                        "Đã dừng an toàn để người vận hành kiểm tra tránh đẩy trùng CMS."
                    ),
                )
                recovered.append({"job_id": job.job_id, "action": "parked_needs_human"})
            else:
                self.store.transition_status(
                    job.job_id,
                    S.FAILED_NEEDS_HUMAN,
                    actor="startup_recovery",
                    error_message=(
                        f"Server khởi động lại khi job đang ở trạng thái '{job.status.value}'. "
                        "Bấm Retry để tiếp tục từ checkpoint gần nhất."
                    ),
                )
                recovered.append({"job_id": job.job_id, "action": "marked_retryable"})
        return recovered

    def process_job(
        self, job_id: str, *, project_slug_or_id: str | None = None,
        image_mode: Literal["placeholder", "generate"] | None = None,
        verify_live_http: bool = False,
        http_head_checker: Callable[[str], int] | None = None,
    ) -> tuple[OrchestratorJobRecord, QACheckResult | None]:
        expected_id = (
            self.project_service.get_project(project_slug_or_id).id
            if project_slug_or_id is not None else None
        )
        job = self.store.get_job(job_id, project_id=expected_id)
        # Include pre-fix child usage on resume; new requests are billed directly to the parent.
        with self.db.session() as session:
            legacy_ids = tuple(session.scalars(
                select(JobORM.id).where(
                    JobORM.project_id == job.project_id, JobORM.created_at >= job.created_at,
                    func.json_extract(JobORM.payload_json, "$.slug") == job.slug,
                )
            ))
        with self.ai_router.job_token_budget(
            job.project_id, job.system_job_id, legacy_job_ids=legacy_ids,
        ):
            return self._process_job(
                job_id, project_slug_or_id=project_slug_or_id, image_mode=image_mode,
                verify_live_http=verify_live_http, http_head_checker=http_head_checker,
            )

    def _process_job(
        self,
        job_id: str,
        *,
        project_slug_or_id: str | None = None,
        image_mode: Literal["placeholder", "generate"] | None = None,
        verify_live_http: bool = False,
        http_head_checker: Callable[[str], int] | None = None,
    ) -> tuple[OrchestratorJobRecord, QACheckResult | None]:
        """Drive a single job through the crash-safe State Machine with an exclusive SQLite lease (`F08`)."""
        expected_project_id: str | None = None
        if project_slug_or_id is not None:
            expected_project_id = self.project_service.get_project(project_slug_or_id).id

        job = self.store.get_job(job_id, project_id=expected_project_id)
        if job.status in (
            S.AWAITING_APPROVAL,
            S.AWAITING_MEDIA,
            S.MEDIA_APPROVED,
            S.APPROVED,
            S.PUSHING_CMS,
            S.CMS_DRAFT_PUSHED,
            S.DEPLOYED_MONITORING,
            S.REJECTED,
            S.FAILED_NEEDS_HUMAN,
        ):
            return job, None

        worker_id = f"pid{os.getpid()}_t{threading.get_ident()}_{uuid.uuid4().hex[:6]}"
        if not self.store.acquire_job_lease(job.job_id, worker_id, lease_seconds=900):
            raise DuplicateJobLeaseError(
                f"Job '{job.job_id}' đang được một worker khác xử lý; từ chối chạy trùng."
            )

        latest_qa: QACheckResult | None = None
        max_steps = 20

        try:
            job = self.store.get_job(job_id, project_id=expected_project_id)
            for _step in range(max_steps):
                if job.status in (
                    S.AWAITING_APPROVAL,
                    S.AWAITING_MEDIA,
                    S.MEDIA_APPROVED,
                    S.APPROVED,
                    S.PUSHING_CMS,
                    S.CMS_DRAFT_PUSHED,
                    S.DEPLOYED_MONITORING,
                    S.REJECTED,
                    S.FAILED_NEEDS_HUMAN,
                ):
                    return job, latest_qa

                if job.status in (S.BRIEFING, S.DRAFTING):
                    self.guardrails.check_daily_budget(
                        job.project_id,
                        job_id=job.job_id,
                        system_job_id=job.system_job_id,
                    )

                if job.status == S.QUEUED:
                    job = self.store.transition_status(
                        job.job_id, S.BRIEFING, clear_error=True
                    )
                    continue

                if job.status == S.BRIEFING:
                    job = self._run_stage7_for_job(job)
                    job = self.store.transition_status(job.job_id, S.BRIEF_READY)
                    continue

                if job.status in (S.BRIEF_READY, S.REVISION_REQUIRED):
                    job = self.store.transition_status(job.job_id, S.DRAFTING)
                    continue

                if job.status == S.DRAFTING:
                    from src.stages.editorial_research import extract_flagged_source_urls

                    excluded_source_urls = extract_flagged_source_urls(
                        qa_report_paths=list(job.metadata.get("qa_report_paths") or []),
                        revision_notes=job.revision_notes or None,
                    )
                    content_res = run_content_pipeline(
                        settings=self.settings,
                        project_service=self.project_service,
                        ai_router=self.ai_router,
                        connector_factory=self.connector_factory,
                        project_slug_or_id=job.project_id,
                        slug=job.slug,
                        push_cms=False,
                        # Separated image flow: NEVER generate images during drafting/QA;
                        # images are generated strictly after content is approved (`AWAITING_MEDIA`).
                        image_mode=(image_mode if image_mode is not None else "placeholder"),
                        revision_notes=job.revision_notes or None,
                        refresh_grounding=bool(job.metadata.get("refresh_grounding")),
                        excluded_source_urls=excluded_source_urls or None,
                    )
                    # Review the content before handing it to the operator. Images and
                    # internal links remain separate human-approved steps.
                    job = self.store.transition_status(
                        job.job_id,
                        S.QA_CHECKING,
                        revision_notes=[],
                        clear_error=True,
                        metadata_updates={
                            "article_dir": str(content_res.article_dir),
                            "final_payload_path": str(
                                content_res.article_dir / ARTIFACT_FINAL_PAYLOAD
                            ),
                            "last_content_job_id": content_res.job_id,
                            "refresh_grounding": False,
                            "placeholder_count": int(
                                content_res.pre_qa_report.placeholder_count
                            ),
                            "stop_reason": None,
                            "content_review_pending": True,
                            "last_revision_notes": list(job.revision_notes or [])[:5],
                        },
                    )
                    continue

                if job.status == S.QA_CHECKING:
                    qa_res = self._run_qa_for_job(
                        job,
                        verify_live_http=verify_live_http,
                        http_head_checker=http_head_checker,
                    )
                    latest_qa = qa_res
                    report_paths = list(job.metadata.get("qa_report_paths") or [])
                    if qa_res.report_path and qa_res.report_path not in report_paths:
                        report_paths.append(qa_res.report_path)

                    # Every saved draft goes to a human, including drafts with
                    # code-QA findings. Approval/CMS still enforce hard errors.
                    # Never convert QA findings into an automatic AI rewrite.
                    job = self.store.transition_status(
                        job.job_id, S.AWAITING_APPROVAL,
                        last_qa_score=None, clear_qa_score=True,
                        last_qa_verdict=qa_res.verdict, revision_notes=[], clear_error=True,
                        metadata_updates={
                            "qa_report_paths": report_paths,
                            "latest_qa_report_path": qa_res.report_path,
                            "placeholder_count": len(qa_res.placeholders_found),
                            "release_readiness": qa_res.release_readiness,
                            "pass_scope": qa_res.pass_scope,
                            "stop_reason": None, "review_method": "code",
                            "content_review_pending": False,
                            "content_review_completed_at": datetime.now(timezone.utc).isoformat(),
                            "judge_independent": False, "judge_independence_status": "UNKNOWN",
                            "requires_same_provider_confirm": False,
                        },
                    )
                    self._safe_send_approval_request(
                        job.project_id,
                        JobRecord(id=job.job_id, project_id=job.project_id,
                                  job_type=job.source_type, stage=job.status.value,
                                  status="awaiting_approval", qa_revisions=job.revision_count),
                        qa_summary=qa_res.summary_for_human,
                    )
                    return job, latest_qa

            raise RuntimeError(f"Job '{job_id}' exceeded maximum state machine steps ({max_steps}).")
        except BudgetExceededError as exc:
            self._safe_send_alert(
                job.project_id,
                title=f"Daily Budget Exceeded ({job.project_slug}) — Job {job.job_id} paused",
                message=str(exc),
                severity="critical",
            )
            raise
        except Exception as exc:
            from src.stages.editorial_research import SourceResearchIncomplete
            current = self.store.get_job(job.job_id)
            if can_transition(current.status, S.FAILED_NEEDS_HUMAN):
                self.store.transition_status(
                    current.job_id,
                    S.FAILED_NEEDS_HUMAN,
                    error_message=str(exc),
                    metadata_updates={
                        "resume_from_status": current.status.value,
                        **({"stop_reason": "source_research_incomplete", "pass_scope": "NONE",
                            "release_readiness": "NEEDS_DATA_COMPLETION"}
                           if isinstance(exc, SourceResearchIncomplete) else {"stop_reason": "processing_error"}),
                    },
                )
            self._safe_send_alert(
                job.project_id,
                title=f"Orchestrator Error — Job {job.job_id} ({job.project_slug})",
                message=f"Job chuyển sang FAILED_NEEDS_HUMAN do lỗi: {exc}",
                severity="critical",
            )
            raise
        finally:
            self.store.release_job_lease(job.job_id, worker_id)

    # ==========================================================================
    # 3. APPROVAL GATE (CONTENT -> MEDIA -> CMS), SAFE WP PUSH & M3 CHANGELOG
    # ==========================================================================
    @staticmethod
    def _is_media_asset_ready(asset: Any, article_dir: Path) -> bool:
        """Return True if a MediaAsset has a valid non-empty local file inside `article_dir` or a remote CMS URL."""
        resolved_dir = article_dir.resolve()
        has_local = False
        if asset.local_path:
            cand = Path(asset.local_path)
            if not cand.is_absolute():
                cand = (article_dir / cand).resolve()
            else:
                cand = cand.resolve()
            try:
                cand.relative_to(resolved_dir)
                has_local = cand.is_file() and cand.stat().st_size > 0
            except ValueError:
                has_local = False
        has_remote = bool(asset.cms_media_url)
        return has_local or has_remote

    @classmethod
    def _inspect_media_requirements(
        cls,
        payload: FinalArticlePayload,
        article_dir: Path,
        *,
        allow_missing_real_photos: bool = False,
    ) -> dict[str, Any]:
        """Evaluate minimum media policy: HERO (featured image) is required + at least 1 illustration image."""
        total = len(payload.media_assets)
        ready = 0
        hero_total = 0
        hero_ready = 0
        illustration_total = 0
        illustration_ready = 0
        missing_ai: list[str] = []
        missing_real: list[str] = []
        missing_hero: list[str] = []
        missing_illustrations: list[str] = []

        for asset in payload.media_assets:
            is_ready = cls._is_media_asset_ready(asset, article_dir)
            is_hero = asset.image_type == "HERO"
            if is_hero:
                hero_total += 1
            else:
                illustration_total += 1

            if is_ready:
                ready += 1
                if is_hero:
                    hero_ready += 1
                else:
                    illustration_ready += 1
            else:
                if asset.image_type == "REAL_PHOTO_PLACEHOLDER":
                    missing_real.append(asset.seo_filename)
                else:
                    missing_ai.append(asset.seo_filename)
                if is_hero:
                    missing_hero.append(asset.seo_filename)
                else:
                    missing_illustrations.append(asset.seo_filename)

        only_real_illustrations = illustration_total > 0 and all(
            a.image_type == "REAL_PHOTO_PLACEHOLDER"
            for a in payload.media_assets
            if a.image_type != "HERO"
        )
        hero_ok = hero_total == 0 or hero_ready >= 1
        illustration_ok = (
            illustration_total == 0
            or illustration_ready >= 1
            or (only_real_illustrations and allow_missing_real_photos)
        )
        can_approve = hero_ok and illustration_ok

        return {
            "ready_count": ready,
            "total_count": total,
            "hero_total": hero_total,
            "hero_ready": hero_ready,
            "hero_ok": hero_ok,
            "illustration_total": illustration_total,
            "illustration_ready": illustration_ready,
            "illustration_ok": illustration_ok,
            "only_real_illustrations": only_real_illustrations,
            "missing_ai": missing_ai,
            "missing_real": missing_real,
            "missing_hero": missing_hero,
            "missing_illustrations": missing_illustrations,
            "skipped_count": max(0, total - ready),
            "can_approve": can_approve,
        }

    @classmethod
    def _inspect_media_readiness(
        cls,
        payload: FinalArticlePayload,
        article_dir: Path,
    ) -> tuple[int, int, list[str], list[str]]:
        """Return `(ready_count, total_count, missing_ai_filenames, missing_real_filenames)`."""
        info = cls._inspect_media_requirements(payload, article_dir)
        return (
            int(info["ready_count"]),
            int(info["total_count"]),
            list(info["missing_ai"]),
            list(info["missing_real"]),
        )

    @classmethod
    def _sanitize_skipped_media_from_payload(
        cls,
        payload: FinalArticlePayload,
        article_dir: Path,
        *,
        project_domain: str = "",
        persist: bool = True,
    ) -> tuple[FinalArticlePayload, int]:
        """Strip every trace of skipped/uncreated images from Markdown & HTML while preserving ready images."""
        from src.stages.stage11_media_assets import _inject_media_into_markdown
        from src.stages.stage13_pre_qa_publish import convert_markdown_to_html
        from src.utils.article_exporter import _strip_missing_local_images_from_html

        ready_assets = []
        skipped_count = 0
        for asset in payload.media_assets:
            if cls._is_media_asset_ready(asset, article_dir):
                ready_assets.append(asset)
            else:
                skipped_count += 1
                # Clear stale local_path if file does not exist on disk
                if asset.local_path and not asset.cms_media_url:
                    asset.local_path = None
                    asset.file_sha256 = None

        effective_domain = (project_domain or payload.target_url or "").strip()
        cleaned_md = _inject_media_into_markdown(
            payload.markdown_content,
            ready_assets,
            include_placeholders=False,
        )
        cleaned_html = convert_markdown_to_html(
            cleaned_md,
            strip_media_placeholders=True,
            project_domain=effective_domain,
        )
        cleaned_html = _strip_missing_local_images_from_html(cleaned_html, article_dir)

        payload.markdown_content = cleaned_md
        payload.html_content = cleaned_html

        if persist and article_dir.is_dir():
            atomic_write_text(cleaned_md, article_dir / ARTIFACT_OPTIMIZED_ARTICLE)
            atomic_write_text(cleaned_html + "\n", article_dir / ARTIFACT_HTML_EXPORT)
            write_json_artifact(payload, article_dir / ARTIFACT_FINAL_PAYLOAD)

        return payload, skipped_count

    def _validate_media_ready(
        self,
        *,
        job: OrchestratorJobRecord,
        payload: FinalArticlePayload,
        article_dir: Path,
        allow_missing_real_photos: bool = False,
    ) -> tuple[int, int]:
        """Enforce minimum image policy: HERO (featured image) is required + at least 1 illustration image."""
        info = self._inspect_media_requirements(
            payload,
            article_dir,
            allow_missing_real_photos=allow_missing_real_photos,
        )
        if not info["hero_ok"]:
            hero_preview = ", ".join(info["missing_hero"][:2])
            raise PublishGuardrailError(
                f"Chưa tạo đủ ảnh bắt buộc cho bài '{job.slug}': thiếu ảnh đại diện "
                f"({hero_preview or 'HERO'}). Bắt buộc phải tạo hoặc tải lên ảnh đại diện trước khi duyệt ảnh / đẩy web."
            )
        if not info["illustration_ok"]:
            illus_preview = ", ".join(info["missing_illustrations"][:3])
            raise PublishGuardrailError(
                f"Chưa tạo đủ ảnh bắt buộc cho bài '{job.slug}': cần tối thiểu 1 ảnh minh họa "
                f"(hiện có 0/{info['illustration_total']} ảnh minh họa; chưa tạo: {illus_preview}). "
                "Vui lòng tạo hoặc tải lên ít nhất 1 ảnh minh họa trước khi duyệt ảnh / đẩy web."
            )
        return int(info["ready_count"]), int(info["total_count"])

    def _enforce_pre_cms_content_invariants(
        self,
        *,
        job: OrchestratorJobRecord,
        publish_mode: Literal["draft", "publish"],
        confirm_same_provider_qa: bool,
        require_media_ready: bool = True,
        allow_missing_real_photos: bool = False,
    ) -> FinalArticlePayload:
        """Re-check technical content and optional media requirements before approval/CMS."""
        project = self.project_service.get_project(job.project_id)
        runtime = ContentRuntime(
            settings=self.settings,
            project=project,
            project_service=self.project_service,
            ai_router=self.ai_router,
            connector_factory=self.connector_factory,
            job_id=job.system_job_id,
        )
        article_dir = runtime.article_dir(job.slug)
        payload = read_json_artifact(
            FinalArticlePayload, article_dir / ARTIFACT_FINAL_PAYLOAD
        )
        if payload.project_id != project.id:
            raise ValueError(
                f"Cross-project isolation violation: payload belongs to '{payload.project_id}', "
                f"expected '{project.id}'."
            )

        # Preserve any `cms_post_id` previously bound on the job row
        if payload.cms_post_id is None and job.cms_post_id is not None:
            payload.cms_post_id = job.cms_post_id

        all_ph, meta_ph, prod_leaks = scan_payload_placeholders_and_leaks(payload)
        if prod_leaks:
            raise PublishGuardrailError(
                f"Chặn duyệt/đẩy bài: HTML/Schema của bài '{job.slug}' còn sót ghi chú sản xuất nội bộ ({', '.join(prod_leaks)})."
            )
        if meta_ph:
            raise PublishGuardrailError(
                f"Chặn duyệt/đẩy bài: SEO Title/Meta/Schema còn chứa placeholder chưa điền ({'; '.join(meta_ph[:3])})."
            )
        # User Policy #3: Block ALL approvals/WordPress pushes until all `[CẦN BỔ SUNG]` are filled on Dashboard
        if all_ph:
            preview = "; ".join(all_ph[:4])
            raise PublishGuardrailError(
                f"Chặn duyệt/đẩy bài ({publish_mode}): Bài '{job.slug}' còn {len(all_ph)} vị trí [CẦN BỔ SUNG] "
                f"chưa điền dữ liệu thật ({preview}). Hãy bổ sung dữ liệu ngay trên Dashboard trước khi tiếp tục."
            )

        # Re-run deterministic Stage 19 checks if brief exists
        brief_file = runtime.briefs_dir / f"{job.slug}_brief.json"
        if brief_file.is_file():
            source_ctx = runtime.load_source_context()
            brand_voice = runtime.load_brand_voice(source_ctx)
            brief = runtime.load_brief(job.slug)
            rubric = load_qa_rubric(self.settings)
            s19 = run_stage19_qa_deterministic(
                job_id=job.job_id,
                payload=payload,
                brief=brief,
                brand_voice=brand_voice,
                rubric=rubric,
                project_domain=project.domain,
                workspace_dir=runtime.workspace_dir,
                verify_live_http=False,
                content_only=not require_media_ready,
                competitor_domains=source_ctx.competitor_domains,
            )
            if not s19.deterministic_passed:
                raise PublishGuardrailError(
                    f"Chặn duyệt/đẩy bài: Bài viết vi phạm điều kiện kỹ thuật Chặng 19: {'; '.join(s19.hard_errors[:3])}"
                )

        # Human approval follows code QA; legacy AI scores/independence do not gate it.

        if require_media_ready:
            self._validate_media_ready(
                job=job,
                payload=payload,
                article_dir=article_dir,
                allow_missing_real_photos=allow_missing_real_photos,
            )

        return payload

    def _push_payload_to_cms(
        self,
        *,
        job: OrchestratorJobRecord,
        payload: FinalArticlePayload,
        publish_mode: Literal["draft", "publish"],
    ) -> tuple[FinalArticlePayload, dict[str, Any]]:
        project = self.project_service.get_project(job.project_id)
        runtime = ContentRuntime(
            settings=self.settings,
            project=project,
            project_service=self.project_service,
            ai_router=self.ai_router,
            connector_factory=self.connector_factory,
            job_id=job.system_job_id,
        )
        article_dir = runtime.article_dir(job.slug)
        payload_path = article_dir / ARTIFACT_FINAL_PAYLOAD

        # Check idempotent receipt before repeating remote WordPress call (`F08`)
        receipts = self.store.get_step_receipts(job.job_id)
        prev_cms = receipts.get("cms_push")
        if (
            isinstance(prev_cms, dict)
            and prev_cms.get("cms_post_id")
            and prev_cms.get("publish_mode") == publish_mode
            and prev_cms.get("revision_count") == job.revision_count
        ):
            payload.cms_post_id = int(prev_cms["cms_post_id"])
            payload.cms_edit_url = str(prev_cms.get("cms_edit_url") or "")
            payload.cms_status = str(prev_cms.get("cms_status") or publish_mode)
            write_json_artifact(payload, payload_path)
            return payload, dict(prev_cms.get("post_res") or {"id": payload.cms_post_id, "status": payload.cms_status})

        # Strip any leftover traces of skipped/uncreated images before uploading to WordPress
        payload, _skipped_cms = self._sanitize_skipped_media_from_payload(
            payload,
            article_dir,
            project_domain=project.domain or payload.target_url or "",
            persist=True,
        )

        wp_conn: Any = self.connector_factory.create(
            "wordpress", project_slug_or_id=project.id
        )
        assert isinstance(wp_conn, WordPressConnector)
        adapter = WordPressCMSAdapter(wp_conn)

        updated_payload, post_res = adapter.push_article(
            payload,
            article_dir=article_dir,
            publish_mode=publish_mode,
            canonical_url=payload.target_url or None,
        )

        # Immediately persist receipt in SQLite BEFORE local artifact writes / changelog handoff (`F06`, `F08`)
        self.store.record_step_receipt(
            job.job_id,
            "cms_push",
            {
                "cms_post_id": updated_payload.cms_post_id,
                "cms_edit_url": updated_payload.cms_edit_url,
                "cms_status": updated_payload.cms_status,
                "publish_mode": publish_mode,
                "revision_count": job.revision_count,
                "post_res": post_res,
            },
            cms_post_id=updated_payload.cms_post_id,
            cms_edit_url=updated_payload.cms_edit_url,
            cms_status=updated_payload.cms_status,
        )

        write_json_artifact(updated_payload, payload_path)
        manifest_path = article_dir / ARTIFACT_MEDIA_MANIFEST
        if manifest_path.is_file():
            try:
                manifest = read_json_artifact(MediaManifest, manifest_path)
                manifest.assets = list(updated_payload.media_assets)
                write_json_artifact(manifest, manifest_path)
            except Exception:
                pass
        return updated_payload, post_res

    def _record_verified_deployment_changelog(
        self,
        *,
        job: OrchestratorJobRecord,
        deployed_url: str,
        action_tag: str,
        cms_post_id: int | None,
        actor: str,
        channel: str,
        deployed_date: date | None = None,
    ) -> str:
        """Idempotently create a single Stage 16 `ChangeLogEntry` ONLY for verified live deployments (`F07`)."""
        receipts = self.store.get_step_receipts(job.job_id)
        if receipts.get("changelog_entry_id"):
            return str(receipts["changelog_entry_id"])

        project = self.project_service.get_project(job.project_id)
        mon_runtime = MonitoringRuntime(
            settings=self.settings,
            project=project,
            project_service=self.project_service,
            ai_router=self.ai_router,
            connector_factory=self.connector_factory,
            job_id=job.system_job_id,
        )
        action_map: dict[str, ChangeActionType] = {
            "M3_TICKET_REFRESH": "REFRESH",
            "M3_TICKET_MERGE": "MERGE",
        }
        change_action: ChangeActionType = action_map.get(
            job.source_type,
            action_tag if action_tag in ("NEW", "REFRESH", "MERGE") else "NEW",  # type: ignore[arg-type]
        )
        entry = record_change_log_entry(
            mon_runtime,
            url=deployed_url,
            action_type=change_action,
            deployed_date=deployed_date,
            notes=(
                f"Orchestrator job {job.job_id} live-published via {channel} by {actor} "
                f"(cms_status=publish, post_id={cms_post_id})"
            ),
        )
        self.store.record_step_receipt(
            job.job_id, "changelog_entry_id", entry.entry_id
        )
        return entry.entry_id

    def approve_content(
        self,
        job_id: str,
        *,
        project_slug_or_id: str | None = None,
        confirm_same_provider_qa: bool = False,
        actor: str = "human_cli",
        channel: ApprovalChannel = "cli",
        notes: str = "",
    ) -> ApprovalActionResult:
        """Step 1 Gate: Approve article text content (`AWAITING_APPROVAL` -> `AWAITING_MEDIA`) to unlock image generation."""
        expected_project_id: str | None = None
        if project_slug_or_id is not None:
            expected_project_id = self.project_service.get_project(project_slug_or_id).id

        job = self.store.get_job(job_id, project_id=expected_project_id)
        if job.status != S.AWAITING_APPROVAL:
            raise InvalidStateTransitionError(
                f"Job '{job.job_id}' không thể duyệt nội dung từ trạng thái '{job.status.value}' "
                f"(phải ở trạng thái '{S.AWAITING_APPROVAL.value}')."
            )

        # Enforce all text/placeholder/Stage19/Dual-AI gates BEFORE unlocking image generation
        self._enforce_pre_cms_content_invariants(
            job=job,
            publish_mode="draft",
            confirm_same_provider_qa=confirm_same_provider_qa,
            require_media_ready=False,
        )

        worker_id = f"approve_content_{os.getpid()}_{uuid.uuid4().hex[:6]}"
        if not self.store.acquire_job_lease(job.job_id, worker_id, lease_seconds=120):
            raise DuplicateJobLeaseError(
                f"Job '{job.job_id}' đang được thao tác bởi tiến trình khác."
            )

        try:
            approval = self.store.record_approval(
                project_id=job.project_id,
                job_id=job.job_id,
                decision="APPROVE_CONTENT",
                channel=channel,
                actor=actor,
                publish_mode="draft",
                notes=notes or "Duyệt nội dung OK — mở khóa luồng tạo ảnh",
                system_job_id=job.system_job_id,
            )
            now_iso = datetime.now(timezone.utc).isoformat()
            job = self.store.transition_status(
                job.job_id,
                S.AWAITING_MEDIA,
                actor=actor,
                clear_error=True,
                metadata_updates={
                    "content_approved_at": now_iso,
                    "content_approved_by": actor,
                    "content_approval_id": approval.id,
                    "same_provider_qa_confirmed": bool(
                        confirm_same_provider_qa or job.metadata.get("same_provider_qa_confirmed")
                    ),
                },
            )
            return ApprovalActionResult(job=job, approval=approval)
        finally:
            self.store.release_job_lease(job.job_id, worker_id)

    def reopen_content_review(
        self,
        job_id: str,
        *,
        project_slug_or_id: str | None = None,
        actor: str = "human_cli",
        notes: str = "",
    ) -> OrchestratorJobRecord:
        """Move job back from `AWAITING_MEDIA` / `MEDIA_APPROVED` to `AWAITING_APPROVAL` for further content edits."""
        expected_project_id: str | None = None
        if project_slug_or_id is not None:
            expected_project_id = self.project_service.get_project(project_slug_or_id).id

        job = self.store.get_job(job_id, project_id=expected_project_id)
        if job.status not in (S.AWAITING_MEDIA, S.MEDIA_APPROVED):
            raise InvalidStateTransitionError(
                f"Job '{job.job_id}' không thể quay lại duyệt nội dung từ trạng thái '{job.status.value}'."
            )

        # Optional post-media grading helper (does NOT block publishing or force revisions)
        return self.store.transition_status(
            job.job_id,
            S.AWAITING_APPROVAL,
            actor=actor,
            clear_error=True,
            metadata_updates={
                "reopened_content_at": datetime.now(timezone.utc).isoformat(),
                "reopened_content_reason": notes.strip(),
            },
            audit_detail={"reason": notes.strip() or "Quay lại chỉnh sửa nội dung"},
        )

    def run_optional_qa(
        self,
        job_id: str,
        *,
        project_slug_or_id: str | None = None,
        verify_live_http: bool = False,
        http_head_checker: Callable[[str], int] | None = None,
    ) -> tuple[OrchestratorJobRecord, QACheckResult]:
        """Re-run code QA on demand without generating text or grading with AI."""
        expected_project_id: str | None = None
        if project_slug_or_id is not None:
            expected_project_id = self.project_service.get_project(project_slug_or_id).id

        job = self.store.get_job(job_id, project_id=expected_project_id)
        allowed_statuses = {
            S.MEDIA_APPROVED,
            S.AWAITING_MEDIA,
            S.AWAITING_APPROVAL,
            S.CMS_DRAFT_PUSHED,
            S.FAILED_NEEDS_HUMAN,
        }
        if job.status not in allowed_statuses:
            raise InvalidStateTransitionError(
                f"Job '{job.job_id}' không thể chấm bài ở trạng thái '{job.status.value}'."
            )

        worker_id = f"optional_qa_{os.getpid()}_{uuid.uuid4().hex[:6]}"
        if not self.store.acquire_job_lease(job.job_id, worker_id, lease_seconds=900):
            raise DuplicateJobLeaseError(
                f"Job '{job.job_id}' đang được xử lý bởi tiến trình khác."
            )

        previous_status = job.status
        try:
            with self.ai_router.job_token_budget(job.project_id, job.system_job_id):
                qa_res = self._run_qa_for_job(
                    job,
                    verify_live_http=verify_live_http,
                    http_head_checker=http_head_checker,
                )

            report_paths = list(job.metadata.get("qa_report_paths") or [])
            if qa_res.report_path and qa_res.report_path not in report_paths:
                report_paths.append(qa_res.report_path)

            # Update metadata & scores while keeping the job in its current stage (e.g. MEDIA_APPROVED)
            updated_job = self.store.update_metadata(
                job.job_id,
                {
                    "qa_report_paths": report_paths,
                    "latest_qa_report_path": qa_res.report_path,
                    "placeholder_count": len(qa_res.placeholders_found),
                    "release_readiness": qa_res.release_readiness,
                    "pass_scope": qa_res.pass_scope,
                    "judge_independent": qa_res.judge_independent,
                    "judge_independence_status": qa_res.judge_independence_status,
                    "requires_same_provider_confirm": qa_res.requires_same_provider_confirm,
                    "optional_qa_ran_at": datetime.now(timezone.utc).isoformat(),
                    "optional_qa_from_status": previous_status.value,
                },
            )
            # Also persist last_qa_score and last_qa_verdict on the job record row
            from src.core.db_models import OrchestratorJobORM
            with self.db.session() as sess:
                orm = sess.get(OrchestratorJobORM, job.job_id)
                if orm is not None:
                    orm.last_qa_score = qa_res.overall_score
                    orm.last_qa_verdict = qa_res.verdict
            updated_job = self.store.get_job(job.job_id, project_id=job.project_id)
            return updated_job, qa_res
        finally:
            self.store.release_job_lease(job.job_id, worker_id)

    def approve_media(
        self,
        job_id: str,
        *,
        project_slug_or_id: str | None = None,
        allow_missing_real_photos: bool = False,
        actor: str = "human_cli",
        channel: ApprovalChannel = "cli",
        notes: str = "",
    ) -> ApprovalActionResult:
        """Step 2 Gate: Approve generated/uploaded article images (`AWAITING_MEDIA` -> `MEDIA_APPROVED`) to unlock CMS push."""
        expected_project_id: str | None = None
        if project_slug_or_id is not None:
            expected_project_id = self.project_service.get_project(project_slug_or_id).id

        job = self.store.get_job(job_id, project_id=expected_project_id)
        if job.status != S.AWAITING_MEDIA:
            raise InvalidStateTransitionError(
                f"Job '{job.job_id}' không thể duyệt ảnh từ trạng thái '{job.status.value}' "
                f"(phải duyệt nội dung xong và ở trạng thái '{S.AWAITING_MEDIA.value}')."
            )

        verified_payload = self._enforce_pre_cms_content_invariants(
            job=job,
            publish_mode="draft",
            confirm_same_provider_qa=bool(job.metadata.get("same_provider_qa_confirmed")),
            require_media_ready=True,
            allow_missing_real_photos=allow_missing_real_photos,
        )

        project = self.project_service.get_project(job.project_id)
        article_dir = (
            Path(str(job.metadata["article_dir"]))
            if job.metadata.get("article_dir")
            else self.project_service.project_workspace_dir(project.slug) / "08_articles" / job.slug
        )
        media_info = self._inspect_media_requirements(
            verified_payload,
            article_dir,
            allow_missing_real_photos=allow_missing_real_photos,
        )
        ready_count = int(media_info["ready_count"])
        total_count = int(media_info["total_count"])
        missing_ai_count = len(media_info["missing_ai"])

        worker_id = f"approve_media_{os.getpid()}_{uuid.uuid4().hex[:6]}"
        if not self.store.acquire_job_lease(job.job_id, worker_id, lease_seconds=120):
            raise DuplicateJobLeaseError(
                f"Job '{job.job_id}' đang được thao tác bởi tiến trình khác."
            )

        try:
            # Ensure skipped/uncreated images leave ZERO trace in Markdown, HTML, exports, and CMS payload
            verified_payload, skipped_count = self._sanitize_skipped_media_from_payload(
                verified_payload,
                article_dir,
                project_domain=project.domain or verified_payload.target_url or "",
                persist=True,
            )

            default_note = (
                f"Duyệt ảnh OK ({ready_count}/{total_count} ảnh sẵn sàng; đã bỏ qua sạch {skipped_count} ảnh chưa tạo)"
                if skipped_count > 0
                else f"Duyệt ảnh OK ({ready_count}/{total_count} ảnh sẵn sàng)"
            )
            approval = self.store.record_approval(
                project_id=job.project_id,
                job_id=job.job_id,
                decision="APPROVE_MEDIA",
                channel=channel,
                actor=actor,
                publish_mode="draft",
                notes=notes or default_note,
                system_job_id=job.system_job_id,
            )
            now_iso = datetime.now(timezone.utc).isoformat()
            job = self.store.transition_status(
                job.job_id,
                S.MEDIA_APPROVED,
                actor=actor,
                clear_error=True,
                metadata_updates={
                    "media_approved_at": now_iso,
                    "media_approved_by": actor,
                    "media_approval_id": approval.id,
                    "media_ready_count": ready_count,
                    "media_total_count": total_count,
                    "media_missing_ai_count": missing_ai_count,
                    "media_hero_ready": bool(media_info["hero_ok"]),
                    "media_min_ready": bool(media_info["can_approve"]),
                    "media_skipped_count": skipped_count,
                    "allow_missing_real_photos": allow_missing_real_photos,
                },
            )
            return ApprovalActionResult(job=job, approval=approval)
        finally:
            self.store.release_job_lease(job.job_id, worker_id)

    def approve_job(
        self,
        job_id: str,
        *,
        project_slug_or_id: str | None = None,
        mode: str | None = None,
        confirm_live_publish: bool = False,
        confirm_same_provider_qa: bool = False,
        verify_public_readback: bool = False,
        actor: str = "human_cli",
        channel: ApprovalChannel = "cli",
        notes: str = "",
        deployed_date: date | None = None,
    ) -> ApprovalActionResult:
        """Step 3 Gate: Push a `MEDIA_APPROVED` (or `CMS_DRAFT_PUSHED` -> live) job safely to WordPress (`F01`, `F04`, `F06`, `F07`)."""
        expected_project_id: str | None = None
        if project_slug_or_id is not None:
            expected_project_id = self.project_service.get_project(project_slug_or_id).id

        job = self.store.get_job(job_id, project_id=expected_project_id)
        if job.status == S.AWAITING_APPROVAL:
            raise InvalidStateTransitionError(
                f"Chặn đẩy WordPress cho job '{job.job_id}': Bài chưa duyệt nội dung và chưa tạo/duyệt ảnh. "
                "Vui lòng thực hiện lần lượt: 1) Duyệt nội dung OK -> 2) Tạo & duyệt ảnh OK -> 3) Đẩy lên web."
            )
        if job.status == S.AWAITING_MEDIA:
            raise InvalidStateTransitionError(
                f"Chặn đẩy WordPress cho job '{job.job_id}': Bài đang chờ tạo & duyệt ảnh (`AWAITING_MEDIA`). "
                "Vui lòng tạo ảnh và xác nhận ảnh OK trước khi đẩy lên web."
            )
        if job.status not in (S.MEDIA_APPROVED, S.CMS_DRAFT_PUSHED):
            raise InvalidStateTransitionError(
                f"Job '{job.job_id}' cannot be pushed to CMS from status '{job.status.value}' "
                f"(must be '{S.MEDIA_APPROVED.value}' or '{S.CMS_DRAFT_PUSHED.value}')."
            )

        validated_mode = self.guardrails.validate_publish_mode(
            project_id=job.project_id,
            requested_mode=mode,
            explicit_human_confirm=confirm_live_publish,
            job_id=job.job_id,
            system_job_id=job.system_job_id,
        )

        # Re-verify all hard content, Dual-AI & media gates BEFORE transitioning or mutating WordPress
        verified_payload = self._enforce_pre_cms_content_invariants(
            job=job,
            publish_mode=validated_mode,
            confirm_same_provider_qa=confirm_same_provider_qa,
            require_media_ready=True,
            allow_missing_real_photos=bool(job.metadata.get("allow_missing_real_photos")),
        )

        worker_id = f"approve_{os.getpid()}_{uuid.uuid4().hex[:6]}"
        if not self.store.acquire_job_lease(job.job_id, worker_id, lease_seconds=300):
            raise DuplicateJobLeaseError(
                f"Job '{job.job_id}' đang được thao tác duyệt/đẩy CMS bởi tiến trình khác."
            )

        try:
            approval = self.store.record_approval(
                project_id=job.project_id,
                job_id=job.job_id,
                decision="APPROVE",
                channel=channel,
                actor=actor,
                publish_mode=validated_mode,
                notes=notes,
                system_job_id=job.system_job_id,
            )

            job = self.store.transition_status(job.job_id, S.APPROVED, actor=actor)
            job = self.store.transition_status(job.job_id, S.PUSHING_CMS, actor="orchestrator")

            updated_payload, post_res = self._push_payload_to_cms(
                job=job,
                payload=verified_payload,
                publish_mode=validated_mode,
            )
            deployed_url = (
                str(post_res.get("link") or "")
                or updated_payload.target_url
                or job.target_url
            )

            # F07: Creating a WordPress DRAFT MUST NOT start the 14/30/60-day SEO monitoring clock!
            if validated_mode == FORCED_DRAFT_STATUS:
                job = self.store.transition_status(
                    job.job_id,
                    S.CMS_DRAFT_PUSHED,
                    actor="orchestrator",
                    cms_post_id=updated_payload.cms_post_id,
                    cms_edit_url=updated_payload.cms_edit_url,
                    cms_status=updated_payload.cms_status,
                    metadata_updates={
                        "cms_draft_url": deployed_url,
                        "approval_id": approval.id,
                    },
                )
                return ApprovalActionResult(
                    job=job,
                    approval=approval,
                    changelog_entry_id=None,
                    cms_post_id=updated_payload.cms_post_id,
                    cms_edit_url=updated_payload.cms_edit_url,
                    cms_status=updated_payload.cms_status,
                )

            # Live publish path (`validated_mode == "publish"`): optional public HTTP read-back + M3 ChangeLog
            readback_meta: dict[str, Any] = {}
            if verify_public_readback and deployed_url:
                wp_conn: Any = self.connector_factory.create(
                    "wordpress", project_slug_or_id=job.project_id
                )
                assert isinstance(wp_conn, WordPressConnector)
                readback_meta = wp_conn.verify_public_post(
                    deployed_url,
                    expected_title=updated_payload.metadata.seo_title,
                    require_json_ld=bool(updated_payload.schema_bundle.json_ld_schemas),
                )
                if not readback_meta.get("verified", False):
                    raise PublishGuardrailError(
                        f"Public read-back verification failed for '{deployed_url}': "
                        f"HTTP={readback_meta.get('status_code')}, noindex={readback_meta.get('is_noindex')}, "
                        f"json_ld_errors={readback_meta.get('json_ld_errors')}."
                    )

            changelog_id = self._record_verified_deployment_changelog(
                job=job,
                deployed_url=updated_payload.target_url or deployed_url,
                action_tag=updated_payload.action_tag,
                cms_post_id=updated_payload.cms_post_id,
                actor=actor,
                channel=channel,
                deployed_date=deployed_date,
            )

            job = self.store.transition_status(
                job.job_id,
                S.DEPLOYED_MONITORING,
                actor="orchestrator",
                cms_post_id=updated_payload.cms_post_id,
                cms_edit_url=updated_payload.cms_edit_url,
                cms_status=updated_payload.cms_status,
                metadata_updates={
                    "changelog_entry_id": changelog_id,
                    "deployed_url": updated_payload.target_url or deployed_url,
                    "approval_id": approval.id,
                    "public_readback": readback_meta,
                },
            )
            return ApprovalActionResult(
                job=job,
                approval=approval,
                changelog_entry_id=changelog_id,
                cms_post_id=updated_payload.cms_post_id,
                cms_edit_url=updated_payload.cms_edit_url,
                cms_status=updated_payload.cms_status,
            )
        except Exception as exc:
            current = self.store.get_job(job.job_id)
            if current.status in (S.APPROVED, S.PUSHING_CMS):
                self.store.transition_status(
                    job.job_id,
                    S.FAILED_NEEDS_HUMAN,
                    error_message=f"CMS push / ChangeLog handoff failed: {exc}",
                )
            raise
        finally:
            self.store.release_job_lease(job.job_id, worker_id)

    def confirm_live_publication(
        self,
        job_id: str,
        *,
        project_slug_or_id: str | None = None,
        actor: str = "human_cli",
        channel: ApprovalChannel = "cli",
        deployed_date: date | None = None,
        verify_http: bool = True,
    ) -> OrchestratorJobRecord:
        """Verify that a `CMS_DRAFT_PUSHED` post is now live (`publish`) and start 14/30/60D SEO tracking (`F07`)."""
        expected_project_id: str | None = None
        if project_slug_or_id is not None:
            expected_project_id = self.project_service.get_project(project_slug_or_id).id

        job = self.store.get_job(job_id, project_id=expected_project_id)
        if job.status != S.CMS_DRAFT_PUSHED:
            raise InvalidStateTransitionError(
                f"Job '{job.job_id}' must be in '{S.CMS_DRAFT_PUSHED.value}' to confirm live publication "
                f"(current: '{job.status.value}')."
            )

        wp_conn: Any = self.connector_factory.create(
            "wordpress", project_slug_or_id=job.project_id
        )
        assert isinstance(wp_conn, WordPressConnector)

        public_url = job.target_url
        if job.cms_post_id is not None:
            remote = wp_conn.get_post(job.cms_post_id)
            if remote is None or str(remote.get("status") or "").lower() != "publish":
                actual_st = remote.get("status") if remote else "not_found"
                raise PublishGuardrailError(
                    f"Bài WordPress #{job.cms_post_id} hiện chưa ở trạng thái 'publish' (status='{actual_st}'). "
                    "Chưa thể kích hoạt đồng hồ theo dõi SEO."
                )
            if remote.get("link"):
                public_url = str(remote["link"])

        readback: dict[str, Any] = {}
        if verify_http and public_url:
            readback = wp_conn.verify_public_post(public_url)
            if not readback.get("verified", False):
                raise PublishGuardrailError(
                    f"Kiểm tra URL công khai '{public_url}' chưa đạt: "
                    f"HTTP={readback.get('status_code')}, noindex={readback.get('is_noindex')}."
                )

        action_tag = str(job.metadata.get("action_tag") or "NEW")
        changelog_id = self._record_verified_deployment_changelog(
            job=job,
            deployed_url=public_url,
            action_tag=action_tag,
            cms_post_id=job.cms_post_id,
            actor=actor,
            channel=channel,
            deployed_date=deployed_date,
        )

        return self.store.transition_status(
            job.job_id,
            S.DEPLOYED_MONITORING,
            actor=actor,
            cms_status="publish",
            metadata_updates={
                "changelog_entry_id": changelog_id,
                "deployed_url": public_url,
                "public_readback": readback,
            },
        )

    def request_revision(
        self,
        job_id: str,
        *,
        notes: list[str],
        project_slug_or_id: str | None = None,
        actor: str = "human_cli",
        channel: ApprovalChannel = "cli",
        rerun: bool = False,
    ) -> tuple[ApprovalActionResult, QACheckResult | None]:
        """Send an `AWAITING_APPROVAL` (or failed/draft) job back to `REVISION_REQUIRED` with human notes."""
        expected_project_id: str | None = None
        if project_slug_or_id is not None:
            expected_project_id = self.project_service.get_project(project_slug_or_id).id

        job = self.store.get_job(job_id, project_id=expected_project_id)
        cleaned_notes = [n.strip() for n in notes if n and n.strip()]
        if not cleaned_notes:
            raise ValueError("Revision notes must not be empty.")

        approval = self.store.record_approval(
            project_id=job.project_id,
            job_id=job.job_id,
            decision="REVISE",
            channel=channel,
            actor=actor,
            publish_mode="draft",
            notes="; ".join(cleaned_notes),
            system_job_id=job.system_job_id,
        )
        job = self.store.transition_status(
            job.job_id,
            S.REVISION_REQUIRED,
            actor=actor,
            revision_count=job.revision_count + 1,
            revision_notes=cleaned_notes,
            clear_error=True,
            metadata_updates={"stop_reason": None},
        )

        qa_res: QACheckResult | None = None
        if rerun:
            job, qa_res = self.process_job(job.job_id, project_slug_or_id=job.project_id)

        return ApprovalActionResult(job=job, approval=approval), qa_res

    def reject_job(
        self,
        job_id: str,
        *,
        reason: str = "",
        project_slug_or_id: str | None = None,
        actor: str = "human_cli",
        channel: ApprovalChannel = "cli",
    ) -> ApprovalActionResult:
        """Reject and cancel an Orchestrator job."""
        expected_project_id: str | None = None
        if project_slug_or_id is not None:
            expected_project_id = self.project_service.get_project(project_slug_or_id).id

        job = self.store.get_job(job_id, project_id=expected_project_id)
        approval = self.store.record_approval(
            project_id=job.project_id,
            job_id=job.job_id,
            decision="REJECT",
            channel=channel,
            actor=actor,
            publish_mode="draft",
            notes=reason.strip(),
            system_job_id=job.system_job_id,
        )
        job = self.store.transition_status(
            job.job_id,
            S.REJECTED,
            actor=actor,
            error_message=reason.strip() or "Rejected by human reviewer",
        )
        return ApprovalActionResult(job=job, approval=approval)

    # ==========================================================================
    # 4. READ HELPERS (QA REPORTS & STATUS)
    # ==========================================================================
    def load_latest_qa_report(self, job: OrchestratorJobRecord) -> QACheckResult | None:
        """Load the most recent persisted `QACheckResult` JSON for a job."""
        def load_current(path: Path) -> QACheckResult:
            report = normalize_qa_report(read_json_artifact(QACheckResult, path))
            if report.project_id != job.project_id or report.job_id != job.job_id:
                raise ValueError("QA report does not belong to this project/job.")
            report.stale = True
            if report.content_fingerprint:
                try:
                    project = self.project_service.get_project(job.project_id)
                    runtime = ContentRuntime(settings=self.settings, project=project,
                        project_service=self.project_service, ai_router=self.ai_router,
                        connector_factory=self.connector_factory, job_id=job.system_job_id)
                    article_dir = runtime.article_dir(job.slug)
                    payload = read_json_artifact(FinalArticlePayload, article_dir / ARTIFACT_FINAL_PAYLOAD)
                    ctx = runtime.load_source_context()
                    voice, brief = runtime.load_brand_voice(ctx), runtime.load_brief(job.slug)
                    rules_path = runtime.workspace_dir / "knowledge_base" / "writing-rules.md"
                    project_rules = rules_path.read_text(encoding="utf8") if rules_path.is_file() else ""
                    rubric = load_qa_rubric(self.settings)
                    if report.review_method == "code":
                        fingerprint = code_review_fingerprint(payload, brief, voice, rubric,
                            project.domain, ctx.competitor_domains, project_rules)
                    else:
                        facts = read_json_artifact(FactSheet, article_dir / ARTIFACT_FACT_SHEET)
                        fingerprint = review_fingerprint(payload, brief, facts, voice, rubric, project_rules)
                    report.stale = report.content_fingerprint != fingerprint
                except (OSError, ValueError):
                    pass
            return report
        latest_path_str = job.metadata.get("latest_qa_report_path")
        if latest_path_str:
            p = Path(str(latest_path_str))
            if p.is_file():
                return load_current(p)

        project = self.project_service.get_project(job.project_id)
        qa_dir = self.project_service.project_workspace_dir(project.slug) / QA_REPORTS_SUBDIR
        if not qa_dir.is_dir():
            return None
        matches = sorted(qa_dir.glob(f"{job.job_id}_rev*_qa.json"))
        if not matches:
            return None
        return load_current(matches[-1])
