"""Article export utilities: DOCX, PDF, single image conversion & ZIP archive across all workflow stages."""

from __future__ import annotations

import base64
import html as html_lib
import io
import platform
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import quote, unquote

from bs4 import BeautifulSoup, NavigableString, Tag
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Inches, Pt, RGBColor
from PIL import Image

from src.models.article import FinalArticlePayload, MediaAsset
from src.models.orchestrator import OrchestratorJobRecord
from src.stages.content_common import (
    ARTIFACT_DRAFT_RAW,
    ARTIFACT_HTML_EXPORT,
    ARTIFACT_OPTIMIZED_ARTICLE,
    ASSETS_SUBDIR,
)
from src.stages.stage13_pre_qa_publish import convert_markdown_to_html
from src.utils.html_sanitizer import is_safe_url, sanitize_article_html
from src.utils.text_norm import slugify

ExportFormat = Literal["pdf", "docx"]
ImageDownloadFormat = Literal["original", "png", "jpg"]

_SUPPORTED_IMAGE_EXTS: frozenset[str] = frozenset({".webp", ".png", ".jpg", ".jpeg", ".gif"})
_MEDIA_REL_SRC_RE = re.compile(r"^(?:\./)?assets/(.+)$", re.IGNORECASE)
_FIRST_H1_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)


@dataclass
class ArticleExportBundle:
    """Normalized article content & assets resolved at any stage of the writing pipeline."""

    job_id: str
    slug: str
    title: str
    meta_description: str
    focus_keyword: str
    target_url: str
    stage_label: str
    word_count: int
    clean_html: str
    article_dir: Path
    media_assets: list[MediaAsset] = field(default_factory=list)
    ready_image_files: list[tuple[str, Path]] = field(default_factory=list)
    internal_links_applied: bool = False


def build_content_disposition(filename: str) -> str:
    """Build RFC 5987 Content-Disposition attachment header safe for ASCII and UTF-8 filenames."""
    clean = filename.replace("\r", "").replace("\n", "").replace('"', "").strip() or "download"
    stem = Path(clean).stem
    suffix = Path(clean).suffix
    ascii_stem = slugify(stem, max_length=96) or "article"
    ascii_name = f"{ascii_stem}{suffix}"
    encoded_utf8 = quote(clean, safe="")
    return f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{encoded_utf8}'


def _collect_ready_image_files(
    article_dir: Path,
    media_assets: list[MediaAsset],
) -> list[tuple[str, Path]]:
    """Collect all existing local image files for an article without path traversal."""
    assets_dir = (article_dir / ASSETS_SUBDIR).resolve()
    if not assets_dir.is_dir():
        return []

    seen_paths: set[Path] = set()
    ordered: list[tuple[str, Path]] = []

    for asset in media_assets:
        candidates: list[Path] = []
        if asset.local_path:
            candidates.append((article_dir / asset.local_path).resolve())
        if asset.seo_filename:
            candidates.append((assets_dir / Path(asset.seo_filename).name).resolve())
        for candidate in candidates:
            try:
                candidate.relative_to(assets_dir)
            except ValueError:
                continue
            if candidate.is_file() and candidate not in seen_paths:
                seen_paths.add(candidate)
                export_name = Path(asset.seo_filename or candidate.name).name
                if Path(export_name).suffix.lower() != candidate.suffix.lower():
                    export_name = candidate.name
                ordered.append((export_name, candidate))
                break

    for file_path in sorted(assets_dir.iterdir()):
        resolved = file_path.resolve()
        if (
            resolved.is_file()
            and resolved.suffix.lower() in _SUPPORTED_IMAGE_EXTS
            and resolved not in seen_paths
        ):
            seen_paths.add(resolved)
            ordered.append((resolved.name, resolved))

    return ordered


def _resolve_stage_label(
    job: OrchestratorJobRecord,
    *,
    internal_links_applied: bool,
    ready_image_count: int,
    has_payload: bool,
) -> str:
    status_val = job.status.value
    if status_val == "DEPLOYED_MONITORING":
        return "Đã xuất bản"
    if status_val == "CMS_DRAFT_PUSHED":
        return "Đã đẩy nháp WordPress"
    if status_val == "MEDIA_APPROVED":
        return f"Hoàn thiện (Đã duyệt nội dung, link & {ready_image_count} ảnh)"
    if ready_image_count > 0 and internal_links_applied:
        return f"Đã chèn link & có {ready_image_count} ảnh"
    if ready_image_count > 0:
        return f"Đã có {ready_image_count} ảnh (Chưa chèn link)"
    if internal_links_applied:
        return "Đã chèn liên kết nội bộ (Chưa có ảnh)"
    if has_payload:
        return "Bản thảo sau viết (Chưa chèn link & ảnh)"
    return "Bản nháp thô"


