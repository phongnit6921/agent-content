"""Strict allowlist HTML sanitizer and production-placeholder stripper for CMS & Dashboard preview."""

from __future__ import annotations

import html
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

ALLOWED_TAGS: frozenset[str] = frozenset(
    {
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "p",
        "br",
        "hr",
        "strong",
        "b",
        "em",
        "i",
        "u",
        "s",
        "mark",
        "code",
        "pre",
        "blockquote",
        "ul",
        "ol",
        "li",
        "table",
        "thead",
        "tbody",
        "tfoot",
        "tr",
        "th",
        "td",
        "caption",
        "a",
        "img",
        "figure",
        "figcaption",
        "div",
        "span",
        "sup",
        "sub",
    }
)

# Tags whose entire subtree (including inner text) must be destroyed
DROP_WITH_CONTENT_TAGS: frozenset[str] = frozenset(
    {
        "script",
        "style",
        "iframe",
        "frame",
        "frameset",
        "object",
        "embed",
        "applet",
        "svg",
        "math",
        "form",
        "input",
        "button",
        "select",
        "textarea",
        "meta",
        "link",
        "base",
        "noscript",
        "template",
    }
)

ALLOWED_ATTRIBUTES: dict[str, frozenset[str]] = {
    "a": frozenset({"href", "title", "rel", "target"}),
    "img": frozenset({"src", "alt", "title", "width", "height", "loading", "decoding"}),
    "th": frozenset({"colspan", "rowspan", "scope"}),
    "td": frozenset({"colspan", "rowspan"}),
    "ol": frozenset({"start", "type"}),
    "code": frozenset({"class"}),
    "pre": frozenset({"class"}),
    "mark": frozenset({"class"}),
    "div": frozenset({"class"}),
    "span": frozenset({"class"}),
    "figure": frozenset({"class"}),
    "blockquote": frozenset({"class"}),
}

ALLOWED_URL_SCHEMES: frozenset[str] = frozenset({"http", "https", "mailto", "tel"})
ALLOWED_IMG_SCHEMES: frozenset[str] = frozenset({"http", "https"})

_CONTROL_OR_SPACE_RE = re.compile(r"[\x00-\x20\x7f]+")
_SAFE_CLASS_TOKEN_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_PRODUCTION_MEDIA_MARKERS: tuple[str, ...] = (
    "MEDIA PLACEHOLDER",
    "Hướng dẫn Design / Chụp ảnh thật:",
    "SEO_AGENT_MEDIA_START",
    "SEO_AGENT_MEDIA_END",
)


def is_safe_url(raw_url: str, *, allow_mailto_tel: bool = True) -> bool:
    """Validate `href`/`src` against XSS schemes (`javascript:`, `vbscript:`, `data:`)."""
    if not raw_url:
        return False
    unescaped = html.unescape(raw_url).strip()
    compact = _CONTROL_OR_SPACE_RE.sub("", unescaped)
    if not compact:
        return False

    # Reject protocol-relative URLs (`//evil.example/x.js`)
    if compact.startswith("//"):
        return False

    # Allow in-page anchors and safe relative asset/API paths
    if compact.startswith("#"):
        return allow_mailto_tel
    if ":" not in compact.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]:
        return not compact.lower().startswith(("javascript", "vbscript", "data"))

    parsed = urlsplit(compact)
    scheme = (parsed.scheme or "").lower()
    allowed = ALLOWED_URL_SCHEMES if allow_mailto_tel else ALLOWED_IMG_SCHEMES
    return scheme in allowed


def _sanitize_class_value(raw_class: object) -> list[str]:
    tokens: list[str] = []
    if isinstance(raw_class, str):
        parts = raw_class.split()
    elif isinstance(raw_class, (list, tuple)):
        parts = [str(x) for x in raw_class]
    else:
        return []
    for part in parts:
        clean = part.strip()
        if clean and _SAFE_CLASS_TOKEN_RE.match(clean):
            tokens.append(clean)
    return tokens


def is_media_placeholder_element(elem: Tag) -> bool:
    """Return True if an element is an internal production/design media placeholder note."""
    if elem.name not in ("blockquote", "div", "p", "figure"):
        return False
    text = elem.get_text(" ", strip=True)
    return any(marker.lower() in text.lower() for marker in _PRODUCTION_MEDIA_MARKERS)


