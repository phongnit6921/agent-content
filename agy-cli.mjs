import { execFile, spawn } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir, homedir } from 'node:os';
import { delimiter, join } from 'node:path';

const DEFAULT_AGY_MODELS = [
  { id: 'gemini-helium-medium', label: 'Gemini Helium (Medium)', group: 'Gemini' },
  { id: 'gemini-helium-high', label: 'Gemini Helium (High)', group: 'Gemini' },
  { id: 'gemini-helium-low', label: 'Gemini Helium (Low)', group: 'Gemini' },
  { id: 'gemini-4-neon-medium', label: 'Gemini Neon (Medium)', group: 'Gemini' },
  { id: 'gemini-4-neon-high', label: 'Gemini Neon (High)', group: 'Gemini' },
  { id: 'gemini-4-carbon-medium', label: 'Gemini Carbon (Medium)', group: 'Gemini' },
  { id: 'gemini-4-hydrogen-medium', label: 'Gemini Hydrogen (Medium)', group: 'Gemini' },
  { id: 'claude-sonnet-5-5-medium', label: 'Claude Sonnet 5.5 (Medium)', group: 'Claude' },
  { id: 'claude-sonnet-5-5-high', label: 'Claude Sonnet 5.5 (High)', group: 'Claude' },
  { id: 'claude-opus-5-5-medium', label: 'Claude Opus 5.5 (Medium)', group: 'Claude' },
  { id: 'claude-opus-5-5-high', label: 'Claude Opus 5.5 (High)', group: 'Claude' },
];

let statusCache = null;
let modelsCache = null;

