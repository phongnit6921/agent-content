"""Stage 11: SEO Media Planning, Placeholder Injection & WebP Image Generation."""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Literal

from src.clients.image_client import build_image_client
from src.clients.providers.base_provider import estimate_image_usd
from src.core.exceptions import BudgetExceededError, TokenBudgetExceededError
from src.core.media_library import article_image_context, load_library, prepare_asset_inputs
from src.models.ai import AIUsageRecord
from src.models.article import (
    MediaAsset,
    MediaManifest,
    MediaPlanLLMResponse,
)
from src.models.brief import ContentBrief
from src.models.context import SourceContext
from src.prompts import load_prompt_template
from src.prompts.featured_image import build_featured_image_prompt
from src.stages.content_common import (
    ARTIFACT_MEDIA_MANIFEST,
    ARTIFACT_OPTIMIZED_ARTICLE,
    ASSETS_SUBDIR,
    ContentRuntime,
    atomic_write_text,
)
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.utils.text_norm import slugify, strip_vietnamese_accents

logger = logging.getLogger(__name__)

_MEDIA_MARKER_START = "<!-- SEO_AGENT_MEDIA_START -->"
_MEDIA_MARKER_END = "<!-- SEO_AGENT_MEDIA_END -->"
_MEDIA_BLOCK_RE = re.compile(
    r"\n*<!-- SEO_AGENT_MEDIA_START -->.*?<!-- SEO_AGENT_MEDIA_END -->\n*",
    flags=re.DOTALL,
)


def _extract_headings(markdown_text: str) -> list[tuple[int, str]]:
    headings: list[tuple[int, str]] = []
    for line in markdown_text.splitlines():
        m = re.match(r"^(#{1,3})\s+(.+)$", line.strip())
        if m:
            headings.append((len(m.group(1)), m.group(2).strip()))
    return headings


