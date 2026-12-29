import { execFile } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { delimiter, join } from 'node:path';
import { homedir } from 'node:os';

const TTL_MS = 60_000;
let agyCache = null;
let codexCache = null;

function findAgyCommand() {
  const configured = process.env.ANTIGRAVITY_CLI_PATH?.trim();
  if (configured && existsSync(configured)) return configured;
  const localAgy = join(process.env.LOCALAPPDATA || '', 'agy', 'bin', 'agy.exe');
  if (localAgy && existsSync(localAgy)) return localAgy;
  const names = process.platform === 'win32' ? ['agy.exe', 'agy.cmd'] : ['agy'];
  const dirs = [...(process.env.PATH || '').split(delimiter), join(homedir(), '.local', 'bin')];
  for (const d of dirs) {
    if (!d) continue;
    for (const n of names) {
      const p = join(d, n);
      if (existsSync(p)) return p;
    }
  }
  return null;
}

function parseAgyBucket(b) {
  if (!b || typeof b !== 'object') return null;
  const frac = Number(b.remaining_fraction);
  if (!Number.isFinite(frac)) return null;
  const remainingPercent = Math.max(0, Math.min(100, Math.round(frac * 100)));
  const resetAt = typeof b.reset_time === 'string' && b.reset_time ? b.reset_time : null;
  const resetAfterSeconds = resetAt ? Math.max(0, Math.round((new Date(resetAt).getTime() - Date.now()) / 1000)) : 0;
  return {
    id: String(b.id || ''),
    window: String(b.window || ''),
    remainingPercent,
    usedPercent: 100 - remainingPercent,
    disabled: Boolean(b.disabled),
    resetAt,
    resetAfterSeconds,
  };
}

export function parseAgyQuotaPayload(raw) {
  const fetchedAt = new Date().toISOString();
  try {
    const parsed = JSON.parse(raw);
    const rawGroups = Array.isArray(parsed?.command?.data?.groups) ? parsed.command.data.groups : [];
    const groups = rawGroups.map(g => {
      const buckets = Array.isArray(g?.buckets) ? g.buckets : [];
      return {
        name: String(g?.name || 'Models'),
        fiveHour: parseAgyBucket(buckets.find(b => b?.window === '5h' || /5h/i.test(String(b?.id || '')))),
        weekly: parseAgyBucket(buckets.find(b => b?.window === 'weekly' || /weekly/i.test(String(b?.id || '')))),
      };
    });
    const primary = groups.find(g => /gemini/i.test(g.name)) || groups[0] || null;
    return {
      available: Boolean(primary && (primary.fiveHour || primary.weekly)),
      fiveHour: primary?.fiveHour || null,
      weekly: primary?.weekly || null,
      groups,
      fetchedAt,
    };
  } catch {
    return { available: false, fiveHour: null, weekly: null, groups: [], fetchedAt, error: 'Chưa đọc được hạn mức Antigravity' };
  }
}

function parseCodexWindow(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const used = Number(raw.used_percent);
  if (!Number.isFinite(used)) return null;
  const usedPercent = Math.max(0, Math.min(100, Math.round(used)));
  const resetAfterSeconds = Math.max(0, Math.round(Number(raw.reset_after_seconds ?? 0) || 0));
  const epoch = Number(raw.reset_at);
  const resetAt = Number.isFinite(epoch) && epoch > 0 ? new Date(epoch * 1000).toISOString() : null;
  return {
    usedPercent,
    remainingPercent: 100 - usedPercent,
    windowSeconds: Math.max(0, Math.round(Number(raw.limit_window_seconds ?? 0) || 0)),
    resetAfterSeconds,
    resetAt,
  };
}

export function parseCodexQuotaPayload(raw) {
  const rl = raw?.rate_limit || {};
  const fiveHour = parseCodexWindow(rl.primary_window);
  const weekly = parseCodexWindow(rl.secondary_window);
  return {
    available: Boolean(fiveHour || weekly),
    plan: typeof raw?.plan_type === 'string' ? raw.plan_type : null,
    limitReached: Boolean(rl.limit_reached),
    fiveHour,
    weekly,
    fetchedAt: new Date().toISOString(),
  };
}

export async function fetchAntigravityQuota(force = false) {
  if (!force && agyCache && Date.now() - agyCache.at < TTL_MS) return agyCache.data;
  const cmd = findAgyCommand();
  if (!cmd) {
    return { available: false, fiveHour: null, weekly: null, groups: [], fetchedAt: new Date().toISOString(), error: 'Chưa cài Antigravity CLI' };
  }
  return new Promise(resolve => {
    execFile(cmd, ['usage', '--json'], { timeout: 8000, windowsHide: true, maxBuffer: 512 * 1024 }, (err, stdout) => {
      if (err || !stdout) {
        const fail = agyCache?.data || { available: false, fiveHour: null, weekly: null, groups: [], fetchedAt: new Date().toISOString(), error: 'Chưa lấy được hạn mức' };
        if (!agyCache) agyCache = { at: Date.now() - 45_000, data: fail };
        return resolve(fail);
      }
      const data = parseAgyQuotaPayload(stdout);
      agyCache = { at: Date.now(), data };
      resolve(data);
    });
  });
}

export async function fetchCodexQuota({ home, force = false, fetcher = fetch } = {}) {
  if (!force && codexCache && Date.now() - codexCache.at < TTL_MS) return codexCache.data;
  const authPath = join(home || join(process.env.USERPROFILE || '', '.codex'), 'auth.json');
  if (!existsSync(authPath)) {
    return { available: false, fetchedAt: new Date().toISOString(), error: 'Chưa đăng nhập Codex' };
  }
  try {
    const auth = JSON.parse(readFileSync(authPath, 'utf8'));
    const token = auth?.tokens?.access_token;
    const acctId = auth?.tokens?.account_id;
    if (typeof token !== 'string' || !token) {
      return { available: false, fetchedAt: new Date().toISOString(), error: 'Thiếu phiên đăng nhập Codex' };
    }
    const res = await fetcher('https://chatgpt.com/backend-api/wham/usage', {
      headers: {
        Authorization: `Bearer ${token}`,
        ...(typeof acctId === 'string' && acctId ? { 'ChatGPT-Account-Id': acctId } : {}),
        Accept: 'application/json',
        'User-Agent': 'codex-cli',
      },
      signal: AbortSignal.timeout(6000),
    });
    if (!res.ok) {
      const fail = { available: false, fetchedAt: new Date().toISOString(), error: `HTTP ${res.status}` };
      codexCache = { at: Date.now() - 45_000, data: fail };
      return fail;
    }
    const data = parseCodexQuotaPayload(await res.json());
    codexCache = { at: Date.now(), data };
    return data;
  } catch {
    return codexCache?.data || { available: false, fetchedAt: new Date().toISOString(), error: 'Chưa tải được hạn mức' };
  }
}
