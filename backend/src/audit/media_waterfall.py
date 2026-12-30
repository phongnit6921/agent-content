"""Deep Media/Image Audit, Live Asset Waterfall, and Internal/External/Template Link Forensics."""

from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import re
import unicodedata
from urllib.parse import parse_qsl, urljoin, urlsplit

from src.audit.http import allowed_url, url_key
from src.audit.rules import finding_id, robot_directives
from src.models.audit import AuditCheck, AuditPage
from src.models.monitoring import TechAuditIssue

_GARBAGE_ALT_RE = re.compile(
    r"^(?:img[-_\s]?\d+|dsc[-_\s]?\d+|z\d{8,}|screenshot|anh[-_\s]?man[-_\s]?hinh|"
    r"image[-_\s]?\d*|photo[-_\s]?\d*|untitled|\d+)(?:\.[a-z0-9]{2,5})?$",
    re.I,
)
_GENERIC_ANCHORS = frozenset({
    "xem thêm", "tại đây", "chi tiết", "xem chi tiết", "đọc thêm", "click here",
    "read more", "here", "more", "learn more", "đăng ký ngay", "xem ngay", "link",
})
_TRACKER_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("Meta Pixel / FB SDK", re.compile(r"connect\.facebook\.net|fbq\s*\(", re.I)),
    ("Google Tag Manager", re.compile(r"googletagmanager\.com/gtm\.js", re.I)),
    ("Google Analytics / gtag", re.compile(r"googletagmanager\.com/gtag/js|google-analytics\.com/analytics\.js", re.I)),
    ("TikTok Pixel", re.compile(r"analytics\.tiktok\.com", re.I)),
    ("Subiz LiveChat", re.compile(r"subiz|widgetv4\.subiz", re.I)),
    ("OneSignal Push", re.compile(r"cdn\.onesignal\.com", re.I)),
    ("Cloudflare Insights", re.compile(r"static\.cloudflareinsights\.com", re.I)),
    ("Zalo Chat", re.compile(r"sp\.zalo\.me|chat\.zalo\.me", re.I)),
]
_HEAVY_LIB_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("video.min.js", re.compile(r"video(?:\.min)?\.js", re.I)),
    ("dflip.min.js", re.compile(r"dflip(?:\.min)?\.js", re.I)),
    ("owl.carousel", re.compile(r"owl\.carousel", re.I)),
    ("gtranslate", re.compile(r"gtranslate", re.I)),
    ("slick.js", re.compile(r"slick(?:\.min)?\.js", re.I)),
]
_BOT_BLOCK_HOSTS = (
    "facebook.com", "fb.com", "instagram.com", "tiktok.com", "linkedin.com",
    "x.com", "twitter.com", "forbes.com", "weforum.org", "bloomberg.com",
)
_PHONE_RE = re.compile(r"(?:\+?84|0)(?:[\s.\-]?\d){8,10}|(?:1800|1900)[\s.\-]?\d{4,6}")
_YEAR_RE = re.compile(r"\b(201[89]|202[0-5])\b")
_IMAGE_EXT_RE = re.compile(r"\.(png|jpe?g|webp|avif|svg|gif|bmp|ico)(?:$|[?#])", re.I)


def _is_in_template_zone(tag) -> bool:
    for parent in tag.parents:
        if not getattr(parent, "name", None):
            continue
        if parent.name in ("header", "footer", "nav", "aside"):
            return True
        role = str(parent.get("role") or "").lower()
        if role in ("navigation", "banner", "contentinfo", "complementary"):
            return True
        classes = " ".join(parent.get("class") or []).lower()
        if any(tok in classes for tok in (
            "elementor-location-header", "elementor-location-footer",
            "site-header", "site-footer", "main-nav", "primary-menu", "sidebar", "widget-area",
        )):
            return True
    return False


def _has_unicode_nfd(text: str) -> bool:
    if not text:
        return False
    return unicodedata.normalize("NFC", text) != text


def _pick_img_src(img, base_url: str) -> tuple[str, bool]:
    """Return resolved image URL and whether it uses JS/native lazy-loading."""
    raw_lazy = str(img.get("data-lazy-src") or img.get("data-src") or img.get("data-original") or "").strip()
    raw_src = str(img.get("src") or "").strip()
    loading = str(img.get("loading") or "").strip().lower()
    is_placeholder = raw_src.startswith("data:") or "blank.gif" in raw_src.lower() or not raw_src
    chosen = raw_lazy if (raw_lazy and is_placeholder) else (raw_src or raw_lazy)
    is_lazy = loading == "lazy" or bool(raw_lazy) or str(img.get("data-lazyloaded") or "") == "1"
    if not chosen or chosen.startswith("data:"):
        return "", is_lazy
    try:
        return url_key(urljoin(base_url, chosen)), is_lazy
    except ValueError:
        return "", is_lazy


