"""Validate metadata without shortening text or forcing exact keyword matches."""

from __future__ import annotations

import re

from src.utils.text_norm import strip_vietnamese_accents

SEO_TITLE_MAX = 65
META_DESCRIPTION_MAX = 160

# Deliberately narrow: detect unfinished connectors, not arbitrary short titles.
_DANGLING_ENDINGS = (
    "va", "hoac", "cua", "tai", "cho", "de", "voi", "nhu", "bang",
    "theo", "khi", "truoc khi", "sau khi", "gom", "bao gom", "cach",
    "cach doc", "nhung", "cac", "mot", "la", "truoc khi noi",
)


def metadata_errors(seo_title: str, meta_description: str) -> list[str]:
    """Return high-confidence structural defects; never claim to judge all grammar."""
    errors: list[str] = []
    for field, raw, limit in (
        ("seo_title", seo_title, SEO_TITLE_MAX),
        ("meta_description", meta_description, META_DESCRIPTION_MAX),
    ):
        text = (raw or "").strip()
        if not text:
            errors.append(f"{field} đang bị rỗng.")
            continue
        if len(text) > limit:
            errors.append(f"{field} dài {len(text)} ký tự, tối đa {limit}; cần viết lại trọn ý.")
        if re.search(r"(?:\.{3}|…|[,;:|–—-])\s*$", text):
            errors.append(f"{field} kết thúc bằng dấu ngắt/dấu lửng, có thể bị cắt dở.")
        folded = " ".join(re.findall(r"\w+", strip_vietnamese_accents(text)))
        if any(folded == tail or folded.endswith(" " + tail) for tail in _DANGLING_ENDINGS):
            errors.append(f"{field} kết thúc bằng cụm từ chưa đủ ý: '{text}'.")
        for opening, closing in (("(", ")"), ("[", "]")):
            if text.count(opening) != text.count(closing):
                errors.append(f"{field} có dấu ngoặc chưa khép kín.")
                break
    return errors


def metadata_warnings(seo_title: str, meta_description: str) -> list[str]:
    """Flag unusually sparse copy for review without padding it with generic claims."""
    warnings: list[str] = []
    if 0 < len((seo_title or "").strip()) < 30:
        warnings.append("seo_title dưới 30 ký tự; kiểm tra đã nêu rõ chủ đề và lợi ích chưa.")
    if 0 < len((meta_description or "").strip()) < 100:
        warnings.append("meta_description dưới 100 ký tự; kiểm tra đã tóm tắt đủ nội dung chính chưa.")
    return warnings
