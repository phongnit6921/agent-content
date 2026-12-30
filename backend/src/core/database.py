"""SQLAlchemy engine, versioned SQLite schema migrations, backup & session management for `data/system.db`."""

from __future__ import annotations

import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from src.core.db_models import Base

CURRENT_SCHEMA_VERSION = 3


def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def create_db_engine(database_path: Path | str) -> Engine:
    """Create a SQLAlchemy engine pointing to the SQLite database file."""
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    url = f"sqlite:///{path.as_posix()}"
    engine = create_engine(
        url,
        future=True,
        connect_args={"check_same_thread": False},
    )
    event.listen(engine, "connect", _configure_sqlite_pragmas)
    return engine


def backup_sqlite_database(database_path: Path, backup_dir: Path | None = None) -> Path | None:
    """Create a consistent SQLite backup using `sqlite3.Connection.backup` before destructive migrations."""
    if not database_path.is_file() or database_path.stat().st_size == 0:
        return None
    target_dir = backup_dir or (database_path.parent / ".backups")
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = target_dir / f"{database_path.stem}_{stamp}.db.bak"

    src_con = sqlite3.connect(str(database_path))
    dst_con = sqlite3.connect(str(dest))
    try:
        src_con.backup(dst_con)
    finally:
        dst_con.close()
        src_con.close()
    return dest


def restore_sqlite_database(backup_path: Path, target_database_path: Path) -> None:
    """Atomically restore `target_database_path` from a verified `.db.bak` file."""
    if not backup_path.is_file():
        raise FileNotFoundError(f"Backup file not found: {backup_path}")
    target_database_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = target_database_path.with_suffix(".db.restoring")
    src_con = sqlite3.connect(str(backup_path))
    dst_con = sqlite3.connect(str(tmp_dest))
    try:
        src_con.backup(dst_con)
    finally:
        dst_con.close()
        src_con.close()
    shutil.move(str(tmp_dest), str(target_database_path))