def resolve_article_export_bundle(
    article_dir: Path,
    job: OrchestratorJobRecord,
    payload: FinalArticlePayload | None,
    *,
    project_domain: str = "",
) -> ArticleExportBundle | None:
    """Resolve exportable article HTML & metadata from any stage (raw draft, pre-link, linked, with images)."""
    effective_domain = (
        project_domain
        or (payload.target_url if payload and payload.target_url else "")
        or job.target_url
        or ""
    )

    raw_html = ""
    fallback_title = ""

    if payload is not None:
        if payload.html_content and payload.html_content.strip():
            raw_html = payload.html_content
        elif payload.markdown_content and payload.markdown_content.strip():
            raw_html = convert_markdown_to_html(
                payload.markdown_content,
                project_domain=effective_domain,
            )

    if not raw_html:
        html_path = article_dir / ARTIFACT_HTML_EXPORT
        if html_path.is_file():
            raw_html = html_path.read_text(encoding="utf-8", errors="ignore").strip()

    if not raw_html:
        for md_name in (ARTIFACT_OPTIMIZED_ARTICLE, ARTIFACT_DRAFT_RAW):
            md_path = article_dir / md_name
            if md_path.is_file():
                md_text = md_path.read_text(encoding="utf-8", errors="ignore").strip()
                if md_text:
                    m_h1 = _FIRST_H1_RE.search(md_text)
                    if m_h1:
                        fallback_title = m_h1.group(1).strip()
                    raw_html = convert_markdown_to_html(md_text, project_domain=effective_domain)
                    break

    if not raw_html:
        return None

    clean_html = sanitize_article_html(
        raw_html,
        strip_media_placeholders=True,
        project_domain=effective_domain,
    )
    clean_html = _strip_missing_local_images_from_html(clean_html, article_dir)
    if not clean_html.strip():
        return None

    soup = BeautifulSoup(clean_html, "html.parser")
    h1_el = soup.find("h1")
    h1_text = h1_el.get_text(" ", strip=True) if h1_el else ""
    plain_words = [w for w in soup.get_text(" ", strip=True).split() if w.strip()]

    title = (
        (payload.metadata.seo_title.strip() if payload and payload.metadata.seo_title else "")
        or h1_text
        or fallback_title
        or str(job.metadata.get("main_keyword") or "")
        or job.slug
    )
    meta_desc = (
        payload.metadata.meta_description.strip()
        if payload and payload.metadata.meta_description
        else ""
    )
    focus_kw = (
        (payload.metadata.focus_keyword.strip() if payload and payload.metadata.focus_keyword else "")
        or str(job.metadata.get("main_keyword") or "")
    )
    target_url = (
        (payload.target_url.strip() if payload and payload.target_url else "")
        or (job.target_url or "")
    )
    media_assets = list(payload.media_assets) if payload else []
    ready_images = _collect_ready_image_files(article_dir, media_assets)
    internal_links_applied = bool((job.metadata or {}).get("internal_links_applied"))

    stage_label = _resolve_stage_label(
        job,
        internal_links_applied=internal_links_applied,
        ready_image_count=len(ready_images),
        has_payload=payload is not None,
    )

    return ArticleExportBundle(
        job_id=job.job_id,
        slug=payload.slug if payload and payload.slug else job.slug,
        title=title,
        meta_description=meta_desc,
        focus_keyword=focus_kw,
        target_url=target_url,
        stage_label=stage_label,
        word_count=len(plain_words),
        clean_html=clean_html,
        article_dir=article_dir,
        media_assets=media_assets,
        ready_image_files=ready_images,
        internal_links_applied=internal_links_applied,
    )


def convert_image_for_export(
    image_path: Path,
    fmt: ImageDownloadFormat = "original",
) -> tuple[bytes, str, str]:
    """Return `(bytes, media_type, output_filename)` for original or converted PNG/JPG download."""
    if fmt == "original":
        raw = image_path.read_bytes()
        ext = image_path.suffix.lower()
        mime = {
            ".webp": "image/webp",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
        }.get(ext, "application/octet-stream")
        return raw, mime, image_path.name

    with Image.open(image_path) as img:
        buf = io.BytesIO()
        if fmt == "png":
            converted = img.convert("RGBA") if img.mode in ("RGBA", "LA", "P") else img.convert("RGB")
            converted.save(buf, format="PNG", optimize=True)
            return buf.getvalue(), "image/png", f"{image_path.stem}.png"

        # jpg
        if img.mode in ("RGBA", "LA", "P"):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            rgb = bg
        else:
            rgb = img.convert("RGB")
        rgb.save(buf, format="JPEG", quality=92, optimize=True)
        return buf.getvalue(), "image/jpeg", f"{image_path.stem}.jpg"


def _is_local_media_src(src: str) -> bool:
    raw = unquote((src or "").strip()).split("?", 1)[0].split("#", 1)[0]
    if not raw:
        return False
    return bool(_MEDIA_REL_SRC_RE.match(raw) or "/media/file/" in raw)


def _remove_orphan_img_node(img: Tag) -> None:
    parent = img.parent
    if isinstance(parent, Tag) and parent.name == "figure" and len(parent.find_all("img")) == 1:
        parent.decompose()
        return
    if isinstance(parent, Tag) and parent.name == "p" and len(parent.find_all("img")) == 1:
        img.decompose()
        non_caption_children = [
            c
            for c in parent.contents
            if (getattr(c, "name", None) not in ("em", "i", "br") and str(c).strip())
        ]
        if not non_caption_children:
            parent.decompose()
        return
    img.decompose()


