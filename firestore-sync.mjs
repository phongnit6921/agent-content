import { createSign } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';

export const SYNC_TABLES = [
  { name: 'content_item', pk: 'id' },
  { name: 'review_score', pk: 'id' },
  { name: 'dna_profile', pk: 'id' },
  { name: 'knowledge_doc', pk: 'id' },
  { name: 'goal', pk: 'id' },
  { name: 'model_usage', pk: 'id' },
  { name: 'content_approval', pk: 'content_id' },
  { name: 'mock_website_publish', pk: 'content_id' },
  { name: 'manual_image', pk: 'file' },
  { name: 'leader_edit_audit', pk: 'id' },
];

export const TOPCOM_SCHEMA = `
  CREATE TABLE IF NOT EXISTS content_item (
    id TEXT PRIMARY KEY,
    biz_id TEXT NOT NULL,
    goal_id TEXT,
    task_id TEXT,
    agent_key TEXT NOT NULL DEFAULT 'writer',
    kind TEXT NOT NULL DEFAULT 'post',
    channel TEXT,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft',
    variant_of TEXT,
    scheduled_at TEXT,
    review_score_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    asset_id TEXT
  );
  CREATE TABLE IF NOT EXISTS review_score (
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
  CREATE TABLE IF NOT EXISTS dna_profile (
    id TEXT PRIMARY KEY,
    biz_id TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'active',
    data TEXT NOT NULL DEFAULT '{}',
    created_by TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
  );
  CREATE TABLE IF NOT EXISTS knowledge_doc (
    id TEXT PRIMARY KEY,
    biz_id TEXT NOT NULL DEFAULT 'topcom',
    title TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'note',
    source TEXT NOT NULL DEFAULT 'manual',
    tags TEXT NOT NULL DEFAULT '[]',
    body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'processed',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
  );
  CREATE TABLE IF NOT EXISTS goal (
    id TEXT PRIMARY KEY,
    biz_id TEXT DEFAULT 'topcom',
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    template TEXT DEFAULT '',
    budget_ads REAL DEFAULT 0,
    status TEXT DEFAULT 'active',
    due_date TEXT,
    created_at TEXT,
    updated_at TEXT
  );
  CREATE TABLE IF NOT EXISTS model_usage (
    id TEXT PRIMARY KEY,
    biz_id TEXT DEFAULT 'topcom',
    model TEXT,
    input INTEGER DEFAULT 0,
    output INTEGER DEFAULT 0,
    cached INTEGER DEFAULT 0,
    cost REAL DEFAULT 0,
    at TEXT
  );
  CREATE TABLE IF NOT EXISTS content_approval (
    content_id TEXT PRIMARY KEY,
    biz_id TEXT,
    title TEXT,
    body TEXT,
    review_score_id TEXT,
    updated_at TEXT,
    approved_at TEXT
  );
  CREATE TABLE IF NOT EXISTS mock_website_publish (
    content_id TEXT PRIMARY KEY,
    biz_id TEXT,
    title TEXT,
    body TEXT,
    review_score_id TEXT,
    published_at TEXT
  );
  CREATE TABLE IF NOT EXISTS manual_image (
    article TEXT,
    revision TEXT,
    file TEXT UNIQUE
  );
  CREATE TABLE IF NOT EXISTS leader_edit_audit (
    id TEXT PRIMARY KEY,
    content_id TEXT,
    before_json TEXT,
    action TEXT,
    at TEXT
  );
`;

function defaultDnaJson() {
  return JSON.stringify({
    company: {
      brand: 'TOPCOM',
      name: 'TOPCOM Piaggio & Vespa',
      website: '',
      hotline: '',
    },
    positioning: 'Hệ thống đại lý chính hãng Piaggio & Vespa TOPCOM.',
    products: [],
  });
}

