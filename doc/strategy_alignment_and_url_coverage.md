# Đối chiếu job với chiến lược và quản lý toàn bộ URL

Áp dụng từ 21/12/2026 trong SchoolDo SEO Agent. Thay đổi nằm ở ứng dụng local; không tự sửa bài WordPress.

## 1. Hai luồng làm việc

Chặng 1–6 xây dựng chiến lược của cả website, với checkpoint hiện có. Không chạy lại toàn website cho từng từ khóa. Form tạo job dùng kết quả này và đối chiếu tăng thêm cho từng bài trước chặng 7.

Luồng một bài: chọn dự án, nhập từ khóa → Đối chiếu chiến lược → xem NEW/REFRESH/MERGE, URL, cụm, intent, loại trang, từ khóa phụ và link → tạo job → đối chiếu lại dữ liệu mới nhất → chặng 7 → chặng 8–13 → QA 19–20 → chờ duyệt. Khi chưa có inventory, draft hoặc roadmap, hệ thống yêu cầu hoàn thiện Chặng 1–6 và không chạy bài với bối cảnh trống.

Đối chiếu là thao tác đọc dữ liệu local, không gọi AI hoặc keyword API và không tạo job. Dữ liệu preview không phải quyền bỏ qua kiểm tra: API kiểm tra lại khi tạo và trước briefing. Form đổi đầu vào sẽ vô hiệu kết quả cũ.

## 2. Quyết định cho từ khóa nhập tay

- Một bài sống có chủ đề trùng rõ ràng: đổi yêu cầu NEW thành REFRESH và giữ URL hiện hữu; form hiển thị thay đổi trước khi tạo.
- Nhiều bài có thể trùng: NEEDS_REVIEW; chọn URL REFRESH hoặc chỉ định rõ MERGE. Không tự quyết định gộp/301.
- Bài chỉ liên quan một phần: cần xác định URL cũ hoặc nêu intent khác biệt trước khi viết NEW.
- Từ khóa chưa xác định được cụm chắc chắn: chọn cụm hiện có trên form.
- REFRESH/MERGE: URL phải thuộc đúng website, đang được inventory ghi nhận sống, cho phép index, không là trang cấu trúc hoặc ngoài phạm vi.
- MERGE: cần URL đích và ít nhất một URL nguồn riêng biệt. URL nguồn không trở thành internal link của bài đích.
- URL NEW không được xung đột URL đã ghi nhận, kể cả URL lỗi/chuyển hướng. Kiểm tra trùng job theo URL vẫn hoạt động sau bước đối chiếu.

Matching dùng tiêu đề/H1/slug, từ khóa nhóm và cấu trúc topical map đã lưu. Đây là đối chiếu từ ngữ có ngưỡng thận trọng, không phải kết luận ngữ nghĩa từ việc đọc toàn bộ nội dung từng bài. Những trường hợp không chắc chắn được đưa ra review. Có chuẩn hóa một số cách gọi khám sức khỏe xin việc/tuyển dụng/đi làm; không coi mọi cụm “khám sức khỏe” là cùng intent.

Job giữ snapshot node đã đối chiếu và lý do trong metadata. Node mới được ghi vào roadmap và merged map; bài hiện hữu giữ quyết định biên tập của roadmap. Từ khóa mới được thêm vào master dưới nguồn SEED với nhu cầu chưa đo; nhóm bổ sung có grouping_method=manual_strategy_alignment, không bị gắn nhãn đã gom nhóm SERP.

## 3. Từ khóa phụ và internal link

Tái sử dụng từ khóa phụ, intent và loại trang từ node/nhóm phù hợp, cùng truy vấn GSC liên quan. Không biến một truy vấn GSC tình cờ thành bằng chứng gộp bài. Nếu chưa có từ khóa phụ, chặng 7 bổ sung có giới hạn từ keyword provider đã cấu hình, hoặc Autocomplete và PAA. Nguồn, cảnh báo và từ khóa bổ sung nằm trong keyword_research của brief. Gợi ý bổ sung được ghi UNMEASURED; không suy diễn số liệu từ các giá trị 0 mặc định của connector và không ghi đè số liệu đo sẵn có. Truy vấn chính đã thuộc bài khác được loại khỏi phần bổ sung.

Mỗi bài có tối đa 5 link dự kiến, ưu tiên pillar phù hợp và bài cùng cụm. Chỉ URL được inventory xác nhận sống mới được đưa vào whitelist; loại URL bản kế hoạch, URL đích của chính bài, URL nguồn MERGE, URL khác website và URL lỗi. Anchor dựa trên tiêu đề/H1 thực tế để tránh anchor sai do từ khóa từng gán nhầm. Chặng 7 lọc lại whitelist cho cả job từ roadmap. Nếu không có URL đủ phù hợp, kết quả ghi rõ thay vì tạo link giả.

## 4. URL cũ không bị rơi khỏi hệ thống