def _strip_missing_local_images_from_html(clean_html: str, article_dir: Path) -> str:
    """Remove any `<img>` referencing a skipped/missing local `assets/...` file along with its orphan wrapper."""
    if not clean_html or "<img" not in clean_html.lower():
        return clean_html
    soup = BeautifulSoup(clean_html, "html.parser")
    removed = False
    for img in list(soup.find_all("img")):
        src = str(img.get("src") or "").strip()
        if _is_local_media_src(src) and _resolve_local_img_path(src, article_dir) is None:
            _remove_orphan_img_node(img)
            removed = True
    return str(soup) if removed else clean_html


def _resolve_local_img_path(src: str, article_dir: Path) -> Path | None:
    """Safely resolve a relative `assets/...` or media API URL to a local file in `article_dir/assets`."""
    raw = unquote((src or "").strip()).split("?", 1)[0].split("#", 1)[0]
    if not raw:
        return None
    assets_dir = (article_dir / ASSETS_SUBDIR).resolve()
    if not assets_dir.is_dir():
        return None

    match = _MEDIA_REL_SRC_RE.match(raw)
    if match:
        rel_name = Path(match.group(1)).name
    elif "/media/file/" in raw:
        rel_name = Path(raw.rsplit("/media/file/", 1)[-1]).name
    else:
        return None

    if not rel_name or ".." in rel_name:
        return None
    candidate = (assets_dir / rel_name).resolve()
    try:
        candidate.relative_to(assets_dir)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _image_to_embed_bytes(image_path: Path) -> tuple[bytes, str, int, int]:
    """Convert any local image (especially `.webp`) to PNG/JPEG bytes safe for both Word DOCX and PDF."""
    with Image.open(image_path) as img:
        width, height = img.size
        has_alpha = img.mode in ("RGBA", "LA") or (
            img.mode == "P" and "transparency" in img.info
        )
        buf = io.BytesIO()
        if has_alpha:
            img.convert("RGBA").save(buf, format="PNG", optimize=True)
            return buf.getvalue(), "image/png", width, height
        img.convert("RGB").save(buf, format="JPEG", quality=90, optimize=True)
        return buf.getvalue(), "image/jpeg", width, height


def build_article_images_zip(
    bundle: ArticleExportBundle,
    *,
    fmt: ImageDownloadFormat = "original",
) -> tuple[bytes, int]:
    """Package all ready local images for an article into an in-memory ZIP archive."""
    if not bundle.ready_image_files:
        return b"", 0

    buf = io.BytesIO()
    used_names: set[str] = set()
    added = 0

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for preferred_name, img_path in bundle.ready_image_files:
            if not img_path.is_file():
                continue
            data, _mime, out_name = convert_image_for_export(img_path, fmt=fmt)
            if fmt == "original":
                arc_name = preferred_name
            else:
                arc_name = f"{Path(preferred_name).stem}{Path(out_name).suffix}"

            base_stem = Path(arc_name).stem
            ext = Path(arc_name).suffix
            final_name = arc_name
            idx = 2
            while final_name.lower() in used_names:
                final_name = f"{base_stem}-{idx}{ext}"
                idx += 1
            used_names.add(final_name.lower())

            zf.writestr(final_name, data)
            added += 1

    return buf.getvalue(), added


# ---------------------------------------------------------------------------
# DOCX Export (python-docx with OOXML Hyperlinks, Tables, Lists & Images)
# ---------------------------------------------------------------------------

def _set_cell_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tc_pr.append(shd)


def _set_cell_margins(cell, *, top: int = 80, bottom: int = 80, left: int = 120, right: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _set_table_borders(table, color_hex: str = "CBD5E1", size: str = "4") -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), size)
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color_hex)
        borders.append(el)
    tbl_pr.append(borders)


def _set_paragraph_left_border(paragraph, color_hex: str = "94A3B8", size: str = "18") -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), size)
    left.set(qn("w:space"), "8")
    left.set(qn("w:color"), color_hex)
    p_bdr.append(left)
    p_pr.append(p_bdr)


def _set_paragraph_bottom_border(paragraph, color_hex: str = "E2E8F0", size: str = "6") -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), size)
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), color_hex)
    p_bdr.append(bottom)
    p_pr.append(p_bdr)


