/* TOPCOM Facebook Studio UI - 2-column composer, multi-tag searchable picker, 5 distinct Canvas layouts + 5 styles, free AI image mode */
const fbStudioState = {
  loaded: false,
  loading: false,
  data: null,
  viewMode: 'compose', // 'compose' | 'sources'
  step: 'content', // 'content' | 'write' | 'image' | 'edit' | 'save'
  managerTab: 'sources',
  outputTab: 'post',
  // Composer state
  showroomId: '',
  category: 'ban_xe',
  productId: '',
  productIds: [],
  productQuery: '',
  productDropdownOpen: false,
  customProduct: '',
  topic: '',
  confirmedOffer: '',
  channel: 'Page showroom',
  length: 'Tự động theo chủ đề',
  audience: '',
  extraNotes: '',
  catFields: {},
  // Generation state
  generating: false,
  briefing: false,
  scanning: false,
  extracting: false,
  extractingDesign: false,
  uploadingDesign: false,
  aiImaging: false,
  savingDraft: false,
  refChecking: false,
  refCheckKey: '',
  refCheckMap: {},
  error: '',
  notice: '',
  result: null,
  resultFingerprint: '',
  imageBrief: null,
  briefMode: 'withText', // 'withText' | 'noText'
  variantIdx: 0,
  savedArticle: null,
  editingArticle: null,
  // Image tab state
  imageMode: 'ai', // 'ai' (default) | 'canvas' (option 2)
  aiFeedback: '',
  aiModelHints: { fb_write: 'AI', fb_brief: 'AI' },
  canvas: {
    template: 'product', // 'product' | 'promo' | 'service' | 'handover' | 'editorial'
    style: 'classic', // 'classic' | 'cream' | 'minimal' | 'crimson' | 'midnight'
    ratio: '4:5',
    headline: 'PHONG CÁCH Ý TẠI SHOWROOM TOPCOM',
    subline: 'Piaggio · Vespa chính hãng',
    handwritingLine: 'Bộ sưu tập mới',
    benefits: 'Tư vấn trực tiếp theo nhu cầu\nHỗ trợ hẹn xem xe & lái thử',
    photoSource: 'product', // 'product' | 'upload' | 'none'
    uploadedDataUrl: '',
    uploadedDataUrls: [], // [{ name, dataUrl }] up to 6 angles/shots
  },
  aiPrompt: '',
  aiIncludeShowroom: true,
  aiUseReference: true,
  aiImage: null,
  attachAiImage: false,
  // Manager drafts
  srcForm: { kind: 'wordpress', label: '', url: '' },
  sampleForm: { text: '', urls: '', files: [], format: 'post', showroomId: '' },
  fbLoginModal: null,
  showroomForm: { id: '', name: '', region: 'Hà Nội', address: '', hotline: '', zalo: '', page_url: '', hashtags: '' },
};

const FB_RATIO_DIMS = {
  '4:5': [1080, 1350],
  '1:1': [1080, 1080],
  '4:3': [1448, 1086],
  '9:16': [1080, 1920],
};

const FB_LAYOUTS = [
  ['product', 'Showcase xe'],
  ['promo', 'Banner khuyến mãi'],
  ['service', 'Lưới dịch vụ'],
  ['handover', 'Polaroid bàn giao'],
  ['editorial', 'Tạp chí chia đôi'],
];

const FB_STYLES = {
  classic: { label: 'TOPCOM Classic', bg1: '#072a61', bg2: '#0b4ea2', ink: '#ffffff', muted: 'rgba(255,255,255,0.86)', eyebrow: '#fda4af', accent: '#d92332', accentInk: '#ffffff', card: '#f8fafc', pill: 'rgba(255,255,255,0.16)', footerBg: '#061d42', footerInk: '#ffffff', swatch: '#0b4ea2', light: false },
  cream: { label: 'Italian Cream', bg1: '#f7f3eb', bg2: '#efe8d8', ink: '#261e1a', muted: '#5f5249', eyebrow: '#14532d', accent: '#14532d', accentInk: '#ffffff', card: '#ffffff', pill: 'rgba(38,30,26,0.08)', footerBg: '#261e1a', footerInk: '#f7f3eb', swatch: '#e6dcc5', light: true },
  minimal: { label: 'Minimal White', bg1: '#ffffff', bg2: '#f1f5f9', ink: '#0f172a', muted: '#475569', eyebrow: '#0369a1', accent: '#0284c7', accentInk: '#ffffff', card: '#ffffff', pill: 'rgba(15,23,42,0.06)', footerBg: '#0f172a', footerInk: '#ffffff', swatch: '#e2e8f0', light: true },
  crimson: { label: 'Crimson Sport', bg1: '#7f1d1d', bg2: '#b91c1c', ink: '#ffffff', muted: 'rgba(255,255,255,0.9)', eyebrow: '#fef08a', accent: '#facc15', accentInk: '#111827', card: '#fff7ed', pill: 'rgba(255,255,255,0.16)', footerBg: '#450a0a', footerInk: '#fef2f2', swatch: '#b91c1c', light: false },
  midnight: { label: 'Midnight Gold', bg1: '#0f172a', bg2: '#1e293b', ink: '#f8fafc', muted: 'rgba(248,250,252,0.82)', eyebrow: '#fde047', accent: '#eab308', accentInk: '#0f172a', card: '#f8fafc', pill: 'rgba(234,179,8,0.18)', footerBg: '#020617', footerInk: '#f8fafc', swatch: '#eab308', light: false },
};

const FB_STEPS = [
  ['content', 'Xác định nội dung'],
  ['write', 'Viết & chỉnh bài'],
  ['image', 'Tạo ảnh'],
  ['review', 'Xem lại & Lưu'],
];

const FB_CATEGORY_FIELDS = {
  ban_xe: [
    { key: 'highlightColor', label: 'Màu xe / Phiên bản nổi bật', placeholder: 'vd: Đen mờ, Trắng ngọc trai, bản S...' },
    { key: 'drivingFeel', label: 'Điểm nhấn muốn tập trung', placeholder: 'vd: Kiểu dáng Ý, cốp rộng, đèn Full LED...' },
  ],
  dich_vu: [
    { key: 'serviceName', label: 'Hạng mục dịch vụ / Gói bảo dưỡng', placeholder: 'vd: Bảo dưỡng định kỳ, sơn dặm, cứu hộ 24/7...' },
    { key: 'warrantyNote', label: 'Cam kết / Thời gian dự kiến', placeholder: 'vd: Phụ tùng chính hãng, kiểm tra nhanh trong ngày...' },
  ],
  phu_kien: [
    { key: 'accessoryName', label: 'Tên phụ kiện / Phụ tùng', placeholder: 'vd: Khung bảo vệ inox, thảm sàn, lốp chính hãng...' },
    { key: 'compatibility', label: 'Dòng xe lắp vừa', placeholder: 'vd: Vespa Sprint / Primavera / GTS...' },
  ],
  ban_giao: [
    { key: 'customerName', label: 'Tên khách hàng / Gia đình', placeholder: 'vd: Anh Minh, chị Lan & gia đình...' },
    { key: 'deliveryDate', label: 'Ngày bàn giao / Dịp đặc biệt', placeholder: 'vd: Sáng thứ 7, quà tặng sinh nhật...' },
    { key: 'deliveryNote', label: 'Câu chuyện / Lời chúc bàn giao', placeholder: 'vd: Chúc anh chị vạn dặm bình an, nhận liền 3 xe màu đỏ...' },
  ],
  khuyen_mai: [
    { key: 'eventName', label: 'Tên chương trình / Sự kiện', placeholder: 'vd: Ưu đãi cuối năm, ngày hội tri ân...' },
    { key: 'eventTime', label: 'Thời gian / Địa điểm áp dụng', placeholder: 'vd: 8h–17h thứ 7 & CN tại 231 Lê Duẩn...' },
  ],
  lai_thu: [
    { key: 'testModels', label: 'Dòng xe sẵn sàng lái thử', placeholder: 'vd: Vespa Sprint S 125, Piaggio Liberty 125, Medley S...' },
    { key: 'testTime', label: 'Thời gian / Địa điểm lái thử', placeholder: 'vd: 8h–17h thứ 7 & CN tại 231 Lê Duẩn...' },
    { key: 'testPerks', label: 'Lưu ý / Quà tặng khi tham gia', placeholder: 'vd: Mang theo GPLX, đăng ký trước giữ suất...' },
  ],
  reels_live: [
    { key: 'videoHook', label: 'Hook 3 giây đầu / Cảnh quay mở đầu', placeholder: 'vd: Zoom cận mặt nạ xe khi vừa mở cửa showroom...' },
    { key: 'liveTime', label: 'Thời lượng / Lịch lên sóng', placeholder: 'vd: Reels 30s hoặc Live 20h tối nay...' },
  ],
  kien_thuc: [
    { key: 'painPoint', label: 'Vấn đề khách hay gặp', placeholder: 'vd: Xe khó nổ sáng mùa lạnh, hao xăng, lốp mòn...' },
    { key: 'keyTips', label: 'Mẹo chính muốn chia sẻ', placeholder: 'vd: 3 bước kiểm tra lốp & ắc quy tại nhà...' },
  ],
};

const FB_FEEDBACK_CHIPS = [
  'Giữ đúng màu sơn xe gốc hơn',
  'Bỏ bớt chữ thừa bị rối',
  'Ánh sáng tự nhiên, sang hơn',
  'Chữ hotline / logo sắc nét hơn',
  'Mở rộng góc chụp toàn thân xe',
];

const FB_AI_STYLE_CHIPS = [
  'Tông sáng sạch hiện đại',
  'Phối màu theo màu xe gốc',
  'Ánh sáng ban ngày trong trẻo',
  'Bố cục tạp chí sắc nét',
  'Showroom thực tế tự nhiên',
];

function fbToast(msg, type = 'info') {
  if (typeof window.showToast === 'function' && msg) window.showToast(msg, type, 5000);
}

async function fbApi(path, method, body) {
  const opts = { method: method || 'GET' };
  if (body !== undefined) {
    opts.headers = { 'Content-Type': 'application/json' };
    opts.body = JSON.stringify(body);
  }
  const r = await fetch('/api/fb/' + path, opts);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(j.error || ('HTTP ' + r.status));
  return j;
}

function fbSyncProductIds() {
  if (!Array.isArray(fbStudioState.productIds)) fbStudioState.productIds = [];
  if (fbStudioState.productId && !fbStudioState.productIds.includes(fbStudioState.productId)) {
    fbStudioState.productIds.unshift(fbStudioState.productId);
  }
  fbStudioState.productId = fbStudioState.productIds[0] || '';
}

function fbSelectedProducts() {
  fbSyncProductIds();
  const map = new Map((fbStudioState.data?.catalog || []).map(p => [p.id, p]));
  return fbStudioState.productIds.map(id => map.get(id)).filter(Boolean);
}

function fbCurrentShowroom() {
  const list = fbStudioState.data?.showrooms || [];
  return list.find(s => s.id === fbStudioState.showroomId) || list[0] || null;
}

function fbCurrentProduct() {
  return fbSelectedProducts()[0] || null;
}

function fbCanvasWrapText(ctx, text, x, y, maxWidth, lineHeight, maxLines) {
  const words = String(text || '').trim().split(/\s+/).filter(Boolean);
  if (!words.length) return 0;
  const lines = [];
  let line = '';
  for (const w of words) {
    const test = line ? line + ' ' + w : w;
    if (ctx.measureText(test).width > maxWidth && line) {
      lines.push(line);
      line = w;
      if (maxLines && lines.length >= maxLines) break;
    } else line = test;
  }
  if (line && (!maxLines || lines.length < maxLines)) lines.push(line);
  lines.forEach((ln, i) => ctx.fillText(ln, x, y + i * lineHeight));
  return lines.length;
}

function fbLoadImage(src) {
  return new Promise(resolve => {
    if (!src) return resolve(null);
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = src;
  });
}

function fbDrawPhotoInRect(ctx, img, x, y, w, h, mode, fallbackTitle, pal) {
  if (img && img.naturalWidth > 0 && img.naturalHeight > 0) {
    const scale = mode === 'cover'
      ? Math.max(w / img.naturalWidth, h / img.naturalHeight)
      : Math.min((w - 24) / img.naturalWidth, (h - 24) / img.naturalHeight);
    const dw = img.naturalWidth * scale;
    const dh = img.naturalHeight * scale;
    ctx.drawImage(img, x + (w - dw) / 2, y + (h - dh) / 2, dw, dh);
    return;
  }
  const ig = ctx.createLinearGradient(x, y, x + w, y + h);
  ig.addColorStop(0, pal.light ? '#e2e8f0' : '#f1f5f9');
  ig.addColorStop(1, pal.light ? '#cbd5e1' : '#e2e8f0');
  ctx.fillStyle = ig;
  ctx.fillRect(x, y, w, h);
  ctx.fillStyle = '#334155';
  ctx.textAlign = 'center';
  ctx.font = `700 ${Math.round(Math.min(w, h) * 0.08)}px system-ui, -apple-system, sans-serif`;
  const base = Math.min(w, h);
  ctx.fillText(fallbackTitle || 'TOPCOM', x + w / 2, y + h / 2 - Math.round(base * 0.055));
  ctx.fillStyle = '#64748b';
  ctx.font = `500 ${Math.round(base * 0.045)}px system-ui, -apple-system, sans-serif`;
  ctx.fillText('Chọn xe WP hoặc tải ảnh thật', x + w / 2, y + h / 2 + Math.round(base * 0.065));
  ctx.textAlign = 'left';
}

function fbDrawFooter(ctx, W, H, footerH, sr, pal, pad) {
  ctx.fillStyle = pal.footerBg;
  ctx.fillRect(0, H - footerH, W, footerH);
  ctx.fillStyle = pal.accent;
  ctx.fillRect(0, H - footerH, W, 6);
  ctx.fillStyle = pal.footerInk;
  ctx.textBaseline = 'top';
  ctx.font = `700 ${Math.round(W * 0.026)}px system-ui, -apple-system, sans-serif`;
  ctx.fillText(sr?.name || 'TOPCOM', pad, H - footerH + Math.round(footerH * 0.2));
  ctx.fillStyle = 'rgba(255,255,255,0.78)';
  ctx.font = `500 ${Math.round(W * 0.019)}px system-ui, -apple-system, sans-serif`;
  fbCanvasWrapText(ctx, sr?.address || 'Đại lý ủy quyền Piaggio & Vespa', pad, H - footerH + Math.round(footerH * 0.56), W * 0.58, W * 0.023, 2);
  if (sr?.hotline) {
    ctx.textAlign = 'right';
    ctx.fillStyle = pal.accent === '#0f172a' || pal.accent === '#14532d' ? '#facc15' : pal.accent;
    ctx.font = `800 ${Math.round(W * 0.035)}px system-ui, -apple-system, sans-serif`;
    ctx.fillText(sr.hotline, W - pad, H - footerH + Math.round(footerH * 0.24));
    ctx.fillStyle = 'rgba(255,255,255,0.72)';
    ctx.font = `500 ${Math.round(W * 0.017)}px system-ui, -apple-system, sans-serif`;
    ctx.fillText(sr.zalo ? 'Zalo: ' + sr.zalo : 'Hotline tư vấn', W - pad, H - footerH + Math.round(footerH * 0.63));
    ctx.textAlign = 'left';
  }
}

