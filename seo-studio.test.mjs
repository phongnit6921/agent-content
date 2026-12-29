import test from 'node:test';
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { existsSync, mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createSeoStudio, scoreSeoArticle, SEO_CATEGORIES } from './seo-studio.mjs';
import { createFacebookStudio } from './facebook-studio.mjs';

function makeFixture({ fetcher, runTextEngine } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'topcom-seo-test-'));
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
  `);
  const now = new Date().toISOString();
  sdb.prepare('INSERT INTO dna_profile(id,biz_id,version,status,data,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)')
    .run('dna-1', 'topcom', 1, 'active', JSON.stringify({ company: { brand: 'TOPCOM', hotline: '1900 88 68 68' } }), 'test', now, now);
  sdb.close();
  const studio = createSeoStudio({
    local,
    sourcePath,
    writable: true,
    dir,
    runTextEngine,
    fetcher: fetcher || (async () => new Response('', { status: 404 })),
    getBrandProfile: () => ({ brand: 'TOPCOM', hotline: '1900 88 68 68', website: 'https://topcom.example' }),
  });
  return {
    dir, local, sourcePath, studio,
    cleanup() { local.close(); rmSync(dir, { recursive: true, force: true }); },
  };
}

test('scoreSeoArticle: chấm điểm SEO chuẩn xác và kiểm tra đủ tiêu chí', () => {
  const filler = 'Bảo dưỡng Vespa định kỳ giúp xe vận hành bền bỉ, tiết kiệm nhiên liệu và an toàn hơn trong đô thị. '.repeat(20);
  const res = scoreSeoArticle({
    title: 'Hướng dẫn bảo dưỡng Vespa định kỳ chuẩn hãng TOPCOM',
    metaTitle: 'Bảo dưỡng Vespa định kỳ đúng chuẩn | TOPCOM',
    metaDescription: 'Checklist bảo dưỡng Vespa định kỳ theo từng mốc km, lưu ý kiểm tra phanh, lốp và dầu máy tại xưởng dịch vụ TOPCOM.',
    slug: 'bao-duong-vespa-dinh-ky',
    keyword: 'bảo dưỡng vespa định kỳ',
    wordCount: 600,
    hasImage: true,
    imageAlt: 'Kỹ thuật viên đang bảo dưỡng Vespa định kỳ tại xưởng TOPCOM',
    siteUrl: 'https://topcompiaggio.com',
    body: `# Hướng dẫn bảo dưỡng Vespa định kỳ\n\n## Lợi ích bảo dưỡng Vespa định kỳ\n${filler}\n![Kỹ thuật viên kiểm tra lốp](/images/11111111-1111-4111-8111-111111111111.png)\n\n## Các mốc kiểm tra\n- Mốc 1.000 km\n- Mốc 5.000 km\n\n## Bài viết liên quan\n- [Kinh nghiệm đi Vespa](https://topcompiaggio.com/kinh-nghiem-di-vespa/)\n- [Kiểm tra phanh Liberty](https://topcompiaggio.com/hanh-trinh-tay-phanh-liberty/)\n\n## Câu hỏi thường gặp (FAQ)\nNên thay dầu định kỳ đúng khuyến cáo.`,
  });
  assert.ok(res.total >= 95, `Expected high score, got ${res.total}`);
  assert.equal(res.verdict, 'Tốt');
  assert.equal(res.metrics.inlineImgCount, 1);
  assert.equal(res.metrics.internalLinkCount, 2);
  assert.equal(res.metrics.hasFaq, true);

  const weak = scoreSeoArticle({ title: 'Ngắn', body: 'Nội dung sơ sài.', keyword: 'vespa' });
  assert.ok(weak.total < 60, `Expected weak score, got ${weak.total}`);
  assert.equal(weak.verdict, 'Cần cải thiện');
});