def _add_hyperlink_run(
    paragraph,
    text: str,
    url: str,
    *,
    bold: bool = False,
    italic: bool = False,
    font_size_pt: float = 11.0,
) -> None:
    """Append a genuine clickable OOXML `<w:hyperlink>` to a python-docx paragraph."""
    if not text:
        return
    part = paragraph.part
    r_id = part.relate_to(url, RT.HYPERLINK, is_external=True)

    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)

    new_run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")

    r_fonts = OxmlElement("w:rFonts")
    r_fonts.set(qn("w:ascii"), "Arial")
    r_fonts.set(qn("w:hAnsi"), "Arial")
    r_fonts.set(qn("w:cs"), "Arial")
    r_pr.append(r_fonts)

    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(int(font_size_pt * 2)))
    r_pr.append(sz)
    sz_cs = OxmlElement("w:szCs")
    sz_cs.set(qn("w:val"), str(int(font_size_pt * 2)))
    r_pr.append(sz_cs)

    color = OxmlElement("w:color")
    color.set(qn("w:val"), "1D4ED8")
    r_pr.append(color)

    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    r_pr.append(underline)

    if bold:
        r_pr.append(OxmlElement("w:b"))
    if italic:
        r_pr.append(OxmlElement("w:i"))

    new_run.append(r_pr)

    t_el = OxmlElement("w:t")
    t_el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t_el.text = text
    new_run.append(t_el)

    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)


def _append_inline_nodes_to_docx(
    paragraph,
    node,
    *,
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
    strike: bool = False,
    code: bool = False,
    font_size_pt: float = 11.0,
    color_rgb: RGBColor | None = None,
) -> None:
    for child in node.children:
        if isinstance(child, NavigableString):
            raw = str(child)
            # Collapse internal HTML source newlines into spaces while preserving intentional spacing
            text = re.sub(r"[\r\n\t]+", " ", raw)
            if not text:
                continue
            run = paragraph.add_run(text)
            run.bold = bold or None
            run.italic = italic or None
            run.underline = underline or None
            run.font.strike = strike or None
            run.font.name = "Consolas" if code else "Arial"
            run.font.size = Pt(font_size_pt - 1 if code else font_size_pt)
            if color_rgb is not None:
                run.font.color.rgb = color_rgb
            elif code:
                run.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)
            continue

        if not isinstance(child, Tag):
            continue

        name = child.name.lower()
        if name == "br":
            paragraph.add_run().add_break()
        elif name in ("strong", "b"):
            _append_inline_nodes_to_docx(
                paragraph, child, bold=True, italic=italic, underline=underline,
                strike=strike, code=code, font_size_pt=font_size_pt, color_rgb=color_rgb,
            )
        elif name in ("em", "i"):
            _append_inline_nodes_to_docx(
                paragraph, child, bold=bold, italic=True, underline=underline,
                strike=strike, code=code, font_size_pt=font_size_pt, color_rgb=color_rgb,
            )
        elif name == "u":
            _append_inline_nodes_to_docx(
                paragraph, child, bold=bold, italic=italic, underline=True,
                strike=strike, code=code, font_size_pt=font_size_pt, color_rgb=color_rgb,
            )
        elif name == "s":
            _append_inline_nodes_to_docx(
                paragraph, child, bold=bold, italic=italic, underline=underline,
                strike=True, code=code, font_size_pt=font_size_pt, color_rgb=color_rgb,
            )
        elif name == "code":
            _append_inline_nodes_to_docx(
                paragraph, child, bold=bold, italic=italic, underline=underline,
                strike=strike, code=True, font_size_pt=font_size_pt, color_rgb=color_rgb,
            )
        elif name == "a":
            href = str(child.get("href") or "").strip()
            anchor_text = child.get_text(" ", strip=False)
            if href and is_safe_url(href, allow_mailto_tel=True) and anchor_text.strip():
                _add_hyperlink_run(
                    paragraph,
                    anchor_text,
                    href,
                    bold=bold,
                    italic=italic,
                    font_size_pt=font_size_pt,
                )
            else:
                _append_inline_nodes_to_docx(
                    paragraph, child, bold=bold, italic=italic, underline=underline,
                    strike=strike, code=code, font_size_pt=font_size_pt, color_rgb=color_rgb,
                )
        elif name == "img":
            # Inline img inside paragraph handled at block level when possible; skip here if handled separately
            continue
        else:
            _append_inline_nodes_to_docx(
                paragraph, child, bold=bold, italic=italic, underline=underline,
                strike=strike, code=code, font_size_pt=font_size_pt, color_rgb=color_rgb,
            )


def _add_docx_image(
    doc: Document,
    img_tag: Tag,
    bundle: ArticleExportBundle,
    *,
    caption_override: str = "",
) -> None:
    src = str(img_tag.get("src") or "").strip()
    alt = str(img_tag.get("alt") or "").strip()
    caption = caption_override.strip() or alt
    local_path = _resolve_local_img_path(src, bundle.article_dir)

    if local_path is None:
        if _is_local_media_src(src):
            return
        if caption:
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(8)
            r = p.add_run(f"[Hình ảnh: {caption}]")
            r.italic = True
            r.font.name = "Arial"
            r.font.size = Pt(9.5)
            r.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
        return

    try:
        img_bytes, _mime, width_px, height_px = _image_to_embed_bytes(local_path)
    except Exception:
        return

    max_width_in = 6.2
    max_height_in = 4.6
    # Estimate natural width in inches at 96 DPI, capped to page bounds
    natural_w_in = max(1.0, width_px / 96.0)
    natural_h_in = max(0.5, height_px / 96.0)
    scale = min(max_width_in / natural_w_in, max_height_in / natural_h_in, 1.0)
    # If image is reasonably wide, scale up nicely to fit ~6.0 in for crisp presentation
    if width_px >= 600:
        scale = min(max_width_in / natural_w_in, max_height_in / natural_h_in)
    target_w_in = max(1.5, min(max_width_in, natural_w_in * scale))

    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(8)
    p_img.paragraph_format.space_after = Pt(3 if caption else 10)
    p_img.paragraph_format.keep_with_next = bool(caption)
    p_img.add_run().add_picture(io.BytesIO(img_bytes), width=Inches(target_w_in))

    if caption:
        p_cap = doc.add_paragraph()
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_before = Pt(0)
        p_cap.paragraph_format.space_after = Pt(10)
        r_cap = p_cap.add_run(caption)
        r_cap.italic = True
        r_cap.font.name = "Arial"
        r_cap.font.size = Pt(9.5)
        r_cap.font.color.rgb = RGBColor(0x47, 0x55, 0x69)


