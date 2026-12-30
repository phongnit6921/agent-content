/* TOPCOM SEO Website Studio UI - 3 modes (Tạo bài SEO 5 steps động | Nguồn & Học giọng/Ảnh SEO | Kho bài viết grid) */
const seoStudioState = {
  loaded: false,
  loading: false,
  data: null,
  viewMode: 'compose', // 'compose' | 'sources' | 'articles'
  sourcesTab: 'voice', // 'voice' | 'design'
  step: 'content', // 'content' | 'write' | 'image' | 'edit' | 'save'
  // Composer (Step 1)
  category: 'thong_tin',
  wpCategory: '',
  productCatFilter: '',
  keyword: '',
  secondaryKeywords: '',
  topic: '',
  wordCount: 1200,
  productIds: [], // For 'so_sanh': [idA, idB]; 'san_pham': [idMain]; others: multi-tag up to 4
  productQuery: '',
  productDropdownOpen: false,
  compareQueryA: '',
  compareQueryB: '',
  compareOpenSlot: '', // '' | 'A' | 'B'
  customProduct: '',
  customCompareA: '',
  customCompareB: '',
  catFields: {},
  extraNotes: '',
  // Generation & Sync
  syncingWp: false,
  generating: false,
  extracting: false,
  uploadingDesign: false,
  extractingDesign: false,
  imaging: false,
  inlineImagingIdx: -1,
  linkingBusy: false,
  internalLinkItems: [],
  saving: false,
  article: null,
  model: '',
  // Step 3 Image options
  ratio: '1.91:1', // '1.91:1' (default OG/blog) | '16:9' | '4:3'
  imageStyleMode: 'branded', // 'branded' (dải tiêu đề + logo theo Skill web) | 'clean' (sạch không chữ)
  useProductRef: true,
  image: null,
  attachImage: true,
  imagePrompt: '',
  inlineSources: {}, // { [idx]: 'ai' | 'wp' | 'upload' }
  inlineStampLogo: {}, // { [idx]: boolean }
  inlineWpUrl: {}, // { [idx]: string }
  savedArticle: null,
  editingArticle: null,
  // Voice learning form
  sampleForm: { text: '', urls: '', files: [], format: 'thong_tin' },
};

const SEO_STEPS = [
  ['content', 'Từ khóa & Chủ đề'],
  ['write', 'Viết bài SEO'],
  ['image', 'Ảnh & Minh họa'],
  ['edit', 'Chỉnh sửa & Meta'],
  ['save', 'Lưu bài'],
];

const SEO_RATIOS = [
  ['1.91:1', '1.91:1 · Blog/OG (1200×630)'],
  ['16:9', '16:9 · Ngang rộng (1280×720)'],
  ['4:3', '4:3 · Cổ điển (1448×1086)'],
];

const SEO_CATEGORY_FIELDS = {
  thong_tin: [
    { key: 'issueContext', label: 'Tình huống / Vấn đề cần giải đáp', placeholder: 'vd: Kẹt yên, mặc váy dài đi xe, để xe ngoài trời lâu ngày...' },
    { key: 'targetModel', label: 'Đời xe / Đối tượng áp dụng', placeholder: 'vd: Piaggio Liberty mọi đời, người mới mua xe...' },
  ],
  san_pham: [
    { key: 'reviewAngle', label: 'Góc đánh giá chính', placeholder: 'vd: Cốp & tiện đi làm, vận hành phố, ưu & nhược điểm sau 6 tháng...' },
    { key: 'targetBuyer', label: 'Phù hợp với ai nhất?', placeholder: 'vd: Nhân viên văn phòng, khách cao 1m6–1m75...' },
  ],
  so_sanh: [
    { key: 'compareCriteria', label: 'Tiêu chí muốn nhấn mạnh khi so sánh', placeholder: 'vd: Giá bán, thiết kế, cốp xe, mức tiêu hao, chiều cao yên, chi phí bảo dưỡng...' },
    { key: 'buyerDilemma', label: 'Băn khoăn của khách hàng', placeholder: 'vd: Đang phân vân giữa xe gọn đi phố hay xe bánh lớn đi xa...' },
  ],
  khuyen_mai: [
    { key: 'promoName', label: 'Tên chương trình / Gói ưu đãi', placeholder: 'vd: Ưu đãi trả góp 0%, tặng phụ kiện chính hãng...' },
    { key: 'promoWindow', label: 'Thời gian & địa điểm áp dụng', placeholder: 'vd: Đến hết 31/12 tại 231 Lê Duẩn & Tây Sơn...' },
    { key: 'promoTerms', label: 'Điều kiện / Quà tặng đã xác nhận', placeholder: 'vd: Áp dụng cho khách đặt cọc trực tiếp (không tự bịa số tiền)' },
  ],
  dich_vu: [
    { key: 'serviceIssue', label: 'Dấu hiệu / Hạng mục dịch vụ', placeholder: 'vd: Tay phanh thay đổi hành trình, bảo dưỡng 5.000 km, cứu hộ đường xa...' },
    { key: 'servicePromise', label: 'Lưu ý xưởng / Cam kết chính hãng', placeholder: 'vd: Phụ tùng Piaggio chính hãng, kiểm tra an toàn trước khi giao xe...' },
  ],
  kinh_nghiem: [
    { key: 'costOrTopic', label: 'Bài toán / Kinh nghiệm trọng tâm', placeholder: 'vd: Chi phí nuôi xe 3 năm, kinh nghiệm mua xe cũ, chọn màu giữ giá...' },
    { key: 'practicalTip', label: 'Mẹo thực tế cần đưa vào bài', placeholder: 'vd: Cách kiểm tra hồ sơ, cổ lái, vành và lịch sử bảo dưỡng...' },
  ],
  tin_tuc: [
    { key: 'newsHighlight', label: 'Điểm mới / Sự kiện chính', placeholder: 'vd: Ra mắt màu mới 2026, phiên bản giới hạn, ngày hội lái thử...' },
    { key: 'newsDate', label: 'Thời điểm / Khu vực liên quan', placeholder: 'vd: Tháng 12/2026 tại Việt Nam / Hà Nội...' },
  ],
  lich_su: [
    { key: 'eraMilestone', label: 'Cột mốc / Giai đoạn lịch sử', placeholder: 'vd: Từ 1946 đến nay, dòng 946 huyền thoại, di sản thiết kế Ý...' },
    { key: 'heritageStory', label: 'Câu chuyện / Biểu tượng nổi bật', placeholder: 'vd: Vì sao giới sưu tầm giữ nguyên bản thay vì phục chế...' },
  ],
};

function seoToast(msg, type = 'info') {
  if (typeof window.showToast === 'function' && msg) window.showToast(msg, type, 5000);
}

async function seoApi(path, method, body) {
  const opts = { method: method || 'GET' };
  if (body !== undefined) {
    opts.headers = { 'Content-Type': 'application/json' };
    opts.body = JSON.stringify(body);
  }
  const r = await fetch('/api/seo/' + path, opts);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(j.error || ('HTTP ' + r.status));
  return j;
}

function seoNorm(s) {
  return String(s || '').normalize('NFD').replace(/\p{M}/gu, '').replace(/đ/g, 'd').replace(/Đ/g, 'D').toLowerCase();
}

function seoCatalog() {
  const list = (typeof deskState === 'object' && Array.isArray(deskState.fbState?.catalog)) ? deskState.fbState.catalog : [];
  return list.filter(p => !p.kind || p.kind === 'product');
}

function seoSelectedProducts() {
  const map = new Map(seoCatalog().map(p => [p.id, p]));
  return (seoStudioState.productIds || []).map(id => map.get(id)).filter(Boolean);
}

function seoBrandLogoUrl() {
  return (typeof deskState === 'object' && deskState.fbState?.brand?.logoUrl) || '';
}

function seoSiteUrl() {
  return (typeof deskState === 'object' && deskState.fbState?.brand?.website) || 'https://topcompiaggio.com';
}

