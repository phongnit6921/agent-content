# TOPCOM AI Leader

Dashboard độc lập được nhân bản sạch cho TOPCOM, chạy tách biệt hoàn toàn với dự án cũ. Chưa kết nối nền tảng nào; anh kết nối lại trực tiếp tại mục **Kênh & Social**.

## Chạy dashboard

Mở PowerShell trong thư mục này và chạy:

```powershell
node --env-file=.env server.mjs
```

Truy cập `http://127.0.0.1:5196`. Lịch sử chat, cấu hình agent và kết nối nền tảng lưu riêng trong `data/leader.db`. Nội dung bài viết, DNA thương hiệu và tài liệu tri thức lưu riêng trong `data/snapshot/topcom.db`.

## Kết nối lại nền tảng & AI

- **Website / Google / Social**: vào **Kênh & Social** để cấu hình WordPress, GA4, Search Console, Google Ads, Keyword Planner, Sheets, PageSpeed, Facebook, Instagram, TikTok, Zalo.
- **Hermes (tùy chọn)**: tạo hồ sơ `topcomleader`, điền `HERMES_KEY` trong `.env`, rồi chạy `start.ps1` (cổng `8643`).
- **Gemini CLI (tùy chọn)**: đặt `TOPCOM_TEXT_ENGINE=cli` trong `.env`.
- **Kỹ năng sẵn có**: bộ `data/marketingskills` (marketing/SEO dùng chung) đã được giữ lại.

## Kiểm thử

Chạy `npm test` để kiểm tra đọc dữ liệu và các tuyến HTTP không gọi AI.
