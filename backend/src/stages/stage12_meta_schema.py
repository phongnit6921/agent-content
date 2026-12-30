"""Stage 12: SEO Metadata Optimization, Exact FAQ Extraction & JSON-LD Schema Validator."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from src.models.article import (
    ArticleMetadata,
    FAQItem,
    MediaManifest,
    SEOMetadataLLMResponse,
    SchemaBundle,
)
from src.models.brief import ContentBrief
from src.models.context import SourceContext
from src.prompts import load_prompt_template
from src.stages.content_common import (
    ARTIFACT_MEDIA_MANIFEST,
    ARTIFACT_OPTIMIZED_ARTICLE,
    ARTIFACT_SCHEMA_JSONLD,
    ContentRuntime,
    atomic_write_text,
)
from src.utils.exporters import read_json_artifact
from src.utils.seo_metadata import metadata_errors
from src.utils.text_norm import slugify, strip_vietnamese_accents


def _strip_inline_markdown(text: str) -> str:
    """Convert inline Markdown formatting into clean visible text."""
    cleaned = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"[*_`~]+", "", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def extract_key_takeaways(markdown_text: str) -> list[str]:
    """Extract Key Takeaways bullets from the top GEO summary box."""
    lines = markdown_text.splitlines()
    takeaways: list[str] = []
    in_box = False
    for line in lines:
        stripped = line.strip()
        folded = strip_vietnamese_accents(stripped)
        if stripped.startswith(">") and ("key takeaways" in folded or "tom tat nhanh" in folded):
            in_box = True
            continue
        if in_box:
            if stripped.startswith(">"):
                item = re.sub(r"^>\s*[-*•]?\s*", "", stripped).strip()
                item = _strip_inline_markdown(item)
                if item:
                    takeaways.append(item)
            elif stripped == "":
                continue
            else:
                break
    return takeaways[:5]


def extract_faq_items_from_markdown(markdown_text: str) -> list[FAQItem]:
    """Extract exact Q&A pairs from the FAQ section so FAQPage Schema matches visible HTML 100%."""
    from src.stages.stage11_media_assets import _strip_existing_media_blocks
    markdown_text = _strip_existing_media_blocks(markdown_text)
    lines = markdown_text.splitlines()
    in_faq = False
    current_q: str | None = None
    current_ans_lines: list[str] = []
    items: list[FAQItem] = []

    def _flush() -> None:
        nonlocal current_q, current_ans_lines
        if current_q and current_ans_lines:
            ans_text = _strip_inline_markdown(" ".join(current_ans_lines))
            if ans_text:
                items.append(FAQItem(question=_strip_inline_markdown(current_q), answer=ans_text))
        current_q = None
        current_ans_lines = []

    for line in lines:
        stripped = line.strip()
        if in_faq and current_q and current_ans_lines:
            folded_line = strip_vietnamese_accents(_strip_inline_markdown(stripped)).strip()
            if folded_line.startswith(("thong tin lien he", "contact information")):
                # A plain-text contact footer ends the FAQ even without a new H2.
                # Remove a separate promotional CTA immediately before that footer.
                if len(current_ans_lines) > 1:
                    tail = strip_vietnamese_accents(current_ans_lines[-1])
                    if "lien he" in tail and any(marker in tail for marker in ("dat lich", "nhan bang", "danh muc")):
                        current_ans_lines.pop()
                _flush()
                break
        if re.match(r"^##\s+", stripped):
            folded = strip_vietnamese_accents(stripped)
            if "cau hoi thuong gap" in folded or "faq" in folded:
                in_faq = True
                continue
            if in_faq:
                _flush()
                break
        if not in_faq:
            continue
        if re.match(r"^###\s+", stripped):
            _flush()
            current_q = re.sub(r"^###\s+", "", stripped).strip()
            continue
        bold_q_match = re.match(r"^(?:[-*•]\s+|\d+\.\s+)?\*\*(.+?\?)\*\*\s*(.*)$", stripped)
        if bold_q_match:
            _flush()
            current_q = bold_q_match.group(1).strip()
            inline_ans = bold_q_match.group(2).strip().lstrip(":-–— ").strip()
            if inline_ans:
                current_ans_lines.append(inline_ans)
            continue
        if current_q:
            if stripped.startswith(("<!--", "> **[MEDIA")):
                continue
            if stripped:
                current_ans_lines.append(stripped)

    _flush()
    return items


def extract_howto_steps(markdown_text: str) -> list[str]:
    """Extract ordered step-by-step instructions (`1.`, `2.`, ...) from the article."""
    steps: list[str] = []
    for line in markdown_text.splitlines():
        m = re.match(r"^\s*\d+\.\s+(.+)$", line)
        if m:
            step_text = _strip_inline_markdown(m.group(1))
            if len(step_text) >= 10:
                steps.append(step_text)
    return steps[:8]


def _write_metadata_from_article(
    runtime: ContentRuntime, brief: ContentBrief, source_ctx: SourceContext,
    article_markdown: str, raw_title: str, raw_desc: str,
) -> tuple[str, str]:
    """Repair missing/invalid metadata in at most two small structured calls.

    Valid writer/editor metadata needs no extra call. Never silently truncate or
    replace a missing description with claims invented by a generic template.
    """
    from src.stages.stage11_media_assets import _strip_existing_media_blocks

    system_prompt, user_template = load_prompt_template("stage12_meta_schema.txt")
    user_prompt = user_template.format(
        business_name=source_ctx.business_name or runtime.project.name,
        domain=source_ctx.domain, language=source_ctx.language,
        main_keyword=brief.main_keyword,
        recommended_title_options=raw_title,
        recommended_meta_description=raw_desc,
        article_markdown=_strip_existing_media_blocks(article_markdown),
    )
    retry_feedback = ""
    for _attempt in range(2):
        response, _usage = runtime.ai_router.call_structured_with_usage(
            task_name="stage12_meta_schema", system_prompt=system_prompt,
            user_prompt=user_prompt + retry_feedback, response_model=SEOMetadataLLMResponse,
            project_id=runtime.project.id, job_id=runtime.job_id,
        )
        title = _strip_inline_markdown(response.seo_title)
        description = _strip_inline_markdown(response.meta_description)
        errors = metadata_errors(title, description)
        if not errors:
            return title, description
        retry_feedback = (
            "\n\nBẢN METADATA VỪA TRẢ CÒN LỖI, HÃY VIẾT LẠI TRỌN Ý:\n"
            + json.dumps({"seo_title": title, "meta_description": description}, ensure_ascii=False)
            + "\n" + "\n".join(errors)
        )
    raise ValueError("[ONPAGE_META] Không tạo được metadata hợp lệ: " + "; ".join(errors))


def validate_json_ld_schemas(
    schemas: list[dict[str, Any]],
    faq_items: list[FAQItem] | None = None,
) -> tuple[bool, list[str]]:
    """Deterministically validate JSON-LD syntax, required `@context`/`@type`, and FAQ parity."""
    errors: list[str] = []
    if not schemas:
        return False, ["json_ld_schemas is empty."]

    try:
        serialized = json.dumps(schemas, ensure_ascii=False)
        parsed = json.loads(serialized)
    except (TypeError, ValueError) as exc:
        return False, [f"Invalid JSON syntax in JSON-LD: {exc}"]

    if not isinstance(parsed, list):
        return False, ["JSON-LD bundle must serialize as a JSON list of objects."]

    expected_faq_questions = {
        strip_vietnamese_accents(item.question) for item in (faq_items or [])
    }

    for idx, obj in enumerate(parsed):
        if not isinstance(obj, dict):
            errors.append(f"Schema #{idx} is not a JSON object.")
            continue
        ctx = obj.get("@context")
        stype = obj.get("@type")
        if not ctx or not isinstance(ctx, str) or "schema.org" not in ctx:
            errors.append(f"Schema #{idx} missing valid '@context' (schema.org).")
        if not stype or not isinstance(stype, str):
            errors.append(f"Schema #{idx} missing valid '@type'.")
            continue

        if stype in ("Article", "BlogPosting"):
            for req in ("headline", "author", "publisher"):
                val = obj.get(req)
                if not val:
                    errors.append(f"{stype} schema missing required field '{req}'.")
        elif stype == "FAQPage":
            entities = obj.get("mainEntity")
            if not isinstance(entities, list) or not entities:
                errors.append("FAQPage schema has empty 'mainEntity'.")
            else:
                for q_idx, q_obj in enumerate(entities):
                    q_name = str(q_obj.get("name") or "").strip()
                    ans_text = str((q_obj.get("acceptedAnswer") or {}).get("text") or "").strip()
                    if not q_name or not ans_text:
                        errors.append(f"FAQPage question #{q_idx} has empty name or answer text.")
                    elif expected_faq_questions and strip_vietnamese_accents(q_name) not in expected_faq_questions:
                        errors.append(
                            f"FAQPage question '{q_name}' does not match rendered article FAQ text."
                        )
        elif stype == "HowTo":
            steps = obj.get("step")
            if not isinstance(steps, list) or not steps:
                errors.append("HowTo schema has empty 'step' list.")
        elif stype in ("Service", "Product"):
            if not obj.get("name"):
                errors.append(f"{stype} schema missing required field 'name'.")

    return len(errors) == 0, errors


def build_json_ld_schemas(
    *,
    metadata: ArticleMetadata,
    brief: ContentBrief,
    source_ctx: SourceContext,
    howto_steps: list[str],
    hero_image_url: str | None = None,
) -> list[dict[str, Any]]:
    """Construct Schema.org JSON-LD blocks aligned with `brief.schema_markup_types`."""
    brand = source_ctx.business_name or source_ctx.project_slug or source_ctx.domain
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    requested_types = {t.strip().lower() for t in (brief.schema_markup_types or []) if t.strip()}

    article_type = "BlogPosting" if "blogposting" in requested_types else "Article"
    article_schema: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": article_type,
        "headline": metadata.seo_title,
        "description": metadata.meta_description,
        "inLanguage": source_ctx.language,
        "mainEntityOfPage": {
            "@type": "WebPage",
            "@id": brief.target_url or f"{source_ctx.domain}/{metadata.url_slug}",
        },
        "author": {
            "@type": "Organization",
            "name": brand,
            "url": source_ctx.domain,
        },
        "publisher": {
            "@type": "Organization",
            "name": brand,
            "url": source_ctx.domain,
        },
        "datePublished": now_iso,
        "dateModified": now_iso,
    }
    if hero_image_url:
        article_schema["image"] = hero_image_url

    schemas: list[dict[str, Any]] = [article_schema]

    # FAQPage (emit only when explicitly requested in `brief.schema_markup_types`;
    # Google retired generic FAQ rich results in 2026 so do not bloat every article unconditionally)
    if metadata.faq_items and ("faqpage" in requested_types or "faq" in requested_types):
        schemas.append(
            {
                "@context": "https://schema.org",
                "@type": "FAQPage",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": item.question,
                        "acceptedAnswer": {
                            "@type": "Answer",
                            "text": item.answer,
                        },
                    }
                    for item in metadata.faq_items
                ],
            }
        )

    # HowTo (emit only when explicitly requested in `brief.schema_markup_types` and steps exist)
    if "howto" in requested_types and howto_steps:
        schemas.append(
            {
                "@context": "https://schema.org",
                "@type": "HowTo",
                "name": metadata.seo_title,
                "description": metadata.meta_description,
                "step": [
                    {
                        "@type": "HowToStep",
                        "position": idx,
                        "name": f"Bước {idx}",
                        "text": step_text,
                    }
                    for idx, step_text in enumerate(howto_steps, start=1)
                ],
            }
        )

    # Service / Product (for commercial pillars / service pages)
    if "product" in requested_types:
        schemas.append(
            {
                "@context": "https://schema.org",
                "@type": "Product",
                "name": brief.main_keyword.capitalize(),
                "description": metadata.meta_description,
                "brand": {"@type": "Brand", "name": brand},
                "url": brief.target_url or f"{source_ctx.domain}/{metadata.url_slug}",
            }
        )
    elif "service" in requested_types or brief.page_type == "SERVICE_PRODUCT_PAGE":
        schemas.append(
            {
                "@context": "https://schema.org",
                "@type": "Service",
                "name": brief.main_keyword.capitalize(),
                "description": metadata.meta_description,
                "provider": {
                    "@type": "Organization",
                    "name": brand,
                    "url": source_ctx.domain,
                },
                "areaServed": source_ctx.country_code,
                "url": brief.target_url or f"{source_ctx.domain}/{metadata.url_slug}",
            }
        )

    return schemas


def run_stage12_meta_schema(
    runtime: ContentRuntime,
    brief: ContentBrief,
    article_markdown: str | None = None,
    media_manifest: MediaManifest | None = None,
    *,
    existing_metadata: ArticleMetadata | None = None,
    generated_metadata: dict[str, str] | None = None,
) -> SchemaBundle:
    """Execute Stage 12: Optimize SEO metadata, extract FAQ/HowTo, build & validate JSON-LD."""
    article_dir = runtime.article_dir(brief.slug)
    article_path = article_dir / ARTIFACT_OPTIMIZED_ARTICLE
    if article_markdown is None:
        if not article_path.exists():
            raise FileNotFoundError(f"Stage 10/11 article not found: {article_path}")
        article_markdown = article_path.read_text(encoding="utf-8")

    if media_manifest is None:
        manifest_path = article_dir / ARTIFACT_MEDIA_MANIFEST
        if manifest_path.is_file():
            media_manifest = read_json_artifact(MediaManifest, manifest_path)

    source_ctx = runtime.load_source_context()
    brand = source_ctx.business_name or runtime.project.name

    # Deterministic extractions guaranteeing 100% text parity with article body
    extracted_takeaways = extract_key_takeaways(article_markdown)
    extracted_faqs = extract_faq_items_from_markdown(article_markdown)
    extracted_steps = extract_howto_steps(article_markdown)

    if existing_metadata is not None:
        raw_title = existing_metadata.seo_title
        raw_desc = existing_metadata.meta_description
        raw_slug = existing_metadata.url_slug
        howto_steps = extracted_steps
        fallback_takeaways: list[str] = []
        metadata_source = "retained_editor"
    else:
        # The writer returns metadata grounded in its completed draft, in the same
        # call. Missing or invalid fields remain visible for code QA and editing.
        raw_title = (generated_metadata or {}).get("seo_title", "")
        raw_desc = (generated_metadata or {}).get("meta_description", "")
        raw_slug = brief.slug
        howto_steps = extracted_steps
        fallback_takeaways = []
        metadata_source = "completed_draft"

    seo_title = raw_title.strip() if existing_metadata is not None else _strip_inline_markdown(raw_title)
    meta_desc = raw_desc.strip() if existing_metadata is not None else _strip_inline_markdown(raw_desc)
    if metadata_errors(seo_title, meta_desc):
        metadata_source = "needs_human_edit"
    url_slug = slugify(raw_slug or brief.slug)

    key_takeaways = extracted_takeaways or fallback_takeaways
    if not key_takeaways:
        key_takeaways = [
            f"Tổng quan trực diện và tiêu chuẩn đánh giá {brief.main_keyword}.",
            f"Quy trình triển khai từng bước gắn với dữ liệu kiểm chứng từ {brand}.",
            f"Giải đáp các câu hỏi thường gặp xoay quanh {brief.main_keyword}.",
        ]

    metadata = ArticleMetadata(
        seo_title=seo_title,
        meta_description=meta_desc,
        url_slug=url_slug,
        focus_keyword=brief.main_keyword,
        key_takeaways_box=key_takeaways,
        faq_items=extracted_faqs,
    )

    # Only attach a verified remote image URL; never fabricate `/wp-content/uploads/{filename}`
    # (which lacks WordPress `/YYYY/MM/` subdirectories and yields HTTP 404).
    hero_img_url: str | None = None
    if media_manifest:
        for asset in media_manifest.assets:
            if asset.image_type == "HERO" and asset.cms_media_url:
                hero_img_url = asset.cms_media_url
                break

    json_ld_schemas = build_json_ld_schemas(
        metadata=metadata,
        brief=brief,
        source_ctx=source_ctx,
        howto_steps=howto_steps,
        hero_image_url=hero_img_url,
    )
    schema_valid, validation_errors = validate_json_ld_schemas(
        json_ld_schemas, faq_items=extracted_faqs
    )

    bundle = SchemaBundle(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        node_id=brief.node_id,
        slug=brief.slug,
        metadata=metadata,
        json_ld_schemas=json_ld_schemas,
        schema_valid=schema_valid,
        validation_errors=validation_errors,
    )

    # Persist valid standalone JSON-LD artifact (`05_schema.jsonld`)
    schema_path = article_dir / ARTIFACT_SCHEMA_JSONLD
    atomic_write_text(
        json.dumps(json_ld_schemas, ensure_ascii=False, indent=2) + "\n",
        schema_path,
    )

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="content_stage12",
        action="content.stage12_meta_schema_generated",
        target_type="article",
        target_id=brief.slug,
        details={
            "seo_title_len": len(seo_title),
            "meta_description_len": len(meta_desc),
            "metadata_source": metadata_source,
            "schema_types": [s.get("@type") for s in json_ld_schemas],
            "faq_count": len(extracted_faqs),
            "schema_valid": schema_valid,
        },
    )
    return bundle
