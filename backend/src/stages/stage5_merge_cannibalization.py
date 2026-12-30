"""Stage 5: Merge Topical Map, Preserve Zero-Volume Authority & 4-Layer SEO+GEO Cannibalization Engine."""

from __future__ import annotations

import json
import logging
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from src.models.inventory import GSCQueryStat, InventoryArtifact, InventoryURL
from src.models.keywords import KeywordGroup, KeywordGroupsArtifact
from src.models.roadmap import (
    ActionTag,
    CannibalEvidence,
    CannibalizationVerdict,
    NodeRole,
    RoadmapNode,
    TopicalMapMergedArtifact,
)
from src.models.topical_map import TopicalCluster, TopicalMapDraft
from src.prompts import load_prompt_template
from src.stages.strategy_common import (
    ARTIFACT_INVENTORY,
    ARTIFACT_KEYWORD_GROUPS,
    ARTIFACT_TOPICAL_MAP_DRAFT,
    ARTIFACT_TOPICAL_MAP_MERGED,
    StrategyRuntime,
    calibrate_similarity_threshold,
    is_openai_embedding_meta,
)
from src.utils.exporters import read_json_artifact, write_json_artifact
from src.core.strategy_reconciliation import (
    COVERAGE_FILE,
    PROTECTED_EXACT_SLUGS,
    PROTECTED_SEGMENT_PREFIXES,
    PROTECTED_TOP_DIRS,
    existing_node,
    is_protected_url,
    reconcile_nodes,
    topic_score,
)
from src.utils.text_norm import (
    cosine_similarity,
    is_search_operator_query,
    matches_negative_scope,
    normalize_unit_vector,
    normalize_url,
    normalize_vietnamese_keyword,
    strip_vietnamese_accents,
    unit_cosine_similarity,
)
from src.utils.url_structure import SiteUrlStructure, infer_site_url_structure

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Layer 0: Protected E-E-A-T / Structural URLs & Brand / Navigational Guards
# ---------------------------------------------------------------------------

PROTECTED_EXACT_SLUGS: frozenset[str] = frozenset(
    {
        "home",
        "gioi-thieu",
        "ve-chung-toi",
        "about",
        "about-us",
        "lien-he",
        "contact",
        "contact-us",
        "tuyen-dung",
        "careers",
        "career",
        "chinh-sach",
        "chinh-sach-bao-mat",
        "chinh-sach-va-dieu-khoan",
        "chinh-sach-rieng-tu",
        "chinh-sach-thanh-toan",
        "chinh-sach-hoan-tien",
        "dieu-khoan",
        "dieu-khoan-su-dung",
        "mien-tru-trach-nhiem",
        "privacy",
        "privacy-policy",
        "terms",
        "terms-of-service",
        "terms-and-conditions",
        "disclaimer",
        "cookie-policy",
        "sitemap",
        "dat-lich",
        "dat-lich-kham",
        "booking",
        "tra-cuu-ket-qua",
        "tin-tuc",
        "blog",
        "kien-thuc",
    }
)

PROTECTED_SEGMENT_PREFIXES: tuple[str, ...] = (
    "chuyen-gia-",
    "bac-si-",
    "doi-ngu-",
    "tac-gia-",
    "chuyen-khoa-",
    "chinh-sach-",
    "dieu-khoan-",
    "mien-tru-",
    "danh-muc-",
    "chuyen-muc-",
)

PROTECTED_TOP_DIRS: frozenset[str] = frozenset(
    {
        "author",
        "authors",
        "doctor",
        "doctors",
        "team",
        "chuyen-gia",
        "bac-si",
        "doi-ngu",
        "chuyen-khoa",
        "category",
        "categories",
        "tag",
        "tags",
        "danh-muc",
        "chuyen-muc",
        "lien-he",
        "gioi-thieu",
        "chinh-sach",
        "dieu-khoan",
        "tuyen-dung",
    }
)

BRAND_GENERIC_STOPWORDS: frozenset[str] = frozenset(
    {
        "phong",
        "kham",
        "da",
        "khoa",
        "benh",
        "vien",
        "he",
        "thong",
        "y",
        "te",
        "cong",
        "nghe",
        "cao",
        "ty",
        "tnhh",
        "cp",
        "ctcp",
        "viet",
        "nam",
        "vn",
        "com",
        "net",
        "org",
        "www",
        "group",
        "jsc",
        "clinic",
        "hospital",
        "center",
        "centre",
        "store",
        "shop",
        "official",
        "ha",
        "noi",
        "hcm",
        "tphcm",
    }
)

NAVIGATIONAL_BRAND_MODIFIERS: tuple[str, ...] = (
    "tuyen dung",
    "review",
    "danh gia",
    "kq ",
    " kq",
    "ket qua",
    "tra cuu",
    "dia chi",
    "hotline",
    "tong dai",
    "so dien thoai",
    "dang nhap",
    "login",
    "lien he",
    "chi nhanh",
    "gio lam viec",
)

EDITORIAL_GUIDE_SIGNALS: tuple[str, ...] = (
    "la gi",
    "gom nhung gi",
    "can chuan bi",
    "quy trinh",
    "bao lau",
    "nhu the nao",
    "tai sao",
    "khi nao",
    "dau hieu",
    "trieu chung",
    "nguyen nhan",
    "cach ",
    "huong dan",
    "luu y",
    "kinh nghiem",
    "quy dinh",
    "chi so ",
    "co nguy hiem",
    "co nen ",
    "ai nen ",
    "bien chung",
    "phong ngua",
    "thuc pham",
    "bieu hien",
    "bao nhieu la",
    "phan biet",
    "y nghia",
    "vai tro",
    "loi ich",
    "uu diem",
    "chi phi nghi om",
    "ho tro phat hien",
    "phat hien nhung benh gi",
    "co phat hien",
)

SERVICE_PATH_PREFIXES: tuple[str, ...] = (
    "dich-vu-",
    "goi-kham-",
    "goi-tam-soat-",
    "san-pham-",
    "service-",
    "services-",
    "product-",
)

SERVICE_DIR_SEGMENTS: frozenset[str] = frozenset(
    {"dich-vu", "san-pham", "services", "service", "products", "product", "goi-kham"}
)

COMPARISON_SIGNALS: tuple[str, ...] = (
    "so sanh",
    "nen chon",
    "review",
    "danh gia",
    "top ",
    "tot nhat",
    "hay co so",
)

TOOL_SIGNALS: tuple[str, ...] = (
    "cong cu",
    "tinh toan",
    "calculator",
    "uoc tinh",
)

VI_STOPWORDS: frozenset[str] = frozenset(
    {
        "va",
        "la",
        "gi",
        "cua",
        "cho",
        "tai",
        "co",
        "khong",
        "nhung",
        "cac",
        "mot",
        "trong",
        "voi",
        "de",
        "khi",
        "nao",
        "bao",
        "nhieu",
        "tu",
        "den",
        "ve",
        "theo",
        "o",
        "hay",
        "bi",
        "duoc",
        "can",
        "nen",
        "the",
        "the",
        "giup",
        "lam",
        "ra",
        "sao",
        "nhu",
        "moi",
        "nhat",
    }
)


# ---------------------------------------------------------------------------
# Layer 3 LLM Pairwise Verification Structured Models
# ---------------------------------------------------------------------------


class _LLMCandidateVerdict(BaseModel):
    url: str
    verdict: CannibalizationVerdict = "DIFFERENTIATE"
    reason: str = ""


class _LLMCaseJudgment(BaseModel):
    case_id: str
    primary_matches_intent: bool = True
    primary_reason: str = ""
    candidates: list[_LLMCandidateVerdict] = Field(default_factory=list)


class CannibalizationJudgeBatch(BaseModel):
    """Structured output returned by Layer 3 LLM Pairwise Cannibalization Judge."""

    cases: list[_LLMCaseJudgment] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Internal Working Structures
# ---------------------------------------------------------------------------


@dataclass
class _UrlMatchCandidate:
    inv_url: InventoryURL
    vec: list[float]
    inferred_page_type: str
    node_cosine: float
    editorial_overlap: float
    q_stat: GSCQueryStat | None
    query_share: float
    matched_by_semantic: bool
    matched_by_gsc: bool
    is_protected: bool


@dataclass
class _PendingCannibalCandidate:
    cand: _UrlMatchCandidate
    pair_cosine: float
    pair_lexical: float
    borderline: bool
    default_reason: str


@dataclass
class _DraftNodeWork:
    cluster: TopicalCluster
    grp: KeywordGroup
    role: NodeRole
    winner: _UrlMatchCandidate | None
    action_tag: ActionTag
    target_url: str
    pending_cannibals: list[_PendingCannibalCandidate] = field(default_factory=list)
    confirmed_evidence: list[CannibalEvidence] = field(default_factory=list)
    differentiation_notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Pure Helper Functions (Layers 0, 1, 2)
# ---------------------------------------------------------------------------


def _propose_new_url(
    url_structure: SiteUrlStructure,
    main_keyword: str,
    page_type: str,
    used_norm_urls: set[str],
) -> str:
    """Build a clean, collision-free proposed target URL matching the site's real URL structure."""
    return url_structure.propose_unique_url(
        main_keyword,
        page_type=page_type,
        used_norm_urls=used_norm_urls,
    )


def _compute_business_value_weight(
    *,
    topic_text: str,
    section: str,
    page_type: str,
    service_weights: dict[str, float],
    core_services: list[str],
) -> float:
    """Derive deterministic Business Value Weight (`0.1..5.0`) so core services aren't starved when volume is unmeasured (`F18`)."""
    folded_topic = strip_vietnamese_accents(topic_text or "")
    for raw_key, raw_weight in (service_weights or {}).items():
        folded_key = strip_vietnamese_accents(str(raw_key))
        if folded_key and folded_key in folded_topic:
            try:
                return max(0.1, min(5.0, round(float(raw_weight), 2)))
            except (TypeError, ValueError):
                continue

    for svc in core_services or []:
        folded_svc = strip_vietnamese_accents(svc)
        if folded_svc and (folded_svc in folded_topic or folded_topic in folded_svc):
            if page_type == "SERVICE_PRODUCT_PAGE":
                return 1.3
            if section == "CORE":
                return 1.15
    if page_type == "SERVICE_PRODUCT_PAGE" and section == "CORE":
        return 1.2
    return 1.0