def extract_deep_page_signals(soup, base_url: str, domain: str, raw_html: str = "") -> dict:
    """Extract media, frontend assets, link zones, OG/viewport, heading & NAP signals during HTML crawl."""
    page_host = (urlsplit(base_url).hostname or "").lower()

    # 1. HTML lang & Viewport & Open Graph / Twitter
    html_tag = soup.find("html")
    html_lang = str(html_tag.get("lang") or "").strip() if html_tag else ""
    viewport_tag = soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)})
    viewport_meta = str(viewport_tag.get("content") or "").strip() if viewport_tag else ""
    vp_lower = viewport_meta.lower().replace(" ", "")
    viewport_blocks_zoom = bool(
        viewport_meta and (
            "user-scalable=0" in vp_lower
            or "user-scalable=no" in vp_lower
            or "maximum-scale=1.0" in vp_lower
            or "maximum-scale=1," in vp_lower
            or vp_lower.endswith("maximum-scale=1")
        )
    )

    def _meta_prop(prop: str) -> str:
        t = soup.find("meta", attrs={"property": re.compile(f"^{re.escape(prop)}$", re.I)}) or \
            soup.find("meta", attrs={"name": re.compile(f"^{re.escape(prop)}$", re.I)})
        return str(t.get("content") or "").strip() if t else ""

    og_title = _meta_prop("og:title")
    og_description = _meta_prop("og:description")
    og_image = _meta_prop("og:image")
    twitter_card = _meta_prop("twitter:card")

    # 2. Headings deep audit (H1 logo-only, hidden H1, empty headings, Unicode NFD, outdated years)
    h1_tags = soup.find_all("h1")
    h1_texts = [t.get_text(" ", strip=True) for t in h1_tags]
    h1_is_logo_only = any(not txt and t.find("img") is not None for t, txt in zip(h1_tags, h1_texts))
    h1_hidden = False
    for t in h1_tags:
        style = str(t.get("style") or "").lower().replace(" ", "")
        cls = " ".join(t.get("class") or []).lower()
        if any(k in style for k in ("display:none", "visibility:hidden", "font-size:0", "width:1px", "height:1px", "opacity:0")) or \
           any(k in cls for k in ("sr-only", "screen-reader-text", "visually-hidden")):
            h1_hidden = True
    empty_headings_count = sum(
        1 for h in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
        if not h.get_text(" ", strip=True)
    )
    title_text = soup.title.get_text(" ", strip=True) if soup.title else ""
    has_unicode_nfd = _has_unicode_nfd(title_text) or any(_has_unicode_nfd(x) for x in h1_texts)
    outdated_years = sorted(set(_YEAR_RE.findall(f"{title_text} {' '.join(h1_texts)} {urlsplit(base_url).path}")))

    # 3. Images deep extraction
    all_imgs = soup.find_all("img")
    img_missing_alt = 0
    img_empty_alt = 0
    img_garbage_alt = 0
    img_missing_dim = 0
    img_hotlink_count = 0
    img_mixed_http = 0
    img_webp_count = 0
    img_raster_count = 0
    lcp_first_image_lazy = False
    first_main_img_seen = False
    images_detail: list[dict] = []

    for img in all_imgs:
        in_tpl = _is_in_template_zone(img)
        img_url, is_lazy = _pick_img_src(img, base_url)
        raw_alt = img.get("alt")
        if raw_alt is None:
            alt_state = "missing"
            img_missing_alt += 1
            alt_txt = ""
        else:
            alt_txt = str(raw_alt).strip()
            if not alt_txt:
                alt_state = "empty"
                img_empty_alt += 1
            elif _GARBAGE_ALT_RE.match(alt_txt):
                alt_state = "filename_garbage"
                img_garbage_alt += 1
            else:
                alt_state = "ok"
        missing_dim = not (img.get("width") and img.get("height"))
        if missing_dim:
            img_missing_dim += 1
        if not img_url:
            continue
        parsed_img = urlsplit(img_url)
        is_hotlink = not allowed_url(img_url, domain)
        is_mixed = parsed_img.scheme == "http" and urlsplit(base_url).scheme == "https"
        if is_hotlink:
            img_hotlink_count += 1
        if is_mixed:
            img_mixed_http += 1
        m_ext = _IMAGE_EXT_RE.search(parsed_img.path)
        ext = m_ext.group(1).lower() if m_ext else ""
        if ext in ("webp", "avif"):
            img_webp_count += 1
        elif ext in ("png", "jpg", "jpeg", "gif"):
            img_raster_count += 1

        is_main_first = False
        if not in_tpl and not first_main_img_seen:
            first_main_img_seen = True
            is_main_first = True
            fetchprio = str(img.get("fetchpriority") or "").strip().lower()
            if is_lazy and fetchprio != "high":
                lcp_first_image_lazy = True

        if len(images_detail) < 120:
            images_detail.append({
                "url": img_url,
                "alt_state": alt_state,
                "alt": alt_txt[:120],
                "missing_dim": missing_dim,
                "is_lazy": is_lazy,
                "is_hotlink": is_hotlink,
                "is_mixed_http": is_mixed,
                "ext": ext,
                "in_template": in_tpl,
                "is_main_first": is_main_first,
            })

    # 4. Frontend asset footprint (DOM, CSS, JS, Blocking Head JS, Duplicate Trackers, Heavy Libs)
    dom_nodes_count = len(soup.find_all(True))
    css_urls: list[str] = []
    for link in soup.find_all("link", href=True):
        rels = [str(r).lower() for r in (link.get("rel") or [])]
        if "stylesheet" in rels:
            try:
                css_urls.append(url_key(urljoin(base_url, str(link["href"]))))
            except ValueError:
                pass
    js_urls: list[str] = []
    blocking_head_js: list[str] = []
    inline_js_bytes = 0
    inline_css_bytes = 0
    head_tag = soup.head
    head_scripts = set(head_tag.find_all("script")) if head_tag else set()
    for sc in soup.find_all("script"):
        src = str(sc.get("src") or "").strip()
        if src:
            try:
                resolved = url_key(urljoin(base_url, src))
                js_urls.append(resolved)
                if sc in head_scripts and not sc.has_attr("defer") and not sc.has_attr("async") and str(sc.get("type") or "").lower() != "module":
                    blocking_head_js.append(resolved)
            except ValueError:
                pass
        else:
            st = str(sc.get("type") or "").lower()
            if "ld+json" not in st:
                inline_js_bytes += len((sc.string or sc.get_text() or "").encode("utf-8"))
    for st_tag in soup.find_all("style"):
        inline_css_bytes += len((st_tag.string or st_tag.get_text() or "").encode("utf-8"))

    # Count tracking scripts & heavy libraries
    all_script_blob = "\n".join(js_urls) + "\n" + (raw_html[:350_000] if raw_html else "")
    tracking_counts: dict[str, int] = {}
    for t_name, pat in _TRACKER_PATTERNS:
        # Count distinct external script tags + inline init calls without double-counting overly
        ext_hits = sum(1 for u in js_urls if pat.search(u))
        if ext_hits > 0:
            tracking_counts[t_name] = ext_hits
        else:
            matches = pat.findall(all_script_blob)
            if matches:
                tracking_counts[t_name] = len(matches)
    heavy_libs = sorted({lib for lib, pat in _HEAVY_LIB_PATTERNS if any(pat.search(u) for u in js_urls + css_urls)})

    # 5. Links deep classification (Template vs Body, External, Internal UTM/nofollow/http, Cloudflare email-protection, Anchors)
    links_enriched: list[dict] = []
    external_links: list[dict] = []
    internal_utm_links: list[str] = []
    internal_nofollow_links: list[str] = []
    internal_http_or_www: list[str] = []
    cf_email_protection_count = 0
    ext_missing_noopener = 0
    empty_anchor_count = 0
    generic_anchor_count = 0
    broken_html_comments_count = 0
    base_scheme = urlsplit(domain).scheme.lower()
    base_host = (urlsplit(domain).hostname or "").lower()

    for a in soup.find_all("a", href=True):
        raw_href = str(a["href"]).strip()
        if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        if "%22--" in raw_href or '"--' in raw_href:
            broken_html_comments_count += 1
        if "/cdn-cgi/l/email-protection" in raw_href:
            cf_email_protection_count += 1
        try:
            target = url_key(urljoin(base_url, raw_href))
        except ValueError:
            continue
        zone = "template" if _is_in_template_zone(a) else "body"
        anchor_text = a.get_text(" ", strip=True)[:200]
        if not anchor_text:
            img_in_a = a.find("img")
            img_alt = str(img_in_a.get("alt") or "").strip() if img_in_a else ""
            if not img_alt and not a.get("aria-label") and not a.get("title"):
                empty_anchor_count += 1
        elif anchor_text.casefold() in _GENERIC_ANCHORS or anchor_text.startswith(("http://", "https://")):
            generic_anchor_count += 1

        rels = [str(r).lower() for r in (a.get("rel") or [])]
        target_attr = str(a.get("target") or "").lower()
        is_internal = allowed_url(target, domain)
        if is_internal:
            tp = urlsplit(target)
            if any(k.lower().startswith("utm_") for k, _ in parse_qsl(tp.query)):
                internal_utm_links.append(target)
            if "nofollow" in rels:
                internal_nofollow_links.append(target)
            if (base_scheme == "https" and tp.scheme == "http") or (tp.hostname and tp.hostname != base_host):
                internal_http_or_www.append(target)
            if len(links_enriched) < 400:
                links_enriched.append({"url": target, "anchor": anchor_text, "zone": zone, "rel": rels})
        else:
            if target_attr == "_blank" and "noopener" not in rels:
                ext_missing_noopener += 1
            if len(external_links) < 200:
                external_links.append({"url": target, "anchor": anchor_text, "zone": zone, "rel": rels, "target": target_attr})

    # 6. Extract visible phone numbers from footer/header for NAP consistency
    nap_phones: set[str] = set()
    for zone_el in soup.select("header, footer, .site-footer, .elementor-location-footer"):
        txt = zone_el.get_text(" ", strip=True)
        for m in _PHONE_RE.findall(txt):
            digits = re.sub(r"\D+", "", m)
            if 8 <= len(digits) <= 12:
                nap_phones.add(digits)
        for a_tel in zone_el.select('a[href^="tel:"]'):
            digits = re.sub(r"\D+", "", str(a_tel.get("href") or ""))
            if 8 <= len(digits) <= 12:
                nap_phones.add(digits)

    return {
        "html_lang": html_lang,
        "viewport_meta": viewport_meta,
        "viewport_blocks_zoom": viewport_blocks_zoom,
        "og_title": og_title,
        "og_description": og_description,
        "og_image": og_image,
        "twitter_card": twitter_card,
        "h1_texts": h1_texts[:5],
        "h1_is_logo_only": h1_is_logo_only,
        "h1_hidden": h1_hidden,
        "empty_headings_count": empty_headings_count,
        "has_unicode_nfd": has_unicode_nfd,
        "outdated_years": outdated_years,
        "images_total": len(all_imgs),
        "images_missing_alt": img_missing_alt,
        "images_empty_alt": img_empty_alt,
        "images_garbage_alt": img_garbage_alt,
        "images_missing_dimensions": img_missing_dim,
        "images_hotlink_count": img_hotlink_count,
        "images_mixed_http_count": img_mixed_http,
        "images_webp_count": img_webp_count,
        "images_raster_count": img_raster_count,
        "lcp_first_image_lazy": lcp_first_image_lazy,
        "images_detail": images_detail,
        "dom_nodes_count": dom_nodes_count,
        "css_urls": list(dict.fromkeys(css_urls))[:60],
        "js_urls": list(dict.fromkeys(js_urls))[:80],
        "css_count": len(css_urls),
        "js_count": len(js_urls),
        "blocking_head_js": list(dict.fromkeys(blocking_head_js))[:40],
        "blocking_head_js_count": len(blocking_head_js),
        "inline_js_bytes": inline_js_bytes,
        "inline_css_bytes": inline_css_bytes,
        "tracking_counts": tracking_counts,
        "heavy_libs": heavy_libs,
        "links_enriched": links_enriched,
        "external_links": external_links,
        "external_links_count": len(external_links),
        "ext_missing_noopener": ext_missing_noopener,
        "internal_utm_links": list(dict.fromkeys(internal_utm_links))[:30],
        "internal_nofollow_links": list(dict.fromkeys(internal_nofollow_links))[:30],
        "internal_http_or_www": list(dict.fromkeys(internal_http_or_www))[:30],
        "cf_email_protection_count": cf_email_protection_count,
        "empty_anchor_count": empty_anchor_count,
        "generic_anchor_count": generic_anchor_count,
        "broken_html_comments_count": broken_html_comments_count,
        "nap_phones": sorted(nap_phones)[:10],
        "page_host": page_host,
    }


