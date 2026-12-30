"""Stage 7: On-Demand Deep SERP Analysis, Competitor Scraping, Project KB Search & Content Brief."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import hashlib
import re
from pathlib import Path
from typing import Any

from src.clients.dataforseo_client import DataForSEOConnector
from src.clients.scraper_psi_client import ScraperAndPSIConnector
from src.models.brief import (
    CompetitorSnapshot,
    ContentBrief,
    ContentBriefLLMResponse,
    HeadingOutlineItem,
)
from src.models.context import SourceContext
from src.models.monitoring import ActionTicket, ActionTicketsArtifact
from src.models.roadmap import ActionTag, RoadmapArtifact, RoadmapNode
from src.prompts import load_prompt_template
from src.stages.strategy_common import ARTIFACT_ROADMAP_JSON, StrategyRuntime
from src.utils.exporters import (
    export_brief_markdown,
    read_json_artifact,
    write_json_artifact,
)
from src.utils.text_norm import (
    cosine_similarity,
    extract_url_slug,
    normalize_url,
    slugify,
    strip_vietnamese_accents,
)
from src.utils.url_structure import SiteUrlStructure, infer_site_url_structure, load_project_url_structure

KB_READABLE_EXTENSIONS: frozenset[str] = frozenset({".md", ".txt", ".pdf"})


def _extract_headings_and_words(markdown_text: str) -> tuple[list[str], int]:
    """Extract H1/H2/H3 headings and total word count from clean competitor Markdown."""
    headings: list[str] = []
    for line in markdown_text.splitlines():
        stripped = line.strip()
        if re.match(r"^#{1,3}\s+", stripped):
            headings.append(stripped)
    plain = re.sub(r"[#*_`>\-\[\]()]", " ", markdown_text)
    words = [w for w in plain.split() if w]
    return headings, len(words)


_PDF_UNI_ESCAPE_RE = re.compile(r"/uni([0-9A-Fa-f]{4})")


def _decode_pdf_uni_escapes(text: str) -> str:
    """Decode PostScript `/uniXXXX` glyph escapes left by pypdf on some Vietnamese fonts."""
    def _repl(match: re.Match[str]) -> str:
        code = int(match.group(1), 16)
        return chr(code) if 0x20 <= code <= 0xFFFF else match.group(0)

    return _PDF_UNI_ESCAPE_RE.sub(_repl, text)


def extract_kb_document_text(fp: Path) -> str:
    """Extract UTF-8 text from `.md`, `.txt`, or `.pdf` Knowledge Base files."""
    ext = fp.suffix.lower()
    if ext in (".md", ".txt"):
        return fp.read_text(encoding="utf-8", errors="ignore").strip()
    if ext == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(fp))
            pages: list[str] = []
            for idx, page in enumerate(reader.pages, start=1):
                page_txt = _decode_pdf_uni_escapes(page.extract_text() or "").strip()
                if page_txt:
                    pages.append(f"## Trang {idx}\n\n{page_txt}")
            return "\n\n".join(pages).strip()
        except Exception:
            return ""
    return ""


def _split_long_block_with_overlap(
    text: str,
    *,
    max_chars: int,
    overlap_chars: int,
    heading_prefix: str = "",
) -> list[str]:
    """Split an arbitrarily long paragraph or Markdown table without losing a single character."""
    prefix = f"[{heading_prefix}]\n" if heading_prefix else ""
    body_budget = max(160, max_chars - len(prefix))
    effective_overlap = max(0, min(overlap_chars, body_budget // 3))

    stripped = text.strip()
    if not stripped:
        return []
    if len(stripped) <= body_budget:
        return [f"{prefix}{stripped}"]

    # Prefer splitting along line boundaries (preserves Markdown table rows) or sentence boundaries
    units = [ln.strip() for ln in stripped.splitlines() if ln.strip()]
    joiner = "\n"
    if len(units) <= 1:
        units = [s.strip() for s in re.split(r"(?<=[.!?;])\s+", stripped) if s.strip()]
        joiner = " "

    slices: list[str] = []
    cur = ""
    for unit in units:
        if len(unit) > body_budget:
            if cur:
                slices.append(f"{prefix}{cur}")
                cur = ""
            step = max(80, body_budget - effective_overlap)
            pos = 0
            while pos < len(unit):
                piece = unit[pos : pos + body_budget].strip()
                if piece:
                    slices.append(f"{prefix}{piece}")
                if pos + body_budget >= len(unit):
                    break
                pos += step
            continue

        candidate = f"{cur}{joiner}{unit}".strip() if cur else unit
        if len(candidate) <= body_budget:
            cur = candidate
        else:
            if cur:
                slices.append(f"{prefix}{cur}")
                tail = cur[-effective_overlap:].strip() if effective_overlap > 0 else ""
                if tail and len(tail) + len(joiner) + len(unit) <= body_budget:
                    cur = f"{tail}{joiner}{unit}"
                else:
                    cur = unit
            else:
                cur = unit

    if cur:
        slices.append(f"{prefix}{cur}")
    return slices


def _load_isolated_kb_chunks(
    workspace_dir: Path,
    kb_paths: list[str],
    max_chunk_chars: int = 800,
    overlap_chars: int = 120,
) -> list[tuple[str, str]]:
    """Read `.md`/`.txt`/`.pdf` Knowledge Base chunks with heading context & 0-loss sliding overlap."""
    root_resolved = workspace_dir.resolve()
    chunks: list[tuple[str, str]] = []
    seen_files: set[Path] = set()

    for rel_or_abs in kb_paths:
        raw_p = Path(rel_or_abs)
        candidate = (
            raw_p.resolve()
            if raw_p.is_absolute()
            else (root_resolved / raw_p).resolve()
        )
        # Hard multi-project isolation check: never escape project workspace
        try:
            candidate.relative_to(root_resolved)
        except ValueError:
            continue
        if not candidate.exists():
            continue

        files = [candidate] if candidate.is_file() else sorted(candidate.rglob("*"))
        for fp in files:
            if not fp.is_file() or fp.suffix.lower() not in KB_READABLE_EXTENSIONS:
                continue
            resolved_fp = fp.resolve()
            try:
                rel_label = resolved_fp.relative_to(root_resolved).as_posix()
            except ValueError:
                continue
            if resolved_fp in seen_files:
                continue
            seen_files.add(resolved_fp)

            content = extract_kb_document_text(resolved_fp)
            if not content:
                continue

            heading_stack: dict[int, str] = {}
            paragraphs = [p.strip() for p in re.split(r"\n{2,}", content) if p.strip()]
            buf = ""
            buf_heading_ctx = ""

            def _current_heading_ctx() -> str:
                return " > ".join(
                    heading_stack[lvl] for lvl in sorted(heading_stack.keys())
                )

            def _flush_buf() -> None:
                nonlocal buf
                if not buf:
                    return
                for piece in _split_long_block_with_overlap(
                    buf,
                    max_chars=max_chunk_chars,
                    overlap_chars=overlap_chars,
                    heading_prefix=buf_heading_ctx,
                ):
                    chunks.append((rel_label, piece))
                buf = ""

            for para in paragraphs:
                first_line = para.splitlines()[0].strip()
                h_match = re.match(r"^(#{1,3})\s+(.+)$", first_line)
                if h_match:
                    _flush_buf()
                    lvl = len(h_match.group(1))
                    h_title = h_match.group(2).strip()
                    for k in list(heading_stack.keys()):
                        if k >= lvl:
                            del heading_stack[k]
                    heading_stack[lvl] = h_title
                    rest = "\n".join(para.splitlines()[1:]).strip()
                    buf_heading_ctx = _current_heading_ctx()
                    if rest:
                        buf = rest
                    else:
                        buf = first_line
                    continue

                cur_ctx = _current_heading_ctx()
                prefix_len = len(cur_ctx) + 4 if cur_ctx else 0
                if buf and (cur_ctx != buf_heading_ctx or len(buf) + len(para) + 2 + prefix_len > max_chunk_chars):
                    _flush_buf()

                if not buf:
                    buf_heading_ctx = cur_ctx
                    if len(para) + prefix_len > max_chunk_chars:
                        for piece in _split_long_block_with_overlap(
                            para,
                            max_chars=max_chunk_chars,
                            overlap_chars=overlap_chars,
                            heading_prefix=cur_ctx,
                        ):
                            chunks.append((rel_label, piece))
                    else:
                        buf = para
                else:
                    buf = f"{buf}\n\n{para}"

            _flush_buf()

    return chunks


def _retrieve_relevant_kb(
    runtime: StrategyRuntime,
    query_text: str,
    kb_chunks: list[tuple[str, str]],
    top_k: int = 5,
) -> list[tuple[str, str, float]]:
    """Rank project-isolated KB chunks using AIRouter embeddings + keyword overlap bonus."""
    if not kb_chunks:
        return []

    texts = [query_text] + [text for _, text in kb_chunks]
    vectors = runtime.ai_router.embed_texts(
        texts, project_id=runtime.project.id, job_id=runtime.job_id
    )
    q_vec = vectors[0]
    chunk_vecs = vectors[1:]

    q_tokens = set(strip_vietnamese_accents(query_text).split())
    scored: list[tuple[str, str, float]] = []
    for (rel_path, chunk_text), c_vec in zip(kb_chunks, chunk_vecs):
        sim = cosine_similarity(q_vec, c_vec)
        c_tokens = set(strip_vietnamese_accents(chunk_text).split())
        overlap_ratio = len(q_tokens & c_tokens) / max(1, len(q_tokens))
        combined = round(sim + 0.25 * overlap_ratio, 4)
        scored.append((rel_path, chunk_text, combined))

    scored.sort(key=lambda item: (-item[2], item[0]))
    return scored[:top_k]


def _resolve_brief_slug(node: RoadmapNode) -> str:
    url_slug = extract_url_slug(node.target_url)
    if url_slug and url_slug != "home":
        return url_slug
    return slugify(node.main_keyword)


def _select_target_nodes(
    roadmap: RoadmapArtifact,
    *,
    node_id: str | None = None,
    sprint_week: int | None = None,
    node_ids: list[str] | None = None,
) -> list[RoadmapNode]:
    if node_id:
        matches = [n for n in roadmap.nodes if n.node_id == node_id]
        if not matches:
            raise KeyError(
                f"Node '{node_id}' not found in {ARTIFACT_ROADMAP_JSON} for project '{roadmap.project_slug}'."
            )
        return matches

    if node_ids:
        wanted = set(node_ids)
        matches = [n for n in roadmap.nodes if n.node_id in wanted]
        if not matches:
            raise KeyError(f"None of node_ids {sorted(wanted)} found in roadmap.")
        return matches

    if sprint_week is not None:
        matches = [n for n in roadmap.nodes if n.sprint_week == sprint_week]
        if not matches:
            raise ValueError(
                f"No roadmap nodes scheduled in sprint_week={sprint_week} for project '{roadmap.project_slug}'."
            )
        return matches

    # Default fallback: Sprint 1 actionable nodes
    sprint1 = [n for n in roadmap.nodes if n.sprint_week == 1]
    if sprint1:
        return sprint1
    return [n for n in roadmap.nodes if n.action_tag != "KEEP"][:5]


def _build_nodes_from_action_tickets(
    tickets_artifact: ActionTicketsArtifact,
    *,
    expected_project_id: str,
    base_domain: str,
    roadmap: RoadmapArtifact | None = None,
    ticket_id: str | None = None,
    url_structure: SiteUrlStructure | None = None,
) -> tuple[list[RoadmapNode], list[ActionTicket]]:
    """Convert OPEN Module 3 `REFRESH`/`MERGE`/`NEW_COMPETITOR_GAP` tickets into Stage 7 nodes."""
    if tickets_artifact.project_id and tickets_artifact.project_id != expected_project_id:
        raise ValueError(
            f"Cross-project isolation violation: tickets artifact belongs to "
            f"project_id='{tickets_artifact.project_id}', expected '{expected_project_id}'."
        )

    roadmap_by_norm_url: dict[str, RoadmapNode] = {}
    if roadmap is not None:
        for n in roadmap.nodes:
            norm = normalize_url(n.target_url)
            if norm:
                roadmap_by_norm_url[norm] = n

    nodes: list[RoadmapNode] = []
    consumed_tickets: list[ActionTicket] = []
    seen_targets: set[tuple[str, str]] = set()

    for ticket in tickets_artifact.tickets:
        if ticket_id is not None:
            if ticket.ticket_id != ticket_id:
                continue
            if ticket.status == "RESOLVED":
                continue
        elif ticket.status != "OPEN":
            continue
        if ticket.suggested_action not in ("REFRESH", "MERGE", "NEW_COMPETITOR_GAP"):
            continue

        mapped_action: ActionTag = (
            "NEW"
            if ticket.suggested_action == "NEW_COMPETITOR_GAP"
            else ticket.suggested_action  # type: ignore[assignment]
        )
        metrics = ticket.supporting_metrics or {}
        cannibal_urls = [str(u) for u in (metrics.get("cannibal_urls") or []) if str(u).strip()]

        norm_url = normalize_url(ticket.url)
        dedup_key = (mapped_action, norm_url or ticket.ticket_id)
        if dedup_key in seen_targets:
            continue
        seen_targets.add(dedup_key)

        existing = roadmap_by_norm_url.get(norm_url) if norm_url else None
        if existing is not None and mapped_action != "NEW":
            cloned = existing.model_copy(deep=True)
            cloned.action_tag = mapped_action
            if cannibal_urls:
                cloned.cannibal_urls = list(dict.fromkeys(cloned.cannibal_urls + cannibal_urls))
            nodes.append(cloned)
            consumed_tickets.append(ticket)
            continue

        topic_hint = (
            str(metrics.get("query") or "").strip()
            or str(metrics.get("inferred_topic") or "").strip()
            or extract_url_slug(ticket.url).replace("-", " ").strip()
        )
        main_kw = topic_hint or f"toi uu {extract_url_slug(ticket.url)}"
        target_url = "" if mapped_action == "NEW" else ticket.url

        nodes.append(
            RoadmapNode(
                node_id=f"ticket_{ticket.ticket_id}",
                cluster_id="m3_feedback_loop",
                role="SUPPORTING",
                section="OUTER",
                main_keyword=main_kw,
                secondary_keywords=[],
                search_intent="INFORMATIONAL",
                page_type="BLOG_GUIDE",
                target_url=target_url,
                action_tag=mapped_action,
                cannibal_urls=cannibal_urls,
                priority_score=95.0 if ticket.priority == "P0_URGENT" else 80.0,
            )
        )
        consumed_tickets.append(ticket)

    return nodes, consumed_tickets


def run_stage7_content_brief(
    runtime: StrategyRuntime,
    *,
    node_id: str | None = None,
    sprint_week: int | None = None,
    node_ids: list[str] | None = None,
    ticket_file: Path | None = None,
    ticket_id: str | None = None,
    prepared_nodes: list[RoadmapNode] | None = None,
    reuse_existing: bool = False,
) -> list[ContentBrief]:
    """Execute Stage 7 on-demand and write `{slug}_brief.json` + `{slug}_brief.md`.

    Supports either Module 1 `06_roadmap_and_links.json` or Module 3 `{date}_action_tickets.json`
    (`ticket_file`) for closing the M3 -> M1 feedback loop.
    """
    source_ctx = runtime.load_source_context()
    tickets_artifact: ActionTicketsArtifact | None = None
    consumed_tickets: list[ActionTicket] = []

    if prepared_nodes is not None:
        targets = [n.model_copy(deep=True) for n in prepared_nodes]
    elif ticket_file is not None:
        tickets_artifact = read_json_artifact(ActionTicketsArtifact, ticket_file)
        roadmap_path = runtime.artifact_path(ARTIFACT_ROADMAP_JSON)
        roadmap_opt = (
            read_json_artifact(RoadmapArtifact, roadmap_path)
            if roadmap_path.is_file()
            else None
        )
        url_structure = load_project_url_structure(runtime.workspace_dir, source_ctx.domain)
        targets, consumed_tickets = _build_nodes_from_action_tickets(
            tickets_artifact,
            expected_project_id=runtime.project.id,
            base_domain=source_ctx.domain,
            roadmap=roadmap_opt,
            ticket_id=ticket_id,
            url_structure=url_structure,
        )
        if not targets:
            raise ValueError(
                f"No OPEN REFRESH/MERGE/NEW_COMPETITOR_GAP tickets found in {ticket_file}."
            )
    else:
        roadmap = read_json_artifact(
            RoadmapArtifact, runtime.artifact_path(ARTIFACT_ROADMAP_JSON)
        )
        targets = _select_target_nodes(
            roadmap, node_id=node_id, sprint_week=sprint_week, node_ids=node_ids
        )

    # Repair legacy manual tickets too; they must not retain the former OUTER/empty-link defaults.
    if consumed_tickets and any(t.ticket_id.startswith("manual_") for t in consumed_tickets):
        from src.core.job_strategy import plan_keyword_job
        resolved = []
        for target_node, ticket in zip(targets, consumed_tickets):
            if not ticket.ticket_id.startswith("manual_"):
                resolved.append(target_node)
                continue
            plan = plan_keyword_job(runtime.workspace_dir, runtime.project.id, source_ctx.domain,
                main_keyword=target_node.main_keyword, action_tag=target_node.action_tag,
                target_url=target_node.target_url, cannibal_urls=target_node.cannibal_urls)
            if plan.decision != "READY" or plan.node is None:
                raise ValueError("Job cũ cần đối chiếu chiến lược: " + " ".join(plan.messages))
            resolved.append(plan.node)
        targets = resolved

    # Policy:
    # - NEW articles: NO pre-generated target_url and NO internal links in Stages 1-7.
    # - Other action tags (REFRESH/MERGE/KEEP): preserve their existing live URL and outgoing links only.
    for target_node in targets:
        if target_node.action_tag == "NEW":
            target_node.target_url = ""
            target_node.internal_links_out = []
            target_node.internal_links_in = []

    dataforseo: Any = runtime.connector_factory.create(
        "dataforseo", project_slug_or_id=runtime.project.id
    )
    scraper: Any = runtime.connector_factory.create(
        "scraper_psi", project_slug_or_id=runtime.project.id
    )
    assert isinstance(dataforseo, DataForSEOConnector)
    assert isinstance(scraper, ScraperAndPSIConnector)

    kb_chunks = _load_isolated_kb_chunks(
        runtime.workspace_dir, source_ctx.knowledge_base_paths
    )
    from src.stages.writing_policy import load_project_writing_policy, writing_policy_prompt
    writing_policy = load_project_writing_policy(runtime.workspace_dir)
    writing_rules_file = runtime.workspace_dir / "knowledge_base" / "writing-rules.md"
    project_rules_text = (
        writing_rules_file.read_text(encoding="utf-8").strip()
        if writing_rules_file.is_file()
        else ""
    )
    if project_rules_text or writing_policy.writing_instructions:
        # Use project-specific writing rules only, without generic global rules
        system_prompt = "\n\n".join(
            part
            for part in (
                project_rules_text,
                writing_policy_prompt(writing_policy),
                "Nhiệm vụ: Thực hiện BƯỚC 1 (chốt DUY NHẤT 1 tiêu đề chuẩn SEO & GEO nhất, tối đa 75 ký tự, "
                "ưu tiên 50-65 ký tự, không thêm hậu tố cố định sáo rỗng) "
                "và BƯỚC 2 (lập dàn ý Modular H2/H3 có phân bổ tự nhiên từ khóa phụ, phân tích SERP Top 5 & Content Gaps, "
                "Answer Capsule và 2-3 FAQ thực tế). Không đưa yêu cầu viết ghi chú thiết kế ảnh/infographic hay "
                "lời giải thích bố cục mobile vào key_points (bước tạo ảnh/infographic tách riêng sau khi duyệt nội dung). "
                "Trả về đúng JSON schema.",
            )
            if part
        )
        _default_sys, user_template = load_prompt_template("stage7_content_brief.txt")
    else:
        system_prompt, user_template = load_prompt_template("stage7_content_brief.txt")
        system_prompt += writing_policy_prompt(writing_policy)

    serp_provider = dataforseo.active_serp_provider()
    briefs: list[ContentBrief] = []
    for node in targets:
        # Reuse a compatible brief before any SERP or writing call. Explicit
        # brief-generation commands retain their regenerate behavior.
        file_slug = _resolve_brief_slug(node)
        json_path = runtime.briefs_dir / f"{file_slug}_brief.json"
        input_fingerprint = hashlib.sha256(json.dumps({
            "node": node.model_dump(mode="json"),
            "source_context": source_ctx.model_dump(mode="json"),
            "policy": writing_policy.model_dump(mode="json"),
            "rules": project_rules_text, "kb": kb_chunks,
        }, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
        if reuse_existing and json_path.is_file():
            try:
                saved = read_json_artifact(ContentBrief, json_path)
                same_inputs = saved.input_fingerprint == input_fingerprint
                if not saved.input_fingerprint:
                    # Legacy briefs have no input hash. Accept them only when
                    # node identity/content match and local inputs predate them.
                    fields = ("node_id", "target_url", "action_tag", "main_keyword", "secondary_keywords",
                              "page_type", "search_intent", "cannibal_urls")
                    same_inputs = all(getattr(saved, k) == getattr(node, k) for k in fields)
                    inputs = [runtime.workspace_dir / "source_context.yaml",
                              runtime.workspace_dir / "brand_voice.yaml", writing_rules_file]
                    inputs += list((runtime.workspace_dir / "knowledge_base").rglob("*"))
                    same_inputs = same_inputs and all(
                        p.stat().st_mtime <= saved.generated_at.timestamp() for p in inputs if p.is_file())
                if (saved.project_id == runtime.project.id and saved.slug == file_slug
                        and saved.heading_outline and same_inputs):
                    saved.input_fingerprint = input_fingerprint
                    write_json_artifact(saved, json_path)
                    briefs.append(saved)
                    continue
            except (OSError, ValueError):
                pass
        # 1. Fresh SERP Top 5 + PAA + AI Overview (DataForSEO / Serper.dev, or free Autocomplete fallback)
        top5_items = []
        auto_ideas = None
        paa_questions: list[str] = []
        ai_overview_text: str | None = None

        if serp_provider != "none":
            serp_map = dataforseo.get_serp_top10(
                keywords=[node.main_keyword],
                location_code=source_ctx.location_code,
                lang=source_ctx.language,
            )
            serp = serp_map.get(node.main_keyword) or next(iter(serp_map.values()), None)
            top5_items = serp.organic_results[:5] if serp else []
            paa_questions = list(serp.paa_questions) if serp else []
            ai_overview_text = serp.ai_overview_text if serp else None
        else:
            # Free fallback when neither DataForSEO nor Serper.dev is configured:
            # collect Google Autocomplete suggestions as related user queries/questions.
            try:
                auto_ideas = dataforseo.get_autocomplete_ideas(
                    seeds=[node.main_keyword],
                    location_code=source_ctx.location_code,
                    lang=source_ctx.language,
                    max_per_seed=8,
                )
                paa_questions = [
                    idea.keyword
                    for idea in auto_ideas
                    if idea.keyword.strip().lower() != node.main_keyword.strip().lower()
                ][:6]
            except Exception:
                paa_questions = []

        keyword_research = {}
        if prepared_nodes is not None or node.node_id.startswith("manual_"):
            from src.core.keyword_supplement import supplement_keywords
            keyword_research = supplement_keywords(runtime, node, dataforseo, source_ctx, autocomplete=auto_ideas, paa=paa_questions)

        # 2. Scrape clean Markdown, headings, and word count for Top 5 competitors concurrently
        def _scrape_competitor(comp: Any) -> CompetitorSnapshot:
            try:
                clean_md = scraper.extract_clean_markdown(comp.url)
            except Exception:
                clean_md = ""
            headings, wc = _extract_headings_and_words(clean_md)
            return CompetitorSnapshot(
                url=comp.url,
                title=comp.title,
                word_count=wc,
                headings=headings[:15],
            )

        if len(top5_items) <= 1:
            competitor_snapshots = [_scrape_competitor(c) for c in top5_items]
        else:
            with ThreadPoolExecutor(max_workers=min(5, len(top5_items))) as executor:
                competitor_snapshots = list(executor.map(_scrape_competitor, top5_items))

        word_counts = [c.word_count for c in competitor_snapshots if c.word_count > 0]
        avg_words = int(round(sum(word_counts) / len(word_counts))) if word_counts else 1500
        min_target_words = max(1000, int(round(avg_words * 0.9 / 50.0) * 50))
        max_target_words = max(
            min_target_words + 400, int(round(avg_words * 1.25 / 50.0) * 50)
        )
        word_range = (min_target_words, max_target_words)

        # 3. Retrieve project-isolated Knowledge Base excerpts
        kb_query = f"{node.main_keyword} {' '.join(node.secondary_keywords[:5])}"
        retrieved_kb = _retrieve_relevant_kb(runtime, kb_query, kb_chunks, top_k=5)
        kb_excerpts_text = (
            "\n\n".join(
                f"[{rel_path}] (score={score:.2f})\n{text}"
                for rel_path, text, score in retrieved_kb
            )
            or "(Chưa có tài liệu nội bộ trong knowledge_base/)"
        )

        competitor_analysis_text = (
            "\n".join(
                f"- #{idx} {c.title} ({c.word_count} từ) [{c.url}]\n  Headings: {' | '.join(c.headings[:8])}"
                for idx, c in enumerate(competitor_snapshots, start=1)
            )
            or "(Không có dữ liệu đối thủ)"
        )
        internal_links_dicts = (
            []
            if node.action_tag == "NEW"
            else [link.model_dump(mode="json") for link in node.internal_links_out]
        )

        user_prompt = user_template.format(
            business_name=source_ctx.business_name or runtime.project.name,
            domain=source_ctx.domain,
            language=source_ctx.language,
            node_id=node.node_id,
            action_tag=node.action_tag,
            target_url=node.target_url or "(Bài viết mới — chưa cần URL sẵn)",
            main_keyword=node.main_keyword,
            secondary_keywords=", ".join(node.secondary_keywords) or "Không có",
            search_intent=node.search_intent,
            page_type=node.page_type,
            usp_and_proofs="; ".join(source_ctx.usp_and_proofs) or "Chưa khai báo",
            negative_scope=", ".join(source_ctx.negative_scope) or "Không có",
            avg_competitor_words=avg_words,
            paa_questions="; ".join(paa_questions) or "Không có",
            ai_overview_text=ai_overview_text or "Không có",
            competitor_analysis=competitor_analysis_text,
            kb_excerpts=kb_excerpts_text,
            internal_links="(Bỏ qua ở bước lập brief/viết bài — đi link nội bộ tách riêng sau bước tạo ảnh)",
        )
        if node.avg_cpc is not None and node.avg_cpc > 0:
            currency_label = node.cpc_currency or ("VND" if source_ctx.country_code.upper() == "VN" and node.avg_cpc >= 50 else "USD")
            cpc_fmt = f"{int(round(node.avg_cpc)):,} {currency_label}" if currency_label == "VND" else f"{node.avg_cpc:.2f} {currency_label}"
            user_prompt += f"\n\n--- TÍN HIỆU THƯƠNG MẠI (CPC THAM KHẢO) ---\n- CPC trung bình: {cpc_fmt} (chỉ dùng để đánh giá mức độ cạnh tranh thương mại, không nêu vào bài viết)."

        llm_res, _usage = runtime.ai_router.call_structured_with_usage(
            task_name="stage7_content_brief",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=ContentBriefLLMResponse,
            project_id=runtime.project.id,
            job_id=runtime.job_id,
            enable_search=False,
        )

        # Deterministically enforce structural grounding (never trust LLM to rewrite IDs, links, or fake KB files)
        valid_kb_paths = {rel_path for rel_path, _, _ in retrieved_kb}
        grounded_kb_refs = [
            ref for ref in llm_res.kb_references if ref in valid_kb_paths
        ] or list(dict.fromkeys(rel_path for rel_path, _, _ in retrieved_kb[:3]))

        merged_paa = list(
            dict.fromkeys(list(llm_res.paa_questions_to_answer) + paa_questions)
        )
        file_slug = _resolve_brief_slug(node)

        brief = ContentBrief(
            project_id=runtime.project.id,
            project_slug=runtime.project.slug,
            node_id=node.node_id,
            slug=file_slug,
            target_url=node.target_url,
            action_tag=node.action_tag,
            cannibal_urls=list(node.cannibal_urls),
            page_type=node.page_type,
            search_intent=node.search_intent,
            main_keyword=node.main_keyword,
            secondary_keywords=list(node.secondary_keywords),
            recommended_title_options=[
                t.strip() for t in llm_res.recommended_title_options if str(t).strip()
            ][:1],
            recommended_meta_description=llm_res.recommended_meta_description,
            target_word_count_range=writing_policy.target_word_count_range or llm_res.target_word_count_range,
            heading_outline=list(llm_res.heading_outline),
            required_entities=list(llm_res.required_entities),
            paa_questions_to_answer=merged_paa,
            ai_overview_insights=llm_res.ai_overview_insights or ai_overview_text,
            information_gain_angles=list(llm_res.information_gain_angles),
            kb_references=grounded_kb_refs,
            schema_markup_types=list(llm_res.schema_markup_types) or ["Article"],
            internal_links_to_insert=internal_links_dicts,
            competitor_snapshots=competitor_snapshots,
            keyword_research=keyword_research,
            input_fingerprint=input_fingerprint,
        )

        json_path = runtime.briefs_dir / f"{file_slug}_brief.json"
        md_path = runtime.briefs_dir / f"{file_slug}_brief.md"
        write_json_artifact(brief, json_path)
        export_brief_markdown(brief, md_path)
        briefs.append(brief)

    if ticket_file is not None and tickets_artifact is not None and consumed_tickets:
        consumed_ids = {t.ticket_id for t in consumed_tickets}
        for t in tickets_artifact.tickets:
            if t.ticket_id in consumed_ids:
                t.status = "SENT_TO_MODULE1"
        write_json_artifact(tickets_artifact, ticket_file)

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="strategy_stage7",
        action="strategy.stage7_briefs_generated",
        target_type="brief_batch",
        target_id=(
            ticket_file.name
            if ticket_file is not None
            else (node_id or (f"sprint_{sprint_week}" if sprint_week else "default"))
        ),
        details={
            "brief_count": len(briefs),
            "node_ids": [b.node_id for b in briefs],
            "slugs": [b.slug for b in briefs],
            "serp_provider": serp_provider,
            "from_tickets": str(ticket_file) if ticket_file is not None else None,
        },
    )
    return briefs