test('SEO studio: voice skill, design style skill riêng, imageAlt/inlineImages, meta & styleKey=seo', async () => {
  const prompts = [];
  const f = makeFixture({
    fetcher: async () => new Response(
      '<html><head><title>Kinh nghiệm bảo dưỡng Vespa</title></head><body><article><h1>Kinh nghiệm bảo dưỡng Vespa</h1><p>Bảo dưỡng định kỳ giúp xe vận hành bền bỉ, êm ái và an toàn trên mọi cung đường phố.</p><h2>Các mốc kiểm tra quan trọng</h2><p>Kiểm tra lốp, má phanh, bugi và dầu máy đúng lịch khuyến nghị từ nhà sản xuất chính hãng.</p></article></body></html>',
      { status: 200, headers: { 'Content-Type': 'text/html' } }
    ),
    runTextEngine: async (msgs, _sig, _m, opts) => {
      prompts.push({ text: msgs.map(m => m.content).join('\n'), hasImages: Boolean(opts?.images?.length) });
      if (prompts.length === 1) {
        return {
          text: JSON.stringify({
            summary: 'Chuyên môn, khách quan, dễ đọc theo chuẩn SEO.',
            tone: 'Tư vấn tin cậy, gãy gọn',
            structure: ['Intro trả lời nhanh', 'H2 quy trình', 'FAQ', 'CTA showroom'],
            contentTypeRules: [{ type: 'Hướng dẫn', layout: 'Intro -> Checklist H2 -> FAQ', rules: ['Mỗi đoạn tối đa 3 dòng'] }],
            introPatterns: ['Nêu vấn đề rồi giải đáp nhanh trong 2 câu'],
            headingRules: ['Mỗi H2 giải quyết 1 ý định tìm kiếm'],
            ctaPatterns: ['Đặt lịch kiểm tra tại xưởng chính hãng'],
            doRules: ['Dùng bullet cho checklist'],
            dontRules: ['Không nhồi từ khóa'],
          }),
          model: 'mock', usage: { input: 50, output: 80 },
        };
      }
      if (prompts.length === 2) {
        return {
          text: JSON.stringify({
            summary: 'Ảnh chụp biên tập sáng thoáng, nền sạch, ngang 4:3.',
            colorPalette: ['#0B4EA2', '#FFFFFF', '#D92332'],
            lightingMood: 'Ánh sáng ban ngày trung tính',
            composition: ['Chủ thể lệch nhẹ 1/3, nhiều khoảng thở'],
            typographyStyle: 'Không chữ trên ảnh đại diện',
            backgroundStyle: 'Xưởng sạch hoặc phố sáng mờ nhẹ',
            graphicElements: ['Không badge khuyến mãi'],
            doRules: ['Giữ màu xe trung thực'],
            dontRules: ['Không làm kiểu poster hotline'],
          }),
          model: 'mock', usage: { input: 40, output: 70 },
        };
      }
      return {
        text: JSON.stringify({
          title: 'Hướng dẫn bảo dưỡng Vespa định kỳ',
          metaTitle: 'Bảo dưỡng Vespa định kỳ đúng chuẩn | TOPCOM',
          metaDescription: 'Checklist bảo dưỡng Vespa định kỳ giúp xe êm ái và an toàn hơn khi di chuyển trong phố.',
          slug: 'bao-duong-vespa-dinh-ky',
          outline: ['Vì sao cần bảo dưỡng định kỳ', 'Checklist hạng mục quan trọng', 'FAQ'],
          body: '# Hướng dẫn bảo dưỡng Vespa định kỳ\n\n## Checklist hạng mục quan trọng\n- Kiểm tra phanh\n- Kiểm tra lốp\n\n## Câu hỏi thường gặp\nNên kiểm tra đúng lịch.',
          imagePrompt: 'Ảnh ngang 4:3 kỹ thuật viên kiểm tra xe trong xưởng sáng sạch.',
          imageAlt: 'Bảo dưỡng Vespa định kỳ tại xưởng TOPCOM',
          inlineImages: [
            { section: 'Checklist hạng mục quan trọng', alt: 'Kiểm tra má phanh Vespa', caption: 'Kiểm tra má phanh định kỳ', prompt: 'Cận cảnh kiểm tra phanh xe tay ga sáng sạch', sourceHint: 'ai' },
          ],
        }),
        model: 'mock', usage: { input: 90, output: 140 },
      };
    },
  });
  try {
    const upUrl = await f.studio.importSamplesFromUrls({ urls: 'https://blog.example/bao-duong', format: 'thong_tin' });
    assert.equal(upUrl.count, 1);
    const upFile = f.studio.importSamples({
      files: [{ name: 'seo.md', content: 'Bài mẫu dài về cách chọn phụ tùng chính hãng khi bảo dưỡng định kỳ.\n------------------------------\nLưu ý kiểm tra tem chính hãng.' }],
      format: 'dich_vu',
    });
    assert.equal(upFile.count, 1);

    const sg = await f.studio.extractStyleGuide();
    assert.equal(sg.skillName, 'topcom-seo-voice');
    assert.equal(existsSync(join(f.dir, 'data/skills/topcom-seo-voice/SKILL.md')), true);

    // Separate SEO design style skill
    const tinyPng = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
    const dsSample = f.studio.uploadDesignSample({ name: 'thumb-web-1.png', dataUrl: tinyPng });
    assert.match(dsSample.url, /^\/seo-design-samples\/[a-f0-9-]{36}\.png$/);
    const ds = await f.studio.extractDesignStyle();
    assert.equal(ds.skillName, 'topcom-seo-design-style');
    assert.equal(prompts[1].hasImages, true);
    assert.equal(existsSync(join(f.dir, 'data/skills/topcom-seo-design-style/SKILL.md')), true);
    assert.match(readFileSync(join(f.dir, 'data/skills/topcom-seo-design-style/SKILL.md'), 'utf8'), /topcom-seo-design-style/);

    // Generate SEO article uses topcom-seo-voice + topcom-seo-design-style + returns imageAlt, inlineImages & score
    const gen = await f.studio.generateSeoArticle({
      category: 'thong_tin',
      keyword: 'bảo dưỡng vespa định kỳ',
      wordCount: 1200,
    });
    assert.equal(gen.article.slug, 'bao-duong-vespa-dinh-ky');
    assert.equal(gen.article.imageAlt, 'Bảo dưỡng Vespa định kỳ tại xưởng TOPCOM');
    assert.equal(gen.article.inlineImages.length, 1);
    assert.ok(gen.score && typeof gen.score.total === 'number');
    assert.match(prompts[2].text, /topcom-seo-voice/);
    assert.match(prompts[2].text, /topcom-seo-design-style/);

    // Save draft persists seo_article_meta
    const fakeImg = '33333333-3333-4333-8333-333333333333.png';
    writeFileSync(join(f.dir, 'data/images', fakeImg), Buffer.from([137, 80, 78, 71]));
    const saved = f.studio.saveDraft({
      title: gen.article.title,
      body: gen.article.body,
      imageFile: fakeImg,
      keyword: 'bảo dưỡng vespa định kỳ',
      metaTitle: gen.article.metaTitle,
      metaDescription: gen.article.metaDescription,
      slug: gen.article.slug,
      imageAlt: gen.article.imageAlt,
      inlineImages: gen.article.inlineImages,
    });
    const meta = f.studio.getArticleMeta(saved.id);
    assert.equal(meta.imageAlt, 'Bảo dưỡng Vespa định kỳ tại xưởng TOPCOM');
    assert.equal(meta.slug, 'bao-duong-vespa-dinh-ky');
    assert.ok(meta.score?.total > 0);

    // Facebook studio generateAiImage with styleKey='seo' picks SEO design style instead of FB design style
    let capturedPrompt = '';
    const fb = createFacebookStudio({
      local: f.local,
      sourcePath: f.sourcePath,
      writable: true,
      dir: f.dir,
      getSeoDesignStyle: () => f.studio.getDesignStyle(),
      generateImageFn: async args => {
        capturedPrompt = args.prompt;
        writeFileSync(args.outFile, Buffer.from([137, 80, 78, 71]));
        return { model: 'mock-img', usage: { input: 10, output: 10 } };
      },
    });
    await fb.generateAiImage({ prompt: 'Xe tay ga trước showroom', ratio: '4:3', useReference: false, styleKey: 'seo' });
    assert.match(capturedPrompt, /topcom-seo-design-style/);

    f.studio.deleteDesignSample(dsSample.id);
    assert.equal(f.studio.getState().counts.designSamples, 0);
  } finally { f.cleanup(); }
});