window.seoScoreClient = function({ title = '', metaTitle = '', metaDescription = '', slug = '', body = '', keyword = '', wordCount = 1200, hasImage = false, imageAlt = '', siteUrl = '' } = {}) {
  const cleanTitle = String(title || '').trim();
  const cleanMt = String(metaTitle || '').trim();
  const cleanMd = String(metaDescription || '').trim();
  const cleanSlug = String(slug || '').trim();
  const cleanBody = String(body || '').trim();
  const cleanAlt = String(imageAlt || '').trim();
  const kw = seoNorm(keyword).trim();
  const kwSlug = kw.replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const plainBody = cleanBody.replace(/```[\s\S]*?```/g, ' ').replace(/!\[[^\]]*\]\([^)]*\)/g, ' ').replace(/[#>*_`|~-]+/g, ' ').replace(/\s+/g, ' ').trim();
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
  const kwIn = t => !kw || seoNorm(t).includes(kw);
  const checks = [];
  const add = (label, pts, max, note) => checks.push({ label, pts, max, ok: pts >= max, note });
  add('Tiêu đề H1', (cleanTitle ? 5 : 0) + (cleanTitle.length >= 20 && cleanTitle.length <= 120 ? 4 : 0) + (kwIn(cleanTitle) ? 5 : 0), 14, cleanTitle ? `${cleanTitle.length} ký tự${kw ? (kwIn(cleanTitle) ? ' · có từ khóa' : ' · thiếu từ khóa') : ''}` : 'Chưa có tiêu đề');
  add('Meta Title', (cleanMt.length >= 30 && cleanMt.length <= 65 ? 6 : cleanMt.length > 0 ? 3 : 0) + (kwIn(cleanMt) && cleanMt ? 5 : 0), 11, cleanMt ? `${cleanMt.length}/65 ký tự${kw ? (kwIn(cleanMt) ? ' · có từ khóa' : ' · thiếu từ khóa') : ''}` : 'Chưa có Meta Title');
  add('Meta Description', (cleanMd.length >= 90 && cleanMd.length <= 165 ? 6 : cleanMd.length > 0 ? 3 : 0) + (kwIn(cleanMd) && cleanMd ? 5 : 0), 11, cleanMd ? `${cleanMd.length}/160 ký tự${kw ? (kwIn(cleanMd) ? ' · có từ khóa' : ' · thiếu từ khóa') : ''}` : 'Chưa có Meta Description');
  add('Slug URL sạch', (/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(cleanSlug) && cleanSlug.length <= 90 ? 4 : 0) + (cleanSlug && (!kwSlug || cleanSlug.includes(kwSlug.split('-')[0])) ? 3 : 0), 7, cleanSlug ? '/' + cleanSlug : 'Chưa có slug');
  add('Cấu trúc H2 / H3', (h2Matches.length >= 3 ? 9 : h2Matches.length >= 1 ? 5 : 0) + (h2Matches.length && (!kw || h2Matches.some(kwIn)) ? 5 : 0), 14, `${h2Matches.length} H2 · ${h3Count} H3`);
  const target = Math.max(600, Number(wordCount) || 1200);
  const ratio = words / target;
  add('Độ dài bài viết', ratio >= 0.8 && ratio <= 1.65 ? 13 : ratio >= 0.6 ? 9 : words >= 300 ? 5 : 0, 13, `${words} từ (mục tiêu ~${target} từ)`);
  add('Ảnh đại diện & Alt text', (hasImage ? 6 : 0) + (cleanAlt.length >= 8 ? 6 : cleanAlt.length > 0 ? 3 : 0), 12, `${hasImage ? 'Đã có ảnh' : 'Chưa có ảnh'} · ${cleanAlt ? 'Alt (' + cleanAlt.length + ' ký tự)' : 'Chưa có Alt'}`);
  add('Đọc lướt, FAQ & Ảnh minh họa', (hasListOrTable ? 4 : 0) + (hasFaq ? 3 : 0) + (inlineImgCount >= 1 ? 3 : 0), 10, `${hasListOrTable ? 'Có bullet/bảng' : 'Thiếu bullet/bảng'} · ${hasFaq ? 'Có FAQ' : 'Thiếu FAQ'} · ${inlineImgCount} ảnh trong bài`);
  add('Internal Link', internalLinkCount >= 2 ? 8 : internalLinkCount === 1 ? 5 : 0, 8, internalLinkCount ? `${internalLinkCount} liên kết nội bộ` : 'Nên chèn 2–3 link bài liên quan');
  const total = Math.min(100, checks.reduce((s, c) => s + c.pts, 0));
  const verdict = total >= 80 ? 'Tốt' : total >= 60 ? 'Khá' : 'Cần cải thiện';
  return { total, verdict, checks, metrics: { words, h2Count: h2Matches.length, h3Count, inlineImgCount, internalLinkCount, hasFaq } };
};

function seoScoreTone(total) {
  if (total >= 80) return 'good';
  if (total >= 60) return 'mid';
  return 'low';
}

function seoRenderScoreCard(score, compact = false) {
  if (!score) return '';
  const tone = seoScoreTone(Number(score.total || 0));
  const pill = '<span class="seo-score-pill ' + tone + '">' + esc(score.total) + '/100 · ' + esc(score.verdict || '') + '</span>';
  const rows = (score.checks || []).map(c =>
    '<div class="seo-check-row ' + (c.ok ? 'ok' : 'warn') + '"><span>' + (c.ok ? '✓' : '!') + ' <strong>' + esc(c.label) + '</strong></span><span class="desk-meta">' + esc(c.note) + ' · <strong>' + esc(c.pts) + '/' + esc(c.max) + '</strong></span></div>'
  ).join('');
  if (compact) {
    return '<details class="seo-score-box" open><summary style="display:flex;align-items:center;justify-content:space-between;gap:8px;cursor:pointer;list-style:none"><strong>Điểm chuẩn SEO</strong>' + pill + '</summary><div class="seo-check-list">' + rows + '</div></details>';
  }
  return '<div class="seo-score-box"><div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap"><strong>Điểm chuẩn SEO</strong>' + pill + '</div><div class="seo-check-list">' + rows + '</div></div>';
}

function seoCurrentScore() {
  const a = seoStudioState.article;
  if (!a) return null;
  return window.seoScoreClient({
    title: a.title,
    metaTitle: a.metaTitle,
    metaDescription: a.metaDescription,
    slug: a.slug,
    body: a.body,
    keyword: seoStudioState.keyword,
    wordCount: seoStudioState.wordCount,
    hasImage: Boolean(seoStudioState.image?.url && seoStudioState.attachImage),
    imageAlt: a.imageAlt,
    siteUrl: seoSiteUrl(),
  });
}

function seoRemoveInlineImage(body, imgUrl) {
  if (!imgUrl) return String(body || '');
  const escRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const re = new RegExp(`\\n*!\\[[^\\]]*\\]\\(${escRe(imgUrl)}\\)(?:\\n\\*[^\\n*]+\\*)?\\n*`, 'g');
  return String(body || '').replace(/\r\n/g, '\n').replace(re, '\n\n').replace(/\n{3,}/g, '\n\n').trim() + '\n';
}

function seoInsertInlineImage(body, section, alt, caption, url, prevUrl = '') {
  const cleanAlt = String(alt || caption || 'Ảnh minh họa').replace(/[\[\]]/g, '').trim();
  const cleanCap = String(caption || '').trim();
  const md = `![${cleanAlt}](${url})` + (cleanCap && seoNorm(cleanCap) !== seoNorm(cleanAlt) ? `\n*${cleanCap}*` : '');
  let src = String(body || '').replace(/\r\n/g, '\n');
  if (prevUrl && prevUrl !== url) src = seoRemoveInlineImage(src, prevUrl).trimEnd();
  if (src.includes(url)) {
    // Update alt/caption if re-inserting same URL
    const escRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return src.replace(new RegExp(`!\\[[^\\]]*\\]\\(${escRe(url)}\\)(?:\\n\\*[^\\n*]+\\*)?`), md);
  }
  const target = seoNorm(section).trim();
  const lines = src.split('\n');
  if (target) {
    const idx = lines.findIndex(ln => /^##\s+/.test(ln) && (seoNorm(ln).includes(target) || target.includes(seoNorm(ln.replace(/^##\s+/, '')).trim())));
    if (idx >= 0) {
      lines.splice(idx + 1, 0, '', md, '');
      return lines.join('\n').replace(/\n{3,}/g, '\n\n');
    }
  }
  const faqIdx = lines.findIndex(ln => /^##\s+.*(câu hỏi thường gặp|faq)/i.test(ln));
  if (faqIdx >= 0) {
    lines.splice(faqIdx, 0, '', md, '');
    return lines.join('\n').replace(/\n{3,}/g, '\n\n');
  }
  return src.trim() + '\n\n' + md + '\n';
}

function seoInsertInternalLink(body, title, url) {
  const src = String(body || '').replace(/\r\n/g, '\n');
  if (!url || src.includes(url)) return src;
  const safeTitle = String(title || url).replace(/[\[\]]/g, '').trim();
  const line = `- Xem thêm: [${safeTitle}](${url})`;
  const relIdx = src.search(/^##\s+.*(bài viết liên quan|xem thêm)/im);
  if (relIdx >= 0) {
    const nextHeading = src.indexOf('\n## ', relIdx + 4);
    const pos = nextHeading >= 0 ? nextHeading : src.length;
    return (src.slice(0, pos).trimEnd() + '\n' + line + '\n\n' + src.slice(pos).trimStart()).trim() + '\n';
  }
  const faqIdx = src.search(/^##\s+.*(câu hỏi thường gặp|faq)/im);
  if (faqIdx >= 0) {
    return src.slice(0, faqIdx).trimEnd() + `\n\n## Bài viết liên quan\n\n${line}\n\n` + src.slice(faqIdx);
  }
  return src.trimEnd() + `\n\n## Bài viết liên quan\n\n${line}\n`;
}

async function seoStampLogoOnDataUrl(srcUrl, stampLogo) {
  if (!stampLogo) return srcUrl;
  const logoUrl = seoBrandLogoUrl();
  if (!logoUrl) return srcUrl;
  const loadImg = url => new Promise((resolve, reject) => {
    const im = new Image();
    im.crossOrigin = 'anonymous';
    im.onload = () => resolve(im);
    im.onerror = () => reject(Error('Không đọc được ảnh để gắn logo'));
    im.src = url;
  });
  try {
    const [base, logo] = await Promise.all([loadImg(srcUrl), loadImg(logoUrl)]);
    const c = document.createElement('canvas');
    c.width = base.naturalWidth || 1200;
    c.height = base.naturalHeight || 630;
    const ctx = c.getContext('2d');
    ctx.drawImage(base, 0, 0, c.width, c.height);
    const targetW = Math.round(c.width * 0.16);
    const targetH = Math.round((logo.naturalHeight / Math.max(1, logo.naturalWidth)) * targetW);
    const pad = Math.round(c.width * 0.025);
    ctx.fillStyle = 'rgba(255,255,255,0.88)';
    ctx.beginPath();
    ctx.roundRect(pad, pad, targetW + 18, targetH + 14, 10);
    ctx.fill();
    ctx.drawImage(logo, pad + 9, pad + 7, targetW, targetH);
    return c.toDataURL('image/png');
  } catch {
    return srcUrl;
  }
}

window.seoResetComposerState = function() {
  seoStudioState.category = 'thong_tin';
  seoStudioState.wpCategory = '';
  seoStudioState.productCatFilter = '';
  seoStudioState.keyword = '';
  seoStudioState.secondaryKeywords = '';
  seoStudioState.topic = '';
  seoStudioState.wordCount = 1200;
  seoStudioState.productIds = [];
  seoStudioState.productQuery = '';
  seoStudioState.productDropdownOpen = false;
  seoStudioState.compareQueryA = '';
  seoStudioState.compareQueryB = '';
  seoStudioState.compareOpenSlot = '';
  seoStudioState.customProduct = '';
  seoStudioState.customCompareA = '';
  seoStudioState.customCompareB = '';
  seoStudioState.catFields = {};
  seoStudioState.extraNotes = '';
  seoStudioState.generating = false;
  seoStudioState.imaging = false;
  seoStudioState.inlineImagingIdx = -1;
  seoStudioState.internalLinkItems = [];
  seoStudioState.saving = false;
  seoStudioState.article = null;
  seoStudioState.model = '';
  seoStudioState.ratio = '1.91:1';
  seoStudioState.imageStyleMode = 'branded';
  seoStudioState.useProductRef = true;
  seoStudioState.image = null;
  seoStudioState.attachImage = true;
  seoStudioState.imagePrompt = '';
  seoStudioState.inlineSources = {};
  seoStudioState.inlineStampLogo = {};
  seoStudioState.inlineWpUrl = {};
  seoStudioState.savedArticle = null;
  seoStudioState.editingArticle = null;
  seoStudioState.viewMode = 'compose';
  seoStudioState.step = 'content';
};

window.seoOpenInStudio = function(article) {
  if (!article?.id) return;
  window.seoResetComposerState();
  const m = article.seoMeta || {};
  const title = String(article.title || '').trim();
  seoStudioState.editingArticle = { id: article.id, updatedAt: article.updatedAt || '' };
  seoStudioState.savedArticle = { id: article.id, title };
  seoStudioState.category = m.category || 'thong_tin';
  seoStudioState.wpCategory = m.wpCategory || '';
  seoStudioState.ratio = ['1.91:1', '16:9', '4:3'].includes(m.ratio) ? m.ratio : '1.91:1';
  seoStudioState.productIds = Array.isArray(m.productIds) ? [...m.productIds] : [];
  seoStudioState.catFields = (m.catFields && typeof m.catFields === 'object') ? { ...m.catFields } : {};
  seoStudioState.keyword = m.keyword || '';
  seoStudioState.wordCount = Number(m.wordCount) || 1200;
  seoStudioState.article = {
    title,
    metaTitle: m.metaTitle || title,
    metaDescription: m.metaDescription || '',
    slug: m.slug || '',
    outline: [],
    body: String(article.body || ''),
    imagePrompt: '',
    imageAlt: m.imageAlt || title,
    inlineImages: Array.isArray(m.inlineImages) ? m.inlineImages.map(x => ({ ...x })) : [],
  };
  seoStudioState.image = article.imageFile
    ? { file: article.imageFile, url: '/images/' + encodeURIComponent(article.imageFile) }
    : (article.thumbUrl ? { file: '', url: article.thumbUrl } : null);
  seoStudioState.attachImage = Boolean(seoStudioState.image);
  seoStudioState.model = 'Đã lưu';
  seoStudioState.step = 'edit';
  if (typeof go === 'function') go('Viết bài SEO');
};

async function seoLoadState(v) {
  if (seoStudioState.loading) return;
  seoStudioState.loading = true;
  try {
    const [st, fbSt] = await Promise.all([
      seoApi('state'),
      api('fb/state').catch(() => null),
    ]);
    seoStudioState.data = st;
    if (fbSt && typeof deskState === 'object') deskState.fbState = fbSt;
    seoStudioState.loaded = true;
  } catch (e) {
    seoToast(e.message, 'error');
  } finally {
    seoStudioState.loading = false;
    if (v?.isConnected && page === 'Viết bài SEO') seoRenderStudio(v);
  }
}

function seoStepFoot(prevKey, nextKey, nextLabel, nextId = '') {
  return '<div class="fb-step-foot">' +
    (prevKey ? '<button type="button" class="desk-btn sm" data-seo-step="' + prevKey + '">← Quay lại</button>' : '<span></span>') +
    (nextKey ? '<button type="button" class="desk-btn sm primary"' + (nextId ? ' id="' + nextId + '"' : ' data-seo-step="' + nextKey + '"') + '>' + esc(nextLabel) + '</button>' : '') +
  '</div>';
}

function seoFilterCatalog(q) {
  const catalog = seoCatalog();
  const catFilt = seoNorm(seoStudioState.productCatFilter || '');
  const nq = seoNorm(q || '');
  return catalog.filter(p => {
    if (catFilt && !seoNorm(`${p.brand || ''} ${p.name || ''} ${p.summary || ''}`).includes(catFilt)) return false;
    if (!nq) return true;
    return seoNorm(`${p.name || ''} ${p.brand || ''} ${p.price_text || ''}`).includes(nq);
  });
}

function seoRenderDropdownItems(list, pickedIds, dataAttr) {
  const picked = new Set(pickedIds || []);
  const shown = list.slice(0, 60);
  if (!shown.length) return '<div class="fb-prod-dd-head"><span>Không tìm thấy mẫu xe phù hợp</span></div>';
  return '<div class="fb-prod-dd-head"><span>' + list.length + ' sản phẩm · Bấm để chọn</span><button type="button" class="desk-btn sm" data-seo-dd-close="1" style="padding:2px 8px;font-size:11px">Đóng</button></div>' +
    shown.map(p => {
      const isPicked = picked.has(p.id);
      const img = p.image_url ? '<img loading="lazy" src="/api/fb/image-proxy?url=' + encodeURIComponent(p.image_url) + '" alt="" onerror="this.style.display=\'none\'">' : '<div class="fb-product-ph">WP</div>';
      const meta = [p.brand, p.price_text].filter(Boolean).join(' · ') || 'Sản phẩm WP';
      return '<button type="button" class="fb-prod-dd-item' + (isPicked ? ' picked' : '') + '" ' + dataAttr + '="' + esc(p.id) + '">' +
        img +
        '<div style="flex:1;min-width:0"><strong style="display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + esc(p.name) + '</strong><span class="desk-meta">' + esc(meta) + '</span></div>' +
        '<span class="desk-meta" style="flex:none;color:' + (isPicked ? 'var(--accent)' : 'var(--accent-ink)') + '">' + (isPicked ? '✓ Đã chọn' : '+ Chọn') + '</span>' +
      '</button>';
    }).join('');
}

function seoRenderProductTag(p, removeAttr, badgeLabel = '') {
  const img = p.image_url ? '<img loading="lazy" src="/api/fb/image-proxy?url=' + encodeURIComponent(p.image_url) + '" alt="" style="width:20px;height:20px;border-radius:4px;object-fit:cover">' : '';
  return '<span class="fb-tag">' + (badgeLabel ? '<em class="seo-slot-tag">' + esc(badgeLabel) + '</em>' : '') + img + '<span>' + esc(p.name) + (p.price_text ? ' · ' + esc(p.price_text) : '') + '</span><button type="button" ' + removeAttr + '="' + esc(p.id) + '" aria-label="Bỏ chọn">×</button></span>';
}

function seoRenderStep1ProductPicker() {
  const cat = seoStudioState.category;
  const catalog = seoCatalog();
  const picked = seoSelectedProducts();

  if (cat === 'so_sanh') {
    const idA = seoStudioState.productIds[0] || '';
    const idB = seoStudioState.productIds[1] || '';
    const pA = catalog.find(x => x.id === idA) || null;
    const pB = catalog.find(x => x.id === idB) || null;
    const slotBox = (slot, prod, queryVal, customVal, placeholder) => {
      if (!catalog.length) {
        return '<div class="fb-field"><label class="fb-field-label" for="seo-cmp-' + slot + '">Xe ' + slot + '</label><input class="desk-input" id="seo-cmp-' + slot + '" placeholder="' + esc(placeholder) + '" value="' + esc(customVal) + '"></div>';
      }
      const open = seoStudioState.compareOpenSlot === slot;
      const list = open ? seoFilterCatalog(queryVal) : [];
      return '<div class="fb-field"><span class="fb-field-label">Xe ' + slot + ' *</span>' +
        (prod ? '<div class="fb-tag-row">' + seoRenderProductTag(prod, 'data-seo-cmp-clear="' + slot + '" data-id', slot) + '</div>' : '') +
        '<div class="fb-picker-wrap">' +
          '<input class="desk-input" id="seo-cmp-q-' + slot + '" autocomplete="off" placeholder="Tìm chọn Xe ' + slot + ' từ WP..." value="' + esc(queryVal) + '">' +
          '<div class="fb-prod-dropdown"' + (open ? '' : ' hidden') + '>' + (open ? seoRenderDropdownItems(list, [prod?.id].filter(Boolean), 'data-seo-cmp-pick="' + slot + '" data-id') : '') + '</div>' +
        '</div></div>';
    };
    return '<div class="seo-compare-grid">' +
      slotBox('A', pA, seoStudioState.compareQueryA, seoStudioState.customCompareA, 'vd: Vespa Sprint S 125 ABS') +
      '<button type="button" class="desk-btn sm seo-swap-btn" id="seo-cmp-swap" title="Đổi chỗ Xe A và Xe B">⇄</button>' +
      slotBox('B', pB, seoStudioState.compareQueryB, seoStudioState.customCompareB, 'vd: Piaggio Liberty 125') +
    '</div>';
  }

  const singleMode = cat === 'san_pham';
  if (!catalog.length) {
    return '<div class="fb-field"><label class="fb-field-label" for="seo-prod">' + (singleMode ? 'Mẫu xe đánh giá * (tạm nhập tay vì chưa quét WP)' : 'Dòng xe / sản phẩm liên quan (tùy chọn)') + '</label><input class="desk-input" id="seo-prod" placeholder="vd: Vespa Sprint S 125 ABS" value="' + esc(seoStudioState.customProduct) + '"></div>';
  }
  const open = seoStudioState.productDropdownOpen;
  const list = open ? seoFilterCatalog(seoStudioState.productQuery) : [];
  const tags = picked.length
    ? '<div class="fb-tag-row">' + picked.slice(0, singleMode ? 1 : 4).map(p => seoRenderProductTag(p, 'data-seo-prod-rm')).join('') + '</div>'
    : '';
  return '<div class="fb-field">' +
    '<div class="fb-field-label"><span>' + (singleMode ? 'Mẫu xe đánh giá * (chọn 1 xe từ WP)' : 'Mẫu xe / sản phẩm liên quan (tùy chọn, tối đa 4)') + '</span><span class="desk-meta">' + catalog.length + ' xe từ WP</span></div>' +
    tags +
    '<div class="fb-picker-wrap" id="seo-picker-wrap">' +
      '<input class="desk-input" id="seo-prod-q" autocomplete="off" placeholder="Nhấp để chọn xe từ WP, gõ tên để lọc..." value="' + esc(seoStudioState.productQuery) + '">' +
      '<div class="fb-prod-dropdown" id="seo-prod-dd"' + (open ? '' : ' hidden') + '>' + (open ? seoRenderDropdownItems(list, seoStudioState.productIds, 'data-seo-prod-pick') : '') + '</div>' +
    '</div>' +
  '</div>';
}

function seoRenderSourcesPanel() {
  const d = seoStudioState.data || { samples: [], designSamples: [], styleGuide: null, designStyle: null, categories: [] };
  const sub = seoStudioState.sourcesTab || 'voice';
  const tabsHtml = '<div class="fb-chip-row">' +
    '<button type="button" class="desk-chip ' + (sub === 'voice' ? 'active' : '') + '" data-seo-stab="voice">Học giọng văn SEO (' + (d.samples?.length || 0) + ')</button>' +
    '<button type="button" class="desk-chip ' + (sub === 'design' ? 'active' : '') + '" data-seo-stab="design">Học style ảnh SEO (' + (d.designSamples?.length || 0) + ')</button>' +
  '</div>';

  if (sub === 'design') {
    const ds = d.designStyle;
    const dSamples = d.designSamples || [];
    const skillPreview = ds?.skillMarkdown
      ? '<details class="desk-raw-details"><summary>Xem Skill ảnh SEO đã đúc kết (<code>' + esc(ds.skillPath || 'data/skills/topcom-seo-design-style/SKILL.md') + '</code>)</summary>' +
          '<div style="display:grid;gap:8px;margin-top:8px">' +
            '<div class="desk-toolbar" style="justify-content:space-between;flex-wrap:wrap"><span class="desk-meta">Tách biệt với Skill thiết kế Facebook. Tự áp dụng cho ảnh đại diện &amp; ảnh minh họa SEO.</span><div class="desk-toolbar"><button type="button" class="desk-btn sm" id="seo-copy-dskill">Copy SKILL.md</button><button type="button" class="desk-btn sm" id="seo-dl-dskill">Tải SKILL.md</button></div></div>' +
            '<pre class="fb-prompt-pre" style="max-height:260px;overflow:auto">' + esc(ds.skillMarkdown) + '</pre>' +
          '</div>' +
        '</details>'
      : '';
    const dsHtml = ds
      ? '<div class="fb-guide-grid">' +
          '<div class="fb-guide-box"><strong>Tổng quan ảnh web (' + esc(ds.samplesCount) + ' ảnh)</strong><span>' + esc(ds.summary || '—') + '</span></div>' +
          '<div class="fb-guide-box"><strong>Bảng màu chủ đạo</strong><span>' + esc((ds.colorPalette || []).join(', ') || '—') + '</span></div>' +
          '<div class="fb-guide-box"><strong>Ánh sáng &amp; nền</strong><span>' + esc([ds.lightingMood, ds.backgroundStyle].filter(Boolean).join(' · ') || '—') + '</span></div>' +
          '<div class="fb-guide-box"><strong>Bố cục &amp; Typography</strong><span>' + esc([ds.typographyStyle, (ds.composition || []).join('; ')].filter(Boolean).join(' · ') || '—') + '</span></div>' +
          '<div class="fb-guide-box" style="grid-column:1/-1"><strong>Nên giữ / Cần tránh</strong><span>' + esc((ds.doRules || []).join('; ') || '—') + (ds.dontRules?.length ? ' — Tránh: ' + esc(ds.dontRules.join('; ')) : '') + '</span></div>' +
        '</div>' + skillPreview
      : '<div class="desk-note">Chưa có Skill ảnh SEO riêng. Tải lên 2–6 ảnh thumbnail/minh họa bài viết trên website rồi bấm <strong>Rút trích Style ảnh SEO &amp; tạo Skill</strong>.</div>';
    const gridHtml = dSamples.length
      ? '<div class="fb-design-grid">' + dSamples.map(it =>
          '<div class="fb-design-card">' +
            '<img loading="lazy" src="' + esc(it.url) + '" alt="' + esc(it.label) + '">' +
            '<div class="fb-design-meta"><span title="' + esc(it.label) + '">' + esc(it.label) + '</span><button type="button" class="desk-btn sm danger" data-seo-del-ds="' + esc(it.id) + '" aria-label="Xóa ảnh">×</button></div>' +
          '</div>'
        ).join('') + '</div>'
      : '<div class="desk-meta">Chưa có ảnh thumbnail SEO mẫu nào được tải lên.</div>';

    return '<section class="desk-panel">' +
      '<div class="desk-panel-head">' + tabsHtml + '<button type="button" class="desk-btn sm primary" id="seo-extract-ds"' + (seoStudioState.extractingDesign ? ' disabled' : '') + '>' + (seoStudioState.extractingDesign ? 'Đang phân tích ảnh…' : 'Rút trích Style ảnh SEO &amp; tạo Skill') + '</button></div>' +
      '<div class="desk-panel-body" style="display:grid;gap:12px">' +
        '<div class="desk-note">Học <strong>bảng màu, ánh sáng, bố cục ngang 1.91:1/16:9 và phong cách biên tập web</strong> từ ảnh thumbnail website cũ (tối đa 20 ảnh PNG/JPG/WebP ≤ 5 MB).</div>' +
        dsHtml +
        '<div class="desk-toolbar" style="padding-top:8px;border-top:1px solid var(--desk-border);flex-wrap:wrap">' +
          '<label class="desk-btn sm" style="cursor:pointer">' + (seoStudioState.uploadingDesign ? 'Đang tải ảnh lên…' : '+ Tải lên ảnh thumbnail SEO mẫu') + '<input type="file" id="seo-ds-file" multiple accept="image/png,image/jpeg,image/webp" hidden></label>' +
          '<span class="desk-meta">Đã lưu ' + dSamples.length + '/20 ảnh mẫu</span>' +
        '</div>' +
        gridHtml +
      '</div>' +
    '</section>';
  }

  const sg = d.styleGuide;
  const sf = seoStudioState.sampleForm;
  const cats = d.categories || [];
  const skillPreview = sg?.skillMarkdown
    ? '<details class="desk-raw-details"><summary>Xem Skill SEO đã đúc kết (<code>' + esc(sg.skillPath || 'data/skills/topcom-seo-voice/SKILL.md') + '</code>)</summary>' +
        '<div style="display:grid;gap:8px;margin-top:8px">' +
          '<div class="desk-toolbar" style="justify-content:space-between;flex-wrap:wrap"><span class="desk-meta">Tự động dùng riêng cho trang <strong>Viết bài SEO</strong> (tách biệt với Skill Facebook).</span><div class="desk-toolbar"><button type="button" class="desk-btn sm" id="seo-copy-skill">Copy SKILL.md</button><button type="button" class="desk-btn sm" id="seo-dl-skill">Tải SKILL.md</button></div></div>' +
          '<pre class="fb-prompt-pre" style="max-height:260px;overflow:auto">' + esc(sg.skillMarkdown) + '</pre>' +
        '</div>' +
      '</details>'
    : '';
  const sgHtml = sg
    ? '<div class="fb-guide-grid">' +
        '<div class="fb-guide-box"><strong>Tổng quan giọng văn SEO (' + esc(sg.samplesCount) + ' bài)</strong><span>' + esc(sg.summary || sg.tone || '—') + '</span></div>' +
        '<div class="fb-guide-box"><strong>Khung bài H2/H3</strong><span>' + esc((sg.structure || []).join(' → ') || '—') + '</span></div>' +
        '<div class="fb-guide-box"><strong>Mở bài &amp; Quy tắc Heading</strong><span>' + esc((sg.introPatterns || []).join(' | ') || '—') + (sg.headingRules?.length ? ' · ' + esc(sg.headingRules.join('; ')) : '') + '</span></div>' +
        '<div class="fb-guide-box"><strong>Nên làm / Cần tránh</strong><span>' + esc((sg.doRules || []).join('; ') || '—') + (sg.dontRules?.length ? ' — Tránh: ' + esc(sg.dontRules.join('; ')) : '') + '</span></div>' +
      '</div>' + skillPreview
    : '<div class="desk-note">Chưa có Skill giọng văn SEO. Tải lên bài viết website cũ (`.txt`, `.md`, `.csv`, `.json`), điền link bài blog/WordPress công khai hoặc dán bài mẫu bên dưới rồi bấm <strong>Rút trích Skill SEO</strong>.</div>';

  const samplesHtml = (d.samples || []).length
    ? d.samples.slice(0, 12).map(sm =>
        '<div class="fb-src-row"><div class="fb-src-info"><strong>' + esc(sm.title || '(Bài SEO mẫu)') + ' <span class="desk-badge stopped">' + esc(sm.origin === 'url_scan' ? 'Quét URL' : 'File / Dán tay') + '</span></strong><span class="desk-meta">' + esc(String(sm.body || '').slice(0, 180)) + '</span></div><button type="button" class="desk-btn sm danger" data-seo-del-smp="' + esc(sm.id) + '">Xóa</button></div>'
      ).join('')
    : '<div class="desk-meta">Chưa có bài SEO mẫu nào được lưu.</div>';

  return '<section class="desk-panel">' +
    '<div class="desk-panel-head">' + tabsHtml + '<button type="button" class="desk-btn sm primary" id="seo-extract-sg"' + (seoStudioState.extracting ? ' disabled' : '') + '>' + (seoStudioState.extracting ? 'Đang phân tích…' : 'Rút trích Skill SEO') + '</button></div>' +
    '<div class="desk-panel-body" style="display:grid;gap:12px">' +
      '<div class="desk-note">Tách biệt hoàn toàn với <strong>Học giọng văn FB</strong>: Skill SEO chỉ học cấu trúc H2/H3, cách mở bài, giọng tư vấn, FAQ và CTA cho bài viết dài trên website — không cố định tên xe hay giá bán.</div>' +
      sgHtml +
      '<form id="seo-sample-form" style="display:grid;gap:8px;padding-top:8px;border-top:1px solid var(--desk-border)">' +
        '<div class="desk-toolbar" style="flex-wrap:wrap">' +
          '<select class="desk-select fb-select" id="seo-smp-fmt" style="width:auto">' + cats.map(c => '<option value="' + esc(c.key) + '"' + (sf.format === c.key ? ' selected' : '') + '>' + esc(c.label) + '</option>').join('') + '</select>' +
          '<input type="file" id="seo-smp-file" multiple accept=".txt,.md,.csv,.json" class="desk-input" aria-label="Tải nhiều file bài SEO">' +
        '</div>' +
        ((sf.files || []).length ? '<div class="desk-meta">Đã chọn <strong>' + sf.files.length + '</strong> file: ' + esc(sf.files.map(f => f.name).join(', ')) + '</div>' : '') +
        '<textarea class="desk-textarea" id="seo-smp-urls" rows="2" placeholder="Link bài blog / website công khai (mỗi link 1 dòng)...">' + esc(sf.urls || '') + '</textarea>' +
        '<textarea class="desk-textarea" id="seo-smp-text" rows="4" placeholder="Hoặc dán 1 bài SEO mẫu đầy đủ (giữ nguyên dấu ---- nếu có)...">' + esc(sf.text || '') + '</textarea>' +
        '<div class="desk-toolbar"><button type="submit" class="desk-btn sm">Lưu bài SEO mẫu</button></div>' +
      '</form>' +
      '<div style="border-top:1px solid var(--desk-border)">' + samplesHtml + '</div>' +
    '</div>' +
  '</section>';
}

function seoRenderStudio(v) {
  const d = seoStudioState.data || { samples: [], designSamples: [], styleGuide: null, designStyle: null, categories: [], wpTaxonomies: { productCats: [], postCats: [] }, counts: { samples: 0, designSamples: 0, products: 0, productCats: 0, postCats: 0 } };
  const mode = seoStudioState.viewMode || 'compose';
  const step = SEO_STEPS.some(([k]) => k === seoStudioState.step) ? seoStudioState.step : 'content';
  const art = seoStudioState.article;
  const catalog = seoCatalog();
  const tax = d.wpTaxonomies || { productCats: [], postCats: [] };

  const topBar = '<div class="desk-panel"><div class="desk-panel-body fb-topbar">' +
    '<div class="fb-mode-switch" role="tablist" aria-label="Chế độ SEO Website Studio">' +
      '<button type="button" role="tab" aria-selected="' + (mode === 'compose') + '" class="fb-mode-btn' + (mode === 'compose' ? ' active' : '') + '" data-seo-mode="compose">Tạo bài SEO</button>' +
      '<button type="button" role="tab" aria-selected="' + (mode === 'sources') + '" class="fb-mode-btn' + (mode === 'sources' ? ' active' : '') + '" data-seo-mode="sources">Nguồn &amp; Học giọng SEO' + (d.counts?.samples ? ' (' + d.counts.samples + ')' : '') + '</button>' +
      '<button type="button" role="tab" aria-selected="' + (mode === 'articles') + '" class="fb-mode-btn' + (mode === 'articles' ? ' active' : '') + '" data-seo-mode="articles">Kho bài viết</button>' +
    '</div>' +
    '<div class="desk-toolbar" style="flex-wrap:wrap">' +
      '<span class="desk-meta">Skill chữ: <strong>' + (d.styleGuide ? 'Đã học' : 'Mặc định') + '</strong> · Skill ảnh SEO: <strong>' + (d.designStyle ? 'Đã học' : 'Mặc định') + '</strong></span>' +
      (mode === 'compose' ? '<button type="button" class="desk-btn sm" id="seo-reset-top">+ Bài SEO mới</button>' : '') +
    '</div>' +
  '</div></div>';

  if (mode === 'sources') {
    v.innerHTML = '<div class="desk">' + topBar + seoRenderSourcesPanel() + '</div>';
    seoBindEvents(v);
    return;
  }
  if (mode === 'articles') {
    const allItems = Array.isArray(data?.content) ? data.content : [];
    const seoItems = allItems.filter(c => !(c.kind === 'facebook_post' || c.channel === 'facebook'));
    const listHtml = seoItems.length
      ? (typeof renderBlogGrid === 'function' ? renderBlogGrid(seoItems, 'seo') : contentTable(seoItems))
      : '<div class="desk-note">Chưa có bài viết SEO nào được lưu. Tạo bài mới ở tab <strong>Tạo bài SEO</strong> nhé.</div>';
    v.innerHTML = '<div class="desk">' + topBar +
      '<section class="desk-panel">' +
        '<div class="desk-panel-head"><h3>Kho bài viết SEO Website (' + seoItems.length + ')</h3><button type="button" class="desk-btn sm primary" id="seo-art-new">+ Tạo bài SEO mới</button></div>' +
        '<div class="desk-panel-body">' + listHtml + '</div>' +
      '</section>' +
    '</div>';
    seoBindEvents(v);
    if (typeof bind === 'function') bind();
    const an = v.querySelector('#seo-art-new');
    if (an) an.onclick = () => { window.seoResetComposerState(); seoRenderStudio(v); };
    return;
  }

  const activeIdx = SEO_STEPS.findIndex(([k]) => k === step);
  const stepper = '<nav class="fb-stepper" aria-label="Quy trình viết bài SEO">' +
    SEO_STEPS.map(([k, label], i) => {
      const done = ((k === 'content' && (seoStudioState.keyword || seoStudioState.topic))
        || (k === 'write' && art)
        || (k === 'image' && seoStudioState.image)
        || (k === 'edit' && art?.body)
        || (k === 'save' && seoStudioState.savedArticle)) && i !== activeIdx;
      return '<button type="button" class="fb-step' + (k === step ? ' active' : '') + (done ? ' done' : '') + '" data-seo-step="' + k + '">' +
        '<span class="fb-step-num">' + (done ? '✓' : (i + 1)) + '</span><span class="fb-step-label">' + esc(label) + '</span>' +
      '</button>';
    }).join('') + '</nav>';

  let card = '';
  const liveScore = seoCurrentScore();
  if (step === 'content') {
    const dynFields = SEO_CATEGORY_FIELDS[seoStudioState.category] || SEO_CATEGORY_FIELDS.thong_tin;
    const dynHtml = '<div class="seo-dyn-box"><div class="desk-meta" style="margin-bottom:4px"><strong>Thông tin riêng cho dạng "' + esc((d.categories || []).find(c => c.key === seoStudioState.category)?.label || seoStudioState.category) + '"</strong></div>' +
      '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px">' +
      dynFields.map(f => '<div class="fb-field"><label class="fb-field-label" for="seo-cf-' + esc(f.key) + '">' + esc(f.label) + '</label><input class="desk-input" id="seo-cf-' + esc(f.key) + '" data-seo-cf="' + esc(f.key) + '" placeholder="' + esc(f.placeholder) + '" value="' + esc(seoStudioState.catFields[f.key] || '') + '"></div>').join('') +
      '</div></div>';

    const wpSyncBar = '<div class="seo-sync-bar">' +
      '<div class="desk-meta">Dữ liệu WordPress: <strong>' + catalog.length + '</strong> sản phẩm · <strong>' + (tax.productCats?.length || 0) + '</strong> danh mục SP · <strong>' + (tax.postCats?.length || 0) + '</strong> danh mục bài viết</div>' +
      '<button type="button" class="desk-btn sm' + (!catalog.length ? ' primary' : '') + '" id="seo-wp-sync"' + (seoStudioState.syncingWp ? ' disabled' : '') + '>' + (seoStudioState.syncingWp ? 'Đang quét WP…' : '↻ Quét sản phẩm &amp; danh mục WP') + '</button>' +
    '</div>';

    const wpCatRow = (tax.postCats?.length || tax.productCats?.length)
      ? '<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px">' +
          '<div class="fb-field"><label class="fb-field-label" for="seo-wp-cat">Chuyên mục bài viết WP (khi đăng)</label><select class="desk-select fb-select" id="seo-wp-cat"><option value="">— Tự chọn theo dạng bài —</option>' +
            (tax.postCats || []).filter(c => c.count > 0).map(c => '<option value="' + esc(c.slug) + '"' + (seoStudioState.wpCategory === c.slug ? ' selected' : '') + '>' + esc(c.name) + ' (' + c.count + ')</option>').join('') +
          '</select></div>' +
          '<div class="fb-field"><label class="fb-field-label" for="seo-pcat-filter">Lọc nhanh danh mục sản phẩm WP</label><select class="desk-select fb-select" id="seo-pcat-filter"><option value="">Tất cả sản phẩm</option>' +
            (tax.productCats || []).filter(c => c.count > 0).map(c => '<option value="' + esc(c.name) + '"' + (seoStudioState.productCatFilter === c.name ? ' selected' : '') + '>' + esc(c.name) + ' (' + c.count + ')</option>').join('') +
          '</select></div>' +
        '</div>'
      : '';

    card = '<section class="desk-panel fb-step-card">' +
      '<div class="desk-panel-head"><h3>Bước 1 · Từ khóa &amp; Chủ đề bài SEO</h3><span class="desk-meta">Skill: ' + esc(d.styleGuide?.skillName || 'Mặc định') + '</span></div>' +
      '<div class="desk-panel-body fb-form-stack">' +
        wpSyncBar +
        '<div class="fb-field"><span class="fb-field-label">Dạng bài SEO (8 loại khớp website)</span><div class="fb-chip-row">' +
          (d.categories || []).map(c => '<button type="button" class="desk-chip ' + (seoStudioState.category === c.key ? 'active' : '') + '" data-seo-cat="' + esc(c.key) + '" title="' + esc(c.desc) + '">' + esc(c.label) + '</button>').join('') +
        '</div></div>' +
        wpCatRow +
        seoRenderStep1ProductPicker() +
        '<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px">' +
          '<div class="fb-field"><label class="fb-field-label" for="seo-kw">Từ khóa chính *</label><input class="desk-input" id="seo-kw" placeholder="vd: so sánh vespa sprint và piaggio liberty" value="' + esc(seoStudioState.keyword) + '"></div>' +
          '<div class="fb-field"><label class="fb-field-label" for="seo-kw2">Từ khóa phụ (phẩy cách)</label><input class="desk-input" id="seo-kw2" placeholder="vd: giá xe vespa sprint, chọn xe đi làm" value="' + esc(seoStudioState.secondaryKeywords) + '"></div>' +
        '</div>' +
        dynHtml +
        '<div style="display:grid;grid-template-columns:2fr 1fr;gap:10px">' +
          '<div class="fb-field"><label class="fb-field-label" for="seo-topic">Chủ đề / góc khai thác thêm</label><textarea class="desk-textarea" id="seo-topic" rows="2" placeholder="vd: Nhấn mạnh trải nghiệm thực tế đi phố Hà Nội và lời khuyên từ TOPCOM...">' + esc(seoStudioState.topic) + '</textarea></div>' +
          '<div class="fb-field"><label class="fb-field-label" for="seo-wc">Độ dài mục tiêu</label><select class="desk-select fb-select" id="seo-wc">' + [800, 1200, 1600, 2000].map(n => '<option value="' + n + '"' + (Number(seoStudioState.wordCount) === n ? ' selected' : '') + '>' + n + ' từ</option>').join('') + '</select></div>' +
        '</div>' +
        '<div class="fb-field"><label class="fb-field-label" for="seo-notes">Ghi chú thêm cho AI (tùy chọn)</label><input class="desk-input" id="seo-notes" placeholder="vd: Nhấn mạnh phụ tùng chính hãng, không so sánh hạ thấp hãng khác" value="' + esc(seoStudioState.extraNotes) + '"></div>' +
      '</div>' +
      seoStepFoot('', 'write', seoStudioState.generating ? 'Đang viết bài…' : 'Tiếp theo: Viết bài SEO →', 'seo-next-write') +
    '</section>';
  } else if (step === 'write') {
    card = '<section class="desk-panel fb-step-card">' +
      '<div class="desk-panel-head"><h3>Bước 2 · Viết bài SEO</h3><span class="desk-meta">' + esc(seoStudioState.model || 'Codex') + '</span></div>' +
      '<div class="desk-panel-body fb-form-stack">' +
        '<div class="desk-toolbar" style="justify-content:space-between;flex-wrap:wrap">' +
          '<span class="desk-meta">Từ khóa: <strong>' + esc(seoStudioState.keyword || '—') + '</strong> · ' + esc(seoStudioState.wordCount) + ' từ</span>' +
          '<button type="button" class="desk-btn primary" id="seo-gen-btn"' + (seoStudioState.generating ? ' disabled' : '') + '>' + (seoStudioState.generating ? 'Đang viết bài SEO…' : (art ? 'Viết lại bài SEO' : 'Viết bài SEO bằng Codex')) + '</button>' +
        '</div>' +
        (seoStudioState.generating
          ? '<div class="desk-note">Đang nghiên cứu cấu trúc H2/H3 và viết bài SEO theo Skill riêng… Anh chờ khoảng 20–45 giây nhé.</div>'
          : (art
              ? seoRenderScoreCard(liveScore, true) +
                '<div class="fb-guide-grid">' +
                  '<div class="fb-guide-box"><strong>Meta Title (' + esc(art.metaTitle.length) + ' ký tự)</strong><span>' + esc(art.metaTitle) + '</span></div>' +
                  '<div class="fb-guide-box"><strong>Slug URL</strong><span>/' + esc(art.slug) + '</span></div>' +
                  '<div class="fb-guide-box" style="grid-column:1/-1"><strong>Dàn ý H2/H3</strong><span>' + esc((art.outline || []).join(' · ')) + '</span></div>' +
                '</div>' +
                '<div class="desk-panel"><div class="desk-panel-body">' + (typeof deskRenderMarkdown === 'function' ? deskRenderMarkdown(art.body) : '<pre>' + esc(art.body) + '</pre>') + '</div></div>'
              : '<div class="desk-note">Bấm <strong>Viết bài SEO bằng Codex</strong> để tạo bài hoàn chỉnh kèm Meta Title, Meta Description, Slug, bảng so sánh/thông số, điểm SEO và gợi ý ảnh minh họa.</div>')) +
      '</div>' +
      seoStepFoot('content', 'image', 'Tiếp theo: Ảnh & Minh họa →') +
    '</section>';
  } else if (step === 'image') {
    const pickedProds = seoSelectedProducts();
    const wpImgs = pickedProds.filter(p => p.image_url);
    const inlineList = Array.isArray(art?.inlineImages) ? art.inlineImages : [];
    const inlineHtml = inlineList.length
      ? '<div style="display:grid;gap:10px;padding-top:12px;border-top:1px solid var(--desk-border)">' +
          '<div class="desk-toolbar" style="justify-content:space-between;flex-wrap:wrap"><strong>Ảnh minh họa trong bài (' + inlineList.length + ' gợi ý)</strong><span class="desk-meta">Mỗi mục H2 chọn 1 trong 3 nguồn: AI / Ảnh gốc WP / Tải ảnh thật</span></div>' +
          inlineList.map((it, idx) => {
            const srcMode = seoStudioState.inlineSources[idx] || (it.sourceHint === 'wp' && wpImgs.length ? 'wp' : 'ai');
            const stamp = Boolean(seoStudioState.inlineStampLogo[idx]);
            const busy = seoStudioState.inlineImagingIdx === idx;
            const url = it.file ? '/images/' + encodeURIComponent(it.file) : '';
            const wpChoices = wpImgs.length
              ? '<div class="fb-chip-row">' + wpImgs.map(p => '<button type="button" class="desk-chip" data-seo-il-pickwp="' + idx + '" data-url="' + esc(p.image_url) + '" data-name="' + esc(p.name) + '">Dùng ảnh ' + esc(p.name) + '</button>').join('') + '</div>'
              : '';
            const bodySource = srcMode === 'ai'
              ? '<textarea class="desk-textarea" data-seo-il-prompt="' + idx + '" rows="2" placeholder="Prompt ảnh minh họa ngang sạch...">' + esc(it.prompt || '') + '</textarea>' +
                '<div class="desk-toolbar" style="flex-wrap:wrap"><button type="button" class="desk-btn sm primary" data-seo-gen-inline="' + idx + '"' + (busy || seoStudioState.imaging ? ' disabled' : '') + '>' + (busy ? 'Đang tạo…' : (url ? 'Tạo lại bằng AI' : 'Tạo ảnh AI &amp; chèn vào bài')) + '</button>' + (wpImgs.length ? '<span class="desk-meta">Tự đính kèm ảnh xe WP làm tham chiếu</span>' : '') + '</div>'
              : (srcMode === 'wp'
                  ? wpChoices +
                    '<div class="desk-toolbar" style="flex-wrap:wrap"><input class="desk-input" style="flex:1;min-width:200px" data-seo-il-wpurl="' + idx + '" placeholder="Hoặc dán link ảnh từ website WP (https://...)" value="' + esc(seoStudioState.inlineWpUrl[idx] || '') + '">' +
                    '<button type="button" class="desk-btn sm primary" data-seo-use-wp="' + idx + '"' + (busy ? ' disabled' : '') + '>' + (busy ? 'Đang lưu…' : 'Tải &amp; chèn vào bài') + '</button></div>'
                  : '<div class="desk-toolbar" style="flex-wrap:wrap"><label class="desk-btn sm primary" style="cursor:pointer">' + (busy ? 'Đang xử lý…' : 'Chọn ảnh thực tế (PNG/JPG/WebP)') + '<input type="file" data-seo-il-file="' + idx + '" accept="image/png,image/jpeg,image/webp" hidden></label><span class="desk-meta">Khuyên dùng cho ảnh xưởng, bàn giao xe thật</span></div>');
            return '<div class="fb-guide-box" style="display:grid;gap:8px">' +
              '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap"><strong>#' + (idx + 1) + ' · ' + esc(it.section || 'Trong bài') + '</strong>' +
              '<div class="fb-chip-row">' +
                '<button type="button" class="desk-chip ' + (srcMode === 'ai' ? 'active' : '') + '" data-seo-il-src="' + idx + '" data-mode="ai">AI tạo mới</button>' +
                '<button type="button" class="desk-chip ' + (srcMode === 'wp' ? 'active' : '') + '" data-seo-il-src="' + idx + '" data-mode="wp">Ảnh gốc WP</button>' +
                '<button type="button" class="desk-chip ' + (srcMode === 'upload' ? 'active' : '') + '" data-seo-il-src="' + idx + '" data-mode="upload">Tải ảnh lên</button>' +
              '</div></div>' +
              '<div class="seo-two-col">' +
                '<input class="desk-input" data-seo-il-alt="' + idx + '" placeholder="Alt text SEO (mô tả ảnh)" value="' + esc(it.alt || '') + '">' +
                '<input class="desk-input" data-seo-il-cap="' + idx + '" placeholder="Chú thích hiển thị dưới ảnh (caption)" value="' + esc(it.caption || it.alt || '') + '">' +
              '</div>' +
              bodySource +
              '<label class="desk-chk-item"><input type="checkbox" data-seo-il-logo="' + idx + '"' + (stamp ? ' checked' : '') + '><span>Gắn logo TOPCOM góc nhỏ bằng Canvas (giữ nguyên ảnh thật' + (seoBrandLogoUrl() ? '' : ' — cần tải logo ở Kho tri thức → DNA') + ')</span></label>' +
              (url ? '<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap"><img src="' + esc(url) + '" alt="' + esc(it.alt || '') + '" style="width:180px;height:100px;object-fit:cover;border-radius:8px;border:1px solid var(--desk-border)"><span class="desk-meta" style="flex:1;min-width:140px">✓ Đã chèn vào bài · Alt: <strong>' + esc(it.alt || '') + '</strong></span><button type="button" class="desk-btn sm danger" data-seo-rm-inline="' + idx + '">Bỏ ảnh</button></div>' : '') +
            '</div>';
          }).join('') +
        '</div>'
      : '';
    card = '<section class="desk-panel fb-step-card">' +
      '<div class="desk-panel-head"><h3>Bước 3 · Ảnh đại diện &amp; Minh họa bài SEO</h3><span class="desk-meta">Skill: ' + esc(d.designStyle?.skillName || 'Mặc định') + '</span></div>' +
      '<div class="desk-panel-body fb-form-stack">' +
        '<div class="fb-field"><span class="fb-field-label">Tỷ lệ ảnh đại diện</span><div class="fb-chip-row">' +
          SEO_RATIOS.map(([r, lbl]) => '<button type="button" class="desk-chip ' + (seoStudioState.ratio === r ? 'active' : '') + '" data-seo-ratio="' + r + '">' + esc(lbl) + '</button>').join('') +
        '</div></div>' +
        '<div class="fb-field"><span class="fb-field-label">Phong cách thumbnail</span><div class="fb-chip-row">' +
          '<button type="button" class="desk-chip ' + (seoStudioState.imageStyleMode === 'branded' ? 'active' : '') + '" data-seo-imgmode="branded">Có dải tiêu đề + logo TOPCOM (theo Skill web)</button>' +
          '<button type="button" class="desk-chip ' + (seoStudioState.imageStyleMode === 'clean' ? 'active' : '') + '" data-seo-imgmode="clean">Ảnh sạch không chữ</button>' +
        '</div></div>' +
        '<div class="fb-field"><label class="fb-field-label" for="seo-img-prompt">Prompt ảnh đại diện (' + esc(seoStudioState.ratio) + ')</label><textarea class="desk-textarea" id="seo-img-prompt" rows="4" placeholder="Mô tả ảnh đại diện bài SEO...">' + esc(seoStudioState.imagePrompt || art?.imagePrompt || '') + '</textarea></div>' +
        '<div class="fb-field"><label class="fb-field-label" for="seo-img-alt">Thẻ Alt ảnh đại diện (hiển thị như WordPress)</label><input class="desk-input" id="seo-img-alt" placeholder="vd: So sánh Vespa Sprint S và Piaggio Liberty tại TOPCOM" value="' + esc(art?.imageAlt || '') + '"></div>' +
        '<div class="desk-toolbar" style="flex-wrap:wrap">' +
          (wpImgs.length ? '<label class="desk-chk-item"><input type="checkbox" id="seo-use-ref"' + (seoStudioState.useProductRef ? ' checked' : '') + '><span>Đính kèm ' + wpImgs.length + ' ảnh xe gốc WP làm tham chiếu</span></label>' : '') +
          '<button type="button" class="desk-btn primary" id="seo-gen-img"' + (seoStudioState.imaging ? ' disabled' : '') + '>' + (seoStudioState.imaging ? 'Đang tạo ảnh…' : 'Tạo ảnh đại diện (Codex ' + esc(seoStudioState.ratio) + ')') + '</button>' +
        '</div>' +
        (seoStudioState.image ? '<div style="display:grid;gap:8px;justify-items:center"><img src="' + esc(seoStudioState.image.url) + '" alt="' + esc(art?.imageAlt || 'Ảnh SEO') + '" style="max-width:100%;max-height:420px;border-radius:10px;border:1px solid var(--desk-border)"><span class="seo-alt-caption"><strong>Alt:</strong> ' + esc(art?.imageAlt || '(Chưa đặt Alt text)') + '</span><label class="desk-chk-item"><input type="checkbox" id="seo-attach-img"' + (seoStudioState.attachImage ? ' checked' : '') + '><span>Đính kèm ảnh này khi lưu bài</span></label></div>' : '') +
        inlineHtml +
      '</div>' +
      seoStepFoot('write', 'edit', 'Tiếp theo: Chỉnh sửa & Meta →') +
    '</section>';
  } else if (step === 'edit') {
    const ilItems = seoStudioState.internalLinkItems || [];
    const ilBox = '<div class="seo-il-box">' +
      '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap"><strong>Internal Link (từ ' + esc(seoSiteUrl().replace(/^https?:\/\//, '')) + ')</strong>' +
      '<button type="button" class="desk-btn sm" id="seo-find-il"' + (seoStudioState.linkingBusy ? ' disabled' : '') + '>' + (seoStudioState.linkingBusy ? 'Đang tìm…' : 'Gợi ý Internal Link') + '</button></div>' +
      (ilItems.length
        ? '<div class="seo-il-list">' + ilItems.map((it, idx) =>
            '<div class="seo-il-item"><div style="min-width:0;flex:1"><strong>' + esc(it.title) + '</strong><div class="desk-meta" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + esc(it.url) + '</div></div>' +
            '<button type="button" class="desk-btn sm" data-seo-add-il="' + idx + '">' + (String(art?.body || '').includes(it.url) ? '✓ Đã chèn' : '+ Chèn') + '</button></div>'
          ).join('') + '</div>'
        : '<div class="desk-meta">Bấm <strong>Gợi ý Internal Link</strong> để tìm 3–5 bài liên quan trên website thật và chèn vào bài chỉ bằng 1 click.</div>') +
    '</div>';

    card = '<section class="desk-panel fb-step-card">' +
      '<div class="desk-panel-head"><h3>Bước 4 · Chỉnh sửa &amp; Xem trước SEO</h3><span class="desk-meta">' + (seoStudioState.editingArticle ? 'Đang sửa bài đã lưu' : 'Trái: sửa · Phải: SERP &amp; bài đọc') + '</span></div>' +
      '<div class="desk-panel-body fb-form-stack">' +
        (art
          ? '<div class="fb-edit-split">' +
              '<div class="fb-form-stack">' +
                '<div class="fb-field"><label class="fb-field-label" for="seo-e-kw">Từ khóa chính (để chấm điểm)</label><input class="desk-input" id="seo-e-kw" value="' + esc(seoStudioState.keyword) + '" placeholder="vd: bảo dưỡng vespa định kỳ"></div>' +
                '<div class="fb-field"><label class="fb-field-label" for="seo-e-title">Tiêu đề H1</label><input class="desk-input" id="seo-e-title" value="' + esc(art.title) + '"></div>' +
                '<div class="fb-field"><label class="fb-field-label" for="seo-e-mt">Meta Title</label><input class="desk-input" id="seo-e-mt" value="' + esc(art.metaTitle) + '"></div>' +
                '<div class="fb-field"><label class="fb-field-label" for="seo-e-md">Meta Description</label><textarea class="desk-textarea" id="seo-e-md" rows="2">' + esc(art.metaDescription) + '</textarea></div>' +
                '<div class="seo-two-col">' +
                  '<div class="fb-field"><label class="fb-field-label" for="seo-e-slug">Slug</label><input class="desk-input" id="seo-e-slug" value="' + esc(art.slug) + '"></div>' +
                  '<div class="fb-field"><label class="fb-field-label" for="seo-e-alt">Alt text ảnh đại diện</label><input class="desk-input" id="seo-e-alt" value="' + esc(art.imageAlt || '') + '"></div>' +
                '</div>' +
                ilBox +
                '<div class="fb-field"><label class="fb-field-label" for="seo-e-body">Nội dung Markdown</label><textarea class="desk-textarea fb-textarea-lg" id="seo-e-body" rows="14">' + esc(art.body) + '</textarea></div>' +
              '</div>' +
              '<div class="fb-preview-sticky" style="display:grid;gap:12px">' +
                '<div id="seo-live-score">' + seoRenderScoreCard(liveScore, true) + '</div>' +
                '<div class="desk-panel" style="padding:12px 14px;display:grid;gap:3px">' +
                  '<div class="desk-meta" style="color:#1a7f37" id="seo-prev-url">' + esc(seoSiteUrl().replace(/\/$/, '')) + '/' + esc(art.slug) + '</div>' +
                  '<div style="color:#1a0dab;font-size:17px;font-weight:600" id="seo-prev-mt">' + esc(art.metaTitle) + '</div>' +
                  '<div class="desk-meta" id="seo-prev-md">' + esc(art.metaDescription) + '</div>' +
                '</div>' +
                '<div class="desk-panel"><div class="desk-panel-body">' +
                  '<h2 id="seo-prev-h1" style="margin:0 0 10px;font-size:21px;line-height:1.3">' + esc(art.title) + '</h2>' +
                  (seoStudioState.image ? '<figure class="seo-reader-thumb" style="margin:0 0 14px"><img src="' + esc(seoStudioState.image.url) + '" alt="' + esc(art.imageAlt || '') + '"><figcaption class="seo-alt-caption" id="seo-prev-alt"><strong>Alt:</strong> ' + esc(art.imageAlt || '(Chưa đặt Alt text)') + '</figcaption></figure>' : '') +
                  '<div id="seo-prev-body">' + (typeof deskRenderMarkdown === 'function' ? deskRenderMarkdown(art.body) : esc(art.body)) + '</div>' +
                '</div></div>' +
              '</div>' +
            '</div>'
          : '<div class="desk-note">Chưa có bài SEO. Quay lại <strong>Bước 2 · Viết bài SEO</strong> để tạo bài trước.</div>') +
      '</div>' +
      seoStepFoot('image', 'save', seoStudioState.saving ? 'Đang lưu…' : (seoStudioState.editingArticle ? 'Cập nhật bài SEO →' : 'Lưu bài SEO →'), 'seo-step4-save') +
    '</section>';
  } else {
    card = '<section class="desk-panel fb-step-card">' +
      '<div class="desk-panel-head"><h3>Bước 5 · Hoàn tất</h3><span class="desk-meta">Lưu vào Kho bài viết SEO</span></div>' +
      '<div class="desk-panel-body fb-form-stack">' +
        (seoStudioState.saving ? '<div class="desk-note">Đang lưu bài SEO…</div>' : '') +
        (seoStudioState.savedArticle
          ? '<div class="fb-ok-box" style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap"><span>✓ Đã lưu bài SEO: <strong>' + esc(seoStudioState.savedArticle.title) + '</strong>' + (liveScore ? ' · Điểm SEO: <strong>' + esc(liveScore.total) + '/100</strong>' : '') + '</span><div class="desk-toolbar"><button type="button" class="desk-btn sm primary" id="seo-open-saved">Xem giao diện bài đọc</button><button type="button" class="desk-btn sm" id="seo-new-post">+ Tạo bài SEO mới</button></div></div>'
          : '') +
        (liveScore ? seoRenderScoreCard(liveScore, true) : '') +
        '<div class="desk-toolbar" style="flex-wrap:wrap">' +
          '<button type="button" class="desk-btn sm" id="seo-save-btn"' + (seoStudioState.saving || !art ? ' disabled' : '') + '>Lưu thêm bản mới</button>' +
          '<button type="button" class="desk-btn sm" id="seo-copy-md"' + (!art ? ' disabled' : '') + '>Sao chép Markdown</button>' +
        '</div>' +
      '</div>' +
      seoStepFoot('edit', '', '') +
    '</section>';
  }

  v.innerHTML = '<div class="desk">' + topBar + stepper + card + '</div>';
  seoBindEvents(v);
}

function seoBindEvents(v) {
  const rerender = () => seoRenderStudio(v);
  const siteBase = seoSiteUrl().replace(/\/$/, '');
  v.querySelectorAll('[data-seo-mode]').forEach(b => b.onclick = () => { seoStudioState.viewMode = b.dataset.seoMode; rerender(); });
  v.querySelectorAll('[data-seo-stab]').forEach(b => b.onclick = () => { seoStudioState.sourcesTab = b.dataset.seoStab; rerender(); });
  v.querySelectorAll('[data-seo-step]').forEach(b => b.onclick = () => { seoStudioState.step = b.dataset.seoStep; seoStudioState.viewMode = 'compose'; rerender(); });
  v.querySelectorAll('[data-seo-cat]').forEach(b => b.onclick = () => {
    seoStudioState.category = b.dataset.seoCat;
    const catMeta = (seoStudioState.data?.categories || []).find(c => c.key === seoStudioState.category);
    if (catMeta?.wpSlug && (seoStudioState.data?.wpTaxonomies?.postCats || []).some(x => x.slug === catMeta.wpSlug)) {
      seoStudioState.wpCategory = catMeta.wpSlug;
    }
    seoStudioState.productDropdownOpen = false;
    seoStudioState.compareOpenSlot = '';
    rerender();
  });
  const resetTop = v.querySelector('#seo-reset-top');
  if (resetTop) resetTop.onclick = () => { window.seoResetComposerState(); seoToast('Đã làm mới SEO Studio.', 'info'); rerender(); };
  const newPost = v.querySelector('#seo-new-post');
  if (newPost) newPost.onclick = () => { window.seoResetComposerState(); rerender(); };

  // WP Sync button (products + product_cat + categories)
  const syncBtn = v.querySelector('#seo-wp-sync');
  if (syncBtn) syncBtn.onclick = async () => {
    seoStudioState.syncingWp = true; rerender();
    try {
      const r = await seoApi('wp-sync', 'POST', { siteUrl: seoSiteUrl() });
      const [st, fbSt] = await Promise.all([seoApi('state'), api('fb/state').catch(() => null)]);
      seoStudioState.data = st;
      if (fbSt && typeof deskState === 'object') deskState.fbState = fbSt;
      const msg = `Đã quét ${r.catalogCount || 0} sản phẩm, ${r.taxonomies?.productCats?.length || 0} danh mục SP và ${r.taxonomies?.postCats?.length || 0} danh mục bài viết.`;
      seoToast(r.errors?.length ? msg + ' (Lưu ý: ' + r.errors[0] + ')' : msg, r.errors?.length ? 'warning' : 'success');
    } catch (e) { seoToast(e.message, 'error'); }
    finally { seoStudioState.syncingWp = false; rerender(); }
  };

  const wpCatSel = v.querySelector('#seo-wp-cat'); if (wpCatSel) wpCatSel.onchange = () => { seoStudioState.wpCategory = wpCatSel.value; };
  const pcatSel = v.querySelector('#seo-pcat-filter'); if (pcatSel) pcatSel.onchange = () => { seoStudioState.productCatFilter = pcatSel.value; rerender(); };

  // Product pickers (multi-tag, single, compare A/B)
  const prodQ = v.querySelector('#seo-prod-q');
  const prodDd = v.querySelector('#seo-prod-dd');
  const refreshProdDd = () => {
    if (!prodDd) return;
    prodDd.hidden = !seoStudioState.productDropdownOpen;
    if (seoStudioState.productDropdownOpen) {
      prodDd.innerHTML = seoRenderDropdownItems(seoFilterCatalog(seoStudioState.productQuery), seoStudioState.productIds, 'data-seo-prod-pick');
      prodDd.querySelectorAll('[data-seo-prod-pick]').forEach(btn => btn.onclick = () => {
        const id = btn.dataset.seoProdPick;
        if (seoStudioState.category === 'san_pham') seoStudioState.productIds = [id];
        else if (seoStudioState.productIds.includes(id)) seoStudioState.productIds = seoStudioState.productIds.filter(x => x !== id);
        else seoStudioState.productIds = [...seoStudioState.productIds.slice(0, 3), id];
        seoStudioState.productQuery = '';
        seoStudioState.productDropdownOpen = false;
        rerender();
      });
      prodDd.querySelectorAll('[data-seo-dd-close]').forEach(c => c.onclick = () => { seoStudioState.productDropdownOpen = false; rerender(); });
    }
  };
  if (prodQ) {
    prodQ.onfocus = () => { seoStudioState.productDropdownOpen = true; refreshProdDd(); };
    prodQ.oninput = () => { seoStudioState.productQuery = prodQ.value; seoStudioState.productDropdownOpen = true; refreshProdDd(); };
  }
  v.querySelectorAll('[data-seo-prod-rm]').forEach(b => b.onclick = () => {
    seoStudioState.productIds = seoStudioState.productIds.filter(x => x !== b.dataset.seoProdRm);
    rerender();
  });
  v.querySelectorAll('[data-seo-prod-pick]').forEach(btn => btn.onclick = () => {
    const id = btn.dataset.seoProdPick;
    if (seoStudioState.category === 'san_pham') seoStudioState.productIds = [id];
    else if (seoStudioState.productIds.includes(id)) seoStudioState.productIds = seoStudioState.productIds.filter(x => x !== id);
    else seoStudioState.productIds = [...seoStudioState.productIds.slice(0, 3), id];
    seoStudioState.productQuery = '';
    seoStudioState.productDropdownOpen = false;
    rerender();
  });

  // Compare A / B pickers
  ['A', 'B'].forEach(slot => {
    const inp = v.querySelector('#seo-cmp-q-' + slot);
    if (!inp) return;
    const dd = inp.parentElement?.querySelector('.fb-prod-dropdown');
    const qKey = slot === 'A' ? 'compareQueryA' : 'compareQueryB';
    const paint = () => {
      if (!dd) return;
      dd.hidden = seoStudioState.compareOpenSlot !== slot;
      if (!dd.hidden) {
        dd.innerHTML = seoRenderDropdownItems(seoFilterCatalog(seoStudioState[qKey]), [slot === 'A' ? seoStudioState.productIds[0] : seoStudioState.productIds[1]].filter(Boolean), `data-seo-cmp-pick="${slot}" data-id`);
        dd.querySelectorAll('[data-seo-cmp-pick]').forEach(btn => btn.onclick = () => {
          const next = [seoStudioState.productIds[0] || '', seoStudioState.productIds[1] || ''];
          next[slot === 'A' ? 0 : 1] = btn.dataset.id;
          seoStudioState.productIds = next.filter(Boolean).length === 2 ? next : next.map(x => x);
          seoStudioState[qKey] = '';
          seoStudioState.compareOpenSlot = '';
          rerender();
        });
        dd.querySelectorAll('[data-seo-dd-close]').forEach(c => c.onclick = () => { seoStudioState.compareOpenSlot = ''; rerender(); });
      }
    };
    inp.onfocus = () => { seoStudioState.compareOpenSlot = slot; paint(); };
    inp.oninput = () => { seoStudioState[qKey] = inp.value; seoStudioState.compareOpenSlot = slot; paint(); };
    if (seoStudioState.compareOpenSlot === slot) paint();
  });
  v.querySelectorAll('[data-seo-cmp-clear]').forEach(b => b.onclick = () => {
    const slot = b.dataset.seoCmpClear;
    const next = [seoStudioState.productIds[0] || '', seoStudioState.productIds[1] || ''];
    next[slot === 'A' ? 0 : 1] = '';
    seoStudioState.productIds = next;
    rerender();
  });
  const swapBtn = v.querySelector('#seo-cmp-swap');
  if (swapBtn) swapBtn.onclick = () => {
    if (seoCatalog().length) seoStudioState.productIds = [seoStudioState.productIds[1] || '', seoStudioState.productIds[0] || ''];
    else [seoStudioState.customCompareA, seoStudioState.customCompareB] = [seoStudioState.customCompareB, seoStudioState.customCompareA];
    rerender();
  };
  v.querySelectorAll('[data-seo-dd-close]').forEach(c => c.onclick = () => { seoStudioState.productDropdownOpen = false; seoStudioState.compareOpenSlot = ''; rerender(); });

  const bv = (sel, obj, key) => { const x = v.querySelector(sel); if (x) x.oninput = () => { obj[key] = x.value; }; };
  bv('#seo-kw', seoStudioState, 'keyword');
  bv('#seo-kw2', seoStudioState, 'secondaryKeywords');
  bv('#seo-prod', seoStudioState, 'customProduct');
  bv('#seo-cmp-A', seoStudioState, 'customCompareA');
  bv('#seo-cmp-B', seoStudioState, 'customCompareB');
  bv('#seo-wc', seoStudioState, 'wordCount');
  bv('#seo-topic', seoStudioState, 'topic');
  bv('#seo-notes', seoStudioState, 'extraNotes');
  bv('#seo-img-prompt', seoStudioState, 'imagePrompt');
  if (seoStudioState.article) bv('#seo-img-alt', seoStudioState.article, 'imageAlt');
  v.querySelectorAll('[data-seo-cf]').forEach(inp => { inp.oninput = () => { seoStudioState.catFields[inp.dataset.seoCf] = inp.value; }; });

  const runGenSeo = async () => {
    const cleanIds = (seoStudioState.productIds || []).filter(Boolean);
    const fallbackCustom = seoStudioState.category === 'so_sanh' && !cleanIds.length
      ? [seoStudioState.customCompareA, seoStudioState.customCompareB].filter(Boolean).join(' vs ')
      : seoStudioState.customProduct;
    seoStudioState.generating = true; seoStudioState.savedArticle = null; seoStudioState.editingArticle = null; seoStudioState.step = 'write'; rerender();
    try {
      const r = await seoApi('generate', 'POST', {
        category: seoStudioState.category,
        wpCategory: seoStudioState.wpCategory,
        ratio: seoStudioState.ratio,
        productIds: cleanIds,
        catFields: seoStudioState.catFields,
        keyword: seoStudioState.keyword,
        secondaryKeywords: seoStudioState.secondaryKeywords,
        customProduct: fallbackCustom,
        wordCount: Number(seoStudioState.wordCount) || 1200,
        topic: seoStudioState.topic,
        extraNotes: seoStudioState.extraNotes,
      });
      seoStudioState.article = r.article;
      seoStudioState.model = r.model || '';
      if (r.article?.imagePrompt) seoStudioState.imagePrompt = r.article.imagePrompt;
      seoToast(`Đã viết bài SEO (Điểm sơ bộ: ${r.score?.total ?? '—'}/100).`, 'success');
    } catch (e) { seoToast(e.message, 'error'); }
    finally { seoStudioState.generating = false; rerender(); }
  };
  const gb = v.querySelector('#seo-gen-btn'); if (gb) gb.onclick = runGenSeo;
  const nw = v.querySelector('#seo-next-write');
  if (nw) nw.onclick = () => {
    if (!seoStudioState.article && (seoStudioState.keyword.trim() || seoStudioState.topic.trim() || seoStudioState.productIds.some(Boolean))) runGenSeo();
    else { seoStudioState.step = 'write'; rerender(); }
  };

  // Step 3 thumbnail options
  v.querySelectorAll('[data-seo-ratio]').forEach(b => b.onclick = () => { seoStudioState.ratio = b.dataset.seoRatio; rerender(); });
  v.querySelectorAll('[data-seo-imgmode]').forEach(b => b.onclick = () => { seoStudioState.imageStyleMode = b.dataset.seoImgmode; rerender(); });
  const refChk = v.querySelector('#seo-use-ref'); if (refChk) refChk.onchange = () => { seoStudioState.useProductRef = refChk.checked; };
  const gi = v.querySelector('#seo-gen-img');
  if (gi) gi.onclick = async () => {
    const rawPrompt = (seoStudioState.imagePrompt || seoStudioState.article?.imagePrompt || '').trim();
    if (!rawPrompt) { seoToast('Hãy nhập mô tả ảnh đại diện trước.', 'warning'); return; }
    const seoRule = seoStudioState.imageStyleMode === 'clean'
      ? `\n\nCHẾ ĐỘ ẢNH ĐẠI DIỆN SEO WEBSITE (${seoStudioState.ratio}): ảnh editorial ngang sạch thoáng, KHÔNG vẽ chữ headline, KHÔNG hotline, KHÔNG badge khuyến mãi.`
      : `\n\nCHẾ ĐỘ THUMBNAIL SEO WEBSITE (${seoStudioState.ratio}): bám sát Skill topcom-seo-design-style — đặt logo TOPCOM góc trên trái, dải tiêu đề ngắn gọn dễ đọc ở kích thước blog thumbnail, KHÔNG nhét hotline/giá sốc/poster khuyến mãi kiểu Facebook.`;
    const refIds = seoStudioState.useProductRef ? seoSelectedProducts().filter(p => p.image_url).map(p => p.id) : [];
    seoStudioState.imaging = true; rerender();
    try {
      const r = await api('fb/generate-image', {
        prompt: rawPrompt + seoRule,
        title: seoStudioState.article?.title || '',
        ratio: seoStudioState.ratio || '1.91:1',
        productIds: refIds,
        useReference: refIds.length > 0,
        styleKey: 'seo',
      });
      seoStudioState.image = r;
      seoStudioState.attachImage = true;
      seoToast(`Đã tạo ảnh đại diện ${seoStudioState.ratio} cho bài SEO.`, 'success');
    } catch (e) { seoToast(e.message, 'error'); }
    finally { seoStudioState.imaging = false; rerender(); }
  };
  const aiChk = v.querySelector('#seo-attach-img'); if (aiChk) aiChk.onchange = () => { seoStudioState.attachImage = aiChk.checked; };

  // Inline illustrations (3 sources: AI / WP / Upload + optional Canvas logo)
  v.querySelectorAll('[data-seo-il-src]').forEach(b => b.onclick = () => {
    seoStudioState.inlineSources[Number(b.dataset.seoIlSrc)] = b.dataset.mode;
    rerender();
  });
  v.querySelectorAll('[data-seo-il-logo]').forEach(c => c.onchange = () => {
    seoStudioState.inlineStampLogo[Number(c.dataset.seoIlLogo)] = c.checked;
  });
  v.querySelectorAll('[data-seo-il-alt]').forEach(x => {
    x.oninput = () => { const it = seoStudioState.article?.inlineImages?.[Number(x.dataset.seoIlAlt)]; if (it) it.alt = x.value; };
  });
  v.querySelectorAll('[data-seo-il-cap]').forEach(x => {
    x.oninput = () => { const it = seoStudioState.article?.inlineImages?.[Number(x.dataset.seoIlCap)]; if (it) it.caption = x.value; };
  });
  v.querySelectorAll('[data-seo-il-prompt]').forEach(x => {
    x.oninput = () => { const it = seoStudioState.article?.inlineImages?.[Number(x.dataset.seoIlPrompt)]; if (it) it.prompt = x.value; };
  });
  v.querySelectorAll('[data-seo-il-wpurl]').forEach(x => {
    x.oninput = () => { seoStudioState.inlineWpUrl[Number(x.dataset.seoIlWpurl)] = x.value; };
  });
  const finishInlineSave = async (idx, saved) => {
    const it = seoStudioState.article?.inlineImages?.[idx];
    if (!it) return;
    const prevUrl = it.file ? '/images/' + encodeURIComponent(it.file) : '';
    let finalRes = saved;
    if (seoStudioState.inlineStampLogo[idx] && seoBrandLogoUrl()) {
      const stamped = await seoStampLogoOnDataUrl(saved.url, true);
      if (stamped && stamped.startsWith('data:image/')) {
        finalRes = await seoApi('save-image', 'POST', { dataUrl: stamped });
      }
    }
    it.file = finalRes.file;
    seoStudioState.article.body = seoInsertInlineImage(seoStudioState.article.body, it.section, it.alt || it.section, it.caption || '', finalRes.url, prevUrl);
    seoToast(prevUrl ? 'Đã thay thế ảnh minh họa trong bài.' : 'Đã chèn ảnh minh họa vào bài.', 'success');
  };
  v.querySelectorAll('[data-seo-rm-inline]').forEach(b => b.onclick = () => {
    const idx = Number(b.dataset.seoRmInline);
    const it = seoStudioState.article?.inlineImages?.[idx];
    if (!it?.file) return;
    const prevUrl = '/images/' + encodeURIComponent(it.file);
    seoStudioState.article.body = seoRemoveInlineImage(seoStudioState.article.body, prevUrl);
    it.file = '';
    seoToast('Đã bỏ ảnh minh họa khỏi bài.', 'info');
    rerender();
  });
  v.querySelectorAll('[data-seo-gen-inline]').forEach(b => b.onclick = async () => {
    const idx = Number(b.dataset.seoGenInline);
    const it = seoStudioState.article?.inlineImages?.[idx];
    if (!it || !String(it.prompt || '').trim()) { seoToast('Hãy nhập mô tả ảnh minh họa.', 'warning'); return; }
    const refIds = seoSelectedProducts().filter(p => p.image_url).map(p => p.id);
    seoStudioState.inlineImagingIdx = idx; rerender();
    try {
      const r = await api('fb/generate-image', {
        prompt: String(it.prompt).trim() + `\n\nẢNH MINH HỌA TRONG BÀI SEO WEBSITE (${seoStudioState.ratio}): ảnh ngang sạch đẹp, KHÔNG chữ headline, KHÔNG hotline, KHÔNG badge quảng cáo.`,
        title: it.section || '',
        ratio: seoStudioState.ratio || '16:9',
        productIds: refIds,
        useReference: refIds.length > 0,
        styleKey: 'seo',
      });
      await finishInlineSave(idx, r);
    } catch (e) { seoToast(e.message, 'error'); }
    finally { seoStudioState.inlineImagingIdx = -1; rerender(); }
  });
  v.querySelectorAll('[data-seo-il-pickwp]').forEach(b => b.onclick = async () => {
    const idx = Number(b.dataset.seoIlPickwp);
    seoStudioState.inlineWpUrl[idx] = b.dataset.url;
    seoStudioState.inlineImagingIdx = idx; rerender();
    try {
      const saved = await seoApi('save-image', 'POST', { url: b.dataset.url });
      await finishInlineSave(idx, saved);
    } catch (e) { seoToast(e.message, 'error'); }
    finally { seoStudioState.inlineImagingIdx = -1; rerender(); }
  });
  v.querySelectorAll('[data-seo-use-wp]').forEach(b => b.onclick = async () => {
    const idx = Number(b.dataset.seoUseWp);
    const u = String(seoStudioState.inlineWpUrl[idx] || '').trim();
    if (!u) { seoToast('Hãy chọn ảnh xe WP hoặc dán link ảnh.', 'warning'); return; }
    seoStudioState.inlineImagingIdx = idx; rerender();
    try {
      const saved = await seoApi('save-image', 'POST', { url: u });
      await finishInlineSave(idx, saved);
    } catch (e) { seoToast(e.message, 'error'); }
    finally { seoStudioState.inlineImagingIdx = -1; rerender(); }
  });
  v.querySelectorAll('[data-seo-il-file]').forEach(inp => inp.onchange = async () => {
    const idx = Number(inp.dataset.seoIlFile);
    const f = inp.files?.[0];
    if (!f) return;
    seoStudioState.inlineImagingIdx = idx; rerender();
    try {
      const dataUrl = await new Promise((resolve, reject) => {
        const rd = new FileReader();
        rd.onload = () => resolve(String(rd.result || ''));
        rd.onerror = () => reject(Error('Không đọc được file ảnh'));
        rd.readAsDataURL(f);
      });
      const stamped = seoStudioState.inlineStampLogo[idx] ? await seoStampLogoOnDataUrl(dataUrl, true) : dataUrl;
      const saved = await seoApi('save-image', 'POST', { dataUrl: stamped });
      const it = seoStudioState.article?.inlineImages?.[idx];
      if (it) {
        const prevUrl = it.file ? '/images/' + encodeURIComponent(it.file) : '';
        it.file = saved.file;
        seoStudioState.article.body = seoInsertInlineImage(seoStudioState.article.body, it.section, it.alt || it.section, it.caption || '', saved.url, prevUrl);
      }
      seoToast('Đã tải & chèn ảnh thực tế vào bài.', 'success');
    } catch (e) { seoToast(e.message, 'error'); }
    finally { seoStudioState.inlineImagingIdx = -1; rerender(); }
  });

  // Step 4 Internal Links
  const findIl = v.querySelector('#seo-find-il');
  if (findIl) findIl.onclick = async () => {
    seoStudioState.linkingBusy = true; rerender();
    try {
      const r = await seoApi('internal-links', 'POST', {
        keyword: seoStudioState.keyword || seoStudioState.article?.title || '',
        topic: seoStudioState.topic,
        siteUrl: seoSiteUrl(),
        limit: 5,
      });
      seoStudioState.internalLinkItems = r.items || [];
      seoToast(seoStudioState.internalLinkItems.length ? `Tìm thấy ${seoStudioState.internalLinkItems.length} bài liên quan.` : 'Chưa tìm thấy bài khớp từ khóa này.', seoStudioState.internalLinkItems.length ? 'success' : 'info');
    } catch (e) { seoToast(e.message, 'error'); }
    finally { seoStudioState.linkingBusy = false; rerender(); }
  };
  v.querySelectorAll('[data-seo-add-il]').forEach(b => b.onclick = () => {
    const it = seoStudioState.internalLinkItems?.[Number(b.dataset.seoAddIl)];
    if (!it || !seoStudioState.article) return;
    seoStudioState.article.body = seoInsertInternalLink(seoStudioState.article.body, it.title, it.url);
    seoToast('Đã chèn Internal Link vào bài.', 'success');
    rerender();
  });

  if (seoStudioState.article) {
    const a = seoStudioState.article;
    const refreshLiveScore = () => {
      const box = v.querySelector('#seo-live-score');
      if (box) box.innerHTML = seoRenderScoreCard(seoCurrentScore(), true);
    };
    const kwE = v.querySelector('#seo-e-kw');
    if (kwE) kwE.oninput = () => { seoStudioState.keyword = kwE.value; refreshLiveScore(); };
    const be = (sel, key, onChange) => {
      const x = v.querySelector(sel);
      if (!x) return;
      x.oninput = () => { a[key] = x.value; if (onChange) onChange(x.value); refreshLiveScore(); };
    };
    be('#seo-e-title', 'title', val => { const p = v.querySelector('#seo-prev-h1'); if (p) p.textContent = val; });
    be('#seo-e-mt', 'metaTitle', val => { const p = v.querySelector('#seo-prev-mt'); if (p) p.textContent = val; });
    be('#seo-e-md', 'metaDescription', val => { const p = v.querySelector('#seo-prev-md'); if (p) p.textContent = val; });
    be('#seo-e-slug', 'slug', val => { const p = v.querySelector('#seo-prev-url'); if (p) p.textContent = siteBase + '/' + val; });
    be('#seo-e-alt', 'imageAlt', val => { const p = v.querySelector('#seo-prev-alt'); if (p) p.innerHTML = '<strong>Alt:</strong> ' + esc(val || '(Chưa đặt Alt text)'); });
    be('#seo-e-body', 'body', val => { const p = v.querySelector('#seo-prev-body'); if (p && typeof deskRenderMarkdown === 'function') p.innerHTML = deskRenderMarkdown(val); });
  }

  const runSaveSeo = async (forceNew = false) => {
    const a = seoStudioState.article;
    if (!a?.body?.trim()) { seoToast('Chưa có bài SEO để lưu.', 'warning'); return; }
    seoStudioState.saving = true; seoStudioState.step = 'save'; rerender();
    const imgFile = (seoStudioState.image?.file && seoStudioState.attachImage) ? seoStudioState.image.file : null;
    const metaPayload = {
      category: seoStudioState.category,
      wpCategory: seoStudioState.wpCategory,
      ratio: seoStudioState.ratio,
      productIds: (seoStudioState.productIds || []).filter(Boolean),
      catFields: seoStudioState.catFields,
      title: a.title,
      body: a.body,
      keyword: seoStudioState.keyword,
      metaTitle: a.metaTitle,
      metaDescription: a.metaDescription,
      slug: a.slug,
      imageAlt: a.imageAlt,
      wordCount: Number(seoStudioState.wordCount) || 1200,
      inlineImages: a.inlineImages || [],
    };
    try {
      if (!forceNew && seoStudioState.editingArticle?.id) {
        const eid = seoStudioState.editingArticle.id;
        try {
          const r = await api('content/' + encodeURIComponent(eid), {
            action: 'edit',
            title: a.title || seoStudioState.keyword || 'Bài viết SEO',
            body: a.body,
            updatedAt: seoStudioState.editingArticle.updatedAt,
            imageFile: imgFile || undefined,
          });
          seoStudioState.editingArticle.updatedAt = r.updatedAt || seoStudioState.editingArticle.updatedAt;
        } catch (err) {
          if (!/chưa thay đổi/i.test(String(err?.message || ''))) throw err;
        }
        await seoApi('meta/' + encodeURIComponent(eid), 'POST', metaPayload);
        seoStudioState.savedArticle = { id: eid, title: a.title };
        if (typeof api === 'function') data = await api('dashboard').catch(() => data);
        seoToast('Đã cập nhật bài SEO & điểm chuẩn SEO.', 'success');
      } else {
        const saved = await seoApi('save-draft', 'POST', {
          ...metaPayload,
          title: a.title || seoStudioState.keyword || 'Bài viết SEO',
          imageFile: imgFile,
        });
        seoStudioState.savedArticle = saved;
        if (typeof api === 'function') data = await api('dashboard').catch(() => data);
        seoToast('Đã lưu bài SEO vào Kho bài viết.', 'success');
      }
    } catch (e) { seoToast(e.message, 'error'); }
    finally { seoStudioState.saving = false; rerender(); }
  };
  const s4 = v.querySelector('#seo-step4-save'); if (s4) s4.onclick = () => { if (!seoStudioState.saving) runSaveSeo(false); };
  const sb = v.querySelector('#seo-save-btn'); if (sb) sb.onclick = () => runSaveSeo(true);
  const os = v.querySelector('#seo-open-saved'); if (os && seoStudioState.savedArticle?.id) os.onclick = () => openContent(seoStudioState.savedArticle.id);
  const cm = v.querySelector('#seo-copy-md');
  if (cm) cm.onclick = async () => {
    try { await navigator.clipboard.writeText(seoStudioState.article?.body || ''); seoToast('Đã sao chép Markdown bài SEO.', 'success'); }
    catch { seoToast('Trình duyệt chặn sao chép.', 'error'); }
  };

  // SEO Design Style handlers
  const dsFile = v.querySelector('#seo-ds-file');
  if (dsFile) dsFile.onchange = async () => {
    const list = [...(dsFile.files || [])].slice(0, 20);
    dsFile.value = '';
    if (!list.length) return;
    seoStudioState.uploadingDesign = true; rerender();
    let ok = 0, dup = 0, lastErr = '';
    try {
      for (const f of list) {
        const dataUrl = await new Promise((resolve, reject) => {
          const rd = new FileReader();
          rd.onload = () => resolve(String(rd.result || ''));
          rd.onerror = () => reject(Error('Không đọc được file ' + f.name));
          rd.readAsDataURL(f);
        });
        try {
          const res = await seoApi('design-samples', 'POST', { name: f.name, dataUrl });
          if (res?.duplicate || res?.skipped) dup++;
          else ok++;
        }
        catch (e) { lastErr = e.message; }
      }
      seoStudioState.data = await seoApi('state');
      const dupNote = dup ? ` (bỏ qua ${dup} ảnh trùng)` : '';
      if (ok > 0) seoToast(`Đã tải lên ${ok} ảnh mẫu SEO${dupNote}.` + (lastErr ? ' ' + lastErr : ''), (lastErr || dup) ? 'warning' : 'success');
      else if (dup > 0) seoToast(`Tất cả ${dup} ảnh đã tồn tại, bỏ qua trùng.`, 'info');
      else seoToast(lastErr || 'Không tải lên được ảnh nào.', 'error');
    } finally { seoStudioState.uploadingDesign = false; rerender(); }
  };
  v.querySelectorAll('[data-seo-del-ds]').forEach(b => b.onclick = async () => {
    try { await seoApi('design-samples/' + encodeURIComponent(b.dataset.seoDelDs), 'DELETE'); seoStudioState.data = await seoApi('state'); seoToast('Đã xóa ảnh mẫu SEO.', 'info'); rerender(); }
    catch (e) { seoToast(e.message, 'error'); }
  });
  const extDs = v.querySelector('#seo-extract-ds');
  if (extDs) extDs.onclick = async () => {
    seoStudioState.extractingDesign = true; rerender();
    try {
      await seoApi('design-style/extract', 'POST', {});
      seoStudioState.data = await seoApi('state');
      seoToast('Đã rút trích Skill ảnh SEO riêng (SKILL.md).', 'success');
    } catch (e) { seoToast(e.message, 'error'); }
    finally { seoStudioState.extractingDesign = false; rerender(); }
  };
  const cds = v.querySelector('#seo-copy-dskill');
  if (cds) cds.onclick = async () => {
    try { await navigator.clipboard.writeText(seoStudioState.data?.designStyle?.skillMarkdown || ''); seoToast('Đã sao chép SKILL.md ảnh SEO.', 'success'); }
    catch { seoToast('Không sao chép được.', 'error'); }
  };
  const dds = v.querySelector('#seo-dl-dskill');
  if (dds) dds.onclick = () => {
    const md = seoStudioState.data?.designStyle?.skillMarkdown || '';
    if (!md) return;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([md], { type: 'text/markdown;charset=utf-8' }));
    a.download = 'SKILL-seo-design.md';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
  };

  // Voice learning handlers
  const syncSmp = () => {
    const fmt = v.querySelector('#seo-smp-fmt'); if (fmt) seoStudioState.sampleForm.format = fmt.value;
    const urls = v.querySelector('#seo-smp-urls'); if (urls) seoStudioState.sampleForm.urls = urls.value;
    const ta = v.querySelector('#seo-smp-text'); if (ta) seoStudioState.sampleForm.text = ta.value;
  };
  const savePending = async () => {
    syncSmp();
    const sf = seoStudioState.sampleForm;
    let count = 0;
    const notes = [];
    if ((sf.text || '').trim() || (sf.files || []).length) {
      const r = await seoApi('samples', 'POST', { format: sf.format, text: sf.text || '', files: sf.files || [] });
      count += r.count || 0;
      sf.text = ''; sf.files = [];
    }
    if ((sf.urls || '').trim()) {
      const r = await seoApi('samples/from-url', 'POST', { format: sf.format, urls: sf.urls });
      count += r.count || 0;
      const bad = (r.results || []).filter(x => !x.ok);
      if (bad.length) notes.push(`${bad.length} URL lỗi: ${bad[0].error}`);
      if (r.count > 0 || !bad.length) sf.urls = '';
    }
    return { count, notes };
  };
  const fi = v.querySelector('#seo-smp-file');
  if (fi) fi.onchange = async () => {
    syncSmp();
    const list = [...(fi.files || [])].slice(0, 20);
    if (!list.length) return;
    seoStudioState.sampleForm.files = await Promise.all(list.map(async f => ({ name: f.name, content: await f.text() })));
    seoToast(`Đã nạp ${list.length} file SEO mẫu.`, 'info');
    rerender();
  };
  const sfEl = v.querySelector('#seo-sample-form');
  if (sfEl) sfEl.onsubmit = async e => {
    e.preventDefault();
    try {
      const { count, notes } = await savePending();
      seoStudioState.data = await seoApi('state');
      seoToast(count > 0 ? `Đã lưu ${count} bài SEO mẫu.` + (notes.length ? ' ' + notes[0] : '') : (notes[0] || 'Chưa có nội dung hợp lệ.'), notes.length ? 'warning' : 'success');
      rerender();
    } catch (err) { seoToast(err.message, 'error'); }
  };
  v.querySelectorAll('[data-seo-del-smp]').forEach(b => b.onclick = async () => {
    try { await seoApi('samples/' + encodeURIComponent(b.dataset.seoDelSmp), 'DELETE'); seoStudioState.data = await seoApi('state'); seoToast('Đã xóa bài mẫu.', 'info'); rerender(); }
    catch (e) { seoToast(e.message, 'error'); }
  });
  const ext = v.querySelector('#seo-extract-sg');
  if (ext) ext.onclick = async () => {
    seoStudioState.extracting = true; rerender();
    try {
      const { count, notes } = await savePending();
      await seoApi('style-guide/extract', 'POST', {});
      seoStudioState.data = await seoApi('state');
      seoToast((count ? `Đã nhập ${count} bài & ` : 'Đã ') + 'đúc kết Skill giọng văn SEO (SKILL.md).' + (notes.length ? ' ' + notes[0] : ''), notes.length ? 'warning' : 'success');
    } catch (e) { seoToast(e.message, 'error'); }
    finally { seoStudioState.extracting = false; rerender(); }
  };
  const cs = v.querySelector('#seo-copy-skill');
  if (cs) cs.onclick = async () => {
    try { await navigator.clipboard.writeText(seoStudioState.data?.styleGuide?.skillMarkdown || ''); seoToast('Đã sao chép SKILL.md SEO.', 'success'); }
    catch { seoToast('Không sao chép được.', 'error'); }
  };
  const ds = v.querySelector('#seo-dl-skill');
  if (ds) ds.onclick = () => {
    const md = seoStudioState.data?.styleGuide?.skillMarkdown || '';
    if (!md) return;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([md], { type: 'text/markdown;charset=utf-8' }));
    a.download = 'SKILL-seo.md';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
  };
}

function deskSeoStudio(v) {
  if (!seoStudioState.loaded && !seoStudioState.loading) {
    v.innerHTML = '<div class="desk"><div class="desk-note">Đang tải Viết bài SEO…</div></div>';
    seoLoadState(v);
    return;
  }
  seoRenderStudio(v);
}
