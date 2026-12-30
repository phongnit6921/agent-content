"""Agency-grade Technical SEO & GEO deliverables: Executive Audit Report (.md), Ticket IT (.md), and 3 standard CSVs."""

from __future__ import annotations

import csv
import io
from typing import Any

from src.audit.catalog import get_rule_meta
from src.audit.rules import compute_pillar_health, robot_directives
from src.models.monitoring import TechAuditArtifact


def _safe_csv_cell(val: object) -> str:
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def export_all_pages_csv(artifact: TechAuditArtifact, pages=None) -> str:
    """Export 01_All_Pages_Technical_Audit.csv (38+ agency columns, UTF-8 BOM, formula-safe)."""
    rows = pages if pages is not None else artifact.pages
    issues_by_url: dict[str, list[str]] = {}
    for iss in artifact.issues:
        issues_by_url.setdefault(iss.url, []).append(iss.rule_id or iss.category)

    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow([
        "Url", "FinalUrl", "StatusCode", "RedirectCount", "FetchStatus", "InSitemap", "IsMoneyPage",
        "Sources", "Template", "Depth", "TtfbMs", "HtmlKB", "CfCache", "IsNoindex",
        "Canonical", "CanonicalMatches", "HtmlLang", "Viewport", "Title", "TitleLen",
        "MetaDesc", "MetaDescLen", "H1Count", "H1Text", "H2Count", "HeadingSkipped", "EmptyHeadings",
        "WordCount", "IncomingLinks", "IntLinks", "ExtLinks",
        "ImagesCount", "ImgMissingAlt", "ImgEmptyAlt", "ImgMissingDim",
        "CssCount", "JsCount", "BlockingHeadJs", "DomNodes", "SchemaTypes",
        "GoogleIndexStatus", "GscClicks", "GscImpressions", "Ga4Sessions", "Issues",
    ])
    for p in rows:
        m = p.metadata or {}
        headers = m.get("headers") or {}
        gsc = (m.get("source_metrics") or {}).get("gsc") or {}
        ga4 = (m.get("source_metrics") or {}).get("ga4") or {}
        final_u = m.get("final_url") or p.url
        canon = m.get("canonical") or (m.get("canonicals")[0] if m.get("canonicals") else "")
        canon_match = bool(canon and canon == final_u) if canon else ""
        title = str(m.get("title") or "")
        meta_desc = str(m.get("meta_description") or "")
        h1_texts = m.get("h1_texts") or ([m["h1"]] if m.get("h1") else [])
        html_kb = round(int(m.get("html_bytes") or 0) / 1024.0, 1) if m.get("html_bytes") else ""
        cf_cache = headers.get("cf-cache-status") or headers.get("x-litespeed-cache") or headers.get("x-cache") or ""
        schema_types: list[str] = []
        for block in m.get("json_ld") or []:
            if isinstance(block, dict):
                t = block.get("@type")
                if isinstance(t, str):
                    schema_types.append(t)
                elif isinstance(t, list):
                    schema_types.extend(str(x) for x in t)
                for g in block.get("@graph") or []:
                    if isinstance(g, dict) and g.get("@type"):
                        gt = g["@type"]
                        schema_types.extend([gt] if isinstance(gt, str) else [str(x) for x in gt])
        writer.writerow([
            _safe_csv_cell(p.url),
            _safe_csv_cell(final_u),
            m.get("status_code", ""),
            len(m.get("redirect_hops") or []),
            p.fetch_status,
            "sitemap" in p.sources,
            bool(m.get("is_money_page")),
            "; ".join(p.sources),
            _safe_csv_cell(m.get("template_label") or m.get("template_id") or ""),
            "" if p.depth is None else p.depth,
            "" if m.get("ttfb_ms") is None else m.get("ttfb_ms"),
            html_kb,
            _safe_csv_cell(cf_cache),
            "noindex" in robot_directives(m),
            _safe_csv_cell(canon),
            canon_match,
            _safe_csv_cell(m.get("html_lang") or ""),
            _safe_csv_cell(m.get("viewport_meta") or ""),
            _safe_csv_cell(title),
            len(title),
            _safe_csv_cell(meta_desc),
            len(meta_desc),
            m.get("h1_count", 0 if not h1_texts else len(h1_texts)),
            _safe_csv_cell(" | ".join(str(x) for x in h1_texts[:2])),
            m.get("h2_count", ""),
            bool(m.get("heading_hierarchy_skipped")),
            m.get("empty_headings_count", ""),
            m.get("word_count", ""),
            len(p.inbound_urls),
            len(m.get("internal_links") or []),
            m.get("external_links_count", len(m.get("external_links") or [])),
            m.get("images_total", ""),
            m.get("images_missing_alt", ""),
            m.get("images_empty_alt", ""),
            m.get("images_missing_dimensions", ""),
            m.get("css_count", ""),
            m.get("js_count", ""),
            m.get("blocking_head_js_count", ""),
            m.get("dom_nodes_count", ""),
            _safe_csv_cell("; ".join(sorted(set(schema_types)))),
            p.google_index_status,
            gsc.get("clicks", ""),
            gsc.get("impressions", ""),
            ga4.get("sessions", ""),
            _safe_csv_cell("; ".join(sorted(set(issues_by_url.get(p.url, []))))),
        ])
    return buf.getvalue()


