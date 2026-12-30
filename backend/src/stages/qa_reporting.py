"""Deduplicate evidence findings without discarding blockers or inventing certainty."""
from __future__ import annotations

import re
import hashlib
import json

from src.models.orchestrator import QACheckResult, QAIssue


def code_review_fingerprint(payload, brief, voice, rubric, domain: str,
                            competitors: list[str], project_rules: str = "") -> str:
    """Fingerprint technical inputs without requiring a source ledger or AI prompts."""
    data = {
        "version": "2026-12-26-code-qa-2-optional-length",
        "payload": payload.model_dump(mode="json", include={
            "project_id", "slug", "markdown_content", "html_content", "metadata", "schema_bundle"}),
        "brief": brief.model_dump(mode="json", exclude={"generated_at", "input_fingerprint"}),
        "voice": voice.model_dump(mode="json"),
        "rules": rubric.deterministic_rules.model_dump(mode="json"),
        "domain": domain, "competitors": competitors, "project_rules": project_rules,
    }
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def review_fingerprint(payload, brief, fact_sheet, voice, rubric, project_rules: str = "") -> str:
    """Reuse judgments only for identical text, metadata, evidence and requirements."""
    from src.prompts import load_prompt_template
    from src.stages.editorial_contract import CONTRACT_VERSION
    from src.stages.stage11_media_assets import _strip_existing_media_blocks
    from urllib.parse import urlsplit

    markdown = _strip_existing_media_blocks(payload.markdown_content)
    host = urlsplit(brief.target_url).hostname
    from src.stages.evidence_ledger import evidence_version
    from src.utils.text_norm import normalize_url
    internal_urls = {normalize_url(str(item.get("target_url") or ""))
                     for item in brief.internal_links_to_insert}
    def link_text(match):
        url = match.group(2)
        if url.startswith("/") or (host and urlsplit(url).hostname == host) or normalize_url(url) in internal_urls:
            return match.group(1)
        return match.group(0)
    # Media and validated internal link markup do not change the reviewed prose.
    markdown = re.sub(r"(?<!!)\[([^\]\n]+)\]\(([^\s)]+)\)", link_text, markdown)
    data = {
        "version": CONTRACT_VERSION,
        "prompt": load_prompt_template("stage20_qa_judge.txt"),
        "project_rules": project_rules,
        "project_id": payload.project_id,
        "writer": (payload.writer_provider, payload.writer_model),
        "markdown": re.sub(r"\n{3,}", "\n\n", "\n".join(
            line.rstrip() for line in markdown.replace("\r\n", "\n").splitlines()
        )).strip(),
        "metadata": (payload.metadata.seo_title, payload.metadata.meta_description),
        "brief": brief.model_dump(mode="json", exclude={"internal_links_to_insert"}),
        "voice": voice.model_dump(mode="json"),
        "rubric": rubric.model_dump(mode="json"),
        "evidence": evidence_version(fact_sheet),
        "findings": [v.model_dump(mode="json", exclude={"checked_at"}) for v in fact_sheet.claim_verifications],
        "missing_info": fact_sheet.missing_info_warnings,
        "guardrails": fact_sheet.editorial_guardrails,
    }
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def claim_key(text: str) -> str:
    # Formatting and punctuation are not separate findings. Keep words/numbers intact.
    return " ".join(re.findall(r"\w+", text.casefold()))


def normalize_qa_report(report: QACheckResult) -> QACheckResult:
    # Legacy source-blocked reports used a sentinel zero although no text was graded.
    if not report.judge_provider and report.coverage_ratio == 0 and report.sections_evaluated_count == 0:
        report.overall_score = None
    previous_issues = list(report.issues)
    issues: dict[str, QAIssue] = {}
    unique_flags: list[dict] = []
    for flag in report.hallucination_flags:
        claim = str(flag.get("claim_in_article") or "").strip()
        key = claim_key(claim)
        if not key:
            continue
        status = "contradicted" if flag.get("evidence_status") == "contradicted" else "unsupported"
        if key not in issues:
            unique_flags.append(flag)
            issues[key] = QAIssue(claim=claim, evidence_status=status)
        issue = issues[key]
        if status == "contradicted":
            issue.evidence_status = status
        for field, value in (("reasons", flag.get("issue")), ("sections", flag.get("section_heading")),
                             ("evidence", flag.get("kb_evidence"))):
            if value and value not in getattr(issue, field):
                getattr(issue, field).append(str(value))
        issue.suggested_fix = issue.suggested_fix or str(flag.get("suggested_fix") or "")
    for claim in report.unverified_claims:
        key = claim_key(claim.claim_text)
        if not key:
            continue
        issue = issues.setdefault(key, QAIssue(claim=claim.claim_text))
        if claim.reason and claim.reason not in issue.reasons:
            issue.reasons.append(claim.reason)
        if claim.section_heading and claim.section_heading not in issue.sections:
            issue.sections.append(claim.section_heading)
    # Retain the locations/evidence of duplicate flags after an earlier normalization.
    for previous in previous_issues:
        issue = issues.get(claim_key(previous.claim))
        if issue is not None:
            for field in ("reasons", "sections", "evidence"):
                for value in getattr(previous, field):
                    if value not in getattr(issue, field):
                        getattr(issue, field).append(value)
            if previous.evidence_status == "contradicted":
                issue.evidence_status = "contradicted"
            issue.suggested_fix = issue.suggested_fix or previous.suggested_fix
    report.hallucination_flags = unique_flags
    report.issues = list(issues.values())
    # The detailed findings remain available above. Do not expand TOP 5 into 20+ copies.
    report.actionable_revision_notes = list(dict.fromkeys(
        note.strip() for note in report.actionable_revision_notes if note.strip()
    ))[:5]
    if not report.actionable_revision_notes and report.issues:
        report.actionable_revision_notes = [
            issue.suggested_fix or f"[{'; '.join(issue.sections)}] Thu hẹp hoặc bỏ phần chưa được nguồn hỗ trợ: {issue.claim}"
            for issue in report.issues[:5]
        ]
    return report