def _select_clean_html_pages(pages: list[AuditPage]) -> list[AuditPage]:
    return [
        p for p in pages
        if p.fetch_status == "FETCHED"
        and int(p.metadata.get("status_code") or 0) == 200
        and p.metadata.get("is_html", True)
        and not p.metadata.get("redirect_hops")
        and not p.metadata.get("challenge_detected")
    ]


def run_media_audit(pages: list[AuditPage], run, http, *, stopped=lambda: False, heartbeat=lambda: None):
    """Aggregate HTML image audit + live byte/WebP/404/hotlink probing."""
    html_pages = _select_clean_html_pages(pages)
    img_occurrences: Counter[str] = Counter()
    img_sources: dict[str, list[str]] = defaultdict(list)
    img_alts: dict[str, set[str]] = defaultdict(set)
    img_flags_html: dict[str, set[str]] = defaultdict(set)
    img_meta_info: dict[str, dict] = {}
    ext_counts: Counter[str] = Counter()

    total_img_tags = 0
    total_missing_alt = 0
    total_empty_alt = 0
    total_garbage_alt = 0
    total_missing_dim = 0
    total_mixed_http = 0
    lcp_lazy_pages: list[str] = []
    money_priority_imgs: set[str] = set()

    for page in html_pages:
        m = page.metadata
        total_img_tags += int(m.get("images_total") or 0)
        total_missing_alt += int(m.get("images_missing_alt") or 0)
        total_empty_alt += int(m.get("images_empty_alt") or 0)
        total_garbage_alt += int(m.get("images_garbage_alt") or 0)
        total_missing_dim += int(m.get("images_missing_dimensions") or 0)
        total_mixed_http += int(m.get("images_mixed_http_count") or 0)
        if m.get("lcp_first_image_lazy"):
            lcp_lazy_pages.append(page.url)
        is_priority_page = "homepage" in page.sources or "core" in page.sources or bool(m.get("is_money_page"))
        for item in m.get("images_detail") or []:
            u = item.get("url")
            if not u:
                continue
            img_occurrences[u] += 1
            if len(img_sources[u]) < 8 and page.url not in img_sources[u]:
                img_sources[u].append(page.url)
            if item.get("alt"):
                img_alts[u].add(item["alt"])
            if item.get("alt_state") == "missing":
                img_flags_html[u].add("MISSING_ALT")
            elif item.get("alt_state") == "empty":
                img_flags_html[u].add("EMPTY_ALT")
            elif item.get("alt_state") == "filename_garbage":
                img_flags_html[u].add("GARBAGE_ALT")
            if item.get("missing_dim"):
                img_flags_html[u].add("MISSING_DIMENSIONS")
            if item.get("is_hotlink"):
                img_flags_html[u].add("EXTERNAL_HOTLINK")
            if item.get("is_mixed_http"):
                img_flags_html[u].add("MIXED_HTTP")
            if is_priority_page:
                money_priority_imgs.add(u)
            if u not in img_meta_info:
                img_meta_info[u] = {"ext": item.get("ext") or "", "is_hotlink": bool(item.get("is_hotlink"))}
                ext_counts[item.get("ext") or "other"] += 1

    # Prioritize live image sampling: hotlinks, homepage/money pages, PNGs, SVGs, high-occurrence images
    probe_results: dict[str, dict] = {}
    can_probe = bool(run.options.with_media_audit and run.options.max_media_sample > 0 and hasattr(http, "probe_resource"))
    if can_probe and img_occurrences:
        candidates = sorted(
            img_occurrences.keys(),
            key=lambda u: (
                0 if img_meta_info[u]["is_hotlink"] else 1,
                0 if u in money_priority_imgs else 1,
                0 if img_meta_info[u]["ext"] in ("png", "svg") else 1,
                -img_occurrences[u],
                u,
            ),
        )[:run.options.max_media_sample]

        def _probe_img(u: str) -> tuple[str, dict]:
            # Send real browser Accept header to test whether server/plugin ACTUALLY delivers WebP/AVIF!
            res = http.probe_resource(
                u,
                method="HEAD",
                accept="image/avif,image/webp,image/*,*/*;q=0.8",
                allow_external=True,
                max_bytes=524_288,
            )
            # If HEAD didn't give Content-Length on 200 OK, do a bounded GET for exact size
            if res.get("status_code") == 200 and res.get("size_bytes") is None:
                res = http.probe_resource(
                    u,
                    method="GET",
                    accept="image/avif,image/webp,image/*,*/*;q=0.8",
                    allow_external=True,
                    max_bytes=4_194_304,
                    measure_body=True,
                )
            return u, res

        with ThreadPoolExecutor(max_workers=min(4, max(1, run.options.concurrency))) as pool:
            for u, res in pool.map(_probe_img, candidates):
                if stopped():
                    break
                probe_results[u] = res
        heartbeat()

    # Build image issues list & aggregate live metrics
    sampled_sizes_kb: list[float] = []
    sampled_webp = 0
    sampled_ok = 0
    over_200kb = 0
    over_500kb = 0
    over_1mb = 0
    broken_images: list[dict] = []
    heavy_images: list[dict] = []
    hotlink_broken: list[dict] = []
    image_rows: list[dict] = []

    for u, occ in sorted(img_occurrences.items(), key=lambda x: (-x[1], x[0])):
        pr = probe_results.get(u)
        flags = set(img_flags_html.get(u, set()))
        status_code = pr.get("status_code") if pr else None
        ctype = (pr.get("content_type") or "").split(";")[0].strip().lower() if pr else ""
        size_bytes = pr.get("size_bytes") if pr else None
        size_kb = round(size_bytes / 1024.0, 1) if isinstance(size_bytes, (int, float)) else None
        is_webp = ("webp" in ctype or "avif" in ctype) if ctype else (img_meta_info[u]["ext"] in ("webp", "avif"))

        if pr is not None:
            if status_code == 200:
                sampled_ok += 1
                if is_webp:
                    sampled_webp += 1
                if size_kb is not None:
                    sampled_sizes_kb.append(size_kb)
                    if size_kb >= 200:
                        over_200kb += 1
                        flags.add("HEAVY_200KB")
                    if size_kb >= 500:
                        over_500kb += 1
                        flags.add("HEAVY_500KB")
                    if size_kb >= 1024:
                        over_1mb += 1
                        flags.add("HEAVY_1MB")
                    if img_meta_info[u]["ext"] == "svg" and size_kb >= 200:
                        flags.add("GIANT_SVG")
            elif status_code in (0, 400, 401, 403, 404, 410) or (status_code and status_code >= 500):
                flags.add(f"HTTP_{status_code or 'ERR'}")

        origin_type = "EXTERNAL_HOTLINK" if img_meta_info[u]["is_hotlink"] else "LOCAL"
        row = {
            "image_url": u,
            "origin_type": origin_type,
            "ext": img_meta_info[u]["ext"],
            "status_code": status_code,
            "content_type": ctype,
            "size_kb": size_kb,
            "is_webp": is_webp,
            "occurrences_count": occ,
            "issue_flags": sorted(flags),
            "sample_source_pages": img_sources[u][:5],
            "sample_alts": sorted(img_alts[u])[:3],
            "error": pr.get("error", "") if pr else "",
        }
        if flags:
            image_rows.append(row)
        if pr is not None and (status_code == 0 or (status_code and status_code >= 400)):
            broken_images.append(row)
            if origin_type == "EXTERNAL_HOTLINK":
                hotlink_broken.append(row)
        if size_kb is not None and size_kb >= 200:
            heavy_images.append(row)

    heavy_images.sort(key=lambda r: -(r["size_kb"] or 0))
    broken_images.sort(key=lambda r: (-r["occurrences_count"], r["image_url"]))

    avg_kb = round(sum(sampled_sizes_kb) / len(sampled_sizes_kb), 1) if sampled_sizes_kb else None
    real_webp_pct = round(100.0 * sampled_webp / sampled_ok, 1) if sampled_ok else None
    html_webp_pct = round(100.0 * (ext_counts["webp"] + ext_counts["avif"]) / max(1, len(img_occurrences)), 1) if img_occurrences else None

    issues: list[TechAuditIssue] = []
    checks: list[AuditCheck] = []
    home_url = next((p.url for p in html_pages if "homepage" in p.sources), run.domain)

    # Emit actionable Media & Performance findings
    if broken_images:
        sev = "HIGH" if any(r["occurrences_count"] >= 3 or r["origin_type"] == "LOCAL" for r in broken_images) else "MEDIUM"
        checks.append(AuditCheck(rule_id="media.broken_images", url=home_url, status="FAIL",
                                 observed={"broken_count": len(broken_images), "hotlink_broken": len(hotlink_broken)},
                                 expected="0 ảnh lỗi 404/403", evidence_refs=[f"media:{home_url}"]))
        issues.append(TechAuditIssue(
            url=home_url, severity=sev, category="MEDIA_PERFORMANCE", rule_id="media.broken_images", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "media.broken_images", home_url),
            check_status="FAIL", confidence="HIGH",
            detail=f"Phát hiện {len(broken_images)} ảnh lỗi HTTP 4xx/5xx/Timeout (gồm {len(hotlink_broken)} ảnh hotlink ngoài chết).",
            recommendation="Tải lại ảnh về thư viện nội bộ, thay thế các ảnh hotlink CDN hết hạn (Facebook/báo chí) và sửa tên file có dấu.",
            observed_value=broken_images[:15], expected_value=0, evidence_refs=[f"media:{home_url}"],
        ))
    elif sampled_ok > 0:
        checks.append(AuditCheck(rule_id="media.broken_images", url=home_url, status="PASS", observed=0, expected=0))

    if sampled_sizes_kb and (over_200kb >= max(3, int(len(sampled_sizes_kb) * 0.25)) or over_1mb > 0):
        pct_heavy = round(100.0 * over_200kb / len(sampled_sizes_kb), 1)
        sev = "HIGH" if (over_1mb >= 2 or pct_heavy >= 40) else "MEDIUM"
        checks.append(AuditCheck(rule_id="media.heavy_images", url=home_url, status="FAIL" if sev == "HIGH" else "NEEDS_REVIEW",
                                 observed={"avg_kb": avg_kb, "over_200kb_pct": pct_heavy, "over_1mb": over_1mb},
                                 expected="Ảnh nội dung < 200 KB (khuyến nghị < 120 KB WebP)"))
        issues.append(TechAuditIssue(
            url=home_url, severity=sev, category="MEDIA_PERFORMANCE", rule_id="media.heavy_images", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "media.heavy_images", home_url),
            check_status="FAIL" if sev == "HIGH" else "NEEDS_REVIEW", confidence="HIGH",
            detail=f"{pct_heavy}% ảnh đo mẫu nặng ≥ 200 KB (TB {avg_kb} KB; {over_500kb} ảnh ≥ 500 KB; {over_1mb} ảnh ≥ 1 MB).",
            recommendation="Nén hàng loạt thư viện ảnh, chuyển PNG minh họa sang WebP/AVIF (< 150 KB, chiều rộng tối đa 1200px).",
            observed_value=heavy_images[:15], expected_value="< 200 KB", evidence_refs=[f"media:{home_url}"],
        ))
    elif sampled_sizes_kb:
        checks.append(AuditCheck(rule_id="media.heavy_images", url=home_url, status="PASS", observed=avg_kb, expected="< 200 KB"))

    if sampled_ok >= 5 and real_webp_pct is not None and real_webp_pct < 20.0:
        checks.append(AuditCheck(rule_id="media.webp_missing", url=home_url, status="NEEDS_REVIEW",
                                 observed={"real_webp_pct": real_webp_pct, "sampled_ok": sampled_ok}, expected="≥ 70% ảnh phục vụ WebP/AVIF"))
        issues.append(TechAuditIssue(
            url=home_url, severity="MEDIUM", category="MEDIA_PERFORMANCE", rule_id="media.webp_missing", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "media.webp_missing", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"Chỉ {real_webp_pct}% ({sampled_webp}/{sampled_ok}) ảnh đo trực tiếp với header Accept: image/webp trả về định dạng WebP/AVIF.",
            recommendation="Kích hoạt chuyển đổi & phân phối WebP/AVIF thực tế (Imagify/ShortPixel/Converter for Media hoặc Cloudflare Polish).",
            observed_value={"real_webp_pct": real_webp_pct, "ext_counts": dict(ext_counts)}, expected_value="WebP/AVIF",
        ))
    elif sampled_ok >= 5:
        checks.append(AuditCheck(rule_id="media.webp_missing", url=home_url, status="PASS", observed=real_webp_pct, expected="WebP/AVIF"))

    if lcp_lazy_pages:
        pct_lcp = round(100.0 * len(lcp_lazy_pages) / max(1, len(html_pages)), 1)
        sev = "HIGH" if pct_lcp >= 40 or home_url in lcp_lazy_pages else "MEDIUM"
        checks.append(AuditCheck(rule_id="media.lcp_lazy_loaded", url=home_url, status="NEEDS_REVIEW",
                                 observed={"pages_count": len(lcp_lazy_pages), "pct": pct_lcp},
                                 expected="Ảnh đầu trang (LCP) không lazy-load và có fetchpriority=high"))
        issues.append(TechAuditIssue(
            url=home_url, severity=sev, category="MEDIA_PERFORMANCE", rule_id="media.lcp_lazy_loaded", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "media.lcp_lazy_loaded", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"{len(lcp_lazy_pages)}/{len(html_pages)} trang ({pct_lcp}%) đang lazy-load ngay ảnh đầu tiên trong nội dung (trực tiếp làm chậm LCP).",
            recommendation="Loại trừ ảnh Hero/Featured đầu tiên khỏi lazy-load (WP Rocket/LiteSpeed) và thêm fetchpriority=\"high\".",
            observed_value=lcp_lazy_pages[:20], expected_value=0,
        ))
    elif html_pages and total_img_tags > 0:
        checks.append(AuditCheck(rule_id="media.lcp_lazy_loaded", url=home_url, status="PASS", observed=0, expected=0))

    media_audit = {
        "total_img_tags": total_img_tags,
        "unique_images": len(img_occurrences),
        "sampled_count": len(probe_results),
        "sampled_ok": sampled_ok,
        "avg_size_kb": avg_kb,
        "over_200kb_count": over_200kb,
        "over_500kb_count": over_500kb,
        "over_1mb_count": over_1mb,
        "real_webp_pct": real_webp_pct,
        "html_webp_pct": html_webp_pct,
        "ext_counts": dict(ext_counts),
        "broken_count": len(broken_images),
        "hotlink_unique_count": sum(1 for v in img_meta_info.values() if v["is_hotlink"]),
        "hotlink_broken_count": len(hotlink_broken),
        "missing_alt_occurrences": total_missing_alt,
        "empty_alt_occurrences": total_empty_alt,
        "garbage_alt_occurrences": total_garbage_alt,
        "missing_dimensions_occurrences": total_missing_dim,
        "mixed_http_occurrences": total_mixed_http,
        "lcp_lazy_pages_count": len(lcp_lazy_pages),
        "lcp_lazy_sample_pages": lcp_lazy_pages[:20],
        "top_heavy_images": heavy_images[:30],
        "broken_images": broken_images[:50],
        "image_issue_rows": image_rows[:500],
    }
    return media_audit, issues, checks