def export_links_csv(artifact: TechAuditArtifact) -> str:
    """Export 02_Broken_And_Redirect_Links.csv (Internal + External broken & redirect links with Zone & Occurrences)."""
    rows = (artifact.links_forensics or {}).get("broken_and_redirect_rows") or []
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow([
        "LinkType", "Zone", "TargetUrl", "StatusCode", "RedirectCount", "FinalUrl",
        "OccurrencesCount", "Classification", "Error", "SampleSourcePages", "SampleAnchorTexts",
    ])
    for r in rows:
        writer.writerow([
            _safe_csv_cell(r.get("link_type", "")),
            _safe_csv_cell(r.get("zone", "")),
            _safe_csv_cell(r.get("target_url", "")),
            r.get("status_code", ""),
            r.get("redirect_count", 0),
            _safe_csv_cell(r.get("final_url", "")),
            r.get("occurrences_count", 0),
            _safe_csv_cell(r.get("classification", "")),
            _safe_csv_cell(r.get("error", "")),
            _safe_csv_cell(" | ".join(r.get("sample_source_pages") or [])),
            _safe_csv_cell(" | ".join(r.get("sample_anchors") or [])),
        ])
    return buf.getvalue()


def export_images_csv(artifact: TechAuditArtifact) -> str:
    """Export 03_Image_Issues.csv (Broken 404/403, heavy >=200KB, non-WebP, hotlink, missing alt/dimensions)."""
    rows = (artifact.media_audit or {}).get("image_issue_rows") or []
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow([
        "ImageUrl", "OriginType", "Ext", "StatusCode", "ContentType", "SizeKB",
        "IsWebP", "OccurrencesCount", "IssueFlags", "SampleSourcePages", "SampleAlts", "Error",
    ])
    for r in rows:
        writer.writerow([
            _safe_csv_cell(r.get("image_url", "")),
            _safe_csv_cell(r.get("origin_type", "")),
            _safe_csv_cell(r.get("ext", "")),
            "" if r.get("status_code") is None else r.get("status_code"),
            _safe_csv_cell(r.get("content_type", "")),
            "" if r.get("size_kb") is None else r.get("size_kb"),
            r.get("is_webp", ""),
            r.get("occurrences_count", 0),
            _safe_csv_cell("; ".join(r.get("issue_flags") or [])),
            _safe_csv_cell(" | ".join(r.get("sample_source_pages") or [])),
            _safe_csv_cell(" | ".join(r.get("sample_alts") or [])),
            _safe_csv_cell(r.get("error", "")),
        ])
    return buf.getvalue()


def _risk_badge(status: str, score: int | None) -> str:
    if status == "BLOCKED" or (score is not None and score < 50):
        return "🔴 P0 - Khẩn cấp"
    if status == "FAIL" or (score is not None and score < 75):
        return "🟠 P1 - Cao"
    if status == "NEEDS_REVIEW":
        return "🟡 P2 - Cần rà soát"
    if status == "GOOD":
        return "🟢 Tốt"
    return "⚪ Chưa đủ dữ liệu"


