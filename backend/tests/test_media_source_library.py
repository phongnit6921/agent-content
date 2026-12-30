"""Source bytes, Vietnamese prompts, thumbnail composition and project isolation."""
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from src.api.deps import build_container
from src.api.server import create_app
from src.clients.image_client import ImageClient, compose_thumbnail, _build_enriched_prompt
from src.core.exceptions import ConnectorError
from src.core.media_library import (
    MediaLibraryConfig, SourceImage, canonical_folder_url, fetch_drive_image,
    list_drive_images, load_library, prepare_asset_inputs, save_library, source_image_path,
    sync_library, reference_candidates,
)
from src.models.article import MediaAsset
from src.stages.stage11_media_assets import plan_media_assets_for_markdown, thumbnail_headline


def png(color=(20, 110, 180), size=(640, 360)):
    output = BytesIO()
    Image.new("RGB", size, color).save(output, "PNG")
    return output.getvalue()


def asset(kind="ILLUSTRATION"):
    return MediaAsset(asset_id="a", placement_heading="Nội soi đại tràng", image_type=kind,
                      prompt_or_instruction="Tạo ảnh theo nguồn tham chiếu.", seo_filename="noi-soi.webp",
                      alt_text="Nội soi", thumbnail_text="Nội soi đại tràng")


@pytest.mark.parametrize("count", [1, 2, 3])
def test_plan_is_vietnamese_and_has_two_categories(count):
    images = plan_media_assets_for_markdown(
        slug="noi-soi", main_keyword="Nội soi đại tràng",
        article_markdown="# Nội soi đại tràng: Những điều cần biết\n## Chuẩn bị\n## Quy trình\n## Chi phí\n## Kết luận\n",
        illustration_count=count,
        image_style_lock="Editorial photography, no text", image_negative_prompt="no letters",
    )
    assert len(images) == max(2, count) + 1
    assert images[0].image_type == "HERO"
    assert images[0].thumbnail_text == "Nội soi đại tràng: Những điều cần biết"
    assert any(image.image_type == "DIAGRAM" for image in images[1:])
    assert any(image.image_type == "ILLUSTRATION" for image in images[1:])
    assert all(image.placement_heading != "Kết luận" for image in images)
    assert all("Editorial" not in _build_enriched_prompt(image) for image in images)
    assert "1200x630" in _build_enriched_prompt(images[0])
    assert "no text overlay" not in _build_enriched_prompt(images[0])


def test_thumbnail_headline_preserves_standard_numbers_and_single_clause_titles():
    assert thumbnail_headline("Xét nghiệm chuẩn ISO 15189:2022") == "Xét nghiệm chuẩn ISO 15189:2022"
    assert (
        thumbnail_headline("Xét nghiệm đánh giá chức năng thận gồm những gì? Cách đọc chỉ số")
        == "Xét nghiệm đánh giá chức năng thận"
    )
    assert (
        thumbnail_headline("Tầm soát ung thư sớm: Quy trình, chi phí và lưu ý quan trọng")
        == "Tầm soát ung thư sớm"
    )
    long_title = "Dịch vụ lấy mẫu xét nghiệm tận nơi và tổ chức khám sức khỏe lưu động tại doanh nghiệp"
    assert thumbnail_headline(long_title, long_title) == long_title


def test_long_article_slug_keeps_distinct_short_image_filenames():
    images = plan_media_assets_for_markdown(
        slug="dich-vu-lay-mau-xet-nghiem-tan-noi-va-to-chuc-kham-suc-khoe-luu-dong-tai-doanh-nghiep",
        main_keyword="Lấy mẫu tận nơi", article_markdown="# Lấy mẫu tận nơi\n## Quy trình\n## Chuẩn bị\n## Chi phí\n", illustration_count=3,
    )
    assert len({image.seo_filename for image in images}) == 4
    assert all(len(image.seo_filename) <= 77 for image in images)


