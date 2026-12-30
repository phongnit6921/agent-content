# Luồng viết duy nhất của SchoolDoSEOAgent

Cập nhật ngày 26/12/2026: **brief phù hợp → ngữ cảnh nội bộ → một lượt AI viết → QA bằng code → người duyệt**. Không có bộ chọn chế độ hay tùy chọn chấm sâu bằng AI.

## Đầu vào và cách chạy

1. **Brief:** orchestrator tái sử dụng brief cùng dự án, bài và đầu vào. Hash gồm node, Source Context, quy tắc viết và KB; thay chúng thì tạo lại brief. Brief cũ chưa có hash chỉ dùng lại khi các trường nghiệp vụ khớp và tài liệu nội bộ không mới hơn brief. Lệnh tạo brief riêng vẫn có thể chủ động tạo lại. Khi chưa có brief phù hợp, việc tạo brief là một lượt chuẩn bị riêng, ngoài lượt viết bài.
2. **Chặng 8:** đọc tài liệu dự án, xếp hạng bằng từ khóa tại máy, trích dữ kiện và quy tắc; lấy bài hiện hữu nếu REFRESH/MERGE. Không gọi AI embedding, tìm web, kiểm chứng claim hay bắt đủ nguồn ngoài. Lưu `01_fact_sheet.json`; tên `VerifiedFact` là tên model cũ, không chứng nhận đã có chuyên gia duyệt.
3. **Chặng 9:** gọi `stage9_section_writer` một lượt, trả Markdown, SEO title và meta description cùng lúc. Bật tìm kiếm trong chính lượt viết; cung cấp URL/tên miền nguồn ưu tiên, cấm đối thủ và giữ dữ kiện riêng doanh nghiệp trong phạm vi tài liệu nội bộ. Khả năng thực sự tìm/đọc web tùy provider; cờ bật tìm kiếm không phải chứng nhận đã kiểm chứng nguồn.
4. **Chuẩn bị gói bài:** làm sạch định dạng bằng code, lập vị trí ảnh chờ, trích FAQ từ bài và dựng schema. Bài quá dài hoặc metadata thiếu/sai vẫn được lưu để sửa thủ công. Không gọi AI rút ngắn, sửa metadata hoặc tự viết lại. Chưa tạo ảnh thật trong lượt viết.
5. **QA bằng code:** kiểm tra HTML nguy hiểm, H1/heading, metadata, độ dài, từ cấm, khối liên hệ bắt buộc, placeholder/ghi chú sản xuất, schema/FAQ, liên kết nội bộ và link đối thủ. Số lượng/kiểu trình bày nguồn ngoài là lưu ý cho người duyệt; không tải nguồn và không đối chiếu nội dung claim.
6. **Bàn giao:** mọi bản nháp đã tạo được đưa về `AWAITING_APPROVAL`, kể cả còn lỗi QA. Người duyệt đọc, sửa trực tiếp hoặc chủ động yêu cầu AI sửa một lượt theo ghi chú. Sau mỗi lượt sửa được yêu cầu, chỉ chạy QA code rồi quay lại người duyệt; không có vòng tự sửa.

## Báo cáo và cổng duyệt

- Báo cáo ở `10_qa_reports/{job_id}_rev{n}_qa.json`, có `review_method="code"`, `overall_score=null`, `scores={}`, không có judge provider hay điểm E-E-A-T.
- `PASS` nghĩa là đạt các phép kiểm tra kỹ thuật đã cấu hình và không còn placeholder. Không có lỗi cứng thì gói đủ điều kiện kỹ thuật cho bản nháp CMS sau các bước duyệt; đây không phải chứng nhận tính đúng của chuyên môn, nguồn hay giá.
- Còn lỗi cứng → `REVISE`, `BLOCKED`; còn dữ liệu chờ → `NEEDS_DATA_COMPLETION`. Bản bài vẫn giữ để người duyệt xử lý. Lỗi vận hành thực sự như thiếu file, lỗi provider hoặc hết ngân sách vẫn có thể đưa job về `FAILED_NEEDS_HUMAN`.
- Duyệt nội dung và đẩy CMS chạy lại code QA trên dữ liệu hiện tại. Lỗi kỹ thuật nghiêm trọng hoặc placeholder vẫn chặn. Điểm AI cũ, claim chưa kiểm của luồng cũ và xác nhận cùng provider không còn là cổng duyệt.
- Sửa trực tiếp bài trên dashboard lập báo cáo code mới, xóa điểm chấm cũ. Nút kiểm tra lại chỉ gọi code QA; API giữ tên `optional-qa` để tương thích client cũ.
- Nội dung được duyệt → đi link nội bộ → tạo/duyệt ảnh → đẩy Web. Lập kế hoạch/tạo ảnh qua API yêu cầu hoàn tất bước link. Tạo ảnh và AI chèn link là thao tác riêng sau duyệt, không tính trong lượt AI viết bài.
- `write --push-cms` không còn đẩy ngay trong lượt viết; cần đọc duyệt bản đã lưu trước.

## Cấu hình còn hiệu lực

`brand_voice.yaml` vẫn quản lý phong cách viết, độ dài, từ cấm, khối liên hệ và nguồn mục tiêu. Các quy tắc kỹ thuật ở `qa_rubric.yaml` còn được dùng. Trọng số AI, ngưỡng điểm, số vòng tự sửa, `AUTO_VERIFY_CLAIMS` và chính sách độc lập judge không bật lại luồng cũ.

Các module kiểm chứng/chấm AI cũ còn trong repo để đọc dữ liệu lịch sử và tương thích kiểm thử, nhưng không nằm trong đường chạy tạo bài, sửa bài, kiểm tra lại, lưu chỉnh sửa hay duyệt. Không có chế độ kiểm định đầy đủ song song.

Một lượt viết ở tầng nghiệp vụ không đảm bảo chỉ một HTTP request: router/provider có thể retry lỗi hoặc fallback, và model có thể tìm nhiều trang trong lượt viết. Chưa có benchmark live chứng minh thời gian cụ thể.

Mã chính: [content_pipeline.py](../backend/src/stages/content_pipeline.py), [orchestrator.py](../backend/src/core/orchestrator.py), [stage8_grounding.py](../backend/src/stages/stage8_grounding.py), [stage9_drafting_geo.py](../backend/src/stages/stage9_drafting_geo.py), [stage19_qa_deterministic.py](../backend/src/stages/stage19_qa_deterministic.py).
