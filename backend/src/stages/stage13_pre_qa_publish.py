"""Stage 13: Deterministic Pre-QA Audit, Clean HTML Export, Packaging & Draft-Only CMS Push."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

import markdown as md_lib
from bs4 import BeautifulSoup

from src.clients.cms_wordpress import FORCED_DRAFT_STATUS, WordPressCMSAdapter
from src.clients.wordpress_client import WordPressConnector
from src.models.article import (
    BrandVoiceConfig,
    ContentActionTag,
    FinalArticlePayload,
    KeywordCoverage,
    MediaManifest,
    PreQAReport,
    SchemaBundle,
)
from src.models.brief import ContentBrief
from src.stages.content_common import (
    ARTIFACT_FINAL_PAYLOAD,
    ARTIFACT_HTML_EXPORT,
    ARTIFACT_MEDIA_MANIFEST,
    ARTIFACT_OPTIMIZED_ARTICLE,
    ARTIFACT_PRE_QA_REPORT,
    ContentRuntime,
    atomic_write_text,
)
from src.stages.stage12_meta_schema import validate_json_ld_schemas
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.html_sanitizer import sanitize_article_html
from src.utils.seo_metadata import metadata_errors, metadata_warnings
from src.utils.text_norm import strip_vietnamese_accents

_PLACEHOLDER_RE = re.compile(r"\[CẦN BỔ SUNG:[^\]]*\]", flags=re.IGNORECASE)
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", flags=re.DOTALL)


def convert_markdown_to_html(
    markdown_text: str,
    *,
    strip_media_placeholders: bool = True,
    project_domain: str = "",
) -> str:
    """Convert Markdown to sanitized, XSS-safe, CMS-ready HTML (stripping internal MEDIA/link notes)."""
    from src.stages.internal_link_policy import strip_editorial_link_notes
    from src.stages.stage9_drafting_geo import ensure_references_at_bottom

    cleaned_md = _HTML_COMMENT_RE.sub("", markdown_text or "")
    cleaned_md, _ = strip_editorial_link_notes(cleaned_md)
    cleaned_md = ensure_references_at_bottom(cleaned_md)
    raw_html = md_lib.markdown(
        cleaned_md,
        extensions=["tables", "fenced_code", "sane_lists", "nl2br"],
        output_format="html",
    )
    return sanitize_article_html(
        raw_html,
        strip_media_placeholders=strip_media_placeholders,
        project_domain=project_domain,
    )


def _is_media_placeholder_block(elem: Any) -> bool:
    return elem.name == "blockquote" and "MEDIA PLACEHOLDER" in elem.get_text(" ", strip=True)


def _count_prose_words(html_content: str) -> int:
    soup = BeautifulSoup(html_content, "lxml")
    for bq in soup.find_all("blockquote"):
        if _is_media_placeholder_block(bq):
            bq.decompose()
    text = soup.get_text(" ", strip=True)
    words = [w for w in re.split(r"\s+", text) if re.search(r"[A-Za-z0-9À-ỹ]", w)]
    return len(words)


def _first_100_body_words(html_content: str) -> str:
    soup = BeautifulSoup(html_content, "lxml")
    body = soup.body or soup
    collected: list[str] = []
    for elem in body.find_all(["p", "li", "blockquote"]):
        if _is_media_placeholder_block(elem):
            continue
        if elem.find_parent("blockquote") and _is_media_placeholder_block(
            elem.find_parent("blockquote")
        ):
            continue
        if elem.name == "p" and elem.find("img") is not None:
            continue
        tokens = elem.get_text(" ", strip=True).split()
        collected.extend(tokens)
        if len(collected) >= 100:
            break
    return " ".join(collected[:100])


def _check_headings(soup: BeautifulSoup) -> tuple[int, str, bool]:
    headings = soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
    h1s = [h.get_text(" ", strip=True) for h in headings if h.name == "h1"]
    h1_text = h1s[0] if h1s else ""
    hierarchy_valid = True
    prev_level = 0
    for h in headings:
        lvl = int(h.name[1])
        if prev_level > 0 and lvl > prev_level + 1:
            hierarchy_valid = False
            break
        prev_level = lvl
    return len(h1s), h1_text, hierarchy_valid


def _has_answer_first_opening(soup: BeautifulSoup) -> bool:
    """Check whether at least one H2/H3 is directly followed by a concise 25-95 word paragraph."""
    for heading in soup.find_all(["h2", "h3"]):
        nxt = heading.find_next_sibling()
        while nxt is not None:
            if nxt.name in ("blockquote", "figure") and "MEDIA PLACEHOLDER" in nxt.get_text():
                nxt = nxt.find_next_sibling()
                continue
            if nxt.name == "p" and nxt.find("img") is not None:
                nxt = nxt.find_next_sibling()
                continue
            break
        if nxt is not None and nxt.name == "p":
            wc = len(nxt.get_text(" ", strip=True).split())
            if 25 <= wc <= 95:
                return True
    return False


def _is_internal_href(href: str, project_domain: str) -> bool:
    """Return True only for same-site or relative internal links (never external citations/anchors)."""
    raw = (href or "").strip()
    if not raw or raw.startswith("#"):
        return False
    lowered = raw.lower()
    if lowered.startswith(("mailto:", "tel:", "javascript:", "data:")):
        return False
    if raw.startswith("//"):
        parsed = urlsplit(f"https:{raw}")
    else:
        parsed = urlsplit(raw)
    if not parsed.scheme and not parsed.netloc:
        return True
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return False
    proj_raw = (project_domain or "").strip()
    if not proj_raw:
        return False
    if "://" not in proj_raw:
        proj_raw = f"https://{proj_raw}"
    proj_host = (urlsplit(proj_raw).hostname or "").lower().removeprefix("www.")
    url_host = parsed.hostname.lower().removeprefix("www.")
    return bool(proj_host and url_host and url_host == proj_host)


def run_pre_qa_checks(
    *,
    project_id: str,
    project_slug: str,
    brief: ContentBrief,
    brand_voice: BrandVoiceConfig,
    markdown_content: str,
    html_content: str,
    schema_bundle: SchemaBundle,
    project_domain: str = "",
) -> PreQAReport:
    """Execute 100% deterministic Python Pre-QA audit producing `PreQAReport`."""
    soup = BeautifulSoup(html_content, "lxml")
    full_text = soup.get_text(" ", strip=True)
    full_folded = strip_vietnamese_accents(full_text)
    main_kw_folded = strip_vietnamese_accents(brief.main_keyword)

    # Generated media instructions/captions are managed separately from article prose.
    from src.stages.stage11_media_assets import _strip_existing_media_blocks
    word_count = _count_prose_words(convert_markdown_to_html(
        _strip_existing_media_blocks(markdown_content)))
    min_wc, max_wc = brand_voice.target_word_count_range or brief.target_word_count_range

    h1_count, h1_text, heading_hierarchy_valid = _check_headings(soup)
    first_100w = _first_100_body_words(html_content)

    # Keyword coverage (for very long keywords > 55 chars, accept >= 75% token overlap in title/H1
    # so strict <= 65-char SEO title limits do not mathematically conflict with exact-substring match)
    def _kw_present_in_heading(text: str) -> bool:
        if not main_kw_folded:
            return False
        folded_target = strip_vietnamese_accents(text)
        if main_kw_folded in folded_target:
            return True
        if len(main_kw_folded) > 55:
            kw_tokens = [t for t in main_kw_folded.split() if len(t) >= 2]
            target_tokens = set(folded_target.split())
            if kw_tokens and (sum(1 for t in kw_tokens if t in target_tokens) / len(kw_tokens)) >= 0.75:
                return True
        return False

    main_kw_in_title = _kw_present_in_heading(schema_bundle.metadata.seo_title)
    main_kw_in_h1 = _kw_present_in_heading(h1_text)
    main_kw_in_first_100w = bool(
        main_kw_folded and main_kw_folded in strip_vietnamese_accents(first_100w)
    )

    sec_kws = [k for k in brief.secondary_keywords if k.strip()]
    if sec_kws:
        sec_hits = sum(
            1 for kw in sec_kws if strip_vietnamese_accents(kw) in full_folded
        )
        secondary_kw_ratio = round(sec_hits / len(sec_kws), 3)
    else:
        secondary_kw_ratio = 1.0

    keyword_coverage = KeywordCoverage(
        main_kw_in_title=main_kw_in_title,
        main_kw_in_h1=main_kw_in_h1,
        main_kw_in_first_100w=main_kw_in_first_100w,
        secondary_kw_ratio=secondary_kw_ratio,
    )

    # Entity coverage
    req_entities = [e for e in brief.required_entities if e.strip()]
    if req_entities:
        ent_hits = sum(
            1 for ent in req_entities if strip_vietnamese_accents(ent) in full_folded
        )
        entity_coverage_ratio = round(ent_hits / len(req_entities), 3)
    else:
        entity_coverage_ratio = 1.0

    # Internal links & heading link check (exclude external references and footer contact homepage link)
    from src.stages.internal_link_policy import is_contact_homepage_link

    effective_domain = (project_domain or brief.target_url or "").strip()
    internal_links = []
    current_heading = ""
    for node in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "a"]):
        if node.name != "a":
            current_heading = node.get_text(" ", strip=True)
            continue
        href = str(node.get("href") or "")
        if not href or not _is_internal_href(href, effective_domain):
            continue
        parent = node.find_parent(["p", "li", "td", "blockquote"]) or node.parent
        parent_text = parent.get_text(" ", strip=True) if parent is not None else ""
        if is_contact_homepage_link(href, parent_text, effective_domain, heading=current_heading):
            continue
        internal_links.append(node)
    internal_links_injected = len(internal_links)
    links_in_headings = [
        a for h in soup.find_all(["h1", "h2", "h3", "h4"]) for a in h.find_all("a", href=True)
    ]

    # Placeholders & forbidden phrases
    placeholder_count = len(_PLACEHOLDER_RE.findall(markdown_content))
    forbidden_phrases_found: list[str] = []
    for phrase in brand_voice.forbidden_phrases:
        p = phrase.strip()
        if not p:
            continue
        if p.lower() in full_text.lower() or strip_vietnamese_accents(p) in full_folded:
            forbidden_phrases_found.append(p)

    # Schema validation re-check
    schema_valid, schema_errors = validate_json_ld_schemas(
        schema_bundle.json_ld_schemas, faq_items=schema_bundle.metadata.faq_items
    )

    # GEO readiness score (0-100); honor project's `require_key_takeaways` setting
    geo_score = 0
    if brand_voice.require_key_takeaways:
        if len(schema_bundle.metadata.key_takeaways_box) >= 3:
            geo_score += 20
        if _has_answer_first_opening(soup):
            geo_score += 20
        if soup.find("table") is not None:
            geo_score += 20
        if soup.find(["ol", "ul"]) is not None:
            geo_score += 15
        if len(schema_bundle.metadata.faq_items) >= 2:
            geo_score += 15
    else:
        if _has_answer_first_opening(soup):
            geo_score += 30
        if soup.find("table") is not None:
            geo_score += 25
        if soup.find(["ol", "ul"]) is not None:
            geo_score += 15
        if len(schema_bundle.metadata.faq_items) >= 2:
            geo_score += 20
    paragraphs = [p for p in soup.find_all("p") if p.get_text(" ", strip=True)]
    if paragraphs:
        short_p = sum(1 for p in paragraphs if len(p.get_text(" ", strip=True).split()) <= 95)
        if (short_p / len(paragraphs)) >= 0.8:
            geo_score += 10
    geo_score = min(100, geo_score)

    # Warnings assembly
    warnings: list[str] = []
    if word_count < (min_wc if brand_voice.target_word_count_range else int(min_wc * 0.8)):
        warnings.append(
            f"Word count ({word_count}) thấp hơn ngưỡng mục tiêu ({min_wc}-{max_wc} từ)."
        )
    elif word_count > max_wc:
        warnings.append(
            f"Word count ({word_count}) vượt quá ngưỡng mục tiêu ({min_wc}-{max_wc} từ)."
        )
    if not main_kw_in_title:
        warnings.append(
            "SEO title dùng chủ đề rút gọn; kiểm tra khớp search intent, không ép nguyên câu từ khóa dài."
            if len(main_kw_folded) > 55 else "Từ khóa chính chưa xuất hiện trong seo_title."
        )
    if not main_kw_in_h1:
        warnings.append("Từ khóa chính chưa xuất hiện trong thẻ H1.")
    if not main_kw_in_first_100w:
        warnings.append("Từ khóa chính chưa xuất hiện trong 100 từ đầu tiên.")
    if h1_count != 1:
        warnings.append(f"Bài viết phải có đúng 1 thẻ H1 (hiện tại: {h1_count}).")
    if not heading_hierarchy_valid:
        warnings.append("Cấu trúc Heading bị nhảy cấp (VD: H2 -> H4 không có H3).")
    if links_in_headings:
        warnings.append(f"Phát hiện {len(links_in_headings)} link nằm trong thẻ Heading.")
    if forbidden_phrases_found:
        warnings.append(
            f"Còn sót từ cấm Brand Voice: {', '.join(forbidden_phrases_found)}."
        )
    if placeholder_count > 0:
        warnings.append(
            f"Có {placeholder_count} thẻ [CẦN BỔ SUNG: ...] cần biên tập viên điền dữ liệu thật trước khi publish."
        )
    meta_errors = metadata_errors(schema_bundle.metadata.seo_title, schema_bundle.metadata.meta_description)
    warnings.extend(meta_errors)
    warnings.extend(metadata_warnings(schema_bundle.metadata.seo_title, schema_bundle.metadata.meta_description))
    if not schema_valid:
        warnings.extend(f"JSON-LD error: {err}" for err in schema_errors)

    passed = (
        schema_valid
        and not meta_errors
        and word_count <= max_wc
        and h1_count == 1
        and heading_hierarchy_valid
        and len(links_in_headings) == 0
        and len(forbidden_phrases_found) == 0
        and (main_kw_in_title or len(main_kw_folded) > 55)
        and main_kw_in_h1
        and geo_score >= 60
    )

    return PreQAReport(
        project_id=project_id,
        project_slug=project_slug,
        node_id=brief.node_id,
        slug=brief.slug,
        passed=passed,
        word_count=word_count,
        target_word_count_range=brand_voice.target_word_count_range or brief.target_word_count_range,
        keyword_coverage=keyword_coverage,
        entity_coverage_ratio=entity_coverage_ratio,
        geo_readiness_score=geo_score,
        internal_links_injected=internal_links_injected,
        placeholder_count=placeholder_count,
        forbidden_phrases_found=forbidden_phrases_found,
        schema_valid=schema_valid,
        h1_count=h1_count,
        heading_hierarchy_valid=heading_hierarchy_valid,
        warnings=warnings,
    )


def push_payload_to_wordpress_draft(
    runtime: ContentRuntime,
    payload: FinalArticlePayload,
) -> tuple[FinalArticlePayload, dict[str, Any]]:
    """Push `FinalArticlePayload` to the project's isolated WordPress strictly as `draft`."""
    article_dir = runtime.article_dir(payload.slug)
    wp_conn: Any = runtime.connector_factory.create(
        "wordpress", project_slug_or_id=runtime.project.id
    )
    assert isinstance(wp_conn, WordPressConnector)

    adapter = WordPressCMSAdapter(wp_conn)
    updated_payload, post_res = adapter.push_draft(
        payload,
        article_dir=article_dir,
        status=FORCED_DRAFT_STATUS,
        canonical_url=payload.target_url or None,
    )

    # Persist updated CMS IDs/URLs back to final_payload.json & media manifest
    write_json_artifact(updated_payload, article_dir / ARTIFACT_FINAL_PAYLOAD)
    manifest_path = article_dir / ARTIFACT_MEDIA_MANIFEST
    if manifest_path.is_file():
        manifest = read_json_artifact(MediaManifest, manifest_path)
        manifest.assets = list(updated_payload.media_assets)
        write_json_artifact(manifest, manifest_path)

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="content_stage13",
        action="content.cms_draft_pushed",
        target_type="article",
        target_id=payload.slug,
        details={
            "cms_post_id": updated_payload.cms_post_id,
            "cms_edit_url": updated_payload.cms_edit_url,
            "cms_status": updated_payload.cms_status,
            "seo_plugin": post_res.get("seo_plugin"),
        },
    )
    return updated_payload, post_res


