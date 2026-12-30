# Kiểm tra chất lượng trước khi giao nội dung

Từ 25/12/2026, công việc mới đi qua:

`BRIEF_READY → DRAFTING → QA_CHECKING → AWAITING_APPROVAL`

Nếu có lỗi có thể sửa bằng dữ kiện đang có, hệ thống sửa đúng đoạn tối đa một lượt rồi kiểm tra lại. Bản sửa dùng patches, giữ phần không liên quan và tái sử dụng ảnh. Bài còn vấn đề sau lượt này dừng ở `FAILED_NEEDS_HUMAN`, lưu bản nháp và các nhóm cần xử lý. Thiếu nguồn bắt buộc được phát hiện trước khi gọi AI viết; thiếu dữ liệu cốt lõi không được xử lý bằng cách viết đi viết lại.

Việc duyệt nội dung, đi liên kết nội bộ, tạo/duyệt ảnh và đẩy WordPress vẫn là các bước riêng. Kiểm tra nội dung trước duyệt bỏ qua khối ảnh dự kiến có marker của hệ thống và yêu cầu đủ internal link, nhưng vẫn kiểm tra các liên kết đang tồn tại, placeholder biên tập, nguồn ngoài, metadata và nội dung.

## Yêu cầu và chứng cứ

- `stages/editorial_contract.py` cung cấp cùng quy tắc về chủ thể, phạm vi, đối tượng, giá/hiệu lực, thực thể và ngân sách từ cho tác giả và người chấm. Prompt riêng của dự án cũng nhận bộ quy tắc này.
- Cả tác giả và người chấm nhận chỉ dẫn của dự án, kể cả `knowledge_base/writing-rules.md` khi có. Dàn ý/thực thể gợi ý không được xem như bằng chứng.
- Bộ lọc nguồn loại các trường hợp rõ ràng khác đối tượng, gồm nghiên cứu chạy thận/phẫu thuật giảm cân hoặc khám tiền hôn nhân được tìm cho bài khám học sinh. Bộ lọc này cũng áp dụng cho nguồn đã cache; đây là lớp bổ sung, không thay thế thẩm định chuyên môn.
- Giới hạn tối đa số từ thống nhất giữa viết, pre-QA và QA. Rút gọn tối đa một lần; nếu chưa đạt thì giữ bản trước rút gọn và báo lỗi.
- Cờ bằng chứng phân biệt `unsupported` và `contradicted`. Việc chưa tìm thấy chứng cứ không tự chứng minh một câu sai. Khẳng định rủi ro cao chưa xác minh vẫn ngăn giao bài như kết quả đã hoàn tất.

## Báo cáo và tránh chấm lại

`QACheckResult.issues` gộp các phát hiện trùng câu giữa lớp đối chiếu nguồn và AI, giữ lý do, vị trí và bằng chứng. Các ghi chú sửa ưu tiên được giới hạn tối đa 5 nhóm; danh sách phát hiện chi tiết vẫn còn đầy đủ. Không tăng điểm hay hạ ngưỡng để làm bài đạt.

`content_fingerprint` bao gồm nội dung có giữ cấu trúc Markdown, SEO title/description, brief, bằng chứng, quy tắc dự án và rubric/prompt. Chỉ khi các phần này không đổi mới tái sử dụng đánh giá toàn văn. Khối ảnh và markup của internal link không đổi chữ được bỏ qua khi tạo fingerprint. Kiểm tra kỹ thuật vẫn chạy lại trên payload hiện tại.

Khi nội dung, metadata, nguồn hoặc quy tắc đổi, báo cáo cũ được đánh dấu `stale`; giao diện yêu cầu kiểm tra lại và không hiển thị điểm cũ như điểm của bản hiện tại. Báo cáo cũ chưa có fingerprint cũng được đánh dấu cần kiểm tra lại.

## Kiểm chứng

Các kiểm thử hồi quy ở `backend/tests/test_content_quality_flow.py` bao phủ luồng tích hợp viết/chấm, tự sửa có giới hạn, giữ ảnh, thiếu dữ liệu, nguồn sai đối tượng, gộp báo cáo và cache/fingerprint. Provider trong các kiểm thử được giả lập. Báo cáo triển khai và giới hạn xác minh ở `output/content-quality-flow-fix-20261225/`.

## Bổ sung từ lượt xác minh bằng AI thật

Khi sửa bài, lưu các yêu cầu QA cũ trong last_revision_notes và truyền cho lần chấm tiếp theo. Người chấm đối chiếu yêu cầu đã đưa ra; nếu chính câu gợi ý trước đó thiếu nguồn, phải giải thích thay đổi đánh giá và đề xuất có căn cứ. Gợi ý của QA không được coi như chứng cứ. Prompt sửa nêu rõ số từ hiện có và tổng ngân sách được tăng cho các patches. Parser FAQ ngừng trước khối liên hệ và CTA độc lập để tránh đưa chân bài vào câu trả lời cuối.

Lượt AI thật đầu tiên tăng điểm 51,50 lên 80,95 nhưng vẫn REVISE; thời gian 8 phút 27 giây. Đây là kết quả trên bản sao của một bài có sẵn, không chứng minh tốc độ sinh mới hoặc bảo đảm mọi bài sẽ đạt. Chi tiết ở output/content-quality-flow-fix-20261225/ket-qua-ai-that.md.
