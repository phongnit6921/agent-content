"""Stage 8: Context Preparation, Isolated KB RAG & Claim-Evidence Grounding Ledger."""

from __future__ import annotations

import logging
import re
from typing import Any, Literal

logger = logging.getLogger(__name__)

from src.clients.scraper_psi_client import ScraperAndPSIConnector
from src.models.article import ContentActionTag, FactSheet, FactSourceType, VerifiedFact
from src.models.brief import ContentBrief
from src.stages.content_common import (
    ARTIFACT_FACT_SHEET,
    ContentRuntime,
    atomic_write_text,
)
from src.stages.stage7_content_brief import _load_isolated_kb_chunks
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.text_norm import cosine_similarity, strip_vietnamese_accents

ARTIFACT_ORIGINAL_LIVE_MD = "00_original_live.md"

_CATEGORY_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    ("pricing", ("gia", "chi phi", "vnd", "trieu", "nghin", "dong", "goi", "phi", "bieu phi")),
    ("policy", ("bao hanh", "chinh sach", "doi tra", "cam ket", "bao mat", "hoan tien", "bao hiem")),
    ("process", ("quy trinh", "buoc", "thoi gian", "phut", "gio", "ngay", "lich", "chuan bi")),
    ("spec", ("thong so", "danh muc", "tieu chuan", "iso", "kich thuoc", "cong suat", "mm", "kg", "%", "thong tu", "nghi dinh")),
    ("proof", ("kinh nghiem", "chuyen gia", "ky thuat vien", "khach hang", "case study", "chung nhan", "giai thuong")),
]

_EDITORIAL_RULE_FILE_HINTS: tuple[str, ...] = (
    "quy-chuan",
    "guideline-viet",
    "checklist",
    "huong-dan-viet",
    "writing-rule",
)
_MEDICAL_LEGAL_HINTS: tuple[str, ...] = (
    "thong tu",
    "nghi dinh",
    "quyet dinh",
    "luat ",
    "iso ",
    "tcvn",
    "qcvn",
)
_YEAR_OR_DATE_RE = re.compile(r"\b(\d{1,2}/\d{1,2}/20\d{2}|202\d)\b")
_FRONTMATTER_OR_COMMENT_RE = re.compile(
    r"^(?:---+|<!--.*-->|(?:tags|product_key|name|slug|type|status|author|date|category|updated_at|created_at)\s*:.*)$",
    flags=re.IGNORECASE,
)


def _is_metadata_or_noise_line(raw_line: str) -> bool:
    stripped = (raw_line or "").strip()
    if not stripped:
        return True
    return bool(_FRONTMATTER_OR_COMMENT_RE.match(stripped))


def _classify_fact_category(text: str) -> str:
    folded = strip_vietnamese_accents(text)
    for category, keywords in _CATEGORY_PATTERNS:
        if any(k in folded for k in keywords):
            return category
    return "general"


def _is_editorial_guardrail_file(rel_path: str) -> bool:
    folded = strip_vietnamese_accents(rel_path.lower())
    return any(h in folded for h in _EDITORIAL_RULE_FILE_HINTS)


def _infer_fact_source_type(rel_path: str, stmt: str) -> FactSourceType:
    if _is_editorial_guardrail_file(rel_path):
        return "editorial_guardrail"
    folded = strip_vietnamese_accents(f"{rel_path} {stmt}")
    if any(h in folded for h in _MEDICAL_LEGAL_HINTS):
        return "medical_legal_guideline"
    return "kb_document"


def _extract_effective_date(text: str) -> str | None:
    m = _YEAR_OR_DATE_RE.search(text)
    return m.group(1) if m else None


def _split_chunk_heading_context(chunk_text: str) -> tuple[str, str]:
    stripped = chunk_text.strip()
    if stripped.startswith("[") and "]\n" in stripped:
        head, body = stripped.split("]\n", 1)
        return head.lstrip("[").strip(), body.strip()
    return "", stripped


