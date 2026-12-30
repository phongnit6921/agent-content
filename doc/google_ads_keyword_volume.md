# Bổ sung Search Volume từ Google Keyword Planner và Google Ads API

## Upload Keyword Planner CSV

1. Mở **Dự án**, chọn sửa dự án, vào tab **Kết nối**.
2. Trong **Keyword & SERP**, bấm **Upload Keyword CSV (Keyword Planner / Ahrefs / Semrush)**.
3. Chọn bản xuất CSV từ Keyword Planner (hỗ trợ UTF-8, UTF-16; dấu phẩy hoặc tab).
4. Chờ thông báo upload thành công và nhãn **Keyword CSV Fallback đã tải lên**.
5. Chạy lại **Chặng 3 — Nghiên cứu từ khóa**. Để cập nhật nhóm và lịch ưu tiên, chạy tiếp chặng 4–6 qua luồng chiến lược hiện có.

File được lưu trong `data/projects/{slug}/.credentials/dataforseo_{filename}.csv`.
Upload tự lưu đường dẫn riêng của dự án; không cần điền đường dẫn thủ công.
Upload chưa tự chạy lại chiến lược và không thay đổi các bài đã tạo.

Các cột tối thiểu: `Keyword` và `Avg. monthly searches` (hoặc `keyword`, `search_volume`).
KD chỉ nhập từ cột KD/Keyword Difficulty của nguồn SEO. **Competition (indexed value) của Google Ads là cạnh tranh quảng cáo, không phải KD SEO**, nên bị bỏ qua.
Khoảng volume như `1K–10K` hiện được quy đổi thành trung điểm 5.500 với confidence MEDIUM; đây không phải số đếm chính xác.

## Kết nối Google Ads API

Trong cùng tab Kết nối, bật **Google Ads — bổ sung Search Volume tự động**, điền:

| Trường | Cách điền |
|---|---|
| Customer ID | ID 10 chữ số của tài khoản Google Ads cần truy vấn, ví dụ `123-456-7890`; không nhập Google Cloud project ID. |
| Manager / MCC ID | ID tài khoản quản lý nếu truy cập qua MCC; truy cập trực tiếp thì để trống. |
| OAuth Client ID | OAuth client của Google Cloud project đã bật Google Ads API và có quyền Keyword Planning. |
| OAuth Client Secret | Secret tương ứng của OAuth client. |
| OAuth Refresh Token | Refresh token của người dùng có quyền với tài khoản Ads, scope `https://www.googleapis.com/auth/adwords`. |
| Developer Token | Tùy chọn dành cho cấu hình cũ; tài liệu hiện hành của Google chuyển quyền API sang Cloud project. |
| API version | Mặc định `v26`, có thể đổi khi nâng cấp API. |
| Language ID | Có thể để trống: tự chọn từ ngôn ngữ dự án, ví dụ tiếng Việt `1040`, tiếng Anh `1000`. Ngôn ngữ chưa có ánh xạ cần điền ID của Google. |

Bấm **Lưu & kiểm tra Google Ads**. Nút này lưu các kết nối trên form rồi gọi thật `generateKeywordHistoricalMetrics` cho một từ khóa kiểm tra, không tạo quảng cáo.
Kiểm tra không dùng cache để tránh báo thành công từ dữ liệu cũ. Trả về OK chỉ xác nhận API chấp nhận truy vấn; Google có thể không có volume cho từ khóa kiểm tra.
Các trường OAuth được lưu trong phần credentials mã hóa của từng dự án; API chỉ trả nhãn đã lưu hoặc giá trị che kín. Để trống khi lưu để giữ bí mật đã có. Tắt checkbox rồi lưu để ngừng gọi Google Ads.

## Lấy Refresh Token lần đầu