def run_asset_waterfall(pages: list[AuditPage], run, http, *, stopped=lambda: False, heartbeat=lambda: None):
    """Measure Live Asset Waterfall on representative core templates + sitewide cache/DOM/blocking-JS summary."""
    html_pages = _select_clean_html_pages(pages)
    if not html_pages:
        return {}, [], []

    # Sitewide TTFB, Cache, DOM, Blocking JS, Duplicate Tracking summary
    ttfbs = sorted(float(p.metadata["ttfb_ms"]) for p in html_pages if isinstance(p.metadata.get("ttfb_ms"), (int, float)))
    cf_statuses = Counter(
        str(p.metadata.get("headers", {}).get("cf-cache-status") or p.metadata.get("headers", {}).get("x-litespeed-cache") or p.metadata.get("headers", {}).get("x-cache") or "NONE").upper()
        for p in html_pages
    )
    dynamic_pages = sum(1 for p in html_pages if str(p.metadata.get("headers", {}).get("cf-cache-status") or "").upper() == "DYNAMIC")
    cf_detected = sum(1 for p in html_pages if p.metadata.get("headers", {}).get("cf-cache-status"))
    dom_counts = [int(p.metadata.get("dom_nodes_count") or 0) for p in html_pages if p.metadata.get("dom_nodes_count")]
    blocking_counts = [int(p.metadata.get("blocking_head_js_count") or 0) for p in html_pages]
    html_kbs = [round(int(p.metadata.get("html_bytes") or 0) / 1024.0, 1) for p in html_pages if p.metadata.get("html_bytes")]

    duplicate_tracker_pages: dict[str, int] = Counter()
    heavy_lib_pages: dict[str, int] = Counter()
    for p in html_pages:
        for t_name, cnt in (p.metadata.get("tracking_counts") or {}).items():
            if cnt >= 2:
                duplicate_tracker_pages[t_name] += 1
        for lib in p.metadata.get("heavy_libs") or []:
            heavy_lib_pages[lib] += 1

    def _pctile(vals: list[float], pct: float) -> int | None:
        if not vals:
            return None
        idx = min(len(vals) - 1, int(len(vals) * pct))
        return int(round(vals[idx]))

    # Pick representative templates for Live Asset Waterfall (Homepage + Money pages + distinct templates)
    chosen: list[AuditPage] = []
    seen_tpls: set[str] = set()
    ordered = sorted(
        html_pages,
        key=lambda p: (
            0 if "homepage" in p.sources else 1 if p.metadata.get("is_money_page") or "core" in p.sources else 2,
            p.depth if p.depth is not None else 99,
            p.url,
        ),
    )
    max_tpls = run.options.max_waterfall_templates if run.options.with_asset_waterfall else 0
    for p in ordered:
        if len(chosen) >= max_tpls:
            break
        tpl = p.metadata.get("template_id") or "other"
        if "homepage" in p.sources or (p.metadata.get("is_money_page") and len(chosen) < 3) or tpl not in seen_tpls:
            chosen.append(p)
            seen_tpls.add(tpl)

    asset_cache: dict[str, dict] = {}
    template_waterfalls: list[dict] = []
    static_low_cache_assets: list[dict] = []

    can_probe = bool(run.options.with_asset_waterfall and max_tpls > 0 and hasattr(http, "probe_resource"))
    if can_probe and chosen:
        def _probe_asset(item: tuple[str, str]) -> tuple[str, dict]:
            u, kind = item
            acc = "image/avif,image/webp,image/*,*/*;q=0.8" if kind == "img" else "*/*"
            res = http.probe_resource(u, method="HEAD", accept=acc, allow_external=True, max_bytes=262_144)
            if res.get("status_code") == 200 and res.get("size_bytes") is None:
                res = http.probe_resource(u, method="GET", accept=acc, allow_external=True, max_bytes=2_097_152, measure_body=True)
            return u, res

        # Collect bounded assets across chosen templates
        to_probe: list[tuple[str, str]] = []
        seen_probe_urls: set[str] = set()
        for p in chosen:
            m = p.metadata
            for u in (m.get("css_urls") or [])[:25]:
                if u not in seen_probe_urls:
                    seen_probe_urls.add(u)
                    to_probe.append((u, "css"))
            for u in (m.get("js_urls") or [])[:35]:
                if u not in seen_probe_urls:
                    seen_probe_urls.add(u)
                    to_probe.append((u, "js"))
            for img in (m.get("images_detail") or [])[:45]:
                u = img.get("url")
                if u and u not in seen_probe_urls:
                    seen_probe_urls.add(u)
                    to_probe.append((u, "img"))

        with ThreadPoolExecutor(max_workers=min(4, max(1, run.options.concurrency))) as pool:
            for u, res in pool.map(_probe_asset, to_probe[:180]):
                if stopped():
                    break
                asset_cache[u] = res
        heartbeat()

    for p in chosen:
        m = p.metadata
        html_kb = round(int(m.get("html_bytes") or 0) / 1024.0, 1)
        css_urls = m.get("css_urls") or []
        js_urls = m.get("js_urls") or []
        blocking_js = set(m.get("blocking_head_js") or [])
        img_urls = list(dict.fromkeys(i["url"] for i in (m.get("images_detail") or []) if i.get("url")))

        css_bytes = sum(int(asset_cache.get(u, {}).get("size_bytes") or 0) for u in css_urls)
        js_bytes = sum(int(asset_cache.get(u, {}).get("size_bytes") or 0) for u in js_urls)
        blocking_js_bytes = sum(int(asset_cache.get(u, {}).get("size_bytes") or 0) for u in blocking_js)
        img_bytes = sum(int(asset_cache.get(u, {}).get("size_bytes") or 0) for u in img_urls)
        webp_cnt = sum(
            1 for u in img_urls
            if "webp" in str(asset_cache.get(u, {}).get("content_type") or "").lower()
            or "avif" in str(asset_cache.get(u, {}).get("content_type") or "").lower()
            or u.lower().endswith((".webp", ".avif"))
        )
        total_bytes = int(m.get("html_bytes") or 0) + css_bytes + js_bytes + img_bytes
        total_req = 1 + len(css_urls) + len(js_urls) + len(img_urls)

        # Check static asset cache-control max-age (< 7 days = 604800s)
        for u in (css_urls + js_urls + img_urls[:10]):
            if not allowed_url(u, run.domain):
                continue
            cc = str(asset_cache.get(u, {}).get("headers", {}).get("cache-control") or "")
            mm = re.search(r"max-age=(\d+)", cc, re.I)
            if mm and int(mm.group(1)) < 604800 and len(static_low_cache_assets) < 20:
                static_low_cache_assets.append({"url": u, "cache_control": cc, "max_age_sec": int(mm.group(1))})

        heavy_list = sorted(
            [
                {"url": u, "kb": round(int(asset_cache[u]["size_bytes"]) / 1024.0, 1)}
                for u in (css_urls + js_urls + img_urls)
                if isinstance(asset_cache.get(u, {}).get("size_bytes"), int) and asset_cache[u]["size_bytes"] >= 150_000
            ],
            key=lambda x: -x["kb"],
        )[:6]

        template_waterfalls.append({
            "url": p.url,
            "template_id": m.get("template_id") or "other",
            "template_label": m.get("template_label") or m.get("template_id") or "Trang",
            "ttfb_ms": m.get("ttfb_ms"),
            "cf_cache_status": str(m.get("headers", {}).get("cf-cache-status") or m.get("headers", {}).get("x-litespeed-cache") or "N/A").upper(),
            "html_kb": html_kb,
            "total_requests": total_req,
            "total_mb": round(total_bytes / (1024 * 1024), 2),
            "images_count": len(img_urls),
            "images_mb": round(img_bytes / (1024 * 1024), 2),
            "webp_count": webp_cnt,
            "non_webp_count": max(0, len(img_urls) - webp_cnt),
            "css_count": len(css_urls),
            "css_kb": round(css_bytes / 1024.0, 1),
            "js_count": len(js_urls),
            "js_kb": round(js_bytes / 1024.0, 1),
            "blocking_js_count": len(blocking_js),
            "blocking_js_kb": round(blocking_js_bytes / 1024.0, 1),
            "dom_nodes": int(m.get("dom_nodes_count") or 0),
            "duplicate_trackers": {k: v for k, v in (m.get("tracking_counts") or {}).items() if v >= 2},
            "heavy_libs": m.get("heavy_libs") or [],
            "heavy_assets": heavy_list,
            "measured_live": can_probe,
        })

    issues: list[TechAuditIssue] = []
    checks: list[AuditCheck] = []
    home_url = next((p.url for p in html_pages if "homepage" in p.sources), run.domain)

    # Heavy page weight check (> 3.0 MB on core template)
    heavy_tpls = [t for t in template_waterfalls if t["measured_live"] and t["total_mb"] >= 3.0]
    if heavy_tpls:
        max_mb = max(t["total_mb"] for t in heavy_tpls)
        sev = "CRITICAL" if max_mb >= 10.0 else "HIGH" if max_mb >= 5.0 else "MEDIUM"
        checks.append(AuditCheck(rule_id="performance.heavy_page_weight", url=heavy_tpls[0]["url"],
                                 status="FAIL" if sev in ("CRITICAL", "HIGH") else "NEEDS_REVIEW",
                                 observed={"max_mb": max_mb, "templates": len(heavy_tpls)}, expected="≤ 2.0 MB/trang"))
        issues.append(TechAuditIssue(
            url=heavy_tpls[0]["url"], severity=sev, category="CWV_POOR", rule_id="performance.heavy_page_weight", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "performance.heavy_page_weight", heavy_tpls[0]["url"]),
            check_status="FAIL" if sev in ("CRITICAL", "HIGH") else "NEEDS_REVIEW", confidence="HIGH",
            detail=f"{len(heavy_tpls)} mẫu trang trọng yếu có tổng dung lượng tải ≥ 3 MB (nặng nhất {heavy_tpls[0]['template_label']}: {max_mb} MB).",
            recommendation="Nén ảnh sang WebP, loại bỏ JS/CSS dư thừa toàn site và bật delay JS không thiết yếu.",
            observed_value=heavy_tpls, expected_value="≤ 2.0 MB",
        ))
    elif template_waterfalls and can_probe:
        checks.append(AuditCheck(rule_id="performance.heavy_page_weight", url=home_url, status="PASS",
                                 observed=max(t["total_mb"] for t in template_waterfalls), expected="≤ 2.0 MB"))

    # Cloudflare Edge Cache DYNAMIC + slow TTFB (> 800ms)
    if cf_detected >= 3 and dynamic_pages == cf_detected and ttfbs and (_pctile(ttfbs, 0.5) or 0) > 800:
        checks.append(AuditCheck(rule_id="performance.no_edge_cache", url=home_url, status="NEEDS_REVIEW",
                                 observed={"cf_dynamic_pct": 100.0, "ttfb_p50_ms": _pctile(ttfbs, 0.5)},
                                 expected="HTML được cache Edge/Page Cache (TTFB P50 < 600ms)"))
        issues.append(TechAuditIssue(
            url=home_url, severity="HIGH", category="CWV_POOR", rule_id="performance.no_edge_cache", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "performance.no_edge_cache", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"100% trang HTML ({dynamic_pages}/{cf_detected}) trả CF-Cache-Status: DYNAMIC kèm TTFB trung vị {_pctile(ttfbs, 0.5)} ms.",
            recommendation="Bật Page Cache (WP Rocket/FastCGI/LiteSpeed) + Redis Object Cache + Cloudflare APO/Cache Rules cho khách vãng lai.",
            observed_value={"cf_cache_counts": dict(cf_statuses), "ttfb_p50_ms": _pctile(ttfbs, 0.5), "ttfb_p90_ms": _pctile(ttfbs, 0.9)},
            expected_value="HIT / TTFB < 600ms",
        ))

    # DOM bloat (> 1,500 DOM nodes)
    bloated_dom_pages = [p.url for p in html_pages if int(p.metadata.get("dom_nodes_count") or 0) > 1500]
    if bloated_dom_pages:
        max_dom = max(dom_counts) if dom_counts else 0
        checks.append(AuditCheck(rule_id="performance.dom_bloat", url=home_url, status="NEEDS_REVIEW",
                                 observed={"pages_over_1500": len(bloated_dom_pages), "max_dom": max_dom}, expected="≤ 1.500 DOM nodes"))
        issues.append(TechAuditIssue(
            url=home_url, severity="MEDIUM", category="CWV_POOR", rule_id="performance.dom_bloat", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "performance.dom_bloat", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"{len(bloated_dom_pages)} trang vượt ngưỡng 1.500 DOM nodes (tối đa {max_dom:,} nodes), gây nặng INP/render trên Mobile.",
            recommendation="Giảm các section/widget lồng nhau, phân tách bảng dài hoặc lazy-render nội dung dưới màn hình đầu.",
            observed_value=bloated_dom_pages[:15], expected_value="≤ 1.500 DOM nodes",
        ))

    # Blocking Head JS & Duplicate Trackers
    avg_blocking = round(sum(blocking_counts) / max(1, len(blocking_counts)), 1)
    if avg_blocking >= 6:
        checks.append(AuditCheck(rule_id="performance.blocking_js", url=home_url, status="NEEDS_REVIEW",
                                 observed={"avg_blocking_head_js": avg_blocking, "heavy_libs": dict(heavy_lib_pages)},
                                 expected="≤ 3 JS chặn hiển thị trong <head>"))
        issues.append(TechAuditIssue(
            url=home_url, severity="MEDIUM", category="CWV_POOR", rule_id="performance.blocking_js", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "performance.blocking_js", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"Trung bình {avg_blocking} file JS chặn hiển thị (không defer/async) trong <head> mỗi trang.",
            recommendation="Thêm defer/async cho script không thiết yếu và dequeue thư viện nặng (video.min.js, dflip, slider) ở các trang không dùng.",
            observed_value={"avg_blocking_head_js": avg_blocking, "heavy_libs": dict(heavy_lib_pages)}, expected_value="≤ 3",
        ))

    if duplicate_tracker_pages:
        checks.append(AuditCheck(rule_id="performance.duplicate_tracking", url=home_url, status="NEEDS_REVIEW",
                                 observed=dict(duplicate_tracker_pages), expected="Mỗi script tracking chỉ nhúng 1 lần"))
        issues.append(TechAuditIssue(
            url=home_url, severity="MEDIUM", category="CWV_POOR", rule_id="performance.duplicate_tracking", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "performance.duplicate_tracking", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"Phát hiện script tracking bị tải trùng lặp nhiều lần trên cùng trang: {', '.join(f'{k} ({v} trang)' for k, v in duplicate_tracker_pages.items())}.",
            recommendation="Gộp toàn bộ Pixel/GA4 về 1 nguồn quản lý duy nhất (Google Tag Manager) và gỡ mã nhúng thừa trong theme/plugin.",
            observed_value=dict(duplicate_tracker_pages), expected_value="1x/tracker",
        ))

    waterfall_summary = {
        "templates": template_waterfalls,
        "sitewide": {
            "html_pages_count": len(html_pages),
            "ttfb_min_ms": int(round(ttfbs[0])) if ttfbs else None,
            "ttfb_p50_ms": _pctile(ttfbs, 0.5),
            "ttfb_p75_ms": _pctile(ttfbs, 0.75),
            "ttfb_p90_ms": _pctile(ttfbs, 0.9),
            "ttfb_p95_ms": _pctile(ttfbs, 0.95),
            "ttfb_max_ms": int(round(ttfbs[-1])) if ttfbs else None,
            "ttfb_over_800ms_count": sum(1 for v in ttfbs if v > 800),
            "ttfb_over_1800ms_count": sum(1 for v in ttfbs if v > 1800),
            "cf_cache_counts": dict(cf_statuses),
            "cf_dynamic_pct": round(100.0 * dynamic_pages / cf_detected, 1) if cf_detected else None,
            "avg_html_kb": round(sum(html_kbs) / len(html_kbs), 1) if html_kbs else None,
            "max_html_kb": max(html_kbs) if html_kbs else None,
            "avg_dom_nodes": round(sum(dom_counts) / len(dom_counts)) if dom_counts else None,
            "max_dom_nodes": max(dom_counts) if dom_counts else None,
            "dom_over_1500_count": len(bloated_dom_pages),
            "avg_blocking_js": avg_blocking,
            "duplicate_trackers": dict(duplicate_tracker_pages),
            "heavy_libs": dict(heavy_lib_pages),
            "static_low_cache_assets": static_low_cache_assets,
        },
    }
    return waterfall_summary, issues, checks