def _extract_fact_statements(chunk_text: str, max_items: int = 4) -> list[tuple[str, str, str]]:
    """Extract `(statement, verbatim_quote, heading_context)` items from a KB chunk."""
    heading_ctx, body = _split_chunk_heading_context(chunk_text)
    statements: list[tuple[str, str, str]] = []
    seen_local: set[str] = set()
    raw_lines = body.splitlines()
    for idx, raw_line in enumerate(raw_lines):
        quote = raw_line.strip()
        if _is_metadata_or_noise_line(quote):
            continue
        line = re.sub(r"^#{1,6}\s+", "", quote).strip()
        line = re.sub(r"^[-*•]\s+", "", line).strip()
        if _is_metadata_or_noise_line(line):
            continue
        if line.startswith("|"):
            if re.fullmatch(r"[\|\s:\-]+", line):
                continue
            # Skip Markdown table header row immediately followed by separator row
            if idx + 1 < len(raw_lines) and re.fullmatch(r"[\|\s:\-]+", raw_lines[idx + 1].strip()):
                continue
            cells = [c.strip() for c in line.strip("|").split("|") if c.strip()]
            if len(cells) >= 2:
                line = " — ".join(cells)
        if len(line) < 18:
            continue
        folded = strip_vietnamese_accents(line)
        if "dat tai lieu noi bo" in folded or folded.startswith("knowledge base"):
            continue
        if folded not in seen_local:
            seen_local.add(folded)
            statements.append((line[:400], quote[:450], heading_ctx))
        if len(statements) >= max_items:
            break
    return statements


def _summarize_scraped_markdown(url: str, markdown_text: str, label: str) -> tuple[str, list[str]]:
    """Deterministically extract headings & core bullets to preserve on REFRESH/MERGE."""
    headings: list[str] = []
    key_lines: list[str] = []
    for raw_line in markdown_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if re.match(r"^#{1,3}\s+", line):
            headings.append(re.sub(r"^#{1,3}\s+", "", line).strip())
        elif line.startswith("- ") or len(line.split()) >= 8:
            cleaned = line.lstrip("- ").strip()
            if cleaned not in key_lines:
                key_lines.append(cleaned[:240])

    heading_str = "; ".join(headings[:6]) if headings else "(không có Heading rõ ràng)"
    points = key_lines[:4]
    block = f"[{label}] {url}\n- Headings hiện có: {heading_str}"
    if points:
        block += "\n- Ý chính cần giữ lại: " + " | ".join(points)
    return block, points