export function ensureLocalSnapshot({ snapshotDir, sourcePath, projectId = '', seed = true }) {
  mkdirSync(snapshotDir, { recursive: true });
  const db = new DatabaseSync(sourcePath, { timeout: 5000 });
  try {
    db.exec(TOPCOM_SCHEMA);
    if (seed) {
      const dnaCount = db.prepare('SELECT COUNT(*) AS n FROM dna_profile').get().n;
      if (dnaCount === 0) {
        const now = new Date().toISOString();
        db.prepare(
          'INSERT INTO dna_profile(id,biz_id,version,status,data,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)'
        ).run('dna-topcom-1', 'topcom', 1, 'active', defaultDnaJson(), 'bootstrap', now, now);
      }
    }
  } finally {
    db.close();
  }
  const manifestPath = join(snapshotDir, 'manifest.json');
  if (!existsSync(manifestPath)) {
    const manifest = {
      source: projectId ? `firestore:${projectId}` : 'local-bootstrap',
      projectId: projectId || null,
      databaseId: '(default)',
      syncedAt: new Date().toISOString(),
      tables: SYNC_TABLES.map(t => t.name),
    };
    writeFileSync(manifestPath, JSON.stringify(manifest, null, 2), 'utf8');
  }
  return { sourcePath, manifestPath };
}

function base64Url(input) {
  return Buffer.from(input).toString('base64url');
}

function toFirestoreValue(val) {
  if (val === null || val === undefined) return { nullValue: null };
  if (typeof val === 'boolean') return { booleanValue: val };
  if (typeof val === 'number') {
    return Number.isInteger(val) ? { integerValue: String(val) } : { doubleValue: val };
  }
  return { stringValue: String(val) };
}

function fromFirestoreValue(v) {
  if (!v || typeof v !== 'object') return null;
  if ('nullValue' in v) return null;
  if ('booleanValue' in v) return v.booleanValue ? 1 : 0;
  if ('integerValue' in v) return Number(v.integerValue);
  if ('doubleValue' in v) return Number(v.doubleValue);
  if ('stringValue' in v) return v.stringValue;
  if ('timestampValue' in v) return v.timestampValue;
  return JSON.stringify(v);
}

function rowToFields(row) {
  const fields = {};
  for (const [k, v] of Object.entries(row || {})) {
    fields[k] = toFirestoreValue(v);
  }
  return fields;
}

function docToRow(doc) {
  const out = {};
  for (const [k, v] of Object.entries(doc.fields || {})) {
    out[k] = fromFirestoreValue(v);
  }
  return out;
}

function safeDocId(id) {
  return encodeURIComponent(String(id)).replace(/%2F/g, '_');
}

