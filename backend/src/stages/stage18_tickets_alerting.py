"""Stage 18: Feedback-Loop Action Tickets, Dual-AI Executive Summary & Telegram/Slack Alerting."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from src.clients.notify_client import NotifyConnector
from src.core.cannibalization_engine import evaluate_monitoring_cannibalization_cluster
from src.models.connectors import NotifyResult
from src.models.inventory import InventoryArtifact
from src.models.monitoring import (
    ActionTicket,
    ActionTicketsArtifact,
    ChangeLogImpactSummary,
    CompetitorWatchSummary,
    ExecutiveSummaryLLMResponse,
    PerformanceSnapshotArtifact,
    TechAuditArtifact,
    TicketPriority,
)
from src.models.roadmap import RoadmapArtifact
from src.models.topical_map import TopicalMapDraft
from src.prompts import load_prompt_template
from src.stages.content_common import atomic_write_text
from src.stages.monitoring_common import MonitoringRuntime
from src.stages.strategy_common import ARTIFACT_INVENTORY, ARTIFACT_TOPICAL_MAP_DRAFT
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.text_norm import normalize_url

_PRIORITY_ORDER: dict[TicketPriority, int] = {
    "P0_URGENT": 0,
    "P1_HIGH": 1,
    "P2_MEDIUM": 2,
}

MAX_REFRESH_TICKETS = 10
MAX_COMPETITOR_GAP_TICKETS = 5


@dataclass
class Stage18Result:
    """Structured result of Stage 18 ticket generation, weekly report & alerting."""

    tickets_artifact: ActionTicketsArtifact
    tickets_path: Path
    report_path: Path
    executive_summary: ExecutiveSummaryLLMResponse
    urgent_alert: NotifyResult | None = None
    weekly_alert: NotifyResult | None = None


def generate_action_tickets(
    *,
    project_id: str,
    project_slug: str,
    domain: str,
    created_date: str,
    perf_snapshot: PerformanceSnapshotArtifact | None = None,
    tech_audit: TechAuditArtifact | None = None,
    changelog_summary: ChangeLogImpactSummary | None = None,
    competitor_summary: CompetitorWatchSummary | None = None,
    max_refresh_tickets: int = MAX_REFRESH_TICKETS,
    business_name: str = "",
    central_entity: str = "",
    inventory: InventoryArtifact | None = None,
    roadmap: RoadmapArtifact | None = None,
) -> ActionTicketsArtifact:
    """Deterministically generate prioritized `ActionTicket` items for Module 1 / Dev."""
    raw_tickets: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    def _add_ticket(
        *,
        url: str,
        action: str,
        priority: TicketPriority,
        reason: str,
        metrics: dict[str, Any],
    ) -> None:
        key = (action, str(metrics.get("incident_id") or normalize_url(url) or url.strip().lower()))
        if key in seen_keys:
            return
        seen_keys.add(key)
        raw_tickets.append(
            {
                "url": url,
                "suggested_action": action,
                "priority": priority,
                "reason": reason,
                "supporting_metrics": metrics,
            }
        )

    # 1. REFRESH tickets from Stage 14 (CRITICAL_DROP, CONTENT_DECAY, QUICK_WIN -> Top 10)
    tech_blocked_urls = {
        normalize_url(issue.url)
        for issue in (tech_audit.issues if tech_audit else [])
        if issue.severity in ("CRITICAL", "HIGH") and issue.check_status == "FAIL"
        and issue.category in ("HTTP_ERROR", "REDIRECT_CHAIN", "INDEXABILITY")
    }
    if perf_snapshot is not None and perf_snapshot.comparison_status != "QUERY_ONLY_CSV":
        allow_decay = perf_snapshot.comparison_status in ("OK", "TRUNCATED_SAMPLE")
        refresh_candidates: list[tuple[int, float, int, int, Any, str]] = []
        for item in perf_snapshot.urls:
            if normalize_url(item.url) in tech_blocked_urls:
                continue  # Technical remediation precedes content rewriting.
            all_flags = [item.flag, *item.secondary_flags]
            if allow_decay and "CRITICAL_DROP" in all_flags:
                rank_bucket = 0
                matched_flag = "CRITICAL_DROP"
            elif allow_decay and "CONTENT_DECAY" in all_flags:
                rank_bucket = 1
                matched_flag = "CONTENT_DECAY"
            elif "QUICK_WIN" in all_flags:
                rank_bucket = 2
                matched_flag = "QUICK_WIN"
            else:
                continue
            ga4_conv = item.ga4_conversions or 0
            refresh_candidates.append(
                (
                    rank_bucket,
                    item.clicks_change_pct,
                    -ga4_conv,
                    -max(item.prev_clicks, item.current_impressions // 20),
                    item,
                    matched_flag,
                )
            )

        refresh_candidates.sort(key=lambda row: (row[0], row[1], row[2], row[3], row[4].url))
        for _bucket, _chg, _conv, _vol, item, matched_flag in refresh_candidates[:max_refresh_tickets]:
            if matched_flag == "CRITICAL_DROP":
                prio: TicketPriority = "P0_URGENT"
                reason = (
                    f"CRITICAL_DROP: Clicks giảm {item.clicks_change_pct:+.1f}% "
                    f"({item.prev_clicks} -> {item.current_clicks}), "
                    f"vị trí thay đổi {item.pos_delta:+.1f}."
                )
            elif matched_flag == "CONTENT_DECAY":
                prio = "P1_HIGH"
                reason = (
                    f"CONTENT_DECAY: Clicks {item.clicks_change_pct:+.1f}% "
                    f"({item.prev_clicks} -> {item.current_clicks}), "
                    f"pos {item.prev_avg_pos:.1f} -> {item.current_avg_pos:.1f}."
                )
            else:
                prio = "P2_MEDIUM"
                reason = (
                    f"QUICK_WIN: Vị trí TB {item.current_avg_pos:.1f} với "
                    f"{item.current_impressions} impressions nhưng CTR chỉ {item.current_ctr * 100:.2f}%."
                )

            _add_ticket(
                url=item.url,
                action="REFRESH",
                priority=prio,
                reason=reason,
                metrics={
                    "flag": matched_flag,
                    "current_clicks": item.current_clicks,
                    "prev_clicks": item.prev_clicks,
                    "clicks_change_pct": item.clicks_change_pct,
                    "current_impressions": item.current_impressions,
                    "current_avg_pos": item.current_avg_pos,
                    "prev_avg_pos": item.prev_avg_pos,
                    "pos_delta": item.pos_delta,
                    "current_ctr": item.current_ctr,
                    "ga4_sessions": item.ga4_sessions,
                    "ga4_conversions": item.ga4_conversions,
                    "is_core_or_pillar": item.is_core_or_pillar,
                },
            )

        # 2. 4-Layer Guarded Cannibalization tickets (`MERGE` vs `CANNIBALIZATION_REVIEW` vs `SKIP` — `F14`)
        for cluster in perf_snapshot.cannibalization_clusters:
            competing = list(cluster.get("competing_urls") or [])
            if any(normalize_url(u) in tech_blocked_urls for u in competing):
                continue
            if len(competing) < 2:
                continue
            total_impr = int(cluster.get("total_impressions") or 0)
            query_str = str(cluster.get("query") or "")
            eval_res = evaluate_monitoring_cannibalization_cluster(
                query=query_str,
                competing_urls=[str(u) for u in competing],
                total_impressions=total_impr,
                domain=domain,
                business_name=business_name,
                project_slug=project_slug,
                central_entity=central_entity,
                inventory=inventory,
                roadmap=roadmap,
            )
            if eval_res.decision == "SKIP":
                continue
            _add_ticket(
                url=eval_res.primary_url,
                action=eval_res.decision,
                priority=eval_res.priority,
                reason=eval_res.reason,
                metrics={
                    "query": query_str,
                    "total_impressions": total_impr,
                    "competing_urls": competing,
                    "cannibal_urls": eval_res.cannibal_urls,
                    "url_shares": cluster.get("url_shares") or {},
                    "guard_layer": eval_res.guard_layer,
                    "page_types": eval_res.page_types,
                },
            )

    # 3. FIX_TECH tickets from Stage 15 (CRITICAL / HIGH issues)
    if tech_audit is not None:
        grouped_ids = set()
        for incident in tech_audit.incidents:
            if incident.severity not in ("CRITICAL", "HIGH"):
                continue
            _add_ticket(url=incident.affected_urls[0], action="FIX_TECH",
                priority="P0_URGENT" if incident.severity == "CRITICAL" else "P1_HIGH",
                reason=f"[{incident.rule_id}] {incident.affected_count} URL cùng loại lỗi. {incident.detail}",
                metrics={"incident_id": incident.incident_id, "affected_urls": incident.affected_urls,
                         "finding_ids": incident.finding_ids, "cause_status": incident.cause_status})
            grouped_ids.update(incident.finding_ids)
        for issue in tech_audit.issues:
            if issue.severity not in ("CRITICAL", "HIGH") or issue.check_status != "FAIL" or issue.finding_id and issue.finding_id in grouped_ids:
                continue
            tech_prio: TicketPriority = "P0_URGENT" if issue.severity == "CRITICAL" else "P1_HIGH"
            _add_ticket(
                url=issue.url,
                action="FIX_TECH",
                priority=tech_prio,
                reason=f"[{issue.category}] {issue.detail}",
                metrics={
                    "severity": issue.severity,
                    "category": issue.category,
                    "detail": issue.detail,
                    "recommendation": issue.recommendation,
                },
            )

    # 4. Change Log follow-up tickets (NEGATIVE -> REFRESH, NOT_INDEXED -> FIX_TECH)
    if changelog_summary is not None:
        for rep in changelog_summary.all_latest_reports:
            if rep.verdict == "NOT_INDEXED":
                _add_ticket(
                    url=rep.url,
                    action="FIX_TECH",
                    priority="P1_HIGH",
                    reason=(
                        f"URL chưa được index sau mốc {rep.evaluation_milestone} "
                        f"(triển khai ngày {rep.deployed_date}, 0 impressions)."
                    ),
                    metrics={
                        "entry_id": rep.entry_id,
                        "action_type": rep.action_type,
                        "milestone": rep.evaluation_milestone,
                        "deployed_date": rep.deployed_date,
                        "verdict": rep.verdict,
                    },
                )
            elif rep.verdict == "NEGATIVE":
                _add_ticket(
                    url=rep.url,
                    action="REFRESH",
                    priority="P1_HIGH",
                    reason=(
                        f"Bản {rep.action_type} đạt kết quả NEGATIVE ở mốc {rep.evaluation_milestone}: "
                        f"clicks {rep.clicks_change_pct:+.1f}% so với baseline ({rep.baseline_clicks_28d} -> {rep.current_clicks_28d})."
                    ),
                    metrics={
                        "entry_id": rep.entry_id,
                        "action_type": rep.action_type,
                        "milestone": rep.evaluation_milestone,
                        "baseline_clicks_28d": rep.baseline_clicks_28d,
                        "current_clicks_28d": rep.current_clicks_28d,
                        "clicks_change_pct": rep.clicks_change_pct,
                        "verdict": rep.verdict,
                    },
                )

    # 5. NEW_COMPETITOR_GAP tickets from Stage 17 new URLs
    if competitor_summary is not None:
        gap_count = 0
        for diff in competitor_summary.diffs:
            for idx, new_url in enumerate(diff.new_urls_detected):
                if gap_count >= MAX_COMPETITOR_GAP_TICKETS:
                    break
                topic = (
                    diff.inferred_new_topics[idx]
                    if idx < len(diff.inferred_new_topics)
                    else ""
                )
                _add_ticket(
                    url=new_url,
                    action="NEW_COMPETITOR_GAP",
                    priority="P2_MEDIUM",
                    reason=(
                        f"Đối thủ {diff.competitor_domain} vừa đăng bài mới"
                        + (f" về chủ đề '{topic}'." if topic else ".")
                    ),
                    metrics={
                        "competitor_domain": diff.competitor_domain,
                        "inferred_topic": topic,
                        "scan_date": diff.scan_date,
                    },
                )
                gap_count += 1

    # Sort & assign deterministic ticket IDs
    raw_tickets.sort(
        key=lambda t: (
            _PRIORITY_ORDER.get(t["priority"], 9),
            t["suggested_action"],
            t["url"],
        )
    )
    compact_date = created_date.replace("-", "")
    tickets: list[ActionTicket] = [
        ActionTicket(
            ticket_id=f"tkt_{compact_date}_{seq:03d}",
            project_id=project_id,
            created_date=created_date,
            url=item["url"],
            suggested_action=item["suggested_action"],
            priority=item["priority"],
            reason=item["reason"],
            supporting_metrics=item["supporting_metrics"],
            status="OPEN",
        )
        for seq, item in enumerate(raw_tickets, start=1)
    ]

    summary_counts: dict[str, int] = {
        "TOTAL": len(tickets),
        "P0_URGENT": sum(1 for t in tickets if t.priority == "P0_URGENT"),
        "P1_HIGH": sum(1 for t in tickets if t.priority == "P1_HIGH"),
        "P2_MEDIUM": sum(1 for t in tickets if t.priority == "P2_MEDIUM"),
        "REFRESH": sum(1 for t in tickets if t.suggested_action == "REFRESH"),
        "MERGE": sum(1 for t in tickets if t.suggested_action == "MERGE"),
        "CANNIBALIZATION_REVIEW": sum(
            1 for t in tickets if t.suggested_action == "CANNIBALIZATION_REVIEW"
        ),
        "FIX_TECH": sum(1 for t in tickets if t.suggested_action == "FIX_TECH"),
        "NEW_COMPETITOR_GAP": sum(
            1 for t in tickets if t.suggested_action == "NEW_COMPETITOR_GAP"
        ),
    }

    return ActionTicketsArtifact(
        project_id=project_id,
        project_slug=project_slug,
        domain=domain,
        created_date=created_date,
        summary_counts=summary_counts,
        tickets=tickets,
    )


def _render_weekly_report_markdown(
    *,
    project_name: str,
    project_slug: str,
    project_id: str,
    domain: str,
    report_date: str,
    perf_snapshot: PerformanceSnapshotArtifact | None,
    tech_audit: TechAuditArtifact | None,
    changelog_summary: ChangeLogImpactSummary | None,
    competitor_summary: CompetitorWatchSummary | None,
    tickets_artifact: ActionTicketsArtifact,
    summary: ExecutiveSummaryLLMResponse,
) -> str:
    lines: list[str] = [
        f"# Báo Cáo Giám Sát SEO Tuần — {project_name} ({report_date})",
        "",
        f"- **Project**: `{project_slug}` (`{project_id}`)",
        f"- **Domain**: {domain}",
        "- **Chế độ an toàn**: `READ-ONLY` (chỉ đọc dữ liệu & xuất khuyến nghị/ticket, không tự ý sửa CMS/server)",
        "",
        "## 1. Executive Summary",
        "",
        summary.executive_overview,
        "",
        f"> **Đánh giá rủi ro:** {summary.risk_assessment}",
        "",
        "### 3 Việc Cần Làm Ngay Trong Tuần",
        "",
    ]
    for idx, act in enumerate(summary.top_3_actions[:3], start=1):
        lines.append(f"{idx}. {act}")

    lines.extend(["", "### Giả Thuyết Nguyên Nhân (Root-Cause Hypotheses)", ""])
    for hyp in summary.root_cause_hypotheses:
        lines.append(f"- {hyp}")

    # Section 2: GSC / GA4 Performance
    lines.extend(["", "## 2. Hiệu Suất GSC & GA4 (Stage 14)", ""])
    if perf_snapshot is not None:
        lines.extend(
            [
                f"- Khung so sánh (`{perf_snapshot.compare_mode}`): "
                f"`{perf_snapshot.current_start_date} → {perf_snapshot.current_end_date}` vs "
                f"`{perf_snapshot.prev_start_date} → {perf_snapshot.prev_end_date}`",
                f"- **Tổng Clicks**: {perf_snapshot.total_current_clicks:,} vs {perf_snapshot.total_prev_clicks:,} "
                f"(**{perf_snapshot.site_clicks_change_pct:+.2f}%**)",
                f"- **Tổng Impressions**: {perf_snapshot.total_current_impressions:,} vs {perf_snapshot.total_prev_impressions:,}",
                f"- **Phân bổ cờ**: {perf_snapshot.flag_counts}",
                "",
            ]
        )
        declining = [
            u
            for u in perf_snapshot.urls
            if u.flag in ("CRITICAL_DROP", "CONTENT_DECAY", "CANNIBALIZATION", "QUICK_WIN")
        ][:10]
        if declining:
            lines.extend(
                [
                    "| URL | Flag | Clicks (Curr/Prev) | Δ Clicks | Avg Pos (Curr/Prev) | CTR | GA4 Conv |",
                    "| --- | :---: | ---: | ---: | ---: | ---: | ---: |",
                ]
            )
            for u in declining:
                conv_str = str(u.ga4_conversions) if u.ga4_conversions is not None else "-"
                lines.append(
                    f"| {u.url} | `{u.flag}` | {u.current_clicks}/{u.prev_clicks} | "
                    f"{u.clicks_change_pct:+.1f}% | {u.current_avg_pos:.1f}/{u.prev_avg_pos:.1f} | "
                    f"{u.current_ctr * 100:.2f}% | {conv_str} |"
                )
    else:
        lines.append("_Không có dữ liệu Stage 14 trong lần chạy này._")

    # Section 3: Technical Audit & CWV
    lines.extend(["", "## 3. Technical SEO Audit & Core Web Vitals (Stage 15)", ""])
    if tech_audit is not None:
        lines.extend(
            [
                f"- **URLs đã crawl**: {tech_audit.crawled_url_count} (Sitemap: {tech_audit.sitemap_url_count})",
                f"- **Phân bổ lỗi**: {tech_audit.severity_counts}",
                "",
            ]
        )
        if tech_audit.issues:
            lines.extend(
                [
                    "| Severity | Category | URL | Chi tiết | Khuyến nghị |",
                    "| :---: | :---: | --- | --- | --- |",
                ]
            )
            for issue in tech_audit.issues[:15]:
                lines.append(
                    f"| `{issue.severity}` | `{issue.category}` | {issue.url} | "
                    f"{issue.detail} | {issue.recommendation} |"
                )
        else:
            lines.append("_Không phát hiện lỗi kỹ thuật nào._")

        if tech_audit.cwv_records:
            lines.extend(
                [
                    "",
                    "### Core Web Vitals (Mobile)",
                    "",
                    "| URL | Score | LCP (ms) | INP (ms) | CLS | Status |",
                    "| --- | ---: | ---: | ---: | ---: | :---: |",
                ]
            )
            for rec in tech_audit.cwv_records:
                inp_s = f"{rec.inp_ms:.0f}" if rec.inp_ms is not None else "-"
                lines.append(
                    f"| {rec.url} | {rec.performance_score}/100 | {rec.lcp_ms:.0f} | "
                    f"{inp_s} | {rec.cls:.3f} | `{rec.status}` |"
                )
    else:
        lines.append("_Không có dữ liệu Stage 15 trong lần chạy này._")

    # Section 4: Change Log Impact
    lines.extend(["", "## 4. Change Log & Đánh Giá Hiệu Quả 14/30/60 Ngày (Stage 16)", ""])
    if changelog_summary is not None and changelog_summary.all_latest_reports:
        lines.extend(
            [
                f"- Tổng số mục theo dõi: **{changelog_summary.total_tracked_entries}** | Phân bổ: {changelog_summary.verdict_counts}",
                "",
                "| Entry ID | Action | Milestone | URL | Baseline → Current Clicks | Verdict |",
                "| --- | :---: | :---: | --- | ---: | :---: |",
            ]
        )
        for rep in changelog_summary.all_latest_reports[:15]:
            lines.append(
                f"| `{rep.entry_id}` | `{rep.action_type}` | `{rep.evaluation_milestone}` | "
                f"{rep.url} | {rep.baseline_clicks_28d} → {rep.current_clicks_28d} ({rep.clicks_change_pct:+.1f}%) | "
                f"`{rep.verdict}` |"
            )
    else:
        lines.append("_Chưa có mục Change Log nào chạm mốc đánh giá 14D/30D/60D._")

    # Section 5: Competitor Radar
    lines.extend(["", "## 5. Radar Sitemap Đối Thủ (Stage 17)", ""])
    if competitor_summary is not None and competitor_summary.diffs:
        for diff in competitor_summary.diffs:
            lines.append(
                f"- **{diff.competitor_domain}** (Tổng URL: {diff.total_urls_current}, "
                f"so với: `{diff.prev_scan_date or 'baseline mới'}`): "
                f"**+{len(diff.new_urls_detected)} mới**, **-{len(diff.removed_urls_detected)} gỡ bỏ**"
            )
            if diff.inferred_new_topics:
                lines.append(f"  - Chủ đề mới phát hiện: {', '.join(diff.inferred_new_topics[:8])}")
    else:
        lines.append("_Chưa khai báo `competitor_domains` hoặc chưa có biến động mới._")

    # Section 6: Action Tickets
    lines.extend(["", "## 6. Action Tickets Đẩy Về Module 1 / Dev (Stage 18)", ""])
    if tickets_artifact.tickets:
        lines.extend(
            [
                "| Ticket ID | Priority | Action | URL | Lý do | Status |",
                "| --- | :---: | :---: | --- | --- | :---: |",
            ]
        )
        for t in tickets_artifact.tickets:
            lines.append(
                f"| `{t.ticket_id}` | `{t.priority}` | `{t.suggested_action}` | "
                f"{t.url} | {t.reason} | `{t.status}` |"
            )
    else:
        lines.append("_Không có Action Ticket mới trong kỳ này._")

    lines.append("")
    return "\n".join(lines)


def _collect_urgent_alert_triggers(
    perf_snapshot: PerformanceSnapshotArtifact | None,
    tech_audit: TechAuditArtifact | None,
) -> list[str]:
    triggers: list[str] = []
    if perf_snapshot is not None:
        if perf_snapshot.site_critical_drop:
            triggers.append(
                f"SITE CRITICAL DROP: Tổng clicks giảm {perf_snapshot.site_clicks_change_pct:+.1f}% "
                f"({perf_snapshot.total_prev_clicks} -> {perf_snapshot.total_current_clicks})."
            )
        for u in perf_snapshot.urls:
            if u.flag == "CRITICAL_DROP":
                triggers.append(
                    f"CRITICAL_DROP: {u.url} ({u.clicks_change_pct:+.1f}% clicks, "
                    f"{u.prev_clicks} -> {u.current_clicks})."
                )
    if tech_audit is not None:
        for issue in tech_audit.issues:
            if issue.severity == "CRITICAL" and issue.category in ("HTTP_ERROR", "INDEXABILITY"):
                triggers.append(f"TECH CRITICAL [{issue.category}]: {issue.url} — {issue.detail}")
    return triggers


def run_stage18_tickets_alerting(
    runtime: MonitoringRuntime,
    *,
    report_date: date | None = None,
    perf_snapshot: PerformanceSnapshotArtifact | None = None,
    tech_audit: TechAuditArtifact | None = None,
    changelog_summary: ChangeLogImpactSummary | None = None,
    competitor_summary: CompetitorWatchSummary | None = None,
    send_notifications: bool = True,
) -> Stage18Result:
    """Execute Stage 18: generate ActionTickets, Dual-AI Weekly Report, and Alerting."""
    as_of = report_date or date.today()
    as_of_str = as_of.isoformat()
    source_ctx = runtime.load_source_context()
    business_name = source_ctx.business_name or runtime.project.name
    roadmap = runtime.load_roadmap_if_exists()
    inv_path = runtime.workspace_dir / ARTIFACT_INVENTORY
    inventory: InventoryArtifact | None = None
    if inv_path.is_file():
        try:
            loaded_inv = read_json_artifact(InventoryArtifact, inv_path)
            runtime.enforce_project_isolation(loaded_inv.project_id, ARTIFACT_INVENTORY)
            inventory = loaded_inv
        except Exception:
            inventory = None

    central_entity = ""
    draft_path = runtime.workspace_dir / ARTIFACT_TOPICAL_MAP_DRAFT
    if draft_path.is_file():
        try:
            loaded_draft = read_json_artifact(TopicalMapDraft, draft_path)
            runtime.enforce_project_isolation(
                loaded_draft.project_id, ARTIFACT_TOPICAL_MAP_DRAFT
            )
            central_entity = loaded_draft.central_entity
        except Exception:
            central_entity = ""

    # 1. Deterministic Action Tickets (with 4-layer cannibalization guards)
    tickets_artifact = generate_action_tickets(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain=source_ctx.domain,
        created_date=as_of_str,
        perf_snapshot=perf_snapshot,
        tech_audit=tech_audit,
        changelog_summary=changelog_summary,
        competitor_summary=competitor_summary,
        business_name=business_name,
        central_entity=central_entity,
        inventory=inventory,
        roadmap=roadmap,
    )
    tickets_path = runtime.tickets_dir / f"{as_of_str}_action_tickets.json"
    write_json_artifact(tickets_artifact, tickets_path)

    # 2. Dual-AI Executive Summary (`stage18_executive_summary` via AIRouter)
    system_prompt, user_template = load_prompt_template("stage18_executive_summary.txt")

    top_declining_lines = (
        "\n".join(
            f"- {u.url} [{u.flag}]: clicks {u.prev_clicks}->{u.current_clicks} ({u.clicks_change_pct:+.1f}%), "
            f"pos {u.prev_avg_pos:.1f}->{u.current_avg_pos:.1f}"
            for u in (perf_snapshot.urls if perf_snapshot else [])
            if u.flag in ("CRITICAL_DROP", "CONTENT_DECAY", "CANNIBALIZATION")
        )[:1500]
        or "(Không có URL tụt top nổi bật)"
    )
    top_tech_lines = (
        "\n".join(
            f"- [{i.severity}][{i.category}] {i.url}: {i.detail}"
            for i in (tech_audit.issues if tech_audit else [])
            if i.severity in ("CRITICAL", "HIGH")
        )[:1500]
        or "(Không có lỗi kỹ thuật CRITICAL/HIGH)"
    )
    cwv_lines = (
        "\n".join(
            f"- {r.url}: score={r.performance_score}, LCP={r.lcp_ms:.0f}ms, CLS={r.cls:.3f} [{r.status}]"
            for r in (tech_audit.cwv_records if tech_audit else [])
        )
        or "(Không đo CWV)"
    )
    changelog_lines = (
        "\n".join(
            f"- {r.url} ({r.action_type} @ {r.evaluation_milestone}): "
            f"{r.baseline_clicks_28d}->{r.current_clicks_28d} clicks [{r.verdict}]"
            for r in (changelog_summary.all_latest_reports if changelog_summary else [])[:10]
        )
        or "(Chưa có dữ liệu Change Log đạt mốc)"
    )
    comp_lines = (
        "\n".join(
            f"- {d.competitor_domain}: +{len(d.new_urls_detected)} URL mới "
            f"(Chủ đề: {', '.join(d.inferred_new_topics[:5]) or 'chưa có mới'})"
            for d in (competitor_summary.diffs if competitor_summary else [])
        )
        or "(Không có đối thủ được cấu hình)"
    )

    user_prompt = user_template.format(
        business_name=business_name,
        project_slug=runtime.project.slug,
        domain=source_ctx.domain,
        report_date=as_of_str,
        compare_mode=perf_snapshot.compare_mode if perf_snapshot else "prev",
        total_current_clicks=perf_snapshot.total_current_clicks if perf_snapshot else 0,
        total_prev_clicks=perf_snapshot.total_prev_clicks if perf_snapshot else 0,
        site_clicks_change_pct=perf_snapshot.site_clicks_change_pct if perf_snapshot else 0.0,
        total_current_impressions=perf_snapshot.total_current_impressions if perf_snapshot else 0,
        total_prev_impressions=perf_snapshot.total_prev_impressions if perf_snapshot else 0,
        site_critical_drop=perf_snapshot.site_critical_drop if perf_snapshot else False,
        flag_counts=perf_snapshot.flag_counts if perf_snapshot else {},
        top_declining_urls=top_declining_lines,
        crawled_url_count=tech_audit.crawled_url_count if tech_audit else 0,
        tech_issue_count=len(tech_audit.issues) if tech_audit else 0,
        tech_severity_counts=tech_audit.severity_counts if tech_audit else {},
        top_tech_issues=top_tech_lines,
        cwv_summary=cwv_lines,
        changelog_verdicts=changelog_summary.verdict_counts if changelog_summary else {},
        changelog_details=changelog_lines,
        competitor_summary=comp_lines,
        ticket_total=tickets_artifact.summary_counts.get("TOTAL", 0),
        ticket_summary=tickets_artifact.summary_counts,
    )

    summary_res, usage = runtime.ai_router.call_structured_with_usage(
        task_name="stage18_executive_summary",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=ExecutiveSummaryLLMResponse,
        project_id=runtime.project.id,
        job_id=runtime.job_id,
    )

    report_md = _render_weekly_report_markdown(
        project_name=business_name,
        project_slug=runtime.project.slug,
        project_id=runtime.project.id,
        domain=source_ctx.domain,
        report_date=as_of_str,
        perf_snapshot=perf_snapshot,
        tech_audit=tech_audit,
        changelog_summary=changelog_summary,
        competitor_summary=competitor_summary,
        tickets_artifact=tickets_artifact,
        summary=summary_res,
    )
    report_path = runtime.reports_dir / f"{as_of_str}_weekly_report.md"
    atomic_write_text(report_md, report_path)

    # 3. Alerting via NotifyConnector (Urgent Real-time + Weekly Summary)
    urgent_alert_res: NotifyResult | None = None
    weekly_alert_res: NotifyResult | None = None

    if send_notifications:
        notify: Any = runtime.connector_factory.create(
            "notify", project_slug_or_id=runtime.project.id
        )
        assert isinstance(notify, NotifyConnector)

        urgent_triggers = _collect_urgent_alert_triggers(perf_snapshot, tech_audit)
        if urgent_triggers:
            urgent_msg = "\n".join(f"- {line}" for line in urgent_triggers[:8])
            urgent_alert_res = notify.send_alert(
                title=f"URGENT SEO ALERT ({runtime.project.slug}) — {as_of_str}",
                message=urgent_msg,
                severity="critical",
            )

        top3_lines = "\n".join(
            f"{idx}. {act}" for idx, act in enumerate(summary_res.top_3_actions[:3], start=1)
        )
        weekly_msg = (
            f"{summary_res.executive_overview}\n\n"
            f"Tickets mới: {tickets_artifact.summary_counts.get('TOTAL', 0)} "
            f"(REFRESH={tickets_artifact.summary_counts.get('REFRESH', 0)}, "
            f"MERGE={tickets_artifact.summary_counts.get('MERGE', 0)}, "
            f"FIX_TECH={tickets_artifact.summary_counts.get('FIX_TECH', 0)}, "
            f"GAP={tickets_artifact.summary_counts.get('NEW_COMPETITOR_GAP', 0)})\n\n"
            f"Top 3 việc cần làm ngay:\n{top3_lines}"
        )
        weekly_alert_res = notify.send_alert(
            title=f"Weekly SEO Report ({runtime.project.slug}) — {as_of_str}",
            message=weekly_msg,
            severity="info",
        )

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="monitoring_stage18",
        action="monitoring.stage18_tickets_and_report_completed",
        target_type="artifact",
        target_id=tickets_path.name,
        details={
            "ticket_counts": tickets_artifact.summary_counts,
            "report_file": report_path.name,
            "urgent_alert_sent": urgent_alert_res is not None and urgent_alert_res.delivered,
            "weekly_alert_sent": weekly_alert_res is not None and weekly_alert_res.delivered,
            "ai_provider": usage.provider,
            "ai_model": usage.model,
            "ai_fallback_used": usage.fallback_used,
        },
    )

    return Stage18Result(
        tickets_artifact=tickets_artifact,
        tickets_path=tickets_path,
        report_path=report_path,
        executive_summary=summary_res,
        urgent_alert=urgent_alert_res,
        weekly_alert=weekly_alert_res,
    )