def strip_production_media_placeholders_from_soup(soup: BeautifulSoup) -> int:
    """Remove internal `MEDIA PLACEHOLDER` design-note blocks and orphaned placeholder headings."""
    removed = 0
    for bq in list(soup.find_all("blockquote")):
        if is_media_placeholder_element(bq):
            bq.decompose()
            removed += 1

    # Clean up trailing `## Ghi chú hình ảnh bổ sung` heading if no real media follows it
    for h2 in list(soup.find_all(["h2", "h3"])):
        if "ghi chú hình ảnh bổ sung" in h2.get_text(" ", strip=True).lower():
            nxt = h2.find_next_sibling()
            has_real_media = False
            cursor = nxt
            while cursor is not None and getattr(cursor, "name", None) not in ("h1", "h2"):
                if isinstance(cursor, Tag) and cursor.find("img") is not None:
                    has_real_media = True
                    break
                cursor = cursor.find_next_sibling()
            if not has_real_media:
                h2.decompose()
    return removed


def _is_internal_link_href(href: str, project_domain: str) -> bool:
    """Return True for same-host or relative internal links when `project_domain` is known."""
    raw = (href or "").strip()
    if not raw or raw.startswith(("#", "mailto:", "tel:")):
        return False
    parsed = urlsplit(raw)
    if not parsed.scheme and not parsed.netloc:
        return True
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return False
    base = (project_domain or "").strip()
    if not base:
        return False
    if "://" not in base:
        base = f"https://{base}"
    proj_host = (urlsplit(base).hostname or "").lower().removeprefix("www.")
    url_host = parsed.hostname.lower().removeprefix("www.")
    return bool(proj_host and url_host and url_host == proj_host)


def _trim_anchor_boundary_whitespace(tag: Tag) -> None:
    """Move leading/trailing whitespace outside `<a>` so rendered anchors have no inner padding spaces."""
    if not tag.contents:
        return
    first = tag.contents[0]
    if isinstance(first, NavigableString):
        raw_first = str(first)
        stripped_first = raw_first.lstrip()
        if stripped_first != raw_first:
            prev_sib = tag.previous_sibling
            needs_space = (
                prev_sib is not None
                and not (isinstance(prev_sib, NavigableString) and str(prev_sib).endswith((" ", "\n", "\t")))
            )
            if needs_space:
                tag.insert_before(" ")
            first.replace_with(stripped_first)
    if not tag.contents:
        return
    last = tag.contents[-1]
    if isinstance(last, NavigableString):
        raw_last = str(last)
        stripped_last = raw_last.rstrip()
        if stripped_last != raw_last:
            next_sib = tag.next_sibling
            needs_space = (
                next_sib is not None
                and not (isinstance(next_sib, NavigableString) and str(next_sib).startswith((" ", "\n", "\t", ".", ",", ";", ":", "!", "?", ")")))
            )
            if needs_space:
                tag.insert_after(" ")
            last.replace_with(stripped_last)


