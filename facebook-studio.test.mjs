import test from 'node:test';
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { existsSync, mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  createFacebookStudio,
  assertSafeExternalUrl,
  checkCompliance,
  parseSampleImportText,
} from './facebook-studio.mjs';

function makeFixture({ fetcher, runTextEngine, generateImageFn } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'topcom-fb-test-'));
  mkdirSync(join(dir, 'data/snapshot'), { recursive: true });
  mkdirSync(join(dir, 'data/images'), { recursive: true });

  const local = new DatabaseSync(join(dir, 'data/leader.db'));
  local.exec('CREATE TABLE IF NOT EXISTS usage(id TEXT PRIMARY KEY, session TEXT, model TEXT, input INTEGER, output INTEGER, cached INTEGER, at TEXT);');

  const sourcePath = join(dir, 'data/snapshot/topcom.db');
  const sdb = new DatabaseSync(sourcePath);
  sdb.exec(`
    CREATE TABLE content_item (
      id TEXT PRIMARY KEY, biz_id TEXT NOT NULL, goal_id TEXT, task_id TEXT, agent_key TEXT NOT NULL, kind TEXT NOT NULL,
      channel TEXT, title TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL, variant_of TEXT, scheduled_at TEXT,
      review_score_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, asset_id TEXT
    );
    CREATE TABLE dna_profile (
      id TEXT PRIMARY KEY, biz_id TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL,
      data TEXT NOT NULL, created_by TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    CREATE TABLE knowledge_doc (
      id TEXT PRIMARY KEY, biz_id TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL,
      tags TEXT NOT NULL DEFAULT '[]', body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'processed',
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
  `);
  const now = new Date().toISOString();
  sdb.prepare('INSERT INTO dna_profile(id,biz_id,version,status,data,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)')
    .run('dna-1', 'topcom', 1, 'active', JSON.stringify({ company: { brand: 'TOPCOM', website: '' }, positioning: '', products: [] }), 'test', now, now);
  sdb.prepare('INSERT INTO knowledge_doc(id,biz_id,title,kind,source,tags,body,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)')
    .run('manual-doc-1', 'topcom', 'Ghi chú thủ công', 'note', 'manual', '[]', 'Giữ nguyên không ghi đè', 'processed', now, now);
  sdb.close();

  const studio = createFacebookStudio({
    local,
    sourcePath,
    writable: true,
    dir,
    getLocalConnection: () => null,
    runTextEngine: runTextEngine || (async () => ({ text: '{}', model: 'mock', usage: { input_tokens: 10, output_tokens: 20 } })),
    cliModel: 'mock-cli',
    fetcher: fetcher || (async () => new Response('not found', { status: 404 })),
    generateImageFn,
  });

  return {
    dir,
    local,
    sourcePath,
    studio,
    cleanup() {
      local.close();
      rmSync(dir, { recursive: true, force: true });
    },
  };
}

test('1. khởi tạo schema và seed sẵn 2 showroom TOPCOM + 1 nguồn Facebook Tây Sơn', () => {
  const f = makeFixture();
  try {
    const st = f.studio.getState();
    assert.equal(st.showrooms.length, 2);
    assert.ok(st.showrooms.some(s => s.id === 'topcom-tayson' && s.hotline === '093 453 51 88'));
    assert.ok(st.showrooms.some(s => s.id === 'topcom-leduan' && s.hotline === '1900.88.68.68'));
    assert.equal(st.sources.length, 1);
    assert.equal(st.sources[0].url, 'https://www.facebook.com/piaggio.topcom.tayson');
    assert.equal(st.sources[0].status, 'pending');
    assert.equal(st.categories.length, 8);
    assert.ok(st.categories.some(c => c.key === 'lai_thu'));
  } finally { f.cleanup(); }
});

test('2. SSRF guard chặn URL không an toàn và cho phép HTTPS công khai', () => {
  assert.throws(() => assertSafeExternalUrl('file:///etc/passwd'));
  assert.throws(() => assertSafeExternalUrl('http://169.254.169.254/latest/meta-data/'));
  assert.throws(() => assertSafeExternalUrl('https://169.254.169.254/latest/meta-data/'));
  assert.throws(() => assertSafeExternalUrl('https://192.168.1.5/admin'));
  assert.throws(() => assertSafeExternalUrl('https://10.0.0.1/wp-json'));
  assert.throws(() => assertSafeExternalUrl('http://topcom.com.vn'));
  const ok = assertSafeExternalUrl('https://topcom.com.vn/san-pham');
  assert.equal(ok.hostname, 'topcom.com.vn');
});

