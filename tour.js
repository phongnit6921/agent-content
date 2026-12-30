(() => {
  const STORAGE_KEY = 'topcom-fb-tour-v1-done';
  const FB_HASH = '#/facebook-studio';

  const STEPS = [
    {
      ensureMode: 'compose',
      target: '.fb-mode-switch',
      title: '3 tab chính của Facebook Studio',
      body: '• Tạo bài viết: Soạn bài & tạo ảnh theo quy trình 4 bước.\n• Nguồn & Học giọng văn: Nạp bài mẫu và tối đa 20 ảnh thiết kế để AI học style.\n• Kho bài viết: Xem lại, chỉnh sửa và quản lý bài đã lưu.',
      placement: 'bottom',
    },
    {
      ensureMode: 'compose',
      ensureStep: 'content',
      target: '[data-fb-step="content"]',
      title: '1. Xác định nội dung',
      body: 'Chọn mẫu xe, showroom và nhập chủ đề, ưu đãi cần viết rồi bấm chuyển qua viết bài.',
      placement: 'bottom',
    },
    {
      ensureMode: 'compose',
      ensureStep: 'write',
      target: '[data-fb-step="write"]',
      title: '2. Viết & chỉnh bài trực tiếp',
      body: 'Tạo 3 phương án bằng AI (Codex), chọn bài phù hợp và sửa thẳng tiêu đề/nội dung ngay tại đây rồi chuyển qua Tạo ảnh.',
      placement: 'bottom',
    },
    {
      ensureMode: 'compose',
      ensureStep: 'image',
      target: '[data-fb-step="image"]',
      title: '3. Điền thông tin & tạo ảnh',
      body: 'Chọn kiểu ảnh, chỉnh mô tả (brief) và bấm tạo ảnh cho đến khi ưng ý.',
      placement: 'bottom',
    },
    {
      ensureMode: 'compose',
      ensureStep: 'review',
      target: '[data-fb-step="review"]',
      title: '4. Xem lại & Lưu',
      body: 'Xem trước đúng giao diện bài đăng Facebook và bấm lưu luôn nếu vừa ý.',
      placement: 'bottom',
    },
  ];

  let active = false;
  let index = 0;
  let root = null;
  let ring = null;
  let card = null;
  let watcher = null;

  function isOnFbStudio() {
    return location.hash === FB_HASH || (typeof page === 'string' && page === 'Viết bài Facebook');
  }

  function ensureDom() {
    if (root) return;
    root = document.createElement('div');
    root.className = 'tour-root';
    root.hidden = true;
    root.setAttribute('aria-live', 'polite');
    root.innerHTML =
      '<div class="tour-backdrop" data-tour-action="close"></div>' +
      '<div class="tour-ring" aria-hidden="true"></div>' +
      '<div class="tour-card" role="dialog" aria-modal="true" aria-labelledby="tour-title">' +
        '<div class="tour-card-top">' +
          '<span class="tour-badge" id="tour-step-badge">1/' + STEPS.length + '</span>' +
          '<button type="button" class="tour-close" data-tour-action="close" aria-label="Đóng hướng dẫn">&times;</button>' +
        '</div>' +
        '<h3 class="tour-title" id="tour-title"></h3>' +
        '<p class="tour-body" id="tour-body" style="white-space:pre-line"></p>' +
        '<div class="tour-progress"><div class="tour-progress-fill" id="tour-progress-fill"></div></div>' +
        '<div class="tour-actions">' +
          '<button type="button" class="tour-btn ghost" data-tour-action="skip">Bỏ qua</button>' +
          '<div class="tour-nav-btns">' +
            '<button type="button" class="tour-btn" data-tour-action="prev">Quay lại</button>' +
            '<button type="button" class="tour-btn primary" data-tour-action="next">Tiếp theo</button>' +
          '</div>' +
        '</div>' +
      '</div>';
    document.body.appendChild(root);
    ring = root.querySelector('.tour-ring');
    card = root.querySelector('.tour-card');

    root.addEventListener('click', e => {
      const btn = e.target.closest('[data-tour-action]');
      if (!btn) return;
      const act = btn.dataset.tourAction;
      if (act === 'close' || act === 'skip') finish();
      else if (act === 'prev') goStep(index - 1);
      else if (act === 'next') {
        if (index >= STEPS.length - 1) finish();
        else goStep(index + 1);
      }
    });

    window.addEventListener('resize', () => { if (active) position(); });
    window.addEventListener('scroll', () => { if (active) position(); }, true);
    document.addEventListener('keydown', e => {
      if (!active) return;
      if (e.key === 'Escape') { e.preventDefault(); finish(); }
      else if (e.key === 'ArrowRight' || e.key === 'Enter') {
        if (document.activeElement?.dataset?.tourAction === 'prev' || document.activeElement?.dataset?.tourAction === 'skip') return;
        e.preventDefault();
        if (index >= STEPS.length - 1) finish();
        else goStep(index + 1);
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        goStep(index - 1);
      }
    });
  }

  function findTarget(step) {
    const el = document.querySelector(step.target);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 ? el : null;
  }

  function position() {
    const step = STEPS[index];
    if (!step || !ring || !card) return;
    const target = findTarget(step);
    const pad = 6;

    if (!target) {
      ring.style.opacity = '0';
      card.style.left = Math.max(16, (window.innerWidth - card.offsetWidth) / 2) + 'px';
      card.style.top = Math.max(16, (window.innerHeight - card.offsetHeight) / 2) + 'px';
      return;
    }

    const r = target.getBoundingClientRect();
    const rx = Math.max(4, r.left - pad);
    const ry = Math.max(4, r.top - pad);
    const rw = Math.min(window.innerWidth - rx - 4, r.width + pad * 2);
    const rh = Math.min(window.innerHeight - ry - 4, r.height + pad * 2);

    ring.style.opacity = '1';
    ring.style.left = rx + 'px';
    ring.style.top = ry + 'px';
    ring.style.width = Math.max(24, rw) + 'px';
    ring.style.height = Math.max(24, rh) + 'px';

    const cw = Math.min(340, window.innerWidth - 24);
    card.style.width = cw + 'px';
    const ch = card.offsetHeight || 190;
    const gap = 14;
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    let left = Math.min(Math.max(12, rx + (rw - cw) / 2), vw - cw - 12);
    let top = ry + rh + gap;
    if (top + ch > vh - 12) top = Math.max(12, ry - ch - gap);

    card.style.left = left + 'px';
    card.style.top = top + 'px';
  }

  function ensureFbView(step) {
    if (step.ensureMode) {
      const mBtn = document.querySelector(`.fb-mode-btn[data-fb-mode="${step.ensureMode}"]`);
      if (mBtn && mBtn.getAttribute('aria-selected') !== 'true') mBtn.click();
    }
    if (step.ensureStep) {
      const sBtn = document.querySelector(`[data-fb-step="${step.ensureStep}"]`);
      if (sBtn && !sBtn.classList.contains('active')) sBtn.click();
    }
  }

  function goStep(nextIdx) {
    index = Math.max(0, Math.min(STEPS.length - 1, nextIdx));
    const step = STEPS[index];
    ensureFbView(step);

    root.querySelector('#tour-step-badge').textContent = (index + 1) + '/' + STEPS.length;
    root.querySelector('#tour-title').textContent = step.title;
    root.querySelector('#tour-body').textContent = step.body;
    root.querySelector('#tour-progress-fill').style.width = Math.round(((index + 1) / STEPS.length) * 100) + '%';

    const prevBtn = root.querySelector('[data-tour-action="prev"]');
    const nextBtn = root.querySelector('[data-tour-action="next"]');
    prevBtn.disabled = index === 0;
    prevBtn.style.visibility = index === 0 ? 'hidden' : 'visible';
    nextBtn.textContent = index === STEPS.length - 1 ? 'Bắt đầu ngay' : 'Tiếp theo';

    setTimeout(() => {
      const el = findTarget(step);
      if (el) {
        try { el.scrollIntoView({ block: 'nearest', inline: 'nearest' }); } catch {}
      }
      requestAnimationFrame(() => position());
      setTimeout(() => { if (active) position(); }, 180);
    }, 50);
  }

  function waitForFbStudioAndStart(force = false) {
    if (watcher) clearInterval(watcher);
    let tries = 0;
    watcher = setInterval(() => {
      tries++;
      if (!isOnFbStudio()) {
        clearInterval(watcher);
        watcher = null;
        return;
      }
      if (document.querySelector('.fb-mode-switch')) {
        clearInterval(watcher);
        watcher = null;
        if (!force && localStorage.getItem(STORAGE_KEY) === '1') return;
        ensureDom();
        active = true;
        root.hidden = false;
        root.classList.add('open');
        goStep(0);
        setTimeout(() => root.querySelector('[data-tour-action="next"]')?.focus(), 120);
      } else if (tries > 40) {
        clearInterval(watcher);
        watcher = null;
      }
    }, 150);
  }

  function start(force = false) {
    if (!force && localStorage.getItem(STORAGE_KEY) === '1') return;
    if (!isOnFbStudio()) {
      if (typeof go === 'function') go('Viết bài Facebook');
      else location.hash = FB_HASH;
    }
    waitForFbStudioAndStart(force);
  }

  function finish() {
    if (!active) return;
    active = false;
    localStorage.setItem(STORAGE_KEY, '1');
    if (root) {
      root.classList.remove('open');
      root.hidden = true;
    }
    const contentStep = document.querySelector('[data-fb-step="content"]');
    if (contentStep && !contentStep.classList.contains('active')) contentStep.click();
  }

  window.topcomTour = {
    start: () => start(true),
    reset: () => localStorage.removeItem(STORAGE_KEY),
    finish,
  };

  window.addEventListener('hashchange', () => {
    if (isOnFbStudio() && localStorage.getItem(STORAGE_KEY) !== '1') {
      waitForFbStudioAndStart(false);
    }
  });

  document.addEventListener('DOMContentLoaded', () => {
    const btn = document.getElementById('tour-replay');
    if (btn) {
      btn.title = 'Hướng dẫn Viết bài Facebook';
      btn.setAttribute('aria-label', 'Hướng dẫn Viết bài Facebook');
      btn.onclick = () => start(true);
    }
    if (isOnFbStudio() && localStorage.getItem(STORAGE_KEY) !== '1') {
      setTimeout(() => waitForFbStudioAndStart(false), 350);
    }
  });
})();