@pytest.mark.parametrize("url", ["http://drive.google.com/drive/folders/abc", "https://evil.test/drive/folders/abc", "https://drive.google.com/file/d/abc/view", "https://drive.google.com@evil.test/drive/folders/abc"])
def test_rejects_non_folder_urls(url):
    with pytest.raises(ValueError):
        canonical_folder_url(url)


def test_public_drive_listing_is_bounded_and_filters_non_images(monkeypatch):
    def run(args, **kwargs):
        assert kwargs["timeout"] == 45
        assert "use_cookies=False" in args[2]
        assert "remaining_ok=False" in args[2]
        assert args[3] == "https://drive.google.com/drive/folders/abc"
        return SimpleNamespace(returncode=0, stdout=json.dumps([
            {"id": "photo-1", "path": "Nội soi/Ảnh máy.JPG"},
            {"id": "doc-1", "path": "Nội dung.pdf"},
            {"id": "photo-1", "path": "duplicate.JPG"},
        ]))
    monkeypatch.setattr("src.core.media_library.subprocess.run", run)
    items = list_drive_images("https://drive.google.com/drive/folders/abc?usp=sharing")
    assert len(items) == 1
    assert items[0].file_id == "photo-1"


def test_source_must_belong_to_project_and_be_an_image(tmp_path, monkeypatch):
    config = MediaLibraryConfig(drive_folder_url="https://drive.google.com/drive/folders/abc",
        images=[SourceImage(file_id="photo-1", name="Nội soi.png", source_url="https://drive.google.com/file/d/photo-1/view")])
    save_library(tmp_path, config)
    monkeypatch.setattr("src.core.media_library.fetch_drive_image", lambda _: png())
    with pytest.raises(ValueError, match="không thuộc"):
        source_image_path(tmp_path, "foreign-image")
    paths, logo = prepare_asset_inputs(tmp_path, asset(), ["photo-1"])
    assert paths[0].read_bytes() == png()
    assert logo is None
    with pytest.raises(ValueError, match="logo gốc"):
        prepare_asset_inputs(tmp_path, asset("HERO"), ["photo-1"])
    paths, _ = prepare_asset_inputs(tmp_path, asset(), [])
    assert paths[0].is_file()  # Empty selection means automatic, not an error.
    monkeypatch.setattr("src.core.media_library.list_drive_images", lambda _: config.images)
    sync_library(tmp_path)
    assert not paths[0].exists()  # Refresh same ID after its owner changes the image.


def test_download_rejects_html_and_oversize(monkeypatch):
    real_client = httpx.Client
    for payload in (b"<html>Please sign in</html>", b"x" * 1025):
        monkeypatch.setattr("src.core.media_library.MAX_IMAGE_BYTES", 1024)
        transport = httpx.MockTransport(lambda req: httpx.Response(200, content=payload))
        monkeypatch.setattr("src.core.media_library.httpx.Client", lambda **kw: real_client(transport=transport, **kw))
        with pytest.raises(ConnectorError):
            fetch_drive_image("photo-1")


def test_thumbnail_has_exact_canvas_and_original_logo(tmp_path):
    logo = tmp_path / "logo.png"
    logo.write_bytes(png((255, 0, 0), (200, 80)))
    raw = compose_thumbnail(png(), text="Khám sức khỏe định kỳ cho doanh nghiệp", logo_path=logo)
    with Image.open(BytesIO(raw)) as image:
        assert image.size == (1200, 628)
        assert image.getpixel((50, 40)) == (255, 0, 0)
        assert image.getpixel((1100, 400)) == (20, 110, 180)
    with pytest.raises(ConnectorError):
        compose_thumbnail(png(), text="", logo_path=logo)


