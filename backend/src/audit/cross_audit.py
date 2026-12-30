"""Cross-Source Technical SEO & GEO Audit Engine (GSC × GA4 × WordPress × Sitemap × Crawl × GEO)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlsplit

from src.audit.catalog import classify_url_query
from src.audit.http import allowed_url, url_key
from src.audit.rules import finding_id, robot_directives
from src.models.audit import AuditCheck, AuditPage
from src.models.monitoring import TechAuditIssue

_AI_REFERRAL_PATTERNS: tuple[tuple[str, str], ...] = (
    ("chatgpt", "ChatGPT"),
    ("openai", "ChatGPT / OpenAI"),
    ("perplexity", "Perplexity"),
    ("gemini.google", "Google Gemini"),
    ("claude.ai", "Claude"),
    ("copilot.microsoft", "Microsoft Copilot"),
    ("you.com", "You.com"),
    ("poe.com", "Poe"),
    ("deepseek", "DeepSeek"),
    ("grok", "Grok"),
)


def classify_ai_source(source_name: str) -> str | None:
    low = (source_name or "").strip().lower()
    if not low:
        return None
    for needle, label in _AI_REFERRAL_PATTERNS:
        if needle in low:
            return label
    return None


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(str(raw)[:10])
        except ValueError:
            return None


def _expected_ctr_floor(avg_position: float) -> float:
    if avg_position <= 1.5:
        return 0.12
    if avg_position <= 3.5:
        return 0.05
    if avg_position <= 6.5:
        return 0.025
    return 0.012


def run_cross_audit(
    pages: list[AuditPage],
    run,
    *,
    geo: dict[str, Any] | None = None,
    sitemap_reconciliation: dict[str, Any] | None = None,
    wp_forensics: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[TechAuditIssue], list[AuditCheck]]:
    """Run all cross-source GSC × GA4 × WP × Sitemap × Crawl × GEO rules (D02–D07, I11, G01–G03/G06/G08, W07)."""
    issues: list[TechAuditIssue] = []
    checks: list[AuditCheck] = []
    by_url = {p.url: p for p in pages}
    home_url = next((p.url for p in pages if "homepage" in p.sources), run.domain)
    source_metrics = run.source_metrics if isinstance(run.source_metrics, dict) else {}
    audit_day = _parse_iso_date(getattr(run, "audit_date", None)) or datetime.now(timezone.utc).date()

    gsc_extra = source_metrics.get("__gsc_cross__", {}) if isinstance(source_metrics, dict) else {}
    ga4_extra = source_metrics.get("__ga4_cross__", {}) if isinstance(source_metrics, dict) else {}

    has_gsc = any(s.name == "gsc_connected" and s.status in ("AVAILABLE", "PARTIAL") for s in (run.sources or []))
    has_ga4 = any(s.name == "ga4_connected" and s.status in ("AVAILABLE", "PARTIAL") for s in (run.sources or []))
    has_wp = any(s.name == "wordpress_connected" and s.status in ("AVAILABLE", "PARTIAL") for s in (run.sources or []))

    # ------------------------------------------------------------------
    # 1. I11 — Tracking/CMS Parameter Noise URLs Appearing in GSC
    # ------------------------------------------------------------------
    param_noise_rows: list[dict[str, Any]] = []
    for p in pages:
        sm = (p.metadata or {}).get("source_metrics") or {}
        gsc_m = sm.get("gsc") or {}
        if not gsc_m or float(gsc_m.get("impressions") or 0) <= 0:
            continue
        q_kind, q_keys = classify_url_query(p.url)
        if q_kind in ("tracking_noise", "cms_noise"):
            param_noise_rows.append({
                "url": p.url,
                "kind": q_kind,
                "keys": q_keys,
                "impressions": int(gsc_m.get("impressions") or 0),
                "clicks": int(gsc_m.get("clicks") or 0),
            })
    if param_noise_rows:
        param_noise_rows.sort(key=lambda r: (-r["impressions"], -r["clicks"]))
        for row in param_noise_rows[:50]:
            checks.append(AuditCheck(
                rule_id="gsc.param_noise_indexed", url=row["url"], status="FAIL",
                observed=row, expected="URL tham số rác canonical về URL sạch và không xuất hiện trong GSC",
            ))
            issues.append(TechAuditIssue(
                url=row["url"], severity="MEDIUM", category="INDEXABILITY",
                rule_id="gsc.param_noise_indexed", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "gsc.param_noise_indexed", row["url"]),
                check_status="FAIL", confidence="HIGH",
                detail=f"URL chứa tham số rác ({', '.join(row['keys'])}) đang có {row['impressions']} hiển thị trên GSC.",
                recommendation="Đảm bảo URL tham số rác có thẻ canonical trỏ về URL sạch và chặn tham số CMS noise trong robots.txt.",
                observed_value=row, expected_value="Clean URL without noise params",
            ))
    elif has_gsc:
        checks.append(AuditCheck(rule_id="gsc.param_noise_indexed", url=home_url, status="PASS", observed=0, expected=0))

    # ------------------------------------------------------------------
    # 2. D02 — GSC Keyword Cannibalization (Query × Page)
    # ------------------------------------------------------------------
    cannibal_clusters: list[dict[str, Any]] = []
    qp_rows = gsc_extra.get("query_page_rows") or []
    by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in qp_rows:
        q = str(r.get("query") or "").strip().lower()
        u = str(r.get("url") or "").strip()
        imp = float(r.get("impressions") or 0)
        if not q or not u or imp < 15:
            continue
        by_query[q].append({
            "url": u,
            "clicks": float(r.get("clicks") or 0),
            "impressions": imp,
            "position": round(float(r.get("position") or 0), 1),
        })
    for q, rows in by_query.items():
        if len(rows) < 2:
            continue
        rows.sort(key=lambda x: (-x["impressions"], -x["clicks"]))
        total_imp = sum(x["impressions"] for x in rows)
        if total_imp < 50:
            continue
        top1, top2 = rows[0], rows[1]
        share2 = top2["impressions"] / total_imp
        if share2 >= 0.20 and top2["impressions"] >= 20:
            cannibal_clusters.append({
                "query": q,
                "total_impressions": int(total_imp),
                "total_clicks": int(sum(x["clicks"] for x in rows)),
                "primary_url": top1["url"],
                "competing_url": top2["url"],
                "secondary_share_pct": round(share2 * 100, 1),
                "urls": rows[:5],
            })
    cannibal_clusters.sort(key=lambda c: (-c["total_impressions"], -c["secondary_share_pct"]))
    if cannibal_clusters:
        for cl in cannibal_clusters[:30]:
            checks.append(AuditCheck(
                rule_id="gsc.keyword_cannibalization", url=cl["competing_url"], status="NEEDS_REVIEW",
                observed=cl, expected="1 URL đích duy nhất cho mỗi truy vấn chính",
            ))
            issues.append(TechAuditIssue(
                url=cl["competing_url"], severity="HIGH", category="ONPAGE_TECH",
                rule_id="gsc.keyword_cannibalization", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "gsc.keyword_cannibalization", f"{cl['query']}|{cl['competing_url']}"),
                check_status="NEEDS_REVIEW", confidence="HIGH",
                detail=(
                    f"Từ khóa '{cl['query']}' ({cl['total_impressions']} hiển thị) đang bị chia đôi giữa "
                    f"{cl['primary_url']} và {cl['competing_url']} ({cl['secondary_share_pct']}% hiển thị)."
                ),
                recommendation="Chọn 1 URL chính mạnh hơn; gộp nội dung hay từ URL phụ rồi chuyển hướng 301 hoặc tách hẳn góc độ ý định tìm kiếm.",
                observed_value=cl, expected_value="Single canonical ranking URL",
            ))
    elif qp_rows:
        checks.append(AuditCheck(rule_id="gsc.keyword_cannibalization", url=home_url, status="PASS", observed=0, expected=0))

    # ------------------------------------------------------------------
    # 3. D03 — Content Decay (Current GSC Period vs Previous GSC Period)
    # ------------------------------------------------------------------
    decay_rows: list[dict[str, Any]] = []
    prev_pages = gsc_extra.get("prev_page_metrics") or {}
    if prev_pages:
        for url, prev in prev_pages.items():
            prev_clicks = float(prev.get("clicks") or 0)
            prev_pos = float(prev.get("position") or 0)
            if prev_clicks < 15:
                continue
            p = by_url.get(url)
            curr = ((p.metadata or {}).get("source_metrics") or {}).get("gsc") if p else None
            curr_clicks = float((curr or {}).get("clicks") or 0)
            curr_pos = float((curr or {}).get("position") or 0)
            change_pct = round(100.0 * (curr_clicks - prev_clicks) / prev_clicks, 1)
            pos_delta = round(curr_pos - prev_pos, 1) if (curr_pos > 0 and prev_pos > 0) else 0.0
            if change_pct <= -30.0 or (pos_delta >= 3.0 and change_pct <= -15.0):
                decay_rows.append({
                    "url": url,
                    "current_clicks": int(curr_clicks),
                    "prev_clicks": int(prev_clicks),
                    "clicks_change_pct": change_pct,
                    "current_pos": round(curr_pos, 1) if curr_pos else None,
                    "prev_pos": round(prev_pos, 1) if prev_pos else None,
                    "pos_delta": pos_delta,
                })
        decay_rows.sort(key=lambda r: (r["clicks_change_pct"], -(r["prev_clicks"] - r["current_clicks"])))
        if decay_rows:
            for row in decay_rows[:40]:
                checks.append(AuditCheck(
                    rule_id="gsc.content_decay", url=row["url"], status="NEEDS_REVIEW",
                    observed=row, expected="Clicks không giảm quá 30% so với kỳ trước",
                ))
                issues.append(TechAuditIssue(
                    url=row["url"], severity="HIGH" if row["clicks_change_pct"] <= -50 else "MEDIUM",
                    category="ONPAGE_TECH", rule_id="gsc.content_decay", run_id=run.run_id,
                    finding_id=finding_id(run.project_id, "gsc.content_decay", row["url"]),
                    check_status="NEEDS_REVIEW", confidence="HIGH",
                    detail=(
                        f"Lượt click GSC giảm {row['clicks_change_pct']}% ({row['prev_clicks']} → {row['current_clicks']} clicks)"
                        + (f", vị trí tụt +{row['pos_delta']} bậc." if row["pos_delta"] > 0 else ".")
                    ),
                    recommendation="Kiểm tra lỗi kỹ thuật của URL trước, sau đó làm mới nội dung, số liệu và bổ sung internal link trỏ về bài.",
                    observed_value=row, expected_value="Stable or growing clicks",
                ))
        else:
            checks.append(AuditCheck(rule_id="gsc.content_decay", url=home_url, status="PASS", observed=0, expected=0))

    # ------------------------------------------------------------------
    # 4. D04 — High Impressions, Low CTR in Top 10 (Quick Wins)
    # ------------------------------------------------------------------
    low_ctr_rows: list[dict[str, Any]] = []
    for p in pages:
        gsc_m = ((p.metadata or {}).get("source_metrics") or {}).get("gsc") or {}
        imp = float(gsc_m.get("impressions") or 0)
        clicks = float(gsc_m.get("clicks") or 0)
        pos = float(gsc_m.get("position") or 0)
        if imp < 200 or pos <= 0 or pos > 10.5:
            continue
        ctr = clicks / imp if imp else 0.0
        floor = _expected_ctr_floor(pos)
        if ctr < floor:
            low_ctr_rows.append({
                "url": p.url,
                "title": str((p.metadata or {}).get("title") or ""),
                "impressions": int(imp),
                "clicks": int(clicks),
                "ctr_pct": round(ctr * 100, 2),
                "expected_ctr_pct": round(floor * 100, 1),
                "position": round(pos, 1),
            })
    low_ctr_rows.sort(key=lambda r: (-r["impressions"], r["ctr_pct"]))
    if low_ctr_rows:
        for row in low_ctr_rows[:40]:
            checks.append(AuditCheck(
                rule_id="gsc.high_imp_low_ctr", url=row["url"], status="NEEDS_REVIEW",
                observed=row, expected=f"CTR ≥ {row['expected_ctr_pct']}% ở vị trí #{row['position']}",
            ))
            issues.append(TechAuditIssue(
                url=row["url"], severity="LOW", category="ONPAGE_TECH",
                rule_id="gsc.high_imp_low_ctr", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "gsc.high_imp_low_ctr", row["url"]),
                check_status="NEEDS_REVIEW", confidence="HIGH",
                detail=(
                    f"Đứng vị trí #{row['position']} với {row['impressions']:,} hiển thị nhưng CTR chỉ đạt {row['ctr_pct']}% "
                    f"(thấp hơn ngưỡng {row['expected_ctr_pct']}%)."
                ),
                recommendation="Viết lại thẻ Title và Meta Description thu hút hơn, rõ con số/lợi ích/năm hiện hành và bổ sung Schema Rich Results.",
                observed_value=row, expected_value=f"CTR ≥ {row['expected_ctr_pct']}%",
            ))
    elif has_gsc:
        checks.append(AuditCheck(rule_id="gsc.high_imp_low_ctr", url=home_url, status="PASS", observed=0, expected=0))

    # ------------------------------------------------------------------
    # 5. D05 — Zombie Pages (Published > 6 months, 0 GSC clicks & <= 5 GA4 sessions)
    # ------------------------------------------------------------------
    zombie_rows: list[dict[str, Any]] = []
    if has_wp and (has_gsc or has_ga4):
        for p in pages:
            if "wordpress_connected" not in p.sources or "homepage" in p.sources:
                continue
            if p.expected_indexation == "exclude" or "noindex" in robot_directives(p.metadata or {}):
                continue
            sm = (p.metadata or {}).get("source_metrics") or {}
            wp_m = sm.get("wordpress") or {}
            mod_day = _parse_iso_date(wp_m.get("modified_at"))
            age_days = (audit_day - mod_day).days if mod_day else None
            if age_days is not None and age_days < 180:
                continue
            gsc_clicks = float((sm.get("gsc") or {}).get("clicks") or 0)
            gsc_imp = float((sm.get("gsc") or {}).get("impressions") or 0)
            ga4_sess = float((sm.get("ga4") or {}).get("sessions") or 0)
            if gsc_clicks == 0 and ga4_sess <= 5:
                zombie_rows.append({
                    "url": p.url,
                    "wp_type": wp_m.get("type") or "post",
                    "modified_at": wp_m.get("modified_at"),
                    "age_days": age_days,
                    "gsc_impressions": int(gsc_imp),
                    "ga4_sessions": int(ga4_sess),
                    "word_count": int((p.metadata or {}).get("word_count") or 0),
                })
        zombie_rows.sort(key=lambda r: (r["gsc_impressions"], r["ga4_sessions"], -(r["age_days"] or 0)))
        if len(zombie_rows) >= 3:
            for row in zombie_rows[:50]:
                checks.append(AuditCheck(
                    rule_id="cross.zombie_pages", url=row["url"], status="NEEDS_REVIEW",
                    observed=row, expected="Có traffic tự nhiên hoặc được quy hoạch gộp/noindex",
                ))
                issues.append(TechAuditIssue(
                    url=row["url"], severity="LOW", category="ONPAGE_TECH",
                    rule_id="cross.zombie_pages", run_id=run.run_id,
                    finding_id=finding_id(run.project_id, "cross.zombie_pages", row["url"]),
                    check_status="NEEDS_REVIEW", confidence="MEDIUM",
                    detail=(
                        f"Bài viết đã đăng lâu ({row['age_days'] or '>180'} ngày) nhưng nhận 0 click GSC "
                        f"và {row['ga4_sessions']} phiên GA4 trong 90 ngày."
                    ),
                    recommendation="Nâng cấp lại toàn diện nếu từ khóa còn tiềm năng, gộp 301 vào bài trụ cột, hoặc gắn noindex nếu là tin sự kiện cũ.",
                    observed_value=row, expected_value="Active organic traffic or pruned",
                ))
        else:
            checks.append(AuditCheck(rule_id="cross.zombie_pages", url=home_url, status="PASS", observed=len(zombie_rows), expected="< 3"))

    # ------------------------------------------------------------------
    # 6. D06 — High Traffic, Low Engagement Rate (GA4)
    # ------------------------------------------------------------------
    low_eng_rows: list[dict[str, Any]] = []
    if has_ga4:
        for p in pages:
            ga4_m = ((p.metadata or {}).get("source_metrics") or {}).get("ga4") or {}
            sess = float(ga4_m.get("sessions") or 0)
            eng_rate = ga4_m.get("engagement_rate")
            if sess >= 30 and isinstance(eng_rate, (int, float)) and eng_rate < 0.30:
                low_eng_rows.append({
                    "url": p.url,
                    "sessions": int(sess),
                    "engagement_rate_pct": round(float(eng_rate) * 100, 1),
                    "conversions": float(ga4_m.get("conversions") or 0),
                    "ttfb_ms": (p.metadata or {}).get("ttfb_ms"),
                })
        low_eng_rows.sort(key=lambda r: (-r["sessions"], r["engagement_rate_pct"]))
        if low_eng_rows:
            for row in low_eng_rows[:30]:
                checks.append(AuditCheck(
                    rule_id="ga4.low_engagement_pages", url=row["url"], status="NEEDS_REVIEW",
                    observed=row, expected="Engagement Rate ≥ 30–45%",
                ))
                issues.append(TechAuditIssue(
                    url=row["url"], severity="MEDIUM", category="ONPAGE_TECH",
                    rule_id="ga4.low_engagement_pages", run_id=run.run_id,
                    finding_id=finding_id(run.project_id, "ga4.low_engagement_pages", row["url"]),
                    check_status="NEEDS_REVIEW", confidence="HIGH",
                    detail=f"Trang nhận {row['sessions']} phiên GA4 nhưng tỷ lệ tương tác chỉ đạt {row['engagement_rate_pct']}% (< 30%).",
                    recommendation="Kiểm tra tốc độ và giao diện di động thực tế, chỉnh lại mở bài đúng ý định tìm kiếm và test lại form/CTA.",
                    observed_value=row, expected_value="Engagement Rate ≥ 30%",
                ))
        elif any(((p.metadata or {}).get("source_metrics") or {}).get("ga4", {}).get("engagement_rate") is not None for p in pages):
            checks.append(AuditCheck(rule_id="ga4.low_engagement_pages", url=home_url, status="PASS", observed=0, expected=0))

    # ------------------------------------------------------------------
    # 7. D07 — GA4 Tracking Gap (GSC clicks >= 10, GA4 sessions == 0 on 200 HTML page)
    # ------------------------------------------------------------------
    tracking_gap_rows: list[dict[str, Any]] = []
    if has_gsc and has_ga4:
        for p in pages:
            if p.fetch_status != "FETCHED" or int((p.metadata or {}).get("status_code") or 0) != 200:
                continue
            if not (p.metadata or {}).get("is_html", True):
                continue
            sm = (p.metadata or {}).get("source_metrics") or {}
            gsc_clicks = float((sm.get("gsc") or {}).get("clicks") or 0)
            ga4_sess = float((sm.get("ga4") or {}).get("sessions") or 0)
            if gsc_clicks >= 10 and ga4_sess == 0:
                tracking_gap_rows.append({
                    "url": p.url,
                    "gsc_clicks": int(gsc_clicks),
                    "gsc_impressions": int((sm.get("gsc") or {}).get("impressions") or 0),
                    "ga4_sessions": 0,
                })
        tracking_gap_rows.sort(key=lambda r: -r["gsc_clicks"])
        if tracking_gap_rows:
            for row in tracking_gap_rows[:30]:
                checks.append(AuditCheck(
                    rule_id="ga4.tracking_gap", url=row["url"], status="FAIL",
                    observed=row, expected="Có phiên GA4 tương ứng với GSC Clicks",
                ))
                issues.append(TechAuditIssue(
                    url=row["url"], severity="HIGH", category="CMS_INFRASTRUCTURE",
                    rule_id="ga4.tracking_gap", run_id=run.run_id,
                    finding_id=finding_id(run.project_id, "ga4.tracking_gap", row["url"]),
                    check_status="FAIL", confidence="HIGH",
                    detail=f"Trang có {row['gsc_clicks']} lượt bấm thực tế từ Google Search nhưng GA4 ghi nhận 0 phiên (nghi thiếu mã GTM/GA4).",
                    recommendation="Kiểm tra template trang này bằng Tag Assistant / GA4 DebugView và chèn lại mã GTM/GA4 chuẩn vào <head>.",
                    observed_value=row, expected_value="GA4 sessions > 0",
                ))
        else:
            checks.append(AuditCheck(rule_id="ga4.tracking_gap", url=home_url, status="PASS", observed=0, expected=0))

    # ------------------------------------------------------------------
    # 8. G01, G02, G03, G06, G08 — GEO Actionable Checks & GA4 AI Referral
    # ------------------------------------------------------------------
    if isinstance(geo, dict) and geo.get("status") == "OBSERVED":
        bot_matrix = geo.get("bot_matrix") or []
        blocked_search = [
            b for b in bot_matrix
            if b.get("group") in ("search", "user_fetch") and int(b.get("blocked_urls") or 0) > 0
        ]
        if blocked_search:
            bot_names = ", ".join(b["bot"] for b in blocked_search)
            checks.append(AuditCheck(
                rule_id="geo.ai_search_bot_blocked", url=home_url, status="FAIL",
                observed=[{"bot": b["bot"], "blocked_urls": b["blocked_urls"], "group": b["group"]} for b in blocked_search],
                expected="Cho phép 100% bot AI Search (Tier 1) và Live Fetch (Tier 2)",
            ))
            issues.append(TechAuditIssue(
                url=home_url, severity="CRITICAL", category="GEO_READINESS",
                rule_id="geo.ai_search_bot_blocked", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "geo.ai_search_bot_blocked", home_url),
                check_status="FAIL", confidence="HIGH",
                detail=f"Robots.txt đang CHẶN các bot Tìm kiếm AI quan trọng: {bot_names}.",
                recommendation="Mở quyền Allow cho OAI-SearchBot, ChatGPT-User, PerplexityBot, Perplexity-User, Claude-SearchBot, Bingbot, Applebot trong robots.txt/Cloudflare.",
                observed_value=[{"bot": b["bot"], "blocked_urls": b["blocked_urls"]} for b in blocked_search],
                expected_value="ALLOWED for all Tier 1 & Tier 2 bots",
            ))
        elif bot_matrix:
            checks.append(AuditCheck(rule_id="geo.ai_search_bot_blocked", url=home_url, status="PASS", observed="All Tier 1/2 allowed", expected="ALLOWED"))

        # G02: Informational training policy check (never penalized)
        training_bots = [b for b in bot_matrix if b.get("group") == "training"]
        if training_bots:
            checks.append(AuditCheck(
                rule_id="geo.ai_training_policy", url=home_url, status="PASS",
                observed=[{"bot": b["bot"], "blocked_urls": b["blocked_urls"]} for b in training_bots],
                expected="Owner policy choice (informational only)",
            ))

        # G03: SSR Extractability
        ext = geo.get("extractability") or {}
        js_shells = [
            p for p in pages
            if p.fetch_status == "FETCHED"
            and int((p.metadata or {}).get("status_code") or 0) == 200
            and (p.metadata or {}).get("is_html", True)
            and (p.metadata or {}).get("js_shell")
            and p.expected_indexation != "exclude"
        ]
        if js_shells:
            for p in js_shells[:30]:
                checks.append(AuditCheck(
                    rule_id="geo.ssr_extractability", url=p.url, status="FAIL",
                    observed={"js_shell": True, "word_count": (p.metadata or {}).get("word_count", 0)},
                    expected="SSR HTML đầy đủ nội dung chính (≥ 80 từ trước khi chạy JS)",
                ))
                issues.append(TechAuditIssue(
                    url=p.url, severity="CRITICAL", category="GEO_READINESS",
                    rule_id="geo.ssr_extractability", run_id=run.run_id,
                    finding_id=finding_id(run.project_id, "geo.ssr_extractability", p.url),
                    check_status="FAIL", confidence="HIGH",
                    detail="Trang là JS Shell (chỉ có khung rỗng trước khi chạy JavaScript), bot AI không thể đọc nội dung.",
                    recommendation="Chuyển nội dung chính sang Server-Side Rendering (SSR) hoặc HTML tĩnh.",
                    observed_value={"word_count": (p.metadata or {}).get("word_count", 0)}, expected_value="SSR HTML",
                ))
        elif ext.get("indexable_html_count", 0) > 0:
            checks.append(AuditCheck(rule_id="geo.ssr_extractability", url=home_url, status="PASS", observed=ext.get("ssr_ready_pct"), expected="100%"))

        # G06: Chunking structure (very low avg text/HTML ratio < 5%)
        avg_ratio = ext.get("avg_text_to_html_pct")
        if isinstance(avg_ratio, (int, float)) and avg_ratio < 5.0 and ext.get("indexable_html_count", 0) >= 5:
            checks.append(AuditCheck(
                rule_id="geo.chunking_structure", url=home_url, status="NEEDS_REVIEW",
                observed={"avg_text_to_html_pct": avg_ratio, "pages_with_tables": ext.get("pages_with_tables")},
                expected="Tỷ lệ Text/HTML ≥ 5% và có cấu trúc bảng/list rõ ràng",
            ))
            issues.append(TechAuditIssue(
                url=home_url, severity="LOW", category="GEO_READINESS",
                rule_id="geo.chunking_structure", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "geo.chunking_structure", home_url),
                check_status="NEEDS_REVIEW", confidence="MEDIUM",
                detail=f"Tỷ lệ văn bản/mã HTML trung bình toàn site chỉ đạt {avg_ratio}% (< 5%, mã HTML/builder quá dày so với chữ thật).",
                recommendation="Tối giản mã HTML thừa, dùng bảng <table> HTML thật thay cho ảnh bảng giá và viết đoạn trả lời trực diện dưới mỗi H2.",
                observed_value={"avg_text_to_html_pct": avg_ratio}, expected_value="≥ 5%",
            ))
        elif ext.get("indexable_html_count", 0) > 0:
            checks.append(AuditCheck(rule_id="geo.chunking_structure", url=home_url, status="PASS", observed=avg_ratio, expected="≥ 5%"))

    # G08: GA4 AI Referral Traffic × Landing Page Technical Readiness
    ai_ref_raw = ga4_extra.get("ai_referrals") or []
    ai_ref_by_source: dict[str, dict[str, Any]] = {}
    ai_ref_landings: list[dict[str, Any]] = []
    ai_landing_issues_found = 0
    for row in ai_ref_raw:
        platform = classify_ai_source(str(row.get("source") or ""))
        if not platform:
            continue
        sess = int(float(row.get("sessions") or 0))
        eng = int(float(row.get("engaged_sessions") or 0))
        conv = float(row.get("conversions") or 0)
        lp = str(row.get("landing_page") or "/")
        try:
            full_u = url_key(urljoin(run.domain.rstrip("/") + "/", lp))
        except ValueError:
            full_u = run.domain
        bucket = ai_ref_by_source.setdefault(platform, {"platform": platform, "sessions": 0, "engaged_sessions": 0, "conversions": 0.0, "pages": set()})
        bucket["sessions"] += sess
        bucket["engaged_sessions"] += eng
        bucket["conversions"] += conv
        bucket["pages"].add(full_u)

        page_obj = by_url.get(full_u)
        code = int((page_obj.metadata or {}).get("status_code") or 0) if page_obj else None
        ttfb = (page_obj.metadata or {}).get("ttfb_ms") if page_obj else None
        js_shell = bool((page_obj.metadata or {}).get("js_shell")) if page_obj else False
        has_schema = bool((page_obj.metadata or {}).get("json_ld")) if page_obj else None
        problems: list[str] = []
        if code is not None and code >= 400:
            problems.append(f"HTTP {code}")
        if js_shell:
            problems.append("JS Shell")
        if isinstance(ttfb, (int, float)) and ttfb > 1800:
            problems.append(f"TTFB chậm ({int(ttfb)}ms)")
        if has_schema is False:
            problems.append("Thiếu Schema")
        ai_ref_landings.append({
            "platform": platform,
            "source_raw": row.get("source"),
            "url": full_u,
            "sessions": sess,
            "engaged_sessions": eng,
            "engagement_rate_pct": round(100.0 * eng / sess, 1) if sess > 0 else 0.0,
            "conversions": round(conv, 1),
            "http_status": code,
            "ttfb_ms": ttfb,
            "has_schema": has_schema,
            "problems": problems,
        })
        if problems and allowed_url(full_u, run.domain):
            ai_landing_issues_found += 1
            checks.append(AuditCheck(
                rule_id="geo.ai_referral_landing_issues", url=full_u, status="FAIL" if any("HTTP" in x or "JS" in x for x in problems) else "NEEDS_REVIEW",
                observed={"platform": platform, "sessions": sess, "problems": problems},
                expected="Trang đích nhận khách từ AI trả HTTP 200, SSR-ready, nhanh và có Schema",
            ))
            issues.append(TechAuditIssue(
                url=full_u,
                severity="HIGH" if any("HTTP" in x or "JS" in x for x in problems) else "MEDIUM",
                category="GEO_READINESS", rule_id="geo.ai_referral_landing_issues", run_id=run.run_id,
                finding_id=finding_id(run.project_id, "geo.ai_referral_landing_issues", full_u),
                check_status="FAIL" if any("HTTP" in x or "JS" in x for x in problems) else "NEEDS_REVIEW",
                confidence="HIGH",
                detail=f"Trang đang nhận {sess} phiên từ {platform} (GA4) nhưng đang gặp vấn đề: {', '.join(problems)}.",
                recommendation="Ưu tiên khắc phục ngay lỗi HTTP/tốc độ/Schema và bổ sung CTA rõ ràng trên các trang đang được AI dẫn khách về.",
                observed_value={"platform": platform, "sessions": sess, "problems": problems},
                expected_value="200 OK + SSR + Fast TTFB + Schema",
            ))
    if ai_ref_landings and ai_landing_issues_found == 0:
        checks.append(AuditCheck(rule_id="geo.ai_referral_landing_issues", url=home_url, status="PASS", observed=len(ai_ref_landings), expected="0 landing issues"))

    ai_ref_landings.sort(key=lambda r: (-r["sessions"], -r["conversions"]))
    ai_source_summary = sorted(
        [
            {
                "platform": v["platform"],
                "sessions": v["sessions"],
                "engaged_sessions": v["engaged_sessions"],
                "engagement_rate_pct": round(100.0 * v["engaged_sessions"] / v["sessions"], 1) if v["sessions"] > 0 else 0.0,
                "conversions": round(v["conversions"], 1),
                "landing_pages_count": len(v["pages"]),
            }
            for v in ai_ref_by_source.values()
        ],
        key=lambda x: -x["sessions"],
    )

    # ------------------------------------------------------------------
    # 9. W07 — Stale Content (WP modified_at > 365 days on core/trafficked pages)
    # ------------------------------------------------------------------
    stale_rows: list[dict[str, Any]] = []
    if has_wp:
        for p in pages:
            if "wordpress_connected" not in p.sources or p.expected_indexation == "exclude":
                continue
            sm = (p.metadata or {}).get("source_metrics") or {}
            wp_m = sm.get("wordpress") or {}
            mod_day = _parse_iso_date(wp_m.get("modified_at"))
            if not mod_day:
                continue
            age_days = (audit_day - mod_day).days
            if age_days >= 365:
                clicks = float((sm.get("gsc") or {}).get("clicks") or 0)
                is_important = bool((p.metadata or {}).get("is_money_page")) or "core" in p.sources or clicks >= 10
                if is_important:
                    stale_rows.append({
                        "url": p.url,
                        "modified_at": mod_day.isoformat(),
                        "age_days": age_days,
                        "gsc_clicks": int(clicks),
                        "is_money_page": bool((p.metadata or {}).get("is_money_page")),
                    })
        stale_rows.sort(key=lambda r: (-int(r["is_money_page"]), -r["gsc_clicks"], -r["age_days"]))
        if stale_rows:
            for row in stale_rows[:40]:
                checks.append(AuditCheck(
                    rule_id="wp.stale_content", url=row["url"], status="NEEDS_REVIEW",
                    observed=row, expected="Cập nhật định kỳ trong vòng 12 tháng gần nhất",
                ))
                issues.append(TechAuditIssue(
                    url=row["url"], severity="LOW", category="ONPAGE_TECH",
                    rule_id="wp.stale_content", run_id=run.run_id,
                    finding_id=finding_id(run.project_id, "wp.stale_content", row["url"]),
                    check_status="NEEDS_REVIEW", confidence="HIGH",
                    detail=f"Trang quan trọng đã {row['age_days']} ngày chưa cập nhật (lần cuối: {row['modified_at']}).",
                    recommendation="Rà soát số liệu, giá cả, quy định mới nhất và cập nhật lại nội dung cùng dateModified trung thực.",
                    observed_value=row, expected_value="Updated within 365 days",
                ))
        elif any(((p.metadata or {}).get("source_metrics") or {}).get("wordpress", {}).get("modified_at") for p in pages):
            checks.append(AuditCheck(rule_id="wp.stale_content", url=home_url, status="PASS", observed=0, expected=0))

    # ------------------------------------------------------------------
    # 10. 4-Way Reconciliation Funnel Summary
    # ------------------------------------------------------------------
    wp_pub = int((wp_forensics or {}).get("wp_published_count") or sum(1 for p in pages if "wordpress_connected" in p.sources))
    sm_total = int((sitemap_reconciliation or {}).get("in_sitemap_total") or sum(1 for p in pages if "sitemap" in p.sources))
    crawl_200 = sum(
        1 for p in pages
        if p.fetch_status == "FETCHED"
        and int((p.metadata or {}).get("status_code") or 0) == 200
        and not (p.metadata or {}).get("redirect_hops")
        and "noindex" not in robot_directives(p.metadata or {})
    )
    gsc_active = sum(
        1 for p in pages
        if "gsc_connected" in p.sources or float(((p.metadata or {}).get("source_metrics") or {}).get("gsc", {}).get("impressions", 0)) > 0
    )
    ga4_active = sum(
        1 for p in pages
        if "ga4_connected" in p.sources or float(((p.metadata or {}).get("source_metrics") or {}).get("ga4", {}).get("sessions", 0)) > 0
    )

    cross_audit = {
        "sources_available": {"gsc": has_gsc, "ga4": has_ga4, "wordpress": has_wp},
        "reconciliation_funnel": {
            "wp_published": wp_pub,
            "in_sitemap": sm_total,
            "crawl_indexable": crawl_200,
            "gsc_active": gsc_active,
            "ga4_active": ga4_active,
            "wp_missing_sitemap": int((wp_forensics or {}).get("published_missing_from_sitemap_count") or 0),
            "sitemap_non_200_or_redirect": int((sitemap_reconciliation or {}).get("in_sitemap_non_200") or 0) + int((sitemap_reconciliation or {}).get("in_sitemap_redirect") or 0),
            "gsc_404_bleed": int(((sitemap_reconciliation or {}).get("gsc_404_bleed") or {}).get("url_count") or 0),
        },
        "ai_referrals": {
            "status": "AVAILABLE" if ai_ref_landings else ("NO_AI_TRAFFIC" if has_ga4 else "GA4_NOT_CONNECTED"),
            "total_sessions": sum(x["sessions"] for x in ai_source_summary),
            "total_conversions": round(sum(x["conversions"] for x in ai_source_summary), 1),
            "by_platform": ai_source_summary,
            "top_landings": ai_ref_landings[:50],
            "landings_with_issues": ai_landing_issues_found,
        },
        "cannibalization": cannibal_clusters[:40],
        "content_decay": decay_rows[:40],
        "low_ctr_opportunities": low_ctr_rows[:40],
        "zombie_pages": zombie_rows[:50],
        "low_engagement_pages": low_eng_rows[:40],
        "tracking_gaps": tracking_gap_rows[:40],
        "param_noise_in_gsc": param_noise_rows[:40],
        "stale_content": stale_rows[:40],
    }
    return cross_audit, issues, checks
