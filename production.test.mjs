import test from 'node:test';
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { production } from './production.mjs';

function makeDb() {
  const db = new DatabaseSync(':memory:');
  db.exec(`
    CREATE TABLE content_item (
      id TEXT PRIMARY KEY,
      biz_id TEXT,
      title TEXT,
      body TEXT,
      status TEXT,
      review_score_id TEXT,
      updated_at TEXT
    );
    CREATE TABLE review_score (
      id TEXT PRIMARY KEY,
      biz_id TEXT,
      subject_type TEXT,
      subject_id TEXT,
      rubric_key TEXT,
      rubric_version INTEGER,
      total REAL,
      verdict TEXT,
      result TEXT,
      created_at TEXT,
      updated_at TEXT
    );
  `);
  db.prepare(
    'INSERT INTO content_item VALUES (?,?,?,?,?,?,?)'
  ).run('a1', 'biz1', 'Bài thử', 'Nội dung bài viết mẫu đủ dài để chấm điểm.', 'draft', null, '2026-01-01T00:00:00.000Z');
  return db;
}

test('research và write trả về text xem trước, không sửa DB', async () => {
  const db = makeDb();
  const r = await production(db, 'a1', { action: 'research', updatedAt: '2026-01-01T00:00:00.000Z', topic: 'SEO y khoa' }, async p => {
    assert.match(p, /SEO y khoa/);
    return 'Nghiên cứu xong';
  });
  assert.deepEqual(r, { text: 'Nghiên cứu xong' });

  const w = await production(db, 'a1', { action: 'write', updatedAt: '2026-01-01T00:00:00.000Z' }, async () => 'Bản nháp mới');
  assert.deepEqual(w, { text: 'Bản nháp mới' });

  const item = db.prepare('SELECT body,status,review_score_id FROM content_item WHERE id=?').get('a1');
  assert.equal(item.status, 'draft');
  assert.equal(item.review_score_id, null);
  db.close();
});

test('kiểm tra updatedAt trước và sau async generate', async () => {
  const db = makeDb();
  await assert.rejects(
    () => production(db, 'a1', { action: 'research', updatedAt: 'stale' }, async () => 'x'),
    /thay đổi/
  );
  await assert.rejects(
    () => production(db, 'a1', { action: 'score', updatedAt: '2026-01-01T00:00:00.000Z' }, async () => {
      db.prepare('UPDATE content_item SET updated_at=? WHERE id=?').run('2026-01-02T00:00:00.000Z', 'a1');
      return JSON.stringify({ total: 90, fatalFindings: [], verdict: 'pass' });
    }),
    /thay đổi/
  );
  assert.equal(db.prepare('SELECT COUNT(*) AS c FROM review_score').get().c, 0);
  db.close();
});

test('score pass >=85 không blocker -> awaiting_approval, sau đó approve và publish idempotent', async () => {
  const db = makeDb();
  const s = await production(
    db,
    'a1',
    { action: 'score', updatedAt: '2026-01-01T00:00:00.000Z' },
    async () => '```json\n{"total":88,"fatalFindings":[],"verdict":"pass","summary":"Tốt"}\n```'
  );
  assert.equal(s.verdict, 'pass');
  assert.equal(s.status, 'awaiting_approval');

  const review = db.prepare('SELECT * FROM review_score WHERE id=?').get(s.reviewScoreId);
  assert.equal(review.biz_id, 'biz1');
  assert.equal(review.subject_type, 'content_item');
  assert.equal(review.subject_id, 'a1');
  assert.equal(review.rubric_key, 'seo_article');
  assert.equal(review.rubric_version, 1);
  assert.equal(review.total, 88);
  assert.equal(review.verdict, 'pass');

  await assert.rejects(
    () => production(db, 'a1', { action: 'publish' }),
    /được duyệt/
  );

  const ap = await production(db, 'a1', { action: 'approve', updatedAt: s.updatedAt });
  assert.equal(ap.status, 'approved');

  const p1 = await production(db, 'a1', { action: 'publish' });
  assert.equal(p1.status, 'published');
  assert.equal(p1.alreadyPublished, false);

  const p2 = await production(db, 'a1', { action: 'publish' });
  assert.equal(p2.status, 'published');
  assert.equal(p2.alreadyPublished, true);
  assert.equal(p2.publishedAt, p1.publishedAt);
  assert.equal(db.prepare('SELECT COUNT(*) AS c FROM mock_website_publish').get().c, 1);
  db.close();
});

