"""Stage 10: Contextual Internal Link Injection & Strict Python URL Verification."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

from src.models.article import LinkPatchLLMResponse
from src.models.brief import ContentBrief
from src.models.inventory import InventoryArtifact, InventoryURL
from src.models.roadmap import RoadmapArtifact
from src.prompts import load_prompt_template
from src.stages.content_common import (
    ARTIFACT_DRAFT_RAW,
    ARTIFACT_OPTIMIZED_ARTICLE,
    ContentRuntime,
    atomic_write_text,
)
from src.stages.internal_link_policy import (
    MAX_INTERNAL_LINKS,
    MIN_INTERNAL_LINKS,
    TARGET_INTERNAL_LINKS_MAX,
    TARGET_INTERNAL_LINKS_MIN,
    anchor_problem,
    context_problem,
    is_contact_homepage_link,
    normalize_anchor,
    strip_editorial_link_notes,
    target_description,
)
from src.stages.writing_policy import canonical_source_url
from src.utils.exporters import write_json_artifact
from src.utils.text_norm import (
    build_lexical_vectors,
    cosine_similarity,
    normalize_url,
    strip_vietnamese_accents,
)

# Match Markdown links `[anchor](url)` while excluding images `![alt](src)`
_MD_LINK_RE = re.compile(r"(?<!\!)\[([^\]]*)\]\(([^)\s]+)\)")
_MIN_INTERNAL_LINKS = MIN_INTERNAL_LINKS
_MAX_INTERNAL_LINKS = MAX_INTERNAL_LINKS

_STRUCTURAL_EXACT_SLUGS = frozenset({
    "",
    "gioi-thieu",
    "lien-he",
    "tuyen-dung",
    "sitemap",
    "tin-tuc",
    "cam-nang-suc-khoe",
    "kien-thuc-y-khoa",
    "chuyen-khoa",
    "dich-vu",
    "doi-ngu-bac-si",
    "dat-lich-kham",
})
_STRUCTURAL_PREFIXES = (
    "chinh-sach-",
    "dieu-khoan-",
    "gioi-thieu-",
    "lien-he-",
    "tuyen-dung-",
)
_SPECIALTY_SLUG_MARKERS = (
    "chuyen-khoa-",
    "khoa-",
)
_SERVICE_SLUG_MARKERS = (
    "dich-vu-",
    "goi-kham-",
    "goi-tam-soat-",
    "san-pham-",
    "giai-phap-",
)
_SPECIALTY_QUERY_SYNONYMS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("chuyen-khoa-kham-nhi", ("tre em", "tre nho", "be ", "cho be", "hoc sinh", "nhi khoa", "so sinh", "nhi dong")),
    ("chuyen-khoa-kham-mat", ("thi luc", "nhan khoa", "khuc xa", "can thi", "loan thi", "kham mat", "mat ")),
    ("chuyen-khoa-kham-tai-mui-hong", ("tai mui hong", "viem hong", "viem tai", "viem xoang")),
    ("chuyen-khoa-kham-rang-ham-mat", ("rang ham mat", "sau rang", "nha khoa")),
    ("chuyen-khoa-xet-nghiem", ("xet nghiem", "cong thuc mau", "nuoc tieu", "hbsab", "dong mau", "sinh hoa")),
    ("chuyen-khoa-chan-doan-hinh-anh", ("sieu am", "chup ct", "chup mri", "x quang", "chan doan hinh anh")),
    ("chuyen-khoa-noi-soi-tieu-hoa", ("noi soi", "da day", "dai trang", "tieu hoa", "hp")),
    ("chuyen-khoa-kham-noi-tong-quat", ("noi tong quat", "noi da khoa", "kham tong quat", "suc khoe tong quat")),
    ("chuyen-khoa-kham-gan-mat-tuy", ("gan nhiem mo", "viem gan", "men gan", "gan mat")),
    ("chuyen-khoa-kham-noi-tiet-dai-thao-duong", ("noi tiet", "duong huyet", "dai thao duong", "tuyen giap")),
    ("chuyen-khoa-tam-soat-tim-mach-dot-quy", ("tim mach", "huyet ap", "dot quy", "dien tim", "mo mau")),
    ("chuyen-khoa-tam-soat-ung-thu", ("tam soat ung thu", "ung thu", "khoi u")),
    ("chuyen-khoa-vitamin-vi-chat", ("vitamin", "vi chat", "thieu sat", "thieu canxi", "dinh duong")),
    ("chuyen-khoa-kham-phu-san", ("phu san", "san khoa", "thai ky", "phu khoa", "tien hon nhan")),
    ("chuyen-khoa-kham-co-xuong-khop", ("xuong khop", "loang xuong", "cot song", "thoai hoa")),
    ("chuyen-khoa-kham-da-lieu", ("da lieu", "viem da", "di ung da")),
)
_BUSINESS_AUDIENCE_MARKERS = ("doanh nghiep", "cong ty", "nhan vien", "nguoi lao dong", "corporate", "employee")
_VN_STOPWORDS = frozenset({
    "va", "cua", "cho", "tai", "khi", "nao", "nhung", "cac", "voi", "trong", "mot",
    "nhu", "the", "la", "gi", "co", "khong", "nen", "can", "bi", "duoc", "ve", "tu",
    "den", "hay", "hoac", "theo", "ban", "nguoi", "bai", "viet", "chi", "tiet",
    "ha", "noi", "nam", "moi", "nhat", "hien", "nay", "de", "bao", "nhieu", "o", "dau",
})


def _url_slug(raw_url: str) -> str:
    parsed = urlsplit(raw_url.strip())
    segments = [s.lower() for s in parsed.path.split("/") if s]
    return segments[-1] if segments else ""


def _url_path_lower(raw_url: str) -> str:
    return urlsplit(raw_url.strip()).path.lower().strip("/")


def _is_structural_url(raw_url: str) -> bool:
    path = _url_path_lower(raw_url)
    if not path:
        return True
    slug = _url_slug(raw_url)
    if slug in _STRUCTURAL_EXACT_SLUGS or path in _STRUCTURAL_EXACT_SLUGS:
        return True
    if any(slug.startswith(p) for p in _STRUCTURAL_PREFIXES):
        return True
    if path.startswith("tin-tuc/") and path.count("/") == 1:
        return True
    return False


def is_specialty_url(raw_url: str) -> bool:
    """Return True when a URL represents a medical specialty page (trang chuyên khoa)."""
    if not raw_url or _is_structural_url(raw_url):
        return False
    slug = _url_slug(raw_url)
    path = _url_path_lower(raw_url)
    if any(slug.startswith(marker) for marker in _SPECIALTY_SLUG_MARKERS):
        return True
    if path.startswith("chuyen-khoa/") and "/" in path:
        return True
    return False


def is_service_url(raw_url: str, *, page_type: str = "") -> bool:
    """Return True when a URL represents a service/package landing page (trang dịch vụ)."""
    if not raw_url or _is_structural_url(raw_url) or is_specialty_url(raw_url):
        return False
    if page_type == "SERVICE_PRODUCT_PAGE":
        return True
    slug = _url_slug(raw_url)
    path = _url_path_lower(raw_url)
    if any(slug.startswith(marker) for marker in _SERVICE_SLUG_MARKERS):
        return True
    if path.startswith(("dich-vu/", "goi-kham/", "tam-soat/")) and "/" in path:
        return True
    return False


def is_service_or_specialty_url(raw_url: str, *, page_type: str = "") -> bool:
    """Return True when a URL represents either a specialty or a service/product landing page."""
    return is_specialty_url(raw_url) or is_service_url(raw_url, page_type=page_type)


def classify_internal_link_category(link: dict[str, Any]) -> str:
    """Classify a link directive into `SPECIALTY`, `SERVICE`, or `RELATED_ARTICLE`."""
    explicit_cat = str(link.get("link_category") or "").strip().upper()
    if explicit_cat in ("SPECIALTY", "SERVICE", "RELATED_ARTICLE"):
        return explicit_cat
    explicit_type = str(link.get("link_type") or "").strip().upper()
    if explicit_type == "SPECIALTY":
        return "SPECIALTY"
    if explicit_type == "SERVICE":
        return "SERVICE"
    url = str(link.get("target_url") or "")
    if is_specialty_url(url):
        return "SPECIALTY"
    if is_service_url(url, page_type=str(link.get("target_page_type") or "")):
        return "SERVICE"
    if explicit_type == "SERVICE_OR_SPECIALTY":
        return "SERVICE"
    return "RELATED_ARTICLE"


def is_service_or_specialty_link(link: dict[str, Any]) -> bool:
    """Return True when an internal link directive points to a specialty or service page."""
    return classify_internal_link_category(link) in ("SPECIALTY", "SERVICE")


def _strip_brand_suffix(text: str) -> str:
    cleaned = re.sub(r"\s*[\|]\s*[^|]+$", "", text.strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -–—|:")
    return cleaned


def _build_inventory_anchor_texts(page: InventoryURL) -> list[str]:
    anchors: list[str] = []
    # Prefer natural mixed-case title when h1 is ALL-CAPS (common on Vietnamese landing pages)
    candidates = [page.h1, page.title]
    if page.h1 and page.h1.isupper() and page.title and not page.title.isupper():
        candidates = [page.title, page.h1]
    for raw in candidates:
        if not raw:
            continue
        cleaned = _strip_brand_suffix(raw)
        if not cleaned:
            continue
        if cleaned.isupper():
            cleaned = cleaned.capitalize()
        if len(cleaned) > 72 and ":" in cleaned:
            short = cleaned.split(":", 1)[0].strip()
            if len(short) >= 8:
                cleaned = short
        if cleaned and cleaned not in anchors:
            anchors.append(cleaned)
        stripped_prefix = re.sub(
            r"^(Chuyên khoa|Dịch vụ|Gói khám|Gói tầm soát)\s+",
            "",
            cleaned,
            flags=re.IGNORECASE,
        ).strip()
        if (
            stripped_prefix
            and stripped_prefix != cleaned
            and len(stripped_prefix) >= 6
            and stripped_prefix not in anchors
        ):
            anchors.append(stripped_prefix)
    if not anchors:
        slug_anchor = _url_slug(page.url).replace("-", " ").strip()
        if slug_anchor:
            anchors.append(slug_anchor)
    return anchors[:3]


def _service_anchor_aliases(link: dict[str, Any]) -> list[str]:
    """Remove only known title wrappers; retain the complete service's subject/scope."""
    if not is_service_or_specialty_link(link):
        return list(link.get("anchor_texts") or [])
    aliases: list[str] = []
    host_brand = _extract_host(str(link.get("target_url") or "")).split(".")[0]
    for raw in [link.get("target_h1"), link.get("target_title"), *(link.get("anchor_texts") or [])]:
        if not raw:
            continue
        text = _strip_brand_suffix(str(raw))
        if host_brand:
            text = re.sub(rf"\s*[-–—]\s*{re.escape(host_brand)}\s*$", "", text, flags=re.I)
        # Location and brand are optional title suffixes; audience/procedure words stay intact.
        text = re.sub(r"\s+tại\s+(?:Hà Nội|TP\.?\s*HCM|Thành phố Hồ Chí Minh)\s*$", "", text, flags=re.I)
        variants = [text]
        if re.match(r"^chuyên khoa\s+", text, flags=re.I):
            variants.append(re.sub(r"^chuyên\s+", "", text, flags=re.I))
        core = re.sub(r"^(?:chuyên khoa|khoa|dịch vụ)\s+", "", text, flags=re.I)
        variants.append(core)
        for variant in variants:
            if variant and not anchor_problem(variant) and variant not in aliases:
                aliases.append(variant)
    return list(dict.fromkeys([*(link.get("anchor_texts") or []), *aliases]))


