import { randomUUID } from 'node:crypto';

const ERR_NOT_FOUND = 'Không tìm thấy bài';
const ERR_STALE = 'Bài đã thay đổi. Hãy mở lại trước khi thao tác.';
const ERR_INVALID_ACTION = 'Thao tác không hợp lệ';
const ERR_NO_GENERATE = 'Chưa cung cấp hàm tạo nội dung AI';
const ERR_AI_EMPTY = 'AI không trả về nội dung hợp lệ';

function getItem(db, id) {
  const item = db
    .prepare('SELECT id,biz_id,title,body,status,review_score_id,updated_at FROM content_item WHERE id=?')
    .get(id);
  if (!item) throw Error(ERR_NOT_FOUND);
  return item;
}

function assertFresh(item, updatedAt) {
  if (typeof updatedAt !== 'string' || updatedAt !== item.updated_at) {
    throw Error(ERR_STALE);
  }
}

function parseScoreJson(raw) {
  if (typeof raw !== 'string' || !raw.trim()) throw Error('AI không trả về kết quả chấm điểm');
  const trimmed = raw.trim();
  const fenced = trimmed.match(/^```(?:json)?\s*([\s\S]*?)\s*```$/i);
  let parsed;
  try {
    parsed = JSON.parse(fenced ? fenced[1] : trimmed);
  } catch {
    throw Error('Kết quả chấm điểm không phải JSON hợp lệ');
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw Error('Kết quả chấm điểm phải là đối tượng JSON');
  }
  if (typeof parsed.total !== 'number' || !Number.isFinite(parsed.total) || parsed.total < 0 || parsed.total > 100) {
    throw Error('Điểm chấm phải là số từ 0 đến 100');
  }
  if (!Array.isArray(parsed.fatalFindings)) {
    throw Error('fatalFindings phải là một mảng');
  }
  if (parsed.verdict !== undefined && parsed.verdict !== 'pass' && parsed.verdict !== 'fail') {
    throw Error('verdict phải là pass hoặc fail');
  }
  const verdict = parsed.verdict !== 'fail' && parsed.total >= 85 && parsed.fatalFindings.length === 0 ? 'pass' : 'fail';
  return {
    total: parsed.total,
    fatalFindings: parsed.fatalFindings,
    verdict,
    result: JSON.stringify({ ...parsed, total: parsed.total, fatalFindings: parsed.fatalFindings, verdict }),
  };
}

function assertValidReview(db, item) {
  if (!item.review_score_id) throw Error('Bài chưa có phiếu chấm hợp lệ');
  const review = db
    .prepare('SELECT id,biz_id,subject_type,subject_id,total,verdict,result FROM review_score WHERE id=?')
    .get(item.review_score_id);
  if (!review) throw Error('Không tìm thấy phiếu chấm');
  if (review.subject_type !== 'content_item' || review.subject_id !== item.id || review.biz_id !== item.biz_id) {
    throw Error('Phiếu chấm không khớp với bài viết');
  }
  if (typeof review.total !== 'number' || !Number.isFinite(review.total) || review.total < 85 || review.total > 100) {
    throw Error('Điểm chấm chưa đạt tối thiểu 85');
  }
  if (review.verdict !== 'pass') {
    throw Error('Phiếu chấm chưa đạt yêu cầu');
  }
  let result;
  try {
    result = JSON.parse(review.result);
  } catch {
    throw Error('Dữ liệu phiếu chấm không hợp lệ');
  }
  if (!result || typeof result !== 'object' || Array.isArray(result) || !Array.isArray(result.fatalFindings) || result.fatalFindings.length > 0) {
    throw Error('Phiếu chấm còn lỗi nghiêm trọng (blocker)');
  }
  if (typeof result.total !== 'number' || !Number.isFinite(result.total) || result.total !== review.total) {
    throw Error('Dữ liệu điểm chấm trong phiếu không khớp');
  }
  if (result.verdict !== review.verdict) {
    throw Error('Dữ liệu kết luận trong phiếu chấm không khớp');
  }
  return review;
}