test('SEO studio v2: 8 dạng bài, WP taxonomies, internal links, saveImage, so sánh Xe A/B & ratio 1.91:1', async () => {
  assert.equal(SEO_CATEGORIES.length, 8);
  assert.ok(SEO_CATEGORIES.some(c => c.key === 'khuyen_mai'));
  assert.ok(SEO_CATEGORIES.some(c => c.key === 'kinh_nghiem'));
  assert.ok(SEO_CATEGORIES.some(c => c.key === 'lich_su'));

  let lastPrompt = '';
  const f = makeFixture({
    fetcher: async url => {
      const s = String(url);
      if (s.includes('/wp-json/wp/v2/product_cat')) {
        return new Response(JSON.stringify([{ id: 405, name: 'Phụ Kiện', slug: 'phu-kien', count: 33, parent: 0 }]), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      if (s.includes('/wp-json/wp/v2/categories')) {
        return new Response(JSON.stringify([{ id: 98, name: 'Đánh Giá Xe', slug: 'danh-gia', count: 110, parent: 0 }]), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      if (s.includes('/wp-json/wp/v2/posts?search=')) {
        return new Response(JSON.stringify([
          { id: 1, title: { rendered: 'Đánh giá Vespa Sprint S' }, link: 'https://topcom.example/danh-gia-vespa-sprint-s/', slug: 'danh-gia-vespa-sprint-s', excerpt: { rendered: 'Chi tiết' } },
        ]), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      return new Response('', { status: 404 });
    },
    runTextEngine: async msgs => {
      lastPrompt = msgs.map(m => m.content).join('\n');
      return {
        text: JSON.stringify({
          title: 'So sánh Vespa Sprint S và Piaggio Liberty 125',
          metaTitle: 'So sánh Vespa Sprint S và Liberty 125 | TOPCOM',
          metaDescription: 'Bảng so sánh chi tiết Vespa Sprint S và Piaggio Liberty 125 theo giá bán, thiết kế, cốp và nhu cầu đi phố.',
          slug: 'so-sanh-vespa-sprint-s-va-liberty-125',
          outline: ['Tổng quan', 'Bảng so sánh', 'Nên chọn mẫu xe nào?'],
          body: '# So sánh\n\n| Tiêu chí | Xe A | Xe B |\n|---|---|---|\n| Hãng | Vespa | Piaggio |\n',
          imagePrompt: 'Thumbnail 1.91:1 so sánh 2 mẫu xe.',
          imageAlt: 'So sánh Vespa Sprint S và Liberty 125',
          inlineImages: [{ section: 'Bảng so sánh', alt: 'Vespa Sprint S', caption: 'Thiết kế Vespa Sprint S', prompt: 'Ảnh ngang xe', sourceHint: 'wp' }],
        }),
        model: 'mock', usage: { input: 10, output: 10 },
      };
    },
  });
  try {
    f.local.exec(`CREATE TABLE IF NOT EXISTS fb_catalog(id TEXT PRIMARY KEY, source_id TEXT, kind TEXT, name TEXT, brand TEXT, price_text TEXT, summary TEXT, url TEXT, image_url TEXT, updated_at TEXT)`);
    f.local.prepare('INSERT INTO fb_catalog VALUES(?,?,?,?,?,?,?,?,?,?)').run('p-a', 'src-wp', 'product', 'Vespa Sprint S', 'Vespa', '83.000.000 đ', 'Thể thao Ý', 'https://topcom.example/sprint', '', '2026-12-29');
    f.local.prepare('INSERT INTO fb_catalog VALUES(?,?,?,?,?,?,?,?,?,?)').run('p-b', 'src-wp', 'product', 'Piaggio Liberty 125', 'Piaggio', '57.700.000 đ', 'Bánh lớn đi phố', 'https://topcom.example/liberty', '', '2026-12-29');

    const tax = await f.studio.syncWpTaxonomies({ siteUrl: 'https://topcom.example' });
    assert.equal(tax.productCats.length, 1);
    assert.equal(tax.postCats.length, 1);
    assert.equal(f.studio.getState().counts.productCats, 1);
    assert.equal(f.studio.getState().counts.postCats, 1);

    const il = await f.studio.suggestInternalLinks({ keyword: 'vespa sprint', siteUrl: 'https://topcom.example' });
    assert.equal(il.items.length, 1);
    assert.match(il.items[0].url, /danh-gia-vespa-sprint-s/);

    const savedImg = await f.studio.saveImage({ dataUrl: 'data:image/png;base64,iVBORw0KGgo=' });
    assert.match(savedImg.url, /^\/images\/[a-f0-9-]{36}\.png$/);
    assert.ok(existsSync(join(f.dir, 'data/images', savedImg.file)));

    const gen = await f.studio.generateSeoArticle({
      category: 'so_sanh',
      wpCategory: 'danh-gia',
      ratio: '1.91:1',
      productIds: ['p-a', 'p-b'],
      catFields: { compareCriteria: 'Giá, cốp, thiết kế' },
      keyword: 'so sánh vespa sprint s và liberty 125',
    });
    assert.match(lastPrompt, /"role": "Xe A"/);
    assert.match(lastPrompt, /"role": "Xe B"/);
    assert.match(lastPrompt, /bảng so sánh Markdown/i);
    assert.match(lastPrompt, /1\.91:1/);
    assert.equal(gen.article.inlineImages[0].sourceHint, 'wp');
    assert.equal(gen.article.inlineImages[0].caption, 'Thiết kế Vespa Sprint S');

    let imgSys = '';
    const fb = createFacebookStudio({
      local: f.local,
      sourcePath: f.sourcePath,
      writable: true,
      dir: f.dir,
      generateImageFn: async args => {
        imgSys = args.system;
        writeFileSync(args.outFile, Buffer.from([137, 80, 78, 71]));
        return { model: 'mock-img', usage: { input: 5, output: 5 } };
      },
    });
    await fb.generateAiImage({ prompt: 'So sánh 2 xe', ratio: '1.91:1', useReference: false, styleKey: 'seo' });
    assert.match(imgSys, /1\.91:1/);
    assert.match(imgSys, /SEO Website/);
  } finally { f.cleanup(); }
});
