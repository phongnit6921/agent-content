# Logic chi tiết từng chặng của SchoolDoSEOAgent

Tài liệu mô tả đầu vào, cách xử lý, đầu ra, điều kiện chuyển tiếp và giới hạn của agent trong workspace `D:\SchoolDoSEOAgent`, đối chiếu ngày 25/12/2026. Đối tượng đọc là người vận hành SEO, người biên tập và lập trình viên cần hiểu hoặc sửa agent.

**Luồng hiện tại (26/12/2026):** chỉ có **viết một lượt → QA bằng code → người duyệt**. Chặng 8 chuẩn bị tài liệu nội bộ bằng code; chặng 9 có thể tìm nguồn trong lượt viết. Không kiểm chứng claim, không gọi AI judge và không tự sửa bài. Xem [hợp đồng luồng viết hiện tại](fast_writing_flow.md). Bài NEW vẫn còn các trường rỗng trong model cũ; yêu cầu bỏ hẳn trường là việc riêng ở mục 7.6.

Đây là mô tả tĩnh theo mã nguồn, không phải biên bản xác nhận các kết nối, model AI hoặc quy trình xuất bản đã chạy thành công trên môi trường thật. Các con số ghi “mặc định” lấy từ mã nguồn/cấu hình trong repo; biến môi trường và thiết lập dự án có thể thay đổi giá trị hiệu lực.

## Mục lục

