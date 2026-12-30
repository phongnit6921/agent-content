"""Unit tests for Vietnamese normalization, URL cleaning, negative scope, cosine similarity & exporters."""

from __future__ import annotations

import csv
import unicodedata
from pathlib import Path

import pytest

from src.models.brief import ContentBrief, HeadingOutlineItem
from src.models.roadmap import InternalLinkOut, RoadmapArtifact, RoadmapNode
from src.utils.exporters import export_brief_markdown, export_roadmap_csv
from src.utils.text_norm import (
    cosine_similarity,
    extract_url_slug,
    is_non_html_asset_url,
    matches_negative_scope,
    normalize_url,
    normalize_vietnamese_keyword,
    slugify,
)


def test_vietnamese_nfc_normalization_and_slugify() -> None:
    composed = unicodedata.normalize("NFC", "  Khám Sức Khỏe   Định Kỳ  ")
    decomposed = unicodedata.normalize("NFD", "khám sức khỏe định kỳ")

    assert normalize_vietnamese_keyword(composed) == normalize_vietnamese_keyword(decomposed)
    assert normalize_vietnamese_keyword(composed) == "khám sức khỏe định kỳ"

    assert slugify("Khám Sức Khỏe Tổng Quát & Định Kỳ 2026!") == "kham-suc-khoe-tong-quat-dinh-ky-2026"
    assert slugify("Đặt lịch nội soi dạ dày") == "dat-lich-noi-soi-da-day"
    assert extract_url_slug("https://example.com/blog/huong-dan-seo-2026/") == "huong-dan-seo-2026"
    assert extract_url_slug("https://example.com/") == "home"


def test_url_normalization_and_asset_filter() -> None:
    raw = "HTTPS://Example.COM:443/blog//bai-viet/?utm_source=fb&b=2&fbclid=xyz&a=1#section-2"
    assert normalize_url(raw) == "https://example.com/blog/bai-viet?a=1&b=2"

    assert is_non_html_asset_url("https://example.com/uploads/hero.webp") is True
    assert is_non_html_asset_url("https://example.com/docs/brochure.PDF") is True
    assert is_non_html_asset_url("https://example.com/blog/huong-dan-seo/") is False
    assert is_non_html_asset_url("https://example.com/gioi-thieu.html") is False


def test_negative_scope_matching_diacritics_and_regex() -> None:
    neg = ["miễn phí", "tải crack", "regex:\\b(lậu|cá độ)\\b"]

    assert matches_negative_scope("phần mềm seo miễn phí", neg) is True
    assert matches_negative_scope("phan mem seo mien phi 2026", neg) is True
    assert matches_negative_scope("hướng dẫn tải crack tool", neg) is True
    assert matches_negative_scope("web cá độ bóng đá", neg) is True
    assert matches_negative_scope("dịch vụ seo tổng thể uy tín", neg) is False


def test_cosine_similarity_properties() -> None:
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(-1.0)
    assert cosine_similarity([], []) == 0.0


def test_roadmap_csv_and_brief_markdown_exporters(tmp_path: Path) -> None:
    node = RoadmapNode(
        node_id="node_001",
        cluster_id="cluster_core_01",
        role="PILLAR",
        section="CORE",
        main_keyword="khám sức khỏe tổng quát",
        secondary_keywords=["gói khám tổng quát", "chi phí khám tổng quát"],
        search_intent="COMMERCIAL",
        page_type="SERVICE_PRODUCT_PAGE",
        total_search_volume=4200,
        avg_kd=35.0,
        gsc_avg_position=6.5,
        gsc_clicks_12m=310,
        target_url="https://clinic.vn/kham-suc-khoe-tong-quat",
        action_tag="MERGE",
        cannibal_urls=["https://clinic.vn/goi-kham-cu"],
        internal_links_out=[
            InternalLinkOut(
                target_node_id="node_002",
                target_url="https://clinic.vn/blog/luu-y-truoc-khi-kham",
                anchor_texts=["lưu ý trước khi khám tổng quát"],
                link_type="PILLAR_TO_SUPPORTING",
            )
        ],
        internal_links_in=["node_002"],
        priority_score=89.5,
        sprint_week=1,
    )
    roadmap = RoadmapArtifact(
        project_id="proj-1",
        project_slug="clinic-vn",
        domain="https://clinic.vn",
        summary_counts={"MERGE": 1, "TOTAL": 1},
        merge_actions=[
            {
                "node_id": "node_001",
                "main_keyword": node.main_keyword,
                "target_url": node.target_url,
                "cannibal_urls": node.cannibal_urls,
            }
        ],
        nodes=[node],
    )

    csv_path = export_roadmap_csv(roadmap, tmp_path / "06_roadmap_export.csv")
    assert csv_path.exists()
    # Verify UTF-8 BOM + Vietnamese text intact
    raw_bytes = csv_path.read_bytes()
    assert raw_bytes.startswith(b"\xef\xbb\xbf")
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    assert rows[0]["action_tag"] == "MERGE"
    assert rows[0]["main_keyword"] == "khám sức khỏe tổng quát"
    assert rows[0]["cannibal_urls"] == "https://clinic.vn/goi-kham-cu"

    brief = ContentBrief(
        project_id="proj-1",
        project_slug="clinic-vn",
        node_id="node_001",
        slug="kham-suc-khoe-tong-quat",
        target_url=node.target_url,
        action_tag="MERGE",
        cannibal_urls=node.cannibal_urls,
        page_type="SERVICE_PRODUCT_PAGE",
        search_intent="COMMERCIAL",
        main_keyword=node.main_keyword,
        secondary_keywords=node.secondary_keywords,
        recommended_title_options=["Khám Sức Khỏe Tổng Quát 2026 | Clinic"],
        recommended_meta_description="Bảng giá & quy trình khám sức khỏe tổng quát chuẩn y khoa.",
        target_word_count_range=(1600, 2400),
        heading_outline=[
            HeadingOutlineItem(
                level="H2",
                text="Khám sức khỏe tổng quát gồm những hạng mục nào?",
                key_points=["Xét nghiệm máu", "Chẩn đoán hình ảnh"],
            )
        ],
        required_entities=["khám sức khỏe tổng quát", "xét nghiệm máu"],
        paa_questions_to_answer=["Khám tổng quát có cần nhịn ăn không?"],
        ai_overview_insights="AI Overview ưu tiên bảng hạng mục rõ ràng.",
        information_gain_angles=["Số liệu thời gian trả kết quả 90 phút từ KB nội bộ."],
        kb_references=["knowledge_base/goi_kham.md"],
        schema_markup_types=["Service", "FAQPage"],
        internal_links_to_insert=[link.model_dump(mode="json") for link in node.internal_links_out],
    )
    md_path = export_brief_markdown(brief, tmp_path / "kham-suc-khoe-tong-quat_brief.md")
    md_text = md_path.read_text(encoding="utf-8")
    assert "# Content Brief: khám sức khỏe tổng quát" in md_text
    assert "knowledge_base/goi_kham.md" in md_text
    assert "https://clinic.vn/goi-kham-cu" in md_text
    assert "1,600 – 2,400 từ" in md_text