def _add_docx_table(doc: Document, table_tag: Tag) -> None:
    rows_tags = table_tag.find_all("tr")
    if not rows_tags:
        return

    grid_rows: list[list[tuple[Tag, bool]]] = []
    max_cols = 0
    for tr in rows_tags:
        cells = tr.find_all(["th", "td"], recursive=False)
        if not cells:
            continue
        row_items = [(cell, cell.name.lower() == "th") for cell in cells]
        grid_rows.append(row_items)
        max_cols = max(max_cols, len(row_items))

    if not grid_rows or max_cols == 0:
        return

    table = doc.add_table(rows=len(grid_rows), cols=max_cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    _set_table_borders(table, color_hex="CBD5E1", size="4")

    for r_idx, row_items in enumerate(grid_rows):
        row = table.rows[r_idx]
        for c_idx in range(max_cols):
            cell = row.cells[c_idx]
            _set_cell_margins(cell, top=80, bottom=80, left=110, right=110)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.25
            if c_idx >= len(row_items):
                continue
            cell_tag, is_header = row_items[c_idx]
            if is_header:
                _set_cell_shading(cell, "F1F5F9")
            elif r_idx % 2 == 1:
                _set_cell_shading(cell, "F8FAFC")
            _append_inline_nodes_to_docx(
                p,
                cell_tag,
                bold=is_header,
                font_size_pt=10.0,
                color_rgb=RGBColor(0x0F, 0x17, 0x2A) if is_header else RGBColor(0x1E, 0x29, 0x3B),
            )

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(6)


def _add_docx_list(doc: Document, list_tag: Tag, *, ordered: bool, level: int = 0) -> None:
    style_name = "List Number" if ordered else "List Bullet"
    for li in list_tag.find_all("li", recursive=False):
        nested_lists: list[Tag] = []
        inline_container = BeautifulSoup("<span></span>", "html.parser").span
        assert inline_container is not None
        for child in list(li.children):
            if isinstance(child, Tag) and child.name.lower() in ("ul", "ol"):
                nested_lists.append(child)
            else:
                inline_container.append(child if isinstance(child, NavigableString) else BeautifulSoup(str(child), "html.parser"))

        if inline_container.get_text(strip=True):
            p = doc.add_paragraph(style=style_name)
            p.paragraph_format.left_indent = Inches(0.32 * (level + 1))
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.line_spacing = 1.35
            _append_inline_nodes_to_docx(
                p,
                inline_container,
                font_size_pt=10.8,
                color_rgb=RGBColor(0x1E, 0x29, 0x3B),
            )

        for nested in nested_lists:
            _add_docx_list(doc, nested, ordered=(nested.name.lower() == "ol"), level=level + 1)


def _render_docx_blocks(doc: Document, container: Tag | BeautifulSoup, bundle: ArticleExportBundle) -> None:
    heading_styles: dict[str, tuple[int, float, float, float, RGBColor]] = {
        "h1": (1, 20.0, 6.0, 10.0, RGBColor(0x0F, 0x17, 0x2A)),
        "h2": (2, 15.0, 14.0, 6.0, RGBColor(0x0F, 0x17, 0x2A)),
        "h3": (3, 12.5, 10.0, 4.0, RGBColor(0x1E, 0x29, 0x3B)),
        "h4": (4, 11.5, 8.0, 3.0, RGBColor(0x33, 0x41, 0x55)),
        "h5": (4, 11.0, 6.0, 3.0, RGBColor(0x33, 0x41, 0x55)),
        "h6": (4, 10.5, 6.0, 3.0, RGBColor(0x47, 0x55, 0x69)),
    }

    for child in container.children:
        if isinstance(child, NavigableString):
            text = str(child).strip()
            if text:
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(6)
                p.paragraph_format.line_spacing = 1.4
                r = p.add_run(text)
                r.font.name = "Arial"
                r.font.size = Pt(11)
            continue

        if not isinstance(child, Tag):
            continue

        name = child.name.lower()
        if name in heading_styles:
            lvl, size_pt, sp_before, sp_after, rgb = heading_styles[name]
            p = doc.add_paragraph(style=f"Heading {lvl}")
            p.paragraph_format.space_before = Pt(sp_before)
            p.paragraph_format.space_after = Pt(sp_after)
            p.paragraph_format.keep_with_next = True
            _append_inline_nodes_to_docx(
                p,
                child,
                bold=True,
                font_size_pt=size_pt,
                color_rgb=rgb,
            )
        elif name == "p":
            imgs = child.find_all("img")
            if imgs:
                # Extract any caption/text alongside the image cleanly
                text_without_imgs = child.get_text(" ", strip=True)
                for idx_img, img_tag in enumerate(imgs):
                    _add_docx_image(
                        doc,
                        img_tag,
                        bundle,
                        caption_override=text_without_imgs if (idx_img == 0 and len(imgs) == 1) else "",
                    )
                if text_without_imgs and len(imgs) > 1:
                    p = doc.add_paragraph()
                    p.paragraph_format.space_after = Pt(6)
                    p.paragraph_format.line_spacing = 1.4
                    _append_inline_nodes_to_docx(p, child, font_size_pt=11.0, color_rgb=RGBColor(0x1E, 0x29, 0x3B))
            else:
                if not child.get_text(strip=True):
                    continue
                p = doc.add_paragraph()
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(7)
                p.paragraph_format.line_spacing = 1.42
                _append_inline_nodes_to_docx(
                    p,
                    child,
                    font_size_pt=11.0,
                    color_rgb=RGBColor(0x1E, 0x29, 0x3B),
                )
        elif name == "figure":
            img_tag = child.find("img")
            figcap = child.find("figcaption")
            cap_text = figcap.get_text(" ", strip=True) if figcap else ""
            if img_tag is not None:
                _add_docx_image(doc, img_tag, bundle, caption_override=cap_text)
        elif name == "img":
            _add_docx_image(doc, child, bundle)
        elif name in ("ul", "ol"):
            _add_docx_list(doc, child, ordered=(name == "ol"))
        elif name == "table":
            _add_docx_table(doc, child)
        elif name == "blockquote":
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.35)
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(8)
            p.paragraph_format.line_spacing = 1.38
            _set_paragraph_left_border(p, color_hex="6366F1", size="18")
            _append_inline_nodes_to_docx(
                p,
                child,
                italic=True,
                font_size_pt=10.5,
                color_rgb=RGBColor(0x33, 0x41, 0x55),
            )
        elif name == "pre":
            code_text = child.get_text("\n")
            if code_text.strip():
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Inches(0.2)
                p.paragraph_format.space_before = Pt(4)
                p.paragraph_format.space_after = Pt(6)
                r = p.add_run(code_text)
                r.font.name = "Consolas"
                r.font.size = Pt(9.5)
                r.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)
        elif name == "hr":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(8)
            _set_paragraph_bottom_border(p, color_hex="CBD5E1", size="6")
        elif name in ("div", "section", "article", "main", "body", "html"):
            _render_docx_blocks(doc, child, bundle)
        else:
            if child.get_text(strip=True):
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(6)
                _append_inline_nodes_to_docx(p, child, font_size_pt=11.0, color_rgb=RGBColor(0x1E, 0x29, 0x3B))


