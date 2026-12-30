"""Evidence-based deep diagnostics. Similarity/template labels are hypotheses, never merge orders."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import re
from urllib.parse import parse_qsl, urljoin, urlsplit

from src.audit.catalog import classify_url_query, get_rule_meta
from src.audit.http import url_key
from src.audit.rules import finding_id, robot_directives
from src.models.audit import AuditCheck
from src.models.monitoring import TechAuditIssue

EXTRACTOR_VERSION = "main-v2"

_DATE_ARCHIVE_RE = re.compile(r"^/\d{4}(?:/\d{1,2}(?:/\d{1,2})?)?/?$")
_PAGED_RE = re.compile(r"/page/\d+/?$")

SCHEMA_REQUIRED_PROPS: dict[str, tuple[str, ...]] = {
    "Article": ("headline", "author", "datePublished"),
    "BlogPosting": ("headline", "author", "datePublished"),
    "NewsArticle": ("headline", "author", "datePublished"),
    "MedicalWebPage": ("name",),
    "Organization": ("name", "url"),
    "LocalBusiness": ("name", "address"),
    "MedicalOrganization": ("name", "url"),
    "MedicalClinic": ("name", "address"),
    "Hospital": ("name", "address"),
    "DiagnosticLab": ("name", "address"),
    "BreadcrumbList": ("itemListElement",),
    "FAQPage": ("mainEntity",),
    "Product": ("name",),
}

# Nested relationship keys whose inline Organization/Hospital/School nodes are
# secondary entity references (e.g. a doctor's past hospitals or associations)
# rather than the primary entity of the page, so missing address/url on them
# should not trigger S06 (schema.properties).
SCHEMA_REFERENCE_ONLY_KEYS: frozenset[str] = frozenset({
    "affiliation",
    "memberOf",
    "alumniOf",
    "recognizedBy",
})


def _classify_template(soup, base_url: str) -> tuple[str, str, str]:
    """Classify page template semantically by CMS body classes + URL pattern (never article heading hash)."""
    parsed = urlsplit(base_url)
    path = parsed.path or "/"
    body_classes = soup.body.get("class", []) if soup.body else []
    classes = [
        c for c in body_classes
        if re.match(r"^(home|blog|single|page-template|page$|archive|category|tag|tax|author|date|paged|search|woocommerce|post-type)", c)
        and not re.search(r"\d", c)
    ]
    class_set = set(classes)
    if path == "/" or "home" in class_set:
        return "home", "Trang chủ", ", ".join(sorted(classes)) or "URL path /"
    if _DATE_ARCHIVE_RE.match(path) or "date" in class_set:
        return "date-archive", "Lưu trữ theo ngày (Archive)", ", ".join(sorted(classes)) or "URL /YYYY/MM/"
    if _PAGED_RE.search(path) or "paged" in class_set:
        return "paged-archive", "Trang phân trang (Pagination)", ", ".join(sorted(classes)) or "URL /page/N/"
    if "search" in class_set or any(k in ("s", "q", "search") for k, _ in parse_qsl(parsed.query)):
        return "search-results", "Trang tìm kiếm nội bộ", ", ".join(sorted(classes)) or "Query tìm kiếm"
    if "author" in class_set or path.startswith("/author/"):
        return "author-archive", "Lưu trữ tác giả", ", ".join(sorted(classes)) or "URL /author/"
    if "tag" in class_set or path.startswith("/tag/"):
        return "tag-archive", "Lưu trữ thẻ (Tag)", ", ".join(sorted(classes)) or "URL /tag/"
    if "category" in class_set or any(c.startswith("tax-") for c in classes):
        return "category-archive", "Trang danh mục / Chuyên mục", ", ".join(sorted(classes)) or "Taxonomy archive"
    if "archive" in class_set:
        return "archive", "Trang lưu trữ (Archive)", ", ".join(sorted(classes)) or "Archive class"

    # Specific custom post types in WordPress
    cpt_classes = sorted(c for c in classes if c.startswith("single-") and c != "single-post")
    if cpt_classes:
        cpt_name = cpt_classes[0].removeprefix("single-").replace("_", " ").replace("-", " ").title()
        return cpt_classes[0], f"Chi tiết · {cpt_name}", ", ".join(sorted(classes))
    if "single-post" in class_set or "single" in class_set:
        return "single-post", "Bài viết (Single Post)", ", ".join(sorted(classes))
    if "woocommerce" in class_set:
        return "woocommerce", "Trang sản phẩm / WooCommerce", ", ".join(sorted(classes))

    page_tpls = sorted(c for c in classes if c.startswith("page-template-"))
    if page_tpls:
        short = page_tpls[0].removeprefix("page-template-").replace("_", " ").replace("-", " ").strip()
        return f"page:{page_tpls[0]}", f"Trang tĩnh / Dịch vụ ({short})", ", ".join(sorted(classes))
    if "page" in class_set:
        return "page", "Trang tĩnh / Dịch vụ", ", ".join(sorted(classes))

    segments = [seg for seg in path.split("/") if seg]
    if len(segments) >= 2:
        prefix = segments[0].lower()
        return f"section:{prefix}", f"Nhóm trang /{prefix}/*", f"URL pattern /{prefix}/*"
    return "root-page", "Trang gốc / Bài viết", "URL pattern /*"


def _heading_hierarchy_skipped(soup) -> bool:
    levels = []
    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        try:
            levels.append(int(tag.name[1]))
        except (ValueError, IndexError):
            continue
    for prev, curr in zip(levels, levels[1:]):
        if curr - prev > 1:
            return True
    return False


def extract_document(soup, base_url):
    # Work on a separate fragment; removing navigation must not alter the link/schema parser.
    from bs4 import BeautifulSoup
    raw_html_len = len(str(soup))
    fragment = BeautifulSoup(str(soup.body or soup), "lxml")
    for tag in fragment.select("script, style, nav, header, footer, aside, form, noscript, .elementor-location-header, .elementor-location-footer, [role=navigation]"):
        tag.decompose()
    # CSS selector lists select in document order: a testimonial <article> may precede the real page.
    main = (fragment.select_one("main") or fragment.select_one("[role=main]") or
            fragment.select_one(".entry-content") or fragment.select_one('[data-elementor-type="wp-page"]') or
            fragment.select_one('[data-elementor-type="wp-post"]') or fragment.select_one('[data-elementor-type="single-post"]'))
    body_text = " ".join(fragment.get_text(" ", strip=True).split())
    if main is None:
        articles = fragment.find_all("article")
        largest = max(articles, key=lambda t: len(t.get_text(" ", strip=True)), default=None)
        main = largest if largest is not None and len(largest.get_text(" ", strip=True)) >= .4 * len(body_text) else fragment
    main_text = " ".join(main.get_text(" ", strip=True).split())
    if len(main_text.split()) < 80 and len(body_text) > 5 * len(main_text):
        main, main_text = fragment, body_text
    text = main_text[:200000]
    words = re.findall(r"\w+", text.casefold())
    shingles = {sha256(" ".join(words[i:i+5]).encode()).hexdigest()[:16] for i in range(max(0, len(words)-4))}
    template_id, template_label, template_hint = _classify_template(soup, base_url)
    hreflang = []
    for tag in soup.select("link[hreflang][href]"):
        try:
            hreflang.append({"lang": str(tag["hreflang"]).lower(), "url": url_key(urljoin(base_url, str(tag["href"])))})
        except ValueError:
            pass
    h1_tags = [h.get_text(" ", strip=True) for h in soup.find_all("h1") if h.get_text(" ", strip=True)]
    h2_count = len(soup.find_all("h2"))
    imgs = soup.select("img")
    missing_alt = sum(1 for img in imgs if img.get("alt") is None)
    missing_dims = sum(1 for img in imgs if not (img.get("width") and img.get("height")))
    data_nosnippet_count = len(soup.select("[data-nosnippet]"))
    has_table = bool(main.find("table"))
    has_lists = bool(main.find(["ul", "ol"]))
    visible_dates = [
        str(t.get("datetime") or t.get_text(" ", strip=True))[:40]
        for t in soup.find_all("time")[:5]
        if (t.get("datetime") or t.get_text(" ", strip=True))
    ]
    author_el = soup.select_one('[rel="author"], .author, .byline, [itemprop="author"]')
    text_ratio = round(len(text) / max(1, raw_html_len), 4)
    parsed_path = urlsplit(base_url).path or "/"
    return {
        "content_extractor_version": EXTRACTOR_VERSION,
        "main_text_excerpt": text[:16000],
        "word_count": len(words),
        "content_hash": sha256(" ".join(words).encode()).hexdigest() if words else "",
        "content_shingles": sorted(shingles)[:64],
        "template_id": template_id,
        "template_label": template_label,
        "template_hint": template_hint,
        "hreflang": hreflang,
        "html_lang": str(soup.html.get("lang", "")) if soup.html else "",
        "js_shell": bool(soup.select_one("#root, #app, #__next, #__nuxt")) and len(words) < 80,
        "meta_description": str((soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)}) or {}).get("content", "")),
        "image_count": len(imgs),
        "images_missing_alt": missing_alt,
        "images_missing_dimensions": missing_dims,
        "h1_count": len(h1_tags),
        "h2_count": h2_count,
        "heading_hierarchy_skipped": _heading_hierarchy_skipped(soup),
        "has_table": has_table,
        "has_lists": has_lists,
        "data_nosnippet_count": data_nosnippet_count,
        "text_to_html_ratio": text_ratio,
        "visible_dates": visible_dates,
        "has_author_byline": bool(author_el),
        "is_date_archive": bool(_DATE_ARCHIVE_RE.match(parsed_path)),
    }


def schema_nodes(metadata):
    result = []
    def walk(node):
        if isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, dict):
            if node.get("@type"):
                result.append(node)
            for key, value in node.items():
                if key != "@context" and isinstance(value, (dict, list)):
                    walk(value)
    walk(metadata.get("json_ld", []))
    return result


def find_missing_schema_properties(metadata) -> list[dict[str, object]]:
    """Return missing required Schema.org properties, skipping secondary reference nodes
    nested under affiliation/memberOf/alumniOf/recognizedBy."""
    missing_props: list[dict[str, object]] = []

    def walk(node):
        if isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, dict):
            raw_types = node.get("@type", [])
            type_list = [raw_types] if isinstance(raw_types, str) else list(raw_types or [])
            for tname in type_list:
                req = SCHEMA_REQUIRED_PROPS.get(str(tname))
                if not req:
                    continue
                absent = [prop for prop in req if not node.get(prop)]
                if absent:
                    missing_props.append({"type": str(tname), "missing": absent})
            for key, value in node.items():
                if key == "@context" or key in SCHEMA_REFERENCE_ONLY_KEYS:
                    continue
                if isinstance(value, (dict, list)):
                    walk(value)

    walk(metadata.get("json_ld", []))
    return missing_props


def _is_canonical_indexable_candidate(page) -> bool:
    """True when a fetched 200 HTML page is not a redirect alias, excluded, or canonicalized elsewhere."""
    meta = page.metadata
    if page.fetch_status != "FETCHED" or meta.get("status_code") != 200:
        return False
    if not meta.get("is_html", True) or meta.get("challenge_detected"):
        return False
    if meta.get("redirect_hops"):
        return False
    if page.expected_indexation == "exclude":
        return False
    canonicals = meta.get("canonicals", []) or ([meta["canonical"]] if meta.get("canonical") else [])
    final_url = meta.get("final_url") or page.url
    if canonicals and canonicals[0] != final_url:
        return False
    return True


def evaluate_deep(pages, run):
    issues, checks = [], []
    templates, hashes, params = defaultdict(list), defaultdict(list), defaultdict(list)
    by_url = {p.url: p for p in pages}
    valid = [
        p for p in pages
        if p.fetch_status == "FETCHED" and p.metadata.get("status_code") == 200
        and p.metadata.get("is_html") and not p.metadata.get("challenge_detected")
    ]
    canonical_valid = [p for p in valid if _is_canonical_indexable_candidate(p)]
    canonical_urls = {p.url for p in canonical_valid}
    home_hashes = {
        p.metadata.get("content_hash")
        for p in canonical_valid
        if "homepage" in p.sources and p.metadata.get("content_hash")
    }

    def emit(page, rule, state, observed, detail, recommendation, severity="LOW", category="ONPAGE_TECH"):
        refs = [f"page:{page.url}"]
        checks.append(AuditCheck(rule_id=rule, url=page.url, status=state, observed=observed, evidence_refs=refs))
        if state in ("FAIL", "NEEDS_REVIEW"):
            issues.append(TechAuditIssue(
                url=page.url, rule_id=rule, run_id=run.run_id,
                finding_id=finding_id(run.project_id, rule, page.url), severity=severity, category=category,
                detail=detail, recommendation=recommendation, check_status=state,
                confidence="HIGH" if state == "FAIL" else "LOW", observed_value=observed, evidence_refs=refs,
                verification_steps=f"Thu thập mới cùng phạm vi và chạy lại luật {rule}; chỉ xác nhận khắc phục khi PASS.",
            ))

    schema_rows = []
    for page in valid:
        meta = page.metadata
        is_canon_cand = page.url in canonical_urls
        if not meta.get("redirect_hops"):
            templates[meta.get("template_id", "unknown")].append(page)
        if is_canon_cand and meta.get("word_count", 0) >= 80 and meta.get("content_hash"):
            hashes[meta["content_hash"]].append(page)
        path = urlsplit(page.url)
        if path.query:
            q_kind, q_keys = classify_url_query(page.url)
            params[(path.path, tuple(q_keys), q_kind)].append(page.url)

        # Archive bloat detection (WordPress date archives duplicating homepage or indexable date archives)
        if is_canon_cand and meta.get("is_date_archive") and "noindex" not in robot_directives(meta):
            dup_home = bool(meta.get("content_hash") and meta.get("content_hash") in home_hashes)
            emit(
                page, "onpage.archive_bloat", "NEEDS_REVIEW",
                {"template": meta.get("template_id"), "duplicates_homepage": dup_home},
                "Trang lưu trữ theo ngày (/YYYY/MM/DD/) đang cho phép index" + (" và trùng nội dung trang chủ." if dup_home else "."),
                "Tắt hoặc gắn noindex cho Date Archive trong plugin SEO (Rank Math/Yoast) để tránh phình chỉ mục.",
                severity="MEDIUM" if dup_home else "LOW", category="ONPAGE_TECH",
            )

        # Schema graph + missing + required properties
        nodes = schema_nodes(meta)
        ids = {urljoin(page.url, str(n["@id"])) for n in nodes if n.get("@id")}
        conflicts, unresolved = [], []
        definitions = defaultdict(set)
        def references(value):
            if isinstance(value, list):
                for item in value:
                    references(item)
            elif isinstance(value, dict):
                if set(value) == {"@id"}:
                    ref = urljoin(page.url, str(value["@id"]))
                    if ref.startswith(page.url.split("#")[0] + "#") and ref not in ids:
                        unresolved.append(ref)
                for item in value.values():
                    if isinstance(item, (dict, list)):
                        references(item)
        for node in nodes:
            if node.get("@id") and node.get("name"):
                definitions[urljoin(page.url, str(node["@id"]))].add(str(node["name"]).strip().casefold())
        conflicts = [key for key, names in definitions.items() if len(names) > 1]
        references(meta.get("json_ld", []))
        contexts = [x.get("@context") for x in meta.get("json_ld", []) if isinstance(x, dict)]
        state = "NOT_APPLICABLE" if not nodes else "NEEDS_REVIEW" if conflicts or unresolved or not any(contexts) else "PASS"
        missing_props = find_missing_schema_properties(meta)
        observed = {
            "nodes": len(nodes),
            "types": sorted({str(n.get("@type")) for n in nodes}),
            "conflicting_ids": conflicts,
            "unresolved_local_ids": sorted(set(unresolved)),
            "has_context": any(contexts),
            "missing_properties": missing_props,
        }
        emit(page, "schema.graph", state, observed, "Đồ thị JSON-LD có tham chiếu/định danh cần đối chiếu.",
             "Kiểm tra @context, @id và dữ liệu hiển thị. Đây là kiểm tra graph cơ bản, không thay Rich Results Test.", category="SCHEMA_ERROR")
        if is_canon_cand and "noindex" not in robot_directives(meta):
            if not nodes and ("homepage" in page.sources or "core" in page.sources or "sitemap" in page.sources):
                emit(page, "schema.missing", "NEEDS_REVIEW", {"nodes": 0},
                     "Trang quan trọng chưa khai báo dữ liệu cấu trúc JSON-LD.",
                     "Bổ sung Schema phù hợp loại trang (Article, Service, LocalBusiness/MedicalClinic, BreadcrumbList).",
                     severity="LOW", category="SCHEMA_ERROR")
            elif nodes:
                emit(page, "schema.missing", "PASS", {"nodes": len(nodes)}, "", "", category="SCHEMA_ERROR")
            if nodes:
                emit(page, "schema.properties", "NEEDS_REVIEW" if missing_props else "PASS",
                     missing_props,
                     f"Schema thiếu thuộc tính cốt lõi trên {len(missing_props)} node.",
                     "Bổ sung các thuộc tính chuẩn theo Schema.org (author, datePublished, headline, address, sameAs...).",
                     severity="LOW", category="SCHEMA_ERROR")
        schema_rows.append({"url": page.url, **observed, "status": state})

        # Render comparison
        render = meta.get("render", {})
        if render.get("status") == "MEASURED":
            dom = render["metadata"]
            r_conflicts = {
                "raw_canonical": meta.get("canonicals", []), "dom_canonical": dom.get("canonicals", []),
                "raw_robots": sorted(robot_directives(meta)), "dom_robots": sorted(robot_directives(dom)),
            }
            changed = r_conflicts["raw_canonical"] != r_conflicts["dom_canonical"] or r_conflicts["raw_robots"] != r_conflicts["dom_robots"]
            emit(page, "render.directives", "FAIL" if changed else "PASS", r_conflicts,
                 "Canonical hoặc robots thay đổi giữa HTML gốc và DOM render.",
                 "Đồng bộ chỉ thị trong HTML và JavaScript; đối chiếu bằng URL Inspection.", severity="HIGH", category="INDEXABILITY")
            emit(page, "render.content", "NEEDS_REVIEW" if dom.get("word_count", 0) > max(80, meta.get("word_count", 0) * 2) else "PASS",
                 {"raw_words": meta.get("word_count"), "dom_words": dom.get("word_count")},
                 "Nội dung chính phụ thuộc JavaScript trong mẫu render.",
                 "Kiểm tra nội dung HTML ban đầu và khả năng xử lý JavaScript của nền tảng tìm kiếm và AI crawler.")

        # Hreflang checks
        alternate_observations, alternate_states = [], []
        for alternate in meta.get("hreflang", []):
            target = by_url.get(alternate["url"])
            if not target or target.fetch_status != "FETCHED":
                alt_state = "UNKNOWN"
            else:
                target_meta = target.metadata
                reciprocal = any(a["url"] == page.url for a in target_meta.get("hreflang", []))
                alt_state = "FAIL" if target_meta.get("status_code") != 200 or "noindex" in robot_directives(target_meta) else "NEEDS_REVIEW" if not reciprocal else "PASS"
            alternate_observations.append({**alternate, "status": alt_state})
            alternate_states.append(alt_state)
        if alternate_states:
            agg_state = next((s for s in ("FAIL", "NEEDS_REVIEW", "UNKNOWN") if s in alternate_states), "PASS")
            emit(page, "international.hreflang", agg_state, alternate_observations,
                 "Đích hreflang lỗi/noindex hoặc chưa có liên kết trả về trong mẫu.",
                 "Đối chiếu locale, reciprocal, canonical và mục tiêu index.", category="INDEXABILITY")

    # Exact & Near duplicates ONLY on canonical indexable pages (never on 301 aliases or canonicalized query URLs!)
    duplicates = []
    exact_urls = set()
    for group in hashes.values():
        if len(group) < 2:
            continue
        urls = sorted(p.url for p in group)
        duplicates.append({"kind": "EXACT_MAIN_TEXT", "urls": urls, "similarity": 1.0})
        exact_urls.update(urls)
        for page in group:
            emit(page, "duplicates.exact", "NEEDS_REVIEW", urls,
                 f"Nội dung chính trùng với {len(urls) - 1} trang indexable khác trong phạm vi crawl.",
                 "Đối chiếu intent/canonical và dữ liệu hiệu suất; gộp trang (301), gắn canonical hoặc noindex trang lưu trữ.")

    buckets, compared = defaultdict(list), set()
    max_pairs, capped = 20000, False
    for page in canonical_valid:
        if page.url in exact_urls or page.metadata.get("word_count", 0) < 120:
            continue
        for key in page.metadata.get("content_shingles", [])[:4]:
            buckets[key].append(page)
    near_reported = set()
    for bucket in buckets.values():
        for i, first in enumerate(bucket):
            for second in bucket[i + 1:]:
                pair = tuple(sorted((first.url, second.url)))
                if pair in compared:
                    continue
                if len(compared) >= max_pairs:
                    capped = True
                    break
                compared.add(pair)
                a, b = set(first.metadata.get("content_shingles", [])), set(second.metadata.get("content_shingles", []))
                similarity = len(a & b) / len(a | b) if a or b else 0
                if similarity >= .82:
                    duplicates.append({"kind": "SIMILAR_MAIN_TEXT_SAMPLE", "urls": list(pair), "similarity": round(similarity, 3)})
                    for page, peer in ((first, second), (second, first)):
                        if page.url not in near_reported:
                            near_reported.add(page.url)
                            emit(page, "duplicates.near", "NEEDS_REVIEW", {"peer": peer.url, "similarity": round(similarity, 3)},
                                 "Mẫu nội dung chính tương tự cao trên trang indexable; chưa chứng minh cannibalization.",
                                 "Đối chiếu intent, query overlap và canonical trước quyết định biên tập.")
            if capped:
                break
        if capped:
            break

    outcomes = {(c.url, c.rule_id) for c in checks}
    for page in valid:
        is_canon_cand = page.url in canonical_urls
        for rule in ("duplicates.exact", "duplicates.near"):
            if (page.url, rule) not in outcomes:
                if not is_canon_cand:
                    emit(page, rule, "NOT_APPLICABLE", None, "", "")
                else:
                    emit(page, rule, "UNKNOWN" if capped and rule.endswith("near") else "PASS" if page.metadata.get("word_count", 0) >= 120 else "NOT_APPLICABLE", None, "", "")

    parameter_rows = [
        {
            "path": path, "keys": list(keys), "kind": kind, "count": len(urls), "urls": urls,
            "status": "NEEDS_REVIEW" if len(urls) >= 5 else "OBSERVED",
        }
        for (path, keys, kind), urls in sorted(params.items(), key=lambda x: -len(x[1]))
    ]
    template_rows = [
        {
            "template_id": key,
            "label": group[0].metadata.get("template_label") or key,
            "hint": group[0].metadata.get("template_hint", ""),
            "url_count": len(group),
            "urls": [p.url for p in group],
            "representative_url": group[0].url,
            "rendered_count": sum(p.metadata.get("render", {}).get("status") == "MEASURED" for p in group),
            "method": "CMS body-class & URL pattern heuristic; HYPOTHESIS",
        }
        for key, group in sorted(templates.items(), key=lambda x: -len(x[1]))
    ]
    return issues, checks, {
        "templates": template_rows,
        "duplicates": duplicates,
        "parameters": parameter_rows,
        "schema": schema_rows,
        "duplicate_comparison_count": len(compared),
        "duplicate_coverage": "PARTIAL" if capped else "CANDIDATE_SAMPLE",
    }


def build_grouped_issues(issues: list[TechAuditIssue], pages: list) -> list[dict]:
    """Group all issues (FAIL + NEEDS_REVIEW) by rule_id for Issue-First SEO workflow."""
    by_url = {p.url: p for p in pages}
    groups: dict[tuple[str, str], list[TechAuditIssue]] = defaultdict(list)
    for issue in issues:
        groups[(issue.rule_id or issue.category, issue.check_status or "FAIL")].append(issue)

    sev_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    status_rank = {"FAIL": 0, "NEEDS_REVIEW": 1}
    rows = []
    for (rule_id, check_status), items in groups.items():
        meta = get_rule_meta(rule_id)
        from src.audit.checklist_v2 import get_checklist_entry
        v2 = get_checklist_entry(rule_id)
        urls = sorted({i.url for i in items})
        tpl_counts: dict[str, int] = defaultdict(int)
        clicks = sessions = conversions = 0.0
        for u in urls:
            p = by_url.get(u)
            if not p:
                continue
            tpl = p.metadata.get("template_label") or p.metadata.get("template_id") or "Chưa phân loại"
            tpl_counts[tpl] += 1
            sm = p.metadata.get("source_metrics", {})
            clicks += float(sm.get("gsc", {}).get("clicks", 0))
            sessions += float(sm.get("ga4", {}).get("sessions", 0))
            conversions += float(sm.get("ga4", {}).get("conversions", 0))
        top_templates = sorted(tpl_counts.items(), key=lambda x: -x[1])[:3]
        worst_sev = min(items, key=lambda i: sev_rank.get(i.severity, 9)).severity
        workflow_counts: dict[str, int] = defaultdict(int)
        for i in items:
            workflow_counts[i.workflow_status or "OPEN"] += 1
        rows.append({
            "group_key": f"{rule_id}:{check_status}",
            "code": v2["code"] if v2 else "",
            "rule_id": rule_id,
            "title": v2["title"] if v2 else meta["title"],
            "pillar": meta["pillar"],
            "v2_pillar": v2["pillar"] if v2 else meta["pillar"],
            "priority": v2["priority"] if v2 else ("P0" if worst_sev == "CRITICAL" else "P1" if worst_sev == "HIGH" else "P2"),
            "owner": v2["owner_label"] if v2 else meta["owner"],
            "owner_role": v2["owner_role"] if v2 else "SEO",
            "sources": v2["sources"] if v2 else ["CRAWL"],
            "impact": meta["impact"],
            "root_cause": v2["root_cause"] if v2 else "",
            "impact_seo": v2["impact_seo"] if v2 else meta["impact"],
            "impact_ux": v2["impact_ux"] if v2 else "",
            "impact_geo": v2["impact_geo"] if v2 else "",
            "fix_steps": meta["fix_steps"],
            "fix_steps_list": v2["fix_steps"] if v2 else [meta["fix_steps"]],
            "acceptance_criteria": v2["acceptance_criteria"] if v2 else "",
            "check_status": check_status,
            "severity": worst_sev,
            "category": items[0].category,
            "affected_count": len(urls),
            "affected_urls": urls[:200],
            "finding_ids": [i.finding_id for i in items if i.finding_id],
            "sample_detail": items[0].detail,
            "recommendation": items[0].recommendation,
            "top_templates": [{"label": k, "count": v} for k, v in top_templates],
            "observed_clicks": round(clicks, 1),
            "observed_sessions": round(sessions, 1),
            "observed_conversions": round(conversions, 1),
            "workflow_counts": dict(workflow_counts),
        })
    rows.sort(key=lambda r: (status_rank.get(r["check_status"], 9), sev_rank.get(r["severity"], 9), -r["affected_count"], r["rule_id"]))
    return rows


def compare_runs(previous, current_pages, current_checks, current_issues, ruleset):
    if not previous:
        return {"status": "NO_BASELINE", "changes": []}
    old_pages = {p.url: p for p in previous.pages}
    checks = {(c.url, c.rule_id): c.status for c in current_checks}
    current_ids = {i.finding_id for i in current_issues}
    old_ids = {i.finding_id for i in previous.issues}
    rows = []
    for page in current_pages:
        old = old_pages.get(page.url)
        if not old or page.fetch_status != "FETCHED" or old.fetch_status != "FETCHED":
            continue
        for key in ("status_code", "canonicals", "meta_robots", "content_hash"):
            if old.metadata.get(key) != page.metadata.get(key):
                rows.append({"url": page.url, "field": key, "before": old.metadata.get(key), "after": page.metadata.get(key)})
    verified = [i.finding_id for i in previous.issues if checks.get((i.url, i.rule_id)) == "PASS"]
    return {
        "status": "COMPARED", "baseline_run_id": previous.run_id, "same_ruleset": previous.ruleset_version == ruleset,
        "scope_added": len({p.url for p in current_pages} - set(old_pages)),
        "scope_not_reobserved": len(set(old_pages) - {p.url for p in current_pages}),
        "new_finding_ids": sorted(current_ids - old_ids), "verified_clear_finding_ids": verified,
        "changes": rows, "causality": "Quan sát trước/sau; chưa chứng minh tác động tới xếp hạng hoặc doanh thu.",
    }