- [1. Tổng quan và thứ tự chạy thực tế](#1-tổng-quan-và-thứ-tự-chạy-thực-tế)
- [2. Đầu vào và cơ chế dùng chung](#2-đầu-vào-và-cơ-chế-dùng-chung)
- [3. Module 1 — Chiến lược, chặng 1–7](#3-module-1--chiến-lược-chặng-17)
- [4. Module 2 — Sản xuất nội dung, chặng 8–13](#4-module-2--sản-xuất-nội-dung-chặng-813)
- [5. Module 3 — Giám sát, chặng 14–18](#5-module-3--giám-sát-chặng-1418)
- [6. Module 4 — Kiểm định, chặng 19–20](#6-module-4--kiểm-định-chặng-1920)
- [7. Điều phối, duyệt và đưa bài lên WordPress](#7-điều-phối-duyệt-và-đưa-bài-lên-wordpress)
- [8. Bản đồ dữ liệu kết quả](#8-bản-đồ-dữ-liệu-kết-quả)
- [9. Điểm cần lưu ý khi đọc kết quả](#9-điểm-cần-lưu-ý-khi-đọc-kết-quả)
- [10. Điểm vào mã nguồn và tài liệu liên quan](#10-điểm-vào-mã-nguồn-và-tài-liệu-liên-quan)

## 1. Tổng quan và thứ tự chạy thực tế

### 1.1. Agent gồm những phần nào?

| Thành phần | Trách nhiệm | Khi nào chạy |
| --- | --- | --- |
| Nền tảng dùng chung | Quản lý dự án, cấu hình, AI Router, connector, SQLite, chi phí và nhật ký | Được các luồng bên dưới sử dụng |
| Module 1, chặng 1–6 | Kiểm kê website, xây topical map, nghiên cứu/gom từ khóa, chống trùng bài, lập roadmap | Khi khởi tạo hoặc cập nhật chiến lược |
| Module 1, chặng 7 | Nghiên cứu chuyên sâu cho một bài và lập content brief | Theo node, sprint, ticket hoặc job đã đối chiếu chiến lược |
| Module 2, chặng 8–13 | Chuẩn bị dữ kiện, viết bài, ảnh, metadata, schema, HTML và payload | Theo từng brief |
| Module 3, chặng 14–18 | Theo dõi hiệu suất, audit kỹ thuật, đánh giá thay đổi, đối thủ, ticket và báo cáo | Khi gọi luồng monitor/audit hoặc tác vụ tương ứng |
| Module 4, chặng 19 | QA bằng code; chặng 20 cũ ngừng dùng | Sau khi tạo bài và khi duyệt/CMS |
| Module 5, API/UI | Đưa các thao tác lên dashboard, tạo background task và stream tiến độ | Khi người dùng vận hành qua web |

**Không có một lệnh mặc định chạy tuyến tính chặng 1 → 20.** Có nhiều pipeline độc lập và các điểm dừng cho người duyệt.

### 1.2. Sơ đồ luồng chính

```mermaid
flowchart TD
    A[1–6. Chiến lược, duyệt roadmap] --> B[7. Dùng brief phù hợp hoặc tạo brief]
    B --> C[8. Ngữ cảnh nội bộ, không AI]
    C --> D[9. Một lượt AI viết và metadata, có thể tìm nguồn]
    D --> E[11–13. Vị trí ảnh chờ, schema và gói bản nháp]
    E --> F[19. QA bằng code]
    F --> G[Người duyệt nội dung]
    G -->|Chủ động yêu cầu sửa| D2[Một lượt sửa theo ghi chú]
    D2 --> E
    G -->|Duyệt| H[10. Liên kết nội bộ]
    H --> I[11. Tạo và duyệt ảnh]
    I --> J[Đẩy WordPress]
    J --> K[14–18. Giám sát]
```

Sơ đồ thể hiện luồng cần tuân theo sau điều chỉnh: duyệt nội dung → đi link → tạo/upload ảnh → duyệt ảnh → gửi CMS. Metadata/payload bản chữ có thể được chuẩn bị trước để phục vụ duyệt, sau đó cập nhật lại khi có link và ảnh. Những khác biệt của mã hiện tại được tập hợp ở mục 7.6.

### 1.3. Các khái niệm xuyên suốt

| Khái niệm | Ý nghĩa trong hệ thống |
| --- | --- |
| `project_id` | Khóa xác định dự án trong DB, connector và kiểm tra cách ly dữ liệu |
| `project_slug` | Tên thư mục làm việc của dự án |
| `node_id` | Một đơn vị nội dung trong topical map/roadmap |
| `slug` của bài | Khóa file/thư mục bài viết; bài NEW có thể có slug mà chưa cần trường URL đích ở bước chiến lược |
| `NEW` | Tạo bài mới cho intent chưa được đáp ứng |
| `REFRESH` | Cập nhật bài trên URL hiện hữu |
| `MERGE` | Viết nội dung hợp nhất từ URL đích và các URL nguồn; đề xuất xử lý trùng lặp được lưu riêng |
| `KEEP` | Giữ trang; không tự đưa vào lượt sản xuất nội dung |
| `CORE` / `OUTER` | Nội dung sát hoạt động kinh doanh / nội dung bổ trợ |
| `PILLAR` / `SUPPORTING` | Vai trò trụ cột / bài hỗ trợ trong cụm chủ đề |
| Artifact | File kết quả có cấu trúc mà chặng sau đọc lại |
| Fact / claim | Fact là dữ kiện trích từ nguồn; claim là khẳng định xuất hiện trong bài cần đối chiếu |

## 2. Đầu vào và cơ chế dùng chung

### 2.1. Bộ dữ liệu đầu vào của một dự án

Tất cả đường dẫn tương đối dưới đây tính từ `data/projects/{project_slug}/`, trừ khi ghi rõ khác đi.

| Đầu vào | Nội dung | Chặng sử dụng chính |
| --- | --- | --- |
| Bản ghi project trong SQLite | Tên, domain, ngôn ngữ, quốc gia, địa điểm, ngân sách | Tất cả pipeline |
| `source_context.yaml` | Mô tả doanh nghiệp, dịch vụ/sản phẩm, khách hàng, USP/bằng chứng, phạm vi loại trừ, đối thủ, đường dẫn KB, cấu trúc URL và trọng số dịch vụ | 1–9, 10, 12, 14–18 |
| `brand_voice.yaml` | Giọng văn, xưng hô, từ cấm, quy tắc viết, độ dài, số nguồn ngoài, CTA, phong cách ảnh | 7–13, 19 |
| `knowledge_base/` | Tài liệu nội bộ `.md`, `.txt`, `.pdf`; PDF được trích text, không có cam kết OCR cho bản scan | 7–9 |
| `knowledge_base/writing-rules.md` | Chỉ dẫn viết riêng của dự án | Brief, viết bài và ngữ cảnh QA |
| Cấu hình connector của dự án | GSC, GA4, dữ liệu keyword/SERP, WordPress, scraper/PSI, notify | Tùy chặng |
| CSV bổ sung | Keyword Planner/Ahrefs/Semrush hoặc dữ liệu GSC/GA4 tùy connector | 1, 3, 14 và các bước đọc connector |
| Kho ảnh của dự án | Ảnh nguồn, tham chiếu, nhận diện và cấu hình media | Chặng 11 và màn duyệt ảnh |
| `config/ai_routing.yaml` ở gốc repo | Provider/model, fallback, embedding và cấu hình sinh ảnh | Các bước gọi AI |
| `config/qa_rubric.yaml` ở gốc repo | Quy tắc kỹ thuật; trọng số/ngưỡng AI cũ không còn dùng trong luồng viết | 19 và orchestrator |

`SourceContext` được bổ sung các giá trị mặc định từ bản ghi project nếu YAML chưa khai báo. Runtime ép lại `project_id`/`project_slug` theo dự án đang chạy. Các đường dẫn KB được resolve và chỉ đọc trong workspace dự án.

Quy tắc viết riêng có thể thay đổi trình bày, CTA, độ dài và yêu cầu Key Takeaways. Chúng không vô hiệu hóa yêu cầu có bằng chứng cho thông tin thực tế.

### 2.2. AI Router và các kiểu xử lý

- **Python/local:** chuẩn hóa, crawl orchestration, gom graph, tính điểm, kiểm tra định dạng, sinh JSON-LD và ghi file.
- **LLM có schema:** gửi prompt và yêu cầu kết quả khớp model Pydantic; dùng cho khung chủ đề, intent, brief, viết/sửa, judge và báo cáo.
- **Embedding:** chuyển text thành vector để so độ gần chủ đề và lấy tài liệu liên quan. Nếu chỉ còn vector từ vựng dự phòng thì khả năng nhận biết ngữ nghĩa yếu hơn.
- **Connector:** lấy dữ liệu thật từ nguồn ngoài hoặc nguồn fallback đã cấu hình. Có cache/retry ở lớp connector; không phải mọi lỗi nghiệp vụ đều có thể được bỏ qua.

Provider văn bản được hỗ trợ là `gemini` và `codex`; cách xác thực có thể qua API hoặc tài khoản CLI tương ứng. Provider thực dùng phải đọc từ usage/generation metadata vì cấu hình dự án, cơ chế ép độc lập writer–judge và fallback có thể thay đổi route.

Không suy ra một task trong YAML luôn được gọi: chặng 11 hiện lập kế hoạch bằng Python; chặng 12 dựng schema bằng Python; metadata sai được chuyển người duyệt, không gọi AI sửa tự động.

### 2.3. Ngân sách, lưu tiến độ và tái sử dụng

| Cơ chế | Hành vi |
| --- | --- |
| Ngân sách USD/ngày | Mức hiệu lực là giá trị nhỏ hơn giữa ngân sách dự án và `MAX_DAILY_USD_BUDGET`; mặc định hệ thống 10 USD/ngày |
| Token cho job bài viết | Mặc định trong `Settings`: `MAX_JOB_AI_TOKENS=600000`; có thể bị `.env` ghi đè |
| Token chiến lược | Mặc định `MAX_STRATEGY_AI_TOKENS=2000000` cho job chiến lược/brief theo lô |
| Kích thước prompt | Mặc định `MAX_AI_PROMPT_CHARS=60000`; guard dừng prompt quá lớn |
| Bài viết có brief con | Billing scope liên kết để token brief không bị coi là miễn phí ngoài bài |
| Checkpoint chặng 3/4 | Lưu kết quả AI từng lô để dùng lại khi khóa ngữ cảnh/route/schema tương ứng còn khớp |
| Tiến độ chiến lược | `jobs.result_json` lưu trạng thái từng chặng, thời gian, lỗi, điểm dừng và log gần nhất |
| Điều phối bài viết | `orchestrator_jobs` lưu trạng thái, số vòng sửa, metadata và đường dẫn kết quả |

Các hạn mức được kiểm tra quanh lượt gọi; đây không phải bảo đảm số token phản hồi cuối cùng không bao giờ vượt dự trù. Số USD bằng 0 ở tài khoản CLI không đồng nghĩa không dùng token.

## 3. Module 1 — Chiến lược, chặng 1–7

### Chặng 1 — Kiểm kê URL và dữ liệu GSC

**Mục đích:** xác định website đang có những trang nào, trang nào còn dùng cho SEO, và mỗi trang đang nhận truy vấn/lưu lượng gì.

**Đầu vào**

- `source_context.yaml`, domain và thông tin dự án.
- Sitemap website; GSC khoảng 365 ngày theo chiều `page, query`.
- Scraper để đọc HTTP, redirect, canonical, robots, title và H1.
- Tùy chọn `concurrency=5`, `lookback_days=365`, `crawl_competitors=False`.

**Cách xử lý**

1. Crawl sitemap, loại URL tài nguyên như ảnh/PDF, chuẩn hóa và khử trùng URL. Khi ghép GSC có khóa bỏ khác biệt scheme và `www`.
2. Lấy dữ liệu GSC trước khi kiểm tra toàn bộ HTTP. URL cùng website chỉ có trong GSC cũng được thêm vào để phát hiện bài đã xóa/chuyển hướng ngoài sitemap.
3. Cộng clicks/impressions theo URL và truy vấn; vị trí trung bình được tính có trọng số impressions.
4. Fetch metadata cho URL sitemap và URL phát sinh từ GSC.
5. Phân loại `LIVE`, `REDIRECT`, `NOT_FOUND`, `NOINDEX`, `ERROR`, `UNKNOWN`. Trang canonical sang trang khác cũng bị loại khỏi nhóm trang sống cho phép index. Redirect thuần chuẩn hóa về cùng đích được phân biệt với redirect sang trang khác.
6. Lưu tối đa 10 truy vấn nổi bật trên mỗi URL, cùng bảng truy vấn tổng hợp toàn site.
7. Chỉ khi bật `crawl_competitors` mới lấy mẫu tối đa 200 URL HTML mỗi đối thủ. Mặc định hiện tại bỏ bước này; giám sát sitemap đối thủ nằm ở chặng 17.

**Đầu ra**

`01_inventory.json` theo model `InventoryArtifact`: `urls`, `competitors`, `gsc_queries_summary`, `status_summary`, domain, project và thời điểm tạo. Mỗi `InventoryURL` chứa sức khỏe HTTP, metadata, số liệu 12 tháng và top query.

**Chuyển tiếp và lỗi:** chặng 2/5 dùng `is_indexable_live` để chọn URL. Với artifact cũ thiếu health status, model có nhánh tương thích dựa HTTP hoặc title/H1; cần thận trọng khi dùng dữ liệu cũ. Lỗi connector không được xử lý cục bộ có thể làm pipeline thất bại; không coi inventory thiếu dữ liệu là bằng chứng website không có trang.

Nguồn: [stage1_inventory.py](../backend/src/stages/stage1_inventory.py), [inventory.py](../backend/src/models/inventory.py).

### Chặng 2 — Dựng topical map nháp và Checkpoint 1

**Mục đích:** xây bộ khung chủ đề từ hoạt động kinh doanh và nội dung sẵn có, trước khi để volume từ khóa chi phối kế hoạch.

**Đầu vào:** Source Context; `01_inventory.json` nếu có; title/path của toàn bộ URL sống; mẫu slug đối thủ nếu inventory có lưu; prompt `stage2_topical_map` và AI Router.

**Cách xử lý**

1. Nếu chưa có inventory, dựng đối tượng inventory rỗng và vẫn có thể lập khung cho website mới.
2. Chia danh sách URL theo dung lượng khoảng 18.000 ký tự mỗi lô, đưa toàn bộ URL sống qua các lô.
3. Lô đầu dựng khung chính: central entity, central search intent, các cluster, pillar, seed và subtopic.
4. Lô sau nhận danh sách cluster đã chốt và được yêu cầu bổ sung vào đúng ID, chỉ tạo cụm mới khi có mảng chủ đề khác biệt.
5. Gộp cluster trùng bằng ID/độ gần từ vựng; có thể gộp thêm qua embedding. Nếu embedding lỗi, giữ kết quả gộp từ vựng.
6. Chuẩn hóa cluster ID, loại seed/subtopic khớp `negative_scope` và ghi artifact.

**Đầu ra:** `02_topical_map_draft.json` theo `TopicalMapDraft`: `central_entity`, `central_search_intent`, danh sách cluster có `section`, kiểu pillar, `seed_keywords`, `planned_subtopics`; `checkpoint_approved=False`.

**Điểm dừng:** runner dừng tại Checkpoint 1 nếu `auto_continue=False`. Người vận hành xem/sửa khung chủ đề trước khi mở rộng từ khóa. `auto_continue=True` có thể bỏ điểm dừng này; không nên hiểu cờ approval trong file là rào chắn được mọi hàm cấp thấp tự kiểm tra.

Nguồn: [stage2_topical_map.py](../backend/src/stages/stage2_topical_map.py), [strategy_pipeline.py](../backend/src/stages/strategy_pipeline.py).

### Chặng 3 — Nghiên cứu, đo và làm sạch bộ từ khóa

**Mục đích:** biến seed của topical map thành tập từ khóa có nguồn gốc và thước đo nhu cầu rõ ràng.

**Đầu vào:** topical map, Source Context, inventory/GSC, connector keyword, CSV bổ sung và Google Ads OAuth nếu được cấu hình. Mặc định giới hạn 2.000 từ khóa; AI lọc khoảng 150 từ/lô.

**Cách xử lý**

1. Thu thập seed từ cluster; giữ seed như một lớp fallback cho các từ chuyên ngành mà nguồn mở rộng có thể bỏ sót.
2. Nếu có MCP/DataForSEO thì mở rộng keyword qua provider. Nếu thiếu thì dùng Google Autocomplete; gợi ý Autocomplete không được gán volume thị trường giả.
3. Nạp CSV nếu có: hỗ trợ biến thể header, delimiter/encoding, dòng metadata của Keyword Planner, số viết tắt và khoảng volume. Số nhập dưới dạng khoảng được parser quy đổi, nên không nên đọc như con số đo chính xác tuyệt đối.
4. Ghép truy vấn GSC đủ ngưỡng impressions, mặc định 50. Tạo proxy tiếp xúc của chính website: impressions 12 tháng / 12.
5. Nếu Google Ads sẵn sàng, bổ sung volume còn thiếu; không tự đổi độ cạnh tranh quảng cáo thành KD SEO.
6. Lớp lọc 1: chuẩn hóa Unicode NFC, whitespace/case, khử trùng, loại `negative_scope`, rác và truy vấn không hợp lệ.
7. Khi ghép bản ghi trùng, ưu tiên market volume dương; API trả 0 không ghi đè CSV có volume dương. Giữ provenance riêng và không trộn proxy GSC vào market volume.
8. Lớp lọc 2: chấm liên quan chủ đề, thu hẹp ứng viên nếu quá lớn rồi gọi AI lọc từ rác/lệch chủ đề ở nhóm không phải seed. Lưu checkpoint từng lô; nếu một lô AI lỗi thì giữ nguyên lô và ghi cảnh báo.
9. Lớp lọc 3: xếp hạng theo liên quan, nhu cầu và ưu tiên seed; áp trần quy mô, sau đó sắp xếp kết quả ổn định.

**Đầu ra:** `03_master_keywords.json` theo `MasterKeywordsArtifact`, gồm bản ghi `keyword`, `normalized_keyword`, `source`, `volume_value`, `gsc_exposure_monthly_proxy`, `metric_type`, `confidence`, provider, KD, CPC và đơn vị tiền tệ; kèm thống kê số bị lọc/cắt trần.

| `metric_type` | Cách hiểu |
| --- | --- |
| `MEASURED_MARKET_API` | Volume thị trường do API cung cấp |
| `MEASURED_MARKET_CSV` | Volume từ file người vận hành nạp |
| `GSC_EXPOSURE_PROXY` | Proxy của riêng website, không phải tổng nhu cầu trên Google |
| `UNMEASURED` | Chưa có phép đo; `volume_value=null` khác với volume đã đo bằng 0 |

**Điểm dừng tùy chọn:** `pause_after_stage3=True` và còn chặng sau sẽ dừng để xuất CSV, đo volume/KD bằng công cụ ngoài rồi nạp lại. Đây là checkpoint bổ sung, không thay Checkpoint 1/2.

Nguồn: [stage3_keyword_research.py](../backend/src/stages/stage3_keyword_research.py), [keywords.py](../backend/src/models/keywords.py).

### Chặng 4 — Gom nhóm từ khóa và phân loại intent/page type

**Mục đích:** gom các từ khóa nên được một trang xử lý vào cùng nhóm, rồi xác định kiểu nhu cầu và loại trang cần viết.

**Đầu vào:** `03_master_keywords.json`, quốc gia/ngôn ngữ, SERP provider và embedding/LLM. Ngưỡng mặc định: trùng 3 URL trong top 10 hoặc cosine embedding ≥ 0,82.

**Cách xử lý**

1. Có MCP/DataForSEO/Serper: lấy top 10 theo lô, chuẩn hóa URL và ghi ngược `serp_top10_urls` vào master keywords.
2. Tạo graph: mỗi keyword là một node; có cạnh nếu hai keyword chia sẻ ít nhất số URL theo ngưỡng. Trọng số cạnh là số URL trùng.
3. Lấy connected components. Với component từ 7 phần tử và mật độ cạnh < 0,65, dùng Louvain (`seed=42`) để giảm hiệu ứng nối dây chuyền thành nhóm quá rộng.
4. Khi thiếu SERP cho từ 2 keyword trở lên, gom phần có SERP riêng và phần thiếu bằng embedding. Serper hết credit sẽ giữ kết quả đã lấy và chuyển phần còn lại sang fallback.
5. Nếu không có SERP provider, gom toàn bộ bằng embedding. Nếu embedding lỗi, dùng vector từ vựng local và ghi phương pháp suy giảm chất lượng.
6. Chọn main keyword theo ưu tiên dữ liệu market có đo, volume, độ dài và thứ tự ổn định; phần còn lại thành secondary keywords.
7. Tính tổng market volume riêng với proxy GSC, KD trung bình và CPC trung bình trong một đơn vị tiền tệ; không cộng các đơn vị nhu cầu khác nhau.
8. Gọi `stage4_intent_classifier` theo lô tối đa mặc định 40 nhóm, đồng thời giới hạn ký tự prompt. Mỗi lô hoàn chỉnh đúng tập ID mới được lưu `.stage4_intent_checkpoint.json`.
9. Nếu phản hồi thiếu phân loại cho một nhóm thì suy luận bằng quy tắc keyword/title. Lỗi toàn bộ lượt gọi LLM có thể làm job thất bại, khác với nhánh fallback cho mục bị thiếu.

**Đầu ra:** `04_keyword_groups.json` theo `KeywordGroupsArtifact`: main/secondary keywords, demand provenance, volume, KD/CPC, SERP đại diện, `grouping_method`, intent và page type.

Intent gồm `INFORMATIONAL`, `COMMERCIAL`, `TRANSACTIONAL`, `NAVIGATIONAL`. Page type gồm `BLOG_GUIDE`, `COMPARISON`, `CATEGORY_PAGE`, `SERVICE_PRODUCT_PAGE`, `TOOL_CALCULATOR`.

**Giới hạn:** “một group cho một URL mục tiêu” là định hướng thiết kế, không phải bằng chứng chắc chắn các từ có cùng intent. Group theo lexical fallback cần được rà soát kỹ hơn group có SERP thật.

Nguồn: [stage4_serp_clustering.py](../backend/src/stages/stage4_serp_clustering.py).

### Chặng 5 — Hợp nhất chiến lược và chống cannibalization

**Mục đích:** quyết định viết mới, cập nhật, hợp nhất hay giữ lại, đồng thời tránh bỏ quên bài cũ và chủ đề quan trọng chưa đo được volume.

**Đầu vào:** inventory, topical map nháp, keyword groups, Source Context, embedding và tùy chọn LLM verifier. Chỉ URL đủ điều kiện sống/indexable được dùng làm ứng viên nội dung hiện hữu.

**Cách xử lý**

1. Tạo vector cho chủ đề nhóm, cluster/pillar/subtopic và title–H1–slug của bài cũ. Không nhồi mọi query GSC vào vector bài cũ để tránh tạo độ tương đồng giả.
2. Gắn keyword group vào cluster gần nhất và xác định vai trò pillar/supporting. Với bài hiện hữu, giữ URL thật. Với NEW, không cần sinh URL đích hoặc các trường link vào/ra ở đầu ra chiến lược; slug dùng lưu bài được xử lý khi cần, không đồng nghĩa phải có sẵn URL công khai.
3. **Lớp bảo vệ:** nhận diện trang cấu trúc/E-E-A-T như giới thiệu, liên hệ, bác sĩ, chính sách, taxonomy; nhận diện query thương hiệu/điều hướng. Các trường hợp này không bị đề xuất 301 hàng loạt chỉ vì cùng xuất hiện trên truy vấn.
4. **Lớp tìm ứng viên:** khớp ngữ nghĩa mặc định ≥ 0,80 hoặc trùng chủ đề chính rõ ràng. Nhánh GSC cần đồng thời có tín hiệu đủ mạnh: mặc định ≥ 20 impressions hoặc ≥ 3 clicks, tỷ trọng ≥ 15%, vị trí trong top 30 và đủ liên quan nội dung. Có ngoại lệ tín hiệu top 10/clicks mạnh được kiểm soát trong code.
5. Chọn URL thắng theo loại trang phù hợp, clicks của query, clicks URL, impressions và độ gần chủ đề. Không chọn chỉ theo tổng traffic.
6. **Lớp intent/phễu và cặp URL:** không gộp trang dịch vụ với bài hướng dẫn chỉ vì cùng chủ đề. So thêm URL với URL bằng cosine, token overlap và chủ đề mệnh đề chính. Cặp mạnh mặc định cosine ≥ 0,82 hoặc đạt các điều kiện từ vựng tương ứng; cặp cận ngưỡng cần bằng chứng bổ sung.
7. **Lớp LLM:** chấm các cặp còn lại thành `MERGE_301`, `DIFFERENTIATE`, `CONTENT_GAP` hoặc bỏ qua theo schema. Nếu AI kết luận URL chính chưa trả lời intent và không có cặp cần merge, có thể chuyển sang NEW. Nếu LLM không sẵn sàng, code có thể xác nhận cặp mạnh và giữ riêng cặp cận ngưỡng; đánh dấu bằng chứng chưa qua LLM.
8. Gán hành động: không có bài khớp → NEW; một bài phù hợp đang top ≤ 3 và có clicks → KEEP; còn lại thường REFRESH; có nguồn trùng đã xác nhận → MERGE. Trang bảo vệ được KEEP.
9. Giải quyết xung đột toàn cục: một URL đích không bị nhiều node tranh quyền; URL đang giữ làm đích không đồng thời là nguồn redirect; một URL nguồn chỉ thuộc một merge; MERGE hết nguồn được hạ về REFRESH/KEEP.
10. Giữ các `planned_subtopics` chưa được keyword group bao phủ, mặc định similarity < 0,72. Trước khi tạo NEW phải tìm bài sống tương ứng; nếu có thì tái sử dụng thay vì tạo bài trùng. Gắn nhãn `is_zero_volume_authority` và lý do biên tập.
11. Gắn các URL cũ còn lại vào cluster dưới dạng KEEP khi đủ bằng chứng; chạy reconciliation và xuất báo cáo coverage. Trường hợp thiếu bằng chứng được để chưa phân loại thay vì ép khớp.

**Đầu ra:** `05_topical_map_merged.json`; node có cluster, vai trò, keyword, action, bằng chứng, lý do phân biệt và thông tin nhu cầu/giá trị kinh doanh. URL đích/nguồn cannibal được dùng khi có bài hiện hữu tương ứng; bài NEW không cần các trường URL đích và link vào/ra. Xuất thêm `05_url_coverage.json`. Model `RoadmapNode` hiện tại còn phải đồng bộ với yêu cầu bỏ trường cho NEW, xem mục 7.6.

**Giới hạn:** `MERGE_301` là kết luận/đề xuất trong dữ liệu. Chặng này không ghi redirect lên server hoặc xóa bài WordPress. “Zero-volume authority” cũng có thể gồm chủ đề chưa đo, không phải mọi mục đều có phép đo volume bằng 0.

Nguồn: [stage5_merge_cannibalization.py](../backend/src/stages/stage5_merge_cannibalization.py), [strategy_reconciliation.py](../backend/src/core/strategy_reconciliation.py).

### Chặng 6 — Internal link matrix, điểm ưu tiên và roadmap

**Mục đích:** biến các node chiến lược thành kế hoạch triển khai theo tuần và quan hệ liên kết giữa các bài đã có URL.

**Đầu vào:** `05_topical_map_merged.json`, inventory/context để đối chiếu coverage; sức chứa sprint mặc định 5 bài/tuần; lateral link mặc định 3/bài supporting.

**Cách xử lý**

1. Reconcile lại bài cũ và coverage trước khi tính roadmap.
2. Tạo vector từ vựng local cho keyword từng node, không gọi LLM ở chặng này.
3. Chỉ dùng node hiện hữu có URL để lập matrix trong cùng cluster: pillar → supporting, supporting → pillar và tối đa 3 supporting liên quan nhất; loại tự liên kết.
4. Đề xuất tối đa 3 anchor từ main keyword và secondary keywords của trang nhận link.
5. Tính điểm cơ hội theo nhu cầu, KD và giá trị kinh doanh, rồi chuẩn hóa về 0–100 trong tập node hiện tại.
6. Tính điểm tổng; ưu tiên cluster theo điểm trung bình, sau đó xếp pillar trước, điểm node sau. Chia tuần bằng số slot/sức chứa; một cụm có thể kéo dài qua nhiều tuần.
7. KEEP không được xếp lịch viết. Với NEW, **không cần tạo các trường `target_url`, `internal_links_out`, `internal_links_in`**, kể cả dưới dạng chuỗi/danh sách rỗng. Chỉ lập kế hoạch chủ đề, keyword, vai trò, điểm ưu tiên và sprint. Link nội bộ được chọn và chèn ở chặng 10, **trước bước tạo ảnh**.

**Công thức đang dùng**

```text
KD mặc định nếu thiếu = 25
B = business_value_weight, giới hạn 0,1–5
D = market volume dương nếu có;
    nếu không: total_search_volume (giảm còn 85% nếu GSC_PROXY_ONLY);
    nếu vẫn thiếu/0: baseline 35 cho CORE, 15 cho OUTER

Opportunity_raw = ln(D + 1) / (KD + 10) × B
Opportunity = Opportunity_raw / max(Opportunity_raw của tập node) × 100

Section = 100 nếu CORE, 40 nếu OUTER
QuickWin = 0 nếu KEEP;
           100 nếu REFRESH/MERGE và vị trí 4–15;
           50 trong các trường hợp còn lại

Không có tín hiệu CPC:
Priority = 0,35 × Section + 0,30 × QuickWin + 0,35 × Opportunity

Có tín hiệu CPC:
Priority = 0,30 × Section + 0,25 × QuickWin
         + 0,30 × Opportunity + 0,15 × CPC_percentile

sprint_week = 1 + floor(slot / capacity)
```

Khi CPC có cả VND/USD, code dùng mốc tham chiếu cố định 25.000 VND/USD để xếp hạng; đây không phải tỷ giá cập nhật trực tiếp. Query điều hướng bị loại khỏi tập CPC thương mại.

**Đầu ra:** `06_roadmap_and_links.json` và `06_roadmap_export.csv`; node được bổ sung `priority_score`, `sprint_week`; links vào/ra chỉ áp dụng cho các node hiện hữu phù hợp. Bản ghi NEW không cần trường URL đích/link vào/ra. Có `summary_counts`, `merge_actions`, `checkpoint_approved=False`. CSV dùng header chung có thể có ô không áp dụng; không vì thế ép JSON của NEW mang các trường rỗng.

**Điểm dừng:** runner luôn trả về Checkpoint 2 sau chặng 6, kể cả khi đã dùng `auto_continue` cho chặng 2. Người vận hành xem roadmap và các merge action trước khi đưa bài vào sản xuất.

Nguồn: [stage6_links_roadmap.py](../backend/src/stages/stage6_links_roadmap.py).

### Chặng 7 — Nghiên cứu theo bài và tạo Content Brief

**Mục đích:** chuẩn bị yêu cầu viết cụ thể cho một intent, có dàn ý, thực thể, góc bổ sung giá trị và nguồn dự án.

**Đầu vào**

- Node được chọn bằng `node_id`, danh sách node, sprint hoặc mặc định sprint 1; hoặc `prepared_nodes` từ preflight.
- Có thể nhận ticket Module 3: REFRESH/MERGE/NEW_COMPETITOR_GAP; kiểm tra `project_id` của artifact.
- SERP, scraper, KB cô lập theo dự án, writing policy và Source Context.

**Cách xử lý**

1. Chọn node; với ticket thì ánh xạ gap thành NEW, kế thừa node roadmap nếu có. Ticket FIX_TECH/review không biến thành bài viết tự động.
2. Sửa lại ngữ cảnh cho ticket nhập tay cũ qua logic đối chiếu chiến lược. NEW không cần tạo URL đích hoặc danh sách link nội bộ ở brief; REFRESH/MERGE giữ URL hiện hữu. Bước chèn link được thực hiện sau duyệt nội dung và trước tạo ảnh.
3. Trước khi tạo brief, orchestrator thử tái sử dụng brief cùng dự án/bài và hash đầu vào. Brief khớp được dùng lại trước mọi lượt SERP/AI. Nếu cần tạo mới và có SERP provider, lấy top 5 organic, PAA và AI Overview khi provider trả về. Nếu không có, thử Autocomplete và đưa gợi ý vào ngữ cảnh câu hỏi liên quan; chúng không phải PAA xác thực.
4. Crawl top 5 đồng thời, lấy Markdown để rút heading và word count. Trang đối thủ lỗi có thể cho snapshot rỗng thay vì chặn toàn brief.
5. Với node chuẩn bị riêng/job nhập tay, có bước bổ sung keyword qua `keyword_supplement` để tăng ngữ cảnh cho bài.
6. Đọc KB `.md/.txt/.pdf`, chia đoạn có heading context, overlap mặc định khoảng 120 ký tự và chunk khoảng 800 ký tự; tránh bỏ mất phần cuối của đoạn dài.
7. Xếp hạng KB theo cosine + 0,25 × tỷ lệ token truy vấn trùng, lấy top 5 đoạn.
8. Gọi `stage7_content_brief` với thông tin doanh nghiệp, intent, loại trang, đối thủ, KB, policy và yêu cầu title/dàn ý. Truyền `enable_search=False`: SERP/Autocomplete vẫn do connector lấy để hiểu intent; LLM lập brief không đồng thời tự tìm thêm nguồn thực chứng.
9. Khi nhận bản brief do AI soạn, phần mềm giữ nguyên thông tin công việc đã chọn: mã bài (`node_id`), làm bài mới hay cập nhật/hợp nhất (`action_tag`), từ khóa chính/phụ; với REFRESH/MERGE thì giữ URL bài cũ. AI được đề xuất dàn ý và tiêu đề, không tự đổi bài đang xử lý. Nếu AI nêu tên tài liệu nội bộ làm căn cứ, chỉ nhận tên file đã thực sự được lấy ra ở bước 6–7; tên file không có trong tập đó sẽ bị loại. Nếu không có tên hợp lệ, code hiện dùng tối đa 3 file đã truy xuất làm tham chiếu dự phòng. Cuối cùng chỉ lưu một tiêu đề đề xuất. **“KB reference” ở đây là đường dẫn tài liệu nội bộ để truy vết brief, không phải link trong mục Tài liệu tham khảo cuối bài, và chưa chứng minh tài liệu đó hỗ trợ từng khẳng định.**
10. Khung độ dài lấy từ policy dự án nếu có, nếu không từ phản hồi brief. Mã có tính benchmark từ độ dài đối thủ, nhưng khoảng này không trực tiếp quyết định giá trị cuối; không nên diễn giải là công thức cố định bắt buộc.

**Đầu ra:** `07_briefs/{slug}_brief.json` và `{slug}_brief.md`: keyword, intent, page type, title/meta đề xuất, khung từ, H2/H3/key points, required entities, câu hỏi, information gain, tài liệu nội bộ đã truy xuất, schema types, thông tin đối thủ và keyword research. URL hiện hữu áp dụng cho REFRESH/MERGE; NEW không cần trường URL đích/link nội bộ ở bước này. Model/serializer hiện còn phải đồng bộ như mục 7.6.

Ticket được tiêu thụ chuyển `SENT_TO_MODULE1` sau khi batch tạo brief hoàn tất. Brief chỉ là chỉ dẫn; nguồn đối thủ trong snapshot không tự trở thành bằng chứng để công bố dữ kiện riêng doanh nghiệp.

Nguồn: [stage7_content_brief.py](../backend/src/stages/stage7_content_brief.py), [brief.py](../backend/src/models/brief.py).

## 4. Module 2 — Sản xuất nội dung, chặng 8–13

### Chặng 8 — Chuẩn bị ngữ cảnh nội bộ, không AI

**Đầu vào:** brief, Source Context, Brand Voice, tài liệu KB cô lập theo dự án. REFRESH/MERGE thêm URL bài cũ.

**Xử lý:** đọc/tách KB, phân biệt quy tắc viết và dữ kiện; xếp hạng từ khóa tại máy, ưu tiên tài liệu brief tham chiếu; trích phát biểu, quote, heading và nhóm dữ kiện. Không gọi embedding từ xa. Đọc bài cũ để lưu bản gốc và tóm tắt bằng code. Ghi cảnh báo thiếu giá/thông số/dữ liệu doanh nghiệp nhưng không bắt đủ nguồn ngoài trước khi viết.

**Đầu ra:** `01_fact_sheet.json` với dữ kiện trích tự động, guardrail, snapshot KB, bài cũ và cảnh báo. Nguồn/claim kiểm định từ bản cũ có thể được giữ làm lịch sử; không chạy nghiên cứu hay kiểm chứng mới. `VerifiedFact` không đồng nghĩa đã có chuyên gia xác nhận.

**Lỗi:** KEEP không được viết; lỗi đọc dữ liệu/URL bài cũ được xử lý theo khả năng của connector. Không có `SourceResearchIncomplete` do thiếu số URL nguồn ngoài trong đường viết hiện tại.

Nguồn: [stage8_grounding.py](../backend/src/stages/stage8_grounding.py), [content_pipeline.py](../backend/src/stages/content_pipeline.py).

### Chặng 9 — Một lượt viết; chỉ sửa khi người duyệt yêu cầu

**Đầu vào:** brief, dữ kiện nội bộ chặng 8, quy tắc/giọng văn dự án, URL/tên miền nguồn ưu tiên và đối thủ bị cấm. Sửa bài nhận thêm bản đã lưu và ghi chú do người dùng yêu cầu.

**Xử lý:**

1. Ghép quy tắc, intent, outline, ngân sách từ, dữ kiện doanh nghiệp, CTA và yêu cầu nguồn. Chỉ số/giá/dịch vụ doanh nghiệp phải có trong tài liệu nội bộ.
2. Gọi `stage9_section_writer` một lượt với `enable_search=True`, trả toàn bài và metadata trong cùng response. Model có thể tìm/đọc nguồn ngoài trong lượt này; không có nghiên cứu nguồn độc lập trước/sau viết.
3. Làm sạch Markdown, heading, đoạn và vị trí tham khảo bằng code. Không tự gọi editor rút ngắn, không tự sửa metadata hoặc gọi judge.
4. Khi người duyệt chủ động yêu cầu sửa, gọi một lượt `stage9_editor_polish` với exact patches và cập nhật metadata khi cần. Không tự lặp nếu còn lỗi.
5. Giữ bài quá dài/metadata sai để QA code báo lỗi và người duyệt sửa. Nội dung vẫn lưu thành bản nháp.

**Đầu ra:** `02_draft_raw.md`, `02_generation_meta.json` (provider/model, số từ, metadata, `automatic_revisions=0`, `length_exceeded`), và bản trước sửa khi có yêu cầu sửa.

**Phân công nguồn:** chặng 7 tìm intent/đối thủ khi phải tạo brief; chặng 8 cung cấp dữ liệu nội bộ; chặng 9 tìm nguồn ngoài trong lượt viết; QA chỉ đếm và kiểm tra trình bày URL. Không có bước đọc/so claim độc lập và không coi đủ link là chứng minh nội dung đúng.

**Giới hạn:** bật search không chứng minh model đã đọc mọi URL. Người duyệt kiểm tra tính phù hợp của nguồn, số liệu và chuyên môn. Router có thể retry/fallback khi lỗi; một lượt viết nghiệp vụ không phải cam kết một HTTP request hay thời gian cố định.

Nguồn: [stage9_drafting_geo.py](../backend/src/stages/stage9_drafting_geo.py), [fast_writing_flow.md](fast_writing_flow.md).

### Chặng 10 — Chèn và kiểm tra internal link, trước bước tạo ảnh

**Mục đích:** thêm link nội bộ vào ngữ cảnh phù hợp, sử dụng URL đã biết của dự án và bảo vệ phần mở đầu/heading.

**Thứ tự đã chốt:** sau khi duyệt nội dung, chạy chặng 10 để hoàn thiện link nội bộ rồi mới tạo/upload ảnh ở chặng 11. Bài NEW không cần có URL của chính nó để trỏ link tới các bài/dịch vụ đã tồn tại. Cần xem `internal_links_applied` và thống kê thực tế; tên file `03_optimized_article.md` riêng lẻ không chứng minh đã chạy chặng 10. Phần điều phối hiện chưa ép đầy đủ thứ tự này, xem mục 7.6.

**Đầu vào:** Markdown hiện tại, brief/link directives, inventory URL sống, roadmap, negative scope, độ dài tối đa và danh sách domain đối thủ.

**Cách xử lý**

1. Lấy candidate từ brief; nếu thiếu, bổ sung từ inventory cùng website. Loại trang cấu trúc, URL đích của bài, nguồn merge, trang lỗi và nội dung ngoài phạm vi.
2. Xếp hạng theo chủ đề chính và các đoạn trong bài; tạo pool tối đa khoảng 10 lựa chọn. Bổ sung title/H1 từ inventory và nội dung đã lưu khi có; giữ chỗ cho ứng viên chuyên khoa/dịch vụ liên quan trong pool.
3. Gọi `stage10_link_injector` một lần để chọn đồng thời đoạn → đích → anchor, sửa từng đoạn dưới H2 đầu tiên. **Tối đa 4 link, bắt buộc ít nhất một link chuyên khoa/dịch vụ phù hợp**; không ép đủ 4. Sau AI, code bổ sung link bắt buộc nếu bị bỏ sót, kể cả khi AI trả danh sách rỗng.
4. Chỉ nhận patch thuộc đoạn hợp lệ, mỗi đoạn tối đa một link; giới hạn thay đổi 12 từ, bảo toàn số liệu, tên riêng được nhận diện, placeholder/nguồn ngoài/ảnh và trần bài. Kiểm tra đối tượng/mục đích dựa cả trên đoạn gốc để tránh AI đổi câu nhằm hợp thức hóa link.
5. Python bỏ link ngoài whitelist, link trong heading/trước H2, self-link/URL bị loại, lặp URL, anchor rỗng/chung chung, trùng anchor chuẩn hóa cho các đích khác nhau, sai đối tượng/mục đích rõ ràng hoặc vượt tối đa; giữ nguyên chữ. Nguồn ngoài được bảo toàn; domain đối thủ có thể bị loại.
6. Nhánh dự phòng cho link tùy chọn chỉ chạy khi AI không khả dụng. Riêng link chuyên khoa/dịch vụ bắt buộc được bổ sung bằng nguyên cụm tên chuyên môn đã có (ví dụ “Khoa Xét nghiệm”); có thể thay một link bài liên quan khi hết chỗ. Không cắt cụm con chung chung, không thêm câu và không ép đủ 4 link. Nếu vẫn thiếu link bắt buộc, báo chưa hoàn tất và không mở bước ảnh. Ghi lý do bỏ qua trong thống kê. QA và giao diện dùng chung chẩn đoán anchor/vị trí; các suy luận ngữ nghĩa vẫn cần người xem.
7. Ghi bài đã đi link, dựng HTML, chạy lại Pre-QA và cập nhật `internal_links_applied` cùng thống kê vào metadata job; chuyển kết quả này làm đầu vào bước ảnh. Nếu chạy lại trên bài cũ đã có ảnh, helper có thể tách/gắn lại block ảnh để bảo toàn asset; đây là nhánh tái xử lý, không phải thứ tự chính.

**Đầu ra:** Markdown đã chèn link, thống kê `injected_count`, `verified_urls`, `violations_fixed`, `service_or_specialty_count`, `used_llm_patches`; cập nhật brief candidate, `03_optimized_article.md`, HTML, Pre-QA và payload.

**Giới hạn:** whitelist từ inventory là bằng chứng đã biết URL ở thời điểm inventory, không phải mọi link đều được HTTP check lại lúc chèn. Cờ `internal_links_applied=True` xác nhận đã chạy bước, không bảo đảm đủ 4 link; phải xem thống kê. Không đặt điều kiện phải có ảnh trước khi chạy link; điều kiện mở bước ảnh cần dựa trên hoàn tất nội dung và bước link. Đây là yêu cầu thứ tự cần đồng bộ trong API/UI.

Chính sách `contextual_v3_required_service` và các giới hạn kiểm tra được mô tả tại [internal_linking_policy.md](internal_linking_policy.md). Các bài đã đi link không tự động bị viết lại khi cập nhật code; màn hình duyệt sẽ đánh dấu vấn đề hiện có và người dùng có thể chạy lại bước link.

Nguồn: [stage10_internal_links.py](../backend/src/stages/stage10_internal_links.py), [approvals.py](../backend/src/api/routes/approvals.py).

### Chặng 11 — Lập kế hoạch ảnh, tạo ảnh hoặc nhận ảnh tải lên

**Mục đích:** xác định ảnh nào minh họa cho mục nào, chuẩn bị prompt/alt/tên file và quản lý ảnh độc lập với việc viết lại bài.

**Đầu vào theo thứ tự đã chốt:** Markdown đã duyệt và đã qua chặng 10, brief, phong cách ảnh dự án, kho ảnh nguồn/nhận diện, cấu hình image generation và `image_mode`.

**Cách xử lý**

1. Trích heading và chọn vị trí. Planner hiện tại là Python: 1 HERO, 1 DIAGRAM/infographic và 1–2 ILLUSTRATION theo số minh họa của thư viện; tổng thường 3–4 asset.
2. HERO có yêu cầu 1200×628, câu tiêu đề ngắn và chừa việc ghép logo/chữ cho phần mềm. Infographic ưu tiên mục bảng/quy trình/so sánh. Ảnh bối cảnh ưu tiên ảnh thô tham chiếu phù hợp.
3. Sinh ID, heading đặt ảnh, prompt tiếng Việt, SEO filename `.webp`, alt text và thumbnail text.
4. `placeholder`: chỉ ghi kế hoạch/vị trí, không gọi model tạo ảnh. `generate`: gọi image client, xử lý ảnh, nén WebP và lưu local asset. Ảnh loại `REAL_PHOTO_PLACEHOLDER` trong dữ liệu được giữ để người dùng bổ sung ảnh thật.
5. Từng lỗi sinh ảnh được thu thập trong metadata/audit; không được hiểu có manifest là ảnh đã tạo thành công.
6. Khi sửa bài, tái sử dụng manifest và ảnh cũ sau kiểm tra đường dẫn/file; tránh tạo lại toàn bộ ảnh vì sửa chữ.
7. Luồng chính mở tạo/upload ảnh sau khi đã duyệt nội dung **và hoàn tất bước đi link**. Replan/tạo lại ảnh làm việc trên bản chữ đã hoàn thiện link. Các thao tác media đồng bộ lại manifest, Markdown, HTML, schema và payload qua helper tương ứng; không tự viết lại bài chỉ để tạo ảnh.

**Đầu ra:** `04_media_manifest.json`, các file trong `assets/`, block ảnh trong Markdown và dữ liệu media của payload: loại ảnh, vị trí, prompt, alt, file local, tham chiếu và CMS media ID/URL khi đã upload.

**Thứ tự và lỗi:** theo luồng đã chốt, tạo ảnh theo sau bước link. Mã hiện tại vẫn có thể lập kế hoạch placeholder trong lượt viết, và đường gọi cấp thấp có thể truyền `generate`; cần đồng bộ phần điều phối theo mục 7.6. Thứ tự chọn mode trong stage là tham số → Settings → YAML. Planner không gọi `stage11_media_planner` chỉ vì task đó còn trong cấu hình. Kiểm tra sẵn sàng ảnh được thực hiện lại ở cổng duyệt.

Nguồn: [stage11_media_assets.py](../backend/src/stages/stage11_media_assets.py), [media_library.py](../backend/src/core/media_library.py), [image_client.py](../backend/src/clients/image_client.py).

### Chặng 12 — Metadata, FAQ và JSON-LD bằng code

**Đầu vào:** Markdown, metadata từ lượt viết hoặc bản người dùng sửa, brief và media manifest.

**Xử lý:** giữ metadata được cung cấp, trích FAQ/HowTo từ đúng nội dung bài, dựng schema theo loại trang và xác thực JSON-LD/FAQ parity. Thiếu/sai metadata thì giữ giá trị để QA và người dùng thấy lỗi; không gọi AI sửa hoặc tự cắt câu.

**Đầu ra:** `SchemaBundle`, metadata và `05_schema.jsonld`; lỗi metadata được phản ánh ở pre-QA/chặng 19, lỗi schema ở `schema_valid`/`validation_errors`. Không cần một lượt LLM riêng.

Nguồn: [stage12_meta_schema.py](../backend/src/stages/stage12_meta_schema.py).

### Chặng 13 — Pre-QA, HTML và Final Payload

**Mục đích:** đóng gói bài để preview, QA và chuyển CMS; cung cấp kiểm tra nhanh trước cổng QA chính.

**Đầu vào:** brief, Markdown, schema bundle, media manifest, Brand Voice; `push_cms=False` theo mặc định.

**Cách xử lý**

1. Chuyển Markdown sang HTML đã qua xử lý an toàn.
2. Đếm từ phần nội dung, không tính ghi chú sản xuất ảnh vào prose; kiểm tra keyword trong title/H1/100 từ đầu, coverage entities, một H1, cấp heading, link trong heading, từ cấm, placeholder và schema.
3. Tính GEO readiness 0–100 từ cấu trúc bài; tôn trọng cấu hình có bắt buộc Key Takeaways hay không.
4. Pre-QA `passed` yêu cầu schema/meta hợp lệ, không quá trần từ, đúng H1/heading, không link heading/từ cấm, keyword phù hợp title/H1 và GEO score ≥ 60. Một số lỗi chỉ là warning; placeholder được thống kê nhưng không trực tiếp có trong biểu thức `passed` này.
5. Xuất HTML, báo cáo và `FinalArticlePayload`: nội dung, metadata, schema, media và thông tin định danh.
6. Nếu đã có payload, giữ `cms_post_id`, edit URL, trạng thái gốc và mốc modified để tránh mất liên kết với bài WordPress qua lượt sửa. Gắn writer/editor thực tế từ generation metadata.
7. Nhánh cấp thấp `push_cms=True` có thể gọi hàm gửi WordPress draft. Orchestrator gọi stage này với `push_cms=False` để chờ các cổng duyệt sau.

**Đầu ra:** `06_pre_qa_report.json`, `article.html`, `final_payload.json`; tùy chọn kết quả CMS draft.

**Giới hạn:** hoàn tất chặng 13 có nghĩa đã đóng gói kết quả; không tự đồng nghĩa Pre-QA PASS, QA kỹ thuật PASS hoặc đủ điều kiện công khai. Không dùng `pre_qa_report.passed` riêng lẻ để quyết định xuất bản. Luồng `write --push-cms` hiện bị từ chối trước lượt viết; bản bài cần được người dùng đọc duyệt.

Nguồn: [stage13_pre_qa_publish.py](../backend/src/stages/stage13_pre_qa_publish.py), [content_pipeline.py](../backend/src/stages/content_pipeline.py).

## 5. Module 3 — Giám sát, chặng 14–18

Các chặng này đọc website/dữ liệu phân tích, ghi file local, tạo ticket và có thể gửi thông báo nếu bật. Chúng không tự sửa cấu hình website, redirect hoặc bài WordPress. Tên “weekly” không tự tạo lịch chạy; cần tác nhân/lịch bên ngoài gọi pipeline.

### Chặng 14 — Hiệu suất, decay, quick win và dấu hiệu cannibalization

**Mục đích:** phát hiện trang giảm hiệu suất và cơ hội tối ưu từ GSC, bổ sung ngữ cảnh chuyển đổi GA4.

**Đầu vào:** GSC theo URL/query, tùy chọn GA4, danh sách core/pillar, ngày đánh giá, `compare_mode=prev|yoy`, cửa sổ mặc định 28 ngày, GSC lag mặc định 3 ngày.

**Cách xử lý**

1. Chốt kỳ hiện tại kết thúc trước ngày đánh giá số ngày lag. `prev`: 28 ngày ngay trước kỳ hiện tại; `yoy`: dịch cả kỳ lùi 365 ngày.
2. Lấy GSC hai kỳ, chuẩn hóa URL và cộng chỉ số theo URL/query. Vị trí tính có trọng số impressions; CTR = clicks/impressions.
3. Kiểm tra metadata dữ liệu: `OK`, `INSUFFICIENT_PREV_DATA`, `TRUNCATED_SAMPLE`, `QUERY_ONLY_CSV`. Không so cùng một CSV không phù hợp kỳ để tạo cảnh báo tụt giả.
4. Ưu tiên property totals `dimensions=[]` cho toàn site; tổng các hàng query có thể bỏ sót dữ liệu và không luôn bằng tổng property.
5. Ghép GA4 bằng path chuẩn hóa để thêm sessions/conversions. GA4 lỗi thì ghi log và tiếp tục với trường thiếu.
6. Tính `clicks_change_pct=(current-prev)/prev×100`; nếu prev=0 thì trả 100 khi hiện tại có clicks, còn lại 0. `pos_delta=current_pos-prev_pos`, số dương nghĩa vị trí xấu đi.
7. Phát hiện nhiều URL nhận cùng query theo tỷ trọng impressions. Đây là tín hiệu cần xét tiếp, chưa phải lệnh merge.
8. Gắn cờ chính theo thứ tự CRITICAL_DROP → CONTENT_DECAY → CANNIBALIZATION → QUICK_WIN; các cờ đồng thời còn lại nằm ở `secondary_flags`.

| Cờ | Ngưỡng mặc định/cách hiểu |
| --- | --- |
| `CRITICAL_DROP` | Prev clicks ≥ 50, clicks giảm ≥ 40% và URL core/pillar hoặc toàn site có critical drop |
| `CONTENT_DECAY` | Prev clicks ≥ 50 và clicks giảm ≥ 25% hoặc vị trí xấu thêm ≥ 3 |
| `CANNIBALIZATION` | Query có tổng ≥ 200 impressions; ít nhất 2 URL mỗi URL chiếm ≥ 20% |
| `QUICK_WIN` | ≥ 500 impressions, vị trí 4–15 và CTR < 2,5% |
| `HEALTHY` | Không trúng cờ khác và dữ liệu cho phép so sánh |
| `INSUFFICIENT_DATA` | Chưa đủ cơ sở so sánh khi không có cờ hiện tại khác |

**Đầu ra:** `09_monitoring/gsc_snapshots/{date}_perf.json` theo `PerformanceSnapshotArtifact`: kỳ, nguồn/property, độ trễ, chất lượng so sánh, số liệu toàn site, delta từng URL, cờ chính/phụ và query clusters.

**Giới hạn:** dữ liệu mẫu bị cắt vẫn có thể sinh phân tích URL theo nhánh cho phép, nhưng critical toàn site chỉ bật khi trạng thái so sánh `OK`. “HEALTHY” chỉ mô tả không trúng quy tắc, không phải website đã được chứng nhận không có vấn đề.

Nguồn: [stage14_perf_decay.py](../backend/src/stages/stage14_perf_decay.py).

### Chặng 15 — Website audit có bằng chứng (đợt 1–3)

**Đầu vào:** homepage/core, sitemap/robots, GSC/GA4/WordPress từ kết nối trực tiếp theo project_id; inventory/snapshot/lịch sử/URL bổ sung, internal links HTML và DOM, log đã nhập. Mặc định tối đa 5.000 URL, concurrency 3, delay 0,25s.

**Xử lý:** hợp nhất đa nguồn, crawl có robots/scope/budget; render mẫu, Inspection có ngân sách; rule engine theo mục tiêu index; template/duplicate/parameters/schema graph/hreflang; CWV URL field tách origin/lab; bot matrix/entity/log/visibility quan sát; incident và diagnostic tickets; technical diff và recheck.

**Kết luận:** lỗi collector không thành lỗi website. URL lịch sử 404/410 chưa rõ mục đích và không có inbound → NEEDS_REVIEW/LOW. Không có impression không chứng minh chưa index. Không tự sửa CMS/robots hoặc MERGE nội dung giống nhau. Mỗi check giữ PASS/FAIL/NEEDS_REVIEW/UNKNOWN/NOT_APPLICABLE/ERROR; chỉ recheck PASS mới xác nhận khắc phục.

**Đầu ra:** SQLite queue/lifecycle, artifact schema v3, snapshot nguồn live và các bảng 9 tab. Nguồn lỗi được dùng fallback cùng project và timestamp cũ; không gọi dữ liệu dự phòng là live.

**Giới hạn:** template/near-duplicate là heuristic; schema graph cơ bản; render text mobile chặn nguồn ngoài scope; Inspection là bản Google đã biết. Log/citation nhận qua nguồn nhập có bằng chứng, chưa tự lấy hosting logs/đo mọi giao diện AI. Technical readiness không đồng nghĩa AI visibility. Chi tiết: [hướng dẫn đợt 1–3](module3_phase23.md).

Nguồn: [audit/runner.py](../backend/src/audit/runner.py), [audit/collectors.py](../backend/src/audit/collectors.py).

### Chặng 16 — Nhật ký triển khai và đo tác động 14/30/60 ngày

**Mục đích:** theo dõi URL đã thực sự triển khai và đối chiếu kết quả sau thay đổi.

**Đầu vào:** `09_monitoring/change_log.json`, ngày đánh giá, baseline clicks/position; snapshot chặng 14 nếu khớp ngày hoặc GSC truy xuất riêng; tùy trường hợp URL Inspection.

**Cách xử lý**

1. Khi ghi change: lưu URL/action/ngày/ghi chú và baseline 28 ngày trước triển khai. Nếu không truyền baseline thì thử lấy GSC; lỗi/không có bản ghi có thể mặc định clicks baseline về 0.
2. Xác định mốc cao nhất đã đến nhưng chưa đánh giá: 14D khi 14–29 ngày, 30D khi 30–59 ngày, 60D khi ≥ 60 ngày. Nếu bỏ lỡ mốc cũ, không tự backfill cả ba lần.
3. Dùng số liệu 28 ngày hiện tại; nếu có impressions thì coi có tín hiệu index. Nếu không, thử URL Inspection với trần riêng 20 lượt/ngày và ngân sách chung audit/monitoring 100 lượt/ngày/dự án.
4. Phân loại tác động theo bảng dưới, lưu report vào entry và trả về summary cho chặng 18.

| Verdict | Logic chính |
| --- | --- |
| `NOT_INDEXED` | 0 impressions và Inspection xác nhận verdict không index; lỗi/thiếu nguồn là UNKNOWN_INDEX |
| `POSITIVE`, baseline 0 | ≥ 5 clicks; hoặc bài NEW có ≥ 100 impressions và vị trí ≤ 20 |
| `POSITIVE`, baseline > 0 | Clicks tăng ≥ 15% hoặc vị trí tốt lên ≥ 2 |
| `NEGATIVE` | Mốc 30D/60D và clicks giảm ≥ 15%, sau khi không rơi vào các nhánh trước |
| `NEUTRAL` | Những trường hợp còn lại |

**Đầu ra:** cập nhật `change_log.json` với `evaluations`, quota log; `ChangeLogImpactSummary` gồm report mới, report gần nhất và số lượng verdict.

**Giới hạn quan trọng:** Inspection lỗi/hết ngân sách và không có impression → `is_indexed=None`, `UNKNOWN_INDEX`; không tạo kết luận chưa index từ dữ liệu thiếu. Có impression trong kỳ chỉ là tín hiệu lịch sử, không xác nhận trạng thái index hiện tại. Mốc 14D dùng cửa sổ 28 ngày nên có thể chứa ngày trước triển khai. Theo dõi tương quan không chứng minh nguyên nhân tăng/giảm SEO.

Nguồn: [stage16_changelog_impact.py](../backend/src/stages/stage16_changelog_impact.py).

### Chặng 17 — Radar sitemap đối thủ

**Mục đích:** phát hiện URL được thêm/gỡ giữa hai lần quét sitemap và suy ra gợi ý chủ đề.

**Đầu vào:** `competitor_domains`, sitemap hiện tại và snapshot cùng domain có ngày cũ hơn ngày quét.

**Cách xử lý**

1. Crawl sitemap từng đối thủ; loại tài nguyên không phải HTML, chuẩn hóa và khử trùng.
2. Tìm snapshot gần nhất có ngày nhỏ hơn ngày hiện tại. Lần đầu chỉ lập baseline, không báo toàn bộ sitemap là bài mới.
3. So tập URL: có ở hiện tại nhưng không ở baseline → new; ngược lại → removed.
4. Chuyển slug mới thành cụm từ; bỏ slug chung và ID số dài cuối slug; giữ năm có ý nghĩa.
5. Lưu snapshot và diff của từng đối thủ.

**Đầu ra:** `09_monitoring/competitor_sitemaps/{domain-slug}_{date}.json` theo `CompetitorSitemapSnapshot`; `CompetitorWatchSummary` tổng hợp các diff và đường dẫn.

**Giới hạn:** URL mới trong sitemap không chắc là bài vừa xuất bản; URL bị gỡ không chắc đã 404. Không so nội dung HTML để phát hiện bài sửa trên cùng URL. Chủ đề từ slug chỉ là suy đoán, còn cần lọc liên quan/đối chiếu chiến lược trước khi viết.

Nguồn: [stage17_competitor_watch.py](../backend/src/stages/stage17_competitor_watch.py).

### Chặng 18 — Tạo ticket, báo cáo và cảnh báo

**Mục đích:** chuyển các phát hiện thành danh sách việc làm có ưu tiên và tạo vòng phản hồi về chiến lược/nội dung.

**Đầu vào:** kết quả chặng 14–17, inventory/roadmap/topical map khi có, Source Context, AI Router và notify connector.

**Cách xử lý**

1. Tạo REFRESH từ critical drop/decay/quick win, xếp mức khẩn cấp, mức giảm, conversions và quy mô ảnh hưởng; mặc định lấy tối đa 10 từ nhóm hiệu suất này.
2. Với cụm query nhiều URL, gọi engine cannibalization có bảo vệ thương hiệu, trang cấu trúc và loại trang. Kết quả có thể là MERGE, CANNIBALIZATION_REVIEW hoặc SKIP; không biến mọi query nhiều URL thành merge.
3. Issue kỹ thuật CRITICAL/HIGH → FIX_TECH; tác động NOT_INDEXED → FIX_TECH; NEGATIVE → REFRESH. Ticket follow-up này có thể làm tổng REFRESH lớn hơn 10.
4. Diff đối thủ → tối đa 5 NEW_COMPETITOR_GAP cho toàn lượt; đây là gợi ý cần xác minh, chưa phải content gap đã chứng minh.
5. Khử trùng theo action + URL, xếp `P0_URGENT`, `P1_HIGH`, `P2_MEDIUM`, cấp ID và lưu ticket với trạng thái OPEN.
6. Gọi `stage18_executive_summary` trên dữ liệu tóm tắt để viết nhận định, giả thuyết nguyên nhân, đánh giá rủi ro và 3 việc cần làm. Ghép phần báo cáo số liệu bằng code.
7. Khi `send_notifications=True`, gửi cảnh báo khẩn cho site/core critical drop hoặc lỗi HTTP/indexability CRITICAL; gửi thêm tóm tắt tuần qua connector đã chọn.

**Đầu ra:** `09_monitoring/tickets/{date}_action_tickets.json`, `09_monitoring/reports/{date}_weekly_report.md`, kết quả notify và audit log.

**Chuyển tiếp/lỗi:** orchestrator nhận REFRESH/MERGE/NEW_COMPETITOR_GAP để tạo job; FIX_TECH/CANNIBALIZATION_REVIEW được chuyển sang luồng người xử lý. File ticket được ghi trước lượt gọi AI; nếu phần AI/báo cáo/thông báo lỗi, có thể đã có ticket dù job tổng thất bại. Cần kiểm tra `delivered` để biết thông báo thật sự gửi được.

Nguồn: [stage18_tickets_alerting.py](../backend/src/stages/stage18_tickets_alerting.py), [cannibalization_engine.py](../backend/src/core/cannibalization_engine.py).

## 6. Module 4 — Kiểm định, chặng 19–20

### 6.1. Không chạy kiểm chứng claim trước QA

Luồng hiện tại không gọi `verify_article_claims`, không hydrate URL trích dẫn, không tìm nguồn bổ sung và không yêu cầu quote bằng chứng trước khi người duyệt nhận bài. Module kiểm chứng cũ còn để đọc lịch sử/kiểm thử, không phải một chế độ người dùng có thể chọn.

### Chặng 19 — QA bằng code, không dùng token LLM

**Mục đích:** phát hiện lỗi kỹ thuật xác định được bằng code trước khi người duyệt đọc và cho phép gửi CMS. Không chấm chất lượng chuyên môn.

**Đầu vào:** Final Payload, brief, Brand Voice, rubric, domain/workspace, tùy chọn kiểm tra HTTP live. Có `content_only=True` khi duyệt phần chữ trước ảnh/link.

**Cách xử lý**

1. Kiểm tra `project_id` của payload và brief.
2. Ở chế độ content-only, bỏ block kế hoạch ảnh khỏi bản dùng để kiểm tra; vẫn giữ kiểm tra placeholder nội dung, metadata, HTML và schema.
3. Phát hiện thuộc tính sự kiện HTML hoặc URL scheme nguy hiểm.
4. Kiểm tra JSON-LD và FAQ trong schema/metadata; đối chiếu câu hỏi FAQ với HTML. Phần kiểm tra HTML này chủ yếu xác nhận câu hỏi, không nên diễn giải là chứng minh mọi câu trả lời có ý nghĩa tương đương.
5. Xây whitelist URL từ brief, inventory sống và roadmap đúng project. Kiểm tra internal link trùng, ngoài danh sách, trong heading và trước H2 đầu tiên. URL ngoài whitelist chỉ có thể qua nếu bật HTTP check/chèn checker và xác minh HTTP 200.
6. Kiểm tra độ dài title/meta, một H1 và heading hierarchy; đếm từ phần prose sau khi bỏ block media. Khoảng mục tiêu ưu tiên Brand Voice rồi brief; dưới 88% cận dưới thì cảnh báo, vượt đúng cận trên thì hard error. Trường `word_count_tolerance_pct` còn trong rubric không được nhánh kiểm tra độ dài hiện tại dùng để nới trần.
7. Kiểm tra từ cấm, CTA bắt buộc, ghi chú sản xuất lộ ra HTML/schema, placeholder trong nội dung/meta/schema; phát hiện thiếu câu trả lời cốt lõi từ placeholder tương ứng intent.
8. Kiểm tra/cảnh báo số lượng link, link dịch vụ và kiểu nguồn tham khảo theo policy. Content-only tạm bỏ các yêu cầu hoàn thiện link/media liên quan.
9. Trả `hard_errors`, `soft_warnings`, `deterministic_passed`, placeholder count, readiness và các chỉ số đã đo.

**Đầu ra:** `Stage19DeterministicResult` trong bộ nhớ, sau đó được ghép vào báo cáo QA tổng; gồm checked links và nguyên nhân hợp lệ/không hợp lệ.

**Chuyển tiếp:** hard error làm deterministic fail. Warning không luôn chặn. Placeholder có thể cho phép đánh giá cấu trúc bản nháp nhưng cổng duyệt/CMS kiểm tra riêng và chặn khi chưa điền dữ liệu. Mặc định `verify_live_http=False`; vì vậy whitelist pass không đồng nghĩa HTTP đã được kiểm tra lại ngay lúc QA.

Nguồn: [stage19_qa_deterministic.py](../backend/src/stages/stage19_qa_deterministic.py).

### Chặng 20 — AI judge cũ đã ngừng sử dụng

Không được gọi từ tạo bài, sửa bài, kiểm tra lại, lưu chỉnh sửa hay cổng duyệt. Không có nút chấm sâu và không có chế độ thứ hai.

QA code tạo `QACheckResult` tại `10_qa_reports/{job_id}_rev{n}_qa.json`: `review_method="code"`, `scores={}`, `overall_score=null`, không judge provider, không cờ claim do AI đánh giá. Độ phủ AI bằng 0 biểu thị không chấm AI, không phải bài được 0 điểm.

Không có lỗi cứng/placeholder → PASS về kỹ thuật, `CMS_DRAFT_READY`; có lỗi → REVISE với `BLOCKED` hoặc `NEEDS_DATA_COMPLETION`. Tất cả bản nháp vẫn về người duyệt. Số lượng nguồn ngoài thiếu là cảnh báo; link đối thủ là lỗi cứng. Code không xác nhận URL tồn tại hay nguồn thực sự hỗ trợ khẳng định.

Nguồn: [orchestrator.py](../backend/src/core/orchestrator.py), [stage19_qa_deterministic.py](../backend/src/stages/stage19_qa_deterministic.py).

## 7. Điều phối, duyệt và đưa bài lên WordPress

### 7.1. Tiếp nhận job và preflight

Có ba nguồn chính: node/sprint từ roadmap, ticket giám sát và job nhập từ khóa/URL trên web. Luồng nhập tay qua `plan_keyword_job` đối chiếu inventory, topical map và roadmap trước chặng 7.

- Bắt buộc đúng domain, có từ khóa, nằm trong phạm vi dự án và có cluster phù hợp.
- Bài NEW trùng rõ một trang sống có thể được đổi thành REFRESH. Nhiều trang trùng hoặc có bài liên quan cần người chọn URL/góc khác biệt, trả `NEEDS_REVIEW`.
- REFRESH/MERGE cần trang sống, indexable, thuộc nội dung đủ điều kiện; MERGE cần ít nhất một nguồn khác đích và cùng website.
- Nếu cho phép NEW cạnh bài liên quan, cần lý do khác intent đủ rõ; logic hiện có yêu cầu tối thiểu 20 ký tự cho lý do ở nhánh tương ứng.
- Job kế thừa cluster, vai trò, intent và ngữ cảnh keyword thay vì mặc định mọi bài là OUTER.
- Kiểm tra trùng job theo project + URL, hoặc slug khi NEW chưa có URL. Chặn job còn active và URL đã triển khai trong cooldown mặc định 30 ngày.

Preflight không âm thầm chạy lại toàn chặng 1–6 cho mọi keyword. Nó dùng dữ liệu chiến lược đang lưu; dữ liệu thiếu/cũ cần cập nhật trước.

Nguồn: [job_strategy.py](../backend/src/core/job_strategy.py), [jobs.py](../backend/src/api/routes/jobs.py), [guardrails.py](../backend/src/core/guardrails.py).

### 7.2. Máy trạng thái bài viết hiện tại

Mã hiện có **15 trạng thái**, thay cho mô tả 12 trạng thái trong README cũ.

| Trạng thái | Ý nghĩa / bước kế tiếp điển hình |
| --- | --- |
| `QUEUED` | Đã tạo job, chờ xử lý |
| `BRIEFING` | Đang chạy chặng 7 |
| `BRIEF_READY` | Brief đã sẵn sàng |
| `DRAFTING` | Chạy content pipeline hoặc sửa bằng patch |
| `QA_CHECKING` | QA bằng code, không AI |
| `REVISION_REQUIRED` | Người dùng yêu cầu sửa, quay lại DRAFTING |
| `AWAITING_APPROVAL` | Chờ người duyệt nội dung |
| `AWAITING_MEDIA` | Nội dung đã duyệt; hoàn tất đi link trước, sau đó tạo/upload ảnh theo quy trình đã chốt |
| `MEDIA_APPROVED` | Ảnh đã duyệt; có thể QA cuối hoặc gửi CMS |
| `APPROVED` | Đã ghi quyết định gửi CMS |
| `PUSHING_CMS` | Đang upload media/tạo hoặc cập nhật WordPress |
| `CMS_DRAFT_PUSHED` | Bản nháp đã có trên CMS, chưa khởi động theo dõi triển khai |
| `DEPLOYED_MONITORING` | Đã theo luồng xác nhận công khai và bàn giao change log |
| `REJECTED` | Đã từ chối/đóng job |
| `FAILED_NEEDS_HUMAN` | Cần xử lý lỗi, bổ sung dữ liệu hoặc chủ động Retry |

Trạng thái và quyết định duyệt lưu trong SQLite; các lượt chạy con vẫn có bản ghi `jobs` riêng. Một job bài viết có thể bao gồm nhiều job hệ thống và nhiều artifact; không dùng một status con để suy ra toàn bộ bài đã hoàn tất.

### 7.3. Bàn giao người duyệt và Retry

1. Lấy/tạo brief → DRAFTING → QA_CHECKING bằng code → AWAITING_APPROVAL.
2. QA còn lỗi vẫn lưu bản nháp và chuyển người duyệt; không tự viết lại, không dựa điểm để lặp hay chặn bàn giao.
3. Lỗi vận hành thực sự vẫn có thể về FAILED_NEEDS_HUMAN; Retry tiếp tục bước bị gián đoạn. `resume` từ QA chỉ kiểm tra bản đã lưu; `repair` là yêu cầu AI sửa chủ động.
4. Yêu cầu sửa của người duyệt → REVISION_REQUIRED → một lượt sửa → QA code → người duyệt. Vòng này không tự chạy tiếp nếu chưa có yêu cầu mới.
5. Lưu sửa trực tiếp trên dashboard chạy code QA ngay và xóa điểm/cờ AI cũ trong báo cáo mới.

### 7.4. Các cổng duyệt trong dashboard

1. **Duyệt nội dung:** chỉ từ `AWAITING_APPROVAL`; kiểm tra lại payload, placeholder, ghi chú sản xuất, chặng 19; không yêu cầu AI judge hay xác nhận same-provider. Thành công → `AWAITING_MEDIA`.
2. **Chạy đi link:** endpoint riêng chạy chặng 10 trên bản nội dung đã duyệt, cập nhật nội dung và thống kê. Đây là bước trước tạo ảnh.
3. **Tạo/upload ảnh:** dùng bản đã đi link làm đầu vào, làm việc trên asset và đồng bộ payload; không cần viết lại bài. Thay đổi ảnh có thể làm mất hiệu lực duyệt ảnh cũ.
4. **Duyệt ảnh:** API web yêu cầu đã chạy bước link; kiểm tra file ảnh, các asset còn thiếu và policy ảnh thật. Thành công → `MEDIA_APPROVED`.
5. **Kiểm tra lại bằng code:** có thể chạy lại sau media; không có AI judge. Đây là thao tác riêng; các kiểm tra kỹ thuật cứng vẫn được thực hiện ở cổng gửi CMS.
6. **Đẩy CMS:** API web yêu cầu cờ đã chạy internal link; orchestrator kiểm tra lại nội dung/media và publish mode, ghi approval, chuyển qua `APPROVED` → `PUSHING_CMS`.

Đây là thứ tự vận hành đã chốt. Cờ `internal_links_applied` được API web kiểm tra khi lập lại vị trí/tạo ảnh và khi duyệt ảnh/gửi bài. Gọi trực tiếp hàm core cũng không đồng nghĩa đã đi qua guard của endpoint.

### 7.5. WordPress draft và publish công khai

**Đầu vào:** payload đã duyệt, thông tin bài CMS nếu đã có, cấu hình plugin SEO, media local và mode.

**Xử lý:** upload/tái sử dụng media, ánh xạ URL ảnh thật, dựng lại HTML/schema phù hợp, xác định bài cũ để cập nhật hoặc tạo mới, kiểm tra thông tin phiên bản của bài khi áp dụng và lưu CMS ID/edit URL/status. Pipeline draft dùng helper CMS; orchestrator có luồng riêng cho duyệt draft/publish.

Mặc định mode là `draft`. Muốn `publish` cần đồng thời:

- `ALLOW_AUTO_PUBLISH_ON_APPROVE` cho phép.
- Connector WordPress của dự án cho phép `allow_auto_publish`.
- Có xác nhận publish rõ ràng của người duyệt.
- Qua các kiểm tra nội dung, media và cờ QA liên quan.

Gửi draft thành công → `CMS_DRAFT_PUSHED`, không ghi change log để bắt đầu đồng hồ 14/30/60 ngày. Nếu sau đó người vận hành đăng trên WordPress, có thể gọi xác nhận live: đọc trạng thái remote `publish`, mặc định kiểm tra URL công khai rồi mới ghi change log và chuyển `DEPLOYED_MONITORING`.

Ở nhánh publish trực tiếp, public HTTP read-back là tùy chọn `verify_public_readback`; vì vậy phải đọc metadata `public_readback` trước khi nói bài đã được kiểm chứng công khai bằng HTTP. `cms_post_id` hoặc việc gọi CMS thành công tự nó không chứng minh trang đã index trên Google.

Nguồn: [orchestrator.py](../backend/src/core/orchestrator.py), [state_machine.py](../backend/src/core/state_machine.py), [approvals.py](../backend/src/api/routes/approvals.py), [cms_wordpress.py](../backend/src/clients/cms_wordpress.py), [wordpress_client.py](../backend/src/clients/wordpress_client.py).

### 7.6. Tương thích dữ liệu cũ

Các trường NEW rỗng trong model `RoadmapNode`/brief chưa được bỏ trong đợt đơn giản hóa luồng viết này. Đây là việc riêng với hợp đồng JSON. Link là bước riêng sau duyệt nội dung; API lập kế hoạch/tạo ảnh yêu cầu đã hoàn tất bước link. Pipeline viết ban đầu chỉ lập ảnh chờ, không tự sinh ảnh.

Các task/module nguồn và judge cũ còn trong repo để đọc lịch sử/kiểm thử; cấu hình cũ không kích hoạt lại chúng trong luồng viết hiện tại. Báo cáo lịch sử không phải kết quả kỹ thuật mới; nút kiểm tra lại thay bằng báo cáo code.

## 8. Bản đồ dữ liệu kết quả

### 8.1. Cấu trúc thư mục chính

```text
data/
├── system.db
└── projects/{project_slug}/
    ├── source_context.yaml
    ├── brand_voice.yaml
    ├── knowledge_base/
    ├── 01_inventory.json
    ├── 02_topical_map_draft.json
    ├── 03_master_keywords.json
    ├── 04_keyword_groups.json
    ├── 05_topical_map_merged.json
    ├── 06_roadmap_and_links.json
    ├── 06_roadmap_export.csv
    ├── 05_url_coverage.json
    ├── .stage3_filter_checkpoint.json
    ├── .stage4_intent_checkpoint.json
    ├── 07_briefs/
    │   ├── {article_slug}_brief.json
    │   └── {article_slug}_brief.md
    ├── 08_articles/{article_slug}/
    │   ├── 00_original_live.md          # Khi scrape được bài cũ
    │   ├── 01_fact_sheet.json
    │   ├── 02_draft_raw.md
    │   ├── 02_generation_meta.json
    │   ├── 02_before_revision.md       # Khi phát sinh sửa
    │   ├── 02_before_shortening.md     # Khi phát sinh rút gọn
    │   ├── 03_optimized_article.md
    │   ├── 04_media_manifest.json
    │   ├── 05_schema.jsonld
    │   ├── 06_pre_qa_report.json
    │   ├── article.html
    │   ├── final_payload.json
    │   └── assets/
    ├── 09_monitoring/
    │   ├── change_log.json
    │   ├── gsc_snapshots/{date}_perf.json
    │   ├── tech_audits/{date}_audit.json
    │   ├── competitor_sitemaps/{domain-slug}_{date}.json
    │   ├── tickets/{date}_action_tickets.json
    │   └── reports/{date}_weekly_report.md
    └── 10_qa_reports/{job_id}_rev{n}_qa.json
```

Đây là các file chính liên quan luồng chặng; workspace có thể có thêm thư viện ảnh, file upload, recovery archive và dữ liệu API/UI. Artifact chiến lược và báo cáo cùng tên/ngày có thể được ghi lại ở lần chạy sau; không nên mặc định mỗi lần chạy đều có snapshot bất biến riêng.

### 8.2. Đọc file nào để trả lời câu hỏi nào?

| Câu hỏi | Nguồn nên xem |
| --- | --- |
| Website có những URL nào, còn sống không? | Inventory và ngày tạo của nó |
| Từ khóa có volume thật hay chỉ proxy? | Master keyword `metric_type`, `volume_value`, provider, confidence |
| Vì sao hai từ khóa cùng bài? | Keyword group, `grouping_method`, SERP đại diện |
| Vì sao REFRESH/MERGE/KEEP? | Node, cannibal evidence, differentiation notes và GSC query tương ứng |
| Vì sao bài được xếp tuần này? | Priority score, cluster, role, sprint capacity và roadmap |
| Bài cần viết những phần nào? | Brief JSON/Markdown |
| Claim lấy từ đâu? | Fact sheet, source quote, research sources và claim verifications |
| AI nào thực sự viết/chấm? | Generation metadata, payload writer/editor và report judge/usage |
| Ảnh đã tạo thật chưa? | Manifest, local path/file thực và CMS media URL/ID |
| Đã đi link chưa? | Job metadata `internal_links_applied`, stats và nội dung payload |
| Bài qua QA tới mức nào? | QA verdict + readiness + scope + errors + phase/stale/coverage |
| Đã lên web hay chỉ có draft? | Trạng thái job, CMS status, public read-back và change log |
| Sau đăng có tốt hơn không? | Snapshot hiệu suất và evaluations trong change log, kèm giới hạn dữ liệu |

## 9. Điểm cần lưu ý khi đọc kết quả

1. **Thứ tự đã chốt là đi link trước tạo ảnh.** Sau duyệt nội dung: chặng 10 → tạo/upload ảnh chặng 11 → duyệt ảnh → CMS. Metadata/payload có bản chuẩn bị để duyệt và được cập nhật sau; 14–18 là vòng giám sát. Những khác biệt code hiện tại nằm ở mục 7.6.
2. **Sitemap đối thủ không được quét đầy đủ mặc định ở chặng 1.** Chặng 2 chỉ có dữ liệu đối thủ từ inventory nếu đã được nạp; chặng 17 quản lý snapshot/diff riêng.
3. **Chưa đo volume khác với đã đo bằng 0.** Proxy impressions của site không tương đương search volume thị trường; volume của nhóm cũng không phải dự báo lượt truy cập.
4. **Tương đồng chủ đề khác với bằng chứng cần gộp URL.** Chặng 5 có nhiều lớp bảo vệ nhưng vẫn cần duyệt merge, nhất là khi embedding/LLM fallback.
5. **Có `VerifiedFact` không đồng nghĩa chuyên gia đã duyệt.** Xem `approval_status`, source quote và hiệu lực; luồng hiện tại không kiểm chứng claim tự động.
6. **Có kế hoạch ảnh không đồng nghĩa có file ảnh.** Xem asset readiness và lỗi generation.
7. **Pre-QA PASS không thay cổng duyệt/CMS.** Lỗi kỹ thuật, placeholder, media và khóa publish vẫn có thể chặn; không còn dùng điểm AI, kiểm chứng nguồn hay same-provider làm cổng.
8. **README và tên task có thể phản ánh phiên bản cũ.** Mã hiện tại có 15 state, writer một lượt, planner ảnh local, schema local, QA bằng code và không tự sửa trong nhánh chính.
9. **Các lớp cổng không đồng nhất ở mọi entry point.** Web API, orchestrator và CLI cấp thấp phải được phân biệt khi mô tả hành vi an toàn/xuất bản.
10. **Mô tả này không xác nhận trạng thái live.** Cần chạy/check connector, xem job thực và đọc lại WordPress/URL nếu mục tiêu là nghiệm thu toàn hệ thống.

## 10. Điểm vào mã nguồn và tài liệu liên quan

| Cần tìm hiểu | Điểm vào |
| --- | --- |
| Runner chiến lược và checkpoint | [strategy_pipeline.py](../backend/src/stages/strategy_pipeline.py) |
| Runner viết bài, sprint, draft push | [content_pipeline.py](../backend/src/stages/content_pipeline.py) |
| Runner monitor/audit/log change/watch | [monitoring_pipeline.py](../backend/src/stages/monitoring_pipeline.py) |
| Điều phối bài và duyệt | [orchestrator.py](../backend/src/core/orchestrator.py) |
| Trạng thái và model QA | [state_machine.py](../backend/src/core/state_machine.py), [orchestrator models](../backend/src/models/orchestrator.py) |
| Ngưỡng mặc định | [config.py](../backend/src/core/config.py), [qa_rubric.yaml](../config/qa_rubric.yaml) |
| Chọn AI/fallback/billing | [ai_router.py](../backend/src/clients/ai_router.py), [ai_routing.yaml](../config/ai_routing.yaml) |
| Entry point CLI | [main.py](../backend/src/main.py) |
| API chiến lược/job/duyệt | [strategy.py](../backend/src/api/routes/strategy.py), [jobs.py](../backend/src/api/routes/jobs.py), [approvals.py](../backend/src/api/routes/approvals.py) |
| Luồng chất lượng chi tiết | [content_quality_flow.md](content_quality_flow.md) |
| Đối chiếu chiến lược và coverage | [strategy_alignment_and_url_coverage.md](strategy_alignment_and_url_coverage.md) |
| Volume Google Ads/CSV | [google_ads_keyword_volume.md](google_ads_keyword_volume.md) |
| Kho ảnh nguồn | [image_source_library.md](image_source_library.md) |

Khi cập nhật code, nên cập nhật đồng thời phần chặng tương ứng, thứ tự chạy, điều kiện cổng và bản đồ artifact trong tài liệu này. Không lấy chú thích cũ trong prompt/README làm bằng chứng thay cho nhánh code đang được runner/API gọi.
