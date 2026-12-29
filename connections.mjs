import { createSign } from 'node:crypto';

const GOOGLE_TOKEN_URI = 'https://oauth2.googleapis.com/token';
const GA4_DATA_API = 'https://analyticsdata.googleapis.com/v1beta';
const GA4_ADMIN_API = 'https://analyticsadmin.googleapis.com/v1beta';
const GSC_API = 'https://www.googleapis.com/webmasters/v3';
const META_API = 'https://graph.facebook.com/v21.0';
const SCOPE_GA4 = 'https://www.googleapis.com/auth/analytics.readonly';
const SCOPE_GSC = 'https://www.googleapis.com/auth/webmasters.readonly';
export const GOOGLE_OAUTH_SCOPES = [SCOPE_GA4, SCOPE_GSC, 'https://www.googleapis.com/auth/userinfo.email'];
const tokenCache = new Map();

export function parseServiceAccount(raw) {
  const s = typeof raw === 'string' ? raw.trim() : '';
  if (!s) throw Error('Thiếu file khóa Service Account JSON');
  let obj;
  try { obj = JSON.parse(s); } catch { throw Error('Service Account không phải JSON hợp lệ'); }
  if (!obj || typeof obj !== 'object' || !obj.client_email || !obj.private_key) {
    throw Error('Service Account JSON thiếu client_email hoặc private_key');
  }
  return { client_email: String(obj.client_email).trim(), private_key: String(obj.private_key) };
}

export function normPropertyId(v) {
  const s = String(v ?? '').trim();
  if (!s) return '';
  const m = s.match(/properties\/(\d+)/) || s.match(/[^a-z]p(\d{6,})/i) || s.match(/^(\d+)$/);
  if (!m) throw Error('GA4 Property ID phải là dãy số (ví dụ: 491282154)');
  return m[1];
}

export function googleAuthUrl({ clientId, redirectUri, state, ads = false }) {
  return 'https://accounts.google.com/o/oauth2/v2/auth?' + new URLSearchParams({
    client_id: clientId,
    redirect_uri: redirectUri,
    response_type: 'code',
    scope: [...GOOGLE_OAUTH_SCOPES, 'https://www.googleapis.com/auth/spreadsheets.readonly', ...(ads ? ['https://www.googleapis.com/auth/adwords'] : [])].join(' '),
    access_type: 'offline',
    prompt: 'consent',
    include_granted_scopes: 'true',
    state,
  }).toString();
}

export async function googleAccessToken(creds, scope, fetcher = fetch, timeoutMs = 20000) {
  const c = typeof creds === 'string' ? { service_account_json: creds } : (creds || {});
  let cacheKey, body;
  if (c.refresh_token && c.client_id && c.client_secret) {
    cacheKey = `rt:${c.client_id}:${String(c.refresh_token).slice(-10)}`;
    const hit = tokenCache.get(cacheKey);
    if (hit && hit.exp > Date.now() + 60000) return hit.token;
    body = new URLSearchParams({
      grant_type: 'refresh_token',
      client_id: c.client_id,
      client_secret: c.client_secret,
      refresh_token: c.refresh_token,
    }).toString();
  } else if (c.service_account_json) {
    const key = parseServiceAccount(c.service_account_json);
    cacheKey = `sa:${key.client_email}|${scope}`;
    const hit = tokenCache.get(cacheKey);
    if (hit && hit.exp > Date.now() + 60000) return hit.token;
    const now = Math.floor(Date.now() / 1000);
    const b64 = o => Buffer.from(JSON.stringify(o)).toString('base64url');
    const unsigned = `${b64({ alg: 'RS256', typ: 'JWT' })}.${b64({ iss: key.client_email, scope, aud: GOOGLE_TOKEN_URI, iat: now, exp: now + 3600 })}`;
    let sig;
    try {
      sig = createSign('RSA-SHA256').update(unsigned).sign(key.private_key).toString('base64url');
    } catch {
      throw Error('private_key trong Service Account JSON không hợp lệ');
    }
    body = new URLSearchParams({ grant_type: 'urn:ietf:params:oauth:grant-type:jwt-bearer', assertion: `${unsigned}.${sig}` }).toString();
  } else {
    throw Error('Thiếu thông tin xác thực Google (OAuth hoặc Service Account JSON)');
  }
  const res = await fetcher(GOOGLE_TOKEN_URI, {
    method: 'POST',
    headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body,
    signal: AbortSignal.timeout(timeoutMs),
  });
  const j = await res.json().catch(() => ({}));
  if (!res.ok || !j.access_token) {
    throw Error('Google từ chối xác thực: ' + (j.error_description || j.error || 'HTTP ' + res.status));
  }
  tokenCache.set(cacheKey, { token: j.access_token, exp: Date.now() + (Number(j.expires_in) || 3600) * 1000 });
  return j.access_token;
}

