# Đề xuất nâng cấp Module 3: Technical SEO & GEO Audit

Ngày phân tích: 2026-12-26. Đây là bản kiến trúc tổng thể. Đợt 1–3 đã có triển khai theo phạm vi và giới hạn ghi trong [hướng dẫn hiện hành](module3_phase23.md). Các yêu cầu tổng thể ngoài phạm vi đó vẫn là định hướng; không coi mọi hạng mục đề xuất dưới đây đã được hoàn tất.

## 1. Quyết định thiết kế

Có thể nâng cấp Module 3 thành hệ thống audit website toàn diện. Giữ chức năng giám sát hiệu suất hiện có, bổ sung một audit engine độc lập, dùng chung kho bằng chứng và cơ chế tạo ticket.

Mục tiêu: trả lời được URL nào cần xuất hiện trên tìm kiếm, hệ thống tìm kiếm có thể tìm/đọc/xử lý URL đó hay không, vấn đề nằm ở đâu, ảnh hưởng đến nhóm trang nào, cần sửa gì trước và xác nhận sửa xong bằng cách nào.

“Toàn diện” là bao phủ các nhóm vấn đề và công khai phạm vi kiểm tra. Không có nghĩa một lượt crawl quan sát được toàn bộ URL, hành vi mọi bot hoặc thuật toán xếp hạng.

## 2. Cơ sở từ code hiện tại

- `backend/src/stages/stage15_tech_audit.py`: lấy sitemap và core/pillar URL; mặc định cap 200 URL, concurrency tối đa 5; dựng inbound graph từ các trang đã lấy metadata. Link phát hiện trong HTML chưa trở thành một crawl frontier đệ quy trong chặng này.
- Stage 15 đã có HTTP errors, redirect chains, orphan/suspected orphan, noindex/canonical, title/H1, JSON-LD cơ bản và PSI mobile với hard cap 10 URL.
- Parser trong `backend/src/clients/scraper_psi_client.py` đã ghép meta robots với `X-Robots-Tag`; nên tái sử dụng nhưng giữ lại nguồn riêng khi mở rộng.
- `backend/src/clients/gsc_client.py` đã có `inspect_url`; có thể tái sử dụng cho lấy mẫu trạng thái index.
- `backend/src/stages/monitoring_pipeline.py` chạy tuần tự 14 → 18 và có runner Stage 15 độc lập. Có thể mở rộng bên trong thay vì thay toàn bộ pipeline.
- `backend/src/models/monitoring.py`: finding hiện chủ yếu gồm URL, severity, category, detail, recommendation; chưa đủ cho evidence, template grouping, confidence và vòng đời xử lý.
- `backend/src/api/routes/dashboard.py`: điểm sức khỏe hiện bằng 100 trừ tổng trọng số số lượng issue. Cách này cần thay khi mở rộng quy mô và số luật.
- `frontend/src/pages/MonitoringPage.tsx`: hiện có ba tab decay/tech/competitors; nút chạy dùng request đồng bộ. Audit dài cần chạy nền với tiến độ và hủy/tiếp tục.

Ví dụ từ snapshot LOCAL `data/projects/tomec2026/09_monitoring/tech_audits/2026-12-26_audit.json`: 200/273 URL (73,3%), 15 suspected orphan, 8 issue nhóm `CWV_POOR` do PSI trả 429, `cwv_checked=false`. Đây là bằng chứng về hạn chế báo cáo trong snapshot, không phải xác nhận website live đang có CWV kém. Lỗi đo phải chuyển sang collection error và không trừ điểm website.

## 3. Tổ chức Module 3

Ba phân hệ dùng chung dữ liệu:

1. **Website Audit:** crawl, render, rule engine, phân tích graph, kiểm tra SEO/GEO.
2. **Monitoring & Impact:** GSC/GA4, biến động kỹ thuật, change log, re-audit, theo dõi sau triển khai.
3. **Diagnostics & Tickets:** liên kết bằng chứng, gom nguyên nhân, phân ưu tiên, báo cáo và chuyển việc qua orchestrator.

