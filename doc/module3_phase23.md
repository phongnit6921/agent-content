# Module 3 — nguồn trực tiếp, audit chuyên sâu và GEO

Triển khai ngày 26/12/2026, tiếp nối đợt 1. Ruleset `phase3.1`, artifact schema v3; đọc được các báo cáo cũ.

## Sử dụng

Vào **Kỹ thuật & Cảnh báo → Audit kỹ thuật**. Audit là tab mặc định của Module 3.

| Tab | Chức năng |
| --- | --- |
| Tổng quan | Độ phủ URL đã biết, số lỗi xác nhận/cần xác minh, nguồn trực tiếp và nhóm lỗi ưu tiên |
| Nguồn dữ liệu | Cấu hình kết nối hiện tại, kết quả lấy nguồn trong từng lượt, kỳ dữ liệu, lỗi collector |
| Lỗi cần xử lý | Bảng tìm kiếm, lọc mức độ/kết luận/workflow; cập nhật từng lỗi hoặc tối đa 50 lỗi đã chọn |
| Danh mục URL | Tìm/lọc toàn danh mục phía server theo URL/nguồn/trạng thái; mở bằng chứng từng URL |
| Chuyên sâu | Template, duplicate/parameters, schema graph, HTML/DOM, Google Inspection, field/lab, phiếu kỹ thuật |
| GEO & Bot | Robots theo bot, entity consistency, server logs và AI visibility đã quan sát |
| Thay đổi & xác nhận | Technical diff theo lượt và kết quả kiểm tra sau sửa |
| Lịch sử | Chọn báo cáo/bằng chứng của các lượt trước |
| Cấu hình | Phạm vi crawl, quy tắc index, kỳ nguồn và ngân sách API/render |

Các bảng hỗ trợ tìm kiếm, phân trang 25 dòng và CSV. Danh mục URL lấy từng lô 50 URL từ server; nút CSV ở đó xuất lô đang tải, các bảng khác xuất toàn bộ dòng khớp tìm kiếm. Bằng chứng mở trong hộp thoại, có nguồn URL, HTTP, kỳ vọng index, Google observation và inbound URLs.

Không đóng finding chỉ vì người dùng chọn “đã sửa”. Trạng thái chuyển `FIXED_PENDING_VERIFY`; recheck phải thu thập mới và luật phải PASS. Lỗi collector hoặc thiếu phép kiểm giữ pending.

## Nguồn trực tiếp và dữ liệu dự phòng

- Audit độc lập tự tạo connector **theo project_id**, gọi GSC, GA4 và WordPress đã cấu hình. Không cần chạy toàn pipeline hoặc tự xuất file ba dịch vụ này.
- GSC: Search Analytics dimension `page`, phân trang, mặc định tối đa 20.000 dòng; giữ metadata truncate. Dữ liệu hiệu suất không phải danh sách đầy đủ URL được Google index.
- GA4: báo cáo `fullPageUrl` cùng sessions/key events, phân trang; giữ hostname/query để không nhập nhầm website cùng property. Chỉ URL trong scope mới vào frontier.
- WordPress: GET danh mục loại nội dung REST công khai, phân trang nội dung `publish`, gồm post/page/custom post types được REST công bố. Loại attachment và nhóm `wp_*` nội bộ. Không lấy draft, không sửa CMS. Loại không REST-visible hoặc lỗi quyền được ghi giới hạn riêng.
- Mặc định kỳ GSC/GA4 90 ngày, kết thúc trước ngày audit 3 ngày; cấu hình tối đa 480 ngày. Không khẳng định API bảo đảm đầy đủ mọi URL hoặc mọi dữ liệu trong giao diện dịch vụ.
- Tắt cache connector trong lần thu thập audit. Snapshot riêng ở `09_monitoring/audit_source_snapshots/`; mỗi URL giữ metrics, kỳ và cách lấy trong evidence.
- Khi lỗi live, dùng snapshot thành công trước đó nếu cùng project; giữ nguyên timestamp/kỳ cũ, đánh `STALE_FALLBACK` và báo collection error. CSV fallback không xác nhận được kỳ/thời điểm thì ghi unknown.
- Inventory Module 1, performance snapshots, lịch sử và `url_sources.json` vẫn là nguồn bổ sung, không thay connector live. “Không có file nhập” không có nghĩa “chưa kết nối dịch vụ”.

