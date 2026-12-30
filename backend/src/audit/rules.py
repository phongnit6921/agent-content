"""Evidence-backed Technical SEO & GEO rules, pillar health scorecards, and incident grouping."""

from __future__ import annotations

from collections import defaultdict, deque
from fnmatch import fnmatchcase
from hashlib import sha256
import re
from urllib.parse import urlsplit

from src.audit.catalog import PILLAR_META, get_rule_meta
from src.audit.http import robots_allowed
from src.models.audit import AuditCheck, AuditIncident, AuditOptions, AuditPage
from src.models.monitoring import TechAuditIssue

SEVERITY = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
RULESET = "phase3.1"


def finding_id(project_id: str, rule: str, url: str) -> str:
    return sha256(f"{project_id}|{rule}|{url}".encode()).hexdigest()[:24]


def expected_indexation(page: AuditPage, options: AuditOptions) -> tuple[str, str]:
    parts = urlsplit(page.url)
    path = parts.path + ("?" + parts.query if parts.query else "")
    for rule in options.indexation_rules:
        if fnmatchcase(path, rule.pattern):
            return rule.expected, f"configured:{rule.pattern}"
    if "core" in page.sources or "homepage" in page.sources:
        return "index", "core"
    if "sitemap" in page.sources:
        return "index", "sitemap_assumption"
    return "unknown", "unknown"


def robot_directives(metadata: dict, bot: str = "googlebot") -> set[str]:
    entries = metadata.get("robots_meta", [])
    directives = []
    for entry in entries:
        if entry["name"] in ("robots", bot):
            directives.extend(re.split(r"[\s,]+", entry["content"].lower()))
    scope = "*"
    header = metadata.get("x_robots_tag", "")
    for token in header.lower().split(","):
        token = token.strip()
        if ":" in token and token.split(":", 1)[0].strip() not in ("max-snippet", "max-image-preview", "max-video-preview", "unavailable_after"):
            scope, token = [p.strip() for p in token.split(":", 1)]
        if scope in ("*", bot):
            directives.extend(token.split())
    # Legacy/imported metadata may not have separated fields.
    if not entries and not header:
        directives.extend(re.split(r"[\s,]+", (metadata.get("meta_robots") or "").lower()))
    result = set(directives)
    if "none" in result:
        result.update(("noindex", "nofollow"))
    return result


