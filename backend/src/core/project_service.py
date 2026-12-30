"""Multi-Project CRUD, isolated filesystem scaffolding, credentials & audit/cost logging."""

from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import func, select

from src.core.config import Settings
from src.core.database import DatabaseManager
from src.core.db_models import (
    AuditLogORM,
    CostLogORM,
    JobORM,
    ProjectAIRoutingORM,
    ProjectConnectorORM,
    ProjectORM,
)
from src.core.exceptions import (
    InvalidAIProviderError,
    ProjectAlreadyExistsError,
    ProjectDeleteError,
    ProjectNotFoundError,
)
from src.core.security import CredentialCipher
from src.models.ai import AIUsageRecord
from src.models.common import (
    ALLOWED_AI_PROVIDERS,
    ALLOWED_CONNECTORS,
    ConnectorMode,
    ConnectorName,
    JobRecord,
    JobStatus,
)
from src.models.connectors import ConnectorsFileConfig
from src.models.project import (
    ProjectConnectorRead,
    ProjectConnectorUpsert,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
)

logger = logging.getLogger(__name__)

PROJECT_SUBDIRS: tuple[str, ...] = (
    "knowledge_base",
    "07_briefs",
    "08_articles",
    "09_monitoring",
    "10_qa_reports",
)


def _clear_readonly_and_retry(func: Any, path: str, exc: BaseException) -> None:
    if not isinstance(exc, PermissionError):
        raise exc
    target = Path(path)
    try:
        os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass
    try:
        if target.parent.exists():
            os.chmod(target.parent, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass
    func(path)


def _rmtree_force(path: Path, retries: int = 3) -> None:
    """Remove a directory tree, clearing Windows ReadOnly attributes and retrying transient locks."""
    if not path.exists():
        return
    last_exc: OSError | None = None
    for attempt in range(retries):
        try:
            if sys.version_info >= (3, 12):
                shutil.rmtree(path, onexc=_clear_readonly_and_retry)
            else:
                def _onerror(func: Any, p: str, exc_info: Any) -> None:
                    _clear_readonly_and_retry(func, p, exc_info[1])

                shutil.rmtree(path, onerror=_onerror)
            return
        except OSError as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(0.15 * (attempt + 1))
    if last_exc is not None:
        raise last_exc


def load_connectors_file_config(path: Path) -> ConnectorsFileConfig:
    if not path.exists():
        return ConnectorsFileConfig()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return ConnectorsFileConfig.model_validate(raw)


class ProjectService:
    """Service layer enforcing Multi-Project Isolation across DB and filesystem."""

    def __init__(
        self,
        db: DatabaseManager,
        settings: Settings,
        cipher: CredentialCipher | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.cipher = cipher or CredentialCipher(
            key=settings.credentials_encryption_key,
            key_file=settings.secret_key_path,
        )

    def project_workspace_dir(self, slug: str) -> Path:
        return self.settings.projects_dir / slug

    def _scaffold_project_workspace(self, project: ProjectORM) -> Path:
        ws = self.project_workspace_dir(project.slug)
        ws.mkdir(parents=True, exist_ok=True)
        for sub in PROJECT_SUBDIRS:
            (ws / sub).mkdir(parents=True, exist_ok=True)

        source_context_path = ws / "source_context.yaml"
        if not source_context_path.exists():
            source_context = {
                "project_id": project.id,
                "project_slug": project.slug,
                "business_name": project.name,
                "domain": project.domain,
                "language": project.language,
                "country_code": project.country_code,
                "location_code": project.location_code,
                "business_description": f"{project.name} ({project.domain})",
                "core_products_services": [],
                "core_entities": [],
                "target_audience": "",
                "value_proposition": "",
                "usp_and_proofs": [],
                "negative_scope": [],
                "competitor_domains": [],
                "knowledge_base_paths": ["knowledge_base"],
                "cta_defaults": [],
            }
            source_context_path.write_text(
                yaml.safe_dump(source_context, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )

        brand_voice_path = ws / "brand_voice.yaml"
        if not brand_voice_path.exists():
            brand_voice = {
                "project_slug": project.slug,
                "tone_of_voice": "Chuyên gia thân thiện, thực chiến, dựa trên bằng chứng, không sáo rỗng",
                "pronoun_rules": "Xưng 'chúng tôi' (hoặc tên thương hiệu), gọi người đọc là 'bạn'",
                "forbidden_phrases": [
                    "trong thời đại 4.0",
                    "không thể phủ nhận",
                    "tổng kết lại",
                    "như chúng ta đã biết",
                    "bài viết này sẽ giúp bạn",
                ],
                "formatting_rules": [
                    "Đoạn văn tối đa 3-4 dòng để dễ đọc trên di động",
                    "In đậm các ý chính, thông số và thực thể quan trọng",
                    "Ưu tiên câu trả lời trực diện 40-60 từ ngay dưới Heading dạng câu hỏi (Answer-First)",
                    "Dùng bảng Markdown hoặc danh sách đánh số cho thông số và quy trình",
                ],
                "default_cta_block": "",
                # Backward-compatible aliases from Phase 1
                "tone": "chuyên nghiệp, rõ ràng, dựa trên bằng chứng",
                "point_of_view": "ngôi thứ nhất số nhiều (chúng tôi) / chuyên gia tư vấn",
                "reading_level": "dễ hiểu, trực diện, tránh câu sáo rỗng",
                "terminology_preferences": {},
            }
            brand_voice_path.write_text(
                yaml.safe_dump(brand_voice, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )

        kb_readme = ws / "knowledge_base" / "README.md"
        if not kb_readme.exists():
            kb_readme.write_text(
                f"# Knowledge Base — {project.name} ({project.slug})\n\n"
                "Đặt tài liệu nội bộ (.md, .txt, .pdf) riêng cho dự án này tại đây.\n",
                encoding="utf-8",
            )

        return ws

    def _to_project_read(self, orm: ProjectORM) -> ProjectRead:
        return ProjectRead(
            id=orm.id,
            slug=orm.slug,
            name=orm.name,
            domain=orm.domain,
            language=orm.language,
            country_code=orm.country_code,
            location_code=orm.location_code,
            status=orm.status,  # type: ignore[arg-type]
            daily_budget_usd=orm.daily_budget_usd,
            workspace_path=str(self.project_workspace_dir(orm.slug)),
            created_at=orm.created_at,
            updated_at=orm.updated_at,
        )

    def create_project(self, data: ProjectCreate, actor: str = "cli") -> ProjectRead:
        connectors_cfg = load_connectors_file_config(self.settings.connectors_config_path)

        with self.db.session() as sess:
            existing = sess.scalar(
                select(ProjectORM).where(ProjectORM.slug == data.slug)
            )
            if existing is not None:
                raise ProjectAlreadyExistsError(
                    f"Project with slug '{data.slug}' already exists."
                )

            project = ProjectORM(
                slug=data.slug,
                name=data.name,
                domain=data.domain,
                language=data.language,
                country_code=data.country_code,
                location_code=data.location_code,
                daily_budget_usd=data.daily_budget_usd,
            )
            sess.add(project)
            sess.flush()

            # Initialize isolated connector rows for this project
            for conn_name in ALLOWED_CONNECTORS:
                file_item = connectors_cfg.connectors.get(conn_name)
                default_mode: ConnectorMode = file_item.mode if file_item else "direct_api"
                default_cfg: dict[str, Any] = {}
                if conn_name == "wordpress":
                    default_cfg = {
                        "site_url": data.domain,
                        "seo_plugin": (file_item.seo_plugin if file_item and file_item.seo_plugin else "rankmath"),
                        "default_status": "draft",
                    }
                elif conn_name == "gsc":
                    default_cfg = {"site_url": f"{data.domain}/"}
                elif conn_name == "ga4":
                    default_cfg = {"property_id": ""}

                sess.add(
                    ProjectConnectorORM(
                        project_id=project.id,
                        connector_name=conn_name,
                        mode=default_mode,
                        config_json=json.dumps(default_cfg, ensure_ascii=False),
                        credentials_encrypted="",
                        allow_auto_publish=False,
                    )
                )

            sess.add(
                AuditLogORM(
                    project_id=project.id,
                    actor=actor,
                    action="project.created",
                    target_type="project",
                    target_id=project.id,
                    details_json=json.dumps(
                        {"slug": project.slug, "domain": project.domain},
                        ensure_ascii=False,
                    ),
                )
            )
            sess.flush()
            self._scaffold_project_workspace(project)
            return self._to_project_read(project)

    def list_projects(self, include_archived: bool = False) -> list[ProjectRead]:
        with self.db.session() as sess:
            stmt = select(ProjectORM).order_by(ProjectORM.created_at.asc())
            if not include_archived:
                stmt = stmt.where(ProjectORM.status == "active")
            rows = sess.scalars(stmt).all()
            return [self._to_project_read(row) for row in rows]

    def get_project(self, slug_or_id: str) -> ProjectRead:
        with self.db.session() as sess:
            row = sess.scalar(
                select(ProjectORM).where(
                    (ProjectORM.slug == slug_or_id) | (ProjectORM.id == slug_or_id)
                )
            )
            if row is None:
                raise ProjectNotFoundError(f"Project '{slug_or_id}' not found.")
            return self._to_project_read(row)

    def update_project(
        self, slug_or_id: str, data: ProjectUpdate, actor: str = "cli"
    ) -> ProjectRead:
        with self.db.session() as sess:
            row = sess.scalar(
                select(ProjectORM).where(
                    (ProjectORM.slug == slug_or_id) | (ProjectORM.id == slug_or_id)
                )
            )
            if row is None:
                raise ProjectNotFoundError(f"Project '{slug_or_id}' not found.")

            updates = data.model_dump(exclude_none=True)
            for field_name, value in updates.items():
                setattr(row, field_name, value)
            row.updated_at = datetime.now(timezone.utc)

            sess.add(
                AuditLogORM(
                    project_id=row.id,
                    actor=actor,
                    action="project.updated",
                    target_type="project",
                    target_id=row.id,
                    details_json=json.dumps(updates, ensure_ascii=False),
                )
            )
            sess.flush()
            return self._to_project_read(row)

    def delete_project(self, slug_or_id: str, remove_files: bool = False) -> str:
        project = self.get_project(slug_or_id)
        slug = project.slug
        ws = self.project_workspace_dir(slug)
        staging_dir: Path | None = None

        if remove_files and ws.exists():
            base = self.settings.projects_dir.resolve()
            resolved_ws = ws.resolve()
            if resolved_ws.parent != base:
                raise ProjectDeleteError(
                    f"Refusing to delete workspace outside projects directory: '{ws}'."
                )
            staging_dir = base / f".deleting-{slug}-{uuid.uuid4().hex[:8]}"
            try:
                try:
                    os.chmod(ws, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
                ws.rename(staging_dir)
            except OSError as exc:
                raise ProjectDeleteError(
                    f"Không thể xóa thư mục dự án '{slug}' vì có tệp hoặc thư mục đang được mở "
                    f"bởi chương trình khác. Hãy đóng các tệp liên quan rồi thử lại. ({exc})"
                ) from exc

        try:
            with self.db.session() as sess:
                row = sess.scalar(
                    select(ProjectORM).where(ProjectORM.id == project.id)
                )
                if row is None:
                    raise ProjectNotFoundError(f"Project '{slug_or_id}' not found.")
                sess.delete(row)
        except Exception:
            if staging_dir is not None and staging_dir.exists() and not ws.exists():
                try:
                    staging_dir.rename(ws)
                except OSError:
                    logger.exception(
                        "Failed to restore staged workspace '%s' -> '%s'",
                        staging_dir,
                        ws,
                    )
            raise

        if staging_dir is not None and staging_dir.exists():
            try:
                _rmtree_force(staging_dir)
            except OSError as exc:
                logger.warning(
                    "Project '%s' deleted from DB and detached, but cleanup of '%s' failed: %s",
                    slug,
                    staging_dir,
                    exc,
                )

        return slug

    def upsert_connector_config(
        self,
        slug_or_id: str,
        connector_name: ConnectorName,
        payload: ProjectConnectorUpsert,
        actor: str = "cli",
    ) -> ProjectConnectorRead:
        if connector_name not in ALLOWED_CONNECTORS:
            raise ValueError(f"Unknown connector '{connector_name}'.")

        with self.db.session() as sess:
            project = sess.scalar(
                select(ProjectORM).where(
                    (ProjectORM.slug == slug_or_id) | (ProjectORM.id == slug_or_id)
                )
            )
            if project is None:
                raise ProjectNotFoundError(f"Project '{slug_or_id}' not found.")

            conn = sess.scalar(
                select(ProjectConnectorORM).where(
                    ProjectConnectorORM.project_id == project.id,
                    ProjectConnectorORM.connector_name == connector_name,
                )
            )
            if conn is None:
                conn = ProjectConnectorORM(
                    project_id=project.id,
                    connector_name=connector_name,
                    mode=payload.mode or "direct_api",
                )
                sess.add(conn)

            if payload.mode is not None:
                conn.mode = payload.mode
            if payload.config is not None:
                existing_cfg = json.loads(conn.config_json or "{}")
                existing_cfg.update(payload.config)
                conn.config_json = json.dumps(existing_cfg, ensure_ascii=False)
            if payload.credentials is not None:
                existing_creds = self.cipher.decrypt_dict(conn.credentials_encrypted)
                existing_creds.update(payload.credentials)
                conn.credentials_encrypted = self.cipher.encrypt_dict(existing_creds)
            if payload.allow_auto_publish is not None:
                conn.allow_auto_publish = payload.allow_auto_publish

            conn.updated_at = datetime.now(timezone.utc)

            sess.add(
                AuditLogORM(
                    project_id=project.id,
                    actor=actor,
                    action="connector.updated",
                    target_type="connector",
                    target_id=connector_name,
                    details_json=json.dumps(
                        {
                            "connector_name": connector_name,
                            "mode": conn.mode,
                            "credentials_keys_updated": sorted(
                                (payload.credentials or {}).keys()
                            ),
                            "allow_auto_publish": conn.allow_auto_publish,
                        },
                        ensure_ascii=False,
                    ),
                )
            )
            sess.flush()

            decrypted = self.cipher.decrypt_dict(conn.credentials_encrypted)
            return ProjectConnectorRead(
                project_id=project.id,
                connector_name=connector_name,
                mode=conn.mode,  # type: ignore[arg-type]
                config=json.loads(conn.config_json or "{}"),
                credentials_masked=self.cipher.mask_secrets(decrypted),
                allow_auto_publish=conn.allow_auto_publish,
                updated_at=conn.updated_at,
            )

    def get_connector_runtime_config(
        self, project_id: str, connector_name: ConnectorName
    ) -> tuple[ConnectorMode, dict[str, Any], dict[str, Any], bool]:
        """Return (mode, config_dict, decrypted_credentials, allow_auto_publish) isolated by project_id."""
        with self.db.session() as sess:
            conn = sess.scalar(
                select(ProjectConnectorORM).where(
                    ProjectConnectorORM.project_id == project_id,
                    ProjectConnectorORM.connector_name == connector_name,
                )
            )
            if conn is None:
                file_cfg = load_connectors_file_config(
                    self.settings.connectors_config_path
                )
                item = file_cfg.connectors.get(connector_name)
                return (item.mode if item else "direct_api"), {}, {}, False

            cfg = json.loads(conn.config_json or "{}")
            creds = self.cipher.decrypt_dict(conn.credentials_encrypted)
            return conn.mode, cfg, creds, conn.allow_auto_publish  # type: ignore[return-value]

    def list_project_connectors(self, slug_or_id: str) -> list[ProjectConnectorRead]:
        project = self.get_project(slug_or_id)
        with self.db.session() as sess:
            rows = sess.scalars(
                select(ProjectConnectorORM)
                .where(ProjectConnectorORM.project_id == project.id)
                .order_by(ProjectConnectorORM.connector_name.asc())
            ).all()
            results: list[ProjectConnectorRead] = []
            for row in rows:
                decrypted = self.cipher.decrypt_dict(row.credentials_encrypted)
                results.append(
                    ProjectConnectorRead(
                        project_id=row.project_id,
                        connector_name=row.connector_name,  # type: ignore[arg-type]
                        mode=row.mode,  # type: ignore[arg-type]
                        config=json.loads(row.config_json or "{}"),
                        credentials_masked=self.cipher.mask_secrets(decrypted),
                        allow_auto_publish=row.allow_auto_publish,
                        updated_at=row.updated_at,
                    )
                )
            return results

    def set_project_ai_override(
        self,
        slug_or_id: str,
        task_name: str,
        provider: str,
        model: str,
        temperature: float | None = None,
        actor: str = "cli",
    ) -> None:
        normalized = provider.strip().lower()
        if normalized not in ALLOWED_AI_PROVIDERS:
            raise InvalidAIProviderError(
                f"Provider '{provider}' is forbidden. Only {ALLOWED_AI_PROVIDERS} are allowed."
            )
        project = self.get_project(slug_or_id)
        with self.db.session() as sess:
            row = sess.scalar(
                select(ProjectAIRoutingORM).where(
                    ProjectAIRoutingORM.project_id == project.id,
                    ProjectAIRoutingORM.task_name == task_name,
                )
            )
            if row is None:
                row = ProjectAIRoutingORM(
                    project_id=project.id,
                    task_name=task_name,
                    provider=normalized,
                    model=model,
                    temperature=temperature,
                )
                sess.add(row)
            else:
                row.provider = normalized
                row.model = model
                if temperature is not None:
                    row.temperature = temperature
                row.updated_at = datetime.now(timezone.utc)

            sess.add(
                AuditLogORM(
                    project_id=project.id,
                    actor=actor,
                    action="ai_routing.project_override_updated",
                    target_type="ai_task",
                    target_id=task_name,
                    details_json=json.dumps(
                        {
                            "task_name": task_name,
                            "provider": normalized,
                            "model": model,
                            "temperature": temperature,
                        },
                        ensure_ascii=False,
                    ),
                )
            )

    def get_project_ai_overrides(self, project_id: str) -> dict[str, dict[str, Any]]:
        with self.db.session() as sess:
            rows = sess.scalars(
                select(ProjectAIRoutingORM).where(
                    ProjectAIRoutingORM.project_id == project_id
                )
            ).all()
            return {
                r.task_name: {
                    "provider": r.provider,
                    "model": r.model,
                    "temperature": r.temperature,
                }
                for r in rows
            }

    def record_cost_log(
        self,
        project_id: str,
        task_name: str,
        usage: AIUsageRecord,
        job_id: str | None = None,
    ) -> str:
        with self.db.session() as sess:
            log = CostLogORM(
                project_id=project_id,
                job_id=job_id,
                task_name=task_name,
                provider=usage.provider,
                model=usage.model,
                fallback_used=usage.fallback_used,
                tokens_in=usage.tokens_in,
                tokens_out=usage.tokens_out,
                estimated_usd=usage.estimated_usd,
                latency_ms=usage.latency_ms,
            )
            sess.add(log)
            sess.flush()
            return log.id

    def get_daily_spend_usd(self, project_id: str) -> float:
        start_of_day = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        with self.db.session() as sess:
            total = sess.scalar(
                select(func.coalesce(func.sum(CostLogORM.estimated_usd), 0.0)).where(
                    CostLogORM.project_id == project_id,
                    CostLogORM.created_at >= start_of_day,
                )
            )
            return float(total or 0.0)

    def get_daily_ai_tokens(self, project_id: str) -> int:
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        with self.db.session() as session:
            return int(session.scalar(
                select(func.coalesce(func.sum(CostLogORM.tokens_in + CostLogORM.tokens_out), 0))
                .where(CostLogORM.project_id == project_id, CostLogORM.created_at >= start)
            ) or 0)

    def record_audit_log(
        self,
        project_id: str,
        action: str,
        details: dict[str, Any] | None = None,
        actor: str = "system",
        target_type: str = "project",
        target_id: str | None = None,
        job_id: str | None = None,
    ) -> str:
        with self.db.session() as sess:
            entry = AuditLogORM(
                project_id=project_id,
                job_id=job_id,
                actor=actor,
                action=action,
                target_type=target_type,
                target_id=target_id,
                details_json=json.dumps(details or {}, ensure_ascii=False),
            )
            sess.add(entry)
            sess.flush()
            return entry.id

    def create_job(
        self,
        project_id: str,
        job_type: str,
        stage: str | None = None,
        status: JobStatus = "running",
        payload: dict[str, Any] | None = None,
    ) -> JobRecord:
        with self.db.session() as sess:
            job = JobORM(
                project_id=project_id,
                job_type=job_type,
                stage=stage,
                status=status,
                payload_json=json.dumps(payload or {}, ensure_ascii=False, default=str),
                result_json="{}",
            )
            sess.add(job)
            sess.flush()
            return self._to_job_record(job)

    def update_job(
        self,
        job_id: str,
        *,
        stage: str | None = None,
        status: JobStatus | None = None,
        result: dict[str, Any] | None = None,
        error_message: str | None = None,
        mark_completed: bool = False,
    ) -> JobRecord:
        with self.db.session() as sess:
            job = sess.scalar(select(JobORM).where(JobORM.id == job_id))
            if job is None:
                raise KeyError(f"Job '{job_id}' not found.")
            if stage is not None:
                job.stage = stage
            if status is not None:
                job.status = status
            if result is not None:
                job.result_json = json.dumps(result, ensure_ascii=False, default=str)
            if error_message is not None:
                job.error_message = error_message
            now = datetime.now(timezone.utc)
            job.updated_at = now
            if mark_completed or status in ("completed", "failed", "cancelled"):
                job.completed_at = now
            sess.flush()
            return self._to_job_record(job)

    def list_jobs(
        self, project_id: str, job_type: str | None = None
    ) -> list[JobRecord]:
        with self.db.session() as sess:
            stmt = (
                select(JobORM)
                .where(JobORM.project_id == project_id)
                .order_by(JobORM.created_at.desc())
            )
            if job_type is not None:
                stmt = stmt.where(JobORM.job_type == job_type)
            rows = sess.scalars(stmt).all()
            return [self._to_job_record(r) for r in rows]

    @staticmethod
    def _to_job_record(orm: JobORM) -> JobRecord:
        return JobRecord(
            id=orm.id,
            project_id=orm.project_id,
            job_type=orm.job_type,
            stage=orm.stage,
            status=orm.status,  # type: ignore[arg-type]
            payload=json.loads(orm.payload_json or "{}"),
            result=json.loads(orm.result_json or "{}"),
            error_message=orm.error_message,
            qa_revisions=orm.qa_revisions,
            created_at=orm.created_at,
            updated_at=orm.updated_at,
            completed_at=orm.completed_at,
        )
