const paths = {
  overview:'<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="8" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/><rect x="13" y="13" width="8" height="8" rx="2"/>',
  leader:'<path d="M21 11a8 8 0 0 1-8 8H8l-5 3v-7a8 8 0 1 1 18-4Z"/>',
  file:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h6"/>',
  calendar:'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18"/>',
  chart:'<path d="M4 20h16M7 16v-5m5 5V5m5 11V8"/>',
  book:'<path d="M12 6c-3-3-7-3-10-2v15c4-1 7-1 10 2 3-3 6-3 10-2V4c-3-1-7-1-10 2Zm0 0v15"/>',
  layers:'<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
  menu:'<path d="M4 7h16M4 12h16M4 17h16"/>',
  settings:'<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.09a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.09a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z"/>',
  sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l2 2m10 10 2 2M19 5l-2 2M7 17l-2 2"/>',
  moon:'<path d="M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11Z"/>',
  brand:'<path d="M5 17V7l7 10V7m3 0h4m-4 5h4m-4 5h4"/>'
};
function icon(name) {
  return '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">'+(paths[name]||paths.overview)+'</svg>';
}
const heroArt = '<svg viewBox="0 0 180 160" xmlns="http://www.w3.org/2000/svg" fill="none"><defs><linearGradient id="orb" x1="20" y1="10" x2="150" y2="150" gradientUnits="userSpaceOnUse"><stop stop-color="#fff"/><stop offset=".48" stop-color="#9bb2ff"/><stop offset="1" stop-color="#586fd4"/></linearGradient><linearGradient id="ring"><stop stop-color="#fff" stop-opacity=".9"/><stop offset="1" stop-color="#7892e8" stop-opacity=".5"/></linearGradient></defs><circle cx="90" cy="76" r="54" fill="url(#orb)"/><ellipse cx="90" cy="76" rx="77" ry="20" transform="rotate(-27 90 76)" stroke="url(#ring)" stroke-width="7"/><path d="M58 48c8-12 20-18 35-18" stroke="white" stroke-opacity=".8" stroke-width="4" stroke-linecap="round"/><circle cx="145" cy="38" r="7" fill="#f8fbff"/><circle cx="35" cy="115" r="5" fill="#91a9f4"/></svg>';
function closeMenu() {
  document.body.classList.remove('menu-open');
  document.getElementById('menu-toggle').setAttribute('aria-expanded','false');
  syncSidebar();
}
function syncSidebar() {
  const mobile=matchMedia('(max-width:760px)').matches;
  document.getElementById('sidebar').inert=mobile && !document.body.classList.contains('menu-open');
}
document.addEventListener('DOMContentLoaded',()=>{
  const menu=document.getElementById('menu-toggle'), theme=document.getElementById('theme');
  document.getElementById('brand-mark').innerHTML=icon('brand');
  menu.innerHTML=icon('menu');
  function updateTheme() {
    const dark=document.documentElement.dataset.theme==='dark' || (!document.documentElement.dataset.theme && matchMedia('(prefers-color-scheme:dark)').matches);
    theme.innerHTML=icon(dark?'sun':'moon');
    theme.setAttribute('aria-label',dark?'Chuyển sang giao diện sáng':'Chuyển sang giao diện tối');
  }
  const saved=localStorage.getItem('topcom-theme');
  if (saved==='light'||saved==='dark') document.documentElement.dataset.theme=saved;
  updateTheme();
  theme.onclick=()=>{
    const dark=document.documentElement.dataset.theme==='dark' || (!document.documentElement.dataset.theme && matchMedia('(prefers-color-scheme:dark)').matches);
    document.documentElement.dataset.theme=dark?'light':'dark';
    localStorage.setItem('topcom-theme',document.documentElement.dataset.theme);updateTheme();
  };
  menu.onclick=()=>{
    const open=document.body.classList.toggle('menu-open');
    menu.setAttribute('aria-expanded',String(open));syncSidebar();
    if(open) document.querySelector('#nav button')?.focus();
  };
  document.getElementById('overlay').onclick=()=>{closeMenu();menu.focus()};
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&document.body.classList.contains('menu-open')){closeMenu();menu.focus()}});
  matchMedia('(max-width:760px)').addEventListener('change',closeMenu);
  syncSidebar();
  initQuotaWidget();
});