def run_stage13_pre_qa_publish(
    runtime: ContentRuntime,
    brief: ContentBrief,
    schema_bundle: SchemaBundle,
    media_manifest: MediaManifest,
    article_markdown: str | None = None,
    *,
    push_cms: bool = False,
) -> FinalArticlePayload:
    """Execute Stage 13: Pre-QA audit, HTML export, `final_payload.json` & optional WP Draft push."""
    article_dir = runtime.article_dir(brief.slug)
    article_path = article_dir / ARTIFACT_OPTIMIZED_ARTICLE
    if article_markdown is None:
        if not article_path.exists():
            raise FileNotFoundError(f"Optimized article not found: {article_path}")
        article_markdown = article_path.read_text(encoding="utf-8")

    source_ctx = runtime.load_source_context()
    brand_voice = runtime.load_brand_voice(source_ctx)

    effective_domain = source_ctx.domain or runtime.project.domain or brief.target_url
    html_content = convert_markdown_to_html(article_markdown, project_domain=effective_domain)
    pre_qa = run_pre_qa_checks(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        brief=brief,
        brand_voice=brand_voice,
        markdown_content=article_markdown,
        html_content=html_content,
        schema_bundle=schema_bundle,
        project_domain=effective_domain,
    )

    write_json_artifact(pre_qa, article_dir / ARTIFACT_PRE_QA_REPORT)
    atomic_write_text(html_content + "\n", article_dir / ARTIFACT_HTML_EXPORT)

    action_tag: ContentActionTag = (
        brief.action_tag if brief.action_tag in ("NEW", "REFRESH", "MERGE") else "NEW"
    )

    # Preserve existing CMS identity across revisions (`F06`) and attach actual writer/editor AI (`F04`)
    existing_cms_post_id: int | None = None
    existing_cms_edit_url: str | None = None
    existing_cms_status: str | None = None
    existing_cms_orig_status: str | None = None
    existing_cms_modified_gmt: str | None = None
    final_payload_path = article_dir / ARTIFACT_FINAL_PAYLOAD
    if final_payload_path.is_file():
        try:
            prev_payload = read_json_artifact(FinalArticlePayload, final_payload_path)
            if prev_payload.project_id == runtime.project.id:
                existing_cms_post_id = prev_payload.cms_post_id
                existing_cms_edit_url = prev_payload.cms_edit_url
                existing_cms_status = prev_payload.cms_status
                existing_cms_orig_status = prev_payload.cms_original_status
                existing_cms_modified_gmt = prev_payload.cms_modified_gmt
        except Exception:
            pass

    gen_meta_path = article_dir / "02_generation_meta.json"
    gen_meta: dict[str, Any] = {}
    if gen_meta_path.is_file():
        try:
            gen_meta = json.loads(gen_meta_path.read_text(encoding="utf-8"))
        except Exception:
            gen_meta = {}

    payload = FinalArticlePayload(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        node_id=brief.node_id,
        slug=brief.slug,
        action_tag=action_tag,
        target_url=brief.target_url,
        metadata=schema_bundle.metadata,
        markdown_content=article_markdown,
        html_content=html_content,
        media_assets=list(media_manifest.assets),
        schema_bundle=schema_bundle,
        pre_qa_report=pre_qa,
        cms_post_id=existing_cms_post_id,
        cms_edit_url=existing_cms_edit_url,
        cms_status=existing_cms_status,
        cms_original_status=existing_cms_orig_status,
        cms_modified_gmt=existing_cms_modified_gmt,
        writer_provider=str(gen_meta.get("writer_provider") or ""),
        writer_model=str(gen_meta.get("writer_model") or ""),
        editor_provider=str(gen_meta.get("editor_provider") or ""),
        editor_model=str(gen_meta.get("editor_model") or ""),
    )
    write_json_artifact(payload, final_payload_path)

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="content_stage13",
        action="content.stage13_pre_qa_completed",
        target_type="article",
        target_id=brief.slug,
        details={
            "passed": pre_qa.passed,
            "word_count": pre_qa.word_count,
            "geo_readiness_score": pre_qa.geo_readiness_score,
            "internal_links_injected": pre_qa.internal_links_injected,
            "placeholder_count": pre_qa.placeholder_count,
            "warnings_count": len(pre_qa.warnings),
        },
    )

    if push_cms and runtime.settings.cms_provider != "local_only":
        payload, _post_res = push_payload_to_wordpress_draft(runtime, payload)

    return payload