test('score thất bại nếu <85 hoặc có fatalFindings dù AI khai pass -> blocked', async () => {
  const db = makeDb();
  const s1 = await production(
    db,
    'a1',
    { action: 'score', updatedAt: '2026-01-01T00:00:00.000Z' },
    async () => JSON.stringify({ total: 84.9, fatalFindings: [], verdict: 'pass' })
  );
  assert.equal(s1.verdict, 'fail');
  assert.equal(s1.status, 'blocked');

  // Chỉnh sửa bài để chuyển sang in_review trước khi chấm lại
  const editedAt = '2026-01-02T00:00:00.000Z';
  db.prepare("UPDATE content_item SET body='Nội dung đã chỉnh sửa để chấm lại.',status='in_review',review_score_id=NULL,updated_at=? WHERE id='a1'").run(editedAt);

  const s2 = await production(
    db,
    'a1',
    { action: 'score', updatedAt: editedAt },
    async () => JSON.stringify({ total: 95, fatalFindings: ['Thiếu nguồn y khoa'], verdict: 'pass' })
  );
  assert.equal(s2.verdict, 'fail');
  assert.equal(s2.status, 'blocked');

  await assert.rejects(
    () => production(db, 'a1', { action: 'approve', updatedAt: s2.updatedAt }),
    /chờ duyệt/
  );
  db.close();
});

test('score validate JSON nghiêm ngặt', async () => {
  const db = makeDb();
  for (const bad of ['không phải json', '{"total":101,"fatalFindings":[]}', '{"total":-1,"fatalFindings":[]}', '{"total":"90","fatalFindings":[]}', '{"total":90,"fatalFindings":"lỗi"}']) {
    await assert.rejects(
      () => production(db, 'a1', { action: 'score', updatedAt: '2026-01-01T00:00:00.000Z' }, async () => bad)
    );
  }
  assert.equal(db.prepare('SELECT COUNT(*) AS c FROM review_score').get().c, 0);
  db.close();
});

test('approve từ chối phiếu chấm sai bài/biz hoặc có blocker', async () => {
  const db = makeDb();
  const now = '2026-01-01T00:00:00.000Z';
  db.prepare('INSERT INTO review_score VALUES (?,?,?,?,?,?,?,?,?,?,?)').run(
    'r_wrong_biz', 'biz2', 'content_item', 'a1', 'seo_article', 1, 90, 'pass', JSON.stringify({ total: 90, fatalFindings: [], verdict: 'pass' }), now, now
  );
  db.prepare("UPDATE content_item SET status='awaiting_approval',review_score_id='r_wrong_biz' WHERE id='a1'").run();
  await assert.rejects(
    () => production(db, 'a1', { action: 'approve', updatedAt: now }),
    /không khớp/
  );

  db.prepare('INSERT INTO review_score VALUES (?,?,?,?,?,?,?,?,?,?,?)').run(
    'r_blocker', 'biz1', 'content_item', 'a1', 'seo_article', 1, 90, 'pass', JSON.stringify({ total: 90, fatalFindings: ['Lỗi'], verdict: 'pass' }), now, now
  );
  db.prepare("UPDATE content_item SET review_score_id='r_blocker' WHERE id='a1'").run();
  await assert.rejects(
    () => production(db, 'a1', { action: 'approve', updatedAt: now }),
    /blocker/
  );
  db.close();
});

test('chỉnh sửa làm mất hiệu lực approve/publish và từ chối thao tác không hợp lệ', async () => {
  const db = makeDb();
  const s = await production(
    db,
    'a1',
    { action: 'score', updatedAt: '2026-01-01T00:00:00.000Z' },
    async () => JSON.stringify({ total: 92, fatalFindings: [] })
  );
  const ap = await production(db, 'a1', { action: 'approve', updatedAt: s.updatedAt });
  assert.equal(ap.status, 'approved');

  // Giả lập edit bài viết làm reset status & review_score_id
  db.prepare("UPDATE content_item SET body='Nội dung đã sửa',status='in_review',review_score_id=NULL,updated_at='2026-01-03T00:00:00.000Z' WHERE id='a1'").run();
  await assert.rejects(
    () => production(db, 'a1', { action: 'publish' }),
    /được duyệt/
  );
  await assert.rejects(
    () => production(db, 'a1', { action: 'unknown', updatedAt: '2026-01-03T00:00:00.000Z' }),
    /không hợp lệ/
  );
  db.close();
});

