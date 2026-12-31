/* TOPCOM Facebook Agent - Demo workflow views backed by existing platform APIs */
const DEMO_FLOW_PAGES = new Set(['Kế hoạch','Bài viết','Kiểm duyệt','Bàn giao','Lịch nội dung','Chiến dịch','Hiệu quả Page','Bình luận','Thư viện ảnh']);

const demoFlowState = {
  filter: 'all',
  query: '',
  weekOffset: 0,
  social: null,
  fbState: null
};

const DF_DAYS = ['Thứ 2','Thứ 3','Thứ 4','Thứ 5','Thứ 6','Thứ 7','Chủ nhật'];

function dfFbPosts(){
  return (data?.content || []).filter(c => c.kind === 'facebook_post' || c.channel === 'facebook');
}

function dfWeekStart(offsetWeeks = 0){
  const now = new Date();
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const day = d.getDay(); // 0=Sun..6=Sat
  const diffToMon = day === 0 ? -6 : 1 - day;
  d.setDate(d.getDate() + diffToMon + offsetWeeks * 7);
  d.setHours(0, 0, 0, 0);
  return d;
}

function dfDayKey(dt){
  const d = dt instanceof Date ? dt : new Date(dt);
  if(Number.isNaN(d.getTime())) return '';
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function dfFmtShortDate(d){
  return `${String(d.getDate()).padStart(2,'0')}/${String(d.getMonth()+1).padStart(2,'0')}`;
}

function dfWeekDays(offsetWeeks){
  const start = dfWeekStart(offsetWeeks);
  return Array.from({ length: 7 }, (_, i) => {
    const dt = new Date(start);
    dt.setDate(start.getDate() + i);
    return { date: dt, key: dfDayKey(dt), label: DF_DAYS[i], short: dfFmtShortDate(dt) };
  });
}

function dfWeekBarHtml(days){
  const range = `${days[0].short}/${days[0].date.getFullYear()} – ${days[6].short}/${days[6].date.getFullYear()}`;
  return '<div class="df-week-bar">' +
    '<div class="df-week-nav">' +
      '<button type="button" class="desk-btn sm" data-df-week="-1">← Tuần trước</button>' +
      '<button type="button" class="desk-btn sm" data-df-week="0">Tuần này</button>' +
      '<button type="button" class="desk-btn sm" data-df-week="1">Tuần sau →</button>' +
      '<span class="df-week-range">' + esc(range) + '</span>' +
    '</div>' +
    '<div class="desk-toolbar" style="flex-wrap:wrap">' +
      '<button type="button" class="desk-btn sm" id="df-ask-plan">Nhờ Agent lập kế hoạch tuần</button>' +
      '<button type="button" class="desk-btn sm primary" data-df-go="Viết bài Facebook">+ Viết cùng Agent</button>' +
    '</div>' +
  '</div>';
}

function dfStepsHtml(activeKey){
  const steps = [
    ['plan', '1. Kế hoạch tuần', 'Kế hoạch'],
    ['cal', '2. Lịch nội dung', 'Lịch nội dung'],
    ['write', '3. Viết cùng Agent', 'Viết bài Facebook'],
    ['review', '4. Kiểm duyệt', 'Kiểm duyệt'],
    ['handover', '5. Bàn giao', 'Bàn giao'],
    ['page', '6. Hiệu quả Page', 'Hiệu quả Page']
  ];
  return '<div class="df-stepper" aria-label="Quy trình sản xuất Facebook">' +
    steps.map(([k, label, target]) =>
      '<button type="button" class="df-step' + (k === activeKey ? ' active' : '') + '" data-df-go="' + esc(target) + '">' + esc(label) + '</button>'
    ).join('') +
  '</div>';
}

function dfBindNav(v, rerender){
  v.querySelectorAll('[data-df-go]').forEach(b => b.onclick = () => go(b.dataset.dfGo));
  v.querySelectorAll('[data-content]').forEach(b => b.onclick = () => openContent(b.dataset.content));
  v.querySelectorAll('[data-lb-src]').forEach(b => b.onclick = () => deskOpenLightbox(b.dataset.lbSrc, b.dataset.lbCap));
  v.querySelectorAll('[data-df-week]').forEach(b => b.onclick = () => {
    const delta = Number(b.dataset.dfWeek);
    demoFlowState.weekOffset = delta === 0 ? 0 : demoFlowState.weekOffset + delta;
    if(rerender) rerender();
  });
  const askPlan = v.querySelector('#df-ask-plan');
  if(askPlan) askPlan.onclick = () => {
    const days = dfWeekDays(demoFlowState.weekOffset);
    deskState.chatDraft = `Lập kế hoạch Facebook tuần ${days[0].short}–${days[6].short}/${days[6].date.getFullYear()}, mỗi ngày 2 bài (sáng & chiều), xoay quanh trải nghiệm xe Vespa/Piaggio và mời khách ghé showroom TOPCOM.`;
    go('Leader');
  };
}

function dfPostCardList(items, opts={}){
  if(!items.length){
    return '<div class="desk-empty">' + esc(opts.empty || 'Chưa có bài viết nào trong mục này.') + '</div>';
  }
  return '<div class="blog-grid">' + items.map(c => {
    const cover = c.thumb
      ? '<img loading="lazy" src="' + esc(c.thumb) + '" alt="' + esc(c.title) + '">'
      : '<div class="blog-card-ph">Facebook</div>';
    const actions = [];
    if(opts.allowApprove && !c.mock && c.status === 'awaiting_approval'){
      actions.push('<button type="button" class="desk-btn sm primary" data-df-approve="' + esc(c.id) + '" data-df-upd="' + esc(c.updated_at || '') + '">Duyệt bài</button>');
    }
    if(opts.allowCopy){
      actions.push('<button type="button" class="desk-btn sm" data-df-copy="' + esc(c.id) + '">Copy nội dung</button>');
    }
    actions.push('<button type="button" class="desk-btn sm" data-content="' + esc(c.id) + '">Mở bài</button>');
    return '<article class="df-post-card">' +
      '<button type="button" class="df-post-thumb" data-content="' + esc(c.id) + '">' + cover + '<span class="blog-card-badge">' + esc(deskContentLabel(c)) + '</span></button>' +
      '<div class="df-post-body">' +
        '<strong class="blog-card-title">' + esc(c.title) + '</strong>' +
        '<div class="desk-meta">' + esc(stamp(c.updated_at || c.created_at)) + '</div>' +
        '<div class="desk-toolbar" style="margin-top:8px;flex-wrap:wrap">' + actions.join('') + '</div>' +
      '</div>' +
    '</article>';
  }).join('') + '</div>';
}

function dfBindPostActions(v, rerender){
  v.querySelectorAll('[data-df-approve]').forEach(btn => btn.onclick = async () => {
    const id = btn.dataset.dfApprove;
    const upd = btn.dataset.dfUpd;
    btn.disabled = true;
    try {
      await api('content/' + encodeURIComponent(id), { action: 'approve', updatedAt: upd || undefined });
      data = await api('dashboard');
      nav();
      if(typeof showToast === 'function') showToast('Đã duyệt bài viết.', 'success');
      rerender();
    } catch(err){
      if(typeof showToast === 'function') showToast(err.message, 'error');
      else alert(err.message);
      btn.disabled = false;
    }
  });
  v.querySelectorAll('[data-df-copy]').forEach(btn => btn.onclick = async () => {
    btn.disabled = true;
    try {
      const c = await api('content/' + encodeURIComponent(btn.dataset.dfCopy));
      await navigator.clipboard.writeText(c.item?.body || '');
      if(typeof showToast === 'function') showToast('Đã copy nội dung bài Facebook.', 'success');
    } catch(err){
      if(typeof showToast === 'function') showToast('Không copy được: ' + err.message, 'error');
    } finally {
      btn.disabled = false;
    }
  });
}

function dfPostDateKey(c){
  return dfDayKey(c.scheduled_at || c.updated_at || c.created_at || '');
}

async function demoFlow(p, v){
  const posts = dfFbPosts();
  const sub = el('sub');
  const setSub = txt => { if(sub) sub.textContent = txt; };

  if(p === 'Kế hoạch'){
    setSub('Kế hoạch tuần Facebook TOPCOM — 2 bài/ngày (Sáng & Chiều), kết nối thẳng với Viết cùng Agent & Lịch nội dung');
    const days = dfWeekDays(demoFlowState.weekOffset);
    const byDay = new Map(days.map(d => [d.key, []]));
    for(const c of posts){
      const k = dfPostDateKey(c);
      if(byDay.has(k)) byDay.get(k).push(c);
    }
    const inWeek = [...byDay.values()].flat();
    const readyWeek = inWeek.filter(c => c.mock || ['approved','published','scheduled'].includes(c.status)).length;
    const waitWeek = inWeek.filter(c => !c.mock && c.status === 'awaiting_approval').length;
    const pendingJobs = (deskState.jobs || []).filter(j => j.status === 'pending_approval' || j.status === 'revision_pending');
    const goals = data?.goals || [];

    const rowsHtml = days.map(d => {
      const list = byDay.get(d.key) || [];
      const morning = list[0];
      const afternoon = list[1];
      const renderSlot = (c, slotLabel) => c
        ? '<button type="button" class="df-cal-item" data-content="' + esc(c.id) + '">' +
            '<span class="df-cal-item-title">' + esc(c.title) + '</span>' +
            '<span class="desk-badge ' + (c.mock ? 'ready' : c.status === 'awaiting_approval' ? 'blocked' : c.status === 'approved' ? 'ready' : 'stopped') + '">' + esc(deskContentLabel(c)) + '</span>' +
          '</button>'
        : '<button type="button" class="df-slot-empty" data-df-go="Viết bài Facebook">+ Giao bài ' + esc(slotLabel) + '</button>';
      return '<tr>' +
        '<td style="white-space:nowrap"><strong>' + esc(d.label) + '</strong><div class="desk-meta">' + esc(d.short) + '</div></td>' +
        '<td class="df-slot-cell">' + renderSlot(morning, 'Sáng') + '</td>' +
        '<td class="df-slot-cell">' + renderSlot(afternoon, 'Chiều') + '</td>' +
      '</tr>';
    }).join('');

    const jobsBanner = pendingJobs.length
      ? '<section class="desk-panel"><div class="desk-panel-head"><h3>Đề xuất kế hoạch đang chờ duyệt (' + pendingJobs.length + ')</h3><button type="button" class="desk-btn sm primary" data-df-go="Leader">Mở Chat duyệt ngay</button></div>' +
        '<div class="desk-panel-body">' + pendingJobs.slice(0, 3).map(j =>
          '<div class="df-cal-row" data-df-go="Leader"><div><span class="df-cal-title">' + esc(j.message) + '</span><div class="desk-meta">' + esc(j.plan?.summary || '') + '</div></div><span class="desk-badge blocked">Chờ duyệt</span></div>'
        ).join('') + '</div></section>'
      : '';

    const goalsDetails = goals.length
      ? '<details class="desk-panel" style="padding:12px 16px"><summary style="cursor:pointer;font-weight:700">Mục tiêu chiến lược lưu trong hệ thống (' + goals.length + ')</summary><div style="margin-top:10px;display:grid;gap:8px">' +
          goals.map(g => '<div class="df-cal-row" style="cursor:default"><div><strong>' + esc(g.title || g.name || 'Mục tiêu') + '</strong>' + (g.description ? '<div class="desk-meta">' + esc(g.description) + '</div>' : '') + '</div><span class="desk-badge ' + esc(deskGoalStatusClass(g.status)) + '">' + esc(deskGoalStatusLabel(g.status)) + '</span></div>').join('') +
        '</div></details>'
      : '';

    v.innerHTML =
      '<div class="desk">' +
        dfStepsHtml('plan') +
        '<div class="desk-panel"><div class="desk-panel-body">' + dfWeekBarHtml(days) + '</div></div>' +
        '<div class="desk-metrics">' +
          deskMetricCard('Mục tiêu tuần', '14 bài', '2 bài / ngày (Sáng & Chiều)', 'blue', false) +
          deskMetricCard('Đã có trong tuần', deskFmtNum(inWeek.length), inWeek.length ? 'Từ kho bài Facebook' : 'Chưa có bài gắn tuần này', 'teal', !inWeek.length) +
          deskMetricCard('Chờ kiểm duyệt', deskFmtNum(waitWeek), waitWeek ? 'Cần duyệt để bàn giao' : 'Không có bài chờ duyệt', 'amber', !waitWeek) +
          deskMetricCard('Đã duyệt / Sẵn sàng', deskFmtNum(readyWeek), 'Sẵn sàng đăng Page', 'violet', !readyWeek) +
        '</div>' +
        jobsBanner +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Lịch kế hoạch tuần (Thứ 2 → Chủ nhật)</h3><button type="button" class="desk-btn sm" data-df-go="Lịch nội dung">Xem dạng lịch 7 cột</button></div>' +
          '<div class="table-wrap" style="border:0;box-shadow:none;margin:0"><table class="df-plan-table"><thead><tr><th>Ngày</th><th>Slot Sáng (09:00)</th><th>Slot Chiều (17:00)</th></tr></thead><tbody>' + rowsHtml + '</tbody></table></div>' +
        '</section>' +
        goalsDetails +
      '</div>';
    dfBindNav(v, () => demoFlow(p, v));
    return;
  }

  if(p === 'Lịch nội dung'){
    setSub('Lịch 7 ngày (Thứ 2 → Chủ nhật) — theo dõi toàn bộ bài viết Facebook theo ngày');
    const days = dfWeekDays(demoFlowState.weekOffset);
    const todayKey = dfDayKey(new Date());
    const byDay = new Map(days.map(d => [d.key, []]));
    const others = [];
    for(const c of [...posts].sort((a,b) => String(b.updated_at||b.created_at||'').localeCompare(String(a.updated_at||a.created_at||'')))){
      const k = dfPostDateKey(c);
      if(byDay.has(k)) byDay.get(k).push(c);
      else others.push(c);
    }

    const calHtml = '<div class="df-cal-grid">' + days.map(d => {
      const list = byDay.get(d.key) || [];
      return '<div class="df-cal-col' + (d.key === todayKey ? ' is-today' : '') + '">' +
        '<div class="df-cal-col-head"><strong>' + esc(d.label) + '</strong><span>' + esc(d.short) + (list.length ? ' · ' + list.length + ' bài' : '') + '</span></div>' +
        list.map(c =>
          '<button type="button" class="df-cal-item" data-content="' + esc(c.id) + '">' +
            '<span class="df-cal-item-title">' + esc(c.title) + '</span>' +
            '<span class="desk-badge ' + (c.mock ? 'ready' : c.status === 'awaiting_approval' ? 'blocked' : c.status === 'approved' ? 'ready' : 'stopped') + '">' + esc(deskContentLabel(c)) + '</span>' +
          '</button>'
        ).join('') +
        '<button type="button" class="df-cal-add" data-df-go="Viết bài Facebook">+ Viết bài</button>' +
      '</div>';
    }).join('') + '</div>';

    const othersHtml = others.length
      ? '<details class="desk-panel" style="padding:12px 16px" open><summary style="cursor:pointer;font-weight:700">Bài viết khác ngoài tuần này (' + others.length + ')</summary><div style="margin-top:10px">' +
          others.slice(0, 15).map(c =>
            '<button type="button" class="df-cal-row" data-content="' + esc(c.id) + '">' +
              '<div><span class="df-cal-title">' + esc(c.title) + '</span><div class="desk-meta">' + esc(stamp(c.updated_at || c.created_at)) + '</div></div>' +
              '<span class="desk-badge ' + (c.mock ? 'ready' : c.status === 'awaiting_approval' ? 'blocked' : c.status === 'approved' ? 'ready' : 'stopped') + '">' + esc(deskContentLabel(c)) + '</span>' +
            '</button>'
          ).join('') +
        '</div></details>'
      : '';

    v.innerHTML =
      '<div class="desk">' +
        dfStepsHtml('cal') +
        '<div class="desk-panel"><div class="desk-panel-body">' + dfWeekBarHtml(days) + '</div></div>' +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Lịch nội dung tuần</h3><button type="button" class="desk-btn sm" data-df-go="Kế hoạch">Xem dạng Kế hoạch tuần</button></div>' +
          '<div class="desk-panel-body">' + calHtml + '</div>' +
        '</section>' +
        othersHtml +
      '</div>';
    dfBindNav(v, () => demoFlow(p, v));
    return;
  }

  if(p === 'Bài viết'){
    setSub('Kho bài viết Facebook — lọc theo trạng thái hoặc tạo bài mới cùng Agent');
    const q = demoFlowState.query.trim().toLowerCase();
    const list = posts.filter(c => {
      if(demoFlowState.filter === 'awaiting' && (c.mock || c.status !== 'awaiting_approval')) return false;
      if(demoFlowState.filter === 'approved' && (c.mock || !['approved','published','scheduled'].includes(c.status))) return false;
      if(demoFlowState.filter === 'draft' && (c.mock || c.status !== 'draft')) return false;
      if(q && !String(c.title || '').toLowerCase().includes(q)) return false;
      return true;
    });
    v.innerHTML =
      '<div class="desk">' +
        dfStepsHtml('write') +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Tất cả bài viết Facebook (' + list.length + ')</h3><div class="desk-toolbar" style="flex-wrap:wrap">' +
            '<input class="desk-input" id="df-q" placeholder="Tìm tiêu đề..." value="' + esc(demoFlowState.query) + '" aria-label="Tìm bài viết">' +
            '<button type="button" class="desk-btn sm primary" data-df-go="Viết bài Facebook">+ Viết cùng Agent</button>' +
          '</div></div>' +
          '<div class="desk-panel-body" style="border-bottom:1px solid var(--desk-border)">' +
            '<div class="desk-filters">' +
              [['all','Tất cả (' + posts.length + ')'],['awaiting','Chờ duyệt (' + posts.filter(c=>!c.mock&&c.status==='awaiting_approval').length + ')'],['approved','Đã duyệt / Đăng (' + posts.filter(c=>!c.mock&&['approved','published','scheduled'].includes(c.status)).length + ')'],['draft','Bản nháp (' + posts.filter(c=>!c.mock&&c.status==='draft').length + ')']].map(([k,l]) =>
                '<button type="button" class="desk-chip' + (demoFlowState.filter === k ? ' active' : '') + '" data-df-f="' + k + '">' + esc(l) + '</button>'
              ).join('') +
            '</div>' +
          '</div>' +
          '<div class="desk-panel-body">' + dfPostCardList(list, { empty: 'Không có bài viết Facebook khớp bộ lọc.' }) + '</div>' +
        '</section>' +
      '</div>';
    v.querySelectorAll('[data-df-f]').forEach(b => b.onclick = () => { demoFlowState.filter = b.dataset.dfF; demoFlow(p, v); });
    const inp = el('df-q');
    if(inp) inp.oninput = () => { demoFlowState.query = inp.value; demoFlow(p, v); };
    dfBindNav(v);
    return;
  }

  if(p === 'Kiểm duyệt'){
    setSub('Danh sách bài viết chờ kiểm duyệt trước khi bàn giao / đăng Page');
    const awaiting = posts.filter(c => !c.mock && c.status === 'awaiting_approval');
    v.innerHTML =
      '<div class="desk">' +
        dfStepsHtml('review') +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Bài chờ duyệt (' + awaiting.length + ')</h3><button type="button" class="desk-btn sm" data-df-go="Bài viết">Xem tất cả bài</button></div>' +
          '<div class="desk-panel-body">' + dfPostCardList(awaiting, { allowApprove: true, empty: 'Hiện không có bài nào chờ kiểm duyệt. Bạn có thể tạo bài mới ở mục Viết cùng Agent.' }) + '</div>' +
        '</section>' +
      '</div>';
    dfBindNav(v);
    dfBindPostActions(v, () => demoFlow(p, v));
    return;
  }

  if(p === 'Bàn giao'){
    setSub('Bài đã duyệt / đã đăng — copy nhanh nội dung hoặc mở xem ảnh để bàn giao');
    const ready = posts.filter(c => c.mock || ['approved','published','scheduled'].includes(c.status));
    v.innerHTML =
      '<div class="desk">' +
        dfStepsHtml('handover') +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Sẵn sàng bàn giao (' + ready.length + ')</h3><button type="button" class="desk-btn sm primary" data-df-go="Viết bài Facebook">+ Tạo bài mới</button></div>' +
          '<div class="desk-panel-body">' + dfPostCardList(ready, { allowCopy: true, empty: 'Chưa có bài đã duyệt nào để bàn giao.' }) + '</div>' +
        '</section>' +
      '</div>';
    dfBindNav(v);
    dfBindPostActions(v, () => demoFlow(p, v));
    return;
  }

  if(p === 'Chiến dịch'){
    setSub('Các mục tiêu & chiến dịch nội dung Facebook TOPCOM');
    const goals = data?.goals || [];
    const cards = goals.length
      ? '<div class="df-campaign-grid">' + goals.map(g =>
          '<article class="desk-panel df-campaign-card">' +
            '<div class="desk-panel-body">' +
              '<div class="between" style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start">' +
                '<strong>' + esc(g.title || g.name || 'Chiến dịch') + '</strong>' +
                '<span class="desk-badge ' + esc(deskGoalStatusClass(g.status)) + '">' + esc(deskGoalStatusLabel(g.status)) + '</span>' +
              '</div>' +
              (g.description ? '<p class="desk-meta" style="margin:8px 0 0">' + esc(g.description) + '</p>' : '') +
              '<div class="desk-toolbar" style="margin-top:12px"><button type="button" class="desk-btn sm" data-df-go="Kế hoạch">Kế hoạch tuần</button><button type="button" class="desk-btn sm primary" data-df-go="Viết bài Facebook">Viết bài</button></div>' +
            '</div>' +
          '</article>'
        ).join('') + '</div>'
      : '<div class="desk-empty">Chưa có chiến dịch nào. Tạo mục tiêu trong <strong>Kế hoạch tuần</strong> hoặc chat với Agent.</div>';
    v.innerHTML =
      '<div class="desk">' +
        dfStepsHtml('plan') +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Danh sách chiến dịch (' + goals.length + ')</h3><button type="button" class="desk-btn sm" data-df-go="Leader">Nhờ Agent lập chiến dịch</button></div>' +
          '<div class="desk-panel-body">' + cards + '</div>' +
        '</section>' +
      '</div>';
    dfBindNav(v);
    return;
  }

  if(p === 'Hiệu quả Page'){
    setSub('Theo dõi trạng thái kết nối & hiệu quả Facebook Page');
    v.innerHTML = '<div class="desk">' + dfStepsHtml('page') + '<div class="desk-panel"><div class="desk-panel-body">Đang tải dữ liệu Page…</div></div></div>';
    try { demoFlowState.social = await api('social'); } catch { demoFlowState.social = null; }
    if(page !== p || !v.isConnected) return;
    const channels = Array.isArray(demoFlowState.social?.channels) ? demoFlowState.social.channels : [];
    const fbChannels = channels.filter(ch => /facebook|meta/i.test(String(ch.platform || ch.provider || ch.name || '')));
    const metrics = '<div class="desk-metrics">' +
      deskMetricCard('Bài viết Facebook', deskFmtNum(posts.length), 'Trong hệ thống quản lý', 'blue', false) +
      deskMetricCard('Chờ kiểm duyệt', deskFmtNum(posts.filter(c=>!c.mock&&c.status==='awaiting_approval').length), 'Sẵn sàng rà soát', 'amber', false) +
      deskMetricCard('Đã duyệt / Bàn giao', deskFmtNum(posts.filter(c=>c.mock||['approved','published','scheduled'].includes(c.status)).length), 'Có thể đăng Page', 'teal', false) +
      deskMetricCard('Page đã kết nối', deskFmtNum(fbChannels.length), fbChannels.length ? 'Đang kết nối API' : 'Chưa kết nối Graph API', 'violet', !fbChannels.length) +
    '</div>';
    const chHtml = fbChannels.length
      ? fbChannels.map(ch =>
          '<div class="df-cal-row" style="cursor:default"><div><strong>' + esc(ch.name || ch.pageName || 'Facebook Page') + '</strong><div class="desk-meta">' + esc(ch.status || 'connected') + '</div></div><span class="desk-badge ready">Đã kết nối</span></div>'
        ).join('')
      : '<div class="desk-empty">Chưa kết nối Facebook Page API để lấy lượt tiếp cận / tương tác tự động. Vào <strong>Kết nối API</strong> để cấu hình token Page.</div>';
    v.innerHTML =
      '<div class="desk">' +
        dfStepsHtml('page') +
        metrics +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Facebook Pages</h3><button type="button" class="desk-btn sm primary" data-df-go="Kênh & Social">Quản lý kết nối API</button></div>' +
          '<div class="desk-panel-body">' + chHtml + '</div>' +
        '</section>' +
      '</div>';
    dfBindNav(v);
    return;
  }

  if(p === 'Bình luận'){
    setSub('Phản hồi & bình luận từ Facebook Page');
    v.innerHTML =
      '<div class="desk">' +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Bình luận Facebook</h3><button type="button" class="desk-btn sm primary" data-df-go="Kênh & Social">Kết nối Facebook API</button></div>' +
          '<div class="desk-panel-body">' +
            '<div class="desk-empty">Chưa đồng bộ luồng bình luận trực tiếp từ Graph API. Sau khi kết nối Page ở mục <strong>Kết nối API</strong>, bạn có thể dùng <strong>Chat với Agent</strong> để soạn câu trả lời mẫu theo giọng văn TOPCOM.</div>' +
            '<div class="desk-toolbar" style="justify-content:center;margin-top:8px"><button type="button" class="desk-btn sm" data-df-go="Leader">Soạn trả lời với Agent</button></div>' +
          '</div>' +
        '</section>' +
      '</div>';
    dfBindNav(v);
    return;
  }

  if(p === 'Thư viện ảnh'){
    setSub('Ảnh bài viết Facebook & ảnh mẫu phong cách thiết kế TOPCOM');
    v.innerHTML = '<div class="desk"><div class="desk-panel"><div class="desk-panel-body">Đang tải thư viện ảnh…</div></div></div>';
    try { demoFlowState.fbState = await api('fb/state'); } catch { demoFlowState.fbState = null; }
    if(page !== p || !v.isConnected) return;
    const postImgs = posts.filter(c => c.thumb).map(c => ({ url: c.thumb, label: c.title, kind: 'Ảnh bài viết' }));
    const sampleImgs = (demoFlowState.fbState?.designSamples || []).map(it => ({ url: it.url, label: it.label || 'Ảnh mẫu thiết kế', kind: 'Ảnh mẫu' }));
    const allImgs = [...sampleImgs, ...postImgs];
    const grid = allImgs.length
      ? '<div class="fb-design-grid">' + allImgs.map(it =>
          '<button type="button" class="fb-design-card" style="padding:0;text-align:left;cursor:pointer" data-lb-src="' + esc(it.url) + '" data-lb-cap="' + esc(it.label) + '">' +
            '<img loading="lazy" src="' + esc(it.url) + '" alt="' + esc(it.label) + '">' +
            '<div class="fb-design-meta"><span title="' + esc(it.label) + '">' + esc(it.label) + '</span><span class="desk-meta" style="flex:none">' + esc(it.kind) + '</span></div>' +
          '</button>'
        ).join('') + '</div>'
      : '<div class="desk-empty">Chưa có ảnh nào. Tải ảnh mẫu thiết kế trong <strong>Viết cùng Agent</strong> hoặc tạo ảnh AI cho bài Facebook.</div>';
    v.innerHTML =
      '<div class="desk">' +
        '<section class="desk-panel">' +
          '<div class="desk-panel-head"><h3>Thư viện ảnh (' + allImgs.length + ')</h3><button type="button" class="desk-btn sm primary" data-df-go="Viết bài Facebook">Mở Viết cùng Agent</button></div>' +
          '<div class="desk-panel-body">' + grid + '</div>' +
        '</section>' +
      '</div>';
    dfBindNav(v);
  }
}
