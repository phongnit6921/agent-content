"""Regressions for metadata clipped by exact-keyword insertion and character slicing."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.models.article import ArticleMetadata, SEOMetadataLLMResponse
from src.models.brief import ContentBrief
from src.stages.content_common import ContentRuntime
from src.stages.stage12_meta_schema import run_stage12_meta_schema
from src.utils.seo_metadata import metadata_errors


TITLE = "Nội soi đại tràng cần chuẩn bị gì? Ăn ít chất xơ & làm sạch ruột"
DESCRIPTION = (
    "Hướng dẫn chuẩn bị trước khi nội soi đại tràng: thực đơn ít chất xơ trước 2–3 ngày, "
    "cách uống dung dịch làm sạch ruột chia liều và các lưu ý nhịn ăn an toàn."
)
LONG_KEYWORD = (
    "Hướng dẫn chuẩn bị trước khi nội soi đại tràng: Chế độ ăn ít chất xơ "
    "và cách uống dung dịch làm sạch ruột đúng quy trình"
)


@pytest.fixture
def metadata_runtime(isolated_env, two_projects):
    settings, _db, service = isolated_env
    project, _ = two_projects
    router = SimpleNamespace(call_structured_with_usage=Mock())
    runtime = ContentRuntime(settings=settings, project=project, project_service=service,
                             ai_router=router, connector_factory=SimpleNamespace())
    brief = ContentBrief(project_id=project.id, project_slug=project.slug, node_id="n1",
                         slug="chuan-bi-noi-soi", main_keyword=LONG_KEYWORD,
                         target_url=project.domain + "/chuan-bi-noi-soi/",
                         action_tag="NEW", page_type="BLOG_GUIDE", search_intent="INFORMATIONAL",
                         recommended_title_options=["Tiêu đề dàn ý chưa phải bản cuối"],
                         recommended_meta_description="Gợi ý cũ từ dàn ý.")
    return runtime, brief


@pytest.mark.parametrize("title", [
    "Gói Khám Sức Khỏe Tổng Quát Trẻ Em Học Sinh Tại TOMEC Gồm Gì?",
    "Xét nghiệm đánh giá chức năng thận gồm những gì? Cách đọc chỉ số",
    TITLE,
])
def test_complete_61_to_65_char_titles_and_157_char_description_are_kept(metadata_runtime, title):
    runtime, brief = metadata_runtime
    assert 60 < len(title) <= 65
    assert 155 < len(DESCRIPTION) <= 160
    bundle = run_stage12_meta_schema(runtime, brief, "# Bài đã hoàn thành\n\nNội dung.",
                                    generated_metadata={"seo_title": title, "meta_description": DESCRIPTION})
    assert bundle.metadata.seo_title == title
    assert bundle.metadata.meta_description == DESCRIPTION
    assert bundle.json_ld_schemas[0]["headline"] == title
    assert bundle.json_ld_schemas[0]["description"] == DESCRIPTION
    runtime.ai_router.call_structured_with_usage.assert_not_called()


def test_existing_editor_metadata_is_not_padded_or_keyword_stuffed(metadata_runtime):
    runtime, brief = metadata_runtime
    meta = ArticleMetadata(seo_title="Chuẩn bị nội soi đại tràng", meta_description="Những điều cần chuẩn bị trước nội soi.",
                           url_slug=brief.slug)
    bundle = run_stage12_meta_schema(runtime, brief, "# Bài\n\nNội dung.", existing_metadata=meta)
    assert bundle.metadata.seo_title == meta.seo_title
    assert bundle.metadata.meta_description == meta.meta_description
    runtime.ai_router.call_structured_with_usage.assert_not_called()


def test_missing_metadata_is_kept_for_code_qa_without_another_ai_call(metadata_runtime):
    runtime, brief = metadata_runtime
    article = "# Bài\n\n" + "Nội dung đầy đủ. " * 1500 + "\n\nTAIL_METADATA_EVIDENCE"
    runtime.ai_router.call_structured_with_usage.side_effect = [
        (SEOMetadataLLMResponse(seo_title="Tiêu đề " * 12, meta_description="Câu bị cắt dở và."), None),
        (SEOMetadataLLMResponse(seo_title=TITLE, meta_description=DESCRIPTION), None),
    ]
    bundle = run_stage12_meta_schema(runtime, brief, article)
    runtime.ai_router.call_structured_with_usage.assert_not_called()
    assert bundle.metadata.seo_title == ""
    assert bundle.metadata.meta_description == ""
    assert metadata_errors(bundle.metadata.seo_title, bundle.metadata.meta_description)


def test_bad_metadata_remains_editable_and_schema_is_rebuilt_without_ai(metadata_runtime):
    runtime, brief = metadata_runtime
    schema_path = runtime.article_dir(brief.slug) / "05_schema.jsonld"
    schema_path.write_text("previous schema", encoding="utf-8")
    runtime.ai_router.call_structured_with_usage.return_value = (
        SEOMetadataLLMResponse(seo_title="Gói khám sức khỏe gồm", meta_description="Xem hướng dẫn trước khi nội."), None,
    )
    bad = {"seo_title": "Gói khám sức khỏe gồm", "meta_description": "Xem hướng dẫn trước khi nội."}
    result = run_stage12_meta_schema(runtime, brief, "# Bài\n\nNội dung.", generated_metadata=bad)
    runtime.ai_router.call_structured_with_usage.assert_not_called()
    assert result.metadata.seo_title == bad["seo_title"]
    assert result.metadata.meta_description == bad["meta_description"]
    assert metadata_errors(result.metadata.seo_title, result.metadata.meta_description)
    assert schema_path.read_text(encoding="utf-8") != "previous schema"


@pytest.mark.parametrize("title,description", [
    ("Gói khám sức khỏe học sinh tại TOMEC gồm", DESCRIPTION),
    ("Xét nghiệm chức năng thận: cách đọc", DESCRIPTION),
    (TITLE, "Hướng dẫn chuẩn bị trước khi nội."),
    (TITLE, "Lưu ý chế độ ăn và..."),
    ("Nội soi đại tràng (cách chuẩn bị", DESCRIPTION),
    (TITLE, "Nội dung " * 20),
])
def test_structural_qa_rejects_observed_cut_off_endings(title, description):
    assert metadata_errors(title, description)


@pytest.mark.parametrize("title", ["Khám nội", "Khám sức khỏe tại nhà", TITLE])
def test_complete_short_or_long_titles_are_not_false_positives(title):
    assert not metadata_errors(title, DESCRIPTION)