def export_article_to_docx(
    bundle: ArticleExportBundle,
    *,
    include_metadata: bool = True,
) -> bytes:
    """Render an `ArticleExportBundle` into a clean Microsoft Word `.docx` document."""
    doc = Document()

    for section in doc.sections:
        section.top_margin = Inches(0.85)
        section.bottom_margin = Inches(0.85)
        section.left_margin = Inches(0.9)
        section.right_margin = Inches(0.9)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Arial"
    normal_style.font.size = Pt(11)
    normal_style.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    if include_metadata:
        meta_rows: list[tuple[str, str]] = []
        if bundle.title:
            meta_rows.append(("Tiêu đề SEO", bundle.title))
        if bundle.meta_description:
            meta_rows.append(("Meta Description", bundle.meta_description))
        if bundle.focus_keyword:
            meta_rows.append(("Từ khóa chính", bundle.focus_keyword))
        if bundle.target_url:
            meta_rows.append(("URL mục tiêu", bundle.target_url))
        meta_rows.append(("Trạng thái bài viết", f"{bundle.stage_label} · {bundle.word_count:,} từ"))

        if meta_rows:
            tbl = doc.add_table(rows=len(meta_rows), cols=2)
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_borders(tbl, color_hex="E2E8F0", size="4")
            for idx, (label, val) in enumerate(meta_rows):
                row = tbl.rows[idx]
                c0, c1 = row.cells[0], row.cells[1]
                c0.width = Inches(1.65)
                c1.width = Inches(5.05)
                _set_cell_shading(c0, "F8FAFC")
                _set_cell_margins(c0, top=55, bottom=55, left=100, right=100)
                _set_cell_margins(c1, top=55, bottom=55, left=100, right=100)

                p0 = c0.paragraphs[0]
                p0.paragraph_format.space_after = Pt(0)
                r0 = p0.add_run(label)
                r0.bold = True
                r0.font.name = "Arial"
                r0.font.size = Pt(9.5)
                r0.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

                p1 = c1.paragraphs[0]
                p1.paragraph_format.space_after = Pt(0)
                r1 = p1.add_run(val)
                r1.font.name = "Arial"
                r1.font.size = Pt(9.5)
                r1.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

            divider = doc.add_paragraph()
            divider.paragraph_format.space_before = Pt(4)
            divider.paragraph_format.space_after = Pt(10)
            _set_paragraph_bottom_border(divider, color_hex="CBD5E1", size="6")

    soup = BeautifulSoup(bundle.clean_html, "html.parser")
    if soup.find("h1") is None and bundle.title:
        p_h1 = doc.add_paragraph(style="Heading 1")
        p_h1.paragraph_format.space_after = Pt(10)
        r_h1 = p_h1.add_run(bundle.title)
        r_h1.bold = True
        r_h1.font.name = "Arial"
        r_h1.font.size = Pt(20)
        r_h1.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    _render_docx_blocks(doc, soup, bundle)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