def _content_tokens(text: str) -> set[str]:
    folded = strip_vietnamese_accents(text.lower())
    return {
        tok
        for tok in re.findall(r"[a-z0-9]+", folded)
        if len(tok) >= 2 and tok not in _VN_STOPWORDS
    }


def _matches_negative_scope(text: str, negative_scope: list[str] | None) -> bool:
    if not negative_scope:
        return False
    folded = strip_vietnamese_accents(text.lower())
    for term in negative_scope:
        norm_term = strip_vietnamese_accents(term.strip().lower())
        if norm_term and norm_term in folded:
            return True
    return False


def enrich_internal_link_candidates(
    existing_links: list[dict[str, Any]],
    *,
    workspace_dir: Path,
    project_id: str,
    project_domain: str,
    query_text: str,
    excluded_urls: set[str],
    negative_scope: list[str] | None = None,
    target_pool_size: int = 10,
    min_service_candidates: int = 3,
    min_specialty_candidates: int = 3,
) -> list[dict[str, Any]]:
    """Rank contextual candidates, ensuring specialty, service, and related articles stay represented."""
    from src.core.strategy_reconciliation import checked_artifact, same_site

    excluded = {normalize_url(urljoin(project_domain, u)) for u in excluded_urls if u}
    inventory = checked_artifact(
        InventoryArtifact, workspace_dir, "01_inventory.json", project_id, project_domain
    )
    roadmap = checked_artifact(
        RoadmapArtifact, workspace_dir, "06_roadmap_and_links.json", project_id, project_domain,
    )
    service_page_urls = {
        normalize_url(node.target_url)
        for node in roadmap.nodes
        if node.page_type == "SERVICE_PRODUCT_PAGE" and node.target_url
    } if roadmap else set()
    pages = {normalize_url(p.url): p for p in inventory.urls} if inventory else {}
    candidates: dict[str, dict[str, Any]] = {}
    for raw in existing_links:
        url = str(raw.get("target_url") or "").strip()
        if url:
            candidates.setdefault(normalize_url(urljoin(project_domain, url)), dict(raw))
    for norm, page in pages.items():
        candidates.setdefault(norm, {"target_url": page.url, "anchor_texts": _build_inventory_anchor_texts(page)})

    ranked: list[tuple[float, dict[str, Any]]] = []
    prepared: list[tuple[dict[str, Any], str]] = []
    for norm, item in candidates.items():
        url = str(item.get("target_url") or "")
        if norm in excluded or not same_site(urljoin(project_domain, url), project_domain) or _is_structural_url(url):
            continue
        page = pages.get(norm)
        if page is not None:
            if not page.is_indexable_live:
                continue
            item.update(target_url=page.url, target_title=page.title or "", target_h1=page.h1 or "")
            # Replace stale/shortened brief anchors with descriptive titles from inventory.
            item["anchor_texts"] = list(dict.fromkeys([
                *_build_inventory_anchor_texts(page), *(item.get("anchor_texts") or []),
            ]))
        text = target_description(item)
        if _matches_negative_scope(text, negative_scope):
            continue
        if norm in service_page_urls:
            item["target_page_type"] = "SERVICE_PRODUCT_PAGE"
        category = classify_internal_link_category(item)
        item["link_category"] = category
        item["link_type"] = (
            "SERVICE_OR_SPECIALTY"
            if category in ("SPECIALTY", "SERVICE")
            else (item.get("link_type") or "CONTEXTUAL_RELATED")
        )
        item["anchor_texts"] = _service_anchor_aliases(item)
        item["target_evidence"] = "inventory_metadata" if page else "brief_metadata"
        prepared.append((item, text))

    # Compute the query vector once, rather than once per inventory page.
    primary = query_text.splitlines()[0] if query_text else ""
    query_folded = f" {strip_vietnamese_accents(query_text.lower())} "
    primary_folded = f" {strip_vietnamese_accents(primary.lower())} "
    query_has_business = any(f" {m} " in query_folded for m in _BUSINESS_AUDIENCE_MARKERS)
    query_tokens = _content_tokens(primary)
    passages = [_content_tokens(p) for p in re.split(r"\n+", query_text) if p.strip()]
    vectors = build_lexical_vectors([primary, *(text for _, text in prepared)], dim=128)
    for (item, text), vector in zip(prepared, vectors[1:]):
        target_folded = f" {strip_vietnamese_accents(text.lower())} "
        # Do not waste candidate slots on corporate/employee pages for non-business articles.
        if not query_has_business and any(f" {m} " in target_folded for m in _BUSINESS_AUDIENCE_MARKERS):
            continue
        tokens = _content_tokens(text)
        overlap = len(query_tokens & tokens) / max(1, len(query_tokens | tokens))
        passage_score = max(
            (len(tokens & passage) / max(1, len(tokens | passage)) for passage in passages),
            default=0.0,
        )
        score = 0.55 * cosine_similarity(vectors[0], vector) + 0.30 * overlap + 0.15 * passage_score
        slug = _url_slug(str(item.get("target_url") or ""))
        for target_slug, triggers in _SPECIALTY_QUERY_SYNONYMS:
            if slug == target_slug:
                if any(t in primary_folded for t in triggers):
                    score = max(score, 0.45) + 0.20
                elif any(t in query_folded for t in triggers):
                    score = max(score, 0.28) + 0.10
                break
        if item.get("relocate_from_pre_h2"):
            score = max(score, 0.25)
        if _find_natural_phrase_match(query_text, item.get("anchor_texts") or []) is not None:
            # A clear phrase in a specific paragraph must remain eligible even when
            # it differs from the article's broader main keyword.
            score = max(score, 0.12)
        if score < 0.08:
            continue
        ranked.append((score, item))

    # Use saved article text when available; never crawl or call AI for candidate metadata.
    summaries: dict[str, str] = {}
    for file in (workspace_dir / "08_articles").glob("*/final_payload.json"):
        try:
            payload = json.loads(file.read_text(encoding="utf-8"))
            if payload.get("project_id") != project_id or not payload.get("target_url"):
                continue
            text = str(payload.get("markdown_content") or "")
            text = _MD_LINK_RE.sub(lambda m: m.group(1), text)
            summaries[normalize_url(payload["target_url"])] = text[:900]
        except (OSError, ValueError, TypeError):
            continue
    ranked.sort(key=lambda pair: (-pair[0], str(pair[1]["target_url"])))
    result = [item for _, item in ranked[:target_pool_size]]

    # Reserve balanced slots across all 3 buckets: specialty, service, and related cluster articles.
    min_related_candidates = max(0, target_pool_size - min_specialty_candidates - min_service_candidates)

    def _reserve_category(category: str, limit: int, evict_categories: tuple[str, ...]) -> None:
        cat_items = [item for _, item in ranked if item.get("link_category") == category]
        for candidate in cat_items[:min(limit, target_pool_size)]:
            if candidate in result:
                continue
            if len(result) >= target_pool_size:
                replace_idx = next(
                    (
                        i
                        for i in range(len(result) - 1, -1, -1)
                        if result[i].get("link_category") in evict_categories
                    ),
                    None,
                )
                if replace_idx is None:
                    break
                result.pop(replace_idx)
            result.append(candidate)

    _reserve_category("SPECIALTY", min_specialty_candidates, ("RELATED_ARTICLE",))
    _reserve_category("SERVICE", min_service_candidates, ("RELATED_ARTICLE",))
    # Also guarantee related cluster articles are never crowded out by too many specialty matches.
    related_in_result = sum(1 for x in result if x.get("link_category") == "RELATED_ARTICLE")
    if related_in_result < min_related_candidates:
        related_ranked = [item for _, item in ranked if item.get("link_category") == "RELATED_ARTICLE"]
        for rel in related_ranked[:min_related_candidates]:
            if rel in result:
                continue
            if len(result) >= target_pool_size:
                # Evict lowest-ranked excess SPECIALTY or SERVICE beyond its reserved minimum
                sp_count = sum(1 for x in result if x.get("link_category") == "SPECIALTY")
                sv_count = sum(1 for x in result if x.get("link_category") == "SERVICE")
                evict_idx = next(
                    (
                        i
                        for i in range(len(result) - 1, -1, -1)
                        if (result[i].get("link_category") == "SPECIALTY" and sp_count > min_specialty_candidates)
                        or (result[i].get("link_category") == "SERVICE" and sv_count > min_service_candidates)
                    ),
                    None,
                )
                if evict_idx is None:
                    break
                result.pop(evict_idx)
            result.append(rel)

    for item in result:
        summary = summaries.get(normalize_url(item["target_url"]))
        if summary:
            item["target_summary"] = summary
            item["target_evidence"] = "inventory_and_saved_content"
    return result


