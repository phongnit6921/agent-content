import { DatabaseSync } from 'node:sqlite';
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { randomUUID, createHash } from 'node:crypto';
import { assertSafeExternalUrl, parseSampleImportText } from './facebook-studio.mjs';

export const SEO_CATEGORIES = [
  { key: 'thong_tin', label: 'Hướng dẫn / Mẹo', wpSlug: 'huong-dan-ve-xe', desc: 'Hướng dẫn kỹ thuật, cách xử lý tình huống, mẹo an toàn thực tế' },
  { key: 'san_pham', label: 'Đánh giá sản phẩm', wpSlug: 'danh-gia', desc: 'Review chi tiết 1 mẫu xe Piaggio / Vespa, bảng thông số, ưu nhược điểm' },
  { key: 'so_sanh', label: 'So sánh 2 xe', wpSlug: 'danh-gia', desc: 'Đặt 2 mẫu xe A & B cạnh nhau với bảng so sánh và tư vấn chọn mua' },
  { key: 'khuyen_mai', label: 'Khuyến mãi / Ưu đãi', wpSlug: 'khuyen-mai', desc: 'Chương trình ưu đãi, trả góp, quà tặng phụ kiện theo thời hạn' },
  { key: 'dich_vu', label: 'Dịch vụ / Bảo dưỡng', wpSlug: 'huong-dan-ve-xe', desc: 'Quy trình xưởng, bảo dưỡng định kỳ, phụ tùng chính hãng, cứu hộ' },
  { key: 'kinh_nghiem', label: 'Kinh nghiệm sử dụng', wpSlug: 'kinh-nghiem', desc: 'Chi phí nuôi xe, mua xe cũ, kinh nghiệm chọn màu/đời xe thực tế' },
  { key: 'tin_tuc', label: 'Tin tức / Ra mắt', wpSlug: 'tin-tuc', desc: 'Tin hãng, màu mới, phiên bản đặc biệt và sự kiện showroom' },
  { key: 'lich_su', label: 'Lịch sử / Di sản', wpSlug: 'lich-su-vespa-piaggio', desc: 'Câu chuyện thương hiệu, các đời xe biểu tượng Vespa & Piaggio' },
];

const SEO_IMAGE_FILE_RE = /^[a-f0-9-]{36}\.(png|jpe?g|webp)$/i;
const MAX_SAVE_IMG_BYTES = 8 * 1024 * 1024;

const SEO_SKILL_NAME = 'topcom-seo-voice';
const SEO_SKILL_REL = `data/skills/${SEO_SKILL_NAME}/SKILL.md`;
const SEO_DESIGN_SKILL_NAME = 'topcom-seo-design-style';
const SEO_DESIGN_SKILL_REL = `data/skills/${SEO_DESIGN_SKILL_NAME}/SKILL.md`;
const MAX_URLS = 10;
const MAX_FILES = 20;
const MAX_DESIGN_SAMPLES = 20;
const MAX_IMG_BYTES = 5 * 1024 * 1024;
const FETCH_TIMEOUT_MS = 15000;

const SEO_STYLE_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['summary', 'tone', 'structure', 'contentTypeRules', 'introPatterns', 'headingRules', 'ctaPatterns', 'doRules', 'dontRules'],
  properties: {
    summary: { type: 'string' },
    tone: { type: 'string' },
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
    introPatterns: { type: 'array', items: { type: 'string' } },
    headingRules: { type: 'array', items: { type: 'string' } },
    ctaPatterns: { type: 'array', items: { type: 'string' } },
    doRules: { type: 'array', items: { type: 'string' } },
    dontRules: { type: 'array', items: { type: 'string' } },
  },
};

const SEO_DESIGN_STYLE_SCHEMA = {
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

const SEO_ARTICLE_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  required: ['title', 'metaTitle', 'metaDescription', 'slug', 'outline', 'body', 'imagePrompt', 'imageAlt', 'inlineImages'],
  properties: {
    title: { type: 'string' },
    metaTitle: { type: 'string' },
    metaDescription: { type: 'string' },
    slug: { type: 'string' },
    outline: { type: 'array', items: { type: 'string' } },
    body: { type: 'string' },
    imagePrompt: { type: 'string' },
    imageAlt: { type: 'string' },
    inlineImages: {
      type: 'array',
      items: {
        type: 'object',
        additionalProperties: false,
        required: ['section', 'alt', 'caption', 'prompt', 'sourceHint'],
        properties: {
          section: { type: 'string' },
          alt: { type: 'string' },
          caption: { type: 'string' },
          prompt: { type: 'string' },
          sourceHint: { type: 'string', enum: ['ai', 'wp'] },
        },
      },
    },
  },
};

function slugId(s) {
  return createHash('sha1').update(String(s || '')).digest('hex').slice(0, 16);
}

function safeJson(raw, fallback) {
  try { return JSON.parse(raw || ''); } catch { return fallback; }
}

function normPlain(s) {
  return String(s || '').normalize('NFD').replace(/\p{M}/gu, '').replaceAll('đ', 'd').replaceAll('Đ', 'D').toLowerCase();
}

function stripHtmlText(html) {
  return String(html || '')
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
    .replace(/<style[\s\S]*?<\/style>/gi, ' ')
    .replace(/<nav[\s\S]*?<\/nav>/gi, ' ')
    .replace(/<footer[\s\S]*?<\/footer>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/\s+/g, ' ')
    .trim();
}

