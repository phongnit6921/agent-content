import { DatabaseSync } from 'node:sqlite';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { randomUUID, createHash } from 'node:crypto';

export const FB_CATEGORIES = [
  { key: 'ban_xe', label: 'Bán xe mới', desc: 'Giới thiệu mẫu xe, màu sắc, thông số từ catalog' },
  { key: 'dich_vu', label: 'Dịch vụ & Xưởng', desc: 'Bảo dưỡng, sơn xe chính hãng, cứu hộ 24/7' },
  { key: 'phu_kien', label: 'Phụ kiện & Phụ tùng', desc: 'Khung bảo vệ, lốp, phụ tùng chính hãng' },
  { key: 'ban_giao', label: 'Lễ bàn giao & Tri ân', desc: 'Bàn giao xe khách hàng, cảm ơn cuối tuần' },
  { key: 'khuyen_mai', label: 'Khuyến mãi & Sự kiện', desc: 'Ưu đãi có thời hạn, lễ hội, chương trình tri ân' },
  { key: 'lai_thu', label: 'Giới thiệu lái thử', desc: 'Mời khách trải nghiệm thực tế xe tại showroom hoặc sự kiện lái thử' },
  { key: 'reels_live', label: 'Reels & Livestream', desc: 'Hook 3 giây đầu, kịch bản ngắn & caption' },
  { key: 'kien_thuc', label: 'Kiến thức chăm xe', desc: 'Mẹo bảo dưỡng, phân biệt chính hãng, an toàn' },
];

const CATEGORY_MAP = new Map(FB_CATEGORIES.map(c => [c.key, c]));
const SOURCE_KINDS = new Set(['wordpress', 'website', 'facebook_page']);
const SAMPLE_FORMATS = new Set(['post', 'reel', 'live', 'handover', 'promo']);
const CHANNELS = new Set(['Page showroom', 'Page công ty', 'Fanpage cá nhân']);
const LENGTHS = new Set(['Ngắn', 'Vừa phải', 'Chi tiết']);
const RATIOS = new Set(['4:5', '1:1', '4:3', '16:9', '1.91:1', '9:16']);
const PRODUCT_CPT_RE = /^(product|products|san[-_]?pham|xe|vehicle|vehicles|moto|motorcycles?)$/i;
const PROMO_CLAIM_RE = /(\d[\d.,]*\s*(?:triệu|tr\b|vnđ|vnd|đồng|%)|\b(?:giảm\s+\d|tặng\s+(?:ngay\s+)?\d|ưu đãi\s+lên\s+đến|miễn\s+phí\s+\d))/i;
const MAX_PROXY_BYTES = 5 * 1024 * 1024;
const SCAN_TIMEOUT_MS = 15000;
const VOICE_SKILL_NAME = 'topcom-fb-voice';
const VOICE_SKILL_REL = `data/skills/${VOICE_SKILL_NAME}/SKILL.md`;
const DESIGN_SKILL_NAME = 'topcom-design-style';
const DESIGN_SKILL_REL = `data/skills/${DESIGN_SKILL_NAME}/SKILL.md`;
const MAX_IMPORT_URLS = 10;
const MAX_IMPORT_FILES = 20;
const MAX_DESIGN_SAMPLES = 20;
const RATIO_SPEC_MAP = {
  '4:5': { label: 'PORTRAIT vertical 4:5 aspect ratio (height > width, e.g. 1080x1350)', orient: 'DỌC 4:5 (width < height, 1080×1350)' },
  '1:1': { label: 'SQUARE 1:1 aspect ratio (width = height, e.g. 1080x1080)', orient: 'VUÔNG 1:1 (width = height, 1080×1080)' },
  '4:3': { label: 'LANDSCAPE horizontal wide 4:3 aspect ratio (width > height, e.g. 1448x1086)', orient: 'NGANG 4:3 (width > height, 1448×1086)' },
  '16:9': { label: 'WIDESCREEN horizontal 16:9 aspect ratio (width >> height, e.g. 1280x720)', orient: 'NGANG 16:9 (width >> height, 1280×720)' },
  '1.91:1': { label: 'OPEN GRAPH BLOG THUMBNAIL wide horizontal 1.91:1 aspect ratio (width almost 2x height, e.g. 1200x630)', orient: 'NGANG WEB 1.91:1 (1200×630 px, chuẩn thumbnail SEO/OG)' },
  '9:16': { label: 'TALL VERTICAL story 9:16 aspect ratio (height >> width, e.g. 1080x1920)', orient: 'DỌC 9:16 (width << height, 1080×1920)' },
};

function isPrivateIpOrHost(hostname) {
  const h = String(hostname || '').toLowerCase().replace(/^\[|\]$/g, '');
  if (!h) return true;
  if (h.endsWith('.local') || h.endsWith('.internal')) return true;
  if (h === '0.0.0.0' || h === '::' || h === '::1') return true;
  if (h.startsWith('fc') || h.startsWith('fd') || h.startsWith('fe80:')) return true;
  const m = h.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (!m) return false;
  const [a, b] = [Number(m[1]), Number(m[2])];
  if (a === 10 || a === 127 || a === 0) return true;
  if (a === 169 && b === 254) return true;
  if (a === 192 && b === 168) return true;
  if (a === 172 && b >= 16 && b <= 31) return true;
  return false;
}

export function assertSafeExternalUrl(raw, { allowLoopback = false } = {}) {
  let u;
  try { u = new URL(String(raw || '').trim()); } catch { throw Error('URL không hợp lệ'); }
  const host = u.hostname.toLowerCase();
  const isLoop = host === '127.0.0.1' || host === 'localhost' || host === '[::1]';
  if (u.protocol === 'https:') {
    if (isPrivateIpOrHost(host) && !(allowLoopback && isLoop)) {
      throw Error('Không cho phép truy cập địa chỉ nội bộ');
    }
    return u;
  }
  if (u.protocol === 'http:' && allowLoopback && isLoop) {
    return u;
  }
  throw Error('URL phải dùng https:// và không trỏ vào mạng nội bộ');
}

function decodeEntities(str) {
  return String(str || '')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#0?39;/g, "'")
    .replace(/&nbsp;/g, ' ')
    .replace(/&#(\d+);/g, (_, n) => {
      const code = Number(n);
      return Number.isFinite(code) && code > 0 && code < 0x110000 ? String.fromCodePoint(code) : '';
    });
}

function stripHtml(html) {
  return decodeEntities(
    String(html || '')
      .replace(/<script[\s\S]*?<\/script>/gi, ' ')
      .replace(/<style[\s\S]*?<\/style>/gi, ' ')
      .replace(/<[^>]+>/g, ' ')
  ).replace(/\s+/g, ' ').trim();
}

function detectBrand(text) {
  const s = String(text || '');
  if (/\bvespa\b/i.test(s)) return 'Vespa';
  if (/\bpiaggio\b/i.test(s)) return 'Piaggio';
  if (/\baprilia\b/i.test(s)) return 'Aprilia';
  if (/\bmoto\s*guzzi\b/i.test(s)) return 'Moto Guzzi';
  return '';
}

function formatWcV3Price(p) {
  const raw = p?.price || p?.regular_price || p?.sale_price || '';
  const num = Number(String(raw).replace(/,/g, ''));
  if (!Number.isFinite(num) || num <= 0) return '';
  return `${Math.round(num).toLocaleString('vi-VN')} ₫`;
}

function formatWcPrice(prices) {
  if (!prices || prices.price == null || prices.price === '') return '';
  const num = Number(prices.price);
  if (!Number.isFinite(num) || num <= 0) return '';
  const minor = Number.isFinite(Number(prices.currency_minor_unit)) ? Number(prices.currency_minor_unit) : 0;
  const val = minor > 0 ? num / (10 ** minor) : num;
  const suffix = prices.currency_symbol || prices.currency_code || '₫';
  return `${Math.round(val).toLocaleString('vi-VN')} ${suffix}`.trim();
}

function extractFeaturedImage(item, baseOrigin = '') {
  const candidates = [
    item?.images?.[0]?.src,
    item?._embedded?.['wp:featuredmedia']?.[0]?.source_url,
    item?.jetpack_featured_media_url,
  ];
  for (const c of candidates) {
    if (typeof c === 'string' && /^https?:\/\//i.test(c.trim())) return c.trim();
  }
  const html = String(item?.content?.rendered || '');
  const m = html.match(/<img[^>]+src=["']([^"']+)["']/i);
  if (m?.[1]) {
    try {
      const u = new URL(m[1].trim(), baseOrigin || undefined);
      if (u.protocol === 'https:' || u.protocol === 'http:') return u.href;
    } catch {}
  }
  return '';
}

function parseMetaTag(html, attr, key) {
  const re = new RegExp(`<meta[^>]+${attr}=["']${key}["'][^>]+content=["']([^"']*)["']|<meta[^>]+content=["']([^"']*)["'][^>]+${attr}=["']${key}["']`, 'i');
  const m = String(html || '').match(re);
  return decodeEntities((m?.[1] ?? m?.[2] ?? '').trim());
}

function parseJsonLdInfo(html) {
  const out = { name: '', description: '', telephone: '', address: '' };
  const matches = String(html || '').matchAll(/<script[^>]+type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi);
  for (const m of matches) {
    try {
      const data = JSON.parse(m[1].trim());
      const items = Array.isArray(data) ? data : [data];
      for (const it of items) {
        if (!it || typeof it !== 'object') continue;
        if (!out.name && typeof it.name === 'string') out.name = it.name.trim();
        if (!out.description && typeof it.description === 'string') out.description = it.description.trim();
        if (!out.telephone && typeof it.telephone === 'string') out.telephone = it.telephone.trim();
        if (!out.address && typeof it.address === 'string') out.address = it.address.trim();
        else if (!out.address && it.address && typeof it.address === 'object') {
          out.address = [it.address.streetAddress, it.address.addressLocality, it.address.addressRegion].filter(Boolean).join(', ');
        }
      }
    } catch {}
  }
  return out;
}

function parseCsvRows(text) {
  const rows = [];
  let row = [];
  let cell = '';
  let inQuotes = false;
  const s = String(text || '').replace(/^\uFEFF/, '');
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (inQuotes) {
      if (ch === '"' && s[i + 1] === '"') { cell += '"'; i++; }
      else if (ch === '"') inQuotes = false;
      else cell += ch;
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(cell);
      cell = '';
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && s[i + 1] === '\n') i++;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = '';
    } else {
      cell += ch;
    }
  }
  if (cell.length || row.length) {
    row.push(cell);
    rows.push(row);
  }
  return rows;
}

function parseSampleObject(item) {
  if (typeof item === 'string') {
    const body = item.trim().slice(0, 6000);
    return body.length >= 20 ? { title: (body.split(/\r?\n/, 1)[0] || '').trim().slice(0, 100), body } : null;
  }
  if (!item || typeof item !== 'object') return null;
  const rawBody = item.body ?? item.content ?? item.message ?? item.text ?? item.caption ?? item.noi_dung ?? '';
  const body = String(rawBody || '').trim().slice(0, 6000);
  if (body.length < 20) return null;
  const rawTitle = item.title ?? item.headline ?? item.tieu_de ?? '';
  const title = String(rawTitle || body.split(/\r?\n/, 1)[0] || '').trim().slice(0, 140);
  return { title, body };
}

export function parseSampleImportText(rawText, filename = '') {
  const text = String(rawText || '').replace(/^\uFEFF/, '').trim();
  if (!text) return [];
  const lowerName = String(filename || '').toLowerCase();

  // JSON: array of strings/objects, wrapper {posts|items|samples|data: [...]}, or single post object.
  if (lowerName.endsWith('.json') || text.startsWith('[') || text.startsWith('{')) {
    try {
      const parsed = JSON.parse(text);
      const list = Array.isArray(parsed)
        ? parsed
        : (Array.isArray(parsed?.posts) ? parsed.posts
          : Array.isArray(parsed?.items) ? parsed.items
          : Array.isArray(parsed?.samples) ? parsed.samples
          : Array.isArray(parsed?.data) ? parsed.data
          : [parsed]);
      const items = list.map(parseSampleObject).filter(Boolean).slice(0, 30);
      if (items.length) return items;
    } catch {
      if (lowerName.endsWith('.json')) return [];
    }
  }

  const firstLine = text.split(/\r?\n/, 1)[0] || '';
  if ((lowerName.endsWith('.csv') || firstLine.includes(',')) && /(body|content|noi_dung|message|text|caption)/i.test(firstLine)) {
    const csv = parseCsvRows(text);
    if (csv.length >= 2) {
      const headers = csv[0].map(h => h.trim().toLowerCase().normalize('NFD').replace(/\p{M}/gu, ''));
      const bodyIdx = headers.findIndex(h => ['body', 'content', 'noi_dung', 'noidung', 'message', 'text', 'caption'].includes(h));
      const titleIdx = headers.findIndex(h => ['title', 'tieu_de', 'tieude', 'headline'].includes(h));
      if (bodyIdx >= 0) {
        return csv.slice(1)
          .map(r => ({
            title: titleIdx >= 0 ? String(r[titleIdx] || '').trim().slice(0, 140) : '',
            body: String(r[bodyIdx] || '').trim().slice(0, 6000),
          }))
          .filter(x => x.body.length >= 20)
          .slice(0, 30);
      }
    }
  }

  // Plain text / .txt / .md: treat as a single complete post so divider lines (--- / ===) inside a post are preserved.
  const body = text.slice(0, 6000);
  if (body.length < 20) return [];
  return [{
    title: (body.split(/\r?\n/, 1)[0] || '').trim().slice(0, 100),
    body,
  }];
}

function isFacebookHost(hostname) {
  return /(?:^|\.)(?:facebook\.com|fb\.com|fb\.watch)$/i.test(String(hostname || ''));
}

function fbLoginUrlFor(targetUrl) {
  return 'https://www.facebook.com/login/?next=' + encodeURIComponent(String(targetUrl || 'https://www.facebook.com/'));
}

function extractPublicPostMeta(html) {
  const safeHtml = String(html || '').slice(0, 500_000);
  const titleMatch = safeHtml.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
  let title = parseMetaTag(safeHtml, 'property', 'og:title')
    || parseMetaTag(safeHtml, 'name', 'twitter:title')
    || stripHtml(titleMatch?.[1] || '').replace(/\s*\|\s*Facebook\s*$/i, '').trim();
  let desc = parseMetaTag(safeHtml, 'property', 'og:description')
    || parseMetaTag(safeHtml, 'name', 'description')
    || parseMetaTag(safeHtml, 'name', 'twitter:description');
  let articleBody = '';

  const ldMatches = safeHtml.matchAll(/<script[^>]+type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi);
  for (const m of ldMatches) {
    try {
      const data = JSON.parse(m[1].trim());
      const queue = Array.isArray(data) ? [...data] : [data];
      while (queue.length) {
        const it = queue.shift();
        if (!it || typeof it !== 'object') continue;
        if (Array.isArray(it['@graph'])) queue.push(...it['@graph']);
        if (!title && typeof it.headline === 'string') title = it.headline.trim();
        if (!articleBody && typeof it.articleBody === 'string') articleBody = it.articleBody.trim();
        if (!desc && typeof it.description === 'string') desc = it.description.trim();
      }
    } catch {}
  }

  const text = stripHtml(articleBody || desc || '').slice(0, 6000);
  return { title: stripHtml(title).slice(0, 140), text };
}

