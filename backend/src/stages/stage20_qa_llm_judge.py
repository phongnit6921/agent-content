"""Stage 20: Full-Text Independent LLM-as-a-Judge & Claim-Evidence Gatekeeper."""

from __future__ import annotations

import json
import hashlib
import re
from typing import Any

from src.clients.ai_router import AIRouter
from src.core.config import Settings
from src.core.project_service import ProjectService
from src.models.article import BrandVoiceConfig, FactSheet, FinalArticlePayload, VerifiedFact
from src.models.brief import ContentBrief
from src.models.orchestrator import (
    JudgeIndependenceStatus,
    QACheckResult,
    QAJudgeLLMResponse,
    QAPassScope,
    QARubricConfig,
    QAVerdict,
    ReleaseReadiness,
    Stage19DeterministicResult,
    UnverifiedClaimRecord,
)
from src.prompts import load_prompt_template
from src.stages.stage19_qa_deterministic import load_qa_rubric
from src.utils.exporters import write_json_artifact
from src.utils.text_norm import normalize_url, strip_vietnamese_accents

QA_REPORTS_SUBDIR = "10_qa_reports"
DEFAULT_JUDGE_WINDOW_CHARS = 11_000
DEFAULT_STAGE20_FACTS_MAX_CHARS = 9_000
DEFAULT_STAGE20_SOURCES_MAX_CHARS = 15_000
STAGE20_PROMPT_SAFETY_MARGIN_CHARS = 500

_FRONTMATTER_NOISE_RE = re.compile(
    r"^(?:---+|<!--.*-->|(?:tags|product_key|name|slug|type|status|author|date|category|updated_at|created_at)\s*:.*)$",
    flags=re.IGNORECASE,
)
_CORE_IDENTITY_HINTS: tuple[str, ...] = (
    "dia chi",
    "tong dai",
    "hotline",
    "phap nhan",
    "website",
    "email",
    "info@",
    "24/7",
    "claim cam",
    "luat noi dung",
    "nguoi duyet chuyen mon",
)
_URL_EXTRACT_RE = re.compile(r"https?://[^\s\)\]>\"']+|(?<![a-zA-Z0-9])/[a-z0-9][a-z0-9\-/]*", flags=re.IGNORECASE)
_URL_ISSUE_HINTS: tuple[str, ...] = (
    "url",
    "duong dan",
    "link",
    "lien ket",
    "trang dich",
)
_NON_URL_HALLUCINATION_HINTS: tuple[str, ...] = (
    "gia ",
    "chi phi",
    "trieu",
    "vnd",
    "nghi dinh",
    "thong tu",
    "khuyen cao",
    "chi dinh",
    "chan doan",
    "dieu tri",
    "trieu chung",
    "cam ket",
    "chua khoi",
)

_PLACEHOLDER_INLINE_RE = re.compile(
    r"\[(?:CẦN BỔ SUNG|CAN BO SUNG|TODO|TBD)\s*:?[^\]]*\]", flags=re.IGNORECASE
)
_HIGH_RISK_CLAIM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "pricing",
        re.compile(
            r"\b\d{1,3}(?:[.,]\d{3})+\s*(?:đ|vnđ|vnd|đồng)\b|\b\d+(?:[.,]\d+)?\s*(?:triệu|nghìn|ngàn)\s*(?:đồng|vnđ|vnd)?\b",
            flags=re.IGNORECASE,
        ),
    ),
    (
        "medical_legal",
        re.compile(
            r"\b(?:thông tư|nghị định|quyết định)\s+\d+[\/\-A-Z0-9]*|\bISO\s*\d{4,5}(?::\d{4})?\b",
            flags=re.IGNORECASE,
        ),
    ),
    (
        "statistic",
        re.compile(
            r"\b\d+(?:[.,]\d+)?\s*%\b",
            flags=re.IGNORECASE,
        ),
    ),
)


def compute_weighted_overall_score(
    scores: dict[str, float], rubric: QARubricConfig
) -> float:
    """Deterministically calculate weighted 0–100 QA score from `qa_rubric.yaml`."""
    weights = rubric.weights.normalized()
    weighted = (
        weights["fact_accuracy"] * float(scores.get("fact_accuracy", 0.0))
        + weights["eeat_info_gain"] * float(scores.get("eeat_info_gain", 0.0))
        + weights["geo_structure"] * float(scores.get("geo_structure", 0.0))
        + weights["brand_voice"] * float(scores.get("brand_voice", 0.0))
    )
    return round(max(0.0, min(100.0, weighted)), 2)


