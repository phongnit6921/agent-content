"""The user's fixed featured-image prompt. Only the article title varies."""

FEATURED_IMAGE_PROMPT = """Tạo ảnh đại diện kích thước 1200x630 cho bài viết: {title}
Trong ảnh gồm có các thành phần sau:
- Logo Tomec nhỏ ở góc trên bên trái
- 1 câu ngắn nêu nội dung chính của bài viết (nếu tiêu đề đã ngắn rồi thì lấy luôn tiêu đề)
- Phần hình ảnh minh họa (tìm trong kho ảnh của dự án xem có ảnh nào phù hợp thì dùng luôn)
- Ngoài ra không có thêm text nào khác.
Lưu ý màu sắc ảnh tươi sáng, với tông màu chủ đạo theo đúng màu sắc thương hiệu Tomec"""


def build_featured_image_prompt(title: str) -> str:
    title = " ".join(title.split())
    if not title:
        raise ValueError("Ảnh đại diện cần tiêu đề bài viết.")
    return FEATURED_IMAGE_PROMPT.format(title=title)