Competitor watch vẫn là tác vụ tùy chọn; không làm điều kiện để audit website hoạt động.

## 4. Luồng xử lý đề xuất

```mermaid
flowchart TD
    A[Phạm vi và mục tiêu website] --> B[Kiểm tra nguồn và hạn mức]
    B --> C[Danh mục URL đa nguồn]
    C --> D[HTTP crawl và đồ thị liên kết]
    D --> E[Render có chọn lọc và API bổ sung]
    E --> F[Luật SEO và GEO theo bằng chứng]
    F --> G[Gom nguyên nhân và đối chiếu hiệu suất]
    G --> H[Ưu tiên và tạo ticket]
    H --> I[Người phụ trách triển khai]
    I --> J[Quét lại và theo dõi tác động]
    J --> C
```

### Bước A — Phạm vi, kỳ vọng và kiểm tra nguồn

Đầu vào gồm domain, subdomain được phép, locale, loại website/CMS, URL chuyển đổi, template quan trọng, quy tắc index mong muốn và giới hạn tài nguyên. Có hồ sơ WordPress/blog, local service, ecommerce, multilingual, JS app; hồ sơ bật/tắt luật phù hợp.

Ví dụ `/dich-vu/*` cần index; `/tim-kiem/*` dự kiến noindex; URL chiến dịch có thể canonical sang landing page chính. Cùng một tín hiệu `noindex` có mức độ khác nhau tùy kỳ vọng. Khi chưa biết ý định, ghi `NEEDS_REVIEW`.

Mỗi nguồn có trạng thái connected/missing/error/stale/partial, thời điểm lấy và khả năng thực tế. Thiếu GSC/GA4/log không chặn crawl cơ bản. Website không có sitemap vẫn crawl được từ homepage và các nguồn khác.

### Bước B — Danh mục URL đa nguồn

Hợp nhất từ homepage/internal links, robots và sitemap indexes, GSC, GA4 landing pages, CMS ở chế độ đọc, lịch sử crawl, server/CDN logs và danh sách người dùng nhập. Mỗi URL giữ provenance và thời điểm quan sát; URL không có trong sitemap vẫn được xử lý.

Giữ `raw_url` nguyên bản. Tạo khóa so sánh riêng theo mục đích; không xóa query, trailing slash hoặc hợp nhất HTTP/HTTPS trước khi kiểm tra redirect/canonical. Các biến thể có thể chính là bằng chứng lỗi. Chỉ coi hai URL tương đương sau khi có quy tắc hoặc bằng chứng phù hợp.

Ưu tiên trang chuyển đổi, homepage, đại diện từng template, URL mới thay đổi, URL có traffic và URL từng lỗi trước. Core URLs phải được đưa vào hàng đợi ưu tiên trước khi áp cap.

Độ phủ phải tách: URL đã biết, URL dự kiến index, URL fetch thành công, template coverage, render coverage, inspection coverage và nguồn còn thiếu. “100% sitemap” không đồng nghĩa “100% website”.

### Bước C — Crawl engine và render

- Hàng đợi URL có dedup, trạng thái lưu bền vững, checkpoint, pause/resume/cancel; mỗi run có ID riêng, không ghi đè hai lượt trong cùng ngày.
- Tôn trọng robots theo user-agent của crawler, per-host rate limit, concurrency cấu hình, backoff/Retry-After khi 429/503, timeout và giới hạn crawl traps.
- Giới hạn domain/path/query, kích thước phản hồi và ngân sách render/API. Kiểm tra đích mạng trước từng request/redirect; không tự mở rộng sang host ngoài phạm vi.
- Lưu initial/final status, từng redirect hop, headers, robots theo nguồn và bot, canonical, hreflang, links cùng anchor/vị trí/rel, metadata, main content, schema và thời gian fetch.
- Chỉ render URL/template có JS, HTML thiếu nội dung chính, tín hiệu mâu thuẫn hoặc nằm trong mẫu kiểm tra. Mở rộng mẫu khi thấy lỗi cùng template.
- So sánh HTML gốc với DOM render: nội dung, liên kết, canonical, robots, structured data và tài nguyên thiết yếu bị lỗi/chặn.
- Render bằng browser không phải mô phỏng hoàn hảo Googlebot hay mọi AI crawler. Lưu engine, thiết bị, thời gian và giới hạn quan sát.