def generate_technical_audit_report(
    artifact: TechAuditArtifact,
    previous_artifacts: list[TechAuditArtifact] | None = None,
) -> str:
    """Generate a full Vietnamese Executive Technical SEO & GEO Audit Report (matching MPV/BTEC agency format)."""
    pillars = artifact.health_pillars or compute_pillar_health(artifact.checks, artifact.issues)
    prev_list = [a for a in (previous_artifacts or []) if a.run_id != artifact.run_id][-2:]  # up to 2 prior runs
    latest_prev = prev_list[-1] if prev_list else None

    media = artifact.media_audit or {}
    waterfall = artifact.asset_waterfall or {}
    sw_perf = waterfall.get("sitewide") or {}
    links = artifact.links_forensics or {}
    sec = artifact.security_hygiene or {}
    wp = artifact.wp_forensics or {}
    ent = artifact.entity_forensics or {}
    sm = artifact.sitemap_reconciliation or {}
    geo = artifact.geo or {}
    arch = artifact.architecture_summary or {}
    grouped = (artifact.diagnostics or {}).get("grouped_issues") or []

    lines: list[str] = []
    lines.append(f"# BÁO CÁO AUDIT TECHNICAL SEO & GEO TOÀN DIỆN — `{artifact.domain}`")
    lines.append("")
    lines.append(f"> **Dự án:** {artifact.project_slug} | **Run ID:** `{artifact.run_id[:12]}`  ")
    lines.append(f"> **Ngày quét live:** {artifact.audit_date} (Read-only enforced: 100% chỉ đọc & phân tích)  ")
    scope_bits = [
        f"**{artifact.fetched_url_count:,} / {artifact.known_url_count:,} URL** đã thu thập ({artifact.crawl_coverage_pct}%)",
        f"**{artifact.sitemap_url_count:,} URL** trong XML Sitemap",
    ]
    if links.get("total_internal_occurrences"):
        scope_bits.append(f"**{links['total_internal_occurrences']:,}** lượt liên kết nội bộ + **{links.get('total_external_occurrences', 0):,}** lượt ngoại bộ")
    if media.get("total_img_tags"):
        scope_bits.append(f"**{media['total_img_tags']:,}** thẻ `<img>` ({media.get('unique_images', 0):,} ảnh duy nhất; đo trực tiếp {media.get('sampled_count', 0)} ảnh)")
    if wp.get("wp_published_count"):
        scope_bits.append(f"**WordPress REST API:** {wp['wp_published_count']:,} URL Published")
    lines.append("> **Phạm vi dữ liệu thực đo:** " + " · ".join(scope_bits) + ".")
    lines.append("")

    # Section 1: Executive Scorecard (with Multi-run Progression if previous runs exist)
    lines.append("## 1. TỔNG QUAN SỨC KHỎE TECHNICAL SEO & GEO (EXECUTIVE SCORECARD)")
    lines.append("")
    if prev_list:
        date_headers = " | ".join(f"{a.audit_date}" for a in prev_list)
        lines.append(f"| Hạng mục Audit | {date_headers} | **{artifact.audit_date}** | Biến động | Mức rủi ro | Số lỗi (Fail / Review) |")
        lines.append("|---|" + "---:|" * len(prev_list) + "---:|:---:|:---:|---:|")
        prev_maps = [
            {p["id"]: p.get("score") for p in (a.health_pillars or compute_pillar_health(a.checks, a.issues))}
            for a in prev_list
        ]
        for p in pillars:
            prev_cells = " | ".join(
                f"{pm.get(p['id']) if pm.get(p['id']) is not None else '—'}" for pm in prev_maps
            )
            cur = p.get("score")
            last_s = prev_maps[-1].get(p["id"])
            if cur is not None and last_s is not None:
                diff = cur - last_s
                delta = f"🟢 +{diff}" if diff > 0 else f"🔴 {diff}" if diff < 0 else "⚪ 0"
            else:
                delta = "—"
            lines.append(
                f"| **{p['name']}** | {prev_cells} | **{cur if cur is not None else '—'}** | {delta} | {_risk_badge(p['status'], cur)} | {p.get('fail_count', 0)} FAIL / {p.get('review_count', 0)} Review |"
            )
        prev_totals = " | ".join(f"{a.health_score if a.health_score is not None else '—'}" for a in prev_list)
        if artifact.health_score is not None and latest_prev and latest_prev.health_score is not None:
            td = artifact.health_score - latest_prev.health_score
            td_str = f"🟢 +{td}" if td > 0 else f"🔴 {td}" if td < 0 else "⚪ 0"
        else:
            td_str = "—"
        lines.append(
            f"| **TỔNG ĐIỂM SỨC KHỎE** | {prev_totals} | **{artifact.health_score if artifact.health_score is not None else '—'} / 100** | {td_str} | {_risk_badge(artifact.health_status, artifact.health_score)} | Critical: {artifact.severity_counts.get('CRITICAL', 0)} · High: {artifact.severity_counts.get('HIGH', 0)} |"
        )
    else:
        lines.append("| Hạng mục Audit | Điểm | Trạng thái | Mức rủi ro | Số lỗi (Fail / Review) |")
        lines.append("|---|---:|:---:|:---:|---:|")
        for p in pillars:
            cur = p.get("score")
            lines.append(
                f"| **{p['name']}** | **{cur if cur is not None else '—'} / 100** | {p['status']} | {_risk_badge(p['status'], cur)} | {p.get('fail_count', 0)} FAIL / {p.get('review_count', 0)} Review |"
            )
        lines.append(
            f"| **TỔNG ĐIỂM SỨC KHỎE** | **{artifact.health_score if artifact.health_score is not None else '—'} / 100** | {artifact.health_status} | {_risk_badge(artifact.health_status, artifact.health_score)} | Critical: {artifact.severity_counts.get('CRITICAL', 0)} · High: {artifact.severity_counts.get('HIGH', 0)} |"
        )
    lines.append("")

    # Section 2: Progress vs Previous Run (if available)
    ci = artifact.change_impact or {}
    if latest_prev or ci.get("compared_to_run_id"):
        lines.append(f"## 2. ĐỐI CHIẾU TIẾN ĐỘ SO VỚI ĐỢT TRƯỚC ({latest_prev.audit_date if latest_prev else ci.get('compared_to_run_id', '')})")
        lines.append("")
        lines.append(f"- ✅ **Lỗi đã xử lý sạch (Resolved):** **{len(ci.get('resolved_issues') or [])}**")
        lines.append(f"- 🔴 **Lỗi mới phát sinh (New / Regressions):** **{len(ci.get('new_issues') or [])}**")
        lines.append(f"- 🟡 **Lỗi vẫn còn tồn đọng (Persistent):** **{len(ci.get('persistent_issues') or [])}**")
        if ci.get("new_issues"):
            lines.append("- **Mẫu lỗi mới phát sinh cần chặn ngay:**")
            for item in (ci.get("new_issues") or [])[:10]:
                meta = get_rule_meta(item.get("rule_id", ""))
                lines.append(f"  - `[{item.get('severity')}]` **{meta['title']}** — `{item.get('url')}`")
        lines.append("")

    # Section 3: Top P0 / High Priority Issues
    lines.append("## 3. TOP SỰ CỐ ƯU TIÊN CAO NHẤT (P0 / P1)")
    lines.append("")
    p0_p1 = [g for g in grouped if g.get("severity") in ("CRITICAL", "HIGH")][:10]
    if p0_p1:
        for idx, g in enumerate(p0_p1, 1):
            badge = "🔴 P0" if g["severity"] == "CRITICAL" else "🟠 P1"
            lines.append(f"### {badge}-{idx}. {g['title']} ({g['affected_count']} URL · Phụ trách: {g['owner']})")
            lines.append(f"- **Tác động:** {g.get('impact') or g.get('sample_detail')}")
            lines.append(f"- **Chi tiết thực đo:** {g.get('sample_detail')}")
            lines.append(f"- **Hướng xử lý:** {g.get('recommendation')}")
            if g.get("sample_urls"):
                lines.append(f"- **URL mẫu:** " + ", ".join(f"`{u}`" for u in g["sample_urls"][:5]))
            lines.append("")
    else:
        lines.append("Không ghi nhận sự cố mức CRITICAL/HIGH nào trong phạm vi dữ liệu đã thu thập.")
        lines.append("")

    # Section 4: Deep Domain Sections
    lines.append("## 4. CHI TIẾT CÁC HẠNG MỤC TECHNICAL SEO & GEO")
    lines.append("")

    # 4.1 Sitemap & GSC 404
    lines.append("### 4.1. Crawlability, XML Sitemap & Chảy máu Traffic GSC 404")
    lines.append(f"- URL trong XML Sitemap: **{sm.get('in_sitemap_total', artifact.sitemap_url_count):,}** (Indexable sạch: **{sm.get('in_sitemap_indexable', 0):,}**, Redirect: **{sm.get('in_sitemap_redirect', 0)}**, Non-200: **{sm.get('in_sitemap_non_200', 0)}**, Noindex: **{sm.get('in_sitemap_noindex', 0)}**, Non-canonical: **{sm.get('in_sitemap_non_canonical', 0)}**).")
    lines.append(f"- Trùng lặp `<loc>` chéo giữa các sitemap con: **{sm.get('duplicate_locs_count', 0)}** lượt.")
    lines.append(f"- Trang Indexable (200 OK) vắng mặt khỏi Sitemap: **{sm.get('indexable_missing_from_sitemap', 0):,}**.")
    if sm.get("gsc_bad_sitemaps"):
        lines.append(f"- Sitemap lỗi/cảnh báo tồn đọng trên GSC: **{len(sm['gsc_bad_sitemaps'])}** (`{', '.join(str(x.get('path')) for x in sm['gsc_bad_sitemaps'][:5])}`).")
    bleed = sm.get("gsc_404_bleed") or {}
    if bleed.get("url_count"):
        lines.append(f"- 🚨 **Chảy máu Traffic GSC 404:** **{bleed['url_count']} URL** vẫn có **{int(bleed.get('total_impressions', 0)):,} impressions / {int(bleed.get('total_clicks', 0)):,} clicks** nhưng đang trả lỗi 404/5xx.")
        for pat in (bleed.get("patterns") or [])[:5]:
            lines.append(f"  - Mẫu `{pat['pattern']}`: **{pat['count']} URL** ({int(pat['impressions']):,} imp, {int(pat['clicks']):,} clicks)")
    lines.append("")

    # 4.2 Internal & External Links
    lines.append("### 4.2. Liên kết Nội bộ (Template vs Thân bài) & Liên kết Ngoại bộ")
    lines.append(f"- Tổng lượt liên kết nội bộ: **{links.get('total_internal_occurrences', 0):,}** (Redirect 3xx: **{links.get('internal_redirect_occurrences', 0):,}** lượt · Broken 4xx/5xx: **{links.get('internal_broken_occurrences', 0):,}** lượt).")
    lines.append(f"- Tổng lượt liên kết ngoại bộ: **{links.get('total_external_occurrences', 0):,}** (Đã kiểm tra {links.get('external_checked_count', 0)} URL ưu tiên → **Chết thật: {links.get('external_broken_real_count', 0)}**, Bot-block social/WAF: {links.get('external_bot_block_count', 0)}, Redirect: {links.get('external_redirect_count', 0)}).")
    lines.append(f"- Vệ sinh liên kết: Internal UTM (**{links.get('internal_utm_total', 0)}**), Internal `nofollow` (**{links.get('internal_nofollow_total', 0)}**), Link nội bộ `http://`/`www` (**{links.get('internal_http_total', 0)}**), `/cdn-cgi/l/email-protection` (**{links.get('cf_email_protection_occurrences', 0):,}**), `target=\"_blank\"` thiếu `rel=\"noopener\"` (**{links.get('ext_missing_noopener_occurrences', 0):,}**), Anchor rỗng (**{links.get('empty_anchor_occurrences', 0):,}**), Anchor chung chung (**{links.get('generic_anchor_occurrences', 0):,}**).")
    if links.get("template_issue_rows"):
        lines.append("")
        lines.append("| Loại | URL lỗi/Redirect trên Header/Footer/Sidebar | HTTP | Số lượt | Đích cuối |")
        lines.append("|---|---|---:|---:|---|")
        for r in (links.get("template_issue_rows") or [])[:10]:
            lines.append(f"| {r['link_type']} | `{r['target_url']}` | {r['status_code']} ({r['classification']}) | **{r['occurrences_count']:,}** | `{r['final_url']}` |")
    lines.append("")

    # 4.3 On-Page & Money Pages
    op_deep = ent.get("onpage_deep_counts") or {}
    lines.append("### 4.3. On-Page Technical, Cấu trúc Heading & Money Pages")
    lines.append(f"- Money Pages phát hiện: **{ent.get('money_pages_count', 0)}** trang (có lỗi kỹ thuật: **{ent.get('money_pages_with_issues', 0)}**).")
    lines.append(f"- Lỗi Theme/On-Page sâu: Logo bọc `<h1>` (**{op_deep.get('logo_h1_pages', 0)}** trang), H1 ẩn (**{op_deep.get('hidden_h1_pages', 0)}**), Heading rỗng (**{op_deep.get('empty_heading_pages', 0)}**), Nhảy bậc Heading (**{op_deep.get('heading_skip_pages', 0)}**), Viewport khóa zoom `user-scalable=0` (**{op_deep.get('viewport_blocked_pages', 0)}**), Thiếu `og:image` (**{op_deep.get('missing_og_image_pages', 0)}**), Chứa năm cũ 2018–2025 (**{op_deep.get('outdated_year_pages', 0)}**), Unicode NFD (**{op_deep.get('unicode_nfd_pages', 0)}**), Phân trang `/page/N/` indexable (**{op_deep.get('paged_indexable_pages', 0)}**).")
    lines.append("")

    # 4.4 Images & Media
    lines.append("### 4.4. Hình ảnh & Thư viện Media")
    lines.append(f"- Tổng thẻ `<img>`: **{media.get('total_img_tags', 0):,}** (**{media.get('unique_images', 0):,}** URL duy nhất). Tỷ lệ WebP/AVIF đo thực tế qua header `Accept: image/webp`: **{media.get('real_webp_pct') if media.get('real_webp_pct') is not None else '—'}%**.")
    lines.append(f"- Dung lượng trung bình mẫu đo ({media.get('sampled_count', 0)} ảnh): **{media.get('avg_size_kb') if media.get('avg_size_kb') is not None else '—'} KB** | ≥ 200 KB: **{media.get('over_200kb_count', 0)}** | ≥ 500 KB: **{media.get('over_500kb_count', 0)}** | ≥ 1 MB: **{media.get('over_1mb_count', 0)}**.")
    lines.append(f"- Ảnh lỗi 404/403/Timeout: **{media.get('broken_count', 0)}** (Hotlink ngoài chết: **{media.get('hotlink_broken_count', 0)}** / Tổng ảnh hotlink: **{media.get('hotlink_unique_count', 0)}**).")
    lines.append(f"- Ảnh đầu bài (LCP) bị lazy-load: **{media.get('lcp_lazy_pages_count', 0)}** trang | Thiếu `alt`: **{media.get('missing_alt_occurrences', 0):,}** | `alt=\"\"` rỗng: **{media.get('empty_alt_occurrences', 0):,}** | Alt tên file rác: **{media.get('garbage_alt_occurrences', 0):,}** | Thiếu `width`/`height`: **{media.get('missing_dimensions_occurrences', 0):,}**.")
    lines.append("")

    # 4.5 Asset Waterfall, Speed & WP Infrastructure
    lines.append("### 4.5. Tốc độ tải trang (Live Asset Waterfall), Server TTFB & Hạ tầng CMS")
    lines.append(f"- TTFB toàn site: P50 = **{sw_perf.get('ttfb_p50_ms', '—')} ms** · P90 = **{sw_perf.get('ttfb_p90_ms', '—')} ms** · Max = **{sw_perf.get('ttfb_max_ms', '—')} ms** | Trang > 800 ms: **{sw_perf.get('ttfb_over_800ms_count', 0)}** | Trang > 1.800 ms: **{sw_perf.get('ttfb_over_1800ms_count', 0)}**.")
    lines.append(f"- Cloudflare/Edge Cache: **`CF-Cache-Status: DYNAMIC` = {sw_perf.get('cf_dynamic_pct') if sw_perf.get('cf_dynamic_pct') is not None else 'N/A'}%** | DOM nodes TB: **{sw_perf.get('avg_dom_nodes', '—')}** (vượt 1.500 DOM: **{sw_perf.get('dom_over_1500_count', 0)}** trang) | Blocking JS TB: **{sw_perf.get('avg_blocking_js', '—')}** file/trang.")
    if waterfall.get("templates"):
        lines.append("")
        lines.append("| Mẫu trang | TTFB | Req | Tổng tải | Ảnh (WebP/Tổng) | Blocking JS | DOM | Cache |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|:---:|")
        for t in waterfall["templates"]:
            lines.append(
                f"| {t['template_label']} (`{t['url']}`) | {t.get('ttfb_ms') or '—'} ms | {t['total_requests']} | **{t['total_mb']} MB** | {t['webp_count']}/{t['images_count']} ({t['images_mb']} MB) | {t['blocking_js_count']}/{t['js_count']} | {t['dom_nodes']:,} | {t['cf_cache_status']} |"
            )
    if wp.get("status") == "AVAILABLE" or wp.get("wp_published_count"):
        lines.append("")
        lines.append(f"- **WordPress Backend Forensics:** Published REST = **{wp.get('wp_published_count', 0):,}** (Rớt khỏi Sitemap: **{wp.get('published_missing_from_sitemap_count', 0)}**) · Plugins Active/Inactive = **{wp.get('active_plugins_count', 0)}/{wp.get('inactive_plugins_count', 0)}** · Redis tắt: **{'Có' if wp.get('redis_inactive') else 'Không'}**.")
        ds = (wp.get("site_health") or {}).get("directory_sizes") or {}
        if ds:
            lines.append(f"  - Dung lượng ổ cứng/DB: DB = `{(ds.get('database_size') or {}).get('size', 'N/A')}`, Uploads = `{(ds.get('uploads_size') or {}).get('size', 'N/A')}`, WP Root = `{(ds.get('wordpress_size') or {}).get('size', 'N/A')}`.")
    lines.append("")

    # 4.6 Schema, Entity & GEO
    lines.append("### 4.6. Schema Markup, Thực thể (Entity) & GEO (AI Search)")
    ext_geo = geo.get("extractability") or {}
    lines.append(f"- SSR Extractability: **{ext_geo.get('ssr_ready_pct', '—')}%** trang đọc được trực tiếp từ HTML gốc (`js_shell`: **{ext_geo.get('js_shell_count', 0)}**).")
    lines.append(f"- Lỗi Thực thể/Schema sâu: Khai báo sai `#person`/user admin (**{ent.get('misclassified_person_org_count', 0)}** trang), Trùng block Schema (**{ent.get('duplicate_schema_count', 0)}** trang), `sameAs` coverage (**{ent.get('same_as_coverage_pct', 0)}%**), Xung đột Hotline NAP (**{'Có' if ent.get('nap_conflict') else 'Không'}**), Tác giả chung/mã NV (**{ent.get('generic_author_pct') if ent.get('generic_author_pct') is not None else '—'}%**).")
    llms_q = ent.get("llms_txt_quality") or {}
    lines.append(f"- `/llms.txt`: **{llms_q.get('status', 'NOT_CHECKED')}**" + (" ⚠️ **Phát hiện ô nhiễm mã JS thô!**" if llms_q.get("js_polluted") else ""))
    lines.append("")

    # 4.7 Security & Crawl Hygiene
    sh = sec.get("security_headers") or {}
    lines.append("### 4.7. Bảo mật, DNS & Crawl Hygiene")
    lines.append(f"- DNS `www`: **{'OK' if (sec.get('www_dns') or {}).get('resolved') else 'NXDOMAIN / Chưa trỏ' if (sec.get('www_dns') or {}).get('checked') else 'Chưa kiểm tra'}** | Trang 404: **HTTP {(sec.get('probe_404') or {}).get('status_code', '—')}** ({(sec.get('probe_404') or {}).get('size_bytes', '—')} B) | Tìm kiếm `/?s=`: **HTTP {(sec.get('probe_search') or {}).get('status_code', '—')}** | `/feed/`: **HTTP {(sec.get('probe_feed') or {}).get('status_code', '—')}** | `xmlrpc.php`: **{'ĐANG MỞ (Cần chặn)' if (sec.get('probe_xmlrpc') or {}).get('exposed') else 'Đã đóng / N/A'}**.")
    lines.append(f"- Security Headers: HSTS `{'Có' if sh.get('strict_transport_security') else 'Thiếu'}` · X-Content-Type-Options `{'Có' if sh.get('x_content_type_options') else 'Thiếu'}` · Permissions-Policy `{'⚠️ Sai cú pháp W3C' if sh.get('permissions_policy_syntax_error') else 'OK' if sh.get('permissions_policy') else 'Thiếu'}`.")
    lines.append("")

    # Section 5: 4-Sprint Action Plan by Role
    lines.append("## 5. LỘ TRÌNH HÀNH ĐỘNG THEO VAI TRÒ (ACTION PLAN)")
    lines.append("")
    lines.append("| Ưu tiên | Đầu việc cần xử lý | Số URL / Tác động | Phụ trách |")
    lines.append("|:---:|---|---:|---|")
    for g in grouped[:15]:
        prio = "🔥 P0" if g["severity"] == "CRITICAL" else "🟠 P1" if g["severity"] == "HIGH" else "🟡 P2" if g["severity"] == "MEDIUM" else "⚪ P3"
        lines.append(f"| **{prio}** | **{g['title']}** — {g.get('recommendation', '')[:140]} | {g['affected_count']} | {g['owner']} |")
    lines.append("")
    lines.append("---")
    lines.append("*Đính kèm bộ 3 CSV thực chiến từ cùng lượt audit: `01_All_Pages_Technical_Audit.csv`, `02_Broken_And_Redirect_Links.csv`, `03_Image_Issues.csv` và `Ticket_IT_Server_BaoMat_Cache.md`.*")
    return "\n".join(lines)