def _extract_brand_tokens(
    domain: str,
    business_name: str,
    project_slug: str,
    central_entity: str,
) -> set[str]:
    """Derive normalized brand tokens (e.g., `example-brand`) to prevent brand/navigational 301s."""
    tokens: set[str] = set()
    parsed = urlsplit(domain if "://" in (domain or "") else f"https://{domain}")
    host = (parsed.netloc or "").lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if host:
        tokens.add(host)
        root_label = host.split(".")[0]
        if len(root_label) >= 3 and root_label not in BRAND_GENERIC_STOPWORDS:
            tokens.add(root_label)

    for raw in (business_name, project_slug.replace("-", " "), central_entity):
        folded = strip_vietnamese_accents(raw or "")
        if not folded:
            continue
        cleaned = re.sub(r"[^a-z0-9\s]+", " ", folded).strip()
        if cleaned and len(cleaned) >= 3 and cleaned not in BRAND_GENERIC_STOPWORDS:
            if len(cleaned.split()) <= 2:
                tokens.add(cleaned)
        for tok in cleaned.split():
            if len(tok) >= 4 and tok not in BRAND_GENERIC_STOPWORDS:
                # Only treat single words as brand tokens if they come from business_name / slug
                if raw in (business_name, project_slug.replace("-", " ")):
                    tokens.add(tok)
    return tokens


def _is_protected_url(inv_url: InventoryURL) -> bool:
    """Layer 0 Guardrail (delegates to single source of truth in `strategy_reconciliation`)."""
    return is_protected_url(inv_url)


def _infer_url_page_type(inv_url: InventoryURL) -> str:
    """Layer 2 Classifier: Infer real editorial/commercial Page Type from URL, Title & H1."""
    if _is_protected_url(inv_url):
        return "PROTECTED"

    parsed = urlsplit((inv_url.url or "").strip())
    segments = [strip_vietnamese_accents(s) for s in parsed.path.strip("/").split("/") if s]
    slug_folded = strip_vietnamese_accents(inv_url.slug or (segments[-1] if segments else ""))
    title_h1 = strip_vietnamese_accents(f"{inv_url.title or ''} {inv_url.h1 or ''}")
    combined = f"{slug_folded.replace('-', ' ')} {title_h1}".strip()

    has_editorial_guide = any(sig in combined for sig in EDITORIAL_GUIDE_SIGNALS)
    in_service_dir = bool(segments and segments[0] in SERVICE_DIR_SEGMENTS)
    has_service_slug = any(slug_folded.startswith(pref) for pref in SERVICE_PATH_PREFIXES)
    h1_folded = strip_vietnamese_accents(inv_url.h1 or inv_url.title or "")
    has_service_heading = any(
        h1_folded.startswith(pref)
        for pref in ("dich vu ", "goi kham ", "goi tam soat ", "bang gia dich vu ", "dat lich ")
    )

    if any(sig in combined for sig in TOOL_SIGNALS):
        return "TOOL_CALCULATOR"

    # Dedicated service/package page (unless framed as an informational guide like "gói X gồm những gì? quy trình")
    if in_service_dir and not has_editorial_guide:
        return "SERVICE_PRODUCT_PAGE"
    if (has_service_slug or has_service_heading) and not has_editorial_guide:
        return "SERVICE_PRODUCT_PAGE"

    if any(sig in combined for sig in COMPARISON_SIGNALS) and not has_service_heading:
        return "COMPARISON"

    return "BLOG_GUIDE"


def _page_type_bucket(page_type: str) -> str:
    """Map granular page types into SEO/GEO Funnel Buckets (Hub commercial vs Spoke editorial)."""
    pt = (page_type or "").upper()
    if pt == "PROTECTED":
        return "PROTECTED"
    if pt in ("SERVICE_PRODUCT_PAGE", "CATEGORY_PAGE"):
        return "COMMERCIAL"
    return "EDITORIAL"


def _is_non_cannibalizable_query(
    grp: KeywordGroup,
    brand_tokens: set[str],
) -> tuple[bool, str]:
    """Layer 0 Query Guard: Block MERGE/301 on navigational, pure-brand, and brand-navigational queries."""
    if grp.search_intent == "NAVIGATIONAL":
        return True, "Truy vấn điều hướng (NAVIGATIONAL) — không đề xuất gộp 301."

    folded_kw = strip_vietnamese_accents(grp.main_keyword)
    if not folded_kw:
        return True, "Từ khóa rỗng."

    if folded_kw in brand_tokens:
        return (
            True,
            "Truy vấn thương hiệu (Brand query) — nhiều URL cùng xuất hiện là tự nhiên, không 301.",
        )

    padded = f" {folded_kw} "
    contains_brand = any(
        len(bt) >= 3 and f" {bt} " in padded for bt in brand_tokens
    )
    if contains_brand and any(mod in padded or mod in folded_kw for mod in NAVIGATIONAL_BRAND_MODIFIERS):
        return (
            True,
            "Truy vấn thương hiệu/đánh giá/điều hướng — không gộp 301 hàng loạt các trang liên quan.",
        )

    return False, ""


def _meaningful_tokens(text: str, *, strip_years: bool = False) -> set[str]:
    folded = strip_vietnamese_accents(text or "")
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", folded)
    tokens: set[str] = set()
    for tok in cleaned.split():
        if len(tok) < 2 or tok in VI_STOPWORDS:
            continue
        if strip_years and re.fullmatch(r"20\d{2}", tok):
            continue
        tokens.add(tok)
    return tokens


def _extract_core_clause(inv_url: InventoryURL) -> str:
    """Extract the primary topic clause before subtitle delimiters (`:`, `?`, `|`, `–`, ` - `)."""
    raw = (inv_url.h1 or inv_url.title or "").strip()
    if not raw:
        return (inv_url.slug or "").replace("-", " ")
    parts = re.split(r"[:?|\u2013\u2014]|\s+-\s+", raw, maxsplit=1)
    core = parts[0].strip() if parts and len(parts[0].strip()) >= 6 else raw
    return core


def _editorial_token_overlap(main_keyword: str, inv_url: InventoryURL) -> float:
    """Fraction of meaningful keyword tokens (excluding year suffix) present in URL's Title + H1 + Slug."""
    kw_tokens = _meaningful_tokens(main_keyword, strip_years=True)
    if not kw_tokens:
        kw_tokens = _meaningful_tokens(main_keyword, strip_years=False)
    if not kw_tokens:
        return 0.0
    editorial_text = f"{inv_url.title or ''} {inv_url.h1 or ''} {(inv_url.slug or '').replace('-', ' ')}"
    url_tokens = _meaningful_tokens(editorial_text, strip_years=True)
    if not url_tokens:
        return 0.0
    return round(len(kw_tokens & url_tokens) / len(kw_tokens), 4)


_SHORT_KW_CORE_PREFIXES: tuple[str, ...] = (
    "nganh ",
    "khoi ",
    "mon ",
    "chi so ",
    "khai niem ",
    "tim hieu ",
    "tong quan ",
    "kien thuc ",
)


def _folded_alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]+", " ", strip_vietnamese_accents(text or "")).strip()


def _strip_short_kw_core_prefix(folded_core: str) -> str:
    for pref in _SHORT_KW_CORE_PREFIXES:
        if folded_core.startswith(pref):
            return folded_core[len(pref) :].strip()
    return folded_core


def _is_short_keyword_core_subject(main_keyword: str, inv_url: InventoryURL) -> bool:
    """Return True if a short keyword (1-2 tokens) is the lead subject of the URL's core H1/Title clause."""
    kw_tokens = _meaningful_tokens(main_keyword, strip_years=True)
    if not (1 <= len(kw_tokens) <= 2):
        return False
    folded_kw = _folded_alnum(main_keyword)
    if len(folded_kw) < 2:
        return False

    core_clause = _extract_core_clause(inv_url)
    folded_core = _folded_alnum(core_clause)
    if not folded_core:
        return False
    stripped_core = _strip_short_kw_core_prefix(folded_core)

    starts_with_kw = stripped_core == folded_kw or stripped_core.startswith(f"{folded_kw} ")
    if not starts_with_kw:
        return False

    core_tokens = _meaningful_tokens(core_clause, strip_years=True)
    if not kw_tokens.issubset(core_tokens):
        return False
    return len(core_tokens) <= len(kw_tokens) + 3


def _short_keyword_definitional_topic_match(
    main_keyword: str,
    inv_url: InventoryURL,
    *,
    search_intent: str = "INFORMATIONAL",
    inferred_page_type: str = "BLOG_GUIDE",
) -> bool:
    """Match a short 1-2 token keyword to an existing dedicated definitional guide ('<kw> là gì?')."""
    if search_intent == "NAVIGATIONAL" or inferred_page_type == "PROTECTED":
        return False
    kw_tokens = _meaningful_tokens(main_keyword, strip_years=True)
    if not (1 <= len(kw_tokens) <= 2):
        return False
    folded_kw = _folded_alnum(main_keyword)
    if len(folded_kw) < 2:
        return False

    core_clause = _extract_core_clause(inv_url)
    folded_core = _folded_alnum(core_clause)
    if not folded_core:
        return False
    stripped_core = _strip_short_kw_core_prefix(folded_core)

    if stripped_core in (f"{folded_kw} la gi", f"{folded_kw} la j"):
        return True
    if stripped_core == folded_kw and inferred_page_type == "BLOG_GUIDE":
        slug_folded = _folded_alnum((inv_url.slug or "").replace("-", " "))
        if slug_folded in (folded_kw, f"{folded_kw} la gi", f"nganh {folded_kw} la gi"):
            return True

    core_tokens = _meaningful_tokens(stripped_core, strip_years=True)
    if core_tokens == kw_tokens and any(
        sig in folded_core for sig in ("la gi", "la j", "khai niem", "tong quan")
    ):
        return True
    return False


