"""Systematized Knowledge Base, Skills, Rules & Stage Context API (per-project & global)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from src.api.deps import AppContainer, get_container, resolve_project
from src.stages.stage7_content_brief import extract_kb_document_text

router = APIRouter(prefix="/api/projects/{project_id}/knowledge-hub", tags=["Knowledge Hub"])

ItemCategory = Literal["knowledge", "skill", "rule", "input_data"]
ItemScope = Literal["project_wide", "scoped"]
ModuleId = Literal["module_1", "module_2", "module_3", "module_4"]
ItemSourceType = Literal[
    "kb_file",
    "brand_voice",
    "qa_rubric",
    "source_context",
    "media_library",
    "connector",
    "system_skill",
]

ALLOWED_KB_EXTENSIONS: frozenset[str] = frozenset({".md", ".txt", ".pdf"})

MODULE_CATALOG: dict[str, dict[str, Any]] = {
    "module_1": {
        "id": "module_1",
        "name": "Module 1 · Chiến lược & Bản đồ chủ đề",
        "short_name": "Chiến lược",
        "stages": [1, 2, 3, 4, 5, 6],
    },
    "module_2": {
        "id": "module_2",
        "name": "Module 2 · Sản xuất nội dung",
        "short_name": "Sản xuất nội dung",
        "stages": [7, 8, 9, 10, 11, 12, 13],
    },
    "module_3": {
        "id": "module_3",
        "name": "Module 3 · Giám sát & Kỹ thuật",
        "short_name": "Giám sát & Kỹ thuật",
        "stages": [14, 15, 16, 17, 18],
    },
    "module_4": {
        "id": "module_4",
        "name": "Module 4 · QA bằng code",
        "short_name": "QA bằng code",
        "stages": [19],
    },
}

# Complete 20-stage specification with mapped AI router task keys
STAGE_DEFINITIONS: list[dict[str, Any]] = [
    {
        "stage_number": 1,
        "module_id": "module_1",
        "name": "Kiểm kê nội dung hiện có (Inventory)",
        "description": "Thu thập danh sách bài viết & URL hiện có từ WordPress, GSC và Sitemap.",
        "ai_task_keys": [],
    },
    {
        "stage_number": 2,
        "module_id": "module_1",
        "name": "Dựng khung Bản đồ chủ đề (Topical Map)",
        "description": "Phân tích bối cảnh doanh nghiệp, sản phẩm cốt lõi và đối thủ để dựng khung Pillar & Cluster.",
        "ai_task_keys": ["stage2_topical_map"],
    },
    {
        "stage_number": 3,
        "module_id": "module_1",
        "name": "Nghiên cứu từ khóa (Keyword Research)",
        "description": "Thu thập lượng tìm kiếm, độ khó từ khóa từ DataForSEO / Google Ads / CSV nạp vào.",
        "ai_task_keys": [],
    },
    {
        "stage_number": 4,
        "module_id": "module_1",
        "name": "Phân cụm SERP & Search Intent",
        "description": "Nhóm từ khóa theo ngữ nghĩa và phân loại ý định tìm kiếm / loại trang.",
        "ai_task_keys": ["stage4_intent_classifier", "embeddings"],
    },
    {
        "stage_number": 5,
        "module_id": "module_1",
        "name": "Gộp trùng & Chống ăn thịt từ khóa",
        "description": "Đối chiếu bản đồ mới với URL hiện có để quyết định viết mới, cập nhật hay gộp bài.",
        "ai_task_keys": ["embeddings"],
    },
    {
        "stage_number": 6,
        "module_id": "module_1",
        "name": "Lộ trình & Kế hoạch Liên kết nội bộ",
        "description": "Xếp thứ tự ưu tiên Sprint và lập sơ đồ liên kết Pillar ↔ Supporting.",
        "ai_task_keys": [],
    },
    {
        "stage_number": 7,
        "module_id": "module_2",
        "name": "Lập dàn ý chi tiết (Content Brief)",
        "description": "Đọc Top đối thủ, tài liệu tri thức nội bộ và quy tắc viết để xuất dàn ý chi tiết.",
        "ai_task_keys": ["stage7_content_brief", "embeddings"],
    },
    {
        "stage_number": 8,
        "module_id": "module_2",
        "name": "Kiểm chứng dữ kiện (Grounding & Fact Sheet)",
        "description": "Trích xuất nguồn tin cậy, bảng giá, thông số thật từ kho tri thức & nguồn thẩm quyền.",
        "ai_task_keys": ["stage7_content_brief", "embeddings"],
    },
    {
        "stage_number": 9,
        "module_id": "module_2",
        "name": "Viết bài & Biên tập GEO/AEO",
        "description": "Viết từng mục theo cấu trúc Answer-First, biên tập giọng văn thương hiệu và chuẩn hóa Markdown.",
        "ai_task_keys": ["stage9_section_writer", "stage9_editor_polish"],
    },
    {
        "stage_number": 10,
        "module_id": "module_2",
        "name": "Chèn Liên kết nội bộ (Internal Links)",
        "description": "Chèn liên kết ngữ cảnh tự nhiên theo sơ đồ Topical Map mà không phá cấu trúc bài.",
        "ai_task_keys": ["stage10_link_injector"],
    },
    {
        "stage_number": 11,
        "module_id": "module_2",
        "name": "Lập kế hoạch & Tạo/Duyệt hình ảnh",
        "description": "Lên kế hoạch vị trí ảnh, Alt text, tên file SEO và tạo/chọn ảnh từ thư viện.",
        "ai_task_keys": ["stage11_media_planner", "__image_generation__"],
    },
    {
        "stage_number": 12,
        "module_id": "module_2",
        "name": "Tối ưu Meta & JSON-LD Schema",
        "description": "Sinh SEO Title, Meta Description và dữ liệu có cấu trúc JSON-LD chuẩn cú pháp.",
        "ai_task_keys": ["stage12_meta_schema"],
    },
    {
        "stage_number": 13,
        "module_id": "module_2",
        "name": "Kiểm tra & Đẩy bản nháp WordPress",
        "description": "Kiểm tra điều kiện an toàn trước khi đẩy bản nháp lên CMS WordPress.",
        "ai_task_keys": [],
    },
    {
        "stage_number": 14,
        "module_id": "module_3",
        "name": "Theo dõi hiệu suất & Sụt giảm nội dung",
        "description": "So sánh dữ liệu GSC & GA4 để phát hiện URL tụt click, suy giảm hiệu quả hoặc Quick Win.",
        "ai_task_keys": [],
    },
    {
        "stage_number": 15,
        "module_id": "module_3",
        "name": "Kiểm tra Kỹ thuật & Core Web Vitals",
        "description": "Quét lỗi kỹ thuật on-page, tốc độ tải trang và chỉ số trải nghiệm người dùng.",
        "ai_task_keys": [],
    },
    {
        "stage_number": 16,
        "module_id": "module_3",
        "name": "Theo dõi thay đổi & Tác động (Changelog)",
        "description": "Đo lường mức tăng trưởng sau khi cập nhật hoặc xuất bản bài viết.",
        "ai_task_keys": [],
    },
    {
        "stage_number": 17,
        "module_id": "module_3",
        "name": "Giám sát đối thủ (Competitor Watch)",
        "description": "Quét sitemap đối thủ để phát hiện chủ đề mới đối thủ vừa xuất bản.",
        "ai_task_keys": [],
    },
    {
        "stage_number": 18,
        "module_id": "module_3",
        "name": "Tổng hợp báo cáo & Cảnh báo",
        "description": "Tóm tắt báo cáo điều hành và tạo cảnh báo hành động từ số liệu giám sát.",
        "ai_task_keys": ["stage18_executive_summary"],
    },
    {
        "stage_number": 19,
        "module_id": "module_4",
        "name": "Kiểm tra kỹ thuật tự động 0-token",
        "description": "Kiểm tra cứng độ dài Meta, cấu trúc H1-H3, không sót placeholder hay ghi chú nội bộ.",
        "ai_task_keys": [],
    },
    {
        "stage_number": 20,
        "module_id": "module_4",
        "name": "AI Judge cũ (đã ngừng sử dụng)",
        "description": "Không chạy trong luồng hiện tại; bài được kiểm tra bằng code và chuyển người duyệt.",
        "ai_task_keys": [],
    },
]

SYSTEM_SKILLS: list[dict[str, Any]] = [
    {
        "id": "skill:topical_map_architect",
        "title": "Kỹ năng dựng Bản đồ chủ đề (Topical Authority)",
        "summary": "Xây dựng cấu trúc Pillar & Cluster phủ trọn hành trình tìm kiếm, tránh trùng lặp chủ đề.",
        "category": "skill",
        "scope": "scoped",
        "modules": ["module_1"],
        "stages": [2, 5, 6],
    },
    {
        "id": "skill:geo_aeo_writer",
        "title": "Kỹ năng viết chuẩn GEO / AEO (Answer-First)",
        "summary": "Trả lời trực diện 40–60 từ dưới mỗi H2/H3 câu hỏi, cấu trúc bảng so sánh, Key Takeaways và trích dẫn rõ ràng.",
        "category": "skill",
        "scope": "scoped",
        "modules": ["module_2"],
        "stages": [7, 9],
    },
    {
        "id": "skill:fact_grounding",
        "title": "Kỹ năng kiểm chứng dữ kiện & Chống bịa đặt",
        "summary": "Đối chiếu số liệu, giá dịch vụ, thông số kỹ thuật với kho tri thức nội bộ và nguồn thẩm quyền trước khi viết.",
        "category": "skill",
        "scope": "scoped",
        "modules": ["module_2", "module_4"],
        "stages": [8, 9, 20],
    },
    {
        "id": "skill:internal_link_strategist",
        "title": "Kỹ năng chèn Liên kết nội bộ theo ngữ cảnh",
        "summary": "Chèn anchor text tự nhiên trỏ về trang Pillar/Dịch vụ/Bài hỗ trợ theo sơ đồ liên kết, giữ nguyên hình ảnh và cấu trúc.",
        "category": "skill",
        "scope": "scoped",
        "modules": ["module_2"],
        "stages": [10],
    },
    {
        "id": "skill:media_seo_planner",
        "title": "Kỹ năng lập kế hoạch & Tối ưu hình ảnh SEO",
        "summary": "Chọn ảnh thật từ thư viện hoặc tạo ảnh AI phù hợp ngữ cảnh, chuẩn hóa tên file SEO và thẻ Alt text.",
        "category": "skill",
        "scope": "scoped",
        "modules": ["module_2"],
        "stages": [11],
    },
    {
        "id": "skill:schema_meta_optimizer",
        "title": "Kỹ năng tối ưu Meta & JSON-LD Schema",
        "summary": "Tạo SEO Title, Meta Description đúng giới hạn ký tự và JSON-LD Schema hợp lệ cho Google & AI Search.",
        "category": "skill",
        "scope": "scoped",
        "modules": ["module_2"],
        "stages": [12],
    },
    {
        "id": "skill:independent_qa_judge",
        "title": "Kỹ năng kiểm tra kỹ thuật bằng code",
        "summary": "Kiểm tra kỹ thuật bằng code trước khi người duyệt đọc nội dung; không chấm điểm AI.",
        "category": "skill",
        "scope": "scoped",
        "modules": ["module_4"],
        "stages": [19],
    },
]


class KnowledgeHubItem(BaseModel):
    id: str
    title: str
    category: ItemCategory
    source_type: ItemSourceType
    scope: ItemScope
    modules: list[ModuleId] = Field(default_factory=list)
    stages: list[int] = Field(default_factory=list)
    summary: str = ""
    file_path: str | None = None
    filename: str | None = None
    extension: str | None = None
    size_bytes: int | None = None
    editable: bool = True
    enabled: bool = True
    updated_at: datetime | None = None


class StageAIModelInfo(BaseModel):
    task_key: str
    label: str
    provider: str
    model: str
    temperature: float | None = None
    note: str = ""
    is_image_model: bool = False


class StageContextInfo(BaseModel):
    stage_number: int
    module_id: ModuleId
    module_name: str
    name: str
    description: str
    ai_models: list[StageAIModelInfo] = Field(default_factory=list)
    applied_item_ids: list[str] = Field(default_factory=list)


class KnowledgeHubResponse(BaseModel):
    project_id: str
    project_slug: str
    project_name: str
    modules: list[dict[str, Any]]
    items: list[KnowledgeHubItem]
    stages: list[StageContextInfo]


class KBFileDetailResponse(BaseModel):
    item: KnowledgeHubItem
    content: str
    is_binary_extracted: bool = False


class KBFileUpdateRequest(BaseModel):
    content: str | None = None
    title: str | None = None
    category: ItemCategory | None = None
    scope: ItemScope | None = None
    modules: list[ModuleId] | None = None
    stages: list[int] | None = None
    summary: str | None = None
    enabled: bool | None = None


class KBFileCreateRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=120)
    title: str | None = None
    content: str = ""
    category: ItemCategory = "knowledge"
    scope: ItemScope = "project_wide"
    modules: list[ModuleId] = Field(default_factory=list)
    stages: list[int] = Field(default_factory=list)
    summary: str = ""


class ItemMetadataUpdateRequest(BaseModel):
    title: str | None = None
    category: ItemCategory | None = None
    scope: ItemScope | None = None
    modules: list[ModuleId] | None = None
    stages: list[int] | None = None
    summary: str | None = None
    enabled: bool | None = None


def _registry_path(container: AppContainer, slug: str) -> Path:
    return container.project_service.project_workspace_dir(slug) / "knowledge_registry.json"


def _load_registry(container: AppContainer, slug: str) -> dict[str, dict[str, Any]]:
    path = _registry_path(container, slug)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _save_registry(container: AppContainer, slug: str, registry: dict[str, dict[str, Any]]) -> None:
    path = _registry_path(container, slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")


def _sanitize_filename(raw_name: str) -> str:
    base = Path(raw_name or "").name.strip()
    if not base or base in (".", "..") or "/" in base or "\\" in base:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tên tệp không hợp lệ.")
    cleaned = re.sub(r"[^a-zA-Z0-9._\-\u00C0-\u024F\u1E00-\u1EFF ]+", "_", base).strip()
    if not cleaned or cleaned.startswith("."):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tên tệp không hợp lệ.")
    return cleaned


def _friendly_path(container: AppContainer, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(container.settings.repo_root.resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def _humanize_filename(filename: str) -> str:
    stem = Path(filename).stem
    words = re.split(r"[-_]+", stem)
    return " ".join(w.capitalize() if w.islower() else w for w in words if w)


def _infer_kb_defaults(filename: str) -> dict[str, Any]:
    """Infer sensible category, scope, modules & stages for uncategorized KB files."""
    low = filename.lower()
    if "writing-rules" in low or "quy-tac-viet" in low or "tone" in low:
        return {
            "category": "rule",
            "scope": "scoped",
            "modules": ["module_2"],
            "stages": [7, 9, 12],
            "summary": "Quy tắc viết bài & chuẩn biên tập áp dụng cho Module 2 (Lập dàn ý, Viết bài, Meta).",
        }
    if "ymyl" in low or "kiem-chung" in low or "qa" in low or "rubric" in low or "quy-chuan" in low:
        return {
            "category": "rule",
            "scope": "scoped",
            "modules": ["module_2", "module_4"],
            "stages": [8, 9, 19, 20],
            "summary": "Quy chuẩn kiểm chứng chuyên môn & YMYL áp dụng khi kiểm chứng dữ kiện và chấm bài QA.",
        }
    if "bang-gia" in low or "price" in low or "dich-vu" in low or "san-pham" in low:
        return {
            "category": "knowledge",
            "scope": "scoped",
            "modules": ["module_2"],
            "stages": [7, 8, 9],
            "summary": "Tài liệu dịch vụ & bảng giá dùng để lập dàn ý, đối chiếu số liệu và viết bài chuẩn xác.",
        }
    if "dna" in low or "chan-dung" in low or "co-so-vat-chat" in low or "the-manh" in low or "tong-quan" in low:
        return {
            "category": "knowledge",
            "scope": "project_wide",
            "modules": ["module_1", "module_2", "module_3", "module_4"],
            "stages": list(range(1, 21)),
            "summary": "Tri thức nền tảng thương hiệu, chân dung khách hàng và thế mạnh dùng xuyên suốt toàn dự án.",
        }
    if low == "readme.md":
        return {
            "category": "knowledge",
            "scope": "project_wide",
            "modules": ["module_1", "module_2"],
            "stages": [2, 7, 8, 9],
            "summary": "Hướng dẫn tổ chức kho tài liệu tri thức nội bộ của dự án.",
        }
    return {
        "category": "knowledge",
        "scope": "project_wide",
        "modules": ["module_1", "module_2"],
        "stages": [2, 7, 8, 9],
        "summary": "Tài liệu tri thức nội bộ nạp vào kho tri thức của dự án.",
    }


def _normalize_modules_and_stages(
    scope: ItemScope, modules: list[str], stages: list[int]
) -> tuple[list[ModuleId], list[int]]:
    if scope == "project_wide":
        return ["module_1", "module_2", "module_3", "module_4"], list(range(1, 21))
    valid_stages = sorted({s for s in stages if 1 <= s <= 20})
    valid_modules: set[str] = {m for m in modules if m in MODULE_CATALOG}
    # Derive modules from stages if stages are given
    for s in valid_stages:
        for mid, mdef in MODULE_CATALOG.items():
            if s in mdef["stages"]:
                valid_modules.add(mid)
    # If modules were chosen without specific stages, expand to those modules' stages
    if not valid_stages and valid_modules:
        for mid in valid_modules:
            valid_stages.extend(MODULE_CATALOG[mid]["stages"])
        valid_stages = sorted(set(valid_stages))
    ordered_modules = [m for m in ("module_1", "module_2", "module_3", "module_4") if m in valid_modules]
    return ordered_modules, valid_stages  # type: ignore[return-value]


def _apply_override(base: dict[str, Any], override: dict[str, Any] | None) -> dict[str, Any]:
    merged = dict(base)
    if override:
        for key in ("title", "category", "scope", "modules", "stages", "summary", "enabled"):
            if key in override and override[key] is not None:
                merged[key] = override[key]
    mods, stgs = _normalize_modules_and_stages(
        merged["scope"], merged.get("modules", []), merged.get("stages", [])
    )
    merged["modules"] = mods
    merged["stages"] = stgs
    return merged


def _build_hub_items(container: AppContainer, project_id: str) -> tuple[Any, list[KnowledgeHubItem]]:
    project = resolve_project(project_id, container)
    ws = container.project_service.project_workspace_dir(project.slug)
    kb_dir = ws / "knowledge_base"
    kb_dir.mkdir(parents=True, exist_ok=True)
    registry = _load_registry(container, project.slug)

    items: list[KnowledgeHubItem] = []

    # 1. Core Project Context (source_context.yaml)
    sc_path = ws / "source_context.yaml"
    sc_stat = sc_path.stat() if sc_path.is_file() else None
    sc_data = _apply_override(
        {
            "id": "core:source_context",
            "title": "Hồ sơ doanh nghiệp & Ngữ cảnh dự án",
            "category": "input_data",
            "source_type": "source_context",
            "scope": "project_wide",
            "modules": ["module_1", "module_2", "module_3", "module_4"],
            "stages": list(range(1, 21)),
            "summary": "Mô tả doanh nghiệp, sản phẩm cốt lõi, tệp khách hàng mục tiêu, phạm vi loại trừ & đối thủ.",
            "file_path": _friendly_path(container, sc_path),
            "editable": True,
            "enabled": True,
            "updated_at": datetime.fromtimestamp(sc_stat.st_mtime, tz=timezone.utc) if sc_stat else None,
            "size_bytes": sc_stat.st_size if sc_stat else None,
        },
        registry.get("core:source_context"),
    )
    items.append(KnowledgeHubItem(**sc_data))

    # 2. Writing Rules & Brand Voice (brand_voice.yaml)
    bv_path = ws / "brand_voice.yaml"
    if not bv_path.is_file():
        bv_path = container.settings.default_brand_voice_path
    bv_stat = bv_path.stat() if bv_path.is_file() else None
    bv_data = _apply_override(
        {
            "id": "rule:brand_voice",
            "title": "Rule Viết bài & Giọng văn thương hiệu",
            "category": "rule",
            "source_type": "brand_voice",
            "scope": "scoped",
            "modules": ["module_2", "module_4"],
            "stages": [7, 9, 12, 20],
            "summary": "Giọng văn, quy tắc xưng hô, chỉ dẫn biên tập, cụm từ cấm, độ dài bài và nguồn tham khảo ưu tiên.",
            "file_path": _friendly_path(container, bv_path),
            "editable": True,
            "enabled": True,
            "updated_at": datetime.fromtimestamp(bv_stat.st_mtime, tz=timezone.utc) if bv_stat else None,
            "size_bytes": bv_stat.st_size if bv_stat else None,
        },
        registry.get("rule:brand_voice"),
    )
    items.append(KnowledgeHubItem(**bv_data))

    # 3. Grading / QA Rubric (config/qa_rubric.yaml)
    qa_path = container.settings.qa_rubric_path
    qa_stat = qa_path.stat() if qa_path.is_file() else None
    qa_data = _apply_override(
        {
            "id": "rule:qa_rubric",
            "title": "Rule Chấm bài & QA Gatekeeper",
            "category": "rule",
            "source_type": "qa_rubric",
            "scope": "scoped",
            "modules": ["module_4"],
            "stages": [19],
            "summary": "Trọng số 4 tiêu chí chấm điểm, ngưỡng PASS/REVISE/FAIL, giới hạn tự sửa và kiểm tra kỹ thuật 0-token.",
            "file_path": _friendly_path(container, qa_path),
            "editable": True,
            "enabled": True,
            "updated_at": datetime.fromtimestamp(qa_stat.st_mtime, tz=timezone.utc) if qa_stat else None,
            "size_bytes": qa_stat.st_size if qa_stat else None,
        },
        registry.get("rule:qa_rubric"),
    )
    items.append(KnowledgeHubItem(**qa_data))

    # 4. Media Library & Brand Assets
    media_dir = ws / "media_library"
    media_data = _apply_override(
        {
            "id": "asset:media_library",
            "title": "Thư viện ảnh gốc & Logo thương hiệu",
            "category": "input_data",
            "source_type": "media_library",
            "scope": "scoped",
            "modules": ["module_2"],
            "stages": [11],
            "summary": "Nguồn ảnh thật của dự án (Google Drive / Thư mục máy) và Logo thương hiệu dùng khi tạo & ghép ảnh.",
            "file_path": _friendly_path(container, media_dir),
            "editable": True,
            "enabled": True,
        },
        registry.get("asset:media_library"),
    )
    items.append(KnowledgeHubItem(**media_data))

    # 5. Connectors / External Data Inputs
    connector_specs = {
        "wordpress": ("Kết nối WordPress CMS", "Đọc danh sách bài viết hiện có và đẩy bản nháp bài viết mới.", ["module_1", "module_2"], [1, 10, 13]),
        "gsc": ("Dữ liệu Google Search Console", "Truy vấn tìm kiếm, click, impression & phát hiện bài viết sụt giảm.", ["module_1", "module_3"], [1, 3, 14, 16]),
        "ga4": ("Dữ liệu Google Analytics 4", "Lưu lượng truy cập và hiệu suất chuyển đổi theo từng URL.", ["module_3"], [14, 16]),
        "dataforseo": ("Dữ liệu Từ khóa & SERP (DataForSEO / CSV / Google Ads)", "Volume tìm kiếm, độ khó từ khóa và kết quả Top SERP đối thủ.", ["module_1", "module_2"], [3, 4, 7]),
    }
    connectors = {c.connector_name: c for c in container.project_service.list_project_connectors(project.id)}
    for cname, (ctitle, csummary, cmods, cstages) in connector_specs.items():
        cobj = connectors.get(cname)
        item_id = f"connector:{cname}"
        cdata = _apply_override(
            {
                "id": item_id,
                "title": ctitle,
                "category": "input_data",
                "source_type": "connector",
                "scope": "scoped",
                "modules": cmods,
                "stages": cstages,
                "summary": csummary,
                "editable": True,
                "enabled": True,
                "updated_at": cobj.updated_at if cobj else None,
            },
            registry.get(item_id),
        )
        items.append(KnowledgeHubItem(**cdata))

    # 6. Knowledge Base files (`knowledge_base/*.md, .txt, .pdf`)
    for p in sorted(kb_dir.iterdir(), key=lambda x: x.name.lower()):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext not in ALLOWED_KB_EXTENSIONS:
            continue
        stat = p.stat()
        item_id = f"kb:{p.name}"
        inferred = _infer_kb_defaults(p.name)
        kb_data = _apply_override(
            {
                "id": item_id,
                "title": _humanize_filename(p.name),
                "category": inferred["category"],
                "source_type": "kb_file",
                "scope": inferred["scope"],
                "modules": inferred["modules"],
                "stages": inferred["stages"],
                "summary": inferred["summary"],
                "file_path": _friendly_path(container, p),
                "filename": p.name,
                "extension": ext,
                "size_bytes": stat.st_size,
                "editable": ext in (".md", ".txt"),
                "enabled": True,
                "updated_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
            },
            registry.get(item_id),
        )
        items.append(KnowledgeHubItem(**kb_data))

    # 7. Built-in System Skills
    for skill in SYSTEM_SKILLS:
        sdata = _apply_override(
            {
                **skill,
                "source_type": "system_skill",
                "editable": True,
                "enabled": True,
            },
            registry.get(skill["id"]),
        )
        items.append(KnowledgeHubItem(**sdata))

    return project, items


TASK_LABELS: dict[str, str] = {
    "stage2_topical_map": "Dựng Topical Map",
    "stage4_intent_classifier": "Phân loại Search Intent",
    "stage7_content_brief": "Lập dàn ý & Grounding",
    "stage9_section_writer": "Viết bài GEO/AEO",
    "stage9_editor_polish": "Biên tập & Chuẩn hóa",
    "stage10_link_injector": "Chèn Liên kết nội bộ",
    "stage11_media_planner": "Lập kế hoạch ảnh SEO",
    "stage12_meta_schema": "Sinh Meta & Schema",
    "stage18_executive_summary": "Tóm tắt báo cáo",
    "stage20_qa_judge": "AI Judge chấm bài",
    "embeddings": "Embedding ngữ nghĩa",
}


def _build_stages(
    container: AppContainer, project_id: str, items: list[KnowledgeHubItem]
) -> list[StageContextInfo]:
    effective_tasks = container.ai_router.get_effective_tasks(project_id=project_id)
    img_cfg = container.ai_router.config.image_generation

    stages_out: list[StageContextInfo] = []
    for sdef in STAGE_DEFINITIONS:
        snum = sdef["stage_number"]
        mod_id = sdef["module_id"]
        ai_models: list[StageAIModelInfo] = []
        for tkey in sdef["ai_task_keys"]:
            if tkey == "__image_generation__":
                img_provider = img_cfg.provider
                img_model = (
                    img_cfg.gemini_model
                    if img_provider == "gemini_imagen"
                    else img_cfg.openai_model
                )
                ai_models.append(
                    StageAIModelInfo(
                        task_key="image_generation",
                        label="Tạo hình ảnh AI",
                        provider=img_provider,
                        model=img_model,
                        temperature=None,
                        note="Mô hình sinh ảnh minh họa và ảnh đại diện cho bài viết",
                        is_image_model=True,
                    )
                )
            elif tkey in effective_tasks:
                tcfg = effective_tasks[tkey]
                ai_models.append(
                    StageAIModelInfo(
                        task_key=tkey,
                        label=TASK_LABELS.get(tkey, tkey),
                        provider=tcfg.provider,
                        model=tcfg.model,
                        temperature=tcfg.temperature,
                        note=tcfg.note or "",
                        is_image_model=False,
                    )
                )

        applied_ids = [
            it.id
            for it in items
            if it.enabled and (it.scope == "project_wide" or snum in it.stages)
        ]

        stages_out.append(
            StageContextInfo(
                stage_number=snum,
                module_id=mod_id,
                module_name=MODULE_CATALOG[mod_id]["name"],
                name=sdef["name"],
                description=sdef["description"],
                ai_models=ai_models,
                applied_item_ids=applied_ids,
            )
        )
    return stages_out


@router.get("", response_model=KnowledgeHubResponse)
def get_knowledge_hub(
    project_id: str,
    container: AppContainer = Depends(get_container),
) -> KnowledgeHubResponse:
    """Return the systematized Knowledge, Skills, Rules, Inputs & Stage AI/Context mapping."""
    project, items = _build_hub_items(container, project_id)
    stages = _build_stages(container, project.id, items)
    return KnowledgeHubResponse(
        project_id=project.id,
        project_slug=project.slug,
        project_name=project.name,
        modules=list(MODULE_CATALOG.values()),
        items=items,
        stages=stages,
    )


@router.get("/files/{filename}", response_model=KBFileDetailResponse)
def get_kb_file_detail(
    project_id: str,
    filename: str,
    container: AppContainer = Depends(get_container),
) -> KBFileDetailResponse:
    """Read full text content and metadata of a Knowledge Base file."""
    project, items = _build_hub_items(container, project_id)
    clean_name = _sanitize_filename(filename)
    kb_dir = (container.project_service.project_workspace_dir(project.slug) / "knowledge_base").resolve()
    target = (kb_dir / clean_name).resolve()
    try:
        target.relative_to(kb_dir)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Đường dẫn không hợp lệ.") from exc

    if not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Không tìm thấy tệp '{clean_name}'.")

    item = next((it for it in items if it.id == f"kb:{clean_name}"), None)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Không tìm thấy mục '{clean_name}'.")

    ext = target.suffix.lower()
    if ext == ".pdf":
        content = extract_kb_document_text(target)
        is_binary = True
    else:
        content = target.read_text(encoding="utf-8", errors="replace")
        is_binary = False

    return KBFileDetailResponse(item=item, content=content, is_binary_extracted=is_binary)


@router.put("/files/{filename}", response_model=KBFileDetailResponse)
def update_kb_file(
    project_id: str,
    filename: str,
    payload: KBFileUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> KBFileDetailResponse:
    """Update text content (for .md/.txt) and/or scope/category/stage metadata of a KB file."""
    project = resolve_project(project_id, container)
    clean_name = _sanitize_filename(filename)
    kb_dir = (container.project_service.project_workspace_dir(project.slug) / "knowledge_base").resolve()
    target = (kb_dir / clean_name).resolve()
    try:
        target.relative_to(kb_dir)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Đường dẫn không hợp lệ.") from exc

    if not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Không tìm thấy tệp '{clean_name}'.")

    if payload.content is not None:
        if target.suffix.lower() not in (".md", ".txt"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Chỉ có thể chỉnh sửa nội dung trực tiếp với tệp .md hoặc .txt.",
            )
        target.write_text(payload.content, encoding="utf-8")

    registry = _load_registry(container, project.slug)
    item_id = f"kb:{clean_name}"
    entry = dict(registry.get(item_id, {}))
    for field in ("title", "category", "scope", "modules", "stages", "summary", "enabled"):
        val = getattr(payload, field)
        if val is not None:
            entry[field] = val
    registry[item_id] = entry
    _save_registry(container, project.slug, registry)

    container.project_service.record_audit_log(
        project_id=project.id,
        actor="api",
        action="knowledge_hub.file_updated",
        target_type="knowledge_base_file",
        target_id=clean_name,
        details={"updated_content": payload.content is not None, "scope": entry.get("scope")},
    )
    return get_kb_file_detail(project_id, clean_name, container)


@router.post("/files", response_model=KBFileDetailResponse, status_code=status.HTTP_201_CREATED)
def create_kb_file(
    project_id: str,
    payload: KBFileCreateRequest,
    container: AppContainer = Depends(get_container),
) -> KBFileDetailResponse:
    """Create a new .md/.txt knowledge, skill, or rule file directly in the project's knowledge base."""
    project = resolve_project(project_id, container)
    raw_name = payload.filename.strip()
    if not raw_name.lower().endswith((".md", ".txt")):
        raw_name = f"{raw_name}.md"
    clean_name = _sanitize_filename(raw_name)

    kb_dir = (container.project_service.project_workspace_dir(project.slug) / "knowledge_base").resolve()
    kb_dir.mkdir(parents=True, exist_ok=True)
    target = (kb_dir / clean_name).resolve()
    try:
        target.relative_to(kb_dir)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Đường dẫn không hợp lệ.") from exc

    if target.is_file():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Tệp '{clean_name}' đã tồn tại. Vui lòng chọn tên khác hoặc mở để chỉnh sửa.",
        )

    target.write_text(payload.content, encoding="utf-8")

    registry = _load_registry(container, project.slug)
    item_id = f"kb:{clean_name}"
    mods, stgs = _normalize_modules_and_stages(payload.scope, payload.modules, payload.stages)
    registry[item_id] = {
        "title": payload.title.strip() if payload.title else _humanize_filename(clean_name),
        "category": payload.category,
        "scope": payload.scope,
        "modules": mods,
        "stages": stgs,
        "summary": payload.summary.strip(),
        "enabled": True,
    }
    _save_registry(container, project.slug, registry)

    container.project_service.record_audit_log(
        project_id=project.id,
        actor="api",
        action="knowledge_hub.file_created",
        target_type="knowledge_base_file",
        target_id=clean_name,
        details={"category": payload.category, "scope": payload.scope},
    )
    return get_kb_file_detail(project_id, clean_name, container)


@router.put("/items/{item_id:path}", response_model=KnowledgeHubItem)
def update_hub_item_metadata(
    project_id: str,
    item_id: str,
    payload: ItemMetadataUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> KnowledgeHubItem:
    """Update scope, modules, stages, category, summary, or enabled status for any Knowledge Hub item."""
    project, items = _build_hub_items(container, project_id)
    existing = next((it for it in items if it.id == item_id), None)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Không tìm thấy mục '{item_id}'.")

    registry = _load_registry(container, project.slug)
    entry = dict(registry.get(item_id, {}))
    for field in ("title", "category", "scope", "modules", "stages", "summary", "enabled"):
        val = getattr(payload, field)
        if val is not None:
            entry[field] = val
    registry[item_id] = entry
    _save_registry(container, project.slug, registry)

    _, updated_items = _build_hub_items(container, project_id)
    updated = next(it for it in updated_items if it.id == item_id)
    return updated