PDF, ảnh và video có thể có giá trị tìm kiếm; kiểm tra theo loại tài nguyên, không chạy luật title/H1 của HTML lên tất cả.

### Bước D — Các nhóm luật

| Nhóm | Kiểm tra chính | Điều kiện kết luận |
|---|---|---|
| Truy cập và HTTP | DNS/TLS/HTTPS, 4xx/5xx, redirect/loop, 429, challenge/CDN, soft 404 nghi ngờ | Phân biệt lỗi origin, chặn crawler, lỗi API và sự cố tạm thời; retry xác nhận phù hợp |
| Crawl và robots | robots theo bot, tài nguyên bị chặn, sitemap discovery/format, URL noncanonical/noindex trong sitemap | `Disallow` không đồng nghĩa `noindex`; đánh giá theo ý định |
| Index và canonical | meta/header theo bot, nhiều canonical, canonical chain/đích lỗi/noindex, user-vs-Google canonical | Canonical là tín hiệu; trạng thái Google cần nguồn xác nhận và timestamp |
| Kiến trúc liên kết | broken links, click depth, orphan nghi ngờ, anchor, contextual/nav links, phân phối link đến trang quan trọng | Graph có hướng, thông tin độ phủ; không áp luật “mọi trang phải ≤3 click” |
| Trùng lặp và URL traps | exact/near duplicates, filter/sort/search/calendar/parameter bloat, taxonomy | Nội dung tương tự chưa đủ để kết luận cannibalization hay đề nghị merge |
| Render và mobile | HTML-vs-DOM, nội dung phụ thuộc tương tác, lazy-load/pagination, link không crawl được | Có bằng chứng từ mẫu render, mở rộng khi cần |
| On-page kỹ thuật | title/description, heading structure, language, main-content extraction, image attributes | Không coi mọi trang nhiều H1 hay vượt số ký tự title là lỗi nghiêm trọng |
| Structured data và entity | JSON syntax, context/graph/reference, type/property, entity IDs, dữ liệu khớp nội dung | Tách syntax, semantic/schema validity và điều kiện rich results; hỗ trợ phạm vi context đúng |
| Hiệu năng | LCP/INP/CLS field, Lighthouse diagnostics, TTFB, ảnh/font/JS/CSS theo template | Field và lab riêng; thiếu số liệu là unknown; origin fallback không đại diện chắc chắn cho từng URL |
| Quốc tế hóa | hreflang reciprocity, locale/target/canonical/indexability consistency | Chỉ bật với website đa ngôn ngữ/khu vực |
| Media và file | ảnh chính, video/PDF quan trọng, HTTP/header indexing, discovery và metadata thích hợp | Chỉ áp dụng luật tương ứng loại tài nguyên |
| Log và crawl thực tế | bot activity, waste, error rate, URL quan trọng ít được crawl, thay đổi sau deploy | Tùy quyền log; xác minh bot bằng cơ chế của nhà cung cấp, không chỉ UA |

Các mục cần dữ liệu thủ công như Page Indexing export, Crawl Stats, cấu hình Search Console hoặc CDN phải ghi rõ cách nhập. Không giả định GSC API công khai cung cấp toàn bộ báo cáo giao diện.

### Bước E — Mô hình indexability nhiều lớp

Không gộp tất cả thành một boolean `is_indexed`. Lưu riêng:

1. `expected_indexation`: index / exclude / unknown theo hồ sơ và intent.
2. `observed_access`: fetched / blocked / failed / not_tested.
3. `observed_indexability`: allowed / noindex / conflicting / unknown.
4. `canonical_observation`: declared target, target health, Google-selected canonical nếu có.
5. `google_index_observation`: kết quả Inspection hoặc import, nguồn và thời điểm.

Không có impression trong kỳ GSC chỉ cho biết chưa quan sát thấy impression, không đủ để kết luận chưa index. URL Inspection API phản ánh phiên bản Google đã biết, không phải live test URL hiện tại. Ưu tiên inspection cho trang quan trọng, URL mới/đổi và các trường hợp xung đột trong quota.

### Bước F — Hiệu năng theo hai dòng dữ liệu

Field: CrUX/RUM nếu đủ dữ liệu, tách mobile/desktop, URL/origin, cửa sổ đo và p75. Mục tiêu hiện hành: LCP ≤2,5s, INP ≤200ms, CLS ≤0,1. Không kết luận CWV pass khi chưa đủ dữ liệu cần thiết.

Lab: Lighthouse/PSI để tìm nguyên nhân; lưu điều kiện chạy, phiên bản và kết quả riêng. Không lấy Lighthouse score thay trạng thái CWV, không thay INP bằng TBT. Site ít dữ liệu field vẫn có lab diagnostics nhưng trạng thái field là `INSUFFICIENT_DATA`.

PSI 429/timeout/quota tạo `CollectionError`, lịch retry và cảnh báo độ phủ; không tạo `CWV_POOR` hoặc làm giảm điểm website.

## 5. GEO: ba tầng cần phân biệt

### 5.1. Quyền truy cập và khả năng lấy nội dung

Tạo ma trận theo nền tảng và mục đích bot: Googlebot/Google Search, Bingbot, OAI-SearchBot và các bot nhà cung cấp công bố có liên quan. Quản lý registry chính sách có nguồn và ngày kiểm tra; cấu hình nền tảng có thể đổi.

Đánh giá robots, HTTP/CDN challenge, nội dung text truy cập được, rendering dependency và các quyền sử dụng nội dung/snippet theo tài liệu từng nền tảng. Tùy chọn trong dashboard nhà cung cấp được đánh dấu manual check nếu chưa có API.

OAI-SearchBot phục vụ search, GPTBot phục vụ training; chính sách của hai bot độc lập. Chặn training theo lựa chọn chủ website không tự động bị coi là lỗi GEO. Không tự mở mọi bot. Thử đổi User-Agent chỉ là một phép thử từ IP của hệ thống audit, chưa chứng minh bot thật truy cập được; ưu tiên logs đã xác minh khi có.

### 5.2. Khả năng đọc và độ nhất quán thông tin

Đánh giá nội dung chính có lấy được không, cấu trúc có dễ hiểu không, thông tin tổ chức/tác giả/địa điểm/sản phẩm có nhất quán giữa các trang và schema không. Kiểm tra ngày cập nhật có căn cứ, nguồn dẫn có thể truy cập và thông tin độc quyền có thể kiểm chứng.

Các đề xuất về đoạn trả lời, bảng so sánh, định nghĩa và FAQ là khuyến nghị biên tập theo nhu cầu người đọc. Không đặt độ dài đoạn, số FAQ hoặc một loại schema thành điều kiện bắt buộc để được AI trích dẫn.

Với YMYL, ghi nhận bằng chứng tác giả/người duyệt/nguồn và điểm cần chuyên gia xác minh; sự hiện diện của schema hoặc tên bác sĩ không chứng minh nội dung đúng. Module 3 phát hiện và chuyển yêu cầu cho Module 2/người phụ trách; không tự thêm danh tính hoặc xác nhận chuyên môn.

Không cộng/trừ điểm Google AI visibility vì có/thiếu `llms.txt`. Google công bố không cần tệp này hay schema đặc biệt cho các tính năng generative AI. Technical readiness là điều kiện hỗ trợ tiếp cận, không phải cam kết được trích dẫn.

### 5.3. Đo sự xuất hiện thực tế

