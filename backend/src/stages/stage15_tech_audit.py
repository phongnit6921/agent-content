"""Stage 15 compatibility entry point for the durable read-only website audit engine."""

from __future__ import annotations

from datetime import date
import json

from src.audit.runner import run_audit
from src.models.audit import AuditOptions
from src.models.monitoring import TechAuditArtifact
from src.stages.monitoring_common import MonitoringRuntime

MAX_CRAWL_CONCURRENCY = 5
MAX_CWV_REPRESENTATIVE_URLS = 10


def run_stage15_tech_audit(
    runtime: MonitoringRuntime,
    *,
    audit_date: date | None = None,
    with_cwv: bool = True,
    concurrency: int | None = None,
    max_crawl_urls: int | None = None,
    max_cwv_urls: int = 8,
) -> TechAuditArtifact:
    options = AuditOptions()
    config_path = runtime.monitoring_dir / "audit_config.json"
    if config_path.is_file():
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if config.get("project_id") != runtime.project.id:
            raise ValueError("audit_config.json thiếu project_id hoặc thuộc dự án khác.")
        options = AuditOptions.model_validate(config.get("options", {}))
    updates = {"with_cwv": with_cwv, "max_cwv_urls": max(1, min(max_cwv_urls, MAX_CWV_REPRESENTATIVE_URLS))}
    if max_crawl_urls is not None:
        updates["max_urls"] = max_crawl_urls
    if concurrency is not None:
        updates["concurrency"] = max(1, min(concurrency, MAX_CRAWL_CONCURRENCY))
    return run_audit(
        runtime,
        audit_date=audit_date,
        options=AuditOptions.model_validate({**options.model_dump(), **updates}),
    )