function extractArticleFromHtml(html) {
  const safeHtml = String(html || '').slice(0, 700_000);
  const titleMatch = safeHtml.match(/<meta[^>]+property=["']og:title["'][^>]+content=["']([^"']*)["']|<title[^>]*>([\s\S]*?)<\/title>/i);
  const title = stripHtmlText(titleMatch?.[1] || titleMatch?.[2] || '').slice(0, 160);
  let body = '';
  for (const m of safeHtml.matchAll(/<script[^>]+type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi)) {
    try {
      const parsed = JSON.parse(m[1].trim());
      const queue = Array.isArray(parsed) ? [...parsed] : [parsed];
      while (queue.length) {
        const it = queue.shift();
        if (!it || typeof it !== 'object') continue;
        if (Array.isArray(it['@graph'])) queue.push(...it['@graph']);
        if (!body && typeof it.articleBody === 'string' && it.articleBody.length > 80) body = it.articleBody;
      }
    } catch {}
  }
  if (!body) {
    const art = safeHtml.match(/<article[\s\S]*?<\/article>/i)?.[0]
      || safeHtml.match(/<main[\s\S]*?<\/main>/i)?.[0]
      || safeHtml;
    const paras = [...art.matchAll(/<(?:h1|h2|h3|p|li)[^>]*>([\s\S]*?)<\/(?:h1|h2|h3|p|li)>/gi)]
      .map(m => stripHtmlText(m[1]))
      .filter(t => t.length >= 20);
    body = paras.join('\n\n');
  }
  return { title, body: stripHtmlText(body).length > 80 ? body.slice(0, 8000) : '' };
}

function parseAiJson(raw) {
  const s = String(raw || '').trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '').trim();
  try { return JSON.parse(s); } catch {}
  const a = s.indexOf('{'), b = s.lastIndexOf('}');
  if (a >= 0 && b > a) return JSON.parse(s.slice(a, b + 1));
  throw Error('AI không trả đúng định dạng JSON, vui lòng thử lại');
}

export function scoreSeoArticle({
  title = '',
  metaTitle = '',
  metaDescription = '',
  slug = '',
  body = '',
  keyword = '',
  wordCount = 1200,
  hasImage = false,
  imageAlt = '',
  siteUrl = '',
} = {}) {
  const cleanTitle = String(title || '').trim();
  const cleanMt = String(metaTitle || '').trim();
  const cleanMd = String(metaDescription || '').trim();
  const cleanSlug = String(slug || '').trim();
  const cleanBody = String(body || '').trim();
  const cleanAlt = String(imageAlt || '').trim();
  const kw = normPlain(keyword).trim();
  const kwSlug = kw.replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

  const plainBody = cleanBody
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/[#>*_`|~-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  const words = plainBody ? plainBody.split(/\s+/).length : 0;
  const h2Matches = [...cleanBody.matchAll(/^##\s+(.+)$/gm)].map(m => m[1].trim());
  const h3Count = [...cleanBody.matchAll(/^###\s+/gm)].length;
  const inlineImgCount = [...cleanBody.matchAll(/!\[[^\]]*\]\([^)]+\)/g)].length;
  const hasFaq = /câu hỏi thường gặp|\bfaq\b|giải đáp thắc mắc/i.test(cleanBody);
  const hasListOrTable = /(^|\n)\s*(?:[-*]|\d+[.)])\s+/m.test(cleanBody) || /\|[\s:-]+\|/.test(cleanBody);
  let siteHost = '';
  try { if (siteUrl) siteHost = new URL(siteUrl).hostname.replace(/^www\./, '').toLowerCase(); } catch {}
  const mdLinks = [...cleanBody.matchAll(/(?<!!)\[[^\]]+\]\(([^)\s]+)\)/g)].map(m => m[1]);
  const internalLinkCount = mdLinks.filter(href => {
    if (/^\/(?!\/)/.test(href)) return true;
    try {
      const h = new URL(href).hostname.replace(/^www\./, '').toLowerCase();
      return siteHost ? h === siteHost : /topcompiaggio\.com|topcomvespa\.com\.vn/i.test(h);
    } catch { return false; }
  }).length;
  const kwIn = text => !kw || normPlain(text).includes(kw);

  const checks = [];
  const add = (label, pts, max, note) => checks.push({ label, pts, max, ok: pts >= max, note });

  // 1. Title / H1 (14)
  const titleLenOk = cleanTitle.length >= 20 && cleanTitle.length <= 120;
  const titleKwOk = kwIn(cleanTitle);
  const titlePts = (cleanTitle ? 5 : 0) + (titleLenOk ? 4 : 0) + (titleKwOk ? 5 : 0);
  add('Tiêu đề H1', titlePts, 14, cleanTitle ? `${cleanTitle.length} ký tự${kw ? (titleKwOk ? ' · có từ khóa' : ' · thiếu từ khóa chính') : ''}` : 'Chưa có tiêu đề');

  // 2. Meta Title (11)
  const mtLenOk = cleanMt.length >= 30 && cleanMt.length <= 65;
  const mtKwOk = kwIn(cleanMt);
  const mtPts = (mtLenOk ? 6 : (cleanMt.length > 0 ? 3 : 0)) + (mtKwOk && cleanMt ? 5 : 0);
  add('Meta Title', mtPts, 11, cleanMt ? `${cleanMt.length}/65 ký tự${kw ? (mtKwOk ? ' · có từ khóa' : ' · thiếu từ khóa') : ''}` : 'Chưa có Meta Title');

  // 3. Meta Description (11)
  const mdLenOk = cleanMd.length >= 90 && cleanMd.length <= 165;
  const mdKwOk = kwIn(cleanMd);
  const mdPts = (mdLenOk ? 6 : (cleanMd.length > 0 ? 3 : 0)) + (mdKwOk && cleanMd ? 5 : 0);
  add('Meta Description', mdPts, 11, cleanMd ? `${cleanMd.length}/160 ký tự${kw ? (mdKwOk ? ' · có từ khóa' : ' · thiếu từ khóa') : ''}` : 'Chưa có Meta Description');

  // 4. Slug URL (7)
  const slugFmtOk = /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(cleanSlug) && cleanSlug.length <= 90;
  const slugKwOk = !kwSlug || cleanSlug.includes(kwSlug.split('-')[0]);
  const slugPts = (slugFmtOk ? 4 : 0) + (cleanSlug && slugKwOk ? 3 : 0);
  add('Slug URL sạch', slugPts, 7, cleanSlug ? `/${cleanSlug}` : 'Chưa có slug');

  // 5. Headings H2/H3 (14)
  const h2KwOk = !kw || h2Matches.some(h => kwIn(h));
  const h2Pts = (h2Matches.length >= 3 ? 9 : h2Matches.length >= 1 ? 5 : 0) + (h2Matches.length && h2KwOk ? 5 : 0);
  add('Cấu trúc H2 / H3', h2Pts, 14, `${h2Matches.length} H2 · ${h3Count} H3${kw && h2Matches.length ? (h2KwOk ? ' · H2 có từ khóa' : ' · H2 chưa có từ khóa') : ''}`);

  // 6. Độ dài nội dung (13)
  const target = Math.max(600, Number(wordCount) || 1200);
  const ratio = words / target;
  const wcPts = ratio >= 0.8 && ratio <= 1.65 ? 13 : ratio >= 0.6 ? 9 : words >= 300 ? 5 : 0;
  add('Độ dài bài viết', wcPts, 13, `${words} từ (mục tiêu ~${target} từ)`);

  // 7. Ảnh đại diện & Alt text (12)
  const thumbPts = (hasImage ? 6 : 0) + (cleanAlt.length >= 8 ? 6 : cleanAlt.length > 0 ? 3 : 0);
  add('Ảnh đại diện & Alt text', thumbPts, 12, `${hasImage ? 'Đã có ảnh' : 'Chưa có ảnh'} · ${cleanAlt ? `Alt (${cleanAlt.length} ký tự)` : 'Chưa có Alt'}`);

  // 8. Khả năng đọc, ảnh minh họa & FAQ (10)
  const readPts = (hasListOrTable ? 4 : 0) + (hasFaq ? 3 : 0) + (inlineImgCount >= 1 ? 3 : 0);
  add('Đọc lướt, FAQ & Ảnh minh họa', readPts, 10, `${hasListOrTable ? 'Có danh sách/bảng' : 'Nên thêm bullet/bảng'} · ${hasFaq ? 'Có FAQ' : 'Thiếu FAQ'} · ${inlineImgCount} ảnh trong bài`);

  // 9. Internal Link (8)
  const ilPts = internalLinkCount >= 2 ? 8 : internalLinkCount === 1 ? 5 : 0;
  add('Internal Link', ilPts, 8, internalLinkCount ? `${internalLinkCount} liên kết nội bộ` : 'Nên chèn 2–3 link bài liên quan');

  const total = Math.min(100, checks.reduce((s, c) => s + c.pts, 0));
  const verdict = total >= 80 ? 'Tốt' : total >= 60 ? 'Khá' : 'Cần cải thiện';
  return { total, verdict, checks, metrics: { words, h2Count: h2Matches.length, h3Count, inlineImgCount, internalLinkCount, hasFaq } };
}

export function formatSeoSkillMd(guide) {
  const g = guide || {};
  const bullets = arr => (Array.isArray(arr) && arr.length ? arr.map(x => `- ${String(x).trim()}`).join('\n') : '- (Chưa có ghi nhận)');
  const sections = Array.isArray(g.contentTypeRules) && g.contentTypeRules.length
    ? g.contentTypeRules.map(item => [
        `### ${String(item?.type || 'Bài SEO chung').trim()}`,
        item?.layout ? `- **Bố cục:** ${String(item.layout).trim()}` : '',
        ...(Array.isArray(item?.rules) ? item.rules.filter(Boolean).map(r => `- ${String(r).trim()}`) : []),
      ].filter(Boolean).join('\n')).join('\n\n')
    : '- Mở bài trả lời nhanh ý định tìm kiếm → Thân bài H2/H3 có dẫn chứng rõ ràng → FAQ → Kết bài & CTA.';

  return [
    '---',
    `name: ${SEO_SKILL_NAME}`,
    'description: Skill giọng văn, cấu trúc H2/H3 và quy tắc viết bài SEO Website học từ các bài mẫu SEO TOPCOM. Không cố định sản phẩm, giá hay nội dung cụ thể.',
    '---',
    '',
    '# Quy tắc viết bài SEO Website TOPCOM',
    '',
    '> **Nguyên tắc cốt lõi:** CHỈ học giọng văn biên tập SEO, cách triển khai H2/H3, mở bài, FAQ và CTA. KHÔNG cố định tên xe, giá bán, ưu đãi, ngày tháng hay chép câu từ bài mẫu.',
    '',
    '## Tổng quan giọng văn',
    `- **Tóm tắt:** ${g.summary || '—'}`,
    `- **Tông giọng:** ${g.tone || '—'}`,
    '',
    '## Cấu trúc khung bài SEO chung',
    bullets(g.structure),
    '',
    '## Bố cục & quy tắc theo loại bài SEO',
    sections,
    '',
    '## Mẫu mở bài (Intro)',
    bullets(g.introPatterns),
    '',
    '## Quy tắc đặt H2 / H3',
    bullets(g.headingRules),
    '',
    '## Mẫu CTA & điều hướng cuối bài',
    bullets(g.ctaPatterns),
    '',
    '## Nên làm',
    bullets(g.doRules),
    '',
    '## Cần tránh',
    bullets(g.dontRules),
    '',
  ].join('\n');
}

export function formatSeoDesignStyleSkillMd(style) {
  const s = style || {};
  const bullets = arr => (Array.isArray(arr) && arr.length ? arr.map(x => `- ${String(x).trim()}`).join('\n') : '- (Chưa có ghi nhận)');
  return [
    '---',
    `name: ${SEO_DESIGN_SKILL_NAME}`,
    'description: Skill phong cách ảnh đại diện (thumbnail) & ảnh minh họa SEO Website (khổ ngang 4:3 sạch thoáng) học từ các ảnh web TOPCOM. Tách biệt với Skill thiết kế Facebook.',
    '---',
    '',
    '# Phong cách ảnh đại diện & minh họa SEO Website TOPCOM',
    '',
    '> **Nguyên tắc cốt lõi:** CHỈ học ngôn ngữ thị giác biên tập web (bảng màu, ánh sáng, bố cục ngang 4:3, chất liệu nền, khoảng trống). Không làm kiểu poster khuyến mãi/hotline dày đặc như Facebook và không cố định xe hay giá cụ thể.',
    '',
    '## Tổng quan thẩm mỹ',
    `- **Tóm tắt:** ${s.summary || '—'}`,
    `- **Ánh sáng & Mood:** ${s.lightingMood || '—'}`,
    `- **Chất liệu / Bối cảnh nền:** ${s.backgroundStyle || '—'}`,
    `- **Typography (nếu dùng):** ${s.typographyStyle || '—'}`,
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

export function createSeoStudio({
  local,
  sourcePath,
  writable = false,
  dir,
  runTextEngine,
  cliModel = 'codex:default',
  fetcher = fetch,
  getBrandProfile = null,
  getDesignStyle: getFbDesignStyle = null,
  allowLoopback = false,
}) {
  local.exec(`
CREATE TABLE IF NOT EXISTS seo_samples(
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL,
  url TEXT NOT NULL DEFAULT '',
  format TEXT NOT NULL DEFAULT 'thong_tin',
  origin TEXT NOT NULL DEFAULT 'manual_import',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seo_style_guide(
  id TEXT PRIMARY KEY,
  guide_json TEXT NOT NULL,
  samples_count INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seo_design_samples(
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL DEFAULT '',
  file TEXT NOT NULL UNIQUE,
  mime TEXT NOT NULL DEFAULT 'image/png',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seo_design_style(
  id TEXT PRIMARY KEY,
  style_json TEXT NOT NULL,
  samples_count INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seo_article_meta(
  content_id TEXT PRIMARY KEY,
  meta_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seo_wp_taxonomies(
  kind TEXT NOT NULL,
  wp_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  slug TEXT NOT NULL,
  count INTEGER NOT NULL DEFAULT 0,
  parent INTEGER NOT NULL DEFAULT 0,
  site_url TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL,
  PRIMARY KEY(kind, wp_id)
);`);

  const nowIso = () => new Date().toISOString();
  const skillPath = () => join(dir, SEO_SKILL_REL);
  const designSkillPath = () => join(dir, SEO_DESIGN_SKILL_REL);

  function logUsage(session, model, usage) {
    const u = usage || {};
    local.prepare('INSERT INTO usage VALUES(?,?,?,?,?,?,?)').run(
      randomUUID(), session, model || null,
      u.prompt_tokens ?? u.input_tokens ?? u.input ?? null,
      u.completion_tokens ?? u.output_tokens ?? u.output ?? null,
      u.cache_read_tokens ?? u.prompt_tokens_details?.cached_tokens ?? u.cached ?? null,
      nowIso()
    );
  }

  function getStyleGuide() {
    const row = local.prepare("SELECT guide_json, samples_count, updated_at FROM seo_style_guide WHERE id='default'").get();
    if (!row) return null;
    const guide = safeJson(row.guide_json, null);
    if (!guide) return null;
    const sf = skillPath();
    const skillMarkdown = existsSync(sf) ? readFileSync(sf, 'utf8') : formatSeoSkillMd(guide);
    return { ...guide, samplesCount: row.samples_count, updatedAt: row.updated_at, skillName: SEO_SKILL_NAME, skillPath: SEO_SKILL_REL, skillMarkdown };
  }

  function getDesignStyle() {
    const row = local.prepare("SELECT style_json, samples_count, updated_at FROM seo_design_style WHERE id='default'").get();
    if (!row) return null;
    const style = safeJson(row.style_json, null);
    if (!style) return null;
    const sf = designSkillPath();
    const skillMarkdown = existsSync(sf) ? readFileSync(sf, 'utf8') : formatSeoDesignStyleSkillMd(style);
    return { ...style, samplesCount: row.samples_count, updatedAt: row.updated_at, skillName: SEO_DESIGN_SKILL_NAME, skillPath: SEO_DESIGN_SKILL_REL, skillMarkdown };
  }

  function getDesignSamples() {
    return local.prepare('SELECT id,label,file,mime,created_at FROM seo_design_samples ORDER BY created_at DESC').all()
      .map(r => ({ ...r, url: '/seo-design-samples/' + encodeURIComponent(r.file) }));
  }

  function uploadDesignSample({ name = '', dataUrl = '' } = {}) {
    const dm = String(dataUrl || '').match(/^data:(image\/(?:png|jpeg|jpg|webp));base64,([A-Za-z0-9+/=\s]+)$/i);
    if (!dm) throw Error('Chỉ chấp nhận ảnh PNG, JPG hoặc WebP');
    const buf = Buffer.from(dm[2].replace(/\s+/g, ''), 'base64');
    if (!buf.length || buf.length > MAX_IMG_BYTES) throw Error('Kích thước ảnh vượt quá giới hạn 5 MB');
    const folder = join(dir, 'data/seo-design-samples');
    mkdirSync(folder, { recursive: true });
    const hash = createHash('sha256').update(buf).digest('hex');
    const existingRows = local.prepare('SELECT id, label, file FROM seo_design_samples').all();
    for (const row of existingRows) {
      const p = join(folder, row.file);
      if (!existsSync(p)) continue;
      const existingHash = createHash('sha256').update(readFileSync(p)).digest('hex');
      if (existingHash === hash) {
        return { duplicate: true, skipped: true, id: row.id, label: row.label, file: row.file, url: '/seo-design-samples/' + encodeURIComponent(row.file) };
      }
    }
    if (existingRows.length >= MAX_DESIGN_SAMPLES) throw Error(`Tối đa ${MAX_DESIGN_SAMPLES} ảnh mẫu SEO. Hãy xóa bớt ảnh cũ trước.`);
    const mime = dm[1].toLowerCase() === 'image/jpg' ? 'image/jpeg' : dm[1].toLowerCase();
    const ext = mime.includes('png') ? '.png' : mime.includes('webp') ? '.webp' : '.jpg';
    const file = randomUUID() + ext;
    writeFileSync(join(folder, file), buf);
    const id = 'sds-' + randomUUID().slice(0, 12);
    const label = String(name || 'Ảnh thumbnail SEO mẫu').trim().slice(0, 120);
    const now = nowIso();
    local.prepare('INSERT INTO seo_design_samples(id,label,file,mime,created_at) VALUES(?,?,?,?,?)').run(id, label, file, mime, now);
    return { id, label, file, mime, url: '/seo-design-samples/' + encodeURIComponent(file), created_at: now };
  }

  function deleteDesignSample(id) {
    const row = local.prepare('SELECT file FROM seo_design_samples WHERE id=?').get(String(id || ''));
    if (row?.file && /^[a-f0-9-]{36}\.(png|jpe?g|webp)$/i.test(row.file)) {
      const p = join(dir, 'data/seo-design-samples', row.file);
      try { if (existsSync(p)) rmSync(p, { force: true }); } catch {}
    }
    local.prepare('DELETE FROM seo_design_samples WHERE id=?').run(String(id || ''));
    return { ok: true };
  }

  async function extractDesignStyle() {
    const rows = local.prepare('SELECT label, file FROM seo_design_samples ORDER BY created_at DESC LIMIT 20').all();
    if (!rows.length) throw Error('Chưa có ảnh mẫu SEO nào. Hãy tải lên 2–20 ảnh thumbnail/minh họa bài viết website trước.');
    const folder = join(dir, 'data/seo-design-samples');
    const imagePaths = rows.map(r => join(folder, r.file)).filter(p => existsSync(p));
    if (!imagePaths.length) throw Error('Không tìm thấy file ảnh mẫu SEO trên đĩa.');
    const prompt = [
      `Phân tích ${imagePaths.length} ảnh thumbnail & minh họa website đính kèm và đúc kết thành Skill phong cách ảnh SEO riêng (${SEO_DESIGN_SKILL_NAME}) cho TOPCOM.`,
      'QUY TẮC BẮT BUỘC:',
      '- Quan sát trung thực MÀU SẮC, ÁNH SÁNG, NỀN, BỐ CỤC NGANG, KHOẢNG TRỐNG và mức độ tối giản chữ của ảnh bài viết website thực tế.',
      '- Tách biệt với style poster Facebook: ưu tiên ảnh chụp/editorial sạch, dễ đọc ở kích thước thumbnail blog.',
      '- CHỈ học phong cách thị giác & quy tắc thiết kế. KHÔNG chép tên xe, giá bán hay chữ cố định.',
      '- CHỈ trả JSON hợp lệ đúng schema.',
    ].join('\n');
    const r = await runTextEngine([
      { role: 'system', content: 'Bạn là Art Director phân tích phong cách thumbnail SEO Website để tạo Skill thị giác tái sử dụng. Chỉ trả JSON thuần khớp schema, không đọc file hay chạy lệnh.' },
      { role: 'user', content: prompt },
    ], undefined, undefined, { taskKey: 'seo_design', jsonSchema: SEO_DESIGN_STYLE_SCHEMA, images: imagePaths });
    logUsage('seo-design-style', r.model || cliModel, r.usage);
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
    const skillMarkdown = formatSeoDesignStyleSkillMd(style);
    mkdirSync(join(dir, 'data/skills', SEO_DESIGN_SKILL_NAME), { recursive: true });
    writeFileSync(designSkillPath(), skillMarkdown, 'utf8');
    const now = nowIso();
    local.prepare('INSERT OR REPLACE INTO seo_design_style(id,style_json,samples_count,updated_at) VALUES(?,?,?,?)')
      .run('default', JSON.stringify(style), imagePaths.length, now);
    return { ...style, samplesCount: imagePaths.length, updatedAt: now, skillName: SEO_DESIGN_SKILL_NAME, skillPath: SEO_DESIGN_SKILL_REL, skillMarkdown };
  }

  function getArticleMeta(contentId) {
    const row = local.prepare('SELECT meta_json, updated_at FROM seo_article_meta WHERE content_id=?').get(String(contentId || ''));
    if (!row) return null;
    const meta = safeJson(row.meta_json, null);
    return meta ? { ...meta, updatedAt: row.updated_at } : null;
  }

  function getWpTaxonomies() {
    const rows = local.prepare('SELECT kind,wp_id,name,slug,count,parent,site_url,updated_at FROM seo_wp_taxonomies ORDER BY count DESC, name ASC').all();
    return {
      productCats: rows.filter(r => r.kind === 'product_cat'),
      postCats: rows.filter(r => r.kind === 'category'),
      syncedAt: rows[0]?.updated_at || '',
      siteUrl: rows[0]?.site_url || '',
    };
  }

  function resolveWpSiteUrl(explicitUrl = '') {
    const cand = String(explicitUrl || '').trim();
    if (cand) return cand;
    const brand = typeof getBrandProfile === 'function' ? getBrandProfile() : null;
    if (brand?.website) return String(brand.website).trim();
    const hasSrc = local.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fb_sources'").get();
    if (hasSrc) {
      const wpRow = local.prepare("SELECT url FROM fb_sources WHERE kind='wordpress' ORDER BY id LIMIT 1").get();
      if (wpRow?.url) return wpRow.url;
    }
    return 'https://topcompiaggio.com';
  }

  async function fetchWpTaxonomyList(base, endpoint) {
    const out = [];
    for (let page = 1; page <= 3; page++) {
      const res = await fetcher(`${base}/wp-json/wp/v2/${endpoint}?per_page=100&page=${page}&_fields=id,name,slug,count,parent`, {
        headers: { 'User-Agent': 'TOPCOM-AI-Leader/1.0' },
        signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
      });
      if (!res.ok) break;
      const list = await res.json().catch(() => []);
      if (!Array.isArray(list) || !list.length) break;
      out.push(...list);
      if (list.length < 100) break;
    }
    return out;
  }

  async function syncWpTaxonomies({ siteUrl = '' } = {}) {
    const u = assertSafeExternalUrl(resolveWpSiteUrl(siteUrl), { allowLoopback });
    const base = u.origin + u.pathname.replace(/\/+$/, '');
    const [rawProd, rawPost] = await Promise.all([
      fetchWpTaxonomyList(base, 'product_cat').catch(() => []),
      fetchWpTaxonomyList(base, 'categories').catch(() => []),
    ]);
    if (!rawProd.length && !rawPost.length) {
      throw Error(`Không quét được danh mục sản phẩm/bài viết từ ${base}`);
    }
    const now = nowIso();
    const decodeName = s => stripHtmlText(String(s || '')).slice(0, 120);
    const saveKind = (kind, items) => {
      local.prepare('DELETE FROM seo_wp_taxonomies WHERE kind=?').run(kind);
      const ins = local.prepare('INSERT OR REPLACE INTO seo_wp_taxonomies(kind,wp_id,name,slug,count,parent,site_url,updated_at) VALUES(?,?,?,?,?,?,?,?)');
      for (const it of items) {
        const id = Number(it?.id);
        if (!Number.isFinite(id) || id <= 0) continue;
        ins.run(kind, id, decodeName(it.name), String(it.slug || '').slice(0, 120), Number(it.count) || 0, Number(it.parent) || 0, base, now);
      }
    };
    if (rawProd.length) saveKind('product_cat', rawProd);
    if (rawPost.length) saveKind('category', rawPost);
    return getWpTaxonomies();
  }

  async function suggestInternalLinks({ keyword = '', topic = '', siteUrl = '', limit = 5 } = {}) {
    const u = assertSafeExternalUrl(resolveWpSiteUrl(siteUrl), { allowLoopback });
    const base = u.origin + u.pathname.replace(/\/+$/, '');
    const max = Math.min(8, Math.max(1, Number(limit) || 5));
    const rawQ = String(keyword || topic || '').trim().slice(0, 120);
    if (!rawQ) throw Error('Hãy nhập từ khóa chính hoặc chủ đề để gợi ý Internal Link');
    const words = rawQ.split(/\s+/).filter(Boolean);
    const queries = [rawQ];
    if (words.length >= 3) queries.push(words.slice(0, 2).join(' '));
    const brandWord = words.find(w => /^(vespa|piaggio|liberty|sprint|primavera|gts|gtv|medley|beverly|mp3|946)$/i.test(normPlain(w)));
    if (brandWord && !queries.includes(brandWord)) queries.push(brandWord);
    const seen = new Set();
    const out = [];
    for (const q of queries) {
      if (out.length >= max) break;
      let res = null;
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          res = await fetcher(`${base}/wp-json/wp/v2/posts?search=${encodeURIComponent(q)}&per_page=${max}&_fields=id,title,link,slug,excerpt`, {
            headers: { 'User-Agent': 'TOPCOM-AI-Leader/1.0' },
            signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
          });
          break;
        } catch (e) {
          if (attempt === 1) throw e;
        }
      }
      if (!res?.ok) continue;
      const list = await res.json().catch(() => []);
      if (!Array.isArray(list)) continue;
      for (const it of list) {
        const link = String(it?.link || '').trim();
        if (!link || seen.has(link)) continue;
        seen.add(link);
        out.push({
          id: Number(it.id) || 0,
          title: stripHtmlText(it?.title?.rendered || '').slice(0, 180),
          url: link,
          slug: String(it?.slug || '').slice(0, 140),
          excerpt: stripHtmlText(it?.excerpt?.rendered || '').slice(0, 200),
        });
        if (out.length >= max) break;
      }
    }
    return { items: out, siteUrl: base, query: rawQ };
  }

  async function saveImage({ dataUrl = '', url = '' } = {}) {
    let buf = null;
    let mime = 'image/png';
    if (String(dataUrl || '').trim()) {
      const dm = String(dataUrl).match(/^data:(image\/(?:png|jpeg|jpg|webp));base64,([A-Za-z0-9+/=\s]+)$/i);
      if (!dm) throw Error('Chỉ chấp nhận ảnh PNG, JPG hoặc WebP');
      mime = dm[1].toLowerCase() === 'image/jpg' ? 'image/jpeg' : dm[1].toLowerCase();
      buf = Buffer.from(dm[2].replace(/\s+/g, ''), 'base64');
    } else if (String(url || '').trim()) {
      const u = assertSafeExternalUrl(String(url).trim(), { allowLoopback });
      const res = await fetcher(u.href, {
        headers: { 'User-Agent': 'TOPCOM-AI-Leader/1.0' },
        redirect: 'follow',
        signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
      });
      if (!res.ok) throw Error(`Không tải được ảnh gốc (HTTP ${res.status})`);
      const ct = String(res.headers.get('content-type') || '').toLowerCase();
      if (ct.includes('webp')) mime = 'image/webp';
      else if (ct.includes('jpeg') || ct.includes('jpg')) mime = 'image/jpeg';
      else if (ct.includes('png')) mime = 'image/png';
      else if (/\.(jpe?g)(\?|$)/i.test(u.href)) mime = 'image/jpeg';
      else if (/\.webp(\?|$)/i.test(u.href)) mime = 'image/webp';
      else if (!/\.png(\?|$)/i.test(u.href)) throw Error('Link không phải ảnh PNG, JPG hoặc WebP hợp lệ');
      buf = Buffer.from(await res.arrayBuffer());
    } else {
      throw Error('Thiếu dữ liệu ảnh hoặc link ảnh');
    }
    if (!buf.length || buf.length > MAX_SAVE_IMG_BYTES) throw Error('Kích thước ảnh vượt quá giới hạn 8 MB');
    const ext = mime.includes('png') ? '.png' : mime.includes('webp') ? '.webp' : '.jpg';
    const file = randomUUID() + ext;
    const imgDir = join(dir, 'data/images');
    mkdirSync(imgDir, { recursive: true });
    writeFileSync(join(imgDir, file), buf);
    return { file, url: '/images/' + file, mime };
  }

  function saveArticleMeta(contentId, meta = {}) {
    const id = String(contentId || '').trim();
    if (!id) throw Error('Thiếu mã bài viết SEO');
    const prev = getArticleMeta(id) || {};
    const next = {
      category: SEO_CATEGORIES.some(c => c.key === (meta.category ?? prev.category)) ? (meta.category ?? prev.category) : 'thong_tin',
      wpCategory: String(meta.wpCategory ?? prev.wpCategory ?? '').trim().slice(0, 120),
      ratio: ['1.91:1', '16:9', '4:3'].includes(meta.ratio ?? prev.ratio) ? (meta.ratio ?? prev.ratio) : '1.91:1',
      productIds: Array.isArray(meta.productIds) ? meta.productIds.slice(0, 4).map(x => String(x || '').trim()).filter(Boolean) : (prev.productIds || []),
      catFields: (meta.catFields && typeof meta.catFields === 'object') ? meta.catFields : (prev.catFields || {}),
      keyword: String(meta.keyword ?? prev.keyword ?? '').trim().slice(0, 160),
      metaTitle: String(meta.metaTitle ?? prev.metaTitle ?? '').trim().slice(0, 120),
      metaDescription: String(meta.metaDescription ?? prev.metaDescription ?? '').trim().slice(0, 240),
      slug: String(meta.slug ?? prev.slug ?? '').trim().toLowerCase().replace(/[^a-z0-9-]+/g, '-').replace(/^-|-$/g, '').slice(0, 120),
      imageAlt: String(meta.imageAlt ?? prev.imageAlt ?? '').trim().slice(0, 240),
      wordCount: Math.min(3000, Math.max(600, Number(meta.wordCount ?? prev.wordCount ?? 1200) || 1200)),
      inlineImages: Array.isArray(meta.inlineImages)
        ? meta.inlineImages.slice(0, 4).map(it => ({
            section: String(it?.section || '').trim().slice(0, 160),
            alt: String(it?.alt || '').trim().slice(0, 200),
            caption: String(it?.caption || '').trim().slice(0, 240),
            prompt: String(it?.prompt || '').trim().slice(0, 1200),
            sourceHint: it?.sourceHint === 'wp' ? 'wp' : 'ai',
            file: it?.file && SEO_IMAGE_FILE_RE.test(String(it.file)) ? String(it.file) : '',
          })).filter(it => it.alt || it.prompt || it.section || it.file)
        : (prev.inlineImages || []),
    };
    if (meta.score && typeof meta.score === 'object') next.score = meta.score;
    else if (prev.score) next.score = prev.score;
    const now = nowIso();
    local.prepare('INSERT OR REPLACE INTO seo_article_meta(content_id,meta_json,updated_at) VALUES(?,?,?)')
      .run(id, JSON.stringify(next), now);
    return { ...next, updatedAt: now };
  }

  function getState() {
    const samples = local.prepare('SELECT id,title,body,url,format,origin,created_at FROM seo_samples ORDER BY created_at DESC LIMIT 60').all();
    const designSamples = getDesignSamples();
    const showrooms = local.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fb_showrooms'").get()
      ? local.prepare('SELECT id,name,region,address,hotline FROM fb_showrooms ORDER BY name').all()
      : [];
    const productsCount = local.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fb_catalog'").get()
      ? local.prepare("SELECT count(*) n FROM fb_catalog WHERE kind='product'").get().n
      : 0;
    const wpTaxonomies = getWpTaxonomies();
    return {
      samples,
      designSamples,
      styleGuide: getStyleGuide(),
      designStyle: getDesignStyle(),
      categories: SEO_CATEGORIES,
      wpTaxonomies,
      showrooms,
      counts: {
        samples: local.prepare('SELECT count(*) n FROM seo_samples').get().n,
        designSamples: designSamples.length,
        products: productsCount,
        productCats: wpTaxonomies.productCats.length,
        postCats: wpTaxonomies.postCats.length,
      },
    };
  }

  function importSamples({ text = '', files = [], format = 'thong_tin' } = {}) {
    const fmt = SEO_CATEGORIES.some(c => c.key === format) ? format : 'thong_tin';
    const collected = [];
    if (String(text || '').trim()) collected.push(...parseSampleImportText(text));
    if (Array.isArray(files)) {
      for (const f of files.slice(0, MAX_FILES)) {
        if (!f || typeof f.content !== 'string') continue;
        collected.push(...parseSampleImportText(f.content, f.name || ''));
      }
    }
    const seen = new Set();
    const unique = [];
    for (const p of collected) {
      const k = String(p.body || '').replace(/\s+/g, ' ').trim().toLowerCase();
      if (!k || seen.has(k)) continue;
      seen.add(k);
      unique.push(p);
      if (unique.length >= 40) break;
    }
    if (!unique.length) throw Error('Không tìm thấy bài SEO mẫu hợp lệ (tối thiểu 20 ký tự)');
    const now = nowIso();
    const ins = local.prepare('INSERT INTO seo_samples(id,title,body,url,format,origin,created_at) VALUES(?,?,?,?,?,?,?)');
    const items = [];
    for (const p of unique) {
      const id = 'seo-smp-' + randomUUID().slice(0, 10);
      ins.run(id, String(p.title || '').slice(0, 160), String(p.body || '').slice(0, 8000), '', fmt, 'manual_import', now);
      items.push({ id, title: p.title, format: fmt });
    }
    return { count: items.length, items };
  }

  async function importSamplesFromUrls({ urls, format = 'thong_tin' } = {}) {
    const fmt = SEO_CATEGORIES.some(c => c.key === format) ? format : 'thong_tin';
    const rawList = Array.isArray(urls) ? urls : String(urls || '').split(/\r?\n/);
    const clean = [...new Set(rawList.map(x => String(x || '').trim()).filter(Boolean))].slice(0, MAX_URLS);
    if (!clean.length) throw Error('Vui lòng nhập ít nhất 1 link bài viết website');
    const now = nowIso();
    const up = local.prepare(`
      INSERT INTO seo_samples(id,title,body,url,format,origin,created_at)
      VALUES(?,?,?,?,?,?,?)
      ON CONFLICT(id) DO UPDATE SET title=excluded.title, body=excluded.body, format=excluded.format, created_at=excluded.created_at
    `);
    const results = [];
    let count = 0;
    for (const rawUrl of clean) {
      let u;
      try { u = assertSafeExternalUrl(rawUrl, { allowLoopback }); }
      catch (e) { results.push({ url: rawUrl, ok: false, error: e.message }); continue; }
      try {
        const res = await fetcher(u.href, { headers: { 'User-Agent': 'TOPCOM-AI-Leader/1.0' }, redirect: 'follow', signal: AbortSignal.timeout(FETCH_TIMEOUT_MS) });
        if (!res.ok) { results.push({ url: u.href, ok: false, status: res.status, error: `HTTP ${res.status}` }); continue; }
        const extracted = extractArticleFromHtml(await res.text());
        if (!extracted.body || extracted.body.length < 60) {
          results.push({ url: u.href, ok: false, error: 'Không bóc được nội dung bài viết đủ dài từ trang này' });
          continue;
        }
        up.run('seo-url-' + slugId(u.href), extracted.title || u.hostname, extracted.body, u.href, fmt, 'url_scan', now);
        count++;
        results.push({ url: u.href, ok: true, title: extracted.title });
      } catch (e) {
        results.push({ url: u.href, ok: false, error: e.message || 'Không tải được URL' });
      }
    }
    return { count, results };
  }

  function deleteSample(id) {
    local.prepare('DELETE FROM seo_samples WHERE id=?').run(String(id || ''));
    return { ok: true };
  }

  async function extractStyleGuide() {
    const samples = local.prepare('SELECT title, body, format FROM seo_samples ORDER BY created_at DESC LIMIT 10').all();
    if (!samples.length) throw Error('Chưa có bài SEO mẫu nào. Hãy dán bài mẫu, tải file hoặc nhập link bài blog/website trước.');
    const packed = samples.map((s, i) => `[Bài SEO mẫu ${i + 1} · ${s.format}]\n${s.title}\n${String(s.body || '').slice(0, 1800)}`).join('\n\n---\n\n');
    const prompt = [
      'Phân tích các bài viết SEO Website sau và rút trích thành Skill giọng văn & cấu trúc SEO tái sử dụng.',
      'QUY TẮC BẮT BUỘC:',
      '- CHỈ học: giọng văn chuyên môn/tư vấn, cấu trúc mở bài → H2/H3 → FAQ → CTA, bố cục theo từng loại bài (contentTypeRules), cách đặt heading và quy tắc viết dễ đọc chuẩn SEO.',
      '- TUYỆT ĐỐI KHÔNG đưa tên xe cụ thể, giá bán, khuyến mãi, ngày tháng, địa chỉ hay chép câu từ bài mẫu.',
      '- CHỈ trả JSON hợp lệ đúng schema.',
      '',
      packed,
    ].join('\n');
    const r = await runTextEngine([
      { role: 'system', content: 'Bạn là biên tập viên SEO phân tích văn phong bài dài để tạo Skill tái sử dụng. Chỉ học giọng văn, cấu trúc và quy tắc; không cố định nội dung. Chỉ trả JSON thuần.' },
      { role: 'user', content: prompt },
    ], undefined, undefined, { taskKey: 'seo_voice', jsonSchema: SEO_STYLE_SCHEMA });
    logUsage('seo-style-guide', r.model || cliModel, r.usage);
    const p = parseAiJson(r.text);
    const arr = (x, max = 6) => Array.isArray(x) ? x.slice(0, max).map(v => String(v || '').trim().slice(0, 220)).filter(Boolean) : [];
    const guide = {
      summary: String(p?.summary || '').slice(0, 600),
      tone: String(p?.tone || '').slice(0, 300),
      structure: arr(p?.structure, 8),
      contentTypeRules: Array.isArray(p?.contentTypeRules)
        ? p.contentTypeRules.slice(0, 6).map(it => ({ type: String(it?.type || '').trim().slice(0, 80), layout: String(it?.layout || '').trim().slice(0, 260), rules: arr(it?.rules, 5) })).filter(x => x.type || x.layout || x.rules.length)
        : [],
      introPatterns: arr(p?.introPatterns, 6),
      headingRules: arr(p?.headingRules, 6),
      ctaPatterns: arr(p?.ctaPatterns, 6),
      doRules: arr(p?.doRules, 6),
      dontRules: arr(p?.dontRules, 6),
    };
    const skillMarkdown = formatSeoSkillMd(guide);
    mkdirSync(join(dir, 'data/skills', SEO_SKILL_NAME), { recursive: true });
    writeFileSync(skillPath(), skillMarkdown, 'utf8');
    const now = nowIso();
    local.prepare('INSERT OR REPLACE INTO seo_style_guide(id,guide_json,samples_count,updated_at) VALUES(?,?,?,?)')
      .run('default', JSON.stringify(guide), samples.length, now);
    return { ...guide, samplesCount: samples.length, updatedAt: now, skillName: SEO_SKILL_NAME, skillPath: SEO_SKILL_REL, skillMarkdown };
  }

  async function generateSeoArticle(body = {}) {
    const keyword = String(body.keyword || '').trim().slice(0, 160);
    const topic = String(body.topic || '').trim().slice(0, 800);
    if (!keyword && !topic) throw Error('Vui lòng nhập từ khóa chính hoặc chủ đề bài SEO');
    const secondaryKeywords = String(body.secondaryKeywords || '').trim().slice(0, 300);
    const category = SEO_CATEGORIES.some(c => c.key === body.category) ? body.category : 'thong_tin';
    const catInfo = SEO_CATEGORIES.find(c => c.key === category);
    const wordCount = Math.min(2500, Math.max(600, Number(body.wordCount) || 1200));
    const extraNotes = String(body.extraNotes || '').trim().slice(0, 600);
    const customProduct = String(body.customProduct || '').trim().slice(0, 200);
    const wpCategory = String(body.wpCategory || '').trim().slice(0, 120);
    const ratio = ['1.91:1', '16:9', '4:3'].includes(body.ratio) ? body.ratio : '1.91:1';
    const rawCatFields = (body.catFields && typeof body.catFields === 'object') ? body.catFields : {};
    const catFields = Object.fromEntries(Object.entries(rawCatFields).slice(0, 8).map(([k, v]) => [String(k).slice(0, 40), String(v || '').trim().slice(0, 400)]).filter(([, v]) => v));
    const ids = [...new Set((Array.isArray(body.productIds) ? body.productIds : []).map(x => String(x || '').trim()).filter(Boolean))].slice(0, 4);
    const hasCat = local.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fb_catalog'").get();
    const products = (hasCat && ids.length)
      ? ids.map(id => local.prepare('SELECT id,name,brand,price_text,summary,url,image_url FROM fb_catalog WHERE id=?').get(id)).filter(Boolean)
      : [];
    const brand = typeof getBrandProfile === 'function' ? getBrandProfile() : { brand: 'TOPCOM' };
    const styleGuide = getStyleGuide();
    const designStyle = getDesignStyle() || (typeof getFbDesignStyle === 'function' ? getFbDesignStyle() : null);

    const categoryStructureRule = category === 'so_sanh'
      ? 'BẮT BUỘC có một bảng so sánh Markdown đặt 2 mẫu xe A và B cạnh nhau theo các tiêu chí phù hợp (giá niêm yết nếu có dữ liệu, thương hiệu, thiết kế/tiện ích, đối tượng phù hợp) và một mục "Nên chọn mẫu xe nào?".'
      : category === 'san_pham'
        ? 'BẮT BUỘC có bảng tóm tắt thông tin/thông số nổi bật (CHỈ dùng dữ liệu được cung cấp, không bịa thông số) và một mục "Ưu điểm & Điểm cần cân nhắc".'
        : category === 'khuyen_mai'
          ? 'CHỈ nêu ưu đãi, thời gian, điều kiện có trong dữ liệu đầu vào; nếu thiếu con số thì nhắc khách liên hệ hotline/showroom.'
          : category === 'dich_vu'
            ? 'Nêu rõ dấu hiệu nhận biết, quy trình kiểm tra theo từng bước (bullet/bảng mốc) và lời khuyên an toàn.'
            : '';
    const ratioLabel = ratio === '1.91:1' ? 'ngang 1.91:1 (1200×630 px, chuẩn thumbnail blog/OG)' : ratio === '16:9' ? 'ngang 16:9 (1280×720 px)' : 'ngang 4:3 (1448×1086 px)';

    const systemPrompt = [
      'Bạn là chuyên gia biên tập SEO Website tại Việt Nam cho đại lý Piaggio / Vespa TOPCOM.',
      'QUY TẮC SEO BẮT BUỘC:',
      `1. Viết bài chuẩn SEO dài khoảng ${wordCount} từ bằng tiếng Việt tự nhiên, định dạng Markdown rõ ràng (H1 #, H2 ##, H3 ###, bullet, bảng khi hợp lý, mục Câu hỏi thường gặp FAQ, CTA kết bài).`,
      categoryStructureRule ? `1b. ${categoryStructureRule}` : '',
      '2. Từ khóa chính xuất hiện tự nhiên ở Title, Meta Description, đoạn mở đầu và ít nhất 1 thẻ H2 — không nhồi nhét.',
      '3. metaTitle tối đa 65 ký tự, metaDescription tối đa 160 ký tự, slug không dấu dạng kebab-case.',
      '4. TUYỆT ĐỐI KHÔNG bịa giá bán, số tiền giảm, khuyến mãi, thông số kỹ thuật hay chính sách không có trong dữ liệu đầu vào.',
      `5. \`imagePrompt\`: prompt tạo ảnh đại diện khổ ${ratioLabel} cho bài SEO — phong cách biên tập website theo Skill ảnh SEO, chừa vùng đặt logo TOPCOM góc trên trái và dải tiêu đề gọn (không làm poster hotline/khuyến mãi kiểu Facebook).`,
      '6. `imageAlt`: thẻ Alt tiếng Việt ngắn gọn, mô tả đúng ảnh đại diện và chứa tự nhiên từ khóa chính (8–120 ký tự).',
      `7. \`inlineImages\`: đề xuất đúng 2–3 ảnh minh họa trong bài (\`section\` là tên thẻ H2 chính xác trong bài, \`alt\` tiếng Việt mô tả ảnh, \`caption\` chú thích ngắn dưới ảnh kiểu website, \`prompt\` mô tả ảnh ${ratioLabel} sạch không chữ, \`sourceHint\`: 'wp' nếu nên dùng ảnh sản phẩm gốc từ WP, 'ai' nếu là ảnh minh họa khái niệm/bối cảnh).`,
      '8. CHỈ trả JSON hợp lệ đúng schema.',
    ].filter(Boolean).join('\n');

    const userPrompt = [
      JSON.stringify({
        brand: { name: brand.brand, hotline: brand.hotline, website: brand.website, address: brand.address },
        category: `${catInfo.label} (${catInfo.desc})`,
        wpCategory: wpCategory || null,
        primaryKeyword: keyword || null,
        secondaryKeywords: secondaryKeywords || null,
        topic: topic || null,
        targetWords: wordCount,
        categoryFields: Object.keys(catFields).length ? catFields : null,
        products: products.length ? products.map((p, idx) => ({ role: category === 'so_sanh' ? (idx === 0 ? 'Xe A' : idx === 1 ? 'Xe B' : 'Xe khác') : 'Sản phẩm chính', name: p.name, brand: p.brand, price_text: p.price_text, summary: String(p.summary || '').slice(0, 500), url: p.url })) : (customProduct ? [{ name: customProduct }] : []),
        extraNotes: extraNotes || null,
      }, null, 2),
      styleGuide
        ? `\nSkill giọng văn & cấu trúc SEO (${styleGuide.skillPath} — CHỈ áp dụng văn phong, bố cục H2/H3 & quy tắc, không chép nội dung cũ):\n${String(styleGuide.skillMarkdown || formatSeoSkillMd(styleGuide)).slice(0, 3500)}`
        : '\nPhong cách mặc định: chuyên nghiệp, dễ hiểu, giải đáp đúng ý định tìm kiếm, tách đoạn ngắn 2–4 dòng.',
      designStyle ? `\nGợi ý màu/phong cách ảnh SEO (${designStyle.skillName}): ${designStyle.summary} · Bảng màu: ${(designStyle.colorPalette || []).join(', ')}` : '',
    ].filter(Boolean).join('\n');

    const r = await runTextEngine([
      { role: 'system', content: systemPrompt },
      { role: 'user', content: userPrompt },
    ], undefined, undefined, { taskKey: 'seo_write', jsonSchema: SEO_ARTICLE_SCHEMA });
    logUsage('seo-studio-generate', r.model || cliModel, r.usage);
    const p = parseAiJson(r.text);
    const article = {
      title: String(p?.title || keyword || topic).trim().slice(0, 200),
      metaTitle: String(p?.metaTitle || p?.title || '').trim().slice(0, 75),
      metaDescription: String(p?.metaDescription || '').trim().slice(0, 180),
      slug: String(p?.slug || '').trim().toLowerCase().replace(/[^a-z0-9-]+/g, '-').replace(/^-|-$/g, '').slice(0, 120),
      outline: Array.isArray(p?.outline) ? p.outline.slice(0, 14).map(x => String(x || '').trim()).filter(Boolean) : [],
      body: String(p?.body || '').trim(),
      imagePrompt: String(p?.imagePrompt || '').trim().slice(0, 3000),
      imageAlt: String(p?.imageAlt || keyword || p?.title || '').trim().slice(0, 180),
      inlineImages: Array.isArray(p?.inlineImages)
        ? p.inlineImages.slice(0, 3).map(it => ({
            section: String(it?.section || '').trim().slice(0, 160),
            alt: String(it?.alt || '').trim().slice(0, 180),
            caption: String(it?.caption || it?.alt || '').trim().slice(0, 220),
            prompt: String(it?.prompt || '').trim().slice(0, 1200),
            sourceHint: it?.sourceHint === 'wp' ? 'wp' : 'ai',
            file: '',
          })).filter(it => it.prompt || it.alt)
        : [],
    };
    const score = scoreSeoArticle({
      title: article.title,
      metaTitle: article.metaTitle,
      metaDescription: article.metaDescription,
      slug: article.slug,
      body: article.body,
      keyword,
      wordCount,
      hasImage: false,
      imageAlt: article.imageAlt,
      siteUrl: brand.website,
    });
    return {
      article,
      score,
      products,
      ratio,
      category,
      model: r.model || cliModel,
      usage: r.usage || null,
    };
  }

  function saveDraft({ title, body, imageFile = null, metaTitle = '', metaDescription = '', slug = '', imageAlt = '', keyword = '', wordCount = 1200, inlineImages = [], category = 'thong_tin', catFields = {}, productIds = [], wpCategory = '', ratio = '1.91:1' } = {}) {
    if (!writable || !sourcePath || !existsSync(sourcePath)) throw Error('Chưa có cơ sở dữ liệu bài viết để lưu nháp');
    const cleanTitle = String(title || '').trim().slice(0, 240);
    const cleanBody = String(body || '').trim();
    if (!cleanTitle || !cleanBody) throw Error('Cần đủ tiêu đề và nội dung bài SEO');
    const validImg = imageFile && SEO_IMAGE_FILE_RE.test(String(imageFile)) && existsSync(join(dir, 'data/images', String(imageFile))) ? String(imageFile) : '';
    const brand = typeof getBrandProfile === 'function' ? getBrandProfile() : null;
    const db = new DatabaseSync(sourcePath);
    try {
      const biz = db.prepare("SELECT DISTINCT biz_id FROM dna_profile WHERE status='active'").all();
      if (biz.length !== 1) throw Error('Cần xác định doanh nghiệp');
      const id = randomUUID();
      const now = nowIso();
      db.prepare("INSERT INTO content_item(id,biz_id,title,body,kind,channel,status,agent_key,created_at,updated_at) VALUES(?,?,?,?,'seo_article','website','draft','seo_studio',?,?)")
        .run(id, biz[0].biz_id, cleanTitle, cleanBody, now, now);
      if (validImg) {
        db.exec('CREATE TABLE IF NOT EXISTS manual_image(article TEXT, revision TEXT, file TEXT UNIQUE)');
        db.prepare('INSERT OR IGNORE INTO manual_image(article,revision,file) VALUES(?,?,?)').run(id, now, validImg);
      }
      const score = scoreSeoArticle({
        title: cleanTitle,
        metaTitle: metaTitle || cleanTitle,
        metaDescription,
        slug,
        body: cleanBody,
        keyword,
        wordCount,
        hasImage: Boolean(validImg),
        imageAlt,
        siteUrl: brand?.website || '',
      });
      saveArticleMeta(id, { category, catFields, productIds, wpCategory, ratio, keyword, metaTitle: metaTitle || cleanTitle, metaDescription, slug, imageAlt, wordCount, inlineImages, score });
      return { id, title: cleanTitle, score };
    } finally {
      db.close();
    }
  }

  return {
    getState,
    getWpTaxonomies,
    syncWpTaxonomies,
    suggestInternalLinks,
    saveImage,
    importSamples,
    importSamplesFromUrls,
    deleteSample,
    uploadDesignSample,
    deleteDesignSample,
    extractDesignStyle,
    getDesignStyle,
    getArticleMeta,
    saveArticleMeta,
    scoreSeoArticle,
    extractStyleGuide,
    generateSeoArticle,
    saveDraft,
  };
}