export function createFirestoreSync({
  projectId = process.env.FIREBASE_PROJECT_ID || '',
  credentialsPath = process.env.GOOGLE_APPLICATION_CREDENTIALS || '',
  databaseId = process.env.FIRESTORE_DATABASE_ID || '(default)',
} = {}) {
  let serviceAccount = null;
  let tokenCache = { token: '', exp: 0 };
  let lastError = null;
  let lastSyncAt = null;
  let lastCount = 0;

  if (credentialsPath && existsSync(credentialsPath)) {
    try {
      serviceAccount = JSON.parse(readFileSync(credentialsPath, 'utf8'));
    } catch (err) {
      lastError = `Không đọc được GOOGLE_APPLICATION_CREDENTIALS: ${err.message}`;
    }
  }

  const resolvedProject = projectId || serviceAccount?.project_id || '';
  const enabled = Boolean(
    resolvedProject &&
    serviceAccount?.client_email &&
    serviceAccount?.private_key
  );

  const docsBase = `https://firestore.googleapis.com/v1/projects/${encodeURIComponent(resolvedProject)}/databases/${encodeURIComponent(databaseId)}/documents`;

  async function getAccessToken() {
    if (!enabled) return null;
    const now = Math.floor(Date.now() / 1000);
    if (tokenCache.token && tokenCache.exp > now + 60) return tokenCache.token;

    const header = base64Url(JSON.stringify({ alg: 'RS256', typ: 'JWT' }));
    const payload = base64Url(JSON.stringify({
      iss: serviceAccount.client_email,
      scope: 'https://www.googleapis.com/auth/datastore',
      aud: serviceAccount.token_uri || 'https://oauth2.googleapis.com/token',
      iat: now,
      exp: now + 3600,
    }));
    const signer = createSign('RSA-SHA256');
    signer.update(`${header}.${payload}`);
    signer.end();
    const signature = signer.sign(serviceAccount.private_key, 'base64url');
    const assertion = `${header}.${payload}.${signature}`;

    const res = await fetch(serviceAccount.token_uri || 'https://oauth2.googleapis.com/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        grant_type: 'urn:ietf:params:oauth:grant-type:jwt-bearer',
        assertion,
      }),
    });
    const data = await res.json();
    if (!res.ok || !data.access_token) {
      throw new Error(data.error_description || data.error || `OAuth HTTP ${res.status}`);
    }
    tokenCache = { token: data.access_token, exp: now + Number(data.expires_in || 3600) };
    return tokenCache.token;
  }

  async function listCollection(collection) {
    const token = await getAccessToken();
    const docs = [];
    let pageToken = '';
    do {
      const qs = new URLSearchParams({ pageSize: '300' });
      if (pageToken) qs.set('pageToken', pageToken);
      const res = await fetch(`${docsBase}/${encodeURIComponent(collection)}?${qs}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const text = await res.text();
        throw new Error(`Firestore list ${collection} HTTP ${res.status}: ${text.slice(0, 200)}`);
      }
      const data = await res.json();
      if (Array.isArray(data.documents)) docs.push(...data.documents);
      pageToken = data.nextPageToken || '';
    } while (pageToken);
    return docs;
  }

  async function upsertDoc(collection, docId, row) {
    if (!enabled) return false;
    const token = await getAccessToken();
    const url = `${docsBase}/${encodeURIComponent(collection)}/${safeDocId(docId)}`;
    const res = await fetch(url, {
      method: 'PATCH',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ fields: rowToFields(row) }),
    });
    if (!res.ok) {
      const text = await res.text();
      throw new Error(`Firestore upsert ${collection}/${docId} HTTP ${res.status}: ${text.slice(0, 200)}`);
    }
    return true;
  }

  async function deleteDoc(collection, docId) {
    if (!enabled) return false;
    const token = await getAccessToken();
    const url = `${docsBase}/${encodeURIComponent(collection)}/${safeDocId(docId)}`;
    const res = await fetch(url, {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok && res.status !== 404) {
      const text = await res.text();
      throw new Error(`Firestore delete ${collection}/${docId} HTTP ${res.status}: ${text.slice(0, 200)}`);
    }
    return true;
  }

  async function pullAll(sourcePath) {
    if (!enabled) return { enabled: false, pulled: 0, error: lastError };
    try {
      const db = new DatabaseSync(sourcePath, { timeout: 5000 });
      let pulled = 0;
      try {
        db.exec(TOPCOM_SCHEMA);
        for (const table of SYNC_TABLES) {
          const validCols = new Set(
            db.prepare(`PRAGMA table_info(${table.name})`).all().map(c => c.name)
          );
          const docs = await listCollection(table.name);
          for (const doc of docs) {
            const raw = docToRow(doc);
            const cols = Object.keys(raw).filter(k => validCols.has(k));
            if (!cols.length || !cols.includes(table.pk)) continue;
            const placeholders = cols.map(() => '?').join(',');
            db.prepare(`INSERT OR REPLACE INTO ${table.name}(${cols.join(',')}) VALUES(${placeholders})`)
              .run(...cols.map(c => raw[c]));
            pulled++;
          }
        }
      } finally {
        db.close();
      }
      lastSyncAt = new Date().toISOString();
      lastCount = pulled;
      lastError = null;
      return { enabled: true, pulled, syncedAt: lastSyncAt };
    } catch (err) {
      lastError = err.message;
      return { enabled: true, pulled: 0, error: err.message };
    }
  }

  async function pushAll(sourcePath) {
    if (!enabled) return { enabled: false, pushed: 0, error: lastError };
    try {
      const db = new DatabaseSync(sourcePath, { readOnly: true, timeout: 5000 });
      let pushed = 0;
      try {
        for (const table of SYNC_TABLES) {
          const exists = db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?").get(table.name);
          if (!exists) continue;
          const allRows = db.prepare(`SELECT * FROM ${table.name}`).all();
          for (const row of allRows) {
            const id = row[table.pk];
            if (id === null || id === undefined || id === '') continue;
            await upsertDoc(table.name, id, row);
            pushed++;
          }
        }
      } finally {
        db.close();
      }
      lastSyncAt = new Date().toISOString();
      lastCount = pushed;
      lastError = null;
      return { enabled: true, pushed, syncedAt: lastSyncAt };
    } catch (err) {
      lastError = err.message;
      return { enabled: true, pushed: 0, error: err.message };
    }
  }

  function status() {
    return {
      enabled,
      projectId: resolvedProject || null,
      databaseId,
      credentialsConfigured: Boolean(serviceAccount?.client_email),
      lastSyncAt,
      lastCount,
      lastError,
    };
  }

  return { enabled, projectId: resolvedProject, status, pullAll, pushAll, upsertDoc, deleteDoc };
}