def _build_allowed_url_map(allowed_links: list[dict[str, Any]]) -> dict[str, str]:
    """Map normalized URL -> canonical target_url from Brief whitelist."""
    allowed: dict[str, str] = {}
    for item in allowed_links:
        raw_url = str(item.get("target_url") or "").strip()
        if not raw_url:
            continue
        norm = normalize_url(raw_url)
        allowed[norm] = raw_url
        allowed[raw_url.rstrip("/")] = raw_url
    return allowed


def _is_external_url(raw_url: str, project_domain: str) -> bool:
    """Return True when `raw_url` is an http(s) URL pointing to a host other than `project_domain`."""
    if not project_domain:
        return False
    parsed = urlsplit(raw_url.strip())
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return False
    proj_host = (urlsplit(project_domain.strip()).hostname or "").lower().removeprefix("www.")
    url_host = parsed.hostname.lower().removeprefix("www.")
    return bool(proj_host and url_host and url_host != proj_host)


def _extract_host(raw: str) -> str:
    text = (raw or "").strip().lower()
    if not text:
        return ""
    if "://" not in text:
        text = f"https://{text}"
    return (urlsplit(text).hostname or "").lower().removeprefix("www.")


def _check_urls_http_200(
    urls: list[str],
    *,
    http_status_checker: Callable[[str], int] | None = None,
    timeout_seconds: float = 6.0,
) -> dict[str, int]:
    """Verify URLs return live HTTP 200 (parallelized, SSRF-safe)."""
    unique_urls = list(dict.fromkeys(u.strip() for u in urls if u and u.strip()))
    if not unique_urls:
        return {}
    if http_status_checker is None:
        from src.stages.stage19_qa_deterministic import _default_live_head_check

        def checker(target: str) -> int:
            return _default_live_head_check(target, timeout_seconds=timeout_seconds)
    else:
        checker = http_status_checker

    results: dict[str, int] = {}
    if len(unique_urls) == 1:
        u = unique_urls[0]
        try:
            results[u] = int(checker(u))
        except Exception:
            results[u] = 0
        return results

    with ThreadPoolExecutor(max_workers=min(6, len(unique_urls))) as pool:
        futures = {pool.submit(checker, u): u for u in unique_urls}
        for fut, u in futures.items():
            try:
                results[u] = int(fut.result())
            except Exception:
                results[u] = 0
    return results