# ---------------------------------------------------------------------------
# PDF Export (Self-Contained Print HTML + Playwright Chromium/Edge)
# ---------------------------------------------------------------------------

def _inline_local_images_for_pdf(clean_html: str, article_dir: Path) -> str:
    """Replace local `assets/...` `<img src>` with inline base64 data URIs for offline PDF rendering."""
    soup = BeautifulSoup(clean_html, "html.parser")
    for img in list(soup.find_all("img")):
        src = str(img.get("src") or "").strip()
        alt = str(img.get("alt") or "").strip()
        local_path = _resolve_local_img_path(src, article_dir)
        if local_path is not None:
            try:
                img_bytes, mime, _w, _h = _image_to_embed_bytes(local_path)
                b64 = base64.b64encode(img_bytes).decode("ascii")
                img["src"] = f"data:{mime};base64,{b64}"
                # Wrap standalone `<p><img/></p>` or `<p><img/><em>caption</em></p>` into semantic figure
                parent = img.parent
                if (
                    parent is not None
                    and parent.name == "p"
                    and len(parent.find_all("img")) == 1
                ):
                    caption_text = parent.get_text(" ", strip=True) or alt
                    fig = soup.new_tag("figure", attrs={"class": "export-figure"})
                    img_copy = img.extract()
                    fig.append(img_copy)
                    if caption_text:
                        cap = soup.new_tag("figcaption")
                        cap.string = caption_text
                        fig.append(cap)
                    parent.replace_with(fig)
            except Exception:
                _remove_orphan_img_node(img)
        elif _is_local_media_src(src):
            _remove_orphan_img_node(img)
    return str(soup)