Tác vụ đo riêng, tùy dữ liệu hợp lệ: tập prompt/query gắn nhu cầu kinh doanh, ngôn ngữ/khu vực, nền tảng, model/mode, thời gian, số lần quan sát; lưu citation URL và bằng chứng câu trả lời. Phân biệt brand mention, trích dẫn domain, trích dẫn đúng trang và độ chính xác thông tin.

Báo cáo tỷ lệ xuất hiện trong MẪU đã kiểm tra, không gọi là thị phần toàn thị trường. API/model có thể khác giao diện người dùng; ghi rõ bề mặt đo. GSC/GA4 không mặc nhiên cung cấp đầy đủ citation/share-of-voice trên mọi nền tảng. Referral sessions và chuyển đổi từ AI là số đo bổ sung, có giới hạn attribution.

## 6. Evidence và rule engine

Một finding cần có tối thiểu:

```text
finding_id, rule_id, rule_version, run_id, project_id
scope: site | template | url | resource | entity
affected_urls, affected_count, template_id
observed_value, expected_value, evidence_refs
severity, confidence, business_importance
check_status, first_seen, last_seen
owner, recommendation, dependencies, verification_steps
workflow_status, suppression_reason, suppression_expires_at
```

Tách hai trục trạng thái:

- Kiểm tra: `PASS / FAIL / NEEDS_REVIEW / UNKNOWN / NOT_APPLICABLE / ERROR`.
- Xử lý finding: `OPEN / ACKNOWLEDGED / IN_PROGRESS / FIXED_PENDING_VERIFY / VERIFIED_RESOLVED / REOPENED / ACCEPTED_RISK`.

Không có dữ liệu không phải PASS. HTTP 500 thấy một lần là bằng chứng của lần quan sát đó; mức khẩn phụ thuộc URL/phạm vi và tình trạng lặp lại. Evidence đã xác nhận không tự động xác nhận giả thuyết nguyên nhân.

Rule engine nhận dữ liệu đã thu thập, trả kết quả deterministic, prerequisites và scope. Nếu thiếu prerequisite thì không chạy/ghi UNKNOWN; không dùng AI để đoán dữ liệu còn thiếu. Hỗ trợ exclusion có lý do, người phụ trách và ngày hết hạn. HTML website được xử lý như dữ liệu không đáng tin cậy khi đưa vào AI.

AI tùy chọn ở cuối: giải thích evidence, đề xuất giả thuyết root cause, soạn tóm tắt và hướng dẫn xử lý. Mọi nhận định phải dẫn `finding_id/evidence_ref`, tách fact khỏi hypothesis; không tự tăng severity hay tạo kết quả đo. AI lỗi thì báo cáo deterministic vẫn hoàn thành.

## 7. Gom nguyên nhân, ưu tiên và điểm số

Gom theo rule + template/config + đích lỗi chung. Ví dụ 180 trang service cùng noindex sau một deploy → một incident nghi vấn template kèm 180 URL. Chỉ gọi là root cause đã xác nhận khi có bằng chứng config/deploy; các quan hệ thời gian khác là giả thuyết.

Thứ tự ưu tiên:

1. Override khẩn cho lỗi đã xác nhận chặn trang chuyển đổi hoặc phạm vi lớn: site down, noindex/robots nhầm, redirect loop, lỗi di chuyển domain diện rộng.
2. Trong mỗi mức, xét business importance, số trang dự kiến index bị ảnh hưởng, traffic/conversion quan sát được, confidence và thời gian tồn tại.
3. Dùng effort để sắp thứ tự trong cùng mức; không để lỗi khẩn khó sửa bị đẩy dưới việc vặt dễ sửa. Khi chưa có dữ liệu kinh doanh, dùng nhãn ưu tiên do chủ website cấu hình và hiển thị giả định.

Không ước tính “mất X traffic/doanh thu” nếu không có mô hình/dữ liệu hỗ trợ. Cung cấp actual affected clicks/conversions của kỳ tham chiếu và ghi rõ chưa chứng minh tác động nhân quả.