def _extract_and_strip_pre_h2_links(
    markdown_text: str,
    project_domain: str,
    *,
    excluded_urls: set[str] | None = None,
) -> tuple[str, list[dict[str, str]], list[str]]:
    """Strip ALL links before the first `## ` heading and collect internal links to relocate post-H2."""
    excluded = {normalize_url(urljoin(project_domain, u)) for u in (excluded_urls or set()) if u}
    relocated: list[dict[str, str]] = []
    violations: list[str] = []
    seen_h2 = False
    out_lines: list[str] = []

    for line in markdown_text.splitlines(keepends=True):
        heading_match = re.match(r"^\s*(#{1,6})\s+(.+)", line)
        if heading_match and len(heading_match[1]) == 2:
            seen_h2 = True
        if seen_h2:
            out_lines.append(line)
            continue

        def _strip_pre_h2(match: re.Match[str]) -> str:
            anchor = match.group(1)
            raw_url = match.group(2).strip()
            resolved = urljoin(project_domain, raw_url)
            if _is_external_url(resolved, project_domain):
                violations.append(f"removed_pre_h2_external_link:{raw_url}")
                return anchor.strip()
            norm = normalize_url(resolved)
            violations.append(f"relocated_pre_h2_internal_link:{raw_url}")
            if norm not in excluded and not is_contact_homepage_link(raw_url, line, project_domain):
                relocated.append({"target_url": resolved, "original_anchor": anchor.strip()})
            return anchor.strip()

        out_lines.append(_MD_LINK_RE.sub(_strip_pre_h2, line))

    return "".join(out_lines), relocated, violations


def verify_and_sanitize_internal_links(
    markdown_text: str,
    allowed_links: list[dict[str, Any]],
    *,
    project_domain: str = "",
    allowed_external_urls: set[str] | None = None,
    blocked_external_domains: set[str] | None = None,
    max_internal_links: int | None = _MAX_INTERNAL_LINKS,
    excluded_urls: set[str] | None = None,
) -> tuple[str, list[str], list[str]]:
    """Preserve prose/citations/footer contact homepage link; strictly enforce SEO internal link rules."""
    def key(url: str) -> str:
        return normalize_url(urljoin(project_domain, url))

    cleaned_notes_md, removed_notes = strip_editorial_link_notes(markdown_text)
    directives = {key(str(item["target_url"])): item for item in allowed_links if item.get("target_url")}
    excluded = {key(u) for u in (excluded_urls or set()) if u}
    external_whitelist = (
        {canonical_source_url(u) for u in allowed_external_urls}
        if allowed_external_urls is not None
        else None
    )
    blocked_hosts = {_extract_host(d) for d in (blocked_external_domains or set()) if _extract_host(d)}
    verified: list[str] = []
    seen_urls: set[str] = set()
    seen_anchors: dict[str, str] = {}
    violations: list[str] = [f"removed_editorial_link_note:{note[:60]}" for note in removed_notes]
    seen_h2 = False
    heading = ""
    output: list[str] = []
    for block in re.split(r"(\n[ \t]*\n)", cleaned_notes_md):
        if not block.strip():
            output.append(block)
            continue
        kept_in_paragraph = 0
        lines: list[str] = []
        for line in block.splitlines(keepends=True):
            heading_match = re.match(r"^\s*(#{1,6})\s+(.+)", line)
            if heading_match:
                if len(heading_match[1]) == 2:
                    seen_h2 = True
                heading = heading_match[2]

            def validate(match: re.Match[str]) -> str:
                nonlocal kept_in_paragraph
                raw_anchor, raw_url = match.group(1), match.group(2).strip()
                leading_ws = raw_anchor[: len(raw_anchor) - len(raw_anchor.lstrip())]
                trailing_ws = raw_anchor[len(raw_anchor.rstrip()) :]
                anchor = raw_anchor.strip()
                resolved = urljoin(project_domain, raw_url)
                norm = key(raw_url)
                issue = ""
                if heading_match:
                    issue = "heading_link"
                elif not seen_h2:
                    issue = (
                        "pre_h2_external_link"
                        if _is_external_url(resolved, project_domain)
                        else "pre_h2_internal_link"
                    )
                elif _is_external_url(resolved, project_domain):
                    host = _extract_host(resolved)
                    if any(host == h or host.endswith("." + h) for h in blocked_hosts):
                        issue = "competitor_external_url"
                    elif external_whitelist is not None and canonical_source_url(resolved) not in external_whitelist:
                        issue = "unverified_external_url"
                    else:
                        if leading_ws or trailing_ws:
                            return f"{leading_ws}[{anchor}]({raw_url}){trailing_ws}"
                        return match.group(0)
                elif is_contact_homepage_link(raw_url, block, project_domain, heading=heading):
                    # Preserve footer contact block homepage link and exclude from SEO link counts.
                    if leading_ws or trailing_ws:
                        return f"{leading_ws}[{anchor}]({raw_url}){trailing_ws}"
                    return match.group(0)
                elif norm in excluded:
                    issue = "self_or_excluded_url"
                elif norm not in directives:
                    issue = "hallucinated_url"
                elif norm in seen_urls:
                    issue = "duplicate_internal_url"
                elif normalize_anchor(anchor) in seen_anchors and seen_anchors[normalize_anchor(anchor)] != norm:
                    issue = "duplicate_anchor"
                elif kept_in_paragraph:
                    issue = "same_paragraph_internal_link"
                elif max_internal_links is not None and len(verified) >= max_internal_links:
                    issue = "excess_internal_link"
                else:
                    issue = anchor_problem(anchor) or context_problem(anchor, directives[norm], block, heading)
                if issue:
                    violations.append(f"removed_{issue}:{raw_url}")
                    return raw_anchor
                canonical = str(directives[norm]["target_url"])
                seen_urls.add(norm)
                seen_anchors[normalize_anchor(anchor)] = norm
                kept_in_paragraph += 1
                verified.append(canonical)
                return f"{leading_ws}[{anchor}]({canonical}){trailing_ws}"

            lines.append(_MD_LINK_RE.sub(validate, line))
        output.append("".join(lines))
    return "".join(output).rstrip() + "\n", verified, violations


def _find_eligible_post_h2_blocks(blocks: list[str]) -> list[tuple[int, str]]:
    """Return `(block_idx, parent_heading)` for eligible prose paragraphs strictly after the first H2."""
    seen_first_h2 = False
    in_excluded_section = False
    current_heading = ""
    eligible: list[tuple[int, str]] = []

    for idx, blk in enumerate(blocks):
        stripped = blk.lstrip()
        first = stripped.splitlines()[0] if stripped else ""
        if first.startswith("## "):
            seen_first_h2 = True
            current_heading = first[3:].strip()
            folded_h2 = strip_vietnamese_accents(first)
            if (
                "cau hoi thuong gap" in folded_h2
                or "faq" in folded_h2
                or "tai lieu tham khao" in folded_h2
                or "nguon tham khao" in folded_h2
                or "thong tin lien he" in folded_h2
            ):
                in_excluded_section = True
            else:
                in_excluded_section = False
            continue
        if first.startswith("### "):
            current_heading = first[4:].strip()
            continue
        if not seen_first_h2 or in_excluded_section:
            continue
        if (
            not first
            or first.startswith(("#", "|", ">", "- ", "* ", "+ ", "```", "![", "<!--"))
            or re.match(r"^\d+\.\s+", first)
            or "[CẦN BỔ SUNG:" in blk
        ):
            continue
        folded_blk = strip_vietnamese_accents(blk.lower())
        if (
            "thong tin lien he" in folded_blk
            or ("hotline:" in folded_blk and "website:" in folded_blk)
            or "chi mang tinh tham khao, khong thay the chan doan" in folded_blk
        ):
            continue
        if len(blk.split()) >= 4:
            eligible.append((idx, current_heading))

    return eligible


def _find_natural_phrase_match(blk_text: str, anchors: list[str]) -> str | None:
    """Only match a full descriptive suggestion; never cut generic sub-phrases."""
    for anchor in sorted(anchors, key=len, reverse=True):
        clean_anchor = anchor.strip()
        if not clean_anchor or anchor_problem(clean_anchor) or len(_content_tokens(clean_anchor)) < 2:
            continue
        protected = [m.span() for m in re.finditer(r"!?\[[^\]]*\]\([^)]+\)|<[^>]+>", blk_text)]
        for match in re.finditer(rf"(?<![\w\[])({re.escape(clean_anchor)})(?![\w\]])", blk_text, flags=re.I):
            if not any(start < match.end() and end > match.start() for start, end in protected):
                return match.group(0)
    return None