1. Trong Google Cloud, bật Google Ads API, thiết lập OAuth consent/Google Auth Platform và tạo OAuth client. Người cấp quyền phải có quyền với tài khoản Ads đích.
2. Xin **Basic** hoặc **Standard** cho Cloud project. Explorer chưa được gọi `KeywordPlanIdeaService`. Quyền sử dụng Keyword Planning còn phụ thuộc điều kiện Google cấp cho ứng dụng; không bảo đảm ứng dụng SEO độc lập sẽ được duyệt.
3. Có thể dùng [OAuth 2.0 Playground của Google](https://developers.google.com/oauthplayground/): tạo OAuth client dạng Web application với redirect URI `https://developers.google.com/oauthplayground`, mở biểu tượng cài đặt Playground và bật **Use your own OAuth credentials**, nhập Client ID/Secret của chính project.
4. Chọn scope `https://www.googleapis.com/auth/adwords`, Authorize APIs bằng tài khoản có quyền Google Ads, rồi **Exchange authorization code for tokens**. Lấy **Refresh token**, không lấy Access token ngắn hạn, để nhập vào form của agent. Không gửi token trong chat hoặc đưa vào Git.
5. OAuth app ở trạng thái Testing có thể cấp refresh token ngắn hạn; cấu hình vòng đời consent phù hợp khi dùng lâu dài. Nếu token bị thu hồi/hết hạn thì cấp lại và lưu token mới.

API không thu phí sử dụng nhưng vẫn cần hoàn tất thiết lập tài khoản, quyền API và OAuth. Google Keyword Planner yêu cầu thông tin thanh toán khi thiết lập tài khoản; việc tạo/chạy chiến dịch quảng cáo có thể phát sinh phí quảng cáo riêng. Connector này chỉ gọi endpoint lấy số liệu.

## Cách dữ liệu đi vào chiến lược

- Chặng 3 vẫn khám phá từ khóa bằng nguồn đang có (Autocomplete/GSC/CSV hoặc DataForSEO).
- Sau đó lấy volume Google Ads cho các từ khóa trong phạm vi còn thiếu **volume thị trường**. Không ghi đè volume API/CSV đã có; vẫn giữ KD SEO đã nhập và tín hiệu hiển thị GSC riêng.
- Nhãn nguồn mới: `metric_provider: GOOGLE_ADS`, `metric_type: MEASURED_MARKET_API`. Giao diện danh sách từ khóa hiển thị nguồn **Google Ads**.
- Dùng `avgMonthlySearches` của 12 tháng mặc định, mạng **GOOGLE_SEARCH**, vị trí theo `location_code` của dự án và ngôn ngữ tương ứng.
- Google có thể gộp các biến thể gần giống. Một kết quả chỉ cấp volume cho một từ khóa đại diện trong danh sách yêu cầu, ưu tiên từ chuẩn Google trả về; các biến thể khác giữ nguyên dữ liệu cũ để không nhân lặp cùng lượng tìm kiếm.
- Thiếu `avgMonthlySearches` là chưa có dữ liệu; số 0 trả về rõ ràng mới được ghi nhận là volume bằng 0. Không suy ra KD từ competition/CPC.
- Cache số liệu 30 ngày, tách theo dự án, tài khoản, MCC, vị trí, ngôn ngữ, phiên bản và danh sách từ khóa. Token không được ghi vào cache.
- Gửi tối đa 10.000 từ khóa mỗi request; tự retry lỗi 429/5xx/mạng bằng backoff. Nếu lỗi, chặng 3 cảnh báo và giữ nguồn còn lại, không tự mở chiến dịch hay chuyển sang dịch vụ trả phí khác.
- Cấu hình Google Ads chỉ lấy từ từng dự án, không kế thừa OAuth của dự án khác hoặc từ biến môi trường dùng chung.

## Nguồn chính thức đã đối chiếu

- [Historical metrics](https://developers.google.com/google-ads/api/docs/keyword-planning/generate-historical-metrics)
- [HTTP API v26 schema](https://github.com/googleapis/googleapis/blob/master/google/ads/googleads/v26/services/keyword_plan_idea_service.proto)
- [OAuth](https://developers.google.com/google-ads/api/docs/oauth/overview)
- [Access levels và giới hạn Keyword Planning](https://developers.google.com/google-ads/api/docs/api-policy/access-levels)
- [Chuyển đổi developer token](https://developers.google.com/google-ads/api/docs/api-policy/developer-token)
- [Phí API](https://developers.google.com/google-ads/api/docs/productionize/access-levels?hl=en)