class DatabaseManager:
    """Encapsulates SQLAlchemy engine, versioned schema migrations, and scoped sessions."""

    def __init__(self, database_path: Path | str) -> None:
        self.database_path = Path(database_path)
        self.engine = create_db_engine(self.database_path)
        self._session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )

    def _apply_sqlite_migrations(self) -> None:
        """Upgrade pre-v3 SQLite `orchestrator_jobs` & `job_approvals` tables (adding media-gate states & decisions)."""
        if not self.database_path.is_file():
            return

        con = sqlite3.connect(str(self.database_path))
        try:
            con.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version INTEGER PRIMARY KEY, "
                "applied_at TEXT NOT NULL, "
                "description TEXT NOT NULL)"
            )
            row = con.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='orchestrator_jobs'"
            ).fetchone()
            app_row = con.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='job_approvals'"
            ).fetchone()
            if row is None or not row[0]:
                now_iso = datetime.now(timezone.utc).isoformat()
                con.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version, applied_at, description) VALUES (?, ?, ?)",
                    (
                        CURRENT_SCHEMA_VERSION,
                        now_iso,
                        "Initial v3 schema with separated Content -> Media -> CMS approval gates",
                    ),
                )
                con.commit()
                return

            ddl: str = row[0]
            app_ddl: str = (app_row[0] if app_row and app_row[0] else "")
            cols = {
                r[1]
                for r in con.execute("PRAGMA table_info(orchestrator_jobs)").fetchall()
            }
            needs_table_rebuild = (
                "CMS_DRAFT_PUSHED" not in ddl
                or "AWAITING_MEDIA" not in ddl
                or "MEDIA_APPROVED" not in ddl
            )
            needs_approvals_rebuild = bool(app_ddl) and (
                "APPROVE_CONTENT" not in app_ddl or "APPROVE_MEDIA" not in app_ddl
            )
            missing_lease_cols = not {
                "claimed_by",
                "lease_expires_at",
                "step_receipts_json",
            }.issubset(cols)

            if not needs_table_rebuild and not needs_approvals_rebuild and not missing_lease_cols:
                now_iso = datetime.now(timezone.utc).isoformat()
                con.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version, applied_at, description) VALUES (?, ?, ?)",
                    (CURRENT_SCHEMA_VERSION, now_iso, "Verified v3 schema"),
                )
                con.commit()
                return

            # Take an automatic consistent backup before migrating existing DB
            con.close()
            backup_sqlite_database(self.database_path)
            con = sqlite3.connect(str(self.database_path))

            if needs_table_rebuild or needs_approvals_rebuild:
                con.execute("PRAGMA foreign_keys=OFF")
                con.execute("BEGIN IMMEDIATE")

                if needs_table_rebuild:
                    # Rebuild `orchestrator_jobs` to update SQLite CHECK constraint while preserving all rows & FKs
                    con.execute("ALTER TABLE orchestrator_jobs RENAME TO _orchestrator_jobs_v1_old")
                    con.execute(
                        """
                        CREATE TABLE orchestrator_jobs (
                            job_id VARCHAR(128) NOT NULL PRIMARY KEY,
                            project_id VARCHAR(36) NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                            system_job_id VARCHAR(36) REFERENCES jobs(id) ON DELETE SET NULL,
                            source_type VARCHAR(32) NOT NULL,
                            node_id VARCHAR(128) NOT NULL,
                            target_url VARCHAR(512) NOT NULL,
                            normalized_target_url VARCHAR(512) NOT NULL,
                            slug VARCHAR(160) NOT NULL,
                            status VARCHAR(32) NOT NULL DEFAULT 'QUEUED',
                            revision_count INTEGER NOT NULL DEFAULT 0,
                            max_revisions INTEGER NOT NULL DEFAULT 2,
                            last_qa_score FLOAT,
                            last_qa_verdict VARCHAR(16),
                            revision_notes_json TEXT NOT NULL DEFAULT '[]',
                            cms_post_id INTEGER,
                            cms_edit_url VARCHAR(512),
                            cms_status VARCHAR(32),
                            error_message TEXT,
                            metadata_json TEXT NOT NULL DEFAULT '{}',
                            claimed_by VARCHAR(96),
                            lease_expires_at DATETIME,
                            step_receipts_json TEXT NOT NULL DEFAULT '{}',
                            created_at DATETIME NOT NULL,
                            updated_at DATETIME NOT NULL,
                            completed_at DATETIME,
                            CONSTRAINT ck_orch_job_source_type CHECK (
                                source_type IN ('ROADMAP_NEW', 'M3_TICKET_REFRESH', 'M3_TICKET_MERGE', 'M3_TICKET_NEW_GAP')
                            ),
                            CONSTRAINT ck_orch_job_status CHECK (
                                status IN (
                                    'QUEUED', 'BRIEFING', 'BRIEF_READY', 'DRAFTING', 'QA_CHECKING',
                                    'REVISION_REQUIRED', 'AWAITING_APPROVAL', 'AWAITING_MEDIA', 'MEDIA_APPROVED',
                                    'APPROVED', 'PUSHING_CMS', 'CMS_DRAFT_PUSHED', 'DEPLOYED_MONITORING',
                                    'REJECTED', 'FAILED_NEEDS_HUMAN'
                                )
                            ),
                            CONSTRAINT ck_orch_job_rev_nonneg CHECK (revision_count >= 0),
                            CONSTRAINT ck_orch_job_max_rev_nonneg CHECK (max_revisions >= 0)
                        )
                        """
                    )
                    claimed_expr = "claimed_by" if "claimed_by" in cols else "NULL"
                    lease_expr = "lease_expires_at" if "lease_expires_at" in cols else "NULL"
                    receipts_expr = (
                        "step_receipts_json" if "step_receipts_json" in cols else "'{}'"
                    )
                    con.execute(
                        f"""
                        INSERT INTO orchestrator_jobs (
                            job_id, project_id, system_job_id, source_type, node_id,
                            target_url, normalized_target_url, slug, status,
                            revision_count, max_revisions, last_qa_score, last_qa_verdict,
                            revision_notes_json, cms_post_id, cms_edit_url, cms_status,
                            error_message, metadata_json, claimed_by, lease_expires_at,
                            step_receipts_json, created_at, updated_at, completed_at
                        )
                        SELECT
                            job_id, project_id, system_job_id, source_type, node_id,
                            target_url, normalized_target_url, slug, status,
                            revision_count, max_revisions, last_qa_score, last_qa_verdict,
                            revision_notes_json, cms_post_id, cms_edit_url, cms_status,
                            error_message, metadata_json, {claimed_expr}, {lease_expr},
                            {receipts_expr}, created_at, updated_at, completed_at
                        FROM _orchestrator_jobs_v1_old
                        """
                    )

                # Rebuild `job_approvals` if its CHECK constraint lacks new decisions or FK bound to renamed temp table
                app_row_after = con.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='job_approvals'"
                ).fetchone()
                if app_row_after and app_row_after[0] and (
                    needs_approvals_rebuild or "_orchestrator_jobs_v1_old" in app_row_after[0]
                ):
                    con.execute("ALTER TABLE job_approvals RENAME TO _job_approvals_v1_old")
                    con.execute(
                        """
                        CREATE TABLE job_approvals (
                            id VARCHAR(36) NOT NULL PRIMARY KEY,
                            project_id VARCHAR(36) NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                            orchestrator_job_id VARCHAR(128) NOT NULL REFERENCES orchestrator_jobs(job_id) ON DELETE CASCADE,
                            channel VARCHAR(20) NOT NULL DEFAULT 'cli',
                            actor VARCHAR(100) NOT NULL DEFAULT 'human',
                            decision VARCHAR(20) NOT NULL,
                            publish_mode VARCHAR(16) NOT NULL DEFAULT 'draft',
                            notes TEXT NOT NULL DEFAULT '',
                            created_at DATETIME NOT NULL,
                            CONSTRAINT ck_job_approval_channel CHECK (channel IN ('cli', 'telegram', 'api')),
                            CONSTRAINT ck_job_approval_decision CHECK (
                                decision IN ('APPROVE_CONTENT', 'APPROVE_MEDIA', 'APPROVE', 'REVISE', 'REJECT')
                            ),
                            CONSTRAINT ck_job_approval_publish_mode CHECK (publish_mode IN ('draft', 'publish'))
                        )
                        """
                    )
                    con.execute(
                        """
                        INSERT INTO job_approvals (
                            id, project_id, orchestrator_job_id, channel, actor,
                            decision, publish_mode, notes, created_at
                        )
                        SELECT
                            id, project_id, orchestrator_job_id, channel, actor,
                            decision, publish_mode, notes, created_at
                        FROM _job_approvals_v1_old
                        """
                    )
                    con.execute("DROP TABLE _job_approvals_v1_old")

                if needs_table_rebuild:
                    con.execute("DROP TABLE _orchestrator_jobs_v1_old")
                    con.execute(
                        "CREATE INDEX IF NOT EXISTS ix_orchestrator_jobs_project_id ON orchestrator_jobs (project_id)"
                    )
                    con.execute(
                        "CREATE INDEX IF NOT EXISTS ix_orchestrator_jobs_normalized_target_url ON orchestrator_jobs (normalized_target_url)"
                    )
                    con.execute(
                        "CREATE INDEX IF NOT EXISTS ix_orchestrator_jobs_status ON orchestrator_jobs (status)"
                    )

                con.commit()
                con.execute("PRAGMA foreign_keys=ON")
            elif missing_lease_cols:
                if "claimed_by" not in cols:
                    con.execute("ALTER TABLE orchestrator_jobs ADD COLUMN claimed_by VARCHAR(96)")
                if "lease_expires_at" not in cols:
                    con.execute("ALTER TABLE orchestrator_jobs ADD COLUMN lease_expires_at DATETIME")
                if "step_receipts_json" not in cols:
                    con.execute(
                        "ALTER TABLE orchestrator_jobs ADD COLUMN step_receipts_json TEXT NOT NULL DEFAULT '{}'"
                    )
                con.commit()

            now_iso = datetime.now(timezone.utc).isoformat()
            con.execute(
                "INSERT OR REPLACE INTO schema_migrations(version, applied_at, description) VALUES (?, ?, ?)",
                (
                    CURRENT_SCHEMA_VERSION,
                    now_iso,
                    "Upgraded orchestrator_jobs & job_approvals to v3 (AWAITING_MEDIA, MEDIA_APPROVED & separated approvals)",
                ),
            )
            con.commit()
        finally:
            con.close()

    def init_db(self) -> None:
        """Create missing tables and run versioned migrations safely."""
        Base.metadata.create_all(self.engine)
        self._apply_sqlite_migrations()

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Provide a transactional SQLAlchemy session."""
        sess = self._session_factory()
        try:
            yield sess
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()

    def dispose(self) -> None:
        self.engine.dispose()