test('từ chối verdict fail rõ ràng dù điểm cao và không chấp nhận verdict lạ', async () => {
  const db = makeDb();
  const s = await production(
    db,
    'a1',
    { action: 'score', updatedAt: '2026-01-01T00:00:00.000Z' },
    async () => JSON.stringify({ total: 95, fatalFindings: [], verdict: 'fail' })
  );
  assert.equal(s.verdict, 'fail');
  assert.equal(s.status, 'blocked');

  await assert.rejects(
    () => production(db, 'a1', { action: 'approve', updatedAt: s.updatedAt }),
    /chờ duyệt/
  );

  const editedAt = '2026-01-02T00:00:00.000Z';
  db.prepare("UPDATE content_item SET status='in_review',review_score_id=NULL,updated_at=? WHERE id='a1'").run(editedAt);
  await assert.rejects(
    () => production(db, 'a1', { action: 'score', updatedAt: editedAt }, async () => JSON.stringify({ total: 95, fatalFindings: [], verdict: 'maybe' })),
    /verdict/
  );
  db.close();
});

test('từ chối phiếu chấm có result.total hoặc result.verdict không khớp cột review_score', async () => {
  const db = makeDb();
  const now = '2026-01-01T00:00:00.000Z';
  db.prepare('INSERT INTO review_score VALUES (?,?,?,?,?,?,?,?,?,?,?)').run(
    'r_bad_total', 'biz1', 'content_item', 'a1', 'seo_article', 1, 90, 'pass', JSON.stringify({ total: 70, fatalFindings: [], verdict: 'pass' }), now, now
  );
  db.prepare("UPDATE content_item SET status='awaiting_approval',review_score_id='r_bad_total' WHERE id='a1'").run();
  await assert.rejects(
    () => production(db, 'a1', { action: 'approve', updatedAt: now }),
    /không khớp/
  );

  db.prepare('INSERT INTO review_score VALUES (?,?,?,?,?,?,?,?,?,?,?)').run(
    'r_bad_verdict', 'biz1', 'content_item', 'a1', 'seo_article', 1, 90, 'pass', JSON.stringify({ total: 90, fatalFindings: [], verdict: 'fail' }), now, now
  );
  db.prepare("UPDATE content_item SET review_score_id='r_bad_verdict' WHERE id='a1'").run();
  await assert.rejects(
    () => production(db, 'a1', { action: 'approve', updatedAt: now }),
    /không khớp/
  );
  db.close();
});

test('publish yêu cầu bản ghi content_approval khớp chính xác title, body, review_score_id và updated_at', async () => {
  const db = makeDb();
  const now = '2026-01-01T00:00:00.000Z';
  db.prepare('INSERT INTO review_score VALUES (?,?,?,?,?,?,?,?,?,?,?)').run(
    'r_ok', 'biz1', 'content_item', 'a1', 'seo_article', 1, 90, 'pass', JSON.stringify({ total: 90, fatalFindings: [], verdict: 'pass' }), now, now
  );
  db.prepare("UPDATE content_item SET status='approved',review_score_id='r_ok' WHERE id='a1'").run();
  await assert.rejects(
    () => production(db, 'a1', { action: 'publish' }),
    /phê duyệt/
  );

  db.prepare("UPDATE content_item SET status='awaiting_approval',review_score_id='r_ok',updated_at=? WHERE id='a1'").run(now);
  const ap = await production(db, 'a1', { action: 'approve', updatedAt: now });

  // Sửa title sau approve
  db.prepare("UPDATE content_item SET title='Tiêu đề bị sửa' WHERE id='a1'").run();
  await assert.rejects(() => production(db, 'a1', { action: 'publish' }), /phê duyệt/);

  // Khôi phục title, sửa body sau approve
  db.prepare("UPDATE content_item SET title='Bài thử',body='Nội dung bị sửa' WHERE id='a1'").run();
  await assert.rejects(() => production(db, 'a1', { action: 'publish' }), /phê duyệt/);

  // Khôi phục body, sửa review_score_id sau approve
  db.prepare('INSERT INTO review_score VALUES (?,?,?,?,?,?,?,?,?,?,?)').run(
    'r_ok_2', 'biz1', 'content_item', 'a1', 'seo_article', 1, 91, 'pass', JSON.stringify({ total: 91, fatalFindings: [], verdict: 'pass' }), now, now
  );
  db.prepare("UPDATE content_item SET body='Nội dung bài viết mẫu đủ dài để chấm điểm.',review_score_id='r_ok_2' WHERE id='a1'").run();
  await assert.rejects(() => production(db, 'a1', { action: 'publish' }), /phê duyệt/);

  // Khôi phục review_score_id, sửa updated_at sau approve
  db.prepare("UPDATE content_item SET review_score_id='r_ok',updated_at='2026-01-05T00:00:00.000Z' WHERE id='a1'").run();
  await assert.rejects(() => production(db, 'a1', { action: 'publish' }), /phê duyệt/);

  // Khôi phục updated_at đúng -> publish thành công
  db.prepare('UPDATE content_item SET updated_at=? WHERE id=?').run(ap.updatedAt, 'a1');
  const pub = await production(db, 'a1', { action: 'publish' });
  assert.equal(pub.status, 'published');
  db.close();
});