def test_thumbnail_transparent_logo_has_no_white_box_on_light_right_layout(tmp_path):
    # Transparent logo with a centered red mark
    logo_img = Image.new("RGBA", (160, 60), (0, 0, 0, 0))
    for lx in range(60, 100):
        for ly in range(15, 45):
            logo_img.putpixel((lx, ly), (220, 30, 30, 255))
    logo = tmp_path / "logo.png"
    buf = BytesIO()
    logo_img.save(buf, format="PNG")
    logo.write_bytes(buf.getvalue())
    # Light gray-blue background (luma > 180) with layout="right"
    bg_color = (200, 210, 220)
    raw = compose_thumbnail(
        png(bg_color),
        text="Xét nghiệm đánh giá chức năng thận",
        logo_path=logo,
        layout="right",
    )
    with Image.open(BytesIO(raw)) as image:
        assert image.size == (1200, 628)
        # Pixel just outside the cropped logo must stay original background, not white badge
        assert image.getpixel((30, 26)) == bg_color


def test_provider_fallback_keeps_reference_pixels(tmp_path, monkeypatch):
    reference = tmp_path / "source.png"
    reference.write_bytes(png())
    client = ImageClient(gemini_api_key="fake", codex_api_key="fake")
    calls = []
    def primary(prompt, reference_paths):
        calls.append(reference_paths)
        raise RuntimeError("temporary error")
    def fallback(prompt, reference_paths):
        calls.append(reference_paths)
        assert reference_paths[0].read_bytes() == png()
        return png(), "gpt-image-1"
    monkeypatch.setattr(client, "_generate_gemini_imagen", primary)
    monkeypatch.setattr(client, "_generate_openai_dalle", fallback)
    _, provider, _ = client.generate_asset_with_meta(asset(), tmp_path / "out", reference_paths=[reference])
    assert provider == "openai_dalle"
    assert calls == [[reference], [reference]]


def test_gemini_sdk_receives_actual_image_parts(tmp_path, monkeypatch):
    from google import genai
    reference = tmp_path / "source.png"
    reference.write_bytes(png())
    received = {}
    def generate_content(**kwargs):
        received.update(kwargs)
        return SimpleNamespace(parts=[SimpleNamespace(inline_data=SimpleNamespace(data=png()))])
    monkeypatch.setattr(genai, "Client", lambda **kw: SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    client = ImageClient(gemini_api_key="fake")
    assert client._generate_gemini_single_model("gemini-3.1-flash-image", "Tạo ảnh theo nguồn", [reference]) == png()
    assert received["contents"][1].inline_data.data == png()
    assert received["contents"][1].inline_data.mime_type == "image/png"
    assert received["config"].image_config is None  # Body image ratio is unconstrained.
    client._generate_gemini_single_model("gemini-3.1-flash-image", "Ảnh đại diện 1200 × 630", [reference])
    assert received["config"].image_config.aspect_ratio == "16:9"
    with pytest.raises(ConnectorError, match="không hỗ trợ ảnh tham chiếu"):
        client._generate_gemini_single_model("imagen-4", "Tạo ảnh", [reference])


def test_openai_sdk_uses_edit_with_image_inputs(tmp_path, monkeypatch):
    import openai
    reference = tmp_path / "source.png"
    reference.write_bytes(png())
    received = {}
    def edit(**kwargs):
        received.update(kwargs)
        return SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(png()).decode())])
    monkeypatch.setattr(openai, "OpenAI", lambda **kw: SimpleNamespace(images=SimpleNamespace(edit=edit)))
    client = ImageClient(codex_api_key="fake")
    assert client._generate_openai_dalle("Tạo ảnh theo nguồn", [reference])[0] == png()
    assert received["image"][0] == ("source.png", png(), "image/png")
    assert received["size"] == "auto"


