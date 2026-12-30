"""Site profiles, scan mode presets, query parameter hygiene, and Vietnamese SEO/GEO rule catalog."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlsplit

TRACKING_PARAM_PREFIXES = ("utm_", "mtm_", "pk_", "hsa_", "_hs", "mc_")
TRACKING_PARAM_KEYS = frozenset({
    "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "ttclid", "yclid",
    "zarsrc", "gidzl", "igshid", "si", "ref", "ref_src", "ref_url",
    "_ga", "_gl", "gad_source", "srsltid", "trk", "campaignid", "adgroupid",
    "twclid", "li_fat_id", "epik", "sclid", "rdt_cid",
})
CMS_NOISE_PARAM_KEYS = frozenset({
    "ver", "elementor-preview", "elementor_library", "render_mode", "render_mode_nonce",
    "nowprocket", "nocache", "preview", "preview_id", "preview_nonce",
    "customize_changeset_uuid", "customize_theme", "customize_messenger_channel",
    "fl_builder", "et_fb", "brizy-edit", "vc_editable", "replytocom", "share",
    "doing_wp_cron", "unapproved", "moderation-hash", "amp_lite",
})
FUNCTIONAL_PARAM_KEYS = frozenset({
    "s", "q", "search", "keyword", "orderby", "order", "sort", "paged", "page",
    "filter", "category", "tag", "min_price", "max_price",
})

PILLAR_META: list[dict[str, str]] = [
    {
        "id": "crawl_index",
        "name": "Thu thập & Lập chỉ mục",
        "short_name": "Crawl & Index",
        "description": "Robots.txt, HTTP status, chuyển hướng, Canonical, Noindex, Sitemap và Google Inspection.",
    },
    {
        "id": "architecture",
        "name": "Kiến trúc & Liên kết nội bộ",
        "short_name": "Liên kết & Độ sâu",
        "description": "Liên kết nội bộ gãy/chuyển hướng, độ sâu click, trang mồ côi và phân bổ liên kết.",
    },
    {
        "id": "onpage",
        "name": "Kỹ thuật On-Page & Nội dung",
        "short_name": "On-Page & Trùng lặp",
        "description": "Title, Meta Description, H1, nội dung mỏng, trùng lặp chỉ mục và phình trang lưu trữ.",
    },
    {
        "id": "schema_entity",
        "name": "Dữ liệu cấu trúc & Thực thể",
        "short_name": "Schema & Entity",
        "description": "JSON-LD syntax, đồ thị @id, thuộc tính bắt buộc và nhất quán thông tin tổ chức.",
    },
    {
        "id": "performance",
        "name": "Hiệu năng & Render JS",
        "short_name": "Hiệu năng & DOM",
        "description": "TTFB 100% URL, trọng lượng HTML, khác biệt HTML gốc vs DOM render, CrUX Field & Lighthouse.",
    },
    {
        "id": "geo_ai",
        "name": "GEO & Sẵn sàng cho AI",
        "short_name": "GEO & AI Bot",
        "description": "Chính sách AI crawler, trích xuất SSR, kiểm soát snippet, tín hiệu E-E-A-T và AI visibility.",
    },
]

SITE_PROFILES: dict[str, dict] = {
    "custom": {
        "id": "custom",
        "label": "Tùy chỉnh (Mặc định)",
        "description": "Áp dụng bộ lọc tham số tracking cơ bản, tự cấu hình quy tắc index riêng.",
        "indexation_rules": [],
        "recommended_options": {"filter_noise_params": True, "with_render": True, "max_render_urls": 5},
    },
    "wordpress_elementor": {
        "id": "wordpress_elementor",
        "label": "WordPress / Elementor",
        "description": "Tự loại bỏ URL tìm kiếm, preview Elementor, feed, wp-json và trang lưu trữ phụ.",
        "indexation_rules": [
            {"pattern": "/wp-admin/*", "expected": "exclude"},
            {"pattern": "/wp-login.php*", "expected": "exclude"},
            {"pattern": "/wp-json/*", "expected": "exclude"},
            {"pattern": "*/feed*", "expected": "exclude"},
            {"pattern": "/*?s=*", "expected": "exclude"},
            {"pattern": "*preview=true*", "expected": "exclude"},
            {"pattern": "*elementor-preview*", "expected": "exclude"},
            {"pattern": "/tag/*", "expected": "exclude"},
            {"pattern": "/author/*", "expected": "exclude"},
        ],
        "recommended_options": {"filter_noise_params": True, "with_render": True, "max_render_urls": 5},
    },
    "wordpress_woocommerce": {
        "id": "wordpress_woocommerce",
        "label": "WordPress / WooCommerce",
        "description": "Loại bỏ giỏ hàng, thanh toán, tài khoản, add-to-cart và bộ lọc tham số rác.",
        "indexation_rules": [
            {"pattern": "/wp-admin/*", "expected": "exclude"},
            {"pattern": "/cart*", "expected": "exclude"},
            {"pattern": "/gio-hang*", "expected": "exclude"},
            {"pattern": "/checkout*", "expected": "exclude"},
            {"pattern": "/thanh-toan*", "expected": "exclude"},
            {"pattern": "/my-account*", "expected": "exclude"},
            {"pattern": "/tai-khoan*", "expected": "exclude"},
            {"pattern": "*add-to-cart=*", "expected": "exclude"},
            {"pattern": "/*?s=*", "expected": "exclude"},
            {"pattern": "*preview=true*", "expected": "exclude"},
        ],
        "recommended_options": {"filter_noise_params": True, "with_render": True, "max_render_urls": 5},
    },
    "local_ymyl": {
        "id": "local_ymyl",
        "label": "Phòng khám / Dịch vụ YMYL",
        "description": "Tối ưu cho y tế, tài chính, pháp lý: lọc rác CMS/tìm kiếm, tập trung E-E-A-T, thực thể và GEO.",
        "indexation_rules": [
            {"pattern": "/wp-admin/*", "expected": "exclude"},
            {"pattern": "/wp-json/*", "expected": "exclude"},
            {"pattern": "*/feed*", "expected": "exclude"},
            {"pattern": "/*?s=*", "expected": "exclude"},
            {"pattern": "*preview=true*", "expected": "exclude"},
            {"pattern": "*elementor-preview*", "expected": "exclude"},
            {"pattern": "/tim-kiem*", "expected": "exclude"},
        ],
        "recommended_options": {"filter_noise_params": True, "with_geo": True, "with_render": True, "max_render_urls": 8},
    },
    "blog_news": {
        "id": "blog_news",
        "label": "Tin tức / Blog nội dung",
        "description": "Tập trung tốc độ crawl, cấu trúc bài viết, pagination và chống trùng lặp lưu trữ ngày.",
        "indexation_rules": [
            {"pattern": "/*?s=*", "expected": "exclude"},
            {"pattern": "/search*", "expected": "exclude"},
            {"pattern": "*/feed*", "expected": "exclude"},
            {"pattern": "*preview=true*", "expected": "exclude"},
        ],
        "recommended_options": {"filter_noise_params": True, "with_render": True, "max_render_urls": 5},
    },
    "spa_js": {
        "id": "spa_js",
        "label": "SPA / JavaScript App",
        "description": "Tăng mẫu render Chromium mobile để đối chiếu HTML gốc và DOM sau thực thi JavaScript.",
        "indexation_rules": [
            {"pattern": "/search*", "expected": "exclude"},
            {"pattern": "/login*", "expected": "exclude"},
        ],
        "recommended_options": {"filter_noise_params": True, "with_render": True, "max_render_urls": 15},
    },
}

SCAN_MODES: dict[str, dict] = {
    "quick": {
        "id": "quick",
        "label": "Kiểm tra nhanh (Quick)",
        "duration_hint": "~1–2 phút",
        "description": "Quét tối đa 60 URL trọng tâm, nền tảng site, bảo mật cơ bản và GEO.",
        "options_patch": {
            "scan_mode": "quick",
            "max_urls": 60,
            "with_render": True,
            "max_render_urls": 3,
            "with_inspection": False,
            "with_cwv": False,
            "with_geo": True,
            "check_site_foundation": True,
            "with_media_audit": True,
            "max_media_sample": 30,
            "with_asset_waterfall": True,
            "max_waterfall_templates": 3,
            "with_external_links_audit": True,
            "max_external_links_check": 40,
            "with_wp_forensics": True,
            "with_security_hygiene": True,
        },
    },
    "standard": {
        "id": "standard",
        "label": "Audit Technical SEO & GEO Toàn diện (Standard)",
        "duration_hint": "~5–10 phút",
        "description": "Chuẩn audit thực chiến: toàn bộ URL sạch + Ảnh/WebP + Asset Waterfall + External/Template Links + GSC 404 + WP Forensics + GEO.",
        "options_patch": {
            "scan_mode": "standard",
            "max_urls": 5000,
            "with_render": True,
            "max_render_urls": 5,
            "with_inspection": True,
            "max_inspection_urls": 10,
            "with_cwv": False,
            "with_geo": True,
            "check_site_foundation": True,
            "with_media_audit": True,
            "max_media_sample": 100,
            "with_asset_waterfall": True,
            "max_waterfall_templates": 5,
            "with_external_links_audit": True,
            "max_external_links_check": 200,
            "with_wp_forensics": True,
            "with_security_hygiene": True,
        },
    },
    "deep": {
        "id": "deep",
        "label": "Audit Chuyên sâu + CWV (Deep)",
        "duration_hint": "~10–20 phút",
        "description": "Full Forensics mở rộng mẫu ảnh (250), External Links (400), Render DOM (15), Google Inspection (25) và PageSpeed/CrUX.",
        "options_patch": {
            "scan_mode": "deep",
            "max_urls": 5000,
            "with_render": True,
            "max_render_urls": 15,
            "with_inspection": True,
            "max_inspection_urls": 25,
            "with_cwv": True,
            "max_cwv_urls": 8,
            "with_geo": True,
            "check_site_foundation": True,
            "with_media_audit": True,
            "max_media_sample": 250,
            "with_asset_waterfall": True,
            "max_waterfall_templates": 6,
            "with_external_links_audit": True,
            "max_external_links_check": 400,
            "with_wp_forensics": True,
            "with_security_hygiene": True,
        },
    },
}

RULE_CATALOG: dict[str, dict[str, str]] = {
    "robots.googlebot": {
        "title": "Robots.txt đang chặn Googlebot",
        "pillar": "crawl_index",
        "owner": "Technical SEO / Dev",
        "impact": "Googlebot không thể thu thập nội dung trang; trang có nguy cơ không xuất hiện hoặc hiển thị sai trên kết quả tìm kiếm.",
        "fix_steps": "Mở file robots.txt, kiểm tra dòng Disallow khớp URL này và gỡ chặn nếu URL cần SEO.",
    },
    "http.status": {
        "title": "Trang trả về mã lỗi HTTP (4xx / 5xx)",
        "pillar": "crawl_index",
        "owner": "Dev / Quản trị web",
        "impact": "Người dùng và công cụ tìm kiếm gặp lỗi khi truy cập; gây đứt gãy thu thập và giảm độ tin cậy toàn site.",
        "fix_steps": "Xác minh trạng thái máy chủ/CMS: khôi phục trang nếu còn giá trị, chuyển hướng 301 nếu đã đổi URL, hoặc gỡ các liên kết trỏ tới nếu đã xóa chủ ý.",
    },
    "redirect.chain": {
        "title": "Chuỗi chuyển hướng nhiều bước hoặc vòng lặp",
        "pillar": "crawl_index",
        "owner": "Dev / Technical SEO",
        "impact": "Gây chậm tải trang, lãng phí ngân sách thu thập và có thể làm Googlebot dừng theo dõi chuỗi redirect.",
        "fix_steps": "Rút gọn quy tắc chuyển hướng về đúng 1 bước 301 tới URL đích cuối cùng và cập nhật lại liên kết nội bộ.",
    },
    "sitemap.redirect": {
        "title": "Sitemap chứa URL đang chuyển hướng",
        "pillar": "crawl_index",
        "owner": "Technical SEO",
        "impact": "Gửi tín hiệu mâu thuẫn cho công cụ tìm kiếm về URL chuẩn cần lập chỉ mục.",
        "fix_steps": "Cấu hình plugin SEO/Sitemap chỉ xuất URL đích trả về HTTP 200 trực tiếp.",
    },
    "access.challenge": {
        "title": "Trang bị màn hình xác minh chống bot (WAF/CDN)",
        "pillar": "crawl_index",
        "owner": "Dev / Hạ tầng CDN",
        "impact": "Crawler có thể không đọc được nội dung thực; không thể đánh giá chính xác SEO On-Page.",
        "fix_steps": "Kiểm tra cấu hình Cloudflare/WAF và đối chiếu server log để đảm bảo Googlebot và AI Search bot không bị challenge.",
    },
    "index.noindex": {
        "title": "Trang cần SEO đang gắn thẻ Noindex",
        "pillar": "crawl_index",
        "owner": "Technical SEO / CMS",
        "impact": "Công cụ tìm kiếm sẽ loại trang khỏi kết quả tìm kiếm dù nội dung tốt hay có backlink.",
        "fix_steps": "Gỡ meta robots noindex hoặc header X-Robots-Tag noindex trong cài đặt SEO của trang; nếu trang cố ý không index, thêm vào quy tắc Exclude.",
    },
    "canonical.multiple": {
        "title": "Trang khai báo nhiều thẻ Canonical mâu thuẫn",
        "pillar": "crawl_index",
        "owner": "Dev / Technical SEO",
        "impact": "Google có thể bỏ qua toàn bộ khai báo canonical và tự chọn sai URL chuẩn.",
        "fix_steps": "Kiểm tra theme/plugin SEO và HTTP Link header để giữ đúng 1 thẻ canonical duy nhất trên mỗi trang.",
    },
    "canonical.valid": {
        "title": "Thẻ Canonical chứa URL không hợp lệ",
        "pillar": "crawl_index",
        "owner": "Dev",
        "impact": "Trình thu thập bỏ qua chỉ thị canonical hỏng cú pháp.",
        "fix_steps": "Xuất URL đầy đủ dạng https://... hợp lệ trong thẻ link rel=canonical.",
    },
    "canonical.target": {
        "title": "Đích Canonical bị lỗi HTTP, Noindex hoặc Redirect",
        "pillar": "crawl_index",
        "owner": "Technical SEO / Dev",
        "impact": "Tín hiệu hợp nhất trang bị đứt gãy; Google không thể tin cậy URL đích được khai báo.",
        "fix_steps": "Trỏ canonical về URL chuẩn trả về HTTP 200 trực tiếp và cho phép lập chỉ mục.",
    },
    "canonical.sitemap": {
        "title": "URL trong Sitemap trỏ Canonical sang URL khác",
        "pillar": "crawl_index",
        "owner": "Technical SEO",
        "impact": "Sitemap yêu cầu index URL A nhưng thẻ canonical lại bảo Google index URL B — gây lãng phí crawl budget.",
        "fix_steps": "Loại URL không phải bản chuẩn khỏi XML Sitemap; chỉ giữ các URL self-canonical trả về 200.",
    },
    "inspection.google_index": {
        "title": "Google URL Inspection chưa xác nhận đã lập chỉ mục",
        "pillar": "crawl_index",
        "owner": "Technical SEO",
        "impact": "URL quan trọng chưa xuất hiện trong chỉ mục Google hoặc Google chọn canonical khác với khai báo.",
        "fix_steps": "Kiểm tra trường Coverage State và Google Canonical trong bằng chứng; xử lý chất lượng nội dung, internal link hoặc yêu cầu lập chỉ mục lại trong GSC.",
    },
    "international.hreflang": {
        "title": "Cấu hình Hreflang lỗi đích hoặc thiếu liên kết đối ứng",
        "pillar": "crawl_index",
        "owner": "Technical SEO / Dev",
        "impact": "Hiển thị sai phiên bản ngôn ngữ/khu vực trên trang kết quả tìm kiếm.",
        "fix_steps": "Đảm bảo tất cả URL trong hreflang trả về 200, indexable và có thẻ hreflang trỏ qua lại lẫn nhau.",
    },
    "links.broken_internal": {
        "title": "Trang có liên kết nội bộ trỏ tới URL lỗi (4xx / 5xx)",
        "pillar": "architecture",
        "owner": "Content / Technical SEO",
        "impact": "Gây trải nghiệm hỏng cho người dùng, làm đứt mạch truyền sức mạnh liên kết và tốn lượt crawl.",
        "fix_steps": "Mở danh sách liên kết lỗi trong bằng chứng URL, sửa link về trang đích sống (200) hoặc gỡ liên kết hỏng.",
    },
    "links.redirect_internal": {
        "title": "Liên kết nội bộ trỏ qua URL chuyển hướng (3xx)",
        "pillar": "architecture",
        "owner": "Content / Dev",
        "impact": "Tăng độ trễ chuyển trang và lãng phí crawl budget (thường do thiếu hoặc thừa dấu / cuối URL).",
        "fix_steps": "Cập nhật trực tiếp href trong bài viết/menu về đúng URL đích cuối cùng.",
    },
    "links.orphan": {
        "title": "Trang nghi vấn mồ côi (chưa thấy liên kết nội bộ trỏ tới)",
        "pillar": "architecture",
        "owner": "Content / Technical SEO",
        "impact": "Bot khó khám phá và trang nhận rất ít sức mạnh điều hướng nội bộ từ trang chủ/pillar.",
        "fix_steps": "Bổ sung liên kết ngữ cảnh từ trang danh mục, bài trụ cột hoặc bài viết cùng chủ đề.",
    },
    "links.click_depth": {
        "title": "Trang nằm quá sâu (từ 4 click trở lên từ Trang chủ)",
        "pillar": "architecture",
        "owner": "Technical SEO / Content",
        "impact": "Các trang bị chôn quá sâu thường được crawl ít hơn và khó cạnh tranh thứ hạng.",
        "fix_steps": "Tối ưu phân trang, bổ sung khối liên kết từ hub/chuyên mục hoặc bài pillar để đưa trang về trong vòng 3 click.",
    },
    "onpage.title": {
        "title": "Trang thiếu thẻ tiêu đề (Title)",
        "pillar": "onpage",
        "owner": "Dev / Technical SEO",
        "impact": "Google buộc phải tự tạo tiêu đề hiển thị, làm giảm mạnh CTR và tín hiệu chủ đề trang.",
        "fix_steps": "Kiểm tra template HTML và thiết lập tiêu đề SEO riêng biệt, rõ ràng cho trang.",
    },
    "onpage.title_length": {
        "title": "Độ dài thẻ Title chưa tối ưu (<15 hoặc >70 ký tự)",
        "pillar": "onpage",
        "owner": "Content / SEO",
        "impact": "Tiêu đề quá ngắn thiếu ngữ cảnh, quá dài dễ bị cắt trên SERP làm giảm tỷ lệ nhấp.",
        "fix_steps": "Tinh gọn thẻ Title trong khoảng 30–60 ký tự, đặt từ khóa chính gần đầu câu.",
    },
    "onpage.duplicate_title": {
        "title": "Trùng thẻ Title giữa nhiều trang Indexable",
        "pillar": "onpage",
        "owner": "Content / SEO",
        "impact": "Làm mờ sự khác biệt giữa các trang trên kết quả tìm kiếm và tăng nguy cơ cạnh tranh từ khóa nội bộ.",
        "fix_steps": "Viết lại Title riêng cho từng trang theo đúng ý định tìm kiếm hoặc hợp nhất nếu hai trang cùng mục đích.",
    },
    "onpage.meta_description": {
        "title": "Trang Indexable thiếu Meta Description",
        "pillar": "onpage",
        "owner": "Content / SEO",
        "impact": "Mất kiểm soát đoạn mô tả hiển thị trên Google và dễ bị cắt ghép nội dung không hấp dẫn.",
        "fix_steps": "Bổ sung Meta Description 120–155 ký tự tóm tắt rõ lợi ích và từ khóa chính của trang.",
    },
    "onpage.h1": {
        "title": "Chưa tìm thấy thẻ H1 trong HTML thu thập",
        "pillar": "onpage",
        "owner": "Dev / Content",
        "impact": "Thiếu tiêu đề chính giúp người đọc và công cụ tìm kiếm/AI nắm chủ đề cốt lõi của trang.",
        "fix_steps": "Đảm bảo mỗi trang có đúng 1 thẻ H1 mô tả chính xác nội dung chính (không dùng thẻ p/div thay thế).",
    },
    "onpage.multiple_h1": {
        "title": "Trang có nhiều hơn 1 thẻ H1",
        "pillar": "onpage",
        "owner": "Dev / Content",
        "impact": "Làm loãng phân cấp tiêu đề (thường do logo hoặc banner dùng nhầm thẻ H1).",
        "fix_steps": "Giữ duy nhất 1 thẻ H1 cho tiêu đề chính của trang; đổi các thẻ H1 phụ thành H2 hoặc thẻ span/div.",
    },
    "onpage.thin_content": {
        "title": "Nội dung chính quá mỏng (<150 từ)",
        "pillar": "onpage",
        "owner": "Content",
        "impact": "Trang ít thông tin giá trị khó xếp hạng, khó được AI trích dẫn và có thể kéo giảm chất lượng cụm nội dung.",
        "fix_steps": "Mở rộng nội dung chuyên sâu theo nhu cầu người tìm kiếm, hoặc gắn noindex nếu là trang tiện ích mỏng.",
    },
    "onpage.archive_bloat": {
        "title": "Trang lưu trữ ngày/phân trang gây phình chỉ mục (Archive Bloat)",
        "pillar": "onpage",
        "owner": "Technical SEO / WordPress",
        "impact": "Các trang /YYYY/MM/DD/ trùng nội dung trang chủ/chuyên mục làm lãng phí crawl budget và tạo hàng chục bản sao.",
        "fix_steps": "Tắt hoặc gắn noindex cho Date Archive trong plugin SEO (Rank Math / Yoast) và chuyển hướng về trang Tin tức chính.",
    },
    "onpage.images_alt": {
        "title": "Trang có hình ảnh thiếu thuộc tính Alt",
        "pillar": "onpage",
        "owner": "Content",
        "impact": "Giảm khả năng tiếp cận (Accessibility), mất cơ hội SEO hình ảnh và thiếu ngữ cảnh cho AI đa phương thức.",
        "fix_steps": "Bổ sung thuộc tính alt mô tả ngắn gọn, tự nhiên cho các ảnh nội dung chính.",
    },
    "duplicates.exact": {
        "title": "Trùng lặp nội dung chính tuyệt đối giữa các trang Indexable",
        "pillar": "onpage",
        "owner": "Technical SEO / Content",
        "impact": "Gây phân tán tín hiệu xếp hạng và lãng phí crawl budget giữa các bản sao.",
        "fix_steps": "Đối chiếu ý định của các URL trùng: gộp trang (301), gắn canonical về bản chuẩn hoặc noindex trang lưu trữ.",
    },
    "duplicates.near": {
        "title": "Nội dung chính tương tự cao giữa các trang Indexable",
        "pillar": "onpage",
        "owner": "Content / SEO",
        "impact": "Có nguy cơ cạnh tranh từ khóa nội bộ (cannibalization) nếu hai trang cùng nhắm 1 nhu cầu tìm kiếm.",
        "fix_steps": "Rà soát truy vấn GSC và ý định người dùng; tách biệt góc độ nội dung hoặc cân nhắc hợp nhất.",
    },
    "schema.syntax": {
        "title": "Dữ liệu cấu trúc JSON-LD bị lỗi cú pháp",
        "pillar": "schema_entity",
        "owner": "Dev",
        "impact": "Công cụ tìm kiếm không thể đọc khối Schema bị lỗi cú pháp JSON.",
        "fix_steps": "Sửa lỗi JSON trong template/plugin Schema và kiểm tra lại bằng Rich Results Test.",
    },
    "schema.graph": {
        "title": "Đồ thị Schema JSON-LD có @id xung đột hoặc chưa liên kết",
        "pillar": "schema_entity",
        "owner": "Technical SEO / Dev",
        "impact": "Các thực thể (Organization, Author, Article) không nối thành đồ thị nhất quán cho Knowledge Graph và AI.",
        "fix_steps": "Đồng bộ @context, thống nhất @id cho thực thể dùng chung và khai báo đầy đủ node được tham chiếu.",
    },
    "schema.missing": {
        "title": "Trang Indexable quan trọng chưa có Schema JSON-LD",
        "pillar": "schema_entity",
        "owner": "Technical SEO / Dev",
        "impact": "Bỏ lỡ cơ hội giải thích rõ loại trang, tác giả, tổ chức và ngữ cảnh cho Google và công cụ AI.",
        "fix_steps": "Bổ sung JSON-LD phù hợp loại trang (Article, Service, LocalBusiness/MedicalClinic, BreadcrumbList).",
    },
    "schema.properties": {
        "title": "Schema JSON-LD thiếu thuộc tính cốt lõi",
        "pillar": "schema_entity",
        "owner": "Technical SEO / Dev",
        "impact": "Giảm chất lượng tín hiệu thực thể và khả năng hiển thị kết quả giàu thông tin (Rich Results).",
        "fix_steps": "Bổ sung các trường còn thiếu (như author, datePublished, headline cho Article; telephone, address, sameAs cho Organization).",
    },
    "render.directives": {
        "title": "Canonical hoặc Robots thay đổi sau khi chạy JavaScript",
        "pillar": "performance",
        "owner": "Dev",
        "impact": "Gây mâu thuẫn nghiêm trọng giữa bước crawl HTML thô và bước render DOM; AI crawler không chạy JS sẽ đọc sai tín hiệu.",
        "fix_steps": "Đồng bộ thẻ canonical và meta robots ngay trong HTML trả về từ server (SSR).",
    },
    "render.content": {
        "title": "Nội dung chính phụ thuộc JavaScript (Client-side Render)",
        "pillar": "performance",
        "owner": "Dev",
        "impact": "Trì hoãn lập chỉ mục trên Google và khiến nhiều AI crawler không chạy JS đọc thiếu nội dung chính.",
        "fix_steps": "Chuyển nội dung chính sang Server-Side Rendering (SSR) hoặc Static Generation.",
    },
    "performance.slow_ttfb": {
        "title": "Thời gian phản hồi máy chủ (TTFB) chậm (>1.800 ms)",
        "pillar": "performance",
        "owner": "Dev / Hosting",
        "impact": "Ảnh hưởng trực tiếp tới LCP, trải nghiệm người dùng và làm chậm tốc độ thu thập của bot.",
        "fix_steps": "Kiểm tra page cache (WP Rocket/Redis/CDN), tối ưu truy vấn database và tài nguyên server.",
    },
    "performance.field_cwv": {
        "title": "Chỉ số Core Web Vitals thực tế (CrUX Field) chưa đạt ngưỡng Tốt",
        "pillar": "performance",
        "owner": "Dev",
        "impact": "Trải nghiệm trang kém trên thiết bị người dùng thật (LCP > 2.5s, INP > 200ms hoặc CLS > 0.1).",
        "fix_steps": "Đối chiếu chỉ số Field với Lighthouse Diagnostics để tối ưu ảnh hero, script chặn render và kích thước ảnh cố định.",
    },
    "geo.snippet_restricted": {
        "title": "Trang đang gắn chỉ thị hạn chế trích đoạn / AI (nosnippet / noai)",
        "pillar": "geo_ai",
        "owner": "Technical SEO",
        "impact": "Ngăn Google hiển thị đoạn trích mô tả và hạn chế công cụ tìm kiếm AI trích dẫn nội dung trang.",
        "fix_steps": "Kiểm tra lại mục đích bảo vệ nội dung; gỡ nosnippet/max-snippet:0 nếu muốn tăng xuất hiện trên AI Overview và AI Search.",
    },
    # --- Phase 5 Agency Forensics Rules ---
    "media.broken_images": {
        "title": "Ảnh lỗi HTTP 404/403 hoặc hotlink CDN ngoài đã chết",
        "pillar": "performance",
        "owner": "Content / Dev",
        "impact": "Vỡ hình ảnh trực tiếp trong bài viết/trang đích (thường gặp do hotlink Facebook CDN hết hạn 403 hoặc tên file tiếng Việt có dấu).",
        "fix_steps": "Tải lại ảnh về máy chủ nội bộ với tên file không dấu, thay thế toàn bộ link ảnh 404/403 trong bài viết.",
    },
    "media.heavy_images": {
        "title": "Ảnh nội dung quá nặng (≥ 200 KB / ≥ 1 MB)",
        "pillar": "performance",
        "owner": "IT / Content",
        "impact": "Nguyên nhân số 1 kéo chậm LCP và ngốn băng thông di động (thường do upload PNG gốc 1–3 MB chưa nén).",
        "fix_steps": "Chạy nén hàng loạt thư viện ảnh, chuyển PNG minh họa sang WebP/AVIF (< 150 KB, chiều rộng tối đa 1200px).",
    },
    "media.webp_missing": {
        "title": "Máy chủ chưa phân phối định dạng ảnh WebP / AVIF thực tế",
        "pillar": "performance",
        "owner": "IT / Dev",
        "impact": "Dù cài plugin tối ưu ảnh nhưng khi trình duyệt gửi Accept: image/webp máy chủ vẫn trả JPG/PNG gốc nặng gấp 3–10 lần.",
        "fix_steps": "Bật chuyển đổi & phân phối WebP thực sự (Imagify/ShortPixel/Converter for Media hoặc Cloudflare Polish) và kiểm tra lại Content-Type.",
    },
    "media.lcp_lazy_loaded": {
        "title": "Ảnh đầu trang (LCP) bị gắn lazy-load",
        "pillar": "performance",
        "owner": "Dev Theme / Cache",
        "impact": "Trì hoãn trình duyệt tải ảnh quan trọng nhất trên màn hình đầu tiên, trực tiếp làm tụt điểm LCP Mobile.",
        "fix_steps": "Loại trừ ảnh Hero/Featured đầu tiên khỏi lazy-load trong plugin cache và bổ sung thuộc tính fetchpriority=\"high\".",
    },
    "performance.heavy_page_weight": {
        "title": "Trọng lượng tải trang (Asset Waterfall) vượt chuẩn (> 3 MB)",
        "pillar": "performance",
        "owner": "Dev / IT",
        "impact": "Trang chủ hoặc trang đích nặng hàng chục MB khiến người dùng di động 4G chờ lâu và rớt Core Web Vitals.",
        "fix_steps": "Đối chiếu bảng Asset Waterfall để nén ảnh nặng nhất, bỏ thư viện JS/CSS tải thừa toàn site và bật Delay JS.",
    },
    "performance.no_edge_cache": {
        "title": "100% trang HTML trả CF-Cache-Status: DYNAMIC kèm TTFB chậm",
        "pillar": "performance",
        "owner": "IT / SysAdmin",
        "impact": "Mọi lượt truy cập và Googlebot đều chọc thẳng về server PHP gốc, gây nghẽn TTFB (>800ms–3s) và bóp tốc độ crawl.",
        "fix_steps": "Kích hoạt Page Cache (WP Rocket/FastCGI/LiteSpeed), bật Redis Object Cache và Cloudflare APO/Cache Rules.",
    },
    "performance.dom_bloat": {
        "title": "Quá tải DOM Nodes (> 1.500 phần tử/trang)",
        "pillar": "performance",
        "owner": "Dev Theme",
        "impact": "Làm chậm thời gian render và tăng độ trễ tương tác (INP) trên thiết bị di động tầm trung.",
        "fix_steps": "Tối giản cấu trúc section/widget lồng nhau, rút gọn bảng quá dài hoặc phân trang/accordion hợp lý.",
    },
    "performance.blocking_js": {
        "title": "Nhiều file JavaScript đồng bộ chặn hiển thị trong <head>",
        "pillar": "performance",
        "owner": "Dev / Cache",
        "impact": "Trình duyệt phải dừng dựng giao diện để tải và chạy JS (đặc biệt thư viện nặng như video.min.js, dflip tải toàn site).",
        "fix_steps": "Thêm defer/async cho script không thiết yếu và dequeue các thư viện nặng khỏi trang không sử dụng.",
    },
    "performance.duplicate_tracking": {
        "title": "Script Tracking (Meta Pixel / GTM / GA4) bị tải trùng lặp",
        "pillar": "performance",
        "owner": "Dev / Marketing Tech",
        "impact": "Tăng request mạng thừa trên mọi trang và gây đếm trùng chuyển đổi/sự kiện quảng cáo.",
        "fix_steps": "Gộp toàn bộ mã tracking về 1 nguồn quản lý duy nhất (GTM) và gỡ các đoạn nhúng lặp trong theme/plugin.",
    },
    "links.sitewide_template_issues": {
        "title": "Liên kết trên Header / Footer / Sidebar gây lỗi hoặc Redirect hàng loạt",
        "pillar": "architecture",
        "owner": "Dev Theme / SEO",
        "impact": "Một vài URL sai trong menu/footer nhân bản thành hàng trăm tới hàng nghìn lượt 301/404 toàn site, lãng phí crawl budget.",
        "fix_steps": "Sửa 1 lần duy nhất trong Menu / Header / Footer template sang URL đích HTTP 200 sạch.",
    },
    "links.broken_external": {
        "title": "Liên kết ngoại bộ chết (404 / DNS lỗi)",
        "pillar": "architecture",
        "owner": "Content / SEO",
        "impact": "Phá hỏng trải nghiệm người đọc và làm giảm chất lượng nguồn trích dẫn (đặc biệt kênh social footer hoặc link tài liệu Drive hỏng).",
        "fix_steps": "Cập nhật URL đích mới hoặc gỡ bỏ các liên kết ngoại bộ chết đã lọc sạch bot-block.",
    },
    "links.internal_utm": {
        "title": "Liên kết nội bộ gắn tham số UTM",
        "pillar": "architecture",
        "owner": "SEO / Content",
        "impact": "Ghi đè nguồn chiến dịch và làm đứt phiên đo lường (self-referral) trên GA4, đồng thời sinh URL tham số rác.",
        "fix_steps": "Gỡ toàn bộ tham số utm_* khỏi các liên kết và banner trỏ trong nội bộ website.",
    },
    "links.internal_nofollow": {
        "title": "Liên kết nội bộ gắn rel=\"nofollow\"",
        "pillar": "architecture",
        "owner": "SEO / Content",
        "impact": "Chặn dòng chảy tín hiệu liên kết nội bộ tới các trang quan trọng của chính website.",
        "fix_steps": "Gỡ thuộc tính rel=\"nofollow\" khỏi các liên kết nội bộ hợp lệ.",
    },
    "links.internal_http_protocol": {
        "title": "Liên kết nội bộ dùng http:// hoặc lệch host www",
        "pillar": "architecture",
        "owner": "SEO / Dev",
        "impact": "Gây bước redirect 301/302 không cần thiết cho mọi lượt nhấp và thu thập nội bộ.",
        "fix_steps": "Chạy Search & Replace cập nhật toàn bộ liên kết nội bộ sang giao thức HTTPS và host chuẩn.",
    },
    "sitemap.duplicate_locs": {
        "title": "XML Sitemap bị trùng lặp URL chéo giữa các sitemap con",
        "pillar": "crawl_index",
        "owner": "Technical SEO / Cache",
        "impact": "Lỗi cache từng trang sitemap (thường gặp trên Rank Math) khiến hàng trăm bài viết hợp lệ bị đẩy văng khỏi sitemap.",
        "fix_steps": "Xóa cache sitemap và loại trừ toàn bộ `*sitemap*.xml` khỏi WP Rocket / Cloudflare / Nginx cache.",
    },
    "sitemap.gsc_errors": {
        "title": "Google Search Console tồn đọng Sitemap lỗi / cũ",
        "pillar": "crawl_index",
        "owner": "Technical SEO",
        "impact": "Gửi tín hiệu lỗi lặp lại cho Googlebot mỗi chu kỳ thu thập sitemap.",
        "fix_steps": "Vào GSC -> Sitemaps, xóa (Remove) các sitemap 404/lỗi cũ và chỉ giữ duy nhất `sitemap_index.xml`.",
    },
    "gsc.traffic_404_bleed": {
        "title": "URL đang có hiển thị/click trên Google trả về 404/5xx (Chảy máu Traffic)",
        "pillar": "crawl_index",
        "owner": "Technical SEO / Dev",
        "impact": "Người dùng tìm trên Google bấm vào rơi thẳng vào trang 404, gây tụt nhanh impressions và clicks toàn site.",
        "fix_steps": "Thiết lập ngay quy tắc Redirect 301 (hoặc Regex 301 theo nhóm đường dẫn trong bằng chứng) về URL tương đương đang hoạt động.",
    },
    "wp.published_missing_sitemap": {
        "title": "Bài viết/Trang đang Publish trong WordPress bị rớt khỏi XML Sitemap",
        "pillar": "crawl_index",
        "owner": "Technical SEO / Dev WP",
        "impact": "Googlebot không nhận được tín hiệu phát hiện/cập nhật cho các nội dung mới xuất bản.",
        "fix_steps": "Kiểm tra cấu hình Sitemap từng post type/page trong Rank Math/Yoast và tắt cache XML Sitemap.",
    },
    "wp.page_cache_disabled": {
        "title": "WordPress thiếu Page Cache hoặc Redis Object Cache đang tắt",
        "pillar": "performance",
        "owner": "IT / SysAdmin",
        "impact": "Server PHP phải dựng lại từng trang từ database 100% lượt truy cập, gây TTFB rất chậm (2–4 giây).",
        "fix_steps": "Cài đặt/kích hoạt WP Rocket, LiteSpeed hoặc FastCGI Page Cache và bật Redis Object Cache.",
    },
    "wp.plugin_conflicts_or_risk": {
        "title": "Xung đột nhiều plugin Redirect hoặc bật plugin rủi ro trên Production",
        "pillar": "crawl_index",
        "owner": "IT / Dev WP",
        "impact": "Chạy song song nhiều plugin Redirect dễ tạo vòng lặp 301; plugin File Manager trên Production gây rủi ro bảo mật nghiêm trọng.",
        "fix_steps": "Gộp redirect về 1 công cụ duy nhất, gỡ bỏ các plugin File Manager/công cụ tạm và xóa các plugin inactive dư thừa.",
    },
    "wp.users_rest_exposed": {
        "title": "REST API `/wp-json/wp/v2/users` lộ công khai danh sách username",
        "pillar": "crawl_index",
        "owner": "IT / Security",
        "impact": "Tạo điều kiện cho tấn công dò mật khẩu brute-force vào tài khoản quản trị WordPress.",
        "fix_steps": "Chặn truy cập endpoint `/wp-json/wp/v2/users` với người dùng chưa đăng nhập.",
    },
    "wp.storage_db_bloat": {
        "title": "Dung lượng ổ cứng / Database WordPress phình to bất thường",
        "pillar": "performance",
        "owner": "IT / SysAdmin",
        "impact": "Làm chậm truy vấn cơ sở dữ liệu, tăng TTFB và rủi ro đầy ổ cứng máy chủ.",
        "fix_steps": "Xóa file backup/log rác ở thư mục gốc WP, dọn Revisions/Transients/Log trong DB và nén thư mục uploads.",
    },
    "security.xmlrpc_exposed": {
        "title": "Đường dẫn `/xmlrpc.php` đang mở phản hồi",
        "pillar": "crawl_index",
        "owner": "IT / Security",
        "impact": "Điểm yếu bảo mật phổ biến trên WordPress dễ bị lợi dụng tấn công brute-force multicall hoặc DDoS.",
        "fix_steps": "Chặn `/xmlrpc.php` tại Cloudflare WAF, Nginx/Apache hoặc plugin bảo mật.",
    },
    "security.permissions_policy_syntax": {
        "title": "Header Permissions-Policy sai cú pháp chuẩn W3C",
        "pillar": "crawl_index",
        "owner": "IT / SysAdmin",
        "impact": "Trình duyệt bỏ qua chính sách bảo mật do sai dấu ngăn cách (`;` thay vì `,` và thiếu ngoặc tròn quanh `self`).",
        "fix_steps": "Sửa cấu hình web server thành cú pháp chuẩn, ví dụ: `camera=(self), microphone=(self)`.",
    },
    "hygiene.www_dns_missing": {
        "title": "Subdomain `www` không phân giải DNS (NXDOMAIN)",
        "pillar": "crawl_index",
        "owner": "IT / DNS",
        "impact": "Người dùng hoặc backlink gõ kèm `www.` bị lỗi không truy cập được website.",
        "fix_steps": "Thêm bản ghi A/CNAME cho `www` và cấu hình chuyển hướng 301 1-hop về domain chính.",
    },
    "hygiene.soft_404": {
        "title": "Đường dẫn không tồn tại trả về HTTP 200 (Soft-404)",
        "pillar": "crawl_index",
        "owner": "Dev / SysAdmin",
        "impact": "Công cụ tìm kiếm có thể lập chỉ mục URL rác và giảm niềm tin vào tín hiệu trạng thái toàn site.",
        "fix_steps": "Đảm bảo mọi đường dẫn không tồn tại đều trả đúng mã HTTP 404.",
    },
    "hygiene.bare_404": {
        "title": "Trang 404 quá sơ sài (thiếu thương hiệu & điều hướng)",
        "pillar": "onpage",
        "owner": "Dev Theme",
        "impact": "Tăng tỷ lệ thoát khi người dùng lỡ truy cập link cũ.",
        "fix_steps": "Bổ sung giao diện thương hiệu, thanh tìm kiếm và liên kết về các trang chính trong `404.php`.",
    },
    "hygiene.internal_search_broken": {
        "title": "Trang tìm kiếm nội bộ `/?s=` lỗi 5xx / ngắt kết nối",
        "pillar": "crawl_index",
        "owner": "Dev / WAF",
        "impact": "Người dùng tìm kiếm trên site bị lỗi và làm hỏng khai báo `SearchAction` trong WebSite Schema.",
        "fix_steps": "Khắc phục lỗi PHP/WAF của endpoint tìm kiếm nội bộ và gắn `noindex, follow`.",
    },
    "hygiene.internal_search_indexable": {
        "title": "Trang tìm kiếm nội bộ `/?s=` đang cho phép lập chỉ mục",
        "pillar": "crawl_index",
        "owner": "Technical SEO",
        "impact": "Dễ bị lợi dụng tiêm spam chỉ mục tìm kiếm nội bộ (Japanese keyword hack / crawl waste).",
        "fix_steps": "Đặt `noindex, follow` cho trang tìm kiếm nội bộ và chặn `/*?s=` trong `robots.txt`.",
    },
    "hygiene.feed_no_noindex": {
        "title": "RSS `/feed/` trả 200 nhưng thiếu `X-Robots-Tag: noindex`",
        "pillar": "crawl_index",
        "owner": "Technical SEO / Server",
        "impact": "Lãng phí crawl budget cho URL feed không phục vụ tìm kiếm.",
        "fix_steps": "Thêm header `X-Robots-Tag: noindex, follow` cho `/feed/` hoặc chặn trong `robots.txt`.",
    },
    "schema.entity_misclassified": {
        "title": "Khai báo sai Thực thể Tổ chức thành Cá nhân (`#person` / user admin)",
        "pillar": "schema_entity",
        "owner": "Technical SEO",
        "impact": "Google Knowledge Graph và AI Search (ChatGPT/Gemini/Perplexity) hiểu sai thương hiệu là cá nhân thay vì tổ chức chính thức.",
        "fix_steps": "Chuyển Local SEO trong Rank Math/Yoast từ Person sang Organization (hoặc CollegeOrUniversity/MedicalClinic), điền tên chính thức, logo mới và sameAs.",
    },
    "schema.duplicate_blocks": {
        "title": "Trùng lặp nhiều block JSON-LD Schema cùng loại trên 1 trang",
        "pillar": "schema_entity",
        "owner": "Technical SEO / Dev",
        "impact": "Xung đột thực thể khiến Google không ghi nhận Rich Results (Course, FAQPage, Product...).",
        "fix_steps": "Hợp nhất về 1 block Schema chuẩn duy nhất và gỡ bỏ đoạn mã chèn trùng thủ công.",
    },
    "schema.homepage_article_type": {
        "title": "Trang chủ gắn nhầm Schema `@type: Article / BlogPosting`",
        "pillar": "schema_entity",
        "owner": "Technical SEO",
        "impact": "Sai ngữ nghĩa thực thể cốt lõi của Trang chủ.",
        "fix_steps": "Chuyển Schema Trang chủ sang `WebSite` + `Organization` (hoặc chuyên ngành phù hợp).",
    },
    "geo.nap_phone_mismatch": {
        "title": "Xung đột thông tin NAP (Hotline Footer khác với JSON-LD Schema)",
        "pillar": "geo_ai",
        "owner": "Technical SEO / Brand",
        "impact": "Giảm độ tin cậy Local SEO và khiến AI trích dẫn sai số liên hệ của doanh nghiệp.",
        "fix_steps": "Đồng bộ 1 số hotline và địa chỉ chính thức giữa Header/Footer, trang Liên hệ, Schema và Google Business Profile.",
    },
    "geo.generic_author_dominance": {
        "title": "Đa số bài viết đứng tên tài khoản tác giả chung / mã nhân viên",
        "pillar": "geo_ai",
        "owner": "Content / SEO",
        "impact": "Làm suy yếu tín hiệu E-E-A-T và độ tin cậy nguồn chuyên gia trong tìm kiếm AI (GEO).",
        "fix_steps": "Đổi Display Name sang tên thật/chức danh chuyên môn, bổ sung Author Bio và Schema Person + sameAs.",
    },
    "geo.llms_txt_polluted": {
        "title": "File `/llms.txt` bị ô nhiễm mã JavaScript thô / rác shortcode",
        "pillar": "geo_ai",
        "owner": "Technical SEO / Dev",
        "impact": "Làm nhiễu ngữ cảnh khi AI crawler hoặc agent đọc bản tóm tắt website từ `/llms.txt`.",
        "fix_steps": "Tắt auto-generate cho loại trang chứa shortcode/flipbook hoặc xuất bản file `/llms.txt` Markdown tĩnh sạch.",
    },
    "onpage.h1_logo_wrapped": {
        "title": "Lỗi Theme: Logo Header bọc trong thẻ `<h1>` rỗng chữ toàn site",
        "pillar": "onpage",
        "owner": "Dev Theme",
        "impact": "Gây lỗi 2 thẻ H1 trên toàn bộ bài viết và khiến Trang chủ không có H1 chứa từ khóa thương hiệu.",
        "fix_steps": "Đổi thẻ `<h1>` bọc logo trong `header.php` thành `<div>`/`<span>`, thêm 1 thẻ `<h1>` chuẩn SEO trên Hero Trang chủ.",
    },
    "onpage.money_page_missing_h1": {
        "title": "Trang trọng điểm (Money Page) thiếu thẻ `<h1>` hiển thị",
        "pillar": "onpage",
        "owner": "Dev Theme / SEO",
        "impact": "Trang chuyển đổi chính (Trang chủ, Ngành học, Dịch vụ, Tuyển sinh) mất tín hiệu chủ đề quan trọng nhất.",
        "fix_steps": "Bổ sung đúng 1 thẻ `<h1>` hiển thị rõ ràng chứa từ khóa mục tiêu trên từng Money Page.",
    },
    "onpage.viewport_zoom_blocked": {
        "title": "Thẻ Viewport khóa phóng to trên Mobile (`user-scalable=0`)",
        "pillar": "onpage",
        "owner": "Dev Theme",
        "impact": "Vi phạm chuẩn Accessibility trên di động và ảnh hưởng trải nghiệm đọc của người dùng.",
        "fix_steps": "Cập nhật `<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">` trong `header.php`.",
    },
    "onpage.pagination_bloat": {
        "title": "Lạm phát chỉ mục từ các trang phân trang `/page/N/`",
        "pillar": "onpage",
        "owner": "Technical SEO / CMS",
        "impact": "Sinh hàng chục đến hàng trăm trang trùng Title, đẩy sâu click depth và loãng ngân sách thu thập.",
        "fix_steps": "Tăng `posts_per_page` lên 12–18, bổ sung số trang vào Title hoặc đặt `noindex, follow` cho `/page/2+`.",
    },
    "onpage.outdated_years": {
        "title": "Title / H1 / URL còn chứa năm cũ (2018–2025)",
        "pillar": "onpage",
        "owner": "Content / SEO",
        "impact": "Giảm CTR tự nhiên và khiến AI đánh giá thông tin tuyển sinh/bảng giá đã lỗi thời.",
        "fix_steps": "Rà soát và cập nhật các bài evergreen sang năm hiện tại hoặc quy hoạch slug không gắn năm.",
    },
    "onpage.unicode_nfd": {
        "title": "Lỗi bảng mã tiếng Việt Unicode tổ hợp (NFD) trong Title/H1",
        "pillar": "onpage",
        "owner": "Dev Theme / Content",
        "impact": "Gây sai lệch so khớp chuỗi tìm kiếm và hiển thị dấu trên một số trình duyệt/công cụ phân tích.",
        "fix_steps": "Chuẩn hóa văn bản theme và tiêu đề bài viết về bảng mã Unicode dựng sẵn (NFC).",
    },
}


def classify_url_query(url: str) -> tuple[str, list[str]]:
    """Classify query parameters into clean, tracking_noise, cms_noise, or functional."""
    parsed = urlsplit(url)
    if not parsed.query:
        return "clean", []
    pairs = parse_qsl(parsed.query, keep_blank_values=True)
    keys = [k.casefold() for k, _ in pairs if k]
    if not keys:
        return "clean", []
    unique_keys = sorted(set(keys))
    cms_hits = [k for k in unique_keys if k in CMS_NOISE_PARAM_KEYS]
    if cms_hits:
        return "cms_noise", unique_keys
    tracking_hits = [
        k for k in unique_keys
        if k in TRACKING_PARAM_KEYS or any(k.startswith(pref) for pref in TRACKING_PARAM_PREFIXES)
    ]
    if tracking_hits and len(tracking_hits) == len(unique_keys):
        return "tracking_noise", unique_keys
    if tracking_hits and not any(k in FUNCTIONAL_PARAM_KEYS for k in unique_keys):
        # Mix of tracking params and opaque session IDs like gidzl/ee/zz
        return "tracking_noise", unique_keys
    return "functional", unique_keys


def get_rule_meta(rule_id: str) -> dict[str, str]:
    """Return human-readable Vietnamese metadata for any rule_id (including v2 86-check catalog)."""
    if rule_id in RULE_CATALOG:
        return RULE_CATALOG[rule_id]
    try:
        from src.audit.checklist_v2 import get_checklist_entry
        entry = get_checklist_entry(rule_id)
        if entry:
            return {
                "title": entry["title"],
                "pillar": entry["legacy_pillar"],
                "owner": entry["owner_label"],
                "impact": entry["impact_seo"],
                "fix_steps": " ".join(entry["fix_steps"]),
            }
    except Exception:
        pass
    prefix = rule_id.split(".", 1)[0]
    pillar_map = {
        "robots": "crawl_index", "http": "crawl_index", "redirect": "crawl_index",
        "sitemap": "crawl_index", "index": "crawl_index", "canonical": "crawl_index",
        "inspection": "crawl_index", "international": "crawl_index", "access": "crawl_index",
        "gsc": "crawl_index", "ga4": "crawl_index", "cross": "crawl_index",
        "security": "crawl_index", "hygiene": "crawl_index", "wp": "crawl_index",
        "links": "architecture",
        "onpage": "onpage", "duplicates": "onpage",
        "schema": "schema_entity",
        "render": "performance", "performance": "performance", "media": "performance",
        "geo": "geo_ai",
    }
    return {
        "title": rule_id,
        "pillar": pillar_map.get(prefix, "crawl_index"),
        "owner": "Technical SEO / Dev",
        "impact": "Cần rà soát bằng chứng kỹ thuật để xác nhận mức ảnh hưởng.",
        "fix_steps": "Mở bằng chứng URL và đối chiếu cấu hình thực tế của website.",
    }