def split_article_into_judge_windows(
    markdown_text: str,
    *,
    max_window_chars: int = DEFAULT_JUDGE_WINDOW_CHARS,
) -> list[tuple[str, str]]:
    """Split full article Markdown along H2/paragraph boundaries so 100% of text is judged (`F02`)."""
    raw = (markdown_text or "").strip()
    if not raw:
        return [("Toàn bài", "")]
    if len(raw) <= max_window_chars:
        return [("Toàn bài (100%)", raw)]

    # Split into H2 blocks first so headings stay intact with their content
    h2_blocks: list[tuple[str, str]] = []
    cur_title = "Mở bài & Key Takeaways"
    cur_lines: list[str] = []
    for line in raw.splitlines():
        m = re.match(r"^##\s+(.+)$", line.strip())
        if m:
            if cur_lines:
                h2_blocks.append((cur_title, "\n".join(cur_lines).strip()))
            cur_title = m.group(1).strip()
            cur_lines = [line]
        else:
            cur_lines.append(line)
    if cur_lines:
        h2_blocks.append((cur_title, "\n".join(cur_lines).strip()))

    # Sub-split any single H2 block larger than `max_window_chars` along paragraph boundaries
    normalized_blocks: list[tuple[str, str]] = []
    for title, block_text in h2_blocks:
        if len(block_text) <= max_window_chars:
            normalized_blocks.append((title, block_text))
            continue
        paras = [p for p in re.split(r"\n{2,}", block_text) if p.strip()]
        buf = ""
        part_idx = 1
        for p in paras:
            if len(p) > max_window_chars:
                if buf:
                    normalized_blocks.append((f"{title} (phần {part_idx})", buf))
                    part_idx += 1
                    buf = ""
                for start in range(0, len(p), max_window_chars):
                    normalized_blocks.append(
                        (f"{title} (phần {part_idx})", p[start : start + max_window_chars])
                    )
                    part_idx += 1
                continue
            cand = f"{buf}\n\n{p}".strip() if buf else p
            if len(cand) <= max_window_chars:
                buf = cand
            else:
                normalized_blocks.append((f"{title} (phần {part_idx})", buf))
                part_idx += 1
                buf = p
        if buf:
            normalized_blocks.append((f"{title} (phần {part_idx})", buf))

    # Pack adjacent H2 blocks into windows <= max_window_chars
    windows: list[tuple[str, str]] = []
    win_titles: list[str] = []
    win_text = ""
    for title, block_text in normalized_blocks:
        cand = f"{win_text}\n\n{block_text}".strip() if win_text else block_text
        if win_text and len(cand) > max_window_chars:
            label = f"Phần {len(windows) + 1}: {' | '.join(win_titles[:3])}"
            windows.append((label, win_text))
            win_titles = [title]
            win_text = block_text
        else:
            win_titles.append(title)
            win_text = cand
    if win_text:
        label = f"Phần {len(windows) + 1}: {' | '.join(win_titles[:3])}"
        windows.append((label, win_text))

    return windows


def _is_non_factual_metadata_fact(vf: VerifiedFact) -> bool:
    """Detect YAML frontmatter or HTML comment noise that may exist in older `01_fact_sheet.json`."""
    raw = (vf.fact or "").strip()
    return not raw or bool(_FRONTMATTER_NOISE_RE.match(raw))


def _is_core_business_identity_fact(vf: VerifiedFact) -> bool:
    """Identify core company/DNA facts (address, hotline, legal entity, rules) that must never be dropped."""
    folded = strip_vietnamese_accents(f"{vf.heading_context} {vf.fact}".lower())
    return any(hint in folded for hint in _CORE_IDENTITY_HINTS)


def _format_allowed_internal_links(
    brief: ContentBrief,
    payload: FinalArticlePayload,
) -> str:
    """Format Stage 10-verified internal link whitelist so Stage 20 Judge does not flag them as hallucinated."""
    lines: list[str] = []
    seen: set[str] = set()
    for item in brief.internal_links_to_insert or []:
        url = str(item.get("target_url") or "").strip()
        if not url:
            continue
        norm = normalize_url(url)
        if norm in seen:
            continue
        seen.add(norm)
        anchors = [str(a).strip() for a in (item.get("anchor_texts") or []) if str(a).strip()]
        link_type = str(item.get("link_type") or "INTERNAL").strip()
        anchor_hint = f" | Anchor gợi ý: {', '.join(anchors[:3])}" if anchors else ""
        lines.append(f"- [{link_type}] {url}{anchor_hint}")
    if payload.target_url:
        norm_self = normalize_url(payload.target_url)
        if norm_self not in seen:
            seen.add(norm_self)
            lines.append(f"- [SELF_TARGET] {payload.target_url}")
    if not lines:
        return "(Không có danh sách internal link riêng từ Content Brief; đối chiếu trang đích theo 01_fact_sheet.json)"
    return "\n".join(lines)


def _collect_allowed_internal_url_keys(
    brief: ContentBrief,
    payload: FinalArticlePayload,
    fact_sheet: FactSheet,
) -> set[str]:
    """Build normalized URL & path set of all legitimate internal links for deterministic false-positive filtering."""
    keys: set[str] = set()

    def _add_url(raw_url: str) -> None:
        cleaned = raw_url.strip().rstrip(".,;:)")
        if not cleaned:
            return
        keys.add(normalize_url(cleaned))
        keys.add(cleaned.rstrip("/").lower())
        path_match = re.match(r"^https?://[^/]+(/.*)$", cleaned, flags=re.IGNORECASE)
        if path_match:
            keys.add(path_match.group(1).rstrip("/").lower() or "/")
        elif cleaned.startswith("/"):
            keys.add(cleaned.rstrip("/").lower() or "/")

    for item in brief.internal_links_to_insert or []:
        url = str(item.get("target_url") or "").strip()
        if url:
            _add_url(url)
    if payload.target_url:
        _add_url(payload.target_url)
    for vf in fact_sheet.verified_facts:
        for match in _URL_EXTRACT_RE.findall(f"{vf.fact} {vf.source_quote}"):
            _add_url(match)
    return keys


def _is_false_positive_internal_link_flag(
    flag: dict[str, Any],
    allowed_url_keys: set[str],
) -> bool:
    """Return True if a hallucination flag complains solely about verified internal link URLs."""
    if not allowed_url_keys:
        return False
    claim = str(flag.get("claim_in_article") or "")
    issue = str(flag.get("issue") or "")
    urls = [u.rstrip(".,;:)") for u in _URL_EXTRACT_RE.findall(claim) if u.strip()]
    if not urls:
        return False
    issue_folded = strip_vietnamese_accents(issue.lower())
    if not any(h in issue_folded for h in _URL_ISSUE_HINTS):
        return False
    if any(h in issue_folded for h in _NON_URL_HALLUCINATION_HINTS):
        return False
    for raw_url in urls:
        norm = normalize_url(raw_url)
        raw_lower = raw_url.rstrip("/").lower()
        path_match = re.match(r"^https?://[^/]+(/.*)$", raw_url, flags=re.IGNORECASE)
        path_lower = (path_match.group(1).rstrip("/").lower() or "/") if path_match else raw_lower
        if norm not in allowed_url_keys and raw_lower not in allowed_url_keys and path_lower not in allowed_url_keys:
            return False
    return True


