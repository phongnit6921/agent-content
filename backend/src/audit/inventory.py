"""Project-isolated, provenance-preserving URL seeds from existing exports and history."""

from __future__ import annotations

import json
from pathlib import Path

from src.models.audit import AuditSource, CollectionError


def local_sources(workspace: Path, project_id: str) -> tuple[list[tuple[str, str]], list[AuditSource], list[CollectionError]]:
    seeds: list[tuple[str, str]] = []
    sources, errors = [], []

    def read(path: Path, name: str, extractor):
        if not path.is_file():
            sources.append(AuditSource(name=name, observed_at="unknown", detail="Chưa có file nhập/bản lưu bổ sung; không phản ánh trạng thái kết nối dịch vụ."))
            return
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if payload.get("project_id") != project_id:
                raise ValueError("Nguồn thiếu project_id hoặc thuộc dự án khác.")
            extracted = extractor(payload)
            if extracted is None:
                sources.append(AuditSource(name=name, observed_at="unknown", detail="Nguồn nhập bổ sung chưa được nhập trong url_sources.json."))
                return
            urls = [u for u in extracted if isinstance(u, str) and u.strip()]
            seeds.extend((u, name) for u in urls)
            sources.append(AuditSource(name=name, status="AVAILABLE", url_count=len(urls),
                                       observed_at=str(payload.get("generated_at") or payload.get("observed_at") or "unknown"),
                                       detail=f"Dữ liệu lưu: {path.name}; không xác nhận dữ liệu live."))
        except Exception as exc:
            sources.append(AuditSource(name=name, status="ERROR", detail="Không đọc được nguồn dữ liệu."))
            errors.append(CollectionError(source=name, detail=str(exc)))

    read(workspace / "01_inventory.json", "module1_inventory", lambda p: [x.get("url") for x in p.get("urls", [])])
    perf = sorted((workspace / "09_monitoring" / "gsc_snapshots").glob("*_perf.json"))
    read(perf[-1] if perf else workspace / "09_monitoring" / "missing_perf.json", "gsc_snapshot",
         lambda p: [x.get("url") for x in p.get("urls", [])])
    imports = workspace / "09_monitoring" / "url_sources.json"
    for name in ("gsc", "ga4", "cms", "logs"):
        read(imports, name + "_import", lambda p, n=name: p.get(n))
    return seeds, sources, errors
