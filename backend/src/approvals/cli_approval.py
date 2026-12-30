"""Interactive Rich CLI Approval Queue for jobs in `AWAITING_APPROVAL`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src.core.orchestrator import SEOOrchestrator
from src.models.orchestrator import (
    OrchestratorJobRecord,
    OrchestratorJobStatus,
    QACheckResult,
)


def render_job_review_panel(
    console: Console,
    job: OrchestratorJobRecord,
    qa_report: QACheckResult | None,
) -> None:
    """Display structured QA score breakdown, errors, hallucinations, and placeholders."""
    score_str = (f"{qa_report.overall_score:.1f}/100 ({qa_report.verdict})"
                 if qa_report and qa_report.overall_score is not None
                 else "Chưa chấm — cần hoàn tất kiểm tra dữ liệu/kỹ thuật")
    payload_path = job.metadata.get("final_payload_path", "(local artifact)")
    header_lines = [
        f"Job ID: [bold cyan]{job.job_id}[/bold cyan] | Source: [bold]{job.source_type}[/bold]",
        f"Slug: [bold]{job.slug}[/bold] | URL: {job.target_url}",
        f"Revisions: {job.revision_count}/{job.max_revisions} | Overall QA: [bold green]{score_str}[/bold green]",
        f"Payload File: {payload_path}",
    ]
    if qa_report and qa_report.judge_provider:
        header_lines.append(
            f"QA Judge: {qa_report.judge_provider} / {qa_report.judge_model}"
            + (" [fallback]" if qa_report.fallback_used else "")
        )

    console.print(
        Panel.fit(
            "\n".join(header_lines),
            title=f"Review Gate — {job.project_slug}",
            border_style="yellow",
        )
    )

    if qa_report is None:
        return

    score_tbl = Table(title="QA 4-Axis Rubric Breakdown", show_lines=True)
    score_tbl.add_column("Trục đánh giá", style="bold")
    score_tbl.add_column("Điểm (0-100)", justify="right")
    for axis, label in (
        ("fact_accuracy", "Fact Accuracy (35%)"),
        ("eeat_info_gain", "E-E-A-T & Info Gain (25%)"),
        ("geo_structure", "GEO / AEO Structure (20%)"),
        ("brand_voice", "Brand Voice (20%)"),
    ):
        val = qa_report.scores.get(axis, 0.0)
        score_tbl.add_row(label, f"{val:.1f}")
    console.print(score_tbl)

    if qa_report.summary_for_human:
        console.print(
            Panel.fit(
                qa_report.summary_for_human,
                title="Tóm tắt cho người duyệt (QA Summary)",
                border_style="cyan",
            )
        )

    if qa_report.placeholders_found:
        console.print(
            Panel.fit(
                "\n".join(f"- {p}" for p in qa_report.placeholders_found),
                title=f"Danh sách [CẦN BỔ SUNG] ({len(qa_report.placeholders_found)})",
                border_style="yellow",
            )
        )

    if qa_report.hard_errors:
        console.print(
            Panel.fit(
                "\n".join(f"- {e}" for e in qa_report.hard_errors),
                title="Hard Errors (Stage 19)",
                border_style="red",
            )
        )

    if qa_report.hallucination_flags:
        console.print(
            Panel.fit(
                "\n".join(
                    f"- [{f.get('section_heading', 'Body')}] {f.get('claim_in_article', '')} -> {f.get('issue', '')}"
                    for f in qa_report.hallucination_flags
                ),
                title="Hallucination Flags",
                border_style="red",
            )
        )


def run_cli_review_session(
    orchestrator: SEOOrchestrator,
    project_slug_or_id: str,
    *,
    console: Console | None = None,
    prompt_fn: Callable[[str], str] | None = None,
    actor: str = "human_cli",
) -> dict[str, Any]:
    """Run an interactive CLI approval session for all jobs in `AWAITING_APPROVAL`."""
    con = console or Console()
    ask = prompt_fn or input

    project = orchestrator.project_service.get_project(project_slug_or_id)
    pending = orchestrator.store.list_jobs(
        project.id,
        statuses=[
            OrchestratorJobStatus.AWAITING_APPROVAL,
            OrchestratorJobStatus.AWAITING_MEDIA,
            OrchestratorJobStatus.MEDIA_APPROVED,
        ],
    )
    summary: dict[str, Any] = {
        "project_slug": project.slug,
        "reviewed": 0,
        "approved": [],
        "revised": [],
        "rejected": [],
        "skipped": [],
    }

    if not pending:
        con.print(
            f"[yellow]Không có job nào đang ở trạng thái AWAITING_APPROVAL cho dự án '{project.slug}'.[/yellow]"
        )
        return summary

    con.print(
        f"[bold cyan]Có {len(pending)} job đang chờ duyệt cho dự án '{project.slug}'.[/bold cyan]"
    )

    for job in pending:
        qa_report = orchestrator.load_latest_qa_report(job)
        render_job_review_panel(con, job, qa_report)

        if job.status == OrchestratorJobStatus.AWAITING_APPROVAL:
            prompt_msg = "Bước 1 (Duyệt nội dung) — [A]pprove Content (-> Tạo ảnh) / [R]evise / [X] Reject / [S]kip / [Q]uit: "
        elif job.status == OrchestratorJobStatus.AWAITING_MEDIA:
            prompt_msg = "Bước 2 (Duyệt ảnh) — [A]pprove Media (-> Sẵn sàng đẩy Web) / [R]evise / [X] Reject / [S]kip / [Q]uit: "
        else:
            prompt_msg = "Bước 3 (Đẩy Web) — [A]pprove Push (WP Draft) / [R]evise / [X] Reject / [S]kip / [Q]uit: "

        choice = ask(prompt_msg).strip().lower()

        if choice in ("q", "quit"):
            break
        if choice in ("a", "approve"):
            if job.status == OrchestratorJobStatus.AWAITING_APPROVAL:
                res = orchestrator.approve_content(
                    job.job_id,
                    project_slug_or_id=project.id,
                    actor=actor,
                    channel="cli",
                )
                summary["reviewed"] += 1
                summary["approved"].append(job.job_id)
                con.print(
                    f"[bold green]CONTENT APPROVED[/bold green] {job.job_id} -> "
                    f"Chuyển sang bước tạo ảnh ({res.job.status.value})"
                )
            elif job.status == OrchestratorJobStatus.AWAITING_MEDIA:
                res = orchestrator.approve_media(
                    job.job_id,
                    project_slug_or_id=project.id,
                    actor=actor,
                    channel="cli",
                )
                summary["reviewed"] += 1
                summary["approved"].append(job.job_id)
                con.print(
                    f"[bold green]MEDIA APPROVED[/bold green] {job.job_id} -> "
                    f"Sẵn sàng đẩy web ({res.job.status.value})"
                )
            else:
                res = orchestrator.approve_job(
                    job.job_id,
                    project_slug_or_id=project.id,
                    mode="draft",
                    actor=actor,
                    channel="cli",
                )
                summary["reviewed"] += 1
                summary["approved"].append(job.job_id)
                con.print(
                    f"[bold green]APPROVED[/bold green] {job.job_id} -> "
                    f"WP {res.cms_status} (#{res.cms_post_id}) | ChangeLog: {res.changelog_entry_id}"
                )
        elif choice in ("r", "revise"):
            note_text = ask("Nhập ghi chú yêu cầu AI (Module 2) sửa lại: ").strip()
            if not note_text:
                note_text = "Cải thiện độ sâu nội dung và kiểm tra lại thông số theo FactSheet."
            res, _qa = orchestrator.request_revision(
                job.job_id,
                notes=[note_text],
                project_slug_or_id=project.id,
                actor=actor,
                channel="cli",
                rerun=False,
            )
            summary["reviewed"] += 1
            summary["revised"].append(job.job_id)
            con.print(
                f"[bold yellow]REVISION_REQUIRED[/bold yellow] {res.job.job_id} — "
                "Chạy `orchestrate --project ... --job-id ...` để AI sửa lại."
            )
        elif choice in ("x", "reject"):
            reason = ask("Lý do từ chối (tùy chọn): ").strip()
            orchestrator.reject_job(
                job.job_id,
                reason=reason,
                project_slug_or_id=project.id,
                actor=actor,
                channel="cli",
            )
            summary["reviewed"] += 1
            summary["rejected"].append(job.job_id)
            con.print(f"[bold red]REJECTED[/bold red] {job.job_id}")
        else:
            summary["skipped"].append(job.job_id)
            con.print(f"[dim]Đã bỏ qua {job.job_id}.[/dim]")

    return summary
