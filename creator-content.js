// Creator videos page (sidebar, under Creators): a saved creator's past live streams, clips and videos with thumbnails
// (GET /creators/<id>/content). Watch opens it in a new tab, Copy link copies it, Clip this puts the link in Create clips.
// Also opened by a creator card's "📺 Videos" button and the "Browse creators' videos" button under the link box.
(function () {
  const $ = id => document.getElementById(id);
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const compact = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 });
  const VIEWS = ['editor', 'library', 'youtube', 'creators', 'people'];
  let creators = [], cid = null, tab = null, req = 0, data = null;

  function dur(s) {
    if (!s) return '';
    s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
    return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(x).padStart(2, '0');
  }
  function ago(ts) {
    if (!ts) return '';
    const d = Math.max(0, Date.now() / 1000 - ts);
    return d < 3600 ? Math.max(1, Math.round(d / 60)) + ' min ago' : d < 86400 ? Math.round(d / 3600) + ' h ago' : d < 86400 * 60 ? Math.round(d / 86400) + ' d ago' : new Date(ts * 1000).toLocaleDateString();
  }
  async function getJSON(url) {
    const r = await fetch(url, { cache: 'no-store' }); const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Could not load this list.');
    return j;
  }

  function css() {
    if ($('cc-css')) return;
    const s = document.createElement('style'); s.id = 'cc-css';
    s.textContent = [
      '#cc-view .cc-page{max-width:1400px;margin:0 auto;padding:8px 4px 40px}',
      '#cc-view .cc-top{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:14px}',
      '#cc-view .cc-top h1{margin:0 0 4px;font-size:30px}',
      '#cc-view .cc-top p{margin:0;color:#9fa5b4;font-size:13.5px;max-width:720px}',
      '#cc-view .cc-bar,#cc-view .cc-tabs{display:flex;flex-wrap:wrap;gap:8px;align-items:center}',
      '#cc-view .cc-bar{margin-bottom:10px}',
      '#cc-view .cc-tabs{padding-bottom:14px;margin-bottom:16px;border-bottom:1px solid #22252c}',
      'html body #cc-view .cc-chip{height:34px;padding:0 15px!important;border-radius:99px!important;background:#17191e!important;border:1px solid #2b2e36!important;color:#d7dae1!important;font-size:13px!important;font-weight:600!important;cursor:pointer;box-shadow:none!important}',
      'html body #cc-view .cc-chip:hover{border-color:#4a4e59!important;color:#fff!important}',
      'html body #cc-view .cc-chip.on{background:#ff6a3d!important;border-color:#ff6a3d!important;color:#fff!important}',
      'html body #cc-view .cc-refresh{height:36px;padding:0 14px!important;border-radius:10px!important;background:#17191e!important;border:1px solid #2b2e36!important;color:#d7dae1!important;cursor:pointer;font-size:13px!important;font-weight:600!important}',
      'html body #cc-view .cc-refresh:hover{border-color:#4a4e59!important;color:#fff!important}',
      '#cc-view .cc-note{color:#9fa5b4;font-size:12.5px;margin-left:auto}',
      '#cc-view .cc-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px}',
      '#cc-view .cc-card{background:#131519;border:1px solid #23262d;border-radius:14px;overflow:hidden;display:flex;flex-direction:column;transition:border-color .15s}',
      '#cc-view .cc-card:hover{border-color:#3a3e48}',
      '#cc-view .cc-thumb{position:relative;display:block;aspect-ratio:16/9;background:#0b0c0f}',
      '#cc-view .cc-thumb img{width:100%;height:100%;object-fit:cover;display:block}',
      '#cc-view .cc-dur{position:absolute;right:6px;bottom:6px;background:#000c;color:#fff;font:600 11.5px ui-monospace,Consolas,monospace;padding:2px 6px;border-radius:6px}',
      '#cc-view .cc-live{position:absolute;left:6px;top:6px;background:#ff2e4d;color:#fff;font-weight:800;font-size:11px;padding:2px 7px;border-radius:6px}',
      '#cc-view .cc-info{padding:10px 12px 0;display:flex;flex-direction:column;gap:4px;flex:1}',
      '#cc-view .cc-title{font-size:14px;font-weight:650;line-height:1.35;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}',
      '#cc-view .cc-meta{font-size:12px;color:#9399a7}',
      '#cc-view .cc-acts{display:flex;gap:6px;padding:10px 12px 12px;flex-wrap:wrap}',
      'html body #cc-view .cc-acts :is(a,button){height:30px;padding:0 10px!important;border-radius:9px!important;font-size:12.5px!important;font-weight:600!important;display:inline-flex;align-items:center;gap:5px;text-decoration:none;cursor:pointer;background:#1b1d23!important;border:1px solid #30333c!important;color:#e6e8ee!important;box-shadow:none!important}',
      'html body #cc-view .cc-acts :is(a,button):hover{border-color:#4a4e59!important;color:#fff!important}',
      'html body #cc-view .cc-acts .cc-clip{background:#ff6a3d!important;border-color:#ff6a3d!important;color:#fff!important}',
      'html body #cc-view .cc-acts .cc-done{background:#16a34a!important;border-color:#16a34a!important}',
      '#cc-view .cc-empty{color:#9fa5b4;font-size:14px;padding:60px 0;text-align:center}',
      'html body #cc-browse{margin-top:8px}',
      '@media (max-width:680px){#cc-view .cc-top h1{font-size:24px}#cc-view .cc-grid{grid-template-columns:1fr 1fr;gap:10px}}'
    ].join('\n');
    document.head.appendChild(s);
  }

  // ---- the page and its sidebar item (same switching as the Creators page)
  function page() {
    let s = $('cc-view');
    if (s) return s;
    css();
    s = document.createElement('section'); s.id = 'cc-view'; s.hidden = true;
    s.innerHTML = '<div class="cc-page"><header class="cc-top"><div><h1>Creator videos</h1>' +
      '<p>Your creators\' past live streams, clips and videos. Watch one, copy its link, or press Clip this to make clips from it.</p></div>' +
      '<button type="button" class="cc-refresh" data-cc="refresh" title="Read the list again">↻ Refresh</button></header>' +
      '<div class="cc-bar" id="cc-creators"></div><div class="cc-tabs" id="cc-tabs"></div><div id="cc-body"></div></div>';
    const anchor = $('people-view') || $('creators-view');
    if (anchor) anchor.after(s); else document.querySelector('main').appendChild(s);
    s.addEventListener('click', onClick);
    return s;
  }
  function navButton() {
    let b = document.querySelector('[data-view=ccvideos]');
    if (b) return b;
    const after = document.querySelector('[data-view=people]');
    if (!after) return null;
    b = document.createElement('button');
    b.type = 'button'; b.className = 'nav'; b.dataset.view = 'ccvideos';
    b.innerHTML = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="13" rx="2.5"/><path d="M10.5 9.2v5.6l4.6-2.8z"/><path d="M8 21h8"/></svg>Creator videos';
    after.after(b);
    b.addEventListener('click', () => show(null));
    document.addEventListener('click', e => { const n = e.target.closest('.nav'); if (n && n !== b) { const s = $('cc-view'); if (s) s.hidden = true; b.classList.remove('active'); } }, true);
    return b;
  }

  async function show(id) {
    const s = page(), b = navButton();
    document.querySelectorAll('[data-view]').forEach(n => n.classList.toggle('active', n === b));
    VIEWS.forEach(k => { const v = $(k + '-view'); if (v) v.hidden = true; });
    document.querySelectorAll('section[id$="-view"]').forEach(v => { if (v !== s && v.parentElement && v.parentElement.tagName === 'MAIN') v.hidden = true; });      // Editor, Studio and any other page
    s.hidden = false;
    window.scrollTo(0, 0);
    try { creators = ((await getJSON('/creators')).creators || []); } catch (e) { creators = []; }
    const want = id || cid;
    if (id && id !== cid) { tab = null; data = null; }
    cid = want && creators.some(c => c.id === want) ? want : (creators[0] || {}).id || null;
    drawCreators();
    if (!data || id) await load(false); else { drawTabs(); drawBody(); }
  }

  function drawCreators() {
    $('cc-creators').innerHTML = creators.length ? creators.map(c => '<button type="button" class="cc-chip' + (c.id === cid ? ' on' : '') + '" data-cc-creator="' + esc(c.id) + '" aria-pressed="' + (c.id === cid) + '">' + esc(c.display_name || c.name) + '</button>').join('')
      : '<span class="cc-note">No creators saved yet. Add one on the Creators page.</span>';
  }
  function drawTabs() {
    const t = (data && data.tabs) || [];
    $('cc-tabs').innerHTML = t.map(x => '<button type="button" class="cc-chip' + (x.key === tab ? ' on' : '') + '" data-cc-tab="' + esc(x.key) + '" aria-pressed="' + (x.key === tab) + '">' + esc(x.label) + '</button>').join('') +
      '<span class="cc-note">' + esc(data && data.checked ? 'Updated ' + ago(data.checked) : '') + '</span>';
  }
  function card(v) {
    const meta = [v.views != null ? compact.format(v.views) + ' views' : '', ago(v.published)].filter(Boolean).join(' · ');
    return '<article class="cc-card"><a class="cc-thumb" href="' + esc(v.url) + '" target="_blank" rel="noopener" title="Watch">' +
      (v.thumb ? '<img loading="lazy" referrerpolicy="no-referrer" alt="" src="' + esc(v.thumb) + '">' : '') +
      (v.live ? '<span class="cc-live">LIVE</span>' : '') + (v.duration ? '<span class="cc-dur">' + dur(v.duration) + '</span>' : '') + '</a>' +
      '<div class="cc-info"><div class="cc-title" title="' + esc(v.title) + '">' + esc(v.title) + '</div>' + (meta ? '<div class="cc-meta">' + esc(meta) + '</div>' : '') + '</div>' +
      '<div class="cc-acts"><a href="' + esc(v.url) + '" target="_blank" rel="noopener">▶ Watch</a>' +
      '<button type="button" data-cc-copy="' + esc(v.url) + '">📋 Copy link</button>' +
      (v.live ? '' : '<button type="button" class="cc-clip" data-cc-clip="' + esc(v.url) + '" title="Put this link in Create clips">✂ Clip this</button>') + '</div></article>';
  }
  function drawBody(msg) {
    const box = $('cc-body');
    if (msg) { box.innerHTML = '<p class="cc-empty">' + esc(msg) + '</p>'; return; }
    if (data && data.note) { box.innerHTML = '<p class="cc-empty">' + esc(data.note) + '</p>'; return; }
    const items = (data && data.items) || [];
    box.innerHTML = items.length ? '<div class="cc-grid">' + items.map(card).join('') + '</div>' : '<p class="cc-empty">Nothing here yet.</p>';
  }

  async function load(refresh) {
    if (!cid) { drawTabs(); drawBody(creators.length ? 'Pick a creator above.' : ''); return; }
    const mine = ++req;
    drawBody('Loading their videos…');
    try {
      const j = await getJSON('/creators/' + encodeURIComponent(cid) + '/content?tab=' + encodeURIComponent(tab || '') + (refresh ? '&refresh=1' : ''));
      if (mine !== req) return;
      data = j; tab = j.tab; drawTabs(); drawBody();
    } catch (e) { if (mine === req) { drawTabs(); drawBody('✗ ' + e.message); } }
  }

  function clipThis(url) {
    const nav = document.querySelector('.nav[data-view="editor"]');
    if (nav) nav.click();
    const box = $('url');
    if (!box) return;
    box.value = url;
    box.dispatchEvent(new Event('input', { bubbles: true })); box.dispatchEvent(new Event('change', { bubbles: true }));
    box.scrollIntoView({ block: 'center' }); box.focus();
    const st = $('link-status');
    if (st) st.textContent = '✓ Link added. Press Make clips, or Preview layout to set up the layout first. Long streams: use "Only a part of the video" to pick a part.';
  }

  async function onClick(e) {
    const t = e.target;
    let b;
    if ((b = t.closest('[data-cc]'))) {
      if (b.dataset.cc === 'refresh') load(true);
    } else if ((b = t.closest('[data-cc-creator]'))) {
      cid = b.dataset.ccCreator; tab = null; data = null; drawCreators(); load(false);
    } else if ((b = t.closest('[data-cc-tab]'))) {
      tab = b.dataset.ccTab; drawTabs(); load(false);
    } else if ((b = t.closest('[data-cc-copy]'))) {
      try { await navigator.clipboard.writeText(b.dataset.ccCopy); } catch (err) {
        const ta = document.createElement('textarea'); ta.value = b.dataset.ccCopy; document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
      }
      b.textContent = '✓ Copied'; b.classList.add('cc-done');
      setTimeout(() => { b.textContent = '📋 Copy link'; b.classList.remove('cc-done'); }, 1600);
    } else if ((b = t.closest('[data-cc-clip]'))) {
      clipThis(b.dataset.ccClip);
    }
  }

  // "Browse creators' videos" under the link box in Create clips: opens the page
  function injectBrowse() {
    const url = $('url');
    if (!url || $('cc-browse')) return;
    const row = url.closest('.url-row') || url.parentNode;
    const b = document.createElement('button');
    b.type = 'button'; b.id = 'cc-browse'; b.className = 'secondary'; b.textContent = "📺 Browse creators' videos";
    b.title = "Your creators' past streams, clips and videos: watch, copy the link, or clip one";
    b.addEventListener('click', () => show(null));
    row.parentNode.insertBefore(b, row.nextSibling);
  }
  function init() {
    injectBrowse();
    if (!navButton()) setTimeout(init, 300);       // the Creators item is added by people.js; wait for it
    else page();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();

  window.CreatorContent = { open: show };
})();
