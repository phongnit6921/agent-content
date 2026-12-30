"""Shared, conservative checks for contextual internal links matching SEO publishing rules."""
from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

from src.utils.text_norm import normalize_url, strip_vietnamese_accents

MIN_INTERNAL_LINKS = 2
TARGET_INTERNAL_LINKS_MIN = 4
TARGET_INTERNAL_LINKS_MAX = 5
MAX_INTERNAL_LINKS = 5


def normalize_anchor(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html.unescape(text))
    return " ".join(re.findall(r"\w+", strip_vietnamese_accents(text).replace("_", " ")))


_GENERIC_ANCHORS = frozenset({
    "tai day",
    "xem them",
    "xem tai day",
    "xem them tai day",
    "click vao day",
    "click tai day",
    "bam vao day",
    "bam tai day",
    "nhan vao day",
    "chi tiet",
    "xem chi tiet",
    "tim hieu them",
    "doc them",
    "bai viet",
    "trang web",
    "website",
    "tong quat",
    "kham suc khoe",
    "giai dap",
    "click here",
    "read more",
    "here",
    "link",
    "lien ket",
    "link bai viet",
    "link nay",
    "tai link nay",
})
_BANNED_ANCHOR_PHRASES = (
    "tai day",
    "click vao day",
    "click tai day",
    "bam vao day",
    "bam tai day",
    "nhan vao day",
    "click here",
    "xem them tai day",
)
_BANNED_ANCHOR_PREFIXES = (
    "xem them ",
    "click vao ",
    "bam vao ",
    "nhan vao ",
    "click here ",
)
_BUSINESS = ("doanh nghiep", "nhan vien", "nguoi lao dong", "cong ty", "corporate", "employee")
_PERSONAL = ("ca nhan", "individual", "personal")
# Only explicit intent markers are enforced. Ambiguous semantics stay with AI/human review.
_INTENTS = {
    "preparation": ("chuan bi", "nhin an", "truoc khi kham", "giay to", "preparation", "prepare", "fasting"),
    "duration": ("mat bao lau", "thoi gian kham", "duration", "how long"),
    "pricing": ("bao gia", "bang gia", "chi phi", "pricing", "cost", "price"),
}

_EDITORIAL_LINK_NOTE_LINE_RE = re.compile(
    r"^[ \t]*(?:[-*>][ \t]*)?(?:\*{1,2}|_{1,2})?"
    r"(?:ghi\s*chú|lưu\s*ý|note)\s*(?:biên\s*tập(?:\s*nội\s*bộ)?)?\s*"
    r"(?:\*{1,2}|_{1,2})?\s*:?\s*"
    r"(?:về\s+)?(?:việc\s+)?(?:chèn|gắn|đi|đặt|thêm|cập\s*nhật)?\s*"
    r"(?:internal\s*link|link\s*nội\s*bộ|liên\s*kết\s*nội\s*bộ|link)\b.*$",
    flags=re.IGNORECASE | re.MULTILINE,
)
_EDITORIAL_LINK_NOTE_INLINE_RE = re.compile(
    r"(?:\(|\[)\s*(?:(?:ghi\s*chú|lưu\s*ý|note)(?:\s*biên\s*tập)?\s*:?\s*)?"
    r"(?:chèn|gắn|thêm|đặt|đi)\s+(?:internal\s*link|link\s*nội\s*bộ|liên\s*kết\s*nội\s*bộ)"
    r"[^\)\]]*(?:\)|\])",
    flags=re.IGNORECASE,
)
_EDITORIAL_LINK_HTML_COMMENT_RE = re.compile(
    r"<!--[^>]*(?:internal\s*link|link\s*nội\s*bộ|liên\s*kết\s*nội\s*bộ|chèn\s*link)[^>]*-->",
    flags=re.IGNORECASE | re.DOTALL,
)


def _contains(text: str, phrases: tuple[str, ...]) -> bool:
    return any(f" {phrase} " in f" {text} " for phrase in phrases)


def is_homepage_url(raw_url: str, project_domain: str) -> bool:
    """Return True when `raw_url` resolves to the root homepage of `project_domain`."""
    raw = (raw_url or "").strip()
    if not raw:
        return False
    if raw == "/":
        return True
    base = (project_domain or "").strip()
    if base and "://" not in base:
        base = f"https://{base}"
    resolved = urljoin(base + "/" if base and not base.endswith("/") else base, raw) if base else raw
    parsed = urlsplit(resolved)
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if base:
        base_host = (urlsplit(base).hostname or "").lower().removeprefix("www.")
        if base_host and host != base_host:
            return False
    return parsed.path.strip("/") == "" and not parsed.query and not parsed.fragment


def is_contact_block_text(text: str, heading: str = "") -> bool:
    """Return True when text or its parent heading belongs to the footer contact info block."""
    heading_norm = normalize_anchor(heading)
    if "thong tin lien he" in heading_norm:
        return True
    folded = normalize_anchor(text)
    if "thong tin lien he" in folded:
        return True
    if "website" in folded and ("hotline" in folded or "dia chi" in folded or "email" in folded):
        return True
    return False