def build_full_article_section_digest(markdown_text: str, max_chars: int = 9000) -> str:
    """Build a balanced full-article digest covering every H1/H2/H3 section from start to finish."""
    if len(markdown_text) <= max_chars:
        return markdown_text
    blocks: list[tuple[str, list[str]]] = []
    cur_head = "Mở bài"
    cur_lines: list[str] = []
    for raw_line in markdown_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if re.match(r"^#{1,3}\s+", line):
            if cur_lines:
                blocks.append((cur_head, cur_lines))
            cur_head = line
            cur_lines = []
        else:
            cur_lines.append(line)
    if cur_lines or cur_head:
        blocks.append((cur_head, cur_lines))

    per_block_budget = max(220, max_chars // max(1, len(blocks)))
    parts: list[str] = []
    for head, b_lines in blocks:
        body = "\n".join(b_lines)
        if len(body) > per_block_budget:
            body = body[: per_block_budget - 3].rstrip() + "..."
        parts.append(f"{head}\n{body}".strip())
    return "\n\n".join(parts)[:max_chars]


_ORPHAN_MEDIA_PLACEHOLDER_LINE_RE = re.compile(
    r"(?im)^>\s*\*\*\[MEDIA PLACEHOLDER[^\n]*\n(?:>\s*\*\*(?:Alt text|Hướng dẫn Design)[^\n]*\n?)*"
)


def _strip_existing_media_blocks(markdown_text: str) -> str:
    cleaned = _MEDIA_BLOCK_RE.sub("\n\n", markdown_text)
    cleaned = _ORPHAN_MEDIA_PLACEHOLDER_LINE_RE.sub("\n\n", cleaned)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip() + "\n"


def _normalize_webp_filename(raw_name: str, fallback_slug: str, idx: int) -> str:
    stem = raw_name.strip()
    if stem.lower().endswith((".webp", ".png", ".jpg", ".jpeg")):
        stem = stem.rsplit(".", 1)[0]
    cleaned = slugify(stem or f"{fallback_slug}-hinh-{idx}", max_length=72)
    return f"{cleaned}.webp"


def _render_media_snippet(asset: MediaAsset, *, include_placeholder: bool = False) -> str:
    src = (asset.local_path or "").strip() or (asset.cms_media_url or "").strip()
    if src:
        caption_line = f"\n*{asset.caption}*" if asset.caption else ""
        return (
            f"{_MEDIA_MARKER_START}\n"
            f"![{asset.alt_text}]({src}){caption_line}\n"
            f"{_MEDIA_MARKER_END}"
        )

    if not include_placeholder:
        return ""

    return (
        f"{_MEDIA_MARKER_START}\n"
        f"> **[MEDIA PLACEHOLDER — {asset.image_type}]** `{asset.seo_filename}`  \n"
        f"> **Alt text:** {asset.alt_text}  \n"
        f"> **Hướng dẫn Design / Chụp ảnh thật:** {asset.prompt_or_instruction}\n"
        f"{_MEDIA_MARKER_END}"
    )


def _inject_media_into_markdown(
    markdown_text: str,
    assets: list[MediaAsset],
    *,
    include_placeholders: bool = False,
) -> str:
    """Insert ready HERO before first H2 and ready body images after section prose; omit skipped assets completely."""
    cleaned = _strip_existing_media_blocks(markdown_text)
    active_assets = [
        asset
        for asset in assets
        if include_placeholders
        or bool((asset.local_path or "").strip() or (asset.cms_media_url or "").strip())
    ]
    if not active_assets:
        return cleaned

    lines = cleaned.splitlines()
    before_line: dict[int, list[str]] = {}
    after_line: dict[int, list[str]] = {}
    unmatched: list[MediaAsset] = []

    heading_lines: list[tuple[int, int, str]] = []
    for idx, line in enumerate(lines):
        m = re.match(r"^(#{1,3})\s+(.+)$", line.strip())
        if m:
            heading_lines.append((idx, len(m.group(1)), m.group(2).strip()))

    first_h2_idx = next((idx for idx, level, _ in heading_lines if level == 2), None)

    def _section_insert_line(start_idx: int) -> int:
        """Return the last non-empty prose line index inside the heading's section, before the next heading."""
        next_h = next((idx for idx, _, _ in heading_lines if idx > start_idx), len(lines))
        # Walk backwards from next heading to find the end of this section's content (before blank lines)
        end_idx = next_h - 1
        while end_idx > start_idx and not lines[end_idx].strip():
            end_idx -= 1
        # Never place an illustration at the very end of the entire article
        if next_h == len(lines):
            # Fallback to end of first paragraph after heading if there's only one section left
            para_end = start_idx + 1
            while para_end < end_idx and not lines[para_end].strip():
                para_end += 1
            while para_end < end_idx and lines[para_end].strip():
                para_end += 1
            return max(start_idx, para_end - 1)
        return max(start_idx, end_idx)

    for asset in active_assets:
        snippet = _render_media_snippet(asset, include_placeholder=include_placeholders)
        if not snippet:
            continue
        if asset.image_type == "HERO":
            if first_h2_idx is not None:
                # Place right above the first H2 (immediately below H1 + short answer paragraph)
                before_line.setdefault(first_h2_idx, []).append(snippet)
            elif heading_lines:
                after_line.setdefault(_section_insert_line(heading_lines[0][0]), []).append(
                    snippet
                )
            else:
                unmatched.append(asset)
            continue

        target = asset.placement_heading.strip().lower()
        matched_line: int | None = None
        for line_idx, level, h_text in heading_lines:
            if level == 1:
                continue
            if h_text.lower() == target or target in h_text.lower() or h_text.lower() in target:
                matched_line = line_idx
                break

        if matched_line is not None:
            after_line.setdefault(_section_insert_line(matched_line), []).append(
                snippet
            )
        else:
            unmatched.append(asset)

    out_lines: list[str] = []
    for idx, line in enumerate(lines):
        if idx in before_line:
            for snippet in before_line[idx]:
                out_lines.extend(["", snippet, ""])
        out_lines.append(line)
        if idx in after_line:
            for snippet in after_line[idx]:
                out_lines.extend(["", snippet, ""])

    if unmatched:
        # Insert unmatched illustrations before the last H2 instead of dumping at article bottom
        insert_pos = len(out_lines)
        if len(heading_lines) >= 2:
            last_h2_text = heading_lines[-1][2]
            for i in range(len(out_lines) - 1, -1, -1):
                if re.match(r"^##\s+", out_lines[i].strip()) and last_h2_text in out_lines[i]:
                    insert_pos = i
                    break
        extra_lines: list[str] = []
        for asset in unmatched:
            snippet = _render_media_snippet(asset, include_placeholder=include_placeholders)
            if snippet:
                extra_lines.extend(["", snippet, ""])
        out_lines[insert_pos:insert_pos] = extra_lines

    return re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip() + "\n"


_THUMBNAIL_TRAILING_FILLER_RE = re.compile(
    r"\s+(?:gồm\s+những\s+gì|bao\s+gồm\s+những\s+gì|là\s+gì|như\s+thế\s+nào|"
    r"cần\s+lưu\s+ý\s+gì|cần\s+biết|chi\s+tiết\s+nhất|mới\s+nhất(?:\s+\d{4})?)\??$",
    flags=re.IGNORECASE,
)


def thumbnail_headline(title: str, main_keyword: str = "") -> str:
    """Distill a punchy 2-3 line thumbnail headline while preserving short/single-clause titles."""
    cleaned = re.sub(r"\s+", " ", title).strip()
    if len(cleaned) <= 42:
        return cleaned
    primary = re.split(r":\s+|\s+[–—|]\s+|\?\s+|!\s+", cleaned, maxsplit=1)[0].strip()
    if primary and primary != cleaned:
        trimmed = _THUMBNAIL_TRAILING_FILLER_RE.sub("", primary).strip(" -–—:;,")
        if len(trimmed) >= 12:
            return trimmed
        return primary
    trimmed = _THUMBNAIL_TRAILING_FILLER_RE.sub("", cleaned).strip(" -–—:;,")
    if len(trimmed) >= 12 and trimmed != cleaned:
        return trimmed
    kw = re.sub(r"\s+", " ", main_keyword).strip()
    if kw and 10 <= len(kw) <= 45 and len(kw) + 12 < len(cleaned):
        return kw[0].upper() + kw[1:]
    return cleaned


def _pick_body_headings(headings: list[tuple[int, str]], illustration_count: int) -> list[str]:
    """Select body H2/H3 headings suitable for illustrations, avoiding trailing FAQ/conclusion/refs."""
    skip_words = (
        "faq",
        "cau hoi thuong gap",
        "ket luan",
        "tai lieu tham khao",
        "tong ket",
        "luu y cuoi",
    )
    eligible = [
        text
        for level, text in headings
        if level in (2, 3) and not any(word in strip_vietnamese_accents(text).lower() for word in skip_words)
    ]
    # Prefer H2 first for clear section coverage, fall back to H3 if few H2s
    h2_only = [
        text
        for level, text in headings
        if level == 2 and not any(word in strip_vietnamese_accents(text).lower() for word in skip_words)
    ]
    pool = list(dict.fromkeys(h2_only if len(h2_only) >= illustration_count else eligible))
    # Avoid putting an illustration under the very last heading of the article when alternatives exist
    if len(pool) > illustration_count:
        pool = pool[:-1]
    return pool


def plan_media_assets_for_markdown(
    *, slug: str, main_keyword: str, article_markdown: str,
    image_style_lock: str = "", image_negative_prompt: str = "",
    illustration_count: int = 2,
) -> list[MediaAsset]:
    """Plan at least 3 images: 1 HERO (1200x628) + >=2 body illustrations (1 table/infographic + 1 realistic context/product/facility photo)."""
    effective_count = max(2, int(illustration_count))
    if effective_count > 3:
        effective_count = 3
    headings = _extract_headings(_strip_existing_media_blocks(article_markdown))
    hero_heading = next((text for level, text in headings if level == 1), main_keyword or slug)
    body_pool = _pick_body_headings(headings, effective_count)

    # First illustration: table/infographic (prefer headings mentioning comparison/steps/types/table/schedule/specs)
    info_hints = ("bang", "so sanh", "quy trinh", "buoc", "phan loai", "thong so", "tieu chi", "dau hieu", "chi phi", "lich", "thoi gian", "chi so")
    info_idx = next(
        (
            i
            for i, h in enumerate(body_pool)
            if any(hint in strip_vietnamese_accents(h).lower() for hint in info_hints)
        ),
        0,
    )
    chosen: list[tuple[str, str]] = [("HERO", hero_heading)]
    used_headings: set[str] = set()
    if body_pool:
        h_info = body_pool[info_idx]
        chosen.append(("DIAGRAM", h_info))
        used_headings.add(h_info)
    else:
        chosen.append(("DIAGRAM", hero_heading))

    remaining = [h for h in body_pool if h not in used_headings]
    for idx in range(effective_count - 1):
        if remaining:
            position = min(len(remaining) - 1, idx * len(remaining) // max(1, effective_count - 1))
            heading = remaining[position]
            used_headings.add(heading)
            remaining = [h for h in remaining if h not in used_headings]
        else:
            heading = body_pool[-1] if body_pool else hero_heading
        chosen.append(("ILLUSTRATION", heading))

    # Existing English style settings must not leak back into generated Vietnamese prompts.
    _vn_diacritics = r"[àáạảãâầấậẩẫăằắặẳẵđèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹ]"
    style = image_style_lock.strip() if re.search(_vn_diacritics, image_style_lock.lower()) else ""
    negative = image_negative_prompt.strip() if re.search(_vn_diacritics, image_negative_prompt.lower()) else ""
    assets = []
    for idx, (kind, heading) in enumerate(chosen, start=1):
        title = thumbnail_headline(hero_heading, main_keyword) if kind == "HERO" else ""
        if kind == "HERO":
            prompt = build_featured_image_prompt(hero_heading)
            suffix = "anh-dai-dien"
        elif kind == "DIAGRAM":
            prompt = (
                f"Tạo ảnh kiểu bảng thông tin hoặc infographic phong cách hiện đại, sáng sạch, dễ đọc "
                f"để minh họa trọn vẹn nội dung của mục: “{heading}” (thuộc bài viết về {main_keyword or hero_heading}). "
                "Sắp xếp thông tin theo bố cục rõ ràng (dạng bảng hoặc sơ đồ phân nhánh/các bước), "
                "tông màu hài hòa đồng bộ nhận diện thương hiệu, tương phản tốt. "
                "Chữ tiếng Việt rõ nét, đúng dấu, ngắn gọn đúng ý đoạn văn; KHÔNG thêm logo giả, dấu chìm hoặc số liệu tự bịa."
            )
            suffix = f"infographic-{idx - 1}"
        else:
            prompt = (
                f"Tạo ảnh minh họa thực tế thể hiện sản phẩm, dịch vụ, cơ sở vật chất, đội ngũ hoặc bối cảnh sử dụng "
                f"phù hợp với mục: “{heading}” (bài viết: {main_keyword or hero_heading}). "
                "Nếu có ảnh thô tham chiếu đính kèm từ kho, xem kỹ trước khi tạo để giữ chính xác đặc điểm sản phẩm, "
                "thương hiệu và không gian trong ảnh nguồn; nếu chủ đề đời sống/ăn uống/tại nhà không kèm ảnh nguồn thì minh họa tự nhiên đúng nội dung mục bài viết. "
                "Ánh sáng tươi sáng, màu sắc hài hòa, nếu có người thì ngoại hình tự nhiên phù hợp bối cảnh Việt Nam, tay và tư thế hợp lý. "
                "Không thêm tiêu đề, logo giả, chữ quảng cáo hay dấu chìm."
            )
            suffix = f"minh-hoa-{idx - 1}"

        if style and kind != "HERO":
            prompt += f"\nPhong cách dự án: {style}"
        if negative and kind != "HERO":
            prompt += f"\nYếu tố cần tránh: {negative}"
        assets.append(MediaAsset(
            asset_id=f"asset_{idx:02d}",
            placement_heading=heading,
            image_type=kind,
            prompt_or_instruction=prompt,
            thumbnail_text=title,
            seo_filename=f"{slugify(slug, max_length=48)}-{suffix}.webp",
            alt_text=f"Infographic: {heading}" if kind == "DIAGRAM" else f"Minh họa: {heading}",
        ))
    return assets


def run_stage11_media_assets(
    runtime: ContentRuntime,
    brief: ContentBrief,
    article_markdown: str | None = None,
    *,
    image_mode: Literal["placeholder", "generate"] | None = None,
    reuse_existing: bool = False,
) -> tuple[MediaManifest, str]:
    """Plan a thumbnail plus one to three body images from the configured source library."""
    article_dir = runtime.article_dir(brief.slug)
    article_path = article_dir / ARTIFACT_OPTIMIZED_ARTICLE
    if article_markdown is None:
        if not article_path.exists():
            raise FileNotFoundError(f"Stage 10 output not found: {article_path}")
        article_markdown = article_path.read_text(encoding="utf-8")

    if reuse_existing and (article_dir / ARTIFACT_MEDIA_MANIFEST).is_file():
        manifest = read_json_artifact(MediaManifest, article_dir / ARTIFACT_MEDIA_MANIFEST)
        if manifest.project_id != runtime.project.id or manifest.slug != brief.slug:
            raise ValueError("Media manifest project/article mismatch.")
        if any(asset.local_path for asset in manifest.assets):
            for asset in manifest.assets:
                if asset.local_path:
                    asset_path = Path(asset.local_path)
                    if not asset_path.is_absolute():
                        asset_path = article_dir / asset_path
                    if not asset_path.resolve().is_relative_to(article_dir.resolve()) or not asset_path.is_file():
                        raise ValueError("Saved media is missing or outside this article; manual repair required.")
            revised = _inject_media_into_markdown(article_markdown, manifest.assets)
            atomic_write_text(revised, article_path)
            runtime.project_service.record_audit_log(
                project_id=runtime.project.id, job_id=runtime.job_id, actor="content_stage11",
                action="content.stage11_media_reused", target_type="article", target_id=brief.slug,
                details={"assets_reused": len(manifest.assets)},
            )
            return manifest, revised

    source_ctx = runtime.load_source_context()
    brand_voice = runtime.load_brand_voice(source_ctx)
    effective_mode: Literal["placeholder", "generate"] = (
        image_mode
        or runtime.settings.image_mode
        or runtime.ai_router.config.image_generation.mode
    )

    assets = plan_media_assets_for_markdown(
        slug=brief.slug,
        main_keyword=brief.main_keyword,
        article_markdown=article_markdown,
        image_style_lock=brand_voice.image_style_lock or "",
        image_negative_prompt=brand_voice.image_negative_prompt or "",
        illustration_count=load_library(runtime.workspace_dir).illustration_count,
    )


    # Generate `.webp` assets via Gemini/OpenAI + Pillow if image_mode == "generate"
    # (keep REAL_PHOTO_PLACEHOLDER as human photo note for E-E-A-T)
    generated_files: list[str] = []
    generation_errors: list[dict[str, str]] = []
    if effective_mode == "generate":
        img_client = build_image_client(
            ai_router=runtime.ai_router,
            settings=runtime.settings,
            provider_override=runtime.settings.image_provider,
        )
        out_assets_dir = runtime.assets_dir(brief.slug)
        for asset in assets:
            if asset.image_type == "REAL_PHOTO_PLACEHOLDER":
                continue
            try:
                is_cli_img = (
                    img_client.provider == "gemini_imagen"
                    and (
                        img_client.gemini_model == "antigravity-nano-banana"
                        or img_client.gemini_auth_mode == "antigravity"
                    )
                )
                est_img_usd = estimate_image_usd(
                    img_client.gemini_model
                    if img_client.provider == "gemini_imagen"
                    else img_client.openai_model,
                    is_cli_subscription=is_cli_img,
                )
                with runtime.ai_router.reserve_job_tokens(runtime.project.id, runtime.job_id, 0), runtime.ai_router.reserve_project_budget(
                    runtime.project.id,
                    est_img_usd + 0.02,
                    task_name="stage11_image_generation",
                    job_id=runtime.job_id,
                ):
                    selection_before = img_client.selection_cost_usd
                    reference_paths, logo_path = prepare_asset_inputs(
                        runtime.workspace_dir, asset, selector=img_client.select_reference_ids,
                        article_context=article_image_context(article_markdown, asset.placement_heading, brief.main_keyword),
                        exclude_ids={fid for other in assets if other.asset_id != asset.asset_id for fid in other.reference_image_ids},
                    )
                    saved_path, prov_used, model_used = img_client.generate_asset_with_meta(
                        asset, out_assets_dir, reference_paths=reference_paths, logo_path=logo_path,
                    )
                actual_usd = estimate_image_usd(
                    model_used,
                    is_cli_subscription=(model_used == "antigravity-nano-banana"),
                ) + img_client.selection_cost_usd - selection_before
                runtime.project_service.record_cost_log(
                    project_id=runtime.project.id,
                    task_name="stage11_image_generation",
                    usage=AIUsageRecord(
                        provider="gemini" if prov_used == "gemini_imagen" else "codex",
                        model=model_used,
                        tokens_in=0,
                        tokens_out=0,
                        estimated_usd=actual_usd,
                    ),
                    job_id=runtime.ai_router.billing_job_id(runtime.project.id, runtime.job_id),
                )
                asset.local_path = f"{ASSETS_SUBDIR}/{saved_path.name}"
                asset.file_sha256 = hashlib.sha256(saved_path.read_bytes()).hexdigest()
                generated_files.append(asset.local_path)
            except (BudgetExceededError, TokenBudgetExceededError):
                raise
            except Exception as exc:
                logger.warning(
                    "Stage 11 image generation failed for %s (%s): %s",
                    asset.asset_id,
                    asset.seo_filename,
                    exc,
                )
                generation_errors.append(
                    {
                        "asset_id": asset.asset_id,
                        "seo_filename": asset.seo_filename,
                        "error": str(exc),
                    }
                )

    updated_markdown = _inject_media_into_markdown(article_markdown, assets)
    atomic_write_text(updated_markdown, article_path)

    manifest = MediaManifest(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        node_id=brief.node_id,
        slug=brief.slug,
        image_mode=effective_mode,
        assets=assets,
    )
    manifest_path = article_dir / ARTIFACT_MEDIA_MANIFEST
    write_json_artifact(manifest, manifest_path)

    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="content_stage11",
        action="content.stage11_media_planned",
        target_type="article",
        target_id=brief.slug,
        details={
            "image_mode": effective_mode,
            "assets_count": len(assets),
            "generated_webp_count": len(generated_files),
            "generation_errors": generation_errors,
        },
    )
    return manifest, updated_markdown