Ưu tiên hiển thị blocker, nhóm lỗi, URL ảnh hưởng và coverage. Điểm health chỉ là chỉ số nội bộ phụ: chuẩn hóa theo đối tượng đã kiểm tra trong từng nhóm, trọng số/ruleset có phiên bản, không trừ vì lỗi collector, không dùng số issue thô. Có blocker nghiêm trọng thì không hiển thị nhãn “khỏe” dù điểm trung bình cao. So sánh các run chỉ khi phạm vi và ruleset tương thích hoặc chỉ ra thay đổi.

Không đưa “GEO score” tổng hợp thành dự báo được trích dẫn. Hiển thị riêng accessibility, information consistency và observed visibility.

## 8. Chuyển việc và xác nhận

Luồng qua orchestrator:

- FIX_TECH/CONFIG_REVIEW → dev, quản trị CMS/CDN hoặc SEO kỹ thuật; không chuyển thành job viết bài.
- INTERNAL_LINK_REVIEW → người phụ trách liên kết; tận dụng dữ liệu liên kết hiện có.
- CONTENT_REVIEW/REFRESH → Module 2 khi có bằng chứng nội dung cần xử lý.
- CANNIBALIZATION_REVIEW → Module 1 xem xét intent, query overlap, canonical và hiệu suất; không merge chỉ do giống title/nội dung.
- Module 4 quản lý job, ngân sách, duyệt và trạng thái phù hợp workflow hiện hành; không khôi phục các vòng AI QA cũ chỉ để phục vụ audit.

Chẩn đoán technical phải đi trước việc chuyển một URL tụt traffic sang REFRESH. Ví dụ trang bị noindex → sửa kỹ thuật, xác nhận live và chờ dữ liệu index/performance; không mặc định viết lại bài.

Ticket đóng theo hai mốc: lỗi kỹ thuật đã hết trong re-audit và kết quả tìm kiếm/kinh doanh được theo dõi sau đó. Đánh dấu sửa xong bởi người phụ trách chưa đủ để `VERIFIED_RESOLVED`. Nếu lần recheck lỗi thu thập, giữ trạng thái chưa xác nhận; nếu lỗi tái xuất hiện thì reopen.

## 9. Tích hợp vào cấu trúc hiện tại

Giữ các entry point 14–18 để tương thích:

- Stage 14 giữ giám sát hiệu suất, có thể bỏ qua nếu không kết nối dữ liệu.
- Stage 15 gọi audit engine mới gồm preflight, inventory, crawl, render, enrichment, detectors, grouping và lưu kết quả.
- Stage 16 đọc technical diff và change log, theo dõi trước/sau.
- Stage 17 chạy độc lập tùy chọn.
- Stage 18 dùng finding/incident đã gom để tạo ticket, đối chiếu technical trước content và xuất báo cáo.

Về lâu dài không dồn toàn bộ engine vào một file Stage 15. Cấu trúc đề xuất:

```text
backend/src/audit/
  runner.py, capabilities.py, inventory.py
  crawler/, rendering/, collectors/
  rules/, graph/, diagnostics/
  prioritization.py, verification.py, reporting.py
backend/src/models/audit.py
```

Giữ storage hiện có ở giai đoạn đầu; SQLite phù hợp hàng đợi, URL, edges, finding, incident, run state. Evidence lớn để file theo run_id, có retention/compression; export JSON/CSV/Markdown để xem lại. Không cần đưa thêm dịch vụ hạ tầng lớn khi chưa có quy mô yêu cầu.

API đề xuất: tạo audit job, đọc run/progress/coverage, pause/cancel/resume, truy vấn URL/finding/incident, so sánh run và recheck. Đây là endpoint mới đề xuất, chưa tồn tại. Mỗi collector có ngân sách và lỗi riêng, không làm đổ cả audit vì một nguồn tùy chọn thất bại.

## 10. Giao diện và chế độ chạy