def _core_editorial_topic_match(main_keyword: str, inv_url: InventoryURL) -> bool:
    """Return True if a multi-token keyword (>= 3 tokens) matches the URL's core H1/Title topic clause."""
    kw_tokens = _meaningful_tokens(main_keyword, strip_years=True)
    if len(kw_tokens) < 3:
        return False
    core_tokens = _meaningful_tokens(_extract_core_clause(inv_url), strip_years=True)
    if not core_tokens:
        return False
    recall = len(kw_tokens & core_tokens) / len(kw_tokens)
    precision = len(kw_tokens & core_tokens) / len(core_tokens)
    return recall >= 0.85 and precision >= 0.50


def _get_short_keyword_definitional_gsc_stat(
    inv_url: InventoryURL,
    main_keyword: str,
) -> GSCQueryStat | None:
    """For 1-2 token keywords whose URL places the keyword as core lead subject, match definitional GSC queries ('<kw> là gì')."""
    if not _is_short_keyword_core_subject(main_keyword, inv_url):
        return None
    folded_kw = _folded_alnum(main_keyword)
    kw_tokens = _meaningful_tokens(main_keyword, strip_years=True)
    if not folded_kw or not kw_tokens:
        return None

    exact_definitional_queries = {
        f"{folded_kw} la gi",
        f"{folded_kw} la j",
        f"nganh {folded_kw} la gi",
        f"khoi {folded_kw} la gi",
        f"chi so {folded_kw} la gi",
    }

    best: GSCQueryStat | None = None
    for q_stat in inv_url.top_gsc_queries:
        if q_stat.impressions <= 0:
            continue
        q_folded = _folded_alnum(q_stat.query)
        if not q_folded:
            continue
        is_def_match = q_folded in exact_definitional_queries or (
            q_folded.startswith(f"{folded_kw} ")
            and (q_folded.endswith(" la gi") or q_folded.endswith(" la j"))
            and _meaningful_tokens(q_stat.query, strip_years=True) == kw_tokens
        )
        if is_def_match:
            if best is None or q_stat.impressions > best.impressions:
                best = q_stat
    return best


def _core_clause_overlap(url_a: InventoryURL, url_b: InventoryURL) -> float:
    """Jaccard overlap between the primary topic clauses (before `:`, `?`, `|`) of two URLs."""
    tok_a = _meaningful_tokens(_extract_core_clause(url_a), strip_years=True)
    tok_b = _meaningful_tokens(_extract_core_clause(url_b), strip_years=True)
    if not tok_a or not tok_b:
        return 0.0
    return round(len(tok_a & tok_b) / len(tok_a | tok_b), 4)


def _pair_editorial_overlap(url_a: InventoryURL, url_b: InventoryURL) -> float:
    """Jaccard overlap of meaningful editorial tokens (Title + H1 + Slug) between two URLs."""
    text_a = f"{url_a.title or ''} {url_a.h1 or ''} {(url_a.slug or '').replace('-', ' ')}"
    text_b = f"{url_b.title or ''} {url_b.h1 or ''} {(url_b.slug or '').replace('-', ' ')}"
    tok_a = _meaningful_tokens(text_a, strip_years=True)
    tok_b = _meaningful_tokens(text_b, strip_years=True)
    if not tok_a or not tok_b:
        return 0.0
    return round(len(tok_a & tok_b) / len(tok_a | tok_b), 4)


def _get_query_gsc_stat(inv_url: InventoryURL, main_keyword: str) -> GSCQueryStat | None:
    """Return exact GSCQueryStat for `main_keyword` (NFC or accent-folded) if impressions > 0."""
    norm_kw = normalize_vietnamese_keyword(main_keyword)
    folded_kw = strip_vietnamese_accents(main_keyword)
    if not norm_kw:
        return None

    best: GSCQueryStat | None = None
    for q_stat in inv_url.top_gsc_queries:
        if q_stat.impressions <= 0:
            continue
        q_norm = normalize_vietnamese_keyword(q_stat.query)
        q_folded = strip_vietnamese_accents(q_stat.query)
        if q_norm == norm_kw or (folded_kw and q_folded == folded_kw):
            if best is None or q_stat.impressions > best.impressions:
                best = q_stat
    return best


def _url_has_gsc_impressions_for_keyword(inv_url: InventoryURL, main_keyword: str) -> bool:
    """Backward-compatible helper returning True if URL has any GSC impression for `main_keyword`."""
    return _get_query_gsc_stat(inv_url, main_keyword) is not None


def _match_existing_urls(
    node_vec: list[float],
    grp: KeywordGroup,
    inventory_urls: list[InventoryURL],
    inv_vectors: list[list[float]],
    inv_page_types: list[str],
    *,
    cannibal_threshold: float,
    gsc_min_query_impressions: int,
    gsc_min_impression_share: float,
    gsc_max_position: float,
    gsc_semantic_floor: float,
    vectors_normalized: bool = False,
) -> list[_UrlMatchCandidate]:
    """Layer 1: Find live existing URLs via strong semantic match OR substantive GSC + editorial relevance."""
    allow_gsc_match = not is_search_operator_query(grp.main_keyword)
    sim_fn = unit_cosine_similarity if vectors_normalized else cosine_similarity

    # Pre-compute per-URL exact GSC query stats (with guarded definitional fallback for 1-2 token keywords)
    query_stats: list[GSCQueryStat | None] = []
    for u, inferred_pt in zip(inventory_urls, inv_page_types):
        if not (allow_gsc_match and u.is_indexable_live):
            query_stats.append(None)
            continue
        exact_q = _get_query_gsc_stat(u, grp.main_keyword)
        if exact_q is not None:
            query_stats.append(exact_q)
        elif inferred_pt != "PROTECTED" and grp.search_intent != "NAVIGATIONAL":
            query_stats.append(_get_short_keyword_definitional_gsc_stat(u, grp.main_keyword))
        else:
            query_stats.append(None)
    total_kw_impressions = sum(q.impressions for q in query_stats if q is not None)
    gsc_strong_clicks_floor = round(max(0.32, gsc_semantic_floor - 0.13), 4)

    matched: list[_UrlMatchCandidate] = []
    for inv_url, inv_vec, inferred_pt, q_stat in zip(
        inventory_urls, inv_vectors, inv_page_types, query_stats
    ):
        if not inv_url.is_indexable_live:
            continue

        node_sim = sim_fn(node_vec, inv_vec)
        q_share = (
            round(q_stat.impressions / total_kw_impressions, 4)
            if (q_stat is not None and total_kw_impressions > 0)
            else 0.0
        )

        matched_by_semantic = (
            node_sim >= cannibal_threshold
            or _core_editorial_topic_match(grp.main_keyword, inv_url)
            or _short_keyword_definitional_topic_match(
                grp.main_keyword,
                inv_url,
                search_intent=grp.search_intent,
                inferred_page_type=inferred_pt,
            )
        )

        ed_overlap: float | None = None

        # Substantive GSC gate: requires real impressions/clicks, top-30 rank, meaningful share, AND editorial relevance
        matched_by_gsc = False
        if q_stat is not None:
            pos_ok = (q_stat.position <= gsc_max_position) if q_stat.position > 0 else True
            volume_ok = (
                q_stat.impressions >= gsc_min_query_impressions
                or q_stat.clicks >= 3
            )
            share_ok = q_share >= gsc_min_impression_share
            if pos_ok and volume_ok and share_ok:
                ed_overlap = _editorial_token_overlap(grp.main_keyword, inv_url)
                semantic_ok = (
                    node_sim >= gsc_semantic_floor
                    or ed_overlap >= 0.75
                    or (
                        q_stat.clicks >= 5
                        and q_stat.position <= 10.0
                        and node_sim >= gsc_strong_clicks_floor
                    )
                )
                if semantic_ok:
                    matched_by_gsc = True

        if matched_by_semantic or matched_by_gsc:
            if ed_overlap is None:
                ed_overlap = _editorial_token_overlap(grp.main_keyword, inv_url)
            matched.append(
                _UrlMatchCandidate(
                    inv_url=inv_url,
                    vec=inv_vec,
                    inferred_page_type=inferred_pt,
                    node_cosine=round(node_sim, 4),
                    editorial_overlap=ed_overlap,
                    q_stat=q_stat,
                    query_share=q_share,
                    matched_by_semantic=matched_by_semantic,
                    matched_by_gsc=matched_by_gsc,
                    is_protected=(inferred_pt == "PROTECTED"),
                )
            )

    expected_bucket = _page_type_bucket(grp.page_type)

    def _winner_sort_key(c: _UrlMatchCandidate) -> tuple[Any, ...]:
        cand_bucket = _page_type_bucket(c.inferred_page_type)
        if grp.search_intent == "NAVIGATIONAL":
            type_rank = 0
        elif c.is_protected:
            type_rank = 2
        elif cand_bucket == expected_bucket:
            type_rank = 0
        else:
            type_rank = 1

        q_clicks = c.q_stat.clicks if c.q_stat else 0
        q_imp = c.q_stat.impressions if c.q_stat else 0
        return (
            type_rank,
            -q_clicks,
            -c.inv_url.gsc_clicks_12m,
            -q_imp,
            -round(c.node_cosine, 2),
            -c.inv_url.gsc_impressions_12m,
            c.inv_url.gsc_avg_position if c.inv_url.gsc_avg_position is not None else 999.0,
            0 if c.inv_url.in_sitemap else 1,
            c.inv_url.url,
        )

    matched.sort(key=_winner_sort_key)
    return matched


