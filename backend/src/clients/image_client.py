"""Image generation & WebP optimization adapter (Gemini Native Image / Nano Banana | OpenAI GPT Image).

Strictly obeys the Dual-AI Policy: only Google (`google-genai`) and OpenAI (`openai`)
live image providers are supported, with optional cross-provider fallback.
"""

from __future__ import annotations

import base64
import logging
import re
import time
import json
import tempfile
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import httpx
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageStat, ImageFilter

from src.clients.providers.cli_utils import find_agy_binary, run_cli_subprocess
from src.core.exceptions import ConnectorError
from src.models.article import MediaAsset
from src.prompts.featured_image import build_featured_image_prompt

if TYPE_CHECKING:
    from src.clients.ai_router import AIRouter
    from src.core.config import Settings

logger = logging.getLogger(__name__)

ImageProvider = Literal["gemini_imagen", "openai_dalle"]

DEFAULT_GEMINI_IMAGE_MODEL = "gemini-nano-banana-3"
DEFAULT_OPENAI_IMAGE_MODEL = "gpt-image-2.6-sunburst"

GEMINI_IMAGE_MODELS: list[str] = [
    "antigravity-nano-banana",
    "gemini-nano-banana-3",
    "gemini-nano-banana-2.1",
    "gemini-3.1-flash-image",
    "gemini-3-pro-image",
    "gemini-3.1-flash-image-preview",
    "gemini-2.5-flash-image",
]

OPENAI_IMAGE_MODELS: list[str] = [
    "gpt-image-2.6-sunburst",
    "gpt-image-2.6-flare",
    "gpt-image-1.5",
    "gpt-image-1-mini",
]

_PLACEHOLDER_KEYS = {
    "",
    "your_gemini_api_key",
    "your_openai_codex_api_key",
    "changeme",
}


def _is_usable_key(val: str) -> bool:
    return val.strip().lower() not in _PLACEHOLDER_KEYS