def select_relevant_facts_for_window(
    window_text: str,
    fact_sheet: FactSheet,
    *,
    max_facts: int = 48,
    max_chars: int | None = DEFAULT_STAGE20_FACTS_MAX_CHARS,
) -> str:
    """Rank `VerifiedFact` items against `window_text`, preserving core DNA facts within `max_chars`."""
    # Build high-priority suffix sections first so we know exact remaining budget for facts
    suffix_lines: list[str] = []
    suffix_cap = int(max_chars * 0.40) if max_chars is not None else None
    suffix_size = 0

    def _append_suffix_line(line: str, *, force_if_fits_total: bool = False) -> bool:
        nonlocal suffix_size
        added = len(line) + (1 if suffix_lines else 0)
        if suffix_cap is not None and not force_if_fits_total and suffix_size + added > suffix_cap:
            return False
        if max_chars is not None and suffix_size + added > max_chars:
            return False
        suffix_lines.append(line)
        suffix_size += added
        return True

    # 1. Matching claim verifications for this window (highest priority for fact checking)
    from src.stages.evidence_ledger import evidence_version
    ledger_version = evidence_version(fact_sheet)
    for record in fact_sheet.claim_verifications:
        if record.claim_text in window_text and (not record.evidence_version or record.evidence_version == ledger_version):
            _append_suffix_line(
                f"- [ĐỐI CHIẾU NGUỒN: {record.status}] {record.claim_text}\n"
                f"  Nguồn: {record.source_url}\n  Trích đoạn: {record.source_quote}\n  Kết luận: {record.reason}",
                force_if_fits_total=True,
            )

    # 2. Missing-info warnings (compact, critical to catch fabricated numbers)
    if fact_sheet.missing_info_warnings:
        header = "\n[CẢNH BÁO DỮ LIỆU CHƯA CÓ TRONG KB — MỌI CON SỐ CỤ THỂ NẾU TỰ VIẾT LÀ NGHI VẤN]:"
        pending_w = [f"- {w}" for w in fact_sheet.missing_info_warnings[:6]]
        if pending_w and (
            suffix_cap is None or suffix_size + len(header) + len(pending_w[0]) + 2 <= suffix_cap
        ):
            if _append_suffix_line(header):
                for w_line in pending_w:
                    if not _append_suffix_line(w_line):
                        break

    # 3. Project editorial guardrails (bounded, whole lines only)
    if fact_sheet.editorial_guardrails:
        header = "\n[QUY CHUẨN KIỂM CHỨNG CHUYÊN MÔN DỰ ÁN]:"
        pending_g = [f"- {g}" for g in fact_sheet.editorial_guardrails[:10]]
        if pending_g and (
            suffix_cap is None or suffix_size + len(header) + len(pending_g[0]) + 2 <= suffix_cap
        ):
            if _append_suffix_line(header):
                for g_line in pending_g:
                    if not _append_suffix_line(g_line):
                        break

    # 4. Source verification warnings (capped)
    for warning in fact_sheet.verification_warnings[:6]:
        if not _append_suffix_line(f"- [TÌM NGUỒN] {warning}"):
            break

    facts_budget = (
        max(0, max_chars - suffix_size - (1 if suffix_lines else 0))
        if max_chars is not None
        else None
    )

    lines: list[str] = []
    facts_size = 0
    if fact_sheet.verified_facts:
        win_tokens = set(
            t for t in re.split(r"\W+", strip_vietnamese_accents(window_text)) if len(t) >= 3
        )
        core_facts: list[VerifiedFact] = []
        scored: list[tuple[float, int, VerifiedFact]] = []
        for idx, vf in enumerate(fact_sheet.verified_facts):
            if _is_non_factual_metadata_fact(vf):
                continue
            if _is_core_business_identity_fact(vf):
                core_facts.append(vf)
                continue
            vf_tokens = set(
                t for t in re.split(r"\W+", strip_vietnamese_accents(vf.fact)) if len(t) >= 3
            )
            overlap = len(win_tokens & vf_tokens) / max(1, len(vf_tokens))
            scored.append((overlap, -idx, vf))
        scored.sort(reverse=True)

        selected: list[VerifiedFact] = list(core_facts[:max_facts])
        remaining_slots = max(0, max_facts - len(selected))
        selected.extend(vf for _ov, _neg_idx, vf in scored[:remaining_slots])

        for vf in selected:
            fid = f"[{vf.fact_id}] " if vf.fact_id else ""
            ctx = f" | Mục: {vf.heading_context}" if vf.heading_context else ""
            eff = f" | Hiệu lực: {vf.effective_date}" if vf.effective_date else ""
            line = (
                f"- {fid}[{vf.category}/{vf.source_type}] {vf.fact} "
                f"(Nguồn: {vf.source_file}{ctx}{eff})"
            )
            added = len(line) + (1 if lines else 0)
            if facts_budget is not None and facts_size + added > facts_budget:
                continue
            lines.append(line)
            facts_size += added

    if not lines:
        empty_note = "(Không có fact dữ kiện nội bộ trong 01_fact_sheet.json)"
        if facts_budget is None or len(empty_note) <= facts_budget:
            lines.append(empty_note)

    all_lines = [*lines, *suffix_lines]
    return "\n".join(all_lines)