def test_auto_selection_reads_pixels_ignores_stale_ids_and_validates_result(tmp_path, monkeypatch):
    config = MediaLibraryConfig(drive_folder_url="https://drive.google.com/drive/folders/abc", images=[
        SourceImage(file_id=f"photo-{n}", name=f"DSC{n:04}.jpg", source_url=f"https://drive.google.com/file/d/photo-{n}/view")
        for n in range(3)
    ])
    save_library(tmp_path, config)
    monkeypatch.setattr("src.core.media_library.fetch_drive_image", lambda _: png())
    item = asset()
    item.reference_image_ids = ["stale-source"]
    def select(topic, candidates):
        assert "Nội soi" in topic and "Chuẩn bị" in topic
        assert all(Image.open(path).size == (640, 360) for _, path in candidates)
        assert "photo-0" not in {fid for fid, _ in candidates}
        return ["photo-2"]
    paths, _ = prepare_asset_inputs(tmp_path, item, [], selector=select,
                                  article_context="Chuẩn bị nội soi", exclude_ids={"photo-0"})
    assert item.reference_image_ids == ["photo-2"]
    assert item.reference_sha256 and paths[0].name == "source-photo-2.png"
    with pytest.raises(ValueError, match="chưa chọn được"):
        prepare_asset_inputs(tmp_path, asset(), selector=lambda *_: ["foreign-id"])
    # Body images gracefully fall back to reference-free generation when no library photo matches the topic.
    fallback_item = asset("ILLUSTRATION")
    fallback_item.reference_image_ids = ["stale-source"]
    fallback_paths, _ = prepare_asset_inputs(tmp_path, fallback_item, selector=lambda *_: [])
    assert fallback_paths == []
    assert fallback_item.reference_image_ids == []
    assert fallback_item.reference_sources == []
    assert fallback_item.reference_sha256 == []
    # A matching source is optional; the original logo remains required.
    (tmp_path / "media_library" / "logo.png").write_bytes(png((255, 0, 0), (120, 40)))
    config.logo_filename = "logo.png"
    save_library(tmp_path, config)
    paths, logo = prepare_asset_inputs(tmp_path, asset("HERO"), selector=lambda *_: [])
    assert paths == []
    assert logo and logo.name == "logo.png"


def test_candidate_search_uses_folder_context_and_keeps_diverse_camera_images():
    config = MediaLibraryConfig(images=[
        SourceImage(file_id=f"id-{n}", name=f"{folder}/DSC{n:04}.jpg", source_url="")
        for n, folder in enumerate(["Sảnh"] * 30 + ["Xét nghiệm Cobas"] * 30 + ["Khám sức khỏe cho người đi làm"] * 30)
    ])
    chosen = reference_candidates(config, "Dịch vụ lấy mẫu tận nơi và khám lưu động tại doanh nghiệp")
    assert len(chosen) == 24 and len({image.file_id for image in chosen}) == 24
    assert "Xét nghiệm" in chosen[0].name or "Khám sức khỏe" in chosen[0].name
    assert any("Sảnh" in image.name for image in chosen)
    config.images = config.images[:7]
    assert len(reference_candidates(config, "Chủ đề không có trong tên file")) == 7