const AGY_LOGO='<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 3L4 20h4.2l1.6-3.7h4.4l1.6 3.7H20L12 3z" fill="currentColor" opacity=".92"/><path d="M12 9.2l1.5 3.8h-3L12 9.2z" fill="var(--desk-elev)"/></svg>';
const CDX_LOGO='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M9.5 9.5L7.5 12l2 2.5M14.5 9.5L16.5 12l-2 2.5M12.8 8.7l-1.6 6.6"/></svg>';
function quotaTone(rem){return rem==null?'muted':rem>=40?'ok':rem>=15?'warn':'low'}
function fmtReset(sec){
  const s=Math.max(0,Math.round(Number(sec)||0));
  if(!s)return '—';
  const m=Math.floor(s/60), h=Math.floor(m/60), rm=m%60;
  if(h<1)return m+'p';
  if(h<24)return rm>0?h+'g '+rm+'p':h+'g';
  const d=Math.floor(h/24), rh=h%24;
  return rh>0?d+' ngày '+rh+'g':d+' ngày';
}
function qEsc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function quotaWinHtml(label,w){
  if(!w||w.disabled)return '<div class="quota-win-top"><span>'+qEsc(label)+'</span><span>'+(w?.disabled?'Tạm khóa':'Chưa rõ')+'</span></div>';
  const tone=quotaTone(w.remainingPercent);
  return '<div class="quota-win"><div class="quota-win-top"><span>'+qEsc(label)+'</span><strong class="'+tone+'">còn '+w.remainingPercent+'%</strong></div><div class="quota-track"><div class="quota-fill '+tone+'" style="width:'+w.remainingPercent+'%"></div></div><div class="quota-win-sub"><span>Đã dùng '+w.usedPercent+'%</span><span>Hồi sau '+fmtReset(w.resetAfterSeconds)+'</span></div></div>';
}
function initQuotaWidget(){
  const slot=document.getElementById('quota-widget');
  if(!slot)return;
  const pop=document.createElement('div');
  pop.className='quota-pop';
  pop.setAttribute('role','tooltip');
  pop.hidden=true;
  document.body.appendChild(pop);
  let hideTimer=null;
  function placePop(anchor){
    const r=anchor.getBoundingClientRect();
    const w=Math.min(296,window.innerWidth-24);
    pop.style.width=w+'px';
    const left=r.right+10+w<=window.innerWidth-8?r.right+10:Math.max(12,r.left);
    pop.style.left=left+'px';
    pop.style.bottom=Math.max(12,window.innerHeight-r.bottom)+'px';
    pop.style.top='auto';
  }
  function render(q){
    const anti=q?.antigravity, cdx=q?.codex;
    const aRem=anti?.quota?.fiveHour?.remainingPercent??null;
    const cRem=cdx?.quota?.fiveHour?.remainingPercent??null;
    const aTone=quotaTone(aRem), cTone=quotaTone(cRem);
    const extra=Array.isArray(anti?.quota?.groups)?anti.quota.groups.find(g=>!/gemini/i.test(String(g?.name||''))):null;
    const agyRow=anti?.configuredEnabled!==false
      ? '<div class="quota-row" title="Antigravity'+(aRem!=null?' · còn '+aRem+'% (5 giờ)':'')+'"><span class="quota-ico agy">'+AGY_LOGO+(anti?.active?'<i class="quota-dot"></i>':'')+'</span><div class="quota-track"><div class="quota-fill '+aTone+'" style="width:'+(aRem??0)+'%"></div></div><span class="quota-pct '+aTone+'">'+(aRem!=null?aRem+'%':'--')+'</span></div>'
      : '';
    const cdxRow=cdx?.configuredEnabled!==false
      ? '<div class="quota-row" title="Codex'+(cRem!=null?' · còn '+cRem+'% (5 giờ)':'')+'"><span class="quota-ico cdx">'+CDX_LOGO+(cdx?.active?'<i class="quota-dot"></i>':'')+'</span><div class="quota-track"><div class="quota-fill '+cTone+'" style="width:'+(cRem??0)+'%"></div></div><span class="quota-pct '+cTone+'">'+(cRem!=null?cRem+'%':'--')+'</span></div>'
      : '';
    slot.innerHTML='<div class="quota-box" tabindex="0" aria-label="Hạn mức Antigravity và Codex">'+(agyRow||'')+(cdxRow||'')+'</div>';
    pop.innerHTML=
      '<div class="quota-sec">'+
        '<div class="quota-head"><strong><span style="color:#2563eb">'+AGY_LOGO+'</span>Antigravity</strong><div class="quota-tags">'+(anti?.active?'<span class="quota-tag active">Đang dùng</span>':(anti?.configuredEnabled===false?'<span class="quota-tag idle">Đã tắt</span>':'<span class="quota-tag idle">'+(anti?.enabled?'Sẵn sàng':'Chưa bật')+'</span>'))+'</div></div>'+
        '<p class="quota-model">Model: <b>'+qEsc(anti?.activeModelLabel||'gemini-helium-medium')+'</b></p>'+
        quotaWinHtml('5 giờ (Gemini)',anti?.quota?.fiveHour)+
        quotaWinHtml('Tuần (Gemini)',anti?.quota?.weekly)+
        (extra?.weekly?'<div class="quota-extra"><span>'+qEsc(extra.name)+' (tuần)</span><strong class="quota-pct '+quotaTone(extra.weekly.remainingPercent)+'" style="width:auto">còn '+extra.weekly.remainingPercent+'%</strong></div>':'')+
      '</div>'+
      '<div class="quota-sec">'+
        '<div class="quota-head"><strong><span style="color:#059669">'+CDX_LOGO+'</span>Codex</strong><div class="quota-tags">'+(cdx?.quota?.plan?'<span class="quota-tag plan">'+qEsc(cdx.quota.plan)+'</span>':'')+(cdx?.active?'<span class="quota-tag active">Đang dùng</span>':(cdx?.configuredEnabled===false?'<span class="quota-tag idle">Đã tắt</span>':'<span class="quota-tag idle">'+(cdx?.enabled?'Sẵn sàng':'Chưa bật')+'</span>'))+'</div></div>'+
        '<p class="quota-model">Model: <b>'+qEsc(cdx?.activeModelLabel||'default')+'</b></p>'+
        quotaWinHtml('5 giờ',cdx?.quota?.fiveHour)+
        quotaWinHtml('Tuần (7 ngày)',cdx?.quota?.weekly)+
      '</div>';
    const box=slot.querySelector('.quota-box');
    const show=()=>{clearTimeout(hideTimer);placePop(box);pop.hidden=false};
    const hide=()=>{hideTimer=setTimeout(()=>{pop.hidden=true},140)};
    box.onmouseenter=show;box.onfocus=show;box.onmouseleave=hide;box.onblur=hide;
    pop.onmouseenter=()=>clearTimeout(hideTimer);pop.onmouseleave=hide;
  }
  async function load(force=false){
    try{const r=await fetch('/api/quota'+(force?'?refresh=1':''));if(r.ok)render(await r.json())}catch{}
  }
  window.refreshQuotaWidget=load;
  load();
  setInterval(()=>load(false),60000);
}