export function findAgyCommand() {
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

export async function checkAgyStatus(force = false) {
  if (!force && statusCache && Date.now() - statusCache.at < 60_000) return statusCache.data;
  const bin = findAgyCommand();
  if (!bin) {
    const out = { installed: false, online: false, account: null, path: null };
    statusCache = { at: Date.now(), data: out };
    return out;
  }
  return new Promise(resolve => {
    execFile(bin, ['login', '--status'], { timeout: 6000, windowsHide: true }, (err, stdout, stderr) => {
      const txt = `${stdout || ''}\n${stderr || ''}`.trim();
      const online = !err && /signed in/i.test(txt);
      const acctMatch = txt.match(/signed in as\s+([^\s(]+)/i);
      const out = { installed: true, online, account: acctMatch ? acctMatch[1] : null, path: bin };
      statusCache = { at: Date.now(), data: out };
      resolve(out);
    });
  });
}

export function parseAgyModelsOutput(raw) {
  const rows = [];
  for (const line of String(raw || '').split(/\r?\n/)) {
    const clean = line.trim();
    if (!clean || /^fetching\b/i.test(clean)) continue;
    const parts = clean.split(/\t+/);
    if (parts.length < 2) continue;
    const id = parts[0].trim();
    const label = parts[1].trim();
    if (!/^[a-z0-9._-]+$/i.test(id) || !label) continue;
    const group = /claude/i.test(id) ? 'Claude' : /orchestrator/i.test(label) ? 'Orchestrator' : 'Gemini';
    rows.push({ id, label, group });
  }
  return rows;
}

export async function listAgyModels(force = false) {
  if (!force && modelsCache && Date.now() - modelsCache.at < 300_000) return modelsCache.data;
  const bin = findAgyCommand();
  if (!bin) return DEFAULT_AGY_MODELS;
  return new Promise(resolve => {
    execFile(bin, ['models'], { timeout: 10_000, windowsHide: true, maxBuffer: 256 * 1024 }, (err, stdout) => {
      const parsed = !err ? parseAgyModelsOutput(stdout) : [];
      const data = parsed.length ? parsed : DEFAULT_AGY_MODELS;
      modelsCache = { at: Date.now(), data };
      resolve(data);
    });
  });
}

export function parseAgyPrintOutput(raw) {
  const txt = String(raw || '').trim();
  if (!txt) throw Error('Antigravity không trả về dữ liệu');
  let parsed = null;
  // Support both single-object `--output-format json` and NDJSON `--output-format stream-json`
  for (const line of txt.split(/\r?\n/).reverse()) {
    const clean = line.trim();
    if (!clean.startsWith('{')) continue;
    try {
      const obj = JSON.parse(clean);
      if (obj?.event === 'result' && obj?.result && typeof obj.result === 'object') {
        parsed = obj.result;
        break;
      }
      if (obj?.status || obj?.structured_output !== undefined || obj?.response !== undefined) {
        parsed = obj;
        break;
      }
    } catch {}
  }
  if (!parsed) {
    try { parsed = JSON.parse(txt); } catch {
      const lastBrace = txt.lastIndexOf('{');
      if (lastBrace >= 0) { try { parsed = JSON.parse(txt.slice(lastBrace)); } catch {} }
    }
  }
  if (!parsed || typeof parsed !== 'object') {
    throw Error('Không đọc được JSON trả về từ Antigravity CLI');
  }
  if (parsed.status && parsed.status !== 'SUCCESS') {
    throw Error(parsed.error || parsed.response || `Antigravity trả trạng thái ${parsed.status}`);
  }
  const resp = parsed.structured_output !== undefined
    ? JSON.stringify(parsed.structured_output)
    : String(parsed.response ?? '').trim();
  if (!resp) throw Error('Antigravity trả nội dung rỗng');
  const u = parsed.usage || {};
  return {
    text: resp,
    usage: {
      input: u.input_tokens ?? null,
      output: u.output_tokens ?? null,
      cached: u.cache_read_tokens ?? null,
      total: u.total_tokens ?? null,
    },
  };
}

export async function runAgyCli({ model = 'gemini-helium-medium', system = '', prompt = '', jsonSchema = null, signal = null, timeoutMs = 180_000 } = {}) {
  const bin = findAgyCommand();
  if (!bin) throw Error('Chưa cài đặt Antigravity CLI (agy.exe)');
  const chosenModel = (!model || model === 'default') ? (process.env.ANTIGRAVITY_MODEL || 'gemini-helium-medium') : String(model).trim();
  if (!/^[a-z0-9._-]+$/i.test(chosenModel)) throw Error('Tên model Antigravity không hợp lệ');

  const tmpDir = mkdtempSync(join(tmpdir(), 'topcom-agy-'));
  try {
    const combinedPrompt = system
      ? `${String(system).trim()}\n\n${String(prompt || '').trim()}`
      : String(prompt || '').trim();
    const timeoutSec = Math.max(15, Math.ceil(timeoutMs / 1000));
    // Always use stream-json over stdin so long prompts (SKILL.md + catalog) never hit Windows arg limits.
    const args = [
      '--model', chosenModel,
      '--disable-slash-commands',
      '--input-format', 'stream-json',
      '--output-format', 'stream-json',
      '--print-timeout', `${timeoutSec}s`,
    ];
    if (jsonSchema) {
      const schemaFile = join(tmpDir, 'schema.json');
      writeFileSync(schemaFile, JSON.stringify(jsonSchema), 'utf8');
      args.push('--json-schema', schemaFile);
    }

    const ndjsonLine = JSON.stringify({ event: 'user', message: { role: 'user', content: combinedPrompt } }) + '\n';

    return await new Promise((resolve, reject) => {
      const child = spawn(bin, args, {
        cwd: tmpDir,
        windowsHide: true,
        stdio: ['pipe', 'pipe', 'pipe'],
      });
      let stdout = '';
      let stderr = '';
      let settled = false;
      const done = (err, val) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        if (signal) signal.removeEventListener('abort', onAbort);
        if (err) reject(err);
        else resolve(val);
      };
      const killChild = () => { try { child.kill(); } catch {} };
      const onAbort = () => { killChild(); done(Error('Đã hủy yêu cầu Antigravity')); };
      const timer = setTimeout(() => { killChild(); done(Error(`Antigravity quá thời gian (${timeoutSec}s)`)); }, timeoutMs + 5000);
      if (signal) {
        if (signal.aborted) return onAbort();
        signal.addEventListener('abort', onAbort, { once: true });
      }
      child.stdout.setEncoding('utf8');
      child.stderr.setEncoding('utf8');
      child.stdout.on('data', chunk => { stdout += chunk; });
      child.stderr.on('data', chunk => { stderr += chunk; });
      child.on('error', err => done(Error(`Không gọi được Antigravity CLI: ${err.message}`)));
      child.on('close', code => {
        if (code !== 0) {
          const msg = (stderr || stdout || '').trim().slice(0, 320);
          return done(Error(`Antigravity lỗi (mã ${code}): ${msg || 'không rõ nguyên nhân'}`));
        }
        try {
          const parsed = parseAgyPrintOutput(stdout);
          done(null, { ...parsed, model: chosenModel });
        } catch (e) {
          done(e);
        }
      });
      child.stdin.write(ndjsonLine, 'utf8');
      child.stdin.end();
    });
  } finally {
    try { rmSync(tmpDir, { recursive: true, force: true }); } catch {}
  }
}