export async function googleExchangeCode({ clientId, clientSecret, redirectUri, code }, fetcher = fetch, timeoutMs = 20000) {
  const res = await fetcher(GOOGLE_TOKEN_URI, {
    method: 'POST',
    headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      grant_type: 'authorization_code',
      client_id: clientId,
      client_secret: clientSecret,
      redirect_uri: redirectUri,
      code,
    }).toString(),
    signal: AbortSignal.timeout(timeoutMs),
  });
  const j = await res.json().catch(() => ({}));
  if (!res.ok || !j.access_token) {
    throw Error('Google không đổi được mã đăng nhập: ' + (j.error_description || j.error || 'HTTP ' + res.status));
  }
  const token = j.access_token;
  let email = null, sites = [], properties = [];
  try {
    const u = await fetcher('https://www.googleapis.com/oauth2/v2/userinfo', {
      headers: { authorization: `Bearer ${token}` },
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (u.ok) email = (await u.json()).email || null;
  } catch {}
  try {
    const s = await gscCall(token, '/sites', null, fetcher, timeoutMs);
    sites = (s.siteEntry || []).filter(x => x.permissionLevel !== 'siteUnverifiedUser').map(x => x.siteUrl);
  } catch {}
  try {
    const p = await fetcher(`${GA4_ADMIN_API}/accountSummaries?pageSize=50`, {
      headers: { authorization: `Bearer ${token}` },
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (p.ok) {
      const data = await p.json();
      for (const acc of (data.accountSummaries || [])) {
        for (const prop of (acc.propertySummaries || [])) {
          properties.push({ propertyId: normPropertyId(prop.property), name: prop.displayName || prop.property });
        }
      }
    }
  } catch {}
  return {
    access_token: token,
    scopes: String(j.scope || '').split(/\s+/).filter(Boolean),
    refresh_token: j.refresh_token || null,
    expires_in: Number(j.expires_in) || 3600,
    email,
    sites,
    properties,
  };
}

function dateRange(days) {
  const clamped = Math.max(7, Math.min(180, Number(days) || 90));
  const ymd = d => d.toISOString().slice(0, 10);
  const end = new Date(Date.now() - 86400000);
  const start = new Date(end.getTime() - (clamped - 1) * 86400000);
  return { startDate: ymd(start), endDate: ymd(end), days: clamped };
}

async function ga4Run(token, propertyId, spec, fetcher, timeoutMs) {
  const res = await fetcher(`${GA4_DATA_API}/properties/${propertyId}:runReport`, {
    method: 'POST',
    headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
    body: JSON.stringify(spec),
    signal: AbortSignal.timeout(timeoutMs),
  });
  const j = await res.json().catch(() => ({}));
  if (!res.ok) throw Error('GA4 lỗi: ' + (j?.error?.message || 'HTTP ' + res.status));
  const names = (j.metricHeaders || []).map(h => h.name);
  return (j.rows || []).map(r => {
    const dims = (r.dimensionValues || []).map(d => d.value);
    const values = Object.fromEntries(names.map((n, i) => [n, Number(r.metricValues?.[i]?.value ?? 0)]));
    return { key: dims.join(' / '), ...values };
  });
}

export async function fetchGa4Direct(creds, days = 90, fetcher = fetch, timeoutMs = 25000) {
  const pid = normPropertyId(creds?.property_id);
  if (!pid) throw Error('Thiếu GA4 Property ID');
  const token = await googleAccessToken(creds, SCOPE_GA4, fetcher, timeoutMs);
  const { startDate, endDate } = dateRange(days);
  const metrics = ['sessions', 'totalUsers', 'newUsers', 'screenPageViews', 'engagementRate', 'averageSessionDuration', 'keyEvents'].map(name => ({ name }));
  const base = { dateRanges: [{ startDate, endDate }], metrics };
  const [totalsRows, channels, sources, pages] = await Promise.all([
    ga4Run(token, pid, { ...base, limit: '1' }, fetcher, timeoutMs),
    ga4Run(token, pid, { ...base, dimensions: [{ name: 'sessionDefaultChannelGroup' }], limit: '10', orderBys: [{ metric: { metricName: 'sessions' }, desc: true }] }, fetcher, timeoutMs),
    ga4Run(token, pid, { ...base, dimensions: [{ name: 'sessionSource' }, { name: 'sessionMedium' }], limit: '10', orderBys: [{ metric: { metricName: 'sessions' }, desc: true }] }, fetcher, timeoutMs),
    ga4Run(token, pid, { ...base, dimensions: [{ name: 'pagePath' }], limit: '12', orderBys: [{ metric: { metricName: 'screenPageViews' }, desc: true }] }, fetcher, timeoutMs),
  ]);
  return {
    propertyId: pid,
    startDate,
    endDate,
    totals: totalsRows[0] || { key: '', sessions: 0, totalUsers: 0, newUsers: 0, screenPageViews: 0, engagementRate: 0, averageSessionDuration: 0, keyEvents: 0 },
    channels,
    sources,
    pages,
  };
}

async function gscCall(token, path, body, fetcher, timeoutMs) {
  const res = await fetcher(`${GSC_API}${path}`, {
    method: body ? 'POST' : 'GET',
    headers: { authorization: `Bearer ${token}`, ...(body ? { 'content-type': 'application/json' } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
    signal: AbortSignal.timeout(timeoutMs),
  });
  const j = await res.json().catch(() => ({}));
  if (!res.ok) throw Error('Search Console lỗi: ' + (j?.error?.message || 'HTTP ' + res.status));
  return j;
}

export async function listGscSites(creds, fetcher = fetch, timeoutMs = 20000) {
  const token = await googleAccessToken(creds, SCOPE_GSC, fetcher, timeoutMs);
  const j = await gscCall(token, '/sites', null, fetcher, timeoutMs);
  return (j.siteEntry || []).filter(s => s.permissionLevel !== 'siteUnverifiedUser').map(s => s.siteUrl);
}

export async function fetchGscDirect(creds, days = 90, fetcher = fetch, timeoutMs = 25000) {
  let site = String(creds?.site_url || '').trim();
  const token = await googleAccessToken(creds, SCOPE_GSC, fetcher, timeoutMs);
  if (!site) {
    const sites = (await gscCall(token, '/sites', null, fetcher, timeoutMs)).siteEntry || [];
    site = sites[0]?.siteUrl || '';
  }
  if (!site) throw Error('Chưa thấy website nào trong Search Console của tài khoản này');
  const { startDate, endDate } = dateRange(days);
  const path = `/sites/${encodeURIComponent(site)}/searchAnalytics/query`;
  const flat = rows => (rows || []).map(r => ({ key: (r.keys || [])[0] || '', clicks: r.clicks || 0, impressions: r.impressions || 0, ctr: r.ctr || 0, position: r.position || 0 }));
  const [tot, queries, pages] = await Promise.all([
    gscCall(token, path, { startDate, endDate, rowLimit: 1 }, fetcher, timeoutMs),
    gscCall(token, path, { startDate, endDate, dimensions: ['query'], rowLimit: 15 }, fetcher, timeoutMs),
    gscCall(token, path, { startDate, endDate, dimensions: ['page'], rowLimit: 15 }, fetcher, timeoutMs),
  ]);
  return {
    site,
    startDate,
    endDate,
    totals: flat(tot.rows)[0] || { key: '', clicks: 0, impressions: 0, ctr: 0, position: 0 },
    topQueries: flat(queries.rows),
    topPages: flat(pages.rows),
  };
}

export async function testGoogleDirect(creds, fetcher = fetch) {
  const warnings = [];
  let ga4Ok = false, gscOk = false, sites = [];
  const pid = creds.property_id ? normPropertyId(creds.property_id) : '';
  let resolvedSite = String(creds.site_url || '').trim();
  const clientEmail = creds.service_account_json ? parseServiceAccount(creds.service_account_json).client_email : (creds.email || null);

  if (pid) {
    try {
      await fetchGa4Direct({ ...creds, property_id: pid }, 7, fetcher, 20000);
      ga4Ok = true;
    } catch (e) { warnings.push(e.message); }
  } else {
    warnings.push('Chưa nhập GA4 Property ID');
  }
  try {
    sites = await listGscSites(creds, fetcher, 20000);
    if (!resolvedSite && sites.length) resolvedSite = sites[0];
    gscOk = sites.length > 0;
    if (!gscOk) warnings.push('Tài khoản chưa được thêm vào Search Console');
  } catch (e) { warnings.push(e.message); }

  if (!ga4Ok && !gscOk) {
    throw Error('Không kết nối được GA4 lẫn Search Console: ' + warnings.join(' · '));
  }
  return { ok: true, clientEmail, propertyId: pid, siteUrl: resolvedSite, sites, ga4Ok, gscOk, warnings };
}

export function wordpressAuthUrl({ siteUrl, callbackUrl, appId }) {
  let u;
  try { u = new URL(String(siteUrl || '').trim()); } catch { throw Error('URL WordPress không hợp lệ'); }
  const isLoop = ['127.0.0.1', 'localhost', '[::1]'].includes(u.hostname);
  if (u.protocol !== 'https:' && !(u.protocol === 'http:' && isLoop)) {
    throw Error('WordPress URL phải dùng https://');
  }
  const base = u.origin + u.pathname.replace(/\/+$/, '');
  return `${base}/wp-admin/authorize-application.php?` + new URLSearchParams({
    app_name: 'TOPCOM AI Leader',
    app_id: appId,
    success_url: callbackUrl,
  }).toString();
}

export async function testWordpressDirect({ site_url, username, app_password }, fetcher = fetch, timeoutMs = 20000) {
  let u;
  try { u = new URL(String(site_url || '').trim()); } catch { throw Error('URL WordPress không hợp lệ'); }
  const isLoop = ['127.0.0.1', 'localhost', '[::1]'].includes(u.hostname);
  if (u.protocol !== 'https:' && !(u.protocol === 'http:' && isLoop)) {
    throw Error('WordPress URL phải dùng https://');
  }
  const user = String(username || '').trim();
  const pass = String(app_password || '').trim();
  if (!user || !pass) throw Error('Cần đủ Username và Application Password');
  const base = u.origin + u.pathname.replace(/\/+$/, '');
  const auth = 'Basic ' + Buffer.from(`${user}:${pass}`).toString('base64');
  const meRes = await fetcher(`${base}/wp-json/wp/v2/users/me`, {
    headers: { authorization: auth },
    signal: AbortSignal.timeout(timeoutMs),
  });
  const me = await meRes.json().catch(() => ({}));
  if (!meRes.ok) throw Error('WordPress từ chối đăng nhập: ' + (me?.message || 'HTTP ' + meRes.status));
  const postsRes = await fetcher(`${base}/wp-json/wp/v2/posts?per_page=20&status=publish&_fields=id,date_gmt,link,title,status`, {
    headers: { authorization: auth },
    signal: AbortSignal.timeout(timeoutMs),
  });
  const rawPosts = postsRes.ok ? await postsRes.json().catch(() => []) : [];
  const posts = Array.isArray(rawPosts) ? rawPosts.map(p => ({
    id: String(p.id),
    title: String(p.title?.rendered || '').replace(/<[^>]+>/g, '').trim(),
    permalink: String(p.link || ''),
    published_at: p.date_gmt ? p.date_gmt + 'Z' : null,
    status: p.status || 'publish',
    source: 'wordpress_direct',
  })) : [];
  return { ok: true, siteUrl: base, username: user, user: me.name || me.slug || user, posts };
}

export function metaAuthUrl({ appId, redirectUri, state }) {
  return 'https://www.facebook.com/v21.0/dialog/oauth?' + new URLSearchParams({
    client_id: appId,
    redirect_uri: redirectUri,
    state,
    scope: 'pages_show_list,pages_read_engagement,instagram_basic',
    response_type: 'code',
  }).toString();
}

export async function metaExchangeCode({ appId, appSecret, redirectUri, code }, fetcher = fetch, timeoutMs = 20000) {
  const postForm = async form => {
    const r = await fetcher(`${META_API}/oauth/access_token`, {
      method: 'POST',
      headers: { 'content-type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams(form).toString(),
      signal: AbortSignal.timeout(timeoutMs),
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.access_token) {
      throw Error('Meta không đổi được mã đăng nhập: ' + (j?.error?.message || 'HTTP ' + r.status));
    }
    return j.access_token;
  };
  const shortToken = await postForm({ client_id: appId, client_secret: appSecret, redirect_uri: redirectUri, code });
  const longToken = await postForm({ grant_type: 'fb_exchange_token', client_id: appId, client_secret: appSecret, fb_exchange_token: shortToken });
  const info = await testMetaDirect({ access_token: longToken }, fetcher, timeoutMs);
  return { access_token: longToken, pages: info.pages, instagram: info.instagram };
}

export async function testMetaDirect({ access_token }, fetcher = fetch, timeoutMs = 20000) {
  const token = String(access_token || '').trim();
  if (!token) throw Error('Thiếu Meta Access Token');
  const res = await fetcher(`${META_API}/me/accounts?fields=id,name,category,instagram_business_account{id,username,name}&limit=50`, {
    headers: { authorization: `Bearer ${token}` },
    signal: AbortSignal.timeout(timeoutMs),
  });
  const j = await res.json().catch(() => ({}));
  if (!res.ok) throw Error('Meta từ chối token: ' + (j?.error?.message || 'HTTP ' + res.status));
  const pages = (j.data || []).map(p => ({ id: String(p.id), name: String(p.name || p.id), category: p.category || null }));
  const instagram = (j.data || [])
    .filter(p => p.instagram_business_account?.id)
    .map(p => ({
      id: String(p.instagram_business_account.id),
      username: p.instagram_business_account.username || null,
      name: p.instagram_business_account.name || p.instagram_business_account.username || String(p.instagram_business_account.id),
      pageId: String(p.id),
    }));
  return { ok: true, pages, instagram };
}

function safeGoogleEmail(creds) {
  try {
    if (creds?.service_account_json) return parseServiceAccount(creds.service_account_json).client_email;
  } catch {}
  return creds?.email || null;
}

function checkHttpsOrLoop(raw, label) {
  let u;
  try { u = new URL(String(raw || '').trim()); } catch { throw Error(`URL ${label} không hợp lệ`); }
  const isLoop = ['127.0.0.1', 'localhost', '[::1]'].includes(u.hostname);
  if (u.protocol !== 'https:' && !(u.protocol === 'http:' && isLoop)) {
    throw Error(`URL ${label} phải dùng https://`);
  }
  return u;
}

export async function testGa4Only(creds, fetcher = fetch, timeoutMs = 20000) {
  const pid = normPropertyId(creds?.property_id);
  if (!pid) throw Error('Cần nhập GA4 Property ID (dãy số)');
  const report = await fetchGa4Direct({ ...creds, property_id: pid }, 7, fetcher, timeoutMs);
  return {
    ok: true,
    clientEmail: safeGoogleEmail(creds),
    propertyId: pid,
    sessions: report.totals?.sessions ?? 0,
    totalUsers: report.totals?.totalUsers ?? 0,
  };
}

export async function testGscOnly(creds, fetcher = fetch, timeoutMs = 20000) {
  const sites = await listGscSites(creds, fetcher, timeoutMs);
  if (!sites.length) throw Error('Tài khoản Google chưa được thêm vào Search Console');
  const wanted = String(creds?.site_url || '').trim();
  if (wanted && !sites.includes(wanted)) throw Error('Tài khoản chưa có quyền trên website đã chọn trong Search Console');
  const siteUrl = wanted || sites[0];
  return {
    ok: true,
    clientEmail: safeGoogleEmail(creds),
    siteUrl,
    sites,
  };
}

export async function testGoogleAdsDirect(creds, fetcher = fetch, timeoutMs = 20000) {
  const token = await googleAccessToken(creds, 'https://www.googleapis.com/auth/adwords', fetcher, timeoutMs);
  const manualIds = String(creds?.customer_ids || '').split(/[,\s]+/).map(x => x.replace(/[^\d-]/g, '').trim()).filter(Boolean);
  let customerIds = [...manualIds];
  const devToken = String(creds?.developer_token || '').trim();
  if (!devToken && !creds.service_account_json) throw Error('Cần Developer Token của Google Ads');
  {
    const headers = { authorization: 'Bearer '+token, ...(devToken ? {'developer-token': devToken} : {}) };
    const res = await fetcher('https://googleads.googleapis.com/v26/customers:listAccessibleCustomers', {
      headers,
      signal: AbortSignal.timeout(timeoutMs),
    });
    const j = await res.json().catch(() => ({}));
    if (!res.ok) throw Error('Google Ads từ chối: ' + (j?.error?.message || 'HTTP ' + res.status));
    const found = (j.resourceNames || []).map(rn => String(rn).replace(/^customers\//, '')).filter(Boolean);
    if (!found.length) throw Error('Không tìm thấy tài khoản Google Ads được phép truy cập');
    customerIds = found;
    if (creds.service_account_json || creds.keywordProbe) {
      const post = async (path, body, login) => {
        const r = await fetcher('https://googleads.googleapis.com/v26/customers/'+path,{
          method:'POST',headers:{...headers,'content-type':'application/json',...(login?{'login-customer-id':login}:{})},
          body:JSON.stringify(body),signal:AbortSignal.timeout(timeoutMs)
        });
        const result = await r.json().catch(()=>({}));
        if (!r.ok && result.error?.details?.some(d=>d.errors?.some(e=>e.errorCode?.authorizationError==='DEVELOPER_TOKEN_NOT_APPROVED'))) throw Error('Google Ads Explorer chưa hỗ trợ Keyword Planner. Cần quyền Basic hoặc Standard.');
        if (!r.ok) throw Error('Google Ads HTTP '+r.status+' · '+(result.error?.status || 'Kiểm tra quyền truy cập'));
        return result;
      };
      const children = new Map();
      for (const id of found.slice(0,20)) {
        const data = await post(id+'/googleAds:search',{query:"SELECT customer_client.id,customer_client.manager FROM customer_client WHERE customer_client.status = 'ENABLED'"});
        for (const {customerClient:c} of data.results || []) if (!c.manager && /^\d+$/.test(c.id)) children.set(String(c.id),id);
      }
      customerIds = [...children.keys()];
      if (!customerIds.length) throw Error('Không có tài khoản quảng cáo đang bật');
      if (creds.keywordProbe) {
        const account = customerIds.find(id=>manualIds.includes(id)) || customerIds[0];
        const data = await post(account+':generateKeywordIdeas',{keywordSeed:{keywords:['topcom']},pageSize:1,keywordPlanNetwork:'GOOGLE_SEARCH'},children.get(account));
        if (!Array.isArray(data.results) || !data.results.length) throw Error('Keyword Planner chưa trả gợi ý từ khóa');
        customerIds = [account];
      }
    }
  }
  return {
    ok: true,
    clientEmail: safeGoogleEmail(creds),
    customerIds,
    accountsCount: customerIds.length,
  };
}

export async function testSheetsDirect(creds, fetcher = fetch, timeoutMs = 20000) {
  const token = await googleAccessToken(creds, 'https://www.googleapis.com/auth/spreadsheets.readonly', fetcher, timeoutMs);
  const raw = String(creds?.default_spreadsheet || '').trim();
  if (!raw) throw Error('Cần link hoặc ID bảng tính để xác minh quyền đọc');
  let spreadsheetId = '';
  let spreadsheetTitle = null;
  if (raw) {
    const m = raw.match(/\/spreadsheets\/d\/([a-zA-Z0-9-_]+)/) || raw.match(/^([a-zA-Z0-9-_]{20,})$/);
    if (!m) throw Error('Link hoặc ID Google Sheet không hợp lệ');
    spreadsheetId = m[1];
    const res = await fetcher(`https://sheets.googleapis.com/v4/spreadsheets/${encodeURIComponent(spreadsheetId)}?fields=properties.title`, {
      headers: { authorization: `Bearer ${token}` },
      signal: AbortSignal.timeout(timeoutMs),
    });
    const j = await res.json().catch(() => ({}));
    if (!res.ok) throw Error('Google Sheets từ chối: ' + (j?.error?.message || 'HTTP ' + res.status));
    spreadsheetTitle = j.properties?.title || spreadsheetId;
  }
  return { ok: true, clientEmail: safeGoogleEmail(creds), spreadsheetId, spreadsheetTitle };
}

export async function testPagespeedDirect({ api_key, site_url, publicCheck }, fetcher = fetch, timeoutMs = 45000) {
  const key = String(api_key || '').trim();
  if (!key && !publicCheck) throw Error('Cần nhập API key PageSpeed Insights');
  const u = checkHttpsOrLoop(site_url || '', 'đo thử PageSpeed');
  const target = `https://www.googleapis.com/pagespeedonline/v5/runPagespeed?` + new URLSearchParams({
    url: u.href,
    strategy: 'mobile',
    category: 'performance',
    ...(key ? {key} : {}),
  }).toString();
  const res = await fetcher(target, { signal: AbortSignal.timeout(timeoutMs) });
  const j = await res.json().catch(() => ({}));
  if (!res.ok) throw Error(res.status === 429 ? 'Hết hạn mức PageSpeed (429). Bổ sung API key hoặc kiểm tra quota.' : 'PageSpeed HTTP ' + res.status);
  const rawScore = j?.lighthouseResult?.categories?.performance?.score;
  if (typeof rawScore !== 'number') throw Error('PageSpeed chưa trả điểm hiệu năng');
  const score = typeof rawScore === 'number' ? Math.round(rawScore * 100) : null;
  const lcpMs = j?.lighthouseResult?.audits?.['largest-contentful-paint']?.numericValue ?? null;
  const cls = j?.lighthouseResult?.audits?.['cumulative-layout-shift']?.numericValue ?? null;
  return { ok: true, siteUrl: u.href, score, lcpMs: lcpMs != null ? Math.round(lcpMs) : null, cls, keyHint: key ? '…' + key.slice(-6) : null };
}

export async function testTiktokDirect({ access_token, handle, advertiser_ids }, fetcher = fetch, timeoutMs = 20000) {
  const token = String(access_token || '').trim();
  if (!token) throw Error('Cần nhập TikTok Access Token');
  const advIds = String(advertiser_ids || '').split(/[,\s]+/).map(x => x.trim()).filter(Boolean);
  let resolvedHandle = String(handle || '').trim();
  let displayName = null;
  if (!advIds.length) {
    const res = await fetcher('https://open.tiktokapis.com/v2/user/info/?fields=display_name,username', {
      headers: { authorization: `Bearer ${token}` },
      signal: AbortSignal.timeout(timeoutMs),
    });
    const j = await res.json().catch(() => ({}));
    if (!res.ok || (j?.error?.code && j.error.code !== 'ok')) {
      throw Error('TikTok từ chối token: ' + (j?.error?.message || 'HTTP ' + res.status));
    }
    const u = j?.data?.user || {};
    displayName = u.display_name || u.username || null;
    if (!resolvedHandle && u.username) resolvedHandle = '@' + String(u.username).replace(/^@/, '');
  }
  return { ok: true, handle: resolvedHandle, displayName, advertiserIds: advIds };
}

export async function testZaloDirect({ base_url, api_key }, fetcher = fetch, timeoutMs = 20000) {
  const u = checkHttpsOrLoop(base_url, 'ZL-CRM');
  const key = String(api_key || '').trim();
  if (!key) throw Error('Cần nhập Public API key của ZL-CRM');
  const base = u.origin + u.pathname.replace(/\/+$/, '');
  const res = await fetcher(`${base}/api/public/zalo-accounts`, {
    headers: { 'x-api-key': key },
    signal: AbortSignal.timeout(timeoutMs),
  });
  const j = await res.json().catch(() => ({}));
  if (!res.ok) throw Error('ZL-CRM từ chối kết nối: ' + (j?.error || j?.message || 'HTTP ' + res.status));
  const list = Array.isArray(j) ? j : (Array.isArray(j.accounts) ? j.accounts : (Array.isArray(j.data) ? j.data : []));
  const accounts = list.slice(0, 20).map(a => String(a.name || a.displayName || a.id || 'Zalo'));
  return { ok: true, baseUrl: base, accountsCount: list.length, accounts };
}
