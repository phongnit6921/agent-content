"""Project-scoped Drive/local source libraries and verified image inputs."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Literal
from collections import defaultdict
from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

import httpx
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from src.core.exceptions import ConnectorError
from src.utils.exporters import write_json_artifact
from src.utils.text_norm import strip_vietnamese_accents

MAX_IMAGE_BYTES = 15 * 1024 * 1024
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


def atomic_write_bytes(raw: bytes, path: Path) -> None:
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_bytes(raw)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


class SourceImage(BaseModel):
    file_id: str
    name: str
    source_url: str
    local_relative_path: str | None = None


class MediaLibraryConfig(BaseModel):
    source_type: Literal["google_drive", "local"] = "google_drive"
    drive_folder_url: str = ""
    local_folder_path: str = ""
    illustration_count: int = Field(default=2, ge=1, le=3)
    logo_filename: str | None = None
    logo_sha256: str | None = None
    synced_at: str | None = None
    images: list[SourceImage] = Field(default_factory=list)


def canonical_folder_url(value: str) -> str:
    if not value.strip():
        return ""
    parsed = urlsplit(value.strip())
    match = re.fullmatch(r"/drive/(?:u/\d+/)?folders/([A-Za-z0-9_-]+)/*", parsed.path)
    if parsed.scheme != "https" or parsed.netloc != "drive.google.com" or not match:
        raise ValueError("Nhập link thư mục https://drive.google.com/drive/folders/... (không phải link một file ảnh).")
    url = f"https://drive.google.com/drive/folders/{match[1]}"
    resource_key = parse_qs(parsed.query).get("resourcekey", [""])[0]
    if resource_key and re.fullmatch(r"[A-Za-z0-9_-]+", resource_key):
        url += f"?resourcekey={resource_key}"
    return url


def canonical_local_folder(value: str) -> Path:
    path = Path(value.strip().strip('"')).expanduser()
    if not value.strip() or not path.is_absolute():
        raise ValueError("Nhập đường dẫn tuyệt đối tới thư mục ảnh trên máy đang chạy SEO Agent, ví dụ D:\\KhoAnh.")
    try:
        path = path.resolve(strict=True)
        if not path.is_dir():
            raise ValueError("Đường dẫn local phải là một thư mục ảnh.")
    except OSError as exc:
        raise ValueError("Không tìm thấy hoặc không có quyền đọc thư mục ảnh local.") from exc
    return path


def _local_image_id(root: Path, relative: str) -> str:
    identity = os.path.normcase(str(root / relative))
    return "local-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]


def _is_link(path: Path) -> bool:
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def list_local_images(folder_path: str) -> list[SourceImage]:
    """List the chosen folder recursively without following directory links/junctions."""
    root = canonical_local_folder(folder_path)
    images: list[SourceImage] = []
    visited = 0
    def unreadable(error):
        raise ValueError("Không có quyền đọc một thư mục con trong kho ảnh local.") from error
    for directory, subdirs, files in os.walk(root, followlinks=False, onerror=unreadable):
        current = Path(directory)
        subdirs[:] = sorted(name for name in subdirs if not _is_link(current / name))
        visited += len(subdirs) + len(files)
        if visited > 50_000:
            raise ValueError("Thư mục local quá lớn (hơn 50.000 mục); chọn thư mục ảnh cụ thể hơn.")
        for name in sorted(files):
            path = current / name
            if path.suffix.lower() not in IMAGE_EXTENSIONS or _is_link(path):
                continue
            try:
                resolved = path.resolve(strict=True)
            except OSError as exc:
                raise ValueError("Một ảnh local không còn truy cập được; kiểm tra thư mục rồi đồng bộ lại.") from exc
            if not resolved.is_relative_to(root) or not resolved.is_file():
                continue
            relative = path.relative_to(root).as_posix()
            images.append(SourceImage(file_id=_local_image_id(root, relative), name=relative,
                                      source_url="", local_relative_path=relative))
            if len(images) > 5000:
                raise ValueError("Kho local vượt 5.000 ảnh; chọn thư mục nhỏ hơn để xem và chọn ảnh.")
    return images


def local_original_path(config: MediaLibraryConfig, image: SourceImage) -> Path:
    """Resolve only a catalogued image under this project's explicitly chosen root."""
    if config.source_type != "local" or not image.local_relative_path:
        raise ValueError("Ảnh không thuộc kho local hiện tại.")
    root = canonical_local_folder(config.local_folder_path)
    relative = Path(image.local_relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Đường dẫn ảnh local không hợp lệ.")
    path = root
    for part in relative.parts:
        path = path / part
        if _is_link(path):
            raise ValueError("Không đọc ảnh qua liên kết thư mục hoặc liên kết file; hãy chọn thư mục gốc.")
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise ValueError("Ảnh local đã bị xóa hoặc di chuyển; hãy đồng bộ lại kho ảnh.") from exc
    if not resolved.is_relative_to(root) or not resolved.is_file() or resolved.suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError("Ảnh local nằm ngoài thư mục đã chọn hoặc không phải định dạng hỗ trợ.")
    if image.file_id != _local_image_id(root, image.local_relative_path):
        raise ValueError("Ảnh không thuộc thư mục local hiện tại; hãy đồng bộ và chọn lại.")
    return resolved


def library_dir(workspace: Path) -> Path:
    root = workspace / "media_library"
    root.mkdir(parents=True, exist_ok=True)
    if not root.resolve().is_relative_to(workspace.resolve()):
        raise ValueError("Kho ảnh nằm ngoài dự án.")
    return root


def load_library(workspace: Path) -> MediaLibraryConfig:
    path = library_dir(workspace) / "config.json"
    return MediaLibraryConfig.model_validate_json(path.read_text(encoding="utf-8")) if path.is_file() else MediaLibraryConfig()


def save_library(workspace: Path, config: MediaLibraryConfig) -> None:
    write_json_artifact(config, library_dir(workspace) / "config.json")


def list_drive_images(folder_url: str) -> list[SourceImage]:
    """Read public folder metadata with a hard timeout; never use browser cookies."""
    url = canonical_folder_url(folder_url)
    if not url:
        raise ConnectorError("Hãy lưu link thư mục Google Drive trước.")
    script = (
        "import gdown,json,sys; "
        "items=gdown.download_folder(url=sys.argv[1],quiet=True,skip_download=True,use_cookies=False,remaining_ok=False); "
        "print(json.dumps([{'id':x.id,'path':x.path} for x in (items or [])]))"
    )
    try:
        result = subprocess.run([sys.executable, "-c", script, url], capture_output=True, text=True, encoding="utf-8", timeout=45)
        if result.returncode:
            raise ValueError("Drive listing failed")
        raw_items = json.loads(result.stdout)
    except (subprocess.TimeoutExpired, ValueError) as exc:
        raise ConnectorError(
            "Không đọc được thư mục Drive. Đặt quyền 'Bất kỳ ai có đường liên kết – Người xem' "
            "cho thư mục và ảnh; thư mục riêng tư chưa được hỗ trợ. "
            "Mỗi thư mục con nên có dưới 50 mục; nếu đã đúng, thử đồng bộ lại sau."
        ) from exc
    images = []
    seen = set()
    for item in raw_items:
        fid = str(item["id"])
        name = str(item["path"]).replace("\\", "/")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", fid) or fid in seen or Path(name).suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        seen.add(fid)
        images.append(SourceImage(file_id=fid, name=name, source_url=f"https://drive.google.com/file/d/{fid}/view"))
    return images


def sync_library(workspace: Path) -> MediaLibraryConfig:
    config = load_library(workspace)
    try:
        images = list_local_images(config.local_folder_path) if config.source_type == "local" else list_drive_images(config.drive_folder_url)
    except ValueError as exc:
        raise ConnectorError(str(exc)) from exc
    if not images:
        raise ConnectorError("Thư mục chưa có ảnh JPG, PNG hoặc WebP đọc được.")
    # A file ID can keep its ID when the owner replaces its content on Drive.
    for image in config.images:
        cached = library_dir(workspace) / f"source-{image.file_id}.png"
        if cached.resolve().is_relative_to(library_dir(workspace).resolve()):
            cached.unlink(missing_ok=True)
    config.images = images
    config.synced_at = datetime.now(timezone.utc).isoformat()
    save_library(workspace, config)
    return config


def normalized_image(raw: bytes) -> bytes:
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("Ảnh nguồn phải nhỏ hơn 15 MB.")
    with Image.open(BytesIO(raw)) as opened:
        if opened.width * opened.height > 40_000_000:
            raise ValueError("Ảnh nguồn vượt quá 40 megapixel.")
        img = ImageOps.exif_transpose(opened).convert("RGBA" if "A" in opened.getbands() else "RGB")
        img.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        output = BytesIO()
        img.save(output, format="PNG")
        return output.getvalue()


def fetch_drive_image(file_id: str) -> bytes:
    """Fetch an actual image with a bounded response, rejecting Drive login/HTML pages."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", file_id):
        raise ValueError("Mã ảnh Drive không hợp lệ.")
    url = f"https://drive.usercontent.google.com/download?id={file_id}&export=download"
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        for _ in range(5):
            host = urlsplit(url).hostname or ""
            if urlsplit(url).scheme != "https" or not (host.endswith(".google.com") or host.endswith(".googleusercontent.com")):
                raise ConnectorError("Drive trả về đường dẫn ảnh không hợp lệ.")
            with client.stream("GET", url) as response:
                if response.is_redirect:
                    url = str(response.url.join(response.headers["location"]))
                    continue
                if response.status_code != 200:
                    raise ConnectorError("Không tải được ảnh gốc trên Drive; kiểm tra quyền chia sẻ của ảnh.")
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_IMAGE_BYTES:
                        raise ConnectorError("Ảnh Drive vượt quá 15 MB.")
                try:
                    return normalized_image(bytes(data))
                except (ValueError, OSError) as exc:
                    raise ConnectorError("Drive chưa trả về file ảnh đọc được. Kiểm tra quyền xem/tải của ảnh.") from exc
    raise ConnectorError("Drive chuyển hướng quá nhiều lần.")


def source_image_path(workspace: Path, file_id: str) -> Path:
    config = load_library(workspace)
    image = next((image for image in config.images if image.file_id == file_id), None)
    if image is None:
        raise ValueError("Ảnh tham chiếu không thuộc kho ảnh hiện tại của dự án. Hãy đồng bộ và chọn lại.")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", file_id):
        raise ValueError("Mã ảnh nguồn không hợp lệ.")
    path = library_dir(workspace) / f"source-{file_id}.png"
    if not path.resolve().is_relative_to(library_dir(workspace).resolve()):
        raise ValueError("Đường dẫn ảnh nguồn không hợp lệ.")
    if config.source_type == "local":
        original = local_original_path(config, image)
        try:
            with original.open("rb") as handle:
                raw = normalized_image(handle.read(MAX_IMAGE_BYTES + 1))
        except OSError as exc:
            raise ValueError("Không đọc được file ảnh local; kiểm tra quyền đọc và nội dung ảnh.") from exc
        # Read current pixels even when the original is replaced without a rescan.
        if not path.is_file() or path.read_bytes() != raw:
            atomic_write_bytes(raw, path)
    elif not path.is_file():
        raw = fetch_drive_image(file_id)
        atomic_write_bytes(raw, path)
    return path


def suggest_reference_ids(config: MediaLibraryConfig, heading: str) -> list[str]:
    """Suggest candidates by filenames; the image model still receives actual pixels."""
    ignored = {"anh", "hinh", "chup", "minh", "hoa", "image", "img", "jpg", "jpeg", "png", "webp", "cua", "cho", "voi", "tai", "trong"}
    def words(text: str) -> set[str]:
        return {word for word in re.findall(r"[a-z0-9]+", strip_vietnamese_accents(text).lower()) if len(word) > 2 and word not in ignored}
    topic = words(heading)
    ranked = sorted(config.images, key=lambda image: len(topic & words(image.name)), reverse=True)
    return [image.file_id for image in ranked if topic & words(image.name)][:3]


def reference_candidates(config: MediaLibraryConfig, topic: str, limit: int = 24) -> list[SourceImage]:
    """Search the whole catalogue, then diversify a bounded visual shortlist by folder.

    Folder context matters for cameras' DSC filenames. Unnamed/root photos still
    get coverage; no requirement for the operator to label or choose source files.
    """
    normalize = lambda s: strip_vietnamese_accents(s).lower()
    query = normalize(topic)
    stop = {"anh", "hinh", "minh", "hoa", "cho", "cua", "tai", "the", "nao", "voi", "trong", "dung"}
    words = set(re.findall(r"[a-z0-9]+", query)) - stop
    def score(image: SourceImage) -> float:
        name = normalize(image.name)
        tokens = set(re.findall(r"[a-z0-9]+", name)) - stop
        return float(len(words & tokens))
    ranked = sorted(config.images, key=lambda image: (-score(image), image.name))
    groups: dict[str, list[SourceImage]] = defaultdict(list)
    for image in ranked:
        groups[str(Path(image.name).parent)].append(image)
    # Reserve half for strongest semantic matches, half for coverage. Spread each
    # group across its sequence rather than taking near-identical adjacent shots.
    picked: list[SourceImage] = []
    for group in groups.values():
        if score(group[0]) > 0:
            for offset in (0, len(group) // 2, len(group) - 1):
                image = group[offset]
                if image not in picked and len(picked) < limit // 2:
                    picked.append(image)
    for depth in range(limit):
        for group in groups.values():
            offset = min(len(group) - 1, depth * max(1, len(group) // limit))
            image = group[offset]
            if image not in picked:
                picked.append(image)
            if len(picked) >= min(limit, len(config.images)):
                return picked
    return picked


def article_image_context(markdown: str, heading: str, keyword: str = "") -> str:
    title = next((line[2:].strip() for line in markdown.splitlines() if line.startswith("# ")), keyword)
    sections = re.split(r"(?m)^#{1,3}\s+", markdown)
    section = next((part for part in sections if part.split("\n", 1)[0].strip() == heading.strip()), "")
    return f"Bài viết: {title}\nChủ đề: {keyword}\nĐoạn cần minh họa: {section[:1800]}"


def _project_logo_path(workspace: Path, config: MediaLibraryConfig) -> Path:
    if not config.logo_filename:
        raise ValueError("Tải logo gốc trong Cài đặt dự án → Kho ảnh để tạo ảnh đại diện.")
    logo = library_dir(workspace) / config.logo_filename
    if logo.name != config.logo_filename or not logo.resolve().is_relative_to(library_dir(workspace).resolve()) or not logo.is_file():
        raise ValueError("Không tìm thấy logo gốc của dự án.")
    return logo


def prepare_asset_inputs(
    workspace: Path, asset, reference_ids: list[str] | None = None, *,
    selector: Callable[[str, list[tuple[str, Path]]], list[str]] | None = None,
    article_context: str = "", exclude_ids: set[str] | None = None,
) -> tuple[list[Path], Path | None]:
    """Require real image inputs; a URL in a text prompt alone is insufficient."""
    config = load_library(workspace)
    folder = config.local_folder_path if config.source_type == "local" else config.drive_folder_url
    if not folder or not config.images:
        if asset.image_type == "HERO" and config.logo_filename:
            logo = _project_logo_path(workspace, config)
            asset.reference_image_ids = []
            asset.reference_sources = []
            asset.reference_sha256 = []
            return [], logo
        raise ValueError("Hãy cấu hình và đồng bộ kho ảnh thô Google Drive hoặc local trong Cài đặt dự án → Kho ảnh.")
    logo = None
    if asset.image_type == "HERO":
        logo = _project_logo_path(workspace, config)
    # Only an explicit nonempty API override is manual. Saved IDs are provenance,
    # not a mandatory selection (and may belong to a previously configured folder).
    ids = list(reference_ids or [])
    if not ids:
        topic = f"{asset.placement_heading}\n{article_context}".strip()
        candidates = reference_candidates(config, topic)
        unused = [image for image in candidates if image.file_id not in (exclude_ids or set())]
        if unused:
            candidates = unused
        if selector:
            readable = []
            for image in candidates:
                try:
                    readable.append((image.file_id, source_image_path(workspace, image.file_id)))
                except (ValueError, OSError, ConnectorError):
                    continue
            if not readable:
                raise ValueError("Không đọc được ảnh ứng viên trong kho. Hãy kiểm tra nguồn và đồng bộ lại.")
            ids = selector(topic, readable)
            valid_ids = {fid for fid, _ in readable}
            if any(fid not in valid_ids for fid in ids):
                raise ValueError("AI chưa chọn được ảnh phù hợp từ kho cho chủ đề này. Thử tạo lại hoặc bổ sung ảnh đúng chủ đề.")
            if not ids:
                asset.reference_image_ids = []
                asset.reference_sources = []
                asset.reference_sha256 = []
                return [], logo
        else:
            # Non-generation callers can resolve a useful default without a model.
            ids = [image.file_id for image in candidates[:3]]
    if len(ids) > 3 or len(ids) != len(set(ids)):
        raise ValueError("Chọn từ 1 đến 3 ảnh tham chiếu khác nhau.")
    paths = [source_image_path(workspace, fid) for fid in ids]
    asset.reference_image_ids = list(ids)
    by_id = {image.file_id: image for image in config.images}
    asset.reference_sources = [
        str(local_original_path(config, by_id[fid])) if config.source_type == "local" else by_id[fid].source_url
        for fid in ids
    ]
    asset.reference_sha256 = [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
    return paths, logo
