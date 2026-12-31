/* TOPCOM Desk - editorial dashboard, Hermes Leader, Knowledge & safe renderers */
const DESK_PAGES = new Set(['Tổng quan','Leader','Viết bài Facebook','Viết bài SEO','Công việc','Đội ngũ','Kế hoạch','Kênh & Social','Kho tri thức','Cài đặt']);
const DESK_ROLES = [
  { key:'Leader', desc:'Tiếp nhận, tra cứu, tư vấn trực tiếp và điều phối công việc TOPCOM.' },
  { key:'Nghiên cứu', desc:'Tổng hợp dữ liệu nội bộ, từ khóa, dàn ý và brief SEO.' },
  { key:'Biên tập', desc:'Viết bản nháp theo DNA TOPCOM và loại bỏ dấu hiệu văn mẫu AI.' },
  { key:'Kiểm duyệt', desc:'Kiểm chứng thông tin độc lập và chấm điểm theo tiêu chí.' },
  { key:'Leader kiểm tra', desc:'Đối chiếu cuối cùng trước khi trả bản nháp trong hội thoại.' }
];
const STATUS_LABEL = {
  done:'Hoàn tất',
  pending_approval:'Chờ duyệt kế hoạch',
  revision_pending:'Chờ duyệt chỉnh sửa',
  running:'Đang chạy',
  ready:'Sẵn sàng',
  approved:'Đã lưu nội bộ',
  blocked:'Cần xem lại',
  failed:'Lỗi',
  stopped:'Đã dừng',
  rejected:'Đã từ chối'
};
const CONTENT_LABEL = { awaiting_approval:'Chờ duyệt', approved:'Đã duyệt', blocked:'Bị chặn', draft:'Bản nháp', draft_on_channel:'Nháp trên kênh', in_review:'Đang rà soát', rejected:'Từ chối', scheduled:'Đã lên lịch', published:'Đã đăng' };
const GOAL_STATUS_LABEL = { active:'Đang thực hiện', in_progress:'Đang thực hiện', open:'Đang mở', planning:'Đang lập kế hoạch', draft:'Bản nháp', paused:'Tạm dừng', completed:'Hoàn thành', done:'Hoàn thành', closed:'Đã đóng', archived:'Lưu trữ', cancelled:'Đã hủy' };

const deskState = {
  jobs: [],
  threads: [],
  messages: [],
  team: null,
  pollTimer: null,
  renderSeq: 0,
  root: null,
  jobsFilter: 'all',
  jobsQuery: '',
  selectedJobId: null,
  contentFilter: 'all',
  contentQuery: '',
  goalFilter: 'all',
  goalQuery: '',
  selectedGoalId: null,
  threadQuery: '',
  threadsCollapsed: localStorage.getItem('topcom-threads-collapsed') === '1',
  showThreadsMobile: false,
  social: null,
  socialQuery: '',
  socialPlatform: 'all',
  connFilter: 'all',
  openConnKey: null,
  delegate: false,
  sending: false,
  syncing: false,
  composerError: '',
  chatDraft: '',
  chatContentId: null,
  chatContentTitle: '',
  jobActionBusy: {},
  jobActionErr: {},
  jobFeedbackDraft: {},
  articleJobsSeq: 0,
  articlePanel: null,
  articleContentId: null,
  articleOriginalBody: '',
  knowledgeTab: 'dna',
  knowledgeQuery: '',
  knowledgeBrand: 'all',
  knowledgeScanUrl: '',
  knowledgeScanning: false,
  knowledgeScanMsg: '',
  fbState: null,
  selectedKnowledge: null,
  knowledgeCache: {},
  knowledgeText: '',
  knowledgeMeta: null,
  knowledgeLoading: false,
  knowledgeError: '',
  agentSettings: null,
  selectedRole: 'Leader',
  agentSkillQuery: '',
  agentSaveMsg: '',
  agentSaving: false
};