test('republish bản đã duyệt mới cập nhật nội dung mock_website_publish thay vì bỏ qua', async () => {
  const db = makeDb();
  const s1 = await production(
    db,
    'a1',
    { action: 'score', updatedAt: '2026-01-01T00:00:00.000Z' },
    async () => JSON.stringify({ total: 88, fatalFindings: [], verdict: 'pass' })
  );
  await production(db, 'a1', { action: 'approve', updatedAt: s1.updatedAt });
  const p1 = await production(db, 'a1', { action: 'publish' });
  assert.equal(p1.status, 'published');
  assert.equal(p1.alreadyPublished, false);
  assert.equal(p1.republished, false);

  // Sửa bài sang phiên bản mới -> score -> approve -> republish
  const editedAt = '2026-01-04T00:00:00.000Z';
  db.prepare("UPDATE content_item SET title='Bài thử v2',body='Nội dung phiên bản 2 đã cập nhật.',status='in_review',review_score_id=NULL,updated_at=? WHERE id='a1'").run(editedAt);
  const s2 = await production(
    db,
    'a1',
    { action: 'score', updatedAt: editedAt },
    async () => JSON.stringify({ total: 94, fatalFindings: [], verdict: 'pass' })
  );
  await production(db, 'a1', { action: 'approve', updatedAt: s2.updatedAt });
  const p2 = await production(db, 'a1', { action: 'publish' });
  assert.equal(p2.status, 'published');
  assert.equal(p2.alreadyPublished, false);
  assert.equal(p2.republished, true);

  const row = db.prepare('SELECT title,body,review_score_id,published_at FROM mock_website_publish WHERE content_id=?').get('a1');
  assert.equal(row.title, 'Bài thử v2');
  assert.equal(row.body, 'Nội dung phiên bản 2 đã cập nhật.');
  assert.equal(row.review_score_id, s2.reviewScoreId);
  assert.equal(row.published_at, p2.publishedAt);
  assert.equal(db.prepare('SELECT COUNT(*) AS c FROM mock_website_publish').get().c, 1);
  db.close();
});

test('chặn chấm điểm bài đang blocked cho đến khi người dùng chỉnh sửa sang in_review', async () => {
  const db = makeDb();
  const s1 = await production(
    db,
    'a1',
    { action: 'score', updatedAt: '2026-01-01T00:00:00.000Z' },
    async () => JSON.stringify({ total: 70, fatalFindings: [], verdict: 'fail' })
  );
  assert.equal(s1.status, 'blocked');

  let called = false;
  await assert.rejects(
    () => production(db, 'a1', { action: 'score', updatedAt: s1.updatedAt }, async () => {
      called = true;
      return JSON.stringify({ total: 95, fatalFindings: [], verdict: 'pass' });
    }),
    /blocked/
  );
  assert.equal(called, false);
  assert.equal(db.prepare('SELECT COUNT(*) AS c FROM review_score').get().c, 1);

  const editedAt = '2026-01-02T00:00:00.000Z';
  db.prepare("UPDATE content_item SET body='Nội dung đã sửa sau khi blocked.',status='in_review',review_score_id=NULL,updated_at=? WHERE id='a1'").run(editedAt);
  const s2 = await production(
    db,
    'a1',
    { action: 'score', updatedAt: editedAt },
    async () => JSON.stringify({ total: 91, fatalFindings: [], verdict: 'pass' })
  );
  assert.equal(s2.verdict, 'pass');
  assert.equal(s2.status, 'awaiting_approval');
  db.close();
});
