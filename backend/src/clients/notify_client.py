"""Notification Shared Connector (Telegram Bot & Slack Webhook)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from src.clients.base import BaseConnector
from src.core.exceptions import ConnectorError
from src.models.common import ConnectorName, HealthCheckResult, JobRecord
from src.models.connectors import NotifyResult


class NotifyConnector(BaseConnector):
    """Alerting & Human-in-the-loop approval notification client (Telegram / Slack)."""

    connector_name: ConnectorName = "notify"
    cache_scope = "project"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs["cache_ttl_hours"] = 0.0  # Never cache outbound notifications
        super().__init__(*args, **kwargs)
        self.console_messages: list[dict[str, Any]] = []

    def _telegram_config(self) -> tuple[str, str]:
        token = str(self.credentials.get("telegram_bot_token", "")).strip()
        chat_id = str(
            self.credentials.get("telegram_chat_id")
            or self.config.get("telegram_chat_id")
            or ""
        ).strip()
        return token, chat_id

    def _slack_webhook(self) -> str:
        return str(self.credentials.get("slack_webhook_url", "")).strip()

    def _notify_provider(self) -> str:
        return str(self.config.get("notify_provider") or "console_only").strip().lower()

    def _dispatch_direct(self, text: str) -> NotifyResult:
        provider = self._notify_provider()
        if provider == "console_only":
            self.console_messages.append(
                {
                    "type": "console_only",
                    "project_id": self.project_id,
                    "message": text,
                }
            )
            return NotifyResult(
                channel="console",
                delivered=True,
                status_code=200,
                detail="Logged to console_only notify provider",
            )

        tg_token, tg_chat_id = self._telegram_config()
        slack_url = self._slack_webhook()

        def _send_telegram() -> NotifyResult:
            endpoint = f"https://api.telegram.org/bot{tg_token}/sendMessage"

            def _req_tg() -> int:
                with httpx.Client(timeout=15.0) as client:
                    resp = client.post(
                        endpoint,
                        json={"chat_id": tg_chat_id, "text": text, "parse_mode": "Markdown"},
                    )
                    resp.raise_for_status()
                    return resp.status_code

            code = self._with_retry(_req_tg)
            return NotifyResult(
                channel="telegram",
                delivered=True,
                status_code=code,
                detail="Sent via Telegram Bot API",
            )

        def _send_slack() -> NotifyResult:
            def _req_slack() -> int:
                with httpx.Client(timeout=15.0) as client:
                    resp = client.post(slack_url, json={"text": text})
                    resp.raise_for_status()
                    return resp.status_code

            code = self._with_retry(_req_slack)
            return NotifyResult(
                channel="slack",
                delivered=True,
                status_code=code,
                detail="Sent via Slack Webhook",
            )

        if provider == "slack":
            if slack_url:
                return _send_slack()
            if tg_token and tg_chat_id:
                return _send_telegram()
        else:
            if tg_token and tg_chat_id:
                return _send_telegram()
            if slack_url:
                return _send_slack()

        self.console_messages.append(
            {
                "type": "notify_unconfigured",
                "project_id": self.project_id,
                "message": text,
            }
        )
        return NotifyResult(
            channel="console",
            delivered=False,
            status_code=200,
            detail="Skipped outbound notify: Telegram/Slack not configured",
        )

    def send_alert(
        self, title: str, message: str, severity: str = "info"
    ) -> NotifyResult:
        project_prefix = f"[{self.project_slug}] " if self.project_slug else ""
        formatted = f"{project_prefix}[{severity.upper()}] {title}\n\n{message}"

        if self.mode == "mcp":
            raw = self._call_mcp(
                "send_alert",
                {"title": title, "message": message, "severity": severity},
            )
            return NotifyResult.model_validate(raw)

        return self._dispatch_direct(formatted)

    def send_approval_request(
        self, job: JobRecord, qa_summary: str
    ) -> NotifyResult:
        project_prefix = f"[{self.project_slug or job.project_id}] "
        formatted = (
            f"{project_prefix}APPROVAL REQUIRED — Job `{job.id}` ({job.job_type})\n"
            f"Status: {job.status} | QA Revisions: {job.qa_revisions}\n\n"
            f"QA Summary:\n{qa_summary}"
        )

        if self.mode == "mcp":
            raw = self._call_mcp(
                "send_approval_request",
                {"job": job.model_dump(mode="json"), "qa_summary": qa_summary},
            )
            return NotifyResult.model_validate(raw)

        return self._dispatch_direct(formatted)

    def health_check(self) -> HealthCheckResult:
        started = time.perf_counter()
        if self.mode == "mcp":
            res = self.mcp_bridge.health_check(self.connector_name) if self.mcp_bridge else HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="mcp",
                status="ERROR",
                detail="MCP bridge unavailable",
            )
            res.project_slug = self.project_slug
            return res

        tg_token, tg_chat_id = self._telegram_config()
        slack_url = self._slack_webhook()
        if tg_token and tg_chat_id:
            try:
                with httpx.Client(timeout=10.0) as client:
                    resp = client.get(f"https://api.telegram.org/bot{tg_token}/getMe")
                    resp.raise_for_status()
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="OK",
                    detail="Telegram Bot API verified",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )
            except Exception as exc:
                return HealthCheckResult(
                    component=self.connector_name,
                    category="connector",
                    mode="direct_api",
                    status="ERROR",
                    detail=f"Telegram check failed: {exc}",
                    latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                    project_slug=self.project_slug,
                )

        if slack_url:
            return HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="direct_api",
                status="OK",
                detail="Slack webhook configured",
                latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
                project_slug=self.project_slug,
            )

        return HealthCheckResult(
            component=self.connector_name,
            category="connector",
            mode="direct_api",
            status="ERROR",
            detail="Missing Telegram Bot token/chat_id and Slack webhook URL",
            latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
            project_slug=self.project_slug,
        )