Chế độ gợi ý:

- Quick: homepage, trang chuyển đổi và đại diện template; theo lịch ngày hoặc sau thay đổi.
- Full crawl: toàn bộ frontier trong scope/budget, lưu rõ lý do chưa crawl hết.
- Deep: full crawl + mẫu render mở rộng + Inspection + performance + log/GEO tùy nguồn.
- Recheck: chỉ incident/URL đã chọn và các dependency.
- Monitoring: so sánh kỹ thuật giữa các run, GSC/GA4 và change log theo lịch.

Dashboard có: tổng quan và data coverage, nhóm lỗi ưu tiên, URL explorer, template/graph, indexation, performance, GEO và lịch sử/recheck. Người dùng chọn một lỗi sẽ thấy bằng chứng, phạm vi ảnh hưởng, trạng thái, cách sửa và cách kiểm tra lại. Tác vụ dài chạy nền; hiển thị số URL discovered/fetched/failed, bước hiện tại và quota còn lại.

## 11. Lộ trình triển khai và tiêu chí chấp nhận

**Đợt 1 — Audit đáng tin cậy:** trạng thái/evidence mới, sửa collection errors và health score, URL inventory đa nguồn, crawl frontier, robots/indexability/canonical, graph, run IDs, async progress và recheck. Website quy mô vài trăm URL nên có khả năng crawl hết phạm vi hợp lệ trong ngân sách, không bị cap cố định 200 URL.

**Đợt 2 — Chuyên sâu:** selective rendering, template clustering, duplicates/parameters, schema graph, performance field/lab, Inspection sampling và diagnostic tickets.

**Đợt 3 — GEO và vận hành nâng cao:** bot access matrix, log integration, entity consistency, measured AI visibility nếu có nguồn và change impact. Có thể thêm các phép kiểm GEO accessibility từ đợt 1, chưa cần phụ thuộc hệ đo citation.

Các tình huống nghiệm thu quan trọng:

1. URL ngoài sitemap nhưng có link nội bộ được phát hiện và audit.
2. Crawl thiếu/thiếu nguồn không kết luận orphan chắc chắn hoặc báo full-site pass.
3. PSI 429 tạo collector error; trạng thái hiệu năng unknown và điểm site không giảm vì 429 đó.
4. Không có impression không tự gắn NOT_INDEXED.
5. Trang dự kiến noindex không bị báo lỗi; trang chuyển đổi noindex tạo blocker.
6. Raw/DOM canonical hoặc robots mâu thuẫn có evidence riêng; query/slash variants không bị làm mất trước kiểm tra.
7. 100 trang lỗi do cùng template tạo một incident với đầy đủ danh sách ảnh hưởng.
8. Chặn GPTBot nhưng cho OAI-SearchBot theo chính sách chủ site không tự bị phạt GEO search.
9. Bấm “đã sửa” chưa đóng lỗi; recheck thành công mới xác nhận, lỗi collector giữ pending.
10. Không có GSC/GA4/AI vẫn hoàn thành audit cốt lõi; báo rõ phần thiếu.

## 12. Tài liệu chính thức đã đối chiếu

- Google Search: [Optimizing for generative AI features](https://developers.google.com/search/docs/fundamentals/ai-optimization-guide).
- Google Search: [JavaScript SEO basics](https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics).
- Google Search Console API: [URL Inspection](https://developers.google.com/webmaster-tools/v1/urlInspection.index/inspect).
- Google: [Web Vitals](https://web.dev/articles/vitals).
- Google Search: [Structured data guidelines](https://developers.google.com/search/docs/appearance/structured-data/sd-policies).
- OpenAI: [Overview of crawlers](https://developers.openai.com/api/docs/bots).

Chính sách nền tảng và khả năng API cần kiểm tra lại khi triển khai; lưu reference và ngày kiểm tra theo ruleset. Các quyết định kiến trúc, nhóm ưu tiên và lộ trình trên là đề xuất dành cho SchoolDoSEOAgent.
