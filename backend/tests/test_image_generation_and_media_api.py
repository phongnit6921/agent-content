"""Tests for Gemini/OpenAI ImageClient, AI image config persistence, and Approval Media APIs."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import pytest

from fastapi.testclient import TestClient
from PIL import Image

from src.api.deps import build_container
from src.api.server import create_app
from src.clients.image_client import ImageClient, optimize_to_webp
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
from src.core.media_library import SourceImage
from src.stages.content_common import (
    ARTIFACT_FINAL_PAYLOAD,
    ARTIFACT_HTML_EXPORT,
    ARTIFACT_MEDIA_MANIFEST,
    ARTIFACT_OPTIMIZED_ARTICLE,
    ARTICLES_SUBDIR,
)
from src.stages.stage11_media_assets import _inject_media_into_markdown
from src.stages.stage13_pre_qa_publish import convert_markdown_to_html
from src.utils.exporters import write_json_artifact


def _make_png_bytes(width: int = 1600, height: int = 900, color: tuple[int, int, int] = (13, 148, 136)) -> bytes:
    buf = BytesIO()
    img = Image.new("RGB", (width, height), color=color)
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_optimize_to_webp_resizes_and_preserves_aspect_ratio(tmp_path: Path) -> None:
    raw = _make_png_bytes(1600, 900)
    out = optimize_to_webp(raw, tmp_path / "hero.webp", max_width=1200, quality=82)
    assert out.is_file()
    with Image.open(out) as saved:
        assert saved.format == "WEBP"
        assert saved.size == (1200, 675)


def test_image_client_prefers_gemini_and_falls_back_to_openai(tmp_path: Path, monkeypatch) -> None:
    asset = MediaAsset(
        asset_id="asset_01",
        placement_heading="Chi phi noi soi",
        image_type="HERO",
        prompt_or_instruction="Clean medical clinic consultation photo",
        seo_filename="hero-test.webp",
        alt_text="Tu van chi phi noi soi",
    )
    png_bytes = _make_png_bytes(1280, 720)

    client = ImageClient(
        provider="gemini_imagen",
        gemini_api_key="AIza-fake-gemini",
        codex_api_key="sk-fake-openai",
        fallback_enabled=True,
    )

    monkeypatch.setattr(
        client,
        "_generate_gemini_imagen",
        lambda prompt: (_ for _ in ()).throw(RuntimeError("Gemini temporary quota error")),
    )
    monkeypatch.setattr(
        client,
        "_generate_openai_dalle",
        lambda prompt: (png_bytes, "gpt-image-1"),
    )

    saved, prov_used, model_used = client.generate_asset_with_meta(asset, tmp_path)
    assert saved.name == "hero-test.webp"
    assert saved.is_file()
    assert prov_used == "openai_dalle"
    assert model_used == "gpt-image-1"


def test_ai_config_persists_image_generation_settings(isolated_env) -> None:
    settings, db, _service = isolated_env
    db.dispose()

    container = build_container(settings=settings)
    app = create_app(container=container)
    try:
        with TestClient(app) as client:
            r = client.get("/api/ai-config")
            assert r.status_code == 200
            data = r.json()
            assert data["image_generation"]["mode"] == "generate"
            assert data["image_generation"]["provider"] == "gemini_imagen"
            assert "antigravity-nano-banana" in data["available_image_models"]["gemini_imagen"]
            assert "gemini-3.1-flash-image" in data["available_image_models"]["gemini_imagen"]

            upd = client.put(
                "/api/ai-config",
                json={
                    "image_generation": {
                        "mode": "placeholder",
                        "provider": "openai_dalle",
                        "gemini_model": "gemini-3-pro-image",
                        "openai_model": "gpt-image-1",
                        "fallback_enabled": False,
                    }
                },
            )
            assert upd.status_code == 200
            updated = upd.json()["image_generation"]
            assert updated["mode"] == "placeholder"
            assert updated["provider"] == "openai_dalle"
            assert updated["gemini_model"] == "gemini-3-pro-image"
            assert updated["fallback_enabled"] is False
    finally:
        container.close()


@pytest.mark.parametrize("source_kind", ["google_drive", "local"])
def test_approvals_media_generate_serve_upload_and_delete(isolated_env, monkeypatch, source_kind) -> None:
    settings, db, service = isolated_env
    proj = service.create_project(
        ProjectCreate(name="Tomec Test", slug="tomec-media", domain="https://tomec.vn")
    )
    db.dispose()

    container = build_container(settings=settings)
    slug = "noi-soi-dai-trang-test"
    article_dir = (
        container.project_service.project_workspace_dir(proj.slug)
        / ARTICLES_SUBDIR
        / slug
    )
    article_dir.mkdir(parents=True, exist_ok=True)

    assets = [
        MediaAsset(
            asset_id="hero-1",
            placement_heading="Tieu de bai viet",
            image_type="HERO",
            prompt_or_instruction="Modern clinic hero",
            seo_filename="noi-soi-hero.webp",
            alt_text="Anh bia noi soi",
            caption="Chu thich anh bia",
        ),
        MediaAsset(
            asset_id="real-1",
            placement_heading="Phong kham TOMEC",
            image_type="REAL_PHOTO_PLACEHOLDER",
            prompt_or_instruction="Chup anh thuc te phong noi soi",
            seo_filename="phong-noi-soi-real.webp",
            alt_text="Phong noi soi thuc te",
            caption="Phong noi soi",
        ),
    ]
    base_md = "# Tieu de bai viet\n\nNoi dung mo dau.\n\n## Phong kham TOMEC\n\nGioi thieu phong kham.\n"
    md_with_placeholders = _inject_media_into_markdown(base_md, assets)
    html_with_placeholders = convert_markdown_to_html(md_with_placeholders)

    meta = ArticleMetadata(
        seo_title="Noi soi dai trang test",
        meta_description="Mo ta test",
        url_slug=slug,
        focus_keyword="noi soi dai trang",
    )
    schema = SchemaBundle(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_1",
        slug=slug,
        metadata=meta,
    )
    pre_qa = PreQAReport(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_1",
        slug=slug,
        passed=True,
        word_count=1200,
        keyword_coverage=KeywordCoverage(main_kw_in_title=True, main_kw_in_h1=True),
    )
    payload = FinalArticlePayload(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_1",
        slug=slug,
        target_url=f"https://tomec.vn/{slug}/",
        metadata=meta,
        markdown_content=md_with_placeholders,
        html_content=html_with_placeholders,
        media_assets=assets,
        schema_bundle=schema,
        pre_qa_report=pre_qa,
    )
    manifest = MediaManifest(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_1",
        slug=slug,
        image_mode="placeholder",
        assets=assets,
    )
    (article_dir / ARTIFACT_OPTIMIZED_ARTICLE).write_text(md_with_placeholders, encoding="utf-8")
    (article_dir / ARTIFACT_HTML_EXPORT).write_text(html_with_placeholders, encoding="utf-8")
    write_json_artifact(manifest, article_dir / ARTIFACT_MEDIA_MANIFEST)
    write_json_artifact(payload, article_dir / ARTIFACT_FINAL_PAYLOAD)

    job = container.orchestrator.store.create_job(
        project_id=proj.id,
        source_type="ROADMAP_NEW",
        node_id="node_1",
        target_url=payload.target_url,
        slug=slug,
        metadata={"article_dir": str(article_dir)},
    )
    for st in (
        OrchestratorJobStatus.BRIEFING,
        OrchestratorJobStatus.BRIEF_READY,
        OrchestratorJobStatus.DRAFTING,
        OrchestratorJobStatus.QA_CHECKING,
        OrchestratorJobStatus.AWAITING_APPROVAL,
    ):
        container.orchestrator.store.transition_status(job.job_id, st)

    fake_png = _make_png_bytes(1400, 788)

    def _fake_build_image_client(**_kwargs):
        c = ImageClient(provider="gemini_imagen", gemini_api_key="fake")
        def generate(prompt, reference_paths):
            is_hero = prompt.startswith("Tạo ảnh đại diện kích thước 1200x630")
            assert len(reference_paths) == (2 if is_hero else 1)
            assert reference_paths[0].is_file()
            assert Image.open(reference_paths[0]).size == (1400, 788)
            if is_hero:
                assert reference_paths[-1].name == "logo.png"
                assert "- Logo Tomec nhỏ ở góc trên bên trái" in prompt
                assert "Bố cục đã chọn" not in prompt
            else:
                assert "ảnh thô" in prompt.lower()
            return fake_png, "gemini-3.1-flash-image"
        monkeypatch.setattr(c, "_generate_gemini_imagen", generate)
        def select(topic, candidates):
            assert "noi soi dai trang" in topic
            assert all(path.is_file() for _, path in candidates)
            return [next(fid for fid, _ in candidates if fid == first_id)]
        monkeypatch.setattr(c, "select_reference_ids", select)
        return c

    monkeypatch.setattr("src.api.routes.approvals.build_image_client", _fake_build_image_client)

    app = create_app(container=container)
    try:
        with TestClient(app) as client:
            # 0. Strict separation gate: before content is approved, media generation/upload/delete & CMS push are ALL blocked!
            blocked_gen = client.post(f"/api/approvals/{job.job_id}/media/generate", json={})
            assert blocked_gen.status_code == 400
            assert "duyệt nội dung" in blocked_gen.json()["detail"].lower()

            blocked_up = client.post(
                f"/api/approvals/{job.job_id}/media/real-1/upload",
                files={"file": ("clinic.png", fake_png, "image/png")},
            )
            assert blocked_up.status_code == 400

            blocked_push = client.post(f"/api/approvals/{job.job_id}/approve", json={"mode": "draft"})
            assert blocked_push.status_code == 400
            assert "duyệt nội dung" in blocked_push.json()["detail"].lower()

            # 1. Step 1 Gate: Approve content OK -> transitions AWAITING_APPROVAL -> AWAITING_MEDIA
            ok_content = client.post(f"/api/approvals/{job.job_id}/approve-content", json={})
            assert ok_content.status_code == 200, ok_content.text
            assert ok_content.json()["job"]["status"] == "AWAITING_MEDIA"

            # Before Step 2 (Internal Links) is applied, approve-media MUST be blocked!
            blocked_no_links = client.post(f"/api/approvals/{job.job_id}/approve-media", json={})
            assert blocked_no_links.status_code == 400
            assert "liên kết nội bộ" in blocked_no_links.json()["detail"].lower()

            # Mark Step 2 (Internal Links) completed
            container.orchestrator.store.update_metadata(job.job_id, {"internal_links_applied": True})

            # While required AI hero image is still missing, BOTH approve-media and CMS push MUST be blocked!
            blocked_media_ok = client.post(f"/api/approvals/{job.job_id}/approve-media", json={})
            assert blocked_media_ok.status_code == 400
            assert "Chưa tạo đủ ảnh" in blocked_media_ok.json()["detail"]

            blocked_push_media = client.post(f"/api/approvals/{job.job_id}/approve", json={"mode": "draft"})
            assert blocked_push_media.status_code == 400
            assert "AWAITING_MEDIA" in blocked_push_media.json()["detail"]

            # A missing source must fail before calling the image model.
            missing_source = client.post(f"/api/approvals/{job.job_id}/media/generate", json={}).json()
            assert missing_source["generated_count"] == 0
            assert "Google Drive" in missing_source["results"][0]["error"]
            library_url = f"/api/projects/{proj.id}/media-library"
            source_settings = {"drive_folder_url": "https://drive.google.com/drive/folders/test-folder", "illustration_count": 2}
            if source_kind == "local":
                local_folder = settings.repo_root / "raw-photo-source"
                local_folder.mkdir()
                (local_folder / "noi-soi.png").write_bytes(fake_png)
                (local_folder / "noi-soi-moi.png").write_bytes(fake_png)
                source_settings.update(source_type="local", local_folder_path=str(local_folder))
            assert client.put(library_url, json=source_settings).status_code == 200
            monkeypatch.setattr("src.core.media_library.list_drive_images", lambda _: [
                SourceImage(file_id="source-1", name="noi-soi.png", source_url="https://drive.google.com/file/d/source-1/view"),
                SourceImage(file_id="source-2", name="noi-soi-moi.png", source_url="https://drive.google.com/file/d/source-2/view"),
            ])
            monkeypatch.setattr("src.core.media_library.fetch_drive_image", lambda _: fake_png)
            assert client.post(library_url + "/sync").status_code == 200
            sources_by_name = {item["name"]: item for item in client.get(library_url).json()["images"]}
            first_id = sources_by_name["noi-soi.png"]["file_id"]
            second_id = sources_by_name["noi-soi-moi.png"]["file_id"]
            expected_source = str(local_folder / "noi-soi.png") if source_kind == "local" else "https://drive.google.com/file/d/source-1/view"
            assert client.post(library_url + "/logo", files={"file": ("logo.png", _make_png_bytes(200, 80, (255, 0, 0)), "image/png")}).status_code == 200
            # 2. Generate AI images with actual image references (auto-skips REAL_PHOTO_PLACEHOLDER).
            gen = client.post(f"/api/approvals/{job.job_id}/media/generate", json={"thumbnail_text": "Nội soi đại tràng"})
            assert gen.status_code == 200
            body = gen.json()
            assert body["generated_count"] == 1, body
            assert body["skipped_count"] == 1
            assert body["error_count"] == 0
            hero_asset = next(a for a in body["media_assets"] if a["asset_id"] == "hero-1")
            assert hero_asset["local_path"] == "assets/noi-soi-hero.webp"
            assert hero_asset["reference_image_ids"] == [first_id]
            assert hero_asset["reference_sources"] == [expected_source]
            assert len(hero_asset["reference_sha256"][0]) == 64
            with Image.open(article_dir / hero_asset["local_path"]) as thumbnail:
                assert thumbnail.size == (1200, 630)

            # 3. Serve generated image file
            img_resp = client.get(f"/api/approvals/{job.job_id}/media/file/noi-soi-hero.webp")
            assert img_resp.status_code == 200
            assert img_resp.headers["content-type"].startswith("image/webp")

            # 4. Verify HTML & payload updated with <img>
            detail = client.get(f"/api/approvals/{job.job_id}").json()
            assert 'src="assets/noi-soi-hero.webp"' in detail["payload"]["html_content"]

            # A failed regeneration in a partially successful batch keeps the old source provenance.
            def fail_hero_build(**kwargs):
                c = _fake_build_image_client(**kwargs)
                original = c.generate_asset_with_meta
                def generate(asset, output_dir, **kw):
                    if asset.image_type == "HERO":
                        raise RuntimeError("forced generation failure")
                    return original(asset, output_dir, **kw)
                monkeypatch.setattr(c, "generate_asset_with_meta", generate)
                return c
            monkeypatch.setattr("src.api.routes.approvals.build_image_client", fail_hero_build)
            partial = client.post(f"/api/approvals/{job.job_id}/media/generate", json={
                "force_regenerate": True, "include_real_photo_placeholder": True,
                "thumbnail_text": "Tiêu đề mới chưa tạo được",
                "reference_image_ids": {"hero-1": [second_id], "real-1": [first_id]},
            }).json()
            assert partial["generated_count"] == 1
            assert partial["error_count"] == 1
            saved_detail = client.get(f"/api/approvals/{job.job_id}").json()
            saved_hero = next(a for a in saved_detail["payload"]["media_assets"] if a["asset_id"] == "hero-1")
            assert saved_hero["thumbnail_text"] == "Nội soi đại tràng"
            assert saved_hero["reference_sources"] == hero_asset["reference_sources"]

            # 5. Step 2 Gate: Approve media OK -> transitions AWAITING_MEDIA -> MEDIA_APPROVED
            ok_media = client.post(f"/api/approvals/{job.job_id}/approve-media", json={})
            assert ok_media.status_code == 200, ok_media.text
            assert ok_media.json()["job"]["status"] == "MEDIA_APPROVED"

            # 6. Upload real photo for REAL_PHOTO_PLACEHOLDER -> automatically reverts MEDIA_APPROVED -> AWAITING_MEDIA
            up = client.post(
                f"/api/approvals/{job.job_id}/media/real-1/upload",
                files={"file": ("clinic.png", fake_png, "image/png")},
            )
            assert up.status_code == 200
            assert up.json()["asset"]["local_path"] == "assets/phong-noi-soi-real.webp"
            assert (article_dir / "assets" / "phong-noi-soi-real.webp").is_file()
            after_up = client.get(f"/api/approvals/{job.job_id}").json()
            assert after_up["job"]["status"] == "AWAITING_MEDIA"

            # 7. Delete local photo reverts cleanly
            rem = client.delete(f"/api/approvals/{job.job_id}/media/real-1")
            assert rem.status_code == 200
            assert rem.json()["asset"]["local_path"] is None
            assert not (article_dir / "assets" / "phong-noi-soi-real.webp").exists()

            # 8. Reopen content review locks media again until content is re-approved
            reopen = client.post(f"/api/approvals/{job.job_id}/reopen-content", json={"notes": "Sửa lại mở bài"})
            assert reopen.status_code == 200
            assert reopen.json()["status"] == "AWAITING_APPROVAL"
            blocked_again = client.post(f"/api/approvals/{job.job_id}/media/generate", json={})
            assert blocked_again.status_code == 400
    finally:
        container.close()


def test_live_image_model_discovery_and_sorting(isolated_env, monkeypatch) -> None:
    from types import SimpleNamespace
    from src.api.routes import ai_config as ai_config_route
    from src.clients.providers.codex_provider import CodexProvider
    from src.clients.providers.gemini_provider import GeminiProvider

    # 1. GeminiProvider.list_models separates & sorts live image models (newest first)
    g_prov = GeminiProvider(api_key="AIza-test", auth_mode="api_key")
    fake_gemini_models = [
        SimpleNamespace(name="models/gemini-3.8-flash", supported_actions=["generateContent"]),
        SimpleNamespace(name="models/gemini-embedding-001", supported_actions=["embedContent"]),
        SimpleNamespace(name="models/gemini-2.5-flash-image", supported_actions=["generateContent"]),
        SimpleNamespace(name="models/gemini-nano-banana-2.1", supported_actions=["generateContent"]),
        SimpleNamespace(name="models/gemini-nano-banana-3", supported_actions=["generateContent"]),
        SimpleNamespace(name="models/gemini-nano-banana-4", supported_actions=["generateContent"]),
        SimpleNamespace(name="models/gemini-3.1-flash-image-preview", supported_actions=["generateContent"]),
        SimpleNamespace(name="models/veo-3.0-generate", supported_actions=["predict"]),
    ]
    fake_g_client = SimpleNamespace(models=SimpleNamespace(list=lambda: fake_gemini_models))
    monkeypatch.setattr(g_prov, "_require_live_client", lambda: fake_g_client)

    g_discovered = g_prov.list_models()
    assert g_discovered["chat"] == ["gemini-3.8-flash"]
    assert g_discovered["embedding"] == ["gemini-embedding-001"]
    assert g_discovered["image"][:3] == [
        "gemini-nano-banana-4",
        "gemini-nano-banana-3",
        "gemini-nano-banana-2.1",
    ]
    assert "veo-3.0-generate" not in g_discovered["image"]

    # 2. CodexProvider.list_models separates & sorts live OpenAI image models (newest first)
    c_prov = CodexProvider(api_key="sk-test", auth_mode="api_key")
    fake_openai_models = [
        SimpleNamespace(id="gpt-5.4"),
        SimpleNamespace(id="text-embedding-3-small"),
        SimpleNamespace(id="gpt-image-1.5"),
        SimpleNamespace(id="gpt-image-2.6-flare"),
        SimpleNamespace(id="gpt-image-2.6-sunburst"),
        SimpleNamespace(id="gpt-image-3-sunburst"),
        SimpleNamespace(id="gpt-image-2.6-sunburst-2026-10-01"),
        SimpleNamespace(id="sora-2"),
    ]
    fake_c_client = SimpleNamespace(
        models=SimpleNamespace(list=lambda: SimpleNamespace(data=fake_openai_models))
    )
    monkeypatch.setattr(c_prov, "_require_live_client", lambda: fake_c_client)

    c_discovered = c_prov.list_models()
    assert c_discovered["chat"] == ["gpt-5.4"]
    assert c_discovered["embedding"] == ["text-embedding-3-small"]
    assert c_discovered["image"] == [
        "gpt-image-3-sunburst",
        "gpt-image-2.6-sunburst",
        "gpt-image-2.6-flare",
        "gpt-image-1.5",
    ]

    # 3. /api/ai-config/discover-models surfaces live image models and persists custom IDs
    settings, db, _service = isolated_env
    db.dispose()
    ai_config_route._LIVE_MODEL_CACHE.clear()
    container = build_container(settings=settings)
    app = create_app(container=container)
    try:
        monkeypatch.setattr(container.ai_router.providers["gemini"], "list_models", lambda: g_discovered)
        monkeypatch.setattr(container.ai_router.providers["codex"], "list_models", lambda: c_discovered)
        with TestClient(app) as client:
            disc = client.post("/api/ai-config/discover-models", json={})
            assert disc.status_code == 200
            body = disc.json()
            assert "gemini-nano-banana-4" in body["available_image_models"]["gemini_imagen"]
            assert body["available_image_models"]["openai_dalle"][0] == "gpt-image-3-sunburst"
            assert body["providers"]["gemini"]["image"][0] == "gemini-nano-banana-4"
            assert body["providers"]["codex"]["image"][0] == "gpt-image-3-sunburst"

            cfg = client.get("/api/ai-config").json()
            assert cfg["live_image_models_source"]["gemini_imagen"] == "live"
            assert cfg["live_image_models_source"]["openai_dalle"] == "live"
            assert "gemini-nano-banana-4" in cfg["available_image_models"]["gemini_imagen"]
            assert "gpt-image-3-sunburst" in cfg["available_image_models"]["openai_dalle"]
            assert "imagen-3.0-generate-002" not in cfg["available_image_models"]["gemini_imagen"]
            assert "dall-e-3" not in cfg["available_image_models"]["openai_dalle"]

            # Save custom image models
            upd = client.put(
                "/api/ai-config",
                json={
                    "image_generation": {
                        "gemini_model": "gemini-nano-banana-4",
                        "openai_model": "gpt-image-3-sunburst",
                    }
                },
            )
            assert upd.status_code == 200
            assert upd.json()["image_generation"]["gemini_model"] == "gemini-nano-banana-4"
            assert upd.json()["image_generation"]["openai_model"] == "gpt-image-3-sunburst"
    finally:
        ai_config_route._LIVE_MODEL_CACHE.clear()
        container.close()


def test_media_approval_requires_hero_and_one_illustration_and_strips_skipped_traces(
    isolated_env,
) -> None:
    """HERO is mandatory, >=1 illustration is enough (skipping extra slots), and skipped images leave zero trace."""
    import json
    import httpx
    import respx
    from docx import Document
    from src.clients.cms_wordpress import WordPressCMSAdapter
    from src.models.project import ProjectConnectorUpsert

    settings, db, _service = isolated_env
    db.dispose()
    container = build_container(settings=settings)
    proj = container.project_service.create_project(
        ProjectCreate(
            slug="tomec-partial-media",
            name="TOMEC Partial Media",
            domain="https://tomec.vn",
        )
    )
    container.project_service.upsert_connector_config(
        proj.id,
        "wordpress",
        ProjectConnectorUpsert(
            mode="direct_api",
            config={"site_url": "https://tomec.vn", "seo_plugin": "rankmath"},
            credentials={"username": "editor", "app_password": "secret"},
        ),
    )
    slug = "chi-phi-kham-suc-khoe-tong-quat"
    ws = container.project_service.project_workspace_dir(proj.slug)
    article_dir = ws / ARTICLES_SUBDIR / slug
    article_dir.mkdir(parents=True, exist_ok=True)

    assets = [
        MediaAsset(
            asset_id="asset_01",
            placement_heading="Chi phí khám sức khỏe tổng quát ở Hà Nội bao nhiêu tiền?",
            image_type="HERO",
            prompt_or_instruction="Ảnh đại diện chi phí khám",
            seo_filename="chi-phi-anh-dai-dien.webp",
            alt_text="Minh họa: Chi phí khám sức khỏe tổng quát ở Hà Nội bao nhiêu tiền?",
        ),
        MediaAsset(
            asset_id="asset_02",
            placement_heading="Chi phí khám sức khỏe tổng quát ở Hà Nội hiện nay là bao nhiêu?",
            image_type="DIAGRAM",
            prompt_or_instruction="Infographic bảng chi phí khám",
            seo_filename="chi-phi-infographic-1.webp",
            alt_text="Infographic: Chi phí khám sức khỏe tổng quát ở Hà Nội hiện nay là bao nhiêu?",
        ),
        MediaAsset(
            asset_id="asset_03",
            placement_heading="Những yếu tố nào quyết định giá dịch vụ khám sức khỏe tổng quát?",
            image_type="ILLUSTRATION",
            prompt_or_instruction="Hướng dẫn chụp ảnh phòng khám thực tế",
            seo_filename="chi-phi-minh-hoa-2.webp",
            alt_text="Minh họa: Những yếu tố nào quyết định giá dịch vụ khám sức khỏe tổng quát?",
            caption="Chú thích ảnh bị bỏ qua",
        ),
    ]
    base_md = (
        "# Chi phí khám sức khỏe tổng quát ở Hà Nội bao nhiêu tiền?\n\n"
        "Khám sức khỏe tổng quát tại Hà Nội dao động từ 1.500.000 đến 5.000.000 VNĐ.\n\n"
        "## Chi phí khám sức khỏe tổng quát ở Hà Nội hiện nay là bao nhiêu?\n\n"
        "Mức giá phụ thuộc vào gói cơ bản hay chuyên sâu.\n\n"
        "## Những yếu tố nào quyết định giá dịch vụ khám sức khỏe tổng quát?\n\n"
        "Số lượng danh mục xét nghiệm và thiết bị chẩn đoán ảnh hưởng trực tiếp tới chi phí.\n"
    )
    # Seed legacy placeholder markdown blocks (simulating an article created before the zero-trace change)
    legacy_md_with_placeholders = _inject_media_into_markdown(
        base_md, assets, include_placeholders=True
    )
    assert "MEDIA PLACEHOLDER" in legacy_md_with_placeholders
    assert "chi-phi-minh-hoa-2.webp" in legacy_md_with_placeholders

    html_initial = convert_markdown_to_html(legacy_md_with_placeholders, project_domain="https://tomec.vn")
    meta = ArticleMetadata(
        seo_title="Chi phí khám sức khỏe tổng quát ở Hà Nội bao nhiêu tiền?",
        meta_description="Cập nhật bảng giá khám sức khỏe tổng quát tại Hà Nội.",
        url_slug=slug,
        focus_keyword="chi phí khám sức khỏe tổng quát",
    )
    schema = SchemaBundle(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_partial",
        slug=slug,
        metadata=meta,
        json_ld_schemas=[
            {
                "@context": "https://schema.org",
                "@type": "Article",
                "headline": meta.seo_title,
                "description": meta.meta_description,
            }
        ],
    )
    pre_qa = PreQAReport(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_partial",
        slug=slug,
        passed=True,
        word_count=1500,
        keyword_coverage=KeywordCoverage(main_kw_in_title=True, main_kw_in_h1=True),
    )
    payload = FinalArticlePayload(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_partial",
        slug=slug,
        target_url=f"https://tomec.vn/{slug}/",
        metadata=meta,
        markdown_content=legacy_md_with_placeholders,
        html_content=html_initial,
        media_assets=assets,
        schema_bundle=schema,
        pre_qa_report=pre_qa,
    )
    manifest = MediaManifest(
        project_id=proj.id,
        project_slug=proj.slug,
        node_id="node_partial",
        slug=slug,
        image_mode="placeholder",
        assets=assets,
    )
    (article_dir / ARTIFACT_OPTIMIZED_ARTICLE).write_text(legacy_md_with_placeholders, encoding="utf-8")
    (article_dir / ARTIFACT_HTML_EXPORT).write_text(html_initial, encoding="utf-8")
    write_json_artifact(manifest, article_dir / ARTIFACT_MEDIA_MANIFEST)
    write_json_artifact(payload, article_dir / ARTIFACT_FINAL_PAYLOAD)

    job = container.orchestrator.store.create_job(
        project_id=proj.id,
        source_type="ROADMAP_NEW",
        node_id="node_partial",
        target_url=payload.target_url,
        slug=slug,
        metadata={"article_dir": str(article_dir), "internal_links_applied": True},
    )
    for st in (
        OrchestratorJobStatus.BRIEFING,
        OrchestratorJobStatus.BRIEF_READY,
        OrchestratorJobStatus.DRAFTING,
        OrchestratorJobStatus.QA_CHECKING,
        OrchestratorJobStatus.AWAITING_APPROVAL,
        OrchestratorJobStatus.AWAITING_MEDIA,
    ):
        container.orchestrator.store.transition_status(job.job_id, st)

    fake_png = _make_png_bytes(1200, 630)
    app = create_app(container=container)
    try:
        with TestClient(app) as client:
            # 1. Missing both HERO and illustrations -> blocked (missing HERO)
            r0 = client.post(f"/api/approvals/{job.job_id}/approve-media", json={})
            assert r0.status_code == 400
            assert "ảnh đại diện" in r0.json()["detail"].lower()

            # 2. Upload ONLY 1 illustration (still missing HERO) -> still blocked!
            up_diag = client.post(
                f"/api/approvals/{job.job_id}/media/asset_02/upload",
                files={"file": ("diag.png", fake_png, "image/png")},
            )
            assert up_diag.status_code == 200
            r_no_hero = client.post(f"/api/approvals/{job.job_id}/approve-media", json={})
            assert r_no_hero.status_code == 400
            assert "ảnh đại diện" in r_no_hero.json()["detail"].lower()

            # 3. Delete illustration and upload ONLY HERO (0 illustrations) -> blocked!
            assert client.delete(f"/api/approvals/{job.job_id}/media/asset_02").status_code == 200
            up_hero = client.post(
                f"/api/approvals/{job.job_id}/media/asset_01/upload",
                files={"file": ("hero.png", fake_png, "image/png")},
            )
            assert up_hero.status_code == 200
            r_no_illus = client.post(f"/api/approvals/{job.job_id}/approve-media", json={})
            assert r_no_illus.status_code == 400
            assert "tối thiểu 1 ảnh minh họa" in r_no_illus.json()["detail"].lower()

            # 4. Upload 1 of 2 illustrations (HERO + DIAGRAM ready; ILLUSTRATION asset_03 skipped!)
            up_diag2 = client.post(
                f"/api/approvals/{job.job_id}/media/asset_02/upload",
                files={"file": ("diag2.png", fake_png, "image/png")},
            )
            assert up_diag2.status_code == 200

            # Queue reports media_hero_ready=True & media_min_ready=True even though 2/3 images exist
            queue_items = client.get(f"/api/approvals?project_id={proj.id}").json()
            q_item = next(i for i in queue_items if i["job"]["job_id"] == job.job_id)
            assert q_item["media_ready_count"] == 2
            assert q_item["media_total_count"] == 3
            assert q_item["media_hero_ready"] is True
            assert q_item["media_min_ready"] is True

            # Approve media MUST succeed with HERO + 1/2 illustrations!
            ok_approve = client.post(f"/api/approvals/{job.job_id}/approve-media", json={})
            assert ok_approve.status_code == 200, ok_approve.text
            assert ok_approve.json()["job"]["status"] == "MEDIA_APPROVED"

            # Verify ZERO trace of skipped asset_03 in saved Markdown, HTML, and final_payload.json
            saved_md = (article_dir / ARTIFACT_OPTIMIZED_ARTICLE).read_text(encoding="utf-8")
            saved_html = (article_dir / ARTIFACT_HTML_EXPORT).read_text(encoding="utf-8")
            saved_payload = json.loads((article_dir / ARTIFACT_FINAL_PAYLOAD).read_text(encoding="utf-8"))

            for text_blob in (
                saved_md,
                saved_html,
                saved_payload["markdown_content"],
                saved_payload["html_content"],
            ):
                assert "chi-phi-anh-dai-dien.webp" in text_blob
                assert "chi-phi-infographic-1.webp" in text_blob
                assert "chi-phi-minh-hoa-2.webp" not in text_blob
                assert "MEDIA PLACEHOLDER" not in text_blob
                assert "Hướng dẫn Design" not in text_blob
                assert "Chú thích ảnh bị bỏ qua" not in text_blob
                assert "Minh họa: Những yếu tố nào quyết định giá dịch vụ khám sức khỏe tổng quát?" not in text_blob

            # Verify DOCX export also has ZERO trace of skipped image
            docx_resp = client.get(f"/api/approvals/{job.job_id}/export?format=docx")
            assert docx_resp.status_code == 200
            doc = Document(BytesIO(docx_resp.content))
            docx_text = "\n".join(p.text for p in doc.paragraphs)
            assert "[Hình ảnh:" not in docx_text
            assert "chi-phi-minh-hoa-2" not in docx_text
            assert "Chú thích ảnh bị bỏ qua" not in docx_text
            assert "MEDIA PLACEHOLDER" not in docx_text

            # Verify WordPress Draft Push uploads ONLY the 2 created images & sends ZERO trace of skipped image
            uploaded_filenames: list[str] = []
            pushed_wp_body: dict[str, object] = {}

            def _media_handler(request: httpx.Request) -> httpx.Response:
                cd = request.headers.get("Content-Disposition", "")
                idx = len(uploaded_filenames) + 1
                fname = "chi-phi-anh-dai-dien.webp" if "anh-dai-dien" in cd else "chi-phi-infographic-1.webp"
                uploaded_filenames.append(fname)
                return httpx.Response(
                    201,
                    json={
                        "id": 900 + idx,
                        "source_url": f"https://tomec.vn/wp-content/uploads/2026/12/{fname}",
                    },
                )

            def _post_handler(request: httpx.Request) -> httpx.Response:
                pushed_wp_body.update(json.loads(request.content.decode("utf-8")))
                return httpx.Response(
                    201,
                    json={
                        "id": 777,
                        "status": "draft",
                        "slug": slug,
                        "link": f"https://tomec.vn/{slug}/",
                    },
                )

            with respx.mock(assert_all_called=True) as mock_wp:
                mock_wp.post("https://tomec.vn/wp-json/wp/v2/media").mock(side_effect=_media_handler)
                mock_wp.post(url__regex=r"https://tomec\.vn/wp-json/wp/v2/media/\d+").mock(
                    return_value=httpx.Response(200, json={"id": 901})
                )
                mock_wp.post("https://tomec.vn/wp-json/wp/v2/posts").mock(side_effect=_post_handler)
                wp_resp = client.post(f"/api/approvals/{job.job_id}/approve", json={"mode": "draft"})
                assert wp_resp.status_code == 200, wp_resp.text
                assert wp_resp.json()["job"]["status"] == "CMS_DRAFT_PUSHED"

            assert len(uploaded_filenames) == 2
            assert pushed_wp_body.get("featured_media") == 901
            wp_content = str(pushed_wp_body.get("content") or "")
            assert "https://tomec.vn/wp-content/uploads/2026/12/chi-phi-anh-dai-dien.webp" in wp_content
            assert "https://tomec.vn/wp-content/uploads/2026/12/chi-phi-infographic-1.webp" in wp_content
            assert "chi-phi-minh-hoa-2" not in wp_content
            assert "assets/" not in wp_content
            assert "MEDIA PLACEHOLDER" not in wp_content
            assert "Chú thích ảnh bị bỏ qua" not in wp_content

            # Defense-in-depth: WordPressCMSAdapter strips orphaned local <img> + caption/figure even if present
            dirty_html = (
                '<p>Đoạn mở bài.</p>'
                '<p><img src="assets/chi-phi-anh-dai-dien.webp" alt="Hero" /></p>'
                '<p><img src="assets/missing-skipped.webp" alt="Skipped" /><em>Chú thích ảnh lỗi</em></p>'
                '<figure><img src="assets/missing-fig.webp" alt="Fig" /><figcaption>Caption lỗi</figcaption></figure>'
                '<p>Đoạn kết.</p>'
            )
            cleaned_wp = WordPressCMSAdapter._rewrite_html_media_urls(
                dirty_html,
                {"assets/chi-phi-anh-dai-dien.webp": ("https://tomec.vn/wp-content/uploads/hero.webp", "Hero")},
            )
            assert "https://tomec.vn/wp-content/uploads/hero.webp" in cleaned_wp
            assert "missing-skipped.webp" not in cleaned_wp
            assert "Chú thích ảnh lỗi" not in cleaned_wp
            assert "missing-fig.webp" not in cleaned_wp
            assert "Caption lỗi" not in cleaned_wp
            assert "Đoạn mở bài." in cleaned_wp and "Đoạn kết." in cleaned_wp
    finally:
        container.close()