def evaluate_pages(*, project_id: str, run_id: str, pages: list[AuditPage],
                   options: AuditOptions, robots: dict, graph_complete: bool) -> tuple[list[TechAuditIssue], list[AuditCheck]]:
    issues: list[TechAuditIssue] = []
    checks: list[AuditCheck] = []
    by_url = {p.url: p for p in pages}
    inbound: dict[str, set[str]] = defaultdict(set)
    adjacency: dict[str, set[str]] = defaultdict(set)
    redirects = {}
    for page in pages:
        if page.fetch_status != "FETCHED" or not 200 <= int(page.metadata.get("status_code", 0)) < 300:
            continue
        source = page.metadata.get("final_url") or page.url
        if source != page.url:
            redirects[page.url] = source
        targets = set(page.metadata.get("internal_links", [])) | set(page.metadata.get("render", {}).get("metadata", {}).get("internal_links", []))
        for target in targets:
            if target != source:
                inbound[target].add(source)
                adjacency[source].add(target)

    # Click depth uses only homepage-reachable links, not the seed crawl order.
    depths: dict[str, int] = {}
    queue = deque()
    for p in pages:
        if "homepage" in p.sources:
            home = p.metadata.get("final_url") or p.url
            depths[home] = 0
            queue.append(home)
    while queue:
        source = queue.popleft()
        target = redirects.get(source)
        if target and (target not in depths or depths[target] > depths[source]):
            depths[target] = depths[source]
            queue.appendleft(target)
        for target in adjacency[source]:
            if target not in depths or depths[target] > depths[source] + 1:
                depths[target] = depths[source] + 1
                queue.append(target)

    def check(page: AuditPage, rule: str, status: str, observed=None, expected=None,
              severity="MEDIUM", category="INDEXABILITY", detail="", recommendation=""):
        ref = f"page:{page.url}"
        checks.append(AuditCheck(rule_id=rule, url=page.url, status=status, observed=observed,
                                 expected=expected, evidence_refs=[ref]))
        if status not in ("FAIL", "NEEDS_REVIEW"):
            return
        issues.append(TechAuditIssue(
            url=page.url, severity=severity, category=category,
            detail=detail, recommendation=recommendation, rule_id=rule, run_id=run_id,
            finding_id=finding_id(project_id, rule, page.url), check_status=status,
            confidence="HIGH" if status == "FAIL" else "LOW", observed_value=observed,
            expected_value=expected, evidence_refs=[ref],
            verification_steps=f"Thu thập mới URL và chạy lại luật {rule} cùng cấu hình; chỉ đóng khi PASS.",
        ))

    titles = defaultdict(list)
    meta_descs = defaultdict(list)
    for page in pages:
        page.expected_indexation, page.expected_indexation_source = expected_indexation(page, options)
        page.inbound_urls = sorted(inbound.get(page.url, set()))
        page.depth = depths.get(page.url)
        meta = page.metadata
        status = int(meta.get("status_code") or 0)
        origin = "{0.scheme}://{0.netloc}".format(urlsplit(page.url))
        policy = robots.get(origin, {})
        google_allowed = robots_allowed(policy.get("text", ""), page.url, "googlebot") if policy.get("status") == "AVAILABLE" else None
        should_index = page.expected_indexation == "index"
        if google_allowed is False:
            check(page, "robots.googlebot", "FAIL" if should_index else "NOT_APPLICABLE" if page.expected_indexation == "exclude" else "NEEDS_REVIEW",
                  False, "crawl allowed" if should_index else page.expected_indexation,
                  severity="CRITICAL" if "core" in page.sources or "homepage" in page.sources else "HIGH",
                  detail="Robots.txt chặn Googlebot trên URL cần xem xét.",
                  recommendation="Đối chiếu mục đích URL và điều chỉnh quy tắc robots nếu cần crawl.")
        else:
            check(page, "robots.googlebot", "PASS" if google_allowed else "UNKNOWN", google_allowed, True)
        redirect_error = meta.get("error") in ("REDIRECT_LOOP", "TOO_MANY_REDIRECTS")
        if redirect_error:
            check(page, "redirect.chain", "FAIL", meta.get("redirect_hops"), "Không có vòng lặp chuyển hướng",
                  severity="HIGH", category="REDIRECT_CHAIN", detail="Vòng lặp hoặc quá nhiều bước chuyển hướng.",
                  recommendation="Sửa quy tắc chuyển hướng và kiểm tra lại toàn bộ chuỗi.")
        if page.fetch_status in ("QUEUED", "BLOCKED", "SKIPPED") or status == 0:
            page.observed_indexability = "UNKNOWN"
            for rule in ("http.status", "redirect.chain", "index.noindex", "canonical.target", "canonical.multiple", "canonical.sitemap", "links.orphan", "onpage.title", "onpage.h1", "schema.syntax", "onpage.duplicate_title"):
                if rule == "redirect.chain" and redirect_error:
                    continue
                check(page, rule, "UNKNOWN", meta.get("error") or page.fetch_status)
            continue

        historical_missing = status in (404, 410) and page.expected_indexation == "unknown" and not page.inbound_urls
        intentional_missing = status in (404, 410) and page.expected_indexation == "exclude"
        # WordPress preview/admin URLs returning 401/403 with no inbound links should be LOW review, not HIGH blocker
        no_inbound_forbidden = status in (401, 403) and page.expected_indexation == "unknown" and not page.inbound_urls
        http_state = (
            "ERROR" if status == 429 else "NOT_APPLICABLE" if intentional_missing else
            "NEEDS_REVIEW" if status in (401, 403) or historical_missing else "FAIL" if not 200 <= status < 300 else "PASS"
        )
        check(
            page, "http.status", http_state, status, "HTTP theo mục đích URL",
            severity="LOW" if (historical_missing or no_inbound_forbidden) else "CRITICAL" if should_index and ("core" in page.sources or status >= 500) else "HIGH",
            category="HTTP_ERROR",
            detail=(f"URL đã biết trả HTTP {status}; chưa rõ mục đích, chưa thấy inbound link. Nguồn: {', '.join(page.sources)}."
                    if (historical_missing or no_inbound_forbidden) else f"HTTP {status} trên URL; referrers: {len(page.inbound_urls)}."),
            recommendation=("Xác minh URL lịch sử/quản trị có cần tồn tại không. Giữ nguyên hoặc cấu hình Exclude nếu không cần SEO."
                            if (historical_missing or no_inbound_forbidden) else "Kiểm tra phản hồi thực tế và xử lý URL hoặc liên kết nguồn theo mục đích trang."),
        )
        chain = meta.get("redirect_hops", [])
        check(page, "redirect.chain", "FAIL" if len(chain) >= 2 else "PASS", chain, "Tối đa một bước chuyển hướng",
              severity="HIGH", category="REDIRECT_CHAIN", detail=f"Chuỗi chuyển hướng có {len(chain)} bước.",
              recommendation="Cập nhật liên kết và quy tắc chuyển hướng về đích cuối phù hợp.")
        init_code = int(meta.get("initial_status_code") or 0)
        if chain and init_code in (302, 307):
            check(page, "redirect.temporary_302", "NEEDS_REVIEW", {"initial_status": init_code, "final_url": meta.get("final_url")},
                  "301/308 cho chuyển hướng vĩnh viễn", severity="LOW", category="REDIRECT_CHAIN",
                  detail=f"URL chuyển hướng bằng mã tạm thời HTTP {init_code} tới {meta.get('final_url')}.",
                  recommendation="Đổi sang chuyển hướng vĩnh viễn 301 nếu đây là thay đổi URL cố định.")
        elif chain:
            check(page, "redirect.temporary_302", "PASS", init_code, "301/308", category="REDIRECT_CHAIN")
        check(page, "sitemap.redirect", "FAIL" if chain and "sitemap" in page.sources else "PASS", chain, "Sitemap chứa URL đích trực tiếp",
              severity="MEDIUM", category="REDIRECT_CHAIN", detail="URL trong sitemap có chuyển hướng.",
              recommendation="Đồng bộ sitemap về đích cuối phù hợp.")

        if not 200 <= status < 300 or not meta.get("is_html", True) or meta.get("challenge_detected"):
            page.observed_indexability = "UNKNOWN"
            if meta.get("challenge_detected"):
                check(page, "access.challenge", "NEEDS_REVIEW", True, False, severity="LOW", category="HTTP_ERROR",
                      detail="Phản hồi có dấu hiệu trang xác minh/chặn bot.", recommendation="Đối chiếu CDN/WAF và nội dung trả về cho crawler trước khi kết luận on-page.")
            for rule in ("index.noindex", "canonical.target", "canonical.multiple", "canonical.sitemap", "links.orphan", "onpage.title", "onpage.h1", "schema.syntax", "onpage.duplicate_title"):
                check(page, rule, "UNKNOWN" if status >= 400 else "NOT_APPLICABLE")
            continue

        directives = robot_directives(meta)
        noindex = "noindex" in directives
        page.observed_indexability = "NOINDEX" if noindex else "ALLOWED"
        check(page, "index.noindex", "FAIL" if noindex and should_index else "NEEDS_REVIEW" if noindex and page.expected_indexation == "unknown" else "PASS",
              sorted(directives), page.expected_indexation,
              severity="CRITICAL" if "core" in page.sources or "homepage" in page.sources else "HIGH" if should_index else "LOW",
              detail="URL có chỉ thị noindex; đối chiếu với mục tiêu index đã cấu hình.",
              recommendation="Gỡ noindex nếu URL cần SEO hoặc cấu hình exclude nếu chủ ý loại khỏi index.")

        canonicals = meta.get("canonicals", []) or ([meta["canonical"]] if meta.get("canonical") else [])
        check(page, "canonical.multiple", "FAIL" if len(set(canonicals)) > 1 else "PASS", canonicals, "Một đích canonical nhất quán",
              severity="HIGH", detail="Có nhiều đích canonical mâu thuẫn.", recommendation="Đồng bộ canonical HTML và HTTP header.")
        check(page, "canonical.valid", "FAIL" if meta.get("canonical_errors") else "PASS", meta.get("canonical_errors", []), "URL canonical hợp lệ",
              severity="HIGH", detail="Canonical chứa URL không hợp lệ.", recommendation="Dùng URL HTTP(S) hợp lệ cho canonical.")
        target = by_url.get(canonicals[0]) if canonicals else None
        bad_target = target and target.fetch_status == "FETCHED" and (int(target.metadata.get("status_code", 0)) >= 400 or "noindex" in robot_directives(target.metadata) or bool(target.metadata.get("redirect_hops")))
        check(page, "canonical.target", "FAIL" if bad_target else "PASS" if target and target.fetch_status == "FETCHED" and int(target.metadata.get("status_code", 0)) == 200 else "NOT_APPLICABLE" if not canonicals else "UNKNOWN",
              {"target": canonicals[0] if canonicals else None, "status": target.metadata.get("status_code") if target else None}, "Canonical trả 200 và không noindex/redirect",
              severity="HIGH", detail="Đích canonical lỗi, noindex hoặc tiếp tục chuyển hướng.", recommendation="Trỏ canonical về URL chuẩn có thể index và kiểm tra lại đích.")
        mismatch = bool(canonicals and canonicals[0] != meta.get("final_url", page.url))
        check(page, "canonical.sitemap", "FAIL" if mismatch and "sitemap" in page.sources and page.expected_indexation != "exclude" else "PASS",
              canonicals, "Sitemap nhất quán với URL canonical",
              severity="HIGH", detail="URL trong sitemap canonical sang URL khác.", recommendation="Chỉ giữ URL canonical phù hợp trong sitemap; kiểm tra ý định hợp nhất trang.")

        orphan = "sitemap" in page.sources and "homepage" not in page.sources and not page.inbound_urls and not noindex and page.expected_indexation != "exclude"
        check(page, "links.orphan", "NEEDS_REVIEW" if orphan else "PASS", {"inbound_count": len(page.inbound_urls), "graph_complete": graph_complete}, "Có liên kết nội bộ từ phạm vi đã biết",
              severity="LOW", category="SUSPECTED_ORPHAN_PAGE", detail="Chưa ghi nhận inbound link trong đồ thị đã thu thập; cần xác minh phạm vi.",
              recommendation="Kiểm tra nguồn còn thiếu và bổ sung liên kết ngữ cảnh từ trang phù hợp nếu cần.")

        excluded = page.expected_indexation == "exclude"
        is_canonical_self = not chain and not mismatch and not excluded
        title = str(meta.get("title") or "").strip()
        check(page, "onpage.title", "NOT_APPLICABLE" if excluded else "PASS" if title else "FAIL", title, "Tiêu đề trang rõ ràng",
              category="ONPAGE_TECH", detail="Thiếu title trong HTML thu thập.", recommendation="Kiểm tra template/title hoặc render để xác nhận nội dung phụ thuộc JavaScript.")
        check(page, "onpage.h1", "NOT_APPLICABLE" if excluded else "PASS" if meta.get("h1") else "NEEDS_REVIEW", meta.get("h1"), "Tiêu đề chính rõ ràng",
              severity="LOW", category="ONPAGE_TECH", detail="Chưa thấy H1 trong HTML thu thập.", recommendation="Xem cấu trúc tiêu đề và nội dung sau render nếu dùng JavaScript.")
        schema_errors = meta.get("json_ld_errors", [])
        check(page, "schema.syntax", "FAIL" if schema_errors else "PASS", schema_errors, "JSON-LD parse được",
              category="SCHEMA_ERROR", detail="JSON-LD có lỗi cú pháp.", recommendation="Sửa cú pháp JSON-LD; kiểm tra ngữ nghĩa/schema chuyên sâu ở bước tiếp theo.")

        # --- New Technical SEO & GEO Rules (on canonical indexable pages) ---
        if is_canonical_self and not noindex:
            # 1. Broken & Redirect internal links originating from this page
            out_broken = []
            out_redirect = []
            raw_links = meta.get("links", [])
            anchor_map: dict[str, str] = {}
            for item in raw_links:
                if isinstance(item, dict) and item.get("url"):
                    anchor_map.setdefault(item["url"], str(item.get("anchor") or "")[:80])
            for target_url in meta.get("internal_links", []):
                t_page = by_url.get(target_url)
                if not t_page or t_page.fetch_status != "FETCHED":
                    continue
                t_code = int(t_page.metadata.get("status_code") or 0)
                if t_code >= 400:
                    out_broken.append({"url": target_url, "status": t_code, "anchor": anchor_map.get(target_url, "")})
                elif t_page.metadata.get("redirect_hops"):
                    out_redirect.append({
                        "url": target_url,
                        "final_url": t_page.metadata.get("final_url"),
                        "hops": len(t_page.metadata.get("redirect_hops", [])),
                        "anchor": anchor_map.get(target_url, ""),
                    })
            if out_broken:
                check(page, "links.broken_internal", "FAIL", out_broken[:20], "Không có liên kết nội bộ trỏ tới 4xx/5xx",
                      severity="HIGH", category="INTERNAL_LINKS",
                      detail=f"Trang chứa {len(out_broken)} liên kết nội bộ trỏ tới URL lỗi (4xx/5xx).",
                      recommendation="Cập nhật hoặc gỡ các liên kết hỏng ghi trong bằng chứng URL.")
            else:
                check(page, "links.broken_internal", "PASS", 0, "Không có liên kết nội bộ trỏ tới 4xx/5xx", category="INTERNAL_LINKS")
            if out_redirect:
                check(page, "links.redirect_internal", "NEEDS_REVIEW", out_redirect[:20], "Liên kết nội bộ trỏ thẳng URL đích 200",
                      severity="MEDIUM", category="INTERNAL_LINKS",
                      detail=f"Trang chứa {len(out_redirect)} liên kết nội bộ trỏ qua URL chuyển hướng (3xx).",
                      recommendation="Cập nhật href trực tiếp về URL đích cuối cùng để tránh nhảy redirect.")
            else:
                check(page, "links.redirect_internal", "PASS", 0, "Liên kết nội bộ trỏ thẳng URL đích 200", category="INTERNAL_LINKS")

            # 2. Click depth >= 4 on non-query indexable pages
            if "?" not in page.url and "homepage" not in page.sources and page.depth is not None:
                if page.depth >= 4:
                    check(page, "links.click_depth", "NEEDS_REVIEW", page.depth, "Độ sâu tối ưu ≤ 3 click từ trang chủ",
                          severity="LOW", category="INTERNAL_LINKS",
                          detail=f"Trang nằm ở độ sâu {page.depth} click từ trang chủ.",
                          recommendation="Bổ sung liên kết từ chuyên mục, hub hoặc bài trụ cột để giảm click depth.")
                else:
                    check(page, "links.click_depth", "PASS", page.depth, "Độ sâu tối ưu ≤ 3 click từ trang chủ", category="INTERNAL_LINKS")

            # 3. On-Page Technical: Meta Description, Title Length, Multiple H1, Thin Content, Image Alt
            meta_desc = str(meta.get("meta_description") or "").strip()
            if not meta_desc:
                check(page, "onpage.meta_description", "NEEDS_REVIEW", "", "Có Meta Description 120–155 ký tự",
                      severity="LOW", category="ONPAGE_TECH",
                      detail="Trang Indexable chưa có thẻ Meta Description.",
                      recommendation="Viết Meta Description súc tích 120–155 ký tự tóm tắt rõ nội dung trang.")
            else:
                check(page, "onpage.meta_description", "PASS", len(meta_desc), "Có Meta Description", category="ONPAGE_TECH")

            if title and (len(title) < 15 or len(title) > 70) and "homepage" not in page.sources:
                check(page, "onpage.title_length", "NEEDS_REVIEW", {"length": len(title), "title": title}, "Độ dài Title 15–70 ký tự",
                      severity="LOW", category="ONPAGE_TECH",
                      detail=f"Thẻ Title dài {len(title)} ký tự ({'quá ngắn' if len(title) < 15 else 'dễ bị cắt trên SERP'}).",
                      recommendation="Điều chỉnh Title trong khoảng 30–60 ký tự, ưu tiên từ khóa chính ở đầu.")

            h1_count = int(meta.get("h1_count") or 0)
            if h1_count > 1:
                check(page, "onpage.multiple_h1", "NEEDS_REVIEW", h1_count, "Đúng 1 thẻ H1",
                      severity="LOW", category="ONPAGE_TECH",
                      detail=f"Trang có {h1_count} thẻ H1 trong HTML.",
                      recommendation="Giữ duy nhất 1 thẻ H1 cho tiêu đề chính; đổi các H1 phụ thành H2 hoặc thẻ thường.")

            wc = int(meta.get("word_count") or 0)
            if 0 < wc < 150 and "homepage" not in page.sources and not meta.get("js_shell") and ("sitemap" in page.sources or "core" in page.sources):
                check(page, "onpage.thin_content", "NEEDS_REVIEW", wc, "Nội dung chính ≥ 150 từ",
                      severity="LOW", category="ONPAGE_TECH",
                      detail=f"Nội dung chính trên trang chỉ có {wc} từ (nghi vấn nội dung mỏng).",
                      recommendation="Bổ sung thông tin chuyên sâu cho người đọc hoặc gắn noindex nếu là trang tiện ích mỏng.")

            missing_alt = int(meta.get("images_missing_alt") or 0)
            if missing_alt > 0:
                check(page, "onpage.images_alt", "NEEDS_REVIEW", missing_alt, "0 ảnh thiếu thuộc tính alt",
                      severity="LOW", category="ONPAGE_TECH",
                      detail=f"Trang có {missing_alt} ảnh chưa có thuộc tính alt.",
                      recommendation="Bổ sung thuộc tính alt mô tả tự nhiên cho hình ảnh nội dung chính.")

            missing_dims = int(meta.get("images_missing_dimensions") or 0)
            if missing_dims > 0:
                check(page, "media.missing_dimensions", "NEEDS_REVIEW", missing_dims, "Ảnh có đủ width & height cố định",
                      severity="LOW", category="MEDIA_PERFORMANCE",
                      detail=f"Trang có {missing_dims} ảnh thiếu thuộc tính width/height cố định (nguy cơ nhảy bố cục CLS).",
                      recommendation="Bật tự động thêm kích thước ảnh trong plugin tối ưu hoặc bổ sung width/height vào template.")

            if meta.get("heading_hierarchy_skipped"):
                check(page, "onpage.heading_hierarchy", "NEEDS_REVIEW", True, "Thứ bậc H1 → H2 → H3 không nhảy cấp",
                      severity="LOW", category="ONPAGE_TECH",
                      detail="Thứ bậc thẻ tiêu đề bị nhảy cấp (vd: H1 → H4 bỏ qua H2/H3).",
                      recommendation="Sắp xếp lại thứ bậc tiêu đề tuần tự H1 → H2 → H3 và dùng CSS chỉnh cỡ chữ.")
            else:
                check(page, "onpage.heading_hierarchy", "PASS", False, "Thứ bậc H1 → H2 → H3 không nhảy cấp", category="ONPAGE_TECH")

            # 4. Server TTFB telemetry
            ttfb = meta.get("ttfb_ms")
            if isinstance(ttfb, (int, float)) and ttfb > 1800:
                check(page, "performance.slow_ttfb", "NEEDS_REVIEW", ttfb, "TTFB ≤ 1800 ms",
                      severity="MEDIUM", category="CWV_POOR",
                      detail=f"Thời gian phản hồi máy chủ (TTFB) đạt {int(ttfb)} ms (>1.800 ms).",
                      recommendation="Kiểm tra page cache, CDN và hiệu năng database của server.")
            elif isinstance(ttfb, (int, float)):
                check(page, "performance.slow_ttfb", "PASS", ttfb, "TTFB ≤ 1800 ms", category="CWV_POOR")

            # 5. GEO Snippet Restrictions
            restricted = sorted(d for d in directives if d in ("nosnippet", "noai", "noimageai") or d == "max-snippet:0")
            if restricted:
                check(page, "geo.snippet_restricted", "NEEDS_REVIEW", restricted, "Cho phép trích đoạn tìm kiếm & AI",
                      severity="MEDIUM", category="GEO_READINESS",
                      detail=f"Trang gắn chỉ thị hạn chế trích đoạn/AI: {', '.join(restricted)}.",
                      recommendation="Xác minh chủ đích bảo vệ nội dung; gỡ chỉ thị hạn chế nếu muốn xuất hiện tốt trên AI Overview & AI Search.")
            else:
                check(page, "geo.snippet_restricted", "PASS", [], "Cho phép trích đoạn tìm kiếm & AI", category="GEO_READINESS")

        # Only check duplicate title & meta description across canonical non-redirected pages!
        if title and is_canonical_self and not noindex:
            titles[title.casefold()].append(page)
        meta_desc_val = str(meta.get("meta_description") or "").strip()
        if meta_desc_val and len(meta_desc_val) >= 25 and is_canonical_self and not noindex:
            meta_descs[meta_desc_val.casefold()].append(page)

    duplicate_urls = {p.url: [x.url for x in group] for group in titles.values() if len(group) > 1 for p in group}
    dup_desc_urls = {p.url: [x.url for x in group] for group in meta_descs.values() if len(group) > 1 for p in group}
    for page in pages:
        if page.fetch_status == "FETCHED" and 200 <= int(page.metadata.get("status_code", 0)) < 300 and page.metadata.get("is_html", True):
            meta = page.metadata
            canonicals = meta.get("canonicals", []) or ([meta["canonical"]] if meta.get("canonical") else [])
            mismatch = bool(canonicals and canonicals[0] != meta.get("final_url", page.url))
            if meta.get("redirect_hops") or mismatch or page.expected_indexation == "exclude":
                check(page, "onpage.duplicate_title", "NOT_APPLICABLE", None, "Title phân biệt mục đích trang", category="ONPAGE_TECH")
            else:
                check(page, "onpage.duplicate_title", "NEEDS_REVIEW" if page.url in duplicate_urls else "PASS",
                      duplicate_urls.get(page.url, []), "Title phân biệt mục đích trang",
                      severity="LOW", category="ONPAGE_TECH",
                      detail="Title trùng với các URL indexable khác trong mẫu crawl.",
                      recommendation="Đối chiếu canonical và intent; viết Title riêng biệt cho từng trang có mục đích độc lập.")
                if page.url in dup_desc_urls:
                    check(page, "onpage.duplicate_meta_description", "NEEDS_REVIEW", dup_desc_urls[page.url][:10],
                          "Meta Description riêng cho từng trang", severity="LOW", category="ONPAGE_TECH",
                          detail=f"Meta Description trùng lặp với {len(dup_desc_urls[page.url]) - 1} trang indexable khác.",
                          recommendation="Viết đoạn Meta Description riêng biệt 120–155 ký tự cho từng trang.")

    issues.sort(key=lambda i: (SEVERITY[i.severity], i.rule_id, i.url))
    return issues, checks


