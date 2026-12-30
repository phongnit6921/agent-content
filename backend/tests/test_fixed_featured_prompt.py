"""The user's literal HERO prompt must reach the image provider unmodified."""
from io import BytesIO

import pytest
from PIL import Image

from src.clients.image_client import ImageClient, _build_enriched_prompt
from src.core.media_library import MediaLibraryConfig, prepare_asset_inputs, save_library
from src.models.article import MediaAsset
from src.prompts.featured_image import build_featured_image_prompt
from src.stages.stage11_media_assets import plan_media_assets_for_markdown

TITLE = "Chi phí khám sức khỏe tổng quát ở Hà Nội bao nhiêu tiền?"
EXPECTED = f"""Tạo ảnh đại diện kích thước 1200x630 cho bài viết: {TITLE}
Trong ảnh gồm có các thành phần sau:
- Logo Tomec nhỏ ở góc trên bên trái
- 1 câu ngắn nêu nội dung chính của bài viết (nếu tiêu đề đã ngắn rồi thì lấy luôn tiêu đề)
- Phần hình ảnh minh họa (tìm trong kho ảnh của dự án xem có ảnh nào phù hợp thì dùng luôn)
- Ngoài ra không có thêm text nào khác.
Lưu ý màu sắc ảnh tươi sáng, với tông màu chủ đạo theo đúng màu sắc thương hiệu Tomec"""


def png(size=(1200, 630), color=(40, 100, 170)):
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def hero():
    return MediaAsset(asset_id="hero", image_type="HERO", placement_heading=TITLE,
        prompt_or_instruction="Prompt cũ: AI chỉ tạo nền, cấm chữ và logo, chừa nửa trái.",
        seo_filename="cover.webp", thumbnail_text="Chữ cũ phần mềm từng ghép", alt_text="Ảnh đại diện")


def test_planned_and_saved_hero_prompts_ignore_style_and_negative_additions():
    assets = plan_media_assets_for_markdown(slug="chi-phi", main_keyword="khám sức khỏe",
        article_markdown=f"# {TITLE}\n## Chi phí\nNội dung.\n## Quy trình\nNội dung.",
        image_style_lock="Phủ mảng đỏ neon", image_negative_prompt="Cấm chữ, cấm logo")
    assert assets[0].prompt_or_instruction == EXPECTED
    assert _build_enriched_prompt(hero()) == EXPECTED
    assert build_featured_image_prompt(TITLE) == EXPECTED


@pytest.mark.parametrize("force_fallback", [False, True])
def test_provider_gets_exact_prompt_original_logo_and_sources_without_second_composition(tmp_path, monkeypatch, force_fallback):
    logo = tmp_path / "logo.png"
    logo.write_bytes(png((200, 80), (255, 0, 0)))
    reference = tmp_path / "source.png"
    reference.write_bytes(png((640, 360)))
    asset = hero()
    client = ImageClient(gemini_api_key="test", codex_api_key="test")
    calls = []
    def generate(provider, prompt, paths):
        assert prompt == EXPECTED
        assert paths == [reference, logo]
        assert paths[-1].read_bytes() == logo.read_bytes()
        calls.append(provider)
        if force_fallback and len(calls) == 1:
            raise RuntimeError("temporary provider failure")
        return png(), "test-image"
    def forbidden_composition(*_a, **_kw):
        raise AssertionError("A finished HERO must never get a second logo/title/layout")
    monkeypatch.setattr(client, "_run_provider", generate)
    monkeypatch.setattr("src.clients.image_client.compose_thumbnail", forbidden_composition)
    path, _, _ = client.generate_asset_with_meta(asset, tmp_path / "out", reference_paths=[reference], logo_path=logo,
        prompt_override="Bổ sung điều kiện khác không được phép thay prompt cố định")
    assert asset.prompt_or_instruction == EXPECTED
    assert len(calls) == (2 if force_fallback else 1)
    with Image.open(path) as complete:
        assert complete.size == (1200, 630)


def test_logo_can_be_used_without_a_matching_library_photo(tmp_path):
    logo_dir = tmp_path / "media_library"
    logo_dir.mkdir()
    (logo_dir / "logo.png").write_bytes(png((200, 80)))
    save_library(tmp_path, MediaLibraryConfig(logo_filename="logo.png"))
    asset = hero()
    asset.reference_image_ids = ["stale"]
    paths, logo = prepare_asset_inputs(tmp_path, asset)
    assert paths == [] and logo.is_file()
    assert not asset.reference_image_ids and not asset.reference_sources and not asset.reference_sha256


def test_canvas_normalization_retains_edges_of_the_finished_design(tmp_path, monkeypatch):
    image = Image.new("RGB", (1600, 1000), "white")
    for x in range(100):
        for y in range(1000):
            image.putpixel((x, y), (250, 0, 0))
            image.putpixel((1599 - x, y), (0, 0, 250))
    raw = BytesIO()
    image.save(raw, "PNG")
    client = ImageClient(gemini_api_key="test", fallback_enabled=False)
    monkeypatch.setattr(client, "_run_provider", lambda *_: (raw.getvalue(), "test-image"))
    out, _, _ = client.generate_asset_with_meta(hero(), tmp_path)
    with Image.open(out) as final:
        assert final.size == (1200, 630)
        # 1600x1000 fits to 1008x630, so both edge strips survive with side padding.
        assert final.getpixel((105, 300))[0] > 220
        assert final.getpixel((1090, 300))[2] > 220