def _count_prose_words_fast(markdown_text: str) -> int:
    try:
        from src.stages.stage9_drafting_geo import count_markdown_words

        return count_markdown_words(markdown_text)
    except Exception:
        return len(markdown_text.split())


def _inject_links_deterministically(
    markdown_text: str,
    allowed_links: list[dict[str, Any]],
    *,
    existing_urls: set[str] | None = None,
    min_links: int = 0,  # Compatibility only; never forces bad/mismatched links.
    max_links: int = _MAX_INTERNAL_LINKS,
    max_words: int | None = None,
    decisions: list[dict[str, Any]] | None = None,
    project_domain: str = "",
) -> str:
    """Fail closed: wrap full matching phrases, spreading links across H2/H3 sections and 1+1+2 structure."""
    blocks = re.split(r"\n{2,}", markdown_text.strip())
    eligible = _find_eligible_post_h2_blocks(blocks)
    heading_by_block = {idx: heading for idx, heading in eligible}
    directives_by_norm = {
        normalize_url(urljoin(project_domain, str(item["target_url"]))): item
        for item in allowed_links
        if item.get("target_url")
    }
    used_urls = {normalize_url(urljoin(project_domain, u)) for u in (existing_urls or set()) if u}
    used_anchors: set[str] = set()
    used_blocks: set[int] = set()
    used_sections: set[str] = set()
    category_counts: dict[str, int] = {"SPECIALTY": 0, "SERVICE": 0, "RELATED_ARTICLE": 0}
    for u in used_urls:
        cat = classify_internal_link_category(directives_by_norm.get(u, {"target_url": u}))
        category_counts[cat] = category_counts.get(cat, 0) + 1
    for idx, block in enumerate(blocks):
        for match in _MD_LINK_RE.finditer(block):
            resolved = urljoin(project_domain, match.group(2))
            if _is_external_url(resolved, project_domain):
                continue
            if is_contact_homepage_link(match.group(2), block, project_domain, heading=heading_by_block.get(idx, "")):
                continue
            used_anchors.add(normalize_anchor(match.group(1)))
            used_blocks.add(idx)
            sec = normalize_anchor(heading_by_block.get(idx, ""))
            if sec:
                used_sections.add(sec)

    candidates: list[tuple[float, int, str, str, dict[str, Any]]] = []
    for item in allowed_links:
        url = str(item.get("target_url") or "")
        norm = normalize_url(urljoin(project_domain, url)) if url else ""
        if not url or norm in used_urls:
            continue
        reasons: set[str] = set()
        for idx, heading in eligible:
            if idx in used_blocks:
                continue
            phrase = _find_natural_phrase_match(blocks[idx], _service_anchor_aliases(item))
            problem = (
                "no_full_descriptive_phrase"
                if phrase is None
                else anchor_problem(phrase) or context_problem(phrase, item, blocks[idx], heading)
            )
            if problem:
                reasons.add(problem)
                continue
            tokens = _content_tokens(f"{heading} {blocks[idx]}")
            target_tokens = _content_tokens(target_description(item))
            score = len(tokens & target_tokens) / max(1, len(target_tokens)) + 0.1 * len(_content_tokens(phrase))
            if item.get("relocate_from_pre_h2"):
                score += 0.25
            candidates.append((score, idx, normalize_anchor(heading), phrase, item))
        if decisions is not None and reasons:
            decisions.append({"url": url, "reasons": sorted(reasons)})

    def _select_best(allowed_categories: set[str] | None = None) -> bool:
        if len(used_urls) >= max_links:
            return False
        best_choice: tuple[int, float, int, str, str, dict[str, Any]] | None = None
        for score, idx, sec_key, phrase, item in candidates:
            url = str(item["target_url"])
            norm = normalize_url(urljoin(project_domain, url))
            cat = classify_internal_link_category(item)
            if allowed_categories is not None and cat not in allowed_categories:
                continue
            if idx in used_blocks or norm in used_urls or normalize_anchor(phrase) in used_anchors:
                continue
            # Prefer unused H2/H3 sections first to distribute links evenly across the article.
            spread_rank = 1 if (sec_key and sec_key not in used_sections) else 0
            choice = (spread_rank, score, -idx, sec_key, phrase, item)
            if best_choice is None or choice[:3] > best_choice[:3]:
                best_choice = choice
        if best_choice is None:
            return False
        _, _, neg_idx, sec_key, phrase, item = best_choice
        idx = -neg_idx
        url = str(item["target_url"])
        norm = normalize_url(urljoin(project_domain, url))
        pattern = rf"(?<![\w\[])({re.escape(phrase)})(?![\w\]])"
        protected = [m.span() for m in re.finditer(r"!?\[[^\]]*\]\([^)]+\)|<[^>]+>", blocks[idx])]
        found = next(
            (
                m
                for m in re.finditer(pattern, blocks[idx])
                if not any(start < m.end() and end > m.start() for start, end in protected)
            ),
            None,
        )
        if found is None:
            return False
        matched_text = found.group(0).strip()
        blocks[idx] = blocks[idx][: found.start()] + f"[{matched_text}]({url})" + blocks[idx][found.end() :]
        used_blocks.add(idx)
        used_urls.add(norm)
        used_anchors.add(normalize_anchor(matched_text))
        if sec_key:
            used_sections.add(sec_key)
        cat = classify_internal_link_category(item)
        category_counts[cat] = category_counts.get(cat, 0) + 1
        return True

    # Phase 1: Fill recommended 4-link structure: 1 specialty + 1 service + 2 related articles
    if category_counts["SPECIALTY"] == 0:
        _select_best({"SPECIALTY"})
    if category_counts["SERVICE"] == 0:
        _select_best({"SERVICE"})
    while category_counts["RELATED_ARTICLE"] < 2 and len(used_urls) < max_links:
        if not _select_best({"RELATED_ARTICLE"}):
            break
    # Phase 2: Fill remaining slots up to max_links (4-5) with the highest-relevance spread matches
    while len(used_urls) < max_links:
        if not _select_best(None):
            break

    return "\n\n".join(blocks).strip() + "\n"


def ensure_required_service_link(
    markdown_text: str,
    allowed_links: list[dict[str, Any]],
    *,
    project_domain: str,
    verified_urls: list[str],
    decisions: list[dict[str, Any]] | None = None,
) -> str:
    """Fill missing specialty and service slots when natural matches exist; replace optional link only if needed."""
    def _ensure_bucket(
        text: str,
        current_urls: list[str],
        bucket_items: list[dict[str, Any]],
        protected_norms: set[str],
    ) -> tuple[str, list[str]]:
        if not bucket_items:
            return text, current_urls
        bucket_norms = {
            normalize_url(urljoin(project_domain, str(item["target_url"])))
            for item in bucket_items
            if item.get("target_url")
        }
        if any(normalize_url(urljoin(project_domain, u)) in bucket_norms for u in current_urls):
            return text, current_urls

        def attempt(src: str, urls: list[str]) -> tuple[str, list[str]] | None:
            result = _inject_links_deterministically(
                src,
                bucket_items,
                existing_urls=set(urls),
                max_links=min(_MAX_INTERNAL_LINKS, len(urls) + 1),
                decisions=decisions,
                project_domain=project_domain,
            )
            found_url = next(
                (
                    m.group(2)
                    for m in _MD_LINK_RE.finditer(result)
                    if normalize_url(urljoin(project_domain, m.group(2))) in bucket_norms
                ),
                None,
            )
            if found_url is not None:
                return result, [*urls, found_url]
            return None

        inserted = attempt(text, current_urls)
        if inserted is not None:
            return inserted
        # A specialty/service phrase may share a paragraph with an optional related link,
        # or all 5 slots may already be taken. Try removing one optional related link in a copy.
        for match in reversed(list(_MD_LINK_RE.finditer(text))):
            resolved = urljoin(project_domain, match.group(2))
            if _is_external_url(resolved, project_domain):
                continue
            norm = normalize_url(resolved)
            if norm in bucket_norms or norm in protected_norms:
                continue
            candidate = text[: match.start()] + match.group(1) + text[match.end() :]
            remaining = [u for u in current_urls if normalize_url(urljoin(project_domain, u)) != norm]
            inserted = attempt(candidate, remaining)
            if inserted is not None:
                return inserted
        return text, current_urls

    specialties = [item for item in allowed_links if classify_internal_link_category(item) == "SPECIALTY"]
    services = [item for item in allowed_links if classify_internal_link_category(item) == "SERVICE"]
    specialty_norms = {normalize_url(urljoin(project_domain, str(i["target_url"]))) for i in specialties if i.get("target_url")}
    service_norms = {normalize_url(urljoin(project_domain, str(i["target_url"]))) for i in services if i.get("target_url")}

    updated_md, updated_urls = _ensure_bucket(markdown_text, list(verified_urls), specialties, service_norms)
    updated_md, updated_urls = _ensure_bucket(updated_md, updated_urls, services, specialty_norms)
    return updated_md