def group_incidents(issues: list[TechAuditIssue], pages: list[AuditPage] | None = None) -> list[AuditIncident]:
    groups = defaultdict(list)
    by_url = {p.url: p for p in pages or []}
    for issue in issues:
        if issue.check_status == "FAIL":
            page = by_url.get(issue.url)
            template = page.metadata.get("template_id", "") if page else ""
            groups[(issue.rule_id, template)].append(issue)
    result = []
    for (rule, template), items in groups.items():
        meta = get_rule_meta(rule)
        sample_page = by_url.get(items[0].url)
        tpl_label = sample_page.metadata.get("template_label", "") if sample_page else ""
        result.append(AuditIncident(
            incident_id=sha256((rule + ":" + template).encode()).hexdigest()[:16],
            rule_id=rule,
            template_id=template,
            template_label=tpl_label or template or "Toàn site",
            pillar=meta["pillar"],
            title=meta["title"],
            owner=meta["owner"],
            severity=min(items, key=lambda i: SEVERITY[i.severity]).severity,
            affected_urls=sorted({i.url for i in items}),
            affected_count=len({i.url for i in items}),
            finding_ids=[i.finding_id for i in items],
            recommendation=items[0].recommendation or meta["fix_steps"],
            observed_clicks=sum(float(by_url[i.url].metadata.get("source_metrics", {}).get("gsc", {}).get("clicks", 0)) for i in items if i.url in by_url),
            observed_sessions=sum(float(by_url[i.url].metadata.get("source_metrics", {}).get("ga4", {}).get("sessions", 0)) for i in items if i.url in by_url),
            observed_conversions=sum(float(by_url[i.url].metadata.get("source_metrics", {}).get("ga4", {}).get("conversions", 0)) for i in items if i.url in by_url),
            detail="Cùng luật và mẫu trang; nguyên nhân chung là giả thuyết, cần đối chiếu cấu hình/deploy.",
        ))
    result.sort(key=lambda inc: (SEVERITY.get(inc.severity, 9), -inc.affected_count, inc.rule_id))
    return result