/* UUID helper that works on plain HTTP LAN URLs where crypto.randomUUID is unavailable */
function safeUuid(){
  if(typeof crypto!=='undefined'&&typeof crypto.randomUUID==='function')return crypto.randomUUID();
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g,c=>{const r=Math.random()*16|0;return (c==='x'?r:(r&3|8)).toString(16)});
}
/* Global corner toast popup: 5s draining color bar on top, close × button, pause on hover/focus */
function showToast(message,type='info',durationMs=5000){
  const text=String(message||'').trim();
  if(!text)return;
  let stack=document.getElementById('toast-stack');
  if(!stack){
    stack=document.createElement('div');
    stack.id='toast-stack';
    stack.className='toast-stack';
    stack.setAttribute('aria-live','polite');
    document.body.appendChild(stack);
  }
  const kind=['success','error','warning','info'].includes(type)?type:'info';
  const item=document.createElement('div');
  item.className='toast-item toast-'+kind;
  item.setAttribute('role',kind==='error'?'alert':'status');
  item.tabIndex=0;
  item.innerHTML=
    '<div class="toast-bar"><span class="toast-bar-fill"></span></div>'+
    '<div class="toast-body"><span class="toast-msg">'+qEsc(text)+'</span><button type="button" class="toast-close" aria-label="Đóng thông báo">×</button></div>';
  stack.appendChild(item);
  // Keep stack compact
  while(stack.children.length>5)stack.firstElementChild.remove();

  const fill=item.querySelector('.toast-bar-fill');
  let remaining=durationMs;
  let lastTs=performance.now();
  let paused=false;
  let done=false;
  let rafId=0;
  function dismiss(){
    if(done)return;
    done=true;
    cancelAnimationFrame(rafId);
    item.classList.add('toast-out');
    setTimeout(()=>item.remove(),180);
  }
  function tick(now){
    if(done)return;
    const dt=Math.max(0,now-lastTs);
    lastTs=now;
    if(!paused){
      remaining-=dt;
      const pct=Math.max(0,Math.min(1,remaining/durationMs));
      fill.style.transform='scaleX('+pct+')';
      if(remaining<=0){dismiss();return}
    }
    rafId=requestAnimationFrame(tick);
  }
  item.querySelector('.toast-close').onclick=dismiss;
  item.onmouseenter=()=>{paused=true};
  item.onmouseleave=()=>{paused=false;lastTs=performance.now()};
  item.onfocusin=()=>{paused=true};
  item.onfocusout=()=>{paused=false;lastTs=performance.now()};
  rafId=requestAnimationFrame(tick);
}
window.showToast=showToast;
