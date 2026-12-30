"""Project-local SQLite queue, run lease and finding lifecycle, independent of AI jobs."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
from uuid import uuid4

from src.models.audit import AuditOptions, AuditRun, utc_now


class AuditBusyError(ValueError):
    pass


def _dump_run(run: AuditRun) -> str:
    # Old workers/readers use extra=forbid for AuditOptions. Keep their option envelope readable.
    payload = run.model_dump(mode="json")
    legacy = {"max_urls", "concurrency", "request_delay_seconds", "max_query_variants", "max_depth", "max_known_urls",
              "seed_urls", "indexation_rules", "with_cwv", "max_cwv_urls"}
    payload["options_extension"] = {k: v for k, v in payload["options"].items() if k not in legacy}
    payload["options"] = {k: v for k, v in payload["options"].items() if k in legacy}
    return json.dumps(payload, ensure_ascii=False)


class AuditStore:
    def __init__(self, workspace: Path, project_id: str):
        self.project_id = project_id
        self.path = workspace / "09_monitoring" / "website_audit.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
                    status TEXT NOT NULL, control TEXT NOT NULL DEFAULT '',
                    data TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_audit
                    ON runs(project_id) WHERE status IN ('QUEUED','RUNNING');
                CREATE TABLE IF NOT EXISTS urls (
                    run_id TEXT NOT NULL, url TEXT NOT NULL, sources TEXT NOT NULL,
                    depth INTEGER, status TEXT NOT NULL DEFAULT 'QUEUED',
                    metadata TEXT NOT NULL DEFAULT '{}',
                    PRIMARY KEY(run_id,url)
                );
                CREATE TABLE IF NOT EXISTS findings (
                    finding_id TEXT PRIMARY KEY, status TEXT NOT NULL,
                    first_seen TEXT NOT NULL, last_seen TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS api_budget (
                    project_id TEXT NOT NULL, day TEXT NOT NULL, source TEXT NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(project_id,day,source)
                );
            """)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA busy_timeout=30000")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def recover_stale(self) -> None:
        # Workers refresh this lease before/after bounded batches. Never requeue automatically.
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT * FROM runs WHERE project_id=? AND status IN ('QUEUED','RUNNING')", (self.project_id,)).fetchall()
            for row in rows:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(row["updated_at"])).total_seconds()
                if age > 600:
                    run = AuditRun.model_validate_json(row["data"])
                    run.status = "INTERRUPTED"
                    run.updated_at = utc_now()
                    db.execute("UPDATE runs SET status=?,data=?,updated_at=? WHERE run_id=?", (run.status, _dump_run(run), run.updated_at, run.run_id))

    def reserve_api(self, source: str, daily_limit: int = 100) -> bool:
        day = datetime.now(timezone.utc).date().isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO api_budget(project_id,day,source,used) VALUES(?,?,?,0)", (self.project_id, day, source))
            cursor = db.execute("UPDATE api_budget SET used=used+1 WHERE project_id=? AND day=? AND source=? AND used<?",
                (self.project_id, day, source, daily_limit))
            return cursor.rowcount == 1

    def create(self, *, project_slug: str, domain: str, audit_date: str,
               options: AuditOptions, parent_run_id: str | None = None) -> AuditRun:
        self.recover_stale()
        if parent_run_id:
            self.get(parent_run_id)
        run = AuditRun(run_id=uuid4().hex, project_id=self.project_id, project_slug=project_slug,
                       domain=domain, audit_date=audit_date, options=options, parent_run_id=parent_run_id)
        try:
            with self.connect() as db:
                db.execute("INSERT INTO runs(run_id,project_id,status,data,updated_at) VALUES(?,?,?,?,?)",
                           (run.run_id, run.project_id, run.status, _dump_run(run), run.updated_at))
        except sqlite3.IntegrityError as exc:
            raise AuditBusyError("Website đang có một lượt audit chạy; hãy tạm dừng hoặc chờ hoàn tất.") from exc
        return run

    def get(self, run_id: str) -> AuditRun:
        with self.connect() as db:
            row = db.execute("SELECT data FROM runs WHERE run_id=? AND project_id=?", (run_id, self.project_id)).fetchone()
        if row is None:
            raise FileNotFoundError("Không tìm thấy lượt audit trong dự án này.")
        return AuditRun.model_validate_json(row["data"])

    def list_runs(self, limit: int = 20) -> list[AuditRun]:
        self.recover_stale()
        with self.connect() as db:
            rows = db.execute("SELECT data FROM runs WHERE project_id=? ORDER BY updated_at DESC LIMIT ?", (self.project_id, limit)).fetchall()
        return [AuditRun.model_validate_json(row["data"]) for row in rows]

    def save(self, run: AuditRun) -> None:
        if run.project_id != self.project_id:
            raise ValueError("Cross-project audit blocked.")
        run.updated_at = utc_now()
        with self.connect() as db:
            db.execute("UPDATE runs SET status=?,data=?,updated_at=? WHERE run_id=? AND project_id=?",
                       (run.status, _dump_run(run), run.updated_at, run.run_id, self.project_id))

    def claim(self, run_id: str) -> AuditRun:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM runs WHERE run_id=? AND project_id=?", (run_id, self.project_id)).fetchone()
            if row is None:
                raise FileNotFoundError("Audit not found.")
            if row["status"] != "QUEUED":
                raise AuditBusyError("Audit is not queued.")
            run = AuditRun.model_validate_json(row["data"])
            run.status = "RUNNING"
            run.updated_at = utc_now()
            db.execute("UPDATE runs SET status=?,data=?,updated_at=? WHERE run_id=?", (run.status, _dump_run(run), run.updated_at, run_id))
        return run

    def resume(self, run_id: str) -> AuditRun:
        run = self.get(run_id)
        if run.status not in ("PAUSED", "CANCELLED", "INTERRUPTED", "FAILED"):
            raise ValueError("Chỉ tiếp tục lượt đã dừng hoặc bị gián đoạn.")
        run.status, run.error = "QUEUED", None
        try:
            with self.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT status FROM runs WHERE run_id=? AND project_id=?", (run_id, self.project_id)).fetchone()
                if row is None or row["status"] not in ("PAUSED", "CANCELLED", "INTERRUPTED", "FAILED"):
                    raise AuditBusyError("Trạng thái audit vừa thay đổi.")
                run.updated_at = utc_now()
                db.execute("UPDATE runs SET status=?,control='',data=?,updated_at=? WHERE run_id=?", (run.status, _dump_run(run), run.updated_at, run_id))
        except sqlite3.IntegrityError as exc:
            raise AuditBusyError("Dự án đang có lượt audit khác chạy.") from exc
        return run

    def request_control(self, run_id: str, action: str) -> AuditRun:
        run = self.get(run_id)
        if action not in ("pause", "cancel") or run.status not in ("QUEUED", "RUNNING"):
            raise ValueError("Lượt audit không đang chạy.")
        with self.connect() as db:
            db.execute("UPDATE runs SET control=? WHERE run_id=? AND project_id=? AND status IN ('QUEUED','RUNNING')", (action, run_id, self.project_id))
        return run

    def control(self, run_id: str) -> str:
        with self.connect() as db:
            row = db.execute("SELECT control FROM runs WHERE run_id=? AND project_id=?", (run_id, self.project_id)).fetchone()
        return row[0] if row else "cancel"

    def add_url(self, run_id: str, url: str, source: str, depth: int | None = None) -> bool:
        with self.connect() as db:
            row = db.execute("SELECT sources,depth FROM urls WHERE run_id=? AND url=?", (run_id, url)).fetchone()
            if row:
                sources = sorted(set(json.loads(row["sources"])) | {source})
                prior = row["depth"]
                best_depth = depth if prior is None else prior if depth is None else min(prior, depth)
                db.execute("UPDATE urls SET sources=?,depth=? WHERE run_id=? AND url=?", (json.dumps(sources), best_depth, run_id, url))
                return False
            db.execute("INSERT INTO urls(run_id,url,sources,depth) VALUES(?,?,?,?)", (run_id, url, json.dumps([source]), depth))
        return True

    def rows(self, run_id: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM urls WHERE run_id=? ORDER BY rowid", (run_id,)).fetchall()
        return [{**dict(row), "sources": json.loads(row["sources"]), "metadata": json.loads(row["metadata"])} for row in rows]

    def pending(self, run_id: str, limit: int) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM urls WHERE run_id=? AND status='QUEUED' ORDER BY rowid LIMIT ?", (run_id, limit)).fetchall()
        return [dict(row) for row in rows]

    def record(self, run_id: str, url: str, status: str, metadata: dict) -> None:
        with self.connect() as db:
            db.execute("UPDATE urls SET status=?,metadata=? WHERE run_id=? AND url=?", (status, json.dumps(metadata, ensure_ascii=False), run_id, url))

    def requeue_outdated_content(self, run_id: str, extractor_version: str) -> int:
        self.get(run_id)
        with self.connect() as db:
            cursor = db.execute("""UPDATE urls SET status='QUEUED' WHERE run_id=? AND status='FETCHED'
                AND json_extract(metadata,'$.status_code')=200 AND json_extract(metadata,'$.is_html')=1
                AND COALESCE(json_extract(metadata,'$.content_extractor_version'),'')<>?""", (run_id, extractor_version))
            return cursor.rowcount

    def update_counts(self, run: AuditRun) -> None:
        with self.connect() as db:
            counts = dict(db.execute("SELECT status,count(*) FROM urls WHERE run_id=? GROUP BY status", (run.run_id,)).fetchall())
        run.known_urls = sum(counts.values())
        run.fetched_urls = counts.get("FETCHED", 0)
        run.failed_urls = counts.get("FAILED", 0)
        run.blocked_urls = counts.get("BLOCKED", 0)
        run.skipped_urls = counts.get("SKIPPED", 0)
        run.pending_urls = counts.get("QUEUED", 0)
        self.save(run)

    def finding_states(self) -> dict[str, dict]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM findings").fetchall()
        return {r["finding_id"]: dict(r) for r in rows}

    def set_finding(self, finding_id: str, status: str, *, seen: bool = False) -> dict:
        now = utc_now()
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO findings VALUES(?,?,?,?)", (finding_id, status, now, now))
            db.execute("UPDATE findings SET status=? WHERE finding_id=?", (status, finding_id))
            if seen:
                db.execute("UPDATE findings SET last_seen=? WHERE finding_id=?", (now, finding_id))
            row = db.execute("SELECT * FROM findings WHERE finding_id=?", (finding_id,)).fetchone()
        return dict(row)