async function fbRenderPosterCanvas(canvasEl) {
  if (!canvasEl) return;
  const cfg = fbStudioState.canvas;
  const [W, H] = FB_RATIO_DIMS[cfg.ratio] || FB_RATIO_DIMS['4:5'];
  canvasEl.width = W;
  canvasEl.height = H;
  const ctx = canvasEl.getContext('2d');
  if (!ctx) return;

  const sr = fbCurrentShowroom();
  const prod = fbCurrentProduct();
  const pal = FB_STYLES[cfg.style] || FB_STYLES.classic;
  const tpl = cfg.template || 'product';
  const benefits = String(cfg.benefits || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean).slice(0, 4);
  const photoSrc = cfg.photoSource === 'upload'
    ? cfg.uploadedDataUrl
    : (cfg.photoSource === 'product' && prod?.image_url ? '/api/fb/image-proxy?url=' + encodeURIComponent(prod.image_url) : '');
  const img = await fbLoadImage(photoSrc);
  const pad = Math.round(W * 0.06);
  const footerH = Math.round(H * 0.13);

  // Base background
  const grad = ctx.createLinearGradient(0, 0, W, H);
  grad.addColorStop(0, pal.bg1);
  grad.addColorStop(1, pal.bg2);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, W, H);
  ctx.textBaseline = 'top';

  const drawTricolor = (x, y, w, h) => {
    ctx.fillStyle = '#008c45'; ctx.fillRect(x, y, w / 3, h);
    ctx.fillStyle = '#f4f5f0'; ctx.fillRect(x + w / 3, y, w / 3, h);
    ctx.fillStyle = '#cd212a'; ctx.fillRect(x + (w * 2) / 3, y, w / 3 + 1, h);
  };

  if (tpl === 'promo') {
    // Layout 2: Diagonal Ribbon Promo Banner + left offer/benefits + right hero vehicle
    ctx.save();
    ctx.fillStyle = pal.accent;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(W * 0.72, 0);
    ctx.lineTo(W * 0.42, H - footerH);
    ctx.lineTo(0, H - footerH);
    ctx.closePath();
    ctx.globalAlpha = 0.16;
    ctx.fill();
    ctx.restore();
    drawTricolor(0, 0, W, 10);

    // Top-left promo ribbon
    ctx.fillStyle = pal.accent;
    ctx.beginPath();
    ctx.roundRect(pad, 48, Math.round(W * 0.34), Math.round(W * 0.052), 8);
    ctx.fill();
    ctx.fillStyle = pal.accentInk;
    ctx.font = `800 ${Math.round(W * 0.023)}px system-ui, sans-serif`;
    ctx.fillText(cfg.handwritingLine || 'CHƯƠNG TRÌNH ĐẶC BIỆT', pad + 18, 48 + Math.round(W * 0.014));

    ctx.textAlign = 'right';
    ctx.fillStyle = pal.ink;
    ctx.font = `800 ${Math.round(W * 0.036)}px system-ui, sans-serif`;
    ctx.fillText('TOPCOM', W - pad, 54);
    ctx.textAlign = 'left';

    // Huge stacked headline
    ctx.fillStyle = pal.ink;
    const hs = Math.round(W * 0.068);
    ctx.font = `900 ${hs}px system-ui, sans-serif`;
    const hl = fbCanvasWrapText(ctx, (cfg.headline || 'ƯU ĐÃI MÙA LỄ HỘI').toUpperCase(), pad, 128, W - pad * 2, hs * 1.06, 2);
    const subY = 136 + hl * hs * 1.06;
    if (cfg.subline) {
      ctx.fillStyle = pal.muted;
      ctx.font = `600 ${Math.round(W * 0.027)}px system-ui, sans-serif`;
      ctx.fillText(cfg.subline, pad, subY);
    }

    const bodyTop = subY + Math.round(W * 0.065);
    const bodyH = H - footerH - bodyTop - 28;
    // Left benefit badges column
    const colW = Math.round((W - pad * 2) * 0.42);
    let by = bodyTop + 12;
    ctx.font = `700 ${Math.round(W * 0.023)}px system-ui, sans-serif`;
    for (const b of benefits) {
      ctx.fillStyle = pal.accent;
      ctx.beginPath(); ctx.roundRect(pad, by, colW, Math.round(W * 0.088), 14); ctx.fill();
      ctx.fillStyle = pal.accentInk;
      fbCanvasWrapText(ctx, '★ ' + b, pad + 18, by + 16, colW - 32, W * 0.028, 2);
      by += Math.round(W * 0.105);
    }
    // Right framed product card
    const rx = pad + colW + 22;
    const rw = W - pad - rx;
    ctx.save();
    ctx.fillStyle = pal.card;
    ctx.beginPath(); ctx.roundRect(rx, bodyTop, rw, bodyH, 26); ctx.fill();
    ctx.clip();
    fbDrawPhotoInRect(ctx, img, rx, bodyTop, rw, bodyH, 'contain', prod?.name, pal);
    ctx.restore();

  } else if (tpl === 'service') {
    // Layout 3: Technical Service Grid — numbered cards left, framed photo right
    drawTricolor(0, 0, W, 8);
    ctx.fillStyle = pal.accent;
    ctx.fillRect(pad, 52, 10, Math.round(W * 0.125));
    ctx.fillStyle = pal.muted;
    ctx.font = `700 ${Math.round(W * 0.022)}px system-ui, sans-serif`;
    ctx.fillText('TOPCOM SERVICE · XƯỞNG CHÍNH HÃNG', pad + 26, 52);
    ctx.fillStyle = pal.ink;
    const hs = Math.round(W * 0.052);
    ctx.font = `800 ${hs}px system-ui, sans-serif`;
    fbCanvasWrapText(ctx, cfg.headline || 'DỊCH VỤ & BẢO DƯỠNG XE', pad + 26, 86, W - pad * 2 - 26, hs * 1.12, 2);
    if (cfg.subline) {
      ctx.fillStyle = pal.muted;
      ctx.font = `500 ${Math.round(W * 0.025)}px system-ui, sans-serif`;
      ctx.fillText(cfg.subline, pad + 26, 86 + hs * 2.1);
    }

    const top = Math.round(H * 0.25);
    const areaH = H - footerH - top - 34;
    const listW = Math.round((W - pad * 2) * 0.48);
    const rowItems = benefits.length ? benefits : ['Kiểm tra tổng quát tiêu chuẩn hãng', 'Phụ tùng Piaggio & Vespa chính hãng', 'Kỹ thuật viên đào tạo chuyên sâu', 'Đặt lịch nhanh, không chờ lâu'];
    const gap = 14;
    const cardH = Math.min(Math.round(W * 0.13), Math.floor((areaH - gap * (rowItems.length - 1)) / rowItems.length));
    rowItems.forEach((b, i) => {
      const cy = top + i * (cardH + gap);
      ctx.fillStyle = pal.pill;
      ctx.beginPath(); ctx.roundRect(pad, cy, listW, cardH, 14); ctx.fill();
      ctx.fillStyle = pal.accent;
      ctx.beginPath(); ctx.roundRect(pad + 14, cy + Math.round((cardH - 48) / 2), 48, 48, 12); ctx.fill();
      ctx.fillStyle = pal.accentInk;
      ctx.textAlign = 'center';
      ctx.font = `800 ${Math.round(W * 0.022)}px system-ui, sans-serif`;
      ctx.fillText('0' + (i + 1), pad + 38, cy + Math.round(cardH / 2) - 11);
      ctx.textAlign = 'left';
      ctx.fillStyle = pal.ink;
      ctx.font = `600 ${Math.round(W * 0.022)}px system-ui, sans-serif`;
      fbCanvasWrapText(ctx, b, pad + 76, cy + Math.round(cardH / 2) - 16, listW - 92, W * 0.026, 2);
    });

    const rx = pad + listW + 22;
    const rw = W - pad - rx;
    ctx.save();
    ctx.fillStyle = pal.card;
    ctx.beginPath(); ctx.roundRect(rx, top, rw, areaH, 20); ctx.fill();
    ctx.clip();
    fbDrawPhotoInRect(ctx, img, rx, top, rw, areaH, 'contain', prod?.name || 'DỊCH VỤ', pal);
    ctx.restore();

  } else if (tpl === 'handover') {
    // Layout 4: Warm Polaroid Customer Handover Card
    drawTricolor(0, 0, W, 8);
    ctx.textAlign = 'center';
    ctx.fillStyle = pal.eyebrow;
    ctx.font = `italic 600 ${Math.round(W * 0.036)}px Georgia, serif`;
    ctx.fillText(cfg.handwritingLine || 'Chúc mừng chủ nhân mới', W / 2, 56);
    ctx.fillStyle = pal.ink;
    const hs = Math.round(W * 0.05);
    ctx.font = `800 ${hs}px system-ui, sans-serif`;
    const hl = fbCanvasWrapText(ctx, cfg.headline || 'LỄ BÀN GIAO XE TẠI TOPCOM', W / 2, 108, W - pad * 2, hs * 1.15, 2);
    ctx.textAlign = 'left';

    // Tilted polaroid frame
    const pW = Math.round(W * 0.78);
    const pH = Math.round(Math.min(H - footerH - (130 + hl * hs * 1.15) - 64, W * 0.86));
    const cx = W / 2;
    const cy = 135 + hl * hs * 1.15 + pH / 2 + 12;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(-0.03);
    ctx.shadowColor = 'rgba(15,23,42,0.28)';
    ctx.shadowBlur = 36;
    ctx.shadowOffsetY = 18;
    ctx.fillStyle = '#ffffff';
    ctx.beginPath(); ctx.roundRect(-pW / 2, -pH / 2, pW, pH, 12); ctx.fill();
    ctx.shadowColor = 'transparent';
    const inset = 24;
    const captionH = 92;
    ctx.save();
    ctx.beginPath(); ctx.rect(-pW / 2 + inset, -pH / 2 + inset, pW - inset * 2, pH - inset - captionH); ctx.clip();
    fbDrawPhotoInRect(ctx, img, -pW / 2 + inset, -pH / 2 + inset, pW - inset * 2, pH - inset - captionH, 'cover', prod?.name || 'TOPCOM', pal);
    ctx.restore();
    ctx.fillStyle = '#1e293b';
    ctx.textAlign = 'center';
    ctx.font = `italic 600 ${Math.round(W * 0.026)}px Georgia, serif`;
    ctx.fillText(cfg.subline || sr?.name || 'Cảm ơn quý khách đã tin chọn TOPCOM', 0, pH / 2 - captionH + 30);
    ctx.restore();
    ctx.textAlign = 'left';

  } else if (tpl === 'editorial') {
    // Layout 5: Magazine Half-and-Half Split (left copy, right framed showcase photo)
    const leftW = Math.round(W * 0.48);
    const rightX = leftW;
    const photoH = H - footerH;
    ctx.save();
    ctx.fillStyle = pal.card;
    ctx.fillRect(rightX, 0, W - rightX, photoH);
    ctx.beginPath(); ctx.rect(rightX, 0, W - rightX, photoH); ctx.clip();
    fbDrawPhotoInRect(ctx, img, rightX, 0, W - rightX, photoH, 'contain', prod?.name || 'VESPA', pal);
    ctx.restore();
    drawTricolor(0, 0, leftW, 10);

    ctx.fillStyle = pal.eyebrow;
    ctx.font = `800 ${Math.round(W * 0.022)}px system-ui, sans-serif`;
    ctx.fillText('TOPCOM EDITION', pad, 62);
    ctx.fillStyle = pal.ink;
    const hs = Math.round(W * 0.056);
    ctx.font = `700 ${hs}px Georgia, serif`;
    const hl = fbCanvasWrapText(ctx, cfg.headline || 'Phong cách Ý vượt thời gian', pad, 128, leftW - pad * 1.4, hs * 1.15, 4);
    const lineY = 148 + hl * hs * 1.15;
    ctx.fillStyle = pal.accent;
    ctx.fillRect(pad, lineY, 72, 6);
    if (cfg.subline) {
      ctx.fillStyle = pal.muted;
      ctx.font = `500 ${Math.round(W * 0.025)}px system-ui, sans-serif`;
      fbCanvasWrapText(ctx, cfg.subline, pad, lineY + 26, leftW - pad * 1.4, W * 0.033, 3);
    }
    let by = H - footerH - benefits.length * Math.round(W * 0.042) - 34;
    ctx.font = `600 ${Math.round(W * 0.02)}px system-ui, sans-serif`;
    for (const b of benefits) {
      ctx.fillStyle = pal.accent; ctx.fillText('—', pad, by);
      ctx.fillStyle = pal.ink; fbCanvasWrapText(ctx, b, pad + 26, by, leftW - pad * 1.4 - 26, W * 0.025, 1);
      by += Math.round(W * 0.042);
    }

  } else {
    // Layout 1: Showcase Hero (centered pedestal card)
    drawTricolor(0, 0, W, 10);
    ctx.fillStyle = pal.ink;
    ctx.font = `800 ${Math.round(W * 0.04)}px system-ui, sans-serif`;
    ctx.fillText('TOPCOM', pad, 48);
    ctx.fillStyle = pal.accent;
    ctx.beginPath(); ctx.arc(pad + ctx.measureText('TOPCOM').width + 13, 48 + Math.round(W * 0.02), 7, 0, Math.PI * 2); ctx.fill();
    if (cfg.handwritingLine) {
      ctx.textAlign = 'right';
      ctx.fillStyle = pal.eyebrow;
      ctx.font = `italic 600 ${Math.round(W * 0.026)}px Georgia, serif`;
      ctx.fillText(cfg.handwritingLine, W - pad, 54);
      ctx.textAlign = 'left';
    }
    let curY = 122;
    ctx.textAlign = 'center';
    ctx.fillStyle = pal.ink;
    const hs = Math.round(W * (cfg.ratio === '4:3' ? 0.046 : 0.056));
    ctx.font = `800 ${hs}px system-ui, sans-serif`;
    const hl = fbCanvasWrapText(ctx, cfg.headline || 'PIAGGIO VESPA TOPCOM', W / 2, curY, W - pad * 2, hs * 1.12, 2);
    curY += hl * hs * 1.12 + 12;
    if (cfg.subline) {
      ctx.fillStyle = pal.muted;
      ctx.font = `500 ${Math.round(W * 0.026)}px system-ui, sans-serif`;
      ctx.fillText(cfg.subline, W / 2, curY);
      curY += Math.round(W * 0.044);
    }
    ctx.textAlign = 'left';

    const shownBenefits = benefits.slice(0, 3);
    const rowH = Math.round(W * 0.046);
    const benefitReserve = shownBenefits.length ? shownBenefits.length * (rowH + 8) + 18 : 24;
    const availBottom = H - footerH - benefitReserve;
    const photoTop = curY + 12;
    const photoH = Math.max(200, availBottom - photoTop);
    const photoW = W - pad * 2;
    ctx.save();
    ctx.fillStyle = pal.card;
    ctx.shadowColor = 'rgba(15,23,42,0.18)';
    ctx.shadowBlur = 28;
    ctx.shadowOffsetY = 12;
    ctx.beginPath(); ctx.roundRect(pad, photoTop, photoW, photoH, 28); ctx.fill();
    ctx.shadowColor = 'transparent';
    ctx.clip();
    fbDrawPhotoInRect(ctx, img, pad, photoTop, photoW, photoH, 'contain', prod?.name, pal);
    ctx.restore();

    if (shownBenefits.length) {
      let cy = photoTop + photoH + 16;
      ctx.font = `600 ${Math.round(W * 0.022)}px system-ui, sans-serif`;
      for (const b of shownBenefits) {
        ctx.fillStyle = pal.pill;
        ctx.beginPath(); ctx.roundRect(pad, cy, W - pad * 2, rowH, 10); ctx.fill();
        ctx.fillStyle = pal.eyebrow;
        ctx.fillText('✓', pad + 18, cy + Math.round(rowH * 0.24));
        ctx.fillStyle = pal.ink;
        fbCanvasWrapText(ctx, b, pad + 46, cy + Math.round(rowH * 0.24), W - pad * 2 - 64, rowH, 1);
        cy += rowH + 8;
      }
    }
  }

  fbDrawFooter(ctx, W, H, footerH, sr, pal, pad);
}

function fbInputFingerprint() {
  return JSON.stringify([
    fbStudioState.showroomId,
    fbStudioState.category,
    fbStudioState.productIds,
    fbStudioState.customProduct,
    fbStudioState.topic,
    fbStudioState.confirmedOffer,
    fbStudioState.catFields,
  ]);
}

function fbFormatModelLabel(raw) {
  const s = String(raw || '').trim();
  if (!s) return 'AI';
  if (s.startsWith('agy:')) return 'Antigravity';
  if (s.startsWith('codex:')) return 'Codex';
  return s;
}

function fbTaskAiLabel(taskKey) {
  return fbStudioState.aiModelHints?.[taskKey] || 'AI';
}

function fbSyncAiModelHints(aiData) {
  if (!aiData?.settings) return;
  const st = aiData.settings;
  const def = st.providers?.codex?.enabled ? 'Codex' : (st.providers?.antigravity?.enabled ? 'Antigravity' : 'AI');
  const labelFor = key => {
    const val = st.tasks?.[key] || '';
    return val ? fbFormatModelLabel(val) : def;
  };
  fbStudioState.aiModelHints = {
    fb_write: labelFor('fb_write'),
    fb_brief: labelFor('fb_brief'),
  };
}

async function fbLoadState(v) {
  if (fbStudioState.loading) return;
  fbStudioState.loading = true;
  try {
    const [state, aiData] = await Promise.all([
      fbApi('state'),
      api('ai-settings').catch(() => null),
    ]);
    fbStudioState.data = state;
    if (aiData) {
      if (typeof deskState === 'object') deskState.aiSettingsData = aiData;
      fbSyncAiModelHints(aiData);
    }
    fbStudioState.loaded = true;
    fbSyncProductIds();
    if (!fbStudioState.showroomId && state.showrooms?.length) fbStudioState.showroomId = state.showrooms[0].id;
    if (!fbStudioState.sampleForm.showroomId && state.showrooms?.length) fbStudioState.sampleForm.showroomId = state.showrooms[0].id;
  } catch (e) {
    fbToast('Không tải được dữ liệu Facebook Studio: ' + e.message, 'error');
  } finally {
    fbStudioState.loading = false;
    if (v && v.isConnected && page === 'Viết bài Facebook') fbRenderStudio(v);
  }
}

function fbSourceBadge(status) {
  if (status === 'active') return '<span class="desk-badge ready">Hoạt động</span>';
  if (status === 'partial') return '<span class="desk-badge blocked">Công khai giới hạn</span>';
  if (status === 'error') return '<span class="desk-badge failed">Lỗi</span>';
  return '<span class="desk-badge stopped">Chờ quét</span>';
}

function fbRenderProductDropdownHtml() {
  const products = (fbStudioState.data?.catalog || []).filter(x => x.kind === 'product');
  const q = fbStudioState.productQuery.trim().toLowerCase();
  const selected = new Set(fbStudioState.productIds || []);
  const matches = products.filter(p => !q || `${p.name} ${p.brand} ${p.category}`.toLowerCase().includes(q));
  const head = '<div class="fb-prod-dd-head"><span>' + matches.length + '/' + products.length + ' sản phẩm · Bấm để thêm/bỏ tag</span><button type="button" class="desk-link" id="fb-dd-close" style="font-size:11px">Đóng</button></div>';
  if (!matches.length) return head + '<div style="padding:10px 12px" class="desk-meta">Không tìm thấy xe khớp "' + esc(fbStudioState.productQuery) + '".</div>';
  return head + matches.map(p => {
    const picked = selected.has(p.id);
    return '<button type="button" class="fb-prod-dd-item' + (picked ? ' picked' : '') + '" data-fb-dd-pick="' + esc(p.id) + '">' +
      (p.image_url ? '<img loading="lazy" referrerpolicy="no-referrer" src="' + esc(p.image_url) + '" alt="" onerror="this.style.display=\'none\'">' : '<div class="fb-product-ph">Xe</div>') +
      '<div class="fb-product-meta" style="flex:1"><strong>' + esc(p.name) + '</strong><span>' + esc([p.brand, p.price_text].filter(Boolean).join(' · ') || 'Chưa có giá niêm yết') + '</span></div>' +
      '<span class="desk-meta" style="font-weight:700">' + (picked ? '✓ Đã chọn' : '+ Thêm') + '</span>' +
    '</button>';
  }).join('');
}

