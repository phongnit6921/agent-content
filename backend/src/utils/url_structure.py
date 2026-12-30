"""Site URL structure inference & collision-free URL proposal for NEW content nodes.

Never invents hardcoded path prefixes like `/blog/`, `/dich-vu/`, or `/danh-muc/`
unless those prefixes are genuinely used by live pages in the site's crawled
inventory (`01_inventory.json`) or explicitly configured in `source_context.yaml`.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence
from urllib.parse import urlsplit

import yaml

from src.models.inventory import InventoryArtifact, InventoryURL
from src.utils.exporters import read_json_artifact
from src.utils.text_norm import is_non_html_asset_url, normalize_url, slugify

# Utility / system / boilerplate top-level directories that are NOT content collections
NON_CONTENT_PREFIXES: frozenset[str] = frozenset(
    {
        "page",
        "tag",
        "tags",
        "author",
        "authors",
        "wp-content",
        "wp-admin",
        "wp-includes",
        "wp-json",
        "feed",
        "search",
        "cart",
        "checkout",
        "my-account",
        "account",
        "login",
        "register",
        "lien-he",
        "contact",
        "gioi-thieu",
        "about",
        "about-us",
        "ve-chung-toi",
        "chinh-sach",
        "policy",
        "privacy-policy",
        "terms",
        "tuyen-dung",
        "careers",
        "sitemap",
    }
)

# Candidate prefix families matched ONLY when confirmed active in live site inventory
BLOG_PREFIX_CANDIDATES: tuple[str, ...] = (
    "/blog",
    "/tin-tuc",
    "/kien-thuc",
    "/cam-nang",
    "/bai-viet",
    "/news",
    "/articles",
    "/guides",
    "/resources",
    "/insights",
    "/journal",
)

SERVICE_PREFIX_CANDIDATES: tuple[str, ...] = (
    "/dich-vu",
    "/san-pham",
    "/services",
    "/service",
    "/products",
    "/product",
    "/giai-phap",
    "/solutions",
    "/goi-kham",
    "/khoa-hoc",
    "/courses",
    "/shop",
)

CATEGORY_PREFIX_CANDIDATES: tuple[str, ...] = (
    "/danh-muc",
    "/category",
    "/categories",
    "/chuyen-muc",
    "/danh-muc-san-pham",
    "/product-category",
)

_MIN_ACTIVE_PREFIX_URLS = 3
_FILE_EXT_SUFFIXES: tuple[str, ...] = (".html", ".htm", ".php", ".aspx", ".asp")


def normalize_prefix(raw_prefix: str | None) -> str:
    """Normalize a URL path prefix to '' (root) or '/segment' (lowercase, no trailing slash)."""
    clean = (raw_prefix or "").strip()
    if not clean or clean == "/":
        return ""
    # Strip scheme/host if user pasted a full URL
    if clean.lower().startswith(("http://", "https://")):
        clean = urlsplit(clean).path
    parts = [p.strip().lower() for p in clean.strip("/").split("/") if p.strip()]
    if not parts:
        return ""
    return "/" + "/".join(parts)


def _strip_www(host: str) -> str:
    h = (host or "").strip().lower().split(":")[0]
    return h[4:] if h.startswith("www.") else h


@dataclass(frozen=True)
class SiteUrlStructure:
    """Resolved URL path structure for proposing new URLs on a specific website."""

    domain: str
    default_prefix: str = ""
    prefix_by_page_type: dict[str, str] = field(default_factory=dict)
    trailing_slash: bool = True
    flat_url_count: int = 0
    detected_prefixes: dict[str, int] = field(default_factory=dict)

    def prefix_for_page_type(self, page_type: str | None = None) -> str:
        """Return the validated path prefix ('' or '/segment') for the given page_type."""
        if page_type:
            key = page_type.strip().upper()
            if key in self.prefix_by_page_type:
                return self.prefix_by_page_type[key]
        return self.default_prefix

    def build_url(self, slug_or_keyword: str, *, page_type: str | None = None) -> str:
        """Build a single proposed URL following this site's actual prefix & trailing-slash rules."""
        base = self.domain.rstrip("/")
        slug = slugify(slug_or_keyword)
        prefix = self.prefix_for_page_type(page_type)
        suffix = "/" if self.trailing_slash else ""
        return f"{base}{prefix}/{slug}{suffix}"

    def propose_unique_url(
        self,
        slug_or_keyword: str,
        *,
        page_type: str | None = None,
        used_norm_urls: set[str] | None = None,
    ) -> str:
        """Build a clean, collision-free proposed target URL matching this site's real structure."""
        base = self.domain.rstrip("/")
        slug = slugify(slug_or_keyword)
        prefix = self.prefix_for_page_type(page_type)
        suffix = "/" if self.trailing_slash else ""

        candidate = f"{base}{prefix}/{slug}{suffix}"
        if used_norm_urls is None:
            return candidate

        norm = normalize_url(candidate)
        counter = 2
        while norm in used_norm_urls:
            candidate = f"{base}{prefix}/{slug}-{counter}{suffix}"
            norm = normalize_url(candidate)
            counter += 1
        used_norm_urls.add(norm)
        return candidate


