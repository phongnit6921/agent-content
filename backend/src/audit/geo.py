"""2026 GEO Audit: 3-tier AI crawler policy, SSR extractability, E-E-A-T signals, logs & measured visibility."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
import re
from urllib.parse import urljoin, urlsplit

from src.audit.diagnostics import schema_nodes
from src.audit.http import allowed_url, robots_allowed
from src.audit.rules import robot_directives

BOT_REGISTRY = [
    # Tier 1: Search & AI Search Retrieval
    {"bot": "Googlebot", "group": "search", "purpose": "Search & AI Overviews", "reference": "https://developers.google.com/search/docs/crawling-indexing/overview-google-crawlers"},
    {"bot": "bingbot", "group": "search", "purpose": "Search & Copilot", "reference": "https://www.bing.com/webmasters/help/which-crawlers-does-bing-use-8c184ec0"},
    {"bot": "OAI-SearchBot", "group": "search", "purpose": "ChatGPT Search", "reference": "https://developers.openai.com/api/docs/bots"},
    {"bot": "PerplexityBot", "group": "search", "purpose": "Perplexity Search", "reference": "https://docs.perplexity.ai/guides/bots"},
    {"bot": "Claude-SearchBot", "group": "search", "purpose": "Claude Search", "reference": "https://support.anthropic.com/en/articles/8896518"},
    {"bot": "Applebot", "group": "search", "purpose": "Apple Search & Siri", "reference": "https://support.apple.com/en-us/119829"},
    # Tier 2: Live User-Triggered AI Fetchers
    {"bot": "ChatGPT-User", "group": "user_fetch", "purpose": "ChatGPT Live Fetch", "reference": "https://developers.openai.com/api/docs/bots"},
    {"bot": "Perplexity-User", "group": "user_fetch", "purpose": "Perplexity Live Fetch", "reference": "https://docs.perplexity.ai/guides/bots"},
    # Tier 3: Model Training (Owner choice — never penalized)
    {"bot": "GPTBot", "group": "training", "purpose": "Training", "reference": "https://developers.openai.com/api/docs/bots"},
    {"bot": "Google-Extended", "group": "training", "purpose": "Training (Gemini)", "reference": "https://developers.google.com/search/docs/crawling-indexing/google-common-crawlers"},
    {"bot": "ClaudeBot", "group": "training", "purpose": "Training (Anthropic)", "reference": "https://support.anthropic.com/en/articles/8896518"},
    {"bot": "Meta-ExternalAgent", "group": "training", "purpose": "Training (Meta AI)", "reference": "https://developers.facebook.com/docs/sharing/webmasters/web-crawlers"},
]


def analyze_geo(pages, run, inputs, *, llms_txt: dict | None = None):
    matrix, entities, conflicts = [], defaultdict(list), []
    valid = [p for p in pages if p.fetch_status == "FETCHED"]
    html_canonical = [
        p for p in valid
        if p.metadata.get("status_code") == 200
        and p.metadata.get("is_html", True)
        and not p.metadata.get("redirect_hops")
        and not p.metadata.get("challenge_detected")
        and p.expected_indexation != "exclude"
    ]

    for bot in BOT_REGISTRY:
        counts, blocked_urls = Counter(), []
        for page in pages:
            p = urlsplit(page.url)
            policy = run.robots.get(f"{p.scheme}://{p.netloc}", {})
            state = "UNKNOWN" if policy.get("status") != "AVAILABLE" else "ALLOWED" if robots_allowed(policy.get("text", ""), page.url, bot["bot"]) else "BLOCKED"
            counts[state] += 1
            if state == "BLOCKED":
                blocked_urls.append(page.url)
        claimed = [r for r in inputs.logs if bot["bot"].casefold() in r.user_agent.casefold()]
        provider = [r for r in claimed if r.verification == "provider_verified" and r.verification_evidence]
        is_training = bot["group"] == "training"
        matrix.append({
            **bot,
            "registry_reviewed_at": "2026-12-27",
            "allowed_urls": counts["ALLOWED"],
            "blocked_urls": counts["BLOCKED"],
            "unknown_urls": counts["UNKNOWN"],
            "blocked_examples": blocked_urls[:50],
            "log_requests_claiming_ua": sum(r.requests for r in claimed),
            "provider_attested_requests": sum(r.requests for r in provider),
            "actual_bot_access": "IMPORTED_PROVIDER_ATTESTATION" if provider else "NOT_VERIFIED",
            "interpretation": (
                "Chính sách huấn luyện AI do chủ site quyết định; chặn bot training không bị trừ điểm SEO/GEO."
                if is_training
                else "Kiểm tra theo robots.txt; truy cập thực tế của bot cần xác minh qua server log có chứng thực."
            ),
        })

    # Entity consistency & E-E-A-T technical provenance signals
    pages_with_author_schema = 0
    pages_with_reviewer_schema = 0
    pages_with_dates = 0
    pages_with_same_as = 0
    same_as_links: set[str] = set()

    for page in valid:
        nodes = schema_nodes(page.metadata)
        has_author = has_reviewer = has_date = has_same = False
        for node in nodes:
            if node.get("author"):
                has_author = True
            if node.get("reviewedBy") or node.get("editor"):
                has_reviewer = True
            if node.get("datePublished") or node.get("dateModified"):
                has_date = True
            sa = node.get("sameAs")
            if sa:
                has_same = True
                for link in ([sa] if isinstance(sa, str) else sa if isinstance(sa, list) else []):
                    if isinstance(link, str) and link.startswith("http"):
                        same_as_links.add(link)
            types = node.get("@type", [])
            if isinstance(types, str):
                types = [types]
            if not set(types) & {"Organization", "LocalBusiness", "MedicalOrganization", "MedicalClinic", "Hospital", "DiagnosticLab"}:
                continue
            if not node.get("@id"):
                continue
            key = urljoin(page.url, str(node["@id"]))
            entities[key].append({
                "url": page.url, "name": node.get("name"), "telephone": node.get("telephone"),
                "address": node.get("address"), "types": types,
            })
        if has_author or page.metadata.get("has_author_byline"):
            pages_with_author_schema += 1
        if has_reviewer:
            pages_with_reviewer_schema += 1
        if has_date or page.metadata.get("visible_dates"):
            pages_with_dates += 1
        if has_same:
            pages_with_same_as += 1

    for key, observations in entities.items():
        for field in ("name", "telephone", "address"):
            values = defaultdict(list)
            for row in observations:
                value = row.get(field)
                if value:
                    norm = re.sub(r"\W+", "", json.dumps(value, ensure_ascii=False, sort_keys=True).casefold())
                    values[norm].append(row["url"])
            if len(values) > 1:
                conflicts.append({"entity_id": key, "field": field, "status": "NEEDS_REVIEW", "observations": observations})

    # AI Extractability & SSR Readiness (deterministic technical observation, not a visibility prediction)
    ssr_ready = sum(1 for p in html_canonical if not p.metadata.get("js_shell") and int(p.metadata.get("word_count") or 0) >= 80)
    js_shells = sum(1 for p in html_canonical if p.metadata.get("js_shell"))
    snippet_restricted = sum(
        1 for p in html_canonical
        if any(d in ("nosnippet", "noai", "noimageai") or d == "max-snippet:0" for d in robot_directives(p.metadata))
    )
    tables_count = sum(1 for p in html_canonical if p.metadata.get("has_table"))
    clean_headings = sum(1 for p in html_canonical if not p.metadata.get("heading_hierarchy_skipped"))
    ratios = [float(p.metadata["text_to_html_ratio"]) for p in html_canonical if p.metadata.get("text_to_html_ratio") is not None]
    avg_ratio = round(sum(ratios) / len(ratios) * 100, 1) if ratios else None
    denom = max(1, len(html_canonical))

    extractability = {
        "indexable_html_count": len(html_canonical),
        "ssr_ready_count": ssr_ready,
        "ssr_ready_pct": round(100 * ssr_ready / denom, 1) if html_canonical else 0.0,
        "js_shell_count": js_shells,
        "snippet_restricted_count": snippet_restricted,
        "pages_with_tables": tables_count,
        "clean_heading_hierarchy_pct": round(100 * clean_headings / denom, 1) if html_canonical else 0.0,
        "avg_text_to_html_pct": avg_ratio,
        "note": "Đo khả năng trích xuất kỹ thuật từ HTML gốc (SSR); không dự báo tỷ lệ được AI trích dẫn.",
    }
    eeat_signals = {
        "evaluated_pages": len(html_canonical),
        "pages_with_author": pages_with_author_schema,
        "pages_with_reviewer": pages_with_reviewer_schema,
        "pages_with_dates": pages_with_dates,
        "pages_with_same_as": pages_with_same_as,
        "same_as_profiles": sorted(same_as_links)[:20],
        "entity_count": len(entities),
        "entity_conflict_count": len(conflicts),
        "note": "Ghi nhận tín hiệu khai báo kỹ thuật (tác giả, người kiểm duyệt, ngày cập nhật, sameAs); không thay thẩm định chuyên môn.",
    }

    # Observed AI visibility samples
    observations, samples = [], defaultdict(list)
    for item in inputs.visibility:
        row = item.model_dump(mode="json")
        citations = [u for u in item.citation_urls if allowed_url(u, run.domain)]
        row.update({"domain_cited": bool(citations), "matched_citations": citations, "provenance": "USER_IMPORTED_OBSERVATION"})
        observations.append(row)
        samples[(item.platform, item.surface, item.locale)].append(row)
    visibility_samples = [{
        "platform": key[0], "surface": key[1], "locale": key[2], "sample_size": len(rows),
        "brand_mentions": sum(r["brand_mentioned"] for r in rows),
        "domain_citations": sum(r["domain_cited"] for r in rows),
        "citation_rate_in_sample": round(100 * sum(r["domain_cited"] for r in rows) / len(rows), 1),
    } for key, rows in samples.items()]

    # Server / CDN logs
    log_statuses = Counter()
    log_groups = {}
    for row in inputs.logs:
        log_statuses[str(row.status)] += row.requests
        key = (row.url, row.status, row.user_agent, row.verification)
        entry = log_groups.setdefault(key, {
            "url": row.url, "status": row.status, "user_agent": row.user_agent,
            "requests": 0, "last_seen": row.timestamp.isoformat(),
            "verification": row.verification, "verification_evidence": row.verification_evidence,
        })
        entry["requests"] += row.requests
        entry["last_seen"] = max(entry["last_seen"], row.timestamp.isoformat())

    return {
        "status": "OBSERVED",
        "bot_matrix": matrix,
        "extractability": extractability,
        "eeat_signals": eeat_signals,
        "llms_txt": llms_txt or {"status": "NOT_CHECKED", "informational_only": True, "note": "Thông tin tham khảo; Google không yêu cầu llms.txt và không cộng/trừ điểm."},
        "entities": [{"entity_id": key, "observations": rows} for key, rows in entities.items()],
        "entity_conflicts": conflicts,
        "visibility": {
            "status": "MEASURED_IMPORTED_SAMPLE" if observations else "NO_MEASURED_SOURCE",
            "samples": visibility_samples, "observations": observations,
            "limitation": "Tỷ lệ chỉ trong mẫu đã nhập; không đại diện thị phần, không dự báo AI sẽ trích dẫn.",
        },
        "logs": {
            "status": "IMPORTED" if inputs.logs else "NO_SOURCE",
            "row_count": len(inputs.logs), "request_count": sum(r.requests for r in inputs.logs),
            "http_statuses": dict(log_statuses), "rows": sorted(log_groups.values(), key=lambda r: -r["requests"]),
            "verification": "Bot identity chỉ được ghi theo bằng chứng xác minh của nguồn nhập; không xác minh bằng User-Agent.",
        },
        "content_access": {"html_sample_count": len(valid), "js_shell_count": js_shells},
        "readiness_is_visibility": False,
    }