def compute_pillar_health(checks: list[AuditCheck], issues: list[TechAuditIssue]) -> list[dict]:
    """Compute 6 transparent Technical SEO & GEO pillars separating FAIL, NEEDS_REVIEW, and UNKNOWN."""
    buckets: dict[str, dict[str, int]] = {
        p["id"]: {"pass": 0, "fail": 0, "review": 0, "unknown": 0, "critical": 0, "high": 0}
        for p in PILLAR_META
    }
    for c in checks:
        pillar = get_rule_meta(c.rule_id)["pillar"]
        b = buckets.setdefault(pillar, {"pass": 0, "fail": 0, "review": 0, "unknown": 0, "critical": 0, "high": 0})
        if c.status == "PASS":
            b["pass"] += 1
        elif c.status == "FAIL":
            b["fail"] += 1
        elif c.status == "NEEDS_REVIEW":
            b["review"] += 1
        elif c.status in ("UNKNOWN", "ERROR"):
            b["unknown"] += 1
    for i in issues:
        pillar = get_rule_meta(i.rule_id or i.category)["pillar"]
        b = buckets.setdefault(pillar, {"pass": 0, "fail": 0, "review": 0, "unknown": 0, "critical": 0, "high": 0})
        if i.check_status == "FAIL":
            if i.severity == "CRITICAL":
                b["critical"] += 1
            elif i.severity == "HIGH":
                b["high"] += 1

    pillars = []
    for meta in PILLAR_META:
        b = buckets[meta["id"]]
        decided = b["pass"] + b["fail"]
        total_evaluated = decided + b["review"]
        score = round(100 * b["pass"] / decided) if decided else None
        if b["critical"] > 0:
            status = "BLOCKED"
            if score is not None:
                score = min(score, 49)
        elif b["fail"] > 0:
            status = "FAIL"
        elif b["review"] > 0:
            status = "NEEDS_REVIEW"
        elif decided > 0:
            status = "GOOD"
        else:
            status = "INSUFFICIENT_DATA"
        pillars.append({
            **meta,
            "score": score,
            "status": status,
            "pass_count": b["pass"],
            "fail_count": b["fail"],
            "review_count": b["review"],
            "unknown_count": b["unknown"],
            "critical_count": b["critical"],
            "high_count": b["high"],
            "evaluated_count": total_evaluated,
        })
    return pillars


def health_summary(checks: list[AuditCheck], issues: list[TechAuditIssue], *, partial: bool) -> tuple[int | None, str, dict[str, float]]:
    # Scores use independent rule/URL pairs, grouped by concern; review/unknown/error never count as passes.
    groups = defaultdict(list)
    for check in checks:
        if check.status in ("PASS", "FAIL"):
            groups[check.rule_id.split(".")[0]].append(check.status == "PASS")
    scores = {name: round(100 * sum(values) / len(values), 1) for name, values in groups.items()}
    if not scores:
        return None, "INSUFFICIENT_DATA", {}
    weights = {"http": 3, "robots": 3, "index": 3, "canonical": 2, "links": 2, "onpage": 1, "schema": 1, "redirect": 2, "performance": 1, "geo": 1}
    total = sum(weights.get(k, 1) for k in scores)
    score = round(sum(v * weights.get(k, 1) for k, v in scores.items()) / total)
    blocker = any(i.severity == "CRITICAL" and i.check_status == "FAIL" for i in issues)
    if blocker:
        return min(score, 49), "BLOCKED", scores
    return score, "PARTIAL" if partial else "MEASURED", scores