def build_printable_article_html(
    bundle: ArticleExportBundle,
    *,
    include_metadata: bool = True,
) -> str:
    """Build a standalone A4 print-ready HTML document with embedded images and Vietnamese typography."""
    body_html = _inline_local_images_for_pdf(bundle.clean_html, bundle.article_dir)
    if "<h1" not in body_html.lower() and bundle.title:
        body_html = f"<h1>{html_lib.escape(bundle.title)}</h1>\n{body_html}"

    meta_block = ""
    if include_metadata:
        rows: list[str] = []
        if bundle.title:
            rows.append(f"<tr><th>Tiêu đề SEO</th><td>{html_lib.escape(bundle.title)}</td></tr>")
        if bundle.meta_description:
            rows.append(f"<tr><th>Meta Description</th><td>{html_lib.escape(bundle.meta_description)}</td></tr>")
        if bundle.focus_keyword:
            rows.append(f"<tr><th>Từ khóa chính</th><td>{html_lib.escape(bundle.focus_keyword)}</td></tr>")
        if bundle.target_url:
            esc_url = html_lib.escape(bundle.target_url)
            rows.append(f'<tr><th>URL mục tiêu</th><td><a href="{esc_url}">{esc_url}</a></td></tr>')
        rows.append(
            f"<tr><th>Trạng thái</th><td>{html_lib.escape(bundle.stage_label)} · {bundle.word_count:,} từ</td></tr>"
        )
        meta_block = f'<section class="meta-card"><table>{"".join(rows)}</table></section>'

    safe_doc_title = html_lib.escape(bundle.title or bundle.slug)
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <title>{safe_doc_title}</title>
  <style>
    @page {{
      size: A4;
      margin: 18mm 16mm 18mm 16mm;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: "Segoe UI", Arial, "Helvetica Neue", sans-serif;
      color: #1e293b;
      font-size: 10.5pt;
      line-height: 1.65;
      margin: 0;
      padding: 0;
      word-wrap: break-word;
    }}
    .meta-card {{
      margin-bottom: 18px;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      overflow: hidden;
      background: #ffffff;
    }}
    .meta-card table {{
      width: 100%;
      border-collapse: collapse;
      margin: 0;
      font-size: 9pt;
    }}
    .meta-card th, .meta-card td {{
      border: none;
      border-bottom: 1px solid #e2e8f0;
      padding: 6px 10px;
      text-align: left;
      vertical-align: top;
    }}
    .meta-card tr:last-child th, .meta-card tr:last-child td {{
      border-bottom: none;
    }}
    .meta-card th {{
      width: 135px;
      background: #f8fafc;
      color: #475569;
      font-weight: 600;
    }}
    h1 {{
      font-size: 20pt;
      line-height: 1.28;
      color: #0f172a;
      margin: 0 0 12px 0;
      break-after: avoid;
      page-break-after: avoid;
    }}
    h2 {{
      font-size: 14.5pt;
      line-height: 1.35;
      color: #0f172a;
      margin: 20px 0 8px 0;
      padding-bottom: 4px;
      border-bottom: 1px solid #e2e8f0;
      break-after: avoid;
      page-break-after: avoid;
    }}
    h3 {{
      font-size: 12pt;
      line-height: 1.38;
      color: #1e293b;
      margin: 14px 0 6px 0;
      break-after: avoid;
      page-break-after: avoid;
    }}
    h4 {{
      font-size: 11pt;
      color: #334155;
      margin: 12px 0 4px 0;
      break-after: avoid;
    }}
    p {{
      margin: 0 0 9px 0;
      text-align: left;
    }}
    ul, ol {{
      margin: 0 0 10px 0;
      padding-left: 22px;
    }}
    li {{
      margin-bottom: 4px;
    }}
    a {{
      color: #1d4ed8;
      text-decoration: underline;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin: 12px 0 14px 0;
      font-size: 9.5pt;
    }}
    thead {{ display: table-header-group; }}
    tr {{ break-inside: avoid; page-break-inside: avoid; }}
    th, td {{
      border: 1px solid #cbd5e1;
      padding: 7px 9px;
      text-align: left;
      vertical-align: top;
    }}
    th {{
      background: #f1f5f9;
      color: #0f172a;
      font-weight: 700;
    }}
    tbody tr:nth-child(even) {{
      background: #f8fafc;
    }}
    blockquote {{
      margin: 12px 0;
      padding: 8px 14px;
      border-left: 3.5px solid #6366f1;
      background: #f8fafc;
      color: #334155;
      font-style: italic;
      break-inside: avoid;
    }}
    pre {{
      background: #f1f5f9;
      border: 1px solid #e2e8f0;
      border-radius: 6px;
      padding: 10px 12px;
      font-size: 9pt;
      overflow-x: hidden;
      white-space: pre-wrap;
    }}
    code {{
      font-family: Consolas, "Courier New", monospace;
      font-size: 9.2pt;
      background: #f1f5f9;
      padding: 1px 4px;
      border-radius: 3px;
    }}
    pre code {{ background: transparent; padding: 0; }}
    figure, .export-figure {{
      margin: 14px auto;
      text-align: center;
      break-inside: avoid;
      page-break-inside: avoid;
    }}
    img {{
      max-width: 100%;
      max-height: 430px;
      height: auto;
      border-radius: 6px;
      display: block;
      margin: 0 auto;
    }}
    figcaption {{
      margin-top: 6px;
      font-size: 9pt;
      color: #475569;
      font-style: italic;
    }}
    hr {{
      border: none;
      border-top: 1px solid #cbd5e1;
      margin: 14px 0;
    }}
  </style>
</head>
<body>
  {meta_block}
  <article>
    {body_html}
  </article>
</body>
</html>"""


def _launch_pdf_browser(pw):
    """Launch headless Chromium using system Edge/Chrome or bundled Playwright Chromium."""
    channels = (
        ("msedge", "chrome", None)
        if platform.system().lower() == "windows"
        else (None, "chrome", "msedge")
    )
    last_err: Exception | None = None
    for ch in channels:
        try:
            if ch is None:
                return pw.chromium.launch(headless=True)
            return pw.chromium.launch(channel=ch, headless=True)
        except Exception as exc:
            last_err = exc
    raise RuntimeError(
        f"Không thể khởi chạy trình duyệt xuất PDF (Edge/Chrome/Chromium): {last_err}"
    ) from last_err


def export_article_to_pdf(
    bundle: ArticleExportBundle,
    *,
    include_metadata: bool = True,
) -> bytes:
    """Render an `ArticleExportBundle` into an A4 PDF document with full Vietnamese support."""
    from playwright.sync_api import sync_playwright

    printable_html = build_printable_article_html(bundle, include_metadata=include_metadata)

    with sync_playwright() as pw:
        browser = _launch_pdf_browser(pw)
        try:
            page = browser.new_page()
            page.set_content(printable_html, wait_until="load")
            pdf_bytes = page.pdf(
                format="A4",
                print_background=True,
                display_header_footer=True,
                header_template="<div></div>",
                footer_template=(
                    '<div style="width:100%;font-size:8px;color:#64748b;'
                    'font-family:Segoe UI,Arial,sans-serif;text-align:right;padding-right:16mm;">'
                    'Trang <span class="pageNumber"></span> / <span class="totalPages"></span>'
                    "</div>"
                ),
                margin={"top": "18mm", "bottom": "18mm", "left": "16mm", "right": "16mm"},
            )
            return pdf_bytes
        finally:
            browser.close()
