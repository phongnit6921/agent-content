import { Badge } from "@/components/ui/badge";
import type { GroupedAuditIssue, RuleCatalogEntry } from "@/types/api";

export const labels: Record<string, string> = {
  // Run status
  QUEUED: "Đang chờ",
  RUNNING: "Đang chạy",
  PAUSED: "Tạm dừng",
  CANCELLED: "Đã hủy",
  INTERRUPTED: "Bị gián đoạn",
  COMPLETED: "Hoàn tất",
  FAILED: "Lỗi tác vụ",

  // Check & Pillar status
  PASS: "Đạt",
  GOOD: "Tốt",
  FAIL: "Cần sửa",
  NEEDS_REVIEW: "Cần kiểm tra",
  UNKNOWN: "Chưa rõ",
  NOT_APPLICABLE: "Không áp dụng",
  ERROR: "Lỗi kết nối",
  BLOCKED: "Nghiêm trọng",

  // Fetch status
  FETCHED: "Đã quét",
  SKIPPED: "Ngoài giới hạn",

  // Coverage / Connection
  AVAILABLE: "Có dữ liệu",
  MISSING: "Thiếu dữ liệu",
  PARTIAL: "Một phần",
  MEASURED: "Đã đo",
  INSUFFICIENT_DATA: "Chưa đủ dữ liệu",
  NOT_CHECKED: "Chưa kiểm tra",
  NOT_SCANNED: "Chưa quét",
  NOT_AVAILABLE: "Chưa có",
  PRESENT: "Có",
  NOT_FOUND: "Không có",
  CONFIGURED: "Đã cấu hình",
  CONNECTED: "Đã kết nối",
  NOT_CONFIGURED: "Chưa cấu hình",
  DISABLED: "Đã tắt",

  // Indexation & States
  ALLOWED: "Cho phép index",
  NOINDEX: "Noindex",
  INDEXABLE: "Indexable (200)",
  REDIRECT: "Redirect (3xx)",
  ERROR_4XX: "Lỗi 4xx",
  ERROR_5XX: "Lỗi 5xx",
  POSITIVE: "Tăng trưởng",
  NEGATIVE: "Sụt giảm",
  NEUTRAL: "Ổn định",

  // Phases
  inventory: "1. Gom URL",
  crawl: "2. Quét Website",
  render: "3. Render DOM",
  inspection: "4. Google Index",
  evaluate: "5. Phân tích & Báo cáo",
  completed: "Hoàn tất",

  // Sources
  module1_inventory: "Module 1",
  gsc_snapshot: "GSC",
  gsc_connected: "Google Search Console",
  ga4_connected: "Google Analytics 4",
  wordpress_connected: "WordPress",
  sitemap: "Sitemap XML",
  robots: "Robots.txt",
  homepage: "Trang chủ",
  core: "Trang cốt lõi",
  user: "URL bổ sung",
  internal_link: "Link nội bộ",
  render_link: "Link sau JS",
  canonical: "Canonical",
  redirect: "Redirect",

  // Severity & GEO
  CRITICAL: "Nghiêm trọng",
  HIGH: "Cao",
  MEDIUM: "Trung bình",
  LOW: "Thấp",
  search: "Search & AI Search",
  user_fetch: "Live Fetch",
  training: "Training (Tùy chọn)",

  // Pillars
  crawl_index: "Crawl & Index",
  architecture: "Kiến trúc & Liên kết",
  onpage: "On-Page & Nội dung",
  schema_entity: "Schema & Thực thể",
  performance: "Tốc độ & Ảnh",
  geo_ai: "GEO & AI Bot",
};

export const label = (v?: string | null) => (v ? labels[v] || v : "—");

export const dateText = (v?: string | null) =>
  !v || v === "unknown"
    ? "Chưa rõ"
    : Number.isNaN(Date.parse(v))
      ? v
      : new Date(v).toLocaleString("vi-VN");

export const text = (v: unknown) =>
  v == null ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v);

export function getRuleInfo(
  ruleId?: string | null,
  catalog?: Record<string, RuleCatalogEntry>
): RuleCatalogEntry {
  const key = ruleId || "";
  if (catalog && catalog[key]) return catalog[key];
  return {
    title: label(key) || key || "Kiểm tra kỹ thuật",
    pillar: "crawl_index",
    owner: "Technical SEO / Dev",
    impact: "Xem chi tiết URL để xác nhận mức ảnh hưởng.",
    fix_steps: "Mở chi tiết URL và kiểm tra cấu hình thực tế.",
  };
}

export function Status({ value }: { value?: string | null }) {
  const v = value || "";
  const variant = ["FAIL", "CRITICAL", "ERROR", "FAILED", "BLOCKED", "NEGATIVE", "NOT_INDEXED"].includes(v)
    ? "destructive"
    : ["NEEDS_REVIEW", "PARTIAL", "HIGH"].includes(v)
      ? "warning"
      : ["PASS", "GOOD", "AVAILABLE", "CONNECTED", "COMPLETED", "POSITIVE", "PRESENT"].includes(v)
        ? "success"
        : ["MEDIUM", "search", "user_fetch"].includes(v)
          ? "info"
          : "secondary";
  return <Badge variant={variant}>{label(v)}</Badge>;
}

export function buildDevBriefMarkdown(group: GroupedAuditIssue, domain: string): string {
  const urls = group.affected_urls.slice(0, 30).map((u) => `- ${u}`).join("\n");
  const extra = group.affected_count > 30 ? `\n- ... và ${group.affected_count - 30} URL khác` : "";
  return [
    `# [Technical SEO] ${group.title}`,
    "",
    `- **Website:** ${domain}`,
    `- **Mức độ:** ${label(group.severity)} · **Phụ trách:** ${group.owner}`,
    `- **Phạm vi:** ${group.affected_count} URL`,
    "",
    "## Tác động SEO / GEO",
    group.impact,
    "",
    "## Cách khắc phục",
    group.fix_steps || group.recommendation,
    "",
    "## Bằng chứng mẫu",
    group.sample_detail,
    "",
    "## Danh sách URL ảnh hưởng",
    urls + extra,
  ].join("\n");
}
