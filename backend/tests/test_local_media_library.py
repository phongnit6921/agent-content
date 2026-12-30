"""Local folders feed the existing image pipeline without touching original files."""
from io import BytesIO
from pathlib import Path
import os
import subprocess

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from src.api.deps import build_container
from src.api.server import create_app
from src.core.media_library import (
    MediaLibraryConfig, canonical_local_folder, list_local_images, load_library,
    prepare_asset_inputs, save_library, source_image_path, sync_library,
)
from src.models.article import MediaAsset


def png(color=(20, 110, 180), size=(640, 360)):
    output = BytesIO()
    Image.new("RGB", size, color).save(output, "PNG")
    return output.getvalue()


def offline(*args, **kwargs):
    raise AssertionError("Local sources must not call Drive or the network")


@pytest.mark.parametrize("path", ["", "relative/folder", "."])
def test_local_folder_requires_an_absolute_directory(path):
    with pytest.raises(ValueError, match="đường dẫn tuyệt đối"):
        canonical_local_folder(path)


def test_local_folder_rejects_missing_paths_and_files(tmp_path):
    with pytest.raises(ValueError, match="Không tìm thấy"):
        canonical_local_folder(str(tmp_path / "missing"))
    file = tmp_path / "photo.png"
    file.write_bytes(png())
    with pytest.raises(ValueError, match="phải là một thư mục"):
        canonical_local_folder(str(file))


def test_local_catalog_recurses_unicode_and_keeps_distinct_ids(tmp_path):
    root = tmp_path / "Kho ảnh thật"
    nested = root / "Nội soi"
    nested.mkdir(parents=True)
    (root / "ảnh.png").write_bytes(png())
    (nested / "ảnh.png").write_bytes(png())
    (root / "ghi-chu.txt").write_text("Not an image", encoding="utf-8")
    images = list_local_images(str(root))
    assert {image.name for image in images} == {"ảnh.png", "Nội soi/ảnh.png"}
    assert len({image.file_id for image in images}) == 2
    assert all(image.local_relative_path and not image.source_url for image in images)
    assert [image.file_id for image in images] == [image.file_id for image in list_local_images(str(root))]


def test_local_pixels_refresh_without_changing_originals(tmp_path, monkeypatch):
    monkeypatch.setattr("src.core.media_library.list_drive_images", offline)
    monkeypatch.setattr("src.core.media_library.fetch_drive_image", offline)
    source = tmp_path / "photos"
    workspace = tmp_path / "project"
    source.mkdir()
    original = source / "nội-soi.png"
    original.write_bytes(png(size=(2000, 1000)))
    before = original.read_bytes()
    save_library(workspace, MediaLibraryConfig(source_type="local", local_folder_path=str(source)))
    config = sync_library(workspace)
    image = config.images[0]
    preview = source_image_path(workspace, image.file_id)
    with Image.open(preview) as normalized:
        assert normalized.size == (1600, 800)
    assert original.read_bytes() == before
    old_pixels = preview.read_bytes()
    replacement = png(color=(200, 30, 40), size=(2000, 1000))
    original.write_bytes(replacement)
    assert source_image_path(workspace, image.file_id).read_bytes() != old_pixels
    assert original.read_bytes() == replacement
    asset = MediaAsset(asset_id="a", placement_heading="Nội soi", image_type="ILLUSTRATION",
        prompt_or_instruction="Dùng ảnh nguồn", seo_filename="noi-soi.webp", alt_text="Nội soi")
    paths, logo = prepare_asset_inputs(workspace, asset, [image.file_id])
    assert paths == [preview] and logo is None
    assert asset.reference_sources == [str(original.resolve())]
    assert len(asset.reference_sha256[0]) == 64
    original.unlink()
    with pytest.raises(ValueError, match="xóa hoặc di chuyển"):
        source_image_path(workspace, image.file_id)  # A stale normalized cache cannot hide a deleted source.


def test_catalog_does_not_follow_directory_links(tmp_path):
    root, external = tmp_path / "root", tmp_path / "external"
    root.mkdir()
    external.mkdir()
    (external / "private.png").write_bytes(png())
    link = root / "linked-folder"
    try:
        link.symlink_to(external, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            pytest.skip("This account cannot create symbolic links")
        result = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(external)], capture_output=True)
        if result.returncode:
            pytest.skip("This Windows account cannot create links or junctions")
    try:
        assert list_local_images(str(root)) == []
    finally:
        if getattr(link, "is_junction", lambda: False)():
            link.rmdir()
        else:
            link.unlink()


@pytest.mark.parametrize("escape", ["../outside.png", "absolute"])
def test_local_image_cannot_escape_configured_folder(tmp_path, escape):
    source = tmp_path / "photos"
    source.mkdir()
    (source / "safe.png").write_bytes(png())
    outside = tmp_path / "outside.png"
    outside.write_bytes(png())
    image = list_local_images(str(source))[0]
    image.local_relative_path = str(outside) if escape == "absolute" else escape
    workspace = tmp_path / "project"
    save_library(workspace, MediaLibraryConfig(source_type="local", local_folder_path=str(source), images=[image]))
    with pytest.raises(ValueError, match="không hợp lệ"):
        source_image_path(workspace, image.file_id)


def test_local_api_preview_original_and_source_switching(isolated_env, two_projects, tmp_path, monkeypatch):
    settings, db, _ = isolated_env
    a, b = two_projects
    db.dispose()
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    raw = png(size=(2000, 1000))
    (first / "nội-soi.png").write_bytes(raw)
    (second / "nội-soi.png").write_bytes(png((255, 0, 0)))
    monkeypatch.setattr("src.core.media_library.fetch_drive_image", offline)
    monkeypatch.setattr("src.core.media_library.list_drive_images", offline)
    container = build_container(settings=settings)
    try:
        with TestClient(create_app(container=container)) as client:
            url_a, url_b = [f"/api/projects/{project.id}/media-library" for project in (a, b)]
            drive_url = "https://drive.google.com/drive/folders/original-drive"
            assert client.put(url_a, json={"drive_folder_url": drive_url}).status_code == 200
            assert client.get(url_a).json()["source_type"] == "google_drive"
            invalid = client.put(url_a, json={"source_type": "local", "local_folder_path": str(tmp_path / "missing")})
            assert invalid.status_code == 422
            assert client.get(url_a).json()["source_type"] == "google_drive"
            for url, folder in ((url_a, first), (url_b, second)):
                saved = client.put(url, json={"source_type": "local", "local_folder_path": str(folder), "drive_folder_url": drive_url, "illustration_count": 3})
                assert saved.status_code == 200
                assert saved.json()["images"] == []
                assert client.post(url + "/sync").status_code == 200
            first_image = client.get(url_a).json()["images"][0]
            second_image = client.get(url_b).json()["images"][0]
            assert first_image["file_id"] != second_image["file_id"]
            preview = client.get(url_a + "/images/" + first_image["file_id"])
            assert preview.status_code == 200
            with Image.open(BytesIO(preview.content)) as image:
                assert image.size == (1600, 800)
            original = client.get(url_a + "/images/" + first_image["file_id"] + "?original=true")
            assert original.content == raw
            assert client.get(url_b + "/images/" + first_image["file_id"]).status_code == 404
            assert client.put(url_a, json={"drive_folder_url": drive_url, "local_folder_path": str(first)}).json()["images"] == []
            assert client.get(url_a + "/images/" + first_image["file_id"]).status_code == 404
            assert client.get(url_a).json()["local_folder_path"] == str(first)
    finally:
        container.close()
