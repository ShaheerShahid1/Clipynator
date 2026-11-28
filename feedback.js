// App-wide feedback, so every click visibly does something:
//  - toast(message, kind): a short note in the corner ("Caption style: Comic ✓").
//  - Choice buttons (caption styles, layouts, headings, presets, editor chips, right-bar options) announce what they set.
//  - Any button that sends something to the app (a POST) shows "working…" while it runs, then ✓ or ✗ with the reason.
//  - body[data-page] says which page is open (NOT data-view: the app finds its menu buttons by [data-view], and the Editor
//    hides itself on clicks of anything carrying it, so a body[data-view] made the Editor close on every click); the Live Preview bar only belongs to Create clips (feedback.css).
(function () {
  const $ = id => document.getElementById(id);

  // ---------- toasts
  let host = null;
  function toast(text, kind) {
    if (!host) { host = document.createElement('div'); host.id = 'toasts'; host.setAttribute('role', 'status'); host.setAttribute('aria-live', 'polite'); document.body.append(host); }
    const t = document.createElement('div');
    t.className = 'toast ' + (kind || 'ok');
    t.textContent = text;
    host.append(t);
    while (host.children.length > 3) host.firstChild.remove();
    setTimeout(() => t.classList.add('out'), kind === 'err' ? 5200 : 2200);
    setTimeout(() => t.remove(), kind === 'err' ? 5600 : 2600);
  }
  window.toast = toast;

  // ---------- which page is open
  const VIEWS = { 'editor-view': 'create', 'library-view': 'library', 'youtube-view': 'youtube', 'creators-view': 'creators', 'people-view': 'people', 'clip-editor-view': 'editor', 'studio-view': 'studio' };
  function syncView() {
    let v = 'other';
    for (const [id, name] of Object.entries(VIEWS)) { const el = $(id); if (el && !el.hidden) { v = name; break; } }
    if (document.body.dataset.page !== v) document.body.dataset.page = v;
  }
  new MutationObserver(syncView).observe(document.body, { subtree: true, attributes: true, attributeFilter: ['hidden'], childList: true });
  syncView();

  // ---------- choices: say what was chosen
  const label = b => {
    const own = b.querySelector('small, b, strong');
    return ((b.dataset.label || (b.matches('.caption-choice') ? b.querySelector('small') && b.querySelector('small').textContent : '') || (own && own.textContent) || b.textContent) || '').replace(/\s+/g, ' ').trim().slice(0, 40);
  };
  const KINDS = [
    ['[data-style]', 'Caption style'], ['[data-layout]', 'Layout'], ['[data-preset]', 'Facecam position'], ['[data-hs]', 'Heading style'],
    ['[data-asp]', 'Shape'], ['[data-q]', 'Download quality'], ['[data-n]', 'Clips to make'], ['[data-pos]', 'Caption position'],
  ];
  const STYLE_NAMES = { karaoke: 'Karaoke', tiktok: 'TikTok', pill: 'Pill', oneword: 'One word', cine: 'Cinematic', boxed: 'Boxed', outlined: 'Outlined',
    comic: 'Comic', gta: 'GTA Neon', bold: 'Impact', hormozi: 'Hormozi', mrbeast: 'MrBeast', clean: 'Clean' };
  document.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!e.isTrusted) return;            // a click the app makes for you (the right bar pressing the page's own button): one toast is enough
    if (!b || b.disabled || b.closest('#people-view, .ed-list, #task-tray, dialog, #studio-view')) return;
    if (b.dataset.style && STYLE_NAMES[b.dataset.style]) { setTimeout(() => toast('Caption style: ' + STYLE_NAMES[b.dataset.style] + ' ✓' + (document.body.dataset.page === 'create' ? '  ·  used for the clips you make next' : '')), 30); return; }
    for (const [sel, what] of KINDS) {
      if (b.matches(sel)) {
        const name = label(b);
        if (name) setTimeout(() => toast(what + ': ' + name + ' ✓' + (document.body.dataset.page === 'create' ? '  ·  used for the clips you make next' : '')), 30);
        return;
      }
    }
    if (b.matches('.ed-chip') && b.closest('#clip-editor-view')) {
      const name = label(b);
      if (name) setTimeout(() => toast(name + ' ✓  ·  press Export changes to apply it to the clip'), 30);
    }
  }, true);

  // ---------- buttons that send something: working… -> ✓ / ✗
  let lastButton = null, lastAt = 0;
  document.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (b && !b.closest('#task-tray')) { lastButton = b; lastAt = Date.now(); }
  }, true);
  const quiet = /\/(runtime|queue|library|status|make\/|live\/[^/]+$|creators$|autopost\/(status|job)|clips\/[^/]+\/edit|captions\/preview|studio\/sources)/;
  const origFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    const method = ((init && init.method) || (input && input.method) || 'GET').toUpperCase();
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    const b = method !== 'GET' && !quiet.test(url) && lastButton && Date.now() - lastAt < 700 && document.contains(lastButton) ? lastButton : null;
    if (b) { lastButton = null; b.classList.remove('is-ok', 'is-err'); b.classList.add('is-busy'); b.setAttribute('aria-busy', 'true'); }
    const p = origFetch(input, init);
    if (b) {
      p.then(r => {
        b.classList.remove('is-busy'); b.removeAttribute('aria-busy');
        b.classList.add(r.ok ? 'is-ok' : 'is-err');
        if (!r.ok) r.clone().json().then(j => toast('✗ ' + (j.detail || 'That did not work'), 'err')).catch(() => toast('✗ That did not work (' + r.status + ')', 'err'));
        setTimeout(() => b.classList.remove('is-ok', 'is-err'), 1600);
      }, () => {
        b.classList.remove('is-busy'); b.removeAttribute('aria-busy'); b.classList.add('is-err');
        toast('✗ Clipynator did not answer. Is it still running?', 'err');
        setTimeout(() => b.classList.remove('is-err'), 1600);
      });
    }
    return p;
  };
})();