Sổ 05_url_coverage.json quản lý mỗi URL chuẩn hóa đúng một lần. GET topical-map tính lại coverage từ dữ liệu hiện tại nên việc sửa/xóa node hoặc sửa phạm vi có thể nhìn thấy ngay.

| Trạng thái | Ý nghĩa |
|---|---|
| MAPPED | URL hiện hữu có node thuộc một cụm hợp lệ |
| MERGE_SOURCE | URL nằm trong đề xuất gộp, chưa có nghĩa đã thực hiện redirect |
| UNCLASSIFIED | Đang theo dõi nhưng chưa đủ bằng chứng hoặc chưa có cụm thích hợp |
| OUT_OF_SCOPE | Khớp phạm vi loại trừ trong Source Context |
| STRUCTURAL | Trang chủ, giới thiệu, liên hệ, hồ sơ, taxonomy, chính sách… |
| UNHEALTHY | Lỗi, redirect, noindex hoặc URL ngoài website |

Chặng 5 và 6 bổ sung node KEEP cho bài cũ có đối chiếu cụm đủ mạnh và khác biệt đủ rõ so với cụm đứng thứ hai. Node bổ sung có ID ổn định theo URL, không có sprint và không tự trở thành công việc viết. Đồng bộ lại không tạo node trùng. Các bài chưa chắc chắn giữ nguyên UNCLASSIFIED. Không gộp “theo dõi đủ URL” với “đã phân loại đúng mọi bài”.

Trong Chiến lược & Topical Map → Toàn bộ URL có bộ đếm, lọc trạng thái, tìm tiêu đề/URL, phân trang, gợi ý và lý do. Chọn cụm rồi Gắn cụm · KEEP để phân loại bài chưa có cụm. Các trang cấu trúc, ngoài phạm vi và URL lỗi vẫn nằm trong sổ. Nếu cần một cụm mới, sửa CP1 bằng công cụ hiện có trước rồi phân loại URL.

Đồng bộ URL vào topical map chỉ dùng inventory đã lưu; không quét website, không gọi AI, không sinh brief hoặc bài viết. Chặng 2 trong lần chạy chiến lược tiếp theo đọc toàn bộ URL sống thành các lô hữu hạn, thay cho việc chỉ lấy 25 URL đầu. Các lô có thể làm tăng số lượt gọi AI ở chặng 2; mỗi lô đều có theo dõi chi phí/token như hiện có.

## 5. API và vận hành

- POST /api/jobs/preflight: preview cho đúng một item, trả READY / NEEDS_REVIEW / BLOCKED.
- POST /api/jobs/create: đối chiếu trước khi ghi job; không tin preview do client gửi.
- GET /api/projects/{project_id}/topical-map: thêm url_coverage.
- POST /api/projects/{project_id}/strategy/url-coverage/reconcile: đồng bộ node KEEP và sổ URL.
- PUT /api/projects/{project_id}/strategy/url-coverage/classify: phân loại URL chưa có cụm bằng URL và cluster_id.

Artifact được kiểm tra project_id/domain. Các thao tác queue và sửa chiến lược mới được tuần tự hóa bằng khóa theo workspace trong API worker; đồng bộ/phân loại/tạo job bị chặn khi chiến lược đang chạy. Mô hình vận hành hiện tại là một uvicorn worker local. Không cung cấp bảo đảm khóa liên tiến trình cho nhiều worker hoặc một CLI khác đồng thời ghi cùng artifact.

URL sống là trạng thái trong snapshot inventory được ghi thời gian rõ ràng trên UI. Đối chiếu không thay một lần crawl mới. Muốn cập nhật trạng thái hiện tại của website, chạy lại Chặng 1 theo workflow chiến lược.

## 6. Kiểm chứng ngày 21/12/2026

111 kiểm thử backend qua; frontend typecheck và Vite production build qua. Có 20 ca hồi quy mới: bảo toàn URL, đồng bộ idempotent, URL lỗi, scope, cách ly dự án, nhiều bài trùng, MERGE tường minh, link sống, từ khóa đồng nghĩa, snapshot thay đổi giữa preview và create, batching toàn bộ URL, dữ liệu truyền sang brief, nguồn bổ sung và danh tính node URL.

Tomec sau đồng bộ: 285 URL; 47 MAPPED, 1 MERGE_SOURCE, 204 UNCLASSIFIED, 8 STRUCTURAL, 25 UNHEALTHY, 0 OUT_OF_SCOPE. Roadmap tăng 271 → 276 node bằng 5 KEEP. Chưa phân loại lại toàn bộ 204 bài còn lại; chúng hiện có thể tìm, lọc và phân loại trong giao diện.

Bằng chứng và bản sao lưu: output/strategy-alignment-fix-20261221/. Đã kiểm tra UI thật: tab Toàn bộ URL, bộ đếm và preview từ khóa “khám sức khỏe xin việc”. Không tạo job bài viết, không phát sinh AI khi áp dụng bản sửa, không sửa WordPress. Bài đang chờ duyệt trước đó được giữ nguyên.