function ensureApprovalTable(db) {
  db.exec(
    'CREATE TABLE IF NOT EXISTS content_approval (content_id TEXT PRIMARY KEY, biz_id TEXT, title TEXT, body TEXT, review_score_id TEXT, updated_at TEXT, approved_at TEXT)'
  );
}

function withTx(db, fn) {
  db.exec('BEGIN IMMEDIATE');
  try {
    const out = fn();
    db.exec('COMMIT');
    return out;
  } catch (e) {
    try { db.exec('ROLLBACK'); } catch {}
    throw e;
  }
}

export async function production(db, id, body, generate) {
  if (typeof id !== 'string' || !id.trim()) throw Error('Mã bài không hợp lệ');
  if (!body || typeof body !== 'object' || Array.isArray(body)) throw Error('Yêu cầu không hợp lệ');
  const { action, updatedAt, topic } = body;
  if (!['research', 'write', 'score', 'approve', 'publish'].includes(action)) {
    throw Error(ERR_INVALID_ACTION);
  }

  if (action === 'research' || action === 'write' || action === 'score') {
    if (typeof generate !== 'function') throw Error(ERR_NO_GENERATE);
    const before = getItem(db, id);
    assertFresh(before, updatedAt);
    const topicLine = typeof topic === 'string' && topic.trim() ? `\nChủ đề: ${topic.trim()}` : '';

    if (action === 'research') {
      const prompt = `Nghiên cứu từ khóa và dàn ý cho bài viết sau (trả về tiếng Việt, chỉ bản nháp).\nTiêu đề: ${before.title}${topicLine}\nNội dung hiện tại:\n${before.body || ''}`;
      const text = await generate(prompt);
      if (typeof text !== 'string' || !text.trim()) throw Error(ERR_AI_EMPTY);
      assertFresh(getItem(db, id), updatedAt);
      return { text };
    }

    if (action === 'write') {
      const prompt = `Viết bản nháp bài viết SEO bằng tiếng Việt (chỉ bản nháp xem trước).\nTiêu đề: ${before.title}${topicLine}\nNội dung hiện tại:\n${before.body || ''}`;
      const text = await generate(prompt);
      if (typeof text !== 'string' || !text.trim()) throw Error(ERR_AI_EMPTY);
      assertFresh(getItem(db, id), updatedAt);
      return { text };
    }

    if (before.status === 'blocked') {
      throw Error('Bài đang bị khóa (blocked). Hãy chỉnh sửa để chuyển sang in_review trước khi chấm lại');
    }
    if (typeof before.body !== 'string' || !before.body.trim()) {
      throw Error('Bài chưa có nội dung để chấm điểm');
    }
    const prompt = `Chấm điểm bài viết sau và CHỈ trả về JSON hợp lệ dạng {"total":0-100,"fatalFindings":[],"verdict":"pass"|"fail","summary":""}.\nTiêu đề: ${before.title}${topicLine}\nNội dung:\n${before.body}`;
    const raw = await generate(prompt);
    const scored = parseScoreJson(raw);

    return withTx(db, () => {
      const current = getItem(db, id);
      assertFresh(current, updatedAt);
      if (current.status === 'blocked') {
        throw Error('Bài đang bị khóa (blocked). Hãy chỉnh sửa để chuyển sang in_review trước khi chấm lại');
      }
      const reviewId = randomUUID();
      const now = new Date().toISOString();
      const nextStatus = scored.verdict === 'pass' ? 'awaiting_approval' : 'blocked';
      db.prepare(
        'INSERT INTO review_score (id,biz_id,subject_type,subject_id,rubric_key,rubric_version,total,verdict,result,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)'
      ).run(
        reviewId,
        current.biz_id,
        'content_item',
        current.id,
        'seo_article',
        1,
        scored.total,
        scored.verdict,
        scored.result,
        now,
        now
      );
      db.prepare('UPDATE content_item SET status=?,review_score_id=?,updated_at=? WHERE id=?').run(
        nextStatus,
        reviewId,
        now,
        current.id
      );
      return {
        ok: true,
        id: current.id,
        reviewScoreId: reviewId,
        total: scored.total,
        verdict: scored.verdict,
        fatalFindings: scored.fatalFindings,
        status: nextStatus,
        updatedAt: now,
      };
    });
  }

  if (action === 'approve') {
    ensureApprovalTable(db);
    return withTx(db, () => {
      const current = getItem(db, id);
      assertFresh(current, updatedAt);
      if (current.status !== 'awaiting_approval') {
        throw Error('Bài phải ở trạng thái chờ duyệt trước khi phê duyệt');
      }
      const review = assertValidReview(db, current);
      const now = new Date().toISOString();
      db.prepare("UPDATE content_item SET status='approved',updated_at=? WHERE id=?").run(now, current.id);
      db.prepare(
        `INSERT INTO content_approval (content_id,biz_id,title,body,review_score_id,updated_at,approved_at)
         VALUES (?,?,?,?,?,?,?)
         ON CONFLICT(content_id) DO UPDATE SET
           biz_id=excluded.biz_id,
           title=excluded.title,
           body=excluded.body,
           review_score_id=excluded.review_score_id,
           updated_at=excluded.updated_at,
           approved_at=excluded.approved_at`
      ).run(current.id, current.biz_id, current.title, current.body, review.id, now, now);
      return { ok: true, id: current.id, status: 'approved', reviewScoreId: review.id, updatedAt: now };
    });
  }

  ensureApprovalTable(db);
  db.exec(
    'CREATE TABLE IF NOT EXISTS mock_website_publish (content_id TEXT PRIMARY KEY, biz_id TEXT, title TEXT, body TEXT, review_score_id TEXT, published_at TEXT)'
  );
  return withTx(db, () => {
    const current = getItem(db, id);
    const existing = db
      .prepare('SELECT content_id,published_at FROM mock_website_publish WHERE content_id=?')
      .get(current.id);
    if (existing && current.status === 'published') {
      return { ok: true, id: current.id, status: 'published', alreadyPublished: true, publishedAt: existing.published_at };
    }
    if (current.status !== 'approved') {
      throw Error('Chỉ được xuất bản bài đã được duyệt');
    }
    const review = assertValidReview(db, current);
    const approval = db
      .prepare('SELECT content_id,biz_id,title,body,review_score_id,updated_at,approved_at FROM content_approval WHERE content_id=?')
      .get(current.id);
    if (
      !approval ||
      approval.biz_id !== current.biz_id ||
      approval.title !== current.title ||
      approval.body !== current.body ||
      approval.review_score_id !== review.id ||
      approval.updated_at !== current.updated_at
    ) {
      throw Error('Thiếu phê duyệt hợp lệ khớp nội dung và phiên bản hiện tại');
    }
    const now = new Date().toISOString();
    db.prepare(
      `INSERT INTO mock_website_publish (content_id,biz_id,title,body,review_score_id,published_at)
       VALUES (?,?,?,?,?,?)
       ON CONFLICT(content_id) DO UPDATE SET
         biz_id=excluded.biz_id,
         title=excluded.title,
         body=excluded.body,
         review_score_id=excluded.review_score_id,
         published_at=excluded.published_at`
    ).run(current.id, current.biz_id, current.title, current.body, review.id, now);
    const saved = db
      .prepare('SELECT published_at FROM mock_website_publish WHERE content_id=?')
      .get(current.id);
    db.prepare("UPDATE content_item SET status='published',updated_at=? WHERE id=?").run(now, current.id);
    return {
      ok: true,
      id: current.id,
      status: 'published',
      alreadyPublished: false,
      republished: Boolean(existing),
      publishedAt: saved.published_at,
      updatedAt: now,
    };
  });
}
