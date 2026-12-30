# Đặt lại dữ liệu dự án và URL của menu

## Đặt lại để chạy từ đầu

Mở **Dự án & Cài đặt → Chỉnh sửa → 4. Đặt lại / Lưu trữ / Xóa**.
Khối **Đặt lại dữ liệu để chạy từ đầu** hiển thị số từ khóa, nhóm, node, bài viết,
job và file sẽ được dọn. Nhập tên miền của dự án rồi bấm **Đặt lại dữ liệu**.
Sau khi hoàn tất, chạy lại chiến lược từ Chặng 1.

Phạm vi đặt lại gồm các artifact chặng 1–6, checkpoint phân loại chặng 4,
`07_briefs`, `08_articles`, `09_monitoring`, `10_qa_reports`, các job hệ thống,
job bài viết và quyết định duyệt của đúng dự án đó.

Giữ lại bản ghi dự án, `source_context.yaml`, `brand_voice.yaml`, Knowledge Base,
file credentials, kết nối và AI routing. Lịch sử token, chi phí và audit được giữ;
liên kết của chúng với job đã xóa được chuyển thành NULL. Không gọi WordPress.

Backend chặn khi có job đang chạy trong DB, lease đang giữ hoặc tác vụ nền đang
chạy/chờ trong executor của dự án. Xác nhận tên miền được kiểm tra lại ở server.
Thao tác dùng transaction SQLite `BEGIN IMMEDIATE`; sao lưu SQLite bằng Backup API
và chuyển artifact vào `data/.backups/project-resets/{slug}/{timestamp-id}/generated/`.
`manifest.json` ghi phạm vi và kết quả. Nếu lỗi trong quá trình xử lý, transaction
rollback và các artifact đã chuyển được đưa về vị trí cũ. Liên kết symbolic/junction
trong dữ liệu cần dọn sẽ bị từ chối.

Bản sao lưu DB chứa toàn bộ DB tại thời điểm thao tác. Khi khôi phục về sau, cần
đối chiếu riêng dữ liệu dự án trong manifest để giữ các thay đổi mới của dự án khác.
Nếu tiến trình bị tắt đột ngột trong lúc chuyển file, kiểm tra manifest và thư mục
`generated/` để khôi phục các file trước khi chạy lại; không có tự phục hồi sau crash.

API:

- `GET /api/projects/{id-or-slug}/reset-data`: xem trước và trạng thái chặn.
- `POST /api/projects/{id-or-slug}/reset-data`: body `{"confirm_domain":"tomec.vn"}`.

## URL menu

| Menu | Đường dẫn |
| --- | --- |
| Tổng quan | `/dashboard` |
| Dự án & Cài đặt | `/projects` |
| Chiến lược & Topical Map | `/strategy` |
| Trung tâm Duyệt bài | `/approvals` |
| Kỹ thuật & Cảnh báo | `/monitoring` |
| Điều khiển AI & Jobs | `/ai-jobs` |

Dự án được giữ trong URL bằng slug, ví dụ `/strategy/keywords?project=tomec`.
Các tab chiến lược có đường dẫn `/strategy/draft`, `/strategy/merges`,
`/strategy/tree`, `/strategy/keywords`, `/strategy/groups`, `/strategy/coverage`;
roadmap bảng ở `/strategy`. Có thể mở trực tiếp, tải lại, sao chép liên kết, dùng
Back/Forward và mở menu ở tab mới. Liên kết cũ dạng `?nav=strategy&view=keywords`
được chuyển sang đường dẫn mới và vẫn chấp nhận project UUID cũ.

Backend có SPA fallback cho các đường dẫn này; API không tồn tại vẫn trả 404.
