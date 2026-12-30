"""Fast 1-Click Live Re-Verification Engine for Module 3 v2 Checklist Items."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urljoin, urlsplit

from src.audit.checklist_v2 import CHECKLIST_BY_CODE, get_checklist_entry
from src.audit.diagnostics import find_missing_schema_properties, schema_nodes
from src.audit.http import AuditHTTP, allowed_url, robots_allowed
from src.audit.rules import robot_directives
from src.audit.runner import metadata_from_response


def _check_single_url_for_code(code: str, url: str, meta: dict[str, Any], domain: str, robots_text: str) -> tuple[bool, str]:
    """Evaluate whether a live-fetched URL now PASSES the checklist code."""
    status = int(meta.get("status_code") or 0)
    hops = meta.get("redirect_hops") or []
    init_code = int(meta.get("initial_status_code") or status)
    directives = robot_directives(meta)
    canonicals = meta.get("canonicals") or ([meta["canonical"]] if meta.get("canonical") else [])
    final_url = meta.get("final_url") or url

    if code == "C01":
        ok = robots_allowed(robots_text, url, "Googlebot")
        return ok, "Googlebot được phép thu thập (ALLOWED)." if ok else "robots.txt vẫn đang chặn Googlebot."
    if code == "C02":
        ok = 0 < status < 500
        return ok, f"HTTP {status} (không còn lỗi máy chủ 5xx)." if ok else f"Vẫn trả lỗi HTTP {status}."
    if code == "C03":
        ok = 200 <= status < 300
        return ok, f"Trang trả HTTP {status} thành công." if ok else f"Vẫn trả HTTP {status}."
    if code == "D01":
        ok = 200 <= status < 300 and len(hops) <= 1
        if ok and hops:
            return True, f"Đã chuyển hướng {init_code} 1 bước về {final_url} (HTTP {status})."
        return ok, f"Trang hoạt động bình thường (HTTP {status})." if ok else f"Vẫn lỗi HTTP {status} ({len(hops)} bước chuyển hướng)."
    if code == "C04":
        ok = 200 <= status < 300 and not meta.get("challenge_detected")
        return ok, "Trả HTML bình thường, không còn màn hình chống bot." if ok else "Vẫn phát hiện màn hình WAF/Challenge hoặc lỗi truy cập."
    if code == "C05":
        ok = len(hops) <= 1 and meta.get("error") not in ("REDIRECT_LOOP", "TOO_MANY_REDIRECTS")
        return ok, f"Chuỗi chuyển hướng gọn ({len(hops)} bước)." if ok else f"Vẫn còn {len(hops)} bước chuyển hướng."
    if code == "C06":
        ok = not (hops and init_code in (302, 307))
        return ok, f"Đã dùng mã HTTP {init_code}." if ok else f"Vẫn dùng chuyển hướng tạm thời HTTP {init_code}."
    if code == "I01":
        ok = status == 200 and "noindex" not in directives
        return ok, "Đã gỡ noindex, trang cho phép lập chỉ mục." if ok else "Trang vẫn còn chỉ thị noindex."
    if code == "I02":
        ok = len(set(canonicals)) <= 1
        return ok, f"Chỉ còn {len(set(canonicals))} thẻ canonical duy nhất." if ok else f"Vẫn có {len(set(canonicals))} canonical mâu thuẫn."
    if code == "I03":
        ok = not meta.get("canonical_errors") and status == 200
        return ok, "Thẻ canonical hợp lệ và trang trả HTTP 200." if ok else "Canonical vẫn lỗi cú pháp hoặc trang lỗi."
    if code == "I04":
        ok = status == 200 and (not canonicals or canonicals[0] == final_url)
        return ok, "Trang đã tự trỏ canonical về chính mình (self-canonical)." if ok else f"Canonical vẫn trỏ sang {canonicals[0] if canonicals else 'khác'}."
    if code == "I05":
        ok = status == 200 and not hops and "noindex" not in directives
        return ok, "URL trả trực tiếp HTTP 200, không chuyển hướng, không noindex." if ok else f"Vẫn HTTP {status}, hops={len(hops)}."
    if code == "I10":
        ok = "noindex" in directives or status in (301, 404, 410) or bool(hops)
        return ok, "Trang lưu trữ đã được gắn noindex hoặc chuyển hướng gọn." if ok else "Trang lưu trữ vẫn đang indexable."
    if code == "I11":
        clean_base = final_url.split("?", 1)[0]
        ok = bool(canonicals and canonicals[0].split("?", 1)[0] == clean_base and "?" not in canonicals[0])
        return ok, "URL tham số đã canonical chuẩn về URL sạch." if ok else "Canonical chưa trỏ về URL sạch không tham số."
    if code == "O01":
        title = str(meta.get("title") or "").strip()
        return bool(title), f"Đã có Title ({len(title)} ký tự)." if title else "Vẫn thiếu thẻ <title>."
    if code == "O03":
        title = str(meta.get("title") or "").strip()
        ok = 15 <= len(title) <= 70
        return ok, f"Độ dài Title chuẩn ({len(title)} ký tự)." if ok else f"Title dài {len(title)} ký tự (chưa đạt 15–70)."
    if code == "O04":
        md = str(meta.get("meta_description") or "").strip()
        return bool(md), f"Đã có Meta Description ({len(md)} ký tự)." if md else "Vẫn thiếu Meta Description."
    if code == "O05":
        ok = not meta.get("h1_is_logo_only")
        return ok, "Logo không còn bọc trong thẻ <h1>." if ok else "Logo Header vẫn đang bọc trong thẻ <h1>."
    if code == "O06":
        cnt = int(meta.get("h1_count") or 0)
        ok = cnt == 1 and not meta.get("h1_is_logo_only") and not meta.get("h1_hidden")
        return ok, "Trang có đúng 1 thẻ <h1> hiển thị chuẩn." if ok else f"Hiện có {cnt} thẻ <h1> (hoặc H1 ẩn/logo)."
    if code == "O07":
        ok = not meta.get("heading_hierarchy_skipped")
        return ok, "Thứ bậc Heading H1 → H2 → H3 hợp lệ." if ok else "Thứ bậc Heading vẫn bị nhảy cấp."
    if code == "O08":
        wc = int(meta.get("word_count") or 0)
        ok = wc >= 150 or "noindex" in directives
        return ok, f"Nội dung đạt {wc} từ (hoặc đã noindex)." if ok else f"Nội dung vẫn mỏng ({wc} từ < 150)."
    if code == "O10":
        ok = not meta.get("outdated_years")
        return ok, "Không còn năm cũ lỗi thời trong Title/H1/URL." if ok else f"Vẫn chứa năm cũ: {meta.get('outdated_years')}."
    if code == "O11":
        ok = not meta.get("has_unicode_nfd")
        return ok, "Tiêu đề/H1 đã chuẩn hóa Unicode NFC." if ok else "Vẫn còn ký tự Unicode tổ hợp NFD."
    if code == "O12":
        ok = not meta.get("viewport_blocks_zoom")
        return ok, "Meta viewport đã cho phép zoom bình thường." if ok else "Viewport vẫn khóa zoom (user-scalable=0)."
    if code == "P01":
        ttfb = meta.get("ttfb_ms")
        ok = isinstance(ttfb, (int, float)) and ttfb <= 1800
        return ok, f"TTFB đạt {int(ttfb)} ms (≤ 1800 ms)." if ok else f"TTFB vẫn chậm ({ttfb} ms)."
    if code == "P07":
        ok = not meta.get("lcp_image_lazy_loaded")
        return ok, "Ảnh đầu trang (LCP) đã bỏ lazy-load." if ok else "Ảnh đầu trang vẫn đang gắn loading='lazy'."
    if code == "P08":
        ok = int(meta.get("images_missing_alt") or 0) == 0 and int(meta.get("images_missing_dimensions") or 0) == 0
        return ok, "Tất cả ảnh đã đủ Alt và width/height." if ok else f"Còn {meta.get('images_missing_alt', 0)} ảnh thiếu Alt, {meta.get('images_missing_dimensions', 0)} ảnh thiếu kích thước."
    if code == "P10":
        cnt = int(meta.get("blocking_head_js_count") or 0)
        ok = cnt <= 2
        return ok, f"Chỉ còn {cnt} script đồng bộ trong <head>." if ok else f"Vẫn còn {cnt} script đồng bộ chặn hiển thị."
    if code == "P11":
        ok = not meta.get("duplicate_tracking_scripts")
        return ok, "Không còn mã tracking (GTM/GA4/Pixel) tải trùng." if ok else "Vẫn phát hiện mã tracking bị khởi tạo trùng lặp."
    if code == "S01":
        ok = not meta.get("json_ld_errors")
        return ok, "100% JSON-LD hợp lệ cú pháp." if ok else f"Vẫn còn {len(meta.get('json_ld_errors', []))} lỗi cú pháp JSON-LD."
    if code == "S02":
        nodes = schema_nodes(meta)
        return bool(nodes), f"Đã khai báo {len(nodes)} node Schema JSON-LD." if nodes else "Vẫn chưa có JSON-LD Schema."
    if code == "S03":
        nodes = schema_nodes(meta)
        bad = any(
            "Organization" in ([n.get("@type")] if isinstance(n.get("@type"), str) else (n.get("@type") or []))
            and ("Person" in ([n.get("@type")] if isinstance(n.get("@type"), str) else (n.get("@type") or [])) or str(n.get("@id") or "").lower().endswith("#person"))
            for n in nodes
        )
        return not bad, "Thực thể Tổ chức đã khai báo đúng (không còn #person)." if not bad else "Vẫn khai báo nhầm Organization kèm #person."
    if code == "S05":
        nodes = schema_nodes(meta)
        bad = any(
            set([n.get("@type")] if isinstance(n.get("@type"), str) else (n.get("@type") or [])) & {"Article", "BlogPosting"}
            for n in nodes
        )
        return not bad, "Trang chủ không còn gắn nhầm Article/BlogPosting." if not bad else "Trang chủ vẫn còn Schema Article/BlogPosting."
    if code == "S06":
        missing = find_missing_schema_properties(meta)
        if not missing:
            return True, "Đầy đủ thuộc tính cốt lõi trên các node Schema chính."
        summary = ", ".join(f"{m['type']} thiếu {'/'.join(m['missing'])}" for m in missing[:3])
        return False, f"Vẫn thiếu thuộc tính Schema: {summary}."
    if code == "G03":
        ok = status == 200 and not meta.get("js_shell") and int(meta.get("word_count") or 0) >= 80
        return ok, f"HTML gốc có sẵn {meta.get('word_count', 0)} từ (SSR-ready)." if ok else "Vẫn là JS Shell hoặc thiếu nội dung trong HTML gốc."
    if code == "G04":
        restricted = [d for d in directives if d in ("nosnippet", "noai", "noimageai") or d == "max-snippet:0"]
        return not restricted, "Đã gỡ chỉ thị chặn trích đoạn / AI." if not restricted else f"Vẫn còn chỉ thị hạn chế: {', '.join(restricted)}."

    # Default fallback check: healthy 200 HTML
    ok = 200 <= status < 300
    return ok, f"HTTP {status} (đã kiểm tra live)." if ok else f"Vẫn trả HTTP {status}."


def reverify_checklist_item(
    *,
    domain: str,
    code: str,
    artifact: Any,
    store: Any,
    urls: list[str] | None = None,
    max_urls: int = 20,
    http_factory=AuditHTTP,
) -> dict[str, Any]:
    """Run live read-only re-verification for a specific checklist code and update AuditStore finding states."""
    entry = get_checklist_entry(code)
    if not entry:
        raise ValueError(f"Mã checklist không hợp lệ: {code}")
    code = entry["code"]
    target_rules = {entry["rule_id"], *entry.get("also_rules", [])}
    if code in ("C02", "C03"):
        target_rules.add("http.status")

    matching_issues = [i for i in artifact.issues if i.rule_id in target_rules]
    if code == "C02":
        matching_issues = [i for i in matching_issues if int(i.observed_value or 0) >= 500 or int(i.observed_value or 0) == 0]
    elif code == "C03":
        matching_issues = [i for i in matching_issues if 400 <= int(i.observed_value or 0) < 500]

    candidate_urls = [u for u in (urls or sorted({i.url for i in matching_issues})) if allowed_url(u, domain)][:max_urls]
    if not candidate_urls:
        candidate_urls = [domain]

    http = http_factory(domain, 0.1)
    try:
        parsed = urlsplit(domain)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        rob_resp = http.get(origin + "/robots.txt", max_bytes=256_000)
        robots_text = rob_resp.get("text", "") if rob_resp.get("status_code") == 200 else ""

        results: list[dict[str, Any]] = []

        # Special site-level foundation checks
        if code == "G01":
            ai_bots = ["OAI-SearchBot", "PerplexityBot", "Claude-SearchBot", "bingbot", "Applebot", "ChatGPT-User", "Perplexity-User"]
            blocked = [b for b in ai_bots if not robots_allowed(robots_text, origin + "/", b)]
            ok = len(blocked) == 0
            results.append({
                "url": origin + "/robots.txt",
                "passed": ok,
                "status_code": rob_resp.get("status_code"),
                "detail": "Tất cả AI Search & Live Fetch Bots đã được phép (ALLOWED)." if ok else f"robots.txt vẫn chặn: {', '.join(blocked)}.",
            })
        elif code == "C08":
            u_404 = urljoin(origin + "/", "__seo-reverify-404-check/")
            r = http.probe_resource(u_404, method="GET", allow_external=False, max_bytes=32_768)
            c = int(r.get("status_code") or 0)
            ok = c == 404
            results.append({
                "url": u_404, "passed": ok, "status_code": c,
                "detail": "Đường dẫn ảo đã trả đúng HTTP 404." if ok else f"Vẫn trả HTTP {c} (Soft-404).",
            })
        elif code == "C10":
            u_s = urljoin(origin + "/", "?s=seo_reverify_probe")
            r = http.probe_resource(u_s, method="GET", allow_external=False, max_bytes=65_536, measure_body=True)
            c = int(r.get("status_code") or 0)
            txt = (r.get("text_excerpt") or "").lower()
            xrob = str((r.get("headers") or {}).get("x-robots-tag") or "").lower()
            has_ni = "noindex" in xrob or ("noindex" in txt and "robots" in txt)
            ok = c == 200 and has_ni
            results.append({
                "url": u_s, "passed": ok, "status_code": c,
                "detail": "Tìm kiếm nội bộ hoạt động (HTTP 200) và đã gắn noindex." if ok else f"HTTP {c}, noindex={'có' if has_ni else 'chưa'}.",
            })
        elif code == "C11":
            u_f = urljoin(origin + "/", "feed/")
            r = http.probe_resource(u_f, method="HEAD", allow_external=False)
            c = int(r.get("status_code") or 0)
            xrob = str((r.get("headers") or {}).get("x-robots-tag") or "").lower()
            ok = c in (404, 410) or "noindex" in xrob
            results.append({
                "url": u_f, "passed": ok, "status_code": c,
                "detail": "RSS /feed/ đã gắn X-Robots-Tag: noindex (hoặc đã tắt)." if ok else f"HTTP {c} và vẫn thiếu X-Robots-Tag: noindex.",
            })
        elif code == "L01":
            # Re-verify Header/Footer/Sidebar links live: check whether previously broken links are removed from homepage OR now return direct HTTP 200
            tpl_targets: list[str] = []
            for iss in matching_issues:
                if isinstance(iss.observed_value, list):
                    for r in iss.observed_value:
                        if isinstance(r, dict) and r.get("target_url"):
                            tpl_targets.append(str(r["target_url"]))
            if not tpl_targets:
                for r in ((getattr(artifact, "links_forensics", {}) or {}).get("template_issue_rows") or []):
                    if isinstance(r, dict) and r.get("target_url"):
                        tpl_targets.append(str(r["target_url"]))
            tpl_targets = list(dict.fromkeys(tpl_targets))[:max_urls]
            home_resp = http.get(origin + "/", max_bytes=1_500_000)
            home_meta = metadata_from_response(home_resp, domain=domain)
            home_links = set(home_meta.get("internal_links") or []) | {
                str(x.get("url")) for x in (home_meta.get("external_links") or []) if isinstance(x, dict) and x.get("url")
            }
            for t_url in tpl_targets:
                if t_url not in home_links:
                    results.append({
                        "url": t_url,
                        "passed": True,
                        "status_code": 200,
                        "detail": "Đã gỡ hoặc sửa sang URL đích mới khỏi Header/Footer/Sidebar trên Trang chủ.",
                    })
                else:
                    pr = http.probe_resource(t_url, method="HEAD", allow_external=True, max_redirects=0)
                    sc = int(pr.get("status_code") or 0)
                    loc = str((pr.get("headers") or {}).get("location") or pr.get("final_url") or "")
                    ok = sc == 200
                    results.append({
                        "url": t_url,
                        "passed": ok,
                        "status_code": sc,
                        "detail": (
                            "Liên kết vẫn nằm trên Header/Footer nhưng đích đã trả trực tiếp HTTP 200."
                            if ok
                            else f"Vẫn nằm trên Header/Footer và đang trả HTTP {sc}" + (f" → {loc}" if loc and loc != t_url else ".")
                        ),
                    })
        elif code == "L09":
            ext_targets: list[str] = []
            for iss in matching_issues:
                if isinstance(iss.observed_value, list):
                    for r in iss.observed_value:
                        if isinstance(r, dict) and r.get("target_url"):
                            ext_targets.append(str(r["target_url"]))
            for t_url in list(dict.fromkeys(ext_targets))[:max_urls]:
                pr = http.probe_resource(t_url, method="HEAD", allow_external=True, max_bytes=32_768)
                sc = int(pr.get("status_code") or 0)
                ok = 200 <= sc < 300
                results.append({
                    "url": t_url,
                    "passed": ok,
                    "status_code": sc,
                    "detail": f"Link ngoại đã hoạt động lại (HTTP {sc})." if ok else f"Link ngoại vẫn lỗi HTTP {sc or 'Timeout/DNS'}.",
                })
        elif code == "W04":
            u_x = urljoin(origin + "/", "xmlrpc.php")
            r = http.probe_resource(u_x, method="GET", allow_external=False, max_bytes=4096, measure_body=True)
            c = int(r.get("status_code") or 0)
            ok = c in (403, 404)
            results.append({
                "url": u_x, "passed": ok, "status_code": c,
                "detail": f"/xmlrpc.php đã bị chặn an toàn (HTTP {c})." if ok else f"/xmlrpc.php vẫn phản hồi HTTP {c}.",
            })
        else:
            def _fetch(u: str) -> dict[str, Any]:
                resp = http.get(u, max_bytes=1_500_000)
                meta = metadata_from_response(resp, domain=domain)
                ok, detail = _check_single_url_for_code(code, u, meta, domain, robots_text)
                return {
                    "url": u,
                    "passed": ok,
                    "status_code": meta.get("status_code"),
                    "ttfb_ms": meta.get("ttfb_ms"),
                    "detail": detail,
                }

            with ThreadPoolExecutor(max_workers=min(4, max(1, len(candidate_urls)))) as pool:
                results = list(pool.map(_fetch, candidate_urls))

        passed_urls = {r["url"] for r in results if r["passed"]}
        failed_urls = {r["url"] for r in results if not r["passed"]}
        all_passed = bool(results) and len(failed_urls) == 0

        # Persist workflow state updates into SQLite AuditStore
        updated_findings = 0
        for iss in matching_issues:
            if not iss.finding_id:
                continue
            if all_passed or iss.url in passed_urls:
                store.set_finding(iss.finding_id, "VERIFIED_RESOLVED")
                updated_findings += 1
            elif iss.url in failed_urls:
                store.set_finding(iss.finding_id, "REOPENED")
                updated_findings += 1

        return {
            "code": code,
            "title": entry["title"],
            "checked_count": len(results),
            "passed_count": len(passed_urls),
            "failed_count": len(failed_urls),
            "all_passed": all_passed,
            "updated_findings": updated_findings,
            "results": results,
        }
    finally:
        http.close()