def _evaluate_node_layer2(
    cluster: TopicalCluster,
    grp: KeywordGroup,
    role: NodeRole,
    matched: list[_UrlMatchCandidate],
    url_structure: SiteUrlStructure,
    used_norm_urls: set[str],
    brand_tokens: set[str],
    *,
    gsc_min_query_impressions: int,
    gsc_semantic_floor: float,
    pair_similarity_threshold: float,
) -> _DraftNodeWork:
    """Layer 2: Apply SEO+GEO Intent, Funnel/PageType & Pairwise URL Similarity Matrix."""
    if not matched:
        proposed = _propose_new_url(url_structure, grp.main_keyword, grp.page_type, used_norm_urls)
        return _DraftNodeWork(
            cluster=cluster,
            grp=grp,
            role=role,
            winner=None,
            action_tag="NEW",
            target_url=proposed,
        )

    winner = matched[0]
    non_cannibal, non_cannibal_reason = _is_non_cannibalizable_query(grp, brand_tokens)
    winner_bucket = _page_type_bucket(winner.inferred_page_type)
    pair_soft_floor = max(0.72, round(pair_similarity_threshold - 0.10, 4))

    pending: list[_PendingCannibalCandidate] = []
    diff_notes: list[str] = []

    if len(matched) >= 2:
        if non_cannibal:
            if len(matched) > 1:
                diff_notes.append(non_cannibal_reason)
        else:
            for cand in matched[1:]:
                # Guard 1: Never 301 protected E-E-A-T / structural / taxonomy pages
                if cand.is_protected:
                    diff_notes.append(
                        f"Bảo vệ trang nền tảng/E-E-A-T {cand.inv_url.url} — không đưa vào lệnh 301."
                    )
                    continue

                # Guard 2: Never 301 across different funnel buckets (Hub SERVICE vs Spoke BLOG) or into a PROTECTED page
                cand_bucket = _page_type_bucket(cand.inferred_page_type)
                if winner_bucket == "PROTECTED" or cand_bucket != winner_bucket:
                    diff_notes.append(
                        f"Giữ riêng {cand.inv_url.url} ({cand.inferred_page_type}) — khác loại trang/phễu hoặc trang đích được bảo vệ "
                        f"({winner.inferred_page_type}); ưu tiên cấu trúc Hub–Spoke & tối ưu internal link."
                    )
                    continue

                # Guard 3: Candidate must still meet editorial semantic floor (no stray boilerplate mentions)
                if cand.node_cosine < gsc_semantic_floor and cand.editorial_overlap < 0.75:
                    continue

                # Guard 4: Pairwise URL-to-URL similarity (both pages must actually target the same topic!)
                pair_sim = round(cosine_similarity(winner.vec, cand.vec), 4)
                pair_lex = _pair_editorial_overlap(winner.inv_url, cand.inv_url)
                core_pair_sim = _core_clause_overlap(winner.inv_url, cand.inv_url)

                if pair_sim < pair_soft_floor and pair_lex < 0.65 and core_pair_sim < 0.75:
                    diff_notes.append(
                        f"Giữ riêng {cand.inv_url.url} (pair_cosine={pair_sim:.2f}) — khác góc độ/sub-intent "
                        f"so với URL đích; giữ làm đơn vị trả lời độc lập cho GEO."
                    )
                    continue

                is_strong_pair = (
                    pair_sim >= pair_similarity_threshold
                    or pair_lex >= 0.65
                    or core_pair_sim >= 0.80
                    or (
                        winner.matched_by_semantic
                        and cand.matched_by_semantic
                        and pair_sim >= pair_soft_floor
                        and pair_lex >= 0.55
                    )
                )
                if is_strong_pair:
                    source_label = (
                        "GSC + tương đồng nội dung cao"
                        if (cand.matched_by_gsc and cand.matched_by_semantic)
                        else ("cạnh tranh GSC trực tiếp" if cand.matched_by_gsc else "trùng lặp chủ đề (Title/H1/Slug)")
                    )
                    pending.append(
                        _PendingCannibalCandidate(
                            cand=cand,
                            pair_cosine=pair_sim,
                            pair_lexical=pair_lex,
                            borderline=False,
                            default_reason=(
                                f"Cùng nhóm {cand.inferred_page_type}, {source_label} "
                                f"(pair_cosine={pair_sim:.2f})."
                            ),
                        )
                    )
                else:
                    # Borderline (0.72 <= pair_sim < 0.82): only forward to Layer 3 LLM if real GSC overlap exists
                    both_have_gsc = (
                        winner.q_stat is not None
                        and cand.q_stat is not None
                        and winner.q_stat.impressions >= gsc_min_query_impressions
                        and cand.q_stat.impressions >= gsc_min_query_impressions
                    )
                    if both_have_gsc or pair_lex >= 0.60:
                        pending.append(
                            _PendingCannibalCandidate(
                                cand=cand,
                                pair_cosine=pair_sim,
                                pair_lexical=pair_lex,
                                borderline=True,
                                default_reason=(
                                    f"Cạnh tranh cận intent (pair_cosine={pair_sim:.2f}) — cần phân tách góc độ "
                                    f"hoặc tối ưu lại internal link thay vì 301."
                                ),
                            )
                        )
                    else:
                        diff_notes.append(
                            f"Giữ riêng {cand.inv_url.url} (pair_cosine={pair_sim:.2f}) — chưa đủ bằng chứng trùng intent để 301."
                        )

    base_action = _single_url_action(winner)
    return _DraftNodeWork(
        cluster=cluster,
        grp=grp,
        role=role,
        winner=winner,
        action_tag="MERGE" if pending else base_action,
        target_url=winner.inv_url.url,
        pending_cannibals=pending,
        differentiation_notes=diff_notes,
    )


def _single_url_action(winner: _UrlMatchCandidate) -> ActionTag:
    """Choose KEEP vs REFRESH for a single matched live URL (never REFRESH protected E-E-A-T/structural pages)."""
    if winner.is_protected:
        return "KEEP"
    eff_pos = (
        winner.q_stat.position
        if (winner.q_stat is not None and winner.q_stat.position > 0)
        else winner.inv_url.gsc_avg_position
    )
    eff_clicks = (
        winner.q_stat.clicks
        if (winner.q_stat is not None and winner.q_stat.clicks > 0)
        else winner.inv_url.gsc_clicks_12m
    )
    if eff_pos is not None and eff_pos <= 3.0 and eff_clicks > 0:
        return "KEEP"
    return "REFRESH"


def _build_evidence(
    pending: _PendingCannibalCandidate,
    *,
    verdict: CannibalizationVerdict,
    reason: str,
    llm_verified: bool,
) -> CannibalEvidence:
    c = pending.cand
    if llm_verified:
        match_source = "gsc+semantic+llm" if (c.matched_by_gsc and c.matched_by_semantic) else (
            "gsc+llm" if c.matched_by_gsc else "semantic+llm"
        )
    else:
        match_source = "gsc+semantic" if (c.matched_by_gsc and c.matched_by_semantic) else (
            "gsc" if c.matched_by_gsc else "semantic"
        )
    return CannibalEvidence(
        url=c.inv_url.url,
        title=c.inv_url.title,
        h1=c.inv_url.h1,
        inferred_page_type=c.inferred_page_type,
        query_impressions=c.q_stat.impressions if c.q_stat else 0,
        query_clicks=c.q_stat.clicks if c.q_stat else 0,
        query_position=round(c.q_stat.position, 2) if (c.q_stat and c.q_stat.position > 0) else None,
        node_cosine=c.node_cosine,
        pair_cosine=pending.pair_cosine,
        match_source=match_source,
        verdict=verdict,
        reason=reason,
    )


