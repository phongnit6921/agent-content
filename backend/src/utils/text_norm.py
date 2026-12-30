"""Deterministic Vietnamese text normalization, URL cleaning, negative scope & cosine similarity."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

NON_HTML_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".webp",
        ".svg",
        ".ico",
        ".bmp",
        ".tiff",
        ".avif",
        ".pdf",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".zip",
        ".rar",
        ".7z",
        ".tar",
        ".gz",
        ".mp3",
        ".mp4",
        ".wav",
        ".avi",
        ".mov",
        ".webm",
        ".css",
        ".js",
        ".json",
        ".xml",
        ".txt",
        ".csv",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
    }
)

TRACKING_QUERY_PREFIXES: tuple[str, ...] = ("utm_",)
TRACKING_QUERY_KEYS: frozenset[str] = frozenset(
    {
        "fbclid",
        "gclid",
        "yclid",
        "msclkid",
        "mc_cid",
        "mc_eid",
        "ref",
        "ref_src",
        "_ga",
        "_gl",
    }
)


def normalize_vietnamese_keyword(text: str) -> str:
    """Normalize a Vietnamese/Unicode keyword to lowercase NFC with single spaces."""
    if not text:
        return ""
    nfc = unicodedata.normalize("NFC", text).strip().lower()
    collapsed = re.sub(r"\s+", " ", nfc)
    return collapsed.strip(" \t\r\n,.;:|/\\")


def strip_vietnamese_accents(text: str) -> str:
    """Convert Vietnamese characters (including đ/Đ) into plain lowercase ASCII."""
    if not text:
        return ""
    nfc = unicodedata.normalize("NFC", text).lower()
    replaced = nfc.replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped).strip()


def slugify(text: str, max_length: int = 96) -> str:
    """Generate a clean SEO URL slug from Vietnamese or English text."""
    ascii_text = strip_vietnamese_accents(text)
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    if len(slug) > max_length:
        slug = slug[:max_length].rstrip("-")
    return slug or "untitled"


def extract_url_slug(url: str) -> str:
    """Extract the last path segment slug from a URL (returns 'home' for root)."""
    parsed = urlsplit(url.strip())
    path = parsed.path.strip("/")
    if not path:
        return "home"
    segment = path.split("/")[-1]
    segment = re.sub(r"\.(html?|php|aspx?)$", "", segment, flags=re.IGNORECASE)
    return slugify(segment) or "home"


def normalize_url(url: str) -> str:
    """Canonicalize URL by removing fragments, tracking query params, and trailing slashes."""
    raw = (url or "").strip()
    if not raw:
        return ""
    if not raw.lower().startswith(("http://", "https://")):
        raw = f"https://{raw}"

    parts = urlsplit(raw)
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    if netloc.endswith(":80") and scheme == "http":
        netloc = netloc[:-3]
    elif netloc.endswith(":443") and scheme == "https":
        netloc = netloc[:-4]

    path = re.sub(r"/{2,}", "/", parts.path or "/")
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    filtered_qs = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not any(k.lower().startswith(p) for p in TRACKING_QUERY_PREFIXES)
        and k.lower() not in TRACKING_QUERY_KEYS
    ]
    filtered_qs.sort()
    query = urlencode(filtered_qs)

    return urlunsplit((scheme, netloc, path, query, ""))


SEARCH_OPERATOR_RE = re.compile(
    r"(?:^|\s)(?:site|inurl|allinurl|intitle|allintitle|intext|allintext|cache|filetype|ext|related|info|link):\S+",
    flags=re.IGNORECASE,
)


def is_search_operator_query(text: str) -> bool:
    """Return True for non-editorial Google search operator queries (e.g. `site:domain.vn`) or raw URLs."""
    raw = (text or "").strip()
    if not raw:
        return False
    lowered = raw.lower()
    if lowered.startswith(("http://", "https://")):
        return True
    return bool(SEARCH_OPERATOR_RE.search(raw))


def is_non_html_asset_url(url: str) -> bool:
    """Return True if URL points to a binary/media/document asset rather than an HTML page."""
    parsed = urlsplit((url or "").strip())
    path_lower = parsed.path.lower()
    return any(path_lower.endswith(ext) for ext in NON_HTML_EXTENSIONS)


def matches_negative_scope(text: str, negative_scope: list[str]) -> bool:
    """Check whether text matches any negative scope term (NFC, accent-folded, or regex)."""
    if not text or not negative_scope:
        return False
    norm_text = normalize_vietnamese_keyword(text)
    folded_text = strip_vietnamese_accents(text)

    for raw_term in negative_scope:
        term = (raw_term or "").strip()
        if not term:
            continue
        if term.lower().startswith("regex:"):
            pattern = term[6:].strip()
            if not pattern:
                continue
            try:
                if re.search(pattern, norm_text, flags=re.IGNORECASE) or re.search(
                    pattern, folded_text, flags=re.IGNORECASE
                ):
                    return True
            except re.error:
                if pattern.lower() in norm_text or pattern.lower() in folded_text:
                    return True
            continue

        norm_term = normalize_vietnamese_keyword(term)
        folded_term = strip_vietnamese_accents(term)
        if not norm_term:
            continue
        # Skip long prose editorial sentences accidentally pasted into negative_scope
        if len(norm_term.split()) >= 8:
            continue
        # Short single tokens (<= 3 chars) require word-boundary matching to avoid accidental substring hits
        if " " not in folded_term and len(folded_term) <= 3:
            pat_norm = rf"(?<!\w){re.escape(norm_term)}(?!\w)"
            pat_folded = rf"(?<!\w){re.escape(folded_term)}(?!\w)"
            if re.search(pat_norm, norm_text) or re.search(pat_folded, folded_text):
                return True
            continue
        if norm_term in norm_text:
            return True
        if folded_term and folded_term in folded_text:
            return True
    return False


_STANDALONE_NOISE_FOLDED: frozenset[str] = frozenset(
    {
        # Vietnamese/English generic stopwords, single verbs & media nouns
        "co", "khong", "la", "va", "cua", "cho", "voi", "tu", "tai", "trong", "ve",
        "nhu", "khi", "nen", "duoc", "bi", "cach", "giai", "dap an", "xem", "tai ve",
        "download", "anh", "hinh", "hinh anh", "image", "images", "photo", "video",
        "clip", "pdf", "word", "doc", "file", "link", "web", "app", "tra cuu",
        "tim kiem", "tin tuc", "moi nhat", "hom nay", "tong hop", "danh sach", "top",
        "review", "la gi", "bao nhieu", "o dau", "nhu the nao", "tai sao", "vi sao",
        "tap hoa", "de thi", "bai tap", "toan", "ly", "hoa", "van", "su", "dia",
        "sinh", "tieng anh", "ngoai ngu", "tin", "hoc", "truong", "nganh", "diem",
        # Standalone Vietnam regions & major cities/provinces (when no topic is attached)
        "viet nam", "mien bac", "mien trung", "mien nam", "ha noi", "tp hcm", "tphcm",
        "ho chi minh", "tp ho chi minh", "sai gon", "da nang", "can tho", "hai phong",
        "binh duong", "dong nai", "hue", "nha trang", "vung tau", "bac ninh", "nghe an",
        "thanh hoa", "quang ninh", "thai nguyen", "nam dinh", "thai binh", "hai duong",
        "hung yen", "vinh phuc", "ha nam", "ninh binh", "phu tho", "bac giang",
    }
)

_TRIPLE_CHAR_RE = re.compile(r"(.)\1\1", flags=re.IGNORECASE)
_DUP_D_TYPO_RE = re.compile(r"(?:^|\s)(?:dđ|đd)[a-zà-ỹ]", flags=re.IGNORECASE)
_HAS_LETTER_RE = re.compile(r"[a-zA-ZÀ-ỹ]")


def is_low_quality_keyword_noise(
    text: str,
    *,
    allowed_short_tokens: set[str] | None = None,
) -> tuple[bool, str]:
    """Layer-1 deterministic hygiene check for obviously non-SEO garbage queries."""
    norm = normalize_vietnamese_keyword(text)
    if not norm:
        return True, "empty"
    if is_search_operator_query(norm):
        return True, "search_operator"
    if not _HAS_LETTER_RE.search(norm):
        return True, "no_letters"

    folded = strip_vietnamese_accents(norm)
    compact = re.sub(r"[^a-z0-9]", "", folded)
    words = [w for w in norm.split(" ") if w]
    allowed = {strip_vietnamese_accents(t).strip() for t in (allowed_short_tokens or set()) if t}

    if len(words) > 14 or len(norm) > 110:
        return True, "too_long"

    if len(compact) <= 2 and folded not in allowed and compact not in allowed:
        return True, "too_short"

    # Single-letter spaced fragments like "h v", "thi s" -> catch "a b" where all words len==1
    if len(words) >= 2 and all(len(w) == 1 for w in words):
        return True, "single_char_tokens"

    if folded in _STANDALONE_NOISE_FOLDED and folded not in allowed:
        return True, "generic_standalone"

    if _DUP_D_TYPO_RE.search(norm) or _TRIPLE_CHAR_RE.search(folded):
        return True, "obvious_typo"

    return False, ""


_HAS_MATH_SUMPROD = hasattr(math, "sumprod")


def normalize_unit_vector(vec: list[float]) -> list[float]:
    """Return an L2-normalized copy of `vec` (or `vec` itself if already unit-length/zero)."""
    if not vec:
        return vec
    norm_sq = math.sumprod(vec, vec) if _HAS_MATH_SUMPROD else sum(x * x for x in vec)
    if norm_sq <= 0.0 or abs(norm_sq - 1.0) <= 1e-6:
        return vec
    inv_norm = 1.0 / math.sqrt(norm_sq)
    return [x * inv_norm for x in vec]


def unit_cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Fast cosine similarity for pre-normalized L2 unit vectors using C-level math.sumprod."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    score = (
        math.sumprod(vec_a, vec_b)
        if _HAS_MATH_SUMPROD
        else sum(a * b for a, b in zip(vec_a, vec_b))
    )
    return max(-1.0, min(1.0, round(score, 6)))


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length float vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    if _HAS_MATH_SUMPROD:
        dot = math.sumprod(vec_a, vec_b)
        norm_a = math.sumprod(vec_a, vec_a)
        norm_b = math.sumprod(vec_b, vec_b)
    else:
        dot = 0.0
        norm_a = 0.0
        norm_b = 0.0
        for a, b in zip(vec_a, vec_b):
            dot += a * b
            norm_a += a * a
            norm_b += b * b
    denom = math.sqrt(norm_a * norm_b)
    if denom <= 0.0:
        return 0.0
    score = dot / denom
    return max(-1.0, min(1.0, round(score, 6)))


def build_lexical_vectors(texts: list[str], dim: int = 128) -> list[list[float]]:
    """Compute deterministic character/token n-gram feature-hashed unit vectors (pure Python)."""
    vectors: list[list[float]] = []
    for text in texts:
        values = [0.0] * dim
        folded = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]+", " ", strip_vietnamese_accents(text or ""))).strip()
        tokens = [t for t in folded.split(" ") if t]

        def _accumulate(feature: str, weight: float) -> None:
            digest = hashlib.sha256(feature.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "big") % dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            values[idx] += sign * weight
            idx2 = int.from_bytes(digest[5:9], "big") % dim
            sign2 = 1.0 if (digest[9] & 1) == 0 else -1.0
            values[idx2] += sign2 * (weight * 0.5)

        for tok in tokens:
            _accumulate(f"tok:{tok}", 3.0)
        for i in range(len(tokens) - 1):
            _accumulate(f"bi:{tokens[i]}_{tokens[i + 1]}", 2.0)

        compact = folded.replace(" ", "_")
        if len(compact) >= 3:
            for i in range(len(compact) - 2):
                _accumulate(f"c3:{compact[i : i + 3]}", 0.6)

        _accumulate(f"raw:{text}", 0.08)

        norm = math.sqrt(sum(v * v for v in values))
        if norm == 0.0:
            values[0] = 1.0
            norm = 1.0
        vectors.append([round(v / norm, 6) for v in values])
    return vectors