const STYLE_GUIDE_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['summary', 'tone', 'hookPatterns', 'emojiStyle', 'structure', 'contentTypeRules', 'ctaPatterns', 'hashtagPatterns', 'doRules', 'dontRules'],
  properties: {
    summary: { type: 'string' },
    tone: { type: 'string' },
    hookPatterns: { type: 'array', items: { type: 'string' } },
    emojiStyle: { type: 'string' },
    structure: { type: 'array', items: { type: 'string' } },
    contentTypeRules: {
      type: 'array',
      items: {
        type: 'object',
        additionalProperties: false,
        required: ['type', 'layout', 'rules'],
        properties: {
          type: { type: 'string' },
          layout: { type: 'string' },
          rules: { type: 'array', items: { type: 'string' } },
        },
      },
    },
    ctaPatterns: { type: 'array', items: { type: 'string' } },
    hashtagPatterns: { type: 'array', items: { type: 'string' } },
    doRules: { type: 'array', items: { type: 'string' } },
    dontRules: { type: 'array', items: { type: 'string' } },
  },
};

export function formatStyleGuideSkillMd(guide) {
  const g = guide || {};
  const bullets = arr => (Array.isArray(arr) && arr.length ? arr.map(x => `- ${String(x).trim()}`).join('\n') : '- (Chưa có ghi nhận)');
  const typeSections = Array.isArray(g.contentTypeRules) && g.contentTypeRules.length
    ? g.contentTypeRules.map(item => [
        `### ${String(item?.type || 'Nội dung chung').trim()}`,
        item?.layout ? `- **Bố cục gợi ý:** ${String(item.layout).trim()}` : '',
        ...(Array.isArray(item?.rules) ? item.rules.filter(Boolean).map(r => `- ${String(r).trim()}`) : []),
      ].filter(Boolean).join('\n')).join('\n\n')
    : '- Áp dụng bố cục linh hoạt theo mục tiêu từng bài (Hook → Thân bài → CTA → Hashtag).';

  return [
    '---',
    `name: ${VOICE_SKILL_NAME}`,
    'description: Skill giọng văn, bố cục linh hoạt và quy tắc viết bài Facebook học từ các bài mẫu TOPCOM. Chỉ giữ phong cách và cấu trúc, không cố định nội dung cụ thể.',
    '---',
    '',
    '# Quy tắc giọng văn Facebook TOPCOM',
    '',
    '> **Nguyên tắc cốt lõi:** Skill này CHỈ quy định giọng văn, cách chia bố cục theo từng loại nội dung và quy tắc viết. Tuyệt đối KHÔNG cố định tên sản phẩm, giá bán, mức ưu đãi, ngày tháng, địa chỉ showroom hay chép nguyên câu từ bài mẫu.',
    '',
    '## Tổng quan giọng văn',
    `- **Tóm tắt:** ${g.summary || '—'}`,
    `- **Tông giọng:** ${g.tone || '—'}`,
    `- **Cách dùng emoji:** ${g.emojiStyle || '—'}`,
    '',
    '## Bố cục khung bài chung',
    bullets(g.structure),
    '',
    '## Bố cục & quy tắc theo loại nội dung',
    typeSections,
    '',
    '## Mẫu Hook mở đầu',
    bullets(g.hookPatterns),
    '',
    '## Mẫu CTA kết bài',
    bullets(g.ctaPatterns),
    '',
    '## Quy tắc Hashtag',
    bullets(g.hashtagPatterns),
    '',
    '## Nên làm',
    bullets(g.doRules),
    '',
    '## Cần tránh',
    bullets(g.dontRules),
    '',
  ].join('\n');
}

const DESIGN_STYLE_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['summary', 'colorPalette', 'lightingMood', 'composition', 'typographyStyle', 'backgroundStyle', 'graphicElements', 'doRules', 'dontRules'],
  properties: {
    summary: { type: 'string' },
    colorPalette: { type: 'array', items: { type: 'string' } },
    lightingMood: { type: 'string' },
    composition: { type: 'array', items: { type: 'string' } },
    typographyStyle: { type: 'string' },
    backgroundStyle: { type: 'string' },
    graphicElements: { type: 'array', items: { type: 'string' } },
    doRules: { type: 'array', items: { type: 'string' } },
    dontRules: { type: 'array', items: { type: 'string' } },
  },
};

export function formatDesignStyleSkillMd(style) {
  const s = style || {};
  const bullets = arr => (Array.isArray(arr) && arr.length ? arr.map(x => `- ${String(x).trim()}`).join('\n') : '- (Chưa có ghi nhận)');
  return [
    '---',
    `name: ${DESIGN_SKILL_NAME}`,
    'description: Skill phong cách thiết kế hình ảnh Facebook học từ các ảnh mẫu TOPCOM. Chỉ giữ bảng màu, ánh sáng, bố cục, typography và chất liệu thị giác — không cố định sản phẩm hay nội dung chữ.',
    '---',
    '',
    '# Phong cách thiết kế hình ảnh Facebook TOPCOM',
    '',
    '> **Nguyên tắc cốt lõi:** CHỈ học ngôn ngữ thị giác (màu sắc, ánh sáng, bố cục, typography, đồ họa nền). KHÔNG sao chép tên xe, giá bán, ngày tháng hay chữ khuyến mãi cố định từ ảnh mẫu.',
    '',
    '## Tổng quan thẩm mỹ',
    `- **Tóm tắt:** ${s.summary || '—'}`,
    `- **Ánh sáng & Mood:** ${s.lightingMood || '—'}`,
    `- **Chất liệu / Bối cảnh nền:** ${s.backgroundStyle || '—'}`,
    `- **Phong cách Typography:** ${s.typographyStyle || '—'}`,
    '',
    '## Bảng màu chủ đạo',
    bullets(s.colorPalette),
    '',
    '## Bố cục & khoảng trống',
    bullets(s.composition),
    '',
    '## Yếu tố đồ họa đặc trưng',
    bullets(s.graphicElements),
    '',
    '## Nên giữ',
    bullets(s.doRules),
    '',
    '## Cần tránh',
    bullets(s.dontRules),
    '',
  ].join('\n');
}

const IMAGE_BRIEF_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['artDirection', 'template', 'ratio', 'headline', 'subline', 'handwritingLine', 'benefits', 'promptWithText', 'promptNoText'],
  properties: {
    artDirection: { type: 'string' },
    template: { type: 'string', enum: ['product', 'promo', 'service', 'handover', 'editorial'] },
    ratio: { type: 'string', enum: ['4:5', '1:1', '4:3', '9:16'] },
    headline: { type: 'string' },
    subline: { type: 'string' },
    handwritingLine: { type: 'string' },
    benefits: { type: 'array', items: { type: 'string' } },
    promptWithText: { type: 'string' },
    promptNoText: { type: 'string' },
  },
};

const FACEBOOK_PACK_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['variants'],
  properties: {
    variants: {
      type: 'array',
      items: {
        type: 'object',
        additionalProperties: false,
        required: ['angle', 'headline', 'body', 'hashtags', 'altHeadlines'],
        properties: {
          angle: { type: 'string' },
          headline: { type: 'string' },
          body: { type: 'string' },
          hashtags: { type: 'string' },
          altHeadlines: { type: 'array', items: { type: 'string' } },
        },
      },
    },
  },
};

function parseAiJson(raw) {
  const s = String(raw || '').trim();
  const fenced = s.replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '').trim();
  try { return JSON.parse(fenced); } catch {}
  const first = fenced.indexOf('{');
  const last = fenced.lastIndexOf('}');
  if (first >= 0 && last > first) return JSON.parse(fenced.slice(first, last + 1));
  throw Error('AI không trả đúng định dạng JSON, vui lòng thử lại');
}

function normalizeDigits(str) {
  return String(str || '').replace(/[.,\s]/g, '').toLowerCase();
}

export function checkCompliance(variants, confirmedOffer, product) {
  const hasOffer = Boolean(String(confirmedOffer || '').trim());
  const allowedText = normalizeDigits([confirmedOffer || '', product?.price_text || ''].join(' '));
  return (Array.isArray(variants) ? variants : []).map(v => {
    const warnings = [];
    if (!hasOffer) {
      const combined = `${v.headline || ''}\n${v.body || ''}`;
      const match = combined.match(PROMO_CLAIM_RE);
      if (match) {
        const hit = match[0].trim();
        const digits = (hit.match(/\d[\d.,]*/) || [''])[0];
        const normDigits = normalizeDigits(digits);
        const allowedPrice = normDigits && allowedText.includes(normDigits);
        if (!allowedPrice) {
          warnings.push(`Phát hiện nội dung giá/ưu đãi chưa được xác nhận: "${hit}". Kiểm tra lại trước khi đăng.`);
        }
      }
    }
    return { ...v, warnings };
  });
}

function buildShowroomFooter(showroom) {
  if (!showroom) return '';
  const lines = [];
  if (showroom.name) lines.push(`🏍️ ${showroom.name}`);
  if (showroom.address) lines.push(`📍 Địa chỉ: ${showroom.address}`);
  if (showroom.hotline) lines.push(`☎️ Hotline: ${showroom.hotline}`);
  if (showroom.zalo) lines.push(`📱 Zalo/CSKH: ${showroom.zalo}`);
  return lines.join('\n');
}

function slugId(input) {
  return createHash('sha1').update(String(input || '')).digest('hex').slice(0, 16);
}

function safeJson(raw, fallback) {
  try { return JSON.parse(raw || ''); } catch { return fallback; }
}

