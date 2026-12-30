"""Module 3 v2 Master Checklist (86 checks / 9 pillars) with 7-part plain-Vietnamese error explanations."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

V2_PILLARS: list[dict[str, str]] = [
    {
        "id": "crawl_access",
        "name": "1. Thu thập, Robots & Hạ tầng",
        "short_name": "Thu thập & Hạ tầng",
        "description": "Robots.txt, lỗi 4xx/5xx, WAF chặn bot, chuỗi Redirect, DNS www/HTTPS, Soft-404, tìm kiếm nội bộ & bảo mật header.",
    },
    {
        "id": "index_reconcile",
        "name": "2. Lập chỉ mục, Canonical & Đối chiếu 4 nguồn",
        "short_name": "Index & Sitemap",
        "description": "Đối chiếu WP ↔ Sitemap ↔ Crawl ↔ GSC, Noindex nhầm, Canonical mâu thuẫn/chết, Sitemap lỗi/trùng lặp, Index Bloat & Hreflang.",
    },
    {
        "id": "architecture_links",
        "name": "3. Kiến trúc Site & Liên kết",
        "short_name": "Liên kết & Độ sâu",
        "description": "Link lỗi trên Header/Footer/Sidebar (sửa 1 chỗ hết trăm lỗi), link nội bộ hỏng/redirect, trang mồ côi, click depth, UTM nội bộ & link ngoại chết.",
    },
    {
        "id": "onpage_content",
        "name": "4. Kỹ thuật On-Page & Nội dung",
        "short_name": "On-Page & Nội dung",
        "description": "Title, Meta Description, Logo bọc H1, thứ bậc Heading, nội dung mỏng, trùng lặp, năm cũ lỗi thời, Unicode NFD & Mobile Viewport.",
    },
    {
        "id": "perf_render_media",
        "name": "5. Hiệu năng, CWV, Render JS & Media",
        "short_name": "Tốc độ, JS & Ảnh",
        "description": "TTFB & Page Cache, CrUX Field CWV, Asset Waterfall, ảnh vỡ/nặng/WebP, LCP lazy-load, DOM bloat, Blocking JS, Tracking trùng & JS Render Diff.",
    },
    {
        "id": "schema_entity",
        "name": "6. Dữ liệu cấu trúc & Thực thể",
        "short_name": "Schema & Thực thể",
        "description": "JSON-LD cú pháp, thiếu Schema, khai báo sai Tổ chức thành Cá nhân (#person/admin), trùng block Schema, đồ thị @id & xung đột Hotline NAP.",
    },
    {
        "id": "geo_ai",
        "name": "7. GEO — Tối ưu Tìm kiếm AI",
        "short_name": "GEO & AI Search",
        "description": "Ma trận 3 tầng AI Bot, trích xuất SSR không cần JS, chặn snippet/AI, E-E-A-T tác giả thật, cấu trúc trích dẫn, /llms.txt & AI Referral GA4.",
    },
    {
        "id": "gsc_ga4_business",
        "name": "8. Hiệu suất & Đối chiếu GSC × GA4",
        "short_name": "Hiệu suất GSC × GA4",
        "description": "Chảy máu Traffic 404, Ăn thịt từ khóa (Cannibalization), Tụt hạng sâu (Decay), Top 10 CTR thấp, Zombie Pages, Engagement thấp & Lỗ hổng mã GA4.",
    },
    {
        "id": "wp_security",
        "name": "9. Sức khỏe WordPress & Bảo mật SEO",
        "short_name": "WordPress & Bảo mật",
        "description": "Xung đột plugin SEO/Redirect, thiếu Page/Redis Cache, plugin rủi ro production, lộ REST users & xmlrpc, phình DB, Tag bloat & bài cũ lâu chưa cập nhật.",
    },
]

_LEGACY_PILLAR_MAP: dict[str, str] = {
    "crawl_access": "crawl_index",
    "index_reconcile": "crawl_index",
    "architecture_links": "architecture",
    "onpage_content": "onpage",
    "perf_render_media": "performance",
    "schema_entity": "schema_entity",
    "geo_ai": "geo_ai",
    "gsc_ga4_business": "crawl_index",
    "wp_security": "crawl_index",
}

PRIORITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "INFO": 3}


def _item(
    code: str,
    rule_id: str,
    title: str,
    pillar: str,
    priority: str,
    owner_role: str,
    owner_label: str,
    sources: list[str],
    what_happened: str,
    root_cause: str,
    impact_seo: str,
    impact_ux: str,
    impact_geo: str,
    fix_steps: list[str],
    acceptance_criteria: str,
    reverify_mode: str = "http_page",
    also_rules: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "rule_id": rule_id,
        "also_rules": also_rules or [],
        "title": title,
        "pillar": pillar,
        "legacy_pillar": _LEGACY_PILLAR_MAP[pillar],
        "priority": priority,
        "owner_role": owner_role,
        "owner_label": owner_label,
        "sources": sources,
        "what_happened": what_happened,
        "root_cause": root_cause,
        "impact_seo": impact_seo,
        "impact_ux": impact_ux,
        "impact_geo": impact_geo,
        "fix_steps": fix_steps,
        "acceptance_criteria": acceptance_criteria,
        "reverify_mode": reverify_mode,
    }


CHECKLIST_V2: list[dict[str, Any]] = [
    # ==================== PILLAR 1: CRAWL & INFRASTRUCTURE (12) ====================
    _item(
        "C01", "robots.googlebot", "Robots.txt đang chặn Googlebot ở trang SEO",
        "crawl_access", "P0", "SEO", "SEO / Dev", ["CRAWL", "SITEMAP", "WP"],
        "Phát hiện {count} URL cần SEO đang bị luật Disallow trong file robots.txt ngăn Googlebot truy cập.",
        "Quên gỡ quy tắc chặn từ môi trường thử nghiệm (staging), hoặc viết dòng Disallow chứa ký tự đại diện (*) quá rộng.",
        "Googlebot không thể đọc nội dung mới; trang có nguy cơ mất thứ hạng hoặc hiển thị dòng 'Không có thông tin cho trang này'.",
        "Người dùng tìm trên Google không thấy mô tả rõ ràng nên bỏ qua kết quả của bạn.",
        "Google AI Overviews không thể trích xuất nội dung từ các trang bị Googlebot chặn đọc.",
        [
            "Mở file robots.txt của website (trong plugin Rank Math/Yoast hoặc thư mục gốc máy chủ).",
            "Tìm các dòng Disallow đang khớp với URL bị chặn trong danh sách bằng chứng bên dưới.",
            "Gỡ bỏ hoặc thu hẹp dòng Disallow để chỉ chặn khu vực quản trị (/wp-admin/, /*?s=), cho phép Googlebot vào trang SEO.",
            "Kiểm tra lại bằng công cụ thử nghiệm robots.txt hoặc bấm nút 'Kiểm tra lại' ngay trên hệ thống.",
        ],
        "File robots.txt trả HTTP 200 và 100% URL cần SEO đều ở trạng thái ALLOWED với Googlebot.",
        reverify_mode="http_page",
    ),
    _item(
        "C02", "http.status_5xx", "Trang trả về lỗi máy chủ 5xx / Timeout",
        "crawl_access", "P0", "IT", "IT / Dev", ["CRAWL", "GSC"],
        "Phát hiện {count} URL trả về mã lỗi máy chủ (500–599) hoặc quá thời gian phản hồi khi truy cập.",
        "Hosting/VPS quá tải RAM hoặc CPU, xung đột code PHP giữa theme/plugin, hoặc lỗi kết nối cơ sở dữ liệu.",
        "Googlebot sẽ giảm mạnh tần suất thu thập toàn site và gỡ dần URL khỏi chỉ mục nếu lỗi 5xx kéo dài.",
        "Khách hàng gặp màn hình trắng/lỗi hệ thống và thoát ngay, ảnh hưởng nặng niềm tin thương hiệu.",
        "Trình thu thập AI Search bỏ qua trang và không thể trích dẫn thông tin từ URL đang lỗi máy chủ.",
        [
            "Kiểm tra PHP Error Log và Nginx/Apache Error Log tại thời điểm quét để tìm chính xác plugin/hàm gây lỗi.",
            "Kiểm tra mức dùng RAM/CPU/PHP-FPM workers trên máy chủ; nâng giới hạn memory_limit nếu cần.",
            "Tạm tắt plugin vừa cập nhật nếu gây xung đột và kiểm tra lại khả năng chịu tải.",
        ],
        "100% URL quan trọng mở ổn định trả HTTP 200, không còn lỗi 5xx hay timeout khi quét lại.",
        reverify_mode="http_page",
    ),
    _item(
        "C03", "http.status", "Trang trả về mã lỗi 4xx (404 / 410 / 403)",
        "crawl_access", "P1", "SEO", "SEO / Dev", ["CRAWL", "SITEMAP"],
        "Phát hiện {count} URL trên website hoặc trong Sitemap trả về mã lỗi 4xx (không tồn tại 404/410 hoặc bị cấm 403).",
        "Bài viết/trang đã bị xóa hoặc đổi đường dẫn slug nhưng chưa cài chuyển hướng 301, hoặc tường lửa WAF chặn nhầm.",
        "Lãng phí ngân sách thu thập của Googlebot và làm thất thoát sức mạnh liên kết nội bộ trỏ về trang hỏng.",
        "Người dùng bấm vào link gặp trang báo lỗi cụt đường, tăng mạnh tỷ lệ thoát.",
        "AI crawler dừng thu thập khi gặp chuỗi trang lỗi 4xx và loại bỏ đường dẫn khỏi nguồn trích dẫn.",
        [
            "Rà soát danh sách URL 4xx: phân loại thành (a) xóa nhầm cần khôi phục, (b) đã đổi URL cần 301, (c) xóa chủ ý.",
            "Với trang đã đổi URL hoặc còn giá trị tương đương: cài Redirect 301 1 bước sang trang đích sống (200).",
            "Với trang xóa chủ ý: gỡ toàn bộ liên kết nội bộ trỏ tới nó và xóa khỏi XML Sitemap.",
        ],
        "Không còn URL nào trong Sitemap hoặc menu/bài viết trả lỗi 4xx; mọi URL cũ có giá trị đều 301 thẳng về trang 200.",
        reverify_mode="http_page",
    ),
    _item(
        "C04", "access.challenge", "WAF / CDN bật màn hình xác minh chống bot",
        "crawl_access", "P0", "IT", "IT / SysAdmin", ["CRAWL"],
        "Phát hiện {count} URL trả về màn hình kiểm tra trình duyệt / xác minh con người (Cloudflare Challenge / CAPTCHA) thay vì nội dung thật.",
        "Cloudflare đang bật chế độ 'Under Attack Mode' hoặc luật WAF chặn User-Agent/dải IP quá chặt.",
        "Googlebot không đọc được nội dung bài viết; có nguy cơ rớt index diện rộng nếu bot bị chặn lặp lại.",
        "Người dùng truy cập trên mạng 4G/VPN bị bắt xác minh nhiều lần gây khó chịu và bỏ trang.",
        "AI Search bots (OAI-SearchBot, PerplexityBot, Claude-SearchBot) không vượt qua được màn hình JS challenge nên mù toàn bộ nội dung.",
        [
            "Đăng nhập Cloudflare / hệ thống WAF, kiểm tra mục Security > Settings và tắt 'Under Attack Mode' nếu đang bật.",
            "Tạo WAF Skip/Allow rule cho các Verified Bots (Googlebot, Bingbot, OAI-SearchBot, PerplexityBot, Claude-SearchBot).",
            "Kiểm tra lại bằng lệnh curl / nút 'Kiểm tra lại' để xác nhận máy chủ trả HTML đầy đủ.",
        ],
        "Trình thu thập nhận trực tiếp mã HTML đầy đủ với HTTP 200, không còn thông báo 'Verify you are human' hay 'Just a moment'.",
        reverify_mode="http_page",
    ),
    _item(
        "C05", "redirect.chain", "Chuỗi chuyển hướng nhiều bước (≥ 2 hops) hoặc vòng lặp",
        "crawl_access", "P1", "Dev", "Dev / SEO", ["CRAWL"],
        "Phát hiện {count} URL phải nhảy chuyển hướng từ 2 bước trở lên mới tới trang đích (hoặc bị kẹt vòng lặp chuyển hướng).",
        "URL bị đổi slug qua nhiều lần, hoặc cài trùng luật redirect ở cả Cloudflare/.htaccess lẫn plugin WordPress.",
        "Lãng phí lượt crawl của Googlebot; nếu chuỗi dài quá 5 bước Googlebot có thể ngừng theo dõi và bỏ trang.",
        "Mỗi bước redirect cộng thêm 150–500ms độ trễ khiến người dùng cảm thấy trang phản hồi chậm.",
        "Một số bot AI chỉ theo tối đa 1–2 bước chuyển hướng nên dễ bỏ sót nội dung ở cuối chuỗi.",
        [
            "Mở danh sách chuỗi chuyển hướng (A → B → C) trong bằng chứng bên dưới.",
            "Sửa quy tắc tại nơi tạo redirect đầu tiên để chuyển thẳng 1 bước 301 từ A → C.",
            "Xóa các quy tắc xung đột gây vòng lặp (A → B → A) giữa server và plugin.",
        ],
        "Mọi chuyển hướng hợp lệ chỉ đi qua đúng 1 bước (301 → 200); không còn chuỗi ≥ 2 hops hoặc vòng lặp.",
        reverify_mode="http_page",
    ),
    _item(
        "C06", "redirect.temporary_302", "Dùng chuyển hướng tạm thời (302/307) thay vì vĩnh viễn (301)",
        "crawl_access", "P2", "SEO", "SEO / Dev", ["CRAWL"],
        "Phát hiện {count} URL đang dùng mã chuyển hướng tạm thời (302 hoặc 307) cho các đường dẫn đã đổi vĩnh viễn.",
        "Người cấu hình để mặc định loại 302 trong plugin chuyển hướng hoặc viết lệnh redirect trên server thiếu tham số 301.",
        "Google có thể giữ lại URL cũ trong chỉ mục lâu hơn và chậm hợp nhất tín hiệu backlink sang URL mới.",
        "Ít ảnh hưởng trực tiếp tới người dùng nhưng dễ gây nhầm lẫn URL hiển thị trên kết quả tìm kiếm.",
        "Công cụ AI dễ lưu nhầm URL cũ thay vì URL chuẩn mới nhất.",
        [
            "Kiểm tra các URL trả về mã 302/307 trong danh sách bằng chứng.",
            "Nếu đây là đổi đường dẫn cố định (không phải A/B test hay khuyến mãi tạm thời), đổi mã sang 301 (hoặc 308).",
        ],
        "Tất cả chuyển hướng vĩnh viễn đều trả mã HTTP 301 (hoặc 308) thẳng 1 bước tới URL chuẩn HTTP 200.",
        reverify_mode="http_page",
    ),
    _item(
        "C07", "hygiene.www_dns_missing", "Chưa đồng bộ tên miền www / non-www và HTTP → HTTPS",
        "crawl_access", "P1", "IT", "IT / DNS", ["CRAWL"],
        "Phát hiện biến thể tên miền phụ (www hoặc non-www) chưa phân giải được DNS hoặc giao thức HTTP chưa tự chuyển 301 về HTTPS chuẩn.",
        "Thiếu bản ghi A/CNAME cho subdomain www trên hệ thống DNS, hoặc máy chủ web chưa bật rule ép chuyển HTTPS.",
        "Thất thoát toàn bộ backlink và lưu lượng trỏ về biến thể www; nếu cả 2 bản cùng trả 200 sẽ gây nhân bản toàn website.",
        "Người dùng quen tay gõ 'www.tenmien.vn' gặp báo lỗi không thể truy cập trang web.",
        "Làm phân tán định danh tên miền chính thức của thương hiệu trên các nguồn trích dẫn AI.",
        [
            "Vào trình quản lý DNS (Cloudflare/nhà cung cấp tên miền), thêm bản ghi A hoặc CNAME cho bản www (hoặc non-www).",
            "Cấu hình Page Rule / Redirect Rule chuyển 301 một bước từ tất cả biến thể phụ (http://, http://www., https://www.) về đúng 1 bản HTTPS chuẩn.",
        ],
        "Cả 3 biến thể phụ đều phân giải DNS thành công và chuyển hướng 301 đúng 1 bước về domain HTTPS chính trả HTTP 200.",
        reverify_mode="site_foundation",
    ),
    _item(
        "C08", "hygiene.soft_404", "Soft-404: Đường dẫn không tồn tại lại trả HTTP 200",
        "crawl_access", "P0", "Dev", "Dev / SysAdmin", ["CRAWL"],
        "Khi kiểm tra một đường dẫn giả không tồn tại, máy chủ vẫn trả mã HTTP 200 (thành công) thay vì HTTP 404.",
        "Cấu hình router/theme WordPress hoặc Nginx bắt toàn bộ đường dẫn sai rồi hiển thị trang trắng/trang chủ với mã 200.",
        "Google tưởng hàng nghìn đường dẫn rác là trang thật, lập chỉ mục rác và giảm độ tin cậy tín hiệu HTTP toàn site.",
        "Khách bấm nhầm link hỏng nhưng bị đẩy về trang không rõ lý do mà không có thông báo trang đã bị xóa.",
        "AI crawler có thể hiểu nhầm trang thông báo lỗi là nội dung thật của website.",
        [
            "Kiểm tra file cấu hình Nginx/Apache (try_files) và template 404.php trong theme WordPress.",
            "Đảm bảo mọi đường dẫn không khớp bất kỳ bài viết/trang nào phải trả đúng mã trạng thái HTTP 404.",
        ],
        "Truy cập bất kỳ đường dẫn không tồn tại nào đều trả về chính xác mã HTTP 404.",
        reverify_mode="site_foundation",
    ),
    _item(
        "C09", "hygiene.bare_404", "Trang báo lỗi 404 quá sơ sài (thiếu thương hiệu & điều hướng)",
        "crawl_access", "P2", "Dev", "Dev Theme", ["CRAWL"],
        "Trang 404 hiện tại có kích thước rất nhỏ (< 1.5 KB), là trang báo lỗi mặc định khô cứng của máy chủ, không có menu hay nút quay lại.",
        "Theme chưa thiết kế file 404.php thân thiện, hoặc máy chủ web chặn trả trang 404 trước khi đi vào WordPress.",
        "Không bị phạt trực tiếp nhưng tăng tỷ lệ thoát nhanh (pogo-sticking) khi khách vô tình rơi vào link cũ.",
        "Khách hàng bị cụt đường và đóng tab ngay lập tức thay vì tiếp tục tìm dịch vụ/bài viết khác trên web.",
        "Không ảnh hưởng trực tiếp tới AI Bot.",
        [
            "Thiết kế lại file 404.php trong theme WordPress có đầy đủ Header/Logo, thông báo dễ hiểu, ô tìm kiếm và 4–6 link tới trang dịch vụ/chuyên mục chính.",
            "Đảm bảo trang 404 đẹp này vẫn giữ đúng mã HTTP 404 (không đổi thành 200).",
        ],
        "Trang 404 trả đúng mã HTTP 404, dung lượng ≥ 2 KB, có đầy đủ giao diện thương hiệu và điều hướng quay lại.",
        reverify_mode="site_foundation",
    ),
    _item(
        "C10", "hygiene.internal_search_broken", "Trang tìm kiếm nội bộ /?s= bị lỗi 5xx hoặc đang cho phép Index",
        "crawl_access", "P1", "SEO", "SEO / Dev", ["CRAWL"],
        "Trang tìm kiếm nội bộ (/?s=...) đang gặp lỗi máy chủ không tìm được, HOẶC đang mở cho Google lập chỉ mục kết quả tìm kiếm.",
        "Lỗi code trong search.php/rule WAF chặn tham số ?s=, hoặc quên bật noindex cho Search Results trong plugin SEO.",
        "Nếu cho index: rất dễ bị kẻ xấu lợi dụng tạo hàng nghìn URL spam tìm kiếm (Japanese keyword hack) đánh tụt toàn site.",
        "Nếu bị lỗi 5xx: khách không thể tìm sản phẩm/bài viết trên website; đồng thời làm hỏng SearchAction trong Schema.",
        "Giảm nguy cơ AI thu thập phải các trang kết quả tìm kiếm rỗng hoặc bị spam từ khóa.",
        [
            "Nếu /?s= báo 5xx/ngắt kết nối: kiểm tra file search.php và quy tắc WAF để khôi phục trả về HTTP 200.",
            "Vào plugin SEO (Rank Math/Yoast) bật 'Noindex' cho trang Kết quả tìm kiếm (Search Results).",
            "Thêm dòng 'Disallow: /*?s=' vào file robots.txt để tiết kiệm crawl budget.",
        ],
        "Trang /?s=... hoạt động bình thường (HTTP 200) cho người dùng, có thẻ meta robots noindex và được chặn crawl trong robots.txt.",
        reverify_mode="site_foundation",
        also_rules=["hygiene.internal_search_indexable"],
    ),
    _item(
        "C11", "hygiene.feed_no_noindex", "Đường dẫn RSS /feed/ trả 200 nhưng chưa gắn noindex",
        "crawl_access", "P2", "SEO", "SEO / Dev", ["CRAWL"],
        "Đường dẫn /feed/ của WordPress đang trả HTTP 200 mà không có header X-Robots-Tag: noindex.",
        "WordPress bật RSS Feed mặc định cho mọi bài viết và chuyên mục mà chưa gắn chỉ thị không lập chỉ mục.",
        "Lãng phí lượt thu thập của Googlebot; đôi khi Google hiện nhầm đường dẫn /feed/ thay vì bài viết chính.",
        "Người dùng bấm nhầm vào link /feed/ sẽ thấy màn hình toàn mã XML khó hiểu.",
        "Tránh để AI thu thập trùng lặp nội dung giữa bản XML feed và bản HTML bài viết chuẩn.",
        [
            "Thêm cấu hình header 'X-Robots-Tag: noindex, follow' cho các đường dẫn */feed/* trên Nginx/Apache/Cloudflare.",
            "Hoặc tắt bớt các feed thừa (comment feed, search feed) trong cài đặt plugin SEO/Perfmatters.",
        ],
        "Đường dẫn /feed/ có header X-Robots-Tag: noindex (hoặc trả 410 nếu website không dùng RSS).",
        reverify_mode="site_foundation",
    ),
    _item(
        "C12", "security.permissions_policy_syntax", "Header bảo mật (Permissions-Policy / Security Headers) sai cú pháp hoặc thiếu",
        "crawl_access", "P2", "IT", "IT / SysAdmin", ["CRAWL"],
        "Header bảo mật Permissions-Policy trên máy chủ bị viết sai cú pháp chuẩn W3C (dùng dấu ';' thay vì ',' hoặc thiếu ngoặc quanh 'self').",
        "Sao chép mẫu cấu hình Security Header cũ trên mạng (cú pháp Feature-Policy cũ) dán vào Nginx/Cloudflare.",
        "Không phạt trực tiếp SEO nhưng làm giảm điểm Best Practices/Security và độ an toàn trình duyệt.",
        "Trình duyệt bỏ qua chính sách bảo mật bị lỗi cú pháp, làm giảm lớp bảo vệ quyền camera/micro/iframe của người dùng.",
        "Không ảnh hưởng trực tiếp tới AI Bot.",
        [
            "Mở cấu hình Header trên Nginx/Apache hoặc Cloudflare Transform Rules.",
            "Sửa header Permissions-Policy về đúng chuẩn W3C, ví dụ: camera=(self), microphone=(self), geolocation=().",
            "Gỡ các header lỗi thời (Expect-CT, X-XSS-Protection) và đảm bảo có HSTS + X-Content-Type-Options: nosniff.",
        ],
        "Toàn bộ Security Headers đúng cú pháp W3C, không còn cảnh báo cú pháp khi kiểm tra lại.",
        reverify_mode="site_foundation",
    ),

    # ==================== PILLAR 2: INDEXABILITY & 4-WAY RECONCILIATION (12) ====================
    _item(
        "I01", "index.noindex", "Trang cần SEO đang bị gắn nhầm thẻ Noindex",
        "index_reconcile", "P0", "SEO", "SEO / Content", ["CRAWL", "WP", "SITEMAP"],
        "Phát hiện {count} trang đang xuất bản cần làm SEO (hoặc có mặt trong Sitemap) lại mang thẻ meta robots 'noindex' hoặc header 'X-Robots-Tag: noindex'.",
        "Quên tắt tùy chọn 'Ngăn công cụ tìm kiếm đánh chỉ mục' trong WordPress, hoặc nhân bản từ một trang mẫu/nháp có sẵn noindex.",
        "Google sẽ loại bỏ hoàn toàn trang này khỏi kết quả tìm kiếm dù nội dung tốt hay có nhiều backlink.",
        "Khách hàng không bao giờ tìm thấy trang dịch vụ/bài viết này trên Google.",
        "Google AI Overviews và nhiều công cụ AI Search tôn trọng noindex nên sẽ không trích dẫn trang.",
        [
            "Mở trang bị lỗi trong WordPress Admin, kéo xuống khung Rank Math/Yoast SEO → tab Advanced.",
            "Chuyển từ 'No Index' sang 'Index' và lưu bài viết.",
            "Nếu bị trên toàn site: vào Settings > Reading và bỏ tích 'Discourage search engines from indexing this site'.",
            "Nếu trang cố ý không muốn index (vd: trang cảm ơn, giỏ hàng): thêm mẫu đường dẫn vào mục Quy tắc loại trừ (Exclude) trong Cài đặt Audit.",
        ],
        "Trang SEO không còn chứa noindex trong HTML lẫn HTTP header, và hiển thị trạng thái Indexable.",
        reverify_mode="http_page",
    ),
    _item(
        "I02", "canonical.multiple", "Khai báo nhiều thẻ Canonical mâu thuẫn trên cùng 1 trang",
        "index_reconcile", "P0", "Dev", "Dev / SEO", ["CRAWL"],
        "Phát hiện {count} trang xuất ra từ 2 thẻ rel='canonical' trở lên trỏ về các đường dẫn khác nhau.",
        "File header.php của theme viết cứng 1 thẻ canonical trong khi plugin Rank Math/Yoast lại in thêm 1 thẻ canonical khác.",
        "Khi thấy 2 thẻ canonical mâu thuẫn, Google có thể bỏ qua toàn bộ và tự chọn sai URL chuẩn để xếp hạng.",
        "Khách hàng dễ thấy sai phiên bản trang (vd bản có tham số rác) trên kết quả tìm kiếm.",
        "AI Search khó xác định đâu là đường dẫn chính thức để gán link trích dẫn.",
        [
            "Kiểm tra mã nguồn HTML của trang mẫu để xác định 2 nguồn sinh ra thẻ canonical (Theme vs Plugin SEO vs HTTP Link Header).",
            "Xóa thẻ canonical viết cứng trong theme hoặc tắt nguồn xuất trùng, chỉ giữ duy nhất 1 nguồn chuẩn (Rank Math/Yoast).",
        ],
        "Mỗi trang chỉ có đúng 1 thẻ rel='canonical' duy nhất và thống nhất giữa HTML với HTTP header.",
        reverify_mode="http_page",
    ),
    _item(
        "I03", "canonical.target", "Thẻ Canonical hỏng cú pháp hoặc trỏ tới trang đích lỗi/redirect/noindex",
        "index_reconcile", "P0", "SEO", "SEO / Dev", ["CRAWL"],
        "Phát hiện {count} trang có thẻ Canonical sai định dạng URL hoặc đang trỏ tới một URL đích bị lỗi 4xx/5xx, đang chuyển hướng 3xx hoặc bị noindex.",
        "Nhập tay URL canonical sai chính tả, dùng đường dẫn tương đối hỏng, hoặc trang đích cũ đã bị xóa/đổi slug.",
        "Tín hiệu hợp nhất trang bị đứt gãy hoàn toàn; Google không thể tin tưởng khai báo canonical của website.",
        "Nguy cơ rớt thứ hạng đồng thời ở cả trang hiện tại lẫn trang đích.",
        "Gây nhiễu tín hiệu nguồn gốc tài liệu khi hệ thống AI gom cụm nội dung.",
        [
            "Mở danh sách URL và kiểm tra cột 'Đích Canonical' bị lỗi.",
            "Cập nhật canonical về đúng URL chuẩn dạng đầy đủ https://... đang trả HTTP 200 trực tiếp và cho phép index.",
        ],
        "100% URL đích của thẻ canonical hợp lệ cú pháp https://..., trả HTTP 200 trực tiếp và không bị noindex.",
        reverify_mode="http_page",
        also_rules=["canonical.valid"],
    ),
    _item(
        "I04", "canonical.sitemap", "URL nằm trong Sitemap nhưng Canonical lại trỏ sang URL khác",
        "index_reconcile", "P1", "SEO", "SEO", ["SITEMAP", "CRAWL"],
        "Phát hiện {count} URL được khai báo trong XML Sitemap nhưng thẻ canonical trên chính trang đó lại chỉ sang một URL khác.",
        "Sitemap chưa tự động loại các trang đã gắn custom canonical, hoặc URL trong Sitemap khác chuẩn dấu '/' / viết hoa / tên miền.",
        "Gửi tín hiệu mâu thuẫn (Sitemap bảo index A, Canonical bảo index B) làm lãng phí ngân sách thu thập.",
        "Không ảnh hưởng trực tiếp UX nhưng kéo chậm quá trình cập nhật chỉ mục bài mới.",
        "Làm giảm độ tin cậy của Sitemap như nguồn danh mục chuẩn cho crawler AI.",
        [
            "Xác định URL nào mới là bản chuẩn cần SEO.",
            "Loại các URL không tự trỏ về chính mình (non-self canonical) ra khỏi XML Sitemap; hoặc chỉnh lại canonical nếu trang đó phải tự trỏ về chính nó.",
        ],
        "100% URL trong XML Sitemap đều là Self-Canonical (tự trỏ về chính mình), trả HTTP 200 và indexable.",
        reverify_mode="http_page",
    ),
    _item(
        "I05", "sitemap.redirect", "XML Sitemap chứa URL đang chuyển hướng (3xx) hoặc lỗi",
        "index_reconcile", "P1", "SEO", "SEO / Cache", ["SITEMAP", "CRAWL"],
        "Phát hiện {count} URL trong file XML Sitemap không trả HTTP 200 trực tiếp mà phải chuyển hướng 3xx (hoặc trả lỗi).",
        "Sitemap bị lưu cache cũ sau khi đổi slug bài viết, hoặc URL trong sitemap khác chuẩn dấu '/' cuối so với URL thật.",
        "Googlebot tốn gấp đôi lượt crawl cho mỗi URL chuyển hướng trong Sitemap và giảm tin cậy vào file Sitemap.",
        "Không ảnh hưởng trực tiếp người dùng nhưng làm chậm tốc độ index bài mới.",
        "Bot AI đọc Sitemap mất thêm bước chuyển hướng để lấy nội dung.",
        [
            "Loại trừ toàn bộ đường dẫn *sitemap*.xml khỏi mọi lớp cache (WP Rocket, LiteSpeed, Cloudflare, Nginx).",
            "Lưu lại cài đặt Sitemap trong Rank Math/Yoast để tái tạo danh sách URL sạch chỉ chứa URL đích HTTP 200.",
        ],
        "100% URL trong XML Sitemap trả trực tiếp HTTP 200, không chuyển hướng và không lỗi.",
        reverify_mode="http_page",
    ),
    _item(
        "I06", "sitemap.duplicate_locs", "XML Sitemap bị trùng lặp URL chéo giữa các file Sitemap con",
        "index_reconcile", "P1", "SEO", "SEO / Cache", ["SITEMAP"],
        "Phát hiện các file sitemap con (vd: post-sitemap1.xml, post-sitemap2.xml) chứa lặp lại cùng một danh sách URL.",
        "Lỗi rất phổ biến khi plugin cache hoặc Cloudflare cache nhầm tham số phân trang của Rank Math/Yoast Sitemap.",
        "Hàng trăm bài viết hợp lệ ở các trang sitemap sau bị đẩy văng khỏi Sitemap, khiến Googlebot bỏ sót không index.",
        "Bài mới đăng rất lâu mới tìm thấy trên Google.",
        "AI Search crawler thu thập theo Sitemap sẽ bỏ sót toàn bộ phần bài viết bị đẩy văng.",
        [
            "Thêm quy tắc loại trừ '*sitemap*.xml' và '*.xsl' khỏi WP Rocket / LiteSpeed / Redis / Cloudflare Cache.",
            "Xóa sạch toàn bộ cache máy chủ và Cloudflare, sau đó mở lại post-sitemap1.xml và post-sitemap2.xml để kiểm tra khác nhau hoàn toàn.",
        ],
        "0 URL bị trùng lặp giữa các file sitemap con; tổng số URL trong Sitemap khớp với tổng bài đang xuất bản.",
        reverify_mode="sitemap",
    ),
    _item(
        "I07", "sitemap.gsc_errors", "Google Search Console đang tồn đọng Sitemap cũ hoặc báo lỗi",
        "index_reconcile", "P1", "SEO", "SEO", ["GSC"],
        "Tài khoản Google Search Console đang khai báo các file Sitemap bị lỗi 404/đọc thất bại hoặc còn lưu Sitemap cũ từ nền tảng/plugin trước.",
        "Đổi từ Yoast sang Rank Math hoặc làm lại website nhưng quên vào GSC xóa các link Sitemap cũ đã chết.",
        "Googlebot liên tục ghi nhận lỗi thu thập Sitemap mỗi chu kỳ kiểm tra.",
        "Không ảnh hưởng trực tiếp người dùng.",
        "Làm nhiễu tín hiệu cấu trúc chỉ mục trên công cụ quản trị tìm kiếm.",
        [
            "Đăng nhập Google Search Console → mục Lập chỉ mục → Sơ đồ trang web (Sitemaps).",
            "Xóa (Remove) toàn bộ các Sitemap báo lỗi 'Không thể tìm nạp' hoặc Sitemap cũ không còn dùng.",
            "Chỉ giữ và nộp duy nhất 1 file Sitemap Index chính (vd: https://domain/sitemap_index.xml).",
        ],
        "Trong GSC chỉ còn duy nhất Sitemap Index chính, trạng thái Thành công (Success) và 0 lỗi.",
        reverify_mode="manual",
    ),
    _item(
        "I08", "wp.published_missing_sitemap", "Bài viết đang Publish trong WordPress bị rớt khỏi XML Sitemap",
        "index_reconcile", "P1", "SEO", "SEO / Dev", ["WP", "SITEMAP"],
        "Đối chiếu trực tiếp WordPress × Sitemap cho thấy có {count} bài viết/trang đang ở trạng thái Publish nhưng không xuất hiện trong XML Sitemap.",
        "Quên bật loại bài viết (Post/Page/Custom Post Type) trong cài đặt Sitemap của Rank Math/Yoast, hoặc do lỗi cache phân trang Sitemap.",
        "Googlebot thiếu tín hiệu khám phá và cập nhật kịp thời cho các trang mới đăng hoặc mới chỉnh sửa.",
        "Khách tìm kiếm bài mới trên Google không thấy xuất hiện.",
        "Các bot AI dựa vào Sitemap để phát hiện nội dung mới sẽ bỏ qua nhóm bài này.",
        [
            "Kiểm tra danh sách bài bị rớt khỏi Sitemap trong bằng chứng bên dưới.",
            "Vào cài đặt Sitemap (Rank Math/Yoast) kiểm tra mục 'Include in Sitemap' cho từng loại Post/Page/CPT và kiểm tra từng bài xem có bị gắn noindex nhầm không.",
            "Tắt cache cho *sitemap*.xml và quét lại để xác nhận.",
        ],
        "100% bài viết/trang đang Publish cần SEO đều có mặt đầy đủ trong XML Sitemap.",
        reverify_mode="sitemap",
    ),
    _item(
        "I09", "inspection.google_index", "Google URL Inspection chưa xác nhận lập chỉ mục / Lệch Canonical",
        "index_reconcile", "P0", "SEO", "SEO / Content", ["GSC", "CRAWL"],
        "Kiểm tra trực tiếp qua Google URL Inspection API cho thấy {count} URL quan trọng chưa được Google lập chỉ mục hoặc Google tự chọn URL chuẩn khác với khai báo.",
        "Nội dung quá mỏng/na ná trang khác ('Đã thu thập nhưng hiện chưa được lập chỉ mục'), thiếu liên kết nội bộ trỏ tới, hoặc trùng ý định với URL khác.",
        "Trang hoàn toàn không thể xuất hiện trên Google Search cho bất kỳ từ khóa nào.",
        "Mọi công sức viết bài và quảng bá cho trang này chưa mang lại traffic tìm kiếm tự nhiên.",
        "Trang chưa vào chỉ mục Google cũng gần như không có cơ hội xuất hiện trong Google AI Overviews.",
        [
            "Xem kỹ lý do 'Coverage State' và 'Google Canonical' trong bảng bằng chứng từng URL.",
            "Nếu do chất lượng/trùng lặp: bổ sung dữ liệu thực tế độc đáo, bảng biểu, góc nhìn chuyên gia để tách biệt rõ với bài khác.",
            "Thêm 3–5 liên kết nội bộ có anchor text rõ nghĩa từ trang mạnh (Trang chủ/Pillar/Chuyên mục) trỏ về trang này.",
            "Vào GSC bấm 'Yêu cầu lập chỉ mục' (Request Indexing) sau khi hoàn tất tối ưu.",
        ],
        "Google URL Inspection trả verdict PASS ('Đã gửi và đã lập chỉ mục') và Google Canonical khớp 100% với User Canonical.",
        reverify_mode="manual",
    ),
    _item(
        "I10", "onpage.archive_bloat", "Phình chỉ mục từ trang lưu trữ ngày, Tag/Author rác & phân trang /page/N/",
        "index_reconcile", "P1", "SEO", "SEO", ["CRAWL", "WP", "GSC"],
        "Phát hiện {count} trang lưu trữ (/YYYY/MM/DD/, /page/2+, /tag/, /author/) đang cho phép lập chỉ mục gây phình rác chỉ mục.",
        "Cài đặt plugin SEO để mặc định cho index Date Archive, trang phân trang sâu hoặc các trang Tag mỏng chỉ có 1–2 bài.",
        "Làm loãng sức mạnh toàn tên miền, lãng phí crawl budget và phát sinh hàng loạt lỗi trùng Title/Meta.",
        "Người dùng trên Google bị dẫn vào trang lưu trữ ngày tháng vô nghĩa thay vì bài viết chi tiết.",
        "Làm nhiễu kho tài liệu khi AI crawler quét toàn bộ website.",
        [
            "Vào Rank Math/Yoast → Titles & Meta → Misc Pages: Tắt (Disable) hoặc gắn Noindex cho Date Archives.",
            "Gắn 'noindex, follow' cho các Tag Archive mỏng (< 3 bài) và Author Archive không có trang hồ sơ chuyên gia.",
            "Tăng số bài mỗi trang chuyên mục (posts_per_page = 12–18) để giảm số trang /page/N/ và cân nhắc noindex /page/2+.",
        ],
        "Các trang Date Archive và lưu trữ rác không còn trong Sitemap và trả về noindex (hoặc 301 gọn về chuyên mục chính).",
        reverify_mode="http_page",
        also_rules=["onpage.pagination_bloat"],
    ),
    _item(
        "I11", "gsc.param_noise_indexed", "URL chứa tham số rác (?utm_, ?fbclid, ?preview) lọt vào chỉ mục GSC",
        "index_reconcile", "P1", "SEO", "SEO / Dev", ["GSC", "GA4", "CRAWL"],
        "Dữ liệu Google Search Console ghi nhận {count} URL có gắn tham số quảng cáo/CMS (?utm_, ?fbclid, ?zarsrc, ?replytocom...) vẫn đang có hiển thị/lọt chỉ mục.",
        "Thiếu thẻ self-canonical chuẩn trỏ về URL gốc sạch, hoặc có liên kết nội bộ/ngoại bộ gắn tham số bị Googlebot thu thập.",
        "Nhân bản nhiều phiên bản của cùng một trang, phân tán tín hiệu xếp hạng và làm bẩn báo cáo GSC/GA4.",
        "Đường link hiển thị trên Google dài ngoằng chứa mã lạ gây kém chuyên nghiệp.",
        "AI có thể trích dẫn nhầm link chứa mã tracking dài thay vì đường dẫn sạch.",
        [
            "Kiểm tra chắc chắn mọi URL gắn tham số tracking đều có thẻ rel='canonical' trỏ về URL gốc không chứa tham số.",
            "Chặn các tham số rác của CMS (như ?replytocom=, ?elementor-preview=, ?add-to-cart=) trong robots.txt.",
            "Gỡ bỏ mọi tham số utm_* bị gắn nhầm trên liên kết nội bộ trong website.",
        ],
        "100% URL có tham số rác đều canonical chính xác về URL sạch và dần biến mất khỏi chỉ mục GSC.",
        reverify_mode="http_page",
    ),
    _item(
        "I12", "international.hreflang", "Cấu hình đa ngôn ngữ Hreflang bị lỗi đích hoặc thiếu liên kết đối ứng",
        "index_reconcile", "P1", "SEO", "SEO / Dev", ["CRAWL"],
        "Phát hiện {count} URL khai báo thẻ hreflang có đường dẫn đích bị lỗi/noindex hoặc thiếu thẻ trỏ ngược lại từ bản ngôn ngữ kia.",
        "Plugin đa ngôn ngữ (WPML/Polylang) xóa nhầm bản dịch 1 bên, hoặc bản dịch đang để nháp/noindex nhưng vẫn còn khai báo hreflang.",
        "Google hiển thị nhầm phiên bản tiếng Anh cho người tìm tiếng Việt (hoặc ngược lại).",
        "Người dùng bấm vào bị chuyển sang ngôn ngữ không mong muốn và thoát trang.",
        "AI Search có thể chọn nhầm phiên bản ngôn ngữ khi trích dẫn.",
        [
            "Kiểm tra danh sách cặp URL hreflang bị lỗi trong bằng chứng.",
            "Đảm bảo cả hai trang bản gốc và bản dịch đều trả HTTP 200, indexable và khai báo thẻ hreflang trỏ qua lại đủ 2 chiều kèm x-default.",
        ],
        "100% cụm hreflang có thẻ đối ứng 2 chiều đầy đủ, đích trả HTTP 200 và đúng chuẩn mã ngôn ngữ ISO.",
        reverify_mode="http_page",
    ),

    # ==================== PILLAR 3: ARCHITECTURE & LINKS (9) ====================
    _item(
        "L01", "links.sitewide_template_issues", "Liên kết trên Header / Footer / Sidebar gây lỗi hoặc Redirect hàng loạt",
        "architecture_links", "P0", "Dev", "Dev / SEO", ["CRAWL"],
        "Phát hiện liên kết sai đặt ngay trên thanh Menu / Chân trang / Sidebar (lặp lại trên hàng chục đến hàng trăm trang toàn website) đang trả 404 hoặc 301.",
        "Đổi đường dẫn trang đích hoặc gõ thiếu dấu '/' cuối URL trong cài đặt Menu WordPress / Footer Widget nhưng quên cập nhật.",
        "Chỉ 1 link sai ở khung template nhân bản thành hàng trăm tới hàng nghìn lượt 404/301 khắp toàn site — đòn bẩy sửa 1 chỗ hết trăm lỗi!",
        "Mọi người dùng ở bất kỳ trang nào bấm vào menu/footer đều gặp trang lỗi hoặc bị khựng lại do redirect.",
        "Lãng phí số lượng lớn yêu cầu thu thập của cả Googlebot lẫn AI crawler.",
        [
            "Xem danh sách chính xác các URL lỗi nằm ở vùng Header / Footer / Sidebar trong bằng chứng bên dưới.",
            "Vào WordPress Admin → Giao diện (Appearance) → Menu / Widgets / Elementor Header & Footer Builder.",
            "Sửa đúng 1 lần duy nhất đường dẫn sang URL đích sống HTTP 200 sạch (đúng https:// và dấu '/' cuối).",
        ],
        "0 liên kết hỏng (4xx) hoặc chuyển hướng (3xx) xuất hiện trên Header, Footer và Sidebar toàn website.",
        reverify_mode="http_page",
    ),
    _item(
        "L02", "links.broken_internal", "Bài viết có liên kết nội bộ trỏ tới trang lỗi (4xx / 5xx)",
        "architecture_links", "P1", "Content", "Content / SEO", ["CRAWL"],
        "Phát hiện {count} trang đang chứa liên kết nội bộ trỏ tới các đường dẫn nội bộ đã bị xóa hoặc lỗi (404/410/5xx).",
        "Xóa bài viết cũ hoặc sửa lại slug bài đích nhưng không cập nhật lại các đường link đã chèn trong bài viết khác.",
        "Làm đứt mạch truyền sức mạnh nội bộ (Link Equity) và lãng phí crawl budget vào đường cụt.",
        "Độc giả đang đọc bài muốn xem thêm chi tiết nhưng bấm vào lại ra trang 404 gây hụt hẫng.",
        "Ngắt quãng đồ thị liên kết ngữ nghĩa giữa các bài viết cùng chủ đề khi AI phân tích cụm nội dung.",
        [
            "Mở danh sách bằng chứng để xem rõ: Bài nguồn → Anchor text → Link đích đang lỗi 404.",
            "Mở từng bài nguồn để thay bằng đường dẫn bài đích mới đang sống (HTTP 200), hoặc gỡ thẻ link nếu không còn bài thay thế.",
        ],
        "0 liên kết nội bộ trong toàn bộ bài viết/trang trỏ tới URL lỗi 4xx/5xx.",
        reverify_mode="http_page",
    ),
    _item(
        "L03", "links.redirect_internal", "Liên kết nội bộ đi vòng qua URL chuyển hướng (3xx)",
        "architecture_links", "P2", "Content", "Content / SEO", ["CRAWL"],
        "Phát hiện {count} trang có liên kết nội bộ không trỏ thẳng vào URL đích mà đi qua bước chuyển hướng 301/302.",
        "Copy đường link cũ trước khi đổi slug, hoặc gõ thiếu/thừa dấu '/' ở cuối URL khi chèn link trong bài.",
        "Googlebot phải gửi 2 request mới tới được bài đích, làm chậm tốc độ thu thập toàn site.",
        "Tăng nhẹ độ trễ mỗi khi người dùng bấm chuyển giữa các bài viết nội bộ.",
        "Không ảnh hưởng nghiêm trọng nhưng làm đồ thị crawl kém sạch.",
        [
            "Cập nhật trực tiếp thuộc tính href trong bài viết/menu sang đúng URL đích cuối cùng (HTTP 200).",
            "Nếu số lượng lớn cùng 1 mẫu (vd thiếu dấu '/' cuối), có thể dùng công cụ Search & Replace an toàn trên database sau khi backup.",
        ],
        "Liên kết nội bộ trỏ thẳng 100% tới URL đích HTTP 200, không còn bước nhảy 3xx trung gian.",
        reverify_mode="http_page",
    ),
    _item(
        "L04", "links.orphan", "Trang mồ côi (Chưa có liên kết nội bộ nào trỏ tới)",
        "architecture_links", "P1", "SEO", "Content / SEO", ["CRAWL", "WP", "SITEMAP", "GSC", "GA4"],
        "Phát hiện {count} trang đang tồn tại trong Sitemap/WP nhưng không có bất kỳ liên kết nội bộ nào từ Trang chủ hay các bài khác trỏ tới.",
        "Đăng bài xong quên gắn vào chuyên mục/bài liên quan, bài cũ bị trôi sâu khỏi phân trang, hoặc landing page làm riêng để chạy quảng cáo.",
        "Googlebot rất khó khám phá và coi đây là trang ít quan trọng nên cực kỳ khó cạnh tranh top cao.",
        "Người dùng duyệt website tự nhiên sẽ không bao giờ nhìn thấy các trang này.",
        "Thiếu liên kết ngữ cảnh từ các trang trụ cột làm giảm độ uy tín chủ đề (Topical Authority) trong mắt AI.",
        [
            "Lọc ra những trang mồ côi có giá trị SEO/chuyển đổi cần giữ.",
            "Chèn ít nhất 2–3 liên kết nội bộ tự nhiên từ Trang chuyên mục, bài trụ cột (Pillar) và các bài cùng chủ đề trỏ về trang này.",
            "Nếu là trang chiến dịch đã hết hạn: cân nhắc gộp (301) hoặc gắn noindex.",
        ],
        "100% trang cần SEO đều có ít nhất 2 liên kết nội bộ (inlinks) từ các trang sống khác trên website.",
        reverify_mode="http_page",
    ),
    _item(
        "L05", "links.click_depth", "Trang bị chôn quá sâu (≥ 4 lượt click từ Trang chủ)",
        "architecture_links", "P2", "SEO", "SEO / Content", ["CRAWL"],
        "Phát hiện {count} trang phải đi qua từ 4 lần bấm chuột trở lên từ Trang chủ mới tới được.",
        "Số bài mỗi trang danh mục quá ít (gây phân trang kéo dài tới trang 10, 20), thiếu cấu trúc trang Hub/Pillar và Breadcrumb.",
        "Các trang nằm sâu ít được Googlebot thu thập lại và nhận ít dòng chảy sức mạnh nội bộ hơn trang nông.",
        "Khách hàng mất nhiều thao tác mới tìm được thông tin cần thiết.",
        "Các trang trụ cột/bảng giá bị chôn quá sâu khó được AI nhận diện là nguồn thông tin ưu tiên của website.",
        [
            "Bật Breadcrumb chuẩn trên mọi trang chi tiết và chuyên mục.",
            "Tăng số bài hiển thị mỗi trang danh mục lên 12–18 bài và bổ sung khối 'Bài viết/Dịch vụ trọng điểm' từ Trang chủ & trang Pillar.",
            "Ưu tiên kéo toàn bộ Money Pages về độ sâu ≤ 2–3 click.",
        ],
        "100% trang trọng điểm (Money Pages) nằm ở độ sâu ≤ 3 click từ Trang chủ.",
        reverify_mode="http_page",
    ),
    _item(
        "L06", "links.internal_utm", "Liên kết nội bộ gắn nhầm tham số theo dõi UTM (phá số liệu GA4)",
        "architecture_links", "P1", "SEO", "SEO / Marketing", ["CRAWL", "GA4"],
        "Phát hiện {count} liên kết dẫn trong chính nội bộ website lại chứa tham số utm_source / utm_medium / utm_campaign.",
        "Nhân sự Marketing copy nhầm link đang dùng để chạy quảng cáo/email dán lên banner, popup hoặc nút bấm bên trong website.",
        "Sinh ra nhiều URL tham số rác và làm nhiễu tín hiệu canonical.",
        "Không lỗi hiển thị nhưng **phá hỏng hoàn toàn dữ liệu đo lường GA4**: mỗi lần khách bấm banner sẽ bị cắt đứt phiên cũ, xóa mất nguồn gốc SEO/Ads thật!",
        "Làm sai lệch cả dữ liệu đo lường lưu lượng AI Referral trong GA4.",
        [
            "Mở danh sách liên kết nội bộ chứa utm_* trong bằng chứng (thường nằm ở banner đầu trang, popup hoặc nút CTA).",
            "Xóa sạch phần ?utm_... khỏi toàn bộ link nội bộ; nếu muốn đo lượt bấm banner hãy dùng sự kiện (GA4 Event / GTM Click Trigger).",
        ],
        "0 liên kết nội bộ trên toàn website chứa tham số utm_*.",
        reverify_mode="http_page",
    ),
    _item(
        "L07", "links.internal_nofollow", "Liên kết nội bộ gắn nhầm rel='nofollow'",
        "architecture_links", "P2", "SEO", "SEO / Content", ["CRAWL"],
        "Phát hiện {count} liên kết nội bộ trỏ tới các trang hợp lệ của chính website nhưng lại bị gắn thuộc tính rel='nofollow'.",
        "Bật nhầm nút 'nofollow' khi chèn link trong trình soạn thảo, hoặc widget/plugin tự gắn nofollow cho link bài liên quan.",
        "Tự chặn dòng chảy sức mạnh SEO nội bộ tới các trang quan trọng của chính mình.",
        "Không ảnh hưởng trực tiếp trải nghiệm người dùng.",
        "Giảm tín hiệu kết nối ngữ nghĩa giữa các tài liệu liên quan trên site.",
        [
            "Mở danh sách các link nội bộ đang bị gắn nofollow.",
            "Gỡ thuộc tính rel='nofollow' khỏi tất cả các link trỏ tới trang cần SEO (chỉ giữ cho link đăng nhập/tiện ích nếu cần).",
        ],
        "0 liên kết nội bộ trỏ tới trang SEO bị gắn rel='nofollow'.",
        reverify_mode="http_page",
    ),
    _item(
        "L08", "links.internal_http_protocol", "Liên kết nội bộ vẫn dùng http:// hoặc lệch tên miền www",
        "architecture_links", "P2", "Dev", "Dev / SEO", ["CRAWL"],
        "Phát hiện {count} liên kết nội bộ trong bài viết/menu vẫn ghi giao thức cũ http:// hoặc sai biến thể www so với domain chuẩn.",
        "Website đã nâng cấp lên HTTPS nhưng các đường dẫn cũ chèn từ trước trong nội dung bài viết chưa được cập nhật.",
        "Phát sinh thêm một bước chuyển hướng 301 ở mọi lượt thu thập liên kết nội bộ.",
        "Gây chậm chuyển trang và đôi khi phát sinh cảnh báo nội dung không an toàn (Mixed Content).",
        "Không ảnh hưởng lớn nhưng nên dọn sạch để cấu trúc URL nhất quán 100%.",
        [
            "Sao lưu cơ sở dữ liệu WordPress.",
            "Chạy cập nhật hàng loạt (Better Search Replace hoặc WP-CLI search-replace) đổi toàn bộ http://tenmien → https://tenmien đúng chuẩn.",
        ],
        "100% liên kết nội bộ dùng đúng giao thức https:// và đúng host chuẩn của website.",
        reverify_mode="http_page",
    ),
    _item(
        "L09", "links.broken_external", "Liên kết ngoại bộ chết (404 / Tên miền không tồn tại)",
        "architecture_links", "P2", "Content", "Content / SEO", ["CRAWL"],
        "Phát hiện {count} liên kết trỏ ra website bên ngoài (nguồn tham khảo, kênh mạng xã hội chân trang, link tài liệu) đã chết hẳn (404/NXDOMAIN).",
        "Trang đối tác đã đóng cửa/đổi URL, kênh mạng xã hội đổi đường dẫn, hoặc file Google Drive tài liệu đã bị xóa.",
        "Làm giảm điểm tin cậy nguồn tham khảo (đặc biệt với bài chuyên môn YMYL cần trích dẫn uy tín).",
        "Khách bấm vào icon mạng xã hội ở chân trang hoặc link tải tài liệu gặp trang báo lỗi.",
        "AI đánh giá bài viết có trích dẫn hỏng kém tin cậy hơn các nguồn có dẫn chứng còn sống.",
        [
            "Xem danh sách link ngoại chết đã lọc sạch bot-block trong bằng chứng.",
            "Thay bằng đường link nguồn mới còn hoạt động (HTTP 200) hoặc gỡ bỏ liên kết nếu nguồn không còn tồn tại.",
        ],
        "0 liên kết ngoại bộ chết thật (404/NXDOMAIN) trên chân trang và các bài viết trọng điểm.",
        reverify_mode="http_page",
    ),

    # ==================== PILLAR 4: ON-PAGE & CONTENT HYGIENE (12) ====================
    _item(
        "O01", "onpage.title", "Trang Indexable thiếu thẻ tiêu đề (<title>)",
        "onpage_content", "P0", "Dev", "Dev / SEO", ["CRAWL"],
        "Phát hiện {count} trang đang cho phép lập chỉ mục nhưng không có thẻ <title> (hoặc thẻ tiêu đề bị rỗng).",
        "Template HTML thiếu hàm gọi tiêu đề wp_head()/title-tag hoặc lỗi cấu hình plugin SEO.",
        "Thẻ <title> là tín hiệu On-Page quan trọng bậc nhất; thiếu nó khiến trang tụt mạnh khả năng xếp hạng.",
        "Google phải tự ghép chữ ngẫu nhiên làm tiêu đề trên kết quả tìm kiếm làm giảm mạnh tỷ lệ bấm (CTR).",
        "AI Search mất tiêu đề chuẩn để trích dẫn tên tài liệu trong danh sách nguồn tham khảo.",
        [
            "Kiểm tra template header.php của theme có hỗ trợ add_theme_support('title-tag') không.",
            "Thiết lập tiêu đề SEO riêng biệt, chứa từ khóa chính cho các trang bị thiếu trong Rank Math/Yoast.",
        ],
        "100% trang indexable đều có thẻ <title> không rỗng, mô tả rõ nội dung trang.",
        reverify_mode="http_page",
    ),
    _item(
        "O02", "onpage.duplicate_title", "Trùng thẻ <title> giống hệt nhau giữa nhiều trang Indexable",
        "onpage_content", "P1", "Content", "Content / SEO", ["CRAWL"],
        "Phát hiện {count} trang khác nhau nhưng lại đặt cùng một thẻ <title> giống y hệt nhau.",
        "Nhân bản bài viết/trang dịch vụ rồi quên đổi tiêu đề SEO, hoặc các trang phân trang /page/2/ dùng chung tiêu đề với trang 1.",
        "Khiến Google khó phân biệt sự khác nhau giữa các trang, tăng nguy cơ cạnh tranh từ khóa nội bộ.",
        "Người dùng thấy hai kết quả giống hệt nhau trên Google không biết nên bấm trang nào.",
        "AI dễ nhầm lẫn khi phân biệt ngữ cảnh giữa các trang có tiêu đề trùng khớp.",
        [
            "Mở nhóm các URL trùng Title trong bằng chứng.",
            "Viết lại tiêu đề SEO riêng cho từng trang theo đúng ý định tìm kiếm; nếu là trang phân trang, thêm biến số trang (vd: '– Trang 2').",
            "Nếu hai trang trùng cả mục đích lẫn nội dung: cân nhắc gộp lại và 301.",
        ],
        "Mỗi URL indexable sở hữu một thẻ <title> độc nhất trên toàn website.",
        reverify_mode="http_page",
    ),
    _item(
        "O03", "onpage.title_length", "Độ dài thẻ <title> quá ngắn (<15) hoặc quá dài (>70 ký tự)",
        "onpage_content", "P2", "Content", "Content / SEO", ["CRAWL"],
        "Phát hiện {count} trang có thẻ <title> quá cụt lủn thiếu ngữ cảnh hoặc quá dài dễ bị Google cắt bớt thành dấu '...'.",
        "Viết tiêu đề quá chung chung (vd: 'Dịch vụ') hoặc tự động nối thêm tên thương hiệu/slogan rất dài vào cuối mỗi tiêu đề.",
        "Mất cơ hội bao phủ từ khóa quan trọng hoặc bị cắt mất ý chính trên màn hình tìm kiếm di động.",
        "Tiêu đề bị cắt cụt làm giảm độ rõ ràng và giảm tỷ lệ nhấp chuột (CTR).",
        "Tiêu đề súc tích, rõ chủ thể giúp AI tóm tắt nguồn chính xác hơn.",
        [
            "Tối ưu lại tiêu đề của các trang trọng điểm về độ dài lý tưởng 30–60 ký tự.",
            "Đặt từ khóa chính ở nửa đầu câu và rút gọn phần tên thương hiệu nối đuôi nếu quá dài.",
        ],
        "Các trang trọng điểm (Money Pages & Top Traffic) có thẻ <title> gọn gàng trong khoảng 30–60 ký tự.",
        reverify_mode="http_page",
    ),
    _item(
        "O04", "onpage.meta_description", "Trang Indexable thiếu hoặc trùng lặp Meta Description",
        "onpage_content", "P2", "Content", "Content / SEO", ["CRAWL"],
        "Phát hiện {count} trang đang bỏ trống thẻ Meta Description hoặc dùng chung một đoạn mô tả giống hệt nhau.",
        "Chưa nhập đoạn mô tả SEO khi xuất bản bài, hoặc plugin điền chung một câu mặc định cho hàng loạt trang.",
        "Không là yếu tố xếp hạng trực tiếp nhưng ảnh hưởng lớn đến CTR tự nhiên từ Google.",
        "Google buộc phải tự cắt một đoạn chữ ngẫu nhiên trên trang (đôi khi trúng chữ menu/breadcrumb) gây kém hấp dẫn.",
        "Đoạn mô tả tóm tắt rõ ràng giúp các hệ thống tìm kiếm hiểu nhanh phạm vi câu trả lời của trang.",
        [
            "Ưu tiên viết Meta Description riêng cho toàn bộ Money Pages và Top trang có nhiều hiển thị trên GSC.",
            "Độ dài chuẩn 120–155 ký tự, nêu rõ giải pháp/lợi ích + từ khóa chính + lời kêu gọi hành động tự nhiên.",
        ],
        "100% trang trọng điểm có Meta Description riêng biệt, không trùng lặp, dài 120–155 ký tự.",
        reverify_mode="http_page",
        also_rules=["onpage.duplicate_meta_description"],
    ),
    _item(
        "O05", "onpage.h1_logo_wrapped", "Lỗi Theme: Logo Header đang bọc trong thẻ <h1> rỗng chữ toàn site",
        "onpage_content", "P0", "Dev", "Dev Theme", ["CRAWL"],
        "Phát hiện {count} trang bọc ảnh Logo ở thanh đầu trang bằng thẻ <h1> không có văn bản.",
        "Lỗi rất hay gặp ở theme WordPress đời cũ khi lập trình viên dùng thẻ <h1> cho logo thay vì <div>/<span>.",
        "Gây lỗi 2 thẻ H1 trên toàn bộ bài viết (1 cái rỗng chữ ở logo) và khiến Trang chủ mất thẻ H1 chứa từ khóa cốt lõi!",
        "Ảnh hưởng khả năng đọc màn hình (Accessibility) cho người dùng khiếm thị.",
        "Trình trích xuất AI đọc nhầm thẻ H1 đầu tiên là rỗng chữ thay vì tiêu đề chính của trang.",
        [
            "Mở file header.php của theme (hoặc Elementor Header Template).",
            "Đổi thẻ <h1> bọc logo sang thẻ <div> hoặc <span> (giữ nguyên class CSS để giao diện không đổi).",
            "Kiểm tra Trang chủ và bổ sung đúng 1 thẻ <h1> rõ nghĩa chứa từ khóa thương hiệu/dịch vụ chính ở phần Hero.",
        ],
        "Logo không còn nằm trong thẻ <h1>; mỗi trang trên toàn site có đúng 1 thẻ <h1> văn bản thật.",
        reverify_mode="http_page",
    ),
    _item(
        "O06", "onpage.h1", "Trang SEO / Money Page thiếu thẻ <h1> hoặc có nhiều hơn 1 thẻ <h1>",
        "onpage_content", "P1", "Dev", "Dev / Content", ["CRAWL"],
        "Phát hiện {count} trang không có thẻ <h1> hiển thị rõ ràng, hoặc có từ 2 thẻ <h1> trở lên cạnh tranh nhau.",
        "Thiết kế bằng Page Builder dùng thẻ <h2>/<div> cỡ chữ to thay cho <h1>, hoặc chèn thêm nhiều thẻ <h1> ở slide banner/popup.",
        "Làm mờ tín hiệu tiêu đề chính giúp Google xác định chủ đề trọng tâm nhất của trang.",
        "Người đọc và trình đọc màn hình khó phân biệt cấu trúc tiêu đề chính – phụ.",
        "AI phân tách đoạn nội dung (chunking) dựa rất mạnh vào cây H1 → H2 → H3; thiếu H1 làm giảm độ rõ ngữ cảnh.",
        [
            "Kiểm tra danh sách các trang thiếu H1 hoặc có nhiều H1 (ưu tiên Money Pages trước).",
            "Đảm bảo mỗi trang có duy nhất 1 thẻ <h1> cho tiêu đề chính; đổi tất cả thẻ <h1> phụ thành <h2>/<h3> hoặc thẻ chữ thường.",
        ],
        "100% trang indexable (đặc biệt Money Pages) có đúng 1 thẻ <h1> hiển thị chứa văn bản rõ nghĩa.",
        reverify_mode="http_page",
        also_rules=["onpage.multiple_h1", "onpage.money_page_missing_h1"],
    ),
    _item(
        "O07", "onpage.heading_hierarchy", "Thứ bậc thẻ Heading bị nhảy cấp (vd: H1 → H4) hoặc thiếu cấu trúc",
        "onpage_content", "P2", "Content", "Content / Dev", ["CRAWL"],
        "Phát hiện {count} trang có thứ bậc tiêu đề bị nhảy cóc bất thường (ví dụ từ H1 nhảy thẳng xuống H4/H5 bỏ qua H2).",
        "Người thiết kế/biên tập chọn thẻ H4/H5 chỉ vì thấy cỡ chữ vừa mắt thay vì giữ đúng thứ tự thẻ và chỉnh kích thước bằng CSS.",
        "Làm giảm độ rõ ràng của dàn ý tài liệu khi Google phân tích từng đoạn trả lời (Passage Ranking).",
        "Người đọc lướt nhanh (skimming) khó nắm bắt cấu trúc luận điểm chính – phụ.",
        "AI Search trích dẫn từng mục câu trả lời hiệu quả hơn nhiều khi bài viết có cây H1 → H2 → H3 chuẩn xác.",
        [
            "Rà soát các template và bài viết trọng điểm bị báo nhảy cấp heading.",
            "Chỉnh lại thứ bậc mạch lạc H1 → H2 → H3; nếu muốn chữ nhỏ hơn ở sidebar/footer hãy đổi sang thẻ <p>/<span> kèm CSS.",
        ],
        "Các trang trọng điểm và bài viết nội dung tuân thủ cây tiêu đề tuần tự H1 → H2 → H3, không nhảy cóc.",
        reverify_mode="http_page",
    ),
    _item(
        "O08", "onpage.thin_content", "Nội dung chính quá mỏng (< 150 từ)",
        "onpage_content", "P1", "Content", "Content / SEO", ["CRAWL", "WP"],
        "Phát hiện {count} trang indexable trong Sitemap có nội dung văn bản chính ít hơn 150 từ.",
        "Đăng bài chỉ chứa vài dòng thông báo ngắn/1 bức ảnh, hoặc trang chuyên mục/dịch vụ mới tạo chưa kịp viết nội dung.",
        "Các trang quá ít thông tin rất khó xếp hạng và nếu có nhiều sẽ kéo giảm đánh giá chất lượng tổng thể của website.",
        "Khách hàng vào không tìm thấy đủ thông tin giải đáp thắc mắc và rời đi ngay.",
        "AI không có đủ dữ kiện chữ để trích dẫn nội dung từ những trang chỉ có ảnh hoặc vài dòng cụt lủn.",
        [
            "Phân loại nhóm trang mỏng: (1) Trang cần SEO → viết mở rộng đầy đủ thông tin, bảng biểu, câu hỏi thường gặp; (2) Trang tiện ích/thông báo mỏng → gắn noindex hoặc gộp (301).",
        ],
        "Không còn trang SEO mục tiêu nào có nội dung dưới 150 từ; các trang tiện ích mỏng đã gắn noindex.",
        reverify_mode="http_page",
    ),
    _item(
        "O09", "duplicates.exact", "Trùng lặp nội dung chính (100% hoặc tương tự cao ≥ 82%)",
        "onpage_content", "P1", "Content", "SEO / Content", ["CRAWL"],
        "Phát hiện {count} trang indexable có phần nội dung chính trùng hệt nhau hoặc giống nhau rất cao với trang khác trên cùng website.",
        "Nhân bản bài viết/trang dịch vụ chỉ đổi tên địa phương hoặc tạo 2 đường dẫn khác nhau cùng hiển thị một nội dung.",
        "Google tự loại bỏ bản trùng, làm phân tán sức mạnh liên kết và dễ phát sinh ăn thịt từ khóa nội bộ.",
        "Người dùng bấm hai bài khác nhau trên web lại đọc phải cùng một nội dung gây mất thiện cảm.",
        "Gây nhiễu nguồn gốc tài liệu chính thức khi AI chọn URL để trích dẫn.",
        [
            "So sánh các cặp URL trùng lặp trong bằng chứng cùng số liệu traffic GSC/GA4.",
            "Nếu cùng mục đích: chọn 1 bản mạnh nhất giữ lại, gộp ý hay và 301 bản phụ về bản chính.",
            "Nếu cần giữ riêng từng khu vực/dịch vụ: viết mới nội dung đặc thù thực sự khác biệt (địa chỉ, hình ảnh, giá, trường hợp thực tế).",
        ],
        "0 cặp URL indexable trùng nội dung 100%; các trang tương tự cao đều đã phân tách rõ mục đích hoặc gộp 301.",
        reverify_mode="http_page",
        also_rules=["duplicates.near"],
    ),
    _item(
        "O10", "onpage.outdated_years", "Tiêu đề / H1 / URL còn chứa năm cũ lỗi thời (2018–2025)",
        "onpage_content", "P2", "Content", "Content / SEO", ["CRAWL", "GSC"],
        "Phát hiện {count} trang có tiêu đề, H1 hoặc đường dẫn vẫn còn ghi các năm cũ đã qua.",
        "Gắn năm cụ thể vào tiêu đề bảng giá/tuyển sinh/hướng dẫn nhưng chưa có lịch rà soát cập nhật sang năm hiện tại.",
        "Làm giảm rõ rệt tỷ lệ bấm chuột (CTR) vì người tìm kiếm ưu tiên thông tin năm mới nhất.",
        "Khách hàng nghi ngờ bảng giá, quy định hoặc chương trình ưu đãi trên website đã hết hạn.",
        "Hệ thống AI Search ưu tiên trích dẫn nguồn có mốc thời gian mới nhất và thường bỏ qua bài mang năm cũ.",
        [
            "Lọc ra các bài evergreen (bảng giá, dịch vụ, tuyển sinh, quy định) trong danh sách bằng chứng.",
            "Cập nhật nội dung, số liệu mới nhất cùng Title/H1 sang năm hiện tại (giữ nguyên slug cũ nếu đang có thứ hạng tốt để không mất top).",
        ],
        "Toàn bộ bài evergreen trọng điểm đã được cập nhật số liệu và tiêu đề đúng năm hiện hành.",
        reverify_mode="http_page",
    ),
    _item(
        "O11", "onpage.unicode_nfd", "Lỗi bảng mã tiếng Việt Unicode tổ hợp (NFD) trong Title / H1",
        "onpage_content", "P2", "Content", "Content / Dev", ["CRAWL"],
        "Phát hiện {count} trang chứa chữ tiếng Việt sử dụng bảng mã Unicode tổ hợp (NFD) thay vì dựng sẵn (NFC).",
        "Copy văn bản từ file PDF, máy tính macOS hoặc phần mềm thiết kế cũ rồi dán thẳng vào WordPress.",
        "Có thể gây sai lệch nhỏ khi so khớp chuỗi từ khóa tiếng Việt ở một số bộ phân tích.",
        "Một số font chữ và trình duyệt hiển thị dấu tiếng Việt bị lệch, vỡ nét gây kém thẩm mỹ.",
        "Chuẩn hóa NFC giúp bộ tách từ (tokenizer) của các mô hình AI xử lý tiếng Việt chính xác hơn.",
        [
            "Chuyển đổi chuỗi tiêu đề/H1 trên các trang bị báo lỗi sang chuẩn Unicode dựng sẵn (NFC) bằng công cụ chuyển mã hoặc gõ lại, rồi lưu bài.",
        ],
        "100% thẻ Title và H1 trên website dùng chuẩn tiếng Việt Unicode dựng sẵn (NFC).",
        reverify_mode="http_page",
    ),
    _item(
        "O12", "onpage.viewport_zoom_blocked", "Thẻ Viewport khóa phóng to trên Mobile (user-scalable=0)",
        "onpage_content", "P2", "Dev", "Dev Theme", ["CRAWL"],
        "Phát hiện {count} trang đặt user-scalable=0 hoặc maximum-scale=1 trong thẻ meta viewport, cấm người dùng phóng to màn hình điện thoại.",
        "Theme cũ thêm sẵn thuộc tính khóa zoom để tránh lỗi vỡ layout trên điện thoại đời cũ.",
        "Vi phạm tiêu chuẩn Accessibility (WCAG) trong báo cáo Google Lighthouse.",
        "Người dùng lớn tuổi hoặc muốn phóng to xem bảng giá/ảnh chi tiết trên điện thoại không thể zoom được.",
        "Không ảnh hưởng trực tiếp AI Bot.",
        [
            "Mở file header.php của theme đang dùng.",
            "Sửa thẻ viewport thành chuẩn: <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">.",
        ],
        "100% trang cho phép người dùng di động phóng to bình thường (không có user-scalable=0 hay maximum-scale=1).",
        reverify_mode="http_page",
    ),

    # ==================== PILLAR 5: PERFORMANCE, CWV, RENDER JS & MEDIA (12) ====================
    _item(
        "P01", "performance.slow_ttfb", "Thời gian phản hồi máy chủ (TTFB) chậm & Thiếu Edge/Page Cache",
        "perf_render_media", "P0", "IT", "IT / SysAdmin", ["CRAWL", "WP"],
        "Phát hiện {count} URL có thời gian phản hồi máy chủ (TTFB) chậm (> 1.800 ms) hoặc 100% trang HTML trả CF-Cache-Status: DYNAMIC không qua bộ nhớ đệm.",
        "Chưa bật Page Cache (WP Rocket/LiteSpeed/FastCGI) hoặc Redis Object Cache; mỗi lượt vào web server đều chạy lại PHP + Database từ đầu.",
        "TTFB chậm trực tiếp kéo sập chỉ số LCP và khiến Googlebot phải giảm tốc độ thu thập website.",
        "Khách hàng phải nhìn màn hình trắng 2–4 giây trước khi nội dung bắt đầu xuất hiện nên thoát rất nhiều.",
        "Các trình thu thập AI Live Fetch (ChatGPT-User, Perplexity-User) có ngưỡng timeout ngắn — TTFB quá chậm khiến bot bỏ cuộc.",
        [
            "Kích hoạt Page Cache ở tầng WordPress/Server (WP Rocket, LiteSpeed Cache hoặc Nginx FastCGI Cache).",
            "Bật Redis Object Cache để giảm tải truy vấn cơ sở dữ liệu lặp lại.",
            "Cân nhắc bật Cloudflare APO hoặc Cache Rules cho trang HTML công khai (nhớ loại trừ /wp-admin/, giỏ hàng và *sitemap*.xml).",
        ],
        "TTFB trung vị toàn site < 600–800 ms; không còn trang trọng điểm nào vượt 1.800 ms; header cache báo HIT.",
        reverify_mode="http_page",
        also_rules=["performance.no_edge_cache"],
    ),
    _item(
        "P02", "performance.field_cwv", "Chỉ số Core Web Vitals thực tế (CrUX Field) chưa đạt ngưỡng Tốt",
        "perf_render_media", "P1", "Dev", "Dev / IT", ["PSI"],
        "Dữ liệu đo từ người dùng Chrome thực tế (CrUX) trên {count} URL cho thấy ít nhất 1 chỉ số LCP (>2.5s), INP (>200ms) hoặc CLS (>0.1) chưa đạt vùng Xanh.",
        "Tổng hợp từ TTFB chậm, ảnh đầu trang nặng/bị lazy-load, quá nhiều JavaScript nặng chạy trên thiết bị di động, hoặc phần tử nhảy bố cục.",
        "Core Web Vitals là tín hiệu chính thức trong đánh giá Trải nghiệm trang (Page Experience) của Google.",
        "Người dùng điện thoại cảm thấy trang mở chậm, bấm nút bị khựng hoặc chữ bị nhảy vị trí khi đang đọc.",
        "Trải nghiệm trang tốt giúp giữ chân lượng khách được AI Search giới thiệu về website.",
        [
            "Kiểm tra chỉ số nào đang đỏ (LCP → xử lý TTFB + ảnh Hero; INP → giảm JS nặng + DOM bloat; CLS → thêm width/height cho ảnh & khung quảng cáo).",
            "Ưu tiên tối ưu các template có nhiều traffic nhất trước (Trang chủ, Chi tiết bài viết, Trang dịch vụ).",
        ],
        "Chỉ số CrUX Field Mobile đạt ngưỡng Tốt: LCP ≤ 2.5s, INP ≤ 200ms và CLS ≤ 0.1.",
        reverify_mode="manual",
    ),
    _item(
        "P03", "performance.heavy_page_weight", "Trọng lượng tải trang (Asset Waterfall) vượt chuẩn > 3 MB",
        "perf_render_media", "P1", "Dev", "Dev / Content", ["RENDER"],
        "Đo tổng dung lượng mạng thực tế khi mở trang mẫu vượt mức 3 MB (có thể lên tới hàng chục MB).",
        "Chèn nhiều ảnh PNG/JPG gốc chưa nén, video tự phát, hoặc tải thừa hàng loạt file CSS/JS/font không dùng tới.",
        "Kéo chậm tốc độ tải trên thiết bị di động và làm giảm điểm Core Web Vitals.",
        "Khách dùng mạng 4G mất nhiều giây mới tải xong trang và tốn dung lượng di động.",
        "Không ảnh hưởng trực tiếp tới crawler đọc HTML thô nhưng làm giảm chuyển đổi của khách từ AI.",
        [
            "Mở bảng Asset Waterfall ở Tab Dữ liệu thô để xem đích danh 10 file nặng nhất.",
            "Nén các ảnh đầu bảng xuống < 150 KB (WebP), tắt tự động tải video nặng và gỡ các thư viện CSS/JS tải thừa.",
        ],
        "Tổng dung lượng tải trang của Trang chủ và các trang đích chính đạt ≤ 2–3 MB.",
        reverify_mode="manual",
    ),
    _item(
        "P04", "media.broken_images", "Ảnh lỗi HTTP 404/403 hoặc hotlink CDN ngoài đã chết",
        "perf_render_media", "P1", "Content", "Content / Dev", ["MEDIA", "CRAWL"],
        "Phát hiện {count} ảnh trên website trả mã lỗi 404/403 không hiển thị được (thường gặp nhất là copy ảnh từ Facebook CDN bị hết hạn token 403).",
        "Copy-paste trực tiếp bài từ Facebook/Zalo/Web khác khiến link ảnh trỏ sang máy chủ ngoài, hoặc upload tên file tiếng Việt có dấu bị lỗi đường dẫn.",
        "Giảm chất lượng nội dung trực quan và mất cơ hội xuất hiện trên Google Images.",
        "Bài viết bị vỡ khung hình, hiện biểu tượng ảnh rách gây mất uy tín nghiêm trọng.",
        "Các hệ thống AI đa phương thức không thể đọc hiểu hình ảnh minh họa bị lỗi.",
        [
            "Mở danh sách ảnh lỗi 404/403 ở Tab Dữ liệu thô → Ảnh & Media.",
            "Tải ảnh gốc về máy, đặt tên file không dấu chuẩn SEO, nén dưới 200 KB rồi tải lên Thư viện Media WordPress để thay thế.",
        ],
        "0 ảnh bị lỗi 404/403 và 0 hotlink tạm từ CDN mạng xã hội trên các trang đang xuất bản.",
        reverify_mode="manual",
    ),
    _item(
        "P05", "media.heavy_images", "Ảnh nội dung quá nặng (≥ 200 KB / ≥ 1 MB)",
        "perf_render_media", "P1", "Content", "Content / IT", ["MEDIA"],
        "Phát hiện nhiều hình ảnh trên website có dung lượng nặng vượt 200 KB (thậm chí ≥ 1 MB mỗi ảnh).",
        "Tải thẳng ảnh chụp gốc độ phân giải 4000px hoặc ảnh PNG xuất từ Canva lên web mà chưa thu nhỏ và nén.",
        "Nguyên nhân số 1 kéo chậm chỉ số LCP và làm tụt điểm PageSpeed Mobile.",
        "Ảnh tải từng khúc chậm chạp trên điện thoại, làm khách thiếu kiên nhẫn rời trang.",
        "Tăng thời gian xử lý của các hệ thống thu thập đa phương thức.",
        [
            "Thu nhỏ chiều rộng ảnh nội dung về tối đa 1200px trước khi đăng và xuất định dạng WebP/JPEG nén tốt (< 150–200 KB).",
            "Với ảnh cũ đã đăng: chạy công cụ nén hàng loạt (ShortPixel, Imagify, Converter for Media hoặc CLI tối ưu ảnh).",
        ],
        "Trên 95% ảnh minh họa nội dung có dung lượng < 200 KB và 0 ảnh nào nặng ≥ 1 MB.",
        reverify_mode="manual",
    ),
    _item(
        "P06", "media.webp_missing", "Máy chủ chưa thực sự phân phối định dạng ảnh WebP / AVIF",
        "perf_render_media", "P2", "IT", "IT / Dev", ["MEDIA"],
        "Khi trình duyệt gửi yêu cầu hỗ trợ WebP (Accept: image/webp), máy chủ vẫn trả về ảnh JPEG/PNG gốc nặng gấp 3–5 lần.",
        "Chưa bật chuyển đổi WebP, hoặc đã cài plugin nhưng thiếu quy tắc rewrite trên Nginx/Cloudflare nên ảnh WebP không được phân phối.",
        "Bỏ lỡ cơ hội giảm ngay 50–80% dung lượng ảnh để cải thiện mạnh điểm LCP Mobile.",
        "Trang tải chậm hơn mức cần thiết trên mạng di động.",
        "Không ảnh hưởng trực tiếp tới AI đọc chữ.",
        [
            "Cài đặt/cấu hình đúng plugin chuyển đổi WebP (Converter for Media / Imagify / ShortPixel) kèm cấu hình Nginx rewrite hoặc bật Cloudflare Polish.",
            "Hoặc chuyển trực tiếp ảnh mới đăng sang định dạng .webp trước khi tải lên WordPress.",
        ],
        "Khi trình duyệt yêu cầu ảnh với Accept: image/webp, máy chủ trả về Content-Type: image/webp (hoặc image/avif).",
        reverify_mode="manual",
    ),
    _item(
        "P07", "media.lcp_lazy_loaded", "Ảnh đầu trang (LCP / Hero) đang bị gắn lazy-load",
        "perf_render_media", "P1", "Dev", "Dev / Cache", ["RENDER", "CRAWL"],
        "Ảnh chính nằm ngay màn hình đầu tiên (Hero/Featured Image) bị gắn thuộc tính loading='lazy' và thiếu ưu tiên tải sớm.",
        "Plugin tối ưu tốc độ hoặc WordPress tự động thêm loading='lazy' cho toàn bộ ảnh mà không loại trừ ảnh đầu trang.",
        "Trực tiếp làm chậm chỉ số LCP thêm 0.5–2 giây vì trình duyệt chờ chạy xong bố cục mới bắt đầu tải ảnh chính.",
        "Người dùng vào trang thấy khoảng trống lớn ở đầu trang một lúc lâu rồi ảnh chính mới hiện ra.",
        "Không ảnh hưởng trực tiếp tới AI Bot.",
        [
            "Trong cài đặt plugin cache (WP Rocket / LiteSpeed / Perfmatters), thêm class/tên file ảnh Hero vào mục 'Exclude from Lazy Load' (hoặc loại trừ 1–2 ảnh đầu tiên).",
            "Bổ sung thuộc tính fetchpriority='high' cho thẻ <img> ảnh Hero/Featured đầu trang.",
        ],
        "Ảnh đầu tiên trên màn hình (LCP) không có loading='lazy' và có thuộc tính fetchpriority='high'.",
        reverify_mode="http_page",
    ),
    _item(
        "P08", "media.missing_dimensions", "Ảnh thiếu thuộc tính kích thước cố định (width / height) hoặc thiếu Alt",
        "perf_render_media", "P2", "Content", "Content / Dev", ["CRAWL", "MEDIA"],
        "Phát hiện {count} trang có thẻ <img> thiếu thuộc tính width/height (gây nhảy bố cục CLS) hoặc bỏ trống mô tả Alt.",
        "Chèn ảnh bằng code thủ công/widget builder không xuất kích thước và biên tập viên quên điền Alt khi tải ảnh.",
        "Thiếu width/height gây lỗi CLS; thiếu Alt làm mất cơ hội xếp hạng trên Google Images.",
        "Khi cuộn trang trên điện thoại, ảnh tải xong bất ngờ đẩy chữ nhảy xuống làm khách bấm nhầm nút.",
        "Thuộc tính Alt là ngữ cảnh chữ quan trọng giúp AI hiểu nội dung bức ảnh minh họa đang nói gì.",
        [
            "Bật tính năng 'Add missing image dimensions' trong plugin tối ưu (WP Rocket/Perfmatters) hoặc bổ sung width/height trong template.",
            "Điền thuộc tính Alt mô tả ngắn gọn, tự nhiên nội dung bức ảnh (ưu tiên các bài dịch vụ & top traffic).",
        ],
        "Ảnh nội dung chính có đủ thuộc tính width/height rõ ràng và mô tả Alt tự nhiên.",
        reverify_mode="http_page",
        also_rules=["onpage.images_alt"],
    ),
    _item(
        "P09", "performance.dom_bloat", "Quá tải số lượng phần tử DOM (> 1.500 DOM nodes)",
        "perf_render_media", "P2", "Dev", "Dev Theme", ["RENDER"],
        "Trang mẫu sau khi dựng giao diện có vượt quá 1.500 phần tử HTML (DOM nodes).",
        "Dùng Elementor/Page Builder lồng quá nhiều tầng section/column/inner-section, hoặc đặt bảng dữ liệu/danh sách quá dài trên 1 màn hình.",
        "Tăng thời gian xử lý trình duyệt và kéo chậm chỉ số tương tác INP trên điện thoại tầm trung.",
        "Cuộn trang và bấm menu/nút lọc trên điện thoại bị giật lag, phản hồi chậm.",
        "HTML quá phình to làm giảm tỷ lệ chữ/code (Text-to-HTML ratio) khiến bộ trích xuất tốn công lọc rác.",
        [
            "Chuyển các bố cục lồng nhau sang Elementor Flexbox Container gọn nhẹ.",
            "Thu gọn danh sách quá dài bằng phân trang, tab hoặc accordion (nhưng giữ nội dung quan trọng có sẵn trong HTML).",
        ],
        "Số lượng DOM nodes trên Trang chủ và các trang đích chính đạt ≤ 1.500 phần tử.",
        reverify_mode="manual",
    ),
    _item(
        "P10", "performance.blocking_js", "Nhiều file JavaScript đồng bộ chặn hiển thị & Thư viện tải thừa",
        "perf_render_media", "P1", "Dev", "Dev / Cache", ["RENDER", "CRAWL"],
        "Phát hiện nhiều file JavaScript đồng bộ nằm trong thẻ <head> chặn quá trình dựng giao diện (hoặc thư viện nặng tải thừa trên mọi trang).",
        "Theme/plugin WordPress mặc định chèn JS/CSS vào toàn bộ website ngay cả trên những trang không hề dùng tính năng đó.",
        "Kéo dài thời gian trang trắng (FCP & LCP chậm), giảm điểm tốc độ di động.",
        "Khách mở link phải đợi tải xong hàng loạt script không liên quan mới thấy nội dung.",
        "Không ảnh hưởng trực tiếp nếu nội dung vẫn có trong HTML thô (SSR).",
        [
            "Bật 'Load JavaScript deferred' và 'Delay JavaScript execution' trong plugin cache (kiểm tra kỹ menu/form sau khi bật).",
            "Dùng Asset CleanUp hoặc Perfmatters tắt CSS/JS của các plugin nặng (slider, flipbook, form) ở những trang không sử dụng.",
        ],
        "Không còn script nặng đồng bộ chặn hiển thị trong <head>; thư viện chuyên biệt chỉ tải ở đúng trang sử dụng.",
        reverify_mode="http_page",
    ),
    _item(
        "P11", "performance.duplicate_tracking", "Mã đo lường (GTM / GA4 / Meta Pixel) bị gắn trùng lặp",
        "perf_render_media", "P1", "Dev", "Dev / Marketing", ["RENDER", "CRAWL"],
        "Phát hiện mã theo dõi (Google Tag Manager, GA4 hoặc Meta Pixel) bị khởi tạo từ 2 lần trở lên trên cùng một trang.",
        "Vừa dán mã thủ công vào file header.php, vừa cài thêm plugin (Site Kit/PixelYourSite), lại gắn tiếp một bản nữa bên trong GTM.",
        "Tăng request mạng thừa kéo chậm thời gian tải trang trên mọi lượt truy cập.",
        "**Làm sai lệch hoàn toàn báo cáo kinh doanh**: đếm gấp đôi lượt xem trang, giảm ảo tỷ lệ thoát và đếm trùng chuyển đổi quảng cáo!",
        "Làm sai lệch số liệu đo lường lưu lượng AI Referral trong GA4.",
        [
            "Kiểm tra 3 vị trí: file header.php của theme, các plugin tracking (Site Kit, Insert Headers, PixelYourSite) và container GTM.",
            "Gom toàn bộ mã GA4/Meta Pixel/Google Ads về quản lý tập trung tại **1 nơi duy nhất** (khuyến nghị GTM) và gỡ sạch các đoạn mã gắn trùng.",
        ],
        "Mỗi mã GA4, GTM và Meta Pixel chỉ khởi tạo đúng 1 lần duy nhất trên mỗi trang (xác nhận qua Tag Assistant).",
        reverify_mode="http_page",
    ),
    _item(
        "P12", "render.directives", "Sai lệch nghiêm trọng giữa HTML gốc và DOM sau khi chạy JavaScript",
        "perf_render_media", "P0", "Dev", "Dev", ["RENDER", "CRAWL"],
        "Phát hiện {count} trang bị JavaScript thay đổi thẻ canonical/robots sau khi tải, HOẶC nội dung chính chỉ xuất hiện sau khi chạy JS.",
        "Giao diện lấy nội dung chính bằng AJAX/client-side JS hoặc script phía trình duyệt ghi đè thẻ SEO.",
        "Googlebot phải xếp hàng bước render JS làm chậm lập chỉ mục nhiều ngày; nếu canonical/robots đá nhau Google sẽ bỏ qua tín hiệu.",
        "Người dùng thấy khung trắng quay vòng chờ tải nội dung trên mạng yếu.",
        "**Rất nghiêm trọng cho GEO**: phần lớn AI Crawler (ChatGPT, Perplexity, Claude) không chạy JS phức tạp nên sẽ đọc ra trang trống rỗng!",
        [
            "Chuyển toàn bộ nội dung chính, tiêu đề, link điều hướng, thẻ canonical và meta robots sang render sẵn từ máy chủ (SSR / HTML tĩnh).",
            "Tuyệt đối không dùng JavaScript để sửa lại canonical hoặc meta robots khác với HTML ban đầu.",
        ],
        "HTML gốc từ máy chủ chứa ≥ 90% nội dung chính và khớp 100% thẻ canonical/robots với DOM sau render.",
        reverify_mode="manual",
        also_rules=["render.content"],
    ),

    # ==================== PILLAR 6: SCHEMA & ENTITY GRAPH (7) ====================
    _item(
        "S01", "schema.syntax", "Dữ liệu cấu trúc JSON-LD bị lỗi cú pháp",
        "schema_entity", "P0", "Dev", "Dev / SEO", ["CRAWL"],
        "Phát hiện {count} trang có khối mã Schema JSON-LD viết sai cú pháp JSON nên công cụ tìm kiếm không thể đọc được.",
        "Chèn tay đoạn mã JSON-LD bị thiếu dấu phẩy/ngoặc nhọn, hoặc tiêu đề/mô tả chứa dấu ngoặc kép chưa được xử lý ký tự thoát (escape).",
        "Toàn bộ khối Schema bị Google bỏ qua, mất hoàn toàn khả năng hiển thị kết quả giàu thông tin (Rich Results).",
        "Kết quả tìm kiếm kém nổi bật hơn đối thủ có sao đánh giá/breadcrumb/FAQ.",
        "AI Search không thể đọc dữ liệu có cấu trúc về thực thể và tác giả trên trang này.",
        [
            "Copy khối JSON-LD bị lỗi dán vào công cụ Google Rich Results Test hoặc JSONLint để xem chính xác dòng báo lỗi.",
            "Sửa lại template/plugin sinh Schema và kiểm tra lại cho đến khi hợp lệ 100%.",
        ],
        "100% khối JSON-LD trên website parse hợp lệ, 0 lỗi cú pháp.",
        reverify_mode="http_page",
    ),
    _item(
        "S02", "schema.missing", "Trang quan trọng chưa khai báo Schema JSON-LD",
        "schema_entity", "P1", "SEO", "SEO / Dev", ["CRAWL", "WP"],
        "Phát hiện {count} trang quan trọng trong Sitemap/Money Pages chưa có bất kỳ khối dữ liệu cấu trúc JSON-LD nào.",
        "Chưa bật module Schema trong plugin SEO hoặc chưa gán mẫu Schema cho loại bài viết/trang dịch vụ này.",
        "Bỏ lỡ tín hiệu giải thích rõ loại trang (Article, Service, Product, MedicalClinic, BreadcrumbList) cho Google.",
        "Mất cơ hội hiển thị các thành phần giàu thông tin giúp tăng tỷ lệ bấm chuột trên Google.",
        "Schema là ngôn ngữ chuẩn giúp mô hình AI nhận diện chính xác thực thể, giá cả, địa điểm và tác giả.",
        [
            "Vào cài đặt Schema trong Rank Math/Yoast, thiết lập mẫu mặc định phù hợp cho từng loại: Trang chủ (Organization/WebSite), Bài viết (Article), Dịch vụ/Sản phẩm (Service/Product/Course).",
            "Bật thêm BreadcrumbList Schema cho toàn site.",
        ],
        "100% trang trọng điểm và bài viết SEO đều có khối JSON-LD đúng loại nội dung.",
        reverify_mode="http_page",
    ),
    _item(
        "S03", "schema.entity_misclassified", "Khai báo sai Thực thể Tổ chức thành Cá nhân (#person / tên admin)",
        "schema_entity", "P0", "SEO", "SEO", ["CRAWL"],
        "Phát hiện {count} trang khai báo thực thể thương hiệu là Cá nhân (@type: Person / #person) hoặc lấy tên tài khoản quản trị (admin) làm tên tổ chức!",
        "Cài đặt mặc định mục Local SEO trong Rank Math/Yoast để nhầm loại 'Person' thay vì 'Organization'.",
        "Google Knowledge Graph hiểu sai doanh nghiệp/tổ chức của bạn là một cá nhân tự do, làm yếu nghiêm trọng uy tín thương hiệu.",
        "Thông tin bảng tri thức (Knowledge Panel) của thương hiệu khó hình thành hoặc hiển thị sai.",
        "ChatGPT/Gemini/Perplexity rất dễ nhầm lẫn bản chất thực thể thương hiệu khi tổng hợp câu trả lời.",
        [
            "Vào Rank Math → Titles & Meta → Local SEO (hoặc Yoast → Site representation).",
            "Chuyển từ 'Person' sang 'Organization' (hoặc loại chuyên ngành chuẩn như MedicalClinic, CollegeOrUniversity, AutoDealer).",
            "Điền đầy đủ Tên thương hiệu chính thức, Logo chuẩn, Hotline, Địa chỉ và danh sách liên kết mạng xã hội/báo chí uy tín (sameAs).",
        ],
        "Thực thể gốc toàn site khai báo đúng @type Tổ chức chuyên ngành, tên thương hiệu chuẩn, không còn #person hay tên user admin.",
        reverify_mode="http_page",
    ),
    _item(
        "S04", "schema.duplicate_blocks", "Trùng lặp nhiều khối Schema cùng loại trên 1 trang",
        "schema_entity", "P1", "SEO", "SEO / Dev", ["CRAWL"],
        "Phát hiện {count} trang xuất hiện từ 2 khối JSON-LD độc lập cùng một loại (vd: 2 Organization, 2 FAQPage, 2 Product/Course).",
        "Vừa bật Schema trong Rank Math/Yoast, vừa cài thêm plugin Schema riêng hoặc chèn tay mã JSON-LD vào trong bài.",
        "Xung đột dữ liệu giữa 2 khối khiến Google từ chối hiển thị Rich Results.",
        "Giảm khả năng nổi bật trên trang kết quả tìm kiếm.",
        "AI gặp thông tin mâu thuẫn giữa 2 khối khai báo cùng loại trên cùng một trang.",
        [
            "Xác định nguồn nào sinh ra khối Schema thứ 2 (plugin phụ, theme hay code nhúng trong bài viết).",
            "Gỡ bỏ khối trùng lặp và hợp nhất mọi thông tin chuẩn vào đúng 1 đồ thị @graph duy nhất.",
        ],
        "Mỗi loại thực thể chính chỉ khai báo đúng 1 lần nhất quán trên mỗi trang.",
        reverify_mode="http_page",
    ),
    _item(
        "S05", "schema.homepage_article_type", "Trang chủ bị gắn nhầm Schema @type: Article / BlogPosting",
        "schema_entity", "P1", "SEO", "SEO", ["CRAWL"],
        "Trang chủ website đang khai báo loại dữ liệu cấu trúc là Bài viết tin tức (Article/BlogPosting) thay vì WebSite + Organization.",
        "Cấu hình mặc định loại Schema cho toàn bộ Pages là Article mà quên loại trừ Trang chủ.",
        "Gửi sai tín hiệu ngữ nghĩa cốt lõi nhất về bản chất của Trang chủ tới Google.",
        "Ít tác động trực tiếp UX nhưng sai chuẩn cấu trúc thương hiệu.",
        "AI dễ hiểu nhầm Trang chủ là một bài blog đơn lẻ thay vì trang đại diện chính thức của tổ chức.",
        [
            "Mở trình chỉnh sửa Trang chủ trong WordPress → tab Schema của plugin SEO.",
            "Gỡ bỏ Schema Article/BlogPosting trên Trang chủ, chỉ giữ WebSite + Organization / LocalBusiness chuyên ngành.",
        ],
        "Trang chủ chỉ khai báo WebSite và thực thể Organization/LocalBusiness phù hợp, không có Article.",
        reverify_mode="http_page",
    ),
    _item(
        "S06", "schema.properties", "Schema JSON-LD thiếu thuộc tính cốt lõi hoặc đồ thị @id bị đứt gãy",
        "schema_entity", "P1", "SEO", "SEO / Dev", ["CRAWL"],
        "Phát hiện {count} trang có Schema thiếu các trường bắt buộc (như author, datePublished, headline, address, telephone) hoặc tham chiếu @id trỏ vào nút không tồn tại.",
        "Chưa điền đủ thông tin tác giả/doanh nghiệp trong cài đặt SEO, hoặc code custom Schema dùng sai mã @id.",
        "Giảm mạnh độ hoàn thiện của dữ liệu cấu trúc và làm mất điều kiện hiển thị Rich Results.",
        "Thiếu thông tin ngày xuất bản/tác giả/địa chỉ hiển thị ngay trên SERP.",
        "Đứt gãy liên kết @id khiến AI không nối được chuỗi quan hệ: Tác giả chuyên gia → Bài viết → Tổ chức chủ quản.",
        [
            "Xem danh sách thuộc tính đang thiếu trong bảng bằng chứng từng URL.",
            "Bổ sung đầy đủ các trường chuẩn theo Schema.org và thống nhất hệ thống định danh @id (#organization, #website, #author).",
        ],
        "0 lỗi thiếu thuộc tính cốt lõi trên các trang trọng điểm; 100% tham chiếu @id khớp với node đã khai báo.",
        reverify_mode="http_page",
        also_rules=["schema.graph"],
    ),
    _item(
        "S07", "geo.nap_phone_mismatch", "Xung đột thông tin NAP (Hotline Footer khác với JSON-LD Schema)",
        "schema_entity", "P1", "SEO", "SEO / Brand", ["CRAWL"],
        "Số điện thoại hotline hiển thị công khai trên Header/Footer khác hoàn toàn với số điện thoại đang khai báo trong mã ngầm JSON-LD Schema.",
        "Doanh nghiệp đổi số hotline mới trên giao diện web nhưng quên vào cài đặt Schema (Local SEO) để cập nhật lại.",
        "Làm giảm độ tin cậy Local SEO và Google Maps (Google Business Profile).",
        "Khách hàng dễ gọi nhầm vào số cũ không còn liên lạc được.",
        "**Rất hay gặp trên AI Search**: ChatGPT/Gemini đọc mã Schema rồi trả lời sai số điện thoại cũ khi khách hỏi hotline công ty!",
        [
            "Chốt 1 số hotline và địa chỉ chính thức duy nhất.",
            "Cập nhật đồng bộ khớp 100% ở cả 4 nơi: Header/Footer, Trang Liên hệ, JSON-LD Schema và Google Business Profile.",
        ],
        "Số điện thoại và địa chỉ trên giao diện hiển thị khớp 100% với khai báo trong JSON-LD Schema.",
        reverify_mode="http_page",
    ),

    # ==================== PILLAR 7: GEO — AI SEARCH READINESS (8) ====================
    _item(
        "G01", "geo.ai_search_bot_blocked", "Robots.txt đang chặn các Bot Tìm kiếm AI (Tier 1 & Tier 2)",
        "geo_ai", "P0", "SEO", "SEO / IT", ["CRAWL"],
        "File robots.txt đang chặn một hoặc nhiều bot Tìm kiếm AI quan trọng (OAI-SearchBot, PerplexityBot, Claude-SearchBot, Bingbot, Applebot, ChatGPT-User, Perplexity-User).",
        "Bật tùy chọn 'Chặn tất cả AI Bot' ở Cloudflare/Hosting/Plugin bảo mật mà không tách riêng nhóm AI Search với nhóm AI Training.",
        "Nếu chặn Bingbot/Applebot sẽ mất luôn thị phần tìm kiếm Bing, Copilot và Siri.",
        "Khách hàng dùng ChatGPT Search, Perplexity hay Claude tìm dịch vụ của bạn sẽ không bao giờ thấy thương hiệu xuất hiện.",
        "**Tắc hoàn toàn kênh GEO**: thương hiệu tàng hình trên kết quả tìm kiếm AI dù bài viết rất hay.",
        [
            "Mở robots.txt và cài đặt Cloudflare Bot Fight / AI Crawl Control.",
            "Cho phép (Allow) rõ ràng nhóm **AI Search & Live Fetch**: OAI-SearchBot, ChatGPT-User, PerplexityBot, Perplexity-User, Claude-SearchBot, Bingbot, Applebot.",
            "Nếu muốn bảo vệ bản quyền huấn luyện, chỉ chặn riêng nhóm Training (GPTBot, Google-Extended, ClaudeBot).",
        ],
        "100% bot thuộc nhóm Search (Tier 1) và Live Fetch (Tier 2) đều ở trạng thái ALLOWED cho các trang SEO.",
        reverify_mode="site_foundation",
    ),
    _item(
        "G02", "geo.ai_training_policy", "Chính sách AI Training Bots (Tier 3: GPTBot, Google-Extended, ClaudeBot)",
        "geo_ai", "INFO", "SEO", "SEO / Chủ site", ["CRAWL"],
        "Ghi nhận trạng thái cho phép hay chặn đối với nhóm bot thu thập dữ liệu huấn luyện mô hình AI (GPTBot, Google-Extended, ClaudeBot, Meta-ExternalAgent).",
        "Tùy thuộc chính sách sở hữu trí tuệ và chiến lược phủ thương hiệu của chủ website.",
        "Không ảnh hưởng tới thứ hạng Google Search và hoàn toàn không bị trừ điểm kỹ thuật.",
        "Không ảnh hưởng trực tiếp tới trải nghiệm người dùng.",
        "Chặn nhóm Training chỉ ngăn lấy dữ liệu dạy mô hình nền tảng; bạn vẫn xuất hiện bình thường trên AI Search nếu giữ mở Tier 1 & Tier 2.",
        [
            "Xem bảng Ma trận 3 tầng AI Bot ở Tab 'GEO & Hiệu suất' để đảm bảo cấu hình đúng với mong muốn của chủ doanh nghiệp.",
        ],
        "Chính sách AI Training được cấu hình minh bạch, chủ động theo quyết định của chủ website (không trừ điểm).",
        reverify_mode="manual",
    ),
    _item(
        "G03", "geo.ssr_extractability", "Nội dung không trích xuất được từ HTML gốc (Phụ thuộc JavaScript)",
        "geo_ai", "P0", "Dev", "Dev", ["CRAWL", "RENDER"],
        "Phát hiện {count} trang SEO trả về mã HTML thô thiếu nội dung chính (JS Shell / < 80 từ trước khi chạy JavaScript).",
        "Website hoặc khối nội dung chính dùng thư viện Client-Side Rendering (React/Vue/AJAX) tải chữ sau khi trình duyệt mở trang.",
        "Googlebot phải chờ hàng đợi render JS làm chậm tốc độ cập nhật nội dung mới.",
        "Màn hình trống kéo dài trên thiết bị cấu hình thấp hoặc mạng yếu.",
        "**Điểm chết của GEO**: đa số trình thu thập tìm kiếm AI chỉ đọc HTML thô (không chạy JS nặng) nên trang này hoàn toàn vô hình với AI!",
        [
            "Triển khai Server-Side Rendering (SSR) hoặc tạo sẵn HTML tĩnh cho toàn bộ nội dung chính, bảng giá, thông số kỹ thuật và FAQ.",
            "Kiểm tra bằng cách 'Xem nguồn trang (Ctrl+U)' — toàn bộ chữ quan trọng phải đọc được ngay trong HTML gốc.",
        ],
        "100% trang indexable đạt trạng thái SSR-ready (đọc đủ nội dung chính ngay trong HTML thô không cần JS).",
        reverify_mode="http_page",
    ),
    _item(
        "G04", "geo.snippet_restricted", "Trang gắn chỉ thị chặn trích đoạn / chặn AI (nosnippet / max-snippet:0 / noai)",
        "geo_ai", "P1", "SEO", "SEO", ["CRAWL"],
        "Phát hiện {count} trang đang gắn chỉ thị nosnippet, max-snippet:0, noai hoặc noimageai trong thẻ meta robots / HTTP header.",
        "Tích nhầm tùy chọn bảo vệ đoạn trích trong plugin SEO hoặc plugin chống copy nội dung.",
        "Cấm Google hiển thị đoạn mô tả tóm tắt và loại trang khỏi Featured Snippets.",
        "Kết quả của bạn trên Google trống trơn phần mô tả, làm sụt giảm mạnh tỷ lệ nhấp.",
        "Ngăn chặn Google AI Overviews và công cụ tìm kiếm AI trích dẫn câu trả lời từ trang này.",
        [
            "Kiểm tra danh sách URL đang bị gắn chỉ thị hạn chế trong bằng chứng.",
            "Vào cài đặt SEO của trang và gỡ nosnippet / max-snippet:0 (chuyển sang max-snippet:-1) nếu muốn phủ sóng AI Overviews & AI Search.",
        ],
        "0 trang SEO mục tiêu bị gắn nosnippet, max-snippet:0 hoặc noai ngoài ý muốn.",
        reverify_mode="http_page",
    ),
    _item(
        "G05", "geo.generic_author_dominance", "Tín hiệu Tác giả & Kiểm duyệt chuyên môn E-E-A-T còn yếu (toàn tên admin)",
        "geo_ai", "P1", "Content", "Content / SEO", ["CRAWL", "WP"],
        "Đa số bài viết chuyên môn đứng tên tài khoản chung chung (admin, mã nhân viên), thiếu trang tiểu sử tác giả, thiếu người kiểm duyệt (YMYL) hoặc thiếu ngày cập nhật.",
        "Team nội dung dùng chung 1 tài khoản admin để đăng tất cả bài viết trong WordPress.",
        "Làm suy yếu mạnh tín hiệu E-E-A-T (Kinh nghiệm – Chuyên môn – Thẩm quyền – Tin cậy), đặc biệt với ngành y tế, tài chính, giáo dục.",
        "Độc giả khó đặt niềm tin vào bài tư vấn chuyên sâu khi không biết ai là người viết/kiểm chứng.",
        "Mô hình AI ưu tiên trích dẫn nguồn có chuyên gia/bác sĩ/tác giả thật kèm hồ sơ xác thực (Person Schema + sameAs).",
        [
            "Đổi Display Name của tài khoản viết bài sang tên thật kèm chức danh chuyên môn (không để 'admin' hay mã NV).",
            "Viết trang tiểu sử tác giả (Author Bio) nêu rõ kinh nghiệm, bằng cấp và gắn liên kết hồ sơ uy tín (sameAs).",
            "Với lĩnh vực YMYL (y tế/pháp lý/tài chính): bổ sung mục 'Tham vấn/Kiểm duyệt chuyên môn' (reviewedBy) và hiển thị rõ ngày cập nhật.",
        ],
        "Trên 90% bài viết chuyên môn đứng tên tác giả thật có hồ sơ rõ ràng và hiển thị ngày cập nhật minh bạch.",
        reverify_mode="http_page",
    ),
    _item(
        "G06", "geo.chunking_structure", "Cấu trúc bài viết khó trích xuất nhanh cho AI (Text/HTML thấp, thiếu bảng/tóm tắt)",
        "geo_ai", "P2", "Content", "Content / Dev", ["CRAWL"],
        "Tỷ lệ chữ thật so với mã HTML quá thấp (< 5%) hoặc các trang thông tin/bảng giá thiếu cấu trúc bảng HTML thật và danh sách tóm tắt.",
        "Page builder sinh quá nhiều thẻ div thừa; bảng giá/thông số được đăng dưới dạng ảnh chụp thay vì thẻ <table> HTML thật.",
        "Giảm khả năng lên Featured Snippets dạng bảng/danh sách của Google.",
        "Người dùng khó so sánh nhanh thông số và phải phóng to ảnh bảng giá trên điện thoại.",
        "AI rất ưu tiên trích xuất dữ liệu từ bảng <table> HTML thật, danh sách gạch đầu dòng và câu trả lời trực diện ngay dưới Heading.",
        [
            "Chuyển các bảng giá, bảng thông số, lịch học/gói khám từ dạng ảnh sang thẻ <table> HTML chuẩn.",
            "Ở mỗi mục H2 quan trọng, viết 1 câu trả lời trực diện trong 40–60 từ đầu tiên rồi mới giải thích sâu.",
        ],
        "Bảng dữ liệu dùng thẻ <table> HTML chuẩn; các bài kiến thức trọng điểm có cấu trúc Heading + List rõ ràng, tỷ lệ Text/HTML lành mạnh.",
        reverify_mode="http_page",
    ),
    _item(
        "G07", "geo.llms_txt_polluted", "Chất lượng file /llms.txt (Thông tin tham khảo — phát hiện lẫn rác JS/shortcode)",
        "geo_ai", "INFO", "SEO", "SEO / Dev", ["CRAWL"],
        "File /llms.txt trên website đang bị lẫn mã JavaScript thô hoặc shortcode chưa xử lý (không trừ điểm SEO nhưng làm nhiễu ngữ cảnh).",
        "Plugin tự động tạo /llms.txt quét nguyên văn nội dung từ các trang chứa flipbook/shortcode page builder.",
        "Google không yêu cầu /llms.txt và không cộng hay trừ điểm Google Search.",
        "Không ảnh hưởng người dùng bình thường.",
        "Nếu AI agent chủ động đọc /llms.txt để nắm bản đồ website, mã rác JS sẽ làm nhiễu bản tóm tắt thương hiệu.",
        [
            "Tắt tính năng tự động sinh /llms.txt cho các trang chứa shortcode phức tạp.",
            "Biên tập một file /llms.txt tĩnh bằng Markdown sạch gọn: mô tả ngắn thương hiệu + danh sách 15–30 link trang trụ cột quan trọng nhất.",
        ],
        "File /llms.txt (nếu sử dụng) là văn bản Markdown sạch 100%, không chứa mã JS/shortcode và mọi link trong đó đều trả HTTP 200.",
        reverify_mode="site_foundation",
    ),
    _item(
        "G08", "geo.ai_referral_landing_issues", "AI Referral Traffic từ GA4 rơi vào trang đích có lỗi kỹ thuật / thiếu sẵn sàng GEO",
        "geo_ai", "P1", "SEO", "SEO / Content", ["GA4", "CRAWL"],
        "Đối chiếu lưu lượng thực tế từ ChatGPT, Perplexity, Gemini, Claude, Copilot trong GA4 cho thấy có {count} trang đích đang nhận khách từ AI nhưng bị lỗi HTTP/chậm/thiếu Schema/thiếu E-E-A-T.",
        "Chưa theo dõi riêng kênh AI Referral trong báo cáo SEO nên không biết trang nào đang được AI dẫn khách về để bảo vệ và tối ưu.",
        "Các trang đang được AI chọn trích dẫn thường là tài sản có giá trị thông tin rất cao cần ưu tiên bảo vệ.",
        "Khách hàng từ AI Search thường có ý định mua/liên hệ rất cao — để họ rơi vào trang lỗi, chậm hoặc thiếu CTA sẽ mất thẳng đơn hàng!",
        "Nếu trang nguồn đang được AI trích dẫn bị 404 hoặc lỗi thời, AI sẽ nhanh chóng thay thế bằng link của đối thủ.",
        [
            "Mở bảng 'AI Referral Traffic (GA4)' ở Tab 'GEO & Hiệu suất' để xem danh sách trang đích đang có khách từ ChatGPT/Perplexity/Gemini.",
            "Ưu tiên sửa ngay mọi lỗi 404/TTFB chậm/thiếu Schema/thiếu CTA trên đúng nhóm trang đích này.",
            "Cập nhật định kỳ số liệu mới nhất và nhân rộng cấu trúc nội dung thành công sang các chủ đề tương tự.",
        ],
        "100% trang đích đang nhận lưu lượng AI Referral từ GA4 đều trả HTTP 200, SSR-ready, tốc độ nhanh và đầy đủ Schema/CTA.",
        reverify_mode="http_page",
    ),

    # ==================== PILLAR 8: GSC × GA4 CROSS-AUDIT (7) ====================
    _item(
        "D01", "gsc.traffic_404_bleed", "Chảy máu Traffic: URL đang có hiển thị/click trên GSC hoặc GA4 lại trả 404/5xx",
        "gsc_ga4_business", "P0", "SEO", "SEO / Dev", ["GSC", "GA4", "CRAWL"],
        "Phát hiện {count} URL đang có {impressions} lượt hiển thị và {clicks} lượt bấm từ Google (hoặc phiên vào từ GA4) trong 90 ngày qua nhưng hiện tại trả lỗi 404/5xx!",
        "Xóa bài viết cũ, đổi cấu trúc chuyên mục hoặc làm lại website mà không lập bảng ánh xạ chuyển hướng 301 từ URL cũ sang URL mới.",
        "Google sớm gỡ bỏ toàn bộ thứ hạng từ khóa của các URL này và đánh giá tiêu cực độ ổn định toàn site.",
        "**Mất tiền ngay lập tức**: khách thật đang tìm đúng dịch vụ của bạn, bấm từ Google vào nhưng bị rơi xuống trang lỗi 404!",
        "Các đường dẫn từng được AI trích dẫn nếu thành 404 sẽ bị loại bỏ vĩnh viễn khỏi nguồn trả lời.",
        [
            "Sắp xếp danh sách URL chảy máu theo số Clicks & Impressions giảm dần để cứu trang lớn nhất trước.",
            "Cài ngay Redirect 301 từ từng URL cũ sang bài viết/dịch vụ tương đương nhất đang sống (HTTP 200).",
            "Nếu nhiều URL lỗi chung cùng 1 thư mục cũ: dùng ngay 1 dòng Regex 301 trong Rank Math/Nginx để cứu hàng loạt cùng lúc.",
        ],
        "100% URL đang có hiển thị/lượt bấm trong 90 ngày đều trả HTTP 200 hoặc chuyển hướng 301 đúng 1 bước về trang sống HTTP 200.",
        reverify_mode="http_page",
    ),
    _item(
        "D02", "gsc.keyword_cannibalization", "Tự ăn thịt từ khóa (Keyword Cannibalization) trên GSC",
        "gsc_ga4_business", "P1", "SEO", "SEO / Content", ["GSC", "CRAWL"],
        "Dữ liệu truy vấn GSC phát hiện {count} từ khóa chính đang có từ 2 URL trở lên trên cùng website tự tranh giành hiển thị với nhau.",
        "Xuất bản nhiều bài viết/trang dịch vụ có cùng ý định tìm kiếm mà không phân định rõ bài trụ cột và bài vệ tinh.",
        "Google bị phân vân, đổi qua đổi lại URL xếp hạng làm cả hai trang đều kẹt ở trang 2 thay vì 1 trang bứt phá lên Top 3.",
        "Khách hàng dễ bị dẫn nhầm vào bài phụ cũ, ít thông tin chuyển đổi hơn trang dịch vụ chính.",
        "Làm phân tán độ uy tín chủ đề khiến AI không biết nên trích dẫn bài nào.",
        [
            "Mở danh sách cụm từ khóa bị ăn thịt ở Tab 'GEO & Hiệu suất' để xem rõ 2 URL đang cạnh tranh cùng tỷ lệ hiển thị.",
            "Chọn 1 URL chuẩn mạnh hơn (nhiều traffic/backlink/đúng trang chuyển đổi hơn).",
            "Gộp phần nội dung hay từ bài phụ sang bài chính rồi cài 301 Redirect từ bài phụ về bài chính (hoặc viết lại bài phụ nhắm hẳn sang 1 ý định tìm kiếm khác).",
        ],
        "Mỗi từ khóa mục tiêu chỉ tập trung hiển thị ổn định trên 1 URL đích duy nhất.",
        reverify_mode="manual",
    ),
    _item(
        "D03", "gsc.content_decay", "Suy giảm nội dung mạnh (Content Decay / Tụt hạng sâu)",
        "gsc_ga4_business", "P1", "Content", "Content / SEO", ["GSC"],
        "So sánh 2 kỳ dữ liệu GSC liên tiếp cho thấy {count} URL bị sụt giảm lượng Clicks ≥ 30% (hoặc tụt ≥ 3 bậc thứ hạng).",
        "Thông tin trên bài đã cũ so với đối thủ mới cập nhật, phát sinh lỗi kỹ thuật mới, hoặc bị mất vị trí do thay đổi kết quả tìm kiếm/AI Overview.",
        "Bào mòn đều đặn nguồn traffic tự nhiên vốn đã mất nhiều công sức xây dựng lên top.",
        "Nội dung lỗi thời không còn đáp ứng tốt nhu cầu hiện tại của người đọc.",
        "Các bài bị suy giảm độ mới (Freshness) rất dễ bị AI Search thay thế bằng bài mới cập nhật hơn của đối thủ.",
        [
            "Kiểm tra xem URL bị tụt có đang dính lỗi kỹ thuật nào ở Tab 'Việc cần sửa' không (sửa kỹ thuật trước).",
            "So sánh bài của bạn với Top 3 hiện tại trên Google: bổ sung số liệu năm mới, ý còn thiếu, bảng so sánh và câu trả lời trực diện.",
            "Bổ sung 2–3 liên kết nội bộ mới trỏ về bài và ghi mốc Change Log 14/30/60 ngày để theo dõi phục hồi.",
        ],
        "Lượt Clicks và vị trí trung bình ngừng đà giảm và phục hồi tăng trưởng lại trong chu kỳ 28–60 ngày sau khi cập nhật.",
        reverify_mode="manual",
    ),
    _item(
        "D04", "gsc.high_imp_low_ctr", "Hiển thị cao ở Top 10 nhưng CTR thấp bất thường (Cơ hội tăng Click nhanh)",
        "gsc_ga4_business", "P2", "SEO", "SEO / Content", ["GSC", "CRAWL"],
        "Phát hiện {count} URL đã lọt Top 10 Google với lượng hiển thị cao nhưng tỷ lệ bấm chuột (CTR) thấp hơn hẳn mức trung bình của vị trí đó.",
        "Tiêu đề và Meta Description viết mờ nhạt, chứa năm cũ, không khớp sát ý định tìm kiếm hoặc thiếu Rich Snippet nổi bật.",
        "Đây là nhóm 'Cơ hội ăn nhanh (Quick Wins)': không cần xây thêm backlink nhưng sửa tiêu đề tốt có thể tăng 30–100% lượt bấm!",
        "Người tìm kiếm nhìn thấy website nhưng chọn bấm vào đối thủ có tiêu đề rõ lợi ích hơn.",
        "Tiêu đề rõ câu trả lời và thực thể giúp tăng sức hút ngay cả khi bị AI Overview chiếm không gian phía trên.",
        [
            "Mở danh sách URL Top 10 CTR thấp ở Tab 'GEO & Hiệu suất' kèm truy vấn chính đang có nhiều hiển thị nhất.",
            "Viết lại Title sắc nét hơn (gắn đúng từ khóa truy vấn chính, nêu con số/lợi ích cụ thể/năm hiện tại) và tối ưu Meta Description.",
            "Kiểm tra bổ sung Schema phù hợp (FAQ/Product/Review/Breadcrumb) để kết quả nổi bật hơn.",
        ],
        "CTR trung bình của nhóm trang mục tiêu tăng rõ rệt sau 2–4 tuần theo dõi trên GSC.",
        reverify_mode="manual",
    ),
    _item(
        "D05", "cross.zombie_pages", "Trang 'Xác sống' (Zombie Pages: Đăng > 6 tháng nhưng gần như 0 Traffic)",
        "gsc_ga4_business", "P2", "Content", "SEO / Content", ["WP", "GSC", "GA4"],
        "Đối chiếu WordPress × GSC × GA4 phát hiện {count} bài viết đã xuất bản trên 6 tháng, có trong Sitemap nhưng nhận 0 Clicks GSC và ≤ 5 phiên GA4 trong 90 ngày.",
        "Viết bài theo từ khóa không có nhu cầu tìm kiếm thực, nội dung sơ sài, hoặc bài sự kiện cũ đã qua thời hạn quan tâm.",
        "Nếu Zombie Pages chiếm tỷ lệ lớn (> 30% tổng site), chúng kéo loãng điểm chất lượng toàn website và lãng phí crawl budget.",
        "Khách hàng hầu như không nhận được giá trị từ nhóm nội dung này.",
        "Quá nhiều bài chất lượng thấp/không ai đọc làm giảm đánh giá thẩm quyền chủ đề của website.",
        [
            "Phân loại danh sách Zombie Pages thành 3 nhóm xử lý gọn:",
            "(1) Chủ đề còn nhu cầu tìm kiếm → đẩy sang Module 2 để viết nâng cấp lại toàn diện.",
            "(2) Trùng ý với bài mạnh hơn → gộp nội dung và 301 sang bài chính.",
            "(3) Tin sự kiện cũ hết hạn, không có backlink → gắn noindex hoặc dọn gọn để giữ site tinh gọn.",
        ],
        "Tỷ lệ Zombie Pages trên toàn website giảm đều qua từng quý; ngân sách crawl tập trung vào các trang mang lại giá trị.",
        reverify_mode="manual",
    ),
    _item(
        "D06", "ga4.low_engagement_pages", "Trang nhiều Traffic nhưng Tỷ lệ tương tác (Engagement Rate) cực thấp",
        "gsc_ga4_business", "P1", "SEO", "SEO / UX", ["GA4", "CRAWL", "PSI"],
        "Dữ liệu GA4 cho thấy {count} trang đích có nhiều lượt truy cập (≥ 30 phiên) nhưng Engagement Rate rất thấp (< 30%), khách vừa vào đã thoát ngay.",
        "Trang mở quá chậm trên điện thoại, vỡ giao diện mobile, tiêu đề gây hiểu lầm khác nội dung thật, hoặc form/nút đăng ký bị lỗi.",
        "Tín hiệu khách thoát nhanh (pogo-sticking) kéo dài sẽ làm tụt dần thứ hạng từ khóa đang giữ.",
        "**Lãng phí trực tiếp ngân sách SEO & Ads**: kéo được khách vào cửa nhưng mất khách ngay trong 5 giây đầu!",
        "Nội dung không giữ chân được người đọc cũng khó được đánh giá là nguồn giải đáp tốt.",
        [
            "Mở thử từng URL trong danh sách bằng chính điện thoại di động để kiểm tra tốc độ tải, chữ cỡ nhỏ, popup che màn hình và form đăng ký.",
            "Chỉnh lại đoạn mở bài (Above-the-fold) đi thẳng vào đúng điều người tìm kiếm đang cần trong 3 giây đầu tiên.",
            "Kiểm tra xem trang có dính lỗi tốc độ ở Trụ cột 5 không để xử lý song song.",
        ],
        "Engagement Rate của các trang đích trọng điểm cải thiện về ngưỡng lành mạnh của ngành (≥ 45–55%).",
        reverify_mode="manual",
    ),
    _item(
        "D07", "ga4.tracking_gap", "Lỗ hổng đo lường GA4 (Trang có nhiều Click GSC nhưng 0 phiên trên GA4)",
        "gsc_ga4_business", "P1", "Dev", "Dev / Marketing", ["GSC", "GA4", "WP", "RENDER"],
        "Đối chiếu GSC × GA4 phát hiện {count} URL đang có lượt bấm thực tế từ Google (≥ 10 clicks) nhưng GA4 ghi nhận 0 phiên truy cập!",
        "Landing page dựng bằng template riêng (như Elementor Canvas hoặc trang HTML rời) bị thiếu đoạn mã Google Analytics / GTM.",
        "Không ảnh hưởng trực tiếp thứ hạng Google nhưng làm mù dữ liệu ra quyết định SEO.",
        "Đội Marketing mất trắng dữ liệu chuyển đổi, không đo được hiệu quả bài viết và không tạo được tệp khách Remarketing.",
        "Không thể đo lường xem trang này có đang nhận lưu lượng từ AI Search hay không.",
        [
            "Mở danh sách URL bị hổng đo lường trong bằng chứng và kiểm tra bằng tiện ích Google Tag Assistant / GA4 DebugView.",
            "Chèn lại mã GTM / GA4 chuẩn vào phần <head> của các template landing page bị sót.",
        ],
        "100% trang đang có lượt bấm từ Google Search đều ghi nhận phiên truy cập tương ứng trên GA4.",
        reverify_mode="http_page",
    ),

    # ==================== PILLAR 9: WORDPRESS BACKEND & SECURITY (7) ====================
    _item(
        "W01", "wp.plugin_conflicts_or_risk", "Xung đột nhiều Plugin SEO / Redirect đang cùng kích hoạt",
        "wp_security", "P0", "IT", "IT / SEO", ["WP"],
        "Phát hiện WordPress đang bật song song từ 2 plugin SEO trở lên (vd: Rank Math + Yoast) hoặc từ 2 plugin Redirect trở lên cùng lúc.",
        "Đổi công cụ SEO hoặc nhiều nhân sự tự cài thêm plugin chuyển hướng nhưng quên tắt và gỡ bỏ plugin cũ.",
        "Gây nhân bản thẻ Canonical/Schema/Sitemap, tạo vòng lặp chuyển hướng 301 và làm chậm đáng kể thời gian xử lý PHP.",
        "Tăng nguy cơ lỗi giao diện và sập trang khi cập nhật WordPress.",
        "Xuất trùng nhiều khối JSON-LD mâu thuẫn gây nhiễu dữ liệu thực thể cho AI.",
        [
            "Kiểm tra danh sách plugin xung đột được liệt kê trong bằng chứng.",
            "Xuất (export) toàn bộ quy tắc chuyển hướng cần giữ về đúng **1 plugin SEO duy nhất**, sau đó Tắt (Deactivate) và Xóa (Delete) plugin trùng.",
        ],
        "Website chỉ kích hoạt duy nhất 1 plugin SEO và 1 hệ thống quản lý Redirect.",
        reverify_mode="manual",
    ),
    _item(
        "W02", "wp.page_cache_disabled", "WordPress thiếu Page Cache hoặc Redis Object Cache đang tắt",
        "wp_security", "P1", "IT", "IT / SysAdmin", ["WP", "CRAWL"],
        "Kiểm tra cấu hình WordPress cho thấy chưa kích hoạt plugin/hệ thống Page Cache hoặc Persistent Object Cache (Redis) đang tắt.",
        "Bàn giao website xong nhưng chưa cấu hình lớp đệm (caching) cho máy chủ và cơ sở dữ liệu.",
        "Làm chậm TTFB lên 2–4 giây, giảm tốc độ crawl của Googlebot và tụt điểm Core Web Vitals.",
        "Website chậm chạp và dễ sập (lỗi 500/502) khi chạy chiến dịch quảng cáo có nhiều người truy cập cùng lúc.",
        "Gây timeout cho các trình thu thập AI Live Fetch.",
        [
            "Cài đặt và kích hoạt 1 giải pháp Page Cache phù hợp máy chủ (LiteSpeed Cache, WP Rocket hoặc Nginx FastCGI Cache).",
            "Kích hoạt Redis Object Cache trên máy chủ hosting/VPS để tăng tốc truy vấn cơ sở dữ liệu.",
        ],
        "Page Cache và Redis Object Cache hoạt động ổn định; TTFB giảm xuống dưới 600–800 ms.",
        reverify_mode="manual",
    ),
    _item(
        "W03", "wp.risky_prod_plugins", "Plugin rủi ro bảo mật hoặc công cụ tạm còn bật trên Production",
        "wp_security", "P0", "IT", "IT / Dev", ["WP"],
        "Phát hiện các plugin có rủi ro bảo mật cao (như WP File Manager, Filester) hoặc công cụ migrate tạm đang bật trực tiếp trên website chạy thật.",
        "Lập trình viên dùng để chỉnh sửa file/di chuyển dữ liệu khi cài đặt website nhưng quên gỡ bỏ sau khi hoàn tất.",
        "**Rủi ro sống còn cho SEO**: các plugin File Manager là mục tiêu hàng đầu của hacker để chiếm quyền và tiêm hàng nghìn trang spam đánh sập toàn bộ tên miền!",
        "Nguy cơ lộ dữ liệu khách hàng hoặc bị chuyển hướng sang trang độc hại.",
        "Website bị tiêm mã spam sẽ bị cả Google lẫn AI Search đưa vào danh sách đen mất sạch uy tín.",
        [
            "Tắt và XÓA NGAY lập tức các plugin File Manager, công cụ migrate tạm (All-in-One Migration, Go Live Update URLs...) khỏi máy chủ production.",
            "Xóa bớt các plugin đang ở trạng thái Inactive không còn dùng tới và chỉ giữ 1 theme mặc định dự phòng.",
        ],
        "0 plugin rủi ro bảo mật/công cụ tạm đang cài trên production; không tồn đọng plugin inactive thừa.",
        reverify_mode="manual",
    ),
    _item(
        "W04", "wp.users_rest_exposed", "Lộ danh sách tài khoản qua /wp-json/wp/v2/users hoặc mở /xmlrpc.php",
        "wp_security", "P1", "IT", "IT / Security", ["CRAWL", "WP"],
        "Endpoint /wp-json/wp/v2/users đang công khai tên đăng nhập quản trị, hoặc đường dẫn /xmlrpc.php đang mở cho phép gửi lệnh POST.",
        "Cấu hình mặc định của WordPress mở sẵn cả 2 đường dẫn này mà chưa được khóa bảo vệ.",
        "Tạo điều kiện cho bot dò mật khẩu tự động (brute-force) và tấn công DDoS làm quá tải máy chủ khiến Googlebot gặp lỗi 5xx.",
        "Nguy cơ bị chiếm quyền quản trị website và làm chậm máy chủ do bot tấn công liên tục.",
        "Website bị chiếm quyền sẽ mất sạch uy tín thương hiệu trên cả Google lẫn AI.",
        [
            "Chặn hoàn toàn đường dẫn /xmlrpc.php tại Cloudflare WAF, Nginx/Apache hoặc plugin bảo mật.",
            "Hạn chế truy cập /wp-json/wp/v2/users đối với người dùng chưa đăng nhập (trả 401/403).",
        ],
        "/xmlrpc.php trả 403/404 và /wp-json/wp/v2/users yêu cầu xác thực (401/403) với khách vãng lai.",
        reverify_mode="site_foundation",
        also_rules=["security.xmlrpc_exposed"],
    ),
    _item(
        "W05", "wp.storage_db_bloat", "Database hoặc dung lượng ổ cứng WordPress phình to bất thường",
        "wp_security", "P2", "IT", "IT / SysAdmin", ["WP"],
        "Dung lượng cơ sở dữ liệu (> 300 MB) hoặc thư mục WordPress/Uploads phình rất lớn bất thường.",
        "Tích tụ hàng chục nghìn bản nháp Revisions, bảng log Action Scheduler/Transients không dọn, hoặc bỏ quên file backup .zip/.sql lớn trên hosting.",
        "Truy vấn database chậm kéo tăng TTFB và tăng rủi ro đầy ổ cứng gây lỗi 500 toàn bộ website.",
        "Quản trị viên lưu bài chậm và người dùng tải trang kém ổn định.",
        "Không ảnh hưởng trực tiếp trừ khi làm chậm TTFB hoặc sập server.",
        [
            "Giới hạn số bản lưu nháp trong wp-config.php: define('WP_POST_REVISIONS', 5).",
            "Sao lưu rồi dọn sạch bảng Revisions cũ, Expired Transients và bảng log phình to.",
            "Xóa các file backup .zip/.sql nằm trong thư mục công khai (chuyển sang lưu trữ ngoài như Google Drive/S3).",
        ],
        "Dung lượng Database và ổ cứng gọn sạch; không tồn tại file backup rác trong thư mục web công khai.",
        reverify_mode="manual",
    ),
    _item(
        "W06", "wp.taxonomy_bloat", "Tỷ lệ Tag / Chuyên mục phình to bất thường so với số bài viết",
        "wp_security", "P2", "SEO", "SEO / Content", ["WP", "CRAWL"],
        "Số lượng trang Tag/Taxonomy đang quá lớn so với tổng số bài viết (nhiều thẻ Tag chỉ chứa 1–2 bài viết).",
        "Biên tập viên tự nghĩ và gõ 5–10 thẻ Tag ngẫu hứng cho mỗi bài viết mà không có bộ quy hoạch Tag chuẩn.",
        "Đẻ ra hàng trăm trang lưu trữ mỏng gây loãng sức mạnh tên miền và tự cạnh tranh từ khóa với bài viết chính.",
        "Người dùng bấm vào thẻ Tag chỉ thấy vỏn vẹn 1 bài duy nhất.",
        "Làm loãng kiến trúc chủ đề (Topical Map) khi crawler phân tích website.",
        [
            "Nếu không làm chiến lược SEO trang Tag: đặt 'noindex, follow' cho toàn bộ Tag Archives trong Rank Math/Yoast và bỏ Tag khỏi Sitemap.",
            "Xóa hoặc gộp các thẻ Tag trùng nghĩa chỉ có 1–2 bài; ban hành danh sách chuyên mục/Tag cố định cho đội Content.",
        ],
        "Không để Google lập chỉ mục các trang Tag mỏng (< 3 bài); hệ thống chuyên mục gọn sạch, rõ tầng.",
        reverify_mode="manual",
    ),
    _item(
        "W07", "wp.stale_content", "Nội dung cốt lõi lâu không được cập nhật (dateModified > 12 tháng)",
        "wp_security", "P2", "Content", "Content / SEO", ["WP", "GSC"],
        "Kiểm tra trường ngày chỉnh sửa (modified_at) trong WordPress cho thấy {count} bài viết/trang quan trọng đã quá 12–18 tháng chưa từng được rà soát cập nhật.",
        "Đội ngũ chỉ tập trung sản xuất bài mới mà chưa có quy trình bảo trì định kỳ các bài trụ cột/bảng giá/tư vấn cũ.",
        "Giảm dần tín hiệu tươi mới (Freshness) khiến đối thủ cập nhật thường xuyên dễ vượt mặt.",
        "Khách đọc thấy số liệu, chính sách hoặc quy định cũ nên giảm niềm tin đặt hàng/đặt lịch.",
        "**Rất nhạy với GEO**: các công cụ AI Search ưu tiên rõ rệt các tài liệu có ngày cập nhật mới và dữ kiện hiện hành.",
        [
            "Lọc danh sách bài lâu chưa cập nhật ưu tiên những bài đang có traffic hoặc thuộc trang dịch vụ/trụ cột.",
            "Rà soát cập nhật lại số liệu, quy định, bảng giá mới nhất và lưu cập nhật trung thực dateModified.",
        ],
        "100% trang trụ cột (Pillar/Money Pages) và Top bài kéo traffic đều được rà soát, cập nhật trong vòng 12 tháng gần nhất.",
        reverify_mode="manual",
    ),
]

CHECKLIST_BY_CODE: dict[str, dict[str, Any]] = {item["code"]: item for item in CHECKLIST_V2}
CHECKLIST_BY_RULE: dict[str, dict[str, Any]] = {}
for _entry in CHECKLIST_V2:
    CHECKLIST_BY_RULE[_entry["rule_id"]] = _entry
    for _alias in _entry.get("also_rules", []):
        CHECKLIST_BY_RULE[_alias] = _entry


def get_checklist_entry(rule_id_or_code: str) -> dict[str, Any] | None:
    if rule_id_or_code in CHECKLIST_BY_CODE:
        return CHECKLIST_BY_CODE[rule_id_or_code]
    return CHECKLIST_BY_RULE.get(rule_id_or_code)


def format_what_happened(
    entry: dict[str, Any],
    *,
    count: int = 0,
    clicks: float = 0,
    impressions: float = 0,
    sessions: float = 0,
) -> str:
    tpl = entry.get("what_happened", "")
    try:
        return tpl.format(
            count=count,
            clicks=int(round(clicks)),
            impressions=int(round(impressions)),
            sessions=int(round(sessions)),
        )
    except Exception:
        return tpl


def _format_link_cls(cls: str, status_code: Any = None) -> str:
    c = str(cls or "").upper()
    if "404" in c or status_code == 404:
        return "Lỗi HTTP 404"
    if "410" in c or status_code == 410:
        return "Lỗi HTTP 410"
    if "5XX" in c or (isinstance(status_code, int) and status_code >= 500):
        return f"Lỗi máy chủ HTTP {status_code or '5xx'}"
    if "DNS" in c or "TIMEOUT" in c or status_code == 0:
        return "Chết DNS / Timeout"
    if "301" in c:
        return "Chuyển hướng 301"
    if "302" in c:
        return "Chuyển hướng 302"
    if "307" in c or "308" in c:
        return f"Chuyển hướng {c.split('_')[-1]}"
    if "REDIRECT" in c:
        return "Chuyển hướng 3xx"
    if "BROKEN" in c:
        return f"Link hỏng ({status_code or c})"
    return c or (f"HTTP {status_code}" if status_code else "Cần kiểm tra")


def _expand_evidence_rows(
    code: str,
    code_issues: list[Any],
    artifact: Any,
    by_url: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[str], str, int | None, str | None]:
    """Expand site-level aggregated findings & enrich per-URL findings with exact actionable targets.

    Returns: (evidence_rows, affected_urls, unit_label, override_count, override_sample_detail)
    """
    if not code_issues:
        return [], [], "URL", None, None

    first_iss = code_issues[0]
    first_obs = getattr(first_iss, "observed_value", None)
    first_fid = getattr(first_iss, "finding_id", "")
    first_wf = getattr(first_iss, "workflow_status", "OPEN") or "OPEN"
    first_sev = getattr(first_iss, "severity", "MEDIUM")
    first_exp = getattr(first_iss, "expected_value", None)

    links_forensics = getattr(artifact, "links_forensics", {}) or {}
    media_audit = getattr(artifact, "media_audit", {}) or {}
    sitemap_recon = getattr(artifact, "sitemap_reconciliation", {}) or {}
    geo = getattr(artifact, "geo", {}) or {}
    pages = getattr(artifact, "pages", []) or []

    # 1. L01 — Header/Footer/Sidebar broken or redirecting links
    if code == "L01":
        raw_links = first_obs if isinstance(first_obs, list) and first_obs else (
            links_forensics.get("template_issue_rows") or []
        )
        raw_links = [r for r in raw_links if isinstance(r, dict) and r.get("target_url")]
        if raw_links:
            rows: list[dict[str, Any]] = []
            urls: list[str] = []
            summary_parts: list[str] = []
            for idx, r in enumerate(raw_links[:50], 1):
                t_url = str(r.get("target_url") or "")
                f_url = str(r.get("final_url") or "")
                occ = int(r.get("occurrences_count") or 0)
                ltype = "Nội bộ" if str(r.get("link_type") or "").lower() == "internal" else "Ngoại bộ"
                cls_lbl = _format_link_cls(r.get("classification", ""), r.get("status_code"))
                anchors = [str(a) for a in (r.get("sample_anchors") or []) if a]
                sources = [str(s) for s in (r.get("sample_source_pages") or []) if s]
                parts = [f"Liên kết {ltype} trong Header/Footer/Sidebar", cls_lbl]
                if f_url and f_url != t_url:
                    parts.append(f"đích hiện tại: {f_url}")
                if occ:
                    parts.append(f"lặp {occ:,} lượt toàn site")
                rows.append({
                    "url": t_url,
                    "detail": " · ".join(parts),
                    "observed": r,
                    "expected": "URL đích trả trực tiếp HTTP 200 (không 4xx/3xx)",
                    "severity": first_sev,
                    "workflow_status": first_wf,
                    "finding_id": first_fid,
                    "status_label": cls_lbl,
                    "zone": "Header / Footer / Sidebar",
                    "final_url": f_url if f_url and f_url != t_url else None,
                    "occurrences": occ or None,
                    "anchors": anchors[:4],
                    "source_pages": sources[:5],
                    "is_external": str(r.get("link_type") or "").lower() == "external",
                })
                urls.append(t_url)
                if idx <= 4:
                    anc_hint = f' (chữ: "{anchors[0]}")' if anchors else ""
                    summary_parts.append(f"[{idx}] {t_url}{anc_hint} — {cls_lbl}, {occ:,} lượt")
            base_detail = getattr(first_iss, "detail", "")
            enriched_detail = f"{base_detail} Cụ thể: " + " | ".join(summary_parts) if summary_parts else base_detail
            return rows, urls, "liên kết", len(raw_links), enriched_detail

    # 2. L09 — Broken external links
    if code == "L09":
        raw_ext = first_obs if isinstance(first_obs, list) and first_obs else (
            links_forensics.get("broken_external_links") or []
        )
        raw_ext = [r for r in raw_ext if isinstance(r, dict) and r.get("target_url")]
        if raw_ext:
            rows = []
            urls = []
            for r in raw_ext[:60]:
                t_url = str(r.get("target_url") or "")
                occ = int(r.get("occurrences_count") or 0)
                zone_lbl = "Header / Footer / Sidebar" if r.get("zone") == "template" else "Nội dung bài viết"
                cls_lbl = _format_link_cls(r.get("classification", ""), r.get("status_code"))
                rows.append({
                    "url": t_url,
                    "detail": f"Link ngoại chết ở {zone_lbl} · {cls_lbl} · Lặp {occ:,} lượt",
                    "observed": r,
                    "expected": "HTTP 200 hoặc gỡ bỏ",
                    "severity": first_sev,
                    "workflow_status": first_wf,
                    "finding_id": first_fid,
                    "status_label": cls_lbl,
                    "zone": zone_lbl,
                    "occurrences": occ or None,
                    "anchors": [str(a) for a in (r.get("sample_anchors") or []) if a][:4],
                    "source_pages": [str(s) for s in (r.get("sample_source_pages") or []) if s][:5],
                    "is_external": True,
                })
                urls.append(t_url)
            return rows, urls, "liên kết ngoại", len(raw_ext), None

    # 3. L06 / L07 / L08 — Sitewide internal UTM / nofollow / http:// pages
    if code in ("L06", "L07", "L08") and isinstance(first_obs, list) and first_obs and all(isinstance(x, str) for x in first_obs):
        meta_key = {
            "L06": "internal_utm_links",
            "L07": "internal_nofollow_links",
            "L08": "internal_http_or_www",
        }[code]
        lbl = {
            "L06": "Link nội bộ chứa UTM",
            "L07": "Link nội bộ gắn nofollow",
            "L08": "Link nội bộ dùng http:// hoặc sai www",
        }[code]
        rows = []
        urls = []
        for u in first_obs[:60]:
            p = by_url.get(u)
            bad_links = list(((p.metadata or {}).get(meta_key) or [])[:8]) if p else []
            sub_items = [
                {
                    "url": str(item.get("url") if isinstance(item, dict) else item),
                    "anchor": str(item.get("anchor") or "") if isinstance(item, dict) else "",
                    "status_label": lbl,
                }
                for item in bad_links
            ]
            rows.append({
                "url": u,
                "detail": f"Trang chứa {len(bad_links) or '≥1'} {lbl.lower()}." if bad_links else lbl,
                "observed": bad_links or u,
                "expected": first_exp,
                "severity": first_sev,
                "workflow_status": first_wf,
                "finding_id": first_fid,
                "status_label": lbl,
                "sub_items": sub_items,
            })
            urls.append(u)
        return rows, urls, "trang", len(first_obs), None

    # 4. P04 (Broken images) & P05 (Heavy images)
    if code in ("P04", "P05"):
        raw_imgs = first_obs if isinstance(first_obs, list) and first_obs else (
            (media_audit.get("broken_images") if code == "P04" else media_audit.get("top_heavy_images")) or []
        )
        raw_imgs = [r for r in raw_imgs if isinstance(r, dict) and r.get("image_url")]
        if raw_imgs:
            rows = []
            urls = []
            for r in raw_imgs[:60]:
                i_url = str(r.get("image_url") or "")
                sc = r.get("status_code")
                skb = r.get("size_kb")
                occ = int(r.get("occurrences_count") or 0)
                origin_lbl = "Hotlink ngoài" if r.get("origin_type") == "EXTERNAL_HOTLINK" else "Thư viện nội bộ"
                st_lbl = f"HTTP {sc or 'ERR'}" if code == "P04" else (f"{skb} KB" if skb is not None else "Ảnh nặng")
                detail_txt = (
                    f"{origin_lbl} · Lỗi {st_lbl} · Xuất hiện {occ} lượt"
                    if code == "P04"
                    else f"{origin_lbl} ({str(r.get('ext') or '').upper()}) · Dung lượng {skb} KB · Xuất hiện {occ} lượt"
                )
                rows.append({
                    "url": i_url,
                    "detail": detail_txt,
                    "observed": r,
                    "expected": "HTTP 200" if code == "P04" else "< 200 KB (WebP)",
                    "severity": first_sev,
                    "workflow_status": first_wf,
                    "finding_id": first_fid,
                    "status_label": st_lbl,
                    "zone": origin_lbl,
                    "occurrences": occ or None,
                    "source_pages": [str(s) for s in (r.get("sample_source_pages") or []) if s][:5],
                    "is_external": True,
                })
                urls.append(i_url)
            return rows, urls, "ảnh", len(raw_imgs), None

    # 5. D01 — GSC 404 Bleed
    if code == "D01":
        top_404 = []
        if isinstance(first_obs, dict) and isinstance(first_obs.get("top_urls"), list):
            top_404 = first_obs["top_urls"]
        elif isinstance((sitemap_recon.get("gsc_404_bleed") or {}).get("top_urls"), list):
            top_404 = sitemap_recon["gsc_404_bleed"]["top_urls"]
        if top_404:
            rows = []
            urls = []
            for r in top_404[:60]:
                u = str(r.get("url") or "")
                if not u:
                    continue
                sc = r.get("status_code") or 404
                imp = int(round(float(r.get("impressions") or 0)))
                clk = int(round(float(r.get("clicks") or 0)))
                rows.append({
                    "url": u,
                    "detail": f"HTTP {sc} nhưng vẫn đang nhận {imp:,} hiển thị & {clk:,} clicks từ Google (cần 301 về URL sống tương đương).",
                    "observed": r,
                    "expected": "HTTP 200 hoặc 301 về URL liên quan",
                    "severity": first_sev,
                    "workflow_status": first_wf,
                    "finding_id": first_fid,
                    "status_label": f"HTTP {sc}",
                })
                urls.append(u)
            total_bleed = int((sitemap_recon.get("gsc_404_bleed") or {}).get("url_count") or len(rows))
            return rows, urls, "URL 404", total_bleed, None

    # 6. I06 — Cross-sitemap duplicate <loc>
    if code == "I06" and isinstance(first_obs, dict):
        samples = [s for s in (first_obs.get("samples") or []) if s]
        if samples:
            rows = []
            urls = []
            for s in samples[:50]:
                if isinstance(s, dict):
                    u = str(s.get("url") or s.get("loc") or "")
                    smaps = s.get("sitemaps") or []
                    det = f"Bị lặp chéo giữa các file sitemap: {', '.join(str(x) for x in smaps)}" if smaps else "Bị trùng lặp chéo giữa các file sitemap con."
                else:
                    u = str(s)
                    det = "Bị trùng lặp chéo giữa các file XML Sitemap con."
                if not u:
                    continue
                rows.append({
                    "url": u,
                    "detail": det,
                    "observed": s,
                    "expected": "Xuất hiện duy nhất 1 lần trong Sitemap",
                    "severity": first_sev,
                    "workflow_status": first_wf,
                    "finding_id": first_fid,
                    "status_label": "Trùng Sitemap",
                })
                urls.append(u)
            dup_total = int(first_obs.get("duplicate_count") or len(rows))
            return rows, urls, "URL trùng", dup_total, None

    # 7. I07 — GSC bad sitemaps
    if code == "I07" and isinstance(first_obs, list) and first_obs and isinstance(first_obs[0], dict):
        rows = []
        urls = []
        for s in first_obs[:30]:
            u = str(s.get("path") or "")
            if not u:
                continue
            errs = int(s.get("errors") or 0)
            warns = int(s.get("warnings") or 0)
            rows.append({
                "url": u,
                "detail": f"GSC báo {errs} lỗi, {warns} cảnh báo (tải lần cuối: {s.get('last_downloaded') or 'không rõ'}).",
                "observed": s,
                "expected": "0 lỗi / Xóa sitemap cũ trong GSC",
                "severity": first_sev,
                "workflow_status": first_wf,
                "finding_id": first_fid,
                "status_label": f"{errs} lỗi" if errs else f"{warns} cảnh báo",
                "is_external": True,
            })
            urls.append(u)
        if rows:
            return rows, urls, "sitemap", len(rows), None

    # 8. P07 (LCP lazy), P09 (DOM bloat), O05 (Logo H1), O12 (Viewport zoom), W06 (Tag bloat), S05 (Homepage Article)
    if code in ("P07", "P09", "O05", "O12", "W06", "S05") and isinstance(first_obs, list) and first_obs and all(isinstance(x, str) for x in first_obs):
        rows = []
        urls = []
        for u in first_obs[:60]:
            p = by_url.get(u)
            if code == "P09" and p:
                dom_n = int((p.metadata or {}).get("dom_nodes_count") or 0)
                det = f"Có {dom_n:,} phần tử DOM (vượt ngưỡng khuyến nghị 1.500 DOM nodes)."
                st_lbl = f"{dom_n:,} DOM"
            elif code == "P07":
                det = "Ảnh đầu tiên trong màn hình đầu (LCP/Hero) đang bị gắn loading='lazy'."
                st_lbl = "Lazy LCP"
            elif code == "O05":
                det = "Logo ở thanh Header đang bọc trong thẻ <h1> rỗng chữ."
                st_lbl = "Logo <h1>"
            elif code == "O12":
                det = "Thẻ <meta name='viewport'> đang đặt user-scalable=0 / maximum-scale=1 (khóa zoom Mobile)."
                st_lbl = "Khóa Zoom"
            elif code == "W06":
                det = "Trang Tag Archive mỏng đang cho phép Google lập chỉ mục (nên đặt noindex)."
                st_lbl = "Tag Indexable"
            else:
                det = "Trang chủ đang gắn nhầm Schema @type: Article / BlogPosting."
                st_lbl = "Sai Schema"
            rows.append({
                "url": u,
                "detail": det,
                "observed": u,
                "expected": first_exp,
                "severity": first_sev,
                "workflow_status": first_wf,
                "finding_id": first_fid,
                "status_label": st_lbl,
            })
            urls.append(u)
        return rows, urls, "trang", len(first_obs), None

    # 9. P10 — Blocking Head JS & Heavy Libs
    if code == "P10":
        js_pages = [
            p for p in pages
            if p.fetch_status == "FETCHED" and int((p.metadata or {}).get("blocking_head_js_count") or 0) >= 4
        ]
        js_pages.sort(key=lambda p: -int((p.metadata or {}).get("blocking_head_js_count") or 0))
        if js_pages:
            rows = []
            urls = []
            for p in js_pages[:30]:
                b_js = list((p.metadata or {}).get("blocking_head_js") or [])
                h_libs = list((p.metadata or {}).get("heavy_libs") or [])
                det = f"Có {len(b_js)} file JS đồng bộ chặn hiển thị trong <head>" + (f" · Thư viện nặng: {', '.join(h_libs)}" if h_libs else "")
                rows.append({
                    "url": p.url,
                    "detail": det,
                    "observed": b_js[:10],
                    "expected": "≤ 3 JS đồng bộ trong <head>",
                    "severity": first_sev,
                    "workflow_status": first_wf,
                    "finding_id": first_fid,
                    "status_label": f"{len(b_js)} JS chặn",
                    "sub_items": [{"url": str(s), "status_label": "Blocking JS"} for s in b_js[:8]],
                })
                urls.append(p.url)
            return rows, urls, "trang", len(js_pages), None

    # 10. P11 — Duplicate Tracking Scripts
    if code == "P11" and isinstance(first_obs, dict) and first_obs:
        dup_pages = [
            p for p in pages
            if p.fetch_status == "FETCHED"
            and any(int(c or 0) >= 2 for c in ((p.metadata or {}).get("tracking_counts") or {}).values())
        ]
        if dup_pages:
            rows = []
            urls = []
            for p in dup_pages[:40]:
                dups = {k: v for k, v in ((p.metadata or {}).get("tracking_counts") or {}).items() if int(v or 0) >= 2}
                det = "Tải trùng mã theo dõi trên cùng trang: " + ", ".join(f"{k} ({v} lần)" for k, v in dups.items())
                rows.append({
                    "url": p.url,
                    "detail": det,
                    "observed": dups,
                    "expected": "Mỗi mã tracking chỉ khởi tạo 1 lần",
                    "severity": first_sev,
                    "workflow_status": first_wf,
                    "finding_id": first_fid,
                    "status_label": "Trùng Tracking",
                })
                urls.append(p.url)
            return rows, urls, "trang", len(dup_pages), None

    # 11. S03 (Entity misclassified) & S04 (Duplicate schema blocks)
    if code == "S03" and isinstance(first_obs, list) and first_obs and isinstance(first_obs[0], dict):
        rows = []
        urls = []
        for r in first_obs[:40]:
            u = str(r.get("url") or "")
            if not u:
                continue
            rows.append({
                "url": u,
                "detail": f"Khai báo sai thực thể Tổ chức thành Cá nhân: @type={r.get('type') or 'Person'} · name=\"{r.get('name') or '#person'}\" · @id=\"{r.get('id') or ''}\"",
                "observed": r,
                "expected": "@type: Organization (tên thương hiệu chuẩn)",
                "severity": first_sev,
                "workflow_status": first_wf,
                "finding_id": first_fid,
                "status_label": "Sai #person",
            })
            urls.append(u)
        if rows:
            return rows, urls, "trang", len(first_obs), None

    if code == "S04" and isinstance(first_obs, list) and first_obs and isinstance(first_obs[0], dict):
        rows = []
        urls = []
        for r in first_obs[:40]:
            u = str(r.get("url") or "")
            if not u:
                continue
            dups = r.get("duplicates") or {}
            dup_str = ", ".join(f"{k} ({v} khối)" for k, v in dups.items())
            rows.append({
                "url": u,
                "detail": f"Xuất trùng nhiều khối JSON-LD cùng loại: {dup_str}",
                "observed": r,
                "expected": "Mỗi loại Schema chỉ có 1 khối duy nhất",
                "severity": first_sev,
                "workflow_status": first_wf,
                "finding_id": first_fid,
                "status_label": "Trùng Schema",
            })
            urls.append(u)
        if rows:
            return rows, urls, "trang", len(first_obs), None

    # 12. G01 — Blocked AI Search Bots
    if code == "G01":
        bots = first_obs if isinstance(first_obs, list) and first_obs else [
            b for b in (geo.get("bot_matrix") or [])
            if b.get("group") in ("search", "user_fetch") and int(b.get("blocked_urls") or 0) > 0
        ]
        if bots and isinstance(bots[0], dict):
            origin = getattr(artifact, "domain", "").rstrip("/")
            rows = []
            for b in bots:
                bname = str(b.get("bot") or "")
                bcnt = int(b.get("blocked_urls") or 0)
                rows.append({
                    "url": f"{origin}/robots.txt" if origin else "/robots.txt",
                    "detail": f"Bot Tìm kiếm AI `{bname}` đang bị robots.txt chặn trên {bcnt:,} URL.",
                    "observed": b,
                    "expected": f"Allow {bname}",
                    "severity": first_sev,
                    "workflow_status": first_wf,
                    "finding_id": first_fid,
                    "status_label": f"Chặn {bname}",
                    "is_external": True,
                })
            return rows, [f"{origin}/robots.txt"] if origin else [], "bot AI", len(rows), None

    # 13. G05 — Generic author dominance
    if code == "G05" and isinstance(first_obs, dict) and first_obs:
        rows = []
        for author_name, cnt in list(first_obs.items())[:20]:
            rows.append({
                "url": f"Tác giả: {author_name}",
                "detail": f"Tài khoản `{author_name}` đang đứng tên {cnt} bài viết (nên đổi sang tên chuyên gia thật kèm tiểu sử E-E-A-T).",
                "observed": {author_name: cnt},
                "expected": "Tên tác giả chuyên gia thật + Author Bio",
                "severity": first_sev,
                "workflow_status": first_wf,
                "finding_id": first_fid,
                "status_label": f"{cnt} bài",
                "is_external": False,
            })
        return rows, [getattr(first_iss, "url", "")], "tài khoản", len(rows), None

    # 14. W01 / W03 / W04 — WP Plugins & Exposed Users
    if code == "W03" and isinstance(first_obs, list) and first_obs:
        rows = [
            {
                "url": str(p_msg),
                "detail": "Plugin rủi ro bảo mật / công cụ tạm đang bật trên môi trường Production — cần tắt và xóa ngay.",
                "observed": p_msg,
                "expected": "Gỡ bỏ khỏi Production",
                "severity": first_sev,
                "workflow_status": first_wf,
                "finding_id": first_fid,
                "status_label": "Plugin rủi ro",
            }
            for p_msg in first_obs
        ]
        return rows, [getattr(first_iss, "url", "")], "plugin", len(rows), None

    if code == "W01" and isinstance(first_obs, dict):
        rows = []
        for grp_lbl, key in (("Xung đột Plugin SEO", "seo_plugins"), ("Xung đột Plugin Redirect", "redirect_plugins"), ("Plugin rủi ro", "risky_plugins")):
            vals = first_obs.get(key) or []
            if (key in ("seo_plugins", "redirect_plugins") and len(vals) >= 2) or (key == "risky_plugins" and vals):
                rows.append({
                    "url": ", ".join(str(v) for v in vals),
                    "detail": f"{grp_lbl}: {', '.join(str(v) for v in vals)}",
                    "observed": vals,
                    "expected": "Chỉ giữ 1 plugin duy nhất cho mỗi chức năng",
                    "severity": first_sev,
                    "workflow_status": first_wf,
                    "finding_id": first_fid,
                    "status_label": grp_lbl,
                })
        if rows:
            return rows, [getattr(first_iss, "url", "")], "nhóm xung đột", len(rows), None

    if code == "W04" and isinstance(first_obs, list) and first_obs and all(isinstance(x, str) for x in first_obs):
        origin = getattr(artifact, "domain", "").rstrip("/")
        rows = [
            {
                "url": f"{origin}/wp-json/wp/v2/users" if origin else "/wp-json/wp/v2/users",
                "detail": f"Lộ công khai username tài khoản WordPress: `{uname}` (nguy cơ tấn công dò mật khẩu).",
                "observed": uname,
                "expected": "Chặn REST API /wp/v2/users với khách chưa đăng nhập",
                "severity": first_sev,
                "workflow_status": first_wf,
                "finding_id": first_fid,
                "status_label": f"User: {uname}",
                "is_external": True,
            }
            for uname in first_obs[:30]
        ]
        return rows, [f"{origin}/wp-json/wp/v2/users"] if origin else [], "tài khoản", len(rows), None

    # Default per-URL evidence rows — ALSO enrich sub_items for L02, L03, C05, D02!
    rows = []
    urls = []
    seen_urls: set[str] = set()
    for iss in code_issues:
        u = getattr(iss, "url", "")
        if u and u not in seen_urls:
            seen_urls.add(u)
            urls.append(u)
        if len(rows) >= 100:
            continue
        obs = getattr(iss, "observed_value", None)
        sub_items: list[dict[str, Any]] = []
        if code == "L02" and isinstance(obs, list):
            for x in obs[:10]:
                if isinstance(x, dict) and x.get("url"):
                    sub_items.append({
                        "url": str(x["url"]),
                        "anchor": str(x.get("anchor") or ""),
                        "status_label": f"HTTP {x.get('status') or '4xx'}",
                    })
        elif code == "L03" and isinstance(obs, list):
            for x in obs[:10]:
                if isinstance(x, dict) and x.get("url"):
                    sub_items.append({
                        "url": str(x["url"]),
                        "final_url": str(x.get("final_url") or ""),
                        "anchor": str(x.get("anchor") or ""),
                        "status_label": f"{x.get('hops') or 1} hop 3xx",
                    })
        elif code == "C05" and isinstance(obs, list):
            for hop in obs[:6]:
                if isinstance(hop, dict) and hop.get("url"):
                    sub_items.append({
                        "url": str(hop["url"]),
                        "final_url": str(hop.get("location") or ""),
                        "status_label": f"HTTP {hop.get('status_code') or '3xx'}",
                    })
        elif code == "D02" and isinstance(obs, dict) and isinstance(obs.get("urls"), list):
            for cu in obs["urls"][:6]:
                if isinstance(cu, dict) and cu.get("url"):
                    sub_items.append({
                        "url": str(cu["url"]),
                        "status_label": f"{int(round(float(cu.get('clicks') or 0)))} clicks · VT {cu.get('position') or '—'}",
                    })
        row: dict[str, Any] = {
            "url": u,
            "detail": getattr(iss, "detail", ""),
            "observed": obs,
            "expected": getattr(iss, "expected_value", None),
            "severity": getattr(iss, "severity", "MEDIUM"),
            "workflow_status": getattr(iss, "workflow_status", "OPEN") or "OPEN",
            "finding_id": getattr(iss, "finding_id", ""),
        }
        if sub_items:
            row["sub_items"] = sub_items
        rows.append(row)

    return rows, urls, "URL", None, None


def build_checklist_v2_report(artifact: Any) -> dict[str, Any]:
    """Build complete 86-item Scorecard, 9-Pillar Summary, Enriched Action Cards & Top 5 Quick Wins from any TechAuditArtifact."""
    issues = getattr(artifact, "issues", []) or []
    checks = getattr(artifact, "checks", []) or []
    pages = getattr(artifact, "pages", []) or []
    geo = getattr(artifact, "geo", {}) or {}
    sitemap_recon = getattr(artifact, "sitemap_reconciliation", {}) or {}
    wp_forensics = getattr(artifact, "wp_forensics", {}) or {}
    cross_audit = getattr(artifact, "cross_audit", {}) or {}

    by_url = {p.url: p for p in pages}

    # Index issues & checks by checklist code
    issues_by_code: dict[str, list[Any]] = defaultdict(list)
    checks_by_code: dict[str, list[Any]] = defaultdict(list)

    for iss in issues:
        rid = getattr(iss, "rule_id", "") or ""
        # Separate 5xx from 4xx under C02 vs C03 cleanly even for legacy artifacts
        if rid == "http.status":
            obs = getattr(iss, "observed_value", None)
            try:
                if int(obs) >= 500 or int(obs) == 0:
                    entry = CHECKLIST_BY_CODE["C02"]
                else:
                    entry = CHECKLIST_BY_CODE["C03"]
            except (TypeError, ValueError):
                entry = CHECKLIST_BY_CODE["C03"]
        else:
            entry = CHECKLIST_BY_RULE.get(rid)
        if entry:
            issues_by_code[entry["code"]].append(iss)

    for chk in checks:
        rid = getattr(chk, "rule_id", "") or ""
        if rid == "http.status":
            obs = getattr(chk, "observed", None)
            try:
                if int(obs) >= 500 or int(obs) == 0:
                    entry = CHECKLIST_BY_CODE["C02"]
                else:
                    entry = CHECKLIST_BY_CODE["C03"]
            except (TypeError, ValueError):
                entry = CHECKLIST_BY_CODE["C03"]
        else:
            entry = CHECKLIST_BY_RULE.get(rid)
        if entry:
            checks_by_code[entry["code"]].append(chk)

    # Also infer AI bot blocking for G01/G02 directly from geo.bot_matrix if not already emitted as issues
    bot_matrix = geo.get("bot_matrix") or []
    if bot_matrix and not issues_by_code["G01"]:
        blocked_search_bots = [
            b for b in bot_matrix
            if b.get("group") in ("search", "user_fetch") and int(b.get("blocked_urls") or 0) > 0
        ]
        if blocked_search_bots:
            # Synthesize virtual evidence for G01 on legacy artifacts
            pass

    items: list[dict[str, Any]] = []
    pillar_buckets: dict[str, dict[str, int]] = {
        p["id"]: {"total": 0, "pass": 0, "fail": 0, "review": 0, "info": 0, "not_checked": 0, "p0": 0, "p1": 0, "p2": 0}
        for p in V2_PILLARS
    }
    priority_counts = {"P0": 0, "P1": 0, "P2": 0, "INFO": 0, "PASS": 0, "NOT_CHECKED": 0}

    for entry in CHECKLIST_V2:
        code = entry["code"]
        code_issues = issues_by_code.get(code, [])
        code_checks = checks_by_code.get(code, [])

        # Determine unified item status: FAIL / NEEDS_REVIEW / INFO / PASS / NOT_CHECKED
        has_fail = any(getattr(i, "check_status", "FAIL") == "FAIL" for i in code_issues)
        has_review = any(getattr(i, "check_status", "") == "NEEDS_REVIEW" for i in code_issues)
        has_pass_check = any(getattr(c, "status", "") == "PASS" for c in code_checks)

        if entry["priority"] == "INFO":
            status = "INFO" if (code_issues or code_checks or code == "G02") else "NOT_CHECKED"
        elif has_fail:
            status = "FAIL"
        elif has_review:
            status = "NEEDS_REVIEW"
        elif has_pass_check:
            status = "PASS"
        elif code in ("C02", "C03") and any(getattr(c, "rule_id", "") == "http.status" and getattr(c, "status", "") == "PASS" for c in checks):
            status = "PASS"
        else:
            status = "NOT_CHECKED"

        # Aggregate affected URLs, metrics & expanded evidence rows
        affected_urls: list[str] = []
        seen_urls: set[str] = set()
        finding_ids: list[str] = []
        wf_counts: dict[str, int] = defaultdict(int)
        clicks = impressions = sessions = conversions = 0.0

        for iss in code_issues:
            u = getattr(iss, "url", "")
            if u and u not in seen_urls:
                seen_urls.add(u)
                affected_urls.append(u)
                p = by_url.get(u)
                if p:
                    sm = p.metadata.get("source_metrics", {})
                    clicks += float(sm.get("gsc", {}).get("clicks", 0))
                    impressions += float(sm.get("gsc", {}).get("impressions", 0))
                    sessions += float(sm.get("ga4", {}).get("sessions", 0))
                    conversions += float(sm.get("ga4", {}).get("conversions", 0))
            fid = getattr(iss, "finding_id", "")
            if fid:
                finding_ids.append(fid)
            wf_counts[getattr(iss, "workflow_status", "OPEN") or "OPEN"] += 1

        evidence_rows, expanded_urls, unit_label, override_count, override_sample_detail = _expand_evidence_rows(
            code, code_issues, artifact, by_url
        )
        if expanded_urls:
            affected_urls = expanded_urls
        display_count = override_count if override_count is not None else (len(affected_urls) if affected_urls else len(code_issues))

        # Special metric boost for D01 (GSC 404 bleed) from sitemap_reconciliation
        if code == "D01":
            bleed = sitemap_recon.get("gsc_404_bleed") or {}
            if bleed.get("total_impressions"):
                impressions = max(impressions, float(bleed.get("total_impressions") or 0))
            if bleed.get("total_clicks"):
                clicks = max(clicks, float(bleed.get("total_clicks") or 0))

        # Determine dominant workflow status for the group
        if not code_issues:
            group_wf = "VERIFIED_RESOLVED" if status == "PASS" else "OPEN"
        elif wf_counts.get("VERIFIED_RESOLVED", 0) == len(code_issues):
            group_wf = "VERIFIED_RESOLVED"
        elif wf_counts.get("IN_PROGRESS", 0) > 0:
            group_wf = "IN_PROGRESS"
        elif wf_counts.get("FIXED_PENDING_VERIFY", 0) > 0:
            group_wf = "FIXED_PENDING_VERIFY"
        elif wf_counts.get("ACCEPTED_RISK", 0) == len(code_issues):
            group_wf = "ACCEPTED_RISK"
        else:
            group_wf = "OPEN"

        what_text = (
            format_what_happened(
                entry,
                count=display_count,
                clicks=clicks,
                impressions=impressions,
                sessions=sessions,
            )
            if code_issues
            else (
                "Đạt chuẩn trong lượt quét này — không phát hiện vi phạm."
                if status == "PASS"
                else "Chưa có đủ dữ liệu đầu vào hoặc hạng mục chưa bật trong chế độ quét này."
                if status == "NOT_CHECKED"
                else entry["what_happened"]
            )
        )

        # If L01 in a previously saved artifact only contains external 3xx redirects (e.g. Google Maps/Share shortlinks)
        # with zero internal issues and zero broken 4xx/5xx links, soften priority from P0 -> P2 & NEEDS_REVIEW.
        effective_priority = entry["priority"]
        if code == "L01" and evidence_rows and status == "FAIL":
            all_ext_redirect_only = all(
                bool(r.get("is_external"))
                and "404" not in str(r.get("status_label") or "")
                and "410" not in str(r.get("status_label") or "")
                and "5xx" not in str(r.get("status_label") or "").lower()
                and "chết" not in str(r.get("status_label") or "").lower()
                and "lỗi" not in str(r.get("status_label") or "").lower()
                for r in evidence_rows
            )
            if all_ext_redirect_only:
                status = "NEEDS_REVIEW"
                effective_priority = "P2"
                what_text = (
                    f"Phát hiện {display_count} liên kết rút gọn bên ngoài nằm trong Header/Footer/Sidebar "
                    "đang chuyển hướng 302 về đích hợp lệ (HTTP 200) — không bị hỏng 404 và không gây lãng phí crawl nội bộ, "
                    "bạn chỉ cần thay sang URL đích cuối nếu muốn gọn hơn."
                )

        pb = pillar_buckets[entry["pillar"]]
        pb["total"] += 1
        if status in ("FAIL", "NEEDS_REVIEW"):
            if status == "FAIL":
                pb["fail"] += 1
            else:
                pb["review"] += 1
            if effective_priority == "P0":
                pb["p0"] += 1
                priority_counts["P0"] += 1
            elif effective_priority == "P1":
                pb["p1"] += 1
                priority_counts["P1"] += 1
            else:
                pb["p2"] += 1
                priority_counts["P2"] += 1
        elif status == "PASS":
            pb["pass"] += 1
            priority_counts["PASS"] += 1
        elif status == "INFO":
            pb["info"] += 1
            priority_counts["INFO"] += 1
        else:
            pb["not_checked"] += 1
            priority_counts["NOT_CHECKED"] += 1

        items.append({
            "code": code,
            "rule_id": entry["rule_id"],
            "title": entry["title"],
            "pillar": entry["pillar"],
            "priority": effective_priority,
            "status": status,
            "owner_role": entry["owner_role"],
            "owner_label": entry["owner_label"],
            "sources": entry["sources"],
            "affected_count": display_count,
            "unit_label": unit_label,
            "affected_urls": affected_urls[:200],
            "finding_ids": finding_ids,
            "workflow_status": group_wf,
            "workflow_counts": dict(wf_counts),
            "what_happened": what_text,
            "sample_detail": override_sample_detail if override_sample_detail is not None else (getattr(code_issues[0], "detail", "") if code_issues else ""),
            "root_cause": entry["root_cause"],
            "impact_seo": entry["impact_seo"],
            "impact_ux": entry["impact_ux"],
            "impact_geo": entry["impact_geo"],
            "fix_steps": entry["fix_steps"],
            "acceptance_criteria": entry["acceptance_criteria"],
            "reverify_mode": entry["reverify_mode"],
            "observed_clicks": round(clicks, 1),
            "observed_impressions": round(impressions, 1),
            "observed_sessions": round(sessions, 1),
            "observed_conversions": round(conversions, 1),
            "evidence_rows": evidence_rows,
        })

    # Sort items: active issues (FAIL/NEEDS_REVIEW) by Priority P0->P1->P2 then impact, then INFO, PASS, NOT_CHECKED
    status_order = {"FAIL": 0, "NEEDS_REVIEW": 1, "INFO": 2, "PASS": 3, "NOT_CHECKED": 4}
    items.sort(
        key=lambda x: (
            status_order.get(x["status"], 9),
            PRIORITY_RANK.get(x["priority"], 9),
            -(x["observed_clicks"] + x["observed_sessions"]),
            -x["affected_count"],
            x["code"],
        )
    )

    # 9-Pillar summary cards
    pillars_v2 = []
    for p in V2_PILLARS:
        b = pillar_buckets[p["id"]]
        evaluated = b["pass"] + b["fail"] + b["review"]
        score = round(100 * b["pass"] / evaluated) if evaluated > 0 else None
        if b["p0"] > 0:
            p_status = "BLOCKED"
        elif b["fail"] > 0:
            p_status = "FAIL"
        elif b["review"] > 0:
            p_status = "NEEDS_REVIEW"
        elif b["pass"] > 0:
            p_status = "GOOD"
        else:
            p_status = "NOT_CHECKED"
        pillars_v2.append({
            **p,
            "score": score,
            "status": p_status,
            **b,
        })

    # Top 5 Quick Actions (highest leverage P0/P1 items active right now)
    active_issues = [x for x in items if x["status"] in ("FAIL", "NEEDS_REVIEW") and x["workflow_status"] != "VERIFIED_RESOLVED"]
    top_actions = active_issues[:5]

    # 4-Way Reconciliation Funnel (WP Publish <-> Sitemap <-> Crawl 200 Indexable <-> GSC Active)
    wp_pub = int(wp_forensics.get("wp_published_count") or sum(1 for p in pages if "wordpress_connected" in p.sources))
    sm_total = int(sitemap_recon.get("in_sitemap_total") or sum(1 for p in pages if "sitemap" in p.sources))
    crawl_indexable = int((getattr(artifact, "architecture_summary", {}) or {}).get("indexability_breakdown", {}).get("indexable", 0))
    gsc_active = sum(
        1 for p in pages
        if "gsc_connected" in p.sources or float((p.metadata or {}).get("source_metrics", {}).get("gsc", {}).get("impressions", 0)) > 0
    )
    ga4_active = sum(
        1 for p in pages
        if "ga4_connected" in p.sources or float((p.metadata or {}).get("source_metrics", {}).get("ga4", {}).get("sessions", 0)) > 0
    )
    reconciliation_funnel = cross_audit.get("reconciliation_funnel") or {
        "wp_published": wp_pub,
        "in_sitemap": sm_total,
        "crawl_indexable": crawl_indexable,
        "gsc_active": gsc_active,
        "ga4_active": ga4_active,
        "wp_missing_sitemap": int(wp_forensics.get("published_missing_from_sitemap_count") or 0),
        "sitemap_non_200_or_redirect": int(sitemap_recon.get("in_sitemap_non_200") or 0) + int(sitemap_recon.get("in_sitemap_redirect") or 0),
        "gsc_404_bleed": int((sitemap_recon.get("gsc_404_bleed") or {}).get("url_count") or 0),
    }

    return {
        "version": "2.0",
        "total_checks": len(CHECKLIST_V2),
        "summary_counts": priority_counts,
        "pillars": pillars_v2,
        "top_actions": top_actions,
        "reconciliation_funnel": reconciliation_funnel,
        "items": items,
    }
