> Bản này mô tả phạm vi đợt 1 ban đầu. Xem [hướng dẫn đợt 1–3 hiện hành](module3_phase23.md) cho nguồn trực tiếp, render/Inspection, GEO và giao diện mới.

# Module 3 — Đợt 1: audit kỹ thuật có bằng chứng

Đã triển khai engine và giao diện trong mã nguồn. Audit độc lập không gọi AI, không cần kết nối GSC/GA4 và chỉ gửi GET đến website. Không sửa robots, canonical, nội dung hoặc redirect của website.

## Sử dụng

1. Chọn dự án → **Kỹ thuật & Cảnh báo → Audit kỹ thuật**.
2. Mở **Phạm vi và mục tiêu index** nếu cần thay ngân sách URL, khoảng cách yêu cầu, URL bổ sung hoặc quy tắc index. Mặc định 5.000 URL, concurrency 3 (giới hạn 5), khoảng cách 0,25 giây giữa các request cùng host.
3. Bấm **Chạy audit mới**. Tác vụ chạy nền, có tiến độ và lịch sử. Có thể tạm dừng, hủy hoặc tiếp tục từ hàng đợi đã lưu.
4. Xem lỗi đã xác nhận, phần cần xem xét, độ phủ, nhóm lỗi, nguồn dữ liệu và bằng chứng từng URL. Danh mục URL phân trang 50 mục.
5. Sau khi xử lý ngoài hệ thống, đánh dấu **Đã sửa — chờ kiểm tra**, rồi bấm **Kiểm tra lại sau sửa**. Chỉ kết quả PASS từ lần thu thập mới xác nhận `VERIFIED_RESOLVED`.

Recheck đợt 1 quét mới cùng cấu hình/phạm vi của lượt gốc, bổ sung các URL của lượt gốc để có đủ ngữ cảnh đồ thị. Đây chưa phải recheck tối thiểu theo dependency của từng finding. Lượt bị dừng vẫn giữ metadata đã lấy; tiếp tục không tải lại những trang đó. Muốn xác nhận thay đổi website sau khi sửa, hãy dùng recheck/new audit.

Lượt QUEUED/RUNNING không cập nhật heartbeat trong 10 phút được nhận diện INTERRUPTED khi đọc lịch sử; có thể tiếp tục thủ công. Không tự gọi lại một lượt đang sống. Mỗi dự án chỉ có một lượt audit QUEUED/RUNNING, được bảo vệ bằng ràng buộc SQLite.

## URL và nguồn dữ liệu

Engine ưu tiên homepage, core/pillar, URL người dùng cung cấp rồi hợp nhất:

- Sitemap index và các sitemap cùng phạm vi, gồm sitemap khai báo trong robots.txt.
- Internal link phát hiện trong HTML; tiếp tục khám phá các trang không có trong sitemap.
- `01_inventory.json` của Module 1 và GSC snapshot gần nhất đã lưu trong dự án.
- URL từ lượt audit trước và URL gốc/canonical/đích redirect trong quá trình khám phá.
- Các danh sách GSC/GA4/CMS/log nhập qua `09_monitoring/url_sources.json`.

Ví dụ tệp nhập (thay project_id bằng UUID của dự án):

```json
{
  "project_id": "project-uuid",
  "observed_at": "2026-12-26T08:00:00Z",
  "gsc": ["https://example.com/trang-a/"],
  "ga4": ["https://example.com/trang-b/"],
  "cms": ["https://example.com/trang-c/"],
  "logs": ["https://example.com/trang-d/"]
}
```

Nguồn nhập phải có project_id đúng. Trong đợt 1, GA4/CMS/log dùng danh sách đã nhập, không tự đọc toàn bộ API hoặc log live. Nguồn chưa có được hiển thị MISSING; nguồn lỗi không làm hỏng audit cốt lõi. Nguồn đã lưu hiển thị thời điểm gốc (hoặc unknown), không được gọi là dữ liệu live.

