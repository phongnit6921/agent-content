"""Stage 19: Layer 1 Deterministic QA Gatekeeper (0-token Python Technical, Placeholder & Policy Audit)."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
import yaml
from bs4 import BeautifulSoup

from src.core.config import Settings
from src.models.article import BrandVoiceConfig, FinalArticlePayload
from src.models.brief import ContentBrief
from src.models.inventory import InventoryArtifact
from src.models.orchestrator import (
    CheckedLinkRecord,
    QARubricConfig,
    ReleaseReadiness,
    Stage19DeterministicResult,
)
from src.models.roadmap import RoadmapArtifact
from src.stages.stage12_meta_schema import validate_json_ld_schemas
from src.stages.stage13_pre_qa_publish import _check_headings, _count_prose_words
from src.utils.exporters import read_json_artifact
from src.utils.seo_metadata import metadata_errors, metadata_warnings
from src.utils.text_norm import normalize_url, strip_vietnamese_accents

_PLACEHOLDER_RE = re.compile(
    r"\[(?:CẦN BỔ SUNG|CAN BO SUNG|TODO|TBD)\s*:?[^\]]*\]",
    flags=re.IGNORECASE,
)
_PRODUCTION_LEAK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("MEDIA_PLACEHOLDER_BLOCK", re.compile(r"MEDIA\s+PLACEHOLDER", flags=re.IGNORECASE)),
    (
        "DESIGN_PHOTO_INSTRUCTION",
        re.compile(r"Hướng dẫn Design\s*/\s*Chụp ảnh thật", flags=re.IGNORECASE),
    ),
    ("RAW_MEDIA_COMMENT_MARKER", re.compile(r"SEO_AGENT_MEDIA_(?:START|END)", flags=re.IGNORECASE)),
    (
        "EDITORIAL_DESIGN_NOTE_LEAK",
        re.compile(
            r"(?:gợi ý minh họa(?:\s+cho\s+di\s+động)?\s*:|"
            r"thay\s+vì\s+dựng\s+bảng\s+(?:rộng|nhiều\s+cột)\s+khó\s+đọc|"
            r"(?:ghi\s+chú|lưu\s+ý)\s+(?:cho\s+)?(?:biên\s+tập|designer|thiết\s+kế)\s*:)",
            flags=re.IGNORECASE,
        ),
    ),
)
_CORE_INTENT_KEYWORDS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "pricing",
        ("gia", "bao nhieu", "chi phi", "bang gia", "bieu phi"),
        ("gia", "chi phi", "bieu phi", "bang gia", "phi", "vnd", "dong"),
    ),
    (
        "legal_policy",
        ("thong tu", "ho so", "quy dinh", "bhyt", "bao hiem", "thu tuc"),
        ("thong tu", "quy dinh", "ho so", "bhyt", "bao hiem", "chinh sach", "bao lanh"),
    ),
    (
        "process_time",
        ("quy trinh", "bao lau", "thoi gian", "chuan bi"),
        ("thoi gian", "quy trinh", "hoi tinh", "theo doi"),
    ),
)
_HEADING_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6")


def load_qa_rubric(settings: Settings, path: Path | None = None) -> QARubricConfig:
    """Load and validate `config/qa_rubric.yaml`, honoring explicit env overrides."""
    rubric_path = path or settings.qa_rubric_path
    if rubric_path.is_file():
        raw = yaml.safe_load(rubric_path.read_text(encoding="utf-8")) or {}
        rubric = QARubricConfig.model_validate(raw)
    else:
        rubric = QARubricConfig()

    if os.getenv("QA_PASS_THRESHOLD") is not None:
        rubric.thresholds.pass_threshold = settings.qa_pass_threshold
    if os.getenv("QA_REVISE_THRESHOLD") is not None:
        rubric.thresholds.revise_threshold = settings.qa_revise_threshold
    if os.getenv("MAX_QA_REVISIONS") is not None:
        rubric.revision_guardrails.max_qa_revisions = settings.max_qa_revisions
    return rubric


def scan_payload_placeholders_and_leaks(
    payload: FinalArticlePayload,
) -> tuple[list[str], list[str], list[str]]:
    """Scan Markdown, HTML, Metadata, and JSON-LD Schema for placeholders and production note leaks.

    Returns `(all_placeholders, meta_or_schema_placeholders, html_production_leaks)`.
    """
    all_placeholders: list[str] = []
    meta_schema_placeholders: list[str] = []
    production_leaks: list[str] = []

    def _collect(text: str, *, into_meta_schema: bool = False) -> None:
        for m in _PLACEHOLDER_RE.finditer(text or ""):
            val = m.group(0).strip()
            if val and val not in all_placeholders:
                all_placeholders.append(val)
            if into_meta_schema and val and val not in meta_schema_placeholders:
                meta_schema_placeholders.append(val)

    _collect(payload.markdown_content or "")
    _collect(payload.html_content or "")

    meta_texts = [
        payload.metadata.seo_title or "",
        payload.metadata.meta_description or "",
        *(payload.metadata.key_takeaways_box or []),
        *(f"{f.question} {f.answer}" for f in (payload.metadata.faq_items or [])),
    ]
    for mt in meta_texts:
        _collect(mt, into_meta_schema=True)

    schema_serialized = json.dumps(
        payload.schema_bundle.json_ld_schemas or [], ensure_ascii=False
    )
    _collect(schema_serialized, into_meta_schema=True)

    html_raw = payload.html_content or ""
    for leak_code, pat in _PRODUCTION_LEAK_PATTERNS:
        if pat.search(html_raw):
            production_leaks.append(leak_code)
        if pat.search(schema_serialized):
             leak_tag = f"SCHEMA_{leak_code}"
             if leak_tag not in production_leaks:
                 production_leaks.append(leak_tag)

    return all_placeholders, meta_schema_placeholders, production_leaks


def detect_core_answer_missing(
    main_keyword: str,
    placeholders: list[str],
) -> bool:
    """Return True if placeholders omit the primary search-intent answer (e.g., missing prices on a pricing query)."""
    if not placeholders:
        return False
    kw_folded = strip_vietnamese_accents(main_keyword or "")
    ph_joined_folded = strip_vietnamese_accents(" ".join(placeholders))

    for _intent_cat, kw_signals, ph_signals in _CORE_INTENT_KEYWORDS:
        if any(sig in kw_folded for sig in kw_signals) and any(
            ps in ph_joined_folded for ps in ph_signals
        ):
            return True

    # Any article with >= 5 unresolved data placeholders is missing substantive factual answers
    return len(placeholders) >= 5


def _collect_project_allowed_urls(
    brief: ContentBrief,
    *,
    project_domain: str,
    workspace_dir: Path | None = None,
    extra_allowed_urls: list[str] | None = None,
) -> set[str]:
    """Build normalized whitelist of known valid internal URLs strictly within this project."""
    allowed: set[str] = set()

    def _add(raw_url: str) -> None:
        u = raw_url.strip()
        if not u:
            return
        if u.startswith("/") and project_domain:
            u = urljoin(project_domain.rstrip("/") + "/", u.lstrip("/"))
        norm = normalize_url(u)
        if norm:
            allowed.add(norm)

    if brief.target_url:
        _add(brief.target_url)
    for item in brief.internal_links_to_insert or []:
        if isinstance(item, dict) and item.get("target_url"):
            _add(str(item["target_url"]))
    for extra in extra_allowed_urls or []:
        _add(extra)

    if workspace_dir is not None and workspace_dir.is_dir():
        roadmap_path = workspace_dir / "06_roadmap_and_links.json"
        if roadmap_path.is_file():
            try:
                rm = read_json_artifact(RoadmapArtifact, roadmap_path)
                if rm.project_id == brief.project_id:
                    for node in rm.nodes:
                        _add(node.target_url)
            except Exception:
                pass
        inv_path = workspace_dir / "01_inventory.json"
        if inv_path.is_file():
            try:
                inv = read_json_artifact(InventoryArtifact, inv_path)
                if inv.project_id == brief.project_id:
                    for page in inv.urls:
                        if page.is_indexable_live:
                            _add(page.url)
            except Exception:
                pass

    return allowed


def _is_internal_href(href: str, base_host: str) -> tuple[bool, str]:
    """Return `(is_internal, resolved_url)` for an HTML `href` attribute."""
    raw = href.strip()
    if raw.startswith("/"):
        resolved = f"https://{base_host}{raw}" if base_host else raw
        return True, resolved
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        return False, raw
    if base_host and parsed.netloc.lower() == base_host.lower():
        return True, raw
    return False, raw


def _default_live_head_check(url: str, timeout_seconds: float = 8.0) -> int:
    """Lightweight HEAD check (with GET fallback on HTTP 405), guarded against SSRF private hosts."""
    try:
        from src.utils.net_safety import assert_safe_public_http_url

        assert_safe_public_http_url(url)
        with httpx.Client(
            timeout=timeout_seconds,
            follow_redirects=False,
            headers={"User-Agent": "SEOAgentPlatformBot/1.0 (+qa-link-check)"},
        ) as client:
            cur = url
            for _ in range(5):
                assert_safe_public_http_url(cur)
                resp = client.head(cur)
                if resp.status_code == 405:
                    resp = client.get(cur)
                if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                    cur = urljoin(cur, resp.headers["location"])
                    continue
                return int(resp.status_code)
            return 0
    except Exception:
        return 0


def _verify_faq_schema_against_html(
    schemas: list[dict[str, Any]], html_text_folded: str
) -> tuple[bool, list[str]]:
    """Confirm every `FAQPage` question exists verbatim/accent-normalized in rendered HTML."""
    errors: list[str] = []
    for schema in schemas:
        if not isinstance(schema, dict) or schema.get("@type") != "FAQPage":
            continue
        entities = schema.get("mainEntity")
        if not isinstance(entities, list) or not entities:
            errors.append("FAQPage schema có `mainEntity` rỗng.")
            continue
        for idx, q_obj in enumerate(entities):
            if not isinstance(q_obj, dict):
                errors.append(f"FAQPage question #{idx} không hợp lệ.")
                continue
            q_name = str(q_obj.get("name") or "").strip()
            q_folded = strip_vietnamese_accents(q_name)
            if not q_folded:
                errors.append(f"FAQPage question #{idx} bị thiếu nội dung câu hỏi.")
            elif q_folded not in html_text_folded:
                errors.append(
                    f"FAQPage Schema câu hỏi '{q_name}' không khớp với nội dung HTML hiển thị."
                )
    return len(errors) == 0, errors


def run_stage19_qa_deterministic(
    *,
    job_id: str,
    payload: FinalArticlePayload,
    brief: ContentBrief,
    brand_voice: BrandVoiceConfig,
    rubric: QARubricConfig,
    project_domain: str = "",
    workspace_dir: Path | None = None,
    extra_allowed_urls: list[str] | None = None,
    verify_live_http: bool = False,
    http_head_checker: Callable[[str], int] | None = None,
    head_cache: dict[str, int] | None = None,
    content_only: bool = False,
    competitor_domains: list[str] | None = None,
) -> Stage19DeterministicResult:
    """Execute Layer 1 Deterministic QA (0 LLM tokens) on Module 2's `FinalArticlePayload`."""
    if payload.project_id != brief.project_id:
        raise ValueError(
            f"Cross-project isolation violation in Stage 19 QA: payload.project_id="
            f"'{payload.project_id}' != brief.project_id='{brief.project_id}'."
        )

    original_html = payload.html_content or ""
    if content_only:
        # Planned media blocks are intentionally present before content approval.
        # Never suppress real editorial placeholders or unsafe prose/metadata.
        from src.stages.stage11_media_assets import _strip_existing_media_blocks
        from src.stages.stage13_pre_qa_publish import convert_markdown_to_html
        clean_markdown = _strip_existing_media_blocks(payload.markdown_content)
        payload = payload.model_copy(update={
            "markdown_content": clean_markdown,
            "html_content": convert_markdown_to_html(clean_markdown),
        })
    rules = rubric.deterministic_rules
    hard_errors: list[str] = []
    soft_warnings: list[str] = []

    raw_html = payload.html_content or ""
    soup = BeautifulSoup(raw_html, "lxml")
    full_text = soup.get_text(" ", strip=True)
    full_folded = strip_vietnamese_accents(full_text)

    # ------------------------------------------------------------------
    # 0. Unsafe HTML Handler / Scheme Detection (`F10` defense-in-depth)
    # ------------------------------------------------------------------
    for tag in BeautifulSoup(original_html, "lxml").find_all(True):
        for attr_k, attr_v in tag.attrs.items():
            k_low = str(attr_k).lower()
            if k_low.startswith("on"):
                hard_errors.append(
                    f"[UNSAFE_HTML] Phát hiện thuộc tính sự kiện nguy hiểm `{attr_k}` trên thẻ <{tag.name}>."
                )
            elif k_low in ("href", "src"):
                v_str = str(attr_v or "").strip().lower()
                if v_str.startswith(("javascript:", "vbscript:", "data:text/html")):
                    hard_errors.append(
                        f"[UNSAFE_HTML] Phát hiện URL scheme không an toàn trong `{attr_k}`: '{v_str[:40]}'."
                    )

    # ------------------------------------------------------------------
    # 1. JSON-LD Schema Validation & FAQPage <-> HTML Parity
    # ------------------------------------------------------------------
    schemas = list(payload.schema_bundle.json_ld_schemas or [])
    schema_valid, schema_errors = validate_json_ld_schemas(
        schemas, faq_items=payload.metadata.faq_items
    )
    if not schema_valid:
        for err in schema_errors:
            hard_errors.append(f"[SCHEMA] {err}")

    faq_matched, faq_html_errors = _verify_faq_schema_against_html(schemas, full_folded)
    if not faq_matched:
        schema_valid = False
        for err in faq_html_errors:
            hard_errors.append(f"[SCHEMA_FAQ] {err}")

    # ------------------------------------------------------------------
    # 2. Internal Link Verification & No Links inside H1/H2/H3 or before H2
    # ------------------------------------------------------------------
    from src.stages.internal_link_policy import (
        LINK_ISSUE_LABELS,
        MIN_INTERNAL_LINKS,
        TARGET_INTERNAL_LINKS_MAX,
        TARGET_INTERNAL_LINKS_MIN,
        audit_internal_anchors,
        find_editorial_link_notes,
        is_contact_homepage_link,
    )

    domain_ref = project_domain or brief.target_url
    base_host = urlparse(domain_ref).netloc.lower() if domain_ref else ""
    allowed_urls = _collect_project_allowed_urls(
        brief,
        project_domain=domain_ref,
        workspace_dir=workspace_dir,
        extra_allowed_urls=extra_allowed_urls,
    )
    local_head_cache: dict[str, int] = head_cache if head_cache is not None else {}
    checked_links: list[CheckedLinkRecord] = []
    first_h2 = soup.find("h2")
    pre_h2_anchor_ids = (
        {id(tag) for tag in first_h2.find_all_previous("a", href=True)}
        if first_h2 is not None
        else set()
    )
    valid_internal_norms: set[str] = set()
    seen_internal_hrefs: dict[str, list[str]] = {}
    current_heading_text = ""

    for node in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "a"]):
        if node.name != "a":
            current_heading_text = node.get_text(" ", strip=True)
            continue
        a = node
        href = str(a.get("href") or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:")):
            continue
        if href.lower().startswith("javascript:"):
            continue
        anchor_text = a.get_text(" ", strip=True)
        parent_heading = a.find_parent(list(_HEADING_TAGS))
        in_heading = parent_heading is not None

        if in_heading and rules.forbid_links_in_headings:
            tag_name = parent_heading.name.upper() if parent_heading else "HEADING"
            hard_errors.append(
                f"[HEADING_LINK] Phát hiện liên kết nằm trong thẻ <{tag_name}>: '{href}' (anchor: '{anchor_text}')."
            )

        is_internal, resolved_url = _is_internal_href(href, base_host)
        if not is_internal:
            external_host = (urlparse(href).hostname or "").lower().removeprefix("www.")
            competitors = [
                (urlparse(d if "://" in d else "https://" + d).hostname or "").lower().removeprefix("www.")
                for d in (competitor_domains or [])
            ]
            if external_host and any(d and (external_host == d or external_host.endswith("." + d)) for d in competitors):
                hard_errors.append("[COMPETITOR_SOURCE] Liên kết tới đối thủ: " + href)
            in_pre_h2 = id(a) in pre_h2_anchor_ids
            if in_pre_h2:
                hard_errors.append(
                    f"[PRE_H2_LINK] Liên kết '{href}' xuất hiện trước thẻ H2 đầu tiên (toàn bộ nội dung trước H2 đầu tiên phải có 0 link)."
                )
            checked_links.append(
                CheckedLinkRecord(
                    href=href,
                    anchor_text=anchor_text,
                    in_heading=in_heading,
                    allowed_by_brief=False,
                    valid=not in_heading and not in_pre_h2,
                    reason=(
                        "link_inside_heading"
                        if in_heading
                        else "pre_h2_link"
                        if in_pre_h2
                        else "external_link"
                    ),
                )
            )
            continue

        # Footer contact-block homepage link is excluded from SEO internal link counting & whitelist rules
        parent_blk = a.find_parent(["p", "li", "td", "blockquote"]) or a.parent
        parent_blk_text = parent_blk.get_text(" ", strip=True) if parent_blk is not None else ""
        if is_contact_homepage_link(href, parent_blk_text, domain_ref, heading=current_heading_text):
            continue

        norm_resolved = normalize_url(resolved_url)
        seen_internal_hrefs.setdefault(norm_resolved, []).append(anchor_text)
        if len(seen_internal_hrefs[norm_resolved]) == 2:
            hard_errors.append(
                f"[DUPLICATE_INTERNAL_LINK] Internal link '{href}' bị chèn lặp lại nhiều lần trong cùng bài viết."
            )
        in_whitelist = norm_resolved in allowed_urls
        http_status: int | None = None
        link_valid = True
        reason = "allowed_whitelist"

        # When live HTTP checking is enabled (or custom checker provided), verify HTTP 200 for ALL internal links.
        if http_head_checker is not None:
            if norm_resolved not in local_head_cache:
                local_head_cache[norm_resolved] = int(http_head_checker(resolved_url))
            http_status = local_head_cache[norm_resolved]
            if http_status == 200:
                link_valid = True
                reason = "allowed_whitelist_http_200" if in_whitelist else "http_200_verified"
            else:
                link_valid = False
                reason = f"http_status_{http_status}"
                hard_errors.append(
                    f"[BROKEN_LINK] Internal link '{href}' trả về HTTP {http_status} (yêu cầu HTTP 200)."
                )
        elif verify_live_http:
            if norm_resolved not in local_head_cache:
                local_head_cache[norm_resolved] = _default_live_head_check(resolved_url)
            http_status = local_head_cache[norm_resolved]
            if http_status == 200:
                link_valid = True
                reason = "allowed_whitelist_http_200" if in_whitelist else "http_200_verified"
            else:
                link_valid = False
                reason = f"http_status_{http_status}"
                hard_errors.append(
                    f"[BROKEN_LINK] Internal link '{href}' trả về HTTP {http_status} (yêu cầu HTTP 200)."
                )
        elif not in_whitelist:
            link_valid = False
            reason = "not_in_allowed_urls"
            hard_errors.append(
                f"[BROKEN_LINK] Internal link '{href}' không nằm trong danh sách URL cho phép của dự án."
            )

        if in_heading and rules.forbid_links_in_headings:
            link_valid = False
            reason = "link_inside_heading"
        elif id(a) in pre_h2_anchor_ids:
            link_valid = False
            reason = "pre_h2_internal_link"
            hard_errors.append(
                f"[PRE_H2_INTERNAL_LINK] Internal link '{href}' xuất hiện trước thẻ H2 đầu tiên (chỉ được bắt đầu chèn từ dưới thẻ H2 đầu tiên)."
            )

        if link_valid:
            valid_internal_norms.add(norm_resolved)

        checked_links.append(
            CheckedLinkRecord(
                href=href,
                anchor_text=anchor_text,
                in_heading=in_heading,
                allowed_by_brief=in_whitelist,
                http_status=http_status,
                valid=link_valid,
                reason=reason,
            )
        )

    # Match the link editor's diagnostics. Semantic relevance remains a human review.
    link_diagnostics = audit_internal_anchors(
        soup, project_domain=domain_ref, allowed_links=brief.internal_links_to_insert,
        current_url=payload.target_url or brief.target_url,
    )
    hard_link_codes = (
        {"duplicate_anchor", "empty_anchor", "self_link"}
        if content_only
        else {
            "duplicate_anchor",
            "empty_anchor",
            "self_link",
            "generic_anchor",
            "nofollow_internal",
            "inline_css",
            "anchor_whitespace",
            "too_many_links",
        }
    )
    for node, issues in link_diagnostics:
        actionable = [code for code in issues if code != "not_allowed"]
        if actionable:
            for record in checked_links:
                if record.href == str(node.get("href") or ""):
                    record.valid = False
                    record.reason = "; ".join(LINK_ISSUE_LABELS[code] for code in actionable)
        for code in issues:
            if code in hard_link_codes:
                err_msg = f"[INTERNAL_LINK_{code.upper()}] {LINK_ISSUE_LABELS[code]}: {node.get('href')}"
                if err_msg not in hard_errors:
                    hard_errors.append(err_msg)
            elif code not in {"heading", "pre_h2", "duplicate_url", "not_allowed"}:
                warn_msg = f"[INTERNAL_LINK_{code.upper()}] {LINK_ISSUE_LABELS[code]}: {node.get('href')}"
                if warn_msg not in soft_warnings:
                    soft_warnings.append(warn_msg)

    editorial_link_notes = find_editorial_link_notes(
        f"{payload.markdown_content or ''}\n{original_html}"
    )
    if editorial_link_notes:
        hard_errors.append(
            f"[EDITORIAL_LINK_NOTE_LEAK] Còn sót {len(editorial_link_notes)} ghi chú biên tập về việc chèn link nội bộ: "
            f"{'; '.join(editorial_link_notes[:3])}."
        )

    if not content_only:
        from src.stages.stage10_internal_links import classify_internal_link_category

        directives = {
            normalize_url(urljoin(domain_ref, str(item["target_url"]))): item
            for item in brief.internal_links_to_insert
            if item.get("target_url")
        }
        valid_seo_links = [
            node
            for node, issues in link_diagnostics
            if not [code for code in issues if code != "not_allowed"]
            and any(record.href == str(node.get("href") or "") and record.valid for record in checked_links)
        ]
        specialty_count = 0
        service_count = 0
        related_count = 0
        for node in valid_seo_links:
            resolved_node_url = urljoin(domain_ref, str(node.get("href") or ""))
            cat = classify_internal_link_category(
                directives.get(normalize_url(resolved_node_url), {"target_url": resolved_node_url})
            )
            if cat == "SPECIALTY":
                specialty_count += 1
            elif cat == "SERVICE":
                service_count += 1
            else:
                related_count += 1

        if len(valid_seo_links) < MIN_INTERNAL_LINKS:
            hard_errors.append(
                f"[INTERNAL_LINK_MIN_COUNT] Cần tối thiểu {MIN_INTERNAL_LINKS} internal link SEO hợp lệ "
                f"(hiện có {len(valid_seo_links)}; mục tiêu chuẩn {TARGET_INTERNAL_LINKS_MIN}–{TARGET_INTERNAL_LINKS_MAX} link)."
            )
        elif len(valid_seo_links) < TARGET_INTERNAL_LINKS_MIN:
            soft_warnings.append(
                f"[INTERNAL_LINK_TARGET_COUNT] Bài hiện có {len(valid_seo_links)} internal link SEO; "
                f"mục tiêu chuẩn là {TARGET_INTERNAL_LINKS_MIN}–{TARGET_INTERNAL_LINKS_MAX} link (1 chuyên khoa, 1 dịch vụ, 2 bài viết liên quan)."
            )

        if specialty_count + service_count < 1:
            hard_errors.append(
                "[INTERNAL_LINK_SERVICE_REQUIRED] Bắt buộc có ít nhất một link chuyên khoa hoặc dịch vụ phù hợp trước khi hoàn tất bài."
            )
        else:
            if specialty_count < 1:
                soft_warnings.append(
                    "[INTERNAL_LINK_STRUCTURE] Chưa có 1 link trỏ đến trang chuyên khoa theo cơ cấu khuyến nghị."
                )
            if service_count < 1:
                soft_warnings.append(
                    "[INTERNAL_LINK_STRUCTURE] Chưa có 1 link trỏ đến trang dịch vụ theo cơ cấu khuyến nghị."
                )
            if related_count < 2:
                soft_warnings.append(
                    f"[INTERNAL_LINK_STRUCTURE] Mới có {related_count}/2 link trỏ đến bài viết liên quan trong cùng cụm chủ đề."
                )

    # Forbid <strong>/<b> inside H2/H3/H4 headings
    for h_tag in soup.find_all(["h2", "h3", "h4"]):
        if h_tag.find(["strong", "b"]) is not None:
            hard_errors.append(
                f"[HEADING_STRONG] Phát hiện thẻ in đậm (<strong>/<b>) bên trong tiêu đề <{h_tag.name.upper()}>: "
                f"'{h_tag.get_text(' ', strip=True)}'."
            )

    # Ensure '## Tài liệu tham khảo' is at the very bottom
    md_lines = (payload.markdown_content or "").splitlines()
    ref_heading_idx: int | None = None
    for idx, line in enumerate(md_lines):
        m = re.match(r"^##\s+(.+)$", line.strip())
        if m and any(
            mk in strip_vietnamese_accents(m.group(1))
            for mk in ("tai lieu tham khao", "nguon tham khao", "references")
        ):
            ref_heading_idx = idx
            break
    if ref_heading_idx is not None:
        tail_text = strip_vietnamese_accents("\n".join(md_lines[ref_heading_idx + 1 :]))
        if "thong tin lien he" in tail_text or "mien tru trach nhiem" in tail_text:
            soft_warnings.append(
                "[REFERENCES_ORDER] Mục '## Tài liệu tham khảo' cần nằm ở dưới cùng của bài viết (sau khối liên hệ và câu miễn trừ trách nhiệm)."
            )

    if brand_voice.min_external_sources:
        from src.stages.editorial_research import audit_external_citation_style

        for style_err in audit_external_citation_style(
            raw_html, domain_ref, brand_voice.min_external_sources
        ):
            if style_err not in soft_warnings:
                soft_warnings.append(style_err)
        from src.stages.writing_policy import canonical_source_url
        external_urls = {canonical_source_url(link.href) for link in checked_links if link.reason == "external_link"
                         and link.href.lower().startswith(("https://", "http://"))}
        if len(external_urls) < brand_voice.min_external_sources:
            soft_warnings.append(
                f"[EXTERNAL_SOURCES] Có {len(external_urls)}/{brand_voice.min_external_sources} URL tham khảo mục tiêu. "
                "Người duyệt cần bổ sung hoặc xác nhận; code QA chưa đọc và kiểm chứng nội dung nguồn."
            )

    # ------------------------------------------------------------------
    # 3. On-Page Technical Checks (H1, Heading Hierarchy, Title/Meta, Word Count)
    # ------------------------------------------------------------------
    h1_count, _h1_text, heading_hierarchy_valid = _check_headings(soup)
    if rules.require_single_h1 and h1_count != 1:
        hard_errors.append(
            f"[ONPAGE_H1] Bài viết phải có đúng 1 thẻ <h1> (hiện tại tìm thấy: {h1_count})."
        )
    if rules.require_valid_heading_hierarchy and not heading_hierarchy_valid:
        hard_errors.append(
            "[ONPAGE_HEADING] Cấu trúc Heading bị nhảy cấp (VD: H2 -> H4 không có H3)."
        )

    seo_title_len = len((payload.metadata.seo_title or "").strip())
    meta_desc_len = len((payload.metadata.meta_description or "").strip())
    hard_errors.extend("[ONPAGE_META] " + error for error in metadata_errors(
        payload.metadata.seo_title, payload.metadata.meta_description,
    ))
    soft_warnings.extend("[ONPAGE_META] " + warning for warning in metadata_warnings(
        payload.metadata.seo_title, payload.metadata.meta_description,
    ))

    from src.stages.stage11_media_assets import _strip_existing_media_blocks
    from src.stages.stage13_pre_qa_publish import convert_markdown_to_html
    word_count = _count_prose_words(convert_markdown_to_html(
        _strip_existing_media_blocks(payload.markdown_content)))
    min_wc, max_wc = brand_voice.target_word_count_range or brief.target_word_count_range
    # Length is editorial guidance: the reviewer may keep an overlong article.
    lower_bound = max(1, int(round(min_wc * 0.88)))
    upper_bound = max_wc
    if word_count < lower_bound:
        soft_warnings.append(
            f"[WORD_COUNT] Độ dài bài ({word_count} từ) thấp hơn khung khuyến nghị "
            f"({lower_bound}-{upper_bound} từ; mục tiêu {min_wc}-{max_wc} từ)."
        )
    elif word_count > upper_bound:
        soft_warnings.append(
            f"[WORD_COUNT] Độ dài bài ({word_count} từ) vượt khung khuyến nghị "
            f"({lower_bound}-{upper_bound} từ; mục tiêu {min_wc}-{max_wc} từ)."
        )

    # ------------------------------------------------------------------
    # 4. Forbidden Phrases, Multi-Surface Placeholders & Production Leaks (`F01`, `B1`)
    # ------------------------------------------------------------------
    forbidden_found: list[str] = []
    for phrase in brand_voice.forbidden_phrases:
        p = phrase.strip()
        if not p:
            continue
        if p.lower() in full_text.lower() or strip_vietnamese_accents(p) in full_folded:
            forbidden_found.append(p)

    if forbidden_found:
        hard_errors.append(
            f"[FORBIDDEN_PHRASE] Phát hiện từ cấm trong Brand Voice: {', '.join(forbidden_found)}."
        )

    if brand_voice.require_default_cta and brand_voice.default_cta_block:
        def visible_normalized(text: str) -> str:
            plain = BeautifulSoup(convert_markdown_to_html(text), "lxml").get_text(" ", strip=True)
            return " ".join(plain.lower().split()).replace("–", "-")
        visible = visible_normalized(payload.markdown_content)
        missing_lines = [line for line in brand_voice.default_cta_block.splitlines()
                         if line.strip() and visible_normalized(line) not in visible]
        if missing_lines:
            hard_errors.append("[REQUIRED_CTA] Thiếu hoặc sai khối liên hệ cuối bài: " + "; ".join(missing_lines))

    placeholders_found, meta_schema_placeholders, production_leaks = (
        scan_payload_placeholders_and_leaks(payload)
    )

    if production_leaks and rules.forbid_production_notes_in_html:
        hard_errors.append(
            f"[PRODUCTION_NOTE_LEAK] HTML/Schema xuất bản còn sót ghi chú sản xuất nội bộ: {', '.join(production_leaks)}."
        )

    if meta_schema_placeholders and rules.forbid_placeholders_in_meta_or_schema:
        hard_errors.append(
            f"[META_SCHEMA_PLACEHOLDER] SEO Title / Meta Description / Schema JSON-LD còn chứa placeholder chưa điền: "
            f"{'; '.join(meta_schema_placeholders[:3])}."
        )

    core_answer_missing = detect_core_answer_missing(brief.main_keyword, placeholders_found)

    if placeholders_found:
        soft_warnings.append(
            f"[CHẶN ĐẨY WORDPRESS] Còn {len(placeholders_found)} thẻ [CẦN BỔ SUNG] chưa điền dữ liệu thật "
            f"(bài chỉ đạt nháp cấu trúc trên Dashboard, chưa đủ điều kiện đẩy WordPress)."
        )
        if core_answer_missing:
            soft_warnings.append(
                f"[THIẾU CÂU TRẢ LỜI CỐT LÕI] Bài viết cho từ khóa '{brief.main_keyword}' đang để trống dữ kiện chính (giá/quy định/quy trình)."
            )

    deterministic_passed = len(hard_errors) == 0
    if not deterministic_passed:
        release_readiness: ReleaseReadiness = "BLOCKED"
    elif placeholders_found or core_answer_missing:
        release_readiness = "NEEDS_DATA_COMPLETION"
    else:
        release_readiness = "CMS_DRAFT_READY"

    return Stage19DeterministicResult(
        job_id=job_id,
        project_id=payload.project_id,
        project_slug=payload.project_slug,
        slug=payload.slug,
        deterministic_passed=deterministic_passed,
        release_readiness=release_readiness,
        core_answer_missing=core_answer_missing,
        hard_errors=hard_errors,
        soft_warnings=soft_warnings,
        placeholders_found=placeholders_found,
        placeholder_count=len(placeholders_found),
        production_artifacts_found=production_leaks,
        forbidden_phrases_found=forbidden_found,
        schema_valid=schema_valid,
        faq_schema_matched=faq_matched,
        h1_count=h1_count,
        heading_hierarchy_valid=heading_hierarchy_valid,
        word_count=word_count,
        target_word_count_range=brand_voice.target_word_count_range or brief.target_word_count_range,
        seo_title_len=seo_title_len,
        meta_description_len=meta_desc_len,
        checked_links=checked_links,
    )
