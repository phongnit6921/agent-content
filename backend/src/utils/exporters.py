"""Artifact serialization and human-friendly CSV / Markdown exporters for Module 1."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from src.models.brief import ContentBrief
from src.models.roadmap import RoadmapArtifact

T = TypeVar("T", bound=BaseModel)


def write_json_artifact(model: BaseModel, path: Path) -> Path:
    """Atomically write a Pydantic model as UTF-8 pretty JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(f"{path.suffix}.tmp")
    tmp_path.write_text(
        model.model_dump_json(indent=2),
        encoding="utf-8",
    )
    tmp_path.replace(path)
    return path


def read_json_artifact(model_cls: type[T], path: Path) -> T:
    """Read and validate a JSON artifact into its Pydantic schema."""
    if not path.exists():
        raise FileNotFoundError(f"Required artifact not found: {path}")
    return model_cls.model_validate_json(path.read_text(encoding="utf-8"))


def export_roadmap_csv(roadmap: RoadmapArtifact, output_path: Path) -> Path:
    """Export Stage 6 Roadmap to UTF-8 BOM CSV (Excel & Google Sheets friendly)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "sprint_week",
        "priority_score",
        "node_id",
        "cluster_id",
        "section",
        "role",
        "action_tag",
        "is_zero_volume_authority",
        "main_keyword",
        "secondary_keywords",
        "search_intent",
        "page_type",
        "total_search_volume",
        "avg_kd",
        "gsc_avg_position",
        "target_url",
        "cannibal_urls",
        "internal_links_out_count",
        "internal_links_in_count",
    ]

    tmp_path = output_path.with_suffix(".csv.tmp")
    with tmp_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for node in roadmap.nodes:
            writer.writerow(
                {
                    "sprint_week": node.sprint_week if node.sprint_week is not None else "",
                    "priority_score": f"{node.priority_score:.2f}",
                    "node_id": node.node_id,
                    "cluster_id": node.cluster_id,
                    "section": node.section,
                    "role": node.role,
                    "action_tag": node.action_tag,
                    "is_zero_volume_authority": "YES" if node.is_zero_volume_authority else "NO",
                    "main_keyword": node.main_keyword,
                    "secondary_keywords": " | ".join(node.secondary_keywords),
                    "search_intent": node.search_intent,
                    "page_type": node.page_type,
                    "total_search_volume": node.total_search_volume,
                    "avg_kd": f"{node.avg_kd:.1f}" if node.avg_kd is not None else "",
                    "gsc_avg_position": (
                        f"{node.gsc_avg_position:.1f}"
                        if node.gsc_avg_position is not None
                        else ""
                    ),
                    "target_url": node.target_url,
                    "cannibal_urls": " | ".join(node.cannibal_urls),
                    "internal_links_out_count": len(node.internal_links_out),
                    "internal_links_in_count": len(node.internal_links_in),
                }
            )
    tmp_path.replace(output_path)
    return output_path


def export_brief_markdown(brief: ContentBrief, output_path: Path) -> Path:
    """Export Stage 7 ContentBrief as clean, editor-ready Markdown."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    min_wc, max_wc = brief.target_word_count_range

    lines: list[str] = [
        f"# Content Brief: {brief.main_keyword}",
        "",
        "## 1. Thông tin tổng quan (Metadata)",
        "",
        "| Thuộc tính | Giá trị |",
        "| --- | --- |",
        f"| Project | `{brief.project_slug}` (`{brief.project_id}`) |",
        f"| Node ID | `{brief.node_id}` |",
        f"| Action Tag | **{brief.action_tag}** |",
        f"| Target URL | {brief.target_url} |",
        f"| Search Intent | `{brief.search_intent}` |",
        f"| Page Type | `{brief.page_type}` |",
        f"| Main Keyword | **{brief.main_keyword}** |",
        f"| Secondary Keywords | {', '.join(brief.secondary_keywords) or '_Không có_'} |",
        f"| Target Word Count | {min_wc:,} – {max_wc:,} từ |",
        f"| Schema JSON-LD | {', '.join(brief.schema_markup_types) or 'Article'} |",
        "",
    ]

    if brief.cannibal_urls:
        lines.extend(
            [
                "### URL cần gộp (MERGE / 301 Redirect)",
                *[f"- {u}" for u in brief.cannibal_urls],
                "",
            ]
        )

    lines.extend(["## 2. Đề xuất Title & Meta Description", "", "**Title options:**"])
    for idx, title in enumerate(brief.recommended_title_options, start=1):
        lines.append(f"{idx}. {title}")
    lines.extend(
        [
            "",
            f"**Meta Description:** {brief.recommended_meta_description}",
            "",
            "## 3. Dàn ý chi tiết (Heading Outline)",
            "",
        ]
    )

    for item in brief.heading_outline:
        prefix = "###" if item.level == "H2" else "####"
        lines.append(f"{prefix} [{item.level}] {item.text}")
        for kp in item.key_points:
            lines.append(f"- {kp}")
        lines.append("")

    lines.extend(["## 4. Table Stakes Entities (Bắt buộc nhắc tới)", ""])
    for ent in brief.required_entities:
        lines.append(f"- {ent}")

    lines.extend(["", "## 5. Câu hỏi PAA cần giải đáp (Answer-First / GEO)", ""])
    for q in brief.paa_questions_to_answer:
        lines.append(f"- {q}")

    if brief.ai_overview_insights:
        lines.extend(
            [
                "",
                "## 6. AI Overview Insights",
                "",
                f"> {brief.ai_overview_insights}",
            ]
        )

    lines.extend(["", "## 7. Information Gain & Điểm khác biệt (USP / Knowledge Base)", ""])
    for angle in brief.information_gain_angles:
        lines.append(f"- {angle}")

    lines.extend(["", "### Tài liệu nội bộ tham chiếu (KB References)", ""])
    if brief.kb_references:
        for ref in brief.kb_references:
            lines.append(f"- `{ref}`")
    else:
        lines.append("- _Chưa tìm thấy tài liệu nội bộ khớp trực tiếp; cần bổ sung dữ liệu xác thực._")

    lines.extend(["", "## 8. Internal Links cần chèn", ""])
    if brief.internal_links_to_insert:
        lines.extend(
            [
                "| Target Node | Target URL | Anchor Text gợi ý | Loại liên kết |",
                "| --- | --- | --- | --- |",
            ]
        )
        for link in brief.internal_links_to_insert:
            anchors = ", ".join(link.get("anchor_texts", []))
            lines.append(
                f"| `{link.get('target_node_id', '')}` | {link.get('target_url', '')} "
                f"| {anchors} | {link.get('link_type', 'LATERAL')} |"
            )
    else:
        lines.append("_Không có yêu cầu internal link cụ thể._")

    if brief.competitor_snapshots:
        lines.extend(["", "## 9. Benchmark Top 5 đối thủ trên SERP", ""])
        for idx, comp in enumerate(brief.competitor_snapshots, start=1):
            lines.append(f"{idx}. **{comp.title or comp.url}** ({comp.word_count:,} từ) — {comp.url}")
            if comp.headings:
                lines.append(f"   - Headings nổi bật: {' | '.join(comp.headings[:6])}")

    lines.append("")
    tmp_path = output_path.with_suffix(".md.tmp")
    tmp_path.write_text("\n".join(lines), encoding="utf-8")
    tmp_path.replace(output_path)
    return output_path