Phạm vi mặc định là host dự án và biến thể www của chính host đó. Không tự mở rộng sang subdomain khác hoặc website ngoài. Crawl đợt 1 tập trung HTML; tài nguyên media/PDF được để lại cho nhóm kiểm tra chuyên biệt đợt sau. URL có query, HTTP/HTTPS và trailing slash được giữ riêng; chỉ bỏ fragment và chuẩn hóa scheme/host/default port.

## Quy tắc index

Cấu hình theo thứ tự ưu tiên, dòng đầu khớp được áp dụng:

```text
exclude /tim-kiem/*
exclude /cam-on/
index /dich-vu/*
unknown /landing-page-chien-dich/*
```

Mẫu so khớp path và query bằng glob. `index` là kỳ vọng được index; `exclude` là chủ ý loại; `unknown` cần người phụ trách xác định. Không có quy tắc: homepage/core được kỳ vọng index, sitemap được coi là giả định kỳ vọng index và ghi nguồn giả định, các URL khác chưa xác định mục tiêu.

Noindex chủ ý không bị phạt. Noindex trên URL cần SEO tạo lỗi. Noindex khi chưa rõ mục tiêu tạo NEEDS_REVIEW. Không có impression trong GSC không tạo kết luận NOT_INDEXED. Google index luôn NOT_CHECKED trong đợt này, vì chưa triển khai Inspection sampling.

## Những kiểm tra đã có

- HTTP status và referrers, chuỗi/vòng lặp redirect, sitemap chứa URL redirect.
- Robots cho crawler thực tế và đánh giá riêng quy tắc Googlebot; không coi robots Disallow là noindex.
- Meta robots, meta Googlebot, X-Robots-Tag; chỉ thị `none` được xử lý như noindex/nofollow.
- Canonical tương đối được resolve đúng; giữ HTML/header canonical để tìm mâu thuẫn, đích lỗi/noindex/redirect, canonical không hợp lệ và sitemap không nhất quán.
- Đồ thị có hướng từ HTML links, inbound URLs và click depth từ homepage; redirect không tăng thêm số click.
- Orphan luôn là nghi ngờ cần xem xét, kể cả khi đã xử lý hết URL đã biết. Không tuyên bố biết toàn bộ website.
- Title, H1 thiếu cần xem xét, duplicate title cần xem xét và lỗi parse JSON-LD. Nhiều H1 không tự bị coi là lỗi.
- Dấu hiệu trang bot challenge: không dùng HTML challenge để kết luận trang đã hết noindex hoặc đạt on-page.
- PageSpeed tùy chọn tối đa 10 trang đại diện. Lỗi API/429 nằm trong CollectionError. Field LCP/INP/CLS tách riêng khỏi Lab; chỉ field được dùng cho luật CWV. Không có đủ field là thiếu dữ liệu.

Network reads có giới hạn dung lượng, thời gian, URL/query/depth và tốc độ. Kiểm tra scope/public destination trước từng redirect. Redirect đến đích chưa có chính sách robots được đưa vào hàng đợi để đọc chính sách trước khi crawl; không đi qua trang đã bị robots chặn. Có retry ngắn với Retry-After; 429 kéo dài làm dừng mở rộng lượt hiện tại và báo phạm vi thiếu.

## Kết quả và trạng thái

Các check trả `PASS / FAIL / NEEDS_REVIEW / UNKNOWN / NOT_APPLICABLE / ERROR`. Chỉ FAIL là lỗi xác nhận; UNKNOWN/ERROR không được tính là PASS.

Finding có ID ổn định theo project/rule/URL, rule version, run ID, evidence refs, observed/expected, confidence, first/last seen và workflow status. Bằng chứng gồm metadata phản hồi, redirect hops, nguồn URL, canonical, robots và links; nội dung HTML nguyên trang không được lưu trong artifact mặc định.

Nhóm incident đợt 1 gom theo rule và công khai `cause_status=HYPOTHESIS`. Việc xác nhận chung template/config cần đợt phân tích sâu hơn hoặc người phụ trách. Stage 18 dùng nhóm để tạo FIX_TECH và chặn đề xuất REFRESH/MERGE cho URL có lỗi kỹ thuật nặng đã xác nhận. Audit độc lập hiển thị các nhóm xử lý; luồng monitor 14–18 tiếp tục xuất action ticket theo cơ chế hiện có.