def is_contact_homepage_link(
    href: str, block_text: str, project_domain: str, *, heading: str = ""
) -> bool:
    """Homepage link inside the footer 'Thông tin liên hệ' block is excluded from SEO link counts."""
    return is_homepage_url(href, project_domain) and is_contact_block_text(block_text, heading)


def strip_editorial_link_notes(text: str) -> tuple[str, list[str]]:
    """Remove internal editorial notes about inserting internal links without altering unrelated spacing."""
    if not text:
        return text, []
    removed: list[str] = []

    def _capture(match: re.Match[str]) -> str:
        snippet = match.group(0).strip()
        if snippet:
            removed.append(snippet)
        return ""

    cleaned = _EDITORIAL_LINK_HTML_COMMENT_RE.sub(_capture, text)
    cleaned = _EDITORIAL_LINK_NOTE_LINE_RE.sub(_capture, cleaned)
    cleaned = _EDITORIAL_LINK_NOTE_INLINE_RE.sub(_capture, cleaned)
    if removed:
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned, removed


def find_editorial_link_notes(text: str) -> list[str]:
    """Detect any leftover internal editorial notes about inserting internal links."""
    if not text:
        return []
    found: list[str] = []
    for pattern in (
        _EDITORIAL_LINK_HTML_COMMENT_RE,
        _EDITORIAL_LINK_NOTE_LINE_RE,
        _EDITORIAL_LINK_NOTE_INLINE_RE,
    ):
        for match in pattern.finditer(text):
            snippet = match.group(0).strip()
            if snippet and snippet not in found:
                found.append(snippet)
    return found


def target_description(link: dict[str, Any]) -> str:
    """Titles and saved summaries take precedence over the URL; never fetch here."""
    metadata = " ".join(str(link.get(k) or "") for k in ("target_title", "target_h1", "target_summary"))
    if metadata.strip():
        return metadata
    return " ".join([*(str(a) for a in link.get("anchor_texts", [])),
                     unquote(urlsplit(str(link.get("target_url") or "")).path).replace("-", " ")])


def anchor_problem(anchor: str) -> str:
    norm = normalize_anchor(anchor)
    if not norm:
        return "empty_anchor"
    if norm in _GENERIC_ANCHORS:
        return "generic_anchor"
    if _contains(norm, _BANNED_ANCHOR_PHRASES) or any(norm.startswith(p) for p in _BANNED_ANCHOR_PREFIXES):
        return "generic_anchor"
    return ""


def context_problem(anchor: str, link: dict[str, Any], paragraph: str, heading: str = "") -> str:
    """Reject explicit audience/intent mismatches, without claiming semantic certainty."""
    # A summary can mention secondary topics; only use primary metadata for hard checks.
    primary = " ".join(str(link.get(k) or "") for k in ("target_title", "target_h1"))
    target = normalize_anchor(primary if primary.strip() else target_description(link))
    body = normalize_anchor(paragraph)
    context = normalize_anchor(f"{heading} {paragraph}")
    anchor_norm = normalize_anchor(anchor)
    if _contains(target, _BUSINESS) and not _contains(body, _BUSINESS):
        return "audience_mismatch"
    if _contains(target, _PERSONAL) and _contains(body, _BUSINESS) and not _contains(body, _PERSONAL):
        return "audience_mismatch"
    if _contains(target, _BUSINESS) and not _contains(anchor_norm, _BUSINESS):
        return "anchor_missing_audience"
    target_intents = {name for name, markers in _INTENTS.items() if _contains(target, markers)}
    if target_intents and not any(_contains(context, _INTENTS[name]) for name in target_intents):
        return "intent_mismatch"
    if target_intents and not any(_contains(anchor_norm, _INTENTS[name]) for name in target_intents):
        return "anchor_missing_intent"
    return ""


def similar_anchors(left: str, right: str) -> bool:
    a, b = set(normalize_anchor(left).split()), set(normalize_anchor(right).split())
    return bool(a and b and normalize_anchor(left) != normalize_anchor(right) and len(a & b) / len(a | b) >= 0.8)


def _node_has_nofollow(node: Any) -> bool:
    raw_rel = node.get("rel")
    if isinstance(raw_rel, (list, tuple)):
        tokens = [str(x).strip().lower() for x in raw_rel]
    else:
        tokens = str(raw_rel or "").lower().split()
    return "nofollow" in tokens


def _node_has_inline_css(node: Any) -> bool:
    if str(node.get("style") or "").strip():
        return True
    parent = getattr(node, "parent", None)
    if parent is not None and getattr(parent, "name", None) == "span" and str(parent.get("style") or "").strip():
        return True
    return False


