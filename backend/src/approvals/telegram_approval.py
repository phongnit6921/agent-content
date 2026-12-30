"""Telegram Bot Approval Channel (`/status`, `/approve`, `/revise`, `/reject`) via httpx."""

from __future__ import annotations

import time
from typing import Any

import httpx

from src.core.orchestrator import SEOOrchestrator
from src.models.orchestrator import OrchestratorJobStatus


class TelegramApprovalBot:
    """Lightweight long-polling Telegram approval controller strictly scoped to one `project_id`."""

    def __init__(
        self,
        *,
        orchestrator: SEOOrchestrator,
        project_slug_or_id: str,
        bot_token: str = "",
        allowed_chat_id: str = "",
    ) -> None:
        self.orchestrator = orchestrator
        self.project = orchestrator.project_service.get_project(project_slug_or_id)
        self.project_id = self.project.id
        self.project_slug = self.project.slug

        # Resolve per-project encrypted Telegram credentials first, falling back to env settings
        _mode, cfg, creds, _auto_pub = orchestrator.project_service.get_connector_runtime_config(
            self.project.id, "notify"
        )
        self.connector_mode = _mode
        self.bot_token = (
            bot_token.strip()
            or str(creds.get("telegram_bot_token") or "").strip()
            or orchestrator.settings.telegram_bot_token.strip()
        )
        self.allowed_chat_id = (
            allowed_chat_id.strip()
            or str(creds.get("telegram_chat_id") or cfg.get("telegram_chat_id") or "").strip()
            or orchestrator.settings.telegram_chat_id.strip()
        )
        self.sent_replies: list[dict[str, Any]] = []

    def handle_command_text(
        self, text: str, *, actor: str = "telegram_user"
    ) -> str:
        """Parse and execute a Telegram approval command strictly for `self.project_id`."""
        cleaned = (text or "").strip()
        if not cleaned:
            return "Lệnh rỗng. Dùng /status, /approve <job_id>, /revise <job_id> <ghi chú> hoặc /reject <job_id> [lý do]."

        parts = cleaned.split()
        cmd = parts[0].split("@", 1)[0].lower()

        try:
            if cmd in ("/start", "/help"):
                return (
                    f"SEO Agent Approval Bot — Project: {self.project_slug}\n"
                    "- /status : Xem các job đang chờ duyệt nội dung / chờ ảnh / sẵn sàng đẩy web\n"
                    "- /approve-content <job_id> : Bước 1 — Duyệt nội dung OK (mở khóa tạo ảnh)\n"
                    "- /approve-media <job_id> : Bước 2 — Xác nhận ảnh OK (mở khóa đẩy web)\n"
                    "- /approve <job_id> : Bước 3 — Đẩy WordPress Draft (yêu cầu đã duyệt ảnh)\n"
                    "- /revise <job_id> <ghi chú> : Đẩy ngược về Module 2 sửa lại\n"
                    "- /reject <job_id> [lý do] : Từ chối / hủy job"
                )

            if cmd in ("/status", "/pending"):
                jobs = self.orchestrator.store.list_jobs(self.project_id)
                pending = [
                    j
                    for j in jobs
                    if j.status
                    in (
                        OrchestratorJobStatus.AWAITING_APPROVAL,
                        OrchestratorJobStatus.AWAITING_MEDIA,
                        OrchestratorJobStatus.MEDIA_APPROVED,
                    )
                ]
                spent, limit = self.orchestrator.guardrails.get_daily_budget_status(
                    self.project_id
                )
                lines = [
                    f"[{self.project_slug}] Tổng jobs: {len(jobs)} | Cần duyệt: {len(pending)} | Budget hôm nay: ${spent:.2f}/${limit:.2f}"
                ]
                for j in pending[:10]:
                    score = f"{j.last_qa_score:.1f}" if j.last_qa_score is not None else "-"
                    lines.append(
                        f"- `{j.job_id}` ({j.slug}) [{j.status.value}] | QA={score} | rev={j.revision_count}/{j.max_revisions}"
                    )
                if not pending:
                    lines.append("Không có job nào đang chờ duyệt.")
                return "\n".join(lines)

            if cmd == "/approve-content":
                if len(parts) < 2:
                    return "Thiếu job_id. Cú pháp: /approve-content <job_id>"
                job_id = parts[1].strip()
                notes = " ".join(parts[2:]).strip()
                res = self.orchestrator.approve_content(
                    job_id,
                    project_slug_or_id=self.project_id,
                    actor=actor,
                    channel="telegram",
                    notes=notes,
                )
                return f"CONTENT APPROVED `{res.job.job_id}` -> Chuyển sang bước tạo ảnh (`{res.job.status.value}`)."

            if cmd == "/approve-media":
                if len(parts) < 2:
                    return "Thiếu job_id. Cú pháp: /approve-media <job_id>"
                job_id = parts[1].strip()
                notes = " ".join(parts[2:]).strip()
                res = self.orchestrator.approve_media(
                    job_id,
                    project_slug_or_id=self.project_id,
                    actor=actor,
                    channel="telegram",
                    notes=notes,
                )
                return f"MEDIA APPROVED `{res.job.job_id}` -> Sẵn sàng đẩy Web (`{res.job.status.value}`)."

            if cmd == "/approve":
                if len(parts) < 2:
                    return "Thiếu job_id. Cú pháp: /approve <job_id>"
                job_id = parts[1].strip()
                notes = " ".join(parts[2:]).strip()
                res = self.orchestrator.approve_job(
                    job_id,
                    project_slug_or_id=self.project_id,
                    mode="draft",
                    actor=actor,
                    channel="telegram",
                    notes=notes,
                )
                return (
                    f"APPROVED `{res.job.job_id}` ({self.project_slug})\n"
                    f"- WordPress: {res.cms_status} (#{res.cms_post_id})\n"
                    f"- Edit URL: {res.cms_edit_url}\n"
                    f"- Module 3 ChangeLog: {res.changelog_entry_id}"
                )

            if cmd == "/reject":
                if len(parts) < 2:
                    return "Thiếu job_id. Cú pháp: /reject <job_id> [lý do]"
                job_id = parts[1].strip()
                reason = " ".join(parts[2:]).strip()
                res = self.orchestrator.reject_job(
                    job_id,
                    reason=reason,
                    project_slug_or_id=self.project_id,
                    actor=actor,
                    channel="telegram",
                )
                return f"REJECTED `{res.job.job_id}` ({self.project_slug}). Lý do: {reason or 'Không ghi chú'}"

            if cmd == "/revise":
                if len(parts) < 3:
                    return "Cú pháp: /revise <job_id> <ghi chú sửa>"
                job_id = parts[1].strip()
                note = " ".join(parts[2:]).strip()
                res, _qa = self.orchestrator.request_revision(
                    job_id,
                    notes=[note],
                    project_slug_or_id=self.project_id,
                    actor=actor,
                    channel="telegram",
                    rerun=False,
                )
                return (
                    f"REVISION_REQUIRED `{res.job.job_id}` ({self.project_slug}). "
                    f"Ghi chú đã lưu cho Module 2: {note}"
                )

            return f"Lệnh không hỗ trợ: `{cmd}`. Dùng /help để xem hướng dẫn."
        except Exception as exc:
            return f"Không thể thực thi `{cmd}`: {exc}"

    def process_update(self, update: dict[str, Any]) -> tuple[int | None, str | None]:
        """Process one Telegram Update payload (with chat_id authorization check)."""
        update_id = update.get("update_id")
        message = update.get("message") or update.get("edited_message") or {}
        if not isinstance(message, dict):
            return (int(update_id) if update_id is not None else None), None

        chat = message.get("chat") or {}
        chat_id = str(chat.get("id") or "").strip()
        if self.allowed_chat_id and chat_id != self.allowed_chat_id:
            return (int(update_id) if update_id is not None else None), None

        text = str(message.get("text") or "").strip()
        if not text:
            return (int(update_id) if update_id is not None else None), None

        sender = message.get("from") or {}
        username = str(sender.get("username") or sender.get("id") or "telegram_user")
        reply = self.handle_command_text(text, actor=f"telegram:{username}")
        self.sent_replies.append({"chat_id": chat_id, "text": reply, "update_id": update_id})
        return (int(update_id) if update_id is not None else None), reply

    def _send_reply(self, chat_id: str, text: str) -> None:
        if not self.bot_token:
            return
        endpoint = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        with httpx.Client(timeout=15.0) as client:
            client.post(endpoint, json={"chat_id": chat_id, "text": text})

    def poll_once(self, *, offset: int | None = None, timeout: int = 10) -> tuple[int | None, list[str]]:
        """Poll Telegram `getUpdates` once; returns `(next_offset, replies)`."""
        if not self.bot_token:
            raise ValueError("Missing TELEGRAM_BOT_TOKEN for TelegramApprovalBot polling.")

        params: dict[str, Any] = {"timeout": timeout}
        if offset is not None:
            params["offset"] = offset
        endpoint = f"https://api.telegram.org/bot{self.bot_token}/getUpdates"

        with httpx.Client(timeout=float(timeout) + 10.0) as client:
            resp = client.get(endpoint, params=params)
            resp.raise_for_status()
            data = resp.json()

        next_offset = offset
        replies: list[str] = []
        for upd in data.get("result") or []:
            upd_id, reply = self.process_update(upd)
            if upd_id is not None:
                next_offset = upd_id + 1
            if reply is not None:
                chat_id = str(((upd.get("message") or {}).get("chat") or {}).get("id") or "")
                if chat_id:
                    self._send_reply(chat_id, reply)
                replies.append(reply)
        return next_offset, replies

    def run_polling(
        self,
        *,
        poll_interval: float = 2.0,
        max_polls: int | None = None,
    ) -> list[str]:
        """Run long-polling loop (supports `max_polls` cap for safe CLI/test exit)."""
        offset: int | None = None
        all_replies: list[str] = []
        count = 0
        while max_polls is None or count < max_polls:
            offset, replies = self.poll_once(offset=offset)
            all_replies.extend(replies)
            count += 1
            if max_polls is not None and count >= max_polls:
                break
            time.sleep(max(0.1, poll_interval))
        return all_replies