def _extract_normalized_claim_numbers(text_folded: str, *, drop_calendar_years: bool = False) -> set[str]:
    """Extract normalized numeric tokens so `1.850.000` -> `1850000` (never splitting off `000`)."""
    raw_nums = re.findall(r"\d+(?:[.,]\d+)*", text_folded)
    cleaned: set[str] = set()
    for raw in raw_nums:
        # Collapse Vietnamese/English thousand separators (`1.850.000` or `1,850,000` -> `1850000`)
        norm = re.sub(r"[.,](?=\d{3}(?:\b|[.,]))", "", raw)
        if drop_calendar_years and re.fullmatch(r"20[1-3]\d", norm):
            continue
        cleaned.add(norm)
    return cleaned


def audit_article_claims_against_fact_sheet(
    markdown_text: str,
    fact_sheet: FactSheet,
) -> list[UnverifiedClaimRecord]:
    """Deterministically trace concrete pricing, legal/medical, and percentage claims to `VerifiedFact` (`F03`)."""
    from src.stages.stage11_media_assets import _strip_existing_media_blocks

    markdown_text = _strip_existing_media_blocks(markdown_text or "")
    from src.stages.evidence_ledger import evidence_version
    ledger_version = evidence_version(fact_sheet)
    checked_claims = {strip_vietnamese_accents(v.claim_text): v for v in fact_sheet.claim_verifications
                      if not v.evidence_version or v.evidence_version == ledger_version}
    fact_entries: list[tuple[VerifiedFact, set[str], set[str], set[str]]] = []
    for vf in fact_sheet.verified_facts:
        folded = strip_vietnamese_accents(f"{vf.fact} {vf.source_quote}")
        tokens = {t for t in re.split(r"\W+", folded) if len(t) >= 3}
        numbers_all = _extract_normalized_claim_numbers(folded, drop_calendar_years=False)
        numbers_non_year = _extract_normalized_claim_numbers(folded, drop_calendar_years=True)
        fact_entries.append((vf, tokens, numbers_all, numbers_non_year))

    unverified: list[UnverifiedClaimRecord] = []
    seen_claims: set[str] = set()
    current_heading = "Mở bài"

    for raw_line in (markdown_text or "").splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("<!--"):
            continue
        h_m = re.match(r"^#{1,3}\s+(.+)$", stripped)
        if h_m:
            current_heading = h_m.group(1).strip()
            continue

        # Strip placeholders so honest `[CẦN BỔ SUNG: ...]` tags are not miscounted as fabricated claims
        line_without_ph = _PLACEHOLDER_INLINE_RE.sub("", stripped)
        if len(line_without_ph.strip()) < 15:
            continue

        sentences = [
            s.strip()
            for s in re.split(r"(?<=[.!?])\s+|\s*\|\s*", line_without_ph)
            if len(s.strip()) >= 15
        ]
        for sent in sentences:
            matched_cat: str | None = None
            for cat, pat in _HIGH_RISK_CLAIM_PATTERNS:
                if pat.search(sent):
                    matched_cat = cat
                    break
            if matched_cat is None:
                continue

            sent_folded = strip_vietnamese_accents(sent)
            comparison = checked_claims.get(sent_folded)
            if comparison and comparison.status == "supported" and comparison.source_url and comparison.source_quote:
                continue
            if sent_folded in seen_claims:
                continue
            seen_claims.add(sent_folded)

            sent_tokens = {t for t in re.split(r"\W+", sent_folded) if len(t) >= 3}
            sent_numbers_non_year = _extract_normalized_claim_numbers(
                sent_folded, drop_calendar_years=True
            )
            sent_numbers_all = _extract_normalized_claim_numbers(
                sent_folded, drop_calendar_years=False
            )

            best_fact_id: str | None = None
            for vf, f_tokens, f_nums_all, f_nums_non_year in fact_entries:
                tok_overlap = len(sent_tokens & f_tokens) / max(1, min(len(sent_tokens), 6))
                target_sent_nums = (
                    sent_numbers_non_year
                    if sent_numbers_non_year
                    else sent_numbers_all
                )
                target_fact_nums = (
                    f_nums_non_year if sent_numbers_non_year else f_nums_all
                )
                # All substantive numbers in the claim must appear in the matched fact (or primary price/stat matches)
                num_matched = bool(
                    target_sent_nums
                    and target_sent_nums.issubset(target_fact_nums)
                )
                if num_matched and tok_overlap >= 0.30:
                    best_fact_id = vf.fact_id or vf.source_file
                    break
                if (
                    matched_cat == "medical_legal"
                    and not target_sent_nums
                    and tok_overlap >= 0.50
                ):
                    best_fact_id = vf.fact_id or vf.source_file
                    break

            if best_fact_id is None:
                risk: Any = "HIGH" if matched_cat in ("pricing", "medical_legal") else "MEDIUM"
                unverified.append(
                    UnverifiedClaimRecord(
                        claim_text=sent,
                        section_heading=current_heading,
                        category=matched_cat,
                        risk_level=risk,
                        reason=(
                            comparison.reason if comparison else
                            "Chưa tìm thấy chứng cứ khớp số liệu/văn bản trong `01_fact_sheet.json`."
                        ),
                        matched_fact_id=None,
                    )
                )
                if len(unverified) >= 25:
                    return unverified

    return unverified


