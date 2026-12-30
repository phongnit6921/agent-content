"""Requirements shared by authors and reviewers, including project-specific prompts."""
from __future__ import annotations

from src.models.article import BrandVoiceConfig
from src.models.brief import ContentBrief

CONTRACT_VERSION = "2026-12-26.1-single-pass"


def editorial_contract(brief: ContentBrief, voice: BrandVoiceConfig) -> str:
    low, high = voice.target_word_count_range or brief.target_word_count_range
    return (
        "\nHỢP ĐỒNG CHẤT LƯỢNG CHUNG CHO VIẾT VÀ KIỂM DUYỆT:\n"
        "- Mỗi khẳng định phải giữ đúng chủ thể, đối tượng, thời điểm và phạm vi của nguồn. "
        "Dữ kiện chung của doanh nghiệp không tự áp dụng cho từng gói dịch vụ. "
        "Tên danh mục không chứng minh công dụng, quy trình hoặc cam kết kết quả.\n"
        "- Không suy ra ngày ban hành/hiệu lực từ tên tệp; không gọi tài liệu nội bộ là "
        "niêm yết công khai. Có thể ghi rõ giá theo tài liệu được cung cấp; chỉ khẳng định "
        "giá hiện hành khi có xác nhận. Không ghép hai fact thành một cam kết mới.\n"
        "- Dàn ý, từ khóa, required_entities, information_gain_angles và mong muốn khách hàng "
        "là mục tiêu biên tập, không phải bằng chứng. Bỏ chi tiết phụ chưa có nguồn, "
        "không tự bổ sung model máy, chứng nhận, thời hạn hoặc trải nghiệm để phủ thực thể.\n"
        "- Nguồn uy tín phải đúng chủ đề và đối tượng. Không áp nghiên cứu nhóm bệnh đặc biệt "
        "cho người khỏe mạnh hoặc hướng dẫn người lớn cho trẻ em khi chưa có căn cứ. "
        "Nguồn đặt cuối bài vẫn phải hỗ trợ chính xác khẳng định trong thân bài và FAQ.\n"
        "- Dữ kiện riêng của doanh nghiệp chỉ lấy từ tài liệu nội bộ được cung cấp. "
        "Có thể tìm và đọc nguồn chính thống trong cùng lượt viết để bổ sung kiến thức chung. "
        "Không bịa URL, giá, dịch vụ, chứng nhận hoặc coi trí nhớ mô hình là nguồn đã đọc. "
        "Thiếu bằng chứng cho chi tiết phụ thì bỏ/thu hẹp; thiếu dữ liệu cốt lõi thì ghi rõ cần bổ sung.\n"
        f"- Số URL nguồn ngoài tối thiểu theo dự án: {voice.min_external_sources}. "
        "Số lượng link và mức hỗ trợ từng khẳng định là hai phép kiểm tra riêng.\n"
        "- Phân biệt mâu thuẫn với nguồn và chưa đủ chứng cứ. Không kết luận một câu sai "
        "chỉ vì không có trong trích đoạn; không yêu cầu bịa chi tiết để đáp ứng dàn ý. "
        "Giữ cảnh báo khi chưa kiểm chứng được; chỉ trừ điểm cho vấn đề cụ thể có trích dẫn.\n"
        "- Rà đồng bộ mở bài, bảng, thân bài, FAQ và metadata; một vấn đề lặp lại cần sửa "
        "đồng bộ nhưng không tính phạt nhiều lần như các lỗi độc lập.\n"
        "- Gợi ý sửa của QA cũng KHÔNG phải bằng chứng. Người chấm chỉ đề xuất câu thay thế "
        "được nguồn đang có hỗ trợ, hoặc đề xuất bỏ phần thiếu căn cứ. Tác giả không chép "
        "một câu gợi ý vượt nguồn; ưu tiên bỏ chi tiết phụ, không thêm lời rào đón dài dòng.\n"
        f"- Tổng ngân sách {low}–{high} từ theo khoảng trắng, gồm tiêu đề, bảng, FAQ, CTA "
        "và tham khảo. Quy tắc trình bày riêng của dự án được ưu tiên.\n"
        f"- Intent: {brief.search_intent}; loại trang: {brief.page_type}. "
        f"Thực thể mục tiêu (chỉ dùng khi có căn cứ): {', '.join(brief.required_entities)}.\n"
        "- Góc nhìn mục tiêu (không tự tạo chứng cứ): "
        + "; ".join(brief.information_gain_angles) + "\n"
        "- Tuyệt đối KHÔNG chèn ghi chú nội bộ, ghi chú sản xuất, gợi ý thiết kế ảnh/infographic "
        "hoặc lời giải thích bố cục dành cho biên tập viên vào thân bài (ví dụ: 'Gợi ý minh họa "
        "cho di động', 'thay vì dựng bảng rộng khó đọc trên điện thoại', 'bảng 3 cột dưới đây giúp "
        "dễ đọc trên mobile'). Bài viết chỉ chứa nội dung cho người đọc; bước tạo ảnh/infographic "
        "được xử lý riêng sau khi duyệt nội dung.\n"
    )


def section_word_budgets(brief: ContentBrief, voice: BrandVoiceConfig) -> str:
    """Give the project prompt the same bounded allocation as the generic writer."""
    low, high = voice.target_word_count_range or brief.target_word_count_range
    target = (low + high) // 2
    contact = len(voice.default_cta_block.split())
    reserved = int(target * 0.28) + contact
    groups: list[tuple[str, int]] = []
    for heading in brief.heading_outline:
        if heading.level == "H2":
            groups.append((heading.text, 1))
        elif groups:
            name, weight = groups[-1]
            groups[-1] = (name, weight + 1)
    total = max(1, sum(weight for _, weight in groups))
    body = max(0, target - reserved)
    return (
        f"\nPHÂN BỔ TỪ: mục tiêu toàn bài {target}; mở bài, FAQ, CTA và tham khảo "
        f"dùng chung khoảng {reserved} từ. Mỗi H2 đã gồm mọi H3/H4 bên trong:\n"
        + "\n".join(f"- {name}: khoảng {body * weight // total} từ" for name, weight in groups)
        + "\nNếu dàn ý quá rộng, gộp ý và bỏ lặp, không kéo dài vượt ngân sách.\n"
    )
