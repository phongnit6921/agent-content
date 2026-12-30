"""Bounded URL Inspection observations, prioritizing canonical non-redirected URLs."""
from src.audit.catalog import classify_url_query
from src.audit.rules import expected_indexation, finding_id
from src.models.audit import AuditCheck, CollectionError, utc_now
from src.models.monitoring import TechAuditIssue


def _is_clean_inspection_candidate(page) -> bool:
    meta = page.metadata
    if page.fetch_status != "FETCHED":
        return False
    if int(meta.get("status_code") or 0) != 200:
        return False
    if meta.get("redirect_hops"):
        return False
    canonicals = meta.get("canonicals", []) or ([meta["canonical"]] if meta.get("canonical") else [])
    final_url = meta.get("final_url") or page.url
    if canonicals and canonicals[0] != final_url:
        return False
    q_kind, _ = classify_url_query(page.url)
    if q_kind in ("tracking_noise", "cms_noise"):
        return False
    return True


def collect_inspections(runtime, pages, run, store, *, stopped, heartbeat):
    rows, issues, checks, errors = [], [], [], []
    if not run.options.with_inspection or not run.options.max_inspection_urls:
        return rows, issues, checks, errors
    connected = next((s for s in run.sources if s.name == "gsc_connected"), None)
    if not connected or connected.connection_status != "CONNECTED":
        return [{"status": "NOT_AVAILABLE", "detail": "Chưa có kết nối GSC hoạt động trong lượt này."}], issues, checks, errors
    try:
        connector = runtime.connector_factory.create("gsc", project_slug_or_id=run.project_id)
        connector.cache_ttl_hours, connector.max_attempts = 0, 2
        clean = [p for p in pages if _is_clean_inspection_candidate(p)]
        pool = clean if clean else [p for p in pages if p.fetch_status == "FETCHED"]
        candidates = sorted(pool, key=lambda p: (
            "homepage" not in p.sources,
            "core" not in p.sources,
            "sitemap" not in p.sources,
            -float(run.source_metrics.get(p.url, {}).get("gsc", {}).get("clicks", 0)),
            -float(run.source_metrics.get(p.url, {}).get("ga4", {}).get("sessions", 0)),
            p.url,
        ))
        for page in candidates[:run.options.max_inspection_urls]:
            if stopped():
                break
            heartbeat()
            if not store.reserve_api("gsc_inspection_shared", daily_limit=100):
                errors.append(CollectionError(source="inspection", code="DAILY_BUDGET", detail="Đã dùng ngân sách 100 Inspection/ngày của audit trong dự án; không đồng nghĩa quota nhà cung cấp đã hết."))
                break
            try:
                raw = connector.inspect_url(connector.resolve_site_url(run.domain), page.url)
                verdict = str(raw.get("verdict") or "UNKNOWN")
                observation = {**raw, "url": page.url, "observed_at": utc_now(), "source": "GSC_URL_INSPECTION",
                    "is_live_test": False}
                page.metadata["inspection"] = observation
                page.google_index_status = verdict
                rows.append(observation)
                needs_index = expected_indexation(page, run.options)[0] == "index"
                state = "PASS" if verdict == "PASS" else "UNKNOWN" if verdict in ("UNKNOWN", "VERDICT_UNSPECIFIED") else "NEEDS_REVIEW" if needs_index else "NOT_APPLICABLE"
                checks.append(AuditCheck(rule_id="inspection.google_index", url=page.url, status=state, observed=observation,
                    expected="Google index observation", evidence_refs=[f"page:{page.url}"]))
                if state == "NEEDS_REVIEW":
                    issues.append(TechAuditIssue(
                        url=page.url, rule_id="inspection.google_index", run_id=run.run_id,
                        finding_id=finding_id(run.project_id, "inspection.google_index", page.url), severity="MEDIUM", category="INDEXABILITY",
                        check_status=state, confidence="MEDIUM", observed_value=observation, evidence_refs=[f"page:{page.url}"],
                        detail="Google Inspection chưa báo PASS cho URL dự kiến index; đây là bản Google đã biết.",
                        recommendation="Đối chiếu last crawl, coverage, Google canonical với HTML live; không suy ra từ việc thiếu impression.",
                    ))
            except Exception as exc:
                code = getattr(getattr(exc, "response", None), "status_code", None)
                errors.append(CollectionError(source="inspection", url=page.url, code=str(code or type(exc).__name__),
                    detail="Không lấy được URL Inspection; chưa kết luận trạng thái Google index.", retryable=True))
                rows.append({"url": page.url, "status": "ERROR"})
                if code in (401, 403, 429):
                    break
            heartbeat()
    except Exception:
        errors.append(CollectionError(source="inspection", code="CONFIGURATION", detail="Không khởi tạo được kết nối Inspection."))
    return rows, issues, checks, errors
