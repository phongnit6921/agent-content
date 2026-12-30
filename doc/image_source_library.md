# Kho ảnh Drive / Local và hai loại ảnh bài viết

Người dùng tự cấu hình tại **Dự án & Cài đặt → Chỉnh sửa → 4. Kho ảnh**. Mục này cũng có trên đầu trang **Tạo & Duyệt ảnh**.

1. Chọn **Google Drive** rồi nhập link `https://drive.google.com/drive/folders/...`, hoặc chọn **Thư mục trên máy (Local)** và nhập đường dẫn tuyệt đối như `D:\KhoAnh\Tomec`. Local đọc trên máy đang chạy backend SEO Agent.
2. Chọn số ảnh minh họa: 1, 2 hoặc 3 ảnh, ngoài một ảnh đại diện.
3. Tải logo gốc, ưu tiên PNG trong suốt.
4. Bấm **Lưu & Đồng bộ kho ảnh**, mở danh sách để kiểm tra ảnh. Local đọc cả thư mục con; không thay đổi file gốc. Có thể bấm xem bản ảnh gốc ngay trong trình duyệt.
5. Với bài đã có slot, bấm **Lên lại slot ảnh** nếu muốn áp dụng số lượng mới. Thao tác này thay danh sách slot; ảnh bài cũ không bị tự động thay đổi khi chỉ lưu cài đặt.
6. Bấm **Tạo ảnh AI**; hệ thống tự tìm ứng viên theo toàn bộ danh mục và nội dung đoạn, rồi AI xem bảng ảnh thật để chọn 1–3 nguồn. Không cần tích ảnh cho từng slot. Có thể xem lại nguồn sau khi tạo.
7. Sửa câu chữ ảnh đại diện hoặc prompt nếu cần, bấm tạo và kiểm tra kết quả trước khi duyệt.

Prompt mặc định và phần bổ sung gửi cho bộ tạo ảnh đều bằng tiếng Việt. Các prompt tự động cũ bắt đầu bằng `Editorial illustration for the topic:` được chuyển sang mẫu tiếng Việt khi đọc bài, giữ file ảnh đã có. Cài đặt phong cách ảnh hiện có của TOMEC và Topcom đã được dịch sang tiếng Việt; bản gốc được sao lưu trong `output/image-source-fix-20261222/backup/`.

Guide thống nhất: [Ảnh đại diện TOMEC](tomec_featured_image_guide.md), được đối chiếu trực tiếp với gallery Tomec.vn ngày 22/12/2026 và nạp vào prompt.

Ảnh đại diện dùng **nguyên prompt cố định người dùng cung cấp**, định nghĩa tại `backend/src/prompts/featured_image.py`; chỉ thay tiêu đề bài viết. Prompt không nhận thêm style/negative prompt, chỉ dẫn bố cục hoặc nội dung sửa tay ở bước gửi AI. Logo gốc và ảnh phù hợp đã chọn từ kho được gửi kèm làm đầu vào. Nếu không có ảnh phù hợp thì vẫn có thể tạo với logo gốc. AI tạo ảnh hoàn chỉnh gồm logo, một câu ngắn và phần minh họa; phần mềm không ghép thêm chữ/logo hoặc áp bố cục lần nữa. Kết quả được đưa về canvas **1200×630**, giữ toàn khung và tỉ lệ (thêm nền trắng nếu tỉ lệ đầu ra khác), rồi nén WebP dưới 300.000 byte. Các ảnh minh họa trong bài giữ luồng và prompt riêng như trước.

Mô hình Gemini Native Image nhận ảnh dưới dạng phần dữ liệu ảnh; OpenAI GPT Image dùng API chỉnh sửa có ảnh đầu vào. Khi chuyển nhà cung cấp dự phòng, các ảnh tham chiếu vẫn được giữ. Luồng Antigravity được cung cấp đường dẫn ảnh trên máy và yêu cầu mở, đính kèm ảnh; luồng CLI này chưa được chạy thực tế trong lần cập nhật này. Không được âm thầm tạo ảnh chỉ từ một link Drive hoặc chỉ từ chữ nếu không tải được ảnh nguồn.

Kho được lưu riêng tại `data/projects/{project_slug}/media_library/`, được giữ khi đặt lại dữ liệu sinh của dự án. Mỗi ảnh tạo thành công lưu ID, URL Drive hoặc đường dẫn nguồn local, và SHA-256 của bản ảnh tham chiếu đã chuẩn hóa. Các thông tin này chỉ được thay khi tạo thành công; upload ảnh hoàn chỉnh thay thế sẽ xóa thông tin nguồn cũ.

Khi đổi nguồn hoặc đổi thư mục đang dùng, danh sách ảnh được xóa để cần đồng bộ lại đúng nguồn. Link Drive và đường dẫn local được giữ trong cài đặt khi chuyển nguồn qua giao diện. Logo và số ảnh minh họa dùng chung cho hai lựa chọn. Cấu hình Drive cũ tự nhận nguồn Google Drive, không cần chuyển đổi dữ liệu.

## Phạm vi hỗ trợ

- Link trực tiếp dùng thư mục và ảnh đã chia sẻ **Bất kỳ ai có đường liên kết – Người xem**. Chưa có OAuth cho thư mục riêng tư; ứng dụng không sử dụng cookie trình duyệt.
- Local không cần mạng, đọc tối đa 5.000 ảnh trong cây thư mục và dừng nếu vượt 50.000 mục. Không đi theo symlink/junction; ảnh chỉ được đọc trong thư mục đã cấu hình. Nếu đổi nội dung file, lần xem hoặc tạo kế tiếp đọc bản mới; nếu file mất, báo lỗi thay vì dùng cache cũ. File hỏng hoặc vượt giới hạn được báo khi đọc ảnh.
- Đọc cả thư mục con, nhưng mỗi thư mục phải dưới 50 mục do giới hạn bộ đọc public Drive. Gặp giới hạn hoặc lỗi quyền sẽ báo lỗi, không coi danh sách thiếu là đã đồng bộ thành công. Đồng bộ có giới hạn thời gian 45 giây.
- Nhận JPG/JPEG, PNG, WebP; ảnh tối đa 15 MB và 40 megapixel. Bản tham chiếu chuẩn hóa tối đa 1600 px, bỏ EXIF; file gốc trên Drive không bị sửa. Đồng bộ lại xóa cache nguồn để lần xem/tạo kế tiếp đọc nội dung mới.
- Cần có font Arial trên Windows hoặc DejaVu Sans trên Linux để dàn chữ tiếng Việt.
- Chưa kiểm tra với kho Drive cụ thể của người dùng và chưa gọi dịch vụ AI trả phí trong lần cập nhật này. Kiểm thử dùng ảnh mẫu và giả lập phản hồi Drive/AI, có kiểm tra dữ liệu ảnh thực tại ranh giới SDK của Gemini và OpenAI.

## Mã liên quan

- `backend/src/core/media_library.py`: cấu hình, đọc Drive, tải và kiểm tra ảnh, cô lập nguồn theo dự án.
- `backend/src/api/routes/media_library.py`: API cài đặt, đồng bộ, xem nguồn và upload logo.
- `backend/src/stages/stage11_media_assets.py`: lập kế hoạch ảnh và prompt tiếng Việt.
- `backend/src/clients/image_client.py`: truyền ảnh đầu vào, ghép logo/chữ và nén WebP.
- `frontend/src/components/projects/MediaLibrarySettings.tsx` và `MediaStudioPage.tsx`: cài đặt nguồn, tự chọn ảnh và xem lại nguồn đã dùng.