def audit_internal_anchors(
    soup: Any, *, project_domain: str, allowed_links: list[dict[str, Any]] | None = None,
    current_url: str = "",
) -> list[tuple[Any, list[str]]]:
    """UI and QA use the same checks; excludes footer contact homepage link and reference section."""
    host = (urlsplit(project_domain).hostname or "").lower().removeprefix("www.")
    def key(url: str) -> str:
        return normalize_url(urljoin(project_domain, url))
    allowed = {key(str(item["target_url"])): item for item in (allowed_links or []) if item.get("target_url")}
    rows: list[tuple[Any, list[str]]] = []
    seen_h2 = False
    in_references = False
    reference_level = 0
    heading = ""
    paragraphs: dict[int, list[list[str]]] = {}
    for node in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "a"]):
        if node.name != "a":
            level = int(node.name[1])
            heading = node.get_text(" ", strip=True)
            folded = normalize_anchor(heading)
            if any(term in folded for term in ("tai lieu tham khao", "nguon tham khao")) or folded in ("references", "sources"):
                in_references, reference_level = True, level
            elif in_references and level <= reference_level:
                in_references = False
            seen_h2 = seen_h2 or level == 2
            continue
        href = str(node.get("href") or "").strip()
        if in_references or not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        parsed = urlsplit(urljoin(project_domain, href))
        if parsed.scheme not in ("http", "https"):
            continue
        if host and (parsed.hostname or "").lower().removeprefix("www.") != host:
            continue
        parent = node.find_parent(["p", "li", "td", "blockquote"]) or node.parent
        parent_text = parent.get_text(" ", strip=True) if parent is not None else ""
        if is_contact_homepage_link(href, parent_text, project_domain, heading=heading):
            continue
        issues: list[str] = []
        raw_anchor = node.get_text()
        anchor = node.get_text(" ", strip=True)
        norm = key(href)
        if node.find_parent(["h1", "h2", "h3", "h4", "h5", "h6"]) is not None:
            issues.append("heading")
        elif not seen_h2:
            issues.append("pre_h2")
        if current_url and norm == key(current_url):
            issues.append("self_link")
        if allowed_links is not None and norm not in allowed:
            issues.append("not_allowed")
        problem = anchor_problem(anchor)
        if problem:
            issues.append(problem)
        if raw_anchor and raw_anchor != raw_anchor.strip():
            issues.append("anchor_whitespace")
        if _node_has_nofollow(node):
            issues.append("nofollow_internal")
        if str(node.get("target") or "").strip().lower() == "_blank":
            issues.append("target_blank_internal")
        if _node_has_inline_css(node):
            issues.append("inline_css")
        problem = context_problem(anchor, allowed.get(norm, {"target_url": href}), parent_text, heading)
        if problem:
            issues.append(problem)
        for other, other_issues in rows:
            other_url = key(str(other.get("href") or ""))
            other_anchor = other.get_text(" ", strip=True)
            code = ("duplicate_url" if norm == other_url else
                    "duplicate_anchor" if normalize_anchor(anchor) == normalize_anchor(other_anchor) else
                    "similar_anchor" if similar_anchors(anchor, other_anchor) else "")
            if code:
                if code not in issues:
                    issues.append(code)
                if code not in other_issues:
                    other_issues.append(code)
        group = paragraphs.setdefault(id(parent), [])
        if group:
            issues.append("same_paragraph")
            for other_issues in group:
                if "same_paragraph" not in other_issues:
                    other_issues.append("same_paragraph")
        group.append(issues)
        rows.append((node, issues))
    if len(rows) > MAX_INTERNAL_LINKS:
        for _, issues in rows:
            issues.append("too_many_links")
    return rows


LINK_ISSUE_LABELS = {
    "empty_anchor": "Anchor rỗng",
    "generic_anchor": "Anchor quá chung chung hoặc chứa cụm từ cấm (tại đây, xem thêm, click vào đây, here, link)",
    "duplicate_anchor": "Trùng anchor nhưng khác URL",
    "similar_anchor": "Anchor gần giống nhau nhưng khác URL — cần xem lại",
    "audience_mismatch": "Đối tượng của đoạn và trang đích không phù hợp",
    "anchor_missing_audience": "Anchor chưa thể hiện đối tượng của trang đích",
    "intent_mismatch": "Cần xem lại mục đích của đoạn và trang đích",
    "anchor_missing_intent": "Anchor chưa mô tả mục đích của trang đích",
    "duplicate_url": "URL bị chèn lặp trong bài",
    "self_link": "Link trỏ về chính bài viết",
    "pre_h2": "Link xuất hiện trước H2 đầu tiên",
    "heading": "Link nằm trong heading",
    "same_paragraph": "Nhiều link nội bộ trong một đoạn",
    "too_many_links": "Vượt giới hạn 5 link nội bộ SEO",
    "not_allowed": "URL chưa có trong danh sách cho phép",
    "nofollow_internal": "Internal link không được gắn rel=\"nofollow\"",
    "target_blank_internal": "Internal link không nên gắn target=\"_blank\"",
    "inline_css": "Thẻ <a> hoặc <span> bọc quanh link có chứa inline CSS (style)",
    "anchor_whitespace": "Thừa khoảng trắng đầu/cuối bên trong thẻ <a>",
}