Kết nối được cấu hình chưa chứng minh token/quyền đang hoạt động. Tab nguồn phân biệt `CONFIGURED`, `CONNECTED`, `ERROR` và cách lấy `LIVE`, `CSV`, `STALE_FALLBACK`, `STORED`, `IMPORTED`.

## Sửa phân loại HTTP và điểm số

404/410 trên URL chưa rõ mục đích và chưa có inbound trong graph là `NEEDS_REVIEW`, mức LOW. Không yêu cầu khôi phục/redirect URL lịch sử chỉ vì từng xuất hiện trong GSC. Nếu có liên kết hiện hành hoặc nằm trong sitemap/nhóm cần index, áp luật lỗi tương ứng. URL được cấu hình exclude và đã bỏ chủ ý không bị buộc trả 200.

Tách độ phủ crawl của **URL đã biết** khỏi độ phủ nguồn. Nguồn cần thiết còn thiếu/lỗi làm trạng thái health PARTIAL; điểm số chỉ áp dụng trên các phép kiểm có kết luận. Không coi review/unknown/API errors là PASS, không phạt site vì PSI 429. Không dùng 100% danh mục làm chứng nhận quét toàn website.

## Đợt 2 — khả năng hiện có

1. **Selective rendering:** tối đa 5 URL mặc định, ưu tiên JS shell/ít text, homepage/core và mẫu template. Chromium mobile 390×844; so canonical, robots, lượng text và links giữa raw/DOM. Link mới vào cùng frontier/ngân sách ban đầu. Graph gồm link HTML và DOM.
2. **Giới hạn render:** HTTP GET được chặn qua route và lấy bằng AuditHTTP, cùng scope/robots/public-network checks. Browser offline, service worker/WebSocket bị chặn. Không tải ảnh/font/media hoặc tài nguyên ngoài scope; tối đa 25 request/mẫu và cửa sổ thu thập khoảng 25 giây cộng thời gian request đang thực hiện. Website phụ thuộc CDN ngoài domain có thể render thiếu. Đây không phải mô phỏng đầy đủ Googlebot hay đo tốc độ.
3. **Template clustering:** heuristic từ body classes và mẫu cấu trúc DOM, lưu phương pháp; kết luận nhóm là HYPOTHESIS.
4. **Duplicates:** hash text chính sau khi bỏ nav/header/footer/script; exact duplicate từ 80 từ; near duplicate dùng mẫu 64 shingles, ứng viên tối đa 20.000 cặp. Kết quả là review, không tự MERGE/xóa URL. Phạm vi candidate sample/cap được công khai.
5. **Parameters:** bảng biến thể theo path và bộ query keys. Crawl trap vẫn chịu cap biến thể/độ sâu/số URL; không tự xóa query trước khi kiểm tra.
6. **Schema graph:** ngoài syntax, đối chiếu @context, @id, xung đột tên cùng ID và tham chiếu local chưa resolve. Đây là graph check cơ bản; không phải full Schema.org validator hoặc xác nhận rich-result eligibility.
7. **Hreflang:** thu alternate, kiểm tra target trong scope, HTTP/noindex/reciprocity theo mẫu. Đích ngoài scope hoặc chưa fetch ghi unknown. Chưa phải bộ kiểm locale đầy đủ.
8. **Field/lab:** lưu scope URL/origin của CrUX, ID nguồn, ba field metrics, lab LCP/CLS/TBT và Lighthouse diagnostics. Chỉ field cấp URL phù hợp mới được dùng cho kết luận URL CWV; origin chỉ là bối cảnh, lab không thay field.
9. **Inspection:** tối đa 10 URL mặc định, tối đa 100 cấu hình; ưu tiên homepage/core/canonical conflict và observed clicks. Ghi verdict, coverage, canonical, last crawl, timestamp. Bản Google đã biết, không live test. Ngân sách ứng dụng 100 lần gọi/ngày/project dùng chung audit và change monitoring; Stage 16 vẫn có trần riêng 20. Lỗi request cũng chiếm ngân sách đã giữ.
10. **Diagnostic tickets:** gom FAIL theo rule + template, owner Technical SEO/Dev, recommendation và affected URLs; metrics click/session/key events là số quan sát trong kỳ, không phải thiệt hại nhân quả hoặc tổng site. Luồng Stage 18 tiếp tục nhận incidents để tạo FIX_TECH.

## Đợt 3 — khả năng hiện có