def test_visual_selector_uses_numbered_sheet_and_rejects_out_of_range(tmp_path, monkeypatch):
    from google import genai
    references = []
    for idx in range(2):
        path = tmp_path / f"source-{idx}.png"
        path.write_bytes(png((idx * 120, 30, 180)))
        references.append((f"id-{idx}", path))
    response_text = "[2]"
    def generate_content(**kwargs):
        image = Image.open(BytesIO(kwargs["contents"][1].inline_data.data))
        assert image.size == (1280, 240)
        return SimpleNamespace(text=response_text)
    monkeypatch.setattr(genai, "Client", lambda **kw: SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    client = ImageClient(gemini_api_key="fake", fallback_enabled=False)
    assert client.select_reference_ids("Nội soi", references) == ["id-1"]
    response_text = "[99]"
    with pytest.raises(ConnectorError, match="ngoài danh sách"):
        client.select_reference_ids("Nội soi", references)


@pytest.mark.parametrize("size", [(960, 960), (800, 1200)])
def test_body_images_keep_square_or_portrait_dimensions(tmp_path, monkeypatch, size):
    client = ImageClient(gemini_api_key="fake")
    monkeypatch.setattr(client, "_generate_gemini_imagen", lambda prompt: (png(size=size), "fake"))
    path, _, _ = client.generate_asset_with_meta(asset(), tmp_path)
    with Image.open(path) as image:
        assert image.size == size


def test_body_image_without_reference_strips_stale_ref_instruction_and_runs_agy_cleanly(tmp_path, monkeypatch):
    generated_png = tmp_path / "out.png"
    generated_png.write_bytes(png((100, 180, 120), (800, 600)))
    captured = {}

    def fake_run_cli(binary, args, timeout_sec=165):
        captured["args"] = args
        return SimpleNamespace(returncode=0, stdout=str(generated_png), stderr="")

    monkeypatch.setattr("src.clients.image_client.find_agy_binary", lambda *_: "agy")
    monkeypatch.setattr("src.clients.image_client.run_cli_subprocess", fake_run_cli)
    client = ImageClient(gemini_auth_mode="antigravity", gemini_model="antigravity-nano-banana")
    item = MediaAsset(
        asset_id="asset_03",
        placement_heading="Chế độ ăn ít chất xơ trước khi nội soi đại tràng",
        image_type="ILLUSTRATION",
        prompt_or_instruction=(
            "Tạo ảnh minh họa chế độ ăn ít chất xơ. "
            "Xem kỹ ảnh thô tham chiếu được đính kèm từ kho trước khi tạo; giữ chính xác đặc điểm sản phẩm, thương hiệu và không gian trong ảnh nguồn."
        ),
        seo_filename="che-do-an-minh-hoa-2.webp",
        alt_text="Minh họa chế độ ăn",
        thumbnail_text="",
    )
    saved, provider, model = client.generate_asset_with_meta(item, tmp_path / "assets", reference_paths=[])
    assert saved.is_file()
    assert provider == "gemini_imagen"
    assert model == "antigravity-nano-banana"
    print_arg = next(arg for arg in captured["args"] if arg.startswith("--print="))
    assert "Nếu không đọc hoặc không truyền được ảnh tham chiếu thì báo lỗi" not in print_arg
    assert "Xem kỹ ảnh thô tham chiếu được đính kèm từ kho" not in print_arg
    assert "không có ảnh thô đính kèm từ kho" in print_arg


def test_settings_and_logo_are_isolated(isolated_env, two_projects, monkeypatch):
    settings, db, _ = isolated_env
    a, b = two_projects
    db.dispose()
    container = build_container(settings=settings)
    items = [SourceImage(file_id="source-a", name="Nội soi.png", source_url="https://drive.google.com/file/d/source-a/view")]
    monkeypatch.setattr("src.core.media_library.list_drive_images", lambda _: items)
    monkeypatch.setattr("src.core.media_library.fetch_drive_image", lambda _: png())
    try:
        with TestClient(create_app(container=container)) as client:
            url_a = f"/api/projects/{a.id}/media-library"
            url_b = f"/api/projects/{b.id}/media-library"
            assert client.put(url_a, json={"drive_folder_url": "https://drive.google.com/drive/folders/abc", "illustration_count": 3}).status_code == 200
            assert client.put(url_b, json={"drive_folder_url": "https://evil.test/drive/folders/abc"}).status_code == 422
            assert client.post(url_a + "/sync").json()["images"][0]["file_id"] == "source-a"
            assert client.get(url_a + "/images/source-a").status_code == 200
            assert client.get(url_b + "/images/source-a").status_code == 404
            assert client.post(url_a + "/logo", files={"file": ("logo.png", png(), "image/png")}).status_code == 200
            assert client.get(url_a + "/logo").status_code == 200
            assert client.get(url_b + "/logo").status_code == 404
            assert client.post(url_b + "/logo", files={"file": ("bad.png", b"html", "image/png")}).status_code == 422
            assert client.get(url_b).json()["images"] == []
            assert client.put(url_a, json={"drive_folder_url": "https://drive.google.com/drive/folders/other", "illustration_count": 1}).json()["images"] == []
    finally:
        container.close()