export function createFacebookStudio({
  local,
  sourcePath,
  writable = false,
  dir,
  getLocalConnection,
  runTextEngine,
  cliModel = 'gemini-helium-medium',
  fetcher = fetch,
  generateImageFn = null,
  getSeoDesignStyle = null,
  allowLoopback = false,
}) {
  local.exec(`
CREATE TABLE IF NOT EXISTS fb_sources(
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  label TEXT NOT NULL,
  url TEXT NOT NULL UNIQUE,
  config_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'pending',
  last_scanned_at TEXT,
  last_error TEXT,
  stats_json TEXT NOT NULL DEFAULT '{}',
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fb_catalog(
  id TEXT PRIMARY KEY,
  source_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  name TEXT NOT NULL,
  brand TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  price_text TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT '',
  url TEXT NOT NULL,
  image_url TEXT NOT NULL DEFAULT '',
  raw_json TEXT NOT NULL DEFAULT '{}',
  updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_fb_catalog_src_url ON fb_catalog(source_id, url);
CREATE TABLE IF NOT EXISTS fb_showrooms(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  region TEXT NOT NULL DEFAULT 'Hà Nội',
  address TEXT NOT NULL DEFAULT '',
  hotline TEXT NOT NULL DEFAULT '',
  zalo TEXT NOT NULL DEFAULT '',
  page_url TEXT NOT NULL DEFAULT '',
  hashtags TEXT NOT NULL DEFAULT '',
  locked INTEGER NOT NULL DEFAULT 1,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fb_samples(
  id TEXT PRIMARY KEY,
  source_id TEXT,
  showroom_id TEXT,
  title TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL,
  format TEXT NOT NULL DEFAULT 'post',
  origin TEXT NOT NULL DEFAULT 'manual_import',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fb_style_guide(
  id TEXT PRIMARY KEY,
  guide_json TEXT NOT NULL,
  samples_count INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fb_design_samples(
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL DEFAULT '',
  file TEXT NOT NULL UNIQUE,
  mime TEXT NOT NULL DEFAULT 'image/png',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fb_design_style(
  id TEXT PRIMARY KEY,
  style_json TEXT NOT NULL,
  samples_count INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);`);

  const nowIso = () => new Date().toISOString();

  // Seed default TOPCOM showrooms and initial public Facebook source once.
  if (local.prepare('SELECT count(*) n FROM fb_showrooms').get().n === 0) {
    const t = nowIso();
    const ins = local.prepare('INSERT INTO fb_showrooms(id,name,region,address,hotline,zalo,page_url,hashtags,locked,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)');
    ins.run('topcom-tayson', 'Piaggio Topcom Tây Sơn', 'Hà Nội', '310 Tây Sơn, Đống Đa, Hà Nội', '093 453 51 88', '', 'https://www.facebook.com/piaggio.topcom.tayson', '#PiaggioTopcomTaySon #PiaggioVN #Vespa', 1, t);
    ins.run('topcom-leduan', 'Topcom 231 Lê Duẩn', 'Hà Nội', '231 Lê Duẩn, Nguyễn Du, Hai Bà Trưng, Hà Nội', '1900.88.68.68', '0936.125.488', '', '#TOPCOM231LeDuan #Piaggio #Vespa', 1, t);
  }
  if (local.prepare('SELECT count(*) n FROM fb_sources').get().n === 0) {
    local.prepare('INSERT INTO fb_sources(id,kind,label,url,config_json,status,last_scanned_at,last_error,stats_json,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)')
      .run('src-fb-tayson', 'facebook_page', 'Piaggio Topcom Tây Sơn', 'https://www.facebook.com/piaggio.topcom.tayson', '{}', 'pending', null, null, '{}', nowIso());
  }

  function logUsage(session, model, usage) {
    const u = usage || {};
    local.prepare('INSERT INTO usage VALUES(?,?,?,?,?,?,?)').run(
      randomUUID(),
      session,
      model || null,
      u.prompt_tokens ?? u.input_tokens ?? u.input ?? null,
      u.completion_tokens ?? u.output_tokens ?? u.output ?? null,
      u.cache_read_tokens ?? u.prompt_tokens_details?.cached_tokens ?? u.cached ?? null,
      nowIso()
    );
  }

  function mapSource(r) {
    return r ? { ...r, config: safeJson(r.config_json, {}), stats: safeJson(r.stats_json, {}) } : null;
  }

  function voiceSkillFilePath() {
    return join(dir, VOICE_SKILL_REL);
  }

  function getStyleGuide() {
    const row = local.prepare("SELECT guide_json, samples_count, updated_at FROM fb_style_guide WHERE id='default'").get();
    if (!row) return null;
    const guide = safeJson(row.guide_json, null);
    if (!guide) return null;
    const sf = voiceSkillFilePath();
    const skillMarkdown = existsSync(sf) ? readFileSync(sf, 'utf8') : formatStyleGuideSkillMd(guide);
    return {
      ...guide,
      samplesCount: row.samples_count,
      updatedAt: row.updated_at,
      skillName: VOICE_SKILL_NAME,
      skillPath: VOICE_SKILL_REL,
      skillMarkdown,
    };
  }

  function ensureConnectedWordpressSource() {
    if (typeof getLocalConnection !== 'function') return null;
    const wp = getLocalConnection('wordpress');
    if (!wp?.secret?.site_url || wp.status !== 'active') return null;
    try {
      const u = assertSafeExternalUrl(wp.secret.site_url, { allowLoopback });
      const normalized = u.origin + u.pathname.replace(/\/+$/, '');
      const existing = local.prepare("SELECT id,url FROM fb_sources WHERE id='src-wp-connected' OR url=?").get(normalized);
      if (existing) return existing.id;
      const label = wp.meta?.user ? `WordPress (${u.hostname})` : `WordPress ${u.hostname}`;
      local.prepare(`
        INSERT INTO fb_sources(id,kind,label,url,config_json,status,updated_at)
        VALUES(?,?,?,?,?,?,?)
      `).run('src-wp-connected', 'wordpress', label.slice(0, 120), normalized, '{}', 'pending', nowIso());
      return 'src-wp-connected';
    } catch {
      return null;
    }
  }

  function designSkillFilePath() {
    return join(dir, DESIGN_SKILL_REL);
  }

  function getDesignStyle() {
    const row = local.prepare("SELECT style_json, samples_count, updated_at FROM fb_design_style WHERE id='default'").get();
    if (!row) return null;
    const style = safeJson(row.style_json, null);
    if (!style) return null;
    const sf = designSkillFilePath();
    const skillMarkdown = existsSync(sf) ? readFileSync(sf, 'utf8') : formatDesignStyleSkillMd(style);
    return {
      ...style,
      samplesCount: row.samples_count,
      updatedAt: row.updated_at,
      skillName: DESIGN_SKILL_NAME,
      skillPath: DESIGN_SKILL_REL,
      skillMarkdown,
    };
  }

  function getDesignSamples() {
    return local.prepare('SELECT id,label,file,mime,created_at FROM fb_design_samples ORDER BY created_at DESC').all()
      .map(r => ({ ...r, url: '/design-samples/' + encodeURIComponent(r.file) }));
  }

  function getBrandLogoFilePath({ rasterOnly = false } = {}) {
    const folder = join(dir, 'data/brand');
    if (!existsSync(folder)) return null;
    const exts = rasterOnly ? ['png', 'jpg', 'jpeg', 'webp'] : ['png', 'jpg', 'jpeg', 'webp', 'svg'];
    for (const ext of exts) {
      const p = join(folder, 'logo.' + ext);
      if (existsSync(p)) return { path: p, file: 'logo.' + ext, ext, mime: ext === 'svg' ? 'image/svg+xml' : (ext === 'jpg' || ext === 'jpeg' ? 'image/jpeg' : 'image/' + ext) };
    }
    return null;
  }

  function readActiveDnaCompany() {
    if (!sourcePath || !existsSync(sourcePath)) return { bizId: null, rowId: null, dna: {}, company: {} };
    const db = new DatabaseSync(sourcePath, { readOnly: true });
    try {
      const row = db.prepare("SELECT id, biz_id, data FROM dna_profile WHERE status='active' ORDER BY version DESC LIMIT 1").get();
      if (!row) return { bizId: null, rowId: null, dna: {}, company: {} };
      const dna = safeJson(row.data, {}) || {};
      const company = (dna.company && typeof dna.company === 'object') ? dna.company : {};
      return { bizId: row.biz_id, rowId: row.id, dna, company };
    } finally {
      try { db.close(); } catch {}
    }
  }

  function writeActiveDnaCompany(patch = {}) {
    if (!writable || !sourcePath || !existsSync(sourcePath)) throw Error('Chưa có cơ sở dữ liệu DNA để lưu');
    const db = new DatabaseSync(sourcePath);
    try {
      const row = db.prepare("SELECT id, data FROM dna_profile WHERE status='active' ORDER BY version DESC LIMIT 1").get();
      if (!row) throw Error('Không tìm thấy hồ sơ DNA đang hoạt động');
      const dna = safeJson(row.data, {}) || {};
      dna.company = (dna.company && typeof dna.company === 'object') ? { ...dna.company } : {};
      for (const [k, v] of Object.entries(patch)) {
        if (v === undefined) continue;
        dna.company[k] = v;
      }
      const now = nowIso();
      db.prepare('UPDATE dna_profile SET data=?, updated_at=? WHERE id=?').run(JSON.stringify(dna, null, 2), now, row.id);
      return dna.company;
    } finally {
      try { db.close(); } catch {}
    }
  }

  function getBrandProfile() {
    const { company } = readActiveDnaCompany();
    const logo = getBrandLogoFilePath({ rasterOnly: false });
    const raster = getBrandLogoFilePath({ rasterOnly: true });
    const logoUrl = logo ? (`/brand/${logo.file}`) : (String(company.logo_url || '').trim() || '');
    return {
      brand: String(company.brand || company.name || 'TOPCOM').trim(),
      slogan: String(company.slogan || '').trim(),
      hotline: String(company.hotline || '').trim(),
      zalo: String(company.zalo || '').trim(),
      email: String(company.email || '').trim(),
      address: String(company.address || '').trim(),
      website: String(company.website || '').trim(),
      fanpage: String(company.fanpage || '').trim(),
      logoFile: logo?.file || '',
      logoMime: logo?.mime || '',
      logoIsRaster: Boolean(raster),
      logoUrl,
    };
  }

  function saveBrandProfile(body = {}) {
    const clean = (val, max = 240) => String(val ?? '').trim().slice(0, max);
    const website = clean(body.website, 300);
    const fanpage = clean(body.fanpage, 300);
    if (website && /^https?:/i.test(website)) assertSafeExternalUrl(website, { allowLoopback });
    if (fanpage && /^https?:/i.test(fanpage)) assertSafeExternalUrl(fanpage, { allowLoopback });
    writeActiveDnaCompany({
      brand: clean(body.brand, 120) || 'TOPCOM',
      slogan: clean(body.slogan, 200),
      hotline: clean(body.hotline, 80),
      zalo: clean(body.zalo, 80),
      email: clean(body.email, 120),
      address: clean(body.address, 260),
      website,
      fanpage,
    });
    return getBrandProfile();
  }

  function saveLogoBuffer(buf, mime) {
    if (!buf.length || buf.length > MAX_PROXY_BYTES) throw Error('Logo phải nhỏ hơn 5 MB');
    const folder = join(dir, 'data/brand');
    mkdirSync(folder, { recursive: true });
    for (const oldExt of ['png', 'jpg', 'jpeg', 'webp', 'svg']) {
      const p = join(folder, 'logo.' + oldExt);
      try { if (existsSync(p)) rmSync(p, { force: true }); } catch {}
    }
    const ext = mime.includes('svg') ? 'svg' : mime.includes('png') ? 'png' : mime.includes('webp') ? 'webp' : 'jpg';
    const file = 'logo.' + ext;
    writeFileSync(join(folder, file), buf);
    writeActiveDnaCompany({ logo_url: '/brand/' + file });
    return getBrandProfile();
  }

  function uploadBrandLogo({ dataUrl = '' } = {}) {
    const dm = String(dataUrl || '').match(/^data:(image\/(?:png|jpeg|jpg|webp|svg\+xml));base64,([A-Za-z0-9+/=\s]+)$/i);
    if (!dm) throw Error('Chỉ hỗ trợ ảnh logo PNG, JPG, WebP hoặc SVG');
    const mime = dm[1].toLowerCase() === 'image/jpg' ? 'image/jpeg' : dm[1].toLowerCase();
    const buf = Buffer.from(dm[2].replace(/\s+/g, ''), 'base64');
    return saveLogoBuffer(buf, mime);
  }

  function deleteBrandLogo() {
    const folder = join(dir, 'data/brand');
    for (const ext of ['png', 'jpg', 'jpeg', 'webp', 'svg']) {
      const p = join(folder, 'logo.' + ext);
      try { if (existsSync(p)) rmSync(p, { force: true }); } catch {}
    }
    writeActiveDnaCompany({ logo_url: '' });
    return getBrandProfile();
  }

  async function scanBrandLogoFromUrl({ url = '' } = {}) {
    let target = String(url || '').trim();
    if (!target) {
      const wp = typeof getLocalConnection === 'function' ? getLocalConnection('wordpress') : null;
      const prof = getBrandProfile();
      const src = local.prepare("SELECT url FROM fb_sources WHERE kind IN ('wordpress','website') ORDER BY updated_at DESC LIMIT 1").get();
      target = wp?.secret?.site_url || prof.website || src?.url || '';
    }
    if (!target) throw Error('Chưa có URL website để quét logo. Hãy nhập link hoặc kết nối WordPress.');
    if (!/^https?:\/\//i.test(target)) target = 'https://' + target;
    const u = assertSafeExternalUrl(target, { allowLoopback });
    const base = u.origin + u.pathname.replace(/\/+$/, '');
    const headers = { 'User-Agent': 'TOPCOM-AI-Leader/1.0' };
    const candidates = [];

    const rootInfo = await fetchJsonSafe(`${base}/wp-json`, headers, 6000);
    if (rootInfo?.site_logo) {
      const media = await fetchJsonSafe(`${base}/wp-json/wp/v2/media/${encodeURIComponent(rootInfo.site_logo)}`, headers, 6000);
      if (media?.source_url) candidates.push(media.source_url);
    }
    if (rootInfo?.site_icon_url) candidates.push(rootInfo.site_icon_url);

    try {
      const res = await fetcher(u.href, { headers, signal: AbortSignal.timeout(SCAN_TIMEOUT_MS), redirect: 'follow' });
      if (res.ok) {
        const html = await res.text();
        const customLogoMatch = html.match(/<img[^>]*class=["'][^"']*custom-logo[^"']*["'][^>]*src=["']([^"']+)["']|<img[^>]*src=["']([^"']+)["'][^>]*class=["'][^"']*custom-logo[^"']*["']/i);
        if (customLogoMatch) candidates.push(customLogoMatch[1] || customLogoMatch[2]);
        for (const m of html.matchAll(/<img[^>]*src=["']([^"']*logo[^"']*)["'][^>]*>/gi)) candidates.push(m[1]);
        for (const m of html.matchAll(/<script[^>]+type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi)) {
          try {
            const j = JSON.parse(m[1].trim());
            const items = Array.isArray(j) ? j : (Array.isArray(j?.['@graph']) ? j['@graph'] : [j]);
            for (const it of items) {
              if (typeof it?.logo === 'string') candidates.push(it.logo);
              else if (typeof it?.logo?.url === 'string') candidates.push(it.logo.url);
            }
          } catch {}
        }
        const apple = html.match(/<link[^>]+rel=["'][^"']*apple-touch-icon[^"']*["'][^>]+href=["']([^"']+)["']/i);
        if (apple?.[1]) candidates.push(apple[1]);
        const og = parseMetaTag(html, 'property', 'og:image');
        if (og) candidates.push(og);
      }
    } catch {}

    const seen = new Set();
    for (const raw of candidates) {
      let abs;
      try { abs = new URL(decodeEntities(String(raw || '').trim()), u.origin).href; } catch { continue; }
      if (seen.has(abs)) continue;
      seen.add(abs);
      try {
        assertSafeExternalUrl(abs, { allowLoopback });
        const imgRes = await fetcher(abs, { headers, signal: AbortSignal.timeout(10000), redirect: 'follow' });
        if (!imgRes.ok) continue;
        const ct = String(imgRes.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
        if (!/^image\/(png|jpeg|jpg|webp|svg\+xml)$/i.test(ct)) continue;
        const buf = Buffer.from(await imgRes.arrayBuffer());
        if (!buf.length || buf.length > MAX_PROXY_BYTES) continue;
        const profile = saveLogoBuffer(buf, ct);
        return { profile, sourceUrl: abs };
      } catch {}
    }
    throw Error('Không tìm thấy file logo hợp lệ trên website. Anh có thể tự tải file logo PNG/JPG lên.');
  }

  function getState() {
    ensureConnectedWordpressSource();
    const sources = local.prepare('SELECT id,kind,label,url,config_json,status,last_scanned_at,last_error,stats_json,updated_at FROM fb_sources ORDER BY updated_at DESC').all().map(mapSource);
    const showrooms = local.prepare('SELECT id,name,region,address,hotline,zalo,page_url,hashtags,locked,updated_at FROM fb_showrooms ORDER BY name').all().map(r => ({ ...r, locked: Boolean(r.locked) }));
    const catalog = local.prepare("SELECT id,source_id,kind,name,brand,category,price_text,summary,url,image_url,updated_at FROM fb_catalog ORDER BY CASE kind WHEN 'product' THEN 0 WHEN 'service' THEN 1 WHEN 'page' THEN 2 ELSE 3 END, updated_at DESC LIMIT 2000").all();
    const samples = local.prepare('SELECT id,source_id,showroom_id,title,body,format,origin,created_at FROM fb_samples ORDER BY created_at DESC LIMIT 60').all();
    const designSamples = getDesignSamples();
    const counts = {
      products: local.prepare("SELECT count(*) n FROM fb_catalog WHERE kind='product'").get().n,
      pages: local.prepare("SELECT count(*) n FROM fb_catalog WHERE kind='page'").get().n,
      posts: local.prepare("SELECT count(*) n FROM fb_catalog WHERE kind='post'").get().n,
      samples: local.prepare('SELECT count(*) n FROM fb_samples').get().n,
      designSamples: designSamples.length,
    };
    return { sources, showrooms, catalog, samples, designSamples, counts, styleGuide: getStyleGuide(), designStyle: getDesignStyle(), brand: getBrandProfile(), categories: FB_CATEGORIES };
  }

  function getBriefSummary() {
    const showrooms = local.prepare('SELECT id,name,region,address,hotline,page_url FROM fb_showrooms ORDER BY name').all();
    const productsCount = local.prepare("SELECT count(*) n FROM fb_catalog WHERE kind='product'").get().n;
    const samplesCount = local.prepare('SELECT count(*) n FROM fb_samples').get().n;
    const sg = getStyleGuide();
    return {
      showrooms,
      catalogCount: local.prepare('SELECT count(*) n FROM fb_catalog').get().n,
      productsCount,
      fbSamplesCount: samplesCount,
      hasStyleGuide: Boolean(sg),
      styleSummary: sg?.summary || null,
    };
  }

  function upsertCatalogItem(sourceId, item) {
    const now = nowIso();
    const url = String(item.url || '').trim();
    const name = String(item.name || '').trim().slice(0, 240);
    if (!url || !name) return;
    local.prepare(`
      INSERT INTO fb_catalog(id,source_id,kind,name,brand,category,price_text,summary,url,image_url,raw_json,updated_at)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(source_id, url) DO UPDATE SET
        kind=excluded.kind,
        name=excluded.name,
        brand=excluded.brand,
        category=excluded.category,
        price_text=excluded.price_text,
        summary=excluded.summary,
        image_url=excluded.image_url,
        raw_json=excluded.raw_json,
        updated_at=excluded.updated_at
    `).run(
      'cat-' + slugId(sourceId + '|' + url),
      sourceId,
      item.kind || 'page',
      name,
      String(item.brand || '').slice(0, 80),
      String(item.category || '').slice(0, 120),
      String(item.price_text || '').slice(0, 120),
      String(item.summary || '').slice(0, 1200),
      url.slice(0, 500),
      String(item.image_url || '').slice(0, 500),
      JSON.stringify(item.raw || {}).slice(0, 4000),
      now
    );
  }

  function mirrorToKnowledgeAndDna({ source, siteName, siteDescription, pages, products }) {
    if (!writable || !sourcePath || !existsSync(sourcePath)) return;
    let db;
    try {
      db = new DatabaseSync(sourcePath);
      const now = nowIso();
      const bizRow = db.prepare("SELECT id,biz_id,data FROM dna_profile WHERE status='active' ORDER BY version DESC LIMIT 1").get();
      if (!bizRow) return;
      const bizId = bizRow.biz_id;

      // Mirror scanned pages into knowledge_doc only under source='wp_scan' (never overwrite manual docs).
      const hasKdoc = db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='knowledge_doc'").get();
      if (hasKdoc) {
        const upDoc = db.prepare(`
          INSERT INTO knowledge_doc(id,biz_id,title,kind,source,tags,body,status,created_at,updated_at)
          VALUES(?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(id) DO UPDATE SET
            title=excluded.title,
            body=excluded.body,
            updated_at=excluded.updated_at
          WHERE knowledge_doc.source='wp_scan'
        `);
        for (const p of pages.slice(0, 12)) {
          if (!p.summary || p.summary.length < 20) continue;
          upDoc.run(
            'wp-' + source.id + '-' + slugId(p.url),
            bizId,
            p.name.slice(0, 180),
            'company',
            'wp_scan',
            JSON.stringify(['wp_scan', source.kind]),
            `${p.name}\nNguồn: ${p.url}\n\n${p.summary}`,
            'processed',
            now,
            now
          );
        }
        if (siteName || siteDescription) {
          upDoc.run(
            'wp-' + source.id + '-site-info',
            bizId,
            `Tổng quan website: ${siteName || source.label}`.slice(0, 180),
            'company',
            'wp_scan',
            JSON.stringify(['wp_scan', 'overview']),
            `${siteName || source.label}\nURL: ${source.url}\n\n${siteDescription || ''}`.trim(),
            'processed',
            now,
            now
          );
        }
      }

      // Gently enrich active DNA ONLY for empty fields so user-edited brand rules are never overwritten.
      const dna = safeJson(bizRow.data, null);
      if (dna && typeof dna === 'object') {
        let changed = false;
        dna.company = dna.company && typeof dna.company === 'object' ? dna.company : {};
        if (!dna.company.website && source.url) {
          dna.company.website = source.url;
          changed = true;
        }
        if (!dna.positioning && siteDescription) {
          dna.positioning = siteDescription.slice(0, 400);
          changed = true;
        }
        if ((!Array.isArray(dna.products) || dna.products.length === 0) && products.length > 0) {
          dna.products = products.slice(0, 30).map(p => ({
            name: p.name,
            summary: p.summary.slice(0, 260),
            link: p.url,
            image_url: p.image_url || '',
          }));
          changed = true;
        }
        if (changed) {
          db.prepare('UPDATE dna_profile SET data=?, updated_at=? WHERE id=?').run(JSON.stringify(dna, null, 2), now, bizRow.id);
        }
      }
    } catch {
      // Non-fatal mirror error; fb_catalog remains authoritative for the scanner.
    } finally {
      try { db?.close(); } catch {}
    }
  }

  async function fetchJsonSafe(url, headers, timeoutMs = SCAN_TIMEOUT_MS) {
    try {
      const res = await fetcher(url, { headers, signal: AbortSignal.timeout(timeoutMs), redirect: 'follow' });
      if (!res.ok) return null;
      const ct = String(res.headers.get('content-type') || '').toLowerCase();
      if (ct.includes('html')) return null;
      return await res.json();
    } catch {
      return null;
    }
  }

  async function fetchPagedJson(buildUrl, headers, maxPages = 20) {
    const all = [];
    let totalPages = maxPages;
    for (let page = 1; page <= totalPages; page++) {
      try {
        const res = await fetcher(buildUrl(page), { headers, signal: AbortSignal.timeout(SCAN_TIMEOUT_MS), redirect: 'follow' });
        if (!res.ok) break;
        const ct = String(res.headers.get('content-type') || '').toLowerCase();
        if (ct.includes('html')) break;
        const headerTotal = Number(res.headers.get('x-wp-totalpages'));
        if (Number.isInteger(headerTotal) && headerTotal > 0) {
          totalPages = Math.min(maxPages, headerTotal);
        }
        const items = await res.json();
        if (!Array.isArray(items) || items.length === 0) break;
        all.push(...items);
        if (items.length < 100 || page >= totalPages) break;
      } catch {
        break;
      }
    }
    return all;
  }

  async function scanWordpressSource(source, { authHeader = null } = {}) {
    const u = assertSafeExternalUrl(source.url, { allowLoopback });
    const base = u.origin + u.pathname.replace(/\/+$/, '');
    const headers = { 'User-Agent': 'TOPCOM-AI-Leader/1.0', ...(authHeader ? { authorization: authHeader } : {}) };
    const products = [];
    const pages = [];
    const posts = [];

    // Keep /wp-json probe short so slow sites never block product REST scanning.
    const rootInfo = await fetchJsonSafe(`${base}/wp-json`, headers, 5000);
    const siteName = stripHtml(rootInfo?.name || '');
    const siteDescription = stripHtml(rootInfo?.description || '');

    // 1. Authenticated WooCommerce v3 REST API (best source: full catalog, real prices, categories & image URLs).
    if (authHeader) {
      const wcV3 = await fetchPagedJson(p => `${base}/wp-json/wc/v3/products?per_page=100&page=${p}&status=publish`, headers, 20);
      for (const p of wcV3) {
        const name = stripHtml(p?.name);
        const url = String(p?.permalink || '').trim();
        if (!name || !url) continue;
        const summary = stripHtml(p?.short_description || p?.description || '').slice(0, 1000);
        const category = Array.isArray(p?.categories) ? p.categories.map(c => stripHtml(c?.name)).filter(Boolean).join(', ') : '';
        const item = {
          kind: 'product',
          name,
          brand: detectBrand(`${name} ${category}`),
          category,
          price_text: formatWcV3Price(p),
          summary,
          url,
          image_url: extractFeaturedImage(p, u.origin),
          raw: { id: p.id, sku: p.sku || '', api: 'wc/v3' },
        };
        products.push(item);
        upsertCatalogItem(source.id, item);
      }
    }

    // 2. Public WooCommerce Store API (stores info & image link only).
    if (products.length === 0) {
      const wcProducts = await fetchPagedJson(p => `${base}/wp-json/wc/store/v1/products?per_page=100&page=${p}`, headers, 20);
      for (const p of wcProducts) {
        const name = stripHtml(p?.name);
        const url = String(p?.permalink || '').trim();
        if (!name || !url) continue;
        const summary = stripHtml(p?.short_description || p?.description || '').slice(0, 1000);
        const category = Array.isArray(p?.categories) ? p.categories.map(c => stripHtml(c?.name)).filter(Boolean).join(', ') : '';
        const item = {
          kind: 'product',
          name,
          brand: detectBrand(`${name} ${category}`),
          category,
          price_text: formatWcPrice(p?.prices),
          summary,
          url,
          image_url: extractFeaturedImage(p, u.origin),
          raw: { id: p.id, sku: p.sku || '', api: 'wc/store' },
        };
        products.push(item);
        upsertCatalogItem(source.id, item);
      }
    }

    // 3. Fallback: product-like custom post types via wp/v2 (works even when /wp-json root times out).
    if (products.length === 0) {
      const bases = new Set(['product']);
      const types = await fetchJsonSafe(`${base}/wp-json/wp/v2/types`, headers, 8000);
      if (types && typeof types === 'object') {
        for (const [slug, meta] of Object.entries(types)) {
          if (PRODUCT_CPT_RE.test(slug) && meta?.rest_base) bases.add(String(meta.rest_base));
        }
      }
      for (const restBase of bases) {
        if (!/^[a-z0-9_-]+$/i.test(restBase)) continue;
        const items = await fetchPagedJson(p => `${base}/wp-json/wp/v2/${encodeURIComponent(restBase)}?per_page=100&page=${p}&_embed`, headers, 20);
        if (!items.length) continue;
        for (const it of items) {
          const name = stripHtml(it?.title?.rendered);
          const url = String(it?.link || '').trim();
          if (!name || !url) continue;
          const summary = stripHtml(it?.excerpt?.rendered || it?.content?.rendered || '').slice(0, 1000);
          const item = {
            kind: 'product',
            name,
            brand: detectBrand(`${name} ${summary}`),
            category: restBase,
            price_text: '',
            summary,
            url,
            image_url: extractFeaturedImage(it, u.origin),
            raw: { id: it.id, type: restBase, api: 'wp/v2' },
          };
          products.push(item);
          upsertCatalogItem(source.id, item);
        }
        if (products.length > 0) break;
      }
    }

    // 3. Pages (company info, showroom pages, service descriptions).
    const wpPages = await fetchPagedJson(p => `${base}/wp-json/wp/v2/pages?per_page=100&page=${p}&status=publish&_embed`, headers, 5);
    for (const p of wpPages) {
      const name = stripHtml(p?.title?.rendered);
      const url = String(p?.link || '').trim();
      if (!name || !url) continue;
      const summary = stripHtml(p?.excerpt?.rendered || p?.content?.rendered || '').slice(0, 1200);
      const item = { kind: 'page', name, brand: detectBrand(name), category: 'page', price_text: '', summary, url, image_url: extractFeaturedImage(p, u.origin), raw: { id: p.id } };
      pages.push(item);
      upsertCatalogItem(source.id, item);
    }

    // 4. Posts (news, promotions, guides).
    const wpPosts = await fetchPagedJson(p => `${base}/wp-json/wp/v2/posts?per_page=100&page=${p}&status=publish&_embed`, headers, 5);
    for (const p of wpPosts) {
      const name = stripHtml(p?.title?.rendered);
      const url = String(p?.link || '').trim();
      if (!name || !url) continue;
      const summary = stripHtml(p?.excerpt?.rendered || p?.content?.rendered || '').slice(0, 1000);
      const item = { kind: 'post', name, brand: detectBrand(`${name} ${summary}`), category: 'post', price_text: '', summary, url, image_url: extractFeaturedImage(p, u.origin), raw: { id: p.id, date: p.date_gmt || null } };
      posts.push(item);
      upsertCatalogItem(source.id, item);
    }

    // 5. Plain HTML fallback when REST API is absent (for generic website sources).
    let htmlFallback = false;
    if (!rootInfo && products.length === 0 && pages.length === 0 && posts.length === 0) {
      const res = await fetcher(u.href, { headers: { 'User-Agent': 'TOPCOM-AI-Leader/1.0' }, signal: AbortSignal.timeout(SCAN_TIMEOUT_MS), redirect: 'follow' });
      if (!res.ok) throw Error(`Không đọc được website (HTTP ${res.status})`);
      const html = await res.text();
      const titleMatch = html.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
      const title = stripHtml(titleMatch?.[1] || '') || parseMetaTag(html, 'property', 'og:title') || u.hostname;
      const desc = parseMetaTag(html, 'property', 'og:description') || parseMetaTag(html, 'name', 'description');
      const ogImg = parseMetaTag(html, 'property', 'og:image');
      const bodySnippet = stripHtml(html).slice(0, 1200);
      const pageItem = {
        kind: 'page',
        name: title.slice(0, 200),
        brand: detectBrand(`${title} ${desc}`),
        category: 'website',
        price_text: '',
        summary: (desc || bodySnippet).slice(0, 1200),
        url: u.href,
        image_url: /^https?:\/\//i.test(ogImg) ? ogImg : '',
        raw: { fallback: 'html' },
      };
      pages.push(pageItem);
      upsertCatalogItem(source.id, pageItem);
      htmlFallback = true;
    }

    mirrorToKnowledgeAndDna({ source, siteName: siteName || source.label, siteDescription, pages, products });

    const stats = { products: products.length, pages: pages.length, posts: posts.length, siteName: siteName || null, siteDescription: siteDescription || null, htmlFallback };
    const now = nowIso();
    local.prepare('UPDATE fb_sources SET status=?, last_scanned_at=?, last_error=NULL, stats_json=?, updated_at=? WHERE id=?')
      .run('active', now, JSON.stringify(stats), now, source.id);
    return { source: mapSource(local.prepare('SELECT * FROM fb_sources WHERE id=?').get(source.id)), stats };
  }

  async function scanFacebookPublicSource(source) {
    const u = assertSafeExternalUrl(source.url, { allowLoopback });
    const res = await fetcher(u.href, {
      headers: {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
        'Accept-Language': 'vi-VN,vi;q=0.9,en;q=0.8',
      },
      redirect: 'follow',
      signal: AbortSignal.timeout(SCAN_TIMEOUT_MS),
    });
    if (!res.ok) throw Error(`Facebook trả lỗi HTTP ${res.status}`);
    const html = await res.text();
    const titleMatch = html.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
    const publicTitle = parseMetaTag(html, 'property', 'og:title') || stripHtml(titleMatch?.[1] || '').replace(/\s*\|\s*Facebook\s*$/i, '').trim();
    const publicDescription = parseMetaTag(html, 'property', 'og:description') || parseMetaTag(html, 'name', 'description');
    const ld = parseJsonLdInfo(html);
    const introParts = [publicTitle, publicDescription || ld.description, ld.telephone ? `Hotline: ${ld.telephone}` : '', ld.address ? `Địa chỉ: ${ld.address}` : ''].filter(Boolean);
    const introText = introParts.join('\n').trim();
    let sampleSaved = false;
    if (introText.length >= 20) {
      local.prepare(`
        INSERT INTO fb_samples(id,source_id,showroom_id,title,body,format,origin,created_at)
        VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET title=excluded.title, body=excluded.body, created_at=excluded.created_at
      `).run('pub-' + source.id, source.id, null, (publicTitle || source.label).slice(0, 140), introText.slice(0, 2000), 'post', 'public_scan', nowIso());
      sampleSaved = true;
    }
    const stats = {
      publicTitle: publicTitle || null,
      publicDescription: (publicDescription || ld.description || '').slice(0, 400) || null,
      telephone: ld.telephone || null,
      address: ld.address || null,
      sampleSaved,
      note: 'Facebook giới hạn nội dung công khai khi chưa kết nối Meta API. Đã lấy thông tin giới thiệu công khai; hãy dán thêm 3–5 bài mẫu để Agent học chuẩn giọng văn.',
    };
    const now = nowIso();
    local.prepare('UPDATE fb_sources SET status=?, last_scanned_at=?, last_error=NULL, stats_json=?, updated_at=? WHERE id=?')
      .run('partial', now, JSON.stringify(stats), now, source.id);
    return { source: mapSource(local.prepare('SELECT * FROM fb_sources WHERE id=?').get(source.id)), stats };
  }

  async function scanSource(sourceId) {
    const row = local.prepare('SELECT * FROM fb_sources WHERE id=?').get(String(sourceId || ''));
    if (!row) throw Error('Không tìm thấy nguồn quét');
    try {
      if (row.kind === 'facebook_page') return await scanFacebookPublicSource(row);
      let authHeader = null;
      if (row.kind === 'wordpress' && typeof getLocalConnection === 'function') {
        const wp = getLocalConnection('wordpress');
        if (wp?.secret?.site_url && wp?.secret?.username && wp?.secret?.app_password) {
          try {
            const wpOrigin = new URL(wp.secret.site_url).origin;
            const srcOrigin = new URL(row.url).origin;
            if (wpOrigin === srcOrigin) {
              authHeader = 'Basic ' + Buffer.from(`${wp.secret.username}:${wp.secret.app_password}`).toString('base64');
            }
          } catch {}
        }
      }
      return await scanWordpressSource(row, { authHeader });
    } catch (e) {
      const now = nowIso();
      local.prepare('UPDATE fb_sources SET status=?, last_scanned_at=?, last_error=?, updated_at=? WHERE id=?')
        .run('error', now, e.message || 'Lỗi quét nguồn', now, row.id);
      throw e;
    }
  }

  async function syncConnectedWordpress(secret, meta) {
    if (!secret?.site_url) return null;
    const u = assertSafeExternalUrl(secret.site_url, { allowLoopback });
    const normalized = u.origin + u.pathname.replace(/\/+$/, '');
    const label = meta?.user ? `WordPress (${u.hostname})` : `WordPress ${u.hostname}`;
    const existing = local.prepare("SELECT id FROM fb_sources WHERE id='src-wp-connected' OR url=?").get(normalized);
    const id = existing?.id || 'src-wp-connected';
    const now = nowIso();
    local.prepare(`
      INSERT INTO fb_sources(id,kind,label,url,config_json,status,updated_at)
      VALUES(?,?,?,?,?,?,?)
      ON CONFLICT(id) DO UPDATE SET kind='wordpress', label=excluded.label, url=excluded.url, updated_at=excluded.updated_at
    `).run(id, 'wordpress', label.slice(0, 120), normalized, '{}', 'pending', now);
    return scanSource(id);
  }

  async function addSource({ kind, label, url }) {
    const k = String(kind || '').trim();
    if (!SOURCE_KINDS.has(k)) throw Error('Loại nguồn không hợp lệ');
    const u = assertSafeExternalUrl(url, { allowLoopback });
    const normalized = k === 'facebook_page' ? u.href.replace(/\/+$/, '') : (u.origin + u.pathname.replace(/\/+$/, ''));
    const cleanLabel = String(label || '').trim().slice(0, 120) || u.hostname;
    const existing = local.prepare('SELECT id FROM fb_sources WHERE url=?').get(normalized);
    const id = existing?.id || ('src-' + slugId(normalized));
    const now = nowIso();
    local.prepare(`
      INSERT INTO fb_sources(id,kind,label,url,config_json,status,updated_at)
      VALUES(?,?,?,?,?,?,?)
      ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, label=excluded.label, updated_at=excluded.updated_at
    `).run(id, k, cleanLabel, normalized, '{}', 'pending', now);
    let scan = null;
    let scanError = null;
    try { scan = await scanSource(id); } catch (e) { scanError = e.message; }
    return {
      source: mapSource(local.prepare('SELECT * FROM fb_sources WHERE id=?').get(id)),
      scan,
      ...(scanError ? { scanError } : {}),
    };
  }

  function deleteSource(id) {
    const sid = String(id || '');
    local.prepare('DELETE FROM fb_catalog WHERE source_id=?').run(sid);
    local.prepare('DELETE FROM fb_samples WHERE source_id=?').run(sid);
    local.prepare('DELETE FROM fb_sources WHERE id=?').run(sid);
    return { ok: true };
  }

  async function scanAllSources() {
    ensureConnectedWordpressSource();
    const sources = local.prepare('SELECT id,label,kind FROM fb_sources ORDER BY updated_at DESC').all();
    const results = [];
    for (const s of sources) {
      try {
        const r = await scanSource(s.id);
        results.push({ id: s.id, label: s.label, kind: s.kind, ok: true, status: r.source.status, stats: r.stats });
      } catch (e) {
        results.push({ id: s.id, label: s.label, kind: s.kind, ok: false, error: e.message });
      }
    }
    return { results, summary: { total: results.length, ok: results.filter(x => x.ok).length, failed: results.filter(x => !x.ok).length } };
  }

  function saveShowroom(body = {}) {
    const name = String(body.name || '').trim().slice(0, 120);
    if (!name) throw Error('Vui lòng nhập tên showroom');
    const id = String(body.id || '').trim().replace(/[^a-zA-Z0-9_-]/g, '') || ('sr-' + slugId(name + Date.now()));
    const region = body.region === 'Sài Gòn' ? 'Sài Gòn' : 'Hà Nội';
    const address = String(body.address || '').trim().slice(0, 260);
    const hotline = String(body.hotline || '').trim().slice(0, 80);
    const zalo = String(body.zalo || '').trim().slice(0, 80);
    const pageUrl = String(body.page_url || '').trim().slice(0, 300);
    if (pageUrl) assertSafeExternalUrl(pageUrl, { allowLoopback });
    const hashtags = String(body.hashtags || '').trim().slice(0, 240);
    const now = nowIso();
    local.prepare(`
      INSERT INTO fb_showrooms(id,name,region,address,hotline,zalo,page_url,hashtags,locked,updated_at)
      VALUES(?,?,?,?,?,?,?,?,1,?)
      ON CONFLICT(id) DO UPDATE SET
        name=excluded.name, region=excluded.region, address=excluded.address, hotline=excluded.hotline,
        zalo=excluded.zalo, page_url=excluded.page_url, hashtags=excluded.hashtags, locked=1, updated_at=excluded.updated_at
    `).run(id, name, region, address, hotline, zalo, pageUrl, hashtags, now);
    return local.prepare('SELECT * FROM fb_showrooms WHERE id=?').get(id);
  }

  function deleteShowroom(id) {
    const count = local.prepare('SELECT count(*) n FROM fb_showrooms').get().n;
    if (count <= 1) throw Error('Cần giữ lại ít nhất 1 showroom');
    local.prepare('DELETE FROM fb_showrooms WHERE id=?').run(String(id || ''));
    return { ok: true };
  }

  function importSamples({ text = '', files = [], showroomId = null, format = 'post' } = {}) {
    const fmt = SAMPLE_FORMATS.has(format) ? format : 'post';
    const collected = [];
    if (String(text || '').trim()) collected.push(...parseSampleImportText(text));
    if (Array.isArray(files)) {
      for (const f of files.slice(0, MAX_IMPORT_FILES)) {
        if (!f || typeof f.content !== 'string') continue;
        collected.push(...parseSampleImportText(f.content, f.name || ''));
      }
    }
    const seen = new Set();
    const parsed = [];
    for (const p of collected) {
      const key = String(p.body || '').replace(/\s+/g, ' ').trim().toLowerCase();
      if (!key || seen.has(key)) continue;
      seen.add(key);
      parsed.push(p);
      if (parsed.length >= 60) break;
    }
    if (!parsed.length) throw Error('Không tìm thấy bài mẫu hợp lệ (mỗi bài tối thiểu 20 ký tự)');
    const now = nowIso();
    const ins = local.prepare('INSERT INTO fb_samples(id,source_id,showroom_id,title,body,format,origin,created_at) VALUES(?,?,?,?,?,?,?,?)');
    const created = [];
    for (const p of parsed) {
      const id = 'smp-' + randomUUID().slice(0, 12);
      ins.run(id, null, showroomId || null, p.title || '', p.body, fmt, 'manual_import', now);
      created.push({ id, title: p.title, body: p.body, format: fmt, origin: 'manual_import', created_at: now });
    }
    return { count: created.length, items: created };
  }

  async function importSamplesFromUrls({ urls, showroomId = null, format = 'post' } = {}) {
    const fmt = SAMPLE_FORMATS.has(format) ? format : 'post';
    const rawList = Array.isArray(urls)
      ? urls
      : String(urls || '').split(/\r?\n/);
    const cleanList = [...new Set(rawList.map(x => String(x || '').trim()).filter(Boolean))].slice(0, MAX_IMPORT_URLS);
    if (!cleanList.length) throw Error('Vui lòng nhập ít nhất 1 link bài viết hợp lệ');

    const now = nowIso();
    const up = local.prepare(`
      INSERT INTO fb_samples(id,source_id,showroom_id,title,body,format,origin,created_at)
      VALUES(?,?,?,?,?,?,?,?)
      ON CONFLICT(id) DO UPDATE SET title=excluded.title, body=excluded.body, format=excluded.format, showroom_id=excluded.showroom_id, created_at=excluded.created_at
    `);
    const results = [];
    const items = [];
    for (const rawUrl of cleanList) {
      let safeUrl;
      try {
        safeUrl = assertSafeExternalUrl(rawUrl, { allowLoopback });
      } catch (e) {
        results.push({ url: rawUrl, ok: false, error: e.message });
        continue;
      }
      try {
        const res = await fetcher(safeUrl.href, {
          headers: {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
            'Accept-Language': 'vi-VN,vi;q=0.9,en;q=0.8',
          },
          redirect: 'follow',
          signal: AbortSignal.timeout(SCAN_TIMEOUT_MS),
        });
        if (!res.ok) {
          const needsLogin = isFacebookHost(safeUrl.hostname) && (res.status === 400 || res.status === 401 || res.status === 403);
          results.push({
            url: safeUrl.href,
            ok: false,
            status: res.status,
            ...(needsLogin ? { needsLogin: true, loginUrl: fbLoginUrlFor(safeUrl.href) } : {}),
            error: needsLogin
              ? `HTTP ${res.status}: Facebook chặn đọc tự động khi chưa đăng nhập. Hãy mở link để đăng nhập, copy nội dung rồi dán vào.`
              : `HTTP ${res.status}: trang chặn đọc tự động khi chưa đăng nhập (hãy copy nội dung hoặc tải file mẫu).`,
          });
          continue;
        }
        const html = await res.text();
        const meta = extractPublicPostMeta(html);
        const body = meta.text || '';
        const isLoginGate = /^(?:log\s*in(?:\s+or\s+sign\s+up)?|đăng nhập\b)/i.test(body) || /^(?:log\s*in|đăng nhập)\b/i.test(meta.title);
        if (body.length < 20 || isLoginGate) {
          const needsLogin = isFacebookHost(safeUrl.hostname);
          results.push({
            url: safeUrl.href,
            ok: false,
            status: res.status,
            ...(needsLogin ? { needsLogin: true, loginUrl: fbLoginUrlFor(safeUrl.href) } : {}),
            error: needsLogin
              ? 'Facebook yêu cầu đăng nhập để xem bài viết này. Hãy mở link để đăng nhập, copy nội dung rồi dán vào.'
              : 'Không đọc được nội dung bài viết công khai (có thể cần đăng nhập).',
          });
          continue;
        }
        const id = 'url-' + slugId(safeUrl.href);
        const title = meta.title || safeUrl.hostname;
        up.run(id, null, showroomId || null, title, body, fmt, 'public_scan', now);
        items.push({ id, title, body, format: fmt, origin: 'public_scan', created_at: now });
        results.push({ url: safeUrl.href, ok: true, status: res.status, title });
      } catch (e) {
        results.push({ url: safeUrl.href, ok: false, error: e.message || 'Không tải được link' });
      }
    }
    return { count: items.length, items, results };
  }

  function deleteSample(id) {
    local.prepare('DELETE FROM fb_samples WHERE id=?').run(String(id || ''));
    return { ok: true };
  }

  function uploadDesignSample({ name = '', dataUrl = '' } = {}) {
    const dm = String(dataUrl || '').match(/^data:(image\/(?:png|jpeg|jpg|webp));base64,([A-Za-z0-9+/=\s]+)$/i);
    if (!dm) throw Error('Chỉ chấp nhận ảnh PNG, JPG hoặc WebP');
    const buf = Buffer.from(dm[2].replace(/\s+/g, ''), 'base64');
    if (!buf.length || buf.length > MAX_PROXY_BYTES) throw Error('Kích thước ảnh vượt quá giới hạn 5 MB');
    const folder = join(dir, 'data/design-samples');
    mkdirSync(folder, { recursive: true });
    const hash = createHash('sha256').update(buf).digest('hex');
    const existingRows = local.prepare('SELECT id, label, file FROM fb_design_samples').all();
    for (const row of existingRows) {
      const p = join(folder, row.file);
      if (!existsSync(p)) continue;
      const existingHash = createHash('sha256').update(readFileSync(p)).digest('hex');
      if (existingHash === hash) {
        return { duplicate: true, skipped: true, id: row.id, label: row.label, file: row.file, url: '/design-samples/' + encodeURIComponent(row.file) };
      }
    }
    if (existingRows.length >= MAX_DESIGN_SAMPLES) throw Error(`Tối đa ${MAX_DESIGN_SAMPLES} ảnh mẫu thiết kế. Hãy xóa bớt ảnh cũ trước.`);
    const mime = dm[1].toLowerCase() === 'image/jpg' ? 'image/jpeg' : dm[1].toLowerCase();
    const ext = mime.includes('png') ? '.png' : mime.includes('webp') ? '.webp' : '.jpg';
    const file = randomUUID() + ext;
    writeFileSync(join(folder, file), buf);
    const id = 'ds-' + randomUUID().slice(0, 12);
    const label = String(name || 'Ảnh thiết kế mẫu').trim().slice(0, 120);
    const now = nowIso();
    local.prepare('INSERT INTO fb_design_samples(id,label,file,mime,created_at) VALUES(?,?,?,?,?)').run(id, label, file, mime, now);
    return { id, label, file, mime, url: '/design-samples/' + encodeURIComponent(file), created_at: now };
  }

  function deleteDesignSample(id) {
    const row = local.prepare('SELECT file FROM fb_design_samples WHERE id=?').get(String(id || ''));
    if (row?.file && /^[a-f0-9-]{36}\.(png|jpe?g|webp)$/i.test(row.file)) {
      const p = join(dir, 'data/design-samples', row.file);
      try { if (existsSync(p)) rmSync(p, { force: true }); } catch {}
    }
    local.prepare('DELETE FROM fb_design_samples WHERE id=?').run(String(id || ''));
    return { ok: true };
  }

  async function extractDesignStyle() {
    const rows = local.prepare('SELECT label, file FROM fb_design_samples ORDER BY created_at DESC LIMIT 20').all();
    if (!rows.length) throw Error('Chưa có ảnh thiết kế mẫu nào. Hãy tải lên 2–20 ảnh thiết kế cũ trước.');
    const folder = join(dir, 'data/design-samples');
    const imagePaths = rows.map(r => join(folder, r.file)).filter(p => existsSync(p));
    if (!imagePaths.length) throw Error('Không tìm thấy file ảnh thiết kế trên đĩa.');
    const prompt = [
      `Phân tích ${imagePaths.length} ảnh thiết kế mẫu đính kèm và đúc kết thành Style Guide / Skill thiết kế hình ảnh tái sử dụng cho đại lý TOPCOM.`,
      'QUY TẮC BẮT BUỘC:',
      '- Quan sát trung thực MÀU SẮC, ÁNH SÁNG, NỀN, BỐ CỤC, KIỂU CHỮ, KHOẢNG TRỐNG và ĐỒ HỌA thực tế của các ảnh mẫu đính kèm (đừng tự mặc định tông vàng tối nếu ảnh mẫu không phải vậy).',
      '- CHỈ học phong cách thị giác & quy tắc thiết kế. TUYỆT ĐỐI KHÔNG chép tên xe, giá bán, số tiền giảm, ngày tháng hay text khuyến mãi cụ thể.',
      '- CHỈ trả JSON hợp lệ đúng schema.',
    ].join('\n');
    const r = await runTextEngine([
      { role: 'system', content: 'Bạn là Art Director phân tích phong cách thiết kế từ ảnh mẫu để tạo Skill thị giác tái sử dụng. Chỉ trả JSON thuần khớp schema, không đọc file hay chạy lệnh.' },
      { role: 'user', content: prompt },
    ], undefined, undefined, { taskKey: 'fb_design', jsonSchema: DESIGN_STYLE_SCHEMA, images: imagePaths });
    logUsage('fb-design-style', r.model || cliModel, r.usage);
    const parsed = parseAiJson(r.text);
    const arr = (x, max = 6) => Array.isArray(x) ? x.slice(0, max).map(v => String(v || '').trim().slice(0, 220)).filter(Boolean) : [];
    const style = {
      summary: String(parsed?.summary || '').slice(0, 600),
      colorPalette: arr(parsed?.colorPalette, 8),
      lightingMood: String(parsed?.lightingMood || '').slice(0, 300),
      composition: arr(parsed?.composition, 6),
      typographyStyle: String(parsed?.typographyStyle || '').slice(0, 300),
      backgroundStyle: String(parsed?.backgroundStyle || '').slice(0, 300),
      graphicElements: arr(parsed?.graphicElements, 6),
      doRules: arr(parsed?.doRules, 6),
      dontRules: arr(parsed?.dontRules, 6),
    };
    const skillMarkdown = formatDesignStyleSkillMd(style);
    mkdirSync(join(dir, 'data/skills', DESIGN_SKILL_NAME), { recursive: true });
    writeFileSync(designSkillFilePath(), skillMarkdown, 'utf8');
    const now = nowIso();
    local.prepare('INSERT OR REPLACE INTO fb_design_style(id,style_json,samples_count,updated_at) VALUES(?,?,?,?)')
      .run('default', JSON.stringify(style), imagePaths.length, now);
    return { ...style, samplesCount: imagePaths.length, updatedAt: now, skillName: DESIGN_SKILL_NAME, skillPath: DESIGN_SKILL_REL, skillMarkdown };
  }

  async function extractStyleGuide() {
    const samples = local.prepare(`
      SELECT title, body, format, origin FROM fb_samples
      ORDER BY CASE origin WHEN 'meta_api' THEN 0 WHEN 'manual_import' THEN 1 ELSE 2 END, created_at DESC
      LIMIT 15
    `).all();
    if (!samples.length) {
      throw Error('Chưa có bài mẫu Facebook nào. Hãy dán bài mẫu, tải file (.txt/.md/.csv/.json) hoặc nhập link bài công khai trước.');
    }
    const packed = samples.map((s, i) => `[Mẫu ${i + 1} · ${s.format} · ${s.origin}]\n${String(s.body || '').slice(0, 1200)}`).join('\n\n---\n\n');
    const prompt = [
      'Phân tích các bài mẫu Facebook sau và đúc kết thành Style Guide / Skill viết bài tái sử dụng.',
      'QUY TẮC BẮT BUỘC:',
      '- CHỈ học: giọng văn, nhịp câu, cách dùng emoji, cấu trúc bố cục gồm những phần nào, bố cục/quy tắc viết tùy thuộc từng loại nội dung (contentTypeRules), mẫu Hook/CTA/Hashtag, quy tắc nên làm / cần tránh.',
      '- TUYỆT ĐỐI KHÔNG đưa tên xe cụ thể, giá bán, mức giảm, quà tặng, ngày tháng, địa chỉ showroom, hotline hay chép nguyên câu/nội dung cố định từ bài mẫu.',
      '- CHỈ trả JSON hợp lệ đúng cấu trúc schema.',
      '',
      packed,
    ].join('\n');
    const r = await runTextEngine([
      { role: 'system', content: 'Bạn là biên tập viên phân tích văn phong Facebook để tạo Skill tái sử dụng. Chỉ học văn phong, bố cục và quy tắc viết; tuyệt đối không cố định nội dung cụ thể. Chỉ trả JSON thuần.' },
      { role: 'user', content: prompt },
    ], undefined, undefined, { taskKey: 'fb_voice', jsonSchema: STYLE_GUIDE_SCHEMA });
    logUsage('fb-style-guide', r.model || cliModel, r.usage);
    const parsed = parseAiJson(r.text);
    const contentTypeRules = Array.isArray(parsed.contentTypeRules)
      ? parsed.contentTypeRules.slice(0, 8).map(item => ({
          type: String(item?.type || '').trim().slice(0, 80),
          layout: String(item?.layout || '').trim().slice(0, 260),
          rules: Array.isArray(item?.rules) ? item.rules.slice(0, 6).map(x => String(x || '').trim().slice(0, 200)).filter(Boolean) : [],
        })).filter(x => x.type || x.layout || x.rules.length)
      : [];
    const guide = {
      summary: String(parsed.summary || '').slice(0, 600),
      tone: String(parsed.tone || '').slice(0, 300),
      hookPatterns: Array.isArray(parsed.hookPatterns) ? parsed.hookPatterns.slice(0, 6).map(String) : [],
      emojiStyle: String(parsed.emojiStyle || '').slice(0, 240),
      structure: Array.isArray(parsed.structure) ? parsed.structure.slice(0, 6).map(String) : [],
      contentTypeRules,
      ctaPatterns: Array.isArray(parsed.ctaPatterns) ? parsed.ctaPatterns.slice(0, 6).map(String) : [],
      hashtagPatterns: Array.isArray(parsed.hashtagPatterns) ? parsed.hashtagPatterns.slice(0, 8).map(String) : [],
      doRules: Array.isArray(parsed.doRules) ? parsed.doRules.slice(0, 6).map(String) : [],
      dontRules: Array.isArray(parsed.dontRules) ? parsed.dontRules.slice(0, 6).map(String) : [],
    };
    const skillMarkdown = formatStyleGuideSkillMd(guide);
    const sf = voiceSkillFilePath();
    mkdirSync(join(dir, 'data/skills', VOICE_SKILL_NAME), { recursive: true });
    writeFileSync(sf, skillMarkdown, 'utf8');
    const now = nowIso();
    local.prepare('INSERT OR REPLACE INTO fb_style_guide(id,guide_json,samples_count,updated_at) VALUES(?,?,?,?)')
      .run('default', JSON.stringify(guide), samples.length, now);
    return {
      ...guide,
      samplesCount: samples.length,
      updatedAt: now,
      skillName: VOICE_SKILL_NAME,
      skillPath: VOICE_SKILL_REL,
      skillMarkdown,
    };
  }

  async function generateFacebookPack(body = {}) {
    const showroom = body.showroomId
      ? local.prepare('SELECT * FROM fb_showrooms WHERE id=?').get(String(body.showroomId))
      : local.prepare('SELECT * FROM fb_showrooms ORDER BY name LIMIT 1').get();
    if (!showroom) throw Error('Chưa có thông tin showroom');

    const category = CATEGORY_MAP.has(body.category) ? body.category : 'ban_xe';
    const catInfo = CATEGORY_MAP.get(category);
    const channel = CHANNELS.has(body.channel) ? body.channel : 'Page showroom';
    const length = LENGTHS.has(body.length) ? body.length : 'Vừa phải';
    const confirmedOffer = String(body.confirmedOffer || '').trim().slice(0, 500);
    const topic = String(body.topic || '').trim().slice(0, 1200);
    const customProduct = String(body.customProduct || '').trim().slice(0, 200);
    const audience = String(body.audience || '').trim().slice(0, 200);
    const extraNotes = String(body.extraNotes || '').trim().slice(0, 500);
    const categoryDetails = (body.categoryDetails && typeof body.categoryDetails === 'object' && !Array.isArray(body.categoryDetails))
      ? Object.fromEntries(
          Object.entries(body.categoryDetails)
            .map(([k, v]) => [String(k).slice(0, 40), String(v || '').trim().slice(0, 240)])
            .filter(([, v]) => Boolean(v))
            .slice(0, 8)
        )
      : null;

    const rawIds = Array.isArray(body.productIds) ? body.productIds : (body.productId ? [body.productId] : []);
    const uniqueIds = [...new Set(rawIds.map(x => String(x || '').trim()).filter(Boolean))].slice(0, 6);
    const selectedProducts = uniqueIds.map(id => local.prepare('SELECT * FROM fb_catalog WHERE id=?').get(id)).filter(Boolean);
    const product = selectedProducts[0] || null;
    if (!selectedProducts.length && !customProduct && !topic) {
      throw Error('Hãy chọn ít nhất một mẫu xe hoặc nhập chủ đề / ý chính cần viết');
    }

    const styleGuide = getStyleGuide();
    const sampleRows = local.prepare(`
      SELECT title, body, format FROM fb_samples
      WHERE (showroom_id = ? OR showroom_id IS NULL)
      ORDER BY CASE WHEN showroom_id = ? THEN 0 ELSE 1 END,
               CASE origin WHEN 'meta_api' THEN 0 WHEN 'manual_import' THEN 1 ELSE 2 END,
               created_at DESC
      LIMIT 2
    `).all(showroom.id, showroom.id);

    const templateDefault = category === 'khuyen_mai' ? 'promo'
      : category === 'dich_vu' || category === 'phu_kien' ? 'service'
      : category === 'ban_giao' ? 'handover'
      : 'product';

    const factBlock = {
      showroom: { name: showroom.name, region: showroom.region, address: showroom.address, hotline: showroom.hotline, zalo: showroom.zalo, hashtags: showroom.hashtags },
      category: `${catInfo.label} (${catInfo.desc})`,
      channel,
      length,
      product: product
        ? { name: product.name, brand: product.brand, category: product.category, price_text: product.price_text, summary: product.summary.slice(0, 500), url: product.url }
        : (customProduct ? { name: customProduct } : null),
      products: selectedProducts.length
        ? selectedProducts.map(p => ({ name: p.name, brand: p.brand, category: p.category, price_text: p.price_text, summary: p.summary.slice(0, 350), url: p.url }))
        : undefined,
      topic: topic || null,
      categoryDetails: (categoryDetails && Object.keys(categoryDetails).length) ? categoryDetails : null,
      confirmedOffer: confirmedOffer || null,
      audience: audience || null,
      extraNotes: extraNotes || null,
    };

    const lengthGuide = length === 'Ngắn'
      ? 'Ưu tiên NGẮN GỌN (40–90 từ, 3–6 dòng thoáng), vào thẳng ý chính, không kéo dài.'
      : length === 'Chi tiết'
        ? 'Ưu tiên CHI TIẾT (150–260 từ), chia đoạn/bullet rõ ràng, phân tích sâu lợi ích nhưng vẫn tự nhiên, không lê thê.'
        : length === 'Vừa phải'
          ? 'Ưu tiên VỪA PHẢI (80–160 từ), cân bằng giữa cảm xúc và thông tin thực tế.'
          : 'TỰ ĐỘNG điều chỉnh độ dài theo đúng chủ đề: bàn giao xe / tin nhanh / tương tác / Reels → ngắn gọn 40–80 từ; giới thiệu xe / dịch vụ / khuyến mãi → vừa 80–160 từ; so sánh / tư vấn kỹ thuật / câu chuyện khách hàng → chi tiết 150–250 từ.';

    const systemPrompt = [
      'Bạn là Senior Copywriter Facebook cho hệ thống đại lý Piaggio / Vespa TOPCOM tại Việt Nam — viết tiếng Việt tự nhiên như người làm nội dung thật, sắc sảo, tinh tế, có nhịp đọc tốt trên điện thoại.',
      'QUY TẮC TUÂN THỦ BẮT BUỘC:',
      '1. TUYỆT ĐỐI KHÔNG bịa giá bán, số tiền giảm, phần trăm ưu đãi, quà tặng, thời hạn chương trình hoặc điều kiện trả góp nếu không có trong confirmedOffer hoặc product.price_text.',
      '2. KHÔNG viết lại địa chỉ/hotline/Zalo ở cuối body (hệ thống sẽ tự ghép chính xác thông tin showroom).',
      '3. ĐỘ DÀI LINH HOẠT: ' + lengthGuide,
      '   - Trong cùng 1 lần tạo, mỗi phương án cũng có thể dài/ngắn khác nhau cho hợp với góc viết của nó (ví dụ PA tương tác/Reels ngắn gọn hơn PA phân tích/cảm xúc).',
      '4. CHẤT LƯỢNG CÂU CHỮ (CHỐNG VĂN AI SÁO RỖNG):',
      '   - Dòng đầu (Hook) phải kéo người đọc dừng lướt: vào thẳng tình huống đời thường, chi tiết đắt giá về xe/màu/trải nghiệm lái, hoặc câu hỏi gợi đồng cảm. Không mở bài kiểu thông cáo báo chí.',
      '   - CẤM dùng các cụm sáo rỗng: "Đừng bỏ lỡ", "Cơ hội vàng", "Bạn đã sẵn sàng chưa?", "Hôm nay chúng tôi hân hạnh", "Không chỉ... mà còn...", "Trải nghiệm đẳng cấp vượt trội", "Sở hữu ngay hôm nay để".',
      '   - Trình bày thoáng cho màn hình điện thoại: mỗi đoạn 1–2 câu, ngắt nhịp hợp lý, bullet ngắn nếu liệt kê. Tiết chế 2–4 emoji đúng chỗ, không rải dày đặc.',
      '   - Ưu tiên chi tiết cụ thể có trong dữ liệu đầu vào (tên xe, phiên bản, màu sắc, tính năng, khu vực showroom) thay vì khen chung chung.',
      '5. Tạo ĐÚNG 3 phương án khác chất rõ rệt (khác câu mở đầu, nhịp câu, độ dài và lời kêu gọi):',
      '   - Phương án 1: "Trực diện & Bán hàng" (gọn, rõ lợi ích, chốt hành động mượt)',
      '   - Phương án 2: "Cảm xúc & Phong cách Ý" (tinh tế, giàu hình ảnh đời thường, không sến)',
      '   - Phương án 3: "Tương tác & Mời showroom / Reels" (gần gũi, gợi bình luận/ghé xem; với Reels/Live ghi rõ Hook 3 giây đầu + caption ngắn)',
      '6. CHỈ tập trung viết nội dung bài đăng (KHÔNG cần tạo prompt hay brief ảnh ở bước này).',
      '7. CHỈ trả JSON hợp lệ (không thêm giải thích ngoài JSON):',
      '{"variants":[{"angle":"Trực diện & Bán hàng","headline":"...","body":"...","hashtags":"#...","altHeadlines":["...","..."]},{"angle":"Cảm xúc & Phong cách Ý","headline":"...","body":"...","hashtags":"#...","altHeadlines":["...","..."]},{"angle":"Tương tác & Mời showroom / Reels","headline":"...","body":"...","hashtags":"#...","altHeadlines":["...","..."]}]}',
    ].join('\n');

    const userPrompt = [
      'Dữ liệu đầu vào (tuyệt đối bám sát):',
      JSON.stringify(factBlock, null, 2),
      styleGuide
        ? `\nSkill giọng văn Facebook (${styleGuide.skillPath} — CHỈ áp dụng văn phong, bố cục & quy tắc viết, không chép nội dung cũ):\n${String(styleGuide.skillMarkdown || formatStyleGuideSkillMd(styleGuide)).slice(0, 3500)}`
        : '\nPhong cách mặc định: tiếng Việt tự nhiên đời thường, hook gọn sắc, mỗi đoạn 1–2 câu, emoji tiết chế, CTA mềm gợi nhắn tin hoặc ghé showroom.',
      (!styleGuide && sampleRows.length) ? `\nTrích đoạn bài mẫu tham khảo giọng văn:\n${sampleRows.map(s => String(s.body).slice(0, 500)).join('\n---\n')}` : '',
    ].filter(Boolean).join('\n');

    const r = await runTextEngine([
      { role: 'system', content: systemPrompt },
      { role: 'user', content: userPrompt },
    ], undefined, undefined, { taskKey: 'fb_write', jsonSchema: FACEBOOK_PACK_SCHEMA });
    logUsage('fb-studio-generate', r.model || cliModel, r.usage);

    const parsed = parseAiJson(r.text);
    if (!Array.isArray(parsed?.variants) || parsed.variants.length < 3) {
      throw Error('AI chưa trả đủ 3 phương án bài viết, vui lòng thử lại');
    }
    const footer = buildShowroomFooter(showroom);
    const defaultTags = showroom.hashtags || '#PiaggioVN #Vespa #TOPCOM';
    const rawVariants = parsed.variants.slice(0, 3).map((v, idx) => {
      const fallbackAngles = ['Trực diện & Bán hàng', 'Cảm xúc & Phong cách Ý', 'Tương tác & Mời showroom / Reels'];
      const headline = String(v?.headline || '').trim();
      const bodyCore = String(v?.body || '').trim();
      const hashtags = String(v?.hashtags || defaultTags).trim();
      const fullBody = [
        headline && !bodyCore.startsWith(headline) ? headline : '',
        bodyCore,
        footer && (!showroom.hotline || !bodyCore.includes(showroom.hotline)) ? footer : '',
        hashtags && !bodyCore.includes('#') ? hashtags : '',
      ].filter(Boolean).join('\n\n');
      return {
        angle: String(v?.angle || fallbackAngles[idx]).trim(),
        headline,
        body: fullBody,
        hashtags,
        altHeadlines: Array.isArray(v?.altHeadlines) ? v.altHeadlines.slice(0, 2).map(x => String(x || '').trim()).filter(Boolean) : [],
      };
    });

    if (new Set(rawVariants.map(v => v.body.trim())).size < 3) {
      throw Error('AI trả các phương án bị trùng nội dung, vui lòng bấm tạo lại');
    }

    const allowedPricesProduct = selectedProducts.length
      ? { price_text: selectedProducts.map(p => p.price_text).filter(Boolean).join(' ') }
      : product;
    const variants = checkCompliance(rawVariants, confirmedOffer, allowedPricesProduct);

    return {
      variants,
      imageBrief: null,
      showroom,
      product: product ? { id: product.id, name: product.name, brand: product.brand, price_text: product.price_text, url: product.url, image_url: product.image_url } : null,
      products: selectedProducts.map(p => ({ id: p.id, name: p.name, brand: p.brand, price_text: p.price_text, url: p.url, image_url: p.image_url })),
      model: r.model || cliModel,
      usage: r.usage || null,
    };
  }

  async function generateImageBrief(body = {}) {
    const showroom = body.showroomId
      ? local.prepare('SELECT * FROM fb_showrooms WHERE id=?').get(String(body.showroomId))
      : local.prepare('SELECT * FROM fb_showrooms ORDER BY name LIMIT 1').get();
    const category = CATEGORY_MAP.has(body.category) ? body.category : 'ban_xe';
    const catInfo = CATEGORY_MAP.get(category);
    const ratio = RATIOS.has(body.ratio) ? body.ratio : '4:5';
    const rawIds = Array.isArray(body.productIds) ? body.productIds : (body.productId ? [body.productId] : []);
    const uniqueIds = [...new Set(rawIds.map(x => String(x || '').trim()).filter(Boolean))].slice(0, 6);
    const selectedProducts = uniqueIds.map(id => local.prepare('SELECT * FROM fb_catalog WHERE id=?').get(id)).filter(Boolean);
    const customProduct = String(body.customProduct || '').trim().slice(0, 200);
    const topic = String(body.topic || '').trim().slice(0, 800);
    const articleTitle = String(body.articleTitle || '').trim().slice(0, 240);
    const articleBody = String(body.articleBody || '').trim().slice(0, 2600);
    if (!articleTitle && !articleBody && !topic && !selectedProducts.length && !customProduct) {
      throw Error('Cần có nội dung bài viết, chủ đề hoặc mẫu xe trước khi tạo Brief ảnh');
    }

    const templateDefault = category === 'khuyen_mai' ? 'promo'
      : category === 'dich_vu' || category === 'phu_kien' ? 'service'
      : category === 'ban_giao' ? 'handover'
      : 'product';

    const designStyle = getDesignStyle();
    const brandLogo = getBrandLogoFilePath({ rasterOnly: true });
    const brandProfile = getBrandProfile();
    const refDir = mkdtempSync(join(tmpdir(), 'topcom-brief-refs-'));
    const refFiles = [];
    try {
      const uploadList = [
        ...(Array.isArray(body.uploadedDataUrls) ? body.uploadedDataUrls : []),
        ...(body.uploadedDataUrl ? [body.uploadedDataUrl] : []),
      ].filter(x => typeof x === 'string' && x.startsWith('data:image/'));
      const uniqueUploads = [...new Set(uploadList)].slice(0, 4);
      for (let i = 0; i < uniqueUploads.length; i++) {
        const dm = uniqueUploads[i].match(/^data:(image\/(?:png|jpeg|jpg|webp));base64,([A-Za-z0-9+/=\s]+)$/i);
        if (!dm) continue;
        const buf = Buffer.from(dm[2].replace(/\s+/g, ''), 'base64');
        if (!buf.length || buf.length > MAX_PROXY_BYTES) continue;
        const ext = dm[1].toLowerCase().includes('png') ? '.png' : dm[1].toLowerCase().includes('webp') ? '.webp' : '.jpg';
        const p = join(refDir, `brief-ref-${i}${ext}`);
        writeFileSync(p, buf);
        refFiles.push(p);
      }

      const multiVariantCount = Math.max(uniqueUploads.length, selectedProducts.length);
      const multiColorRule = multiVariantCount >= 2
        ? `- ĐÃ ĐÍNH KÈM ${refFiles.length || multiVariantCount} ẢNH/SẢN PHẨM KHÁC NHAU: hãy quan sát kỹ màu sắc thực tế của TỪNG ảnh. Bố cục BẮT BUỘC hiển thị ĐẦY ĐỦ tất cả các phiên bản/màu (ví dụ 2 mũ 2 màu đặt cạnh nhau), KHÔNG bỏ sót ảnh nào. Đồng thời phải thêm **các chấm màu (color swatch dots) kèm TÊN MÀU CỤ THỂ** (vd chấm cam + "Cam sọc xanh", chấm xanh + "Xanh navy") — TUYỆT ĐỐI KHÔNG ghi chung chung mỗi chữ "2 màu" hay "nhiều màu".`
        : '- Nếu bài viết nhắc sản phẩm có nhiều màu mà chỉ có 1 ảnh, ghi rõ tên các màu thực tế hoặc chỉ thể hiện đúng màu trên ảnh gốc kèm chấm màu minh họa cụ thể (không ghi chung chung "nhiều màu").';

      const systemPrompt = [
        'Bạn là Art Director sáng tạo cho đại lý xe máy Ý Piaggio / Vespa TOPCOM tại Việt Nam.',
        'Hãy tạo Brief ảnh & 2 prompt hoàn toàn ĐỘC ĐÁO, bám sát nội dung bài viết đã chọn.',
        'QUY TẮC SÁNG TẠO & LINH HOẠT:',
        '- TỰ CHỌN `ratio` linh hoạt phù hợp nhất với loại bài & bố cục (`9:16` cho Reels/Livestream, `4:5` cho feed kể chuyện, `4:3` cho banner ngang/so sánh/showroom rộng, `1:1` cho phụ kiện/hero gọn).',
        '- TUYỆT ĐỐI KHÔNG tự mặc định tông màu vàng tối/gold hay "studio ánh nắng vàng" nếu Skill thiết kế hoặc bài viết không yêu cầu.',
        designStyle
          ? '- ƯU TIÊN tuân thủ bảng màu, ánh sáng, bố cục, typography và chất liệu trong Skill thiết kế đã học bên dưới.'
          : '- Chọn bảng màu & ánh sáng đa dạng phù hợp ĐÚNG với màu sơn xe, chủ đề và tinh thần bài viết (sáng sạch, xanh thương hiệu, kiến trúc ban ngày, blue hour, pastel, hoặc tối tương phản).',
        multiColorRule,
        '- Nếu bài có con người (vd lễ bàn giao xe, tri ân khách hàng, kỹ thuật viên): ưu tiên hướng **chỉnh sửa ảnh thật** (giữ nguyên khuôn mặt, biểu cảm, trang phục, dáng người chân thực nhất; chỉ xử lý ánh sáng, nền, màu sắc và chữ). Nếu chưa có ảnh khách hàng thật, KHÔNG đề xuất vẽ chân dung khách giả và KHÔNG yêu cầu xin thêm ảnh khách — tập trung vào xe, nơ/chìa khóa bàn giao, không gian showroom.',
        brandLogo
          ? `- Đã có file LOGO THƯƠNG HIỆU CHÍNH HÃNG (${brandProfile.brand}) sẽ được đính kèm tự động khi tạo ảnh: chỉ rõ vị trí đặt logo thật (giữ nguyên tỷ lệ, font, màu sắc; không mô tả vẽ logo cách điệu khác).`
          : '- CHỈ dùng đúng các ảnh tham chiếu hiện có. KHÔNG viết yêu cầu bắt buộc cung cấp thêm file logo PNG trong suốt hay phiên bản màu xe thứ hai nếu không có sẵn.',
        '- Mỗi prompt nêu rõ: bối cảnh cụ thể, góc máy & tiêu cự, hướng sáng & bảng màu, đạo cụ tiết chế, khoảng trống đặt chữ.',
        '- `promptWithText`: gồm chỉ dẫn typography kiểu poster/tạp chí + yêu cầu giữ nguyên đúng sản phẩm trong ảnh tham chiếu gốc.',
        '- `promptNoText`: dùng góc chụp/bố cục key visual KHÁC hẳn `promptWithText`, hoàn toàn KHÔNG có chữ.',
        '- Không bịa giá bán hay ưu đãi không có trong dữ liệu đầu vào.',
        '- CHỈ trả JSON hợp lệ đúng schema.',
      ].join('\n');

      const userPrompt = [
        JSON.stringify({
          brand: brandProfile.brand,
          hasBrandLogo: Boolean(brandLogo),
          showroom: showroom ? { name: showroom.name, region: showroom.region } : null,
          category: `${catInfo.label} (${catInfo.desc})`,
          suggestedRatio: ratio || null,
          uploadedRefCount: uniqueUploads.length,
          products: selectedProducts.length
            ? selectedProducts.map(p => ({ name: p.name, brand: p.brand, category: p.category }))
            : (customProduct ? [{ name: customProduct }] : []),
          topic: topic || null,
          articleTitle: articleTitle || null,
          articleBody: articleBody || null,
        }, null, 2),
        designStyle ? `\nSkill phong cách thiết kế TOPCOM (${designStyle.skillPath}):\n${String(designStyle.skillMarkdown || formatDesignStyleSkillMd(designStyle)).slice(0, 4500)}` : '',
      ].filter(Boolean).join('\n');

      const r = await runTextEngine([
        { role: 'system', content: systemPrompt },
        { role: 'user', content: userPrompt },
      ], undefined, undefined, { taskKey: 'fb_brief', jsonSchema: IMAGE_BRIEF_SCHEMA, images: refFiles.length ? refFiles : undefined });
      logUsage('fb-studio-brief', r.model || cliModel, r.usage);

      const b = parseAiJson(r.text);
      const imageBrief = {
        artDirection: String(b?.artDirection || '').slice(0, 120),
        template: ['product', 'promo', 'service', 'handover', 'editorial'].includes(b?.template) ? b.template : templateDefault,
        ratio: RATIOS.has(b?.ratio) ? b.ratio : ratio,
        headline: String(b?.headline || articleTitle || customProduct || selectedProducts[0]?.name || 'TOPCOM').slice(0, 90),
        subline: String(b?.subline || showroom?.name || 'TOPCOM').slice(0, 110),
        handwritingLine: String(b?.handwritingLine || '').slice(0, 60),
        benefits: Array.isArray(b?.benefits) ? b.benefits.slice(0, 4).map(x => String(x || '').trim().slice(0, 50)).filter(Boolean) : [],
        promptWithText: String(b?.promptWithText || '').slice(0, 6000),
        promptNoText: String(b?.promptNoText || '').slice(0, 6000),
      };
      return { imageBrief, model: r.model || cliModel, usage: r.usage || null };
    } finally {
      try { rmSync(refDir, { recursive: true, force: true }); } catch {}
    }
  }

  async function generateAiImage({ prompt, title = '', ratio = '4:5', productId = '', productIds = [], uploadedDataUrl = '', uploadedDataUrls = [], useReference = true, previousImageFile = '', feedback = '', category = '', styleKey = 'fb' } = {}) {
    const cleanPrompt = String(prompt || '').trim();
    const cleanFeedback = String(feedback || '').trim().slice(0, 1200);
    if (!cleanPrompt && !cleanFeedback) throw Error('Thiếu prompt mô tả ảnh');
    const safeRatio = RATIOS.has(ratio) ? ratio : '4:5';
    const file = randomUUID() + '.png';
    const imgDir = join(dir, 'data/images');
    mkdirSync(imgDir, { recursive: true });
    const outFile = join(imgDir, file);
    const runner = generateImageFn || (async opts => {
      const { runCodexImage } = await import('./codex-image.mjs');
      return runCodexImage(opts);
    });

    const refDir = mkdtempSync(join(tmpdir(), 'topcom-ai-refs-'));
    const refFiles = [];
    const refLabels = [];
    const prevPath = (previousImageFile && /^[a-f0-9-]{36}\.png$/.test(String(previousImageFile)) && existsSync(join(imgDir, String(previousImageFile))))
      ? join(imgDir, String(previousImageFile))
      : '';
    try {
      // If regenerating from feedback, attach previous generated image first so Codex edits in place.
      if (prevPath && cleanFeedback) {
        refFiles.push(prevPath);
        refLabels.push('Ảnh đã tạo trước đó (cần chỉnh sửa theo góp ý)');
      }
      if (useReference !== false) {
        // Attach multiple uploaded real photos first if supplied (up to 6 angles/shots)
        const uploadList = [
          ...(Array.isArray(uploadedDataUrls) ? uploadedDataUrls : []),
          ...(uploadedDataUrl ? [uploadedDataUrl] : []),
        ].filter(x => typeof x === 'string' && x.startsWith('data:image/'));
        const uniqueUploads = [...new Set(uploadList)].slice(0, 6);
        for (let i = 0; i < uniqueUploads.length; i++) {
          const dm = uniqueUploads[i].match(/^data:(image\/(?:png|jpeg|jpg|webp));base64,([A-Za-z0-9+/=\s]+)$/i);
          if (!dm) continue;
          const buf = Buffer.from(dm[2].replace(/\s+/g, ''), 'base64');
          if (!buf.length || buf.length > MAX_PROXY_BYTES) continue;
          const ext = dm[1].toLowerCase().includes('png') ? '.png' : dm[1].toLowerCase().includes('webp') ? '.webp' : '.jpg';
          const p = join(refDir, `upload-ref-${i}${ext}`);
          writeFileSync(p, buf);
          refFiles.push(p);
          refLabels.push(uniqueUploads.length > 1 ? `Ảnh tải lên ${i + 1}` : 'Ảnh tải lên');
        }
        // Attach original product images from fb_catalog (SSRF-safe + strict catalog whitelist)
        const rawIds = Array.isArray(productIds) ? productIds : (productId ? [productId] : []);
        const ids = [...new Set(rawIds.map(x => String(x || '').trim()).filter(Boolean))].slice(0, 3);
        for (const id of ids) {
          const row = local.prepare('SELECT name, image_url FROM fb_catalog WHERE id=?').get(id);
          if (!row?.image_url) continue;
          try {
            assertSafeExternalUrl(row.image_url, { allowLoopback });
            const res = await fetcher(row.image_url, {
              headers: { 'User-Agent': 'TOPCOM-AI-Leader/1.0' },
              signal: AbortSignal.timeout(SCAN_TIMEOUT_MS),
              redirect: 'follow',
            });
            if (!res.ok) continue;
            const ct = String(res.headers.get('content-type') || '').toLowerCase();
            if (!ct.startsWith('image/')) continue;
            const buf = Buffer.from(await res.arrayBuffer());
            if (!buf.length || buf.length > MAX_PROXY_BYTES) continue;
            const ext = ct.includes('png') ? '.png' : ct.includes('webp') ? '.webp' : '.jpg';
            const p = join(refDir, `prod-${refFiles.length}${ext}`);
            writeFileSync(p, buf);
            refFiles.push(p);
            refLabels.push(row.name);
          } catch {}
        }
      }

      // Always attach the official brand logo (raster PNG/JPG/WebP) when configured in Knowledge/DNA.
      const brandLogo = getBrandLogoFilePath({ rasterOnly: true });
      const brandProfile = getBrandProfile();
      if (brandLogo) {
        refFiles.push(brandLogo.path);
        refLabels.push(`Logo chính hãng ${brandProfile.brand}`);
      }

      const ratioSpec = RATIO_SPEC_MAP[safeRatio] || RATIO_SPEC_MAP['4:5'];
      const designStyle = (styleKey === 'seo' && typeof getSeoDesignStyle === 'function')
        ? (getSeoDesignStyle() || getDesignStyle())
        : getDesignStyle();
      const styleBlock = (designStyle && !(prevPath && cleanFeedback))
        ? `\n\nSTYLE THIẾT KẾ ĐÃ HỌC (${designStyle.skillName} — tuân thủ đúng bảng màu, ánh sáng, bố cục, typography):\n${String(designStyle.skillMarkdown || formatDesignStyleSkillMd(designStyle)).slice(0, 3500)}`
        : '';
      const editBlock = (prevPath && cleanFeedback)
        ? `\n\nCHỈNH SỬA THEO GÓP Ý TỪ ẢNH TRƯỚC ĐÓ:\n- Góp ý cần sửa: ${cleanFeedback}\n- Giữ nguyên bố cục tổng thể, bối cảnh và những phần đã tốt của ảnh trước đó; chỉ sửa đúng các điểm người dùng góp ý.`
        : '';
      const ratioOverrideBlock = `\n\nKHÓA TỶ LỆ & HƯỚNG ẢNH BẮT BUỘC: ${ratioSpec.orient} — MUST be ${ratioSpec.label}. Bỏ qua mọi mô tả tỷ lệ/hướng ảnh mâu thuẫn trước đó.`;
      const logoBlock = brandLogo
        ? `\n\nQUY TẮC LOGO CHÍNH HÃNG (${brandProfile.brand}):\n- Đã đính kèm file LOGO GỐC (${brandLogo.file}). Bắt buộc đặt ĐÚNG NGUYÊN BẢN logo này (giữ chính xác từng chữ cái, biểu tượng, màu sắc và tỷ lệ khung logo). TUYỆT ĐỐI KHÔNG tự vẽ lại, bóp méo, cắt sát cạnh hay viết sai chữ logo.`
        : '';
      const productRefCount = refFiles.length - (brandLogo ? 1 : 0) - ((prevPath && cleanFeedback) ? 1 : 0);
      const multiColorBlock = productRefCount >= 2
        ? `\n\nQUY TẮC SẢN PHẨM NHIỀU ẢNH / NHIỀU MÀU:\n- Đã gửi ${productRefCount} ảnh sản phẩm/biến thể màu. BẮT BUỘC hiển thị ĐẦY ĐỦ tất cả các mẫu/màu trong bố cục (KHÔNG chỉ lấy 1 màu bỏ màu còn lại). Nếu cần chú thích màu, vẽ kèm **chấm màu (color swatch dot) + TÊN MÀU CỤ THỂ** đúng theo ảnh gốc — không ghi chung chung mỗi "2 màu".`
        : '';
      const peopleHint = category === 'ban_giao' || /\b(khách|gia đình|bàn giao|trao xe|nhân viên|kỹ thuật viên|người)\b/i.test(`${title} ${cleanPrompt}`);
      const peopleBlock = peopleHint
        ? `\n\nQUY TẮC ẢNH CÓ CON NGƯỜI:\n- Hạn chế tối đa vẽ/tạo mới khuôn mặt người bằng AI. Nếu ảnh tham chiếu có người thật (vd lễ trao xe), CHỈ CHỈNH SỬA ảnh (ánh sáng, nền, màu sắc, bố cục, chữ) và GIỮ NGUYÊN chân thực 100% khuôn mặt, biểu cảm, trang phục, dáng người. Nếu KHÔNG có ảnh người thật, KHÔNG tự bịa chân dung khách hàng — chỉ thể hiện xe, không gian showroom và chi tiết bàn giao (nơ lụa, chìa khóa).`
        : '';
      const noStallBlock = '\n\nQUY TẮC THỰC THI: Chỉ sử dụng đúng các ảnh tham chiếu hiện có, TUYỆT ĐỐI KHÔNG dừng lại để hỏi xin thêm ảnh màu khác, ảnh người hay file logo PNG trong suốt.';

      const fidelityBlock = refFiles.length
        ? `\n\nQUY TẮC BẮT BUỘC GIỮ NGUYÊN 100% SẢN PHẨM GỐC TỪ ẢNH THAM CHIẾU (${refLabels.join(', ')}):\n` +
          '- Bắt buộc lấy ĐÚNG CHÍNH XÁC sản phẩm trong ảnh tham chiếu đính kèm làm chủ thể (tổng hợp đúng các góc nhìn/phiên bản nếu có nhiều ảnh).\n' +
          '- Giữ nguyên tuyệt đối: form dáng, tỷ lệ khung xe/sản phẩm, cụm đèn, mặt nạ, gương, yên, mâm, tem/logo hãng và MÀU SƠN GỐC thực tế trên ảnh tham chiếu.\n' +
          '- TUYỆT ĐỐI KHÔNG tự đổi đời sản phẩm, đổi màu sơn khác với ảnh tham chiếu, thêm/bớt phụ kiện không có trên mẫu, hay làm méo logo/chữ.\n' +
          '- Chỉ thay đổi bối cảnh nền, ánh sáng, bố cục thiết kế và chữ quảng cáo theo yêu cầu.'
        : '';

      const isSeoStyle = styleKey === 'seo';
      const systemText = `MUST output ${ratioSpec.label}. Gọi TRỰC TIẾP công cụ tạo/chỉnh sửa ảnh tích hợp sẵn (image_gen) ngay lập tức để tạo một ${isSeoStyle ? 'ảnh đại diện / minh họa bài viết SEO Website' : 'ảnh bài đăng Facebook'} chuyên nghiệp cho đại lý Piaggio Vespa TOPCOM. KHÔNG đọc file skill hay hướng dẫn ImageGen, KHÔNG chạy lệnh, KHÔNG hỏi lại.` +
        (brandLogo ? ` Bắt buộc dùng đúng nguyên bản logo ${brandProfile.brand} đính kèm, không viết sai hay cắt logo.` : '') +
        (designStyle ? ' Giữ đúng bảng màu & tinh thần thiết kế trong Skill đính kèm (không tự ngả sang tông vàng tối nếu Skill không yêu cầu).' : ' Không tự ngả sang tông vàng tối nếu prompt không yêu cầu.') +
        (productRefCount > 0 ? ' Bắt buộc giữ nguyên chính xác 100% hình dáng, chi tiết, logo và màu sắc của mọi sản phẩm trong ảnh tham chiếu đính kèm.' : '');

      const result = await runner({
        home: join(process.env.USERPROFILE || '', '.codex'),
        model: 'default',
        system: systemText,
        prompt: `${ratioSpec.orient}. ${title ? title + '\n' : ''}${cleanPrompt.slice(0, 6000)}${styleBlock}${editBlock}${logoBlock}${multiColorBlock}${peopleBlock}${fidelityBlock}${noStallBlock}${ratioOverrideBlock}`,
        images: refFiles.length ? refFiles : undefined,
        outFile,
      });
      logUsage('fb-studio-image', result?.model || 'codex-image', result?.usage);
      return { file, url: '/images/' + file, model: result?.model || 'codex-image', usage: result?.usage || null, referenceCount: refFiles.length, references: refLabels };
    } finally {
      try { rmSync(refDir, { recursive: true, force: true }); } catch {}
    }
  }

  function saveDraft({ title, body, showroomId = null, category = 'ban_xe', imageFile = null } = {}) {
    if (!writable || !sourcePath || !existsSync(sourcePath)) throw Error('Chưa có cơ sở dữ liệu bài viết để lưu nháp');
    const cleanTitle = String(title || '').trim().slice(0, 240);
    const cleanBody = String(body || '').trim();
    if (!cleanTitle || !cleanBody) throw Error('Cần đủ tiêu đề và nội dung bài viết');
    const db = new DatabaseSync(sourcePath);
    try {
      const biz = db.prepare("SELECT DISTINCT biz_id FROM dna_profile WHERE status='active'").all();
      if (biz.length !== 1) throw Error('Cần xác định doanh nghiệp');
      const id = randomUUID();
      const now = nowIso();
      db.prepare("INSERT INTO content_item(id,biz_id,title,body,kind,channel,status,agent_key,created_at,updated_at) VALUES(?,?,?,?,'facebook_post','facebook','draft','fb_studio',?,?)")
        .run(id, biz[0].biz_id, cleanTitle, cleanBody, now, now);
      if (imageFile && /^[a-f0-9-]{36}\.png$/.test(String(imageFile)) && existsSync(join(dir, 'data/images', String(imageFile)))) {
        db.exec('CREATE TABLE IF NOT EXISTS manual_image(article TEXT, revision TEXT, file TEXT UNIQUE)');
        db.prepare('INSERT OR IGNORE INTO manual_image(article,revision,file) VALUES(?,?,?)').run(id, now, String(imageFile));
      }
      return { id, title: cleanTitle, category, showroomId };
    } finally {
      db.close();
    }
  }

  async function fetchProxiedCatalogImage(rawUrl) {
    const target = String(rawUrl || '').trim();
    if (!target) throw Error('Thiếu URL ảnh');
    assertSafeExternalUrl(target, { allowLoopback });
    const allowed = local.prepare('SELECT 1 FROM fb_catalog WHERE image_url=? LIMIT 1').get(target);
    if (!allowed) {
      const err = Error('Ảnh không nằm trong danh mục đã quét');
      err.status = 403;
      throw err;
    }
    const res = await fetcher(target, {
      headers: { 'User-Agent': 'TOPCOM-AI-Leader/1.0' },
      signal: AbortSignal.timeout(SCAN_TIMEOUT_MS),
      redirect: 'follow',
    });
    if (!res.ok) throw Error(`Không tải được ảnh (HTTP ${res.status})`);
    const contentType = String(res.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
    if (!contentType.startsWith('image/')) throw Error('URL không trả về tệp ảnh');
    const buf = Buffer.from(await res.arrayBuffer());
    if (buf.length > MAX_PROXY_BYTES) throw Error('Ảnh vượt quá giới hạn 5 MB');
    return { contentType, buffer: buf };
  }

  async function checkProductImages({ productIds = [] } = {}) {
    const ids = [...new Set((Array.isArray(productIds) ? productIds : []).map(x => String(x || '').trim()).filter(Boolean))].slice(0, 6);
    const items = [];
    for (const id of ids) {
      const row = local.prepare('SELECT id, name, image_url FROM fb_catalog WHERE id=?').get(id);
      if (!row) continue;
      if (!row.image_url) {
        items.push({ id: row.id, name: row.name, image_url: '', ok: false, error: 'Sản phẩm chưa có link ảnh gốc' });
        continue;
      }
      try {
        assertSafeExternalUrl(row.image_url, { allowLoopback });
        const res = await fetcher(row.image_url, {
          method: 'GET',
          headers: { 'User-Agent': 'TOPCOM-AI-Leader/1.0', Range: 'bytes=0-1023' },
          signal: AbortSignal.timeout(6000),
          redirect: 'follow',
        });
        const ct = String(res.headers.get('content-type') || '').toLowerCase();
        if (!res.ok) {
          items.push({ id: row.id, name: row.name, image_url: row.image_url, ok: false, status: res.status, error: `HTTP ${res.status}` });
        } else if (ct && !ct.startsWith('image/')) {
          items.push({ id: row.id, name: row.name, image_url: row.image_url, ok: false, status: res.status, error: 'Link không trả về file ảnh' });
        } else {
          items.push({ id: row.id, name: row.name, image_url: row.image_url, ok: true, status: res.status });
        }
      } catch (e) {
        items.push({ id: row.id, name: row.name, image_url: row.image_url, ok: false, error: e?.cause?.code || e?.message || 'Không tải được ảnh gốc' });
      }
    }
    return { items };
  }

  return {
    getState,
    getBriefSummary,
    getDesignStyle,
    getBrandProfile,
    saveBrandProfile,
    uploadBrandLogo,
    deleteBrandLogo,
    scanBrandLogoFromUrl,
    addSource,
    deleteSource,
    scanSource,
    scanAllSources,
    syncConnectedWordpress,
    saveShowroom,
    deleteShowroom,
    importSamples,
    importSamplesFromUrls,
    deleteSample,
    uploadDesignSample,
    deleteDesignSample,
    extractDesignStyle,
    extractStyleGuide,
    generateFacebookPack,
    generateImageBrief,
    generateAiImage,
    checkProductImages,
    saveDraft,
    fetchProxiedCatalogImage,
  };
}