function fbRenderManagerPanel() {
  const d = fbStudioState.data || { sources: [], showrooms: [], samples: [], styleGuide: null };
  const tab = fbStudioState.managerTab;
  const sg = d.styleGuide;

  let body = '';
  if (tab === 'sources') {
    const rowsHtml = (d.sources || []).length
      ? d.sources.map(s => {
          const st = s.stats || {};
          const statsLine = s.kind === 'facebook_page'
            ? (st.publicTitle ? `Đã đọc intro: ${st.publicTitle}` : 'Chưa quét công khai')
            : `${st.products ?? 0} sản phẩm · ${st.pages ?? 0} trang · ${st.posts ?? 0} bài viết`;
          return '<div class="fb-src-row">' +
            '<div class="fb-src-info">' +
              '<strong>' + esc(s.label) + ' ' + fbSourceBadge(s.status) + '</strong>' +
              '<span class="desk-meta">' + esc(s.kind === 'facebook_page' ? 'Facebook Page' : s.kind === 'wordpress' ? 'WordPress' : 'Website') + ' · <a class="desk-link" target="_blank" rel="noopener" href="' + esc(s.url) + '">' + esc(s.url) + '</a></span>' +
              '<span class="desk-meta">' + esc(statsLine) + (s.last_scanned_at ? ' · Quét lúc ' + esc(stamp(s.last_scanned_at)) : '') + '</span>' +
              (st.note ? '<span class="desk-meta" style="color:var(--desk-warn-ink)">' + esc(st.note) + '</span>' : '') +
              (s.last_error ? '<span class="desk-err">' + esc(s.last_error) + '</span>' : '') +
            '</div>' +
            '<div class="desk-toolbar">' +
              '<button type="button" class="desk-btn sm" data-fb-scan-one="' + esc(s.id) + '"' + (fbStudioState.scanning ? ' disabled' : '') + '>Quét lại</button>' +
              '<button type="button" class="desk-btn sm danger" data-fb-del-src="' + esc(s.id) + '">Xóa</button>' +
            '</div>' +
          '</div>';
        }).join('')
      : '<div class="desk-panel-body"><p class="muted">Chưa có nguồn nào.</p></div>';
    body = '<div class="desk-panel-body" style="display:grid;gap:10px">' +
      '<div class="desk-note">Khi thêm nguồn mới hoặc kết nối WordPress trong <strong>Kênh &amp; Social</strong>, hệ thống tự quét ngay (chỉ lưu thông tin &amp; link ảnh).</div>' +
      '<form id="fb-add-src-form" class="desk-toolbar" style="flex-wrap:wrap">' +
        '<select class="desk-select fb-select" id="fb-src-kind" style="width:auto">' +
          '<option value="wordpress"' + (fbStudioState.srcForm.kind === 'wordpress' ? ' selected' : '') + '>WordPress</option>' +
          '<option value="website"' + (fbStudioState.srcForm.kind === 'website' ? ' selected' : '') + '>Website</option>' +
          '<option value="facebook_page"' + (fbStudioState.srcForm.kind === 'facebook_page' ? ' selected' : '') + '>Facebook Page</option>' +
        '</select>' +
        '<input class="desk-input" id="fb-src-label" placeholder="Nhãn (vd: Web TOPCOM)" value="' + esc(fbStudioState.srcForm.label) + '" style="flex:1;min-width:150px">' +
        '<input class="desk-input" id="fb-src-url" required placeholder="https://..." value="' + esc(fbStudioState.srcForm.url) + '" style="flex:2;min-width:220px">' +
        '<button type="submit" class="desk-btn sm primary"' + (fbStudioState.scanning ? ' disabled' : '') + '>Thêm &amp; quét ngay</button>' +
      '</form>' +
      '</div><div style="border-top:1px solid var(--desk-border)">' + rowsHtml + '</div>';
  } else if (tab === 'samples') {
    const sf = fbStudioState.sampleForm;
    const typeRulesHtml = sg?.contentTypeRules?.length
      ? '<div class="fb-guide-box" style="grid-column:1/-1"><strong>Bố cục &amp; quy tắc theo loại nội dung</strong><div style="display:grid;gap:6px;margin-top:4px">' +
          sg.contentTypeRules.map(ct =>
            '<div><strong>' + esc(ct.type || 'Chung') + '</strong>' +
            (ct.layout ? ' — <span>' + esc(ct.layout) + '</span>' : '') +
            (ct.rules?.length ? '<div class="desk-meta">' + ct.rules.map(esc).join(' · ') + '</div>' : '') +
            '</div>'
          ).join('') +
        '</div></div>'
      : '';
    const skillPreviewHtml = sg?.skillMarkdown
      ? '<details class="desk-raw-details"><summary>Xem Skill đã đúc kết (<code>' + esc(sg.skillPath || 'data/skills/topcom-fb-voice/SKILL.md') + '</code>)</summary>' +
          '<div style="display:grid;gap:8px;margin-top:8px">' +
            '<div class="desk-toolbar" style="justify-content:space-between;flex-wrap:wrap"><span class="desk-meta">Tự động lưu thành Skill dùng lại (hiển thị cả trong <strong>Kho tri thức → Kỹ năng</strong>).</span><div class="desk-toolbar"><button type="button" class="desk-btn sm" id="fb-copy-skill">Copy SKILL.md</button><button type="button" class="desk-btn sm" id="fb-dl-skill">Tải SKILL.md</button></div></div>' +
            '<pre class="fb-prompt-pre" style="max-height:260px;overflow:auto">' + esc(sg.skillMarkdown) + '</pre>' +
          '</div>' +
        '</details>'
      : '';
    const sgHtml = sg
      ? '<div class="fb-guide-grid">' +
          '<div class="fb-guide-box"><strong>Tổng quan giọng văn (' + esc(sg.samplesCount) + ' mẫu)</strong><span>' + esc(sg.summary || sg.tone || '—') + '</span></div>' +
          '<div class="fb-guide-box"><strong>Cấu trúc chung &amp; Emoji</strong><span>' + esc((sg.structure || []).join(' → ') || '—') + (sg.emojiStyle ? ' · ' + esc(sg.emojiStyle) : '') + '</span></div>' +
          '<div class="fb-guide-box"><strong>Hook &amp; CTA mẫu</strong><span>' + esc((sg.hookPatterns || []).join(' | ') || '—') + (sg.ctaPatterns?.length ? ' · CTA: ' + esc(sg.ctaPatterns.join(' | ')) : '') + '</span></div>' +
          '<div class="fb-guide-box"><strong>Nên làm / Cần tránh</strong><span>' + esc((sg.doRules || []).join('; ') || '—') + (sg.dontRules?.length ? ' — Tránh: ' + esc(sg.dontRules.join('; ')) : '') + '</span></div>' +
          typeRulesHtml +
        '</div>' + skillPreviewHtml
      : '<div class="desk-note">Chưa có Style Guide / Skill. Thêm nguồn bài mẫu (tải file, dán text hoặc điền link công khai) rồi bấm <strong>Rút trích Style Guide &amp; tạo Skill</strong>.</div>';
    const samplesHtml = (d.samples || []).length
      ? d.samples.slice(0, 12).map(sm =>
          '<div class="fb-src-row"><div class="fb-src-info"><strong>' + esc(sm.title || '(Bài mẫu)') + ' <span class="desk-badge stopped">' + esc(sm.origin === 'public_scan' ? 'Quét công khai' : sm.origin === 'meta_api' ? 'Meta API' : 'File / Dán tay') + '</span></strong><span class="desk-meta">' + esc(String(sm.body || '').slice(0, 180)) + '</span></div><button type="button" class="desk-btn sm danger" data-fb-del-sample="' + esc(sm.id) + '">Xóa</button></div>'
        ).join('')
      : '<div class="desk-meta">Chưa có bài mẫu nào được lưu.</div>';
    const fileSummary = (sf.files || []).length
      ? '<div class="desk-toolbar" style="flex-wrap:wrap"><span class="desk-meta">Đã chọn <strong>' + sf.files.length + '</strong> file: ' + esc(sf.files.map(f => f.name).join(', ')) + '</span><button type="button" class="desk-link" id="fb-clear-files" style="font-size:11px">Bỏ chọn</button></div>'
      : '';
    body = '<div class="desk-panel-body" style="display:grid;gap:10px">' +
      '<div class="desk-note">Học <strong>chỉ giọng văn, bố cục theo loại nội dung và quy tắc viết</strong> — không cố định tên xe, giá hay ưu đãi. Có thể dán <strong>từng bài đầy đủ</strong> (giữ nguyên dòng <code>----</code> trong bài), tải <strong>nhiều file</strong> (<code>.txt</code>, <code>.md</code>, <code>.csv</code>, <code>.json</code>), hoặc điền link bài công khai.</div>' +
      '<div class="desk-toolbar" style="justify-content:space-between;flex-wrap:wrap"><strong>Style Guide &amp; Skill hiện tại</strong><button type="button" class="desk-btn sm primary" id="fb-extract-sg"' + (fbStudioState.extracting ? ' disabled' : '') + '>' + (fbStudioState.extracting ? 'Đang phân tích &amp; tạo Skill…' : 'Rút trích Style Guide &amp; tạo Skill') + '</button></div>' +
      sgHtml +
      '<form id="fb-sample-form" style="display:grid;gap:8px;padding-top:8px;border-top:1px solid var(--desk-border)">' +
        '<div class="desk-toolbar" style="flex-wrap:wrap">' +
          '<select class="desk-select fb-select" id="fb-smp-fmt" style="width:auto">' + [['post','Bài thường'],['reel','Reels'],['live','Livestream'],['handover','Bàn giao xe'],['promo','Khuyến mãi']].map(([k, l]) => '<option value="' + k + '"' + (sf.format === k ? ' selected' : '') + '>' + l + '</option>').join('') + '</select>' +
          '<select class="desk-select fb-select" id="fb-smp-sr" style="width:auto"><option value="">Chung mọi showroom</option>' + (d.showrooms || []).map(sr => '<option value="' + esc(sr.id) + '"' + (sf.showroomId === sr.id ? ' selected' : '') + '>' + esc(sr.name) + '</option>').join('') + '</select>' +
          '<input type="file" id="fb-smp-file" multiple accept=".txt,.md,.csv,.json" class="desk-input" aria-label="Tải nhiều file bài mẫu">' +
        '</div>' +
        fileSummary +
        '<textarea class="desk-textarea" id="fb-smp-urls" rows="2" placeholder="Link bài Facebook / URL công khai (mỗi link 1 dòng)...">' + esc(sf.urls || '') + '</textarea>' +
        '<textarea class="desk-textarea" id="fb-smp-text" rows="4" placeholder="Dán 1 bài mẫu đầy đủ (giữ nguyên dòng ---- và thông tin cuối bài)...">' + esc(sf.text || '') + '</textarea>' +
        '<div class="desk-toolbar"><button type="submit" class="desk-btn sm"' + (fbStudioState.extracting ? ' disabled' : '') + '>Lưu bài mẫu</button></div>' +
      '</form>' +
      '<div style="border-top:1px solid var(--desk-border)">' + samplesHtml + '</div>' +
    '</div>';
  } else if (tab === 'design') {
    const ds = d.designStyle;
    const dSamples = d.designSamples || [];
    const skillPreview = ds?.skillMarkdown
      ? '<details class="desk-raw-details"><summary>Xem Skill thiết kế đã đúc kết (<code>' + esc(ds.skillPath || 'data/skills/topcom-design-style/SKILL.md') + '</code>)</summary>' +
          '<div style="display:grid;gap:8px;margin-top:8px">' +
            '<div class="desk-toolbar" style="justify-content:space-between;flex-wrap:wrap"><span class="desk-meta">Tự áp dụng khi tạo Brief &amp; ảnh AI (hiển thị cả trong <strong>Kho tri thức → Kỹ năng</strong>).</span><div class="desk-toolbar"><button type="button" class="desk-btn sm" id="fb-copy-dskill">Copy SKILL.md</button><button type="button" class="desk-btn sm" id="fb-dl-dskill">Tải SKILL.md</button></div></div>' +
            '<pre class="fb-prompt-pre" style="max-height:260px;overflow:auto">' + esc(ds.skillMarkdown) + '</pre>' +
          '</div>' +
        '</details>'
      : '';
    const dsHtml = ds
      ? '<div class="fb-guide-grid">' +
          '<div class="fb-guide-box"><strong>Tổng quan thẩm mỹ (' + esc(ds.samplesCount) + ' ảnh)</strong><span>' + esc(ds.summary || '—') + '</span></div>' +
          '<div class="fb-guide-box"><strong>Bảng màu chủ đạo</strong><span>' + esc((ds.colorPalette || []).join(', ') || '—') + '</span></div>' +
          '<div class="fb-guide-box"><strong>Ánh sáng &amp; nền</strong><span>' + esc([ds.lightingMood, ds.backgroundStyle].filter(Boolean).join(' · ') || '—') + '</span></div>' +
          '<div class="fb-guide-box"><strong>Typography &amp; bố cục</strong><span>' + esc([ds.typographyStyle, (ds.composition || []).join('; ')].filter(Boolean).join(' · ') || '—') + '</span></div>' +
          '<div class="fb-guide-box" style="grid-column:1/-1"><strong>Nên giữ / Cần tránh</strong><span>' + esc((ds.doRules || []).join('; ') || '—') + (ds.dontRules?.length ? ' — Tránh: ' + esc(ds.dontRules.join('; ')) : '') + '</span></div>' +
        '</div>' + skillPreview
      : '<div class="desk-note">Chưa có Skill thiết kế. Tải lên 2–6 ảnh thiết kế cũ của TOPCOM bên dưới rồi bấm <strong>Rút trích Style Thiết kế &amp; tạo Skill</strong> để ảnh AI luôn đúng tông màu &amp; phong cách thương hiệu.</div>';
    const gridHtml = dSamples.length
      ? '<div class="fb-design-grid">' + dSamples.map(it =>
          '<div class="fb-design-card">' +
            '<img loading="lazy" src="' + esc(it.url) + '" alt="' + esc(it.label) + '">' +
            '<div class="fb-design-meta"><span title="' + esc(it.label) + '">' + esc(it.label) + '</span><button type="button" class="desk-btn sm danger" data-fb-del-ds="' + esc(it.id) + '" aria-label="Xóa ảnh">×</button></div>' +
          '</div>'
        ).join('') + '</div>'
      : '<div class="desk-meta">Chưa có ảnh thiết kế mẫu nào được tải lên.</div>';
    body = '<div class="desk-panel-body" style="display:grid;gap:10px">' +
      '<div class="desk-note">Học <strong>bảng màu, ánh sáng, bố cục, typography và đồ họa nền</strong> từ các ảnh thiết kế cũ (tối đa 20 ảnh PNG/JPG/WebP, mỗi ảnh ≤ 5 MB) — không sao chép nội dung chữ hay xe cố định.</div>' +
      '<div class="desk-toolbar" style="justify-content:space-between;flex-wrap:wrap"><strong>Style Thiết kế &amp; Skill hiện tại</strong><button type="button" class="desk-btn sm primary" id="fb-extract-ds"' + (fbStudioState.extractingDesign ? ' disabled' : '') + '>' + (fbStudioState.extractingDesign ? 'Đang phân tích ảnh…' : 'Rút trích Style Thiết kế &amp; tạo Skill') + '</button></div>' +
      dsHtml +
      '<div class="desk-toolbar" style="padding-top:8px;border-top:1px solid var(--desk-border);flex-wrap:wrap">' +
        '<label class="desk-btn sm" style="cursor:pointer">' + (fbStudioState.uploadingDesign ? 'Đang tải ảnh lên…' : '+ Tải lên ảnh thiết kế cũ') + '<input type="file" id="fb-ds-file" multiple accept="image/png,image/jpeg,image/webp" hidden></label>' +
        '<span class="desk-meta">Đã lưu ' + dSamples.length + '/20 ảnh mẫu</span>' +
      '</div>' +
      gridHtml +
    '</div>';
  } else {
    const sf = fbStudioState.showroomForm;
    body = '<div class="desk-panel-body" style="display:grid;gap:10px">' +
      '<div class="desk-note">Thông tin Showroom được khóa bảo vệ — quét website hay Facebook không bao giờ ghi đè.</div>' +
      (d.showrooms || []).map(sr =>
        '<div class="fb-src-row" style="border:1px solid var(--desk-border);border-radius:8px;padding:9px 11px"><div class="fb-src-info"><strong>' + esc(sr.name) + ' <span class="desk-badge ready">' + esc(sr.region) + '</span></strong><span class="desk-meta">' + esc(sr.address || 'Chưa có địa chỉ') + ' · Hotline: ' + esc(sr.hotline || '—') + (sr.zalo ? ' · Zalo: ' + esc(sr.zalo) : '') + '</span>' + (sr.hashtags ? '<span class="desk-meta">' + esc(sr.hashtags) + '</span>' : '') + '</div><div class="desk-toolbar"><button type="button" class="desk-btn sm" data-fb-edit-sr="' + esc(sr.id) + '">Sửa</button>' + ((d.showrooms || []).length > 1 ? '<button type="button" class="desk-btn sm danger" data-fb-del-sr="' + esc(sr.id) + '">Xóa</button>' : '') + '</div></div>'
      ).join('') +
      '<form id="fb-sr-form" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;padding-top:8px;border-top:1px solid var(--desk-border)">' +
        '<input class="desk-input" id="fb-sr-name" required placeholder="Tên showroom *" value="' + esc(sf.name) + '">' +
        '<select class="desk-select fb-select" id="fb-sr-region"><option value="Hà Nội"' + (sf.region === 'Hà Nội' ? ' selected' : '') + '>Hà Nội</option><option value="Sài Gòn"' + (sf.region === 'Sài Gòn' ? ' selected' : '') + '>Sài Gòn</option></select>' +
        '<input class="desk-input" id="fb-sr-addr" placeholder="Địa chỉ đầy đủ" value="' + esc(sf.address) + '" style="grid-column:1/-1">' +
        '<input class="desk-input" id="fb-sr-hotline" placeholder="Hotline" value="' + esc(sf.hotline) + '">' +
        '<input class="desk-input" id="fb-sr-zalo" placeholder="Zalo / CSKH (tùy chọn)" value="' + esc(sf.zalo) + '">' +
        '<input class="desk-input" id="fb-sr-url" placeholder="Link Facebook Page (tùy chọn)" value="' + esc(sf.page_url) + '">' +
        '<input class="desk-input" id="fb-sr-tags" placeholder="Hashtags mặc định" value="' + esc(sf.hashtags) + '">' +
        '<div class="desk-toolbar" style="grid-column:1/-1"><button type="submit" class="desk-btn sm primary">' + (sf.id ? 'Cập nhật showroom' : 'Thêm showroom') + '</button>' + (sf.id ? '<button type="button" class="desk-btn sm" id="fb-sr-cancel">Hủy sửa</button>' : '') + '</div>' +
      '</form>' +
    '</div>';
  }

  return '<section class="desk-panel"><div class="desk-panel-head"><div class="fb-chip-row">' +
    [['sources', 'Nguồn quét (' + (d.sources?.length || 0) + ')'], ['samples', 'Học giọng văn FB (' + (d.samples?.length || 0) + ')'], ['design', 'Học style thiết kế (' + (d.designSamples?.length || 0) + ')'], ['showrooms', 'Showroom (' + (d.showrooms?.length || 0) + ')']].map(([k, l]) =>
      '<button type="button" class="desk-chip ' + (tab === k ? 'active' : '') + '" data-fb-mtab="' + k + '">' + esc(l) + '</button>'
    ).join('') + '</div><button type="button" class="desk-btn sm" id="fb-scan-all"' + (fbStudioState.scanning ? ' disabled' : '') + '>' + (fbStudioState.scanning ? 'Đang quét…' : 'Quét tất cả nguồn') + '</button></div>' + body + '</section>';
}

function fbStepDone(key) {
  const res = fbStudioState.result;
  if (key === 'content') return Boolean(fbStudioState.productIds?.length || fbStudioState.customProduct?.trim() || fbStudioState.topic?.trim());
  if (key === 'write') return Boolean(res?.variants?.length);
  if (key === 'image') return Boolean(fbStudioState.aiImage || fbStudioState.canvas?.uploadedDataUrl);
  if (key === 'edit') return Boolean(res?.variants?.[fbStudioState.variantIdx]?.body?.trim());
  if (key === 'save') return Boolean(fbStudioState.savedArticle);
  return false;
}

function fbRenderCatFieldsHtml() {
  const fields = FB_CATEGORY_FIELDS[fbStudioState.category] || [];
  if (!fields.length) return '';
  const cf = fbStudioState.catFields || {};
  return '<div class="fb-cat-fields">' + fields.map((f, idx) =>
    '<div class="fb-field"' + (fields.length % 2 === 1 && idx === fields.length - 1 ? ' style="grid-column:1/-1"' : '') + '><label class="fb-field-label" for="fb-cf-' + esc(f.key) + '">' + esc(f.label) + '</label>' +
      '<input class="desk-input" id="fb-cf-' + esc(f.key) + '" data-fb-cf="' + esc(f.key) + '" placeholder="' + esc(f.placeholder) + '" value="' + esc(cf[f.key] || '') + '">' +
    '</div>'
  ).join('') + '</div>';
}

function fbBuildCategoryDetails() {
  const fields = FB_CATEGORY_FIELDS[fbStudioState.category] || [];
  const cf = fbStudioState.catFields || {};
  const out = {};
  for (const f of fields) {
    const val = String(cf[f.key] || '').trim();
    if (val) out[f.label] = val;
  }
  return Object.keys(out).length ? out : undefined;
}

async function fbEnsureRefImagesChecked(v) {
  const ids = (fbStudioState.productIds || []).filter(Boolean);
  const key = [...ids].sort().join('|');
  if (!ids.length) { fbStudioState.refCheckKey = ''; fbStudioState.refCheckMap = {}; return; }
  if (fbStudioState.refCheckKey === key || fbStudioState.refChecking) return;
  fbStudioState.refChecking = true;
  fbStudioState.refCheckKey = key;
  try {
    const r = await fbApi('check-images', 'POST', { productIds: ids });
    const map = {};
    for (const it of (r.items || [])) map[it.id] = it;
    fbStudioState.refCheckMap = map;
  } catch {
    const map = {};
    for (const id of ids) map[id] = { id, ok: false, error: 'Không kiểm tra được ảnh gốc' };
    fbStudioState.refCheckMap = map;
  } finally {
    fbStudioState.refChecking = false;
    if (fbStudioState.step === 'image' && fbStudioState.viewMode === 'compose') fbRenderStudio(v);
  }
}

function fbStepCardHeader(prevKey, nextKey, nextLabel, extraRight = '', nextId = '') {
  return '<div class="fb-step-foot">' +
    (prevKey ? '<button type="button" class="desk-btn sm" data-fb-step="' + prevKey + '">← Quay lại</button>' : '<span></span>') +
    '<div class="desk-toolbar" style="flex-wrap:wrap">' +
      extraRight +
      (nextKey ? '<button type="button" class="desk-btn sm primary"' + (nextId ? ' id="' + nextId + '"' : ' data-fb-step="' + nextKey + '"') + '>' + esc(nextLabel || 'Tiếp theo →') + '</button>' : '') +
    '</div>' +
  '</div>';
}

function fbStepFoot(prevKey, nextKey, nextLabel, extraRight = '', nextId = '') {
  return fbStepCardHeader(prevKey, nextKey, nextLabel, extraRight, nextId);
}

const FB_IMAGE_STYLES = [
  { key: 'poster', label: 'Poster', desc: '1 ảnh đơn nổi bật (4:5 hoặc 1:1)', swatch: '#005BA5', count: 1, layoutSpec: '1 ảnh đơn tỷ lệ 4:5 (1080×1350px) theo đúng Skill thiết kế TOPCOM: gắn logo TOPCOM (#005BA5/#E00820) chính giữa hoặc góc trên trái, nền có chiều sâu (gradient navy #031B55→cobalt #004ACB→xanh điện #008CFF hoặc kem pastel tùy dòng xe), tia sáng chéo & sàn bóng phản chiếu, tiêu đề sans-serif đậm phân cấp mạnh.' },
  { key: 'sale', label: 'Sale / Ưu đãi', desc: '1 ảnh đơn nhấn mạnh ưu đãi (4:5)', swatch: '#E00820', count: 1, layoutSpec: '1 ảnh đơn tỷ lệ 4:5 (1080×1350px) phong cách quảng cáo bán lẻ năng lượng cao TOPCOM: bắt buộc gắn logo TOPCOM nguyên bản ở cạnh trên, nền đỏ đậm #AD0005 / xanh navy #031B55 rực sáng kèm dải vàng kim #F5B741, khung ưu đãi bo góc, số liệu/CTA nổi bật & dải thông tin showroom phía dưới.' },
  { key: 'guide', label: 'Hướng dẫn / Mẹo', desc: '1 ảnh infographic chia mục (4:5)', swatch: '#087853', count: 1, layoutSpec: '1 ảnh đơn tỷ lệ 4:5 (1080×1350px) chuẩn nhận diện TOPCOM: bắt buộc gắn logo TOPCOM cạnh trên, nền sáng sạch #E5EEFA/#FFFFFF phối xanh #005BA5, xe sắc nét kèm 3 thẻ hướng dẫn bo góc, icon đồng nhất, chữ phân cấp rõ ràng dễ lưu.' },
  { key: 'collage', label: 'Ảnh ghép 3 ảnh', desc: '1 ảnh dọc trái + 2 ảnh vuông phải chuẩn Facebook', swatch: '#004ACB', count: 3, layoutSpec: 'BỘ 3 ẢNH GHÉP FACEBOOK chuẩn nhận diện TOPCOM (bắt buộc gắn logo TOPCOM đồng nhất ở cả bộ, đồng bộ bảng màu #031B55/#005BA5/#E00820, ánh sáng sân khấu & typography đậm):\n- Ảnh 1 (trái lớn): tỷ lệ 4:5 dọc (1080×1350px) — ảnh chính toàn cảnh.\n- Ảnh 2 (trên phải): tỷ lệ 1:1 vuông (1080×1080px) — cận cảnh chi tiết / điểm nhấn 1.\n- Ảnh 3 (dưới phải): tỷ lệ 1:1 vuông (1080×1080px) — góc khác / điểm nhấn 2.\nYêu cầu bắt buộc: viết ĐỦ 3 prompt riêng đúng kích thước từng ảnh.' },
  { key: 'lifestyle', label: 'Lifestyle / Phố', desc: '1 ảnh đời thường, ánh sáng ban ngày', swatch: '#d97706', count: 1, layoutSpec: '1 ảnh đơn tỷ lệ 4:5 (1080×1350px) phong cách thời trang thanh lịch TOPCOM: gắn logo TOPCOM tinh tế góc trên, nền kiến trúc hiện đại hoặc phố sáng (#FFF7EA/#A8E2D5), ánh sáng tự nhiên có chiều sâu, giữ đúng tỷ lệ & màu sơn xe gốc.' },
  { key: 'showroom', label: 'Showroom / Bàn giao', desc: '1 ảnh không gian showroom chân thực', swatch: '#0f172a', count: 1, layoutSpec: '1 ảnh đơn tỷ lệ 4:5 (1080×1350px) chuẩn nhận diện TOPCOM: gắn logo TOPCOM rõ nét phía trên, không gian showroom kính hiện đại sàn bóng phản chiếu, ánh sáng chuyên nghiệp, bố cục 3/4 làm nổi bật xe.' },
  { key: 'compare', label: 'So sánh 2 ảnh', desc: '2 ảnh vuông cạnh nhau chuẩn Facebook', swatch: '#0284c7', count: 2, layoutSpec: 'BỘ 2 ẢNH GHÉP NGANG FACEBOOK chuẩn nhận diện TOPCOM (bắt buộc gắn logo TOPCOM góc trên cả 2 ảnh, đồng bộ sân khấu & ánh sáng):\n- Ảnh 1 (trái): tỷ lệ 1:1 vuông (1080×1080px) — mẫu/góc A.\n- Ảnh 2 (phải): tỷ lệ 1:1 vuông (1080×1080px) — mẫu/góc B.\nYêu cầu bắt buộc: viết ĐỦ 2 prompt riêng tỷ lệ 1:1 đối xứng, cùng bảng màu & typography để ghép ngang liền mạch.' },
  { key: 'specs', label: 'Thông số nổi bật', desc: '1 ảnh thông số kỹ thuật cạnh xe', swatch: '#334155', count: 1, layoutSpec: '1 ảnh đơn tỷ lệ 4:5 (1080×1350px) chuẩn công nghệ TOPCOM: gắn logo TOPCOM phía trên, nền gradient navy #031B55→xanh điện #008CFF với mảng hình học chéo & ánh sáng cyan #55DCFF, 3–4 thẻ thông số gọn nét quanh xe.' },
  { key: 'review', label: 'Đánh giá / Quote', desc: '1 ảnh trích dẫn khách hàng', swatch: '#be185d', count: 1, layoutSpec: '1 ảnh đơn tỷ lệ 1:1 (1080×1080px) chuẩn nhận diện TOPCOM: gắn logo TOPCOM phía trên, tông kem ngà #FFF7EA / hồng phấn #FFD0DB hoặc xanh băng #CDEAFF, khung trích dẫn sắc nét cạnh ảnh xe thực tế.' },
  { key: 'carousel', label: 'Series / Carousel', desc: '4 ảnh vuông đồng bộ dạng lưới 2×2 chuẩn Facebook', swatch: '#4f46e5', count: 4, layoutSpec: 'BỘ 4 ẢNH CAROUSEL FACEBOOK (lưới 2×2) chuẩn nhận diện TOPCOM — bắt buộc gắn logo TOPCOM đồng vị trí, cùng tỷ lệ 1:1 (1080×1080px), đồng bộ bảng màu (#031B55/#005BA5/#FFFFFF), font đậm & ánh sáng. Viết ĐỦ 4 prompt riêng: Slide 1 (Mở đầu), Slide 2 (Điểm nhấn 1), Slide 3 (Điểm nhấn 2), Slide 4 (CTA ghé showroom).' }
];