def generate_it_ticket_markdown(artifact: TechAuditArtifact) -> str:
    """Generate a focused IT / SysAdmin / DevOps Ticket (.md) for Server, Cache, Security, DNS & WP Infrastructure."""
    sec = artifact.security_hygiene or {}
    wp = artifact.wp_forensics or {}
    sw_perf = (artifact.asset_waterfall or {}).get("sitewide") or {}
    media = artifact.media_audit or {}
    sh = sec.get("security_headers") or {}

    lines = [
        f"# TICKET IT / SYSADMIN: HẠ TẦNG SERVER, BẢO MẬT & CACHE — `{artifact.domain}`",
        "",
        f"- **Ngày tạo:** {artifact.audit_date} | **Run ID:** `{artifact.run_id[:12]}`",
        f"- **Độ ưu tiên:** {'🔴 P0 KHẨN CẤP' if artifact.severity_counts.get('CRITICAL', 0) > 0 else '🟠 P1 CAO'}",
        "",
        "## 1. Hiệu năng Server, Page Cache & CDN",
        f"- **TTFB thực đo:** P50 = `{sw_perf.get('ttfb_p50_ms', 'N/A')} ms` · P90 = `{sw_perf.get('ttfb_p90_ms', 'N/A')} ms` · Max = `{sw_perf.get('ttfb_max_ms', 'N/A')} ms` (có **{sw_perf.get('ttfb_over_1800ms_count', 0)}** trang > 1.800 ms).",
        f"- **Edge Cache (`CF-Cache-Status`):** DYNAMIC = `{sw_perf.get('cf_dynamic_pct', 'N/A')}%` (`{sw_perf.get('cf_cache_counts', {})}`).",
        f"- **WordPress Page Cache / Redis:** Site Health Page Cache = `{((wp.get('site_health') or {}).get('page_cache') or {}).get('status', 'N/A')}` · Redis Inactive = `{wp.get('redis_inactive', False)}`.",
        f"- **WebP Delivery thực tế:** `{media.get('real_webp_pct', 'N/A')}%` (Ảnh ≥ 200 KB: **{media.get('over_200kb_count', 0)}**, ≥ 1 MB: **{media.get('over_1mb_count', 0)}**).",
        "- **Yêu cầu xử lý:**",
        "  1. Bật Page Cache (WP Rocket / LiteSpeed / FastCGI Cache) + PHP OPcache + Redis Object Cache.",
        "  2. Cấu hình Cloudflare APO / Cache Rules cho khách vãng lai (loại trừ `/wp-admin/*`, `*sitemap*.xml`, cookie đăng nhập).",
        "  3. Nâng `Cache-Control` tài nguyên tĩnh (CSS/JS/ảnh) lên `public, max-age=31536000, immutable` và bật phân phối WebP/AVIF.",
        "",
        "## 2. Bảo mật, DNS & HTTP Headers",
        f"- **`xmlrpc.php`:** {'🔴 ĐANG MỞ — Yêu cầu chặn 403/404 tại WAF/Nginx!' if (sec.get('probe_xmlrpc') or {}).get('exposed') else '✅ Đã chặn / không mở.'}",
        f"- **REST Users Public (`/wp-json/wp/v2/users`):** {'⚠️ Đang lộ công khai — Yêu cầu chặn khách chưa đăng nhập.' if (wp.get('users') or {}).get('public_unauth_exposed') else '✅ OK / Chưa phát hiện lộ.'}",
        f"- **DNS `www`:** {'⚠️ NXDOMAIN — Yêu cầu thêm bản ghi A/CNAME + Redirect 301 1-hop về domain chính.' if (sec.get('www_dns') or {}).get('checked') and not (sec.get('www_dns') or {}).get('resolved') else '✅ OK / Chưa kiểm tra.'}",
        f"- **`Permissions-Policy`:** {'⚠️ Sai cú pháp W3C (`' + str(sh.get('permissions_policy')) + '`) → Sửa thành `camera=(self), microphone=(self)`.' if sh.get('permissions_policy_syntax_error') else str(sh.get('permissions_policy') or 'Chưa cấu hình')}",
        f"- **Header lỗi thời nên gỡ:** `{', '.join(sh.get('deprecated_headers') or []) or 'Không có'}`.",
        f"- **Internal Search `/?s=`:** HTTP `{(sec.get('probe_search') or {}).get('status_code', 'N/A')}` (Noindex: `{(sec.get('probe_search') or {}).get('has_noindex', 'N/A')}`).",
        f"- **RSS `/feed/`:** HTTP `{(sec.get('probe_feed') or {}).get('status_code', 'N/A')}` (X-Robots-Tag: `{(sec.get('probe_feed') or {}).get('x_robots_tag') or 'Thiếu noindex'}`).",
        "",
        "## 3. Hạ tầng WordPress, Ổ cứng & Plugin",
    ]
    ds = (wp.get("site_health") or {}).get("directory_sizes") or {}
    if ds:
        lines.append(f"- **Dung lượng hệ thống:** Database = `{(ds.get('database_size') or {}).get('size', 'N/A')}` · Uploads = `{(ds.get('uploads_size') or {}).get('size', 'N/A')}` · WP Root = `{(ds.get('wordpress_size') or {}).get('size', 'N/A')}`.")
    else:
        lines.append("- *Chưa đọc được Directory Sizes từ WP Site Health (cần tài khoản WP Admin hoặc kiểm tra qua SSH).*")
    if wp.get("redirect_plugins_found"):
        lines.append(f"- **Plugin Redirect đang bật:** `{', '.join(wp['redirect_plugins_found'])}`")
    if wp.get("risky_active_plugins"):
        lines.append("- **Plugin rủi ro / tạm cần tắt/gỡ:**")
        for r in wp["risky_active_plugins"]:
            lines.append(f"  - {r}")
    if wp.get("inactive_plugins_count"):
        lines.append(f"- **Plugin Inactive chưa xóa khỏi ổ cứng:** `{wp['inactive_plugins_count']}` plugin.")
    lines.append("")
    return "\n".join(lines)