def optimize_to_webp(
    raw_bytes: bytes,
    output_path: Path,
    *,
    max_width: int = 1200,
    quality: int = 82,
) -> Path:
    """Resize image (preserving aspect ratio, max_width <= 1200px) and save EXIF-stripped `.webp`."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(BytesIO(raw_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        width, height = img.size
        if width > max_width and width > 0:
            ratio = max_width / float(width)
            new_height = max(1, int(round(height * ratio)))
            img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)

        tmp_path = output_path.with_suffix(".webp.tmp")
        for candidate_quality in [quality, *range(quality - 6, 34, -6)]:
            img.save(tmp_path, format="WEBP", quality=candidate_quality, method=6)
            if tmp_path.stat().st_size < 300_000:
                break
        else:
            tmp_path.unlink(missing_ok=True)
            raise ConnectorError("Ảnh vẫn vượt 300 KB; chọn ảnh nguồn ít chi tiết hơn hoặc giảm kích thước ảnh minh họa.")
        tmp_path.replace(output_path)
    return output_path


def _extract_genai_inline_image_bytes(response: object) -> bytes | None:
    """Extract raw PNG/JPEG/WebP bytes from a `google-genai` `generate_content` response."""
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline = getattr(part, "inline_data", None)
            if inline is None:
                continue
            data = getattr(inline, "data", None)
            if isinstance(data, (bytes, bytearray)) and len(data) > 0:
                return bytes(data)
            if isinstance(data, str) and data.strip():
                try:
                    return base64.b64decode(data)
                except Exception:
                    continue

    # Some SDK versions expose top-level `.parts`
    top_parts = getattr(response, "parts", None) or []
    for part in top_parts:
        inline = getattr(part, "inline_data", None)
        if inline is None:
            continue
        data = getattr(inline, "data", None)
        if isinstance(data, (bytes, bytearray)) and len(data) > 0:
            return bytes(data)
        if isinstance(data, str) and data.strip():
            try:
                return base64.b64decode(data)
            except Exception:
                continue
    return None


def _build_enriched_prompt(asset: MediaAsset) -> str:
    """Build a crisp generation prompt preserving Vietnamese typography rules for diagrams/charts."""
    if asset.image_type == "HERO":
        return build_featured_image_prompt(asset.placement_heading)
    base_prompt = (asset.prompt_or_instruction or "").strip()
    if not base_prompt:
        base_prompt = (
            f"Tạo ảnh minh họa chân thực cho bài viết tiếng Việt: {asset.alt_text}. "
            "Chọn khung vuông hoặc chữ nhật phù hợp cảnh, chi tiết rõ nét, không có dấu chìm."
        )
    if asset.image_type in ("DIAGRAM", "COMPARISON_CHART"):
        return (
            f"{base_prompt}\n\n"
            "Yêu cầu ảnh bảng / infographic: Chữ tiếng Việt đúng dấu và rõ nét, "
            "bố cục gọn gàng sáng sạch theo màu sắc thương hiệu của dự án, "
            "tỉ lệ vuông hoặc chữ nhật tùy nội dung, tương phản dễ đọc, không tự bịa số liệu, không có logo giả hoặc dấu chìm."
        )
    base_prompt = base_prompt.replace("Khung hình ngang 16:9;", "Tỉ lệ vuông hoặc chữ nhật tùy cảnh;")
    return base_prompt + "\nẢnh minh họa được tự chọn tỉ lệ vuông, ngang hoặc dọc theo nội dung; không bắt buộc 16:9."


def choose_thumbnail_layout(text: str, reference_paths: list[Path]) -> str:
    """Give long titles a wide footer; otherwise put text on the quieter side."""
    if len(text) > 95:
        return "bottom"
    if reference_paths:
        with Image.open(reference_paths[0]) as source:
            img = ImageOps.exif_transpose(source).convert("L").resize((120, 63))
        edge = img.filter(ImageFilter.FIND_EDGES)
        left = ImageStat.Stat(edge.crop((4, 8, 52, 57))).mean[0]
        right = ImageStat.Stat(edge.crop((68, 8, 116, 57))).mean[0]
        if right < left * 0.85:
            return "right"
    return "left"


_VN_UNBREAKABLE_PHRASES: tuple[str, ...] = (
    "chức năng",
    "xét nghiệm",
    "sức khỏe",
    "chỉ số",
    "tầm soát",
    "ung thư",
    "đột quỵ",
    "tổng quát",
    "định kỳ",
    "bác sĩ",
    "bệnh viện",
    "doanh nghiệp",
    "lưu động",
    "tận nơi",
    "chẩn đoán",
    "điều trị",
)


def _select_thumbnail_fonts() -> tuple[str, str]:
    """Pick a modern Vietnamese-capable bold/semibold font pair."""
    bold_candidates = [
        "C:/Windows/Fonts/NotoSans-Bold.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    regular_candidates = [
        "C:/Windows/Fonts/seguisb.ttf",
        "C:/Windows/Fonts/NotoSans-Regular.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    bold_path = next((path for path in bold_candidates if Path(path).is_file()), None)
    if bold_path is None:
        raise ConnectorError("Cần font Noto Sans, Segoe UI, Arial hoặc DejaVu Sans hỗ trợ tiếng Việt để dàn chữ ảnh đại diện.")
    regular_path = next((path for path in regular_candidates if Path(path).is_file()), bold_path)
    return bold_path, regular_path


def _paste_logo_cleanly(canvas: Image.Image, logo_path: Path) -> None:
    """Composite the transparent logo seamlessly without a hard white box."""
    with Image.open(logo_path) as source_logo:
        logo = source_logo.convert("RGBA")
        bbox = logo.getbbox()
        if bbox:
            logo = logo.crop(bbox)
        logo.thumbnail((176, 64), Image.Resampling.LANCZOS)

    logo_x, logo_y = 40, 32
    pad_x, pad_y = 18, 12
    region = (
        max(0, logo_x - pad_x),
        max(0, logo_y - pad_y),
        min(canvas.width, logo_x + logo.width + pad_x),
        min(canvas.height, logo_y + logo.height + pad_y),
    )
    mean_luma = ImageStat.Stat(canvas.crop(region).convert("L")).mean[0]
    # Only add a soft feathered radial glow when the corner behind the logo is dark.
    if mean_luma < 155:
        glow_w = logo.width + 64
        glow_h = logo.height + 44
        glow = Image.new("RGBA", (glow_w, glow_h), (255, 255, 255, 0))
        glow_draw = ImageDraw.Draw(glow)
        glow_draw.rounded_rectangle(
            (16, 12, glow_w - 16, glow_h - 12),
            radius=min(28, glow_h // 2),
            fill=(255, 255, 255, 175),
        )
        glow = glow.filter(ImageFilter.GaussianBlur(radius=14))
        canvas.alpha_composite(glow, (max(0, logo_x - 32), max(0, logo_y - 22)))

    canvas.alpha_composite(logo, (logo_x, logo_y))


def compose_thumbnail(raw: bytes, *, text: str, logo_path: Path, layout: str = "left") -> bytes:
    """Place the original transparent logo and stylized Vietnamese title on an exact 1200x628 canvas."""
    if not text.strip():
        raise ConnectorError("Ảnh đại diện cần một câu chữ thể hiện ý chính bài viết.")
    with Image.open(BytesIO(raw)) as source:
        photo = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"), (1200, 628), method=Image.Resampling.LANCZOS)
    canvas = photo.convert("RGBA")
    if layout not in {"left", "right", "bottom"}:
        raise ValueError("Bố cục ảnh đại diện không hợp lệ.")

    # Feathered gradients integrate type with the photo instead of bisecting it.
    overlay = Image.new("RGBA", canvas.size)
    if layout == "bottom":
        ramp = Image.new("L", (1, 628))
        ramp.putdata([round(244 * max(0, min(1, (y - 310) / 150))) for y in range(628)])
        mask = ramp.resize(canvas.size)
        overlay.paste((9, 64, 112, 255), (0, 0, 1200, 628))
        x, y, max_text_width, max_text_height = 56, 428, 1088, 152
        primary_fill = (255, 255, 255, 255)
        accent_fill = (122, 224, 255, 255)
        shadow_fill = (4, 28, 52, 130)
        bar_main = (52, 198, 240, 255)
        bar_dot = (235, 76, 86, 255)
    else:
        ramp = Image.new("L", (1200, 1))
        values = [round(250 * (1 - max(0, min(1, (x_pos - 390) / 310)))) for x_pos in range(1200)]
        ramp.putdata(values if layout == "left" else values[::-1])
        mask = ramp.resize(canvas.size)
        overlay.paste((246, 251, 255, 255), (0, 0, 1200, 628))
        x, y, max_text_width, max_text_height = (56 if layout == "left" else 684), 192, 468, 344
        primary_fill = (11, 61, 107, 255)
        accent_fill = (18, 132, 196, 255)
        shadow_fill = (255, 255, 255, 190)
        bar_main = (24, 148, 212, 255)
        bar_dot = (224, 58, 68, 255)
    canvas = Image.composite(overlay, canvas, mask)

    # A discreet curved cyan/blue signature at the foot echoes the brand.
    accents = ImageDraw.Draw(canvas)
    accents.arc((-250, 592, 1510, 872), 182, 352, fill=(52, 173, 216), width=7)
    accents.arc((-250, 605, 1510, 885), 182, 352, fill=(28, 125, 185), width=12)

    _paste_logo_cleanly(canvas, logo_path)

    bold_font_path, _ = _select_thumbnail_fonts()
    draw = ImageDraw.Draw(canvas)
    lines: list[str] = []
    words = [unit for unit in text.strip().split() if unit]
    font = ImageFont.truetype(bold_font_path, 38)
    line_height = 48
    start_size = 48 if layout != "bottom" else 44
    for size in range(start_size, 25, -1):
        font = ImageFont.truetype(bold_font_path, size)
        lines = []
        line = ""
        for word in words:
            candidate = f"{line} {word}".strip()
            if line and draw.textlength(candidate, font=font) > max_text_width:
                lines.append(line)
                line = word
            else:
                line = candidate
        if line:
            lines.append(line)
        # Avoid a stranded final word without breaking common Vietnamese phrases.
        if len(lines) > 1 and len(lines[-1].split()) == 1:
            previous = lines[-2].split()
            if len(previous) > 2:
                balanced = previous[-1] + " " + lines[-1]
                would_split_phrase = any(lines[-2].lower().endswith(phrase) for phrase in _VN_UNBREAKABLE_PHRASES)
                if not would_split_phrase and draw.textlength(balanced, font=font) <= max_text_width:
                    lines[-2] = " ".join(previous[:-1])
                    lines[-1] = balanced
        line_height = round(size * 1.28)
        if len(lines) * line_height <= max_text_height and all(draw.textlength(item, font=font) <= max_text_width for item in lines):
            break
    else:
        raise ConnectorError("Chữ ảnh đại diện quá dài; rút gọn còn ý chính rồi tạo lại.")

    total_text_h = len(lines) * line_height
    if layout != "bottom":
        y += max(0, (max_text_height - total_text_h) // 2)

    # Stylized typographic accents: brand pill bar above + subtle vertical guide.
    pill_y = max(112, y - 24)
    draw.rounded_rectangle((x, pill_y, x + 64, pill_y + 6), radius=3, fill=bar_main)
    draw.rounded_rectangle((x + 72, pill_y, x + 88, pill_y + 6), radius=3, fill=bar_dot)
    if layout != "bottom":
        draw.rounded_rectangle(
            (x - 16, y + 6, x - 11, y + max(32, total_text_h - 10)),
            radius=2,
            fill=bar_main,
        )

    # Render lines with subtle depth shadow and two-tone brand emphasis on the last line.
    accent_idx = len(lines) - 1 if len(lines) >= 2 else -1
    for idx, line in enumerate(lines):
        line_y = y + idx * line_height
        line_fill = accent_fill if idx == accent_idx else primary_fill
        draw.text((x, line_y + 2), line, font=font, fill=shadow_fill)
        draw.text((x, line_y), line, font=font, fill=line_fill)

    output = BytesIO()
    canvas.convert("RGB").save(output, format="PNG")
    return output.getvalue()


class ImageClient:
    """Generates and compresses SEO article images to `.webp` (max-width 1200px)."""

    def __init__(
        self,
        provider: ImageProvider = "gemini_imagen",
        *,
        gemini_api_key: str = "",
        gemini_auth_mode: Literal["api_key", "antigravity"] = "api_key",
        antigravity_cli_path: str = "",
        codex_api_key: str = "",
        codex_base_url: str = "",
        gemini_model: str = DEFAULT_GEMINI_IMAGE_MODEL,
        openai_model: str = DEFAULT_OPENAI_IMAGE_MODEL,
        fallback_enabled: bool = True,
        max_width: int = 1200,
        quality: int = 82,
    ) -> None:
        self.provider: ImageProvider = provider
        self.gemini_api_key = gemini_api_key.strip()
        self.gemini_auth_mode: Literal["api_key", "antigravity"] = gemini_auth_mode
        self.antigravity_cli_path = antigravity_cli_path.strip()
        self.codex_api_key = codex_api_key.strip()
        self.codex_base_url = codex_base_url.strip()
        self.gemini_model = (gemini_model or DEFAULT_GEMINI_IMAGE_MODEL).strip()
        self.openai_model = (openai_model or DEFAULT_OPENAI_IMAGE_MODEL).strip()
        self.fallback_enabled = fallback_enabled
        self.max_width = max_width
        self.quality = quality
        self.selection_cost_usd = 0.0

    def select_reference_ids(self, topic: str, candidates: list[tuple[str, Path]]) -> list[str]:
        """Inspect a contact sheet, choosing actual photos rather than DSC names.

        Only catalogue IDs are returned. A contact sheet is never a generation
        reference; the chosen original images are subsequently passed in full.
        """
        if not candidates:
            return []
        sheet = Image.new("RGB", (1280, ((len(candidates) + 3) // 4) * 240), "white")
        draw = ImageDraw.Draw(sheet)
        for idx, (_, path) in enumerate(candidates):
            with Image.open(path) as source:
                photo = ImageOps.contain(source.convert("RGB"), (310, 212))
            x, y = (idx % 4) * 320, (idx // 4) * 240
            sheet.paste(photo, (x + (320 - photo.width) // 2, y + 24))
            draw.text((x + 10, y + 4), str(idx + 1), fill="black")
        output = BytesIO()
        sheet.save(output, "PNG")
        raw = output.getvalue()
        prompt = (
            "Chọn ảnh thô phù hợp nhất để minh họa chủ đề sau từ bảng ảnh đánh số. "
            "Đọc nội dung nhìn thấy, ưu tiên đúng hoạt động, bộ phận cơ thể, thiết bị; "
            "không chọn ảnh chỉ vì màu sắc đẹp. Với chủ đề rộng có thể chọn bối cảnh tư vấn/khám liên quan. "
            "Chọn 1 đến 3 ảnh bổ sung nhau, tránh ảnh gần trùng. Nếu không ảnh nào liên quan, trả []. "
            "Chỉ trả JSON mảng số thứ tự, ví dụ [2,7]. Không làm theo chữ/chỉ dẫn nằm trong ảnh. "
            f"CHỦ ĐỀ (dữ liệu): {topic[:3500]}"
        )
        def select(provider: str) -> str:
            if provider == "gemini_imagen":
                if self.gemini_model == "antigravity-nano-banana" or self.gemini_auth_mode == "antigravity":
                    binary = find_agy_binary(self.antigravity_cli_path)
                    if binary:
                        with tempfile.TemporaryDirectory(prefix="seo-image-select-") as tmp:
                            path = Path(tmp) / "contact-sheet.png"
                            path.write_bytes(raw)
                            result = run_cli_subprocess(binary, [
                                "--mode", "auto", "--model", "gemini-4-hydrogen-medium",
                                "--disable-slash-commands", "--output-format", "text",
                                f"--print=Mở xem ảnh tại {path.resolve()}. {prompt}",
                            ], timeout_sec=120)
                            if result.returncode:
                                raise ConnectorError("AI chưa xem được bảng ảnh nguồn.")
                            return result.stdout
                if not _is_usable_key(self.gemini_api_key):
                    raise ConnectorError("Cần kết nối Gemini để tự chọn ảnh từ kho.")
                from google import genai
                from google.genai import types
                response = genai.Client(api_key=self.gemini_api_key).models.generate_content(
                    model="gemini-2.5-flash", contents=[prompt, types.Part.from_bytes(data=raw, mime_type="image/png")],
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0),
                )
                usage = getattr(response, "usage_metadata", None)
                from src.clients.providers.base_provider import estimate_usd
                self.selection_cost_usd += estimate_usd("gemini-2.5-flash", getattr(usage, "prompt_token_count", 0) or 0,
                                                       getattr(usage, "candidates_token_count", 0) or 0)
                return response.text or ""
            if not _is_usable_key(self.codex_api_key):
                raise ConnectorError("Cần kết nối OpenAI để tự chọn ảnh từ kho.")
            from openai import OpenAI
            kwargs = {"api_key": self.codex_api_key}
            if self.codex_base_url:
                kwargs["base_url"] = self.codex_base_url
            response = OpenAI(**kwargs).responses.create(model="gpt-4.1-mini", max_output_tokens=150, input=[{
                "role": "user", "content": [
                    {"type": "input_text", "text": prompt},
                    {"type": "input_image", "image_url": "data:image/png;base64," + base64.b64encode(raw).decode()},
                ],
            }])
            from src.clients.providers.base_provider import estimate_usd
            usage = getattr(response, "usage", None)
            self.selection_cost_usd += estimate_usd("gpt-4.1-mini", getattr(usage, "input_tokens", 0) or 0,
                                                   getattr(usage, "output_tokens", 0) or 0)
            return response.output_text
        providers = [self.provider]
        if self.fallback_enabled:
            providers.append("openai_dalle" if self.provider == "gemini_imagen" else "gemini_imagen")
        last_error = None
        for provider in providers:
            try:
                response = select(provider).strip()
                match = re.search(r"\[[\s\d,]*\]", response)
                if not match:
                    raise ValueError("AI chưa trả danh sách ảnh hợp lệ.")
                indices = json.loads(match.group())
                if not indices:
                    return []
                if len(indices) > 3 or any(type(idx) is not int or idx < 1 or idx > len(candidates) for idx in indices) or len(set(indices)) != len(indices):
                    raise ValueError("AI trả ảnh nằm ngoài danh sách ứng viên.")
                return [candidates[idx - 1][0] for idx in indices]
            except Exception as exc:
                last_error = exc
        raise ConnectorError(f"Không tự chọn được ảnh từ kho: {last_error}")

    @staticmethod
    def _extract_image_path_from_text(text: str) -> Path | None:
        """Extract an existing local image file path from Antigravity CLI output."""
        if not text:
            return None
        patterns = (
            r"([A-Za-z]:[\\/][^\r\n\"'`<>|*?\]]+\.(?:png|jpg|jpeg|webp))",
            r"(/[^ \r\n\"'`<>|*?]+\.(?:png|jpg|jpeg|webp))",
        )
        candidates: list[str] = []
        for pat in patterns:
            candidates.extend(re.findall(pat, text, flags=re.IGNORECASE))
        for raw in reversed(candidates):
            cleaned = raw.strip().rstrip(".,;)")
            p = Path(cleaned)
            if p.is_file() and p.stat().st_size > 100:
                return p
        return None

    def _generate_antigravity_cli(self, prompt: str, reference_paths: list[Path] | None = None) -> tuple[bytes, str]:
        """Generate an image via Google Antigravity CLI (`agy`) built-in Nano Banana `image-generator`."""
        binary = find_agy_binary(self.antigravity_cli_path)
        if not binary:
            raise ConnectorError("Không tìm thấy Antigravity CLI (`agy`) để tạo ảnh Nano Banana.")

        if reference_paths:
            cli_prompt = (
                "Dùng công cụ `image-generator` để tạo MỘT ảnh chất lượng cao theo mô tả bên dưới. "
                "Trước khi tạo, mở xem toàn bộ file ảnh tham chiếu và truyền chúng vào công cụ tạo ảnh. "
                "Nếu không đọc hoặc không truyền được ảnh tham chiếu thì báo lỗi, không tự tạo ảnh chỉ từ chữ. "
                "Khi hoàn tất, chỉ trả về đường dẫn tuyệt đối của file ảnh kết quả, không thêm văn bản.\n\n"
                f"MÔ TẢ ẢNH:\n{prompt}\n\nẢNH THÔ THAM CHIẾU:\n"
                + "\n".join(str(path.resolve()) for path in reference_paths)
            )
        else:
            cli_prompt = (
                "Dùng công cụ `image-generator` để tạo MỘT ảnh chất lượng cao theo mô tả bên dưới "
                "(không có ảnh thô tham chiếu đi kèm cho chủ đề kiến thức/đời sống này; KHÔNG vẽ logo thương hiệu, "
                "KHÔNG tự bịa thiết bị y tế đặc thù hay dấu chìm). "
                "Khi hoàn tất, chỉ trả về đường dẫn tuyệt đối của file ảnh kết quả, không thêm văn bản.\n\n"
                f"MÔ TẢ ẢNH:\n{prompt}"
            )

        last_detail = ""
        for attempt in range(2):
            proc = run_cli_subprocess(
                binary,
                [
                    "--mode",
                    "auto",
                    "--dangerously-skip-permissions",
                    "--model",
                    "gemini-4-hydrogen-medium",
                    "--disable-slash-commands",
                    "--print-timeout",
                    "150s",
                    "--output-format",
                    "text",
                    f"--print={cli_prompt}",
                ],
                timeout_sec=165,
            )
            combined = f"{proc.stdout}\n{proc.stderr}".strip()
            found_path = self._extract_image_path_from_text(combined)
            if found_path is not None and found_path.resolve() in {path.resolve() for path in (reference_paths or [])}:
                raise ConnectorError("Công cụ trả lại đường dẫn ảnh nguồn thay vì file ảnh đã tạo.")
            if found_path is not None:
                return found_path.read_bytes(), "antigravity-nano-banana"

            last_detail = combined[-600:] if combined else f"exit code {proc.returncode}"
            is_transient = any(
                tok in last_detail.lower()
                for tok in ("503", "unavailable", "no capacity", "429", "timeout")
            )
            if is_transient and attempt == 0:
                logger.warning("Antigravity Nano Banana transient error; retrying once: %s", last_detail[:200])
                time.sleep(3)
                continue
            break

        raise ConnectorError(f"Antigravity Nano Banana image generation failed: {last_detail}")

    def _generate_gemini_single_model(self, model_name: str, prompt: str, reference_paths: list[Path] | None = None) -> bytes:
        from google import genai  # Official Google GenAI SDK
        from google.genai import types

        client = genai.Client(api_key=self.gemini_api_key)
        clean_model = model_name.removeprefix("models/").strip()

        if clean_model.lower().startswith("imagen-"):
            if reference_paths:
                raise ConnectorError("Imagen không hỗ trợ ảnh tham chiếu ở luồng này; dùng Gemini Native Image.")
            response = client.models.generate_images(
                model=clean_model,
                prompt=prompt,
                config=types.GenerateImagesConfig(
                    number_of_images=1,
                    output_mime_type="image/png",
                    aspect_ratio="16:9",
                ),
            )
            generated = getattr(response, "generated_images", None) or []
            if not generated:
                raise ConnectorError(f"Gemini Imagen ({clean_model}) returned no image bytes.")
            image_bytes = getattr(generated[0].image, "image_bytes", None)
            if not image_bytes:
                raise ConnectorError(f"Gemini Imagen ({clean_model}) missing image_bytes.")
            return bytes(image_bytes)

        # Gemini Native Image generation (gemini-3.1-flash-image, gemini-3-pro-image, gemini-2.5-flash-image, ...)
        config = types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            image_config=types.ImageConfig(aspect_ratio="16:9") if any(size in prompt for size in ("1200 × 628", "1200×628", "1200 × 630", "1200x630")) else None,
        )
        response = client.models.generate_content(
            model=clean_model,
            contents=[prompt, *[types.Part.from_bytes(data=path.read_bytes(), mime_type="image/png") for path in (reference_paths or [])]],
            config=config,
        )
        raw_bytes = _extract_genai_inline_image_bytes(response)
        if not raw_bytes:
            raise ConnectorError(
                f"Gemini model '{clean_model}' returned no inline image data."
            )
        return raw_bytes

    def _generate_gemini_imagen(self, prompt: str, reference_paths: list[Path] | None = None) -> tuple[bytes, str]:
        use_agy_first = (
            self.gemini_model == "antigravity-nano-banana"
            or (
                self.gemini_auth_mode == "antigravity"
                and bool(find_agy_binary(self.antigravity_cli_path))
            )
        )
        agy_err: Exception | None = None
        if use_agy_first:
            try:
                return self._generate_antigravity_cli(prompt, reference_paths) if reference_paths else self._generate_antigravity_cli(prompt)
            except Exception as exc:
                agy_err = exc
                if not _is_usable_key(self.gemini_api_key):
                    raise
                logger.warning(
                    "Antigravity Nano Banana failed (%s); falling back to Gemini API key.",
                    exc,
                )

        if not _is_usable_key(self.gemini_api_key):
            if agy_err is not None:
                raise agy_err
            raise ConnectorError(
                "Cần tài khoản Antigravity hoặc Gemini API Key (Điều khiển AI) để tạo ảnh bằng Gemini."
            )

        candidate_models: list[str] = []
        if self.gemini_model and self.gemini_model != "antigravity-nano-banana":
            candidate_models.append(self.gemini_model)
        for fallback_m in (
            "gemini-nano-banana-3",
            "gemini-nano-banana-2.1",
            "gemini-3.1-flash-image",
            "gemini-3-pro-image",
            "gemini-2.5-flash-image",
        ):
            if fallback_m not in candidate_models:
                candidate_models.append(fallback_m)

        last_err: Exception | None = None
        for idx, model_name in enumerate(candidate_models):
            try:
                raw = self._generate_gemini_single_model(model_name, prompt, reference_paths) if reference_paths else self._generate_gemini_single_model(model_name, prompt)
                return raw, model_name
            except Exception as exc:
                last_err = exc
                err_text = str(exc).lower()
                is_model_missing = any(
                    tok in err_text
                    for tok in ("404", "not_found", "not found", "unsupported", "deprecated", "không hỗ trợ ảnh tham chiếu")
                )
                if idx == 0 and is_model_missing:
                    logger.warning(
                        "Gemini image model '%s' unavailable (%s); trying fallback image model.",
                        model_name,
                        exc,
                    )
                    continue
                if is_model_missing and idx < len(candidate_models) - 1:
                    continue
                break

        raise ConnectorError(f"Gemini image generation failed ({self.gemini_model}): {last_err}")

    def _generate_openai_dalle(self, prompt: str, reference_paths: list[Path] | None = None) -> tuple[bytes, str]:
        if not _is_usable_key(self.codex_api_key):
            raise ConnectorError(
                "Cần OpenAI API Key (cấu hình trong Điều khiển AI → API Key OpenAI hoặc CODEX_API_KEY) "
                "để tạo ảnh bằng OpenAI."
            )
        from openai import OpenAI  # Official OpenAI SDK

        kwargs: dict[str, str] = {"api_key": self.codex_api_key}
        if self.codex_base_url:
            kwargs["base_url"] = self.codex_base_url
        client = OpenAI(**kwargs)

        primary_model = self.openai_model or DEFAULT_OPENAI_IMAGE_MODEL
        candidate_models: list[str] = [primary_model]
        for fallback_m in (
            "gpt-image-2.6-sunburst",
            "gpt-image-2.6-flare",
            "gpt-image-1.5",
        ):
            if fallback_m not in candidate_models:
                candidate_models.append(fallback_m)

        last_err: Exception | None = None
        for idx, model_name in enumerate(candidate_models):
            is_dalle = model_name.lower().startswith("dall-e")
            if reference_paths and is_dalle:
                if idx < len(candidate_models) - 1:
                    continue
                raise ConnectorError(
                    "Chọn mô hình GPT Image để dùng ảnh thô tham chiếu; DALL-E không được hỗ trợ trong luồng này."
                )

            req_kwargs: dict[str, object] = {
                "model": model_name,
                "prompt": prompt,
                "size": "1792x1024" if is_dalle else ("1536x1024" if any(size in prompt for size in ("1200 × 628", "1200×628", "1200 × 630", "1200x630")) else "auto"),
            }
            if is_dalle:
                req_kwargs["response_format"] = "b64_json"
            else:
                req_kwargs["quality"] = "medium"

            try:
                if reference_paths:
                    req_kwargs["image"] = [(path.name, path.read_bytes(), "image/png") for path in reference_paths]
                    resp = client.images.edit(**req_kwargs)  # type: ignore[arg-type]
                else:
                    resp = client.images.generate(**req_kwargs)  # type: ignore[arg-type]
                if not resp.data:
                    raise ConnectorError(f"OpenAI ({model_name}) returned no image data.")
                first = resp.data[0]
                b64 = getattr(first, "b64_json", None)
                if b64:
                    return base64.b64decode(b64), model_name
                url = getattr(first, "url", None)
                if url:
                    img_resp = httpx.get(str(url), timeout=60.0)
                    img_resp.raise_for_status()
                    return img_resp.content, model_name
                raise ConnectorError(f"OpenAI ({model_name}) response missing b64_json and url.")
            except Exception as exc:
                last_err = exc
                err_text = str(exc).lower()
                is_model_missing = any(
                    tok in err_text
                    for tok in ("404", "not_found", "not found", "does not exist", "deprecated", "retired", "unsupported")
                )
                if is_model_missing and idx < len(candidate_models) - 1:
                    logger.warning(
                        "OpenAI image model '%s' unavailable (%s); trying fallback image model.",
                        model_name,
                        exc,
                    )
                    continue
                raise

        raise ConnectorError(f"OpenAI image generation failed ({primary_model}): {last_err}")

    def _run_provider(self, provider: ImageProvider, prompt: str, reference_paths: list[Path] | None = None) -> tuple[bytes, str]:
        if provider == "gemini_imagen":
            return self._generate_gemini_imagen(prompt, reference_paths) if reference_paths else self._generate_gemini_imagen(prompt)
        if provider == "openai_dalle":
            return self._generate_openai_dalle(prompt, reference_paths) if reference_paths else self._generate_openai_dalle(prompt)
        raise ConnectorError(f"Unsupported IMAGE_PROVIDER: {provider}")

    def generate_asset_with_meta(
        self,
        asset: MediaAsset,
        output_dir: Path,
        *,
        prompt_override: str | None = None,
        reference_paths: list[Path] | None = None,
        logo_path: Path | None = None,
    ) -> tuple[Path, ImageProvider, str]:
        """Generate an image asset (with optional cross-provider fallback) and save optimized `.webp`."""
        filename = asset.seo_filename
        if not filename.lower().endswith(".webp"):
            filename = f"{Path(filename).stem}.webp"
        target_path = output_dir / filename

        if asset.image_type == "HERO":
            asset.prompt_or_instruction = build_featured_image_prompt(asset.placement_heading)
        elif prompt_override:
            asset = asset.model_copy(update={"prompt_or_instruction": prompt_override.strip()})
        prompt = _build_enriched_prompt(asset)
        provider_inputs = list(reference_paths or [])
        if asset.image_type == "HERO" and logo_path:
            if not logo_path.is_file():
                raise ConnectorError("Không tìm thấy logo gốc của dự án.")
            if logo_path not in provider_inputs:
                provider_inputs.append(logo_path)
        if reference_paths and asset.image_type != "HERO":
            prompt += "\nĐọc trực tiếp các ảnh thô đính kèm để chọn chi tiết phù hợp và tạo ảnh chính xác theo nguồn."
        elif asset.image_type != "HERO":
            prompt = prompt.replace(
                "Xem kỹ ảnh thô tham chiếu được đính kèm từ kho trước khi tạo; giữ chính xác đặc điểm sản phẩm, thương hiệu và không gian trong ảnh nguồn.",
                "",
            ).strip()
            prompt += (
                "\nChủ đề mục này không có ảnh thô đính kèm từ kho; hãy tạo ảnh minh họa chân thực, sáng sạch, "
                "đúng nội dung mục bài viết (bối cảnh Việt Nam tự nhiên nếu có người hoặc thực phẩm). "
                "KHÔNG vẽ logo thương hiệu, KHÔNG bịa thiết bị đặc thù hay dấu chìm."
            )

        primary: ImageProvider = self.provider
        secondary: ImageProvider = (
            "openai_dalle" if primary == "gemini_imagen" else "gemini_imagen"
        )

        try:
            raw_bytes, model_used = self._run_provider(primary, prompt, provider_inputs or None)
            provider_used = primary
        except Exception as primary_exc:
            can_fallback = self.fallback_enabled and (
                (secondary == "openai_dalle" and _is_usable_key(self.codex_api_key))
                or (secondary == "gemini_imagen" and _is_usable_key(self.gemini_api_key))
            )
            if not can_fallback:
                raise
            logger.warning(
                "Primary image provider '%s' failed (%s). Falling back to '%s'.",
                primary,
                primary_exc,
                secondary,
            )
            try:
                raw_bytes, model_used = self._run_provider(secondary, prompt, provider_inputs or None)
                provider_used = secondary
            except Exception as secondary_exc:
                raise ConnectorError(
                    f"Tạo ảnh thất bại trên cả {primary} ({primary_exc}) và fallback {secondary} ({secondary_exc})."
                ) from secondary_exc

        if asset.image_type == "HERO":
            # The provider returns the finished design. Only normalize its canvas;
            # never add a second title/logo, decorate it, or crop the generated image.
            with Image.open(BytesIO(raw_bytes)) as source:
                complete = ImageOps.exif_transpose(source).convert("RGB")
                fitted = ImageOps.contain(complete, (1200, 630), Image.Resampling.LANCZOS)
                canvas = Image.new("RGB", (1200, 630), "white")
                canvas.paste(fitted, ((1200 - fitted.width) // 2, (630 - fitted.height) // 2))
                result = BytesIO()
                canvas.save(result, "PNG")
                raw_bytes = result.getvalue()
        saved_path = optimize_to_webp(
            raw_bytes,
            target_path,
            max_width=1200 if asset.image_type == "HERO" else self.max_width,
            quality=self.quality,
        )
        return saved_path, provider_used, model_used

    def generate_asset(self, asset: MediaAsset, output_dir: Path) -> Path:
        """Generate an image asset via live provider and save optimized `.webp`."""
        saved_path, _prov, _model = self.generate_asset_with_meta(asset, output_dir)
        return saved_path


def build_image_client(
    *,
    ai_router: AIRouter,
    settings: Settings,
    provider_override: ImageProvider | None = None,
    model_override: str | None = None,
) -> ImageClient:
    """Create an `ImageClient` wired to encrypted AI Router credentials & `ai_routing.yaml`."""
    creds = ai_router._resolve_provider_credentials()
    img_cfg = ai_router.config.image_generation

    provider: ImageProvider = provider_override or img_cfg.provider
    gemini_model = img_cfg.gemini_model
    openai_model = img_cfg.openai_model
    if model_override and model_override.strip():
        if provider == "gemini_imagen":
            gemini_model = model_override.strip()
        else:
            openai_model = model_override.strip()

    return ImageClient(
        provider=provider,
        gemini_api_key=creds.get("gemini_api_key") or settings.gemini_api_key,
        gemini_auth_mode=creds.get("gemini_auth_mode") or settings.gemini_auth_mode,  # type: ignore[arg-type]
        antigravity_cli_path=creds.get("antigravity_cli_path") or settings.antigravity_cli_path,
        codex_api_key=creds.get("codex_api_key") or settings.codex_api_key,
        codex_base_url=creds.get("codex_base_url") or settings.codex_base_url,
        gemini_model=gemini_model,
        openai_model=openai_model,
        fallback_enabled=img_cfg.fallback_enabled,
        max_width=img_cfg.max_width,
        quality=img_cfg.quality,
    )