window._fbSampleRatios = window._fbSampleRatios || {};
function fbProbeSampleRatios(samples, onDone) {
  let pending = 0;
  for (const s of (samples || [])) {
    if (!s?.url || window._fbSampleRatios[s.url]) continue;
    pending++;
    const img = new Image();
    img.onload = () => {
      const r = img.naturalHeight ? img.naturalWidth / img.naturalHeight : 1;
      window._fbSampleRatios[s.url] = r > 1.15 ? 'landscape' : (r < 0.88 ? 'portrait' : 'square');
      pending--;
      if (pending === 0 && typeof onDone === 'function') onDone();
    };
    img.onerror = () => {
      window._fbSampleRatios[s.url] = 'unknown';
      pending--;
      if (pending === 0 && typeof onDone === 'function') onDone();
    };
    img.src = s.url;
  }
}

function fbPickSampleByRatio(samples, want, offset = 0, exclude = new Set()) {
  const ds = Array.isArray(samples) ? samples : [];
  if (!ds.length) return '';
  const map = window._fbSampleRatios || {};
  const byKind = kind => ds.filter(x => x?.url && !exclude.has(x.url) && map[x.url] === kind);
  // Strict order: never put wide landscape into square/portrait slots when better matches exist
  const order = want === 'portrait' ? ['portrait', 'square', 'unknown']
    : want === 'square' ? ['square', 'portrait', 'unknown']
    : ['landscape', 'square', 'unknown'];
  for (const k of order) {
    const pool = byKind(k);
    if (pool.length) {
      const chosen = pool[offset % pool.length].url;
      exclude.add(chosen);
      return chosen;
    }
  }
  const rest = ds.filter(x => x?.url && !exclude.has(x.url));
  return rest.length ? rest[offset % rest.length].url : ds[0].url;
}

function fbBuildStyleMockupHtml(styleObj, styleIdx, d, activeProdName, baseProdImg) {
  const ds = Array.isArray(d?.designSamples) ? d.designSamples : [];
  const used = new Set();
  const k = styleObj.key;
  const imgTag = (src) => src
    ? '<img referrerpolicy="no-referrer" src="' + esc(src) + '" alt="' + esc(styleObj.label) + '">'
    : '<div class="fb-mock-ph">' + esc(activeProdName) + '</div>';

  // Pure Facebook feed grid — NO overlay badges, NO borders, NO clutter text
  if (k === 'collage') {
    const leftImg = fbPickSampleByRatio(ds, 'portrait', styleIdx, used) || baseProdImg;
    const topRight = fbPickSampleByRatio(ds, 'square', styleIdx, used) || baseProdImg;
    const botRight = fbPickSampleByRatio(ds, 'square', styleIdx + 1, used) || baseProdImg;
    return '<div class="fb-feed-grid fb-feed-3">' +
      '<div class="fb-feed-cell fb-feed-tall">' + imgTag(leftImg) + '</div>' +
      '<div class="fb-feed-stack">' +
        '<div class="fb-feed-cell fb-feed-sq">' + imgTag(topRight) + '</div>' +
        '<div class="fb-feed-cell fb-feed-sq">' + imgTag(botRight) + '</div>' +
      '</div>' +
    '</div>';
  }
  if (k === 'compare') {
    const leftImg = fbPickSampleByRatio(ds, 'square', styleIdx, used) || baseProdImg;
    const rightImg = fbPickSampleByRatio(ds, 'square', styleIdx + 1, used) || baseProdImg;
    return '<div class="fb-feed-grid fb-feed-2">' +
      '<div class="fb-feed-cell fb-feed-sq">' + imgTag(leftImg) + '</div>' +
      '<div class="fb-feed-cell fb-feed-sq">' + imgTag(rightImg) + '</div>' +
    '</div>';
  }
  if (k === 'carousel') {
    const slides = [0, 1, 2, 3].map(i => fbPickSampleByRatio(ds, 'square', styleIdx + i, used) || baseProdImg);
    return '<div class="fb-feed-grid fb-feed-2x2">' +
      slides.map(src => '<div class="fb-feed-cell fb-feed-sq">' + imgTag(src) + '</div>').join('') +
    '</div>';
  }
  // Single Facebook post image (real TOPCOM designSample, square/portrait only — never wide landscape)
  const singleImg = fbPickSampleByRatio(ds, k === 'review' ? 'square' : 'portrait', styleIdx, used) || baseProdImg;
  return '<div class="fb-feed-grid fb-feed-1">' +
    '<div class="fb-feed-cell">' + imgTag(singleImg) + '</div>' +
  '</div>';
}

function fbCategorySamplePost(catKey, prodName, srName, srAddr, offer, topic) {
  const customTopic = String(topic || '').trim();
  const offerLine = String(offer || '').trim() ? `\n\n🎁 Ưu đãi áp dụng: ${String(offer).trim()}` : '';
  const loc = srAddr ? ` tại ${srAddr}` : '';
  if (customTopic) {
    return `💡 ${customTopic}\n\nKhám phá ngay cùng ${srName}${loc}. Đội ngũ tư vấn TOPCOM luôn sẵn sàng hỗ trợ chọn phiên bản và màu sắc phù hợp nhất với bạn.${offerLine}\n\n💬 Nhắn tin cho ${srName} để được tư vấn chi tiết nhé!\n#TOPCOM #${prodName.replace(/[^a-zA-Z0-9\u00C0-\u024F]+/g, '').slice(0, 20)}`;
  }
  const templates = {
    ban_xe: `✨ ${prodName} — Sẵn sàng đồng hành cùng bạn trên mọi góc phố!\n\nThiết kế Ý thanh lịch, tư thế lái thoải mái, vận hành êm ái khi đi làm hằng ngày hay dạo phố cuối tuần.${offerLine}\n\n🏍️ Ghé ${srName}${loc} để xem xe trực tiếp và chọn màu ưng ý.\n💬 Nhắn tin ngay cho ${srName} để nhận báo giá lăn bánh!\n#TOPCOM #Vespa #Piaggio #XeMoi`,
    dich_vu: `🔧 Đã đến lịch bảo dưỡng để xe luôn êm ái như mới?\n\nTại xưởng dịch vụ ${srName}${loc}, kỹ thuật viên chuyên hãng kiểm tra tổng quát, thay dầu chính hãng và chăm sóc xe tỉ mỉ đúng quy trình Piaggio.${offerLine}\n\n📅 Đặt lịch bảo dưỡng trước để được ưu tiên tiếp nhận, không phải chờ lâu!\n💬 Nhắn tin cho ${srName} để giữ khung giờ đẹp hôm nay.\n#TOPCOM #DichVuChinhHang #BaoDuongXe`,
    phu_kien: `🎒 Phụ kiện & phụ tùng chính hãng cho ${prodName} đã sẵn sàng tại ${srName}!\n\nTừ mũ bảo hiểm, kính chắn gió đến baga & thảm sàn chuẩn form — vừa bảo vệ xe bền đẹp, vừa nâng tầm phong cách đi phố.${offerLine}\n\n🛍️ Ghé ${srName}${loc} xem trực tiếp hoặc nhắn tin để giữ mẫu!\n#TOPCOM #PhuKienChinhHang #VespaStyle`,
    ban_giao: `🎉 Chúc mừng anh/chị đã đón thành công ${prodName} tại ${srName}!\n\nCảm ơn quý khách đã tin tưởng lựa chọn TOPCOM làm người bạn đồng hành trên chặng đường sắp tới. Chúc anh/chị luôn vạn dặm bình an và nhiều niềm vui cùng xế mới!${offerLine}\n\n🏍️ ${srName}${loc}\n#TOPCOM #LeBanGiao #TriAnKhachHang`,
    khuyen_mai: `🔥 Sự kiện & Ưu đãi đặc biệt tuần này tại ${srName}!\n\nCơ hội vàng để trực tiếp trải nghiệm ${prodName} và nhận ngay các phần quà hấp dẫn dành riêng cho khách đặt lịch sớm.${offerLine || '\n\n🎁 Nhắn tin để nhận thông tin ưu đãi mới nhất đang áp dụng tại showroom.'}\n\n📍 Địa điểm: ${srName}${loc}\n💬 Inbox ngay để giữ suất tham gia!\n#TOPCOM #KhuyenMai #SuKienShowroom`,
    lai_thu: `🛵 Cuối tuần rảnh, ghé ${srName} ngồi thử & lái thử ${prodName} nhé!\n\nThử ngồi thẳng, kiểm tra độ chống chân, cảm nhận tay lái và cốp xe thực tế — chọn xe chuẩn nhất vẫn là tự tay trải nghiệm.${offerLine}\n\n📍 ${srName}${loc}\n💬 Nhắn tin để đặt lịch lái thử hoàn toàn miễn phí!\n#TOPCOM #LaiThuXe #TraiNghiemShowroom`,
    reels: `🎬 [Reels / Livestream] Một vòng cận cảnh ${prodName} ngay tại ${srName}!\n\nCùng khám phá từng đường nét thiết kế, màu sơn dưới ánh sáng thực tế và giải đáp nhanh mọi thắc mắc của anh/chị ngay trong phần bình luận.${offerLine}\n\n👉 Theo dõi ${srName} để không bỏ lỡ khung giờ lên sóng tiếp theo!\n#TOPCOM #Reels #VespaLivestream`,
    kien_thuc: `💡 3 mẹo nhỏ giúp xe tay ga đi phố luôn bền bỉ & tiết kiệm xăng\n\n1. Kiểm tra áp suất lốp mỗi 2 tuần để xe lướt nhẹ, không hao xăng.\n2. Thay dầu máy & dầu láp đúng mốc định kỳ.\n3. Tránh tăng ga đột ngột khi động cơ vừa khởi động buổi sáng.${offerLine}\n\nLưu lại ngay để chăm xe dễ dàng hơn! Cần kiểm tra xe, ghé ${srName}${loc} nhé.\n#TOPCOM #KienThucChamXe #MeoDiXe`
  };
  return templates[catKey] || templates.ban_xe;
}