def _apply_llm_link_patches(
    runtime: ContentRuntime,
    brief: ContentBrief,
    draft_markdown: str,
    allowed_links: list[dict[str, Any]],
    *,
    max_words: int | None,
    relocated_pre_h2_links: list[dict[str, str]] | None = None,
    patch_audit: dict[str, Any] | None = None,
) -> tuple[str | None, bool]:
    """Choose contextual patches targeting 4-5 links (1 specialty + 1 service + 2 related)."""
    blocks = re.split(r"\n{2,}", draft_markdown.strip())
    eligible_pairs = _find_eligible_post_h2_blocks(blocks)
    if not eligible_pairs or runtime.ai_router is None:
        return None, False

    proj_dom = runtime.project.domain or brief.target_url or ""
    existing_internal_urls: set[str] = set()
    eligible_without_existing: list[tuple[int, str]] = []
    for idx, heading in eligible_pairs:
        blk_internal = [
            m.group(2).strip()
            for m in _MD_LINK_RE.finditer(blocks[idx])
            if not _is_external_url(urljoin(proj_dom, m.group(2)), proj_dom)
            and not is_contact_homepage_link(m.group(2), blocks[idx], proj_dom, heading=heading)
        ]
        if blk_internal:
            existing_internal_urls.update(normalize_url(urljoin(proj_dom, u)) for u in blk_internal)
        else:
            eligible_without_existing.append((idx, heading))

    remaining_slots = max(0, _MAX_INTERNAL_LINKS - len(existing_internal_urls))
    available_links = [
        item
        for item in allowed_links
        if normalize_url(urljoin(proj_dom, str(item.get("target_url") or ""))) not in existing_internal_urls
    ]
    if remaining_slots == 0 or not eligible_without_existing or not available_links:
        return draft_markdown, True

    eligible_map = {idx: heading for idx, heading in eligible_without_existing}
    paragraphs_payload = [
        {
            "block_id": idx,
            "section_heading": heading,
            "text": blocks[idx],
        }
        for idx, heading in eligible_without_existing
    ]
    max_links = min(remaining_slots, len(available_links), len(eligible_without_existing))
    word_count = _count_prose_words_fast(draft_markdown)
    # Content was already approved in Step 1; allow small contextual wording adjustments even if over target max_words.
    effective_max_words = max(max_words, word_count + 40) if max_words is not None else word_count + 80

    try:
        system_prompt, user_template = load_prompt_template("stage10_link_injector.txt")
        user_prompt = user_template.format(
            max_links=max_links,
            main_keyword=brief.main_keyword,
            word_count=word_count,
            max_words=effective_max_words,
            relocated_pre_h2_json=json.dumps(relocated_pre_h2_links or [], ensure_ascii=False),
            allowed_links_json=json.dumps(available_links, ensure_ascii=False, indent=2),
            eligible_paragraphs_json=json.dumps(paragraphs_payload, ensure_ascii=False, indent=2),
        )
        llm_res, _usage = runtime.ai_router.call_structured_with_usage(
            task_name="stage10_link_injector",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=LinkPatchLLMResponse,
            project_id=runtime.project.id,
            job_id=runtime.job_id,
        )
    except Exception:
        return None, False

    raw_patches = list(getattr(llm_res, "patches", None) or [])
    if patch_audit is not None:
        patch_audit["received"] = len(raw_patches)
        patch_audit["rejections"] = []
    if not raw_patches:
        return draft_markdown, True

    patched_blocks = list(blocks)
    applied = 0
    running_words = word_count
    patched_indices: set[int] = set()
    directives = {normalize_url(urljoin(proj_dom, str(item["target_url"]))): item for item in allowed_links}

    def _reject(idx_val: int, reason: str) -> None:
        if patch_audit is not None:
            patch_audit["rejections"].append({"block_id": idx_val, "reason": reason})

    for patch in raw_patches:
        idx = patch.block_id
        new_text = (patch.updated_paragraph or "").strip()
        if idx not in eligible_map or not new_text or idx in patched_indices:
            _reject(idx, "ineligible_or_duplicate_block")
            continue
        if "\n" in new_text or new_text.startswith(("#", "|", "- ", "* ", ">", "```", "![", "<!--")):
            _reject(idx, "disallowed_block_syntax")
            continue
        if not _MD_LINK_RE.search(new_text):
            _reject(idx, "no_markdown_link")
            continue
        old_text = patched_blocks[idx]
        # Preserve placeholders and any existing external links inside the paragraph
        old_placeholders = set(re.findall(r"\[CẦN BỔ SUNG[^\]]*\]", old_text, flags=re.I))
        if not all(ph in new_text for ph in old_placeholders):
            _reject(idx, "dropped_placeholder")
            continue
        old_ext_urls = {
            m.group(2).strip()
            for m in _MD_LINK_RE.finditer(old_text)
            if _is_external_url(m.group(2).strip(), proj_dom)
        }
        new_ext_urls = {
            m.group(2).strip()
            for m in _MD_LINK_RE.finditer(new_text)
            if _is_external_url(m.group(2).strip(), proj_dom)
        }
        if old_ext_urls != new_ext_urls:
            _reject(idx, "changed_external_urls")
            continue
        old_ext_links = {
            m.group(0)
            for m in _MD_LINK_RE.finditer(old_text)
            if _is_external_url(m.group(2), proj_dom)
        }
        if not old_ext_links.issubset({m.group(0) for m in _MD_LINK_RE.finditer(new_text)}):
            _reject(idx, "altered_external_link")
            continue
        # Check the original paragraph too: AI must not change its audience to justify a link.
        internal_matches = [
            m
            for m in _MD_LINK_RE.finditer(new_text)
            if not _is_external_url(urljoin(proj_dom, m.group(2)), proj_dom)
        ]
        if len(internal_matches) != 1:
            _reject(idx, f"internal_link_count_in_block_{len(internal_matches)}")
            continue
        match = internal_matches[0]
        directive = directives.get(normalize_url(urljoin(proj_dom, match.group(2))))
        if directive is None:
            _reject(idx, f"url_not_in_whitelist:{match.group(2)}")
            continue
        a_prob = anchor_problem(match.group(1))
        if a_prob:
            _reject(idx, f"anchor_problem:{a_prob}")
            continue
        c_prob = context_problem(match.group(1), directive, old_text, eligible_map[idx])
        if c_prob:
            _reject(idx, f"context_problem:{c_prob}")
            continue
        old_words = _count_prose_words_fast(old_text)
        new_words = _count_prose_words_fast(new_text)
        # A link patch may adjust a few words for natural context while retaining facts/names/numbers.
        old_plain = _MD_LINK_RE.sub(lambda m: m.group(1), old_text)
        new_plain = _MD_LINK_RE.sub(lambda m: m.group(1), new_text)
        edits = SequenceMatcher(None, old_plain.split(), new_plain.split(), autojunk=False)
        changed_words = sum(max(b - a, d - c) for op, a, b, c, d in edits.get_opcodes() if op != "equal")
        words = re.findall(r"\b\w+\b", old_plain)
        acronyms = {word for word in words if word.isupper() and len(word) > 1}
        proper_names = {
            word
            for i, word in enumerate(words)
            if word[:1].isupper()
            and not (word.isupper() and len(word) > 1)
            and (
                (i > 0 and words[i - 1][:1].isupper())
                or (i + 1 < len(words) and words[i + 1][:1].isupper())
            )
        }
        new_plain_lower = new_plain.lower()
        if abs(new_words - old_words) > 14 or changed_words > 14 or edits.ratio() < 0.72:
            _reject(idx, f"excessive_rewrite:delta={new_words - old_words},changed={changed_words},ratio={edits.ratio():.2f}")
            continue
        if any(ac not in new_plain for ac in acronyms):
            _reject(idx, "dropped_acronym")
            continue
        if any(name.lower() not in new_plain_lower for name in proper_names):
            _reject(idx, "dropped_proper_name")
            continue
        if re.findall(r"<[^>]+>", old_text) != re.findall(r"<[^>]+>", new_text):
            _reject(idx, "altered_html_tags")
            continue
        if re.findall(r"\d+(?:[.,]\d+)*", old_plain) != re.findall(r"\d+(?:[.,]\d+)*", new_plain):
            _reject(idx, "altered_numbers")
            continue
        if re.findall(r"!\[[^\]]*\]\([^)]+\)", old_text) != re.findall(r"!\[[^\]]*\]\([^)]+\)", new_text):
            _reject(idx, "altered_images")
            continue
        if (running_words - old_words + new_words) > effective_max_words:
            _reject(idx, "exceeded_word_budget")
            continue
        patched_blocks[idx] = new_text
        patched_indices.add(idx)
        running_words = running_words - old_words + new_words
        applied += 1

    if patch_audit is not None:
        patch_audit["applied"] = applied
    if applied == 0:
        return draft_markdown, True

    return "\n\n".join(patched_blocks).strip() + "\n", True


