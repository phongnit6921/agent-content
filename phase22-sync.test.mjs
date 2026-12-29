import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, copyFileSync, cpSync, rmSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { DatabaseSync } from 'node:sqlite';
import { syncSnapshot } from './import-snapshot.mjs';
import { normPropertyId, parseServiceAccount, testWordpressDirect, testMetaDirect, googleAuthUrl, wordpressAuthUrl, metaAuthUrl, googleExchangeCode, fetchGa4Direct, testPagespeedDirect, testSheetsDirect, testGoogleAdsDirect, testZaloDirect } from './connections.mjs';

test('syncSnapshot đồng bộ DB, skills, agents, seo-images và không chạm leader.db', async () => {
  const root = mkdtempSync(join(tmpdir(), 'tomec-sync-'));
  const old = join(root, 'source');
  const dest = join(root, 'dest');
  try {
    mkdirSync(join(old, 'data/creative/seo-images/biz1/art1'), { recursive: true });
    mkdirSync(join(old, 'assets/claude/skills/tomec-seo-viet-bai'), { recursive: true });
    mkdirSync(join(old, 'assets/claude/agents'), { recursive: true });
    mkdirSync(join(old, 'config'), { recursive: true });
    writeFileSync(join(old, 'assets/claude/skills/tomec-seo-viet-bai/SKILL.md'), '# Viet bai');
    writeFileSync(join(old, 'assets/claude/agents/tomec-seo-writer.md'), '# Writer');
    writeFileSync(join(old, 'config/tomec-dna.json'), '{"dna":{}}');
    writeFileSync(join(old, 'data/creative/seo-images/biz1/art1/pic.png'), Buffer.from([137, 80, 78, 71]));
    const db = new DatabaseSync(join(old, 'data/dotaka.db'));
    db.exec(`
      CREATE TABLE content_item(id TEXT PRIMARY KEY);
      CREATE TABLE review_score(id TEXT PRIMARY KEY);
      CREATE TABLE dna_profile(id TEXT PRIMARY KEY);
      CREATE TABLE knowledge_doc(id TEXT PRIMARY KEY);
      CREATE TABLE goal(id TEXT PRIMARY KEY);
      CREATE TABLE model_usage(id TEXT PRIMARY KEY);
      INSERT INTO content_item VALUES('art1');
    `);
    db.close();

    mkdirSync(join(root, 'data'), { recursive: true });
    writeFileSync(join(root, 'data/leader.db'), 'keep-me');

    const m1 = await syncSnapshot({ root, old, dest, force: true });
    assert.equal(m1.integrity, 'ok');
    assert.equal(m1.counts.content_item, 1);
    assert.equal(m1.skills, 1);
    assert.equal(m1.agents, 1);
    assert.equal(m1.seoImages, 1);
    assert.equal(existsSync(join(dest, 'assets/claude/agents/tomec-seo-writer.md')), true);
    assert.equal(existsSync(join(dest, 'data/creative/seo-images/biz1/art1/pic.png')), true);
    assert.equal(readFileSync(join(root, 'data/leader.db'), 'utf8'), 'keep-me');

    const m2 = await syncSnapshot({ root, old, dest, force: true });
    assert.equal(m2.counts.content_item, 1);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('connections.mjs kiểm tra Google, WordPress và Meta bằng mock fetcher', async () => {
  assert.equal(normPropertyId('properties/491282154'), '491282154');
  assert.throws(() => normPropertyId('abc'));
  assert.throws(() => parseServiceAccount('{}'));

  const wp = await testWordpressDirect(
    { site_url: 'https://tomec.vn/', username: 'taki', app_password: 'secret-password' },
    async url => ({
      ok: true,
      status: 200,
      json: async () => url.includes('users/me') ? { name: 'Ki Ta' } : [{ id: 10, date_gmt: '2026-12-20T00:00:00', link: 'https://tomec.vn/a/', title: { rendered: 'Bài A' }, status: 'publish' }],
    })
  );
  assert.equal(wp.user, 'Ki Ta');
  assert.equal(wp.posts.length, 1);

  const meta = await testMetaDirect(
    { access_token: 'fake-token' },
    async () => ({
      ok: true,
      status: 200,
      json: async () => ({ data: [{ id: '1', name: 'TOMEC Page', instagram_business_account: { id: '2', username: 'tomecvn' } }] }),
    })
  );
  assert.equal(meta.pages.length, 1);
  assert.equal(meta.instagram.length, 1);

  assert.match(googleAuthUrl({ clientId: 'cid', redirectUri: 'http://127.0.0.1:5194/cb', state: 'st1' }), /accounts\.google\.com\/o\/oauth2\/v2\/auth/);
  assert.match(wordpressAuthUrl({ siteUrl: 'https://tomec.vn', callbackUrl: 'http://127.0.0.1:5194/cb', appId: 'app-1' }), /authorize-application\.php/);
  assert.match(metaAuthUrl({ appId: 'mid', redirectUri: 'http://localhost:5194/cb', state: 'st2' }), /facebook\.com\/v21\.0\/dialog\/oauth/);

  const ex = await googleExchangeCode(
    { clientId: 'cid', clientSecret: 'csec', redirectUri: 'http://127.0.0.1:5194/cb', code: 'abc' },
    async url => ({
      ok: true,
      status: 200,
      json: async () => {
        if (url.includes('oauth2.googleapis.com/token')) return { access_token: 'tok', refresh_token: 'rtok', expires_in: 3600 };
        if (url.includes('userinfo')) return { email: 'boss@tomec.vn' };
        if (url.includes('webmasters')) return { siteEntry: [{ siteUrl: 'https://tomec.vn/', permissionLevel: 'siteOwner' }] };
        if (url.includes('accountSummaries')) return { accountSummaries: [{ propertySummaries: [{ property: 'properties/491282154', displayName: 'TOMEC' }] }] };
        return {};
      },
    })
  );
  assert.equal(ex.email, 'boss@tomec.vn');
  assert.equal(ex.refresh_token, 'rtok');
  assert.equal(ex.sites[0], 'https://tomec.vn/');
  assert.equal(ex.properties[0].propertyId, '491282154');

  const ga4 = await fetchGa4Direct(
    { client_id: 'cid', client_secret: 'csec', refresh_token: 'rtok', property_id: '491282154' },
    7,
    async url => ({
      ok: true,
      status: 200,
      json: async () => url.includes('token') ? { access_token: 'tok', expires_in: 3600 } : { metricHeaders: [{ name: 'sessions' }], rows: [{ dimensionValues: [], metricValues: [{ value: '500' }] }] },
    })
  );
  assert.equal(ga4.totals.sessions, 500);

  const psi = await testPagespeedDirect(
    { api_key: 'AIzaTestKey123456', site_url: 'https://tomec.vn/' },
    async () => ({
      ok: true,
      status: 200,
      json: async () => ({ lighthouseResult: { categories: { performance: { score: 0.87 } }, audits: { 'largest-contentful-paint': { numericValue: 2345 }, 'cumulative-layout-shift': { numericValue: 0.05 } } } }),
    })
  );
  assert.equal(psi.score, 87);
  assert.equal(psi.lcpMs, 2345);
  assert.equal(psi.keyHint, '…123456');

  const sh = await testSheetsDirect(
    { client_id: 'cid', client_secret: 'csec', refresh_token: 'rtok', default_spreadsheet: 'https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/edit' },
    async url => ({
      ok: true,
      status: 200,
      json: async () => url.includes('token') ? { access_token: 'tok', expires_in: 3600 } : { properties: { title: 'Báo cáo TOMEC' } },
    })
  );
  assert.equal(sh.spreadsheetTitle, 'Báo cáo TOMEC');

  const gads = await testGoogleAdsDirect(
    { client_id: 'cid', client_secret: 'csec', refresh_token: 'rtok', developer_token: 'devtok' },
    async url => ({
      ok: true,
      status: 200,
      json: async () => url.includes('token') ? { access_token: 'tok', expires_in: 3600 } : { resourceNames: ['customers/1234567890'] },
    })
  );
  assert.equal(gads.accountsCount, 1);
  assert.equal(gads.customerIds[0], '1234567890');

  const zl = await testZaloDirect(
    { base_url: 'https://crm.tomec.vn', api_key: 'zkey' },
    async () => ({
      ok: true,
      status: 200,
      json: async () => ({ accounts: [{ name: 'Zalo TOMEC 1' }] }),
    })
  );
  assert.equal(zl.accountsCount, 1);
  assert.equal(zl.accounts[0], 'Zalo TOMEC 1');
});

test('POST /api/connections/wordpress lưu cục bộ và không lộ mật khẩu', async () => {
  const root = mkdtempSync(join(tmpdir(), 'tomec-conn-'));
  const dest = join(root, 'data/snapshot');
  mkdirSync(dest, { recursive: true });
  for (const f of ['server.mjs', 'crew.mjs', 'production.mjs', 'import-snapshot.mjs', 'connections.mjs']) copyFileSync(f, join(root, f));
  cpSync('data/snapshot/manifest.json', join(dest, 'manifest.json'));
  cpSync('data/snapshot/tomec.db', join(dest, 'tomec.db'));
  cpSync('data/snapshot/assets', join(dest, 'assets'), { recursive: true });

  const mockWp = http.createServer((req, res) => {
    if (req.url.includes('users/me')) return res.end(JSON.stringify({ name: 'Admin Test' }));
    if (req.url.includes('posts')) return res.end(JSON.stringify([{ id: 1, date_gmt: '2026-12-20T00:00:00', link: 'http://127.0.0.1/p1', title: { rendered: 'Live Post' }, status: 'publish' }]));
    if (req.url.includes('zalo-accounts')) return res.end(JSON.stringify({ accounts: [{ name: 'Zalo Sale 1' }] }));
    res.writeHead(404).end();
  });
  await new Promise(r => mockWp.listen(0, '127.0.0.1', r));
  const prevDb = process.env.TOMEC_DB;
  delete process.env.TOMEC_DB;
  const app = await import(pathToFileURL(join(root, 'server.mjs')).href + '?conn=' + Math.random());
  await new Promise(r => app.server.listen(0, '127.0.0.1', r));
  const base = 'http://127.0.0.1:' + app.server.address().port;
  try {
    const saveRes = await (await fetch(base + '/api/connections/wordpress', {
      method: 'POST',
      body: JSON.stringify({ site_url: 'http://127.0.0.1:' + mockWp.address().port, username: 'admin', app_password: 'SUPER_SECRET_PASSWORD' }),
    })).text();
    assert.ok(!saveRes.includes('SUPER_SECRET_PASSWORD'));
    assert.equal(JSON.parse(saveRes).connection.status, 'active');

    const socialRaw = await (await fetch(base + '/api/social')).text();
    assert.ok(!socialRaw.includes('SUPER_SECRET_PASSWORD'));
    const social = JSON.parse(socialRaw);
    assert.equal(social.localConnections.wordpress.user, 'Admin Test');
    assert.equal(social.directPosts.length, 1);

    const disc = await (await fetch(base + '/api/connections/wordpress/disconnect', { method: 'POST' })).json();
    assert.equal(disc.connection.configured, false);

    // Individual provider end-to-end: zalo (api_key must never leak in /api/social or /api/dashboard)
    const zlSave = await (await fetch(base + '/api/connections/zalo', {
      method: 'POST',
      body: JSON.stringify({ base_url: 'http://127.0.0.1:' + mockWp.address().port, api_key: 'ZALO_SECRET_API_KEY' }),
    })).text();
    assert.ok(!zlSave.includes('ZALO_SECRET_API_KEY'));
    assert.equal(JSON.parse(zlSave).connection.status, 'active');
    assert.equal(JSON.parse(zlSave).connection.accountsCount, 1);
    const zlTest = await (await fetch(base + '/api/connections/zalo/test', { method: 'POST' })).json();
    assert.equal(zlTest.ok, true);
    const socialZl = await (await fetch(base + '/api/social')).text();
    assert.ok(!socialZl.includes('ZALO_SECRET_API_KEY'));
    const dashZl = await (await fetch(base + '/api/dashboard')).text();
    assert.ok(!dashZl.includes('ZALO_SECRET_API_KEY'));
    const zlDisc = await (await fetch(base + '/api/connections/zalo/disconnect', { method: 'POST' })).json();
    assert.equal(zlDisc.connection.configured, false);

    // PageSpeed route exists and rejects empty key without leaking
    const psiBad = await fetch(base + '/api/connections/pagespeed', {
      method: 'POST',
      body: JSON.stringify({ api_key: '' }),
    });
    assert.equal(psiBad.status, 400);

    // 1-click OAuth start & invalid-state rejection + OAuth app storage without secret leak
    const wpStart = await fetch(base + '/api/oauth/wordpress/start?site_url=https://tomec.vn', { redirect: 'manual' });
    assert.equal(wpStart.status, 302);
    assert.match(wpStart.headers.get('location') || '', /tomec\.vn\/wp-admin\/authorize-application\.php/);
    const wpBadCb = await fetch(base + '/api/oauth/wordpress/callback?state=bad&user_login=a&password=b', { redirect: 'manual' });
    assert.equal(wpBadCb.status, 302);
    assert.match(wpBadCb.headers.get('location') || '', /oauth=err/);

    const appSave = await (await fetch(base + '/api/oauth-app/google_app', {
      method: 'POST',
      body: JSON.stringify({ client_id: 'g-cid', client_secret: 'TOP_SECRET_OAUTH' }),
    })).json();
    assert.equal(appSave.oauthReady, true);
    const socialAfter = await (await fetch(base + '/api/social')).text();
    assert.ok(!socialAfter.includes('TOP_SECRET_OAUTH'));
    assert.equal(JSON.parse(socialAfter).localConnections.google.oauthReady, true);
  } finally {
    if (prevDb !== undefined) process.env.TOMEC_DB = prevDb;
    await new Promise(r => app.server.close(r));
    app.closeLocal();
    mockWp.close();
    rmSync(root, { recursive: true, force: true });
  }
});

test('Hermes mặc định chạy crew và các API skill/agent/doc/seo-images chặn path traversal', async () => {
  const root = mkdtempSync(join(tmpdir(), 'tomec-p22-'));
  const dest = join(root, 'data/snapshot');
  mkdirSync(dest, { recursive: true });
  for (const f of ['server.mjs', 'crew.mjs', 'production.mjs', 'import-snapshot.mjs']) copyFileSync(f, join(root, f));
  cpSync('data/snapshot/manifest.json', join(dest, 'manifest.json'));
  cpSync('data/snapshot/tomec.db', join(dest, 'tomec.db'));
  cpSync('data/snapshot/assets', join(dest, 'assets'), { recursive: true });
  mkdirSync(join(dest, 'assets/claude/agents'), { recursive: true });
  writeFileSync(join(dest, 'assets/claude/agents/tomec-seo-writer.md'), '# Writer role');
  const db = new DatabaseSync(join(dest, 'tomec.db'), { readOnly: true });
  const sample = db.prepare('SELECT id,biz_id FROM content_item LIMIT 1').get();
  const doc = db.prepare('SELECT id FROM knowledge_doc LIMIT 1').get();
  db.close();
  mkdirSync(join(dest, 'data/creative/seo-images', sample.biz_id, sample.id), { recursive: true });
  writeFileSync(join(dest, 'data/creative/seo-images', sample.biz_id, sample.id, 'test-1.png'), Buffer.from([137, 80, 78, 71]));

  const responses = [
    JSON.stringify({ research: false, write: false, brief: 'Kiểm tra' }),
    JSON.stringify({ pass: true, issues: [], unverified: false, note: 'Đạt kiểm duyệt' }),
    JSON.stringify({ pass: true, issues: [], unverified: false, note: 'Leader duyệt' }),
  ];
  let calls = 0;
  const mock = http.createServer((req, res) => {
    if (req.url === '/health') return res.end(JSON.stringify({ status: 'ok' }));
    const content = responses[calls++] || 'OK';
    res.end(JSON.stringify({ model: 'hermes-test-model', choices: [{ message: { content } }], usage: { prompt_tokens: 10, completion_tokens: 5 } }));
  });
  await new Promise(r => mock.listen(0, '127.0.0.1', r));

  const prevEngine = process.env.TOMEC_TEXT_ENGINE;
  const prevUrl = process.env.HERMES_URL;
  const prevKey = process.env.HERMES_KEY;
  const prevDb = process.env.TOMEC_DB;
  process.env.TOMEC_TEXT_ENGINE = 'hermes';
  delete process.env.TOMEC_DB;
  process.env.HERMES_URL = 'http://127.0.0.1:' + mock.address().port;
  process.env.HERMES_KEY = 'fake';

  const app = await import(pathToFileURL(join(root, 'server.mjs')).href + '?p22=' + Math.random());
  await new Promise(r => app.server.listen(0, '127.0.0.1', r));
  const base = 'http://127.0.0.1:' + app.server.address().port;
  try {
    const dashRaw = await (await fetch(base + '/api/dashboard')).text();
    for (const secretKey of ['secret_json', 'private_key', 'app_password', 'access_token', 'client_secret', 'refresh_token', 'api_key', 'developer_token']) {
      assert.ok(!dashRaw.includes('"' + secretKey + '"'), 'Không được lộ ' + secretKey);
    }
    const dash = JSON.parse(dashRaw);
    assert.equal(dash.engine, 'hermes');
    assert.ok(dash.agents.includes('tomec-seo-writer'));
    assert.equal(typeof dash.seoStats?.keywordsTotal, 'number');
    assert.equal(typeof dash.seoStats?.techIssuesOpen?.total, 'number');
    assert.equal(typeof dash.seoStats?.indexCheck?.indexed, 'number');
    assert.equal(typeof dash.seoStats?.publishedPostsCount, 'number');
    assert.ok(dash.localConnections?.ga4 && dash.localConnections?.search_console && dash.localConnections?.pagespeed && dash.localConnections?.sheets && dash.localConnections?.google_ads && dash.localConnections?.keyword_planner && dash.localConnections?.wordpress && dash.localConnections?.facebook && dash.localConnections?.instagram && dash.localConnections?.tiktok && dash.localConnections?.zalo);

    const ctx = await (await fetch(base + '/api/content/' + sample.id)).json();
    assert.equal(ctx.seoImages.length, 1);
    assert.equal((await fetch(base + ctx.seoImages[0].url)).status, 200);
    assert.equal((await fetch(base + '/seo-images/../x/y.png')).status, 404);
    assert.equal((await fetch(base + '/seo-images/a/b/..%2fsecret.png')).status, 404);

    assert.equal((await fetch(base + '/api/skill/tomec-seo-viet-bai')).status, 200);
    assert.equal((await fetch(base + '/api/skill/..')).status, 404);
    assert.equal((await fetch(base + '/api/agent/tomec-seo-writer')).status, 200);
    if (doc) assert.equal((await fetch(base + '/api/doc/' + encodeURIComponent(doc.id))).status, 200);

    const start = await (await fetch(base + '/api/chat', {
      method: 'POST',
      body: JSON.stringify({ session: 'p22-crew', message: 'Rà soát bài này', contentId: sample.id, delegate: true }),
    })).json();
    assert.ok(start.jobId);
    let job = (await (await fetch(base + '/api/jobs')).json()).find(j => j.id === start.jobId);
    assert.equal(job.status, 'pending_approval');
    assert.equal(calls, 0);
    const approveRes = await fetch(base + '/api/jobs/' + start.jobId + '/approve', {
      method: 'POST',
      body: JSON.stringify({ version: job.version }),
    });
    assert.equal(approveRes.status, 200);
    for (let i = 0; i < 40; i++) {
      await new Promise(r => setTimeout(r, 40));
      job = (await (await fetch(base + '/api/jobs')).json()).find(j => j.id === start.jobId);
      if (job && job.status !== 'running') break;
    }
    assert.equal(job.status, 'ready');
    assert.equal(calls, 3);
    assert.equal(job.steps[0].model, 'hermes-test-model');
    assert.equal(job.steps[0].tokens, 15);
  } finally {
    if (prevEngine !== undefined) process.env.TOMEC_TEXT_ENGINE = prevEngine;
    if (prevUrl !== undefined) process.env.HERMES_URL = prevUrl; else delete process.env.HERMES_URL;
    if (prevKey !== undefined) process.env.HERMES_KEY = prevKey; else delete process.env.HERMES_KEY;
    if (prevDb !== undefined) process.env.TOMEC_DB = prevDb;
    await new Promise(r => app.server.close(r));
    app.closeLocal();
    mock.close();
    rmSync(root, { recursive: true, force: true });
  }
});

test('Leader tự động giao việc qua thẻ [[DELEGATE:...]], không lặp tin user và nạp marketingskills', async () => {
  const root = mkdtempSync(join(tmpdir(), 'tomec-auto-'));
  const dest = join(root, 'data/snapshot');
  mkdirSync(dest, { recursive: true });
  for (const f of ['server.mjs', 'crew.mjs', 'production.mjs', 'import-snapshot.mjs']) copyFileSync(f, join(root, f));
  cpSync('data/snapshot/manifest.json', join(dest, 'manifest.json'));
  cpSync('data/snapshot/tomec.db', join(dest, 'tomec.db'));
  cpSync('data/snapshot/assets', join(dest, 'assets'), { recursive: true });
  mkdirSync(join(root, 'data/marketingskills/skills/copywriting'), { recursive: true });
  writeFileSync(join(root, 'data/marketingskills/skills/copywriting/SKILL.md'), '# Copywriting Skill Marker');
  mkdirSync(join(root, 'data/marketingskills/skills/seo-audit'), { recursive: true });
  writeFileSync(join(root, 'data/marketingskills/skills/seo-audit/SKILL.md'), '# SEO Audit Marker');

  const seenBodies = [];
  const responses = [
    'Ok anh, để em giao team xử lý nhé.\n[[DELEGATE: viết lại bài mẫu]]',
    JSON.stringify({ research: false, write: false, brief: 'Rà soát ngắn' }),
    'Bản nháp viết lại bài mẫu',
    JSON.stringify({ pass: true, issues: [], unverified: false, note: 'Đạt kiểm duyệt' }),
    JSON.stringify({ pass: true, issues: [], unverified: false, note: 'Leader chốt' }),
  ];
  let calls = 0;
  const mock = http.createServer(async (req, res) => {
    if (req.url === '/health') return res.end(JSON.stringify({ status: 'ok' }));
    let raw = '';
    for await (const ch of req) raw += ch;
    seenBodies.push(raw);
    const content = responses[calls++] || 'OK';
    res.end(JSON.stringify({ model: 'hermes-auto', choices: [{ message: { content } }], usage: { prompt_tokens: 20, completion_tokens: 8 } }));
  });
  await new Promise(r => mock.listen(0, '127.0.0.1', r));

  const prevEngine = process.env.TOMEC_TEXT_ENGINE;
  const prevUrl = process.env.HERMES_URL;
  const prevKey = process.env.HERMES_KEY;
  const prevDb = process.env.TOMEC_DB;
  process.env.TOMEC_TEXT_ENGINE = 'hermes';
  delete process.env.TOMEC_DB;
  process.env.HERMES_URL = 'http://127.0.0.1:' + mock.address().port;
  process.env.HERMES_KEY = 'fake';

  const app = await import(pathToFileURL(join(root, 'server.mjs')).href + '?auto=' + Math.random());
  await new Promise(r => app.server.listen(0, '127.0.0.1', r));
  const base = 'http://127.0.0.1:' + app.server.address().port;
  try {
    const team = await (await fetch(base + '/api/team')).json();
    assert.equal(team.marketingSkills, 2);

    const chatRes = await (await fetch(base + '/api/chat', {
      method: 'POST',
      body: JSON.stringify({ session: 'auto-1', message: 'Viết lại cho anh bài tổng quan' }),
    })).json();
    assert.ok(chatRes.jobId);
    assert.ok(!chatRes.answer.includes('DELEGATE'));
    assert.match(chatRes.answer, /Ok anh/);
    assert.match(chatRes.answer, /chờ duyệt/i);

    let job = (await (await fetch(base + '/api/jobs')).json()).find(j => j.id === chatRes.jobId);
    assert.equal(job.status, 'pending_approval');
    assert.equal(calls, 1);
    const approveAuto = await fetch(base + '/api/jobs/' + chatRes.jobId + '/approve', {
      method: 'POST',
      body: JSON.stringify({ version: job.version }),
    });
    assert.equal(approveAuto.status, 200);
    for (let i = 0; i < 40; i++) {
      await new Promise(r => setTimeout(r, 40));
      job = (await (await fetch(base + '/api/jobs')).json()).find(j => j.id === chatRes.jobId);
      if (job && job.status !== 'running') break;
    }
    assert.equal(job.status, 'ready');
    assert.ok(seenBodies.some(b => b.includes('SEO Audit Marker')));

    const hist = await (await fetch(base + '/api/history?session=auto-1')).json();
    assert.equal(hist.filter(m => m.role === 'user').length, 1);

    const cfgBefore = await (await fetch(base + '/api/agent-settings')).json();
    assert.equal(cfgBefore.roles.length, 5);
    assert.equal((await fetch(base + '/api/agent-settings', { method: 'POST', body: JSON.stringify({ role: 'Invalid' }) })).status, 400);
    const saved = await (await fetch(base + '/api/agent-settings', {
      method: 'POST',
      body: JSON.stringify({
        role: 'Leader',
        model: 'custom-leader-model',
        skills: ['m:copywriting'],
        docs: [],
        training: 'TRAINING_MARKER_123',
      }),
    })).json();
    assert.equal(saved.model, 'custom-leader-model');
    assert.equal(saved.training, 'TRAINING_MARKER_123');

    seenBodies.length = 0;
    await fetch(base + '/api/chat', {
      method: 'POST',
      body: JSON.stringify({ session: 'cfg-test', message: 'Phân tích ngắn giúp anh' }),
    });
    assert.ok(seenBodies.some(b => b.includes('custom-leader-model') && b.includes('TRAINING_MARKER_123')));

    const socialRaw = await (await fetch(base + '/api/social')).text();
    assert.ok(!socialRaw.includes('token_ciphertext'));
    assert.ok(!socialRaw.includes('secret_ciphertext'));
    const social = JSON.parse(socialRaw);
    assert.ok(Array.isArray(social.connections) && social.connections.length > 0);
    assert.ok(Array.isArray(social.channels) && social.channels.length > 0);
    assert.ok(Array.isArray(social.posts) && social.posts.length > 0);

    seenBodies.length = 0;
    await fetch(base + '/api/chat', {
      method: 'POST',
      body: JSON.stringify({ session: 'social-test', message: 'Tình hình kênh WordPress và bài đã đăng thế nào?' }),
    });
    assert.ok(seenBodies.some(b => b.includes('tomec.vn') && b.includes('wordpress')));

    // Always includes projectBrief + analyticsStatus when port 8807 is offline
    const prevApiUrl = process.env.TOMEC_API_URL;
    process.env.TOMEC_API_URL = 'http://127.0.0.1:1';
    seenBodies.length = 0;
    await fetch(base + '/api/chat', {
      method: 'POST',
      body: JSON.stringify({ session: 'brief-test', message: 'Tình hình traffic dự án hiện tại thế nào?' }),
    });
    assert.ok(seenBodies.some(b => b.includes('TOMEC') && b.includes('techIssuesOpen') && b.includes('8807')));

    // Refresh analytics from mock loopback TOMEC API (8807 replacement)
    const mockApi = http.createServer((req, res) => {
      if (req.url.includes('/ga4')) {
        return res.end(JSON.stringify({
          propertyId: '491282154',
          startDate: '2026-11-25',
          endDate: '2026-12-24',
          totals: { sessions: 4200, totalUsers: 3100, newUsers: 2400, screenPageViews: 8900, keyEvents: 35 },
          channels: [{ key: 'Organic Search', sessions: 2500, totalUsers: 1900 }],
          sources: [],
          pages: [],
        }));
      }
      if (req.url.includes('/search-console')) {
        return res.end(JSON.stringify({
          site: 'https://tomec.vn/',
          startDate: '2026-11-25',
          endDate: '2026-12-24',
          totals: { clicks: 1200, impressions: 25000, ctr: 0.048, position: 9.2 },
          topQueries: [{ key: 'tam soat ung thu', clicks: 310, impressions: 4000, ctr: 0.077, position: 4.1 }],
          topPages: [],
        }));
      }
      res.writeHead(404).end();
    });
    await new Promise(r => mockApi.listen(0, '127.0.0.1', r));
    try {
      process.env.TOMEC_API_URL = 'http://127.0.0.1:' + mockApi.address().port;
      const refRes = await (await fetch(base + '/api/analytics/refresh', { method: 'POST', body: JSON.stringify({ days: 30 }) })).json();
      assert.equal(refRes.ga4.totals.sessions, 4200);
      assert.equal(refRes.gsc.totals.clicks, 1200);

      const socialWithAn = await (await fetch(base + '/api/social')).json();
      assert.equal(socialWithAn.analytics.ga4.totals.sessions, 4200);

      seenBodies.length = 0;
      await fetch(base + '/api/chat', {
        method: 'POST',
        body: JSON.stringify({ session: 'traffic-live', message: 'Tổng hợp traffic GA4 và Search Console' }),
      });
      assert.ok(seenBodies.some(b => b.includes('4200') && b.includes('tam soat ung thu')));
      // Verify full DNA, docsCatalog, and teamRoles are sent to Leader
      assert.ok(seenBodies.some(b => b.includes('forbiddenClaims') && b.includes('docsCatalog') && b.includes('teamRoles')));

      // Verify Leader [[CONFIG_AGENT:...]] updates training while preserving existing skills
      const writerBefore = (await (await fetch(base + '/api/agent-settings')).json()).roles.find(r => r.role === 'Biên tập');
      responses[calls] = 'Ok anh, em đã training lại cho Biên tập.\n[[CONFIG_AGENT: {"role":"Biên tập","training":"TRAINING_FROM_LEADER"}]]';
      const cfgCmdRes = await (await fetch(base + '/api/chat', {
        method: 'POST',
        body: JSON.stringify({ session: 'leader-cmd', message: 'Training lại cho Biên tập viết ngắn gọn hơn' }),
      })).json();
      assert.ok(!cfgCmdRes.answer.includes('CONFIG_AGENT'));
      assert.equal(cfgCmdRes.details.configuredRole, 'Biên tập');
      const writerAfter = (await (await fetch(base + '/api/agent-settings')).json()).roles.find(r => r.role === 'Biên tập');
      assert.equal(writerAfter.training, 'TRAINING_FROM_LEADER');
      assert.deepEqual(writerAfter.skills, writerBefore.skills);

      // Verify [[STOP_JOB:...]] is stripped cleanly without crashing even if job missing
      responses[calls] = 'Ok em dừng việc này.\n[[STOP_JOB: 00000000-0000-0000-0000-000000000000]]';
      const stopRes = await (await fetch(base + '/api/chat', {
        method: 'POST',
        body: JSON.stringify({ session: 'leader-stop', message: 'Dừng việc đang chạy' }),
      })).json();
      assert.ok(!stopRes.answer.includes('STOP_JOB'));

      // Verify knowledge_doc body-search retrieval works (matches words inside body, not just title)
      const docSample = (() => {
        const d = new DatabaseSync(join(dest, 'tomec.db'), { readOnly: true });
        const row = d.prepare('SELECT title,body FROM knowledge_doc LIMIT 1').get();
        d.close();
        return row;
      })();
      if (docSample) {
        const bodyWord = (docSample.body || '').match(/[A-Za-zÀ-ỹ]{6,}/)?.[0] || '';
        if (bodyWord) {
          seenBodies.length = 0;
          await fetch(base + '/api/chat', {
            method: 'POST',
            body: JSON.stringify({ session: 'doc-search', message: 'Cho anh xem tài liệu liên quan ' + bodyWord }),
          });
          assert.ok(seenBodies.some(b => b.includes(docSample.title)));
        }
      }
    } finally {
      mockApi.close();
      if (prevApiUrl !== undefined) process.env.TOMEC_API_URL = prevApiUrl; else delete process.env.TOMEC_API_URL;
    }
  } finally {
    if (prevEngine !== undefined) process.env.TOMEC_TEXT_ENGINE = prevEngine;
    if (prevUrl !== undefined) process.env.HERMES_URL = prevUrl; else delete process.env.HERMES_URL;
    if (prevKey !== undefined) process.env.HERMES_KEY = prevKey; else delete process.env.HERMES_KEY;
    if (prevDb !== undefined) process.env.TOMEC_DB = prevDb;
    await new Promise(r => app.server.close(r));
    app.closeLocal();
    mock.close();
    rmSync(root, { recursive: true, force: true });
  }
});

test('Google dùng quyền đọc mặc định, Ads chỉ khi chọn, không báo kết nối giả', async () => {
  const scopes = ads => new URL(googleAuthUrl({clientId:'id',redirectUri:'https://example.org',state:'state',ads})).searchParams.get('scope');
  assert.match(scopes(false), /spreadsheets.readonly/);
  assert.doesNotMatch(scopes(false), /adwords/);
  assert.match(scopes(true), /adwords/);
  const creds = {client_id:'foo',client_secret:'test',refresh_token:'example'};
  const token = async () => ({ok:true,json:async()=>({access_token:'test'})});
  await assert.rejects(testGoogleAdsDirect(creds, token), /Developer Token/);
  await assert.rejects(testSheetsDirect(creds,token), /bảng tính/);
  await assert.rejects(testPagespeedDirect({publicCheck:true},async url=>{
    assert.equal(new URL(url).searchParams.has('key'),false);
    return {ok:false,status:429,json:async()=>({})};
  }), /429/);
});

test('Ads dùng service account, tách quyền đọc MCC và Keyword Planner',async()=>{
 const {generateKeyPairSync}=await import('node:crypto');
 const {privateKey}=generateKeyPairSync('rsa',{modulusLength:2048});
 const creds={service_account_json:JSON.stringify({client_email:'test@example.com',private_key:privateKey.export({type:'pkcs8',format:'pem'})})};
 const fake=async(url,opts)=>{
   const result=json=>({ok:true,json:async()=>json});
   if(url.includes('/token')){
     assert.equal(new URLSearchParams(opts.body).get('grant_type'),'urn:ietf:params:oauth:grant-type:jwt-bearer');
     return result({access_token:'fake'});
   }
   if(url.endsWith('listAccessibleCustomers'))return result({resourceNames:['customers/100']});
   if(url.endsWith('googleAds:search'))return result({results:[{customerClient:{id:'101',manager:false}},{customerClient:{id:'100',manager:true}}]});
   return {ok:false,status:403,json:async()=>({error:{details:[{errors:[{errorCode:{authorizationError:'DEVELOPER_TOKEN_NOT_APPROVED'}}]}]}})};
 };
 assert.deepEqual((await testGoogleAdsDirect(creds,fake)).customerIds,['101']);
 await assert.rejects(testGoogleAdsDirect({...creds,keywordProbe:true},fake),/Basic/);
});