function fbRenderStudio(v) {
  fbSyncProductIds();
  const d = fbStudioState.data;
  const counts = d?.counts || { products: 0, pages: 0, posts: 0, samples: 0 };
  const showrooms = d?.showrooms || [];
  const categories = d?.categories || [];
  const activeSr = fbCurrentShowroom();
  const catObj = categories.find(c => c.key === fbStudioState.category);
  const products = (d?.catalog || []).filter(x => x.kind === 'product');
  const selectedProds = fbSelectedProducts();
  const res = fbStudioState.result;
  const activeVariant = res?.variants?.[fbStudioState.variantIdx] || null;
  const cv = fbStudioState.canvas;
  const mode = fbStudioState.viewMode || 'compose';
  const step = FB_STEPS.some(([k]) => k === fbStudioState.step) ? fbStudioState.step : 'content';

  const topBar = '<div class="desk-panel"><div class="desk-panel-body fb-topbar">' +
    '<div class="fb-mode-switch" role="tablist" aria-label="Chế độ Viết cùng Agent">' +
      '<button type="button" role="tab" aria-selected="' + (mode === 'compose') + '" class="fb-mode-btn' + (mode === 'compose' ? ' active' : '') + '" data-fb-mode="compose">Tạo bài viết</button>' +
      '<button type="button" role="tab" aria-selected="' + (mode === 'articles') + '" class="fb-mode-btn' + (mode === 'articles' ? ' active' : '') + '" data-fb-mode="articles">Kho bài viết</button>' +
    '</div>' +
    '<div class="desk-toolbar" style="flex-wrap:wrap">' +
      '<span class="desk-meta">SP: <strong>' + esc(counts.products) + '</strong> · Giọng văn: <strong>' + (d?.styleGuide ? 'Đã học' : 'Mặc định') + '</strong> · Ảnh mẫu: <strong>' + (d?.designStyle ? 'Đã học' : 'Mặc định') + '</strong></span>' +
      '<button type="button" class="desk-btn sm" id="fb-go-sources-kb">Kho kiến thức &amp; Giọng văn</button>' +
      (mode === 'compose' ? '<button type="button" class="desk-btn sm" id="fb-reset-top">+ Bài mới</button>' : '') +
    '</div>' +
  '</div></div>';

  if (mode === 'sources') {
    v.innerHTML = '<div class="desk">' + topBar + fbRenderManagerPanel() + '</div>' + fbRenderLoginModal();
    fbBindEvents(v);
    return;
  }
  if (mode === 'articles') {
    const allItems = Array.isArray(data?.content) ? data.content : [];
    const fbItems = allItems.filter(c => c.kind === 'facebook_post' || c.channel === 'facebook');
    const listHtml = fbItems.length
      ? (typeof renderBlogGrid === 'function' ? renderBlogGrid(fbItems, 'fb') : contentTable(fbItems))
      : '<div class="desk-note">Chưa có bài viết Facebook nào được lưu. Tạo bài mới ở tab <strong>Tạo bài viết</strong> nhé.</div>';
    v.innerHTML = '<div class="desk">' + topBar +
      '<section class="desk-panel">' +
        '<div class="desk-panel-head"><h3>Kho bài viết Facebook (' + fbItems.length + ')</h3><button type="button" class="desk-btn sm primary" id="fb-art-new">+ Tạo bài mới</button></div>' +
        '<div class="desk-panel-body">' + listHtml + '</div>' +
      '</section>' +
    '</div>' + fbRenderLoginModal();
    fbBindEvents(v);
    if (typeof bind === 'function') bind();
    const an = v.querySelector('#fb-art-new');
    if (an) an.onclick = () => { window.fbResetComposerState(); fbRenderStudio(v); };
    return;
  }

  // Clickable 4-step stepper
  const activeIdx = FB_STEPS.findIndex(([k]) => k === step);
  const stepperHtml = '<nav class="fb-stepper" aria-label="Quy trình tạo bài Facebook">' +
    FB_STEPS.map(([k, label], i) => {
      const done = fbStepDone(k) && i !== activeIdx;
      return '<button type="button" class="fb-step' + (k === step ? ' active' : '') + (done ? ' done' : '') + '" data-fb-step="' + k + '">' +
        '<span class="fb-step-num">' + (done ? '✓' : (i + 1)) + '</span>' +
        '<span class="fb-step-label">' + esc(label) + '</span>' +
      '</button>';
    }).join('') +
  '</nav>';

  let stepCard = '';
  // Persistent right-column Facebook preview across all 4 steps
  const pq = String(fbStudioState.productQuery || '').trim().toLowerCase();
  const visibleProds = (pq ? products.filter(p => String(p.name || '').toLowerCase().includes(pq)) : products).slice(0, 9);
  const activeProd = selectedProds[0] || products[0] || null;
  const activeProdName = activeProd?.name || fbStudioState.customProduct || 'Vespa & Piaggio TOPCOM';
  const previewSrName = activeSr?.name || 'TOPCOM';
  const previewCatLabel = catObj?.label || 'Bán xe mới';
  const styleLabel = d?.styleGuide ? 'Đã học từ mẫu' : 'Mặc định gần gũi';
  const designLabel = d?.designStyle ? 'Đã học từ ảnh mẫu' : 'Mặc định TOPCOM';
  const curImgStyleKey = fbStudioState.imageStyleKey || 'poster';
  const curImgStyleIdx = Math.max(0, FB_IMAGE_STYLES.findIndex(s => s.key === curImgStyleKey));
  const curStyleObj = FB_IMAGE_STYLES[curImgStyleIdx] || FB_IMAGE_STYLES[0];
  const samplePreviewText = fbCategorySamplePost(fbStudioState.category, activeProdName, previewSrName, activeSr?.address || '', fbStudioState.confirmedOffer, fbStudioState.topic);
  const livePreviewText = (step === 'content')
    ? samplePreviewText
    : (activeVariant?.body || samplePreviewText);
  const hasAiImg = Boolean(fbStudioState.aiImage?.url);
  const baseProdImg = activeProd?.image_url || '';
  const previewBadgeText = step === 'content' ? 'Bài mẫu' : (step === 'write' ? 'Đang sửa' : (step === 'image' ? (hasAiImg ? 'Đã tạo ảnh' : curStyleObj.label) : 'Hoàn chỉnh'));

  let previewMediaHtml = '';
  if (hasAiImg) {
    previewMediaHtml = '<div class="fb-post-media"><img src="' + esc(fbStudioState.aiImage.url) + '" alt="Ảnh Facebook AI" style="width:100%;max-height:440px;object-fit:contain;display:block;background:#f4f6fa"></div>';
  } else if (step === 'image') {
    previewMediaHtml = fbBuildStyleMockupHtml(curStyleObj, curImgStyleIdx, d, activeProdName, baseProdImg);
  } else if (baseProdImg) {
    previewMediaHtml = '<div class="fb-post-media"><img referrerpolicy="no-referrer" src="' + esc(baseProdImg) + '" alt="' + esc(activeProdName) + '" style="width:100%;max-height:420px;object-fit:cover;display:block"></div>';
  }

  const rightPreviewHtml = '<section class="desk-panel fb-demo-card fb-preview-sticky">' +
    '<div class="desk-panel-head"><h3>Xem trước Facebook</h3><span class="desk-badge ' + (hasAiImg || step === 'review' ? 'ready' : 'blocked') + '">' + esc(previewBadgeText) + '</span></div>' +
    '<div class="desk-panel-body fb-form-stack" style="padding:16px 18px">' +
      '<article class="fb-post-card" style="border-radius:14px;overflow:hidden;box-shadow:none">' +
        '<div class="fb-post-head">' +
          '<div class="fb-post-avatar" style="background:var(--accent);color:#fff;font-weight:800">' + (d?.brand?.logoUrl ? '<img src="' + esc(d.brand.logoUrl) + '" alt="Logo">' : 'T') + '</div>' +
          '<div class="fb-post-meta"><strong>' + esc(previewSrName) + '</strong><span>' + esc(previewCatLabel) + ' · Facebook</span></div>' +
        '</div>' +
        '<div class="fb-preview-body" id="fb-live-preview-text" style="white-space:pre-wrap;padding:0 14px 12px">' + esc(livePreviewText) + '</div>' +
        previewMediaHtml +
      '</article>' +
      '<details class="desk-raw-details"' + (step === 'content' ? ' open' : '') + '><summary style="color:var(--accent-ink);font-weight:700">Agent đã dùng những gì?</summary>' +
        '<div class="fb-demo-used">' +
          '<div><span>Yêu cầu</span><strong>' + esc(previewCatLabel + ' · ' + previewSrName) + '</strong></div>' +
          '<div><span>Xe tham khảo</span><strong>' + esc(activeProdName) + '</strong></div>' +
          '<div><span>Giọng văn</span><strong>' + esc(styleLabel) + '</strong></div>' +
          '<div><span>Style ảnh</span><strong>' + esc(curStyleObj.label + (fbStudioState.styleLocked ? ' (Đã chốt)' : '')) + '</strong></div>' +
        '</div>' +
      '</details>' +
    '</div>' +
  '</section>';

  let leftCard = '';
  if (step === 'content') {
    const prodGridHtml = products.length
      ? '<div class="fb-demo-prod-grid compact">' + visibleProds.map(p => {
          const isSel = selectedProds.some(sp => sp.id === p.id);
          return '<button type="button" class="fb-demo-prod-card' + (isSel ? ' active' : '') + '" data-fb-pick-prod="' + esc(p.id) + '" title="' + esc(p.name) + '">' +
            '<div class="fb-demo-prod-img">' + (p.image_url ? '<img loading="lazy" referrerpolicy="no-referrer" src="' + esc(p.image_url) + '" alt="' + esc(p.name) + '">' : '<span>Xe</span>') + '</div>' +
            '<span class="fb-demo-prod-name">' + esc(p.name) + '</span>' +
          '</button>';
        }).join('') + '</div>' +
        (activeProd ? '<div class="desk-meta" style="margin-top:4px">Đang chọn: <strong>' + esc(selectedProds.length ? selectedProds.map(x=>x.name).join(', ') : activeProd.name) + '</strong></div>' : '')
      : '<input class="desk-input" id="fb-custom-prod" placeholder="Tên mẫu xe (vd: Vespa Sprint S 125)" value="' + esc(fbStudioState.customProduct) + '">';

    leftCard = '<section class="desk-panel fb-demo-card">' +
      '<div class="desk-panel-body fb-form-stack" style="padding:18px 20px">' +
        '<div><h3 style="margin:0;font-size:17px">Giao việc cho Agent</h3><p class="desk-meta" style="margin:2px 0 0">Chọn cơ sở, loại bài &amp; xe để xem bài mẫu cập nhật ngay bên phải.</p></div>' +
        '<div class="fb-field"><span class="fb-field-label">Cơ sở đăng bài</span>' +
          '<div class="fb-demo-pill-row">' +
            showrooms.map(sr => '<button type="button" class="fb-demo-pill' + (sr.id === activeSr?.id ? ' active' : '') + '" data-fb-sr="' + esc(sr.id) + '">' + esc(sr.name.replace(/^TOPCOM\s+/i, '')) + '</button>').join('') +
          '</div>' +
          (activeSr ? '<span class="desk-meta">' + esc(activeSr.address) + (activeSr.hotline ? ' · ' + esc(activeSr.hotline) : '') + '</span>' : '') +
        '</div>' +
        '<div class="fb-field"><span class="fb-field-label">Loại bài</span>' +
          '<div class="fb-demo-pill-row">' +
            categories.map(c => '<button type="button" class="fb-demo-pill' + (fbStudioState.category === c.key ? ' active' : '') + '" data-fb-cat="' + esc(c.key) + '" title="' + esc(c.desc) + '">' + esc(c.label) + '</button>').join('') +
          '</div>' +
        '</div>' +
        '<div class="fb-field"><div class="fb-field-label"><span>Mẫu xe từ WordPress</span>' + (products.length > 9 ? '<input class="desk-input" id="fb-prod-filter" style="max-width:160px;padding:3px 8px;font-size:12px;min-height:30px" placeholder="Lọc tên xe..." value="' + esc(fbStudioState.productQuery) + '">' : (products.length ? '<span class="desk-meta">' + products.length + ' xe từ WP</span>' : '')) + '</div>' +
          prodGridHtml +
        '</div>' +
        '<div class="fb-field"><span class="fb-field-label">Tự áp dụng từ Kho kiến thức</span>' +
          '<div class="fb-demo-kb-list">' +
            '<button type="button" class="fb-demo-kb-row" data-fb-go-kb="samples"><span>💬 Giọng văn</span><strong>' + esc(styleLabel) + ' ›</strong></button>' +
            '<button type="button" class="fb-demo-kb-row" data-fb-go-kb="design"><span>🖼️ Phong cách ảnh</span><strong>' + esc(designLabel) + ' ›</strong></button>' +
          '</div>' +
        '</div>' +
        '<details class="desk-raw-details"><summary>Thêm chủ đề riêng / ưu đãi / tùy chọn</summary>' +
          '<div class="fb-form-stack" style="margin-top:8px">' +
            fbRenderCatFieldsHtml() +
            '<textarea class="desk-textarea" id="fb-topic" rows="2" placeholder="Ví dụ: Ra mắt màu xanh mới, mời khách ghé xem xe cuối tuần...">' + esc(fbStudioState.topic) + '</textarea>' +
            '<input class="desk-input" id="fb-offer" placeholder="Ưu đãi đã xác nhận (để trống nếu không chạy KM)" value="' + esc(fbStudioState.confirmedOffer) + '">' +
            '<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">' +
              '<select class="desk-select fb-select" id="fb-channel" aria-label="Kênh">' + ['Page showroom', 'Page công ty', 'Fanpage cá nhân'].map(x => '<option' + (fbStudioState.channel === x ? ' selected' : '') + '>' + x + '</option>').join('') + '</select>' +
              '<select class="desk-select fb-select" id="fb-length" aria-label="Độ dài">' + ['Tự động theo chủ đề', 'Ngắn', 'Vừa phải', 'Chi tiết'].map(x => '<option' + (fbStudioState.length === x ? ' selected' : '') + '>' + x + '</option>').join('') + '</select>' +
            '</div>' +
            '<input class="desk-input" id="fb-audience" placeholder="Đối tượng khách hàng" value="' + esc(fbStudioState.audience) + '">' +
            '<input class="desk-input" id="fb-notes" placeholder="Ghi chú thêm cho AI" value="' + esc(fbStudioState.extraNotes) + '">' +
          '</div>' +
        '</details>' +
        '<button type="button" class="desk-btn primary fb-demo-submit" id="fb-next-write"' + (fbStudioState.generating ? ' disabled' : '') + '>' + (fbStudioState.generating ? 'Đang viết bài với Agent…' : '✨ Tạo bài hoàn chỉnh với Agent') + '</button>' +
      '</div>' +
    '</section>';
    stepCard = '<div class="fb-demo-split">' + leftCard + rightPreviewHtml + '</div>';
  } else if (step === 'write') {
    const summaryBits = [
      activeSr?.name,
      catObj?.label,
      selectedProds.length ? selectedProds.map(p => p.name).join(', ') : (fbStudioState.customProduct || ''),
      fbStudioState.topic ? '"' + fbStudioState.topic.slice(0, 60) + (fbStudioState.topic.length > 60 ? '…' : '') + '"' : '',
    ].filter(Boolean);
    const altHtml = activeVariant?.altHeadlines?.length
      ? '<div class="fb-alt-hooks"><span class="desk-meta">Tiêu đề thay thế (bấm để đổi dòng đầu):</span>' + activeVariant.altHeadlines.map((h, i) => '<button type="button" class="fb-alt-hook" data-fb-alt="' + i + '">' + esc(h) + '</button>').join('') + '</div>'
      : '';
    const variantsHtml = res?.variants?.length
      ? '<div class="fb-form-stack" style="gap:10px">' +
          '<div class="fb-demo-pill-row" role="tablist" aria-label="Chọn phương án bài viết">' +
            res.variants.map((vr, i) => {
              const active = fbStudioState.variantIdx === i;
              return '<button type="button" role="tab" aria-selected="' + active + '" class="fb-demo-pill' + (active ? ' active' : '') + '" data-fb-vidx="' + i + '">' +
                (i + 1) + '. ' + esc(vr.angle) +
              '</button>';
            }).join('') +
          '</div>' +
          '<article class="fb-edit-box">' +
            '<div class="fb-edit-box-head">' +
              '<div><strong>' + (fbStudioState.variantIdx + 1) + '. ' + esc(activeVariant?.angle || '') + '</strong> <span class="desk-meta" id="fb-char-count">· ' + String(activeVariant?.body || '').length + ' ký tự</span></div>' +
              '<button type="button" class="desk-btn sm" id="fb-copy-post">Sao chép bài</button>' +
            '</div>' +
            (activeVariant?.warnings?.length ? '<div class="fb-warn-box">' + activeVariant.warnings.map(esc).join('<br>') + '</div>' : '') +
            altHtml +
            '<div class="fb-form-stack" style="margin-top:8px">' +
              '<div class="fb-field"><label class="fb-field-label" for="fb-edit-title">Tiêu đề bài viết</label><input class="desk-input" id="fb-edit-title" maxlength="240" value="' + esc(activeVariant?.headline || '') + '"></div>' +
              '<div class="fb-field"><label class="fb-field-label" for="fb-draft-body">Nội dung bài đăng (chỉnh sửa trực tiếp)</label><textarea class="desk-textarea fb-textarea-lg" id="fb-draft-body" rows="12" aria-label="Nội dung bài đăng Facebook">' + esc(activeVariant?.body || '') + '</textarea></div>' +
            '</div>' +
          '</article>' +
        '</div>'
      : '<div class="desk-note">Bấm <strong>Tạo 3 phương án bài</strong> để ' + esc(fbTaskAiLabel('fb_write')) + ' viết 3 góc bài khác nhau theo Skill giọng văn' + (d?.styleGuide ? ' đã học' : ' mặc định') + '. (Brief ảnh sẽ tự tạo khi sang <strong>Bước 3 · Tạo ảnh</strong>.)</div>';

    const inputChanged = Boolean(res?.variants?.length && fbStudioState.resultFingerprint && fbStudioState.resultFingerprint !== fbInputFingerprint());
    const staleWarnHtml = inputChanged
      ? '<div class="fb-warn-box" style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap"><span>Thông tin ở Bước 1 đã thay đổi sau khi viết bài.</span><button type="button" class="desk-btn sm" id="fb-regen-stale">Tạo lại 3 phương án</button></div>'
      : '';

    stepCard = '<section class="desk-panel fb-step-card">' +
      '<div class="desk-panel-head"><h3>Bước 2 · Viết &amp; chỉnh bài</h3><span class="desk-meta">' + esc(res?.model ? (res.model === 'Đã lưu' ? 'Đã lưu' : fbFormatModelLabel(res.model) + ' (' + res.model + ')') : fbTaskAiLabel('fb_write')) + '</span></div>' +
      '<div class="desk-panel-body fb-form-stack">' +
        '<div class="fb-summary-bar">' +
          '<span class="desk-meta">' + (summaryBits.length ? esc(summaryBits.join(' · ')) : 'Chưa nhập chủ đề hoặc chọn xe ở Bước 1.') + '</span>' +
          '<button type="button" class="desk-link" data-fb-step="content" style="font-size:12px">Sửa nội dung</button>' +
        '</div>' +
        staleWarnHtml +
        '<div class="desk-toolbar" style="flex-wrap:wrap">' +
          '<button type="button" class="desk-btn ' + (res ? 'sm' : 'primary') + '" id="fb-generate"' + (fbStudioState.generating ? ' disabled' : '') + '>' + (fbStudioState.generating ? 'Đang viết 3 phương án bài…' : (res ? '↻ Tạo lại 3 phương án' : 'Tạo 3 phương án bài')) + '</button>' +
        '</div>' +
        (fbStudioState.generating ? '<div class="desk-note">Đang tạo 3 góc bài khác nhau… Anh chờ khoảng 10–25 giây nhé.</div>' : variantsHtml) +
      '</div>' +
      fbStepFoot('content', 'image', 'Tiếp theo: Tạo ảnh →', '', 'fb-next-image') +
    '</section>';
  } else if (step === 'image') {
    const br = fbStudioState.imageBrief || res?.imageBrief || null;
    const stylePickBar = '<div class="fb-style-lock-bar">' +
      '<div style="display:grid;gap:8px;width:100%">' +
        '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">' +
          '<strong>1. Chọn kiểu ảnh' + (fbStudioState.styleLocked ? ' <span class="desk-badge ready">Đã chốt</span>' : '') + '</strong>' +
          '<button type="button" class="desk-btn sm primary" id="fb-lock-style"' + (fbStudioState.briefing ? ' disabled' : '') + '>' + (fbStudioState.briefing ? 'Đang viết Brief…' : (fbStudioState.styleLocked ? '↻ Viết lại Brief theo kiểu này' : '✓ Chốt Style &amp; Viết Brief')) + '</button>' +
        '</div>' +
        '<div class="fb-demo-pill-row">' +
          FB_IMAGE_STYLES.map(st => '<button type="button" class="fb-demo-pill ' + (curImgStyleKey === st.key ? 'active' : '') + '" data-fb-imgstyle="' + st.key + '" title="' + esc(st.desc) + '">' + esc(st.label) + '</button>').join('') +
        '</div>' +
        '<span class="desk-meta">' + esc(curStyleObj.desc) + '</span>' +
      '</div>' +
    '</div>';
    const modeBar = stylePickBar;
    let imageBody = '';
    if (true) {
      const uploads = Array.isArray(fbStudioState.canvas.uploadedDataUrls) ? fbStudioState.canvas.uploadedDataUrls : [];
      const refProds = selectedProds;
      const hasUpload = uploads.length > 0 || Boolean(fbStudioState.canvas.uploadedDataUrl);
      const brokenRefs = [];
      const refChips = [
        ...uploads.map((u, idx) => '<span class="fb-ref-chip ok"><img src="' + esc(u.dataUrl) + '" alt="">' + esc(u.name || ('Ảnh ' + (idx + 1))) + ' <button type="button" class="fb-chip-x" data-fb-rm-upload="' + idx + '" aria-label="Bỏ ảnh">×</button></span>'),
        ...(!uploads.length && fbStudioState.canvas.uploadedDataUrl ? ['<span class="fb-ref-chip ok"><img src="' + esc(fbStudioState.canvas.uploadedDataUrl) + '" alt="">Ảnh tải lên · ✓</span>'] : []),
        ...refProds.slice(0, 3).map(p => {
          const chk = fbStudioState.refCheckMap?.[p.id];
          const cls = chk ? (chk.ok ? ' ok' : ' bad') : '';
          const statusTxt = fbStudioState.refChecking ? ' (đang kiểm tra…)' : chk ? (chk.ok ? ' · ✓' : ' · Lỗi ảnh gốc') : '';
          if (chk && !chk.ok) brokenRefs.push({ name: p.name, error: chk.error });
          return '<span class="fb-ref-chip' + cls + '">' +
            (p.image_url ? '<img referrerpolicy="no-referrer" src="' + esc(p.image_url) + '" alt="" onerror="this.style.display=\'none\'">' : '') +
            esc(p.name) + esc(statusTxt) +
          '</span>';
        }),
      ];
      const refWarn = (brokenRefs.length && !hasUpload)
        ? '<div class="fb-warn-box"><strong>Ảnh gốc sản phẩm không tải được:</strong> ' + brokenRefs.map(b => esc(`${b.name} (${b.error})`)).join('; ') + '. Hãy tải ảnh xe trực tiếp từ máy (có thể chọn nhiều góc) để AI giữ đúng 100% sản phẩm!</div>'
        : (!refChips.length ? '<div class="fb-warn-box">Chưa chọn xe có ảnh hoặc ảnh tải lên — Codex sẽ tự vẽ mới nên có thể khác sản phẩm thực tế.</div>' : '');
      const peopleNote = fbStudioState.category === 'ban_giao'
        ? '<div class="desk-note"><strong>Bài có con người (Lễ bàn giao):</strong> Tải ảnh bàn giao thật để AI chỉ <em>edit ánh sáng, nền &amp; chữ</em> và giữ nguyên khuôn mặt chân thực; nếu không có ảnh khách, AI sẽ chỉ dựng xe &amp; không gian showroom.</div>'
        : '';
      const feedbackBox = fbStudioState.aiImage
        ? '<div class="fb-feedback-box">' +
            '<div class="fb-field-label"><span>Góp ý sửa lỗi nhỏ trên ảnh vừa tạo (Feedback)</span></div>' +
            '<div class="fb-chip-row">' + FB_FEEDBACK_CHIPS.map(ch => '<button type="button" class="desk-chip" data-fb-fbchip="' + esc(ch) + '">+ ' + esc(ch) + '</button>').join('') + '</div>' +
            '<textarea class="desk-textarea" id="fb-ai-feedback" rows="2" placeholder="Ví dụ: Màu sơn hơi đậm, sửa lại đúng đỏ rượu; làm rõ nét chữ hotline góc dưới...">' + esc(fbStudioState.aiFeedback || '') + '</textarea>' +
            '<div class="desk-toolbar"><button type="button" class="desk-btn sm primary" id="fb-regen-feedback"' + (fbStudioState.aiImaging ? ' disabled' : '') + '>' + (fbStudioState.aiImaging ? 'Đang sửa ảnh…' : 'Sửa ảnh theo góp ý (Codex)') + '</button></div>' +
          '</div>'
        : '';
      imageBody = modeBar + '<div class="fb-form-stack">' + peopleNote +
        '<div class="fb-field">' +
          '<div class="fb-field-label"><span>Ảnh gốc tham chiếu gửi cho Codex (tải nhiều góc, tối đa 6 ảnh)</span><div class="desk-toolbar"><label class="desk-btn sm" style="cursor:pointer;min-height:0">+ Tải ảnh sản phẩm (nhiều ảnh)<input type="file" id="fb-ai-ref-upload" multiple accept="image/png,image/jpeg,image/webp" hidden></label><label class="desk-chk-item" style="font-weight:500"><input type="checkbox" id="fb-ai-use-ref"' + (fbStudioState.aiUseReference ? ' checked' : '') + '><span>Đính kèm ảnh gốc</span></label></div></div>' +
          (refChips.length ? '<div class="fb-ref-strip">' + refChips.join('') + '</div>' : '') +
          refWarn +
        '</div>' +
        '<div class="fb-field"><div class="fb-field-label"><span>Mô tả ảnh muốn tạo bằng Codex AI</span></div>' +
          (br?.artDirection ? '<span class="desk-meta">Concept gợi ý: <strong>' + esc(br.artDirection) + '</strong></span>' : '') +
          '<textarea class="desk-textarea" id="fb-ai-prompt" rows="4" placeholder="Ví dụ: Đặt đúng chiếc xe trong ảnh tham chiếu vào bối cảnh sáng sạch hiện đại, góc chụp rõ nét...">' + esc(fbStudioState.aiPrompt) + '</textarea>' +
          '<div class="fb-chip-row">' + FB_AI_STYLE_CHIPS.map(ch => '<button type="button" class="desk-chip" data-fb-aichip="' + esc(ch) + '">+ ' + esc(ch) + '</button>').join('') + '</div>' +
        '</div>' +
        '<div class="desk-toolbar" style="flex-wrap:wrap">' +
          '<select class="desk-select fb-select" id="fb-cv-ratio" style="width:auto">' + [['4:5','4:5 · Dọc feed (1080×1350)'],['1:1','1:1 · Vuông (1080×1080)'],['4:3','4:3 · Ngang (1448×1086)'],['9:16','9:16 · Reels/Story (1080×1920)']].map(([k, l]) => '<option value="' + k + '"' + (cv.ratio === k ? ' selected' : '') + '>' + l + '</option>').join('') + '</select>' +
          '<span class="desk-badge ready" id="fb-ratio-badge">' + esc({ '4:5': 'DỌC 4:5', '1:1': 'VUÔNG 1:1', '4:3': 'NGANG 4:3', '9:16': 'DỌC 9:16' }[cv.ratio] || cv.ratio) + '</span>' +
          '<label class="desk-chk-item"><input type="checkbox" id="fb-ai-inc-sr"' + (fbStudioState.aiIncludeShowroom ? ' checked' : '') + '><span>Gắn ngữ cảnh ' + esc(activeSr?.name || 'TOPCOM') + '</span></label>' +
          '<button type="button" class="desk-btn primary" id="fb-gen-ai-img"' + (fbStudioState.aiImaging ? ' disabled' : '') + '>' + (fbStudioState.aiImaging ? 'Đang tạo ảnh AI…' : 'Tạo ảnh ngay') + '</button>' +
        '</div>' +
        (fbStudioState.aiImage ? '<div class="fb-ai-img-preview" style="display:grid;gap:10px;justify-items:center;padding-top:10px;border-top:1px solid var(--desk-border)">' + (fbStudioState.aiImage.referenceCount ? '<span class="desk-meta">Đã tham chiếu ' + esc(fbStudioState.aiImage.referenceCount) + ' ảnh: ' + esc((fbStudioState.aiImage.references || []).join(', ')) + '</span>' : '') + '<img src="' + esc(fbStudioState.aiImage.url) + '" alt="Ảnh Facebook AI"><div class="desk-toolbar"><a class="desk-btn sm primary" download="topcom-ai.png" href="' + esc(fbStudioState.aiImage.url) + '">Tải ảnh PNG</a><label class="desk-chk-item"><input type="checkbox" id="fb-attach-ai"' + (fbStudioState.attachAiImage ? ' checked' : '') + '><span>Đính kèm khi lưu bài</span></label></div>' + feedbackBox + '</div>' : '') +
      '</div>';
    } else {
      imageBody = modeBar + '<div class="fb-canvas-layout">' +
        '<div class="fb-form-stack">' +
          '<div class="fb-field"><label class="fb-field-label" for="fb-cv-tpl">Bố cục (đổi hẳn layout)</label>' +
            '<select class="desk-select fb-select" id="fb-cv-tpl">' + FB_LAYOUTS.map(([k, l]) => '<option value="' + k + '"' + (cv.template === k ? ' selected' : '') + '>' + l + '</option>').join('') + '</select>' +
          '</div>' +
          '<div class="fb-field"><span class="fb-field-label">Phong cách / Tông màu</span><div class="fb-style-row">' +
            Object.entries(FB_STYLES).map(([k, st]) => '<button type="button" class="fb-style-chip ' + (cv.style === k ? 'active' : '') + '" data-fb-style="' + k + '"><i style="background:' + st.swatch + '"></i>' + esc(st.label) + '</button>').join('') +
          '</div></div>' +
          '<div class="fb-field"><label class="fb-field-label" for="fb-cv-ratio">Tỷ lệ ảnh</label>' +
            '<select class="desk-select fb-select" id="fb-cv-ratio">' + [['4:5','4:5 · Dọc feed (1080×1350)'],['1:1','1:1 · Vuông (1080×1080)'],['4:3','4:3 · Ngang (1448×1086)'],['9:16','9:16 · Reels/Story (1080×1920)']].map(([k, l]) => '<option value="' + k + '"' + (cv.ratio === k ? ' selected' : '') + '>' + l + '</option>').join('') + '</select>' +
          '</div>' +
          '<div class="fb-field"><label class="fb-field-label" for="fb-cv-hand">Dòng nhấn / Nhãn góc</label><input class="desk-input" id="fb-cv-hand" value="' + esc(cv.handwritingLine) + '" placeholder="vd: Sắc màu mùa lễ hội"></div>' +
          '<div class="fb-field"><label class="fb-field-label" for="fb-cv-head">Tiêu đề trên ảnh</label><input class="desk-input" id="fb-cv-head" value="' + esc(cv.headline) + '"></div>' +
          '<div class="fb-field"><label class="fb-field-label" for="fb-cv-sub">Dòng phụ</label><input class="desk-input" id="fb-cv-sub" value="' + esc(cv.subline) + '"></div>' +
          '<div class="fb-field"><label class="fb-field-label" for="fb-cv-ben">Điểm nhấn / Lợi ích (mỗi dòng 1 ý)</label><textarea class="desk-textarea" id="fb-cv-ben" rows="3">' + esc(cv.benefits) + '</textarea></div>' +
          '<div class="fb-field"><label class="fb-field-label" for="fb-cv-upload">Ảnh thật / Ảnh xe</label>' +
            '<input type="file" id="fb-cv-upload" accept="image/png,image/jpeg,image/webp" class="desk-input">' +
            '<div class="fb-chip-row">' +
              '<button type="button" class="desk-chip ' + (cv.photoSource === 'product' ? 'active' : '') + '" data-fb-psrc="product">Ảnh WP</button>' +
              '<button type="button" class="desk-chip ' + (cv.photoSource === 'upload' ? 'active' : '') + '" data-fb-psrc="upload">Ảnh tải lên</button>' +
              '<button type="button" class="desk-chip ' + (cv.photoSource === 'none' ? 'active' : '') + '" data-fb-psrc="none">Không ảnh</button>' +
            '</div>' +
          '</div>' +
        '</div>' +
        '<div class="fb-canvas-stage">' +
          '<canvas id="fb-poster-canvas"></canvas>' +
          '<div class="desk-toolbar" style="flex-wrap:wrap;justify-content:center">' +
            '<button type="button" class="desk-btn sm primary" id="fb-use-canvas-img">Dùng ảnh Canvas này cho bài</button>' +
            '<button type="button" class="desk-btn sm" id="fb-dl-png">Tải ảnh PNG</button>' +
            '<button type="button" class="desk-btn sm" id="fb-switch-ai">Chuyển sang tạo AI</button>' +
          '</div>' +
        '</div>' +
      '</div>';
    }
    stepCard = '<section class="desk-panel fb-step-card">' +
      '<div class="desk-panel-head"><h3>Bước 3 · Tạo ảnh</h3><span class="desk-meta">Có thể bỏ qua nếu chưa cần ảnh</span></div>' +
      '<div class="desk-panel-body fb-form-stack">' + imageBody + '</div>' +
      fbStepFoot('write', 'review', 'Tiếp theo: Xem lại & Lưu →') +
    '</section>';
  } else {
    const bodyText = activeVariant?.body || '';
    const willAttach = Boolean(fbStudioState.aiImage?.file && fbStudioState.attachAiImage !== false);
    const reviewBody = activeVariant
      ? '<div class="fb-edit-split">' +
          '<div>' +
            '<div class="desk-meta" style="margin-bottom:6px;font-weight:600">Xem trước bài viết trên Facebook</div>' +
            '<article class="fb-post-card">' +
              '<div class="fb-post-head">' +
                '<div class="fb-post-avatar">' + (d?.brand?.logoUrl ? '<img src="' + esc(d.brand.logoUrl) + '" alt="Logo">' : (typeof TOPCOM_LOGO !== 'undefined' ? TOPCOM_LOGO : '<strong>T</strong>')) + '</div>' +
                '<div class="fb-post-meta"><strong>' + esc(activeSr?.name || 'TOPCOM') + '</strong><span>Vừa xong · ' + esc(catObj?.label || 'Facebook') + '</span></div>' +
              '</div>' +
              '<div class="fb-preview-body" id="fb-preview-body">' + esc(bodyText) + '</div>' +
              (fbStudioState.aiImage
                ? '<div class="fb-post-media"><img src="' + esc(fbStudioState.aiImage.url) + '" alt="Ảnh Facebook AI" style="width:100%;max-height:520px;object-fit:contain;display:block"></div>'
                : '<div class="fb-post-no-img">Chưa có ảnh AI đính kèm — quay lại <strong>Bước 3 · Tạo ảnh</strong> nếu muốn thêm ảnh.</div>') +
              '<div class="fb-preview-react"><span>👍 Thích</span><span>💬 Bình luận</span><span>↗ Chia sẻ</span></div>' +
            '</article>' +
          '</div>' +
          '<div class="fb-form-stack" style="align-content:start">' +
            '<div class="fb-guide-grid">' +
              '<div class="fb-guide-box"><strong>Showroom &amp; loại bài</strong><span>' + esc(activeSr?.name || 'TOPCOM') + ' · ' + esc(catObj?.label || '') + '</span></div>' +
              '<div class="fb-guide-box"><strong>Độ dài nội dung</strong><span>' + bodyText.length + ' ký tự</span></div>' +
              '<div class="fb-guide-box"><strong>Ảnh đính kèm</strong><span>' + (willAttach ? 'Kèm ảnh AI đã tạo' : 'Chưa đính kèm ảnh AI') + '</span></div>' +
              '<div class="fb-guide-box"><strong>Kiểm tra cảnh báo</strong><span>' + (activeVariant.warnings?.length ? activeVariant.warnings.length + ' lưu ý cần xem lại' : 'Không phát hiện giá/ưu đãi chưa xác nhận') + '</span></div>' +
            '</div>' +
            (activeVariant?.warnings?.length ? '<div class="fb-warn-box">' + activeVariant.warnings.map(esc).join('<br>') + '</div>' : '') +
            (fbStudioState.editingArticle ? '<div class="desk-note" style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap"><span>Đang chỉnh sửa bài đã lưu. Bấm <strong>Cập nhật lại bài viết</strong> để ghi đè vào bài cũ.</span><button type="button" class="desk-link" id="fb-save-as-new">Tạo thành bản mới</button></div>' : '') +
            (fbStudioState.aiImage ? '<label class="fb-ref-chip" style="cursor:pointer;justify-self:start"><input type="checkbox" id="fb-attach-ai-post"' + (fbStudioState.attachAiImage ? ' checked' : '') + '><img src="' + esc(fbStudioState.aiImage.url) + '" alt=""><span>Đính kèm ảnh AI này khi lưu vào Bài viết</span></label>' : '') +
            (fbStudioState.savingDraft
              ? '<div class="desk-note">Đang lưu bài viết' + (willAttach ? ' kèm ảnh AI' : '') + ' vào kho Bài viết…</div>'
              : '') +
            (fbStudioState.savedArticle
              ? '<div class="fb-ok-box" style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">' +
                  '<span>✓ Đã lưu bài: <strong>' + esc(fbStudioState.savedArticle.title) + '</strong></span>' +
                  '<div class="desk-toolbar"><button type="button" class="desk-btn sm primary" id="fb-open-saved">Mở trong Bài viết</button><button type="button" class="desk-btn sm" id="fb-new-post">+ Tạo bài mới</button></div>' +
                '</div>'
              : '') +
            '<div class="desk-toolbar" style="flex-wrap:wrap">' +
              '<button type="button" class="desk-btn ' + (fbStudioState.savedArticle ? 'sm' : 'primary') + '" id="fb-save-draft"' + (fbStudioState.savingDraft ? ' disabled' : '') + '>' + (fbStudioState.savingDraft ? 'Đang lưu…' : (fbStudioState.editingArticle ? 'Cập nhật lại bài viết' : (fbStudioState.savedArticle ? 'Lưu thêm bản mới' : 'Lưu vào Bài viết'))) + '</button>' +
              '<button type="button" class="desk-btn sm" data-fb-step="write">← Sửa nội dung</button>' +
              '<button type="button" class="desk-btn sm" id="fb-copy-post">Sao chép bài</button>' +
              '<button type="button" class="desk-btn sm" id="fb-dl-txt">Tải .txt</button>' +
              (fbStudioState.aiImage ? '<a class="desk-btn sm" download="topcom-ai.png" href="' + esc(fbStudioState.aiImage.url) + '">Tải ảnh PNG</a>' : '') +
            '</div>' +
          '</div>' +
        '</div>'
      : '<div class="desk-note">Chưa có bài viết để xem lại và lưu. Quay lại <strong>Bước 2 · Viết &amp; chỉnh bài</strong> để tạo nội dung nhé.</div>';
    stepCard = '<section class="desk-panel fb-step-card">' +
      '<div class="desk-panel-head"><h3>Bước 4 · Xem lại &amp; Lưu</h3><span class="desk-meta">Xem trước như bài Facebook &amp; bấm lưu nếu vừa ý</span></div>' +
      '<div class="desk-panel-body fb-form-stack">' + reviewBody + '</div>' +
      fbStepFoot('image', '', '') +
    '</section>';
  }

  v.innerHTML = '<div class="desk">' + topBar + stepperHtml + (step === 'content' ? stepCard : '<div class="fb-demo-split">' + stepCard + rightPreviewHtml + '</div>') + '</div>' + fbRenderLoginModal() + fbRenderLoadingOverlay();
  fbBindEvents(v);
  if (step === 'write') {
    const bodyEl = v.querySelector('#fb-draft-body');
    const pvEl = v.querySelector('#fb-live-preview-text');
    if (bodyEl && pvEl) {
      bodyEl.addEventListener('input', () => { pvEl.textContent = bodyEl.value; });
    }
  }
  if (step === 'image') {
    fbProbeSampleRatios(d?.designSamples, () => {
      if (fbStudioState.step === 'image' && v.isConnected) fbRenderStudio(v);
    });
    fbEnsureRefImagesChecked(v);
    if (fbStudioState.imageMode === 'canvas') fbRenderPosterCanvas(v.querySelector('#fb-poster-canvas'));
  }
}