def run_stage8_grounding(
    runtime: ContentRuntime,
    brief: ContentBrief,
    *,
    excluded_source_urls: set[str] | None = None,
) -> FactSheet:
    """Collect local project context without AI, embeddings or external source research."""
    if brief.action_tag == "KEEP":
        raise ValueError(
            f"Brief '{brief.slug}' (node_id={brief.node_id}) has action_tag='KEEP'. "
            "Module 2 only produces content for NEW, REFRESH, or MERGE briefs."
        )
    action_tag: ContentActionTag = brief.action_tag

    source_ctx = runtime.load_source_context()
    runtime.load_brand_voice(source_ctx)

    # 1. Load project-isolated Knowledge Base chunks (.md, .txt, .pdf; 0-loss sliding window)
    kb_chunks = _load_isolated_kb_chunks(
        runtime.workspace_dir, source_ctx.knowledge_base_paths
    )
    substantive_kb_chunks = [
        (rel_path, chunk)
        for rel_path, chunk in kb_chunks
        if not rel_path.lower().endswith("readme.md")
    ]

    factual_kb_chunks: list[tuple[str, str]] = []
    editorial_guardrails: list[str] = []
    seen_guardrails: set[str] = set()
    for rel_path, chunk in substantive_kb_chunks:
        if _is_editorial_guardrail_file(rel_path):
            for stmt, _quote, _hctx in _extract_fact_statements(chunk, max_items=3):
                g_key = strip_vietnamese_accents(stmt)
                if g_key not in seen_guardrails and len(editorial_guardrails) < 15:
                    seen_guardrails.add(g_key)
                    editorial_guardrails.append(f"[{rel_path}] {stmt}")
        else:
            factual_kb_chunks.append((rel_path, chunk))

    verified_facts: list[VerifiedFact] = []
    seen_facts: set[str] = set()
    retrieval_mode: Literal["semantic", "lexical_fallback", "empty"] = "empty"
    embedding_provider = ""
    embedding_model = ""
    degraded_retrieval = False
    fact_seq = 1

    if factual_kb_chunks:
        query_parts = (
            [brief.main_keyword]
            + brief.secondary_keywords[:5]
            + brief.required_entities[:6]
            + brief.information_gain_angles[:3]
        )
        query_text = " ".join(p for p in query_parts if p).strip()

        texts_to_embed = [query_text] + [chunk for _, chunk in factual_kb_chunks]
        # Deterministic local retrieval: do not spend a remote embedding call
        # before the only AI writing call.
        from src.utils.text_norm import build_lexical_vectors
        vectors = build_lexical_vectors(texts_to_embed)
        retrieval_mode = "lexical_fallback"
        embedding_provider = "local"
        embedding_model = "lexical"
        degraded_retrieval = False

        q_vec = vectors[0]
        chunk_vecs = vectors[1:]

        q_tokens = set(strip_vietnamese_accents(query_text).split())
        preferred_refs = set(brief.kb_references)
        scored: list[tuple[str, str, float]] = []
        for (rel_path, chunk_text), c_vec in zip(factual_kb_chunks, chunk_vecs):
            sim = cosine_similarity(q_vec, c_vec)
            c_tokens = set(strip_vietnamese_accents(chunk_text).split())
            overlap = len(q_tokens & c_tokens) / max(1, len(q_tokens))
            ref_bonus = 0.15 if rel_path in preferred_refs else 0.0
            # When running degraded lexical fallback, emphasize direct token overlap over raw vector cosine
            score = (0.45 * sim + 0.55 * overlap + ref_bonus) if degraded_retrieval else (sim + 0.25 * overlap + ref_bonus)
            scored.append((rel_path, chunk_text, round(score, 4)))

        scored.sort(key=lambda item: (-item[2], item[0]))

        for rel_path, chunk_text, _score in scored[:12]:
            for stmt, quote, heading_ctx in _extract_fact_statements(chunk_text, max_items=4):
                key = strip_vietnamese_accents(stmt)
                if key in seen_facts:
                    continue
                seen_facts.add(key)
                src_type = _infer_fact_source_type(rel_path, stmt)
                verified_facts.append(
                    VerifiedFact(
                        fact_id=f"fact_{fact_seq:03d}",
                        fact=stmt,
                        source_file=rel_path,
                        source_quote=quote,
                        heading_context=heading_ctx,
                        source_type=src_type,
                        category=_classify_fact_category(stmt),
                        effective_date=_extract_effective_date(stmt),
                        approval_status="auto_extracted",
                    )
                )
                fact_seq += 1

    # Ground declared brand USPs separately tagged as `brand_usp`
    for usp in source_ctx.usp_and_proofs:
        key = strip_vietnamese_accents(usp)
        if key and key not in seen_facts:
            seen_facts.add(key)
            verified_facts.append(
                VerifiedFact(
                    fact_id=f"fact_{fact_seq:03d}",
                    fact=usp,
                    source_file="source_context.yaml",
                    source_quote=usp,
                    heading_context="usp_and_proofs",
                    source_type="brand_usp",
                    category="proof",
                    effective_date=_extract_effective_date(usp),
                    approval_status="auto_extracted",
                )
            )
            fact_seq += 1

    # 2. Handle action_tag: NEW vs REFRESH vs MERGE (save full live Markdown for real diff)
    existing_summary_blocks: list[str] = []
    existing_urls_scraped: list[str] = []
    original_scraped_markdown: str | None = None
    art_dir = runtime.article_dir(brief.slug)

    if action_tag in ("REFRESH", "MERGE"):
        scraper: Any = runtime.connector_factory.create(
            "scraper_psi", project_slug_or_id=runtime.project.id
        )
        if not isinstance(scraper, ScraperAndPSIConnector):
            raise TypeError(f"Expected ScraperAndPSIConnector, got {type(scraper).__name__}.")

        urls_to_scrape: list[tuple[str, str]] = [(brief.target_url, "TARGET_URL")]
        if action_tag == "MERGE":
            for idx, c_url in enumerate(brief.cannibal_urls, start=1):
                if c_url and c_url != brief.target_url:
                    urls_to_scrape.append((c_url, f"CANNIBAL_URL_{idx}"))

        seen_existing_points: set[str] = set()
        for url, label in urls_to_scrape:
            if not url:
                continue
            try:
                scraped_md = scraper.extract_clean_markdown(url)
            except Exception as exc:
                existing_summary_blocks.append(
                    f"[{label}] {url}\n- Không thể cào nội dung ({exc}); cần biên tập viên đối chiếu thủ công."
                )
                continue

            existing_urls_scraped.append(url)
            if label == "TARGET_URL" and scraped_md.strip():
                original_scraped_markdown = scraped_md.strip()
                atomic_write_text(
                    original_scraped_markdown + "\n",
                    art_dir / ARTIFACT_ORIGINAL_LIVE_MD,
                )

            summary_block, pts = _summarize_scraped_markdown(url, scraped_md, label)
            unique_pts = [
                p for p in pts if strip_vietnamese_accents(p) not in seen_existing_points
            ]
            for p in unique_pts:
                seen_existing_points.add(strip_vietnamese_accents(p))
            if action_tag == "MERGE" and label.startswith("CANNIBAL_URL") and unique_pts:
                summary_block += "\n- Điểm độc nhất cần hợp nhất để không mất giá trị: " + "; ".join(
                    unique_pts[:3]
                )
            existing_summary_blocks.append(summary_block)

    existing_content_summary = (
        "\n\n".join(existing_summary_blocks) if existing_summary_blocks else None
    )

    # 3. Cross-check missing information so Stage 9 inserts `[CẦN BỔ SUNG: ...]` instead of hallucinating
    missing_info_warnings: list[str] = []
    existing_kb_files = {rel for rel, _ in substantive_kb_chunks}
    found_categories = {f.category for f in verified_facts if f.source_type != "brand_usp"}

    if not factual_kb_chunks:
        missing_info_warnings.append(
            f"Chưa có tài liệu dữ kiện Knowledge Base nội bộ cho '{brief.main_keyword}' — "
            "cần bổ sung số liệu thực tế và bằng chứng chuyên môn."
        )

    if degraded_retrieval:
        missing_info_warnings.append(
            "Knowledge Base đang truy xuất ở chế độ Degraded Lexical Fallback (chưa có model embedding ngữ nghĩa) — "
            "cần rà soát kỹ độ khớp dữ kiện chuyên môn."
        )

    for ref in brief.kb_references:
        if ref.lower().endswith("readme.md"):
            continue
        if ref not in existing_kb_files:
            missing_info_warnings.append(
                f"Tài liệu tham chiếu '{ref}' trong Brief không tồn tại trong thư mục dự án."
            )

    brief_text_folded = strip_vietnamese_accents(
        " ".join(
            [brief.main_keyword]
            + [h.text + " " + " ".join(h.key_points) for h in brief.heading_outline]
            + brief.information_gain_angles
        )
    )
    if any(k in brief_text_folded for k in ("chi phi", "bang gia", "gia", "bao nhieu")) and "pricing" not in found_categories:
        missing_info_warnings.append(
            f"Bảng giá / khoảng chi phí cập nhật năm hiện tại cho '{brief.main_keyword}' (chưa có trong KB)."
        )
    if any(k in brief_text_folded for k in ("case study", "khach hang", "thuc te")) and "proof" not in found_categories:
        missing_info_warnings.append(
            f"Số liệu case study hoặc dẫn chứng thực tế từ khách hàng của dự án cho '{brief.main_keyword}'."
        )
    if any(k in brief_text_folded for k in ("thong so", "quy trinh", "thoi gian")) and not (
        {"spec", "process"} & found_categories
    ):
        missing_info_warnings.append(
            f"Thông số kỹ thuật / thời gian thực hiện chuẩn nội bộ cho '{brief.main_keyword}'."
        )

    fact_sheet = FactSheet(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        node_id=brief.node_id,
        slug=brief.slug,
        action_tag=action_tag,
        verified_facts=verified_facts,
        editorial_guardrails=editorial_guardrails,
        existing_content_summary=existing_content_summary,
        original_scraped_markdown=original_scraped_markdown,
        existing_urls_scraped=existing_urls_scraped,
        missing_info_warnings=missing_info_warnings,
        retrieval_mode=retrieval_mode,
        embedding_provider=embedding_provider,
        embedding_model=embedding_model,
        degraded_retrieval=degraded_retrieval,
    )

    # Refresh local facts without downloading unchanged external evidence again.
    previous_path = art_dir / ARTIFACT_FACT_SHEET
    if previous_path.is_file():
        try:
            previous = read_json_artifact(FactSheet, previous_path)
            if previous.project_id == runtime.project.id and previous.slug == brief.slug:
                from src.stages.writing_policy import canonical_source_url
                excluded = {canonical_source_url(u) for u in (excluded_source_urls or set())}
                fact_sheet.research_sources = [s for s in previous.research_sources
                                               if canonical_source_url(s.url) not in excluded]
                fact_sheet.claim_verifications = list(previous.claim_verifications)
        except (OSError, ValueError):
            pass
    # Local context only. Retain old source snapshots for provenance, but never
    # search, fetch external references or require a source quota at this stage.
    from src.stages.evidence_ledger import seal_evidence_policy, snapshot_kb_sources
    snapshot_kb_sources(runtime, fact_sheet)
    seal_evidence_policy(runtime, fact_sheet)
    out_path = art_dir / ARTIFACT_FACT_SHEET
    write_json_artifact(fact_sheet, out_path)

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="content_stage8",
        action="content.stage8_fact_sheet_created",
        target_type="article",
        target_id=brief.slug,
        details={
            "node_id": brief.node_id,
            "action_tag": action_tag,
            "verified_facts_count": len(verified_facts),
            "editorial_guardrails_count": len(editorial_guardrails),
            "retrieval_mode": retrieval_mode,
            "degraded_retrieval": degraded_retrieval,
            "existing_urls_scraped": existing_urls_scraped,
            "missing_info_warnings_count": len(missing_info_warnings),
        },
    )
    return fact_sheet
