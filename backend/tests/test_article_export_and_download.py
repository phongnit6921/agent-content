"""Tests for article DOCX/PDF export and single/bulk image download endpoints across all workflow stages."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import zipfile

from docx import Document
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from src.api.deps import build_container
from src.api.server import create_app
from src.clients.image_client import optimize_to_webp
from src.models.article import (
    ArticleMetadata,
    FinalArticlePayload,
    KeywordCoverage,
    MediaAsset,
    MediaManifest,
    PreQAReport,
    SchemaBundle,
)
from src.models.orchestrator import OrchestratorJobStatus
from src.models.project import ProjectCreate
from src.stages.content_common import (
    ARTIFACT_DRAFT_RAW,
    ARTIFACT_FINAL_PAYLOAD,
    ARTIFACT_HTML_EXPORT,
    ARTIFACT_MEDIA_MANIFEST,
    ARTIFACT_OPTIMIZED_ARTICLE,
    ARTICLES_SUBDIR,
    ASSETS_SUBDIR,
)
from src.stages.stage11_media_assets import _inject_media_into_markdown
from src.stages.stage13_pre_qa_publish import convert_markdown_to_html
from src.utils.exporters import write_json_artifact


def _make_png_bytes(width: int = 800, height: int = 450, color: tuple[int, int, int] = (30, 64, 175)) -> bytes:
    buf = BytesIO()
    img = Image.new("RGB", (width, height), color=color)
    img.save(buf, format="PNG")
    return buf.getvalue()


def _seed_job_with_stage(
    container,
    *,
    slug: str,
    status: OrchestratorJobStatus,
    with_payload: bool = True,
    with_links: bool = False,
    with_images: bool = False,
) -> tuple[str, str]:
    project = container.project_service.create_project(
        ProjectCreate(
            name=f"Export Test {slug}",
            slug=f"proj-{slug}",
            domain="https://example.edu.vn",
        )
    )
    job = container.orchestrator.store.create_job(
        project_id=project.id,
        source_type="ROADMAP_NEW",
        node_id=f"node_{slug}",
        target_url=f"https://example.edu.vn/{slug}/",
        slug=slug,
        metadata={
            "action_tag": "NEW",
            "main_keyword": "khóa học marketing",
            "internal_links_applied": with_links,
        },
    )
    article_dir = (
        container.project_service.project_workspace_dir(project.slug)
        / ARTICLES_SUBDIR
        / slug
    )
    article_dir.mkdir(parents=True, exist_ok=True)
    container.orchestrator.store.update_metadata(job.job_id, {"article_dir": str(article_dir)})
    fsm_path = {
        OrchestratorJobStatus.QUEUED: [],
        OrchestratorJobStatus.DRAFTING: [
            OrchestratorJobStatus.BRIEFING,
            OrchestratorJobStatus.BRIEF_READY,
            OrchestratorJobStatus.DRAFTING,
        ],
        OrchestratorJobStatus.AWAITING_APPROVAL: [
            OrchestratorJobStatus.BRIEFING,
            OrchestratorJobStatus.BRIEF_READY,
            OrchestratorJobStatus.DRAFTING,
            OrchestratorJobStatus.QA_CHECKING,
            OrchestratorJobStatus.AWAITING_APPROVAL,
        ],
        OrchestratorJobStatus.AWAITING_MEDIA: [
            OrchestratorJobStatus.BRIEFING,
            OrchestratorJobStatus.BRIEF_READY,
            OrchestratorJobStatus.DRAFTING,
            OrchestratorJobStatus.QA_CHECKING,
            OrchestratorJobStatus.AWAITING_APPROVAL,
            OrchestratorJobStatus.AWAITING_MEDIA,
        ],
        OrchestratorJobStatus.MEDIA_APPROVED: [
            OrchestratorJobStatus.BRIEFING,
            OrchestratorJobStatus.BRIEF_READY,
            OrchestratorJobStatus.DRAFTING,
            OrchestratorJobStatus.QA_CHECKING,
            OrchestratorJobStatus.AWAITING_APPROVAL,
            OrchestratorJobStatus.AWAITING_MEDIA,
            OrchestratorJobStatus.MEDIA_APPROVED,
        ],
    }
    for next_st in fsm_path[status]:
        container.orchestrator.store.transition_status(job.job_id, next_st, actor="test")

    link_sentence = (
        "Xem thêm [chương trình đào tạo Marketing](https://example.edu.vn/nganh-marketing/) để biết chi tiết."
        if with_links
        else "Nội dung bản thảo ban đầu chưa gắn liên kết nội bộ."
    )
    base_md = (
        "# Khóa học Marketing thực chiến 2026\n\n"
        f"Tổng quan lộ trình học tập chuẩn quốc tế. {link_sentence}\n\n"
        "## So sánh lộ trình đào tạo\n\n"
        "| Tiêu chí | Khóa ngắn hạn | Hệ 2 năm |\n"
        "| --- | --- | --- |\n"
        "| Thời lượng | 2 tháng | 24 tháng |\n"
        "| Thực hành | Mô phỏng | 70% dự án thật |\n\n"
        "- Học theo dự án doanh nghiệp\n"
        "- Giảng viên hướng dẫn trực tiếp\n"
    )

    if not with_payload:
        (article_dir / ARTIFACT_DRAFT_RAW).write_text(base_md, encoding="utf-8")
        return project.id, job.job_id

    hero_asset = MediaAsset(
        asset_id="asset_hero",
        placement_heading="Khóa học Marketing thực chiến 2026",
        image_type="HERO",
        prompt_or_instruction="Hero visual",
        seo_filename=f"{slug}-hero.webp",
        alt_text="Ảnh đại diện khóa học Marketing",
        caption="Minh họa lớp học thực chiến",
    )
    body_asset = MediaAsset(
        asset_id="asset_body",
        placement_heading="So sánh lộ trình đào tạo",
        image_type="ILLUSTRATION",
        prompt_or_instruction="Body visual",
        seo_filename=f"{slug}-body.webp",
        alt_text="Sơ đồ so sánh lộ trình",
    )
    assets = [hero_asset, body_asset]

    if with_images:
        assets_dir = article_dir / ASSETS_SUBDIR
        assets_dir.mkdir(parents=True, exist_ok=True)
        for idx, asset in enumerate(assets):
            saved = optimize_to_webp(
                _make_png_bytes(800, 450, color=(20 + idx * 80, 90, 180)),
                assets_dir / asset.seo_filename,
                max_width=800,
                quality=82,
            )
            asset.local_path = f"{ASSETS_SUBDIR}/{saved.name}"

    injected_md = _inject_media_into_markdown(base_md, assets)
    html_content = convert_markdown_to_html(injected_md, project_domain="https://example.edu.vn")
    metadata = ArticleMetadata(
        seo_title="Khóa học Marketing thực chiến 2026",
        meta_description="Lộ trình học Marketing thực chiến 70% dự án thật.",
        focus_keyword="khóa học marketing",
        url_slug=slug,
    )
    payload = FinalArticlePayload(
        project_id=project.id,
        project_slug=project.slug,
        node_id=f"node_{slug}",
        slug=slug,
        action_tag="NEW",
        target_url=f"https://example.edu.vn/{slug}/",
        metadata=metadata,
        markdown_content=injected_md,
        html_content=html_content,
        media_assets=assets,
        schema_bundle=SchemaBundle(
            project_id=project.id,
            project_slug=project.slug,
            node_id=f"node_{slug}",
            slug=slug,
            metadata=metadata,
            json_ld_schemas=[],
            schema_valid=True,
        ),
        pre_qa_report=PreQAReport(
            project_id=project.id,
            project_slug=project.slug,
            node_id=f"node_{slug}",
            slug=slug,
            passed=True,
            word_count=85,
            keyword_coverage=KeywordCoverage(main_kw_in_title=True, main_kw_in_h1=True),
        ),
    )
    (article_dir / ARTIFACT_OPTIMIZED_ARTICLE).write_text(injected_md, encoding="utf-8")
    (article_dir / ARTIFACT_HTML_EXPORT).write_text(html_content, encoding="utf-8")
    write_json_artifact(
        MediaManifest(
            project_id=project.id,
            project_slug=project.slug,
            node_id=f"node_{slug}",
            slug=slug,
            image_mode="generate" if with_images else "placeholder",
            assets=assets,
        ),
        article_dir / ARTIFACT_MEDIA_MANIFEST,
    )
    write_json_artifact(payload, article_dir / ARTIFACT_FINAL_PAYLOAD)
    return project.id, job.job_id


def test_export_docx_and_pdf_across_all_article_stages(isolated_env) -> None:
    settings, db, _service = isolated_env
    db.dispose()

    container = build_container(settings=settings)
    app = create_app(container=container)
    try:
        # 1. Raw draft only (before payload / links / images)
        _, raw_job_id = _seed_job_with_stage(
            container,
            slug="raw-draft",
            status=OrchestratorJobStatus.DRAFTING,
            with_payload=False,
        )
        # 2. Freshly written awaiting approval (no links, no images)
        _, pre_link_job_id = _seed_job_with_stage(
            container,
            slug="pre-link",
            status=OrchestratorJobStatus.AWAITING_APPROVAL,
            with_payload=True,
            with_links=False,
            with_images=False,
        )
        # 3. Complete article with internal links + generated webp images
        _, full_job_id = _seed_job_with_stage(
            container,
            slug="full-article",
            status=OrchestratorJobStatus.MEDIA_APPROVED,
            with_payload=True,
            with_links=True,
            with_images=True,
        )

        with TestClient(app) as client:
            for job_id, expect_link, expect_images in (
                (raw_job_id, False, False),
                (pre_link_job_id, False, False),
                (full_job_id, True, True),
            ):
                # DOCX export
                r_docx = client.get(f"/api/approvals/{job_id}/export?format=docx")
                assert r_docx.status_code == 200
                assert (
                    r_docx.headers["content-type"]
                    == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                )
                assert "attachment;" in r_docx.headers["content-disposition"]

                doc = Document(BytesIO(r_docx.content))
                full_text = "\n".join(p.text for p in doc.paragraphs)
                assert "Khóa học Marketing thực chiến 2026" in full_text
                assert "MEDIA PLACEHOLDER" not in full_text
                assert len(doc.tables) >= 2  # metadata card + comparison table

                xml_str = doc.element.xml
                if expect_link:
                    assert "w:hyperlink" in xml_str
                if expect_images:
                    assert len(doc.inline_shapes) == 2
                else:
                    assert len(doc.inline_shapes) == 0

                # PDF export
                r_pdf = client.get(f"/api/approvals/{job_id}/export?format=pdf")
                assert r_pdf.status_code == 200
                assert r_pdf.headers["content-type"] == "application/pdf"
                assert r_pdf.content.startswith(b"%PDF")
                reader = PdfReader(BytesIO(r_pdf.content))
                assert len(reader.pages) >= 1
                pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
                assert "Marketing" in pdf_text
                assert "MEDIA PLACEHOLDER" not in pdf_text
    finally:
        container.db.dispose()


def test_download_single_image_formats_and_zip_archive(isolated_env) -> None:
    settings, db, _service = isolated_env
    db.dispose()

    container = build_container(settings=settings)
    app = create_app(container=container)
    try:
        _, no_img_job_id = _seed_job_with_stage(
            container,
            slug="no-images",
            status=OrchestratorJobStatus.AWAITING_APPROVAL,
            with_payload=True,
            with_images=False,
        )
        _, full_job_id = _seed_job_with_stage(
            container,
            slug="with-images",
            status=OrchestratorJobStatus.MEDIA_APPROVED,
            with_payload=True,
            with_links=True,
            with_images=True,
        )

        with TestClient(app) as client:
            # No images yet -> 404 with clear Vietnamese message
            r_empty = client.get(f"/api/approvals/{no_img_job_id}/media/download-all")
            assert r_empty.status_code == 404

            # Single image download original (.webp)
            r_webp = client.get(
                f"/api/approvals/{full_job_id}/media/file/with-images-hero.webp?download=true"
            )
            assert r_webp.status_code == 200
            assert r_webp.headers["content-type"] == "image/webp"
            assert "attachment;" in r_webp.headers["content-disposition"]
            with Image.open(BytesIO(r_webp.content)) as im:
                assert im.format == "WEBP"

            # Single image download converted to PNG
            r_png = client.get(
                f"/api/approvals/{full_job_id}/media/file/with-images-hero.webp?download=true&format=png"
            )
            assert r_png.status_code == 200
            assert r_png.headers["content-type"] == "image/png"
            assert ".png" in r_png.headers["content-disposition"]
            with Image.open(BytesIO(r_png.content)) as im:
                assert im.format == "PNG"

            # Single image download converted to JPG
            r_jpg = client.get(
                f"/api/approvals/{full_job_id}/media/file/with-images-hero.webp?download=true&format=jpg"
            )
            assert r_jpg.status_code == 200
            assert r_jpg.headers["content-type"] == "image/jpeg"
            assert ".jpg" in r_jpg.headers["content-disposition"]
            with Image.open(BytesIO(r_jpg.content)) as im:
                assert im.format == "JPEG"

            # Bulk ZIP download (original)
            r_zip = client.get(f"/api/approvals/{full_job_id}/media/download-all")
            assert r_zip.status_code == 200
            assert r_zip.headers["content-type"] == "application/zip"
            with zipfile.ZipFile(BytesIO(r_zip.content)) as zf:
                names = sorted(zf.namelist())
                assert names == ["with-images-body.webp", "with-images-hero.webp"]

            # Bulk ZIP download (converted to PNG)
            r_zip_png = client.get(f"/api/approvals/{full_job_id}/media/download-all?format=png")
            assert r_zip_png.status_code == 200
            with zipfile.ZipFile(BytesIO(r_zip_png.content)) as zf:
                names = sorted(zf.namelist())
                assert names == ["with-images-body.png", "with-images-hero.png"]
                with Image.open(BytesIO(zf.read(names[0]))) as im:
                    assert im.format == "PNG"
    finally:
        container.db.dispose()
