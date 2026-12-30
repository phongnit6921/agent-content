"""Project-scoped live inventories and isolated fallback snapshots. Never serialize credentials."""
from __future__ import annotations

from datetime import date, timedelta
import json
from urllib.parse import urljoin

from src.audit.http import allowed_url, url_key
from src.models.audit import AuditSource, CollectionError, utc_now


def collect_connected(runtime, run, *, stopped=lambda: False, heartbeat=lambda: None):
    seeds, metrics, sources, errors = [], {}, [], []
    end = date.fromisoformat(run.audit_date) - timedelta(days=3)
    start = end - timedelta(days=run.options.source_window_days - 1)
    connected = {c.connector_name: c for c in runtime.project_service.list_project_connectors(runtime.project.id)}
    directory = runtime.monitoring_dir / "audit_source_snapshots"
    directory.mkdir(exist_ok=True)
    for name in ("gsc", "ga4", "wordpress"):
        if stopped():
            break
        heartbeat()
        source_name = name + "_connected"
        snapshot_path = directory / f"{name}.json"
        binding = connected.get(name)
        required_keys = {"gsc": ("gsc_property", "property_url", "site_url"), "ga4": ("property_id",), "wordpress": ("site_url",)}[name]
        configured = bool(binding and any(binding.config.get(k) for k in required_keys))
        source = AuditSource(name=source_name, connection_status="CONFIGURED" if configured else "NOT_CONFIGURED",
            acquisition="LIVE", period_start=start.isoformat() if name != "wordpress" else None,
            period_end=end.isoformat() if name != "wordpress" else None)
        payload = None
        if not run.options.collect_connected_sources:
            source.detail = "Lấy dữ liệu trực tiếp đã tắt trong cấu hình lượt audit."
            source.connection_status = "DISABLED"
            sources.append(source)
            continue
        if not configured:
            source.detail = "Chưa cấu hình connector trong dự án."
            source.observed_at = "unknown"
            sources.append(source)
            continue
        try:
            connector = runtime.connector_factory.create(name, project_slug_or_id=runtime.project.id)
            connector.cache_ttl_hours = 0
            connector.max_attempts = 2
            if name == "gsc":
                connector.config = {**connector.config, "max_rows": run.options.source_max_rows}
                site_url = connector.resolve_site_url(run.domain)
                rows = connector.get_search_analytics(site_url=site_url,
                    start_date=start.isoformat(), end_date=end.isoformat(), dimensions=["page"])
                meta = connector.last_query_meta
                if "page" not in meta.get("dimensions_available", ["page"]):
                    raise ValueError("PAGE_DIMENSION_UNAVAILABLE")
                payload = {"rows": [{
                    "url": r["keys"][0],
                    "clicks": r.get("clicks", 0),
                    "impressions": r.get("impressions", 0),
                    "ctr": r.get("ctr", 0),
                    "position": r.get("position", 0),
                } for r in rows if r.get("keys")],
                    "source": meta.get("source", "unknown"), "is_truncated": meta.get("is_truncated", False)}
                # Best-effort extra GSC cross-audit queries (only when connector exposes get_cross_audit_data)
                if hasattr(connector, "get_cross_audit_data") and meta.get("source") in ("api", "mcp"):
                    try:
                        gsc_cross = connector.get_cross_audit_data(
                            site_url=site_url,
                            domain=run.domain,
                            start_date=start.isoformat(),
                            end_date=end.isoformat(),
                            window_days=run.options.source_window_days,
                        )
                        if gsc_cross:
                            metrics["__gsc_cross__"] = gsc_cross
                    except Exception:
                        pass
            elif name == "ga4":
                payload = connector.get_audit_pages(start.isoformat(), end.isoformat(), run.options.source_max_rows)
                if hasattr(connector, "get_ai_referrals"):
                    try:
                        ai_refs = connector.get_ai_referrals(start.isoformat(), end.isoformat(), max_rows=500)
                        if ai_refs:
                            metrics["__ga4_cross__"] = {"ai_referrals": ai_refs}
                    except Exception:
                        pass
            else:
                if not allowed_url(connector.config.get("site_url", ""), run.domain):
                    raise ValueError("CMS_DOMAIN_MISMATCH")
                payload = connector.get_audit_urls(run.options.source_max_rows)
            source.acquisition = "LIVE" if payload.get("source") in ("api", "mcp") else "CSV" if "csv" in str(payload.get("source")) else "UNVERIFIED_PROVIDER"
            source.connection_status = "CONNECTED" if source.acquisition == "LIVE" else "NOT_VERIFIED"
            source.status = "PARTIAL" if payload.get("is_truncated") or source.acquisition != "LIVE" else "AVAILABLE"
            source.is_truncated = bool(payload.get("is_truncated"))
            source.observed_at = utc_now()
            source.detail = "Đã lấy trực tiếp bằng connector của dự án." if source.acquisition == "LIVE" else "Connector trả dữ liệu dự phòng; không xác nhận dữ liệu live."
            if source.acquisition != "LIVE":
                source.observed_at = "unknown"
                source.period_start = source.period_end = None
                source.detail += " Chưa xác minh thời điểm/kỳ dữ liệu của bản dự phòng."
            if payload.get("errors"):
                source.detail += " Một số loại nội dung CMS chưa lấy được."
                errors.append(CollectionError(source=source_name, code="PARTIAL_CMS", detail=source.detail))
            # Only persist successful direct observations as the live fallback.
            if source.acquisition == "LIVE":
                snapshot = {"project_id": run.project_id, "observed_at": source.observed_at,
                    "period_start": source.period_start, "period_end": source.period_end, **payload}
                temporary = snapshot_path.with_suffix(".tmp")
                temporary.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
                temporary.replace(snapshot_path)
        except Exception as exc:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            source.status, source.connection_status = "ERROR", "ERROR"
            source.detail = "Không lấy được dữ liệu trực tiếp; kiểm tra quyền truy cập/cấu hình hoặc hạn mức."
            errors.append(CollectionError(source=source_name, code=str(code or type(exc).__name__), detail=source.detail, retryable=True))
            try:
                cached = json.loads(snapshot_path.read_text(encoding="utf-8"))
                if cached.get("project_id") == run.project_id:
                    payload = cached
                    source.status, source.acquisition = "PARTIAL", "STALE_FALLBACK"
                    source.observed_at = cached["observed_at"]
                    source.period_start, source.period_end = cached.get("period_start"), cached.get("period_end")
                    source.detail += " Đang dùng bản lưu từ lần lấy thành công trước."
            except (OSError, ValueError, KeyError):
                pass
        if payload:
            seen = set()
            for row in payload.get("rows", [])[:run.options.source_max_rows]:
                try:
                    raw = row.get("url", "")
                    if not raw or raw == "(not set)":
                        continue
                    url = url_key(urljoin(run.domain.rstrip("/") + "/", raw))
                    if not allowed_url(url, run.domain):
                        continue
                except (ValueError, TypeError):
                    continue
                seeds.append((url, source_name))
                seen.add(url)
                metrics.setdefault(url, {})[name] = {
                    k: row[k]
                    for k in ("clicks", "impressions", "ctr", "position", "sessions", "conversions", "engaged_sessions", "engagement_rate", "type", "modified_at")
                    if k in row
                }
                metrics[url][name].update({"observed_at": source.observed_at, "period_start": source.period_start,
                    "period_end": source.period_end, "acquisition": source.acquisition})
            source.url_count = len(seen)
        sources.append(source)
        heartbeat()
    return seeds, metrics, sources, errors


def read_inputs(runtime):
    from src.models.audit import AuditInputs
    path = runtime.monitoring_dir / "audit_inputs.json"
    if not path.is_file():
        return AuditInputs()
    payload = json.loads(path.read_text(encoding="utf-8"))
    runtime.enforce_project_isolation(payload.get("project_id"), path.name)
    return AuditInputs.model_validate(payload.get("data", {}))
