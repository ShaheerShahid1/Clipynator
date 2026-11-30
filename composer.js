// Clipynator composer: the first screen is a link box, one big button and an Activity list.
// Everything else is grouped behind one "Advanced" button. It only moves existing elements (ids and listeners stay intact).
(function () {
  const $ = id => document.getElementById(id);
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  function init() {
    const view = $('editor-view');
    if (!view || $('adv')) return;
    const importPanel = view.querySelector('.import-panel');
    if (!importPanel) return;
    const panelOf = id => { const el = $(id); return el ? el.closest('section.panel,details.panel') : null; };
    const tools = ['queue-panel', 'ai-panel', 'llm-panel', 'live-panel'].map($);
    const groups = [
      { key: 'options', label: '⚙ Clip options', panels: [$('part-pick'), $('yt-login'), panelOf('accurate')] },
      { key: 'frame', label: '▣ Frame & layout', panels: [panelOf('source')] },
      { key: 'captions', label: 'Aa Captions & heading', panels: [panelOf('captions')] },
      { key: 'style', label: '✦ Style extras', panels: [$('style-panel')] },
      { key: 'tools', label: '🧰 Streams & tools', panels: tools },
    ];
    // panels that other scripts add (transcript search, visual review) get their own tab
    const known = new Set([importPanel, $('saved-edit')].concat(...groups.map(g => g.panels)));
    const rest = [...view.children].filter(e => /^(SECTION|DETAILS)$/.test(e.tagName) && e.classList.contains('panel') && !known.has(e));
    if (rest.length) groups.splice(3, 0, { key: 'search', label: '🔎 Transcript & review', panels: rest });

    const head = importPanel.querySelector('.section-head h2');
    if (head) head.innerHTML = 'Turn a stream into <em>Shorts</em>';

    // ---- Activity (what is running and what is waiting)
    const activity = document.createElement('section');
    activity.id = 'activity';
    activity.className = 'activity';
    activity.hidden = true;
    activity.innerHTML = '<div class="activity-head"><b id="activity-title">Activity</b><span class="muted" id="activity-sub"></span></div><div id="activity-list"></div>';
    importPanel.after(activity);

    // ---- Advanced
    const adv = document.createElement('section');
    adv.id = 'adv';
    adv.className = 'adv';
    adv.innerHTML = '<div class="adv-head"><div id="composer-summary" class="summary" role="status"></div>' +
      '<button type="button" id="adv-toggle" class="adv-toggle" aria-expanded="false">Advanced ▾</button></div>' +
      '<div class="tabs" role="tablist" aria-label="Advanced options" hidden></div><div class="adv-body"></div>';
    activity.after(adv);
    const tabs = adv.querySelector('.tabs');
    const body = adv.querySelector('.adv-body');
    const toggle = $('adv-toggle');

    const empty = document.createElement('div');
    empty.id = 'composer-empty';
    empty.className = 'composer-empty';
    empty.innerHTML = '<b>Your clips will appear here</b><span>Paste a YouTube, Twitch or Kick link above and press Make clips. Everything runs on this PC.</span>';
    const results = $('make-results');
    if (results) results.after(empty);

    // messages written to the status line are mirrored under the link box (the export bar is inside a tab now)
    const composerNote = document.createElement('div');
    composerNote.id = 'composer-note';
    composerNote.className = 'composer-note';
    composerNote.setAttribute('role', 'status');
    composerNote.hidden = true;
    let noteTimer = null;
    const statusLine = $('status');
    if (statusLine) new MutationObserver(() => {
      const t = (statusLine.textContent || '').trim();
      if (!t || /^Add a video to begin/i.test(t)) return;
      composerNote.textContent = t;
      composerNote.hidden = false;
      clearTimeout(noteTimer);
      noteTimer = setTimeout(() => { composerNote.hidden = true; }, 12000);
    }).observe(statusLine, { childList: true, characterData: true, subtree: true });

    // a small "add to queue" link under the link box
    const queueLink = document.createElement('button');
    queueLink.type = 'button';
    queueLink.className = 'linklike queue-add-link';
    queueLink.textContent = '＋ Add to queue instead (runs after the current job)';
    const row = importPanel.querySelector('.url-row');
    if (row) { row.after(queueLink); queueLink.after(composerNote); }
    queueLink.onclick = async () => {
      const url = ($('url') && $('url').value.trim()) || '';
      if (!url) { if (typeof status === 'function') status('Paste a video link first.'); return; }
      if ($('queue-urls') && $('queue-add')) {
        $('queue-urls').value = url;
        $('queue-add').click();
        setTimeout(() => { $('url').value = ''; refresh(); }, 600);
      }
    };

    const panes = {};
    groups.forEach(g => {
      const pane = document.createElement('div');
      pane.className = 'pane';
      pane.hidden = true;
      g.panels.filter(Boolean).forEach(p => pane.append(p));
      if (g.key === 'frame') { const bar = view.querySelector('.export-bar'); if (bar) pane.append(bar); }
      body.append(pane);
      panes[g.key] = pane;
      const tab = document.createElement('button');
      tab.type = 'button';
      tab.className = 'tab';
      tab.textContent = g.label;
      tab.setAttribute('role', 'tab');
      tab.onclick = () => open(open.current === g.key ? '' : g.key);
      tab.dataset.key = g.key;
      tabs.append(tab);
    });

    function open(key) {
      open.current = key;
      Object.entries(panes).forEach(([k, el]) => { el.hidden = k !== key; });
      tabs.querySelectorAll('.tab').forEach(t => { const on = t.dataset.key === key; t.classList.toggle('on', on); t.setAttribute('aria-selected', on); });
      adv.classList.toggle('opened', !!key);
      if (key) setAdvanced(true);
    }
    open.current = '';
    function setAdvanced(on) {
      tabs.hidden = !on;
      toggle.setAttribute('aria-expanded', on);
      toggle.textContent = on ? 'Advanced ▴' : 'Advanced ▾';
      if (!on) open('');
    }
    toggle.onclick = () => { if (tabs.hidden) { setAdvanced(true); open('options'); } else { setAdvanced(false); } };

    // one line that says what Make clips will do
    function pick(sel) { const el = document.querySelector(sel); return el ? el.textContent.trim() : ''; }
    function styleName() { const el = $('hook-style'); return el && el.value && window.HeadDraw && HeadDraw.lookName ? HeadDraw.lookName(el.value) : ''; }
    function summarize() {
      const num = id => ($(id) && $(id).value) || '';
      const select = id => ($(id) && $(id).selectedOptions && $(id).selectedOptions[0] ? $(id).selectedOptions[0].textContent.split('(')[0].trim() : '');
      const parts = [
        num('count') === '0' ? (Number(num('stories')) || 1) + (Number(num('stories')) === 1 ? ' story clip only' : ' story clips only') : (num('count') || '4') + ' clips',
        num('count') !== '0' && Number(num('stories')) > 0 ? '+ ' + Number(num('stories')) + (Number(num('stories')) === 1 ? ' story clip' : ' story clips') : '',
        (num('minlen') || '30') + '–' + (num('length') || '60') + ' s',
        select('srcq'),
        pick('[data-layout].active b') || 'auto layout',
        $('captions') && !$('captions').checked ? 'no captions' : (pick('.caption-choice.active b') || 'GTA Neon') + ' captions',
        select('hook-style') ? (styleName() || select('hook-style')) + ' heading' : '',
      ].filter(Boolean);
      $('composer-summary').innerHTML = '<span>' + parts.map(p => '<b>' + esc(p) + '</b>').join(' · ') + '</span> <button type="button" class="linklike" id="composer-change">Change</button>';
      $('composer-change').onclick = () => { setAdvanced(true); open('options'); };
    }
    // remember what the person chose last time, so nobody has to open Advanced twice
    const PREFS = 'neon-prefs';
    const PREF_IDS = ['srcq', 'count', 'stories', 'minlen', 'length', 'mode', 'language', 'aspect', 'resolution', 'accurate'];
    try {
      const saved = JSON.parse(localStorage.getItem(PREFS) || '{}');
      PREF_IDS.forEach(i => { if (saved[i] != null && $(i)) $(i).value = saved[i]; });
      if (saved.captions != null && $('captions')) $('captions').checked = !!saved.captions;
      if (saved.layout) { const b = document.querySelector('[data-layout="' + saved.layout + '"]'); if (b) b.click(); }
      if (saved.style) { const b = document.querySelector('.caption-choice[data-style="' + saved.style + '"]'); if (b) b.click(); }
    } catch (e) { /* first visit or blocked storage */ }
    function savePrefs() {
      try {
        const p = {};
        PREF_IDS.forEach(i => { if ($(i)) p[i] = $(i).value; });
        if ($('captions')) p.captions = $('captions').checked;
        const l = document.querySelector('[data-layout].active'); if (l) p.layout = l.dataset.layout;
        const s = document.querySelector('.caption-choice.active'); if (s) p.style = s.dataset.style;
        localStorage.setItem(PREFS, JSON.stringify(p));
      } catch (e) { /* ignore */ }
    }
    let timer = null;
    const later = () => { clearTimeout(timer); timer = setTimeout(() => { summarize(); savePrefs(); }, 120); };
    ['input', 'change', 'click'].forEach(ev => view.addEventListener(ev, later, true));
    summarize();

    // ---- Advanced, tidied: the Clip options tab holds only what is not already on the card, in four labelled groups. Clips,
    // Story clips and the speed mode are on the card (their fields stay in the page, hidden); the layout tiles and facecam
    // buttons live in Frame & layout; "Find highlights" (pick moments by hand) in Transcript & review.
    let tidyTries = 0;
    function tidyAdvanced() {
      const fmt = $('layouts') && $('layouts').closest('section.panel');
      if (!fmt || fmt.dataset.tidy) return;
      if ((!$('moment-profile') || !$('cam-auto')) && ++tidyTries < 12) { setTimeout(tidyAdvanced, 300); return; }      // added by other scripts a moment later
      fmt.dataset.tidy = '1';
      const lab = id => { const e = $(id); return e ? e.closest('label') : null; };
      const group = (title, hint, nodes) => {
        const g = document.createElement('div'); g.className = 'opt-group';
        g.innerHTML = '<h4>' + title + '</h4>' + (hint ? '<p class="opt-hint">' + hint + '</p>' : '') + '<div class="opt-fields"></div>';
        nodes.filter(Boolean).forEach(n => g.lastChild.append(n));
        return g;
      };
      const old = [...fmt.querySelectorAll(':scope > .controls')], analyze = $('analyze'), analyzeNote = analyze && analyze.nextElementSibling;
      const brief = fmt.querySelector('details.caption-brand');
      const grid = document.createElement('div'); grid.className = 'opt-grid';
      grid.append(
        group('Clip length', 'Shortest and longest a clip may be, in seconds.', [lab('minlen'), lab('length')]),
        group('What to look for', 'Which kind of moments, and anything you want the AI to focus on.', [lab('moment-profile'), brief]),
        group('Shape and quality', '', [lab('aspect'), lab('resolution'), lab('fps')]),
        group('Caption words', 'Where the caption text comes from.', [lab('accurate')]));
      // layout tiles, facecam buttons and the "find the facecam" tick: to Frame & layout
      const rest = [...fmt.children].filter(c => !c.classList.contains('section-head') && !old.includes(c));
      if (panes.frame && rest.length) {
        const lay = document.createElement('section'); lay.className = 'panel opt-layout';
        lay.innerHTML = '<div class="section-head"><h2>Layout</h2><span class="muted">Where the streamer and the game go</span></div>';
        rest.forEach(c => lay.append(c));
        panes.frame.prepend(lay);
      }
      // "Find highlights": the pick-by-hand flow, beside the transcript tools
      if (panes.search && analyze) {
        const hand = wrap('Pick moments by hand', 'lists the candidates so you can review each one before making clips', [analyze]);
        hand.classList.add('opt-hand');
        if (analyzeNote && analyzeNote.classList.contains('muted')) analyzeNote.remove();
        panes.search.prepend(hand);
      }
      old.forEach(c => { c.hidden = true; });            // what is left there (speed mode, Clips, Story clips) is on the card
      fmt.append(grid);
      const h2 = fmt.querySelector('.section-head h2'); if (h2) h2.textContent = 'Clip options';
      if (panes.options) {
        panes.options.prepend(fmt);
        const less = document.createElement('p'); less.className = 'opt-less'; less.textContent = 'Less common';
        fmt.after(less);
      }
    }
    setTimeout(tidyAdvanced, 0);

    // The other tabs, the same way: named sections, the rarely used ones closed.
    // sec(): a section inside a panel. wrap(): a whole collapsed row (the look of the queue and Cloud AI rows).
    function sec(title, hint, nodes, isOpen) {
      const d = document.createElement('details'); d.className = 'opt-sec'; d.open = !!isOpen;
      d.innerHTML = '<summary><b>' + title + '</b>' + (hint ? '<span>' + hint + '</span>' : '') + '</summary><div class="opt-sec-body"></div>';
      nodes.filter(Boolean).forEach(n => d.lastChild.append(n));
      return d;
    }
    function wrap(title, hint, nodes, isOpen) {
      const d = document.createElement('details'); d.className = 'panel opt-wrap'; d.open = !!isOpen;
      d.innerHTML = '<summary><b>' + title + '</b>' + (hint ? ' <span class="muted">\u00b7 ' + hint + '</span>' : '') + '</summary>';
      nodes.filter(Boolean).forEach(n => d.append(n));
      return d;
    }
    let tidyMore = 0;
    function tidyTabs() {
      const cap = $('cl-block') && $('cl-block').closest('section.panel'), sp = $('style-panel');
      if ((!cap || !sp || !$('fr-row') || !$('hd-in')) && ++tidyMore < 14) { setTimeout(tidyTabs, 300); return; }     // parts are added by other scripts
      // Captions & heading
      if (cap && !cap.dataset.tidy) {
        cap.dataset.tidy = '1';
        const kids = [...cap.children], head = cap.querySelector(':scope > .section-head'), styles = cap.querySelector(':scope > .caption-styles');
        const look = $('cl-block'), copy = cap.querySelector(':scope > .copy-grid'), post = $('post-caption') && $('post-caption').closest('section.panel > label');
        const timing = kids.filter(k => ![head, styles, look, copy, post].includes(k));
        cap.append(
          sec('Caption look', 'Pick a preset, then change any part of it.', [look], true),
          sec('Opening heading', 'The line shown at the start of the clip, and how it looks.', [copy], true),
          sec('All base caption styles', 'The built-in styles the presets start from.', [styles], false),
          sec('Language, timing and subtitle files', 'Spoken language, word animation, import or paste subtitles, shift the timing.', timing, false),
          sec('Post text', 'The text that goes out with the clip.', [post], false));
        const h2 = head && head.querySelector('h2'); if (h2) h2.textContent = 'Captions & heading';
      }
      // Style extras
      if (sp && !sp.dataset.tidy) {
        sp.dataset.tidy = '1';
        const row = id => { const e = $(id); return e ? e.closest('#style-panel > .controls') : null; };
        const note = sp.querySelector(':scope > .import-note'), noteWith = note && note.previousElementSibling;
        const reset = row('st-reset'), parts = [
          ['Template', 'A ready-made look around the clip.', row('st-template')],
          ['Background card', 'Colour or blur behind the clip, with padding and round corners.', row('st-bg-mode')],
          ['Watermark', 'Your logo on every clip.', row('st-wm-file')],
          ['Credit and outro', 'A credit line and an ending card.', row('st-credit')],
          ['Music (your own file)', 'A track under the clip. Hype edit picks its own music.', row('st-music-file')],
          ['Facecam frame', 'A border around the facecam.', $('fr-row')]];
        parts.forEach(([title, hint, node]) => { if (node) sp.append(sec(title, hint, [node, noteWith === node ? note : null], false)); });
        if (note && note.parentElement === sp) sp.append(note);
        if (reset) sp.append(reset);
        const h2 = sp.querySelector('.section-head h2'); if (h2) h2.textContent = 'Style extras';
      }
      // Transcript & review: the transcript search as a collapsed row like the two beside it
      const tr = $('tr-query') && $('tr-query').closest('section.panel');
      if (tr && !tr.dataset.tidy && panes.search) {
        tr.dataset.tidy = '1';
        const h2 = tr.querySelector(':scope > h2'), box = wrap(h2 ? h2.textContent.trim() : 'Find a passage in the transcript', 'search the whole talk and jump to a moment', []);
        tr.before(box); box.append(tr); if (h2) h2.hidden = true;
      }
      // Streams & tools: Live clipping as a collapsed row too (opened while a live session runs)
      const live = $('live-panel');
      if (live && !live.dataset.tidy) {
        live.dataset.tidy = '1';
        const box = wrap('\u26a1 Live clipping', 'clip a stream while it is live', []), liveBox = $('live-box');
        live.before(box); box.append(live);
        const lh = live.querySelector(':scope > .section-head'); if (lh) lh.hidden = true;
        const sync = () => { if (liveBox && !liveBox.hidden) box.open = true; };
        sync(); if (liveBox) new MutationObserver(sync).observe(liveBox, { attributes: true, attributeFilter: ['hidden'] });
      }
    }
    setTimeout(tidyTabs, 200);

    // ---- What Make clips makes, right on the card: how many clips, how many story clips, Hype edit on or off.
    // The same fields as Advanced and the right-hand bar; this row only makes them easy to find.
    const opts = document.createElement('div');
    opts.id = 'make-options'; opts.className = 'mk-opts';
    const setField = (id, value) => { const el = $(id); if (!el) return; el.value = String(value); el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); };
    const hypeOn = () => !!($('hy-on') && $('hy-on').value === 'true');
    const chip = (attr, label, on, title) => '<button type="button" class="mk-chip' + (on ? ' on' : '') + '" ' + attr + ' aria-pressed="' + !!on + '"' + (title ? ' title="' + esc(title) + '"' : '') + '>' + label + '</button>';
    let optsKey = '';
    function drawOptions() {
      const raw = ($('count') || {}).value, n = raw === '' || raw == null || isNaN(Number(raw)) ? 4 : Number(raw), st = Number(($('stories') || {}).value) || 0, hy = hypeOn();
      const key = n + '|' + st + '|' + hy;
      if (key === optsKey) return;
      optsKey = key;
      const counts = [0, 2, 4, 6, 8, 12].includes(n) ? [0, 2, 4, 6, 8, 12] : [0, 2, 4, 6, 8, 12].concat(n).sort((x, y) => x - y);
      opts.innerHTML =
        '<div class="mk-opt"><b>Clips</b><div class="mk-row">' + counts.map(v => chip('data-mkn="' + v + '"', v === 0 ? 'None' : v, v === n)).join('') + '</div><small>' + (n === 0 ? (st ? 'Story clips only.' : 'Pick some clips or a story clip.') : 'The best single moments.') + '</small></div>' +
        '<div class="mk-opt"><b>Story clips</b><div class="mk-row">' + [0, 1, 2, 3].map(v => chip('data-mkst="' + v + '"' + (v === 0 && n === 0 ? ' disabled title="With no normal clips, make at least one story clip"' : ''), v === 0 ? 'None' : v, v === st)).join('') + '</div><small>Moments from across the stream cut into one story under a minute.</small></div>' +
        '<div class="mk-opt"><b>Hype edit</b><div class="mk-row">' + chip('data-mkhy="off"', 'Off', !hy) + chip('data-mkhy="on"', 'On', hy) + '</div><small>Zooms, shakes, sounds, music and Hype captions on every clip.</small></div>';
    }
    opts.addEventListener('click', e => {
      const t = e.target; let b;
      if ((b = t.closest('[data-mkn]'))) { setField('count', b.dataset.mkn); if (b.dataset.mkn === '0' && !(Number(($('stories') || {}).value) > 0)) setField('stories', 1); }   // none: at least one story
      else if ((b = t.closest('[data-mkst]'))) setField('stories', b.dataset.mkst);
      else if ((b = t.closest('[data-mkhy]'))) {
        if ((b.dataset.mkhy === 'on') !== hypeOn() && window.HypeFields && HypeFields.rbEvent) HypeFields.rbEvent({ closest: sel => (sel === '[data-hyrb]' ? { dataset: { hyrb: 'on' } } : null) });   // 'on' toggles it
      } else return;
      drawOptions(); later();
    });
    function placeOptions() {
      const anchor = $('mode-tiles') || document.querySelector('.make-row') || ($('make') && $('make').closest('.url-row'));
      if (anchor && opts.previousElementSibling !== anchor) anchor.after(opts);
      return !!$('mode-tiles');
    }
    drawOptions(); placeOptions();
    let tries = 0;
    const settle = setInterval(() => { if (placeOptions() || ++tries > 40) clearInterval(settle); }, 250);    // the mode tiles are added a moment later
    setInterval(drawOptions, 700);        // the right-hand bar or Advanced changed a value

    // preview frames arrived: show the frame tab so the facecam and gameplay boxes can be drawn
    const frames = $('frames');
    if (frames) new MutationObserver(() => { if (frames.children.length && !open.current) open('frame'); }).observe(frames, { childList: true });
    // YouTube bot check: show the login helper
    const note = $('link-status');
    if (note) new MutationObserver(() => { if (/bot check|not a bot/i.test(note.textContent || '')) { open('options'); const d = $('yt-login'); if (d) { d.open = true; d.scrollIntoView({ block: 'center' }); } } })
      .observe(note, { childList: true, characterData: true, subtree: true });
    const saved = $('saved-edit');
    // editing a saved clip needs the player and the frame area (inside the Frame tab), so open that tab and bring it into view
    if (saved) new MutationObserver(() => {
      if (saved.hidden) return;
      open('frame');
      const target = $('source') || saved;
      setTimeout(() => (target.closest('.pane') || saved).scrollIntoView({ behavior: 'smooth', block: 'start' }), 120);
    }).observe(saved, { attributes: true, attributeFilter: ['hidden'] });

    // score ring on every result card
    const grid = $('make-grid');
    function ring(card) {
      if (card.dataset.ring) return;
      const viral = card.querySelector('.viral b');
      const m = viral && viral.textContent.match(/(\d+)/);
      if (!m) return;
      card.dataset.ring = '1';
      const n = Math.max(0, Math.min(100, parseInt(m[1], 10)));
      const el = document.createElement('div');
      el.className = 'ring';
      el.style.setProperty('--p', n);
      el.title = 'Viral score ' + n + ' (a heuristic: loudness, shouting, what is said, on-screen action and a local AI read)';
      el.innerHTML = '<span>' + n + '</span>';
      card.prepend(el);
    }
    if (grid) {
      new MutationObserver(() => grid.querySelectorAll('.mk').forEach(ring)).observe(grid, { childList: true, subtree: true });
      grid.querySelectorAll('.mk').forEach(ring);
    }

    // ---- Activity polling: running jobs from /runtime, the persistent queue from /queue
    const nice = u => { try { const x = new URL(u); return x.hostname.replace('www.', '') + (x.searchParams.get('v') ? ' · ' + x.searchParams.get('v') : x.pathname.length > 1 ? x.pathname.slice(0, 24) : ''); } catch (e) { return u; } };
    const progressCache = {};
    async function progressOf(id) {
      try {
        const r = await fetch('/make/' + id);
        if (r.ok) { const j = await r.json(); progressCache[id] = { p: j.progress, phase: j.phase, title: j.title || '', show: true }; }
        else { const r2 = await fetch('/status/' + id); if (r2.ok) { const j = await r2.json(); progressCache[id] = { p: j.progress, title: j.title || '', show: !!j.url }; } }
      } catch (e) { /* ignore */ }
      return progressCache[id] || {};
    }
    async function refresh() {
      if (document.hidden) return;
      let runtime = { active: [] };
      let queue = { jobs: [], paused: false };
      try { runtime = await (await fetch('/runtime')).json(); } catch (e) { return; }
      try { queue = await (await fetch('/queue')).json(); } catch (e) { /* queue is PC only */ }
      const items = [];
      const queuedChild = new Set((queue.jobs || []).map(j => j.child).filter(Boolean));
      for (const a of runtime.active || []) {
        if (queuedChild.has(a.id)) continue;
        const pr = await progressOf(a.id);
        if (pr.show === false) continue;          // an internal render step of a bigger job
        items.push({ kind: 'run', title: pr.title || 'Clip job ' + a.id.slice(0, 6), stage: a.stage || a.status, p: pr.p, phase: pr.phase, id: a.id });
      }
      for (const j of queue.jobs || []) {
        const url = (j.payload && (j.payload.url || j.payload.id)) || 'Saved clip';
        if (j.status === 'running') {
          const pr = j.child ? await progressOf(j.child) : {};
          items.push({ kind: 'run', title: nice(url), stage: (j.result && j.result.stage) || 'Running', p: pr.p, phase: pr.phase, id: j.id, queued: true });
        } else if (j.status === 'queued') {
          items.push({ kind: 'wait', title: nice(url), stage: j.not_before > Date.now() / 1000 ? 'Scheduled' : 'Waiting for its turn', id: j.id });
        } else if (['error', 'interrupted'].includes(j.status) && Date.now() / 1000 - (j.updated || 0) < 3 * 3600) {
          items.push({ kind: 'bad', title: nice(url), stage: (j.result && j.result.error) || 'Stopped', id: j.id });
        }
      }
      activity.hidden = !items.length;
      if (!items.length) return;
      const running = items.filter(i => i.kind === 'run').length;
      const waiting = items.filter(i => i.kind === 'wait').length;
      $('activity-title').textContent = 'Activity';
      $('activity-sub').textContent = [running ? running + ' running' : '', waiting ? waiting + ' waiting' : '', queue.paused ? 'queue paused' : ''].filter(Boolean).join(' · ');
      $('activity-list').innerHTML = items.map(i => {
        const pct = typeof i.p === 'number' ? Math.max(3, Math.round(i.p * 100)) : null;
        const chip = i.kind === 'run' ? 'Running' : i.kind === 'wait' ? 'Waiting' : 'Needs retry';
        const bar = i.kind === 'run' ? '<div class="abar"><i style="width:' + (pct == null ? 35 : pct) + '%"' + (pct == null ? ' class="indet"' : '') + '></i></div>' : '';
        const action = i.kind === 'wait' ? '<button type="button" class="mini-btn" data-act="cancel" data-id="' + esc(i.id) + '">Cancel</button>'
          : i.kind === 'bad' ? '<button type="button" class="mini-btn" data-act="retry" data-id="' + esc(i.id) + '">Retry</button>' : '';
        return '<div class="arow ' + i.kind + '"><span class="achip">' + chip + '</span><div class="atext"><b>' + esc(i.title) + '</b><small>' + esc(String(i.stage).slice(0, 140)) + (pct != null && i.kind === 'run' ? ' · ' + pct + '%' : '') + '</small>' + bar + makeStepsMarkup(i.phase) + '</div>' + action + '</div>';
      }).join('');
    }
    $('activity-list').addEventListener('click', async e => {
      const b = e.target.closest('button[data-act]');
      if (!b) return;
      b.disabled = true;
      try { await fetch('/queue/' + b.dataset.id + '/' + b.dataset.act, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }); } catch (err) { /* ignore */ }
      refresh();
    });
    refresh();
    setInterval(refresh, 3000);
  }
  if (document.readyState === 'complete') setTimeout(init, 200);
  else window.addEventListener('load', () => setTimeout(init, 200));
})();