- Ma trận robots cho Googlebot, bingbot, OAI-SearchBot và GPTBot, có nguồn chính sách và ngày kiểm registry. Search và training độc lập. Không trừ điểm vì chủ site chặn GPTBot.
- HTTP crawl bằng audit bot không chứng minh bot thật truy cập được. Log User-Agent không đủ xác minh; ghi riêng lời khai UA và bằng chứng xác minh nhà cung cấp do người dùng nhập. Không tự kiểm chứng IP của bot từ một chuỗi UA.
- Log integration qua JSON, giới hạn 10.000 bản ghi: thêm URL vào frontier, tổng requests/status, bảng theo URL/UA/status, thời điểm và nguồn xác minh. Chưa có connector trực tiếp tới hosting/CDN logs; cấu hình GSC/GA4/CMS không cấp quyền log.
- Entity consistency: so name/telephone/address của Organization/LocalBusiness/MedicalOrganization/MedicalClinic/Hospital/DiagnosticLab dùng cùng @id. Khác nhau là NEEDS_REVIEW; không tự sửa schema/thông tin y tế.
- AI visibility qua tối đa 2.000 quan sát có platform, query, surface, locale, model, timestamp và evidence. Bảng citation URL, brand mention và tỷ lệ domain citation **trong mẫu nhập**. Khi thiếu nguồn đo, hiển thị `NO_MEASURED_SOURCE`; không tạo điểm “AI visibility” dự đoán từ robots/schema. Chưa có collector đo tự động trên các giao diện AI.
- Technical diff: so run trước, scope thay đổi, HTTP/canonical/robots/content hash, finding mới và phép kiểm đã PASS. Không coi URL biến mất khỏi scope hoặc collector fail là đã sửa.
- Change impact Stage 16 giữ các mốc 14/30/60 ngày. Sửa tri-state index: không có impression + Inspection lỗi/hết ngân sách → `UNKNOWN_INDEX`, không tạo kết luận NOT_INDEXED hay ticket sửa index từ dữ liệu thiếu. Impression trong kỳ chỉ là tín hiệu lịch sử. Inspection có timestamp và được ghi là không live test. Chưa chứng minh quan hệ nhân quả giữa thay đổi và traffic/doanh thu.

Không tự sửa website, mở robots cho mọi bot, xuất bản CMS hoặc gọi AI để điền dữ liệu đo còn thiếu.

## API bổ sung

Giữ API audit đợt 1, thêm:

- `GET /api/projects/{id}/monitoring/audit-capabilities`: khả năng/cấu hình, không trả credentials.
- `GET/PUT .../audit-inputs`: log và AI observations theo project.
- `GET .../audits/{run_id}/pages?q=&source=&state=&offset=&limit=`: lọc toàn danh mục, response bảng bỏ payload evidence lớn; evidence riêng giữ chi tiết.

Artifact v3 thêm `diagnostics`, `geo`, `change_impact`, `diagnostic_tickets`, `source_coverage_status`; URL giữ `source_metrics`, template, content summary, render/Inspection nếu đã lấy. Cache artifact theo path/mtime/size tối đa 2 bản giúp bảng/evidence không parse lại toàn graph ở mỗi request; workflow finding vẫn đọc SQLite.

## Cài đặt render và vận hành

Thư viện Playwright có trong requirements. Chromium được lưu trong `data/.browsers` (hoặc biến `PLAYWRIGHT_BROWSERS_PATH`). Trên máy mới:

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = 'D:\SchoolDoSEOAgent\data\.browsers'
.\backend\.venv\Scripts\python.exe -m playwright install chromium
```

Thiếu dependency/browser hoặc lỗi render phải báo collector error; không tự giả định DOM đã đạt. Các tính năng này có thể tắt theo lượt.

Backend đang chạy phải nạp lại mã mới để có endpoint/schema mới; không dừng tiến trình đang xử lý công việc chỉ để cập nhật giao diện. Frontend cần tải lại sau build. Các báo cáo cũ giữ nguyên kết quả/ruleset, có banner yêu cầu chạy lại; không sửa đè bằng chứng lịch sử.

## Tài liệu đã đối chiếu

- [Google URL Inspection API](https://developers.google.com/webmaster-tools/v1/urlInspection.index/inspect): chỉ bản trong Google index, không live test.
- [GA4 runReport](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport): báo cáo và phân trang.
- [WordPress REST Posts](https://developer.wordpress.org/rest-api/reference/posts/): list content/status/pagination.
- [OpenAI crawlers](https://developers.openai.com/api/docs/bots): OAI-SearchBot và GPTBot độc lập.
- [Playwright network routing](https://playwright.dev/python/docs/network): route HTTP/network, giới hạn browser sampling.