Điểm health v2 tính trên tỷ lệ PASS/FAIL theo nhóm kiểm tra với trọng số, không trừ theo tổng số issue. Review/unknown/lỗi collector không được coi là pass. Có blocker nghiêm trọng thì điểm bị giới hạn và trạng thái BLOCKED. Điểm chỉ đại diện phạm vi kiểm tra, kèm PARTIAL khi còn URL chưa kiểm tra, bị chặn hoặc chạm giới hạn. Không so trực tiếp điểm v2 với công thức legacy. Khi đọc snapshot legacy, lỗi PSI không đo được và suspected orphan được loại khỏi hình phạt.

Người dùng chỉ có thể đánh dấu tiếp nhận/đang xử lý/chờ xác nhận. Trạng thái VERIFIED_RESOLVED chỉ do recheck PASS; ERROR/UNKNOWN giữ chờ xác nhận, FAIL mở lại lỗi. Tiến độ và finding lifecycle được lưu qua lần khởi động.

## Lưu trữ và tương thích

```text
data/projects/{slug}/09_monitoring/
  audit_config.json
  url_sources.json                  # tùy chọn, người dùng nhập
  website_audit.sqlite3             # runs, control, URL queue, metadata, lifecycle
  tech_audits/{date}_{time}_{run_id}_audit.json
```

Artifact v2 có schema_version/ruleset_version; dữ liệu cũ vẫn đọc được. Mỗi lượt có filename riêng, không ghi đè hai lần trong một ngày. Latest đọc artifact hợp lệ mới được lưu gần nhất, không dựa vào thứ tự tên theo ngày. Không sửa snapshot lịch sử khi thay công thức điểm. Không đổi schema DB ứng dụng hiện có.

Stage 15 và lệnh CLI `audit --project ...` tiếp tục hoạt động qua facade mới và đọc audit_config của dự án. API audit độc lập tách khỏi pipeline cần GSC/GA4/AI. Nút giám sát 14–18 trên giao diện cũng chuyển sang chạy nền.

## API

Tất cả dưới `/api/projects/{project_id}/monitoring`:

| Method | Path | Công dụng |
|---|---|---|
| GET / PUT | `/audit-config` | Đọc/lưu AuditOptions của dự án |
| POST | `/audits` | Tạo lượt chạy nền, trả 202 và run_id |
| GET | `/audits` | Lịch sử 20 lượt gần nhất |
| GET | `/audits/{run_id}` | Tiến độ và tóm tắt artifact |
| GET | `/audits/{run_id}/pages?offset=0&limit=50` | Danh mục URL |
| GET | `/audits/{run_id}/evidence?url=...` | Metadata và các check của URL |
| POST | `/audits/{run_id}/control?action=pause\|cancel\|resume` | Điều khiển lượt chạy |
| POST | `/audits/{run_id}/recheck` | Lượt mới xác nhận lượt gốc |
| PATCH | `/audits/{run_id}/findings/{finding_id}` | Trạng thái do người dùng đánh dấu |

AuditOptions mặc định được định nghĩa trong `backend/src/models/audit.py`; giao diện cung cấp các tùy chọn thường dùng, API hỗ trợ thêm concurrency, max_depth, max_query_variants và max_known_urls.

## Giới hạn chủ động của đợt 1

Chưa có browser render, URL Inspection sampling, nhận dạng template tự động, near-duplicate, hreflang chuyên sâu, crawl log live, bot matrix GEO hay đo citation. Không khẳng định được Google đã index hoặc AI sẽ dẫn nguồn. Các phần này thuộc đợt 2–3 của bản thiết kế.

Kiểm thử dùng HTTP MockTransport/respx và SQLite/project tách biệt. Không chạy crawl website thật, không gọi AI thật hoặc thay đổi CMS trong quá trình nghiệm thu triển khai.