function fbRenderLoadingOverlay() {
  let title = '', desc = '';
  if (fbStudioState.generating) {
    title = 'Đang viết 3 phương án bài…';
    desc = `${fbTaskAiLabel('fb_write')} đang phân tích chủ đề & giọng văn TOPCOM. Vui lòng chờ khoảng 10–25 giây…`;
  } else if (fbStudioState.briefing) {
    title = 'Đang tạo Brief ảnh sáng tạo…';
    desc = `${fbTaskAiLabel('fb_brief')} đang xây dựng bố cục & mô tả ảnh theo style thiết kế đã học…`;
  } else if (fbStudioState.aiImaging) {
    title = 'Đang tạo ảnh AI…';
    desc = 'Codex CLI đang dựng hình ảnh. Quá trình thường mất 20–45 giây, vui lòng không chuyển trang…';
  } else {
    return '';
  }
  return '<div class="fb-loading-overlay" role="status" aria-live="assertive" aria-busy="true">' +
    '<div class="fb-loading-card">' +
      '<div class="fb-loading-spinner" aria-hidden="true"></div>' +
      '<strong>' + esc(title) + '</strong>' +
      '<span>' + esc(desc) + '</span>' +
    '</div>' +
  '</div>';
}

function fbSafeHttpsUrl(u) {
  const s = String(u || '').trim();
  return /^https:\/\//i.test(s) ? s : '';
}

function fbRenderLoginModal() {
  const m = fbStudioState.fbLoginModal;
  if (!m) return '';
  const items = (m.items || []).filter(x => fbSafeHttpsUrl(x.url));
  const loginPrimary = items[0]?.loginUrl && fbSafeHttpsUrl(items[0].loginUrl)
    ? items[0].loginUrl
    : 'https://www.facebook.com/login/';
  return '<div class="fb-modal-backdrop" id="fb-login-backdrop" role="dialog" aria-modal="true" aria-labelledby="fb-login-title">' +
    '<div class="fb-modal-card">' +
      '<div class="fb-modal-head">' +
        '<strong id="fb-login-title">Facebook yêu cầu đăng nhập để xem bài viết</strong>' +
        '<button type="button" class="toast-close" id="fb-login-x" aria-label="Đóng">×</button>' +
      '</div>' +
      '<div class="fb-modal-body">' +
        '<div class="desk-note">Máy chủ không dùng chung cookie đăng nhập của trình duyệt nên khi Facebook chặn xem tự động (HTTP 400 / màn hình đăng nhập), anh mở link bên dưới để đăng nhập trực tiếp, copy nội dung bài rồi dán nhanh ngay tại đây.</div>' +
        '<div class="fb-modal-links">' +
          items.map(it =>
            '<div class="fb-modal-link-row">' +
              '<div class="fb-src-info"><strong style="font-size:12.5px;overflow-wrap:anywhere">' + esc(it.url) + '</strong><span class="desk-meta">' + esc(it.error || 'Facebook chặn đọc tự động') + '</span></div>' +
              '<div class="desk-toolbar" style="flex-wrap:wrap">' +
                '<a class="desk-btn sm" target="_blank" rel="noopener noreferrer" href="' + esc(fbSafeHttpsUrl(it.url)) + '">Mở bài trên FB ↗</a>' +
                '<a class="desk-btn sm primary" target="_blank" rel="noopener noreferrer" href="' + esc(fbSafeHttpsUrl(it.loginUrl) || loginPrimary) + '">Đăng nhập FB ↗</a>' +
              '</div>' +
            '</div>'
          ).join('') +
        '</div>' +
        '<div class="fb-field">' +
          '<label class="fb-field-label" for="fb-login-paste" style="justify-content:flex-start;gap:4px"><span>Dán bài mẫu đầy đủ sau khi copy từ Facebook (giữ nguyên dòng <code>----</code> bên trong bài)</span></label>' +
          '<textarea class="desk-textarea" id="fb-login-paste" rows="5" placeholder="Copy nội dung bài viết trên Facebook rồi dán vào đây...">' + esc(m.paste || '') + '</textarea>' +
        '</div>' +
      '</div>' +
      '<div class="fb-modal-foot">' +
        '<button type="button" class="desk-btn sm" id="fb-login-close">Đóng</button>' +
        '<div class="desk-toolbar" style="flex-wrap:wrap">' +
          '<button type="button" class="desk-btn sm" id="fb-login-save">Lưu bài đã dán</button>' +
          '<button type="button" class="desk-btn sm primary" id="fb-login-save-extract"' + (fbStudioState.extracting ? ' disabled' : '') + '>' + (fbStudioState.extracting ? 'Đang tạo Skill…' : 'Lưu &amp; rút Style Guide') + '</button>' +
        '</div>' +
      '</div>' +
    '</div>' +
  '</div>';
}

function fbBindLoginModalEvents(v, rerender) {
  const bd = v.querySelector('#fb-login-backdrop');
  if (!bd) return;
  const closeModal = () => { fbStudioState.fbLoginModal = null; rerender(); };
  bd.onclick = e => { if (e.target === bd) closeModal(); };
  const bx = v.querySelector('#fb-login-x'); if (bx) bx.onclick = closeModal;
  const bc = v.querySelector('#fb-login-close'); if (bc) bc.onclick = closeModal;
  const ta = v.querySelector('#fb-login-paste');
  if (ta) ta.oninput = () => { if (fbStudioState.fbLoginModal) fbStudioState.fbLoginModal.paste = ta.value; };
  const onEsc = e => {
    if (e.key === 'Escape' && fbStudioState.fbLoginModal) { closeModal(); }
  };
  document.removeEventListener('keydown', window._fbLoginEsc || (() => {}));
  window._fbLoginEsc = onEsc;
  document.addEventListener('keydown', onEsc);

  const submitPaste = async (andExtract) => {
    const paste = String(ta?.value || fbStudioState.fbLoginModal?.paste || '').trim();
    if (!paste) { fbToast('Hãy copy và dán nội dung bài Facebook vào ô trước.', 'warning'); return; }
    try {
      const sf = fbStudioState.sampleForm;
      const r = await fbApi('samples', 'POST', { format: sf.format, showroomId: sf.showroomId || null, text: paste });
      fbStudioState.fbLoginModal = null;
      fbStudioState.sampleForm.urls = '';
      if (andExtract) {
        fbStudioState.extracting = true; rerender();
        await fbApi('style-guide/extract', 'POST', {});
        fbStudioState.data = await fbApi('state');
        fbToast(`Đã lưu ${r.count} bài mẫu & rút trích Style Guide + SKILL.md.`, 'success');
      } else {
        fbStudioState.data = await fbApi('state');
        fbToast(`Đã lưu ${r.count} bài mẫu từ Facebook.`, 'success');
      }
    } catch (e) { fbToast(e.message, 'error'); }
    finally { fbStudioState.extracting = false; rerender(); }
  };
  const bs = v.querySelector('#fb-login-save'); if (bs) bs.onclick = () => submitPaste(false);
  const bse = v.querySelector('#fb-login-save-extract'); if (bse) bse.onclick = () => submitPaste(true);
}

function fbBindDropdownItems(v, rerender) {
  const dd = v.querySelector('#fb-prod-dd');
  if (!dd) return;
  const closeBtn = dd.querySelector('#fb-dd-close');
  if (closeBtn) closeBtn.onclick = e => {
    e.stopPropagation();
    fbStudioState.productDropdownOpen = false;
    dd.hidden = true;
  };
  dd.querySelectorAll('[data-fb-dd-pick]').forEach(btn => {
    btn.onmousedown = e => { e.preventDefault(); }; // keep focus seamless while picking tags
    btn.onclick = e => {
      e.stopPropagation();
      const id = btn.dataset.fbDdPick;
      fbSyncProductIds();
      const idx = fbStudioState.productIds.indexOf(id);
      if (idx >= 0) fbStudioState.productIds.splice(idx, 1);
      else fbStudioState.productIds.push(id);
      fbStudioState.productId = fbStudioState.productIds[0] || '';
      const first = fbCurrentProduct();
      if (first) {
        fbStudioState.canvas.headline = first.name.toUpperCase();
        if (first.image_url) fbStudioState.canvas.photoSource = 'product';
      }
      // Always close dropdown after picking so user can click again to add more vehicles cleanly.
      fbStudioState.productDropdownOpen = false;
      fbStudioState.productQuery = '';
      fbStudioState.refCheckKey = '';
      rerender();
    };
  });
}