test('3. addSource WordPress tự quét WooCommerce/pages/posts, bảo vệ showroom locked và DNA đã nhập tay', async () => {
  const mockFetch = async url => {
    const u = String(url);
    if (u.endsWith('/wp-json')) return new Response(JSON.stringify({ name: 'TOPCOM Official', description: 'Đại lý Piaggio Vespa hàng đầu' }), { status: 200, headers: { 'Content-Type': 'application/json' } });
    if (u.includes('/wc/store/v1/products')) {
      return new Response(JSON.stringify([{
        id: 11,
        name: 'Vespa Sprint S 125',
        permalink: 'https://topcom.example/san-pham/vespa-sprint-s-125',
        short_description: '<p>Thiết kế thể thao Ý thanh lịch</p>',
        categories: [{ name: 'Vespa' }],
        prices: { price: '85000000', currency_minor_unit: 0, currency_symbol: '₫' },
        images: [{ src: 'https://cdn.topcom.example/sprint-s.png' }],
      }]), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    if (u.includes('/wp/v2/pages')) {
      return new Response(JSON.stringify([{
        id: 21,
        title: { rendered: 'Giới thiệu TOPCOM' },
        link: 'https://topcom.example/gioi-thieu',
        excerpt: { rendered: '<p>Hệ thống showroom Piaggio Vespa chính hãng tại Hà Nội và Sài Gòn.</p>' },
      }]), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    if (u.includes('/wp/v2/posts')) {
      return new Response(JSON.stringify([{
        id: 31,
        title: { rendered: 'Kinh nghiệm bảo dưỡng Vespa mùa mưa' },
        link: 'https://topcom.example/bao-duong-mua-mua',
        excerpt: { rendered: '<p>Kiểm tra phanh, lốp và bugi định kỳ.</p>' },
      }]), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    return new Response('{}', { status: 404 });
  };

  const f = makeFixture({ fetcher: mockFetch });
  try {
    const out = await f.studio.addSource({ kind: 'wordpress', label: 'Web TOPCOM', url: 'https://topcom.example' });
    assert.equal(out.source.status, 'active');
    assert.equal(out.scan.stats.products, 1);
    assert.equal(out.scan.stats.pages, 1);
    assert.equal(out.scan.stats.posts, 1);

    const st = f.studio.getState();
    assert.equal(st.counts.products, 1);
    const prod = st.catalog.find(c => c.kind === 'product');
    assert.equal(prod.brand, 'Vespa');
    assert.equal(prod.image_url, 'https://cdn.topcom.example/sprint-s.png');

    // Verify locked showrooms are untouched
    assert.equal(st.showrooms.find(s => s.id === 'topcom-tayson').hotline, '093 453 51 88');

    // Verify knowledge_doc & empty DNA enrichment without clobbering manual docs
    const sdb = new DatabaseSync(f.sourcePath, { readOnly: true });
    assert.ok(sdb.prepare("SELECT 1 FROM knowledge_doc WHERE id='manual-doc-1'").get());
    assert.ok(sdb.prepare("SELECT count(*) n FROM knowledge_doc WHERE source='wp_scan'").get().n >= 1);
    const dna = JSON.parse(sdb.prepare("SELECT data FROM dna_profile WHERE id='dna-1'").get().data);
    assert.equal(dna.company.website, 'https://topcom.example');
    assert.equal(dna.products.length, 1);
    sdb.close();
  } finally { f.cleanup(); }
});

test('4. quét Facebook Page công khai trả trạng thái partial trung thực và không bịa bài viết', async () => {
  const html = `<html><head>
    <title>Piaggio Topcom Tây Sơn | Facebook</title>
    <meta property="og:title" content="Piaggio Topcom Tây Sơn">
    <meta property="og:description" content="Đại lý Vespa Piaggio chính hãng tại 310 Tây Sơn, Hà Nội. Hotline 093 453 51 88.">
  </head><body>Log in or sign up for Facebook</body></html>`;
  const f = makeFixture({ fetcher: async () => new Response(html, { status: 200, headers: { 'Content-Type': 'text/html' } }) });
  try {
    const res = await f.studio.scanSource('src-fb-tayson');
    assert.equal(res.source.status, 'partial');
    assert.equal(res.stats.publicTitle, 'Piaggio Topcom Tây Sơn');
    assert.match(res.stats.note, /Meta API/);
    assert.equal(f.studio.getState().samples.filter(s => s.origin === 'public_scan').length, 1);
  } finally { f.cleanup(); }
});

test('5. importSamples (paste 1 bài giữ nguyên dấu ---- & CSV) và rút trích Style Guide', async () => {
  const f = makeFixture({
    runTextEngine: async () => ({
      text: JSON.stringify({
        summary: 'Năng động, ngắn gọn, thiên về phong cách Ý & ưu đãi rõ ràng.',
        tone: 'Thân thiện, trực diện',
        hookPatterns: ['Câu hỏi gợi tò mò', 'Tiêu đề IN HOA'],
        emojiStyle: 'Tiết chế 2-4 emoji mỗi bài',
        structure: ['Hook', '3 điểm nhấn', 'CTA inbox'],
        ctaPatterns: ['Nhắn tin ngay'],
        hashtagPatterns: ['#PiaggioVN', '#Vespa'],
        doRules: ['Nêu rõ showroom'],
        dontRules: ['Không bịa giá'],
      }),
      model: 'mock-cli',
      usage: { input_tokens: 100, output_tokens: 80 },
    }),
  });
  try {
    const pasted = parseSampleImportText('KHÁCH NHÀ TOPCOM – MUA 1 XE ĐÃ VUI\nĐiều thú vị nhất khi đồng hành cùng khách hàng Vespa.\n------------------------------\nTOPCOM - Đại lý ủy quyền chính thức');
    assert.equal(pasted.length, 1);
    assert.match(pasted[0].body, /TOPCOM - Đại lý ủy quyền/);

    const csv = 'title,body\n"Noel","Đón lễ hội cùng Vespa chính hãng tại showroom 310 Tây Sơn ngay cuối tuần."\n"Bảo dưỡng","Kiểm tra định kỳ giúp xe Piaggio vận hành êm ái và bền bỉ hơn mỗi ngày."';
    const imported = f.studio.importSamples({ text: csv, format: 'promo', showroomId: 'topcom-tayson' });
    assert.equal(imported.count, 2);

    const guide = await f.studio.extractStyleGuide();
    assert.equal(guide.samplesCount, 2);
    assert.match(guide.summary, /phong cách Ý/);
    assert.ok(f.studio.getState().styleGuide);
  } finally { f.cleanup(); }
});

test('6. generateFacebookPack trả 3 góc khác nhau + footer showroom chuẩn + compliance cảnh báo giá chưa xác nhận', async () => {
  const f = makeFixture({
    runTextEngine: async () => ({
      text: JSON.stringify({
        variants: [
          { angle: 'Trực diện & Bán hàng', headline: 'SPRINT S 125 — CHẤT RIÊNG Ý', body: 'Trải nghiệm ngay Vespa Sprint S 125 với giảm 5 triệu hôm nay.', hashtags: '#Vespa', altHeadlines: ['Alt 1', 'Alt 2'] },
          { angle: 'Cảm xúc & Phong cách Ý', headline: 'CHẤT Ý TRÊN TỪNG GÓC PHỐ', body: 'Từng đường nét thanh lịch đồng hành cùng nhịp sống năng động của bạn.', hashtags: '#Vespa', altHeadlines: ['Alt A', 'Alt B'] },
          { angle: 'Tương tác & Mời showroom / Reels', headline: 'HOOK 3S: BẠN CHỌN MÀU NÀO?', body: 'Ghé showroom xem trực tiếp bảng màu mới và lái thử cuối tuần này.', hashtags: '#Vespa', altHeadlines: ['Alt X', 'Alt Y'] },
        ],
        imageBrief: {
          artDirection: 'Editorial Milan Night Gallery',
          template: 'product',
          ratio: '4:5',
          headline: 'VESPA SPRINT S 125',
          subline: 'Piaggio Topcom Tây Sơn',
          handwritingLine: 'Phong cách Ý',
          benefits: ['Chính hãng 100%', 'Hẹn lái thử'],
          promptWithText: 'Poster prompt with text',
          promptNoText: 'Poster prompt no text',
        },
      }),
      model: 'mock-cli',
      usage: { input_tokens: 150, output_tokens: 220 },
    }),
  });
  try {
    const out = await f.studio.generateFacebookPack({
      showroomId: 'topcom-tayson',
      category: 'ban_xe',
      customProduct: 'Vespa Sprint S 125',
      topic: 'Mời xem xe cuối tuần',
      confirmedOffer: '',
    });
    assert.equal(out.variants.length, 3);
    assert.ok(out.variants[0].body.includes('093 453 51 88'));
    assert.ok(out.variants[0].body.includes('310 Tây Sơn'));
    assert.equal(out.variants[0].warnings.length, 1);
    assert.equal(out.variants[1].warnings.length, 0);
    assert.equal(out.imageBrief, null);

    // When confirmedOffer includes "5 triệu", compliance passes cleanly.
    const checked = checkCompliance(out.variants, 'Giảm 5 triệu đến hết tháng', null);
    assert.equal(checked[0].warnings.length, 0);
  } finally { f.cleanup(); }
});

test('7. saveDraft lưu bài Facebook + ảnh đính kèm vào topcom.db', () => {
  const f = makeFixture();
  try {
    const fakeImg = '11111111-1111-4111-8111-111111111111.png';
    writeFileSync(join(f.dir, 'data/images', fakeImg), Buffer.from([137, 80, 78, 71]));
    const saved = f.studio.saveDraft({
      title: 'Bài Facebook thử nghiệm',
      body: 'Nội dung bài viết đầy đủ',
      showroomId: 'topcom-tayson',
      category: 'ban_xe',
      imageFile: fakeImg,
    });
    const sdb = new DatabaseSync(f.sourcePath, { readOnly: true });
    const row = sdb.prepare('SELECT kind,channel,status,title FROM content_item WHERE id=?').get(saved.id);
    assert.equal(row.kind, 'facebook_post');
    assert.equal(row.channel, 'facebook');
    assert.equal(row.status, 'draft');
    const imgRow = sdb.prepare('SELECT file FROM manual_image WHERE article=?').get(saved.id);
    assert.equal(imgRow.file, fakeImg);
    sdb.close();
  } finally { f.cleanup(); }
});

test('8. fetchProxiedCatalogImage chỉ cho phép ảnh nằm trong fb_catalog', async () => {
  const pngBytes = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const f = makeFixture({
    fetcher: async url => {
      const u = String(url);
      if (u.endsWith('/wp-json')) return new Response(JSON.stringify({ name: 'TOPCOM' }), { status: 200 });
      if (u.includes('/wc/store/v1/products')) {
        return new Response(JSON.stringify([{
          id: 1,
          name: 'Vespa GTS',
          permalink: 'https://topcom.example/gts',
          images: [{ src: 'https://cdn.topcom.example/gts.png' }],
        }]), { status: 200 });
      }
      if (u === 'https://cdn.topcom.example/gts.png') {
        return new Response(pngBytes, { status: 200, headers: { 'Content-Type': 'image/png' } });
      }
      return new Response('', { status: 404 });
    },
  });
  try {
    await assert.rejects(() => f.studio.fetchProxiedCatalogImage('https://evil.example/a.png'), /danh mục/);
    await f.studio.addSource({ kind: 'wordpress', label: 'WP', url: 'https://topcom.example' });
    const proxied = await f.studio.fetchProxiedCatalogImage('https://cdn.topcom.example/gts.png');
    assert.equal(proxied.contentType, 'image/png');
    assert.equal(proxied.buffer.length, pngBytes.length);
  } finally { f.cleanup(); }
});

test('9. quét phân trang toàn bộ sản phẩm WooCommerce (chỉ lưu info & link ảnh, không tải file ảnh)', async () => {
  const mkProducts = (start, count) => Array.from({ length: count }, (_, idx) => {
    const id = start + idx;
    return {
      id,
      name: `Vespa Model ${id}`,
      permalink: `https://topcom.example/xe/${id}`,
      short_description: `<p>Mô tả xe ${id}</p>`,
      categories: [{ name: 'Vespa' }],
      prices: { price: '80000000', currency_minor_unit: 0, currency_symbol: '₫' },
      images: [{ src: `https://cdn.topcom.example/xe-${id}.jpg` }],
    };
  });
  const f = makeFixture({
    fetcher: async url => {
      const u = String(url);
      if (u.endsWith('/wp-json')) return new Response(JSON.stringify({ name: 'TOPCOM Full' }), { status: 200 });
      if (u.includes('/wc/store/v1/products') && u.includes('&page=1')) {
        return new Response(JSON.stringify(mkProducts(1, 100)), { status: 200, headers: { 'X-WP-TotalPages': '2', 'Content-Type': 'application/json' } });
      }
      if (u.includes('/wc/store/v1/products') && u.includes('&page=2')) {
        return new Response(JSON.stringify(mkProducts(101, 25)), { status: 200, headers: { 'X-WP-TotalPages': '2', 'Content-Type': 'application/json' } });
      }
      return new Response('[]', { status: 200 });
    },
  });
  try {
    const out = await f.studio.addSource({ kind: 'wordpress', label: 'Full Catalog', url: 'https://topcom.example' });
    assert.equal(out.scan.stats.products, 125);
    const st = f.studio.getState();
    assert.equal(st.counts.products, 125);
    assert.equal(st.catalog.filter(x => x.kind === 'product' && x.image_url.startsWith('https://cdn.topcom.example/')).length, 125);
    const { readdirSync } = await import('node:fs');
    assert.equal(readdirSync(join(f.dir, 'data/images')).length, 0);
  } finally { f.cleanup(); }
});

test('10. tự động nhận WordPress đã kết nối và quét thẳng WooCommerce v3 REST API khi /wp-json timeout', async () => {
  const seenAuth = [];
  const f = makeFixture({
    fetcher: async (url, opts) => {
      const u = String(url);
      seenAuth.push(opts?.headers?.authorization || '');
      if (u.endsWith('/wp-json')) throw Error('timeout');
      if (u.includes('/wc/v3/products')) {
        return new Response(JSON.stringify([{
          id: 99,
          name: 'Vespa Primavera 125',
          permalink: 'https://wp.example/vespa-primavera-125',
          short_description: '<p>Dòng xe thanh lịch</p>',
          categories: [{ name: 'Vespa' }],
          price: '77800000',
          images: [{ src: 'https://wp.example/uploads/primavera.webp' }],
        }]), { status: 200, headers: { 'Content-Type': 'application/json', 'X-WP-TotalPages': '1' } });
      }
      return new Response('[]', { status: 200, headers: { 'Content-Type': 'application/json' } });
    },
  });
  try {
    // Re-create studio with a connected wordpress record
    const studio2 = createFacebookStudio({
      local: f.local,
      sourcePath: f.sourcePath,
      writable: true,
      dir: f.dir,
      getLocalConnection: p => p === 'wordpress' ? { status: 'active', secret: { site_url: 'https://wp.example', username: 'u', app_password: 'p' }, meta: { user: 'u' } } : null,
      runTextEngine: async () => ({ text: '{}', model: 'mock', usage: {} }),
      fetcher: async (url, opts) => {
        const u = String(url);
        if (opts?.headers?.authorization) seenAuth.push(opts.headers.authorization);
        if (u.endsWith('/wp-json')) throw Error('timeout');
        if (u.includes('/wc/v3/products')) {
          return new Response(JSON.stringify([{
            id: 99,
            name: 'Vespa Primavera 125',
            permalink: 'https://wp.example/vespa-primavera-125',
            short_description: '<p>Dòng xe thanh lịch</p>',
            categories: [{ name: 'Vespa' }],
            price: '77800000',
            images: [{ src: 'https://wp.example/uploads/primavera.webp' }],
          }]), { status: 200, headers: { 'Content-Type': 'application/json', 'X-WP-TotalPages': '1' } });
        }
        return new Response('[]', { status: 200, headers: { 'Content-Type': 'application/json' } });
      },
    });
    const stBefore = studio2.getState();
    assert.ok(stBefore.sources.some(s => s.id === 'src-wp-connected'));
    const scanRes = await studio2.scanSource('src-wp-connected');
    assert.equal(scanRes.stats.products, 1);
    assert.ok(seenAuth.some(h => h.startsWith('Basic ')));
    const prod = studio2.getState().catalog.find(c => c.kind === 'product');
    assert.equal(prod.name, 'Vespa Primavera 125');
    assert.match(prod.price_text, /77\.800\.000/);
    assert.equal(prod.image_url, 'https://wp.example/uploads/primavera.webp');
  } finally { f.cleanup(); }
});

test('11. parseAgyQuotaPayload và parseCodexQuotaPayload đọc đúng hạn mức', async () => {
  const { parseAgyQuotaPayload, parseCodexQuotaPayload } = await import('./quota.mjs');
  const agy = parseAgyQuotaPayload(JSON.stringify({
    command: {
      data: {
        groups: [
          { name: 'Gemini Models', buckets: [{ id: 'g-5h', window: '5h', remaining_fraction: 0.62, reset_time: new Date(Date.now() + 3600000).toISOString() }, { id: 'g-w', window: 'weekly', remaining_fraction: 0.41, reset_time: new Date(Date.now() + 86400000).toISOString() }] },
          { name: 'Claude and GPT models', buckets: [{ id: 'c-w', window: 'weekly', remaining_fraction: 1 }] },
        ],
      },
    },
  }));
  assert.equal(agy.available, true);
  assert.equal(agy.fiveHour.remainingPercent, 62);
  assert.equal(agy.weekly.remainingPercent, 41);

  const cdx = parseCodexQuotaPayload({
    plan_type: 'plus',
    rate_limit: {
      primary_window: { used_percent: 25, reset_after_seconds: 6500, limit_window_seconds: 18000 },
      secondary_window: { used_percent: 10, reset_after_seconds: 500000, limit_window_seconds: 604800 },
    },
  });
  assert.equal(cdx.available, true);
  assert.equal(cdx.plan, 'plus');
  assert.equal(cdx.fiveHour.remainingPercent, 75);
  assert.equal(cdx.weekly.remainingPercent, 90);
});

test('12. generateFacebookPack hỗ trợ chọn nhiều xe dạng tag (productIds) và editorial layout', async () => {
  let seenPrompt = '';
  const f = makeFixture({
    runTextEngine: async msgs => {
      seenPrompt = msgs.map(m => m.content).join('\n');
      return {
        text: JSON.stringify({
          variants: [
            { angle: 'Trực diện & Bán hàng', headline: 'SO SÁNH 2 MẪU VESPA', body: 'Chọn Vespa Sprint hoặc Vespa Primavera tùy phong cách.', hashtags: '#Vespa', altHeadlines: ['A', 'B'] },
            { angle: 'Cảm xúc & Phong cách Ý', headline: 'HAI CÁ TÍNH MỘT CHẤT Ý', body: 'Mỗi dòng xe mang một dấu ấn riêng trên phố.', hashtags: '#Vespa', altHeadlines: ['C', 'D'] },
            { angle: 'Tương tác & Mời showroom / Reels', headline: 'BẠN CHỌN SPRINT HAY PRIMAVERA?', body: 'Ghé showroom xem trực tiếp cả 2 mẫu xe cuối tuần này.', hashtags: '#Vespa', altHeadlines: ['E', 'F'] },
          ],
          imageBrief: { template: 'editorial', ratio: '4:5', headline: 'SPRINT & PRIMAVERA', subline: 'TOPCOM', benefits: ['Chính hãng'], promptWithText: 'p1', promptNoText: 'p2' },
        }),
        model: 'mock',
        usage: { input_tokens: 10, output_tokens: 20 },
      };
    },
  });
  try {
    f.local.prepare('INSERT INTO fb_catalog(id,source_id,kind,name,brand,category,price_text,summary,url,image_url,raw_json,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)')
      .run('p1', 'src-1', 'product', 'Vespa Sprint 125', 'Vespa', 'Vespa', '81.000.000 ₫', '', 'https://topcom.example/p1', 'https://topcom.example/p1.jpg', '{}', new Date().toISOString());
    f.local.prepare('INSERT INTO fb_catalog(id,source_id,kind,name,brand,category,price_text,summary,url,image_url,raw_json,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)')
      .run('p2', 'src-1', 'product', 'Vespa Primavera 125', 'Vespa', 'Vespa', '77.800.000 ₫', '', 'https://topcom.example/p2', 'https://topcom.example/p2.jpg', '{}', new Date().toISOString());
    const out = await f.studio.generateFacebookPack({
      showroomId: 'topcom-tayson',
      category: 'ban_xe',
      productIds: ['p1', 'p2'],
      topic: 'So sánh 2 mẫu xe',
    });
    assert.equal(out.products.length, 2);
    assert.match(seenPrompt, /Vespa Sprint 125/);
    assert.match(seenPrompt, /Vespa Primavera 125/);
    assert.equal(out.imageBrief, null);
  } finally { f.cleanup(); }
});

test('17. generateImageBrief tạo concept artDirection & 2 prompt riêng ở Bước 3 từ bài viết đã chọn', async () => {
  let seenBriefPrompt = '';
  const f = makeFixture({
    runTextEngine: async msgs => {
      seenBriefPrompt = msgs.map(m => m.content).join('\n');
      return {
        text: JSON.stringify({
          artDirection: 'Brutalist Concrete Night Gallery',
          template: 'editorial',
          ratio: '4:5',
          headline: 'VESPA 946 EMPORIO ARMANI',
          subline: 'Topcom 231 Lê Duẩn',
          handwritingLine: 'Phiên bản giới hạn',
          benefits: ['Thiết kế Ý', 'Xem xe tại showroom'],
          promptWithText: 'Poster tạp chí với headline góc trên trái, xe đặt trong gallery bê tông ban đêm.',
          promptNoText: 'Góc chụp thấp trên mặt đường ướt phản chiếu ánh đèn showroom, không chữ.',
        }),
        model: 'mock',
        usage: { input: 80, output: 110 },
      };
    },
  });
  try {
    const out = await f.studio.generateImageBrief({
      showroomId: 'topcom-leduan',
      category: 'ban_xe',
      customProduct: 'Vespa 946 Emporio Armani',
      articleTitle: 'VESPA 946 EMPORIO ARMANI',
      articleBody: 'Sắc đen mờ đầy mê hoặc dành cho nhà sưu tầm tại 231 Lê Duẩn.',
      ratio: '4:5',
    });
    assert.match(seenBriefPrompt, /Sắc đen mờ đầy mê hoặc/);
    assert.equal(out.imageBrief.artDirection, 'Brutalist Concrete Night Gallery');
    assert.equal(out.imageBrief.template, 'editorial');
    assert.match(out.imageBrief.promptWithText, /gallery bê tông/);
    assert.match(out.imageBrief.promptNoText, /không chữ/);
  } finally { f.cleanup(); }
});

test('18. checkProductImages, categoryDetails & feedback sửa ảnh từ previousImageFile', async () => {
  const { existsSync } = await import('node:fs');
  let seenGenPrompt = '';
  let seenImagesCount = 0;
  let seenTextPrompt = '';
  const pngBytes = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const f = makeFixture({
    fetcher: async url => {
      const u = String(url);
      if (u === 'https://cdn.topcom.example/ok.png') return new Response(pngBytes, { status: 200, headers: { 'Content-Type': 'image/png' } });
      if (u === 'https://cdn.topcom.example/bad.png') return new Response('missing', { status: 404 });
      return new Response('', { status: 404 });
    },
    runTextEngine: async msgs => {
      seenTextPrompt = msgs.map(m => m.content).join('\n');
      return {
        text: JSON.stringify({
          variants: [
            { angle: '1', headline: 'H1', body: 'Bài cảm ơn anh Minh 1', hashtags: '#TOPCOM', altHeadlines: ['a'] },
            { angle: '2', headline: 'H2', body: 'Bài cảm ơn anh Minh 2', hashtags: '#TOPCOM', altHeadlines: ['b'] },
            { angle: '3', headline: 'H3', body: 'Bài cảm ơn anh Minh 3', hashtags: '#TOPCOM', altHeadlines: ['c'] },
          ],
        }),
        model: 'mock',
        usage: { input: 10, output: 10 },
      };
    },
    generateImageFn: async opts => {
      seenGenPrompt = opts.prompt;
      seenImagesCount = Array.isArray(opts.images) ? opts.images.length : 0;
      return { model: 'codex-image', usage: { input: 5, output: 10 } };
    },
  });
  try {
    const now = new Date().toISOString();
    f.local.prepare('INSERT INTO fb_catalog(id,source_id,kind,name,brand,category,price_text,summary,url,image_url,raw_json,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)')
      .run('p-ok', 'src-1', 'product', 'Xe OK', 'Vespa', 'Vespa', '', '', 'https://topcom.example/ok', 'https://cdn.topcom.example/ok.png', '{}', now);
    f.local.prepare('INSERT INTO fb_catalog(id,source_id,kind,name,brand,category,price_text,summary,url,image_url,raw_json,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)')
      .run('p-bad', 'src-1', 'product', 'Xe Bad', 'Vespa', 'Vespa', '', '', 'https://topcom.example/bad', 'https://cdn.topcom.example/bad.png', '{}', now);

    const chk = await f.studio.checkProductImages({ productIds: ['p-ok', 'p-bad'] });
    assert.equal(chk.items.length, 2);
    assert.equal(chk.items.find(x => x.id === 'p-ok').ok, true);
    assert.equal(chk.items.find(x => x.id === 'p-bad').ok, false);

    await f.studio.generateFacebookPack({
      showroomId: 'topcom-leduan',
      category: 'ban_giao',
      customProduct: 'Vespa Sprint',
      topic: 'Lễ bàn giao 3 xe đỏ',
      categoryDetails: { 'Tên khách hàng / Gia đình': 'Anh Minh & gia đình' },
    });
    assert.match(seenTextPrompt, /Anh Minh & gia đình/);

    const prevId = '22222222-2222-4222-8222-222222222222.png';
    writeFileSync(join(f.dir, 'data/images', prevId), pngBytes);
    const out = await f.studio.generateAiImage({
      prompt: 'Poster showroom',
      ratio: '4:5',
      productIds: ['p-ok'],
      previousImageFile: prevId,
      feedback: 'Sửa lại chữ hotline sáng hơn',
    });
    assert.equal(seenImagesCount, 2);
    assert.match(seenGenPrompt, /CHỈNH SỬA THEO GÓP Ý/);
    assert.match(seenGenPrompt, /Sửa lại chữ hotline sáng hơn/);
    assert.equal(existsSync(join(f.dir, 'data/images', prevId)), true);
    assert.ok(out.referenceCount >= 2);
  } finally { f.cleanup(); }
});

test('19. uploadDesignSample, extractDesignStyle tạo Skill thiết kế & generateAiImage khóa chặt tỷ lệ ngang 4:3', async () => {
  const { existsSync } = await import('node:fs');
  let seenDesignImgs = [];
  let seenImgOpts = null;
  const pngBytes = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const f = makeFixture({
    runTextEngine: async (_msgs, _sig, _model, opts) => {
      seenDesignImgs = opts?.images || [];
      return {
        text: JSON.stringify({
          summary: 'Phong cách sạch sáng hiện đại với xanh hoàng gia TOPCOM và nhấn đỏ.',
          colorPalette: ['#0b4ea2', '#ffffff', '#d92332'],
          lightingMood: 'Ánh sáng ban ngày tự nhiên, trong trẻo',
          composition: ['Sản phẩm đặt giữa hoặc lệch 1/3', 'Nhiều khoảng thở sáng'],
          typographyStyle: 'Sans-serif đậm hiện đại, căn trái rõ ràng',
          backgroundStyle: 'Nền trắng xám sạch sẽ, mảng khối xanh tối giản',
          graphicElements: ['Badge góc bo tròn', 'Đường kẻ mảnh đỏ'],
          doRules: ['Giữ độ tương phản cao, sáng rõ'],
          dontRules: ['Không tự ngả sang tông vàng tối'],
        }),
        model: 'mock',
        usage: { input: 90, output: 120 },
      };
    },
    generateImageFn: async opts => {
      seenImgOpts = opts;
      return { model: 'codex-image', usage: { input: 10, output: 20 } };
    },
  });
  try {
    const up = f.studio.uploadDesignSample({
      name: 'poster-mau-1.png',
      dataUrl: 'data:image/png;base64,' + pngBytes.toString('base64'),
    });
    assert.ok(up.url.startsWith('/design-samples/'));
    const style = await f.studio.extractDesignStyle();
    assert.equal(seenDesignImgs.length, 1);
    assert.equal(style.skillName, 'topcom-design-style');
    assert.equal(existsSync(join(f.dir, 'data/skills/topcom-design-style/SKILL.md')), true);
    assert.match(style.skillMarkdown, /#0b4ea2/);

    await f.studio.generateAiImage({
      prompt: 'Thiết kế banner ngang 4:3 cho showroom',
      ratio: '4:3',
      useReference: false,
    });
    assert.match(seenImgOpts.system, /LANDSCAPE horizontal wide 4:3/);
    assert.match(seenImgOpts.prompt, /KHÓA TỶ LỆ & HƯỚNG ẢNH BẮT BUỘC: NGANG 4:3/);
    assert.match(seenImgOpts.prompt, /STYLE THIẾT KẾ ĐÃ HỌC/);
    assert.match(seenImgOpts.prompt, /#0b4ea2/);

    // Verify long prompts (> 1500 chars) are no longer truncated mid-sentence.
    const longPrompt = 'A'.repeat(1800) + ' KẾT_THÚC_ĐẦY_ĐỦ';
    await f.studio.generateAiImage({ prompt: longPrompt, ratio: '4:5', useReference: false });
    assert.match(seenImgOpts.prompt, /KẾT_THÚC_ĐẦY_ĐỦ/);

    // Verify multiple uploaded reference photos + real-people rule for ban_giao + anti-stall rule.
    const d1 = 'data:image/png;base64,' + pngBytes.toString('base64');
    const d2 = 'data:image/jpeg;base64,' + Buffer.from([255, 216, 255, 224, 0, 16]).toString('base64');
    const multiOut = await f.studio.generateAiImage({
      prompt: 'Chỉnh sửa ảnh lễ bàn giao xe cho khách hàng',
      ratio: '4:5',
      category: 'ban_giao',
      uploadedDataUrls: [d1, d2],
      useReference: true,
    });
    assert.equal(multiOut.referenceCount, 2);
    assert.match(seenImgOpts.prompt, /QUY TẮC ẢNH CÓ CON NGƯỜI/);
    assert.match(seenImgOpts.prompt, /TUYỆT ĐỐI KHÔNG dừng lại/);
  } finally { f.cleanup(); }
});

test('20. Brand Profile DNA (logo/hotline/zalo/email/address), scanBrandLogoFromUrl, auto-attach logo & multi-color Brief', async () => {
  const pngBytes = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13]);
  let briefSeenImages = 0;
  let briefSeenPrompt = '';
  let imgSeenOpts = null;
  const f = makeFixture({
    fetcher: async url => {
      const u = String(url);
      if (u.endsWith('/wp-json')) return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
      if (u === 'https://topcom.example/' || u === 'https://topcom.example') {
        return new Response('<html><body><img class="custom-logo" src="/assets/topcom-logo.png"></body></html>', { status: 200, headers: { 'Content-Type': 'text/html' } });
      }
      if (u === 'https://topcom.example/assets/topcom-logo.png') {
        return new Response(pngBytes, { status: 200, headers: { 'Content-Type': 'image/png' } });
      }
      return new Response('', { status: 404 });
    },
    runTextEngine: async (msgs, _sig, _m, opts) => {
      briefSeenImages = (opts?.images || []).length;
      briefSeenPrompt = msgs.map(m => m.content).join('\n');
      return {
        text: JSON.stringify({
          artDirection: 'Color Vibe Dual Showcase',
          template: 'product',
          ratio: '1:1',
          headline: 'MŨ VESPA COLOR VIBE',
          subline: 'TOPCOM',
          handwritingLine: '',
          benefits: ['Cam sọc xanh & Xanh navy'],
          promptWithText: 'Đặt cả 2 mũ cạnh nhau kèm 2 chấm màu cụ thể.',
          promptNoText: 'Góc chụp 2 mũ không chữ.',
        }),
        model: 'mock',
        usage: { input: 20, output: 30 },
      };
    },
    generateImageFn: async opts => {
      imgSeenOpts = opts;
      return { model: 'codex-image', usage: { input: 10, output: 20 } };
    },
  });
  try {
    const savedBp = f.studio.saveBrandProfile({
      brand: 'TOPCOM',
      slogan: 'Đại lý ủy quyền Piaggio & Vespa',
      hotline: '1900 88 68 68',
      zalo: '098 935 6699',
      email: 'info@topcom.example',
      address: '231 Lê Duẩn, Hà Nội',
      website: 'https://topcom.example',
      fanpage: 'https://www.facebook.com/piaggio.topcom.tayson',
    });
    assert.equal(savedBp.hotline, '1900 88 68 68');
    assert.equal(savedBp.zalo, '098 935 6699');
    assert.equal(savedBp.email, 'info@topcom.example');
    assert.equal(savedBp.address, '231 Lê Duẩn, Hà Nội');

    const scanned = await f.studio.scanBrandLogoFromUrl({ url: 'https://topcom.example' });
    assert.equal(scanned.profile.logoFile, 'logo.png');
    assert.equal(scanned.profile.logoIsRaster, true);

    const d1 = 'data:image/png;base64,' + pngBytes.toString('base64');
    const d2 = 'data:image/jpeg;base64,' + Buffer.from([255, 216, 255, 224, 0, 16]).toString('base64');
    await f.studio.generateImageBrief({
      category: 'phu_kien',
      customProduct: 'Mũ Vespa Color Vibe',
      uploadedDataUrls: [d1, d2],
    });
    assert.equal(briefSeenImages, 2);
    assert.match(briefSeenPrompt, /chấm màu \(color swatch dots\)/);

    const imgOut = await f.studio.generateAiImage({
      prompt: 'Poster 2 mũ 2 màu',
      ratio: '1:1',
      uploadedDataUrls: [d1, d2],
      useReference: true,
    });
    // 2 uploaded product photos + 1 auto-attached brand logo = 3 image refs!
    assert.equal(imgOut.referenceCount, 3);
    assert.match(imgSeenOpts.prompt, /QUY TẮC LOGO CHÍNH HÃNG/);
    assert.match(imgSeenOpts.prompt, /QUY TẮC SẢN PHẨM NHIỀU ẢNH \/ NHIỀU MÀU/);
  } finally { f.cleanup(); }
});

test('13. generateAiImage đính kèm ảnh gốc sản phẩm (--image) + prompt khóa 100% sản phẩm và dọn file tạm', async () => {
  let capturedOpts = null;
  let refExistedDuringRun = false;
  const { existsSync } = await import('node:fs');
  const pngBytes = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13]);
  const f = makeFixture({
    fetcher: async url => {
      if (String(url) === 'https://cdn.topcom.example/946.png') {
        return new Response(pngBytes, { status: 200, headers: { 'Content-Type': 'image/png' } });
      }
      return new Response('', { status: 404 });
    },
    generateImageFn: async opts => {
      capturedOpts = opts;
      refExistedDuringRun = Array.isArray(opts.images) && opts.images.length === 1 && existsSync(opts.images[0]);
      return { model: 'codex-image', usage: { input: 5, output: 10 } };
    },
  });
  try {
    f.local.prepare('INSERT INTO fb_catalog(id,source_id,kind,name,brand,category,price_text,summary,url,image_url,raw_json,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)')
      .run('p946', 'src-1', 'product', 'Vespa 946 Dior', 'Vespa', 'Vespa', '697.500.000 ₫', '', 'https://topcom.example/946', 'https://cdn.topcom.example/946.png', '{}', new Date().toISOString());
    const out = await f.studio.generateAiImage({
      prompt: 'Đặt xe trong studio boutique Ý tối giản',
      ratio: '4:5',
      productIds: ['p946'],
      useReference: true,
    });
    assert.equal(out.referenceCount, 1);
    assert.deepEqual(out.references, ['Vespa 946 Dior']);
    assert.equal(refExistedDuringRun, true);
    assert.equal(existsSync(capturedOpts.images[0]), false);
    assert.match(capturedOpts.system, /100%/);
    assert.match(capturedOpts.system, /KHÔNG đọc file skill/);
    assert.match(capturedOpts.prompt, /Vespa 946 Dior/);
    assert.match(capturedOpts.prompt, /MÀU SƠN GỐC/);
  } finally { f.cleanup(); }
});

test('14. parseSampleImportText & importSamples hỗ trợ nhiều file JSON/MD/CSV và lọc trùng', () => {
  const f = makeFixture();
  try {
    const jsonArr = JSON.stringify([
      { title: 'Mẫu JSON 1', content: 'Chia sẻ cách chọn màu xe phù hợp phong cách đi làm mỗi ngày tại thành phố.' },
      'Mẫu JSON chuỗi thuần có độ dài đủ lớn để phân tích giọng văn Facebook tự nhiên.',
    ]);
    const parsedJson = parseSampleImportText(jsonArr, 'posts.json');
    assert.equal(parsedJson.length, 2);

    const md = 'Tiêu đề bài MD 1\nNội dung bài chia sẻ mẹo chăm sóc xe định kỳ trước mùa mưa.\n------------------------------\nTOPCOM - Hotline: 1900 88 68 68';
    const imported = f.studio.importSamples({
      text: 'Chia sẻ cách chọn màu xe phù hợp phong cách đi làm mỗi ngày tại thành phố.',
      files: [
        { name: 'batch.json', content: jsonArr },
        { name: 'notes.md', content: md },
      ],
      format: 'post',
    });
    // 1 duplicate body (text == jsonArr[0]) + 2 from json + 1 intact md post with divider -> total 3 unique
    assert.equal(imported.count, 3);
  } finally { f.cleanup(); }
});

test('15. importSamplesFromUrls kiểm tra SSRF, bóc tách OG/JSON-LD công khai và báo lỗi HTTP 400 trung thực', async () => {
  const f = makeFixture({
    fetcher: async url => {
      const u = String(url);
      if (u.includes('blocked-fb')) return new Response('Login required', { status: 400, headers: { 'Content-Type': 'text/html' } });
      if (u.includes('public-article')) {
        return new Response(`<html><head>
          <meta property="og:title" content="Câu chuyện giao xe">
          <script type="application/ld+json">{"@type":"Article","articleBody":"Mỗi buổi sáng cuối tuần tại showroom là một niềm vui lớn khi đồng hành cùng khách hàng."}</script>
        </head></html>`, { status: 200, headers: { 'Content-Type': 'text/html' } });
      }
      return new Response('', { status: 404 });
    },
  });
  try {
    const out = await f.studio.importSamplesFromUrls({
      urls: [
        'http://127.0.0.1:9999/private',
        'https://www.facebook.com/blocked-fb/posts/123',
        'https://blog.example/public-article',
      ].join('\n'),
      format: 'handover',
    });
    assert.equal(out.count, 1);
    assert.equal(out.results.length, 3);
    assert.equal(out.results[0].ok, false);
    assert.equal(out.results[1].ok, false);
    assert.equal(out.results[1].status, 400);
    assert.equal(out.results[1].needsLogin, true);
    assert.match(out.results[1].loginUrl, /^https:\/\/www\.facebook\.com\/login\/\?next=/);
    assert.match(out.results[1].error, /HTTP 400/);
    assert.equal(out.results[2].ok, true);
    assert.equal(f.studio.getState().samples.filter(s => s.origin === 'public_scan').length, 1);
  } finally { f.cleanup(); }
});

test('16. extractStyleGuide đúc kết contentTypeRules thành SKILL.md (không cố định nội dung) và generateFacebookPack tự nạp Skill', async () => {
  const prompts = [];
  const f = makeFixture({
    runTextEngine: async msgs => {
      const joined = msgs.map(m => m.content).join('\n');
      prompts.push(joined);
      if (prompts.length === 1) {
        return {
          text: JSON.stringify({
            summary: 'Thân thiện, súc tích, giàu năng lượng.',
            tone: 'Gần gũi, tự tin, tinh tế',
            hookPatterns: ['Câu hỏi ngắn khơi gợi gu cá nhân'],
            emojiStyle: 'Dùng 2-3 emoji làm điểm nhấn đầu mục',
            structure: ['Hook 1 câu', '3 ý chính ngắn', 'CTA mời tương tác', 'Hashtag'],
            contentTypeRules: [
              { type: 'Bán xe mới', layout: 'Hook -> 3 điểm nhấn -> CTA ghé xem', rules: ['Nói lợi ích trải nghiệm trước thông số'] },
              { type: 'Dịch vụ & Xưởng', layout: 'Vấn đề -> Giải pháp -> CTA đặt lịch', rules: ['Giọng tư vấn tin cậy, dễ hiểu'] },
            ],
            ctaPatterns: ['Nhắn tin nhận tư vấn phù hợp'],
            hashtagPatterns: ['#ThuongHieu', '#DongXe'],
            doRules: ['Tách đoạn ngắn dễ đọc trên điện thoại'],
            dontRules: ['Không nhồi nhét quá 2 câu một đoạn'],
          }),
          model: 'mock-cli',
          usage: { input_tokens: 120, output_tokens: 180 },
        };
      }
      return {
        text: JSON.stringify({
          variants: [
            { angle: 'Trực diện & Bán hàng', headline: 'CHỌN PHONG CÁCH RIÊNG', body: 'Nội dung mẫu số 1 rất gọn gàng.', hashtags: '#TOPCOM', altHeadlines: ['A', 'B'] },
            { angle: 'Cảm xúc & Phong cách Ý', headline: 'NHẸ NHÀNG TRÊN PHỐ', body: 'Nội dung mẫu số 2 đầy cảm xúc.', hashtags: '#TOPCOM', altHeadlines: ['C', 'D'] },
            { angle: 'Tương tác & Mời showroom / Reels', headline: 'BẠN THÍCH KIỂU NÀO?', body: 'Nội dung mẫu số 3 mời tương tác.', hashtags: '#TOPCOM', altHeadlines: ['E', 'F'] },
          ],
          imageBrief: { template: 'product', ratio: '4:5', headline: 'TEST', subline: 'TEST', handwritingLine: '', benefits: [], promptWithText: 'p1', promptNoText: 'p2' },
        }),
        model: 'mock-cli',
        usage: { input_tokens: 100, output_tokens: 150 },
      };
    },
  });
  try {
    f.studio.importSamples({
      text: 'Bài mẫu cũ có nhắc dòng xe cũ 123 triệu và khuyến mãi tháng 1 chỉ dùng để học văn phong.',
      format: 'post',
    });
    const guide = await f.studio.extractStyleGuide();
    assert.equal(guide.skillName, 'topcom-fb-voice');
    assert.equal(guide.contentTypeRules.length, 2);
    assert.match(prompts[0], /TUYỆT ĐỐI KHÔNG đưa tên xe cụ thể, giá bán/);

    const skillFile = join(f.dir, 'data/skills/topcom-fb-voice/SKILL.md');
    assert.equal(existsSync(skillFile), true);
    const md = readFileSync(skillFile, 'utf8');
    assert.match(md, /name: topcom-fb-voice/);
    assert.match(md, /## Bố cục & quy tắc theo loại nội dung/);
    assert.match(md, /### Bán xe mới/);

    await f.studio.generateFacebookPack({
      showroomId: 'topcom-tayson',
      category: 'ban_xe',
      customProduct: 'Vespa Sprint',
      topic: 'Giới thiệu màu mới',
    });
    assert.match(prompts[1], /Skill giọng văn Facebook/);
    assert.doesNotMatch(prompts[1], /123 triệu/);
  } finally { f.cleanup(); }
});