def _classify_external_status(url: str, status_code: int, redirect_count: int, initial_status: int) -> str:
    host = (urlsplit(url).hostname or "").lower()
    is_bot_block_host = any(host == h or host.endswith("." + h) for h in _BOT_BLOCK_HOSTS)
    if status_code in (404, 410):
        return "BROKEN_3XX_TO_4XX" if redirect_count > 0 else "BROKEN_404"
    if status_code == 0:
        return "BROKEN_DNS_OR_TIMEOUT"
    if status_code >= 500:
        return "BROKEN_5XX"
    if status_code in (400, 401, 403, 429, 999):
        return "BOT_BLOCK_REVIEW" if is_bot_block_host or status_code in (403, 429, 999) else "BROKEN_4XX"
    if 200 <= status_code < 300:
        if redirect_count > 0:
            return f"REDIRECT_{initial_status}" if initial_status in (301, 302, 307, 308) else "REDIRECT_3XX"
        return "OK"
    return f"HTTP_{status_code}"


def run_links_forensics(pages: list[AuditPage], run, http, *, stopped=lambda: False, heartbeat=lambda: None):
    """Separate Template vs Body links, aggregate internal 301/404s, probe external links & anchor/hygiene issues."""
    html_pages = _select_clean_html_pages(pages)
    by_url = {p.url: p for p in pages}

    int_occ: Counter[tuple[str, str]] = Counter()  # (target_url, zone) -> occurrences
    int_sources: dict[tuple[str, str], list[str]] = defaultdict(list)
    int_anchors: dict[tuple[str, str], list[str]] = defaultdict(list)

    ext_occ: Counter[tuple[str, str]] = Counter()
    ext_sources: dict[tuple[str, str], list[str]] = defaultdict(list)
    ext_anchors: dict[tuple[str, str], list[str]] = defaultdict(list)
    ext_domains: Counter[str] = Counter()

    internal_utm_pages: list[str] = []
    internal_utm_total = 0
    internal_nofollow_pages: list[str] = []
    internal_nofollow_total = 0
    internal_http_pages: list[str] = []
    internal_http_total = 0
    cf_email_total = 0
    ext_missing_noopener_total = 0
    empty_anchor_total = 0
    generic_anchor_total = 0

    for page in html_pages:
        m = page.metadata
        for item in m.get("links_enriched") or []:
            u = item.get("url")
            z = item.get("zone") or "body"
            if not u:
                continue
            key = (u, z)
            int_occ[key] += 1
            if len(int_sources[key]) < 6 and page.url not in int_sources[key]:
                int_sources[key].append(page.url)
            anc = item.get("anchor") or ""
            if anc and len(int_anchors[key]) < 4 and anc not in int_anchors[key]:
                int_anchors[key].append(anc)

        for item in m.get("external_links") or []:
            u = item.get("url")
            z = item.get("zone") or "body"
            if not u:
                continue
            key = (u, z)
            ext_occ[key] += 1
            ext_domains[(urlsplit(u).hostname or "").lower()] += 1
            if len(ext_sources[key]) < 6 and page.url not in ext_sources[key]:
                ext_sources[key].append(page.url)
            anc = item.get("anchor") or ""
            if anc and len(ext_anchors[key]) < 4 and anc not in ext_anchors[key]:
                ext_anchors[key].append(anc)

        if m.get("internal_utm_links"):
            internal_utm_pages.append(page.url)
            internal_utm_total += len(m["internal_utm_links"])
        if m.get("internal_nofollow_links"):
            internal_nofollow_pages.append(page.url)
            internal_nofollow_total += len(m["internal_nofollow_links"])
        if m.get("internal_http_or_www"):
            internal_http_pages.append(page.url)
            internal_http_total += len(m["internal_http_or_www"])
        cf_email_total += int(m.get("cf_email_protection_count") or 0)
        ext_missing_noopener_total += int(m.get("ext_missing_noopener") or 0)
        empty_anchor_total += int(m.get("empty_anchor_count") or 0)
        generic_anchor_total += int(m.get("generic_anchor_count") or 0)

    # Build Internal Broken & Redirect Link Rows (grouped by target + zone)
    link_rows: list[dict] = []
    template_issue_rows: list[dict] = []
    internal_redirect_occ = 0
    internal_broken_occ = 0

    for (u, z), occ in sorted(int_occ.items(), key=lambda x: (-x[1], x[0])):
        tp = by_url.get(u)
        if not tp or tp.fetch_status != "FETCHED":
            continue
        code = int(tp.metadata.get("status_code") or 0)
        hops = tp.metadata.get("redirect_hops") or []
        final_url = tp.metadata.get("final_url") or u
        if code >= 400 or hops:
            cls = f"BROKEN_{code}" if code >= 400 else f"REDIRECT_{hops[0].get('status_code', 301)}"
            if code >= 400:
                internal_broken_occ += occ
            else:
                internal_redirect_occ += occ
            row = {
                "link_type": "Internal",
                "zone": z,
                "target_url": u,
                "status_code": code,
                "redirect_count": len(hops),
                "final_url": final_url,
                "occurrences_count": occ,
                "classification": cls,
                "error": tp.metadata.get("error") or "",
                "sample_source_pages": int_sources[(u, z)],
                "sample_anchors": int_anchors[(u, z)],
            }
            link_rows.append(row)
            if z == "template":
                template_issue_rows.append(row)

    # Probe unique external URLs (highest occurrence / template links first!)
    ext_unique_occ: Counter[str] = Counter()
    ext_unique_zone: dict[str, str] = {}
    ext_unique_sources: dict[str, list[str]] = defaultdict(list)
    ext_unique_anchors: dict[str, list[str]] = defaultdict(list)
    for (u, z), occ in ext_occ.items():
        ext_unique_occ[u] += occ
        if z == "template" or u not in ext_unique_zone:
            ext_unique_zone[u] = z
        for s in ext_sources[(u, z)]:
            if len(ext_unique_sources[u]) < 6 and s not in ext_unique_sources[u]:
                ext_unique_sources[u].append(s)
        for a in ext_anchors[(u, z)]:
            if len(ext_unique_anchors[u]) < 4 and a not in ext_unique_anchors[u]:
                ext_unique_anchors[u].append(a)

    ext_probe_results: dict[str, dict] = {}
    can_probe = bool(run.options.with_external_links_audit and run.options.max_external_links_check > 0 and hasattr(http, "probe_resource"))
    if can_probe and ext_unique_occ:
        ext_candidates = sorted(
            ext_unique_occ.keys(),
            key=lambda u: (0 if ext_unique_zone.get(u) == "template" else 1, -ext_unique_occ[u], u),
        )[:run.options.max_external_links_check]

        def _probe_ext(u: str) -> tuple[str, dict]:
            res = http.probe_resource(u, method="HEAD", allow_external=True, max_bytes=32_768)
            return u, res

        with ThreadPoolExecutor(max_workers=min(4, max(1, run.options.concurrency))) as pool:
            for u, res in pool.map(_probe_ext, ext_candidates):
                if stopped():
                    break
                ext_probe_results[u] = res
        heartbeat()

    ext_broken_real: list[dict] = []
    ext_bot_block: list[dict] = []
    ext_redirects: list[dict] = []
    ext_ok_count = 0

    for u, pr in ext_probe_results.items():
        code = int(pr.get("status_code") or 0)
        rc = int(pr.get("redirect_count") or 0)
        init_code = int(pr.get("initial_status_code") or code)
        cls = _classify_external_status(u, code, rc, init_code)
        if cls == "OK":
            ext_ok_count += 1
            continue
        row = {
            "link_type": "External",
            "zone": ext_unique_zone.get(u, "body"),
            "target_url": u,
            "status_code": code,
            "redirect_count": rc,
            "final_url": pr.get("final_url") or u,
            "occurrences_count": ext_unique_occ[u],
            "classification": cls,
            "error": pr.get("error") or "",
            "sample_source_pages": ext_unique_sources[u],
            "sample_anchors": ext_unique_anchors[u],
        }
        link_rows.append(row)
        # External shortlinks/redirects (e.g. maps.google.com, share.google -> 200) are not sitewide P0 bugs;
        # only genuinely BROKEN external links in Header/Footer/Sidebar belong in template_issue_rows.
        if row["zone"] == "template" and cls.startswith("BROKEN"):
            template_issue_rows.append(row)
        if cls.startswith("BROKEN"):
            ext_broken_real.append(row)
        elif cls == "BOT_BLOCK_REVIEW":
            ext_bot_block.append(row)
        elif cls.startswith("REDIRECT"):
            ext_redirects.append(row)

    link_rows.sort(key=lambda r: (0 if r["zone"] == "template" else 1, 0 if "BROKEN" in r["classification"] else 1, -r["occurrences_count"]))
    template_issue_rows.sort(key=lambda r: (-r["occurrences_count"], r["target_url"]))
    ext_broken_real.sort(key=lambda r: (-r["occurrences_count"], r["target_url"]))

    issues: list[TechAuditIssue] = []
    checks: list[AuditCheck] = []
    home_url = next((p.url for p in html_pages if "homepage" in p.sources), run.domain)

    # Sitewide Template Links causing mass 301/404s
    mass_template = [r for r in template_issue_rows if r["occurrences_count"] >= 5]
    if mass_template:
        total_occ = sum(r["occurrences_count"] for r in mass_template)
        has_broken_tpl = any("BROKEN" in r["classification"] for r in mass_template)
        sev = "CRITICAL" if (has_broken_tpl and total_occ >= 20) else "HIGH"
        checks.append(AuditCheck(rule_id="links.sitewide_template_issues", url=home_url, status="FAIL",
                                 observed={"template_links": len(mass_template), "total_occurrences": total_occ},
                                 expected="0 liên kết Header/Footer/Sidebar lỗi hoặc redirect"))
        issues.append(TechAuditIssue(
            url=home_url, severity=sev, category="INTERNAL_LINKS", rule_id="links.sitewide_template_issues", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "links.sitewide_template_issues", home_url),
            check_status="FAIL", confidence="HIGH",
            detail=f"{len(mass_template)} liên kết nằm trong Header/Footer/Sidebar gây ra {total_occ:,} lượt lỗi/redirect trên toàn site.",
            recommendation="Sửa trực tiếp 1 lần trong Menu / Header / Footer template về URL đích HTTP 200 sạch để dập tắt hàng loạt lỗi toàn site.",
            observed_value=mass_template[:15], expected_value=0,
        ))
    elif html_pages:
        checks.append(AuditCheck(rule_id="links.sitewide_template_issues", url=home_url, status="PASS", observed=0, expected=0))

    # Real Broken External Links
    if ext_broken_real:
        total_ext_broken_occ = sum(r["occurrences_count"] for r in ext_broken_real)
        sev = "HIGH" if any(r["zone"] == "template" or r["occurrences_count"] >= 10 for r in ext_broken_real) else "MEDIUM"
        checks.append(AuditCheck(rule_id="links.broken_external", url=home_url, status="FAIL" if sev == "HIGH" else "NEEDS_REVIEW",
                                 observed={"unique_broken": len(ext_broken_real), "occurrences": total_ext_broken_occ},
                                 expected="0 liên kết ngoại bộ chết (404/DNS)"))
        issues.append(TechAuditIssue(
            url=home_url, severity=sev, category="EXTERNAL_LINKS", rule_id="links.broken_external", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "links.broken_external", home_url),
            check_status="FAIL" if sev == "HIGH" else "NEEDS_REVIEW", confidence="HIGH",
            detail=f"Phát hiện {len(ext_broken_real)} URL liên kết ngoại bộ bị chết/404 ({total_ext_broken_occ:,} lượt xuất hiện; đã lọc riêng {len(ext_bot_block)} URL social/WAF chặn bot).",
            recommendation="Cập nhật đúng URL đích hoặc gỡ bỏ liên kết ngoại bộ chết (ưu tiên link ở Footer/Header trước).",
            observed_value=ext_broken_real[:20], expected_value=0,
        ))
    elif ext_probe_results:
        checks.append(AuditCheck(rule_id="links.broken_external", url=home_url, status="PASS", observed=0, expected=0))

    # Internal UTM / Internal nofollow / Internal http://
    if internal_utm_pages:
        checks.append(AuditCheck(rule_id="links.internal_utm", url=home_url, status="NEEDS_REVIEW",
                                 observed={"pages": len(internal_utm_pages), "links": internal_utm_total}, expected="0 UTM trên link nội bộ"))
        issues.append(TechAuditIssue(
            url=home_url, severity="MEDIUM", category="INTERNAL_LINKS", rule_id="links.internal_utm", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "links.internal_utm", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"{len(internal_utm_pages)} trang chứa {internal_utm_total} liên kết nội bộ gắn tham số UTM (gây đứt phiên & sai attribution trên GA4).",
            recommendation="Gỡ tham số utm_* khỏi toàn bộ liên kết nội bộ và banner trong website.",
            observed_value=internal_utm_pages[:20], expected_value=0,
        ))
    if internal_nofollow_pages:
        checks.append(AuditCheck(rule_id="links.internal_nofollow", url=home_url, status="NEEDS_REVIEW",
                                 observed={"pages": len(internal_nofollow_pages), "links": internal_nofollow_total}, expected="0 internal nofollow"))
        issues.append(TechAuditIssue(
            url=home_url, severity="LOW", category="INTERNAL_LINKS", rule_id="links.internal_nofollow", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "links.internal_nofollow", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"{len(internal_nofollow_pages)} trang gắn rel=\"nofollow\" lên {internal_nofollow_total} liên kết nội bộ (chặn dòng chảy PageRank).",
            recommendation="Gỡ rel=\"nofollow\" khỏi các liên kết nội bộ trỏ tới trang cần lập chỉ mục.",
            observed_value=internal_nofollow_pages[:20], expected_value=0,
        ))
    if internal_http_pages:
        checks.append(AuditCheck(rule_id="links.internal_http_protocol", url=home_url, status="NEEDS_REVIEW",
                                 observed={"pages": len(internal_http_pages), "links": internal_http_total}, expected="100% link nội bộ dùng HTTPS chuẩn"))
        issues.append(TechAuditIssue(
            url=home_url, severity="MEDIUM", category="INTERNAL_LINKS", rule_id="links.internal_http_protocol", run_id=run.run_id,
            finding_id=finding_id(run.project_id, "links.internal_http_protocol", home_url),
            check_status="NEEDS_REVIEW", confidence="HIGH",
            detail=f"{len(internal_http_pages)} trang chứa {internal_http_total} liên kết nội bộ dùng http:// hoặc lệch host www (tạo redirect thừa).",
            recommendation="Chạy Search & Replace đổi toàn bộ link nội bộ sang chuẩn HTTPS của domain chính.",
            observed_value=internal_http_pages[:20], expected_value=0,
        ))

    links_forensics = {
        "total_internal_occurrences": sum(int_occ.values()),
        "unique_internal_targets": len({u for u, _ in int_occ.keys()}),
        "internal_redirect_occurrences": internal_redirect_occ,
        "internal_broken_occurrences": internal_broken_occ,
        "total_external_occurrences": sum(ext_occ.values()),
        "unique_external_targets": len(ext_unique_occ),
        "external_checked_count": len(ext_probe_results),
        "external_ok_count": ext_ok_count,
        "external_broken_real_count": len(ext_broken_real),
        "external_bot_block_count": len(ext_bot_block),
        "external_redirect_count": len(ext_redirects),
        "top_external_domains": [{"domain": d, "occurrences": c} for d, c in ext_domains.most_common(15)],
        "template_issue_rows": template_issue_rows[:50],
        "external_broken_rows": ext_broken_real[:100],
        "external_bot_block_rows": ext_bot_block[:50],
        "external_redirect_rows": ext_redirects[:50],
        "internal_utm_pages_count": len(internal_utm_pages),
        "internal_utm_total": internal_utm_total,
        "internal_nofollow_pages_count": len(internal_nofollow_pages),
        "internal_nofollow_total": internal_nofollow_total,
        "internal_http_pages_count": len(internal_http_pages),
        "internal_http_total": internal_http_total,
        "cf_email_protection_occurrences": cf_email_total,
        "ext_missing_noopener_occurrences": ext_missing_noopener_total,
        "empty_anchor_occurrences": empty_anchor_total,
        "generic_anchor_occurrences": generic_anchor_total,
        "broken_and_redirect_rows": link_rows[:1000],
    }
    return links_forensics, issues, checks