function fbBindEvents(v, rerenderOverride) {
  const rerender = typeof rerenderOverride === 'function' ? rerenderOverride : () => fbRenderStudio(v);
  const redraw = () => fbRenderPosterCanvas(v.querySelector('#fb-poster-canvas'));
  fbBindLoginModalEvents(v, rerender);

  const goSrcKb = v.querySelector('#fb-go-sources-kb');
  if (goSrcKb) goSrcKb.onclick = () => {
    if (typeof deskState === 'object') deskState.knowledgeTab = 'sources';
    if (typeof go === 'function') go('Kho tri thức');
  };
  v.querySelectorAll('[data-fb-go-kb]').forEach(b => b.onclick = () => {
    fbStudioState.managerTab = b.dataset.fbGoKb;
    if (typeof deskState === 'object') deskState.knowledgeTab = 'sources';
    if (typeof go === 'function') go('Kho tri thức');
  });
  v.querySelectorAll('[data-fb-sr]').forEach(b => b.onclick = () => {
    fbStudioState.showroomId = b.dataset.fbSr;
    rerender();
  });
  v.querySelectorAll('[data-fb-pick-prod]').forEach(b => b.onclick = () => {
    const id = b.dataset.fbPickProd;
    fbStudioState.productIds = [id];
    fbStudioState.productId = id;
    rerender();
  });
  const pf = v.querySelector('#fb-prod-filter');
  if (pf) pf.oninput = () => {
    fbStudioState.productQuery = pf.value;
    rerender();
    const n = v.querySelector('#fb-prod-filter');
    if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); }
  };

  v.querySelectorAll('[data-fb-mode]').forEach(b => b.onclick = () => { fbStudioState.viewMode = b.dataset.fbMode; rerender(); });
  v.querySelectorAll('[data-fb-step]').forEach(b => b.onclick = () => { fbStudioState.step = b.dataset.fbStep; fbStudioState.viewMode = 'compose'; rerender(); });
  v.querySelectorAll('[data-fb-mtab]').forEach(b => b.onclick = () => { fbStudioState.managerTab = b.dataset.fbMtab; rerender(); });
  v.querySelectorAll('[data-fb-cat]').forEach(b => b.onclick = () => { fbStudioState.category = b.dataset.fbCat; rerender(); });
  v.querySelectorAll('[data-fb-imode]').forEach(b => b.onclick = () => { fbStudioState.imageMode = b.dataset.fbImode; rerender(); });
  v.querySelectorAll('[data-fb-imgstyle]').forEach(b => b.onclick = () => {
    fbStudioState.imageStyleKey = b.dataset.fbImgstyle;
    fbStudioState.styleLocked = false;
    rerender();
  });
  const lockStyleBtn = v.querySelector('#fb-lock-style');
  if (lockStyleBtn) lockStyleBtn.onclick = () => {
    fbStudioState.styleLocked = true;
    runGenerateBrief();
  };
  const swAi = v.querySelector('#fb-switch-ai');
  if (swAi) swAi.onclick = () => { fbStudioState.imageMode = 'ai'; rerender(); };
  const goBrand = v.querySelector('#fb-go-brand-dna');
  if (goBrand) goBrand.onclick = () => {
    if (typeof deskState === 'object') deskState.knowledgeTab = 'dna';
    if (typeof go === 'function') go('Kho tri thức');
  };

  // Search-only multi-tag dropdown
  const prodQ = v.querySelector('#fb-prod-q');
  const dd = v.querySelector('#fb-prod-dd');
  if (prodQ && dd) {
    const openDd = () => {
      fbStudioState.productDropdownOpen = true;
      dd.innerHTML = fbRenderProductDropdownHtml();
      dd.hidden = false;
      fbBindDropdownItems(v, rerender);
    };
    prodQ.onfocus = openDd;
    prodQ.onclick = openDd;
    prodQ.oninput = () => {
      fbStudioState.productQuery = prodQ.value;
      openDd();
    };
    prodQ.onkeydown = e => {
      if (e.key === 'Escape') { fbStudioState.productDropdownOpen = false; dd.hidden = true; prodQ.blur(); }
    };
    if (fbStudioState.productDropdownOpen) fbBindDropdownItems(v, rerender);
    const onOutside = e => {
      const wrap = v.querySelector('#fb-picker-wrap');
      if (wrap && !wrap.contains(e.target) && fbStudioState.productDropdownOpen) {
        fbStudioState.productDropdownOpen = false;
        const curDd = v.querySelector('#fb-prod-dd');
        if (curDd) curDd.hidden = true;
      }
    };
    document.removeEventListener('click', window._fbOutsideClick || (() => {}));
    window._fbOutsideClick = onOutside;
    document.addEventListener('click', onOutside);
    const onEsc = e => {
      if (e.key === 'Escape' && fbStudioState.productDropdownOpen) {
        fbStudioState.productDropdownOpen = false;
        const curDd = v.querySelector('#fb-prod-dd');
        if (curDd) curDd.hidden = true;
      }
    };
    document.removeEventListener('keydown', window._fbEscClick || (() => {}));
    window._fbEscClick = onEsc;
    document.addEventListener('keydown', onEsc);
  }
  v.querySelectorAll('[data-fb-rm-tag]').forEach(b => b.onclick = () => {
    const id = b.dataset.fbRmTag;
    fbStudioState.productIds = (fbStudioState.productIds || []).filter(x => x !== id);
    fbStudioState.productId = fbStudioState.productIds[0] || '';
    fbStudioState.refCheckKey = '';
    rerender();
  });

  const scanAll = v.querySelector('#fb-scan-all');
  if (scanAll) scanAll.onclick = async () => {
    fbStudioState.scanning = true; rerender();
    try {
      const r = await fbApi('scan-all', 'POST', {});
      fbStudioState.data = await fbApi('state');
      fbToast(`Đã quét ${r.summary.ok}/${r.summary.total} nguồn` + (r.summary.failed ? ` (${r.summary.failed} lỗi).` : '.'), r.summary.failed ? 'warning' : 'success');
    } catch (e) { fbToast(e.message, 'error'); }
    finally { fbStudioState.scanning = false; rerender(); }
  };

  v.querySelectorAll('[data-fb-scan-one]').forEach(b => b.onclick = async () => {
    fbStudioState.scanning = true; rerender();
    try {
      const r = await fbApi('sources/' + encodeURIComponent(b.dataset.fbScanOne) + '/scan', 'POST', {});
      fbStudioState.data = await fbApi('state');
      fbToast(r.stats?.note || `Đã quét xong: ${r.source.label}`, r.stats?.note ? 'info' : 'success');
    } catch (e) { fbToast(e.message, 'error'); }
    finally { fbStudioState.scanning = false; rerender(); }
  });

  v.querySelectorAll('[data-fb-del-src]').forEach(b => b.onclick = async () => {
    if (!confirm('Xóa nguồn này cùng dữ liệu quét của nó?')) return;
    try { await fbApi('sources/' + encodeURIComponent(b.dataset.fbDelSrc), 'DELETE'); fbStudioState.data = await fbApi('state'); fbToast('Đã xóa nguồn.', 'info'); rerender(); }
    catch (e) { fbToast(e.message, 'error'); rerender(); }
  });

  const addSrcForm = v.querySelector('#fb-add-src-form');
  if (addSrcForm) addSrcForm.onsubmit = async e => {
    e.preventDefault();
    fbStudioState.srcForm = { kind: v.querySelector('#fb-src-kind').value, label: v.querySelector('#fb-src-label').value, url: v.querySelector('#fb-src-url').value };
    fbStudioState.scanning = true; rerender();
    try {
      const r = await fbApi('sources', 'POST', fbStudioState.srcForm);
      fbStudioState.data = await fbApi('state');
      fbStudioState.srcForm = { kind: 'wordpress', label: '', url: '' };
      if (r.scanError) fbToast(`Đã thêm nguồn nhưng quét gặp lỗi: ${r.scanError}`, 'warning');
      else fbToast(`Đã thêm & quét xong nguồn "${r.source.label}".`, 'success');
    } catch (err) { fbToast(err.message, 'error'); }
    finally { fbStudioState.scanning = false; rerender(); }
  };

  const syncSampleFormFromDom = () => {
    const fmt = v.querySelector('#fb-smp-fmt');
    const sr = v.querySelector('#fb-smp-sr');
    const urls = v.querySelector('#fb-smp-urls');
    const ta = v.querySelector('#fb-smp-text');
    if (fmt) fbStudioState.sampleForm.format = fmt.value;
    if (sr) fbStudioState.sampleForm.showroomId = sr.value;
    if (urls) fbStudioState.sampleForm.urls = urls.value;
    if (ta) fbStudioState.sampleForm.text = ta.value;
  };
  const savePendingSamples = async () => {
    syncSampleFormFromDom();
    const sf = fbStudioState.sampleForm;
    const hasTextOrFiles = Boolean(String(sf.text || '').trim() || (sf.files && sf.files.length));
    const hasUrls = Boolean(String(sf.urls || '').trim());
    let savedCount = 0;
    const urlNotes = [];
    if (hasTextOrFiles) {
      const r = await fbApi('samples', 'POST', {
        format: sf.format,
        showroomId: sf.showroomId || null,
        text: sf.text || '',
        files: sf.files || [],
      });
      savedCount += r.count || 0;
      fbStudioState.sampleForm.text = '';
      fbStudioState.sampleForm.files = [];
    }
    if (hasUrls) {
      const r = await fbApi('samples/from-url', 'POST', {
        format: sf.format,
        showroomId: sf.showroomId || null,
        urls: sf.urls,
      });
      savedCount += r.count || 0;
      const failed = (r.results || []).filter(x => !x.ok);
      const loginBlocked = failed.filter(x => x.needsLogin);
      if (loginBlocked.length) {
        fbStudioState.fbLoginModal = { items: loginBlocked, paste: '' };
      }
      if (failed.length) urlNotes.push(`${failed.length} link lỗi: ${failed[0].error}`);
      if (r.count > 0 || !failed.length) fbStudioState.sampleForm.urls = '';
      return { savedCount, hasInput: hasTextOrFiles || hasUrls, urlNotes, loginBlockedCount: loginBlocked.length };
    }
    return { savedCount, hasInput: hasTextOrFiles || hasUrls, urlNotes, loginBlockedCount: 0 };
  };

  const smpFile = v.querySelector('#fb-smp-file');
  if (smpFile) smpFile.onchange = async () => {
    syncSampleFormFromDom();
    const list = [...(smpFile.files || [])].slice(0, 20);
    if (!list.length) return;
    const loaded = [];
    for (const f of list) {
      loaded.push({ name: f.name, content: await f.text() });
    }
    fbStudioState.sampleForm.files = loaded;
    fbToast(`Đã nạp ${loaded.length} file. Bấm "Lưu bài mẫu" hoặc "Rút trích Style Guide & tạo Skill".`, 'info');
    rerender();
  };
  const clearFiles = v.querySelector('#fb-clear-files');
  if (clearFiles) clearFiles.onclick = () => { fbStudioState.sampleForm.files = []; rerender(); };
  const smpTextEl = v.querySelector('#fb-smp-text');
  if (smpTextEl) smpTextEl.oninput = () => { fbStudioState.sampleForm.text = smpTextEl.value; };
  const smpUrlsEl = v.querySelector('#fb-smp-urls');
  if (smpUrlsEl) smpUrlsEl.oninput = () => { fbStudioState.sampleForm.urls = smpUrlsEl.value; };

  const smpForm = v.querySelector('#fb-sample-form');
  if (smpForm) smpForm.onsubmit = async e => {
    e.preventDefault();
    try {
      const { savedCount, hasInput, urlNotes, loginBlockedCount } = await savePendingSamples();
      if (!hasInput) { fbToast('Hãy chọn file, dán nội dung hoặc nhập link trước khi lưu.', 'warning'); return; }
      fbStudioState.data = await fbApi('state');
      if (loginBlockedCount > 0) {
        if (savedCount > 0) fbToast(`Đã lưu ${savedCount} bài mẫu. Có ${loginBlockedCount} link FB cần đăng nhập.`, 'warning');
      } else if (savedCount > 0) {
        fbToast(`Đã lưu ${savedCount} bài mẫu.` + (urlNotes.length ? ' ' + urlNotes[0] : ''), urlNotes.length ? 'warning' : 'success');
      } else {
        fbToast(urlNotes[0] || 'Không lưu được bài mẫu nào.', 'warning');
      }
      rerender();
    } catch (err) { fbToast(err.message, 'error'); }
  };
  v.querySelectorAll('[data-fb-del-sample]').forEach(b => b.onclick = async () => {
    try { await fbApi('samples/' + encodeURIComponent(b.dataset.fbDelSample), 'DELETE'); fbStudioState.data = await fbApi('state'); fbToast('Đã xóa bài mẫu.', 'info'); rerender(); }
    catch (e) { fbToast(e.message, 'error'); rerender(); }
  });
  const extSg = v.querySelector('#fb-extract-sg');
  if (extSg) extSg.onclick = async () => {
    syncSampleFormFromDom();
    fbStudioState.extracting = true; rerender();
    try {
      const { savedCount, urlNotes, loginBlockedCount } = await savePendingSamples();
      if (loginBlockedCount > 0 && savedCount === 0 && !(fbStudioState.data?.samples?.length)) {
        fbStudioState.extracting = false; rerender();
        return;
      }
      await fbApi('style-guide/extract', 'POST', {});
      fbStudioState.data = await fbApi('state');
      const note = (savedCount ? `Đã nhập thêm ${savedCount} mẫu & ` : 'Đã ') + 'rút trích Style Guide + lưu SKILL.md.';
      fbToast(urlNotes.length ? `${note} (${urlNotes[0]})` : note, urlNotes.length ? 'warning' : 'success');
    } catch (e) { fbToast(e.message, 'error'); }
    finally { fbStudioState.extracting = false; rerender(); }
  };
  const copySkill = v.querySelector('#fb-copy-skill');
  if (copySkill) copySkill.onclick = async () => {
    const md = fbStudioState.data?.styleGuide?.skillMarkdown || '';
    try { await navigator.clipboard.writeText(md); fbToast('Đã sao chép SKILL.md.', 'success'); }
    catch { fbToast('Trình duyệt chặn sao chép.', 'error'); }
  };
  const dlSkill = v.querySelector('#fb-dl-skill');
  if (dlSkill) dlSkill.onclick = () => {
    const md = fbStudioState.data?.styleGuide?.skillMarkdown || '';
    if (!md) return;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([md], { type: 'text/markdown;charset=utf-8' }));
    a.download = 'SKILL.md';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    fbToast('Đã tải file SKILL.md.', 'success');
  };

  v.querySelectorAll('[data-fb-edit-sr]').forEach(b => b.onclick = () => {
    const sr = (fbStudioState.data?.showrooms || []).find(x => x.id === b.dataset.fbEditSr);
    if (!sr) return;
    fbStudioState.showroomForm = { id: sr.id, name: sr.name, region: sr.region, address: sr.address || '', hotline: sr.hotline || '', zalo: sr.zalo || '', page_url: sr.page_url || '', hashtags: sr.hashtags || '' };
    rerender();
  });
  const srCancel = v.querySelector('#fb-sr-cancel');
  if (srCancel) srCancel.onclick = () => { fbStudioState.showroomForm = { id: '', name: '', region: 'Hà Nội', address: '', hotline: '', zalo: '', page_url: '', hashtags: '' }; rerender(); };
  v.querySelectorAll('[data-fb-del-sr]').forEach(b => b.onclick = async () => {
    if (!confirm('Xóa showroom này?')) return;
    try { await fbApi('showrooms/' + encodeURIComponent(b.dataset.fbDelSr), 'DELETE'); fbStudioState.data = await fbApi('state'); if (fbStudioState.showroomId === b.dataset.fbDelSr) fbStudioState.showroomId = fbStudioState.data.showrooms[0]?.id || ''; fbToast('Đã xóa showroom.', 'info'); rerender(); }
    catch (e) { fbToast(e.message, 'error'); rerender(); }
  });
  const srForm = v.querySelector('#fb-sr-form');
  if (srForm) srForm.onsubmit = async e => {
    e.preventDefault();
    try {
      const saved = await fbApi('showrooms', 'POST', { id: fbStudioState.showroomForm.id || undefined, name: v.querySelector('#fb-sr-name').value, region: v.querySelector('#fb-sr-region').value, address: v.querySelector('#fb-sr-addr').value, hotline: v.querySelector('#fb-sr-hotline').value, zalo: v.querySelector('#fb-sr-zalo').value, page_url: v.querySelector('#fb-sr-url').value, hashtags: v.querySelector('#fb-sr-tags').value });
      fbStudioState.data = await fbApi('state'); fbStudioState.showroomId = saved.id;
      fbStudioState.showroomForm = { id: '', name: '', region: 'Hà Nội', address: '', hotline: '', zalo: '', page_url: '', hashtags: '' };
      fbToast('Đã lưu thông tin showroom.', 'success'); rerender();
    } catch (err) { fbToast(err.message, 'error'); rerender(); }
  };

  const srSel = v.querySelector('#fb-showroom');
  if (srSel) srSel.onchange = () => { fbStudioState.showroomId = srSel.value; rerender(); };
  const bindVal = (sel, obj, key) => { const elx = v.querySelector(sel); if (elx) elx.oninput = () => { obj[key] = elx.value; }; };
  bindVal('#fb-custom-prod', fbStudioState, 'customProduct');
  bindVal('#fb-topic', fbStudioState, 'topic');
  bindVal('#fb-offer', fbStudioState, 'confirmedOffer');
  bindVal('#fb-channel', fbStudioState, 'channel');
  bindVal('#fb-length', fbStudioState, 'length');
  bindVal('#fb-audience', fbStudioState, 'audience');
  bindVal('#fb-notes', fbStudioState, 'extraNotes');
  bindVal('#fb-ai-prompt', fbStudioState, 'aiPrompt');

  v.querySelectorAll('[data-fb-cf]').forEach(inp => {
    inp.oninput = () => {
      fbStudioState.catFields = fbStudioState.catFields || {};
      fbStudioState.catFields[inp.dataset.fbCf] = inp.value;
    };
  });

  const runGeneratePosts = async () => {
    fbStudioState.generating = true; fbStudioState.savedArticle = null; fbStudioState.step = 'write'; fbStudioState.productDropdownOpen = false; rerender();
    try {
      const r = await fbApi('generate', 'POST', {
        showroomId: fbStudioState.showroomId,
        category: fbStudioState.category,
        productId: fbStudioState.productIds[0] || undefined,
        productIds: fbStudioState.productIds.length ? fbStudioState.productIds : undefined,
        customProduct: fbStudioState.customProduct || undefined,
        topic: fbStudioState.topic,
        categoryDetails: fbBuildCategoryDetails(),
        confirmedOffer: fbStudioState.confirmedOffer,
        channel: fbStudioState.channel,
        length: fbStudioState.length,
        audience: fbStudioState.audience,
        extraNotes: fbStudioState.extraNotes,
      });
      fbStudioState.result = r; fbStudioState.resultFingerprint = fbInputFingerprint(); fbStudioState.variantIdx = 0;
      fbToast('Đã tạo 3 phương án bài viết. Chọn bài ưng ý rồi sang Bước 3.', 'success');
    } catch (e) { fbToast(e.message, 'error'); }
    finally { fbStudioState.generating = false; rerender(); }
  };

  const genBtn = v.querySelector('#fb-generate');
  if (genBtn) genBtn.onclick = runGeneratePosts;
  const regenStale = v.querySelector('#fb-regen-stale');
  if (regenStale) regenStale.onclick = runGeneratePosts;
  const nextWriteBtn = v.querySelector('#fb-next-write');
  if (nextWriteBtn) nextWriteBtn.onclick = () => {
    const hasExisting = Boolean(fbStudioState.result?.variants?.length);
    const hasInput = Boolean(fbStudioState.productIds?.length || fbStudioState.customProduct?.trim() || fbStudioState.topic?.trim());
    if (!hasExisting && hasInput && !fbStudioState.generating) {
      runGeneratePosts();
    } else {
      fbStudioState.step = 'write';
      rerender();
    }
  };

  const runGenerateBrief = async () => {
    const vr = fbStudioState.result?.variants?.[fbStudioState.variantIdx];
    const pickedStyle = FB_IMAGE_STYLES.find(s => s.key === (fbStudioState.imageStyleKey || 'poster')) || FB_IMAGE_STYLES[0];
    fbStudioState.briefing = true; rerender();
    try {
      const r = await fbApi('generate-brief', 'POST', {
        showroomId: fbStudioState.showroomId,
        category: fbStudioState.category,
        productId: fbStudioState.productIds[0] || undefined,
        productIds: fbStudioState.productIds.length ? fbStudioState.productIds : undefined,
        customProduct: fbStudioState.customProduct || undefined,
        topic: `[Kiểu ảnh: ${pickedStyle.label} — ${pickedStyle.layoutSpec || pickedStyle.desc}] ${fbStudioState.topic || ''}`.trim(),
        articleTitle: vr?.headline || '',
        articleBody: vr?.body || '',
        ratio: fbStudioState.canvas.ratio,
        uploadedDataUrl: fbStudioState.canvas.uploadedDataUrl || '',
        uploadedDataUrls: (fbStudioState.canvas.uploadedDataUrls || []).map(x => x.dataUrl),
      });
      const br = r.imageBrief;
      fbStudioState.imageBrief = br;
      if (br) {
        fbStudioState.canvas.template = br.template || fbStudioState.canvas.template;
        // Brief recommends the most suitable ratio flexibly; user can adjust before generating the image.
        if (br.ratio && ['4:5', '1:1', '4:3', '9:16'].includes(br.ratio)) fbStudioState.canvas.ratio = br.ratio;
        fbStudioState.canvas.headline = br.headline || fbStudioState.canvas.headline;
        fbStudioState.canvas.subline = br.subline || fbStudioState.canvas.subline;
        fbStudioState.canvas.handwritingLine = br.handwritingLine || '';
        if (br.benefits?.length) fbStudioState.canvas.benefits = br.benefits.join('\n');
        if (br.promptWithText) { fbStudioState.aiPrompt = br.promptWithText; fbStudioState.briefMode = 'withText'; }
      }
      fbToast(br?.artDirection ? `Đã tạo Brief ảnh: ${br.artDirection}` : 'Đã tạo Brief ảnh sáng tạo.', 'success');
    } catch (e) { fbToast(e.message, 'error'); }
    finally { fbStudioState.briefing = false; rerender(); }
  };

  const genBriefBtn = v.querySelector('#fb-gen-brief');
  if (genBriefBtn) genBriefBtn.onclick = runGenerateBrief;
  const nextImageBtn = v.querySelector('#fb-next-image');
  if (nextImageBtn) nextImageBtn.onclick = () => {
    fbStudioState.step = 'image';
    fbStudioState.styleLocked = Boolean(fbStudioState.styleLocked);
    rerender();
  };

  v.querySelectorAll('[data-fb-vidx]').forEach(b => b.onclick = () => { fbStudioState.variantIdx = Number(b.dataset.fbVidx); rerender(); });
  const editTitle = v.querySelector('#fb-edit-title');
  const draftBody = v.querySelector('#fb-draft-body');
  const normLine = s => String(s || '').trim().replace(/\s+/g, ' ').toLowerCase();
  if (editTitle && draftBody) {
    // Remember if line 0 starts as the headline so clearing & retyping (or fill()) still keeps body synced
    const initLines = String(draftBody.value || '').split('\n');
    const initIdx = initLines.findIndex(ln => ln.trim());
    const initMatch = initIdx >= 0 && normLine(initLines[initIdx]) === normLine(editTitle.value);
    editTitle.dataset.hookLineIdx = initMatch ? String(initIdx) : '';
  }
  if (editTitle) editTitle.oninput = () => {
    const vr = fbStudioState.result?.variants?.[fbStudioState.variantIdx];
    if (!vr) return;
    const next = editTitle.value;
    vr.headline = next;
    if (draftBody && editTitle.dataset.hookLineIdx !== '') {
      const idx = Number(editTitle.dataset.hookLineIdx);
      const lines = String(draftBody.value || '').split('\n');
      if (idx >= 0 && idx < lines.length) {
        lines[idx] = next.trim();
        const synced = lines.join('\n');
        draftBody.value = synced;
        vr.body = synced;
        const cc = v.querySelector('#fb-char-count');
        if (cc) cc.textContent = synced.length + ' ký tự';
        const prevEl = v.querySelector('#fb-preview-body');
        if (prevEl) prevEl.textContent = synced;
      }
    }
  };
  if (draftBody) draftBody.oninput = () => {
    const vr = fbStudioState.result?.variants?.[fbStudioState.variantIdx];
    if (vr) {
      vr.body = draftBody.value;
      const lines = draftBody.value.split('\n');
      const idx = lines.findIndex(ln => ln.trim());
      const firstLine = idx >= 0 ? lines[idx].trim() : '';
      if (editTitle && editTitle.dataset.hookLineIdx !== '' && firstLine && firstLine.length <= 240 && document.activeElement !== editTitle) {
        vr.headline = firstLine;
        editTitle.value = firstLine;
        editTitle.dataset.hookLineIdx = String(idx);
      }
    }
    const cc = v.querySelector('#fb-char-count');
    if (cc) cc.textContent = draftBody.value.length + ' ký tự';
    const prev = v.querySelector('#fb-preview-body');
    if (prev) prev.textContent = draftBody.value;
  };
  v.querySelectorAll('[data-fb-alt]').forEach(b => b.onclick = () => { const vr = fbStudioState.result?.variants?.[fbStudioState.variantIdx]; const h = vr?.altHeadlines?.[Number(b.dataset.fbAlt)]; if (!vr || !h) return; const lines = vr.body.split('\n'); lines[0] = h; vr.body = lines.join('\n'); vr.headline = h; rerender(); });
  const copyPost = v.querySelector('#fb-copy-post');
  if (copyPost) copyPost.onclick = async () => { try { await navigator.clipboard.writeText(fbStudioState.result?.variants?.[fbStudioState.variantIdx]?.body || ''); fbToast('Đã sao chép bài viết.', 'success'); } catch { fbToast('Trình duyệt chặn sao chép.', 'error'); } };
  const dlTxt = v.querySelector('#fb-dl-txt');
  if (dlTxt) dlTxt.onclick = () => { const txt = fbStudioState.result?.variants?.[fbStudioState.variantIdx]?.body || ''; const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([txt], { type: 'text/plain;charset=utf-8' })); a.download = 'topcom-facebook-post.txt'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1500); fbToast('Đã tải file .txt.', 'success'); };
  const runSaveArticle = async () => {
    const vr = fbStudioState.result?.variants?.[fbStudioState.variantIdx];
    if (!vr) { fbToast('Chưa có nội dung bài viết để lưu.', 'warning'); return; }
    fbStudioState.savingDraft = true;
    fbStudioState.step = 'review';
    rerender();
    try {
      const title = (vr.headline || fbStudioState.topic || fbCurrentProduct()?.name || 'Bài viết Facebook').slice(0, 200);
      const imgFile = (fbStudioState.aiImage?.file && fbStudioState.attachAiImage !== false) ? fbStudioState.aiImage.file : null;
      if (fbStudioState.editingArticle?.id) {
        const eid = fbStudioState.editingArticle.id;
        const r = await api('content/' + encodeURIComponent(eid), {
          action: 'edit',
          title,
          body: vr.body,
          updatedAt: fbStudioState.editingArticle.updatedAt,
          imageFile: imgFile || undefined,
        });
        fbStudioState.editingArticle.updatedAt = r.updatedAt || fbStudioState.editingArticle.updatedAt;
        fbStudioState.savedArticle = { id: eid, title };
        if (typeof api === 'function') data = await api('dashboard').catch(() => data);
        fbToast('Đã cập nhật bài viết đã lưu.', 'success');
      } else {
        fbStudioState.savedArticle = await fbApi('save-draft', 'POST', { title, body: vr.body, showroomId: fbStudioState.showroomId, category: fbStudioState.category, imageFile: imgFile });
        if (typeof api === 'function') data = await api('dashboard').catch(() => data);
        fbToast(imgFile ? 'Đã lưu bài viết kèm ảnh AI.' : 'Đã lưu bài viết vào danh sách.', 'success');
      }
    } catch (e) { fbToast(e.message, 'error'); }
    finally { fbStudioState.savingDraft = false; rerender(); }
  };
  const saveDraft = v.querySelector('#fb-save-draft');
  if (saveDraft) saveDraft.onclick = runSaveArticle;
  const step4Save = v.querySelector('#fb-step4-save');
  if (step4Save) step4Save.onclick = () => { if (!fbStudioState.savingDraft) runSaveArticle(); };
  const saveAsNew = v.querySelector('#fb-save-as-new');
  if (saveAsNew) saveAsNew.onclick = () => { fbStudioState.editingArticle = null; fbStudioState.savedArticle = null; fbToast('Chuyển sang lưu thành bài viết mới.', 'info'); rerender(); };
  const attachPostChk = v.querySelector('#fb-attach-ai-post');
  if (attachPostChk) attachPostChk.onchange = () => { fbStudioState.attachAiImage = attachPostChk.checked; };
  const openSaved = v.querySelector('#fb-open-saved');
  if (openSaved && fbStudioState.savedArticle?.id) openSaved.onclick = () => openContent(fbStudioState.savedArticle.id);
  const resetTop = v.querySelector('#fb-reset-top');
  if (resetTop) resetTop.onclick = () => {
    const hasUnsaved = (Boolean(fbStudioState.result?.variants?.length) || Boolean(fbStudioState.aiImage)) && !fbStudioState.savedArticle;
    if (hasUnsaved && !confirm('Bài đang soạn chưa lưu. Bạn chắc chắn muốn tạo bài mới và bỏ bản nháp này?')) return;
    window.fbResetComposerState();
    fbToast('Đã làm mới Studio để soạn bài mới.', 'info');
    rerender();
  };
  const newPost = v.querySelector('#fb-new-post');
  if (newPost) newPost.onclick = () => {
    window.fbResetComposerState();
    rerender();
  };

  const bindCanvas = (sel, key) => { const elx = v.querySelector(sel); if (!elx) return; const sync = () => { fbStudioState.canvas[key] = elx.value; if (key === 'ratio') { const rb = v.querySelector('#fb-ratio-badge'); if (rb) rb.textContent = { '4:5': 'DỌC 4:5', '1:1': 'VUÔNG 1:1', '4:3': 'NGANG 4:3', '9:16': 'DỌC 9:16' }[elx.value] || elx.value; } redraw(); }; elx.oninput = sync; elx.onchange = sync; };
  bindCanvas('#fb-cv-tpl', 'template');
  bindCanvas('#fb-cv-ratio', 'ratio');
  bindCanvas('#fb-cv-hand', 'handwritingLine');
  bindCanvas('#fb-cv-head', 'headline');
  bindCanvas('#fb-cv-sub', 'subline');
  bindCanvas('#fb-cv-ben', 'benefits');
  v.querySelectorAll('[data-fb-psrc]').forEach(b => b.onclick = () => { fbStudioState.canvas.photoSource = b.dataset.fbPsrc; rerender(); });
  const cvUpload = v.querySelector('#fb-cv-upload');
  if (cvUpload) cvUpload.onchange = () => { const f = cvUpload.files?.[0]; if (!f) return; const reader = new FileReader(); reader.onload = () => { fbStudioState.canvas.uploadedDataUrl = String(reader.result || ''); fbStudioState.canvas.photoSource = 'upload'; fbToast('Đã tải ảnh gốc lên để dựng/tham chiếu.', 'success'); rerender(); }; reader.readAsDataURL(f); };
  const dlPng = v.querySelector('#fb-dl-png');
  if (dlPng) dlPng.onclick = () => { const c = v.querySelector('#fb-poster-canvas'); if (!c) return; try { const a = document.createElement('a'); a.href = c.toDataURL('image/png'); a.download = `topcom-${fbStudioState.canvas.template}-${fbStudioState.canvas.style}-${fbStudioState.canvas.ratio.replace(':', 'x')}.png`; a.click(); fbToast('Đã xuất ảnh PNG.', 'success'); } catch { fbToast('Không xuất được PNG do ảnh nguồn chặn CORS.', 'error'); } };
  const useCanvasBtn = v.querySelector('#fb-use-canvas-img');
  if (useCanvasBtn) useCanvasBtn.onclick = async () => {
    const c = v.querySelector('#fb-poster-canvas');
    if (!c) return;
    let dataUrl = '';
    try { dataUrl = c.toDataURL('image/png'); }
    catch { fbToast('Không xuất được ảnh Canvas (ảnh nguồn chặn CORS).', 'error'); return; }
    useCanvasBtn.disabled = true;
    try {
      const r = await fetch('/api/seo/save-image', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ dataUrl }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw Error(j.error || ('HTTP ' + r.status));
      fbStudioState.aiImage = { file: j.file, url: j.url, referenceCount: 0, references: ['Ảnh dựng Canvas'] };
      fbStudioState.attachAiImage = true;
      fbToast('Đã đính kèm ảnh Canvas vào bài — sang Bước 4 để lưu.', 'success');
      rerender();
    } catch (e) { fbToast(e.message, 'error'); }
    finally { useCanvasBtn.disabled = false; }
  };

  // Free-form AI image bindings
  const useBrief = v.querySelector('#fb-use-brief');
  if (useBrief) useBrief.onclick = () => { fbStudioState.briefMode = 'withText'; fbStudioState.aiPrompt = (fbStudioState.imageBrief || fbStudioState.result?.imageBrief)?.promptWithText || ''; fbStudioState.imageMode = 'ai'; fbToast('Đã chọn mô tả có chữ (poster).', 'info'); rerender(); };
  const useBriefNoText = v.querySelector('#fb-use-brief-notext');
  if (useBriefNoText) useBriefNoText.onclick = () => { fbStudioState.briefMode = 'noText'; fbStudioState.aiPrompt = (fbStudioState.imageBrief || fbStudioState.result?.imageBrief)?.promptNoText || ''; fbStudioState.imageMode = 'ai'; fbToast('Đã chọn mô tả không chữ (ảnh sạch).', 'info'); rerender(); };
  v.querySelectorAll('[data-fb-aichip]').forEach(b => b.onclick = () => {
    const ch = b.dataset.fbAichip;
    fbStudioState.aiPrompt = fbStudioState.aiPrompt.trim() ? fbStudioState.aiPrompt.trim() + ', ' + ch : ch;
    rerender();
  });
  const incSr = v.querySelector('#fb-ai-inc-sr');
  if (incSr) incSr.onchange = () => { fbStudioState.aiIncludeShowroom = incSr.checked; };
  const useRef = v.querySelector('#fb-ai-use-ref');
  if (useRef) useRef.onchange = () => { fbStudioState.aiUseReference = useRef.checked; };
  const aiRefUpload = v.querySelector('#fb-ai-ref-upload');
  if (aiRefUpload) aiRefUpload.onchange = async () => {
    const files = [...(aiRefUpload.files || [])];
    if (!files.length) return;
    if (!Array.isArray(fbStudioState.canvas.uploadedDataUrls)) fbStudioState.canvas.uploadedDataUrls = [];
    let added = 0;
    for (const f of files) {
      if (fbStudioState.canvas.uploadedDataUrls.length >= 6) break;
      const dataUrl = await new Promise(resolve => {
        const rd = new FileReader();
        rd.onload = () => resolve(String(rd.result || ''));
        rd.onerror = () => resolve('');
        rd.readAsDataURL(f);
      });
      if (!dataUrl) continue;
      fbStudioState.canvas.uploadedDataUrls.push({ name: f.name, dataUrl });
      added++;
    }
    fbStudioState.canvas.uploadedDataUrl = fbStudioState.canvas.uploadedDataUrls[0]?.dataUrl || '';
    fbStudioState.canvas.photoSource = 'upload';
    fbStudioState.aiUseReference = true;
    fbToast(`Đã thêm ${added} ảnh tham chiếu (${fbStudioState.canvas.uploadedDataUrls.length}/6 ảnh).`, 'success');
    rerender();
  };
  v.querySelectorAll('[data-fb-rm-upload]').forEach(b => b.onclick = () => {
    const idx = Number(b.dataset.fbRmUpload);
    if (Array.isArray(fbStudioState.canvas.uploadedDataUrls)) {
      fbStudioState.canvas.uploadedDataUrls.splice(idx, 1);
      fbStudioState.canvas.uploadedDataUrl = fbStudioState.canvas.uploadedDataUrls[0]?.dataUrl || '';
    }
    rerender();
  });
  const aiFbEl = v.querySelector('#fb-ai-feedback');
  if (aiFbEl) aiFbEl.oninput = () => { fbStudioState.aiFeedback = aiFbEl.value; };
  v.querySelectorAll('[data-fb-fbchip]').forEach(b => b.onclick = () => {
    const ch = b.dataset.fbFbchip;
    fbStudioState.aiFeedback = fbStudioState.aiFeedback.trim() ? fbStudioState.aiFeedback.trim() + '; ' + ch : ch;
    rerender();
  });
  const regenFb = v.querySelector('#fb-regen-feedback');
  if (regenFb) regenFb.onclick = async () => {
    const fb = String(fbStudioState.aiFeedback || '').trim();
    if (!fb) { fbToast('Hãy nhập góp ý cần sửa trên ảnh trước.', 'warning'); return; }
    const prevFile = fbStudioState.aiImage?.file || '';
    const sr = fbCurrentShowroom();
    const prods = fbSelectedProducts();
    const srCtx = fbStudioState.aiIncludeShowroom && sr ? `\nShowroom: ${sr.name}, ${sr.address}${sr.hotline ? ', Hotline ' + sr.hotline : ''}.` : '';
    const prodCtx = prods.length ? `\nXe cần giữ chính xác: ${prods.map(p => p.name).join(', ')}.` : '';
    fbStudioState.aiImaging = true; rerender();
    try {
      const img = await fbApi('generate-image', 'POST', {
        prompt: (fbStudioState.aiPrompt || 'Giữ nguyên bố cục ảnh trước đó.') + prodCtx + srCtx,
        title: fbStudioState.canvas.headline,
        ratio: fbStudioState.canvas.ratio,
        productIds: fbStudioState.productIds,
        uploadedDataUrl: fbStudioState.canvas.uploadedDataUrl || '',
        uploadedDataUrls: (fbStudioState.canvas.uploadedDataUrls || []).map(x => x.dataUrl),
        useReference: fbStudioState.aiUseReference,
        category: fbStudioState.category,
        previousImageFile: prevFile,
        feedback: fb,
      });
      fbStudioState.aiImage = img;
      fbStudioState.attachAiImage = true;
      fbStudioState.aiFeedback = '';
      fbToast('Đã chỉnh sửa ảnh AI theo góp ý.', 'success');
    } catch (e) { fbToast(e.message, 'error'); }
    finally { fbStudioState.aiImaging = false; rerender(); }
  };

  const dsFile = v.querySelector('#fb-ds-file');
  if (dsFile) dsFile.onchange = async () => {
    const list = [...(dsFile.files || [])].slice(0, 20);
    dsFile.value = '';
    if (!list.length) return;
    fbStudioState.uploadingDesign = true; rerender();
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
          const res = await fbApi('design-samples', 'POST', { name: f.name, dataUrl });
          if (res?.duplicate || res?.skipped) dup++;
          else ok++;
        }
        catch (e) { lastErr = e.message; }
      }
      fbStudioState.data = await fbApi('state');
      const dupNote = dup ? ` (bỏ qua ${dup} ảnh trùng)` : '';
      if (ok > 0) fbToast(`Đã tải lên ${ok} ảnh thiết kế mẫu${dupNote}.` + (lastErr ? ' ' + lastErr : ''), (lastErr || dup) ? 'warning' : 'success');
      else if (dup > 0) fbToast(`Tất cả ${dup} ảnh đã tồn tại, bỏ qua trùng.`, 'info');
      else fbToast(lastErr || 'Không tải lên được ảnh nào.', 'error');
    } finally { fbStudioState.uploadingDesign = false; rerender(); }
  };
  v.querySelectorAll('[data-fb-del-ds]').forEach(b => b.onclick = async () => {
    try { await fbApi('design-samples/' + encodeURIComponent(b.dataset.fbDelDs), 'DELETE'); fbStudioState.data = await fbApi('state'); fbToast('Đã xóa ảnh mẫu thiết kế.', 'info'); rerender(); }
    catch (e) { fbToast(e.message, 'error'); rerender(); }
  });
  const extDs = v.querySelector('#fb-extract-ds');
  if (extDs) extDs.onclick = async () => {
    fbStudioState.extractingDesign = true; rerender();
    try {
      await fbApi('design-style/extract', 'POST', {});
      fbStudioState.data = await fbApi('state');
      fbToast('Đã rút trích Style Thiết kế & lưu SKILL.md.', 'success');
    } catch (e) { fbToast(e.message, 'error'); }
    finally { fbStudioState.extractingDesign = false; rerender(); }
  };
  const copyDskill = v.querySelector('#fb-copy-dskill');
  if (copyDskill) copyDskill.onclick = async () => {
    try { await navigator.clipboard.writeText(fbStudioState.data?.designStyle?.skillMarkdown || ''); fbToast('Đã sao chép SKILL.md thiết kế.', 'success'); }
    catch { fbToast('Trình duyệt chặn sao chép.', 'error'); }
  };
  const dlDskill = v.querySelector('#fb-dl-dskill');
  if (dlDskill) dlDskill.onclick = () => {
    const md = fbStudioState.data?.designStyle?.skillMarkdown || '';
    if (!md) return;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([md], { type: 'text/markdown;charset=utf-8' }));
    a.download = 'SKILL-design.md';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    fbToast('Đã tải file SKILL-design.md.', 'success');
  };

  const genAiImg = v.querySelector('#fb-gen-ai-img');
  if (genAiImg) genAiImg.onclick = async () => {
    const custom = fbStudioState.aiPrompt.trim();
    if (!custom) { fbToast('Anh nhập mô tả ảnh muốn tạo trước nhé.', 'warning'); return; }
    const sr = fbCurrentShowroom();
    const prods = fbSelectedProducts();
    const srCtx = fbStudioState.aiIncludeShowroom && sr ? `\nShowroom: ${sr.name}, ${sr.address}${sr.hotline ? ', Hotline ' + sr.hotline : ''}.` : '';
    const prodCtx = prods.length ? `\nXe cần giữ chính xác: ${prods.map(p => p.name).join(', ')}.` : '';
    fbStudioState.aiImaging = true; rerender();
    try {
      const img = await fbApi('generate-image', 'POST', {
        prompt: custom + prodCtx + srCtx,
        title: fbStudioState.canvas.headline,
        ratio: fbStudioState.canvas.ratio,
        productIds: fbStudioState.productIds,
        uploadedDataUrl: fbStudioState.canvas.uploadedDataUrl || '',
        uploadedDataUrls: (fbStudioState.canvas.uploadedDataUrls || []).map(x => x.dataUrl),
        useReference: fbStudioState.aiUseReference,
        category: fbStudioState.category,
      });
      fbStudioState.aiImage = img;
      fbStudioState.attachAiImage = true;
      fbToast(img.referenceCount ? `Đã tạo ảnh AI (tham chiếu ${img.referenceCount} ảnh gốc).` : 'Đã tạo ảnh AI bằng Codex.', 'success');
    } catch (e) { fbToast(e.message, 'error'); }
    finally { fbStudioState.aiImaging = false; rerender(); }
  };
  const attachChk = v.querySelector('#fb-attach-ai');
  if (attachChk) attachChk.onchange = () => { fbStudioState.attachAiImage = attachChk.checked; };

  v.querySelectorAll('[data-fb-copy-text]').forEach(b => b.onclick = async () => {
    const br = fbStudioState.imageBrief || fbStudioState.result?.imageBrief;
    const txt = b.dataset.fbCopyText === 'withText' ? (br?.promptWithText || '') : (br?.promptNoText || '');
    try { await navigator.clipboard.writeText(txt); fbToast('Đã sao chép prompt ảnh.', 'success'); }
    catch { fbToast('Không sao chép được prompt.', 'error'); }
  });
}

