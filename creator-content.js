// Creator videos: a saved creator's past live streams, clips and videos with thumbnails (GET /creators/<id>/content).
// Watch opens it in a new tab, Copy link copies it, Clip this puts the link in Create clips. Opened from a creator card
// (📺 Videos) or the "Browse creators' videos" button under the link box in Create clips.
(function () {
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const compact = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 });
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
    if (document.getElementById('cc-css')) return;
    const s = document.createElement('style'); s.id = 'cc-css';
    s.textContent = [
      'html body #cc-dialog{width:min(1180px,calc(100% - 32px));height:min(860px,calc(100vh - 40px));max-width:none;padding:0;border:1px solid #2b2e36;border-radius:18px;background:#0f1114;color:#e6e8ee;overflow:hidden;box-shadow:0 30px 80px #000a}',
      'html body #cc-dialog[open]{display:flex;flex-direction:column}',
      '#cc-dialog::backdrop{background:#000b}',
      '#cc-dialog .cc-head{display:flex;align-items:center;gap:12px;padding:14px 16px 12px 22px;border-bottom:1px solid #22252c}',
      '#cc-dialog .cc-head b{font-size:17px;flex:1}',
      '#cc-dialog .cc-bar{display:flex;flex-wrap:wrap;gap:8px;padding:12px 22px 0}',
      '#cc-dialog .cc-tabs{display:flex;flex-wrap:wrap;gap:8px;padding:10px 22px 12px;border-bottom:1px solid #22252c;align-items:center}',
      'html body #cc-dialog .cc-chip{height:32px;padding:0 14px!important;border-radius:99px!important;background:#17191e!important;border:1px solid #2b2e36!important;color:#d7dae1!important;font-size:13px!important;font-weight:600!important;cursor:pointer;box-shadow:none!important}',
      'html body #cc-dialog .cc-chip:hover{border-color:#4a4e59!important;color:#fff!important}',
      'html body #cc-dialog .cc-chip.on{background:#ff6a3d!important;border-color:#ff6a3d!important;color:#fff!important}',
      'html body #cc-dialog .cc-x,html body #cc-dialog .cc-refresh{height:32px;padding:0 12px!important;border-radius:10px!important;background:#17191e!important;border:1px solid #2b2e36!important;color:#c9ccd4!important;cursor:pointer;font-size:13px!important}',
      '#cc-dialog .cc-note{color:#9fa5b4;font-size:12.5px;margin-left:auto}',
      '#cc-dialog .cc-body{flex:1;min-height:0;overflow:auto;padding:16px 22px 22px}',
      '#cc-dialog .cc-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:14px}',
      '#cc-dialog .cc-card{background:#131519;border:1px solid #23262d;border-radius:14px;overflow:hidden;display:flex;flex-direction:column}',
      '#cc-dialog .cc-thumb{position:relative;display:block;aspect-ratio:16/9;background:#0b0c0f}',
      '#cc-dialog .cc-thumb img{width:100%;height:100%;object-fit:cover;display:block}',
      '#cc-dialog .cc-dur{position:absolute;right:6px;bottom:6px;background:#000c;color:#fff;font:600 11.5px ui-monospace,Consolas,monospace;padding:2px 6px;border-radius:6px}',
      '#cc-dialog .cc-live{position:absolute;left:6px;top:6px;background:#ff2e4d;color:#fff;font-weight:800;font-size:11px;padding:2px 7px;border-radius:6px}',
      '#cc-dialog .cc-info{padding:10px 12px 0;display:flex;flex-direction:column;gap:4px;flex:1}',
      '#cc-dialog .cc-title{font-size:13.5px;font-weight:650;line-height:1.35;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}',
      '#cc-dialog .cc-meta{font-size:12px;color:#9399a7}',
      '#cc-dialog .cc-acts{display:flex;gap:6px;padding:10px 12px 12px;flex-wrap:wrap}',
      'html body #cc-dialog .cc-acts :is(a,button){height:30px;padding:0 10px!important;border-radius:9px!important;font-size:12.5px!important;font-weight:600!important;display:inline-flex;align-items:center;gap:5px;text-decoration:none;cursor:pointer;background:#1b1d23!important;border:1px solid #30333c!important;color:#e6e8ee!important;box-shadow:none!important}',
      'html body #cc-dialog .cc-acts :is(a,button):hover{border-color:#4a4e59!important;color:#fff!important}',
      'html body #cc-dialog .cc-acts .cc-clip{background:#ff6a3d!important;border-color:#ff6a3d!important;color:#fff!important}',
      'html body #cc-dialog .cc-acts .cc-done{background:#16a34a!important;border-color:#16a34a!important}',
      '#cc-dialog .cc-empty{color:#9fa5b4;font-size:14px;padding:40px 0;text-align:center}',
      'html body #cc-browse{margin-top:8px}',
      '@media (max-width:680px){html body #cc-dialog{width:calc(100% - 12px);height:calc(100vh - 12px)}#cc-dialog .cc-grid{grid-template-columns:1fr 1fr;gap:10px}#cc-dialog .cc-body,#cc-dialog .cc-bar,#cc-dialog .cc-tabs{padding-left:12px;padding-right:12px}}'
    ].join('\n');
    document.head.appendChild(s);
  }

  function dialog() {
    let d = document.getElementById('cc-dialog');
    if (d) return d;
    css();
    d = document.createElement('dialog'); d.id = 'cc-dialog';
    d.innerHTML = '<div class="cc-head"><b>📺 Creator videos</b><button type="button" class="cc-refresh" data-cc="refresh" title="Read the list again">↻ Refresh</button>' +
      '<button type="button" class="cc-x" data-cc="close" aria-label="Close">✕</button></div>' +
      '<div class="cc-bar" id="cc-creators"></div><div class="cc-tabs" id="cc-tabs"></div><div class="cc-body" id="cc-body"></div>';
    document.body.appendChild(d);
    d.addEventListener('click', onClick);
    d.addEventListener('click', e => { if (e.target === d) d.close(); });      // a click on the backdrop closes it
    return d;
  }

  function drawCreators() {
    const box = document.getElementById('cc-creators');
    box.innerHTML = creators.length ? creators.map(c => '<button type="button" class="cc-chip' + (c.id === cid ? ' on' : '') + '" data-cc-creator="' + esc(c.id) + '" aria-pressed="' + (c.id === cid) + '">' + esc(c.display_name || c.name) + '</button>').join('')
      : '<span class="cc-note">No creators saved yet. Add one on the Creators page.</span>';
  }
  function drawTabs() {
    const box = document.getElementById('cc-tabs');
    const t = (data && data.tabs) || [];
    const checked = data && data.checked ? 'Updated ' + ago(data.checked) : '';
    box.innerHTML = t.map(x => '<button type="button" class="cc-chip' + (x.key === tab ? ' on' : '') + '" data-cc-tab="' + esc(x.key) + '" aria-pressed="' + (x.key === tab) + '">' + esc(x.label) + '</button>').join('') +
      '<span class="cc-note">' + esc(checked) + '</span>';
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
    const box = document.getElementById('cc-body');
    if (msg) { box.innerHTML = '<p class="cc-empty">' + esc(msg) + '</p>'; return; }
    if (data && data.note) { box.innerHTML = '<p class="cc-empty">' + esc(data.note) + '</p>'; return; }
    const items = (data && data.items) || [];
    box.innerHTML = items.length ? '<div class="cc-grid">' + items.map(card).join('') + '</div>' : '<p class="cc-empty">Nothing here yet.</p>';
  }

  async function load(refresh) {
    if (!cid) { drawTabs(); drawBody(creators.length ? 'Pick a creator above.' : ''); return; }
    const mine = ++req;
    drawBody('Loading their ' + (tab && tab.startsWith('tw_') ? 'Twitch' : '') + ' videos…');
    try {
      const j = await getJSON('/creators/' + encodeURIComponent(cid) + '/content?tab=' + encodeURIComponent(tab || '') + (refresh ? '&refresh=1' : ''));
      if (mine !== req) return;
      data = j; tab = j.tab; drawTabs(); drawBody();
    } catch (e) { if (mine === req) { drawTabs(); drawBody('✗ ' + e.message); } }
  }

  async function open(id) {
    const d = dialog();
    if (!d.open) d.showModal();
    try { creators = ((await getJSON('/creators')).creators || []); } catch (e) { creators = []; }
    cid = id && creators.some(c => c.id === id) ? id : (cid && creators.some(c => c.id === cid) ? cid : (creators[0] || {}).id || null);
    tab = null; data = null;
    drawCreators(); await load(false);
  }

  function clipThis(url) {
    const box = document.getElementById('url');
    document.getElementById('cc-dialog').close();
    const nav = document.querySelector('.nav[data-view="editor"]');
    if (nav) nav.click();
    if (!box) return;
    box.value = url;
    box.dispatchEvent(new Event('input', { bubbles: true })); box.dispatchEvent(new Event('change', { bubbles: true }));
    box.scrollIntoView({ block: 'center' }); box.focus();
    const st = document.getElementById('link-status');
    if (st) st.textContent = '✓ Link added. Press Make clips, or Preview layout to set up the layout first. Long streams: use "Only a part of the video" to pick a part.';
  }

  async function onClick(e) {
    const t = e.target;
    let b;
    if ((b = t.closest('[data-cc]'))) {
      if (b.dataset.cc === 'close') document.getElementById('cc-dialog').close();
      else if (b.dataset.cc === 'refresh') load(true);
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

  // "Browse creators' videos" under the link box in Create clips
  function injectBrowse() {
    const url = document.getElementById('url');
    if (!url || document.getElementById('cc-browse')) return;
    const row = url.closest('.url-row') || url.parentNode;
    const b = document.createElement('button');
    b.type = 'button'; b.id = 'cc-browse'; b.className = 'secondary'; b.textContent = "📺 Browse creators' videos";
    b.title = "Your creators' past streams, clips and videos: watch, copy the link, or clip one";
    b.addEventListener('click', () => open(null));
    row.parentNode.insertBefore(b, row.nextSibling);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', injectBrowse); else injectBrowse();

  window.CreatorContent = { open };
})();