def sanitize_article_html(
    raw_html: str,
    *,
    strip_media_placeholders: bool = True,
    project_domain: str = "",
) -> str:
    """Sanitize untrusted/LLM/scraped HTML via strict tag, attribute, and URL-scheme allowlists."""
    if not raw_html or not raw_html.strip():
        return ""

    soup = BeautifulSoup(raw_html, "lxml")

    # 1. Strip all HTML comments
    for comment in list(soup.find_all(string=lambda s: isinstance(s, Comment))):
        comment.extract()

    # 2. Destroy dangerous active/embedded tags along with their contents
    for bad_tag in list(soup.find_all(list(DROP_WITH_CONTENT_TAGS))):
        bad_tag.decompose()

    # 3. Optionally strip internal MEDIA PLACEHOLDER design instructions
    if strip_media_placeholders:
        strip_production_media_placeholders_from_soup(soup)

    body = soup.body if soup.body is not None else soup

    # 4. Walk every remaining tag: unwrap disallowed tags, filter attributes & URLs
    for tag in list(body.find_all(True)):
        if tag.name is None:
            continue
        name = tag.name.lower()
        if name in ("html", "body"):
            continue
        if name in DROP_WITH_CONTENT_TAGS:
            tag.decompose()
            continue
        if name not in ALLOWED_TAGS:
            tag.unwrap()
            continue

        allowed_attrs = ALLOWED_ATTRIBUTES.get(name, frozenset())
        clean_attrs: dict[str, object] = {}

        for attr_key, attr_val in list(tag.attrs.items()):
            key_lower = str(attr_key).strip().lower()
            # Unconditionally block every event handler (`onerror`, `onload`, `onclick`, ...)
            if key_lower.startswith("on") or key_lower not in allowed_attrs:
                continue

            if key_lower == "href":
                href_str = str(attr_val or "").strip()
                if is_safe_url(href_str, allow_mailto_tel=True):
                    clean_attrs["href"] = href_str
            elif key_lower == "src":
                src_str = str(attr_val or "").strip()
                if is_safe_url(src_str, allow_mailto_tel=False):
                    clean_attrs["src"] = src_str
            elif key_lower == "class":
                cls_tokens = _sanitize_class_value(attr_val)
                if cls_tokens:
                    clean_attrs["class"] = cls_tokens
            elif key_lower == "target":
                tgt = str(attr_val or "").strip().lower()
                if tgt in ("_blank", "_self"):
                    clean_attrs["target"] = tgt
            elif key_lower in ("width", "height", "colspan", "rowspan", "start"):
                val_s = str(attr_val or "").strip()
                if val_s.isdigit():
                    clean_attrs[key_lower] = val_s
            else:
                val_str = (
                    " ".join(str(x) for x in attr_val)
                    if isinstance(attr_val, (list, tuple))
                    else str(attr_val or "")
                ).strip()
                if val_str:
                    clean_attrs[key_lower] = val_str

        if name == "img" and "src" not in clean_attrs:
            tag.decompose()
            continue

        if name == "a":
            href_val = str(clean_attrs.get("href") or "")
            if project_domain and _is_internal_link_href(href_val, project_domain):
                # SEO rule: no rel="nofollow" and no unnecessary target="_blank" on internal links.
                clean_attrs.pop("target", None)
                rel_tokens = [
                    tok
                    for tok in str(clean_attrs.get("rel") or "").split()
                    if tok.lower() not in ("nofollow", "noopener", "noreferrer")
                ]
                if rel_tokens:
                    clean_attrs["rel"] = " ".join(rel_tokens)
                else:
                    clean_attrs.pop("rel", None)
            elif clean_attrs.get("target") == "_blank":
                existing_rel = str(clean_attrs.get("rel") or "").split()
                for req_rel in ("noopener", "noreferrer"):
                    if req_rel not in existing_rel:
                        existing_rel.append(req_rel)
                clean_attrs["rel"] = " ".join(existing_rel)
            _trim_anchor_boundary_whitespace(tag)

        tag.attrs = clean_attrs

    # Unwrap bare attribute-less <span> wrappers left around links after stripping inline CSS.
    for span in list(body.find_all("span")):
        if not span.attrs and span.find("a") is not None:
            span.unwrap()

    rendered = "".join(
        str(child) for child in body.contents if not isinstance(child, Comment)
    ).strip()
    # Collapse excessive blank lines created after decomposing placeholder blocks
    rendered = re.sub(r"\n{3,}", "\n\n", rendered)
    return rendered


def build_sandboxed_preview_srcdoc(
    sanitized_body_html: str,
    *,
    title: str = "",
) -> str:
    """Wrap sanitized HTML in a self-contained, CSP-locked document for `<iframe sandbox>`."""
    title_tag = f"<title>{html.escape(title)}</title>\n" if title else ""
    return (
        "<!doctype html>\n"
        "<html lang=\"vi\">\n"
        "<head>\n"
        "<meta charset=\"utf-8\">\n"
        f"{title_tag}"
        "<meta http-equiv=\"Content-Security-Policy\" "
        "content=\"default-src 'none'; img-src 'self' http: https: data:; style-src 'unsafe-inline';\">\n"
        "<style>\n"
        "  body { font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif; "
        "color: #0f172a; line-height: 1.75; font-size: 16px; margin: 0; padding: 18px 20px; background: transparent; }\n"
        "  h1 { font-size: 1.5rem; line-height: 1.3; margin: 0 0 0.75rem; color: #0f172a; }\n"
        "  h2 { font-size: 1.2rem; line-height: 1.35; margin: 1.4rem 0 0.55rem; color: #0f172a; border-bottom: 1px solid #e2e8f0; padding-bottom: 0.25rem; }\n"
        "  h3 { font-size: 1.05rem; margin: 1.1rem 0 0.45rem; color: #1e293b; }\n"
        "  p, ul, ol, blockquote, table { margin: 0 0 0.85rem; }\n"
        "  ul, ol { padding-left: 1.35rem; }\n"
        "  blockquote { border-left: 3px solid #6366f1; background: #eef2ff; padding: 0.65rem 0.9rem; border-radius: 0.5rem; }\n"
        "  table { width: 100%; border-collapse: collapse; font-size: 13px; }\n"
        "  th, td { border: 1px solid #cbd5e1; padding: 0.45rem 0.6rem; text-align: left; vertical-align: top; }\n"
        "  th { background: #f1f5f9; font-weight: 600; }\n"
        "  img { max-width: 100%; height: auto; border-radius: 0.6rem; display: block; margin: 0.75rem 0; }\n"
        "  a { color: #2563eb; text-decoration: underline; }\n"
        "  mark.placeholder-highlight { background: #fef08a; color: #854d0e; padding: 1px 4px; border-radius: 4px; font-weight: 600; }\n"
        "</style>\n"
        "</head>\n"
        f"<body>{sanitized_body_html}</body>\n"
        "</html>"
    )