function deskFacebookStudio(v) {
  if (!fbStudioState.loaded && !fbStudioState.loading) {
    v.innerHTML = '<div class="desk"><div class="desk-note">Đang tải Viết bài Facebook…</div></div>';
    fbLoadState(v);
    return;
  }
  fbRenderStudio(v);
}

window.fbResetComposerState = function() {
  fbStudioState.productId = '';
  fbStudioState.productIds = [];
  fbStudioState.productQuery = '';
  fbStudioState.productDropdownOpen = false;
  fbStudioState.customProduct = '';
  fbStudioState.topic = '';
  fbStudioState.confirmedOffer = '';
  fbStudioState.audience = '';
  fbStudioState.extraNotes = '';
  fbStudioState.catFields = {};
  fbStudioState.result = null;
  fbStudioState.resultFingerprint = '';
  fbStudioState.imageBrief = null;
  fbStudioState.briefMode = 'withText';
  fbStudioState.variantIdx = 0;
  fbStudioState.savedArticle = null;
  fbStudioState.editingArticle = null;
  fbStudioState.generating = false;
  fbStudioState.briefing = false;
  fbStudioState.aiImaging = false;
  fbStudioState.savingDraft = false;
  fbStudioState.aiPrompt = '';
  fbStudioState.aiFeedback = '';
  fbStudioState.aiImage = null;
  fbStudioState.attachAiImage = false;
  fbStudioState.imageMode = 'ai';
  fbStudioState.refChecking = false;
  fbStudioState.refCheckKey = '';
  fbStudioState.refCheckMap = {};
  fbStudioState.canvas.headline = 'PHONG CÁCH Ý TẠI SHOWROOM TOPCOM';
  fbStudioState.canvas.subline = 'Piaggio · Vespa chính hãng';
  fbStudioState.canvas.handwritingLine = 'Bộ sưu tập mới';
  fbStudioState.canvas.benefits = 'Tư vấn trực tiếp theo nhu cầu\nHỗ trợ hẹn xem xe & lái thử';
  fbStudioState.canvas.photoSource = 'product';
  fbStudioState.canvas.uploadedDataUrl = '';
  fbStudioState.canvas.uploadedDataUrls = [];
  fbStudioState.viewMode = 'compose';
  fbStudioState.step = 'content';
};

window.fbOpenInStudio = function(article) {
  if (!article?.id) return;
  window.fbResetComposerState();
  const title = String(article.title || '').trim();
  const body = String(article.body || '');
  fbStudioState.editingArticle = { id: article.id, updatedAt: article.updatedAt || '' };
  fbStudioState.savedArticle = { id: article.id, title };
  fbStudioState.topic = title;
  fbStudioState.result = {
    variants: [{ angle: 'Bài đã lưu', headline: title, body, hashtags: '', altHeadlines: [], warnings: [] }],
    imageBrief: null,
    model: 'Đã lưu',
  };
  fbStudioState.aiImage = article.imageFile
    ? { file: article.imageFile, url: '/images/' + encodeURIComponent(article.imageFile) }
    : null;
  fbStudioState.attachAiImage = Boolean(article.imageFile);
  fbStudioState.step = 'write';
  if (title) fbStudioState.canvas.headline = title.slice(0, 90);
  if (typeof go === 'function') go('Viết bài Facebook');
};