def run_stage10_internal_links(
    runtime: ContentRuntime,
    brief: ContentBrief,
    draft_markdown: str | None = None,
    *,
    required_service_only: bool = False,
    verify_live_http: bool = False,
    http_status_checker: Callable[[str], int] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Insert 4-5 contextual SEO internal links (min 2) post-H2: 1 specialty + 1 service + 2 related."""
    article_dir = runtime.article_dir(brief.slug)
    if draft_markdown is None:
        draft_path = article_dir / ARTIFACT_DRAFT_RAW
        if not draft_path.exists():
            raise FileNotFoundError(f"Stage 9 output not found: {draft_path}")
        draft_markdown = draft_path.read_text(encoding="utf-8")

    source_ctx = runtime.load_source_context()
    voice = runtime.load_brand_voice(source_ctx)
    project_domain = source_ctx.domain or runtime.project.domain or brief.target_url

    excluded_urls = {
        brief.target_url,
        f"{project_domain.rstrip('/')}/{brief.slug}/",
        *(brief.cannibal_urls or []),
    }

    # Pre-clean editorial link notes & extract any pre-H2 links to relocate below H2
    working_md, editorial_notes_removed = strip_editorial_link_notes(draft_markdown)
    working_md, pre_h2_links, pre_h2_violations = _extract_and_strip_pre_h2_links(
        working_md, project_domain, excluded_urls=excluded_urls,
    )

    allowed_links = [dict(item) for item in (brief.internal_links_to_insert or [])]
    allowed_by_norm = {
        normalize_url(urljoin(project_domain, str(item["target_url"]))): item
        for item in allowed_links
        if item.get("target_url")
    }
    for pre in pre_h2_links:
        pre_norm = normalize_url(urljoin(project_domain, pre["target_url"]))
        anchor = pre["original_anchor"]
        if pre_norm in allowed_by_norm:
            allowed_by_norm[pre_norm]["relocate_from_pre_h2"] = True
            if anchor and not anchor_problem(anchor):
                existing_anchors = list(allowed_by_norm[pre_norm].get("anchor_texts") or [])
                if anchor not in existing_anchors:
                    allowed_by_norm[pre_norm]["anchor_texts"] = [anchor, *existing_anchors]
        else:
            # Keep as candidate ONLY if inventory confirms it is a real published page (hydrated below)
            allowed_links.append({
                "target_url": pre["target_url"],
                "anchor_texts": [anchor] if anchor and not anchor_problem(anchor) else [],
                "relocate_from_pre_h2": True,
                "_from_pre_h2_unverified": True,
            })

    h2_headings = " ".join(re.findall(r"^##\s+(.+)$", working_md, flags=re.M))
    prose = _MD_LINK_RE.sub(lambda m: m.group(1), working_md)
    query_text = f"{brief.main_keyword} {' '.join(brief.secondary_keywords)}\n{h2_headings}\n{prose}"
    allowed_links = enrich_internal_link_candidates(
        allowed_links,
        workspace_dir=runtime.workspace_dir,
        project_id=runtime.project.id,
        project_domain=project_domain,
        query_text=query_text,
        excluded_urls=excluded_urls,
        negative_scope=source_ctx.negative_scope,
        target_pool_size=15,
        min_service_candidates=4,
        min_specialty_candidates=4,
    )
    # Never trust an unverified pre-H2 URL unless inventory confirmed it or live HTTP confirms 200
    allowed_links = [
        item
        for item in allowed_links
        if not item.get("_from_pre_h2_unverified")
        or item.get("target_evidence") in ("inventory_metadata", "inventory_and_saved_content")
    ]

    # Live HTTP 200 verification when enabled or custom checker provided
    http_status_map: dict[str, int] = {}
    broken_urls_removed: list[dict[str, Any]] = []
    if (verify_live_http or http_status_checker is not None) and allowed_links:
        urls_to_check = [str(item["target_url"]) for item in allowed_links if item.get("target_url")]
        http_status_map = _check_urls_http_200(urls_to_check, http_status_checker=http_status_checker)
        live_allowed: list[dict[str, Any]] = []
        for item in allowed_links:
            u = str(item.get("target_url") or "")
            status_code = http_status_map.get(u, 0)
            if status_code == 200:
                item["http_status"] = 200
                live_allowed.append(item)
            else:
                broken_urls_removed.append({"url": u, "http_status": status_code})
        allowed_links = live_allowed

    brief.internal_links_to_insert = list(allowed_links)
    brief_json_path = runtime.briefs_dir / f"{brief.slug}_brief.json"
    if brief_json_path.is_file():
        write_json_artifact(brief, brief_json_path)

    # Preserve all valid external citations (including live-search sources added in Stage 9)
    # without counting them as internal links; only block explicit competitor domains.
    competitor_domains = {
        str(d).strip() for d in (source_ctx.competitor_domains or []) if str(d).strip()
    }

    max_allowed_words = (voice.target_word_count_range or brief.target_word_count_range)[1]

    allowed_norms = {normalize_url(urljoin(project_domain, str(i["target_url"]))) for i in allowed_links if i.get("target_url")}
    relocatable_pre_h2 = [
        item for item in pre_h2_links if normalize_url(urljoin(project_domain, item["target_url"])) in allowed_norms
    ]

    # Step 1: Natural contextual patch injection via LLM (strictly post-H2 paragraphs only)
    llm_patch_audit: dict[str, Any] = {}
    candidate_md, used_llm_patches = (
        _apply_llm_link_patches(
            runtime,
            brief,
            working_md,
            allowed_links,
            max_words=max_allowed_words,
            relocated_pre_h2_links=relocatable_pre_h2,
            patch_audit=llm_patch_audit,
        )
        if allowed_links and not required_service_only
        else (working_md, False)
    )
    if candidate_md is None:
        candidate_md = working_md

    # Step 2: Strict deterministic Python verification (blocks pre-H2, heading, hallucinated, duplicate, >max links)
    sanitized_md, verified_urls, violations = verify_and_sanitize_internal_links(
        candidate_md,
        allowed_links,
        project_domain=project_domain,
        allowed_external_urls=None,
        blocked_external_domains=competitor_domains or None,
        max_internal_links=_MAX_INTERNAL_LINKS,
        excluded_urls=excluded_urls,
    )
    violations = [*pre_h2_violations, *violations]
    for broken in broken_urls_removed:
        violations.append(f"removed_non_200_candidate:{broken['url']} (HTTP {broken['http_status']})")

    # Fallback runs if AI was unavailable OR if AI returned patches that were all rejected by guardrails.
    # True AI abstention (patches=[]) is still respected without forcing optional links.
    ai_all_patches_rejected = (
        used_llm_patches
        and llm_patch_audit.get("received", 0) > 0
        and llm_patch_audit.get("applied", 0) == 0
    )
    decisions: list[dict[str, Any]] = []
    if (not used_llm_patches or ai_all_patches_rejected) and not required_service_only:
        fallback_md = _inject_links_deterministically(
            sanitized_md,
            allowed_links,
            existing_urls=set(verified_urls),
            max_links=_MAX_INTERNAL_LINKS,
            decisions=decisions,
            project_domain=project_domain,
        )
        sanitized_md, verified_urls, extra_violations = verify_and_sanitize_internal_links(
            fallback_md,
            allowed_links,
            project_domain=project_domain,
            blocked_external_domains=competitor_domains or None,
            max_internal_links=_MAX_INTERNAL_LINKS,
            excluded_urls=excluded_urls,
        )
        violations.extend(extra_violations)

    # Ensure specialty and service slots are filled when natural matches exist.
    required_md = ensure_required_service_link(
        sanitized_md,
        allowed_links,
        project_domain=project_domain,
        verified_urls=verified_urls,
        decisions=decisions,
    )
    if required_md != sanitized_md:
        sanitized_md, verified_urls, extra_violations = verify_and_sanitize_internal_links(
            required_md,
            allowed_links,
            project_domain=project_domain,
            blocked_external_domains=competitor_domains or None,
            max_internal_links=_MAX_INTERNAL_LINKS,
            excluded_urls=excluded_urls,
        )
        violations.extend(extra_violations)

    # Count excluded footer contact homepage links (not counted as SEO internal links)
    contact_homepage_excluded = 0
    current_h = ""
    for blk in re.split(r"\n{2,}", sanitized_md):
        first_line = blk.lstrip().splitlines()[0] if blk.strip() else ""
        h_match = re.match(r"^(#{1,6})\s+(.+)", first_line)
        if h_match:
            current_h = h_match.group(2)
            continue
        for m in _MD_LINK_RE.finditer(blk):
            if is_contact_homepage_link(m.group(2), blk, project_domain, heading=current_h):
                contact_homepage_excluded += 1

    directives_map = {
        normalize_url(urljoin(project_domain, str(item["target_url"]))): item
        for item in allowed_links
        if item.get("target_url")
    }
    specialty_count = 0
    service_count = 0
    related_article_count = 0
    for u in verified_urls:
        norm = normalize_url(urljoin(project_domain, u))
        cat = classify_internal_link_category(directives_map.get(norm, {"target_url": u}))
        if cat == "SPECIALTY":
            specialty_count += 1
        elif cat == "SERVICE":
            service_count += 1
        else:
            related_article_count += 1
    service_or_specialty_count = specialty_count + service_count

    selected = {normalize_url(urljoin(project_domain, url)) for url in verified_urls}
    decisions = [item for item in decisions if normalize_url(urljoin(project_domain, item["url"])) not in selected]
    recorded = {item["url"] for item in decisions}
    decisions.extend(
        {"url": item["target_url"], "reasons": ["not_selected_after_validation"]}
        for item in allowed_links
        if normalize_url(urljoin(project_domain, item["target_url"])) not in selected
        and item["target_url"] not in recorded
    )

    requirement_errors: list[str] = []
    if required_service_only:
        if service_or_specialty_count < 1:
            requirement_errors.append(
                "Chưa có link trang chuyên khoa hoặc trang dịch vụ phù hợp. Cần chọn đích và vị trí phù hợp sau H2 đầu tiên."
            )
    else:
        if len(verified_urls) < _MIN_INTERNAL_LINKS:
            requirement_errors.append(
                f"Cần tối thiểu {_MIN_INTERNAL_LINKS} internal link SEO (hiện có {len(verified_urls)}; mục tiêu chuẩn {TARGET_INTERNAL_LINKS_MIN}–{TARGET_INTERNAL_LINKS_MAX} link)."
            )
        if service_or_specialty_count < 1:
            requirement_errors.append(
                "Chưa có link trang chuyên khoa hoặc trang dịch vụ phù hợp. Bước Link chưa hoàn tất; cần chọn đích và vị trí phù hợp."
            )

    structure_warnings: list[str] = []
    if len(verified_urls) < TARGET_INTERNAL_LINKS_MIN:
        structure_warnings.append(
            f"Hiện có {len(verified_urls)} internal link SEO; mục tiêu chuẩn là {TARGET_INTERNAL_LINKS_MIN}–{TARGET_INTERNAL_LINKS_MAX} link."
        )
    if specialty_count < 1:
        structure_warnings.append("Chưa có 1 link trỏ đến trang chuyên khoa theo cơ cấu khuyến nghị.")
    if service_count < 1:
        structure_warnings.append("Chưa có 1 link trỏ đến trang dịch vụ theo cơ cấu khuyến nghị.")
    if related_article_count < 2:
        structure_warnings.append(
            f"Mới có {related_article_count}/2 link trỏ đến bài viết liên quan trong cùng cụm chủ đề."
        )

    out_path = article_dir / ARTIFACT_OPTIMIZED_ARTICLE
    atomic_write_text(sanitized_md, out_path)

    stats = {
        "injected_count": len(verified_urls),
        "inserted_count": len(verified_urls),
        "specialty_count": specialty_count,
        "service_count": service_count,
        "related_article_count": related_article_count,
        "service_or_specialty_count": service_or_specialty_count,
        "contact_homepage_links_excluded": contact_homepage_excluded,
        "relocated_pre_h2_links": pre_h2_links,
        "editorial_notes_removed": editorial_notes_removed,
        "http_status_map": http_status_map,
        "broken_urls_removed": broken_urls_removed,
        "verified_urls": verified_urls,
        "violations_fixed": violations,
        "used_llm_patches": bool(used_llm_patches and candidate_md != working_md),
        "ai_selection_completed": used_llm_patches,
        "llm_patch_audit": llm_patch_audit,
        "selection_method": (
            "required_service_repair"
            if required_service_only
            else "ai"
            if used_llm_patches
            else "conservative_fallback"
        ),
        "policy_version": "contextual_v4_seo_rules",
        "skipped_candidates": decisions,
        "target_range": [TARGET_INTERNAL_LINKS_MIN, TARGET_INTERNAL_LINKS_MAX],
        "minimum_required": 1 if required_service_only else _MIN_INTERNAL_LINKS,
        "max_allowed": _MAX_INTERNAL_LINKS,
        "service_link_required": True,
        "requirements_met": len(requirement_errors) == 0,
        "requirement_errors": requirement_errors,
        "structure_warnings": structure_warnings,
    }
    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="content_stage10",
        action="content.stage10_internal_links_injected",
        target_type="article",
        target_id=brief.slug,
        details=stats,
    )
    return sanitized_md, stats