def _pick_best_active_prefix(
    nested_counts: Counter[str],
    candidates: tuple[str, ...],
    *,
    min_count: int = _MIN_ACTIVE_PREFIX_URLS,
    min_ratio_vs_flat: float = 0.0,
    flat_count: int = 0,
) -> str:
    """Select the strongest prefix from `candidates` that actually exists in live inventory."""
    best_prefix = ""
    best_count = 0
    for cand in candidates:
        cnt = nested_counts.get(cand, 0)
        if cnt < min_count:
            continue
        if min_ratio_vs_flat > 0.0 and flat_count > 0 and cnt < flat_count * min_ratio_vs_flat:
            continue
        if cnt > best_count:
            best_count = cnt
            best_prefix = cand
    return best_prefix


def infer_site_url_structure(
    domain: str,
    inventory_urls: Sequence[InventoryURL] | None = None,
    explicit_prefixes: Mapping[str, str] | None = None,
) -> SiteUrlStructure:
    """Infer actual site URL prefix & trailing-slash conventions from live inventory URLs.

    Rules:
    - Never fabricates `/blog`, `/dich-vu`, or `/danh-muc` when absent from live site URLs.
    - When inventory is empty/unavailable, defaults cleanly to flat root URLs (`/{slug}/`).
    - When `explicit_prefixes` are provided in `source_context.yaml`, they take precedence.
    """
    base_domain = (domain or "").strip().rstrip("/")
    if base_domain and not base_domain.lower().startswith(("http://", "https://")):
        base_domain = f"https://{base_domain}"
    base_host = _strip_www(urlsplit(base_domain).netloc)

    all_urls = list(inventory_urls or [])
    live_urls = [u for u in all_urls if u.is_indexable_live]
    if not live_urls:
        # Fallback for partial/legacy inventories where HTTP health hasn't been populated yet
        live_urls = [
            u
            for u in all_urls
            if u.in_sitemap
            and not u.is_redirect
            and u.health_status not in ("NOT_FOUND", "REDIRECT", "NOINDEX", "ERROR")
            and "__trashed" not in (u.url or "").lower()
        ]

    flat_count = 0
    nested_counts: Counter[str] = Counter()
    with_slash = 0
    without_slash = 0

    for item in live_urls:
        raw_url = (item.url or "").strip()
        if not raw_url or is_non_html_asset_url(raw_url):
            continue
        parsed = urlsplit(raw_url)
        if base_host and parsed.netloc and _strip_www(parsed.netloc) != base_host:
            continue

        raw_path = parsed.path or ""
        stripped_path = raw_path.strip("/")
        if not stripped_path:
            continue  # root homepage

        lower_path = stripped_path.lower()
        if not lower_path.endswith(_FILE_EXT_SUFFIXES):
            if raw_path.endswith("/"):
                with_slash += 1
            else:
                without_slash += 1

        parts = [p for p in stripped_path.split("/") if p]
        if len(parts) == 1:
            flat_count += 1
        elif len(parts) >= 2:
            first_seg = parts[0].lower()
            if first_seg in NON_CONTENT_PREFIXES or first_seg.isdigit():
                continue
            nested_counts[f"/{first_seg}"] += 1

    trailing_slash = True if (with_slash + without_slash) == 0 else (with_slash >= without_slash)

    # Blog / editorial prefixes must not be dwarfed by a flat-root site (e.g., 257 flat vs 2 /tin-tuc hubs)
    blog_prefix = _pick_best_active_prefix(
        nested_counts,
        BLOG_PREFIX_CANDIDATES,
        min_count=_MIN_ACTIVE_PREFIX_URLS,
        min_ratio_vs_flat=0.25,
        flat_count=flat_count,
    )
    # Service/product sections often have fewer pages than blog posts (e.g., 12 /dich-vu vs 300 flat posts),
    # so any genuinely populated service/product directory (>= 3 live child pages) is respected.
    service_prefix = _pick_best_active_prefix(
        nested_counts,
        SERVICE_PREFIX_CANDIDATES,
        min_count=_MIN_ACTIVE_PREFIX_URLS,
    )
    category_prefix = _pick_best_active_prefix(
        nested_counts,
        CATEGORY_PREFIX_CANDIDATES,
        min_count=_MIN_ACTIVE_PREFIX_URLS,
    )

    total_content = flat_count + sum(nested_counts.values())
    flat_is_majority = total_content == 0 or (flat_count >= total_content * 0.5)
    default_prefix = "" if flat_is_majority else blog_prefix

    prefix_by_page_type: dict[str, str] = {
        "BLOG_GUIDE": blog_prefix,
        "SERVICE_PRODUCT_PAGE": service_prefix,
        "CATEGORY_PAGE": category_prefix,
        "COMPARISON": default_prefix,
        "TOOL_CALCULATOR": default_prefix,
    }

    # Apply explicit per-project overrides from source_context.yaml if configured
    if explicit_prefixes:
        normalized_overrides: dict[str, str] = {}
        for raw_key, raw_val in explicit_prefixes.items():
            key = str(raw_key or "").strip().upper()
            if not key:
                continue
            normalized_overrides[key] = normalize_prefix(str(raw_val or ""))
        if "DEFAULT" in normalized_overrides:
            default_prefix = normalized_overrides["DEFAULT"]
            for pt in list(prefix_by_page_type.keys()):
                if pt not in normalized_overrides:
                    prefix_by_page_type[pt] = default_prefix
        for key, val in normalized_overrides.items():
            if key != "DEFAULT":
                prefix_by_page_type[key] = val

    return SiteUrlStructure(
        domain=base_domain,
        default_prefix=default_prefix,
        prefix_by_page_type=prefix_by_page_type,
        trailing_slash=trailing_slash,
        flat_url_count=flat_count,
        detected_prefixes=dict(nested_counts.most_common()),
    )


def load_project_url_structure(workspace_dir: Path, domain: str) -> SiteUrlStructure:
    """Load `01_inventory.json` and `source_context.yaml` (if present) from a project workspace."""
    inv_urls: list[InventoryURL] = []
    inv_path = workspace_dir / "01_inventory.json"
    if inv_path.is_file():
        try:
            inv = read_json_artifact(InventoryArtifact, inv_path)
            inv_urls = list(inv.urls)
        except Exception:
            inv_urls = []

    explicit_prefixes: dict[str, str] | None = None
    ctx_path = workspace_dir / "source_context.yaml"
    if ctx_path.is_file():
        try:
            raw_ctx = yaml.safe_load(ctx_path.read_text(encoding="utf-8")) or {}
            if isinstance(raw_ctx, dict) and isinstance(raw_ctx.get("url_prefixes"), dict):
                explicit_prefixes = {
                    str(k): str(v) for k, v in raw_ctx["url_prefixes"].items()
                }
        except Exception:
            explicit_prefixes = None

    return infer_site_url_structure(
        domain=domain,
        inventory_urls=inv_urls,
        explicit_prefixes=explicit_prefixes,
    )