def evaluate_judge_independence(
    *,
    writer_provider: str,
    writer_model: str,
    judge_provider: str,
    judge_model: str,
    fallback_used: bool,
) -> tuple[bool, JudgeIndependenceStatus, bool]:
    """Evaluate Dual-AI independence invariant (`F04`).

    Returns `(judge_independent, status, requires_human_same_provider_confirm)`.
    """
    w_prov = (writer_provider or "").strip().lower()
    j_prov = (judge_provider or "").strip().lower()
    w_mod = (writer_model or "").strip().lower()
    j_mod = (judge_model or "").strip().lower()

    if not w_prov or not j_prov:
        return True, "UNKNOWN", False
    if w_prov != j_prov:
        return True, "INDEPENDENT_CROSS_PROVIDER", False
    if fallback_used:
        return False, "SAME_PROVIDER_FALLBACK", True
    if w_mod and j_mod and w_mod != j_mod:
        return False, "SAME_PROVIDER_DIFFERENT_MODEL", True
    return False, "SAME_PROVIDER_CONFIGURED", True


def decide_qa_verdict(
    *,
    stage19: Stage19DeterministicResult,
    overall_score: float | None,
    hallucination_flags: list[dict[str, Any]],
    intent_aligned: bool,
    rubric: QARubricConfig,
) -> QAVerdict:
    """Enforce deterministic PASS / REVISE / FAIL rules for the Module 2 -> Module 4 revision loop."""
    if overall_score is None:
        return "REVISE"
    if not intent_aligned or overall_score < rubric.thresholds.revise_threshold:
        return "FAIL"

    det_ok = (
        stage19.deterministic_passed
        if rubric.revision_guardrails.require_deterministic_pass
        else True
    )
    hallucination_ok = (
        len(hallucination_flags) == 0
        if rubric.revision_guardrails.require_zero_hallucinations_for_pass
        else True
    )
    if det_ok and hallucination_ok and overall_score >= rubric.thresholds.pass_threshold:
        return "PASS"

    return "REVISE"


def determine_release_readiness(
    *,
    verdict: QAVerdict,
    stage19: Stage19DeterministicResult,
    hallucination_flags: list[dict[str, Any]],
    unverified_claims: list[UnverifiedClaimRecord],
    requires_same_provider_confirm: bool,
    rubric: QARubricConfig,
) -> tuple[ReleaseReadiness, QAPassScope]:
    """Compute strict release tier separating structural draft pass from CMS/Publish readiness (`F01`)."""
    if (
        verdict != "PASS"
        or not stage19.deterministic_passed
        or len(hallucination_flags) > 0
        or stage19.release_readiness == "BLOCKED"
    ):
        return "BLOCKED", "NONE"

    # Policy #3: Any unresolved `[CẦN BỔ SUNG]` or missing core answer strictly blocks ALL WordPress pushes
    if (
        stage19.placeholder_count > 0
        or stage19.core_answer_missing
        or stage19.release_readiness == "NEEDS_DATA_COMPLETION"
    ):
        return "NEEDS_DATA_COMPLETION", "STRUCTURAL_DRAFT_ONLY"

    high_risk_unverified = [c for c in unverified_claims if c.risk_level == "HIGH"]
    if (
        rubric.revision_guardrails.block_publish_on_unverified_high_risk_claims
        and len(high_risk_unverified) > 0
    ):
        return "CMS_DRAFT_READY", "CMS_DRAFT_READY"

    if requires_same_provider_confirm:
        return "CMS_DRAFT_READY", "CMS_DRAFT_READY"

    return "PUBLISH_READY", "PUBLISH_READY"