function deskStatusLabel(s){ return STATUS_LABEL[s] || s || 'Chưa rõ'; }
function deskStatusClass(s){ return STATUS_LABEL[s] ? s : 'stopped'; }
function deskContentLabel(c){ return c.mock ? 'Đã đăng thử' : (CONTENT_LABEL[c.status] || c.status || '—'); }
function deskGoalStatusLabel(s){
  const k = String(s || '').toLowerCase();
  return GOAL_STATUS_LABEL[k] || s || 'Khác';
}
function deskGoalStatusClass(s){
  const k = String(s || '').toLowerCase();
  if(['completed','done'].includes(k)) return 'ready';
  if(['active','in_progress','open'].includes(k)) return 'running';
  if(['paused','draft','planning'].includes(k)) return 'blocked';
  return 'stopped';
}
function deskEngineLabel(){
  const eng = deskState.team?.engine || data?.engine || 'codex';
  if(eng === 'codex') return 'Codex' + (deskState.team?.model ? ' · ' + deskState.team.model : '');
  return 'Hermes' + (deskState.team?.model ? ' · ' + deskState.team.model : '');
}
function deskShortTime(x){
  if(!x) return '';
  const d = new Date(x);
  if(Number.isNaN(d.getTime())) return String(x);
  const sameDay = d.toDateString() === new Date().toDateString();
  return sameDay
    ? d.toLocaleTimeString('vi-VN',{hour:'2-digit',minute:'2-digit'})
    : d.toLocaleDateString('vi-VN',{day:'2-digit',month:'2-digit'});
}
function deskArticleTitle(id){
  if(!id || !data?.content) return '';
  return data.content.find(c => c.id === id)?.title || '';
}
function deskSafeJson(s){
  if(s && typeof s === 'object') return s;
  try { return JSON.parse(String(s || '').trim().replace(/^```(?:json)?\s*/i,'').replace(/```\s*$/,'')); } catch { return null; }
}
function deskSafeHref(url){
  const u = String(url || '').trim().replace(/&amp;/g, '&');
  return /^https?:\/\//i.test(u) ? esc(u) : '';
}
function deskInlineMd(s){
  return s
    .replace(/`([^`\n]+)`/g, '<code>$1</code>')
    .replace(/!\[([^\]]*)\]\((\/(?:v1\/media|seo-images|images)\/[a-zA-Z0-9._\/-]+)\)/g, (_, alt, src) => '<figure class="desk-inline-fig"><img loading="lazy" src="' + esc(src) + '" alt="' + alt + '" data-lb-src="' + esc(src) + '" data-lb-cap="' + alt + '"><figcaption>' + alt + '</figcaption></figure>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, label, href) => '<a href="' + deskSafeHref(href) + '" target="_blank" rel="noopener noreferrer">' + label + '</a>')
    .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^*\n]+)\*/g, '<em>$1</em>');
}
function deskRenderMarkdown(raw){
  const src = String(raw ?? '').replace(/\r\n/g, '\n');
  if(!src.trim()) return '<p class="desk-meta">Chưa có nội dung.</p>';
  const codeBlocks = [];
  const escaped = esc(src).replace(/```[^\n]*\n([\s\S]*?)```/g, (_, code) => {
    const idx = codeBlocks.length;
    codeBlocks.push('<pre><code>' + code.replace(/\n$/, '') + '</code></pre>');
    return '\u0000CODE' + idx + '\u0000';
  });
  const lines = escaped.split('\n');
  const out = [];
  let i = 0;
  const isTableSep = line => /^\|?[\s:-]+\|[\s|:-]+\|?$/.test(line.trim());
  const splitRow = line => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => deskInlineMd(c.trim()));
  while(i < lines.length){
    const line = lines[i];
    const trimmed = line.trim();
    if(!trimmed){ i++; continue; }
    const codeTok = trimmed.match(/^\u0000CODE(\d+)\u0000$/);
    if(codeTok){ out.push(codeBlocks[+codeTok[1]]); i++; continue; }
    if(/^(-{3,}|\*{3,})$/.test(trimmed)){ out.push('<hr>'); i++; continue; }
    const h = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if(h){ const lvl = h[1].length; out.push('<h' + lvl + '>' + deskInlineMd(h[2]) + '</h' + lvl + '>'); i++; continue; }
    if(trimmed.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])){
      const head = splitRow(trimmed);
      i += 2;
      const bodyRows = [];
      while(i < lines.length && lines[i].trim().includes('|')){
        bodyRows.push(splitRow(lines[i]));
        i++;
      }
      out.push('<div class="desk-table-wrap"><table class="desk-table"><thead><tr>' +
        head.map(c => '<th>' + c + '</th>').join('') + '</tr></thead><tbody>' +
        bodyRows.map(r => '<tr>' + r.map(c => '<td>' + c + '</td>').join('') + '</tr>').join('') +
        '</tbody></table></div>');
      continue;
    }
    if(trimmed.startsWith('&gt; ')){
      const qLines = [];
      while(i < lines.length && lines[i].trim().startsWith('&gt;')){
        qLines.push(deskInlineMd(lines[i].trim().replace(/^&gt;\s?/, '')));
        i++;
      }
      out.push('<blockquote>' + qLines.join('<br>') + '</blockquote>');
      continue;
    }
    if(/^[-*]\s+/.test(trimmed)){
      const items = [];
      while(i < lines.length && /^[-*]\s+/.test(lines[i].trim())){
        items.push('<li>' + deskInlineMd(lines[i].trim().replace(/^[-*]\s+/, '')) + '</li>');
        i++;
      }
      out.push('<ul>' + items.join('') + '</ul>');
      continue;
    }
    if(/^\d+[.)]\s+/.test(trimmed)){
      const items = [];
      while(i < lines.length && /^\d+[.)]\s+/.test(lines[i].trim())){
        items.push('<li>' + deskInlineMd(lines[i].trim().replace(/^\d+[.)]\s+/, '')) + '</li>');
        i++;
      }
      out.push('<ol>' + items.join('') + '</ol>');
      continue;
    }
    const pLines = [];
    while(i < lines.length && lines[i].trim() && !/^(#{1,4}\s|[-*]\s|\d+[.)]\s|&gt;|(-{3,}|\*{3,})$|\u0000CODE\d+\u0000$)/.test(lines[i].trim())){
      if(lines[i].trim().includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) break;
      pLines.push(deskInlineMd(lines[i].trim()));
      i++;
    }
    if(pLines.length) out.push('<p>' + pLines.join('<br>') + '</p>');
    else { out.push('<p>' + deskInlineMd(trimmed) + '</p>'); i++; }
  }
  return '<div class="desk-md">' + out.join('') + '</div>';
}
function deskOpenLightbox(src, caption){
  const existing = document.querySelector('.desk-lightbox');
  if(existing) existing.remove();
  const wrap = document.createElement('div');
  wrap.className = 'desk-lightbox';
  wrap.setAttribute('role', 'dialog');
  wrap.setAttribute('aria-modal', 'true');
  wrap.innerHTML = '<div class="desk-lightbox-inner"><div class="desk-lightbox-head"><span>' + esc(caption || 'Xem ảnh') + '</span><button class="desk-btn sm" type="button" id="dk-lb-close">Đóng</button></div><img src="' + esc(src) + '" alt="' + esc(caption || 'Ảnh') + '"></div>';
  const close = () => { wrap.remove(); document.removeEventListener('keydown', onKey); };
  const onKey = e => { if(e.key === 'Escape') close(); };
  wrap.onclick = e => { if(e.target === wrap) close(); };
  wrap.querySelector('#dk-lb-close').onclick = close;
  document.addEventListener('keydown', onKey);
  document.body.append(wrap);
}
function deskRenderScore(resultRaw, total, verdict){
  const o = deskSafeJson(resultRaw);
  const score = total ?? o?.total ?? null;
  const v = verdict || o?.verdict || '';
  if(!o && score == null){
    return '<div class="desk-note">Bài viết này chưa có phiếu chấm điểm.</div>';
  }
  const fatal = Array.isArray(o?.fatalFindings) ? o.fatalFindings : [];
  const fixes = Array.isArray(o?.topFixes) ? o.topFixes : (Array.isArray(o?.fixes) ? o.fixes : (Array.isArray(o?.recommendations) ? o.recommendations : (Array.isArray(o?.issues) ? o.issues : [])));
  const summary = o?.summary || o?.note || o?.comment || '';
  const deterministic = Array.isArray(o?.deterministic) ? o.deterministic : [];
  const sevLabel = s => ({ fatal:'Nghiêm trọng', major:'Quan trọng', minor:'Nhỏ' })[s] || s || '';
  const fmtScore = x => (typeof x === 'number' && x >= 0 && x <= 1) ? Math.round(x * 100) + '%' : (x ?? '—');
  let criteriaRows = [];
  const crit = o?.criteria || o?.dimensions || o?.scores || o?.breakdown || o?.items || o?.checks;
  if(Array.isArray(crit)){
    criteriaRows = crit.map(x => {
      const noteParts = [];
      if(Array.isArray(x.evidence) && x.evidence.length) noteParts.push(x.evidence.join(' · '));
      if(x.fix) noteParts.push('Gợi ý: ' + x.fix);
      if(!noteParts.length && (x.note || x.comment || x.reason)) noteParts.push(x.note || x.comment || x.reason);
      return [
        x.label || x.name || x.key || 'Tiêu chí',
        fmtScore(x.score ?? x.value ?? (x.pass === true ? 'Đạt' : x.pass === false ? 'Chưa đạt' : '—')),
        x.max ?? x.weight ?? (typeof x.score === 'number' && x.score >= 0 && x.score <= 1 ? '100%' : ''),
        noteParts.join(' — ')
      ];
    });
  } else if(crit && typeof crit === 'object'){
    criteriaRows = Object.entries(crit).map(([k, val]) => {
      if(val && typeof val === 'object') return [val.label || val.name || k, fmtScore(val.score ?? val.value ?? '—'), val.max ?? val.weight ?? '', val.note || val.comment || val.reason || ''];
      return [k, fmtScore(val ?? '—'), '', ''];
    });
  }
  const vLabel = v === 'pass' ? 'Đạt' : v === 'fail' ? 'Không đạt / Chặn' : (v || 'Chưa kết luận');
  const vCls = v === 'pass' && !fatal.length ? 'ready' : (v === 'fail' || fatal.length ? 'failed' : 'stopped');
  const itemText = x => typeof x === 'string' ? x : (x?.title || x?.message || x?.note || x?.reason || JSON.stringify(x));
  return '<div class="desk-score-card">' +
    '<div class="desk-score-top">' +
      '<div class="desk-score-big">' + esc(score ?? '—') + '<small>/100</small></div>' +
      '<div style="display:grid;gap:4px">' +
        '<div class="desk-toolbar"><span class="desk-badge ' + vCls + '">' + esc(vLabel) + '</span>' + (o?.rubricKey ? '<span class="desk-meta">' + esc(o.rubricKey) + (o.rubricVersion ? ' v' + esc(o.rubricVersion) : '') + '</span>' : '') + '</div>' +
        (summary ? '<div style="font-size:13.5px;color:var(--ink)">' + esc(summary) + '</div>' : '') +
      '</div>' +
    '</div>' +
    (fatal.length ? '<div class="desk-alert-box"><strong>Lỗi nghiêm trọng (chặn duyệt)</strong><ul>' + fatal.map(f => '<li>' + esc(itemText(f)) + '</li>').join('') + '</ul></div>' : '') +
    (deterministic.length ? '<div><div class="desk-meta" style="margin-bottom:4px">Kiểm tra tự động (' + deterministic.filter(d => d.passed).length + '/' + deterministic.length + ' đạt)</div><div class="desk-table-wrap"><table class="desk-table"><thead><tr><th>Điều kiện</th><th>Kết quả</th><th>Mức độ</th><th>Chi tiết</th></tr></thead><tbody>' +
      deterministic.map(d => '<tr><td>' + esc(d.check || '—') + '</td><td><span class="desk-badge ' + (d.passed ? 'ready' : 'failed') + '">' + (d.passed ? 'Đạt' : 'Chưa đạt') + '</span></td><td class="desk-meta">' + esc(sevLabel(d.severity)) + '</td><td class="desk-meta">' + esc(d.detail || '') + '</td></tr>').join('') +
      '</tbody></table></div></div>' : '') +
    (criteriaRows.length ? '<div><div class="desk-meta" style="margin-bottom:4px">Điểm từng tiêu chí</div><div class="desk-table-wrap"><table class="desk-table"><thead><tr><th>Tiêu chí</th><th>Điểm</th><th>Tối đa</th><th>Bằng chứng & gợi ý</th></tr></thead><tbody>' +
      criteriaRows.map(r => '<tr><td><strong>' + esc(r[0]) + '</strong></td><td class="desk-num">' + esc(r[1]) + '</td><td class="desk-num">' + esc(r[2] || '—') + '</td><td class="desk-meta">' + esc(r[3] || '') + '</td></tr>').join('') +
      '</tbody></table></div></div>' : '') +
    (fixes.length ? '<div class="desk-warn-box"><strong>Gợi ý cần sửa / kiểm tra</strong><ul>' + fixes.map(f => '<li>' + esc(itemText(f)) + '</li>').join('') + '</ul></div>' : '') +
    (o ? '<details class="desk-raw-details"><summary>Xem dữ liệu kỹ thuật (JSON)</summary><pre>' + esc(JSON.stringify(o, null, 2)) + '</pre></details>' : '') +
  '</div>';
}
function deskRenderDna(dnaRaw, version){
  const parsed = deskSafeJson(dnaRaw);
  const d = parsed?.dna || parsed;
  if(!d || typeof d !== 'object'){
    return '<div class="desk-note">Không đọc được cấu trúc DNA.</div>';
  }
  const c = d.company || {};
  const v = d.voice || {};
  const aud = Array.isArray(d.audience) ? d.audience : [];
  const prods = Array.isArray(d.products) ? d.products : [];
  const listHtml = arr => Array.isArray(arr) && arr.length ? '<ul class="desk-bullet-list">' + arr.map(x => '<li>' + esc(typeof x === 'string' ? x : JSON.stringify(x)) + '</li>').join('') + '</ul>' : '<span class="desk-meta">Chưa có</span>';
  return '<div style="display:grid;gap:12px">' +
    '<div class="desk-dna-grid">' +
      '<div class="desk-dna-card span-2"><h4>Thương hiệu & Định vị' + (version ? ' · Phiên bản ' + esc(version) : '') + '</h4>' +
        '<dl class="desk-kv">' +
          '<dt>Tên / Thương hiệu</dt><dd><strong>' + esc(c.brand || c.name || '—') + '</strong></dd>' +
          (c.logo_url ? '<dt>Logo</dt><dd><img src="' + esc(c.logo_url) + '" alt="Logo" style="max-height:36px;max-width:160px;object-fit:contain;vertical-align:middle"></dd>' : '') +
          (c.website ? '<dt>Website</dt><dd>' + (deskSafeHref('https://' + c.website.replace(/^https?:\/\//,'')) ? '<a href="' + deskSafeHref('https://' + c.website.replace(/^https?:\/\//,'')) + '" target="_blank" rel="noopener noreferrer">' + esc(c.website) + '</a>' : esc(c.website)) + '</dd>' : '') +
          (c.fanpage ? '<dt>Fanpage</dt><dd>' + (deskSafeHref('https://' + c.fanpage.replace(/^https?:\/\//,'')) ? '<a href="' + deskSafeHref('https://' + c.fanpage.replace(/^https?:\/\//,'')) + '" target="_blank" rel="noopener noreferrer">' + esc(c.fanpage) + '</a>' : esc(c.fanpage)) + '</dd>' : '') +
          (c.hotline ? '<dt>Hotline</dt><dd>' + esc(c.hotline) + '</dd>' : '') +
          (c.zalo ? '<dt>Zalo / CSKH</dt><dd>' + esc(c.zalo) + '</dd>' : '') +
          (c.email ? '<dt>Email</dt><dd>' + esc(c.email) + '</dd>' : '') +
          (c.address ? '<dt>Địa chỉ</dt><dd>' + esc(c.address) + '</dd>' : '') +
          (c.industry ? '<dt>Lĩnh vực</dt><dd>' + esc(c.industry) + '</dd>' : '') +
          (c.scale ? '<dt>Quy mô / Thiết bị</dt><dd>' + esc(c.scale) + '</dd>' : '') +
          (c.legal ? '<dt>Pháp lý</dt><dd>' + esc(c.legal) + '</dd>' : '') +
          (c.slogan ? '<dt>Slogan</dt><dd>' + esc(c.slogan) + '</dd>' : '') +
          (d.positioning ? '<dt>Định vị</dt><dd>' + esc(d.positioning) + '</dd>' : '') +
          (d.mission ? '<dt>Sứ mệnh</dt><dd>' + esc(d.mission) + '</dd>' : '') +
          (d.cta?.text ? '<dt>CTA mặc định</dt><dd>' + esc(d.cta.text) + (d.cta.link && deskSafeHref(d.cta.link) ? ' · <a href="' + deskSafeHref(d.cta.link) + '" target="_blank" rel="noopener noreferrer">' + esc(d.cta.link) + '</a>' : '') + '</dd>' : '') +
        '</dl>' +
      '</div>' +
      '<div class="desk-dna-card"><h4>Giọng văn</h4>' +
        '<dl class="desk-kv"><dt>Xưng hô</dt><dd>Tự xưng <strong>' + esc(v.selfPronoun || '—') + '</strong> · gọi người đọc là <strong>' + esc(v.customerPronoun || '—') + '</strong></dd></dl>' +
        '<div><div class="desk-meta" style="margin-bottom:4px">Phong cách</div>' + listHtml(v.style) + '</div>' +
        '<div><div class="desk-meta" style="margin-bottom:4px">Nên làm</div>' + listHtml(v.do) + '</div>' +
        '<div><div class="desk-meta" style="margin-bottom:4px">Không nên</div>' + listHtml(v.dont) + '</div>' +
        (v.sample ? '<div class="desk-note"><strong>Mẫu tham khảo:</strong> ' + esc(v.sample) + '</div>' : '') +
      '</div>' +
      '<div class="desk-dna-card"><h4>Điểm khác biệt & Ưu đãi</h4>' +
        '<div><div class="desk-meta" style="margin-bottom:4px">Điểm khác biệt</div>' + listHtml(d.differentiators) + '</div>' +
        (Array.isArray(d.offers) && d.offers.length ? '<div><div class="desk-meta" style="margin-bottom:4px">Ưu đãi / Cam kết</div>' + listHtml(d.offers) + '</div>' : '') +
      '</div>' +
      (aud.length ? '<div class="desk-dna-card span-2"><h4>Đối tượng khách hàng (' + aud.length + ')</h4><div class="desk-subcards">' +
        aud.map(a => '<div class="desk-subcard"><strong>' + esc(a.name || 'Nhóm khách hàng') + '</strong>' +
          '<div class="desk-meta">Nỗi đau</div>' + listHtml(a.pains) +
          '<div class="desk-meta" style="margin-top:4px">Mục tiêu</div>' + listHtml(a.goals) +
        '</div>').join('') +
      '</div></div>' : '') +
      (prods.length ? '<div class="desk-dna-card span-2"><h4>Dịch vụ / Sản phẩm (' + prods.length + ')</h4><div class="desk-subcards">' +
        prods.map(p => '<div class="desk-subcard"><strong>' + esc(p.name || p.key) + '</strong>' +
          (p.summary ? '<div>' + esc(p.summary) + '</div>' : '') +
          (p.audience ? '<div class="desk-meta">Đối tượng: ' + esc(p.audience) + '</div>' : '') +
          (p.link && deskSafeHref(p.link) ? '<a href="' + deskSafeHref(p.link) + '" target="_blank" rel="noopener noreferrer" class="desk-meta">Mở trang dịch vụ</a>' : '') +
        '</div>').join('') +
      '</div></div>' : '') +
      '<div class="desk-dna-card"><h4>Tuyên bố cấm</h4><div class="desk-alert-box">' + listHtml(d.forbiddenClaims) + '</div></div>' +
      '<div class="desk-dna-card"><h4>Mục cần xác nhận</h4><div class="desk-warn-box">' + listHtml(d.pendingConfirmations) + '</div></div>' +
    '</div>' +
    '<details class="desk-raw-details"><summary>Xem dữ liệu kỹ thuật (JSON)</summary><pre>' + esc(JSON.stringify(parsed, null, 2)) + '</pre></details>' +
  '</div>';
}
function deskRenderStepOutput(step){
  const o = deskSafeJson(step.text);
  if(o && typeof o === 'object'){
    if(typeof o.write === 'boolean' && typeof o.research === 'boolean'){
      return '<div style="display:grid;gap:8px">' +
        '<div class="desk-tag-list">' +
          '<span class="desk-badge ' + (o.research ? 'running' : 'stopped') + '">Nghiên cứu: ' + (o.research ? 'Có' : 'Không') + '</span>' +
          '<span class="desk-badge ' + (o.write ? 'running' : 'stopped') + '">Viết nháp: ' + (o.write ? 'Có' : 'Không') + '</span>' +
        '</div>' +
        deskRenderMarkdown(o.brief || '') +
      '</div>';
    }
    if(typeof o.pass === 'boolean'){
      const issues = Array.isArray(o.issues) ? o.issues : [];
      return '<div style="display:grid;gap:8px">' +
        '<div class="desk-tag-list">' +
          '<span class="desk-badge ' + (o.pass ? 'ready' : 'failed') + '">' + (o.pass ? 'Đạt' : 'Chưa đạt') + '</span>' +
          (o.unverified ? '<span class="desk-badge blocked">Cần xác minh nguồn</span>' : '') +
        '</div>' +
        (o.note ? '<div>' + deskRenderMarkdown(o.note) + '</div>' : '') +
        (issues.length ? '<div class="desk-warn-box"><strong>Vấn đề ghi nhận</strong><ul>' + issues.map(x => '<li>' + esc(typeof x === 'string' ? x : JSON.stringify(x)) + '</li>').join('') + '</ul></div>' : '') +
      '</div>';
    }
  }
  return deskRenderMarkdown(step.text || '');
}
function deskJobTokens(j){
  return (j.steps || []).reduce((sum, s) => sum + (Number(s.tokens) || 0), 0);
}
function deskHasRunning(jobs = deskState.jobs){
  return jobs.some(j => j.status === 'running');
}
function deskStopPoll(){
  if(deskState.pollTimer){ clearTimeout(deskState.pollTimer); deskState.pollTimer = null; }
}
function deskSchedulePoll(v, seq){
  deskStopPoll();
  if(!deskHasRunning()) return;
  if(!DESK_PAGES.has(page) || !v?.isConnected || seq !== deskState.renderSeq) return;
  deskState.pollTimer = setTimeout(async () => {
    deskState.pollTimer = null;
    if(!DESK_PAGES.has(page) || !v.isConnected || seq !== deskState.renderSeq) return;
    try {
      const jobs = await api('jobs');
      if(seq !== deskState.renderSeq || !DESK_PAGES.has(page) || !v.isConnected) return;
      deskState.jobs = Array.isArray(jobs) ? jobs : [];
      if(page === 'Leader' && !deskHasRunning()) deskState.messages = await api('history?session=' + encodeURIComponent(session));
      if(seq !== deskState.renderSeq || !DESK_PAGES.has(page)) return;
      deskRenderCurrent(v, true);
      if(deskHasRunning()) deskSchedulePoll(v, seq);
    } catch {
      if(deskHasRunning() && DESK_PAGES.has(page) && v.isConnected && seq === deskState.renderSeq){
        deskState.pollTimer = setTimeout(() => deskSchedulePoll(v, seq), 6000);
      }
    }
  }, 2600);
}
async function deskCopy(text, btn){
  const prev = btn ? btn.textContent : '';
  try {
    if(navigator.clipboard?.writeText) await navigator.clipboard.writeText(text);
    else {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.append(ta); ta.select(); document.execCommand('copy'); ta.remove();
    }
    if(btn){ btn.textContent = 'Đã sao chép'; setTimeout(() => { btn.textContent = prev; }, 1600); }
  } catch {
    if(btn){ btn.textContent = 'Lỗi sao chép'; setTimeout(() => { btn.textContent = prev; }, 1600); }
  }
}
const APPROVAL_OUTDATED_MSG = 'Máy chủ cần cập nhật để duyệt trước khi giao việc. Hãy khởi động lại TOPCOM AI Leader.';
function deskApprovalReady(){ return data?.approvalFlow === true; }
function deskJobHasApprovalData(j){
  return !!((j?.plan && typeof j.plan === 'object') || (Array.isArray(j?.versions) && j.versions.length > 0));
}
function deskJobVersion(j){
  const v = Number(j?.version);
  return Number.isInteger(v) && v >= 1 ? v : 1;
}
function deskRenderPlanCard(j){
  const p = j?.plan;
  if(!p || typeof p !== 'object') return '';
  const steps = Array.isArray(p.steps) ? p.steps : [];
  const sources = Array.isArray(p.sources) ? p.sources : [];
  const est = Number.isFinite(Number(p.estimate)) ? '~' + deskFmtNum(p.estimate) + ' token' : '—';
  const ver = deskJobVersion(j);
  return '<div class="desk-plan-card">' +
    '<div class="desk-plan-meta">' +
      '<span>Phiên bản: <strong>v' + ver + '</strong></span>' +
      '<span>Model: <strong>' + esc(p.model || '—') + '</strong></span>' +
      '<span>Ước tính: <strong>' + esc(est) + '</strong></span>' +
    '</div>' +
    (p.summary ? '<div>' + esc(p.summary) + '</div>' : '') +
    (steps.length ? '<div><div class="desk-meta" style="margin-bottom:2px">Các bước dự kiến (' + steps.length + ')</div><ol class="desk-plan-list">' + steps.map(s => '<li>' + esc(s) + '</li>').join('') + '</ol></div>' : '') +
    (sources.length ? '<div><div class="desk-meta" style="margin-bottom:3px">Nguồn tham khảo (' + sources.length + ')</div><div class="desk-plan-sources">' + sources.map(src => {
      const s = String(src ?? '').trim();
      const href = deskSafeHref(s);
      return '<span class="desk-source-chip">' + (href ? '<a href="' + href + '" target="_blank" rel="noopener noreferrer">' + esc(s) + '</a>' : esc(s)) + '</span>';
    }).join('') + '</div></div>' : '') +
    (j.feedback ? '<div class="desk-version-fb"><strong>Góp ý cần xử lý:</strong> ' + esc(j.feedback) + '</div>' : '') +
  '</div>';
}
function deskRenderJobControls(j){
  const id = j.id;
  const ver = deskJobVersion(j);
  const busy = !!deskState.jobActionBusy[id];
  const ready = deskApprovalReady();
  const hasApprovalData = deskJobHasApprovalData(j);
  const err = deskState.jobActionErr[id] || '';
  const dis = (busy || !ready) ? ' disabled' : '';
  const fbDraft = deskState.jobFeedbackDraft[id] ?? '';
  let html = '';
  if(!ready){
    html += '<div class="desk-err" role="alert">' + esc(APPROVAL_OUTDATED_MSG) + '</div>';
  }
  if(['pending_approval','revision_pending','ready','blocked'].includes(j.status) && !hasApprovalData){
    html += '<div class="desk-toolbar">' +
      '<span class="desk-meta">Lịch sử (công việc cũ, không có kế hoạch/phiên bản để duyệt)</span>' +
      (j.status === 'ready' && j.answer ? '<button type="button" class="desk-btn sm" data-desk-copy="' + esc(id) + '">Sao chép bản nháp</button>' : '') +
    '</div>';
  } else if(j.status === 'pending_approval'){
    html += '<div class="desk-toolbar">' +
      '<button type="button" class="desk-btn sm primary" data-desk-approve="' + esc(id) + '"' + dis + '>' + (busy ? 'Đang xử lý…' : 'Duyệt & chạy (v' + ver + ')') + '</button>' +
      '<button type="button" class="desk-btn sm danger" data-desk-reject="' + esc(id) + '"' + dis + '>Từ chối</button>' +
      '<span class="desk-meta">Chỉ chạy sau khi bấm Duyệt & chạy.</span>' +
    '</div>';
  } else if(j.status === 'revision_pending'){
    html += '<div class="desk-toolbar">' +
      '<button type="button" class="desk-btn sm primary" data-desk-approve="' + esc(id) + '"' + dis + '>' + (busy ? 'Đang xử lý…' : 'Duyệt chỉnh sửa (v' + ver + ')') + '</button>' +
      '<button type="button" class="desk-btn sm danger" data-desk-reject="' + esc(id) + '"' + dis + '>Từ chối</button>' +
      '<span class="desk-meta">Phiên bản mới đang chờ duyệt, chưa chạy.</span>' +
    '</div>';
  } else if(j.status === 'running'){
    html += '<div class="desk-toolbar"><button type="button" class="desk-btn sm danger" data-desk-stop="' + esc(id) + '"' + dis + '>Dừng</button></div>';
  } else if(j.status === 'ready'){
    html += '<div class="desk-toolbar">' +
      '<button type="button" class="desk-btn sm primary" data-desk-accept="' + esc(id) + '"' + dis + '>' + (busy ? 'Đang lưu…' : 'Chấp nhận & lưu nội bộ') + '</button>' +
      (j.answer ? '<button type="button" class="desk-btn sm" data-desk-copy="' + esc(id) + '">Sao chép bản nháp</button>' : '') +
      '<span class="desk-meta">Chỉ lưu nội bộ, chưa đăng WordPress.</span>' +
    '</div>' +
    '<div class="desk-fb-box">' +
      '<textarea data-desk-fb-input="' + esc(id) + '" maxlength="2000" placeholder="Nhập góp ý để tạo phiên bản chỉnh sửa v' + (ver + 1) + ' (chưa tự chạy)…"' + dis + '>' + esc(fbDraft) + '</textarea>' +
      '<div class="desk-toolbar"><button type="button" class="desk-btn sm" data-desk-feedback="' + esc(id) + '"' + dis + '>Gửi góp ý (tạo v' + (ver + 1) + ')</button></div>' +
    '</div>';
  } else if(j.status === 'blocked'){
    html += '<div class="desk-fb-box">' +
      '<textarea data-desk-fb-input="' + esc(id) + '" maxlength="2000" placeholder="Nhập góp ý để tạo phiên bản chỉnh sửa v' + (ver + 1) + ' (chưa tự chạy)…"' + dis + '>' + esc(fbDraft) + '</textarea>' +
      '<div class="desk-toolbar"><button type="button" class="desk-btn sm primary" data-desk-feedback="' + esc(id) + '"' + dis + '>Gửi góp ý (tạo v' + (ver + 1) + ')</button></div>' +
    '</div>';
  } else if(['failed','stopped'].includes(j.status)){
    html += '<div class="desk-toolbar"><button type="button" class="desk-btn sm" data-desk-retry="' + esc(id) + '"' + dis + '>Thử lại</button></div>';
  } else if(j.status === 'approved'){
    html += '<div class="desk-meta">Đã chấp nhận & lưu nội bộ (chưa đăng WordPress).</div>';
  } else if(j.status === 'rejected'){
    html += '<div class="desk-meta">Đã từ chối kế hoạch này.</div>';
  }
  if(err && err !== APPROVAL_OUTDATED_MSG) html += '<div class="desk-err" role="alert">' + esc(err) + '</div>';
  return html;
}
function deskRenderVersions(j, originalBody){
  const list = Array.isArray(j?.versions) ? j.versions : [];
  if(!list.length) return '';
  const items = list.slice().sort((a, b) => (Number(b.version) || 0) - (Number(a.version) || 0));
  const hasOrig = typeof originalBody === 'string' && originalBody.trim().length > 0;
  return '<div class="desk-versions">' +
    '<div class="desk-meta">Lịch sử phiên bản (' + items.length + ')</div>' +
    items.map((ver, idx) => {
      const vNum = ver?.version ?? (items.length - idx);
      const draft = String(ver?.draft || '');
      const review = String(ver?.review || '');
      const leader = String(ver?.leader || '');
      const fb = String(ver?.feedback || '');
      const tags = [
        draft ? 'Bản nháp' : '',
        review ? 'Đánh giá' : '',
        leader ? 'Leader' : '',
        fb ? 'Góp ý' : ''
      ].filter(Boolean).join(' · ');
      return '<details class="desk-version-item"' + (idx === 0 ? ' open' : '') + '>' +
        '<summary><span>v' + esc(vNum) + '</span><span class="desk-meta">' + esc(tags || 'Chưa có nội dung') + '</span></summary>' +
        (fb ? '<div class="desk-version-section"><span class="desk-version-label">Góp ý</span><div class="desk-version-fb">' + esc(fb) + '</div></div>' : '') +
        (draft ? '<div class="desk-version-section"><span class="desk-version-label">Bản nháp</span><div class="desk-step-text" style="white-space:normal">' + deskRenderMarkdown(draft) + '</div>' +
          (hasOrig ? '<details class="desk-raw-details"><summary>So sánh với bài gốc</summary><div class="desk-compare-grid"><div class="desk-compare-col"><div class="desk-version-label" style="margin-bottom:4px">Bài gốc</div><pre>' + esc(originalBody) + '</pre></div><div class="desk-compare-col"><div class="desk-version-label" style="margin-bottom:4px">Bản nháp v' + esc(vNum) + '</div><pre>' + esc(draft) + '</pre></div></div></details>' : '') +
        '</div>' : '') +
        (review ? '<div class="desk-version-section"><span class="desk-version-label">Đánh giá</span><div class="desk-step-text" style="white-space:normal">' + deskRenderMarkdown(review) + '</div></div>' : '') +
        (leader ? '<div class="desk-version-section"><span class="desk-version-label">Leader</span><div class="desk-step-text" style="white-space:normal">' + deskRenderMarkdown(leader) + '</div></div>' : '') +
      '</details>';
    }).join('') +
  '</div>';
}
function deskRenderJobCard(j, opts = {}){
  const tok = deskJobTokens(j);
  const steps = j.steps || [];
  const stepChips = steps.map(s =>
    '<div class="desk-step-chip"><span><strong>' + esc(s.role) + '</strong>' + (s.error ? ' · <span class="desk-err">' + esc(s.error) + '</span>' : '') + '</span>' + deskBadge(s.status) + '</div>'
  ).join('');
  const ver = deskJobVersion(j);
  const verLabel = deskJobHasApprovalData(j) ? 'v' + ver : 'Lịch sử';
  const showAnswer = (j.status === 'ready' || j.status === 'approved') && j.answer;
  const title = String(j.message || '');
  const shortTitle = title.slice(0, 80) + (title.length > 80 ? '…' : '');
  const artTitle = j.contentId ? (deskArticleTitle(j.contentId) || j.contentId) : '';
  return '<div class="desk-job-bubble">' +
    '<div class="desk-job-bubble-head">' +
      '<div class="desk-toolbar" style="gap:6px">' + deskBadge(j.status) + '<span class="desk-meta">' + verLabel + '</span><strong style="font-size:13px">' + esc(shortTitle) + '</strong></div>' +
      '<div class="desk-toolbar">' +
        (opts.inChat ? '<button type="button" class="desk-btn sm" data-desk-open-job="' + esc(j.id) + '">Chi tiết</button>' : '') +
        (!opts.inChat && j.session ? '<button type="button" class="desk-btn sm" data-desk-open-session="' + esc(j.session) + '">Mở hội thoại</button>' : '') +
      '</div>' +
    '</div>' +
    (opts.showArticle && artTitle ? '<div class="desk-meta">Bài viết: <button type="button" class="desk-link" data-desk-content="' + esc(j.contentId) + '">' + esc(artTitle) + '</button></div>' : '') +
    deskRenderPlanCard(j) +
    deskRenderJobControls(j) +
    (showAnswer
      ? '<div class="desk-answer-box" style="white-space:normal">' + deskRenderMarkdown(j.answer) + '</div>'
      : (j.status === 'running' ? '<div class="desk-meta">Team đang xử lý. Anh có thể xem từng bước bên dưới.</div>' : '')) +
    (stepChips ? '<details class="desk-msg-details"' + (j.status === 'running' ? ' open' : '') + '><summary>' + esc(deskStepSummary(j)) + (tok ? ' · ' + tok + ' token' : '') + '</summary><div class="desk-job-steps-inline" style="margin-top:6px">' + stepChips + '</div></details>' : '') +
    deskRenderVersions(j, opts.originalBody || '') +
  '</div>';
}
function deskRefreshAfterJobMutation(v){
  if(page === 'Bài viết' && deskState.articlePanel && deskState.articleContentId === selected){
    deskRenderArticleJobs();
    if(deskHasRunning(deskState.jobs.filter(j => j.contentId === deskState.articleContentId))) deskScheduleArticlePoll();
  } else if(DESK_PAGES.has(page)){
    deskRenderCurrent(v, true);
    if(deskHasRunning()) deskSchedulePoll(v, deskState.renderSeq);
  }
}
async function deskJobAction(id, action, btn, v, opts = {}){
  if(!deskApprovalReady()){
    deskState.jobActionErr[id] = APPROVAL_OUTDATED_MSG;
    deskRefreshAfterJobMutation(v);
    return;
  }
  if(deskState.jobActionBusy[id]) return;
  const isV2 = ['approve','reject','feedback','accept'].includes(action);
  const job = deskState.jobs.find(x => x.id === id);
  if(isV2 && !deskJobHasApprovalData(job)){
    deskState.jobActionErr[id] = 'Công việc cũ không có kế hoạch hoặc phiên bản để duyệt.';
    deskRefreshAfterJobMutation(v);
    return;
  }
  const version = opts.version ?? deskJobVersion(job);
  let body = {};
  if(isV2){
    body = { version };
    if(action === 'feedback'){
      const fb = String(opts.feedback ?? deskState.jobFeedbackDraft[id] ?? '').trim();
      if(!fb){
        deskState.jobActionErr[id] = 'Vui lòng nhập góp ý trước khi tạo phiên bản chỉnh sửa.';
        deskRefreshAfterJobMutation(v);
        return;
      }
      body.feedback = fb;
    }
  }
  deskState.jobActionBusy[id] = true;
  delete deskState.jobActionErr[id];
  if(btn) btn.disabled = true;
  deskRefreshAfterJobMutation(v);
  try {
    await api('jobs/' + encodeURIComponent(id) + '/' + action, body);
    if(action === 'feedback') delete deskState.jobFeedbackDraft[id];
    const jobs = await api('jobs');
    deskState.jobs = Array.isArray(jobs) ? jobs : [];
    if(page === 'Leader'){
      deskState.messages = await api('history?session=' + encodeURIComponent(session)).then(x => Array.isArray(x) ? x : []);
    }
  } catch(e){
    deskState.jobActionErr[id] = e.message || 'Không thực hiện được thao tác.';
  } finally {
    delete deskState.jobActionBusy[id];
    deskRefreshAfterJobMutation(v);
  }
}
function deskScheduleArticlePoll(){
  deskStopPoll();
  const panel = deskState.articlePanel;
  const id = deskState.articleContentId;
  const seq = deskState.articleJobsSeq;
  if(!panel || !id || page !== 'Bài viết' || selected !== id || !panel.isConnected) return;
  if(!deskHasRunning(deskState.jobs.filter(j => j.contentId === id))) return;
  deskState.pollTimer = setTimeout(async () => {
    deskState.pollTimer = null;
    if(page !== 'Bài viết' || selected !== id || seq !== deskState.articleJobsSeq || !panel.isConnected) return;
    try {
      const jobs = await api('jobs');
      if(page !== 'Bài viết' || selected !== id || seq !== deskState.articleJobsSeq || !panel.isConnected) return;
      deskState.jobs = Array.isArray(jobs) ? jobs : [];
      deskRenderArticleJobs();
      if(deskHasRunning(deskState.jobs.filter(j => j.contentId === id))) deskScheduleArticlePoll();
    } catch {
      deskState.pollTimer = setTimeout(deskScheduleArticlePoll, 6000);
    }
  }, 2600);
}
function deskRenderArticleJobs(){
  const panel = deskState.articlePanel;
  const id = deskState.articleContentId;
  if(!panel || !panel.isConnected) return;
  const list = deskState.jobs.filter(j => j.contentId === id);
  panel.innerHTML =
    '<div class="desk-panel-head"><h3>Lịch sử công việc AI (' + list.length + ')</h3><button type="button" class="desk-btn sm" id="dk-art-jobs-refresh">Cập nhật</button></div>' +
    '<div class="desk-panel-body">' +
      (list.length
        ? '<div class="desk-stack">' + list.map(j => deskRenderJobCard(j, { originalBody: deskState.articleOriginalBody })).join('') + '</div>'
        : '<p class="muted" style="margin:0">Chưa có công việc AI nào gắn với bài viết này. Bấm "Hỏi Leader về bài này" để giao việc.</p>') +
    '</div>';
  deskBindCommon(panel, panel);
  const ref = panel.querySelector('#dk-art-jobs-refresh');
  if(ref) ref.onclick = () => deskMountArticleJobs(panel, id, deskState.articleOriginalBody);
}
async function deskMountArticleJobs(panel, contentId, originalBody){
  if(!panel) return;
  const seq = ++deskState.articleJobsSeq;
  deskState.articlePanel = panel;
  deskState.articleContentId = contentId;
  deskState.articleOriginalBody = String(originalBody || '');
  try {
    const jobs = await api('jobs');
    if(seq !== deskState.articleJobsSeq || page !== 'Bài viết' || selected !== contentId || !panel.isConnected) return;
    deskState.jobs = Array.isArray(jobs) ? jobs : [];
    deskRenderArticleJobs();
    if(deskHasRunning(deskState.jobs.filter(j => j.contentId === contentId))) deskScheduleArticlePoll();
  } catch(e){
    if(seq !== deskState.articleJobsSeq || !panel.isConnected) return;
    panel.innerHTML = '<div class="desk-panel-head"><h3>Lịch sử công việc AI</h3></div><div class="desk-panel-body desk-err">Không tải được lịch sử công việc: ' + esc(e.message) + '</div>';
  }
}
async function deskSyncNow(btn, v){
  if(deskState.syncing) return;
  if(!confirm('Đồng bộ 1 chiều dữ liệu từ nguồn đã cấu hình (TOPCOM_SOURCE) vào bản sao? Lịch sử chat và ảnh tạo tay sẽ được giữ nguyên.')) return;
  deskState.syncing = true;
  if(btn){ btn.disabled = true; btn.textContent = 'Đang đồng bộ…'; }
  try {
    const manifest = await api('sync', {});
    data = await api('dashboard');
    deskState.knowledgeCache = {};
    deskState.selectedKnowledge = null;
    deskState.knowledgeText = '';
    if(el('status')) el('status').textContent = data.engine === 'codex' ? 'Codex' : 'Hermes';
    alert('Đã đồng bộ: ' + (manifest.counts?.content_item ?? 0) + ' bài viết, ' + (manifest.seoImages ?? 0) + ' ảnh SEO, ' + (manifest.skills ?? 0) + ' skills, ' + (manifest.agents ?? 0) + ' vai trò agent.');
    if(p === 'Viết bài Facebook' && typeof deskFacebookStudio === 'function'){
    deskFacebookStudio(v);
    return;
  }
  if(p === 'Viết bài SEO' && typeof deskSeoStudio === 'function'){
    deskSeoStudio(v);
    return;
  }
  deskRenderCurrent(v, false);
  } catch(e){
    alert('Lỗi đồng bộ: ' + (e.message || 'Không thể đồng bộ'));
  } finally {
    deskState.syncing = false;
    if(btn){ btn.disabled = false; btn.textContent = 'Đồng bộ dữ liệu nguồn'; }
  }
}
function deskBadge(s){
  return '<span class="desk-badge ' + deskStatusClass(s) + '">' + esc(deskStatusLabel(s)) + '</span>';
}
function deskStepSummary(j){
  const steps = j.steps || [];
  const done = steps.filter(s => s.status === 'ready' || s.status === 'done').length;
  return steps.length ? (done + '/' + steps.length + ' bước') : 'Chờ xử lý';
}
function deskBindCommon(container, v){
  container.querySelectorAll('[data-desk-content]').forEach(b => b.onclick = () => openContent(b.dataset.deskContent));
  container.querySelectorAll('[data-desk-go]').forEach(b => b.onclick = () => go(b.dataset.deskGo));
  container.querySelectorAll('[data-desk-stop]').forEach(b => b.onclick = e => {
    e.stopPropagation(); deskJobAction(b.dataset.deskStop, 'stop', b, v);
  });
  container.querySelectorAll('[data-desk-retry]').forEach(b => b.onclick = e => {
    e.stopPropagation(); deskJobAction(b.dataset.deskRetry, 'retry', b, v);
  });
  container.querySelectorAll('[data-desk-approve]').forEach(b => b.onclick = e => {
    e.stopPropagation(); deskJobAction(b.dataset.deskApprove, 'approve', b, v);
  });
  container.querySelectorAll('[data-desk-reject]').forEach(b => b.onclick = e => {
    e.stopPropagation(); deskJobAction(b.dataset.deskReject, 'reject', b, v);
  });
  container.querySelectorAll('[data-desk-accept]').forEach(b => b.onclick = e => {
    e.stopPropagation(); deskJobAction(b.dataset.deskAccept, 'accept', b, v);
  });
  container.querySelectorAll('[data-desk-fb-input]').forEach(ta => ta.oninput = () => {
    deskState.jobFeedbackDraft[ta.dataset.deskFbInput] = ta.value;
  });
  container.querySelectorAll('[data-desk-feedback]').forEach(b => b.onclick = e => {
    e.stopPropagation();
    const id = b.dataset.deskFeedback;
    const ta = container.querySelector('[data-desk-fb-input="' + id + '"]');
    deskJobAction(id, 'feedback', b, v, { feedback: ta ? ta.value : deskState.jobFeedbackDraft[id] });
  });
  container.querySelectorAll('[data-desk-open-session]').forEach(b => b.onclick = e => {
    e.stopPropagation();
    session = b.dataset.deskOpenSession;
    localStorage.setItem('topcom-session', session);
    go('Leader');
  });
  container.querySelectorAll('[data-desk-open-job]').forEach(b => b.onclick = () => {
    deskState.selectedJobId = b.dataset.deskOpenJob;
    go('Công việc');
  });
  container.querySelectorAll('[data-desk-copy]').forEach(b => b.onclick = e => {
    e.stopPropagation();
    const job = deskState.jobs.find(x => x.id === b.dataset.deskCopy);
    if(job?.answer) deskCopy(job.answer, b);
  });
}

/* Main entry point called by index.html */
async function desk(p, v){
  deskStopPoll();
  const seq = ++deskState.renderSeq;
  deskState.root = v;
  const sub = el('sub');
  if(sub){
    sub.textContent = ({
      'Tổng quan':'Nội dung và tiến độ biên tập',
      'Leader':'Tư vấn trực tiếp hoặc giao việc cho đội ngũ',
      'Viết bài Facebook':'Viết bài Facebook, nguồn học giọng văn và kho bài viết Facebook',
      'Viết bài SEO':'Viết bài SEO Website chuẩn cấu trúc H2/H3 theo Skill SEO riêng và kho bài viết SEO',
      'Công việc':'Theo dõi, dừng, thử lại và xem kết quả các tác vụ',
      'Đội ngũ':'Leader và ba chuyên viên · 5 bước xử lý',
      'Kế hoạch':'Danh sách mục tiêu SEO và bài viết liên quan',
      'Kênh & Social':'Kết nối trực tiếp website, Google và các kênh social của TOPCOM',
      'Kho tri thức':'DNA thương hiệu, kỹ năng SEO, vai trò agent và tài liệu',
      'Cài đặt':'Quản lý nhà cung cấp AI (Codex / Antigravity) và phân công model theo tác vụ'
    })[p] || 'Dữ liệu TOPCOM';
  }
  if(p === 'Viết bài Facebook' && typeof deskFacebookStudio === 'function'){
    deskFacebookStudio(v);
    return;
  }
  if(p === 'Viết bài SEO' && typeof deskSeoStudio === 'function'){
    deskSeoStudio(v);
    return;
  }
  deskRenderCurrent(v, false);
  try {
    const reqs = [api('jobs').then(r => Array.isArray(r) ? r : [])];
    if(p === 'Leader'){
      reqs.push(api('threads').then(r => Array.isArray(r) ? r : []));
      reqs.push(api('history?session=' + encodeURIComponent(session)).then(r => Array.isArray(r) ? r : []));
      reqs.push(api('team').catch(() => null));
    } else if(p === 'Đội ngũ'){
      reqs.push(api('team').catch(() => null));
      reqs.push(api('agent-settings').catch(() => null));
    } else if(p === 'Tổng quan'){
      reqs.push(api('team').catch(() => null));
    } else if(p === 'Kênh & Social'){
      reqs.push(api('social').catch(() => null));
    } else if(p === 'Kho tri thức'){
      reqs.push(api('fb/state').catch(() => null));
    } else if(p === 'Cài đặt'){
      reqs.push(api('ai-settings').catch(() => null));
    }
    const res = await Promise.all(reqs);
    if(seq !== deskState.renderSeq || page !== p || !v.isConnected) return;
    deskState.jobs = res[0];
    if(!deskState.selectedJobId && deskState.jobs.length) deskState.selectedJobId = deskState.jobs[0].id;
    if(p === 'Leader'){
      deskState.threads = res[1] || [];
      deskState.messages = res[2] || [];
      deskState.team = res[3] || deskState.team;
    } else if(p === 'Đội ngũ'){
      deskState.team = res[1] || deskState.team;
      deskState.agentSettings = res[2] || deskState.agentSettings;
    } else if(p === 'Tổng quan'){
      deskState.team = res[1] || deskState.team;
    } else if(p === 'Kênh & Social'){
      deskState.social = res[1] || null;
    } else if(p === 'Kho tri thức'){
      deskState.fbState = res[1] || null;
    } else if(p === 'Cài đặt'){
      deskState.aiSettingsData = res[1] || null;
    }
    if(p === 'Viết bài Facebook' && typeof deskFacebookStudio === 'function'){
    deskFacebookStudio(v);
    return;
  }
  if(p === 'Viết bài SEO' && typeof deskSeoStudio === 'function'){
    deskSeoStudio(v);
    return;
  }
  deskRenderCurrent(v, false);
    if(deskHasRunning()) deskSchedulePoll(v, seq);
  } catch(e){
    if(seq !== deskState.renderSeq || !v.isConnected) return;
    const errBox = v.querySelector('[data-desk-error]');
    if(errBox) errBox.textContent = 'Không tải được dữ liệu: ' + e.message;
  }
}

function deskRenderCurrent(v, partial){
  if(page === 'Tổng quan') deskOverview(v);
  else if(page === 'Leader') deskLeader(v, partial);
  else if(page === 'Viết bài Facebook' && typeof deskFacebookStudio === 'function') deskFacebookStudio(v);
  else if(page === 'Viết bài SEO' && typeof deskSeoStudio === 'function') deskSeoStudio(v);
  else if(page === 'Công việc') deskJobs(v);
  else if(page === 'Đội ngũ') deskTeam(v);
  else if(page === 'Kế hoạch') deskPlans(v);
  else if(page === 'Kênh & Social') deskSocial(v);
  else if(page === 'Kho tri thức') deskKnowledge(v);
  else if(page === 'Cài đặt') deskSettings(v);
}

function deskFmtNum(n){
  return (n != null && Number.isFinite(Number(n))) ? Number(n).toLocaleString('vi-VN') : '—';
}
function deskMetricCard(label, value, sub, tone, isEmpty){
  return '<div class="desk-metric' + (tone ? ' tone-' + tone : '') + '">' +
    '<span class="desk-metric-label">' + esc(label) + '</span>' +
    '<strong class="desk-metric-value' + (isEmpty ? ' is-empty' : '') + '">' + esc(value) + '</strong>' +
    '<span class="desk-metric-sub">' + esc(sub) + '</span>' +
  '</div>';
}
function deskDirectServices(lc, an){
  const ga4 = lc?.ga4 || {}, gsc = lc?.search_console || {}, ads = lc?.google_ads || {};
  const kp = lc?.keyword_planner || {}, psi = lc?.pagespeed || {}, sh = lc?.sheets || {};
  const lw = lc?.wordpress || {}, fb = lc?.facebook || {}, ig = lc?.instagram || {};
  const tt = lc?.tiktok || {}, zl = lc?.zalo || {};
  const ga4T = an?.ga4?.totals, gscT = an?.gsc?.totals;
  const pages = Array.isArray(fb.pages) ? fb.pages : [];
  const igs = Array.isArray(ig.instagram) ? ig.instagram : [];
  const pageNames = pages.map(p => p.name).filter(Boolean).join(', ');
  const igNames = igs.map(i => i.username ? '@' + String(i.username).replace(/^@/, '') : (i.name || '')).filter(Boolean).join(', ');
  return [
    {
      key: 'ga4', group: 'google', name: 'Google Analytics 4', sub: 'GA4 · Traffic website',
      status: ga4.status || 'disconnected', configured: !!ga4.configured, meta: ga4,
      rows: [
        ['Property ID', ga4.propertyId || '—'],
        ['Tài khoản', ga4.clientEmail || '—'],
        ['Phiên / Users', ga4T ? deskFmtNum(ga4T.sessions) + ' / ' + deskFmtNum(ga4T.totalUsers) : (ga4.sessions != null ? deskFmtNum(ga4.sessions) + ' / ' + deskFmtNum(ga4.totalUsers) : 'Chưa tải')],
        ['Xem trang', ga4T ? deskFmtNum(ga4T.screenPageViews) : '—'],
        ['Kiểm tra', ga4.lastCheckedAt ? deskShortTime(ga4.lastCheckedAt) : '—'],
      ],
      scopes: ['Phiên & Người dùng', 'Nguồn traffic', 'Trang xem nhiều', 'Chỉ đọc'],
      error: ga4.lastError || null,
    },
    {
      key: 'search_console', group: 'google', name: 'Google Search Console', sub: 'GSC · Tìm kiếm tự nhiên',
      status: gsc.status || 'disconnected', configured: !!gsc.configured, meta: gsc,
      rows: [
        ['Site URL', gsc.siteUrl || '—'],
        ['Tài khoản', gsc.clientEmail || '—'],
        ['Click / Hiển thị', gscT ? deskFmtNum(gscT.clicks) + ' / ' + deskFmtNum(gscT.impressions) : 'Chưa tải'],
        ['CTR / Vị trí TB', gscT?.ctr != null ? (Number(gscT.ctr) * 100).toFixed(1) + '% / ' + Number(gscT.position || 0).toFixed(1) : '—'],
        ['Kiểm tra', gsc.lastCheckedAt ? deskShortTime(gsc.lastCheckedAt) : '—'],
      ],
      scopes: ['Click & Hiển thị', 'CTR & Vị trí TB', 'Top từ khóa', 'Chỉ đọc'],
      error: gsc.lastError || null,
    },
    {
      key: 'google_ads', group: 'google', name: 'Google Ads', sub: 'Quảng cáo tìm kiếm & MCC',
      status: ads.status || 'disconnected', configured: !!ads.configured, meta: ads,
      rows: [
        ['Tài khoản', ads.clientEmail || '—'],
        ['Customer IDs', ads.customerIds?.length ? ads.customerIds.slice(0, 3).join(', ') + (ads.customerIds.length > 3 ? ' (+' + (ads.customerIds.length - 3) + ')' : '') : '—'],
        ['Số tài khoản', ads.accountsCount ? ads.accountsCount + ' tài khoản' : '—'],
        ['Kiểm tra', ads.lastCheckedAt ? deskShortTime(ads.lastCheckedAt) : '—'],
      ],
      scopes: ['Tài khoản + MCC', 'Chỉ số chiến dịch', 'Ngân sách'],
      error: ads.lastError || null,
    },
    {
      key: 'keyword_planner', group: 'google', name: 'Google Keyword Planner', sub: 'Nghiên cứu lượng tìm kiếm',
      status: kp.status || 'disconnected', configured: !!kp.configured, meta: kp,
      rows: [
        ['Tài khoản', kp.clientEmail || '—'],
        ['Customer IDs', kp.customerIds?.length ? kp.customerIds.slice(0, 3).join(', ') : '—'],
        ['Dev Token', kp.hasDevToken ? 'Đã lưu' : 'Chưa có'],
        ['Kiểm tra', kp.lastCheckedAt ? deskShortTime(kp.lastCheckedAt) : '—'],
      ],
      scopes: ['Ý tưởng từ khóa', 'Lượng tìm / tháng', 'Chỉ đọc'],
      error: kp.lastError || null,
    },
    {
      key: 'pagespeed', group: 'google', name: 'PageSpeed Insights', sub: 'Tốc độ & Core Web Vitals',
      status: psi.status || 'disconnected', configured: !!psi.configured, meta: psi,
      rows: [
        ['Trang đo', psi.siteUrl || '—'],
        ['Khóa API', psi.keyHint || '—'],
        ['Điểm / LCP', psi.score != null ? psi.score + '/100' + (psi.lcpMs != null ? ' · ' + (psi.lcpMs / 1000).toFixed(1) + 's' : '') : '—'],
        ['Kiểm tra', psi.lastCheckedAt ? deskShortTime(psi.lastCheckedAt) : '—'],
      ],
      scopes: ['Điểm hiệu năng', 'LCP / CLS / INP', 'Chỉ đọc'],
      error: psi.lastError || null,
    },
    {
      key: 'sheets', group: 'google', name: 'Google Sheets', sub: 'Đọc bảng tính đã chọn',
      status: sh.status || 'disconnected', configured: !!sh.configured, meta: sh,
      rows: [
        ['Tài khoản', sh.clientEmail || '—'],
        ['Sheet mặc định', sh.spreadsheetTitle || sh.spreadsheetId || '—'],
        ['Kiểm tra', sh.lastCheckedAt ? deskShortTime(sh.lastCheckedAt) : '—'],
      ],
      scopes: ['Chỉ đọc', 'Kiểm tra tên bảng tính'],
      error: sh.lastError || null,
    },
    {
      key: 'wordpress', group: 'website', name: 'WordPress', sub: 'Website đăng bài SEO',
      status: lw.status || 'disconnected', configured: !!lw.configured, meta: lw,
      rows: [
        ['Site URL', lw.siteUrl || '—'],
        ['Tài khoản', lw.user || lw.username || '—'],
        ['Bài tải trực tiếp', lw.status === 'active' ? deskFmtNum(lw.postsCount ?? 0) + ' bài' : '—'],
        ['Kiểm tra', lw.lastCheckedAt ? deskShortTime(lw.lastCheckedAt) : '—'],
      ],
      scopes: ['Đăng bài SEO', 'Application Password', 'Đọc bài live'],
      error: lw.lastError || null,
    },
    {
      key: 'facebook', group: 'social', name: 'Facebook Fanpage', sub: 'Meta Graph API',
      status: fb.status === 'active' ? 'active' : (fb.status === 'error' ? 'error' : 'disconnected'),
      configured: !!fb.configured, meta: fb,
      rows: [
        ['Số Fanpage', pages.length ? pages.length + ' trang' : '0'],
        ['Tên Fanpage', pageNames || '—'],
        ['Kiểm tra', fb.lastCheckedAt ? deskShortTime(fb.lastCheckedAt) : '—'],
      ],
      scopes: ['Fanpage', 'Meta Graph API'],
      error: fb.lastError || null,
    },
    {
      key: 'instagram', group: 'social', name: 'Instagram Business', sub: 'Meta Graph API',
      status: ig.status === 'active' ? 'active' : (ig.status === 'error' ? 'error' : 'disconnected'),
      configured: !!ig.configured, meta: ig,
      rows: [
        ['Số tài khoản', igs.length ? igs.length + ' tài khoản' : '0'],
        ['Tài khoản', igNames || '—'],
        ['Kiểm tra', ig.lastCheckedAt ? deskShortTime(ig.lastCheckedAt) : '—'],
      ],
      scopes: ['Instagram Business', 'Meta Graph API'],
      error: ig.lastError || null,
    },
    {
      key: 'tiktok', group: 'social', name: 'TikTok', sub: 'Content / Business API',
      status: tt.status || 'disconnected', configured: !!tt.configured, meta: tt,
      rows: [
        ['Kênh / Handle', tt.handle || tt.displayName || '—'],
        ['Advertiser IDs', tt.advertiserIds?.length ? tt.advertiserIds.join(', ') : '—'],
        ['Kiểm tra', tt.lastCheckedAt ? deskShortTime(tt.lastCheckedAt) : '—'],
      ],
      scopes: ['Đăng video', 'Ads Insight'],
      error: tt.lastError || null,
    },
    {
      key: 'zalo', group: 'social', name: 'ZL-CRM (Zalo)', sub: 'Hội thoại & nick Zalo',
      status: zl.status || 'disconnected', configured: !!zl.configured, meta: zl,
      rows: [
        ['Địa chỉ CRM', zl.baseUrl || '—'],
        ['Số nick Zalo', zl.accountsCount ? zl.accountsCount + ' nick' : '0'],
        ['Kiểm tra', zl.lastCheckedAt ? deskShortTime(zl.lastCheckedAt) : '—'],
      ],
      scopes: ['Hội thoại Zalo', 'Follow-up'],
      error: zl.lastError || null,
    },
  ];
}
function deskRenderConnForm(sv, lc){
  const k = sv.key, m = sv.meta || {};
  const reuseGoogleHtml = lc?.savedGoogleEmail
    ? '<label class="desk-chk-item"><input type="checkbox" data-f="reuse_google"' + (!m.configured ? ' checked' : '') + '><span>Dùng thông tin Google đã lưu (' + esc(lc.savedGoogleEmail) + ')</span></label>'
    : '';
  const googleKeyInputs = reuseGoogleHtml +
    '<input type="file" accept=".json,application/json" class="desk-input" data-conn-file aria-label="Chọn file Service Account JSON">' +
    '<textarea rows="2" class="desk-textarea" data-f="service_account_json" placeholder="' + (m.configured || lc?.savedGoogleEmail ? 'Để trống nếu giữ/dùng lại khóa đã lưu' : 'Dán Service Account JSON...') + '"></textarea>';
  let fields = '';
  if(k === 'ga4'){
    fields = '<input class="desk-input" data-f="property_id" placeholder="GA4 Property ID (vd: 491282154)" value="' + esc(m.propertyId || '') + '">' +
      googleKeyInputs;
  } else if(k === 'search_console'){
    fields = googleKeyInputs +
      '<input class="desk-input" data-f="site_url" placeholder="Site URL (vd: https://example.com/)" value="' + esc(m.siteUrl || '') + '">';
  } else if(k === 'google_ads' || k === 'keyword_planner'){
    fields = googleKeyInputs +
      '<input class="desk-input" data-f="customer_ids" placeholder="Customer ID (vd: 123-456-7890)" value="' + esc((m.customerIds || []).join(', ')) + '">' +
      '<input type="password" class="desk-input" data-f="developer_token" placeholder="Developer Token (nếu Google yêu cầu)">';
  } else if(k === 'sheets'){
    fields = googleKeyInputs +
      '<input class="desk-input" data-f="default_spreadsheet" placeholder="Link hoặc ID bảng tính cần đọc" value="' + esc(m.defaultSpreadsheet || '') + '">';
  } else if(k === 'pagespeed'){
    fields = '<input type="password" class="desk-input" data-f="api_key" placeholder="' + (m.configured ? 'Để trống nếu giữ khóa ' + (m.keyHint || '') : 'API Key PageSpeed Insights (AIza…)') + '">' +
      '<input class="desk-input" data-f="site_url" placeholder="URL đo thử (vd: https://example.com/)" value="' + esc(m.siteUrl || '') + '">';
  } else if(k === 'wordpress'){
    fields = '<input class="desk-input" data-f="site_url" placeholder="https://example.com" value="' + esc(m.siteUrl || '') + '">' +
      '<button type="button" class="desk-btn sm primary" data-wp-oauth>Kết nối WordPress (1 chạm)</button>' +
      '<details class="desk-raw-details"><summary>Hoặc nhập Application Password thủ công</summary><div style="display:grid;gap:6px;margin-top:6px">' +
        '<input class="desk-input" data-f="username" placeholder="Username WordPress" value="' + esc(m.username || '') + '">' +
        '<input type="password" class="desk-input" data-f="app_password" placeholder="Application Password">' +
      '</div></details>';
  } else if(k === 'facebook'){
    fields = '<a class="desk-btn sm" href="/api/oauth/meta/start">Đăng nhập Facebook (1 chạm)</a>' +
      '<input type="password" class="desk-input" data-f="access_token" placeholder="Meta Access Token (System User / OAuth)">';
  } else if(k === 'instagram'){
    fields = '<a class="desk-btn sm" href="/api/oauth/meta/start">Đăng nhập Meta (1 chạm)</a>' +
      (lc?.savedMetaReady ? '<label class="desk-chk-item"><input type="checkbox" data-f="reuse_meta"' + (!m.configured ? ' checked' : '') + '><span>Dùng lại token Facebook đã lưu</span></label>' : '') +
      '<input type="password" class="desk-input" data-f="access_token" placeholder="Hoặc dán Meta Access Token...">';
  } else if(k === 'tiktok'){
    fields = '<input type="password" class="desk-input" data-f="access_token" placeholder="TikTok Access Token">' +
      '<input class="desk-input" data-f="handle" placeholder="Handle (vd: @topcom)" value="' + esc(m.handle || '') + '">' +
      '<input class="desk-input" data-f="advertiser_ids" placeholder="Advertiser IDs (tùy chọn, cách nhau dấu phẩy)" value="' + esc((m.advertiserIds || []).join(', ')) + '">';
  } else if(k === 'zalo'){
    fields = '<input class="desk-input" data-f="base_url" placeholder="https://crm.example.com" value="' + esc(m.baseUrl || '') + '">' +
      '<input type="password" class="desk-input" data-f="api_key" placeholder="ZL-CRM Public API key">';
  }
  return '<div class="desk-conn-form" data-form-for="' + esc(k) + '">' + fields +
    '<div class="desk-toolbar">' +
      '<button type="button" class="desk-btn sm primary" data-conn-save="' + esc(k) + '">Lưu & kiểm tra</button>' +
      '<button type="button" class="desk-btn sm" data-conn-toggle="' + esc(k) + '">Đóng</button>' +
    '</div>' +
  '</div>';
}
function deskGoogleHub(lc, services) {
  const g = lc.google || {}, linked = g.authMode === 'oauth';
  if (!Array.isArray(g.scopes)) return '<div class="desk-note">Google · '+services.filter(v=>v.status==='active').length+'/'+services.length+' hoạt động · Chưa kết nối Google OAuth.</div>'+services.filter(v=>v.error).map(v=>'<div class="desk-meta">'+esc(v.name+' · '+v.error)+'</div>').join('');
  const scopes = g.scopes;
  const ads = scopes.some(x=>x.endsWith('/adwords'));
  const sheets = scopes.some(x=>/\/spreadsheets(\.readonly)?$/.test(x));
  const hint = {
    ga4: !g.propertyId ? 'Chọn Property ID trong cấu hình GA4.' : 'Kiểm tra quyền đọc Analytics.',
    search_console: !g.siteUrl ? 'Chọn website trong Search Console.' : 'Kiểm tra quyền truy cập website.',
    sheets: [!sheets && 'Cấp quyền đọc Sheets', !lc.sheets?.spreadsheetId && 'nhập link bảng tính'].filter(Boolean).join(' · '),
    pagespeed: 'Thử đo công khai hoặc thêm API key PageSpeed Insights.',
    google_ads: [!ads && 'Cấp quyền Google Ads', !lc.google_ads?.hasDevToken && 'thêm Developer Token'].filter(Boolean).join(' · '),
    keyword_planner: 'Dùng chung tài khoản và Developer Token với Google Ads.'
  };
  const items = services.map(v=>{
    const active = v.status === 'active';
    const detail = active ? (v.key === 'keyword_planner' ? 'Đã thử truy vấn từ khóa' : v.meta.clientEmail || v.meta.siteUrl || 'Đã kiểm tra') :
      v.error || g.checks?.[v.key] || hint[v.key] || 'Cần kiểm tra';
    return '<div class="google-line"><strong>'+esc(v.name)+'</strong><span class="desk-meta">'+esc(active ? '✓ '+detail : detail)+'</span></div>';
  }).join('');
  const activeGoogle = services.filter(v=>v.status==='active').length;
  return '<section class="desk-social-card"><div class="desk-social-card-head"><strong>Google · '+esc(g.clientEmail || 'Chưa đăng nhập')+'</strong><span class="desk-meta">'+activeGoogle+'/'+services.length+' hoạt động</span></div>'+
    '<div class="desk-toolbar"><a class="desk-btn sm primary" href="/api/oauth/google/start">'+(linked?'Cập nhật quyền đọc':'Đăng nhập Google')+'</a>'+
    (!ads && lc.google_ads?.status!=='active' ? '<a class="desk-btn sm" href="/api/oauth/google/start?ads=1">Đăng nhập kèm quyền quản lý Google Ads</a>' : '')+
    (linked ? '<button class="desk-btn sm" data-conn-test="google">Kiểm tra tất cả</button>' : '')+'</div>'+
    services.filter(v=>v.error).map(v=>'<div class="desk-meta">'+esc(v.name+' · '+v.error)+'</div>').join('')+
    '<details class="desk-raw-details"><summary>Chi tiết quyền &amp; trạng thái Google ('+activeGoogle+'/'+services.length+')</summary>'+
    '<div class="desk-meta" style="margin:6px 0">Quyền đọc gồm Analytics, Search Console và Sheets. Chỉ chọn quyền quản lý Ads nếu anh dùng Ads hoặc Keyword Planner.</div>'+
    items+'</details></section>';
}
function deskRenderServiceCards(services, compact, lc){
  return '<div class="desk-social-grid">' + services.map(sv => {
    const badgeCls = sv.status === 'active' ? 'ready' : sv.status === 'error' ? 'failed' : 'stopped';
    const badgeLbl = sv.status === 'active' ? 'Hoạt động' : sv.status === 'error' ? 'Lỗi' : 'Chưa nối';
    const visibleRows = compact ? sv.rows.slice(0, 3) : sv.rows;
    const isOpen = !compact && deskState.openConnKey === sv.key;
    const detailsBody = '<div class="desk-conn-kv">' + visibleRows.map(([k, val]) => '<div class="desk-conn-row"><span>' + esc(k) + '</span><strong>' + esc(val) + '</strong></div>').join('') + '</div>' +
      (!compact && sv.scopes?.length ? '<div class="desk-scope-tags" style="margin-top:6px">' + sv.scopes.map(sc => '<span class="desk-scope-tag">' + esc(sc) + '</span>').join('') + '</div>' : '');
    return '<div class="desk-social-card">' +
      '<div class="desk-social-card-head"><div><strong>' + esc(sv.name) + '</strong><div class="desk-meta">' + esc(sv.sub) + '</div></div>' +
      '<span class="desk-badge ' + badgeCls + '">' + badgeLbl + '</span></div>' +
      (compact ? detailsBody : '<details class="desk-raw-details"><summary>Thông tin kỹ thuật</summary>' + detailsBody + '</details>') +
      (sv.error ? '<div class="desk-err">' + esc(sv.error) + '</div>' : '') +
      (!compact && (sv.group!=='google' || Array.isArray(lc?.google?.scopes)) ? '<div class="desk-toolbar">' +
        '<button type="button" class="desk-btn sm' + (!sv.configured && !isOpen ? ' primary' : '') + '" data-conn-toggle="' + esc(sv.key) + '">' + (isOpen ? 'Đóng' : (sv.configured ? 'Cấu hình' : 'Kết nối')) + '</button>' +
        (sv.configured ? '<button type="button" class="desk-btn sm" data-conn-test="' + esc(sv.key) + '">Kiểm tra</button><button type="button" class="desk-btn sm danger" data-conn-disc="' + esc(sv.key) + '">Ngắt</button>' : '') +
      '</div>' : '') +
      (isOpen ? deskRenderConnForm(sv, lc) : '') +
    '</div>';
  }).join('') + '</div>';
}

/* 1. Tổng quan */
function deskOverview(v){
  const content = data?.content || [];
  const goals = data?.goals || [];
  const jobs = deskState.jobs;
  const running = jobs.filter(j => j.status === 'running').length;
  const pending = jobs.filter(j => j.status === 'pending_approval' || j.status === 'revision_pending').length;
  const ready = jobs.filter(j => j.status === 'ready').length;
  const attn = jobs.filter(j => j.status === 'blocked' || j.status === 'failed').length;
  const awaiting = content.filter(c => !c.mock && c.status === 'awaiting_approval').length;
  const blockedCount = content.filter(c => c.status === 'blocked').length;
  const mockCount = content.filter(c => c.mock).length;
  const openGoals = goals.filter(g => !/done|completed|hoàn|đóng/i.test(String(g.status || ''))).length;
  const syncAt = data?.syncMeta?.created ? stamp(data.syncMeta.created) : 'Chưa rõ';
  const seo = data?.seoStats || {};
  const an = data?.analytics || null;
  const ga4T = an?.ga4?.totals || null;
  const gscT = an?.gsc?.totals || null;
  const techScore = seo.techRun?.score;
  const techIssues = seo.techIssuesOpen || null;
  const techIssuesSub = techIssues
    ? deskFmtNum(techIssues.total) + ' lỗi mở' + (techIssues.bySeverity?.critical != null ? ' · ' + techIssues.bySeverity.critical + ' nghiêm trọng' : '') + (techIssues.bySeverity?.high != null ? ' · ' + techIssues.bySeverity.high + ' cao' : '')
    : 'Chưa có dữ liệu lỗi';
  const idx = seo.indexCheck || null;
  const idxTotal = idx ? Number(idx.indexed || 0) + Number(idx.notIndexed || 0) : 0;
  const services = deskDirectServices(data?.localConnections, an);
  const activeDirect = services.filter(sv => sv.status === 'active').length;
  const pubPostsVal = seo.publishedPostsCount != null ? deskFmtNum(seo.publishedPostsCount) : '—';
  const kwSub = (seo.keywordsTotal != null ? deskFmtNum(seo.keywordsTotal) + ' từ khóa' : '— từ khóa') + ' · ' + (seo.suggestionsCount != null ? deskFmtNum(seo.suggestionsCount) + ' đề xuất SEO' : '— đề xuất SEO');

  const q = deskState.contentQuery.trim().toLowerCase();
  const filtered = content.filter(c => {
    if(deskState.contentFilter === 'awaiting' && (c.mock || c.status !== 'awaiting_approval')) return false;
    if(deskState.contentFilter === 'blocked' && c.status !== 'blocked') return false;
    if(deskState.contentFilter === 'mock' && !c.mock) return false;
    if(q && !String(c.title || '').toLowerCase().includes(q)) return false;
    return true;
  }).slice(0, 12);

  v.innerHTML =
    '<div class="desk">' +
      '<div class="desk-panel"><div class="desk-panel-body" style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">' +
        '<div class="desk-meta">Đồng bộ gần nhất: <strong>' + esc(syncAt) + '</strong> · Engine: <strong>' + esc(deskEngineLabel()) + '</strong>' + (data?.syncMeta?.seoImages != null ? ' · ' + esc(data.syncMeta.seoImages) + ' ảnh SEO' : '') + '</div>' +
        '<button class="desk-btn sm primary" id="dk-sync">Đồng bộ dữ liệu nguồn</button>' +
      '</div></div>' +
      '<div class="desk-metrics">' +
        deskMetricCard('Phiên truy cập', ga4T?.sessions != null ? deskFmtNum(ga4T.sessions) : 'Chưa tải', ga4T ? deskFmtNum(ga4T.totalUsers) + ' người dùng · ' + deskFmtNum(ga4T.screenPageViews) + ' xem trang' : 'Vào Kênh & Social tải số liệu', 'blue', ga4T?.sessions == null) +
        deskMetricCard('Tìm kiếm (GSC)', gscT?.clicks != null ? deskFmtNum(gscT.clicks) : 'Chưa tải', gscT ? deskFmtNum(gscT.impressions) + ' hiển thị' + (gscT.ctr != null ? ' · CTR ' + (Number(gscT.ctr) * 100).toFixed(1) + '% · VT ' + Number(gscT.position || 0).toFixed(1) : '') : 'Vào Kênh & Social tải số liệu', 'teal', gscT?.clicks == null) +
        deskMetricCard('Điểm kỹ thuật SEO', techScore != null ? techScore + '/100' : '—', techIssuesSub, 'violet', techScore == null) +
        deskMetricCard('Bài viết', deskFmtNum(content.length), awaiting + ' chờ duyệt · ' + blockedCount + ' bị chặn · ' + mockCount + ' đăng thử', 'amber', false) +
      '</div>' +
      '<details class="desk-more-metrics"><summary>Xem thêm chỉ số</summary>' +
        '<div class="desk-metrics">' +
          deskMetricCard('Index Google', idxTotal ? idx.indexed + '/' + idxTotal : '—', (idx?.notIndexed != null ? idx.notIndexed + ' chưa index' : 'Chưa có dữ liệu') + (seo.techRun?.pages_checked != null ? ' · ' + seo.techRun.pages_checked + ' trang quét' : ''), 'violet', !idxTotal) +
          deskMetricCard('Bài đã đăng & Từ khóa', pubPostsVal, kwSub, 'teal', seo.publishedPostsCount == null) +
          deskMetricCard('Công việc AI & Kế hoạch', deskFmtNum(jobs.length), running + ' đang chạy · ' + (pending ? pending + ' chờ duyệt · ' : '') + ready + ' sẵn sàng · ' + openGoals + ' kế hoạch mở' + (attn ? ' · ' + attn + ' cần xem' : ''), 'amber', false) +
          deskMetricCard('Kết nối trực tiếp', activeDirect + ' / ' + services.length, (data?.docs || []).length + ' tài liệu · ' + (data?.skills || []).length + ' skills · ' + (data?.dna || []).length + ' DNA', 'blue', false) +
        '</div>' +
      '</details>' +
      '<section class="desk-panel">' +
        '<div class="desk-panel-head"><h3>Kết nối trực tiếp (' + activeDirect + '/' + services.length + ' nền tảng)</h3><button class="desk-btn sm" data-desk-go="Kênh & Social">Quản lý kết nối</button></div>' +
        '<div class="desk-panel-body"><details class="desk-raw-details"><summary>Xem chi tiết trạng thái ' + services.length + ' nền tảng</summary>' + deskRenderServiceCards([...services].sort((a, b) => (b.status === 'active') - (a.status === 'active')), true, data?.localConnections) + '</details></div>' +
      '</section>' +
      '<div data-desk-error class="desk-err"></div>' +
      '<div class="desk-split">' +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Bài viết gần đây</h3><div class="desk-toolbar">' +
            '<input class="desk-input" id="dk-cq" placeholder="Lọc tiêu đề..." value="' + esc(deskState.contentQuery) + '" aria-label="Lọc bài viết">' +
            '<button class="desk-btn" data-desk-go="Bài viết">Xem tất cả</button>' +
          '</div></div>' +
          '<div class="desk-panel-body" style="padding:8px 15px;border-bottom:1px solid var(--desk-border)">' +
            '<div class="desk-filters">' +
              [['all','Tất cả'],['awaiting','Chờ duyệt'],['blocked','Bị chặn'],['mock','Đã đăng thử']].map(([k,l]) =>
                '<button class="desk-chip ' + (deskState.contentFilter === k ? 'active' : '') + '" data-cf="' + k + '">' + l + '</button>'
              ).join('') +
            '</div>' +
          '</div>' +
          (filtered.length
            ? '<div class="desk-table-wrap"><table class="desk-table"><thead><tr><th>Bài viết</th><th>Trạng thái</th><th>Điểm</th></tr></thead><tbody>' +
              filtered.map(c =>
                '<tr><td><button class="desk-link" data-desk-content="' + esc(c.id) + '">' + esc(c.title) + '</button></td>' +
                '<td><span class="desk-badge ' + (c.mock ? 'ready' : c.status === 'blocked' ? 'failed' : c.status === 'awaiting_approval' ? 'blocked' : 'stopped') + '">' + esc(deskContentLabel(c)) + '</span></td>' +
                '<td class="desk-num">' + esc(c.total ?? '—') + '</td></tr>'
              ).join('') + '</tbody></table></div>'
            : '<div class="desk-empty">Không có bài viết khớp bộ lọc.</div>') +
        '</section>' +
        '<div class="desk-stack">' +
          '<section class="desk-panel">' +
            '<div class="desk-panel-head"><h3>Công việc gần đây</h3><div class="desk-toolbar"><button class="desk-btn sm" data-desk-go="Leader">Mở Leader</button><button class="desk-btn sm" data-desk-go="Công việc">Tất cả</button></div></div>' +
            (!deskApprovalReady() ? '<div class="desk-panel-body" style="padding:8px 15px;border-bottom:1px solid var(--desk-border)"><div class="desk-err" role="alert">' + esc(APPROVAL_OUTDATED_MSG) + '</div></div>' : '') +
            (jobs.length
              ? '<div class="desk-list">' + jobs.slice(0, 6).map(j =>
                  '<div class="desk-list-item" data-desk-open-job="' + esc(j.id) + '">' +
                    '<div class="desk-list-top"><span class="desk-list-title">' + esc(j.message) + '</span>' + deskBadge(j.status) + '</div>' +
                    '<div class="desk-list-sub"><span>' + esc(deskStepSummary(j)) + '</span><span>' + esc(stamp(j.at)) + '</span>' +
                      (j.status === 'running' ? '<button class="desk-btn sm danger" data-desk-stop="' + esc(j.id) + '"' + (!deskApprovalReady() ? ' disabled' : '') + '>Dừng</button>' : '') +
                      (['failed','stopped'].includes(j.status) ? '<button class="desk-btn sm" data-desk-retry="' + esc(j.id) + '"' + (!deskApprovalReady() ? ' disabled' : '') + '>Thử lại</button>' : '') +
                    '</div>' +
                  '</div>'
                ).join('') + '</div>'
              : '<div class="desk-empty">Chưa có công việc giao cho đội ngũ.</div>') +
          '</section>' +
          '<section class="desk-panel">' +
            '<div class="desk-panel-head"><h3>Kế hoạch ưu tiên</h3><button class="desk-btn sm" data-desk-go="Kế hoạch">Xem kế hoạch</button></div>' +
            (goals.length
              ? '<div class="desk-table-wrap"><table class="desk-table"><thead><tr><th>Kế hoạch</th><th>Hạn</th></tr></thead><tbody>' +
                goals.slice(0, 5).map(g =>
                  '<tr><td>' + esc(g.title) + '<div class="desk-meta">' + esc(deskGoalStatusLabel(g.status)) + '</div></td><td class="desk-num">' + esc(g.due_date ?? '—') + '</td></tr>'
                ).join('') + '</tbody></table></div>'
              : '<div class="desk-empty">Chưa có kế hoạch.</div>') +
          '</section>' +
        '</div>' +
      '</div>' +
    '</div>';

  deskBindCommon(v, v);
  const syncBtn = el('dk-sync');
  if(syncBtn) syncBtn.onclick = () => deskSyncNow(syncBtn, v);
  const cq = el('dk-cq');
  if(cq) cq.oninput = () => { deskState.contentQuery = cq.value; deskOverview(v); const n = el('dk-cq'); if(n){ n.focus(); n.setSelectionRange(n.value.length, n.value.length); } };
  v.querySelectorAll('[data-cf]').forEach(b => b.onclick = () => { deskState.contentFilter = b.dataset.cf; deskOverview(v); });
}

function deskFmtK(n){
  if(n >= 1000) return (n / 1000).toFixed(n >= 10000 ? 0 : 1).replace(/\.0$/, '') + 'k';
  return String(Math.round(n));
}
function deskContextStats(){
  const maxCtx = Number(deskState.team?.contextWindow || data?.contextWindow || 128000);
  let lastPrompt = null, lastIdx = -1;
  deskState.messages.forEach((m, i) => {
    if(m.role !== 'user'){
      const d = deskSafeJson(m.details);
      const p = Number(d?.usage?.prompt_tokens);
      if(Number.isFinite(p) && p > 0){ lastPrompt = p + (Number(d?.usage?.completion_tokens) || 0); lastIdx = i; }
    }
  });
  let used = lastPrompt ?? 0;
  for(let i = lastIdx + 1; i < deskState.messages.length; i++){
    used += Math.ceil(String(deskState.messages[i].text || '').length / 4);
  }
  const remaining = Math.max(0, maxCtx - used);
  const remPct = maxCtx > 0 ? Math.max(0, Math.min(100, Math.round((remaining / maxCtx) * 100))) : 100;
  const usedPct = maxCtx > 0 ? Math.min(100, Math.round((used / maxCtx) * 100)) : 0;
  const cls = usedPct >= 85 ? 'high' : usedPct >= 60 ? 'warn' : '';
  return { used, remaining, maxCtx, pct: remPct, cls, label: 'Còn ' + deskFmtK(remaining) + ' / ' + deskFmtK(maxCtx) + ' (' + remPct + '%)' };
}
/* 2. Leader (ChatGPT-style minimal messenger) */
function deskBuildMessagesHtml(){
  const sessionJobs = deskState.jobs.filter(j => j.session === session).slice().reverse();
  const shownJobIds = new Set();
  const parts = [];
  for(const m of deskState.messages){
    const d = deskSafeJson(m.details) || {};
    const isUser = m.role === 'user';
    const choices = (d.choices || []).map(x => '<button class="desk-btn sm" data-pick="' + esc(x.id) + '">' + esc(x.title) + '</button>').join('');
    const time = m.at ? deskShortTime(m.at) : (d.updated ? deskShortTime(d.updated) : '');
    const bodyHtml = isUser ? esc(m.text) : deskRenderMarkdown(m.text);
    const linkedJob = (!isUser && d.jobId) ? deskState.jobs.find(x => x.id === d.jobId) : null;
    if(linkedJob) shownJobIds.add(linkedJob.id);
    const jobBtn = (!isUser && d.jobId && !linkedJob) ? '<div style="margin-top:6px"><button class="desk-btn sm" data-desk-open-job="' + esc(d.jobId) + '">Xem tiến độ công việc</button></div>' : '';
    parts.push(
      '<div class="desk-msg-row ' + (isUser ? 'user' : 'bot') + '">' +
        '<div class="desk-bubble">' + bodyHtml +
          (choices ? '<div class="desk-choices">' + choices + '</div>' : '') +
          jobBtn +
        '</div>' +
        (linkedJob ? deskRenderJobCard(linkedJob, { inChat: true, showArticle: true }) : '') +
        '<div class="desk-msg-meta"><span>' + (isUser ? 'Bạn' : 'Leader') + '</span>' + (time ? '<span>' + esc(time) + '</span>' : '') + '</div>' +
      '</div>'
    );
  }
  for(const j of sessionJobs){
    if(shownJobIds.has(j.id)) continue;
    parts.push(
      '<div class="desk-msg-row bot">' +
        deskRenderJobCard(j, { inChat: true, showArticle: true }) +
        '<div class="desk-msg-meta"><span>Đội ngũ</span><span>' + esc(deskShortTime(j.at)) + '</span></div>' +
      '</div>'
    );
  }
  if(!parts.length){
    return '<div class="desk-empty" style="margin:auto"><strong>Nhắn cho Leader</strong><p class="desk-meta" style="margin:6px 0">Nói chuyện bình thường như trao đổi công việc. Cần làm bài, nghiên cứu hay kiểm duyệt em sẽ tự giao team.</p>' +
      '<div class="desk-prompts">' +
        ['Tình hình bài viết hiện tại thế nào em?','Tổng hợp các bài chờ duyệt và bị chặn','Kiểm tra giúp anh bài khám tổng quát'].map(t =>
          '<button class="desk-btn sm" data-prompt="' + esc(t) + '">' + esc(t) + '</button>'
        ).join('') +
      '</div></div>';
  }
  return parts.join('');
}

function deskLeader(v, partial){
  if(partial && el('dk-messages')){
    const box = el('dk-messages');
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 90;
    box.innerHTML = deskBuildMessagesHtml();
    deskBindCommon(box, v);
    deskBindMessageActions(box, v);
    const ctxEl = el('dk-ctx');
    if(ctxEl){
      const ctx = deskContextStats();
      ctxEl.innerHTML = '<span>' + esc(ctx.label) + '</span><span class="desk-ctx-bar"><span class="desk-ctx-fill ' + ctx.cls + '" style="width:' + ctx.pct + '%"></span></span>';
    }
    if(nearBottom) box.scrollTop = box.scrollHeight;
    return;
  }
  const tq = deskState.threadQuery.trim().toLowerCase();
  const threads = deskState.threads.filter(t => !tq || String(t.title || '').toLowerCase().includes(tq));
  const activeThread = deskState.threads.find(t => t.session === session);
  const ctx = deskContextStats();

  v.innerHTML =
    '<div class="desk-chat-shell ' + (deskState.showThreadsMobile ? 'show-threads ' : '') + (deskState.threadsCollapsed ? 'threads-collapsed' : '') + '" id="dk-shell">' +
      '<section class="desk-threads" aria-label="Danh sách hội thoại">' +
        '<div class="desk-threads-head"><strong>Lịch sử</strong><button class="desk-btn sm primary" id="dk-new">Mới</button></div>' +
        '<div class="desk-threads-search"><input class="desk-input" id="dk-tq" placeholder="Tìm..." value="' + esc(deskState.threadQuery) + '" aria-label="Tìm hội thoại"></div>' +
        '<div class="desk-threads-list" id="dk-tlist">' +
          (threads.length ? threads.map(t =>
            '<button class="desk-thread ' + (t.session === session ? 'active' : '') + '" data-session="' + esc(t.session) + '">' +
              '<span class="desk-thread-title">' + esc(t.title || 'Cuộc trò chuyện') + '</span>' +
              '<span class="desk-thread-time">' + esc(deskShortTime(t.at)) + '</span>' +
            '</button>'
          ).join('') : '<div class="desk-empty">Chưa có lịch sử.</div>') +
        '</div>' +
      '</section>' +
      '<div class="desk-chat-main">' +
        '<div class="desk-chat-head">' +
          '<div class="desk-chat-head-left">' +
            '<button class="desk-btn sm desk-collapse-btn" id="dk-collapse-threads" title="' + (deskState.threadsCollapsed ? 'Mở lịch sử' : 'Thu gọn lịch sử') + '" aria-label="' + (deskState.threadsCollapsed ? 'Mở lịch sử' : 'Thu gọn lịch sử') + '">' + (deskState.threadsCollapsed ? 'Mở lịch sử' : 'Thu gọn') + '</button>' +
            '<button class="desk-btn sm desk-mobile-threads-btn" id="dk-toggle-threads">Lịch sử</button>' +
            '<span class="desk-chat-title">' + esc(activeThread?.title || 'Chat mới') + '</span>' +
          '</div>' +
          '<div class="desk-toolbar">' +
            '<span class="desk-ctx" id="dk-ctx"><span>' + esc(ctx.label) + '</span><span class="desk-ctx-bar"><span class="desk-ctx-fill ' + ctx.cls + '" style="width:' + ctx.pct + '%"></span></span></span>' +
            '<span class="desk-model-pill">' + esc(deskEngineLabel()) + '</span>' +
          '</div>' +
        '</div>' +
        '<div class="desk-messages" id="dk-messages">' + deskBuildMessagesHtml() + '</div>' +
        '<form class="desk-composer" id="dk-form">' +
          (!deskApprovalReady() ? '<div class="desk-err" role="alert" style="margin-bottom:6px">' + esc(APPROVAL_OUTDATED_MSG) + '</div>' : '') +
          (deskState.chatContentId ? '<div class="desk-composer-top"><div class="desk-context-pill desk-ctx-handoff"><span class="desk-meta">Bài đang chọn:</span><button type="button" class="desk-link" data-desk-content="' + esc(deskState.chatContentId) + '" title="' + esc(deskState.chatContentTitle || deskArticleTitle(deskState.chatContentId) || deskState.chatContentId) + '">' + esc(deskState.chatContentTitle || deskArticleTitle(deskState.chatContentId) || deskState.chatContentId) + '</button><button type="button" id="dk-clear-article" aria-label="Bỏ gắn bài viết">×</button></div></div>' : '') +
          '<div class="desk-composer-row">' +
            '<textarea id="dk-input" rows="1" aria-label="Nhắn cho Leader" placeholder="Nhắn cho Leader…"' + ((deskState.sending || !deskApprovalReady()) ? ' disabled' : '') + '>' + esc(deskState.chatDraft) + '</textarea>' +
            '<button class="desk-btn primary desk-send" id="dk-send" type="submit"' + ((deskState.sending || !deskApprovalReady()) ? ' disabled' : '') + '>Gửi</button>' +
          '</div>' +
          (deskState.composerError && deskState.composerError !== APPROVAL_OUTDATED_MSG ? '<div class="desk-err" role="status">' + esc(deskState.composerError) + '</div>' : '') +
        '</form>' +
      '</div>' +
    '</div>';

  const msgBox = el('dk-messages');
  if(msgBox){ deskBindCommon(msgBox, v); deskBindMessageActions(msgBox, v); msgBox.scrollTop = msgBox.scrollHeight; }
  const toggleBtn = el('dk-toggle-threads');
  if(toggleBtn) toggleBtn.onclick = () => { deskState.showThreadsMobile = !deskState.showThreadsMobile; el('dk-shell').classList.toggle('show-threads', deskState.showThreadsMobile); };
  const colBtn = el('dk-collapse-threads');
  if(colBtn) colBtn.onclick = () => {
    deskState.threadsCollapsed = !deskState.threadsCollapsed;
    localStorage.setItem('topcom-threads-collapsed', deskState.threadsCollapsed ? '1' : '0');
    el('dk-shell').classList.toggle('threads-collapsed', deskState.threadsCollapsed);
    colBtn.textContent = deskState.threadsCollapsed ? 'Mở lịch sử' : 'Thu gọn';
    colBtn.title = deskState.threadsCollapsed ? 'Mở lịch sử' : 'Thu gọn lịch sử';
    colBtn.setAttribute('aria-label', colBtn.title);
  };
  const newBtn = el('dk-new');
  if(newBtn) newBtn.onclick = () => {
    session = typeof safeUuid === 'function' ? safeUuid() : (crypto?.randomUUID?.() || String(Date.now()));
    localStorage.setItem('topcom-session', session);
    selected = null; deskState.chatContentId = null; deskState.chatContentTitle = ''; deskState.messages = []; deskState.chatDraft = ''; deskState.composerError = ''; deskState.showThreadsMobile = false;
    desk('Leader', v);
  };
  const clearArtBtn = el('dk-clear-article');
  if(clearArtBtn) clearArtBtn.onclick = () => {
    deskState.chatContentId = null; deskState.chatContentTitle = ''; deskLeader(v, false);
  };
  const compArtLink = el('dk-form')?.querySelector('[data-desk-content]');
  if(compArtLink) compArtLink.onclick = () => openContent(compArtLink.dataset.deskContent);
  const tqEl = el('dk-tq');
  if(tqEl) tqEl.oninput = () => { deskState.threadQuery = tqEl.value; deskLeader(v, false); const n = el('dk-tq'); if(n){ n.focus(); n.setSelectionRange(n.value.length, n.value.length); } };
  v.querySelectorAll('[data-session]').forEach(b => b.onclick = () => {
    selected = null; deskState.chatContentId = null; deskState.chatContentTitle = ''; deskState.messages = []; deskState.chatDraft = ''; session = b.dataset.session;
    localStorage.setItem('topcom-session', session);
    deskState.showThreadsMobile = false; deskState.composerError = '';
    desk('Leader', v);
  });
  el('dk-shell').onclick = e => { if(!e.target.closest('.desk-threads,#dk-toggle-threads')){ deskState.showThreadsMobile = false; el('dk-shell').classList.remove('show-threads'); } };
  const input = el('dk-input');
  if(input){
    const autoSize = () => { input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, 132) + 'px'; input.style.overflowY = input.scrollHeight > 132 ? 'auto' : 'hidden'; };
    autoSize();
    input.oninput = () => { deskState.chatDraft = input.value; autoSize(); };
    input.onkeydown = e => {
      if(e.key === 'Enter' && !e.shiftKey && !e.isComposing){ e.preventDefault(); el('dk-form').requestSubmit(); }
    };
  }
  const form = el('dk-form');
  if(form) form.onsubmit = async e => {
    e.preventDefault();
    if(!deskApprovalReady()){
      deskState.composerError = APPROVAL_OUTDATED_MSG;
      deskLeader(v, false);
      return;
    }
    if(deskState.sending) return;
    const message = (el('dk-input')?.value || '').trim();
    if(!message) return;
    deskState.sending = true; deskState.composerError = ''; deskState.chatDraft = '';
    const sendBtn = el('dk-send');
    if(sendBtn){ sendBtn.disabled = true; sendBtn.textContent = 'Đang gửi…'; }
    const currentSession = session;
    const pending = document.createElement('div'); pending.className = 'desk-msg-row user';
    const bubble = document.createElement('div'); bubble.className = 'desk-bubble'; bubble.textContent = message; pending.append(bubble);
    const feed = el('dk-messages'); feed.append(pending); const typing = document.createElement('small'); typing.textContent = 'Leader đang trả lời…'; feed.append(typing); feed.scrollTop = feed.scrollHeight;
    el('dk-input').value = ''; el('dk-input').disabled = true;
    try {
      const payload = { session, message };
      if(deskState.chatContentId) payload.contentId = deskState.chatContentId;
      const r = await api('chat', payload);
      const [jobs, threads, history] = await Promise.all([
        api('jobs').then(x => Array.isArray(x) ? x : []),
        api('threads').then(x => Array.isArray(x) ? x : []),
        api('history?session=' + encodeURIComponent(session)).then(x => Array.isArray(x) ? x : [])
      ]);
      if(page !== 'Leader' || session !== currentSession){ deskState.sending = false; return; }
      deskState.jobs = jobs; deskState.threads = threads; deskState.messages = history;
      if(r?.jobId) deskState.selectedJobId = r.jobId;
      deskState.sending = false;
      deskLeader(v, false);
      if(deskHasRunning()) deskSchedulePoll(v, deskState.renderSeq);
    } catch(err){
      deskState.sending = false;
      if(page !== 'Leader' || session !== currentSession) return;
      deskState.chatDraft = message;
      deskState.composerError = err.message || 'Gửi tin nhắn thất bại.';
      deskLeader(v, false);
    }
  };
}
function deskBindMessageActions(box, v){
  box.querySelectorAll('[data-pick]').forEach(b => b.onclick = () => {
    const inp = el('dk-input');
    const title = b.textContent.trim();
    if(inp){ inp.value = 'Xem bài "' + title + '"'; deskState.chatDraft = inp.value; inp.focus(); }
  });
  box.querySelectorAll('[data-prompt]').forEach(b => b.onclick = () => {
    const inp = el('dk-input');
    if(inp){ inp.value = b.dataset.prompt; deskState.chatDraft = inp.value; inp.focus(); inp.style.height = 'auto'; inp.style.height = Math.min(inp.scrollHeight, 132) + 'px'; }
  });
}

/* 3. Công việc */
function deskJobs(v){
  const jobs = deskState.jobs;
  const counts = { all: jobs.length, pending_approval:0, revision_pending:0, running:0, ready:0, approved:0, blocked:0, failed:0, stopped:0, rejected:0 };
  for(const j of jobs) if(counts[j.status] !== undefined) counts[j.status]++;
  const q = deskState.jobsQuery.trim().toLowerCase();
  const filtered = jobs.filter(j => {
    if(deskState.jobsFilter !== 'all' && j.status !== deskState.jobsFilter) return false;
    if(q && !String(j.message || '').toLowerCase().includes(q) && !deskArticleTitle(j.contentId).toLowerCase().includes(q)) return false;
    return true;
  });
  const active = filtered.find(j => j.id === deskState.selectedJobId) || filtered[0] || null;
  if(active) deskState.selectedJobId = active.id;

  const detailHtml = active ? (
    '<div class="desk-panel-head">' +
      '<div style="min-width:0"><h3>Chi tiết công việc</h3><div class="desk-meta">' + esc(stamp(active.at)) + ' · ' + (deskJobHasApprovalData(active) ? 'v' + deskJobVersion(active) : 'Lịch sử') + (active.contentId ? ' · <button class="desk-link" data-desk-content="' + esc(active.contentId) + '">' + esc(deskArticleTitle(active.contentId) || active.contentId) + '</button>' : '') + '</div></div>' +
      '<div class="desk-toolbar">' +
        deskBadge(active.status) +
        (active.session ? '<button class="desk-btn sm" data-desk-open-session="' + esc(active.session) + '">Mở hội thoại</button>' : '') +
      '</div>' +
    '</div>' +
    '<div class="desk-panel-body" style="display:grid;gap:14px">' +
      '<div><div class="desk-meta" style="margin-bottom:4px">Yêu cầu</div><div class="desk-answer-box">' + esc(active.message) + '</div></div>' +
      deskRenderPlanCard(active) +
      deskRenderJobControls(active) +
      '<div><div class="desk-meta" style="margin-bottom:6px">Tiến độ (' + esc(deskStepSummary(active)) + ' · ' + deskJobTokens(active) + ' token)</div>' +
        '<div class="desk-steps">' +
        ((active.steps || []).length ? (active.steps || []).map(s =>
          '<div class="desk-step">' +
            '<div class="desk-step-head"><span class="desk-step-role">' + esc(s.role) + (s.model ? ' <span class="desk-meta">· ' + esc(s.model) + '</span>' : '') + '</span>' +
            '<div class="desk-toolbar">' + deskBadge(s.status) + '<span class="desk-mono">' + esc(s.tokens ?? '—') + ' tok</span><span class="desk-meta">' + esc(deskShortTime(s.at)) + '</span></div></div>' +
            (s.error ? '<div class="desk-err">' + esc(s.error) + '</div>' : '') +
            (s.text ? '<details open><summary>Kết quả bước</summary><div class="desk-step-text" style="white-space:normal">' + deskRenderStepOutput(s) + '</div></details>' : '') +
          '</div>'
        ).join('') : '<div class="desk-note">Chưa có bước xử lý nào được ghi nhận.</div>') +
        '</div>' +
      '</div>' +
      deskRenderVersions(active, '') +
      '<div><div class="desk-meta" style="margin-bottom:4px">Kết quả cuối cùng</div>' +
        (active.answer
          ? '<div class="desk-answer-box" style="white-space:normal">' + deskRenderMarkdown(active.answer) + '</div>'
          : '<div class="desk-note">Bản nháp chỉ hiển thị trong hội thoại sau khi Leader kiểm tra hoàn tất.</div>') +
      '</div>' +
    '</div>'
  ) : '<div class="desk-empty">Chọn một công việc để xem chi tiết.</div>';

  v.innerHTML =
    '<div class="desk">' +
      '<div class="desk-panel"><div class="desk-panel-body" style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">' +
        '<div class="desk-filters">' +
          [['all','Tất cả'],['pending_approval','Chờ duyệt'],['revision_pending','Chờ chỉnh sửa'],['running','Đang chạy'],['ready','Sẵn sàng'],['approved','Đã lưu'],['blocked','Cần xem lại'],['failed','Lỗi'],['stopped','Đã dừng'],['rejected','Từ chối']].map(([k,l]) =>
            '<button class="desk-chip ' + (deskState.jobsFilter === k ? 'active' : '') + '" data-jf="' + k + '">' + l + ' (' + counts[k] + ')</button>'
          ).join('') +
        '</div>' +
        '<div class="desk-toolbar">' +
          '<input class="desk-input" id="dk-jq" placeholder="Tìm công việc..." value="' + esc(deskState.jobsQuery) + '" aria-label="Tìm công việc">' +
          '<button class="desk-btn" id="dk-jrefresh">Cập nhật</button>' +
        '</div>' +
      '</div></div>' +
      '<div data-desk-error class="desk-err"></div>' +
      '<div class="desk-jobs-layout">' +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Danh sách (' + filtered.length + ')</h3></div>' +
          (filtered.length
            ? '<div class="desk-list">' + filtered.map(j =>
                '<button class="desk-list-item ' + (active?.id === j.id ? 'active' : '') + '" data-pick-job="' + esc(j.id) + '" style="border-left:0;border-right:0;border-top:0;width:100%">' +
                  '<div class="desk-list-top"><span class="desk-list-title">' + esc(j.message) + '</span>' + deskBadge(j.status) + '</div>' +
                  '<div class="desk-list-sub"><span>' + esc(deskStepSummary(j)) + '</span><span>' + deskJobTokens(j) + ' tok</span><span>' + esc(deskShortTime(j.at)) + '</span></div>' +
                '</button>'
              ).join('') + '</div>'
            : '<div class="desk-empty">Không có công việc khớp bộ lọc.</div>') +
        '</section>' +
        '<section class="desk-panel">' + detailHtml + '</section>' +
      '</div>' +
    '</div>';

  deskBindCommon(v, v);
  v.querySelectorAll('[data-jf]').forEach(b => b.onclick = () => { deskState.jobsFilter = b.dataset.jf; deskJobs(v); });
  v.querySelectorAll('[data-pick-job]').forEach(b => b.onclick = () => { deskState.selectedJobId = b.dataset.pickJob; deskJobs(v); });
  const jq = el('dk-jq');
  if(jq) jq.oninput = () => { deskState.jobsQuery = jq.value; deskJobs(v); const n = el('dk-jq'); if(n){ n.focus(); n.setSelectionRange(n.value.length, n.value.length); } };
  const ref = el('dk-jrefresh');
  if(ref) ref.onclick = () => desk('Công việc', v);
}

/* 4. Đội ngũ */
function deskTeam(v){
  const t = deskState.team;
  const jobs = deskState.jobs;
  const runningJobs = jobs.filter(j => j.status === 'running');
  const engLabel = deskEngineLabel();
  const isHermes = (t?.engine || data?.engine || 'hermes') === 'hermes';
  const cfgData = deskState.agentSettings;
  const cfgMap = new Map((cfgData?.roles || []).map(r => [r.role, r]));
  const selectedRole = deskState.selectedRole || 'Leader';
  const activeCfg = cfgMap.get(selectedRole) || { role: selectedRole, model: '', skills: [], docs: [], training: '' };

  const roleRows = DESK_ROLES.map(r => {
    let steps = 0, tok = 0, active = false;
    for(const j of jobs){
      for(const s of (j.steps || [])){
        if(s.role === r.key){
          steps++;
          tok += Number(s.tokens) || 0;
          if(j.status === 'running' && s.status === 'running') active = true;
        }
      }
    }
    const rc = cfgMap.get(r.key);
    const modelTxt = rc?.model ? (rc.model.startsWith('codex:') ? 'Codex · ' + rc.model.slice(6) : rc.model) : engLabel;
    const skillCount = rc ? rc.skills.length : 0;
    const docCount = rc ? rc.docs.length : 0;
    return '<tr class="' + (selectedRole === r.key ? 'desk-row-selected' : '') + '"><td><strong>' + esc(r.key) + '</strong><div class="desk-meta">' + esc(r.desc) + '</div></td>' +
      '<td><span class="desk-badge ' + (active ? 'running' : 'ready') + '">' + (active ? 'Đang chạy' : 'Sẵn sàng') + '</span></td>' +
      '<td class="desk-meta">' + esc(modelTxt) + (rc?.model ? ' <span class="desk-badge running">riêng</span>' : '') + '</td>' +
      '<td class="desk-meta">' + skillCount + ' skill · ' + docCount + ' tài liệu' + (rc?.training ? ' · có training' : '') + '</td>' +
      '<td class="desk-num">' + steps + ' / ' + (tok || '—') + '</td>' +
      '<td class="desk-num"><button class="desk-btn sm ' + (selectedRole === r.key ? 'primary' : '') + '" data-edit-role="' + esc(r.key) + '">Cấu hình</button></td></tr>';
  }).join('');

  const skQuery = deskState.agentSkillQuery.trim().toLowerCase();
  const localSkills = (cfgData?.localSkills || data?.skills || []).filter(n => !skQuery || n.toLowerCase().includes(skQuery));
  const mktSkills = (cfgData?.marketingSkills || []).filter(n => !skQuery || n.toLowerCase().includes(skQuery));
  const allDocs = cfgData?.docs || data?.docs || [];
  const selectedSkills = new Set(activeCfg.skills || []);
  const selectedDocs = new Set(activeCfg.docs || []);

  const skillChk = (prefix, label, name) => {
    const val = prefix + ':' + name;
    const checked = selectedSkills.has(val) || selectedSkills.has(name);
    return '<label class="desk-chk-item"><input type="checkbox" data-ag-skill="' + esc(val) + '"' + (checked ? ' checked' : '') + '><span>' + esc(name) + '</span></label>';
  };
  const editorHtml = cfgData ? (
    '<section class="desk-panel" id="dk-ag-panel">' +
      '<div class="desk-panel-head"><div><h3>Cấu hình nhân viên: ' + esc(selectedRole) + '</h3><div class="desk-meta">Áp dụng ngay cho lượt chạy tiếp theo' + (activeCfg.updated_at ? ' · Lưu lúc ' + esc(stamp(activeCfg.updated_at)) : ' · Đang dùng mặc định') + '</div></div>' +
      '<div class="desk-toolbar">' +
        (deskState.agentSaveMsg ? '<span class="desk-meta" style="color:var(--desk-ok-ink)">' + esc(deskState.agentSaveMsg) + '</span>' : '') +
        '<button class="desk-btn sm primary" id="dk-ag-save"' + (deskState.agentSaving ? ' disabled' : '') + '>' + (deskState.agentSaving ? 'Đang lưu…' : 'Lưu cấu hình') + '</button>' +
      '</div></div>' +
      '<div class="desk-panel-body" style="display:grid;gap:14px">' +
        '<div class="desk-dna-grid">' +
          '<div class="desk-dna-card"><h4>Model riêng</h4>' +
            '<select class="desk-select" id="dk-ag-model-pick" style="width:100%;max-width:none" aria-label="Chọn nhanh model">' +
              (cfgData.modelOptions || [{ value:'', label:'Mặc định hệ thống (Hermes)' }]).map(o =>
                '<option value="' + esc(o.value) + '"' + ((activeCfg.model || '') === o.value ? ' selected' : '') + '>' + esc(o.label) + '</option>'
              ).join('') +
              ((activeCfg.model && !(cfgData.modelOptions || []).some(o => o.value === activeCfg.model)) ? '<option value="' + esc(activeCfg.model) + '" selected>Tùy chỉnh: ' + esc(activeCfg.model) + '</option>' : '') +
            '</select>' +
            '<input class="desk-input" id="dk-ag-model" style="width:100%" placeholder="Hoặc nhập codex:<tên-model> hoặc model Hermes" value="' + esc(activeCfg.model || '') + '">' +
            '<div class="desk-meta">Chọn nhanh Codex (<code>codex:...</code>), hoặc nhập model Hermes. Để trống dùng mặc định (' + esc(t?.model || 'default') + ').</div>' +
          '</div>' +
          '<div class="desk-dna-card"><h4>Kiến thức nội bộ đã chọn (' + selectedDocs.size + ')</h4>' +
            '<div class="desk-chk-grid">' + (allDocs.length ? allDocs.map(d =>
              '<label class="desk-chk-item"><input type="checkbox" data-ag-doc="' + esc(d.id) + '"' + (selectedDocs.has(d.id) ? ' checked' : '') + '><span>' + esc(d.title) + '</span></label>'
            ).join('') : '<span class="desk-meta">Chưa có tài liệu.</span>') + '</div>' +
          '</div>' +
          '<div class="desk-dna-card span-2"><h4>Training riêng (chỉ dẫn, giọng văn, quy tắc bổ sung)</h4>' +
            '<textarea class="desk-textarea" id="dk-ag-training" rows="4" maxlength="6000" placeholder="Ví dụ: Luôn kiểm tra nguồn Bộ Y tế/WHO, mở đầu bằng câu trả lời trực tiếp, không dùng câu dài quá 25 từ...">' + esc(activeCfg.training || '') + '</textarea>' +
          '</div>' +
          '<div class="desk-dna-card span-2">' +
            '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">' +
              '<h4>Skills đã chọn (' + selectedSkills.size + '/12)</h4>' +
              '<input class="desk-input" id="dk-ag-sq" placeholder="Lọc skill..." value="' + esc(deskState.agentSkillQuery) + '" aria-label="Lọc skill">' +
            '</div>' +
            (localSkills.length ? '<div class="desk-meta">Kỹ năng nội bộ (' + localSkills.length + ')</div><div class="desk-chk-grid">' + localSkills.map(n => skillChk('t', 'LOCAL', n)).join('') + '</div>' : '') +
            (mktSkills.length ? '<div class="desk-meta" style="margin-top:6px">marketingskills (' + mktSkills.length + ')</div><div class="desk-chk-grid">' + mktSkills.map(n => skillChk('m', 'MKT', n)).join('') + '</div>' : '') +
          '</div>' +
        '</div>' +
      '</div>' +
    '</section>'
  ) : '<div class="desk-note">Đang tải cấu hình nhân viên…</div>';

  v.innerHTML =
    '<div class="desk">' +
      '<div class="desk-metrics">' +
        '<div class="desk-metric"><span class="desk-metric-label">Kỹ năng khả dụng</span><strong class="desk-metric-value">' + esc((data?.skills || []).length) + ' / ' + esc(t?.marketingSkills ?? 0) + '</strong><span class="desk-metric-sub">Nội bộ / marketingskills</span></div>' +
        '<div class="desk-metric"><span class="desk-metric-label">Đầu não văn bản</span><strong class="desk-metric-value" style="font-size:17px">' + esc(isHermes ? 'Hermes' : 'Codex') + '</strong><span class="desk-metric-sub">' + esc(t?.model || (isHermes ? 'Hồ sơ topcomleader' : 'Codex CLI')) + '</span></div>' +
        '<div class="desk-metric"><span class="desk-metric-label">Đang chạy</span><strong class="desk-metric-value">' + runningJobs.length + '</strong><span class="desk-metric-sub">' + jobs.length + ' tác vụ đã ghi nhận</span></div>' +
        '<div class="desk-metric"><span class="desk-metric-label">Kết nối</span><strong class="desk-metric-value" style="font-size:18px">' + (t ? (t.online ? 'Đang hoạt động' : 'Mất kết nối') : 'Chưa rõ') + '</strong><span class="desk-metric-sub">' + (t?.busy ? 'Đang xử lý yêu cầu' : 'Không tự gọi AI khi tải trang') + '</span></div>' +
      '</div>' +
      '<div data-desk-error class="desk-err"></div>' +
      '<section class="desk-panel">' +
        '<div class="desk-panel-head"><h3>Vai trò và năng lực</h3><div class="desk-toolbar"><button class="desk-btn sm" id="dk-trefresh">Cập nhật</button><button class="desk-btn sm primary" data-desk-go="Leader">Mở Leader</button></div></div>' +
        '<div class="desk-table-wrap"><table class="desk-table"><thead><tr><th>Vai trò</th><th>Trạng thái</th><th>Model</th><th>Cấu hình</th><th>Bước / Token</th><th></th></tr></thead><tbody>' + roleRows + '</tbody></table></div>' +
      '</section>' +
      editorHtml +
      (t?.lastError ? '<div class="desk-note" style="color:var(--desk-err-ink)">Lỗi gần nhất (' + esc(stamp(t.lastError.at)) + '): ' + esc(t.lastError.message) + '</div>' : '') +
      '<div class="desk-note">Nguyên tắc vận hành: Hỗ trợ chạy song song <strong>Codex CLI</strong> và <strong>Antigravity CLI</strong>. Bạn bật/tắt nhà cung cấp và chọn model riêng cho từng tác vụ ở mục <strong>Cài đặt</strong> (riêng phân tích ảnh mẫu và tạo ảnh AI ưu tiên Codex CLI).</div>' +
    '</div>';

  deskBindCommon(v, v);
  const ref = el('dk-trefresh');
  if(ref) ref.onclick = () => desk('Đội ngũ', v);
  v.querySelectorAll('[data-edit-role]').forEach(b => b.onclick = () => {
    deskState.selectedRole = b.dataset.editRole;
    deskState.agentSaveMsg = '';
    deskTeam(v);
  });
  const sq = el('dk-ag-sq');
  if(sq) sq.oninput = () => { deskState.agentSkillQuery = sq.value; deskTeam(v); const n = el('dk-ag-sq'); if(n){ n.focus(); n.setSelectionRange(n.value.length, n.value.length); } };
  const saveDraft = () => {
    const cur = cfgMap.get(selectedRole);
    if(!cur) return;
    if(el('dk-ag-model')) cur.model = el('dk-ag-model').value;
    if(el('dk-ag-training')) cur.training = el('dk-ag-training').value;
  };
  if(el('dk-ag-model')) el('dk-ag-model').oninput = saveDraft;
  if(el('dk-ag-model-pick')) el('dk-ag-model-pick').onchange = () => {
    const val = el('dk-ag-model-pick').value;
    if(el('dk-ag-model')) el('dk-ag-model').value = val;
    saveDraft();
  };
  if(el('dk-ag-training')) el('dk-ag-training').oninput = saveDraft;
  v.querySelectorAll('[data-ag-skill]').forEach(chk => chk.onchange = () => {
    const cur = cfgMap.get(selectedRole);
    if(!cur) return;
    const val = chk.dataset.agSkill;
    const set = new Set(cur.skills || []);
    if(chk.checked){ if(set.size >= 12){ chk.checked = false; alert('Tối đa 12 skill cho mỗi nhân viên.'); return; } set.add(val); }
    else { set.delete(val); set.delete(val.slice(2)); }
    cur.skills = [...set];
    deskState.agentSaveMsg = '';
  });
  v.querySelectorAll('[data-ag-doc]').forEach(chk => chk.onchange = () => {
    const cur = cfgMap.get(selectedRole);
    if(!cur) return;
    const val = chk.dataset.agDoc;
    const set = new Set(cur.docs || []);
    if(chk.checked){ if(set.size >= 10){ chk.checked = false; alert('Tối đa 10 tài liệu cho mỗi nhân viên.'); return; } set.add(val); }
    else set.delete(val);
    cur.docs = [...set];
    deskState.agentSaveMsg = '';
  });
  const saveBtn = el('dk-ag-save');
  if(saveBtn) saveBtn.onclick = async () => {
    saveDraft();
    const cur = cfgMap.get(selectedRole);
    if(!cur) return;
    deskState.agentSaving = true;
    deskState.agentSaveMsg = '';
    saveBtn.disabled = true;
    try {
      const saved = await api('agent-settings', { role: selectedRole, model: cur.model, skills: cur.skills, docs: cur.docs, training: cur.training });
      const idx = cfgData.roles.findIndex(r => r.role === selectedRole);
      if(idx >= 0) cfgData.roles[idx] = saved;
      deskState.agentSaveMsg = 'Đã lưu cấu hình';
    } catch(e){
      alert('Lỗi lưu cấu hình: ' + e.message);
    } finally {
      deskState.agentSaving = false;
      if(page === 'Đội ngũ' && v.isConnected) deskTeam(v);
    }
  };
}

/* 5. Kế hoạch */
function deskPlans(v){
  const goals = data?.goals || [];
  const allContent = data?.content || [];
  const statuses = [...new Set(goals.map(g => String(g.status || 'Khác')))];
  const q = deskState.goalQuery.trim().toLowerCase();
  const filtered = goals.filter(g => {
    const st = String(g.status || 'Khác');
    if(deskState.goalFilter !== 'all' && st !== deskState.goalFilter) return false;
    if(q && !String(g.title || '').toLowerCase().includes(q) && !String(g.description || '').toLowerCase().includes(q)) return false;
    return true;
  });
  const activeGoal = filtered.find(g => g.id === deskState.selectedGoalId) || filtered[0] || null;
  if(activeGoal) deskState.selectedGoalId = activeGoal.id;
  const activeJobs = deskState.jobs.filter(j => j.status === 'running' || j.status === 'blocked');
  const withDue = goals.filter(g => g.due_date).length;
  const linked = g => allContent.filter(c => c.goal_id === g.id);

  v.innerHTML =
    '<div class="desk">' +
      '<div class="desk-metrics">' +
        '<div class="desk-metric"><span class="desk-metric-label">Tổng kế hoạch</span><strong class="desk-metric-value">' + goals.length + '</strong><span class="desk-metric-sub">' + statuses.length + ' nhóm trạng thái</span></div>' +
        '<div class="desk-metric"><span class="desk-metric-label">Có hạn hoàn thành</span><strong class="desk-metric-value">' + withDue + '</strong><span class="desk-metric-sub">' + (goals.length - withDue) + ' chưa đặt hạn</span></div>' +
        '<div class="desk-metric"><span class="desk-metric-label">Bài gắn kế hoạch</span><strong class="desk-metric-value">' + allContent.filter(c => c.goal_id).length + '</strong><span class="desk-metric-sub">Trên tổng ' + allContent.length + ' bài viết</span></div>' +
        '<div class="desk-metric"><span class="desk-metric-label">Tác vụ đang mở</span><strong class="desk-metric-value">' + activeJobs.length + '</strong><span class="desk-metric-sub">Đang chạy hoặc cần xem lại</span></div>' +
      '</div>' +
      '<div data-desk-error class="desk-err"></div>' +
      '<div class="desk-split">' +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Danh sách kế hoạch (' + filtered.length + ')</h3><input class="desk-input" id="dk-gq" placeholder="Lọc kế hoạch..." value="' + esc(deskState.goalQuery) + '" aria-label="Lọc kế hoạch"></div>' +
          '<div class="desk-panel-body" style="padding:8px 15px;border-bottom:1px solid var(--desk-border)"><div class="desk-filters">' +
            '<button class="desk-chip ' + (deskState.goalFilter === 'all' ? 'active' : '') + '" data-gf="all">Tất cả (' + goals.length + ')</button>' +
            statuses.map(s => '<button class="desk-chip ' + (deskState.goalFilter === s ? 'active' : '') + '" data-gf="' + esc(s) + '">' + esc(deskGoalStatusLabel(s)) + '</button>').join('') +
          '</div></div>' +
          (filtered.length
            ? '<div class="desk-list">' + filtered.map(g => {
                const artCount = linked(g).length;
                return '<button class="desk-list-item ' + (activeGoal?.id === g.id ? 'active' : '') + '" data-pick-goal="' + esc(g.id) + '" style="border-left:0;border-right:0;border-top:0;width:100%">' +
                  '<div class="desk-list-top"><span class="desk-list-title">' + esc(g.title) + '</span><span class="desk-badge ' + deskGoalStatusClass(g.status) + '">' + esc(deskGoalStatusLabel(g.status)) + '</span></div>' +
                  '<div class="desk-list-sub"><span>' + artCount + ' bài viết</span><span>' + esc(g.due_date || 'Chưa đặt hạn') + '</span></div>' +
                '</button>';
              }).join('') + '</div>'
            : '<div class="desk-empty">Không có kế hoạch khớp bộ lọc.</div>') +
        '</section>' +
        '<div class="desk-stack">' +
          '<section class="desk-panel">' +
            (activeGoal ? (
              '<div class="desk-panel-head"><h3>Chi tiết kế hoạch</h3><span class="desk-badge ' + deskGoalStatusClass(activeGoal.status) + '">' + esc(deskGoalStatusLabel(activeGoal.status)) + '</span></div>' +
              '<div class="desk-panel-body" style="display:grid;gap:12px">' +
                '<strong style="font-size:15.5px;color:var(--ink)">' + esc(activeGoal.title) + '</strong>' +
                '<dl class="desk-kv">' +
                  '<dt>Mẫu kế hoạch</dt><dd>' + esc(activeGoal.template || '—') + '</dd>' +
                  '<dt>Hạn hoàn thành</dt><dd>' + esc(activeGoal.due_date || 'Chưa đặt hạn') + '</dd>' +
                  '<dt>Cập nhật</dt><dd>' + esc(stamp(activeGoal.updated_at)) + '</dd>' +
                '</dl>' +
                (activeGoal.description ? '<div><div class="desk-meta" style="margin-bottom:4px">Mô tả mục tiêu</div>' + deskRenderMarkdown(activeGoal.description) + '</div>' : '') +
                '<div><div class="desk-meta" style="margin-bottom:6px">Bài viết liên quan (' + linked(activeGoal).length + ')</div>' +
                  (linked(activeGoal).length
                    ? '<div class="desk-plan-links">' + linked(activeGoal).map(c => '<button class="desk-btn sm" data-desk-content="' + esc(c.id) + '">' + esc(c.title) + ' · ' + esc(c.total ?? '—') + '</button>').join('') + '</div>'
                    : '<div class="desk-note">Chưa có bài viết nào gắn với kế hoạch này.</div>') +
                '</div>' +
              '</div>'
            ) : '<div class="desk-empty">Chọn một kế hoạch để xem chi tiết.</div>') +
          '</section>' +
          '<section class="desk-panel">' +
            '<div class="desk-panel-head"><h3>Công việc đang hoạt động</h3><button class="desk-btn sm" data-desk-go="Công việc">Xem tất cả</button></div>' +
            (activeJobs.length
              ? '<div class="desk-list">' + activeJobs.map(j =>
                  '<div class="desk-list-item" data-desk-open-job="' + esc(j.id) + '">' +
                    '<div class="desk-list-top"><span class="desk-list-title">' + esc(j.message) + '</span>' + deskBadge(j.status) + '</div>' +
                    '<div class="desk-list-sub"><span>' + esc(deskStepSummary(j)) + '</span><span>' + esc(stamp(j.at)) + '</span></div>' +
                  '</div>'
                ).join('') + '</div>'
              : '<div class="desk-empty">Không có công việc nào đang chạy hoặc cần xem lại.</div>') +
          '</section>' +
        '</div>' +
      '</div>' +
    '</div>';

  deskBindCommon(v, v);
  v.querySelectorAll('[data-gf]').forEach(b => b.onclick = () => { deskState.goalFilter = b.dataset.gf; deskPlans(v); });
  v.querySelectorAll('[data-pick-goal]').forEach(b => b.onclick = () => { deskState.selectedGoalId = b.dataset.pickGoal; deskPlans(v); });
  const gq = el('dk-gq');
  if(gq) gq.oninput = () => { deskState.goalQuery = gq.value; deskPlans(v); const n = el('dk-gq'); if(n){ n.focus(); n.setSelectionRange(n.value.length, n.value.length); } };
}

/* 6. Kênh & Social */
const PLATFORM_LABEL = {
  wordpress: 'WordPress',
  website: 'Website',
  search_console: 'Google Search Console',
  ga4: 'Google Analytics 4',
  sheets: 'Google Sheets',
  pagespeed: 'PageSpeed Insights',
  google_ads: 'Google Ads',
  facebook: 'Facebook',
  zalo: 'Zalo',
  tiktok: 'TikTok',
  instagram: 'Instagram'
};
function deskPlatformName(p){ return PLATFORM_LABEL[String(p || '').toLowerCase()] || p || 'Khác'; }
function deskSocial(v){
  const s = deskState.social;
  if(!s){
    v.innerHTML = '<div class="desk"><div class="desk-empty">Đang tải dữ liệu kênh và mạng xã hội…</div><div data-desk-error class="desk-err"></div></div>';
    return;
  }
  const conns = s.connections || [];
  const channels = s.channels || [];
  const posts = s.posts || [];
  const pubJobs = s.publishJobs || [];
  const q = deskState.socialQuery.trim().toLowerCase();
  const lc = s.localConnections || {};
  const lw = lc.wordpress || {}, fb = lc.facebook || {}, ig = lc.instagram || {};
  const services = deskDirectServices(lc, s.analytics);
  const activeDirect = services.filter(sv => sv.status === 'active').length;
  const cf = deskState.connFilter || 'all';
  const shownServices = services.filter(sv => {
    if(cf === 'google') return sv.group === 'google';
    if(cf === 'website') return sv.group === 'website';
    if(cf === 'social') return sv.group === 'social';
    if(cf === 'active') return sv.status === 'active';
    return true;
  });
  const directWebsiteActive = lw.status === 'active';
  const directSocialCount = (fb.pages || []).length + (ig.instagram || []).length;
  const activeChans = (directWebsiteActive ? 1 : channels.filter(c => c.enabled).length) + directSocialCount;
  const totalChans = Math.max(directWebsiteActive ? 1 : 0, channels.length) + directSocialCount;
  const directPosts = Array.isArray(s.directPosts) ? s.directPosts : [];
  const mergedPosts = directPosts.length ? [...directPosts, ...posts.filter(p => !directPosts.some(dp => dp.permalink && dp.permalink === p.permalink))] : posts;
  const filteredPosts = mergedPosts.filter(p => (!q || String(p.title || '').toLowerCase().includes(q) || String(p.permalink || '').toLowerCase().includes(q)));
  const qp = new URLSearchParams(location.search);
  const oauthStatus = qp.get('oauth'), oauthMsg = qp.get('msg') || '', oauthProv = qp.get('provider') || '';
  if(oauthStatus){
    deskState.oauthBanner = { ok: oauthStatus === 'ok', msg: (oauthStatus === 'ok' ? 'Đã kết nối ' + oauthProv.toUpperCase() + ' thành công. ' : 'Lỗi kết nối ' + oauthProv.toUpperCase() + ': ') + oauthMsg };
    qp.delete('oauth'); qp.delete('msg'); qp.delete('provider');
    const qs = qp.toString();
    history.replaceState(null, '', location.pathname + (qs ? '?' + qs : '') + (location.hash || '#/kenh-social'));
  }
  const oauthBannerHtml = deskState.oauthBanner ? '<div class="' + (deskState.oauthBanner.ok ? 'desk-note' : 'desk-alert-box') + '" style="' + (deskState.oauthBanner.ok ? 'color:var(--desk-ok-ink);border-color:var(--desk-ok-bg);background:var(--desk-ok-bg)' : '') + '">' + esc(deskState.oauthBanner.msg) + '</div>' : '';
  const pubStatus = st => ({ done:'Hoàn tất', pending:'Đang chờ', running:'Đang đăng', failed:'Lỗi' })[st] || st || '—';
  const an = s.analytics;
  const analyticsHtml = an ? (
    '<div class="desk-panel-body" style="display:grid;gap:14px">' +
      '<div class="desk-meta">Cập nhật lúc <strong>' + esc(stamp(an.fetchedAt)) + '</strong> · Khoảng <strong>' + esc(an.days) + ' ngày</strong>' + (an.errors?.length ? ' · <span class="desk-err">' + esc(an.errors.join(' | ')) + '</span>' : '') + '</div>' +
      (an.ga4 ? (
        '<div style="display:grid;gap:10px">' +
          '<div class="desk-metrics">' +
            deskMetricCard('Phiên (GA4)', an.ga4.totals?.sessions != null ? deskFmtNum(an.ga4.totals.sessions) : '—', (an.ga4.startDate || '') + ' → ' + (an.ga4.endDate || ''), 'blue', an.ga4.totals?.sessions == null) +
            deskMetricCard('Người dùng', an.ga4.totals?.totalUsers != null ? deskFmtNum(an.ga4.totals.totalUsers) : '—', 'Mới: ' + (an.ga4.totals?.newUsers != null ? deskFmtNum(an.ga4.totals.newUsers) : '—'), 'teal', an.ga4.totals?.totalUsers == null) +
            deskMetricCard('Lượt xem trang', an.ga4.totals?.screenPageViews != null ? deskFmtNum(an.ga4.totals.screenPageViews) : '—', 'Sự kiện chính: ' + (an.ga4.totals?.keyEvents != null ? deskFmtNum(an.ga4.totals.keyEvents) : '—'), 'violet', an.ga4.totals?.screenPageViews == null) +
            deskMetricCard('Click / Hiển thị (GSC)', an.gsc?.totals ? deskFmtNum(an.gsc.totals.clicks) + ' / ' + deskFmtNum(an.gsc.totals.impressions) : '—', an.gsc?.totals?.ctr != null ? 'CTR ' + (an.gsc.totals.ctr * 100).toFixed(1) + '% · VT ' + Number(an.gsc.totals.position || 0).toFixed(1) : '—', 'amber', !an.gsc?.totals) +
          '</div>' +
          '<details class="desk-raw-details"><summary>Xem chi tiết kênh GA4 &amp; từ khóa GSC</summary><div class="desk-split">' +
            ((an.ga4.channels || []).length ? '<div class="desk-table-wrap"><table class="desk-table"><thead><tr><th>Kênh (GA4)</th><th>Phiên</th><th>Người dùng</th></tr></thead><tbody>' +
              an.ga4.channels.map(c => '<tr><td>' + esc(c.key || '—') + '</td><td class="desk-num">' + esc(c.sessions != null ? deskFmtNum(c.sessions) : '—') + '</td><td class="desk-num">' + esc(c.totalUsers != null ? deskFmtNum(c.totalUsers) : '—') + '</td></tr>').join('') +
            '</tbody></table></div>' : '<div class="desk-note">Chưa có dữ liệu kênh GA4.</div>') +
            ((an.gsc?.topQueries || []).length ? '<div class="desk-table-wrap"><table class="desk-table"><thead><tr><th>Từ khóa (GSC)</th><th>Click</th><th>Hiển thị</th><th>VT</th></tr></thead><tbody>' +
              an.gsc.topQueries.map(q => '<tr><td>' + esc(q.key || '—') + '</td><td class="desk-num">' + esc(q.clicks != null ? deskFmtNum(q.clicks) : '—') + '</td><td class="desk-num">' + esc(q.impressions != null ? deskFmtNum(q.impressions) : '—') + '</td><td class="desk-num">' + (q.position != null ? Number(q.position).toFixed(1) : '—') + '</td></tr>').join('') +
            '</tbody></table></div>' : '<div class="desk-note">Chưa có từ khóa GSC.</div>') +
          '</div></details>' +
        '</div>'
      ) : '<div class="desk-note">Không có dữ liệu GA4 trong lần tải gần nhất.</div>') +
    '</div>'
  ) : '<div class="desk-panel-body"><div class="desk-note">Chưa kết nối nền tảng nào. Bấm <strong>Kết nối</strong> trên thẻ <strong>Google Analytics 4</strong> hoặc <strong>Google Search Console</strong> ở trên để tải số liệu traffic thật cho TOPCOM.</div></div>';

  v.innerHTML =
    '<div class="desk">' +
      '<div class="desk-panel"><div class="desk-panel-body" style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">' +
        '<div class="desk-meta"><strong>Trung tâm kết nối trực tiếp</strong> · Lưu riêng từng nền tảng trong leader.db</div>' +
        '<div class="desk-toolbar">' +
          '<button class="desk-btn sm" id="dk-refresh-analytics">Tải số liệu GA4 & GSC</button>' +
          '<button class="desk-btn sm" id="dk-ssync">Đồng bộ dữ liệu nguồn</button>' +
        '</div>' +
      '</div></div>' +
      '<section class="desk-panel">' +
        '<div class="desk-panel-head"><h3>Kết nối từng nền tảng (' + activeDirect + '/' + services.length + ' hoạt động)</h3>' +
          '<div class="desk-filters">' +
            [['all','Tất cả (' + services.length + ')'],['google','Google & SEO (6)'],['website','Website (1)'],['social','Social (4)'],['active','Đã kết nối (' + activeDirect + ')']].map(([k, l]) =>
              '<button class="desk-chip ' + (cf === k ? 'active' : '') + '" data-conn-filter="' + k + '">' + esc(l) + '</button>'
            ).join('') +
          '</div>' +
        '</div>' +
        '<div class="desk-panel-body" style="display:grid;gap:12px">' +
          oauthBannerHtml +
          (['all','google'].includes(cf) ? deskGoogleHub(lc,services.filter(x=>x.group==='google')) : '') +
          (['all','google'].includes(cf) ? '<details class="desk-raw-details" '+(services.some(x=>x.group==='google' && x.key===deskState.openConnKey)?'open':'')+'><summary>Cấu hình dịch vụ Google · Nhập API key, Developer Token hoặc link Sheets</summary>'+deskRenderServiceCards(services.filter(x=>x.group==='google'),false,lc)+'</details>' : '') +
          deskRenderServiceCards(shownServices.filter(x=>cf==='active'||x.group!=='google'),false,lc) +
          '<details class="desk-raw-details"><summary>Cài đặt OAuth App một lần (Google & Meta)' + ((lc.google?.oauthReady || lc.meta?.oauthReady) ? ' · đã cấu hình một phần' : '') + '</summary>' +
            '<div class="desk-split" style="margin-top:8px">' +
              '<div style="display:grid;gap:6px"><div class="desk-meta"><strong>Google OAuth App</strong> · Redirect: <code>http://127.0.0.1:5196/api/oauth/google/callback</code>' + (lc.google?.oauthReady ? ' (sẵn sàng)' : '') + '</div>' +
                '<input id="dk-ga-id" class="desk-input" placeholder="Google Client ID">' +
                '<input id="dk-ga-sec" type="password" class="desk-input" placeholder="Google Client Secret">' +
                '<button class="desk-btn sm" id="dk-ga-save">Lưu Google OAuth App</button></div>' +
              '<div style="display:grid;gap:6px"><div class="desk-meta"><strong>Meta App (FB / IG)</strong> · Redirect: <code>http://localhost:5196/api/oauth/meta/callback</code>' + (lc.meta?.oauthReady ? ' (sẵn sàng)' : '') + '</div>' +
                '<input id="dk-ma-id" class="desk-input" placeholder="Meta App ID">' +
                '<input id="dk-ma-sec" type="password" class="desk-input" placeholder="Meta App Secret">' +
                '<button class="desk-btn sm" id="dk-ma-save">Lưu Meta App</button></div>' +
            '</div>' +
          '</details>' +
        '</div>' +
      '</section>' +
      '<section class="desk-panel">' +
        '<div class="desk-panel-head"><h3>Số liệu traffic GA4 & Search Console' + (an?.source === 'direct' ? ' <span class="desk-meta">· Trực tiếp</span>' : '') + '</h3></div>' +
        analyticsHtml +
      '</section>' +
      '<div class="desk-metrics">' +
        deskMetricCard('Kết nối trực tiếp', activeDirect + ' / ' + services.length, 'Google · Website · Social', 'blue', false) +
        deskMetricCard('Kênh đang bật', deskFmtNum(activeChans), totalChans + ' kênh trong hệ thống', 'teal', false) +
        deskMetricCard('Bài đã đăng thật', deskFmtNum(mergedPosts.length), directPosts.length ? directPosts.length + ' bài tải trực tiếp' : 'Có liên kết trực tiếp', 'violet', false) +
        deskMetricCard('Lịch sử xuất bản', deskFmtNum(pubJobs.length), pubJobs.filter(j => j.status === 'done').length + ' lượt hoàn tất', 'amber', false) +
      '</div>' +
      '<div data-desk-error class="desk-err"></div>' +
      '<div class="desk-split">' +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Bài đã đăng thật (' + filteredPosts.length + ')</h3><input class="desk-input" id="dk-sq" placeholder="Tìm bài đã đăng..." value="' + esc(deskState.socialQuery) + '" aria-label="Tìm bài đã đăng"></div>' +
          (filteredPosts.length ? '<div class="desk-table-wrap"><table class="desk-table"><thead><tr><th>Bài viết</th><th>Kênh</th><th>Ngày đăng</th><th></th></tr></thead><tbody>' +
            filteredPosts.map(p => {
              const safeUrl = deskSafeHref(p.permalink);
              return '<tr><td>' + (p.content_item_id ? '<button class="desk-link" data-desk-content="' + esc(p.content_item_id) + '">' + esc(p.title) + '</button>' : esc(p.title)) + '</td>' +
                '<td class="desk-meta">' + esc(p.channel_name || deskPlatformName(p.platform)) + '</td>' +
                '<td class="desk-num">' + esc(deskShortTime(p.published_at)) + '</td>' +
                '<td class="desk-num">' + (safeUrl ? '<a class="desk-btn sm" href="' + safeUrl + '" target="_blank" rel="noopener noreferrer">Mở bài</a>' : '—') + '</td></tr>';
            }).join('') +
          '</tbody></table></div>' : '<div class="desk-empty">Chưa có bài đã đăng khớp bộ lọc.</div>') +
        '</section>' +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Lịch sử xuất bản (' + pubJobs.length + ')</h3></div>' +
          (pubJobs.length ? '<div class="desk-table-wrap"><table class="desk-table"><thead><tr><th>Thời điểm</th><th>Trạng thái</th><th>Lỗi</th></tr></thead><tbody>' +
            pubJobs.map(j => '<tr><td class="desk-num">' + esc(stamp(j.scheduled_at || j.updated_at)) + '</td><td><span class="desk-badge ' + (j.status === 'done' ? 'ready' : j.status === 'failed' ? 'failed' : 'stopped') + '">' + esc(pubStatus(j.status)) + '</span></td><td class="desk-meta">' + esc(j.error || '—') + '</td></tr>').join('') +
          '</tbody></table></div>' : '<div class="desk-empty">Chưa có lịch sử xuất bản.</div>') +
        '</section>' +
      '</div>' +
    '</div>';

  deskBindCommon(v, v);
  const ssync = el('dk-ssync');
  if(ssync) ssync.onclick = async () => { await deskSyncNow(ssync, v); desk('Kênh & Social', v); };
  const ran = el('dk-refresh-analytics');
  if(ran) ran.onclick = async () => {
    ran.disabled = true; ran.textContent = 'Đang tải…';
    try {
      const an = await api('analytics/refresh', { days: 90 });
      deskState.social.analytics = an;
      deskSocial(v);
    } catch(e){
      alert(e.message || 'Không tải được số liệu GA4/GSC.');
      ran.disabled = false; ran.textContent = 'Tải số liệu GA4 & GSC';
    }
  };
  v.querySelectorAll('[data-conn-filter]').forEach(b => b.onclick = () => { deskState.connFilter = b.dataset.connFilter; deskSocial(v); });
  v.querySelectorAll('[data-conn-toggle]').forEach(b => b.onclick = () => {
    const k = b.dataset.connToggle;
    deskState.openConnKey = deskState.openConnKey === k ? null : k;
    deskSocial(v);
  });
  v.querySelectorAll('[data-conn-file]').forEach(inp => inp.onchange = async () => {
    const f = inp.files?.[0];
    const ta = inp.closest('[data-form-for]')?.querySelector('[data-f="service_account_json"]');
    if(f && ta) ta.value = await f.text();
  });
  v.querySelectorAll('[data-wp-oauth]').forEach(b => b.onclick = () => {
    const siteUrl = (b.closest('[data-form-for]')?.querySelector('[data-f="site_url"]')?.value || '').trim();
    if(!siteUrl) { alert('Nhập URL WordPress trước khi kết nối.'); return; }
    location.href = '/api/oauth/wordpress/start?site_url=' + encodeURIComponent(siteUrl);
  });
  v.querySelectorAll('[data-conn-save]').forEach(b => b.onclick = async () => {
    const p = b.dataset.connSave;
    const formEl = b.closest('[data-form-for]');
    const payload = {};
    formEl?.querySelectorAll('[data-f]').forEach(inp => {
      payload[inp.dataset.f] = inp.type === 'checkbox' ? inp.checked : inp.value;
    });
    b.disabled = true; const prev = b.textContent; b.textContent = 'Đang kiểm tra…';
    try {
      const r = await api('connections/' + p, payload);
      deskState.social = await api('social');
      deskState.openConnKey = null;
      alert('Đã kết nối ' + deskPlatformName(p) + ' thành công' + (r.analytics ? ' và đã cập nhật số liệu!' : '!'));
      deskSocial(v);
    } catch(e){
      alert('Lỗi kết nối ' + deskPlatformName(p) + ': ' + e.message);
      b.disabled = false; b.textContent = prev;
    }
  });
  v.querySelectorAll('[data-conn-test]').forEach(b => b.onclick = async () => {
    const p = b.dataset.connTest;
    b.disabled = true; const prev = b.textContent; b.textContent = 'Đang thử…';
    try {
      const checked = await api('connections/' + p + '/test', {});
      deskState.social = await api('social');
      if(p !== 'google') alert('Kiểm tra ' + deskPlatformName(p) + ' thành công!'); else if(checked?.errors?.analytics) alert(checked.errors.analytics);
      deskSocial(v);
    } catch(e){
      alert('Lỗi kiểm tra ' + deskPlatformName(p) + ': ' + e.message);
      deskState.social = await api('social');
      deskSocial(v);
    }
  });
  v.querySelectorAll('[data-conn-disc]').forEach(b => b.onclick = async () => {
    const p = b.dataset.connDisc;
    if(!confirm('Ngắt kết nối trực tiếp ' + deskPlatformName(p) + '?')) return;
    await api('connections/' + p + '/disconnect', {});
    deskState.social = await api('social');
    if(deskState.openConnKey === p) deskState.openConnKey = null;
    deskSocial(v);
  });
  const gaSave = el('dk-ga-save');
  if(gaSave) gaSave.onclick = async () => {
    try {
      await api('oauth-app/google_app', { client_id: el('dk-ga-id')?.value || '', client_secret: el('dk-ga-sec')?.value || '' });
      deskState.social = await api('social');
      alert('Đã lưu Google OAuth App.');
      deskSocial(v);
    } catch(e){ alert(e.message); }
  };
  const maSave = el('dk-ma-save');
  if(maSave) maSave.onclick = async () => {
    try {
      await api('oauth-app/meta_app', { app_id: el('dk-ma-id')?.value || '', app_secret: el('dk-ma-sec')?.value || '' });
      deskState.social = await api('social');
      alert('Đã lưu Meta App.');
      deskSocial(v);
    } catch(e){ alert(e.message); }
  };
  const sq = el('dk-sq');
  if(sq) sq.oninput = () => { deskState.socialQuery = sq.value; deskSocial(v); const n = el('dk-sq'); if(n){ n.focus(); n.setSelectionRange(n.value.length, n.value.length); } };
}

/* 7. Kho tri thức */
async function deskLoadKnowledge(tab, id, v){
  const key = tab + ':' + id;
  deskState.selectedKnowledge = id;
  deskState.knowledgeError = '';
  if(deskState.knowledgeCache[key]){
    deskState.knowledgeText = deskState.knowledgeCache[key].text;
    deskState.knowledgeMeta = deskState.knowledgeCache[key].meta;
    deskKnowledge(v);
    return;
  }
  deskState.knowledgeLoading = true;
  deskKnowledge(v);
  try {
    let text = '', meta = null;
    if(tab === 'skills'){
      const r = await api('skill/' + encodeURIComponent(id));
      text = r.content || '';
      meta = { title: r.name, sub: 'Kỹ năng SEO (SKILL.md)' };
    } else if(tab === 'agents'){
      const r = await api('agent/' + encodeURIComponent(id));
      text = r.content || '';
      meta = { title: r.name, sub: 'Vai trò Agent (.md)' };
    } else if(tab === 'docs'){
      const r = await api('doc/' + encodeURIComponent(id));
      text = r.body || '';
      meta = { title: r.title, sub: (r.kind || 'Tài liệu') + (r.source ? ' · ' + r.source : '') };
    }
    deskState.knowledgeCache[key] = { text, meta };
    if(deskState.knowledgeTab === tab && deskState.selectedKnowledge === id){
      deskState.knowledgeText = text;
      deskState.knowledgeMeta = meta;
    }
  } catch(e){
    deskState.knowledgeError = e.message || 'Không tải được nội dung.';
  } finally {
    deskState.knowledgeLoading = false;
    if(v.isConnected) deskKnowledge(v);
  }
}
async function deskKnowledgeScan(btn, v, addUrl){
  if(deskState.knowledgeScanning) return;
  deskState.knowledgeScanning = true;
  deskState.knowledgeScanMsg = '';
  deskState.knowledgeError = '';
  if(btn){ btn.disabled = true; btn.textContent = 'Đang quét…'; }
  try {
    let msg = '';
    if(addUrl){
      const r = await api('fb/sources', { kind:'wordpress', label:'', url:addUrl });
      const st = r.scan?.stats || {};
      msg = r.scanError
        ? 'Đã lưu nguồn nhưng quét gặp lỗi: ' + r.scanError
        : 'Đã quét xong "' + r.source.label + '": ' + (st.products ?? 0) + ' sản phẩm · ' + (st.pages ?? 0) + ' trang · ' + (st.posts ?? 0) + ' bài (chỉ lưu thông tin & link ảnh).';
      deskState.knowledgeScanUrl = '';
    } else {
      const r = await api('fb/scan-all', {});
      const totalProd = (r.results || []).reduce((s, x) => s + Number(x.stats?.products || 0), 0);
      msg = 'Đã quét ' + (r.summary?.ok ?? 0) + '/' + (r.summary?.total ?? 0) + ' nguồn · ' + totalProd + ' sản phẩm (chỉ lưu thông tin & link ảnh).';
    }
    const [fbSt, dash] = await Promise.all([api('fb/state').catch(() => null), api('dashboard').catch(() => null)]);
    if(fbSt) deskState.fbState = fbSt;
    if(dash) data = dash;
    if(typeof fbStudioState === 'object' && fbStudioState){ fbStudioState.loaded = false; fbStudioState.data = fbSt || fbStudioState.data; }
    deskState.knowledgeScanMsg = msg;
    deskState.knowledgeTab = 'products';
  } catch(e){
    deskState.knowledgeError = e.message || 'Không quét được nguồn.';
  } finally {
    deskState.knowledgeScanning = false;
    if(v.isConnected) deskKnowledge(v);
  }
}
function deskKnowledge(v){
  const dnaList = data?.dna || [];
  const skills = data?.skills || [];
  const agents = data?.agents || [];
  const docs = data?.docs || [];
  const products = (deskState.fbState?.catalog || []).filter(x => x.kind === 'product');
  const tab = deskState.knowledgeTab;
  const q = deskState.knowledgeQuery.trim().toLowerCase();

  let bodyHtml = '';
  if(tab === 'dna'){
    const bp = deskState.fbState?.brand || (() => {
      const parsed = deskSafeJson(dnaList[0]?.data);
      const co = (parsed?.dna || parsed)?.company || {};
      return { brand: co.brand || co.name || 'TOPCOM', slogan: co.slogan || '', hotline: co.hotline || '', zalo: co.zalo || '', email: co.email || '', address: co.address || '', website: co.website || '', fanpage: co.fanpage || '', logoUrl: co.logo_url || '', logoIsRaster: /\.(png|jpe?g|webp)(\?|$)/i.test(co.logo_url || '') };
    })();
    const logoSrc = bp.logoUrl ? (bp.logoUrl + (bp.logoUrl.includes('?') ? '&' : '?') + 't=' + Date.now()) : '';
    const brandCard =
      '<section class="desk-panel">' +
        '<div class="desk-panel-head"><h3>Hồ sơ thương hiệu &amp; Logo gốc (DNA Profile)</h3><span class="desk-meta">Tự động đính kèm Logo khi tạo ảnh AI</span></div>' +
        '<div class="desk-panel-body" style="display:grid;gap:14px">' +
          '<div class="brand-logo-row">' +
            '<div class="brand-logo-box">' + (logoSrc ? '<img src="' + esc(logoSrc) + '" alt="Logo thương hiệu">' : '<span class="desk-meta">Chưa có logo</span>') + '</div>' +
            '<div style="display:grid;gap:8px;flex:1;min-width:220px">' +
              '<div class="desk-toolbar" style="flex-wrap:wrap">' +
                '<label class="desk-btn sm primary" style="cursor:pointer">Tải logo lên (PNG/JPG/WebP/SVG)<input type="file" id="dk-brand-logo-file" accept="image/png,image/jpeg,image/webp,image/svg+xml" hidden></label>' +
                '<button type="button" class="desk-btn sm" id="dk-brand-logo-scan"' + (deskState.brandScanning ? ' disabled' : '') + '>' + (deskState.brandScanning ? 'Đang quét logo…' : 'Quét logo từ website') + '</button>' +
                (bp.logoUrl ? '<button type="button" class="desk-btn sm danger" id="dk-brand-logo-del">Xóa logo</button>' : '') +
              '</div>' +
              '<span class="desk-meta">' + (bp.logoUrl ? (bp.logoIsRaster ? '✓ Đang dùng logo ảnh gốc — tự động gắn vào ảnh AI.' : '⚠ Logo SVG hiển thị tốt trên web; nên tải thêm bản PNG/JPG để Codex đính kèm khi tạo ảnh AI.') : 'Tải logo PNG nền trong suốt/nền sạch hoặc bấm Quét logo từ website WordPress.') + '</span>' +
            '</div>' +
          '</div>' +
          '<form id="dk-brand-form" class="brand-profile-grid">' +
            '<div class="fb-field"><label class="fb-field-label" for="dk-bp-brand">Tên thương hiệu</label><input class="desk-input" id="dk-bp-brand" value="' + esc(bp.brand) + '" placeholder="TOPCOM"></div>' +
            '<div class="fb-field"><label class="fb-field-label" for="dk-bp-slogan">Slogan</label><input class="desk-input" id="dk-bp-slogan" value="' + esc(bp.slogan) + '" placeholder="Đại lý ủy quyền Piaggio & Vespa"></div>' +
            '<div class="fb-field"><label class="fb-field-label" for="dk-bp-hotline">Hotline</label><input class="desk-input" id="dk-bp-hotline" value="' + esc(bp.hotline) + '" placeholder="1900 88 68 68"></div>' +
            '<div class="fb-field"><label class="fb-field-label" for="dk-bp-zalo">Zalo / CSKH</label><input class="desk-input" id="dk-bp-zalo" value="' + esc(bp.zalo) + '" placeholder="098 935 6699"></div>' +
            '<div class="fb-field"><label class="fb-field-label" for="dk-bp-email">Email</label><input class="desk-input" id="dk-bp-email" value="' + esc(bp.email) + '" placeholder="contact@topcom.com.vn"></div>' +
            '<div class="fb-field"><label class="fb-field-label" for="dk-bp-website">Website</label><input class="desk-input" id="dk-bp-website" value="' + esc(bp.website) + '" placeholder="https://topcompiaggio.com"></div>' +
            '<div class="fb-field"><label class="fb-field-label" for="dk-bp-fanpage">Fanpage Facebook</label><input class="desk-input" id="dk-bp-fanpage" value="' + esc(bp.fanpage) + '" placeholder="https://www.facebook.com/..."></div>' +
            '<div class="fb-field"><label class="fb-field-label" for="dk-bp-address">Địa chỉ trụ sở / chính</label><input class="desk-input" id="dk-bp-address" value="' + esc(bp.address) + '" placeholder="231 Lê Duẩn, Hai Bà Trưng, Hà Nội"></div>' +
            '<div class="desk-toolbar" style="grid-column:1/-1"><button type="submit" class="desk-btn sm primary" id="dk-bp-save">Lưu hồ sơ thương hiệu</button></div>' +
          '</form>' +
        '</div>' +
      '</section>';
    bodyHtml = brandCard + (dnaList.length
      ? dnaList.map(d => deskRenderDna(d.data, d.version)).join('')
      : '<div class="desk-empty">Chưa có hồ sơ DNA đang hoạt động.</div>');
  } else if(tab === 'products'){
    const brands = [...new Set(products.map(p => p.brand).filter(Boolean))].sort();
    const filtered = products.filter(p => {
      if(deskState.knowledgeBrand !== 'all' && p.brand !== deskState.knowledgeBrand) return false;
      if(q && !`${p.name} ${p.brand} ${p.category} ${p.summary}`.toLowerCase().includes(q)) return false;
      return true;
    });
    const wpSources = (deskState.fbState?.sources || []).filter(s => s.kind === 'wordpress' || s.kind === 'website');
    const wpConn = data?.localConnections?.wordpress;
    bodyHtml =
      '<section class="desk-panel">' +
        '<div class="desk-panel-head"><h3>Quét thông tin sản phẩm qua WordPress REST API</h3><span class="desk-meta">Chỉ lưu thông tin &amp; link ảnh (không tải file ảnh về máy)</span></div>' +
        '<div class="desk-panel-body" style="display:grid;gap:10px">' +
          (wpConn?.status === 'active'
            ? '<div class="fb-ok-box" style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap"><span>Đã kết nối WordPress: <strong>' + esc(wpConn.siteUrl) + '</strong> (' + esc(wpConn.username || '') + ') · Tự động dùng WooCommerce/WP REST API để kéo toàn bộ sản phẩm.</span><button type="button" class="desk-btn sm primary" id="dk-kscan-all"' + (deskState.knowledgeScanning ? ' disabled' : '') + '>' + (deskState.knowledgeScanning ? 'Đang quét…' : 'Quét thẳng từ WordPress') + '</button></div>'
            : '') +
          '<form id="dk-kscan-form" class="desk-toolbar" style="flex-wrap:wrap">' +
            '<input class="desk-input" id="dk-kscan-url" type="url" required placeholder="https://topcom.com.vn (hoặc thêm link WordPress khác)" value="' + esc(deskState.knowledgeScanUrl) + '" style="flex:1;min-width:240px">' +
            '<button type="submit" class="desk-btn sm' + (wpConn?.status === 'active' ? '' : ' primary') + '"' + (deskState.knowledgeScanning ? ' disabled' : '') + '>' + (deskState.knowledgeScanning ? 'Đang quét…' : 'Thêm &amp; quét URL khác') + '</button>' +
            (wpSources.length && wpConn?.status !== 'active' ? '<button type="button" class="desk-btn sm" id="dk-kscan-all"' + (deskState.knowledgeScanning ? ' disabled' : '') + '>Quét lại (' + wpSources.length + ' nguồn)</button>' : '') +
          '</form>' +
          (deskState.knowledgeScanMsg ? '<div class="fb-ok-box">' + esc(deskState.knowledgeScanMsg) + '</div>' : '') +
          (deskState.knowledgeError ? '<div class="desk-err">' + esc(deskState.knowledgeError) + '</div>' : '') +
        '</div>' +
      '</section>' +
      '<section class="desk-panel">' +
        '<div class="desk-panel-head"><h3>Danh mục sản phẩm (' + filtered.length + '/' + products.length + ')</h3>' +
          '<div class="desk-toolbar" style="flex-wrap:wrap">' +
            '<input class="desk-input" id="dk-kq" placeholder="Tìm xe, danh mục..." value="' + esc(deskState.knowledgeQuery) + '" aria-label="Tìm sản phẩm">' +
          '</div>' +
        '</div>' +
        (brands.length ? '<div class="desk-panel-body" style="padding-bottom:0"><div class="fb-chip-row">' +
          [['all', 'Tất cả (' + products.length + ')'], ...brands.map(b => [b, b + ' (' + products.filter(p => p.brand === b).length + ')'])].map(([k, l]) =>
            '<button type="button" class="desk-chip ' + (deskState.knowledgeBrand === k ? 'active' : '') + '" data-kbrand="' + esc(k) + '">' + esc(l) + '</button>'
          ).join('') +
        '</div></div>' : '') +
        (filtered.length
          ? '<div class="desk-panel-body"><div class="dk-prod-grid">' + filtered.map(p =>
              '<article class="dk-prod-card">' +
                '<div class="dk-prod-top">' +
                  (p.image_url ? '<img loading="lazy" referrerpolicy="no-referrer" src="' + esc(p.image_url) + '" alt="' + esc(p.name) + '" onerror="this.style.display=\'none\'">' : '<div class="fb-product-ph">Xe</div>') +
                  '<div class="dk-prod-meta">' +
                    '<strong>' + esc(p.name) + '</strong>' +
                    '<span class="desk-meta">' + esc([p.brand, p.category].filter(Boolean).join(' · ') || 'Sản phẩm') + '</span>' +
                    (p.price_text ? '<span class="dk-prod-price">' + esc(p.price_text) + '</span>' : '') +
                  '</div>' +
                '</div>' +
                (p.summary ? '<p class="dk-prod-sum">' + esc(p.summary.slice(0, 180)) + (p.summary.length > 180 ? '…' : '') + '</p>' : '') +
                '<div class="desk-toolbar" style="flex-wrap:wrap;justify-content:space-between">' +
                  '<div class="desk-toolbar" style="flex-wrap:wrap">' +
                    (p.url ? '<a class="desk-btn sm" target="_blank" rel="noopener" href="' + esc(p.url) + '">Trang gốc</a>' : '') +
                    (p.image_url ? '<a class="desk-btn sm" target="_blank" rel="noopener" href="' + esc(p.image_url) + '">Link ảnh</a><button type="button" class="desk-btn sm" data-kcopy-img="' + esc(p.image_url) + '">Copy link</button>' : '') +
                  '</div>' +
                  '<button type="button" class="desk-btn sm primary" data-kwrite-fb="' + esc(p.id) + '">Viết bài FB</button>' +
                '</div>' +
              '</article>'
            ).join('') + '</div></div>'
          : '<div class="desk-empty">Chưa có sản phẩm nào. Nhập URL WordPress/Website phía trên và bấm <strong>Thêm &amp; quét toàn bộ sản phẩm</strong>.</div>') +
      '</section>';
  } else {
    const items = tab === 'skills'
      ? skills.map(s => ({ id: s, title: s, sub: 'SKILL.md' }))
      : tab === 'agents'
        ? agents.map(a => ({ id: a, title: a, sub: 'Vai trò agent' }))
        : docs.map(d => ({ id: d.id, title: d.title, sub: d.kind || 'Tài liệu' }));
    const filtered = items.filter(x => !q || String(x.title).toLowerCase().includes(q));
    bodyHtml = '<div class="desk-knowledge-layout">' +
      '<section class="desk-panel">' +
        '<div class="desk-panel-head"><h3>Danh sách (' + filtered.length + ')</h3><input class="desk-input" id="dk-kq" placeholder="Lọc..." value="' + esc(deskState.knowledgeQuery) + '" aria-label="Lọc mục"></div>' +
        (filtered.length
          ? '<div class="desk-list">' + filtered.map(x =>
              '<button class="desk-list-item ' + (deskState.selectedKnowledge === x.id ? 'active' : '') + '" data-k-item="' + esc(x.id) + '" style="border-left:0;border-right:0;border-top:0;width:100%">' +
                '<div class="desk-list-top"><span class="desk-list-title">' + esc(x.title) + '</span></div>' +
                '<div class="desk-list-sub"><span>' + esc(x.sub) + '</span></div>' +
              '</button>'
            ).join('') + '</div>'
          : '<div class="desk-empty">Không có mục khớp bộ lọc.</div>') +
      '</section>' +
      '<section class="desk-panel">' +
        (deskState.knowledgeLoading
          ? '<div class="desk-empty">Đang tải nội dung…</div>'
          : deskState.knowledgeError
            ? '<div class="desk-panel-body desk-err">' + esc(deskState.knowledgeError) + '</div>'
            : deskState.knowledgeMeta
              ? '<div class="desk-panel-head"><div><h3>' + esc(deskState.knowledgeMeta.title) + '</h3><div class="desk-meta">' + esc(deskState.knowledgeMeta.sub) + '</div></div></div>' +
                '<div class="desk-panel-body">' + deskRenderMarkdown(deskState.knowledgeText) + '</div>'
              : '<div class="desk-empty">Chọn một mục bên trái để xem nội dung.</div>') +
      '</section>' +
    '</div>';
  }

  v.innerHTML =
    '<div class="desk">' +
      '<div class="desk-panel"><div class="desk-panel-body" style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">' +
        '<div class="desk-filters">' +
          [['dna','DNA thương hiệu (' + dnaList.length + ')'],['products','Sản phẩm (' + products.length + ')'],['skills','Kỹ năng SEO (' + skills.length + ')'],['agents','Vai trò Agent (' + agents.length + ')'],['docs','Tài liệu (' + docs.length + ')']].map(([k,l]) =>
            '<button class="desk-chip ' + (tab === k ? 'active' : '') + '" data-ktab="' + k + '">' + esc(l) + '</button>'
          ).join('') +
        '</div>' +
        '<button class="desk-btn sm primary" id="dk-kscan"' + (deskState.knowledgeScanning ? ' disabled' : '') + '>' + (deskState.knowledgeScanning ? 'Đang quét…' : 'Quét sản phẩm &amp; nguồn') + '</button>' +
      '</div></div>' +
      '<div data-desk-error class="desk-err"></div>' +
      bodyHtml +
    '</div>';

  v.querySelectorAll('[data-ktab]').forEach(b => b.onclick = () => {
    deskState.knowledgeTab = b.dataset.ktab;
    deskState.knowledgeQuery = '';
    deskState.selectedKnowledge = null;
    deskState.knowledgeText = '';
    deskState.knowledgeMeta = null;
    deskState.knowledgeError = '';
    deskKnowledge(v);
  });
  v.querySelectorAll('[data-kbrand]').forEach(b => b.onclick = () => { deskState.knowledgeBrand = b.dataset.kbrand; deskKnowledge(v); });
  v.querySelectorAll('[data-k-item]').forEach(b => b.onclick = () => deskLoadKnowledge(tab, b.dataset.kItem, v));
  const kq = el('dk-kq');
  if(kq) kq.oninput = () => { deskState.knowledgeQuery = kq.value; deskKnowledge(v); const n = el('dk-kq'); if(n){ n.focus(); n.setSelectionRange(n.value.length, n.value.length); } };
  const kscan = el('dk-kscan');
  if(kscan) kscan.onclick = () => {
    const wpSources = (deskState.fbState?.sources || []).filter(s => s.kind === 'wordpress' || s.kind === 'website');
    if(!wpSources.length){ deskState.knowledgeTab = 'products'; deskKnowledge(v); el('dk-kscan-url')?.focus(); return; }
    deskKnowledgeScan(kscan, v, '');
  };
  const scanUrlEl = el('dk-kscan-url');
  if(scanUrlEl) scanUrlEl.oninput = () => { deskState.knowledgeScanUrl = scanUrlEl.value; };
  const scanForm = el('dk-kscan-form');
  if(scanForm) scanForm.onsubmit = e => {
    e.preventDefault();
    const url = (el('dk-kscan-url')?.value || '').trim();
    if(!url) return;
    deskKnowledgeScan(scanForm.querySelector('button[type="submit"]'), v, url);
  };
  const scanAllBtn = el('dk-kscan-all');
  if(scanAllBtn) scanAllBtn.onclick = () => deskKnowledgeScan(scanAllBtn, v, '');
  v.querySelectorAll('[data-kcopy-img]').forEach(b => b.onclick = async () => {
    try { await navigator.clipboard.writeText(b.dataset.kcopyImg); b.textContent = 'Đã copy'; setTimeout(() => { b.textContent = 'Copy link'; }, 1400); }
    catch { alert('Không sao chép được link ảnh.'); }
  });
  v.querySelectorAll('[data-kwrite-fb]').forEach(b => b.onclick = () => {
    if(typeof fbStudioState === 'object' && fbStudioState){
      if(typeof window.fbResetComposerState === 'function') window.fbResetComposerState();
      fbStudioState.productId = b.dataset.kwriteFb;
      fbStudioState.productIds = [b.dataset.kwriteFb];
      fbStudioState.category = 'ban_xe';
      const p = products.find(x => x.id === b.dataset.kwriteFb);
      if(p){ fbStudioState.canvas.headline = p.name.toUpperCase(); if(p.image_url) fbStudioState.canvas.photoSource = 'product'; }
    }
    go('Viết bài Facebook');
  });

  const syncBrandCaches = async () => {
    const [fbSt, dash] = await Promise.all([api('fb/state').catch(() => null), api('dashboard').catch(() => null)]);
    if(fbSt){ deskState.fbState = fbSt; if(typeof fbStudioState === 'object' && fbStudioState) fbStudioState.data = fbSt; }
    if(dash) data = dash;
    deskKnowledge(v);
  };
  const logoFileInp = el('dk-brand-logo-file');
  if(logoFileInp) logoFileInp.onchange = () => {
    const f = logoFileInp.files?.[0];
    if(!f) return;
    const rd = new FileReader();
    rd.onload = async () => {
      try {
        await api('brand/logo', { name: f.name, dataUrl: String(rd.result || '') });
        if(typeof showToast === 'function') showToast('Đã cập nhật logo thương hiệu.', 'success');
        await syncBrandCaches();
      } catch(err){ if(typeof showToast === 'function') showToast(err.message, 'error'); else alert(err.message); }
    };
    rd.readAsDataURL(f);
  };
  const logoScanBtn = el('dk-brand-logo-scan');
  if(logoScanBtn) logoScanBtn.onclick = async () => {
    deskState.brandScanning = true; deskKnowledge(v);
    try {
      const webVal = (el('dk-bp-website')?.value || '').trim();
      const r = await api('brand/logo/scan', { url: webVal });
      if(typeof showToast === 'function') showToast('Đã quét logo từ ' + (r.sourceUrl || 'website') + '.', 'success');
    } catch(err){ if(typeof showToast === 'function') showToast(err.message, 'error'); }
    finally { deskState.brandScanning = false; await syncBrandCaches(); }
  };
  const logoDelBtn = el('dk-brand-logo-del');
  if(logoDelBtn) logoDelBtn.onclick = async () => {
    if(!confirm('Xóa logo thương hiệu hiện tại?')) return;
    try {
      const r = await fetch('/api/brand/logo', { method: 'DELETE' });
      const j = await r.json().catch(() => ({}));
      if(!r.ok) throw Error(j.error || 'Không xóa được logo');
      if(typeof showToast === 'function') showToast('Đã xóa logo thương hiệu.', 'info');
      await syncBrandCaches();
    } catch(err){ if(typeof showToast === 'function') showToast(err.message, 'error'); }
  };
  const brandForm = el('dk-brand-form');
  if(brandForm) brandForm.onsubmit = async e => {
    e.preventDefault();
    const btn = el('dk-bp-save'); if(btn) btn.disabled = true;
    try {
      await api('brand', {
        brand: el('dk-bp-brand')?.value || '',
        slogan: el('dk-bp-slogan')?.value || '',
        hotline: el('dk-bp-hotline')?.value || '',
        zalo: el('dk-bp-zalo')?.value || '',
        email: el('dk-bp-email')?.value || '',
        website: el('dk-bp-website')?.value || '',
        fanpage: el('dk-bp-fanpage')?.value || '',
        address: el('dk-bp-address')?.value || '',
      });
      if(typeof showToast === 'function') showToast('Đã lưu hồ sơ thương hiệu vào DNA.', 'success');
      await syncBrandCaches();
    } catch(err){ if(typeof showToast === 'function') showToast(err.message, 'error'); }
    finally { if(btn) btn.disabled = false; }
  };
}

/* 8. Cài đặt AI & phân công model */
function deskSettings(v){
  const payload = deskState.aiSettingsData;
  if(!payload){
    v.innerHTML = '<div class="desk"><div class="desk-note">Đang tải cài đặt AI, danh sách model và hạn mức…</div></div>';
    return;
  }
  const st = payload.settings || { providers: { codex: { enabled: true, defaultModel: 'default' }, antigravity: { enabled: true, defaultModel: 'gemini-helium-medium' } }, tasks: {} };
  const pCdx = payload.providers?.codex || {};
  const pAgy = payload.providers?.antigravity || {};
  const cdxModels = payload.models?.codex || [{ id: 'default', label: 'Mặc định tài khoản (~/.codex)' }];
  const agyModels = payload.models?.antigravity || [];
  const tasksMeta = payload.tasksMeta || [];

  const qLine = (label, win) => {
    if(!win || win.remainingPercent == null) return '';
    return '<div style="display:flex;justify-content:space-between;gap:8px"><span>' + esc(label) + '</span><strong>còn ' + esc(win.remainingPercent) + '%</strong></div>';
  };
  const agyExtra = Array.isArray(pAgy.quota?.groups) ? pAgy.quota.groups.find(g => !/gemini/i.test(String(g?.name || ''))) : null;
  const agyQuotaHtml = '<div class="ai-quota-mini">' +
    (qLine('5 giờ (Gemini)', pAgy.quota?.fiveHour) + qLine('Tuần (Gemini)', pAgy.quota?.weekly) + (agyExtra?.weekly ? qLine(agyExtra.name + ' (tuần)', agyExtra.weekly) : '') || '<span class="desk-meta">Chưa đọc được hạn mức Antigravity</span>') +
  '</div>';
  const cdxQuotaHtml = '<div class="ai-quota-mini">' +
    (qLine('5 giờ (' + (pCdx.quota?.plan || 'Codex') + ')', pCdx.quota?.fiveHour) + qLine('Tuần (7 ngày)', pCdx.quota?.weekly) || '<span class="desk-meta">Chưa đọc được hạn mức Codex</span>') +
  '</div>';

  const makeModelOptions = (selectedVal, { codexOnly = false, includeDefault = true } = {}) => {
    const defOpt = includeDefault ? '<option value=""' + (!selectedVal ? ' selected' : '') + '>Mặc định (ưu tiên provider đang bật)</option>' : '';
    const cdxGroup = '<optgroup label="Codex CLI">' + cdxModels.map(m => {
      const val = 'codex:' + m.id;
      return '<option value="' + esc(val) + '"' + (selectedVal === val ? ' selected' : '') + '>Codex · ' + esc(m.label) + '</option>';
    }).join('') + '</optgroup>';
    const agyGroup = (!codexOnly && agyModels.length)
      ? '<optgroup label="Antigravity CLI (agy)">' + agyModels.map(m => {
          const val = 'agy:' + m.id;
          return '<option value="' + esc(val) + '"' + (selectedVal === val ? ' selected' : '') + '>Antigravity · ' + esc(m.label) + '</option>';
        }).join('') + '</optgroup>'
      : '';
    return defOpt + cdxGroup + agyGroup;
  };

  const taskRows = tasksMeta.map(t => {
    const curVal = st.tasks?.[t.key] || '';
    const note = t.codexOnly ? ' · Khóa Codex (image_gen)' : (t.needsVision ? ' · Tự chuyển Codex khi gửi ảnh' : '');
    return '<div class="ai-task-row">' +
      '<div class="ai-task-info"><strong>' + esc(t.label) + '</strong><span class="desk-meta">' + esc(t.desc) + esc(note) + '</span></div>' +
      '<select class="desk-select" data-ai-task="' + esc(t.key) + '"' + (t.codexOnly ? ' data-codex-only="1"' : '') + '>' +
        makeModelOptions(curVal, { codexOnly: Boolean(t.codexOnly), includeDefault: !t.codexOnly }) +
      '</select>' +
    '</div>';
  }).join('');

  v.innerHTML = '<div class="desk">' +
    '<div class="ai-provider-grid">' +
      '<article class="ai-provider-card' + (st.providers.codex.enabled ? '' : ' is-off') + '" id="ai-card-codex">' +
        '<div class="ai-provider-head">' +
          '<div><h3 style="margin:0;font-size:16px">Codex CLI</h3><div class="desk-meta">Model máy: ' + esc(pCdx.model || 'default') + ' · Hỗ trợ vision &amp; tạo ảnh</div></div>' +
          '<label class="ai-switch"><input type="checkbox" id="ai-cdx-on"' + (st.providers.codex.enabled ? ' checked' : '') + '><span>Bật</span></label>' +
        '</div>' +
        '<div class="desk-toolbar" style="justify-content:space-between;flex-wrap:wrap"><span class="desk-badge ' + (pCdx.online ? 'ready' : 'stopped') + '">' + (pCdx.online ? 'Đã đăng nhập' : 'Chưa đăng nhập') + '</span><button type="button" class="desk-btn sm" data-ai-test="codex">Kiểm tra thử</button></div>' +
        cdxQuotaHtml +
        '<div class="fb-field"><label class="fb-field-label" for="ai-cdx-model">Model mặc định</label><select class="desk-select" id="ai-cdx-model">' +
          cdxModels.map(m => '<option value="' + esc(m.id) + '"' + (st.providers.codex.defaultModel === m.id ? ' selected' : '') + '>' + esc(m.label) + '</option>').join('') +
        '</select></div>' +
      '</article>' +
      '<article class="ai-provider-card' + (st.providers.antigravity.enabled ? '' : ' is-off') + '" id="ai-card-agy">' +
        '<div class="ai-provider-head">' +
          '<div><h3 style="margin:0;font-size:16px">Antigravity CLI (agy)</h3><div class="desk-meta">' + esc(pAgy.account ? 'Tài khoản: ' + pAgy.account : (pAgy.installed ? 'Chưa đăng nhập' : 'Chưa cài agy.exe')) + '</div></div>' +
          '<label class="ai-switch"><input type="checkbox" id="ai-agy-on"' + (st.providers.antigravity.enabled ? ' checked' : '') + '><span>Bật</span></label>' +
        '</div>' +
        '<div class="desk-toolbar" style="justify-content:space-between;flex-wrap:wrap"><span class="desk-badge ' + (pAgy.online ? 'ready' : 'stopped') + '">' + (pAgy.online ? 'Đã đăng nhập' : (pAgy.installed ? 'Cần agy login' : 'Chưa cài đặt')) + '</span><button type="button" class="desk-btn sm" data-ai-test="antigravity"' + (!pAgy.online ? ' disabled' : '') + '>Kiểm tra thử</button></div>' +
        agyQuotaHtml +
        '<div class="fb-field"><label class="fb-field-label" for="ai-agy-model">Model mặc định</label><select class="desk-select" id="ai-agy-model">' +
          agyModels.map(m => '<option value="' + esc(m.id) + '"' + (st.providers.antigravity.defaultModel === m.id ? ' selected' : '') + '>' + esc(m.label) + '</option>').join('') +
        '</select></div>' +
      '</article>' +
    '</div>' +
    '<section class="desk-panel">' +
      '<div class="desk-panel-head"><h3>Phân công AI theo tác vụ</h3><div class="desk-toolbar" style="flex-wrap:wrap"><button type="button" class="desk-btn sm" id="ai-refresh-btn">↻ Làm mới model &amp; quota</button><button type="button" class="desk-btn sm" id="ai-reset-btn">Đặt lại mặc định</button><button type="button" class="desk-btn sm primary" id="ai-save-btn">Lưu cài đặt</button></div></div>' +
      '<div class="ai-task-list">' + taskRows + '</div>' +
    '</section>' +
    '<div class="desk-note">Gợi ý tiết kiệm hạn mức: bạn có thể giao <strong>Viết bài Facebook / SEO</strong>, <strong>Học giọng văn</strong> hoặc <strong>Hội thoại Leader</strong> sang <strong>Antigravity (Gemini Helium / Claude Sonnet)</strong>, còn <strong>Phân tích ảnh thiết kế</strong> &amp; <strong>Tạo ảnh AI</strong> giữ ở <strong>Codex</strong> để tận dụng vision &amp; <code>image_gen</code>.</div>' +
  '</div>';

  const toast = (m, t) => { if(typeof showToast === 'function') showToast(m, t || 'info'); };
  const readDraft = () => {
    const tasks = {};
    v.querySelectorAll('[data-ai-task]').forEach(sel => { tasks[sel.dataset.aiTask] = sel.value; });
    return {
      providers: {
        codex: { enabled: Boolean(el('ai-cdx-on')?.checked), defaultModel: el('ai-cdx-model')?.value || 'default' },
        antigravity: { enabled: Boolean(el('ai-agy-on')?.checked), defaultModel: el('ai-agy-model')?.value || 'gemini-helium-medium' },
      },
      tasks,
    };
  };
  el('ai-cdx-on')?.addEventListener('change', e => el('ai-card-codex')?.classList.toggle('is-off', !e.target.checked));
  el('ai-agy-on')?.addEventListener('change', e => el('ai-card-agy')?.classList.toggle('is-off', !e.target.checked));

  el('ai-refresh-btn').onclick = async () => {
    const btn = el('ai-refresh-btn'); btn.disabled = true; btn.textContent = 'Đang làm mới…';
    try {
      deskState.aiSettingsData = await api('ai-settings?refresh=1');
      if(typeof window.refreshQuotaWidget === 'function') window.refreshQuotaWidget(true);
      toast('Đã làm mới danh sách model & hạn mức.', 'success');
      deskSettings(v);
    } catch(err){ toast(err.message, 'error'); btn.disabled = false; btn.textContent = '↻ Làm mới model & quota'; }
  };

  el('ai-reset-btn').onclick = () => {
    if(el('ai-cdx-on')) el('ai-cdx-on').checked = true;
    if(el('ai-agy-on')) el('ai-agy-on').checked = true;
    if(el('ai-cdx-model')) el('ai-cdx-model').value = 'default';
    if(el('ai-agy-model')) el('ai-agy-model').value = 'gemini-helium-medium';
    v.querySelectorAll('[data-ai-task]').forEach(sel => { sel.value = sel.dataset.codexOnly ? 'codex:default' : ''; });
    el('ai-card-codex')?.classList.remove('is-off');
    el('ai-card-agy')?.classList.remove('is-off');
    toast('Đã đặt lại về mặc định (bấm Lưu cài đặt để áp dụng).', 'info');
  };

  el('ai-save-btn').onclick = async () => {
    const btn = el('ai-save-btn'); btn.disabled = true;
    try {
      const saved = await api('ai-settings', readDraft());
      deskState.aiSettingsData.settings = saved;
      if(deskState.aiSettingsData.providers?.codex) deskState.aiSettingsData.providers.codex.enabled = saved.providers.codex.enabled;
      if(deskState.aiSettingsData.providers?.antigravity) deskState.aiSettingsData.providers.antigravity.enabled = saved.providers.antigravity.enabled;
      if(typeof window.refreshQuotaWidget === 'function') window.refreshQuotaWidget(true);
      toast('Đã lưu cài đặt AI & phân công tác vụ.', 'success');
    } catch(err){ toast(err.message, 'error'); }
    finally { btn.disabled = false; }
  };

  v.querySelectorAll('[data-ai-test]').forEach(btn => btn.onclick = async () => {
    const prov = btn.dataset.aiTest;
    const modelRef = prov === 'antigravity'
      ? 'agy:' + (el('ai-agy-model')?.value || 'gemini-helium-medium')
      : 'codex:' + (el('ai-cdx-model')?.value || 'default');
    const prev = btn.textContent;
    btn.disabled = true; btn.textContent = 'Đang thử…';
    try {
      const r = await api('ai-settings/test', { model: modelRef });
      toast(`${r.model} OK (${(r.latencyMs / 1000).toFixed(1)}s): "${r.reply}"`, 'success');
    } catch(err){ toast(err.message, 'error'); }
    finally { btn.disabled = false; btn.textContent = prev; }
  });
}