def _apply_layer3_llm_verification(
    runtime: StrategyRuntime,
    works: list[_DraftNodeWork],
    *,
    domain: str,
    business_name: str,
    language: str,
    url_structure: SiteUrlStructure,
    used_norm_urls: set[str],
    enable_llm_verifier: bool,
    llm_batch_size: int = 12,
) -> dict[str, int]:
    """Layer 3: Batch LLM SEO+GEO Pairwise Judge on surviving candidates (with safe deterministic fallback)."""
    stats = {
        "llm_cases_evaluated": 0,
        "llm_confirmed_merge": 0,
        "llm_differentiated": 0,
        "llm_content_gap": 0,
        "llm_ignored": 0,
        "llm_fallback_used": 0,
    }

    candidate_indices = [idx for idx, w in enumerate(works) if w.pending_cannibals and w.winner is not None]
    if not candidate_indices:
        return stats

    judgments_by_idx: dict[int, _LLMCaseJudgment] = {}
    if enable_llm_verifier and hasattr(runtime.ai_router, "call_structured_with_usage"):
        try:
            system_prompt, user_template = load_prompt_template("stage5_cannibalization_judge.txt")
            for start in range(0, len(candidate_indices), max(1, llm_batch_size)):
                batch_indices = candidate_indices[start : start + llm_batch_size]
                payload: list[dict[str, Any]] = []
                for idx in batch_indices:
                    w = works[idx]
                    assert w.winner is not None
                    win = w.winner
                    payload.append(
                        {
                            "case_id": f"case_{idx}",
                            "main_keyword": w.grp.main_keyword,
                            "search_intent": w.grp.search_intent,
                            "expected_page_type": w.grp.page_type,
                            "primary_url": {
                                "url": win.inv_url.url,
                                "title": win.inv_url.title,
                                "h1": win.inv_url.h1,
                                "inferred_page_type": win.inferred_page_type,
                                "query_impressions": win.q_stat.impressions if win.q_stat else 0,
                                "query_clicks": win.q_stat.clicks if win.q_stat else 0,
                                "query_position": round(win.q_stat.position, 1) if win.q_stat else None,
                                "node_cosine": win.node_cosine,
                            },
                            "candidates": [
                                {
                                    "url": p.cand.inv_url.url,
                                    "title": p.cand.inv_url.title,
                                    "h1": p.cand.inv_url.h1,
                                    "inferred_page_type": p.cand.inferred_page_type,
                                    "query_impressions": p.cand.q_stat.impressions if p.cand.q_stat else 0,
                                    "query_clicks": p.cand.q_stat.clicks if p.cand.q_stat else 0,
                                    "query_position": round(p.cand.q_stat.position, 1) if p.cand.q_stat else None,
                                    "node_cosine": p.cand.node_cosine,
                                    "pair_cosine": p.pair_cosine,
                                }
                                for p in w.pending_cannibals
                            ],
                        }
                    )

                batch_num = (start // max(1, llm_batch_size)) + 1
                total_batches = max(
                    1, (len(candidate_indices) + max(1, llm_batch_size) - 1) // max(1, llm_batch_size)
                )
                llm_prog = 0.70 + (0.15 * (batch_num - 1) / total_batches)
                runtime.report_progress(
                    5,
                    f"Đang thẩm định cặp URL nghi ăn thịt bằng AI SEO+GEO (đợt {batch_num}/{total_batches}, {len(payload)} nhóm ứng viên)...",
                    stage_progress=llm_prog,
                )
                user_prompt = user_template.format(
                    case_count=len(payload),
                    domain=domain,
                    business_name=business_name or domain,
                    language=language,
                    cases_payload=json.dumps(payload, ensure_ascii=False, indent=2),
                )
                raw_res = runtime.ai_router.call_structured_with_usage(
                    task_name="stage4_intent_classifier",
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    response_model=CannibalizationJudgeBatch,
                    project_id=runtime.project.id,
                    job_id=runtime.job_id,
                )
                llm_res = raw_res[0] if isinstance(raw_res, tuple) and len(raw_res) >= 1 else None
                if isinstance(llm_res, CannibalizationJudgeBatch):
                    for case in llm_res.cases:
                        if case.case_id.startswith("case_"):
                            try:
                                parsed_idx = int(case.case_id.split("_", 1)[1])
                                judgments_by_idx[parsed_idx] = case
                            except ValueError:
                                continue
                else:
                    stats["llm_fallback_used"] += len(batch_indices)
        except Exception as exc:
            logger.warning("Stage 5 LLM pairwise cannibalization judge unavailable (%s); using deterministic Layer 0-2.", exc)
            stats["llm_fallback_used"] = len(candidate_indices)

    for idx in candidate_indices:
        w = works[idx]
        assert w.winner is not None
        judgment = judgments_by_idx.get(idx)

        if judgment is not None:
            stats["llm_cases_evaluated"] += 1
            verdict_by_norm_url = {
                normalize_url(cv.url): cv for cv in judgment.candidates if cv.url
            }

            # Content gap check: if LLM confirms primary URL does NOT answer main_keyword AND no MERGE_301
            has_any_merge = any(cv.verdict == "MERGE_301" for cv in judgment.candidates)
            if not judgment.primary_matches_intent and not has_any_merge:
                stats["llm_content_gap"] += 1
                w.winner = None
                w.action_tag = "NEW"
                w.target_url = _propose_new_url(
                    url_structure, w.grp.main_keyword, w.grp.page_type, used_norm_urls
                )
                w.confirmed_evidence = []
                gap_reason = (
                    judgment.primary_reason.strip()
                    or "Chưa có URL hiện hữu nào trả lời trực tiếp search intent chính — đề xuất viết bài NEW."
                )
                w.differentiation_notes.append(f"[CONTENT_GAP] {gap_reason}")
                continue

            confirmed: list[CannibalEvidence] = []
            for p in w.pending_cannibals:
                cv = verdict_by_norm_url.get(normalize_url(p.cand.inv_url.url))
                verdict: CannibalizationVerdict = cv.verdict if cv else (
                    "DIFFERENTIATE" if p.borderline else "MERGE_301"
                )
                reason = (cv.reason.strip() if (cv and cv.reason.strip()) else p.default_reason)

                if verdict == "MERGE_301":
                    stats["llm_confirmed_merge"] += 1
                    confirmed.append(
                        _build_evidence(p, verdict="MERGE_301", reason=reason, llm_verified=True)
                    )
                elif verdict == "DIFFERENTIATE":
                    stats["llm_differentiated"] += 1
                    w.differentiation_notes.append(f"Giữ riêng {p.cand.inv_url.url}: {reason}")
                elif verdict == "CONTENT_GAP":
                    stats["llm_content_gap"] += 1
                    w.differentiation_notes.append(f"Không gộp {p.cand.inv_url.url}: {reason}")
                else:
                    stats["llm_ignored"] += 1

            w.confirmed_evidence = confirmed
            w.action_tag = "MERGE" if confirmed else _single_url_action(w.winner)
        else:
            # Deterministic fallback: confirm strong pairs (>= pair_similarity_threshold), differentiate borderline
            confirmed = []
            for p in w.pending_cannibals:
                if not p.borderline:
                    confirmed.append(
                        _build_evidence(p, verdict="MERGE_301", reason=p.default_reason, llm_verified=False)
                    )
                else:
                    w.differentiation_notes.append(
                        f"Giữ riêng {p.cand.inv_url.url}: {p.default_reason}"
                    )
            w.confirmed_evidence = confirmed
            w.action_tag = "MERGE" if confirmed else _single_url_action(w.winner)

    return stats


def _resolve_global_redirect_conflicts(works: list[_DraftNodeWork]) -> dict[str, int]:
    """Global Conflict Resolution:
    0. Enforce 1-to-1 `target_url` ownership: merge duplicate non-NEW nodes pointing to the same live URL.
    1. A URL owned as `target_url` by any live-matched node may NEVER be 301'd in another node's `cannibal_urls`.
    2. Each `cannibal_url` may be assigned to AT MOST ONE `MERGE` node (the strongest pairwise match).
    3. Any `MERGE` node left with 0 `cannibal_urls` cleanly downgrades to `REFRESH` or `KEEP`.
    """
    merged_duplicate_targets = 0
    removed_target_conflicts = 0
    deduped_multi_merge = 0

    # 0. Deduplicate multiple non-NEW nodes that claimed the same live target_url
    owners_by_norm_url: dict[str, list[int]] = defaultdict(list)
    for idx, w in enumerate(works):
        if w.winner is not None and w.action_tag != "NEW":
            norm_t = normalize_url(w.target_url)
            if norm_t:
                owners_by_norm_url[norm_t].append(idx)

    dropped_indices: set[int] = set()
    for norm_t, idxs in owners_by_norm_url.items():
        if len(idxs) <= 1:
            continue
        idxs_sorted = sorted(
            idxs,
            key=lambda i: (
                0 if works[i].role == "PILLAR" else 1,
                -(works[i].grp.measured_market_volume or 0),
                -works[i].grp.total_search_volume,
                -(works[i].winner.q_stat.clicks if (works[i].winner and works[i].winner.q_stat) else 0),
                -(works[i].winner.node_cosine if works[i].winner else 0.0),
                works[i].grp.main_keyword,
            ),
        )
        primary_idx = idxs_sorted[0]
        primary = works[primary_idx]
        primary_norm_main = normalize_vietnamese_keyword(primary.grp.main_keyword)
        seen_sec = {primary_norm_main} | {
            normalize_vietnamese_keyword(s) for s in primary.grp.secondary_keywords if s.strip()
        }
        merged_sec = list(primary.grp.secondary_keywords)
        existing_ev_norms = {normalize_url(ev.url) for ev in primary.confirmed_evidence}

        for dup_idx in idxs_sorted[1:]:
            dup = works[dup_idx]
            dropped_indices.add(dup_idx)
            merged_duplicate_targets += 1
            if dup.role == "PILLAR" and primary.role != "PILLAR":
                primary.role = "PILLAR"
            for kw_cand in [dup.grp.main_keyword, *dup.grp.secondary_keywords]:
                nk = normalize_vietnamese_keyword(kw_cand)
                if nk and nk not in seen_sec:
                    seen_sec.add(nk)
                    merged_sec.append(kw_cand.strip())
            for ev in dup.confirmed_evidence:
                nev = normalize_url(ev.url)
                if nev and nev != norm_t and nev not in existing_ev_norms:
                    primary.confirmed_evidence.append(ev)
                    existing_ev_norms.add(nev)
            for note in dup.differentiation_notes:
                if note not in primary.differentiation_notes:
                    primary.differentiation_notes.append(note)
            primary.differentiation_notes.append(
                f"Gộp từ khóa '{dup.grp.main_keyword}' vào chung trang đích {primary.target_url} để tránh 2 node trùng URL."
            )
        primary.grp = primary.grp.model_copy(update={"secondary_keywords": merged_sec})
        if primary.confirmed_evidence:
            primary.action_tag = "MERGE"

    if dropped_indices:
        works[:] = [w for i, w in enumerate(works) if i not in dropped_indices]

    # 1. Collect all URLs actively kept as target_url by existing-URL nodes
    active_target_owner: dict[str, str] = {}
    for w in works:
        if w.winner is not None and w.action_tag != "NEW":
            norm_t = normalize_url(w.target_url)
            if norm_t and norm_t not in active_target_owner:
                active_target_owner[norm_t] = w.grp.main_keyword

    # Strip any cannibal URL that is another node's target_url
    for w in works:
        if not w.confirmed_evidence:
            continue
        self_norm = normalize_url(w.target_url)
        kept: list[CannibalEvidence] = []
        for ev in w.confirmed_evidence:
            norm_c = normalize_url(ev.url)
            if norm_c and norm_c != self_norm and norm_c in active_target_owner:
                removed_target_conflicts += 1
                owner_kw = active_target_owner[norm_c]
                w.differentiation_notes.append(
                    f"Gỡ xung đột 301 cho {ev.url} — URL này đang là trang đích của từ khóa '{owner_kw}'."
                )
                continue
            kept.append(ev)
        w.confirmed_evidence = kept

    # 2. Ensure each cannibal_url belongs to at most ONE MERGE node (highest pair_cosine, then query_impressions)
    best_owner_for_cannibal: dict[str, tuple[tuple[float, float, int], int]] = {}
    for idx, w in enumerate(works):
        for ev in w.confirmed_evidence:
            norm_c = normalize_url(ev.url)
            score = (ev.pair_cosine, ev.node_cosine, ev.query_impressions)
            prev = best_owner_for_cannibal.get(norm_c)
            if prev is None or score > prev[0]:
                best_owner_for_cannibal[norm_c] = (score, idx)

    for idx, w in enumerate(works):
        if not w.confirmed_evidence:
            continue
        filtered: list[CannibalEvidence] = []
        for ev in w.confirmed_evidence:
            norm_c = normalize_url(ev.url)
            winner_idx = best_owner_for_cannibal[norm_c][1]
            if winner_idx != idx:
                deduped_multi_merge += 1
                continue
            filtered.append(ev)
        w.confirmed_evidence = filtered

    # 3. Downgrade MERGE -> REFRESH/KEEP if no cannibal_urls remain
    for w in works:
        if w.action_tag == "MERGE" and not w.confirmed_evidence and w.winner is not None:
            w.action_tag = _single_url_action(w.winner)

    return {
        "merged_duplicate_target_nodes": merged_duplicate_targets,
        "removed_target_conflicts": removed_target_conflicts,
        "deduped_multi_merge_cannibals": deduped_multi_merge,
    }


# ---------------------------------------------------------------------------
# Main Stage 5 Entrypoint
# ---------------------------------------------------------------------------


def run_stage5_merge_cannibalization(
    runtime: StrategyRuntime,
    *,
    cannibal_threshold: float | None = None,
    zero_volume_threshold: float | None = None,
    enable_llm_verifier: bool | None = None,
) -> TopicalMapMergedArtifact:
    """Execute Stage 5 (Clean Editorial Embeddings -> Cluster Mapping -> 4-Layer SEO+GEO Cannibalization)."""
    source_ctx = runtime.load_source_context()
    draft = read_json_artifact(
        TopicalMapDraft, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT)
    )
    groups_artifact = read_json_artifact(
        KeywordGroupsArtifact, runtime.artifact_path(ARTIFACT_KEYWORD_GROUPS)
    )
    inv_path = runtime.artifact_path(ARTIFACT_INVENTORY)
    inventory = (
        read_json_artifact(InventoryArtifact, inv_path)
        if inv_path.exists()
        else InventoryArtifact(
            project_id=runtime.project.id,
            project_slug=runtime.project.slug,
            domain=source_ctx.domain,
        )
    )

    c_threshold = (
        cannibal_threshold
        if cannibal_threshold is not None
        else runtime.settings.cannibal_similarity_threshold
    )
    zv_threshold = (
        zero_volume_threshold
        if zero_volume_threshold is not None
        else runtime.settings.zero_volume_similarity_threshold
    )
    use_llm = (
        enable_llm_verifier
        if enable_llm_verifier is not None
        else runtime.settings.stage5_enable_llm_verifier
    )
    gsc_min_imp = runtime.settings.stage5_gsc_min_query_impressions
    gsc_min_share = runtime.settings.stage5_gsc_min_impression_share
    gsc_max_pos = runtime.settings.stage5_gsc_max_position
    gsc_sem_floor = runtime.settings.stage5_gsc_semantic_floor
    pair_sim_threshold = runtime.settings.stage5_pair_similarity_threshold

    clusters: list[TopicalCluster] = list(draft.clusters)
    if not clusters:
        clusters = [
            TopicalCluster(
                cluster_id="cluster_core_01",
                cluster_name=draft.central_entity or runtime.project.name,
                section="CORE",
                pillar_type="COMMERCIAL_PILLAR",
                pillar_topic=draft.central_entity or runtime.project.name,
            )
        ]

    groups: list[KeywordGroup] = [
        g for g in groups_artifact.groups if not is_search_operator_query(g.main_keyword)
    ]
    all_inv_urls: list[InventoryURL] = list(inventory.urls)
    inv_urls: list[InventoryURL] = [u for u in all_inv_urls if u.is_indexable_live]
    excluded_unhealthy_count = len(all_inv_urls) - len(inv_urls)

    brand_tokens = _extract_brand_tokens(
        domain=source_ctx.domain,
        business_name=source_ctx.business_name or runtime.project.name,
        project_slug=runtime.project.slug,
        central_entity=draft.central_entity,
    )
    inv_page_types = [_infer_url_page_type(u) for u in inv_urls]

    # 1. Assemble CLEAN editorial texts for batched embedding (NO stray top_gsc_queries polluting URL vectors!)
    def _build_cluster_profile_text(c: TopicalCluster, max_chars: int = 1600) -> str:
        """Keep cluster embedding input concise to avoid token truncation and vector dilution."""
        parts = [
            c.cluster_name,
            c.pillar_topic,
            *c.seed_keywords[:12],
            *c.planned_subtopics[:12],
        ]
        joined = " ".join(p.strip() for p in parts if (p or "").strip())
        return joined[:max_chars]

    cluster_texts = [_build_cluster_profile_text(c) for c in clusters]
    pillar_topic_texts = [c.pillar_topic or c.cluster_name for c in clusters]
    subtopic_entries: list[tuple[TopicalCluster, str]] = [
        (c, sub) for c in clusters for sub in c.planned_subtopics if sub.strip()
    ]
    subtopic_texts = [sub for _, sub in subtopic_entries]
    group_texts = [
        f"{g.main_keyword} {' '.join(g.secondary_keywords)}" for g in groups
    ]
    main_kw_texts = [g.main_keyword for g in groups]

    def _build_editorial_text(u: InventoryURL) -> str:
        parts: list[str] = []
        seen: set[str] = set()
        for raw in (u.title or "", u.h1 or "", (u.slug or "").replace("-", " ")):
            cleaned = re.split(r"\s*[|–—]\s*", raw.strip(), maxsplit=1)[0].strip()
            for bt in brand_tokens:
                if len(bt) >= 4:
                    cleaned = re.sub(rf"\s+-\s+{re.escape(bt)}\s*$", "", cleaned, flags=re.IGNORECASE).strip()
            key = strip_vietnamese_accents(cleaned)
            if cleaned and key and key not in seen:
                seen.add(key)
                parts.append(cleaned)
        return " ".join(parts) or u.url

    inv_texts = [_build_editorial_text(u) for u in inv_urls]

    all_texts = (
        cluster_texts
        + pillar_topic_texts
        + subtopic_texts
        + group_texts
        + main_kw_texts
        + inv_texts
    )
    runtime.report_progress(
        5,
        f"Đang tạo embedding biên tập cho {len(all_texts)} mục & kiểm định ăn thịt 4 tầng trên {len(inv_urls)} URL sống"
        + (
            f" (đã loại {excluded_unhealthy_count} URL 404/301/noindex/lỗi)..."
            if excluded_unhealthy_count > 0
            else "..."
        ),
        stage_progress=0.08,
    )
    all_vectors = (
        runtime.ai_router.embed_texts(
            all_texts, project_id=runtime.project.id, job_id=runtime.job_id
        )
        if all_texts
        else []
    )
    # Pre-normalize vectors once to L2 unit length so all downstream cosine loops use single C math.sumprod
    all_vectors = [normalize_unit_vector(v) for v in all_vectors]
    emb_meta = getattr(runtime.ai_router, "last_embedding_meta", None)
    is_lexical_fallback = isinstance(emb_meta, dict) and bool(emb_meta.get("degraded"))
    is_openai_emb = is_openai_embedding_meta(emb_meta)
    embedding_mode = (
        str(emb_meta.get("mode", "unknown")) if isinstance(emb_meta, dict) else "unknown"
    )
    embedding_provider = (
        str(emb_meta.get("provider", "")) if isinstance(emb_meta, dict) else ""
    )
    embedding_model = (
        str(emb_meta.get("model", "")) if isinstance(emb_meta, dict) else ""
    )
    emb_label = (
        f"{embedding_provider}/{embedding_model}"
        if (embedding_provider and embedding_model)
        else embedding_mode
    )
    runtime.report_progress(
        5,
        f"Đã hoàn tất embedding ({len(all_vectors)} vector · {emb_label}). Đang gán {len(groups)} nhóm từ khóa vào {len(clusters)} cụm & đối chiếu {len(inv_urls)} URL sống...",
        stage_progress=0.25,
    )

    # Calibrate default cosine thresholds when using OpenAI embeddings (text-embedding-3-* scores ~0.10-0.22 lower than Gemini)
    if cannibal_threshold is None:
        c_threshold = calibrate_similarity_threshold(c_threshold, emb_meta, openai_delta=0.12)
    if zero_volume_threshold is None:
        zv_threshold = calibrate_similarity_threshold(zv_threshold, emb_meta, openai_delta=0.12)
    gsc_sem_floor = calibrate_similarity_threshold(gsc_sem_floor, emb_meta, openai_delta=0.22)
    pair_sim_threshold = calibrate_similarity_threshold(pair_sim_threshold, emb_meta, openai_delta=0.08)
    zv_live_sim_threshold = calibrate_similarity_threshold(0.78, emb_meta, openai_delta=0.12)

    # Slice embeddings back by category
    offset = 0
    cluster_vecs = all_vectors[offset : offset + len(cluster_texts)]
    offset += len(cluster_texts)
    pillar_vecs = all_vectors[offset : offset + len(pillar_topic_texts)]
    offset += len(pillar_topic_texts)
    subtopic_vecs = all_vectors[offset : offset + len(subtopic_texts)]
    offset += len(subtopic_texts)
    group_vecs = all_vectors[offset : offset + len(group_texts)]
    offset += len(group_texts)
    main_kw_vecs = all_vectors[offset : offset + len(main_kw_texts)]
    offset += len(main_kw_texts)
    inv_vecs = all_vectors[offset : offset + len(inv_texts)]

    pillar_vec_by_cid = {c.cluster_id: v for c, v in zip(clusters, pillar_vecs)}
    subtopic_vecs_by_cid: dict[str, list[list[float]]] = defaultdict(list)
    for (cl_sub, _sub_txt), sv in zip(subtopic_entries, subtopic_vecs):
        subtopic_vecs_by_cid[cl_sub.cluster_id].append(sv)
    main_kw_vec_by_gid = {g.group_id: v for g, v in zip(groups, main_kw_vecs)}

    # 2. Map each KeywordGroup to its closest semantic Cluster
    groups_by_cluster: dict[str, list[tuple[KeywordGroup, list[float]]]] = defaultdict(list)
    for grp, g_vec in zip(groups, group_vecs):
        best_cluster = clusters[0]
        best_sim = -2.0
        for cl, cl_vec in zip(clusters, cluster_vecs):
            sim = unit_cosine_similarity(g_vec, cl_vec)
            if sim > best_sim:
                best_sim = sim
                best_cluster = cl
        groups_by_cluster[best_cluster.cluster_id].append((grp, g_vec))

    # Infer real site URL structure from live inventory (never fabricate nonexistent /blog/ or /dich-vu/)
    url_structure = infer_site_url_structure(
        domain=source_ctx.domain,
        inventory_urls=all_inv_urls,
        explicit_prefixes=source_ctx.url_prefixes,
    )

    # Track all known inventory URLs (including 301s) to avoid proposing conflicting NEW URLs
    used_norm_urls: set[str] = {
        normalize_url(u.url) for u in all_inv_urls if normalize_url(u.url)
    }

    # 3. Layers 0 -> 2: Assign PILLAR vs SUPPORTING + Match URLs + Filter Cannibalization Candidates
    draft_works: list[_DraftNodeWork] = []
    total_groups_count = max(1, len(groups))
    processed_groups_count = 0
    last_progress_report_ts = time.monotonic()
    for cl in clusters:
        assigned = groups_by_cluster.get(cl.cluster_id, [])
        if not assigned:
            continue

        p_vec = pillar_vec_by_cid[cl.cluster_id]

        def _pillar_type_fit(g: KeywordGroup) -> int:
            if cl.pillar_type == "COMMERCIAL_PILLAR":
                return 0 if (g.page_type in ("SERVICE_PRODUCT_PAGE", "CATEGORY_PAGE") or g.search_intent in ("COMMERCIAL", "TRANSACTIONAL")) else 1
            return 0 if g.page_type in ("BLOG_GUIDE", "COMPARISON", "TOOL_CALCULATOR") else 1

        ranked = sorted(
            assigned,
            key=lambda item: (
                _pillar_type_fit(item[0]),
                -(item[0].measured_market_volume if item[0].measured_market_volume is not None else -1),
                -item[0].total_search_volume,
                -round(unit_cosine_similarity(item[1], p_vec), 3),
                len(item[0].main_keyword),
                item[0].main_keyword,
            ),
        )
        pillar_gid = ranked[0][0].group_id

        for grp, g_vec in ranked:
            role: NodeRole = "PILLAR" if grp.group_id == pillar_gid else "SUPPORTING"
            match_vec = main_kw_vec_by_gid.get(grp.group_id, g_vec)
            matched = _match_existing_urls(
                node_vec=match_vec,
                grp=grp,
                inventory_urls=inv_urls,
                inv_vectors=inv_vecs,
                inv_page_types=inv_page_types,
                cannibal_threshold=c_threshold,
                gsc_min_query_impressions=gsc_min_imp,
                gsc_min_impression_share=gsc_min_share,
                gsc_max_position=gsc_max_pos,
                gsc_semantic_floor=gsc_sem_floor,
                vectors_normalized=True,
            )
            work = _evaluate_node_layer2(
                cluster=cl,
                grp=grp,
                role=role,
                matched=matched,
                url_structure=url_structure,
                used_norm_urls=used_norm_urls,
                brand_tokens=brand_tokens,
                gsc_min_query_impressions=gsc_min_imp,
                gsc_semantic_floor=gsc_sem_floor,
                pair_similarity_threshold=pair_sim_threshold,
            )
            draft_works.append(work)
            processed_groups_count += 1
            now_mono = time.monotonic()
            if (
                processed_groups_count % 200 == 0
                or processed_groups_count == len(groups)
                or (now_mono - last_progress_report_ts) >= 4.0
            ):
                last_progress_report_ts = now_mono
                match_prog = 0.28 + 0.40 * (processed_groups_count / total_groups_count)
                runtime.report_progress(
                    5,
                    f"Đang đối chiếu & kiểm định ăn thịt: {processed_groups_count}/{len(groups)} nhóm từ khóa trên {len(inv_urls)} URL sống...",
                    stage_progress=match_prog,
                )

    # 4. Layer 3: LLM SEO+GEO Pairwise Verification on surviving cannibal candidates
    llm_stats = _apply_layer3_llm_verification(
        runtime,
        draft_works,
        domain=source_ctx.domain,
        business_name=source_ctx.business_name or runtime.project.name,
        language=source_ctx.language,
        url_structure=url_structure,
        used_norm_urls=used_norm_urls,
        enable_llm_verifier=use_llm,
    )

    # 5. Global Conflict Resolution (Zero Redirect Conflicts & Unique Cannibal Ownership)
    conflict_stats = _resolve_global_redirect_conflicts(draft_works)

    # Materialize RoadmapNodes from KeywordGroups
    raw_nodes: list[RoadmapNode] = []
    for w in draft_works:
        win = w.winner
        q_stat = win.q_stat if win else None
        # Prefer exact query-level GSC position for Quick-Win scoring when available; fallback to URL average
        eff_gsc_pos = (
            round(q_stat.position, 2)
            if (q_stat is not None and q_stat.position > 0)
            else (win.inv_url.gsc_avg_position if win else None)
        )
        eff_gsc_clicks = win.inv_url.gsc_clicks_12m if win else 0
        biz_weight = _compute_business_value_weight(
            topic_text=f"{w.grp.main_keyword} {w.cluster.cluster_name}",
            section=w.cluster.section,
            page_type=w.grp.page_type,
            service_weights=source_ctx.service_business_weights,
            core_services=source_ctx.core_products_services,
        )
        raw_nodes.append(
            RoadmapNode(
                node_id="",  # assigned deterministically after sorting
                cluster_id=w.cluster.cluster_id,
                role=w.role,
                section=w.cluster.section,
                is_zero_volume_authority=False,
                keyword_group_id=w.grp.group_id,
                main_keyword=w.grp.main_keyword,
                secondary_keywords=list(w.grp.secondary_keywords),
                search_intent=w.grp.search_intent,
                page_type=w.grp.page_type,
                total_search_volume=w.grp.total_search_volume,
                measured_market_volume=w.grp.measured_market_volume,
                demand_metric_type=w.grp.demand_metric_type,
                measured_keyword_ratio=w.grp.measured_keyword_ratio,
                business_value_weight=biz_weight,
                avg_kd=w.grp.avg_kd,
                avg_cpc=w.grp.avg_cpc,
                cpc_currency=w.grp.cpc_currency,
                gsc_avg_position=eff_gsc_pos,
                gsc_clicks_12m=eff_gsc_clicks,
                keyword_gsc_impressions=q_stat.impressions if q_stat is not None else None,
                keyword_gsc_clicks=q_stat.clicks if q_stat is not None else None,
                keyword_gsc_position=(
                    round(q_stat.position, 2)
                    if (q_stat is not None and q_stat.position > 0)
                    else None
                ),
                target_url="" if w.action_tag == "NEW" else w.target_url,
                action_tag=w.action_tag,
                cannibal_urls=[ev.url for ev in w.confirmed_evidence],
                cannibal_evidence=list(w.confirmed_evidence),
                differentiation_notes=list(dict.fromkeys(w.differentiation_notes)),
            )
        )

    # 6. Retain Zero-Volume Authority planned_subtopics not covered by any KeywordGroup (cosine < 0.72)
    # Before emitting a NEW node, check if an existing live non-protected URL already covers the subtopic!
    clusters_with_pillar: set[str] = {
        n.cluster_id for n in raw_nodes if n.role == "PILLAR"
    }
    owner_by_live_norm: dict[str, RoadmapNode] = {}
    for n in raw_nodes:
        if n.action_tag != "NEW":
            nt = normalize_url(n.target_url)
            if nt and nt not in owner_by_live_norm:
                owner_by_live_norm[nt] = n
        for cu in n.cannibal_urls:
            nc = normalize_url(cu)
            if nc and nc not in owner_by_live_norm:
                owner_by_live_norm[nc] = n

    live_candidates_idx = [
        i for i, u in enumerate(inv_urls) if inv_page_types[i] != "PROTECTED"
    ]
    zv_reused_live_count = 0
    zv_deduped_claimed_live_count = 0

    runtime.report_progress(
        5,
        f"Đang rà soát {len(subtopic_entries)} chủ đề Zero-Volume & phân bổ URL hiện hữu vào các cụm chủ đề...",
        stage_progress=0.87,
    )
    for (cl, subtopic), sub_vec in zip(subtopic_entries, subtopic_vecs):
        max_sim = max(
            (unit_cosine_similarity(sub_vec, g_vec) for g_vec in group_vecs),
            default=0.0,
        )
        if max_sim < zv_threshold:
            role_zv: NodeRole = (
                "PILLAR" if cl.cluster_id not in clusters_with_pillar else "SUPPORTING"
            )
            page_type = (
                "SERVICE_PRODUCT_PAGE"
                if (role_zv == "PILLAR" and cl.pillar_type == "COMMERCIAL_PILLAR")
                else "BLOG_GUIDE"
            )
            zv_weight = _compute_business_value_weight(
                topic_text=f"{subtopic} {cl.cluster_name}",
                section=cl.section,
                page_type=page_type,
                service_weights=source_ctx.service_business_weights,
                core_services=source_ctx.core_products_services,
            )

            # Check ALL existing live non-protected URLs (both claimed and unclaimed)
            # to prevent creating duplicate NEW nodes for articles already live on the site.
            best_live_match: tuple[float, int] | None = None
            for i in live_candidates_idx:
                u = inv_urls[i]
                sim_u = unit_cosine_similarity(sub_vec, inv_vecs[i])
                u_texts = [t for t in (u.h1, u.title) if t] or [(u.slug or "").replace("-", " ")]
                lex_u = max(topic_score(subtopic, t) for t in u_texts)
                score_u = max(sim_u, lex_u)
                if sim_u >= zv_live_sim_threshold or lex_u >= 0.72:
                    if best_live_match is None or score_u > best_live_match[0]:
                        best_live_match = (score_u, i)

            if best_live_match is not None:
                matched_u = inv_urls[best_live_match[1]]
                nu = normalize_url(matched_u.url)
                existing_owner = owner_by_live_norm.get(nu)
                if existing_owner is not None:
                    zv_deduped_claimed_live_count += 1
                    note = (
                        f"Đã bao phủ chủ đề Zero-Volume '{subtopic}' "
                        f"(khớp bài hiện hữu {matched_u.url}); không tạo bài NEW trùng lặp."
                    )
                    if note not in existing_owner.differentiation_notes:
                        existing_owner.differentiation_notes.append(note)
                    continue

                if role_zv == "PILLAR":
                    clusters_with_pillar.add(cl.cluster_id)
                zv_reused_live_count += 1
                matched_action: ActionTag = (
                    "KEEP"
                    if (matched_u.gsc_avg_position is not None and matched_u.gsc_avg_position <= 3.0 and matched_u.gsc_clicks_12m > 0)
                    else "REFRESH"
                )
                zv_node = RoadmapNode(
                    node_id="",
                    cluster_id=cl.cluster_id,
                    role=role_zv,
                    section=cl.section,
                    is_zero_volume_authority=True,
                    keyword_group_id=None,
                    main_keyword=subtopic,
                    secondary_keywords=[],
                    search_intent="INFORMATIONAL",
                    page_type=inv_page_types[best_live_match[1]] if inv_page_types[best_live_match[1]] in ("BLOG_GUIDE", "COMPARISON", "CATEGORY_PAGE", "SERVICE_PRODUCT_PAGE", "TOOL_CALCULATOR") else page_type,
                    total_search_volume=0,
                    measured_market_volume=None,
                    demand_metric_type="UNMEASURED",
                    measured_keyword_ratio=0.0,
                    business_value_weight=zv_weight,
                    zero_volume_editorial_rationale=(
                        f"Khớp bài viết hiện hữu cho chủ đề chuyên môn thuộc cụm '{cl.cluster_name}' "
                        "(không tạo bài NEW trùng lặp)."
                    ),
                    avg_kd=None,
                    gsc_avg_position=matched_u.gsc_avg_position,
                    gsc_clicks_12m=matched_u.gsc_clicks_12m,
                    target_url=matched_u.url,
                    action_tag=matched_action,
                    cannibal_urls=[],
                )
                raw_nodes.append(zv_node)
                if nu:
                    owner_by_live_norm[nu] = zv_node
                continue

            if role_zv == "PILLAR":
                clusters_with_pillar.add(cl.cluster_id)
            raw_nodes.append(
                RoadmapNode(
                    node_id="",
                    cluster_id=cl.cluster_id,
                    role=role_zv,
                    section=cl.section,
                    is_zero_volume_authority=True,
                    keyword_group_id=None,
                    main_keyword=subtopic,
                    secondary_keywords=[],
                    search_intent="INFORMATIONAL",
                    page_type=page_type,
                    total_search_volume=0,
                    measured_market_volume=None,
                    demand_metric_type="UNMEASURED",
                    measured_keyword_ratio=0.0,
                    business_value_weight=zv_weight,
                    zero_volume_editorial_rationale=(
                        f"Chủ đề chuyên môn bắt buộc thuộc cụm '{cl.cluster_name}' "
                        "(Topical Authority / E-E-A-T) cần bao phủ ngữ nghĩa dù chưa có dữ liệu Search Volume đo lường."
                    ),
                    avg_kd=None,
                    gsc_avg_position=None,
                    gsc_clicks_12m=0,
                    target_url="",
                    action_tag="NEW",
                    cannibal_urls=[],
                )
            )

    # Ensure every cluster with nodes has a deterministic ordering and clean node_ids
    raw_nodes.sort(
        key=lambda n: (
            0 if n.section == "CORE" else 1,
            n.cluster_id,
            0 if n.role == "PILLAR" else 1,
            1 if n.is_zero_volume_authority else 0,
            -n.total_search_volume,
            n.main_keyword,
        )
    )
    final_nodes = [
        node.model_copy(update={"node_id": f"node_{idx:03d}"})
        for idx, node in enumerate(raw_nodes, start=1)
    ]

    # 7. Two-way mapping: assign remaining unmapped live URLs to their best semantic cluster as KEEP nodes
    # using the already-computed `inv_vecs`, `cluster_vecs`, `pillar_vecs`, and `subtopic_vecs` (zero extra API cost).
    mapped_or_source_norms: set[str] = {
        normalize_url(n.target_url) for n in final_nodes if n.action_tag != "NEW"
    }
    for n in final_nodes:
        for cu in n.cannibal_urls:
            nc = normalize_url(cu)
            if nc:
                mapped_or_source_norms.add(nc)

    existing_ids = {n.node_id for n in final_nodes}
    semantic_backfill_count = 0
    for i, u in enumerate(inv_urls):
        if inv_page_types[i] == "PROTECTED":
            continue
        nu = normalize_url(u.url)
        if not nu or nu in mapped_or_source_norms:
            continue
        if matches_negative_scope(
            f"{u.title or ''} {u.h1 or ''} {(u.slug or '').replace('-', ' ')}",
            source_ctx.negative_scope,
        ):
            continue

        # Score each cluster by its concise profile, pillar topic, and best subtopic vector
        scored_clusters: list[tuple[float, int]] = []
        u_vec = inv_vecs[i]
        for ci, cl in enumerate(clusters):
            c_sim = max(
                unit_cosine_similarity(u_vec, cluster_vecs[ci]),
                unit_cosine_similarity(u_vec, pillar_vecs[ci]),
                max(
                    (unit_cosine_similarity(u_vec, sv) for sv in subtopic_vecs_by_cid.get(cl.cluster_id, ())),
                    default=-1.0,
                ),
            )
            scored_clusters.append((c_sim, ci))
        scored_clusters.sort(key=lambda item: (-item[0], item[1]))
        best_sim, best_cl_idx = scored_clusters[0]
        second_sim = scored_clusters[1][0] if len(scored_clusters) > 1 else 0.0
        sim_margin = best_sim - second_sim

        if is_lexical_fallback:
            # In degraded lexical-hash mode, require clear margin here and let reconcile_nodes' IDF matcher handle the rest
            should_assign = best_sim >= 0.55 and sim_margin >= 0.04
        elif is_openai_emb:
            should_assign = (best_sim >= 0.36 and sim_margin >= 0.03) or best_sim >= 0.56
        else:
            should_assign = (best_sim >= 0.52 and sim_margin >= 0.03) or best_sim >= 0.72

        if should_assign:
            cl = clusters[best_cl_idx]
            keep_node = existing_node(u, cl)
            if keep_node.node_id not in existing_ids:
                keep_node.differentiation_notes = [
                    f"URL hiện hữu được gắn tự động vào cụm '{cl.cluster_name}' bằng embedding (cosine={best_sim:.2f}, mode={embedding_mode}); KEEP, không tự đưa vào hàng đợi viết."
                ]
                final_nodes.append(keep_node)
                existing_ids.add(keep_node.node_id)
                mapped_or_source_norms.add(nu)
                semantic_backfill_count += 1

    runtime.report_progress(
        5,
        f"Đang đồng bộ phủ URL toàn site (reconcile {len(final_nodes)} mục) & lưu kết quả Chặng 5...",
        stage_progress=0.95,
    )
    final_nodes, coverage = reconcile_nodes(inventory, draft, final_nodes, source_ctx)
    write_json_artifact(coverage, runtime.artifact_path(COVERAGE_FILE))

    artifact = TopicalMapMergedArtifact(
        project_id=runtime.project.id,
        project_slug=runtime.project.slug,
        domain=source_ctx.domain,
        nodes=final_nodes,
    )
    write_json_artifact(artifact, runtime.artifact_path(ARTIFACT_TOPICAL_MAP_MERGED))

    tag_counts = {
        tag: sum(1 for n in final_nodes if n.action_tag == tag)
        for tag in ("NEW", "REFRESH", "MERGE", "KEEP")
    }
    runtime.project_service.record_audit_log(
        project_id=runtime.project.id,
        job_id=runtime.job_id,
        actor="strategy_stage5",
        action="strategy.stage5_merge_cannibalization_completed",
        target_type="artifact",
        target_id=ARTIFACT_TOPICAL_MAP_MERGED,
        details={
            "total_nodes": len(final_nodes),
            "zero_volume_authority_count": sum(
                1 for n in final_nodes if n.is_zero_volume_authority
            ),
            "zv_reused_live_count": zv_reused_live_count,
            "zv_deduped_claimed_live_count": zv_deduped_claimed_live_count,
            "semantic_backfill_count": semantic_backfill_count,
            "embedding_mode": embedding_mode,
            "embedding_provider": embedding_provider,
            "embedding_model": embedding_model,
            "embedding_degraded": is_lexical_fallback,
            "embedding_thresholds_calibrated_for_openai": is_openai_emb,
            "action_counts": tag_counts,
            "live_inventory_url_count": len(inv_urls),
            "excluded_unhealthy_url_count": excluded_unhealthy_count,
            "protected_url_count": sum(1 for pt in inv_page_types if pt == "PROTECTED"),
            "brand_tokens": sorted(brand_tokens),
            "url_structure_prefixes": url_structure.prefix_by_page_type,
            "url_structure_trailing_slash": url_structure.trailing_slash,
            "cannibal_threshold": c_threshold,
            "pair_similarity_threshold": pair_sim_threshold,
            "gsc_min_query_impressions": gsc_min_imp,
            "gsc_semantic_floor": gsc_sem_floor,
            "zero_volume_threshold": zv_threshold,
            "llm_verification": llm_stats,
            "conflict_resolution": conflict_stats,
        },
    )
    return artifact
