# Chính sách chèn link nội bộ — contextual_v3_required_service

Chọn đoạn văn → trang đích → anchor để người đọc có một bước đọc tiếp phù hợp. Cập nhật 26/12/2026: khôi phục yêu cầu link chuyên khoa/dịch vụ bắt buộc sau phản hồi của người dùng.

## Chọn và chèn

- Tối đa 4 link nội dung/bài; bắt buộc có ít nhất một link chuyên khoa hoặc dịch vụ phù hợp để hoàn tất bước Link. Không ép đủ 4 link. Đây là cấu hình ứng dụng, không phải số lượng Google yêu cầu.
- Rà soát cả candidate đã có trong brief: cùng site, còn indexable theo inventory, không thuộc negative scope, không tự trỏ/nguồn merge, không là trang cấu trúc. Giữ chỗ trong pool cho tối đa 3 ứng viên chuyên khoa/dịch vụ liên quan để các bài blog không chiếm hết danh sách.
- Tạo pool tối đa 10 URL theo chủ đề chính và các đoạn bài; gửi title/H1 và đoạn nội dung đã lưu trong cùng project nếu có. Không crawl thêm hay gọi AI để lập metadata. `target_evidence` mô tả nguồn metadata, không xác nhận trang đang sống tại thời điểm chèn.
- Một lần gọi AI chọn patch dưới H2 đầu tiên, ngoài FAQ/nguồn tham khảo/khối liên hệ/bảng/danh sách. AI phải chọn link chuyên khoa/dịch vụ phù hợp trước các bài liên quan. Nếu AI bỏ sót, code bổ sung đúng một link bắt buộc bằng anchor có sẵn; không cần thêm lượt AI.
- Anchor phải mô tả đúng đích, giữ ý phân biệt về đối tượng/mục đích. Chuẩn hóa HTML, hoa/thường, dấu tiếng Việt, dấu câu và khoảng trắng để chặn cùng anchor cho hai URL; anchor gần giống được cảnh báo.
- Mỗi đoạn tối đa một link; mỗi URL một lần. Bọc từ có sẵn là ưu tiên. Patch chỉ được đổi nhẹ tối đa 12 từ, không đổi số liệu, tên riêng nhận diện được, placeholder, ảnh, nguồn ngoài hoặc thêm HTML/đoạn mới. Đối chiếu đối tượng/mục đích với cả đoạn gốc.
- Dự phòng cho link tùy chọn chỉ khi AI không khả dụng. Riêng link chuyên khoa/dịch vụ được kiểm tra và bổ sung sau mọi lần AI nếu còn thiếu: dùng nguyên tên chuyên môn có sẵn, cho phép bỏ phần bao tiêu đề/địa danh/thương hiệu nhưng giữ nguyên đối tượng và phạm vi, ví dụ “Chuyên khoa Xét nghiệm” → “Khoa Xét nghiệm”. Nếu đã đủ 4 link hoặc đoạn phù hợp đã có link bài liên quan, thử thay đúng một link tùy chọn; chỉ cam kết thay khi chèn được link bắt buộc. Không thay nguồn ngoài hoặc đổi chữ để ép link.

## Kiểm tra và giới hạn

Python loại URL không cho phép, trùng URL/anchor, anchor rỗng/chung chung, link trước H2/trong heading, sai đối tượng/mục đích rõ ràng, quá một link/đoạn hoặc vượt trần. Khi bỏ link chỉ gỡ markup, giữ chữ. Giao diện và QA dùng chung `internal_link_policy.py`; nhãn “Đạt kiểm tra tự động” không xác nhận toàn bộ chất lượng SEO. QA không yêu cầu đủ 4 link, nhưng chặn hoàn tất bài nếu thiếu link chuyên khoa/dịch vụ. Endpoint chỉ đặt `internal_links_applied=True` khi `requirements_met=True`; thiếu đích/vị trí phù hợp thì báo chưa hoàn tất và khóa bước ảnh.

Đối tượng và mục đích chỉ được kiểm tra bằng dấu hiệu rõ ràng (hiện có nhóm cá nhân/doanh nghiệp và chuẩn bị/thời lượng/chi phí, tiếng Việt/Anh). Điều này có thể bỏ qua một liên kết vẫn có ích, và không thể chứng minh mọi liên kết còn lại đúng nghĩa. AI/người duyệt chịu trách nhiệm đánh giá ngữ nghĩa còn lại. Nội dung đã lưu có thể khác trang công khai; không coi nó là bằng chứng HTTP hiện tại.

Thống kê: `policy_version`, `selection_method`, `ai_selection_completed`, `used_llm_patches`, `verified_urls`, `violations_fixed`, `skipped_candidates`, `minimum_required=1`, `service_link_required=True`, `requirements_met`, `requirement_errors`. `used_llm_patches` chỉ đúng khi nội dung có patch AI; AI hoàn tất nhưng không chọn link được ghi riêng.

## Bài đã tạo

Triển khai code không tự viết lại bài đã duyệt hoặc gửi WordPress. Mở bước Link để xem cảnh báo mới, rồi chạy lại cho bài cần xử lý. Nếu không có link chuyên khoa/dịch vụ phù hợp, bước Link chưa hoàn tất; cần người dùng xử lý đích/vị trí rồi chạy lại.

API hỗ trợ `required_service_only=true` tại endpoint chạy link để chỉ bổ sung link bắt buộc bằng code, không gọi AI và không chèn thêm bài liên quan. Thống kê ghi `selection_method=required_service_repair` để phân biệt với lượt AI.

Nguồn tham khảo: [Google — Link best practices](https://developers.google.com/search/docs/crawling-indexing/links-crawlable).