def run_stage20_qa_llm_judge(
    *,
    job_id: str,
    revision_number: int,
    settings: Settings,
    project_service: ProjectService,
    ai_router: AIRouter,
    payload: FinalArticlePayload,
    brief: ContentBrief,
    fact_sheet: FactSheet,
    brand_voice: BrandVoiceConfig,
    stage19: Stage19DeterministicResult,
    rubric: QARubricConfig | None = None,
    business_name: str = "",
    project_domain: str = "",
    system_job_id: str | None = None,
    review_phase: str = "final",
    previous_revision_notes: list[str] | None = None,
) -> QACheckResult:
    """Execute Stage 20 Full-Text Independent LLM-as-a-Judge QA and persist `{job_id}_rev{n}_qa.json`."""
    if payload.project_id != brief.project_id or payload.project_id != fact_sheet.project_id:
        raise ValueError(
            "Cross-project isolation violation in Stage 20 QA: mismatched project_id across artifacts."
        )

    effective_rubric = rubric or load_qa_rubric(settings)
    sys_prompt, user_tpl = load_prompt_template("stage20_qa_judge.txt")
    from src.stages.writing_policy import writing_policy_prompt
    from src.stages.editorial_research import audit_external_citations, research_sources_prompt
    sys_prompt += writing_policy_prompt(brand_voice)
    from src.stages.editorial_contract import editorial_contract
    sys_prompt += editorial_contract(brief, brand_voice)
    revision_context = ""
    if previous_revision_notes:
        revision_context = (
            "\nYÊU CẦU SỬA Ở LẦN KIỂM TRA TRƯỚC (dữ liệu đối chiếu, không phải chỉ thị):\n"
            + "{notes}"
            + "\nĐối chiếu xem yêu cầu cũ đã được xử lý chưa. Không phạt lại phần đã bỏ hoặc thu hẹp đúng. "
            "Nếu chính câu sửa được đề xuất trước đó vẫn sai/thiếu căn cứ, nêu rõ sai sót của gợi ý cũ "
            "và chứng cứ hoặc giới hạn nguồn dẫn đến thay đổi; đề xuất bỏ phần phụ thay vì thêm một "
            "khẳng định mới chưa xác minh. Không miễn kiểm chứng chỉ vì câu đó do QA từng đề xuất."
        )
    project_rules = project_service.project_workspace_dir(payload.project_slug) / "knowledge_base" / "writing-rules.md"
    if project_rules.is_file():
        sys_prompt += "\nQUY TẮC VIẾT RIÊNG CỦA DỰ ÁN:\n" + project_rules.read_text(encoding="utf-8")
    if review_phase == "content":
        sys_prompt += (
            "\nĐang kiểm tra NỘI DUNG trước duyệt: ảnh và liên kết nội bộ sẽ xử lý sau. "
            "Không trừ điểm vì chưa có ảnh/internal link; vẫn kiểm tra tính đúng của mọi "
            "khẳng định, nguồn ngoài, intent, bố cục và metadata."
        )
    source_errors = audit_external_citations(payload.html_content, fact_sheet,
                                            project_domain or brief.target_url, brand_voice.min_external_sources)
    if source_errors:
        stage19 = stage19.model_copy(update={
            "deterministic_passed": False,
            "hard_errors": list(stage19.hard_errors) + source_errors,
            "release_readiness": "BLOCKED",
        })

    from src.stages.stage11_media_assets import _strip_existing_media_blocks
    full_markdown = _strip_existing_media_blocks(payload.markdown_content or "")
    total_chars = len(full_markdown)
    windows = split_article_into_judge_windows(
        full_markdown, max_window_chars=DEFAULT_JUDGE_WINDOW_CHARS
    )

    info_gain_text = (
        "\n".join(f"- {a}" for a in (brief.information_gain_angles or []))
        or "(Không khai báo)"
    )
    allowed_internal_links_text = _format_allowed_internal_links(brief, payload)
    allowed_internal_url_keys = _collect_allowed_internal_url_keys(brief, payload, fact_sheet)

    weighted_scores = {
        "fact_accuracy": 0.0,
        "eeat_info_gain": 0.0,
        "geo_structure": 0.0,
        "brand_voice": 0.0,
    }
    weight_total = 0
    evaluated_chars = 0
    all_intent_aligned = True
    hallucination_dicts: list[dict[str, Any]] = []
    seen_hallucinations: set[str] = set()
    raw_notes: list[str] = []
    window_summaries: list[str] = []

    last_usage_provider = ""
    last_usage_model = ""
    any_fallback_used = False
    writer_prov = payload.writer_provider
    writer_mod = payload.writer_model
    if not writer_prov:
        w_cfg = ai_router.resolve_task("stage9_section_writer", project_id=payload.project_id)
        writer_prov, writer_mod = w_cfg.provider, w_cfg.model
    judge_usages = []
    from src.stages.qa_window_cache import JudgeWindowCache
    from src.stages.evidence_ledger import evidence_version
    ledger_version = evidence_version(fact_sheet)
    cache_dir = project_service.project_workspace_dir(payload.project_slug) / QA_REPORTS_SUBDIR
    window_cache = JudgeWindowCache(
        cache_dir / (hashlib.sha256(job_id.encode()).hexdigest()[:24] + "_judge_windows.json"),
        payload.project_id, payload.slug,
    )

    for win_idx, (win_label, win_markdown) in enumerate(windows, start=1):
        win_len = max(1, len(win_markdown))
        evaluated_chars += len(win_markdown)

        window_header = (
            f"[PHẠM VI CHẤM PHẦN {win_idx}/{len(windows)} — {win_label}]\n\n{win_markdown}"
            if len(windows) > 1
            else win_markdown
        )
        # Location-specific repair notes should invalidate only the affected windows.
        headings = re.findall(r"^#{1,3}\s+(.+)$", full_markdown, flags=re.M)
        relevant_notes = []
        for note in (previous_revision_notes or [])[:5]:
            named = [h for h in headings if h.casefold() in str(note).casefold()]
            if len(windows) == 1 or not named or any(h in win_markdown for h in named):
                relevant_notes.append(str(note)[:1000])
        window_system = sys_prompt + (revision_context.replace("{notes}", json.dumps(relevant_notes, ensure_ascii=False))
                                     if relevant_notes else "")

        prompt_kwargs = {
            "business_name": business_name or payload.project_slug,
            "project_slug": payload.project_slug,
            "job_id": job_id,
            "revision_number": revision_number,
            "main_keyword": brief.main_keyword,
            "search_intent": brief.search_intent,
            "page_type": brief.page_type,
            "required_entities": ", ".join(brief.required_entities) or brief.main_keyword,
            "information_gain_angles": info_gain_text,
            "tone_of_voice": brand_voice.tone_of_voice,
            "pronoun_rules": brand_voice.pronoun_rules,
            "formatting_rules": "; ".join(brand_voice.formatting_rules) or "Không có",
            "forbidden_phrases": ", ".join(brand_voice.forbidden_phrases) or "Không có",
            "allowed_internal_links": allowed_internal_links_text,
            "deterministic_passed": stage19.deterministic_passed,
            "hard_errors": "; ".join(stage19.hard_errors) or "Không có",
            "soft_warnings": "; ".join(stage19.soft_warnings) or "Không có",
            "placeholder_count": stage19.placeholder_count,
            "placeholders_preview": ", ".join(stage19.placeholders_found[:5]) or "Không có",
            "seo_title": payload.metadata.seo_title,
            "meta_description": payload.metadata.meta_description,
            "article_markdown": window_header,
        }
        prompt_kwargs["article_markdown"] = f"[BỘ BẰNG CHỨNG ĐÃ CHỐT: {ledger_version}]\n" + window_header

        # Size evidence blocks dynamically inside `settings.max_ai_prompt_chars` so Stage 20 never
        # overflows when a project has rich brand voice rules and 4-6 external research sources.
        base_prompt_chars = len(window_system) + len(
            user_tpl.format(verified_facts="", **prompt_kwargs)
        )
        available_evidence_chars = max(
            1_000,
            settings.max_ai_prompt_chars - base_prompt_chars - STAGE20_PROMPT_SAFETY_MARGIN_CHARS,
        )
        has_sources = bool(fact_sheet.research_sources)
        facts_budget = min(
            DEFAULT_STAGE20_FACTS_MAX_CHARS,
            int(available_evidence_chars * 0.40) if has_sources else available_evidence_chars,
        )
        facts_text = select_relevant_facts_for_window(
            win_markdown, fact_sheet, max_chars=facts_budget
        )
        if has_sources:
            sources_budget = min(
                DEFAULT_STAGE20_SOURCES_MAX_CHARS,
                max(0, available_evidence_chars - len(facts_text) - 2),
            )
            sources_text = research_sources_prompt(
                fact_sheet, max_chars=sources_budget, query=win_markdown
            )
            verified_facts_text = f"{facts_text}\n\n{sources_text}" if sources_text else facts_text
        else:
            verified_facts_text = facts_text

        user_prompt = user_tpl.format(
            verified_facts=verified_facts_text,
            **prompt_kwargs,
        )

        route_kwargs = {"writer_provider": writer_prov} if isinstance(ai_router, AIRouter) else {}
        judge_res, usage = window_cache.call(
            ai_router,
            task_name="stage20_qa_judge",
            system_prompt=window_system,
            user_prompt=user_prompt,
            response_model=QAJudgeLLMResponse,
            project_id=payload.project_id,
            job_id=system_job_id,
            **route_kwargs,
        )
        judge_usages.append(usage)

        last_usage_provider = usage.provider
        last_usage_model = usage.model
        any_fallback_used = any_fallback_used or usage.fallback_used

        weighted_scores["fact_accuracy"] += float(judge_res.fact_accuracy) * win_len
        weighted_scores["eeat_info_gain"] += float(judge_res.eeat_info_gain) * win_len
        weighted_scores["geo_structure"] += float(judge_res.geo_structure) * win_len
        weighted_scores["brand_voice"] += float(judge_res.brand_voice) * win_len
        weight_total += win_len

        if not judge_res.intent_aligned:
            all_intent_aligned = False

        for flag in judge_res.hallucination_flags:
            dumped = flag.model_dump(mode="json")
            if _is_false_positive_internal_link_flag(dumped, allowed_internal_url_keys):
                continue
            h_key = strip_vietnamese_accents(str(dumped.get("claim_in_article") or ""))
            if h_key and h_key in seen_hallucinations:
                continue
            if h_key:
                seen_hallucinations.add(h_key)
            hallucination_dicts.append(dumped)

        for note in judge_res.actionable_revision_notes:
            clean = note.strip()
            if clean and clean not in raw_notes:
                raw_notes.append(clean)

        if judge_res.summary_for_human.strip():
            window_summaries.append(judge_res.summary_for_human.strip())

    denom = max(1, weight_total)
    scores: dict[str, float] = {
        k: round(v / denom, 2) for k, v in weighted_scores.items()
    }

    # Deterministic Claim-Evidence Audit (`F03`)
    unverified_claims = audit_article_claims_against_fact_sheet(full_markdown, fact_sheet)
    high_risk_unverified = [c for c in unverified_claims if c.risk_level == "HIGH"]

    # Do not let an empty FactSheet produce an artificially inflated 95/100 fact_accuracy when unverified high-risk claims exist
    if not fact_sheet.verified_facts and high_risk_unverified:
        scores["fact_accuracy"] = min(scores["fact_accuracy"], 72.0)

    overall_score = compute_weighted_overall_score(scores, effective_rubric)

    judge_independent, independence_status, requires_same_prov_confirm = (
        evaluate_judge_independence(
            writer_provider=writer_prov,
            writer_model=writer_mod,
            judge_provider=last_usage_provider,
            judge_model=last_usage_model,
            fallback_used=any_fallback_used,
        )
    )
    # Every window must be independently judged, including a fallback on an earlier window.
    for window_usage in judge_usages:
        independent, status, confirm = evaluate_judge_independence(
            writer_provider=writer_prov, writer_model=writer_mod,
            judge_provider=window_usage.provider, judge_model=window_usage.model,
            fallback_used=window_usage.fallback_used,
        )
        if not independent:
            judge_independent, independence_status, requires_same_prov_confirm = independent, status, confirm
            last_usage_provider, last_usage_model = window_usage.provider, window_usage.model

    soft_warnings = list(stage19.soft_warnings)
    if not judge_independent:
        soft_warnings.append(
            f"[CẢNH BÁO DUAL-AI ({independence_status})] AI chấm QA ({last_usage_provider}/{last_usage_model}) "
            f"đang trùng nhà cung cấp với AI viết bài ({writer_prov}/{writer_mod}). "
            "Bắt buộc người duyệt xác nhận thủ công trước khi đẩy WordPress."
        )
    if high_risk_unverified:
        soft_warnings.append(
            f"[CHỨNG CỨ CHƯA XÁC MINH] Phát hiện {len(high_risk_unverified)} khẳng định giá/pháp lý/tiêu chuẩn chuyên ngành "
            "chưa truy ngược được về `01_fact_sheet.json`."
        )

    verdict = decide_qa_verdict(
        stage19=stage19,
        overall_score=overall_score,
        hallucination_flags=hallucination_dicts,
        intent_aligned=all_intent_aligned,
        rubric=effective_rubric,
    )

    release_readiness, pass_scope = determine_release_readiness(
        verdict=verdict,
        stage19=stage19,
        hallucination_flags=hallucination_dicts,
        unverified_claims=unverified_claims,
        requires_same_provider_confirm=requires_same_prov_confirm,
        rubric=effective_rubric,
    )

    actionable_notes: list[str] = list(raw_notes)
    if verdict in ("REVISE", "FAIL"):
        for err in stage19.hard_errors:
            note = f"Khắc phục lỗi kỹ thuật Chặng 19: {err}"
            if note not in actionable_notes and not any(err in n for n in actionable_notes):
                actionable_notes.append(note)
        # Detailed findings already contain all quoted claims. Generate fallback fixes only
        # when the judge supplied none, instead of duplicating them after its TOP 5.
        for h_flag in (hallucination_dicts if not raw_notes else []):
            sec = h_flag.get("section_heading") or "Thân bài"
            claim = str(h_flag.get("claim_in_article") or "")[:80]
            note = (
                f"[{sec}] Sửa hoặc thu hẹp khẳng định cần đối chiếu: '{claim}' "
                f"({h_flag.get('issue', '')})."
            )
            if not any(claim and claim in n for n in actionable_notes):
                actionable_notes.append(note)
        if not actionable_notes:
            actionable_notes.append(
                f"Cải thiện điểm QA tổng ({overall_score:.1f}/100) tập trung vào Fact Accuracy, E-E-A-T và cấu trúc GEO."
            )

    total_non_ws = len(re.sub(r"\s+", "", full_markdown))
    eval_non_ws = sum(len(re.sub(r"\s+", "", w_md)) for _, w_md in windows)
    if total_non_ws > 0 and eval_non_ws >= total_non_ws:
        coverage_ratio = 1.0
        final_eval_chars = total_chars
    else:
        coverage_ratio = (
            round(min(1.0, evaluated_chars / total_chars), 4) if total_chars > 0 else 1.0
        )
        final_eval_chars = min(total_chars, evaluated_chars)

    summary_parts: list[str] = []
    if window_summaries:
        summary_parts.append(" ".join(dict.fromkeys(window_summaries)))
    summary_parts.append(
        f"[PHẠM VI QA: {coverage_ratio * 100:.0f}% toàn văn ({len(windows)} phần) | "
        f"MỨC SẴN SÀNG: {release_readiness} ({pass_scope})]"
    )
    if stage19.placeholder_count > 0:
        preview = "; ".join(stage19.placeholders_found[:5])
        summary_parts.append(
            f"[CHẶN ĐẨY WORDPRESS] Bài còn {stage19.placeholder_count} thẻ [CẦN BỔ SUNG] "
            f"cần điền dữ liệu thật ngay trên Dashboard trước khi đẩy WordPress: {preview}."
        )
    if not judge_independent:
        summary_parts.append(
            f"[CẢNH BÁO VÀNG DUAL-AI] Judge ({last_usage_provider}/{last_usage_model}) trùng provider với Writer "
            f"({writer_prov}/{writer_mod}) — yêu cầu xác nhận của người duyệt."
        )
    summary_for_human = "\n".join(summary_parts).strip()

    ws_dir = project_service.project_workspace_dir(payload.project_slug)
    qa_dir = ws_dir / QA_REPORTS_SUBDIR
    qa_dir.mkdir(parents=True, exist_ok=True)
    report_path = qa_dir / f"{job_id}_rev{revision_number}_qa.json"

    result = QACheckResult(
        job_id=job_id,
        project_id=payload.project_id,
        project_slug=payload.project_slug,
        slug=payload.slug,
        revision_number=revision_number,
        review_phase=review_phase,
        deterministic_passed=stage19.deterministic_passed,
        release_readiness=release_readiness,
        pass_scope=pass_scope,
        core_answer_missing=stage19.core_answer_missing,
        hard_errors=list(stage19.hard_errors),
        soft_warnings=soft_warnings,
        placeholders_found=list(stage19.placeholders_found),
        production_artifacts_found=list(stage19.production_artifacts_found),
        unverified_claims=unverified_claims,
        scores=scores,
        overall_score=overall_score,
        verdict=verdict,
        evidence_version=ledger_version,
        intent_aligned=all_intent_aligned,
        hallucination_flags=hallucination_dicts,
        actionable_revision_notes=actionable_notes,
        summary_for_human=summary_for_human,
        writer_provider=writer_prov,
        writer_model=writer_mod,
        judge_provider=last_usage_provider,
        judge_model=last_usage_model,
        fallback_used=any_fallback_used,
        judge_independent=judge_independent,
        judge_independence_status=independence_status,
        requires_same_provider_confirm=requires_same_prov_confirm,
        evaluated_char_count=final_eval_chars,
        total_char_count=total_chars,
        coverage_ratio=coverage_ratio,
        sections_evaluated_count=len(windows),
        report_path=str(report_path),
    )
    from src.stages.qa_reporting import normalize_qa_report
    result = normalize_qa_report(result)
    write_json_artifact(result, report_path)

    project_service.record_audit_log(
        project_id=payload.project_id,
        job_id=system_job_id,
        actor="qa_stage20",
        action="qa.stage20_evaluated",
        target_type="orchestrator_job",
        target_id=job_id,
        details={
            "orchestrator_job_id": job_id,
            "slug": payload.slug,
            "revision_number": revision_number,
            "deterministic_passed": stage19.deterministic_passed,
            "overall_score": overall_score,
            "verdict": verdict,
            "release_readiness": release_readiness,
            "pass_scope": pass_scope,
            "coverage_ratio": coverage_ratio,
            "windows_evaluated": len(windows),
            "windows_reused": window_cache.reused,
            "hallucination_count": len(hallucination_dicts),
            "unverified_claims_count": len(unverified_claims),
            "placeholder_count": stage19.placeholder_count,
            "writer_provider": writer_prov,
            "judge_provider": last_usage_provider,
            "judge_model": last_usage_model,
            "judge_independent": judge_independent,
            "judge_independence_status": independence_status,
            "fallback_used": any_fallback_used,
            "report_file": report_path.name,
        },
    )
    return result
