// Studio: make ONE video out of several clips (compilations, top-5s, recaps). The Editor stays the place to fine-tune one clip.
// Layout: clips & sources (left) · 9:16 preview with a trim bar (middle) · settings of the selected piece (right) · timeline strip (bottom).
// Server side (unchanged): /studio/render, /studio/plan, /studio/stock, /studio/source, /upload, /upload-asset (timeline.py, studio_plans.py).
// Drafts: 💾 Save draft stores the timeline in Clipynator (data/studio_drafts); after that every change autosaves to it.
// The work in progress is also kept in the browser, so even an unsaved timeline survives a reload.
(function () {
  const $ = id => document.getElementById(id);
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const KEY = 'neon-timeline-draft-v1', SRC_KEY = 'neon-studio-sources-v1', TITLE_KEY = 'neon-studio-title';
  const say = (t, kind) => (window.toast ? window.toast(t, kind) : null);
  const fmt = s => { s = Math.max(0, s || 0); const m = Math.floor(s / 60); return m + ':' + (s % 60).toFixed(1).padStart(4, '0'); };
  const load = (k, d) => { try { const v = JSON.parse(localStorage.getItem(k)); return v == null ? d : v; } catch (e) { return d; } };
  const keep = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* full or blocked */ } };

  const DRAFT_KEY = 'neon-studio-draft-id';
  let draftId = localStorage.getItem(DRAFT_KEY) || null, savedAt = 0, dirty = false, saveTimer = null;
  let rows = load(KEY, []), sel = 0, undo = [], redo = [], clips = [], extra = load(SRC_KEY, []), music = null, musicName = '', tab = 'clips', playAll = false, built = false;
  if (!Array.isArray(rows)) rows = [];

  // ---------- state changes (all go through here: undo, save, redraw)
  function change(next, index) {
    undo.push(JSON.stringify(rows)); if (undo.length > 80) undo.shift(); redo = [];
    rows = next; sel = Math.max(0, Math.min(index == null ? sel : index, rows.length - 1));
    keep(KEY, rows); drawAll(); touched();
  }
  const patch = (values, quiet) => { if (!rows[sel]) return; change(rows.map((r, i) => i === sel ? { ...r, ...values } : r)); if (!quiet) say('✓ ' + quietLabel(values)); };
  const quietLabel = v => Object.entries(v).map(([k, x]) => ({ center: 'Framing', zoom: 'Zoom ' + Number(x).toFixed(2) + '×', speed: 'Speed ' + x + '×', freeze: 'Freeze ' + x + ' s', cue: x ? 'Sound cue on' : 'Sound cue off', broll: x ? 'B-roll on' : 'B-roll off', start: 'Start ' + fmt(x), end: 'End ' + fmt(x) }[k] || k)).join(' · ');
  const length = r => (r.end - r.start) / (r.speed || 1) + (r.freeze || 0);
  const total = () => rows.reduce((a, r) => a + length(r), 0);
  const nameOf = id => (clips.find(c => c.id === id) || {}).title || (extra.find(s => s.id === id) || {}).label || 'Source';

  // ---------- page
  function build() {
    if (built) return; built = true;
    const nav = document.createElement('button');
    nav.type = 'button'; nav.className = 'nav'; nav.id = 'nav-studio';
    nav.innerHTML = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 15h18M8 15v4M14 15v4"/></svg>Studio';
    const after = $('nav-clip-editor') || document.querySelector('[data-view=library]');
    after.after(nav);
    const s = document.createElement('section');
    s.id = 'studio-view'; s.hidden = true;
    $('library-view').after(s);
    s.innerHTML =
      '<header class="sd-head"><div><h1>Studio</h1><p class="muted">Join several clips into one video: compilations, top 5s, recaps. To fine-tune a single clip, use the Editor.</p></div>' +
      '<div class="sd-head-actions"><div class="sd-draftbar"><button type="button" class="mini-btn" data-sd="drafts">📂 Drafts</button>' +
      '<button type="button" class="mini-btn" data-sd="new">＋ New</button><button type="button" class="mini-btn" data-sd="save" title="Save draft (Ctrl+S)">💾 Save draft</button>' +
      '<span class="sd-saved muted" id="sd-saved">Not saved yet</span></div>' +
      '<input id="sd-title" maxlength="150" aria-label="Video title" placeholder="Title of the video">' +
      '<button type="button" class="mini-btn" data-sd="undo" title="Undo (Ctrl+Z)">↶</button><button type="button" class="mini-btn" data-sd="redo" title="Redo (Ctrl+Y)">↷</button>' +
      '<button type="button" class="mini-btn" data-sd="parts" title="One video per piece">Export pieces</button><button type="button" class="primary" data-sd="render">🎬 Render video</button></div></header>' +
      '<div class="sd-grid">' +
      '<aside class="sd-panel sd-lib"><div class="sd-tabs"><button type="button" data-sdtab="clips">My clips</button><button type="button" data-sdtab="sources">Other footage</button></div><div id="sd-libbody"></div></aside>' +
      '<div class="sd-panel sd-center"><div class="sd-monitor" id="sd-monitor"><video id="sd-player" playsinline></video><video id="sd-overlay" playsinline muted hidden></video>' +
      '<div class="sd-empty" id="sd-empty"><b>Add clips to start</b><span>Pick clips on the left with <b>+</b>. They line up in the timeline below.</span></div></div>' +
      '<div class="sd-transport"><button type="button" class="mini-btn" data-sd="play" id="sd-play">▶ Play piece</button><button type="button" class="mini-btn" data-sd="playall" id="sd-playall">▶▶ Play all</button>' +
      '<span class="muted" id="sd-clock">0:00.0</span><button type="button" class="mini-btn" data-sd="split" title="Split this piece at the playhead (S)">✂ Split here</button></div>' +
      '<div class="sd-trim" id="sd-trim" title="Drag the ends to trim; click to move the playhead"><div class="sd-range" id="sd-range"><i data-h="start"></i><i data-h="end"></i></div><div class="sd-head-line" id="sd-playhead"></div></div>' +
      '<div class="sd-trim-labels"><button type="button" class="mt-link" data-sd="in">⇤ Start here</button><span class="muted" id="sd-trimtext"></span><button type="button" class="mt-link" data-sd="out">End here ⇥</button></div></div>' +
      '<aside class="sd-panel sd-inspect" id="sd-inspect"></aside></div>' +
      '<div class="sd-panel sd-timeline"><div class="sd-tl-head"><b>Timeline</b><span class="muted" id="sd-total"></span><span class="muted sd-hint">Drag pieces to reorder · click to select</span></div><div class="sd-strip" id="sd-strip"></div></div>' +
      '<div class="sd-panel sd-more"><details><summary>🎵 Music bed <span class="muted" id="sd-music-state">none</span></summary><p class="muted">Plays under the whole video and gets quieter while someone talks.</p>' +
      '<div class="kd-row"><label class="mini-btn sd-file">Choose music…<input type="file" id="sd-music" accept="audio/*" hidden></label><button type="button" class="mini-btn" data-sd="nomusic">Remove music</button></div></details>' +
      '<details><summary>🤖 AI helper <span class="muted">for the selected piece</span></summary><p class="muted">Uses your AI key on the selected piece\'s transcript and replaces the piece with the cuts it suggests (Undo brings it back).</p>' +
      '<div class="kd-row"><select id="sd-mode"><option value="filler">Remove um / uh</option><option value="beats">Keep the best dialogue beats</option><option value="edit">Edit by instruction</option><option value="topic">Only what is about a topic</option><option value="recap">Recap</option><option value="trailer">Trailer (3 best bits)</option><option value="series">Numbered series</option><option value="speaker">Follow the speaker (visual)</option></select>' +
      '<input id="sd-prompt" maxlength="600" placeholder="Instruction or topic (for instruction / topic)"><button type="button" class="mini-btn" data-sd="transcript">Prepare transcript</button><button type="button" class="primary" data-sd="plan">Run on selected piece</button></div></details></div>' +
      '<div id="sd-results"></div>';
    $('sd-title').value = localStorage.getItem(TITLE_KEY) || 'Compilation';
    $('sd-title').oninput = () => { try { localStorage.setItem(TITLE_KEY, $('sd-title').value); } catch (e) { /* ignore */ } touched(); };
    nav.addEventListener('click', show);
    // any other page hides Studio (app.js / editor.js only know their own views)
    document.addEventListener('click', e => { const n = e.target.closest('.nav'); if (n && n !== nav) { s.hidden = true; nav.classList.remove('active'); pause(); } }, true);
    s.addEventListener('click', onClick);
    s.addEventListener('input', onInput);
    s.addEventListener('change', onChange);
    wirePlayer(); wireTrim(); wireDrag();
    document.addEventListener('keydown', e => {
      if (!s.hidden && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); saveDraft(); return; }
      if (s.hidden || e.target.closest('input,textarea,select')) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); saveDraft(); return; }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); doUndo(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') { e.preventDefault(); doRedo(); }
      else if (e.key === ' ') { e.preventDefault(); togglePlay(); }
      else if (e.key.toLowerCase() === 's') split();
      else if (e.key === 'Delete' && rows[sel]) removePiece(sel);
    });
  }

  async function show() {
    document.querySelectorAll('.nav').forEach(n => n.classList.toggle('active', n.id === 'nav-studio'));
    ['editor-view', 'library-view', 'youtube-view', 'creators-view', 'people-view', 'clip-editor-view'].forEach(v => { const el = $(v); if (el) el.hidden = true; });
    $('studio-view').hidden = false;
    await loadClips();
    drawAll(); savedText();
  }

  async function loadClips() {
    try { const l = await request('/library'); clips = (l.clips || l).filter(c => !c.error); } catch (e) { clips = []; }
  }

  // ---------- drawing
  function drawAll() { drawLib(); drawStrip(); drawInspector(); preview(); drawTrim(); drawButtons(); }

  function drawButtons() {
    const s = $('studio-view'); if (!s) return;
    s.querySelector('[data-sd=undo]').disabled = !undo.length; s.querySelector('[data-sd=redo]').disabled = !redo.length;
    s.querySelector('[data-sd=render]').disabled = s.querySelector('[data-sd=parts]').disabled = !rows.length;
    $('sd-empty').hidden = !!rows.length;
    $('sd-total').textContent = rows.length ? rows.length + ' piece' + (rows.length === 1 ? '' : 's') + ' · ' + fmt(total()) + ' total' : 'empty';
  }

  function drawLib() {
    const body = $('sd-libbody'); if (!body) return;
    document.querySelectorAll('[data-sdtab]').forEach(b => b.classList.toggle('on', b.dataset.sdtab === tab));
    const used = new Set(rows.map(r => r.id));
    if (tab === 'clips') {
      body.innerHTML = clips.length ? '<div class="sd-cards">' + clips.map(c => '<div class="sd-card' + (used.has(c.id) ? ' used' : '') + '" data-add="' + esc(c.id) + '" title="Add to the timeline">' +
        '<video src="/media/' + esc(c.id) + '#t=1" preload="metadata" muted></video><div><b>' + esc(c.title || 'Clip') + '</b><small>' + fmt((c.meta || {}).duration) + (used.has(c.id) ? ' · in timeline' : '') + '</small></div>' +
        '<button type="button" class="sd-plus" data-add="' + esc(c.id) + '" aria-label="Add to timeline">+</button></div>').join('') + '</div>'
        : '<p class="muted">No clips yet. Make some on Create clips first.</p>';
    } else {
      body.innerHTML = '<p class="muted">Footage that is not one of your clips: your own video files, or free stock video from Pexels. Use it as a piece, or as B-roll over a piece.</p>' +
        '<label class="mini-btn sd-file">⬆ Add a video file…<input type="file" id="sd-file" accept="video/*" hidden></label>' +
        '<div class="kd-row sd-stock"><input id="sd-stockq" placeholder="Search free stock video (Pexels)" maxlength="120"><button type="button" class="mini-btn" data-sd="stock">Search</button></div><div id="sd-stockres"></div>' +
        (extra.length ? '<div class="sd-cards">' + extra.map(c => '<div class="sd-card" data-add="' + esc(c.id) + '"><video src="/media/' + esc(c.id) + '#t=1" preload="metadata" muted></video><div><b>' + esc(c.label) + '</b><small>' + fmt(c.duration) + '</small></div>' +
          '<button type="button" class="sd-plus" data-add="' + esc(c.id) + '" aria-label="Add to timeline">+</button></div>').join('') + '</div>' : '');
    }
  }

  function drawStrip() {
    const host = $('sd-strip'); if (!host) return;
    const t = Math.max(1, total());
    host.innerHTML = rows.map((r, i) => {
      const w = Math.max(110, Math.min(360, 900 * length(r) / t));
      const tags = [(r.speed || 1) !== 1 ? r.speed + '×' : '', r.zoom > 1 ? '🔍' : '', r.freeze ? '❄' : '', r.cue ? '🔔' : '', r.broll ? '🎞' : ''].filter(Boolean).join(' ');
      return '<div class="sd-piece' + (i === sel ? ' on' : '') + '" draggable="true" data-i="' + i + '" style="width:' + w + 'px">' +
        '<video src="/media/' + esc(r.id) + '#t=' + (r.start + .1).toFixed(2) + '" preload="metadata" muted></video>' +
        '<span class="sd-n">' + (i + 1) + '</span><b>' + esc(r.label || nameOf(r.id)) + '</b><small>' + fmt(length(r)) + (tags ? ' · ' + tags : '') + '</small></div>';
    }).join('') + '<div class="sd-piece sd-add-more" data-sd="tab-clips">+ Add clips</div>';
  }

  function drawInspector() {
    const box = $('sd-inspect'); if (!box) return;
    const r = rows[sel];
    if (!r) { box.innerHTML = '<h3>Piece</h3><p class="muted">Select a piece in the timeline to trim it, frame it, change its speed or put B-roll over it.</p>'; return; }
    const sources = [...clips.map(c => [c.id, c.title]), ...extra.map(s => [s.id, s.label])].filter(([id]) => id !== r.id);
    const chips = (name, list, cur) => '<div class="sd-chips">' + list.map(([v, l]) => '<button type="button" class="ed-chip' + (String(cur) === String(v) ? ' on' : '') + '" data-set="' + name + '" data-v="' + v + '">' + l + '</button>').join('') + '</div>';
    box.innerHTML = '<h3>Piece ' + (sel + 1) + ' <span class="muted">of ' + rows.length + '</span></h3><p class="sd-src">' + esc(r.label || nameOf(r.id)) + '</p>' +
      '<label class="sd-slider">Framing <span>' + (Math.abs((r.center ?? .5) - .5) < .02 ? 'centre' : (r.center < .5 ? 'more left' : 'more right')) + '</span><input type="range" min="0" max="1" step="0.01" value="' + (r.center ?? .5) + '" data-slide="center"></label>' +
      '<label class="sd-slider">Zoom <span>' + (r.zoom || 1).toFixed(2) + '×</span><input type="range" min="1" max="2" step="0.01" value="' + (r.zoom || 1) + '" data-slide="zoom"></label>' +
      '<h4>Speed</h4>' + chips('speed', [[0.5, '0.5×'], [0.75, '0.75×'], [1, '1×'], [1.25, '1.25×'], [1.5, '1.5×'], [2, '2×']], r.speed || 1) +
      '<h4>Freeze the last frame</h4>' + chips('freeze', [[0, 'Off'], [0.5, '0.5 s'], [1, '1 s'], [2, '2 s'], [3, '3 s']], r.freeze || 0) +
      '<h4>Extras</h4><label class="sd-toggle"><input type="checkbox" data-tog="cue"' + (r.cue ? ' checked' : '') + '> 🔔 Sound cue at the start</label>' +
      '<label class="sd-field">🎞 B-roll over this piece <small class="muted">(its picture, this piece\'s sound)</small><select data-broll><option value="">None</option>' +
      sources.map(([id, t]) => '<option value="' + esc(id) + '"' + (r.broll === id ? ' selected' : '') + '>' + esc(t) + '</option>').join('') + '</select></label>' +
      '<div class="sd-piece-actions"><button type="button" class="mini-btn" data-sd="dup">⧉ Duplicate</button><button type="button" class="mini-btn" data-sd="left">◀ Earlier</button><button type="button" class="mini-btn" data-sd="right">Later ▶</button>' +
      '<button type="button" class="mini-btn sd-danger" data-sd="remove">🗑 Remove</button></div>';
  }

  // ---------- preview player
  const player = () => $('sd-player'), overlay = () => $('sd-overlay');
  let shownKey = null;
  function frame(video, r) {
    const mon = $('sd-monitor'); if (!video.videoWidth || !mon.clientWidth) return;
    const W = mon.clientWidth, H = mon.clientHeight, sc = Math.max(W / video.videoWidth, H / video.videoHeight) * (r.zoom || 1);
    const w = video.videoWidth * sc, h = video.videoHeight * sc;
    Object.assign(video.style, { width: w + 'px', height: h + 'px', top: (H - h) / 2 + 'px', left: -Math.max(0, Math.min(w - W, w * (r.center ?? .5) - W / 2)) + 'px' });
  }
  function preview() {
    const r = rows[sel], p = player(), o = overlay(); if (!p) return;
    if (!r) { p.removeAttribute('src'); p.load(); o.hidden = true; shownKey = null; return; }
    const key = r.id + '|' + (r.broll || '');
    if (shownKey !== key) {
      shownKey = key;
      if (p.getAttribute('src') !== '/media/' + r.id) p.src = '/media/' + r.id;
      o.hidden = !r.broll; o.muted = true;
      if (r.broll && o.getAttribute('src') !== '/media/' + r.broll) o.src = '/media/' + r.broll;
    }
    if (p.readyState >= 1 && (p.currentTime < r.start - .05 || p.currentTime > r.end + .05)) p.currentTime = r.start;
    frame(p, r); if (r.broll) frame(o, r);
  }
  function pause() { const p = player(); if (p) { p.pause(); overlay().pause(); } playAll = false; drawPlay(); }
  function drawPlay() {
    const p = player(); if (!p) return;
    $('sd-play').textContent = !p.paused && !playAll ? '❚❚ Pause' : '▶ Play piece';
    $('sd-playall').textContent = playAll ? '❚❚ Stop' : '▶▶ Play all';
  }
  async function togglePlay(all) {
    const r = rows[sel], p = player(); if (!r) return;
    if (!p.paused) { pause(); return; }
    playAll = !!all;
    if (p.currentTime >= r.end - .05 || p.currentTime < r.start) p.currentTime = r.start;
    p.playbackRate = r.speed || 1;
    try { await p.play(); if (r.broll) { overlay().loop = true; await overlay().play(); } } catch (e) { say('✗ ' + e.message, 'err'); }
    drawPlay();
  }
  function wirePlayer() {
    const p = player();
    p.onloadedmetadata = () => { const r = rows[sel]; if (r) { p.currentTime = r.start; frame(p, r); } drawTrim(); };
    overlay().onloadedmetadata = () => { const r = rows[sel]; if (r) frame(overlay(), r); };
    p.ontimeupdate = () => {
      const r = rows[sel]; if (!r) return;
      $('sd-clock').textContent = fmt(p.currentTime - r.start) + ' / ' + fmt(r.end - r.start);
      drawPlayhead();
      if (!p.paused && p.currentTime >= r.end) {
        if (playAll && sel < rows.length - 1) { sel++; shownKey = null; drawStrip(); drawInspector(); preview(); drawTrim(); setTimeout(() => togglePlay(true), 120); p.pause(); }
        else { pause(); p.currentTime = r.end; }
      }
    };
    p.onpause = p.onplay = drawPlay;
    new ResizeObserver(() => { const r = rows[sel]; if (r) { frame(p, r); if (r.broll) frame(overlay(), r); } }).observe($('sd-monitor'));
  }

  // ---------- trim bar: the whole source, the kept part highlighted, drag its ends
  const srcDur = () => { const p = player(); return p && isFinite(p.duration) && p.duration ? p.duration : (rows[sel] ? rows[sel].end : 1); };
  function drawTrim() {
    const r = rows[sel], range = $('sd-range'); if (!range) return;
    $('sd-trim').classList.toggle('off', !r);
    if (!r) { $('sd-trimtext').textContent = ''; return; }
    const d = srcDur();
    range.style.left = (100 * r.start / d) + '%'; range.style.width = (100 * (r.end - r.start) / d) + '%';
    $('sd-trimtext').textContent = 'keeps ' + fmt(r.start) + ' → ' + fmt(r.end) + ' (' + fmt(r.end - r.start) + ')';
    drawPlayhead();
  }
  function drawPlayhead() { const p = player(), h = $('sd-playhead'); if (p && h) h.style.left = (100 * (p.currentTime || 0) / srcDur()) + '%'; }
  function wireTrim() {
    const bar = $('sd-trim'); let drag = null;
    const at = e => { const b = bar.getBoundingClientRect(); return Math.max(0, Math.min(1, (e.clientX - b.left) / b.width)) * srcDur(); };
    bar.addEventListener('pointerdown', e => {
      const r = rows[sel]; if (!r) return;
      const h = e.target.closest('[data-h]');
      if (h) { drag = { which: h.dataset.h, before: JSON.stringify(rows) }; bar.setPointerCapture(e.pointerId); e.preventDefault(); return; }
      player().currentTime = at(e); drawPlayhead();
    });
    bar.addEventListener('pointermove', e => {
      if (!drag) return; const r = rows[sel], t = at(e);
      if (drag.which === 'start') r.start = Math.min(t, r.end - .2); else r.end = Math.max(t, r.start + .2);
      player().currentTime = drag.which === 'start' ? r.start : r.end; drawTrim();
    });
    bar.addEventListener('pointerup', () => {
      if (!drag) return; const r = rows[sel];
      undo.push(drag.before); redo = []; drag = null;
      r.start = +r.start.toFixed(2); r.end = +r.end.toFixed(2);
      keep(KEY, rows); drawStrip(); drawButtons(); touched(); say('✓ Trimmed: keeps ' + fmt(r.start) + ' → ' + fmt(r.end));
    });
  }

  // ---------- timeline drag to reorder
  function wireDrag() {
    const strip = $('sd-strip'); let from = null;
    strip.addEventListener('dragstart', e => { const p = e.target.closest('[data-i]'); if (!p) return; from = +p.dataset.i; e.dataTransfer.effectAllowed = 'move'; p.classList.add('dragging'); });
    strip.addEventListener('dragend', e => { const p = e.target.closest('[data-i]'); if (p) p.classList.remove('dragging'); strip.querySelectorAll('.drop').forEach(x => x.classList.remove('drop')); });
    strip.addEventListener('dragover', e => { const p = e.target.closest('[data-i]'); if (from == null || !p) return; e.preventDefault(); strip.querySelectorAll('.drop').forEach(x => x.classList.remove('drop')); p.classList.add('drop'); });
    strip.addEventListener('drop', e => {
      const p = e.target.closest('[data-i]'); if (from == null || !p) return; e.preventDefault();
      const to = +p.dataset.i; if (to === from) { from = null; return; }
      const next = rows.slice(); const [m] = next.splice(from, 1); next.splice(to, 0, m);
      change(next, to); say('✓ Moved piece to position ' + (to + 1)); from = null;
    });
  }

  // ---------- actions
  async function add(id) {
    try {
      const info = await request('/studio/source/' + id);
      const c = clips.find(x => x.id === id), s = extra.find(x => x.id === id);
      change([...rows, { id, start: 0, end: +info.duration.toFixed(2), label: (c && c.title) || (s && s.label) || 'Source' }], rows.length);
      say('✓ Added "' + ((c && c.title) || (s && s.label) || 'clip') + '" as piece ' + rows.length);
    } catch (e) { say('✗ ' + e.message, 'err'); }
  }
  function split() {
    const r = rows[sel], at = player().currentTime; if (!r) return;
    if (at - r.start < .15 || r.end - at < .15) { say('Move the playhead inside the piece first (click the trim bar).', 'err'); return; }
    change([...rows.slice(0, sel), { ...r, end: +at.toFixed(2) }, { ...r, start: +at.toFixed(2) }, ...rows.slice(sel + 1)], sel + 1);
    say('✂ Split at ' + fmt(at) + ': now ' + rows.length + ' pieces');
  }
  function removePiece(i) {
    const r = rows[i]; change(rows.filter((_, n) => n !== i), Math.min(i, rows.length - 2));
    say('🗑 Removed "' + (r.label || 'piece') + '" · Ctrl+Z brings it back');
  }
  function doUndo() { if (!undo.length) return; redo.push(JSON.stringify(rows)); rows = JSON.parse(undo.pop()); keep(KEY, rows); shownKey = null; drawAll(); touched(); say('↶ Undone'); }
  function doRedo() { if (!redo.length) return; undo.push(JSON.stringify(rows)); rows = JSON.parse(redo.pop()); keep(KEY, rows); shownKey = null; drawAll(); touched(); say('↷ Redone'); }

  // ---------- drafts
  function savedText() {
    const el = $('sd-saved'); if (!el) return;
    if (!draftId) { el.textContent = rows.length ? 'Not saved yet' : ''; el.classList.toggle('warn', !!rows.length); return; }
    el.classList.toggle('warn', dirty);
    el.textContent = dirty ? 'Saving…' : '✓ Saved ' + new Date(savedAt * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }
  function touched() {
    dirty = true; savedText();
    if (!draftId) return;                       // first save is yours (💾 Save draft); after that it saves by itself
    clearTimeout(saveTimer); saveTimer = setTimeout(() => saveDraft(false), 1200);
  }
  async function saveDraft(loud) {
    clearTimeout(saveTimer);
    try {
      const d = await request('/studio/drafts', { id: draftId, title: $('sd-title').value, rows, music, music_name: musicName });
      const first = !draftId;
      draftId = d.id; savedAt = d.updated; dirty = false;
      try { localStorage.setItem(DRAFT_KEY, draftId); } catch (e) { /* ignore */ }
      savedText();
      if (loud || first) say('💾 Saved draft "' + d.title + '"' + (first ? ' · changes now save by themselves' : ''));
    } catch (e) { say('✗ Could not save the draft: ' + e.message, 'err'); }
  }
  const unsavedWork = () => rows.length && (!draftId || dirty);
  async function newVideo() {
    if (unsavedWork() && !draftId && !confirm('Start a new video? This timeline is not saved as a draft yet.\n\nPress Cancel, then 💾 Save draft, to keep it.')) return;
    if (dirty && draftId) await saveDraft(false);
    rows = []; sel = 0; undo = []; redo = []; music = null; musicName = ''; draftId = null; dirty = false; shownKey = null;
    try { localStorage.removeItem(DRAFT_KEY); } catch (e) { /* ignore */ }
    keep(KEY, rows); $('sd-title').value = 'Untitled video'; $('sd-music-state').textContent = 'none';
    drawAll(); savedText(); say('＋ New video: add clips from the left');
  }
  async function openDraft(id) {
    if (id === draftId) return;
    if (unsavedWork() && !draftId && !confirm('Open this draft? The current timeline is not saved and will be replaced.')) return;
    if (dirty && draftId) await saveDraft(false);
    try {
      const d = await request('/studio/drafts/' + id);
      rows = d.rows || []; sel = 0; undo = []; redo = []; music = d.music || null; musicName = d.music_name || '';
      draftId = d.id; savedAt = d.updated; dirty = false; shownKey = null;
      try { localStorage.setItem(DRAFT_KEY, draftId); } catch (e) { /* ignore */ }
      keep(KEY, rows); $('sd-title').value = d.title; $('sd-music-state').textContent = musicName ? '♪ ' + musicName : 'none';
      drawAll(); savedText(); closeDrafts(); say('📂 Opened "' + d.title + '"');
    } catch (e) { say('✗ ' + e.message, 'err'); }
  }
  function closeDrafts() { const d = $('sd-drafts'); if (d && d.open) d.close(); }
  async function openDrafts() {
    let dlg = $('sd-drafts');
    if (!dlg) {
      dlg = document.createElement('dialog'); dlg.id = 'sd-drafts'; dlg.className = 'key-dialog sd-drafts';
      document.body.append(dlg);
      dlg.addEventListener('click', async e => {
        if (e.target === dlg) return dlg.close();
        const b = e.target.closest('[data-dr]'); if (!b) return;
        const id = b.dataset.id;
        if (b.dataset.dr === 'close') dlg.close();
        else if (b.dataset.dr === 'open') openDraft(id);
        else if (b.dataset.dr === 'dup') {
          try { const d = await request('/studio/drafts/' + id); await request('/studio/drafts', { title: d.title + ' (copy)', rows: d.rows, music: d.music, music_name: d.music_name }); say('⧉ Duplicated "' + d.title + '"'); fillDrafts(); }
          catch (err) { say('✗ ' + err.message, 'err'); }
        } else if (b.dataset.dr === 'del') {
          const name = b.closest('.sd-draft').querySelector('b').textContent;
          if (!confirm('Delete the draft "' + name + '"? This cannot be undone. Videos you rendered from it stay in My clips.')) return;
          try {
            await request('/studio/drafts/' + id + '/delete', {});
            if (id === draftId) { draftId = null; dirty = true; try { localStorage.removeItem(DRAFT_KEY); } catch (err) { /* ignore */ } savedText(); }
            say('🗑 Deleted draft "' + name + '"'); fillDrafts();
          } catch (err) { say('✗ ' + err.message, 'err'); }
        }
      });
    }
    if (!dlg.open) dlg.showModal();
    fillDrafts();
  }
  async function fillDrafts() {
    const dlg = $('sd-drafts'); if (!dlg) return;
    dlg.innerHTML = '<div class="kd-head"><b>📂 Studio drafts</b><button type="button" class="mt-link" data-dr="close">✕</button></div><p class="muted">Loading…</p>';
    let list = [];
    try { list = await request('/studio/drafts'); } catch (e) { dlg.querySelector('p').textContent = e.message; return; }
    const when = t => { const d = new Date(t * 1000), now = new Date(); return d.toDateString() === now.toDateString() ? 'today ' + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : d.toLocaleDateString(); };
    dlg.innerHTML = '<div class="kd-head"><b>📂 Studio drafts</b><button type="button" class="mt-link" data-dr="close">✕</button></div>' +
      (list.length ? '<div class="sd-draftlist">' + list.map(d => '<div class="sd-draft' + (d.id === draftId ? ' current' : '') + '">' +
        (d.first ? '<video src="/media/' + esc(d.first) + '#t=' + (d.first_at + .1).toFixed(2) + '" preload="metadata" muted></video>' : '<div class="sd-draft-blank">empty</div>') +
        '<div><b>' + esc(d.title) + '</b><small>' + d.pieces + ' piece' + (d.pieces === 1 ? '' : 's') + ' · ' + fmt(d.seconds) + ' · saved ' + when(d.updated) + (d.id === draftId ? ' · open now' : '') + '</small></div>' +
        '<div class="sd-draft-actions">' + (d.id === draftId ? '' : '<button type="button" class="primary" data-dr="open" data-id="' + esc(d.id) + '">Open</button>') +
        '<button type="button" class="mini-btn" data-dr="dup" data-id="' + esc(d.id) + '" title="Duplicate">⧉</button><button type="button" class="mini-btn sd-danger" data-dr="del" data-id="' + esc(d.id) + '" title="Delete">🗑</button></div></div>').join('') + '</div>'
        : '<p class="muted">No drafts yet. Build a timeline and press <b>💾 Save draft</b>.</p>');
  }

  async function render(parts) {
    if (!rows.length) return;
    const title = ($('sd-title').value || 'Compilation').trim();
    const batches = parts ? rows.map((r, i) => [title + ' · Part ' + (i + 1), [r]]) : [[title, rows]];
    for (const [name, segments] of batches) {
      try {
        const { job } = await request('/studio/render', { title: name, segments, music });
        window.trackTask({ url: '/status/' + job, label: 'Studio · ' + name.slice(0, 40), files: [], onDone: r => done(r, name, job) });
      } catch (e) { say('✗ ' + e.message, 'err'); return; }
    }
    say('🎬 Rendering ' + (parts ? batches.length + ' videos' : '"' + title + '"') + ' in the background · progress in the corner');
  }
  function done(r, name, job) {
    if (r.status !== 'done') { say('✗ ' + name + ': ' + (r.error || 'render failed'), 'err'); return; }
    if (typeof refreshLibrary === 'function') refreshLibrary().catch(() => {});
    loadClips().then(drawLib);
    const box = $('sd-results');
    const card = document.createElement('div'); card.className = 'sd-panel sd-result';
    card.innerHTML = '<video src="/media/' + esc(job) + '" controls preload="metadata"></video><div><b>✓ ' + esc(name) + '</b><span class="muted">Saved in My clips</span>' +
      '<div class="kd-row"><a class="mini-btn" href="/media/' + esc(job) + '" download="clipynator-' + esc(job) + '.mp4">↓ Download</a>' +
      '<button type="button" class="mini-btn" data-open="' + esc(job) + '">Edit captions in Editor</button></div></div>';
    if (window.uploadButton) card.querySelector('.kd-row').append(window.uploadButton(job));
    box.prepend(card);
    say('✓ "' + name + '" is ready (saved in My clips)');
  }

  async function onClick(e) {
    const t = e.target;
    const addBtn = t.closest('[data-add]');
    if (addBtn) { e.stopPropagation(); add(addBtn.dataset.add); return; }
    const piece = t.closest('.sd-piece[data-i]');
    if (piece) { sel = +piece.dataset.i; shownKey = null; pause(); drawStrip(); drawInspector(); preview(); drawTrim(); return; }
    const tb = t.closest('[data-sdtab]'); if (tb) { tab = tb.dataset.sdtab; drawLib(); return; }
    const set = t.closest('[data-set]'); if (set) { patch({ [set.dataset.set]: Number(set.dataset.v) }); return; }
    const op = t.closest('[data-open]'); if (op && window.openInEditor) { window.openInEditor(op.dataset.open); return; }
    const b = t.closest('[data-sd]'); if (!b) return;
    const a = b.dataset.sd, r = rows[sel];
    if (a === 'undo') doUndo(); else if (a === 'redo') doRedo();
    else if (a === 'render') render(false); else if (a === 'parts') render(true);
    else if (a === 'play') togglePlay(false);
    else if (a === 'playall') { if (playAll) pause(); else { sel = 0; shownKey = null; drawStrip(); drawInspector(); preview(); drawTrim(); setTimeout(() => togglePlay(true), 200); } }
    else if (a === 'split') split();
    else if (a === 'in' && r) { const at = player().currentTime; if (at >= r.end - .2) return say('Put the playhead before the end first.', 'err'); patch({ start: +at.toFixed(2) }); }
    else if (a === 'out' && r) { const at = player().currentTime; if (at <= r.start + .2) return say('Put the playhead after the start first.', 'err'); patch({ end: +at.toFixed(2) }); }
    else if (a === 'dup' && r) { change([...rows.slice(0, sel + 1), { ...r }, ...rows.slice(sel + 1)], sel + 1); say('⧉ Duplicated piece ' + sel); }
    else if (a === 'left' && sel > 0) { const n = rows.slice(); [n[sel - 1], n[sel]] = [n[sel], n[sel - 1]]; change(n, sel - 1); say('◀ Moved earlier'); }
    else if (a === 'right' && sel < rows.length - 1) { const n = rows.slice(); [n[sel + 1], n[sel]] = [n[sel], n[sel + 1]]; change(n, sel + 1); say('Moved later ▶'); }
    else if (a === 'remove' && r) removePiece(sel);
    else if (a === 'tab-clips') { tab = 'clips'; drawLib(); }
    else if (a === 'nomusic') { music = null; musicName = ''; $('sd-music-state').textContent = 'none'; touched(); say('Music removed'); }
    else if (a === 'save') saveDraft(true);
    else if (a === 'drafts') openDrafts();
    else if (a === 'new') newVideo();
    else if (a === 'stock') stock();
    else if (a === 'transcript') transcript(b);
    else if (a === 'plan') plan(b);
  }
  function onInput(e) {
    const sl = e.target.closest('[data-slide]'); const r = rows[sel];
    if (sl && r) { r[sl.dataset.slide] = Number(sl.value); frame(player(), r); if (r.broll) frame(overlay(), r); const lab = sl.parentElement.querySelector('span'); if (lab) lab.textContent = sl.dataset.slide === 'zoom' ? Number(sl.value).toFixed(2) + '×' : (Math.abs(sl.value - .5) < .02 ? 'centre' : sl.value < .5 ? 'more left' : 'more right'); }
  }
  async function onChange(e) {
    const t = e.target, r = rows[sel];
    if (t.matches('[data-slide]') && r) { undo.push(JSON.stringify(rows.map((x, i) => i === sel ? { ...x } : x))); redo = []; keep(KEY, rows); drawStrip(); drawButtons(); touched(); say('✓ ' + quietLabel({ [t.dataset.slide]: Number(t.value) })); }
    else if (t.matches('[data-tog]') && r) patch({ [t.dataset.tog]: t.checked });
    else if (t.matches('[data-broll]') && r) { patch({ broll: t.value || null }); shownKey = null; preview(); }
    else if (t.id === 'sd-file') fileIn(t);
    else if (t.id === 'sd-music') musicIn(t);
  }

  async function fileIn(input) {
    const f = input.files[0]; if (!f) return;
    say('⬆ Importing ' + f.name + '…');
    try {
      const form = new FormData(); form.append('file', f);
      const res = await fetch('/upload', { method: 'POST', body: form }), info = await res.json();
      if (!res.ok) throw new Error(info.detail || 'Import failed');
      extra = [{ id: info.id, label: f.name.replace(/\.[^.]+$/, ''), duration: info.duration }, ...extra.filter(x => x.id !== info.id)].slice(0, 40); keep(SRC_KEY, extra);
      drawLib(); drawInspector(); say('✓ ' + f.name + ' is ready: add it with + or use it as B-roll');
    } catch (err) { say('✗ ' + err.message, 'err'); } finally { input.value = ''; }
  }
  async function musicIn(input) {
    const f = input.files[0]; if (!f) return;
    try {
      const form = new FormData(); form.append('file', f);
      const res = await fetch('/upload-asset?kind=audio', { method: 'POST', body: form }), a = await res.json();
      if (!res.ok) throw new Error(a.detail || 'Could not import the music');
      music = a.id; musicName = f.name; $('sd-music-state').textContent = '♪ ' + f.name; touched(); say('🎵 Music added: ' + f.name);
    } catch (err) { music = null; say('✗ ' + err.message, 'err'); } finally { input.value = ''; }
  }
  async function stock() {
    const q = ($('sd-stockq').value || '').trim(); if (!q) return say('Type what footage you need first.', 'err');
    const host = $('sd-stockres'); host.innerHTML = '<p class="muted">Searching Pexels…</p>';
    try {
      const list = await request('/studio/stock?q=' + encodeURIComponent(q));
      host.innerHTML = list.length ? list.map(s => '<div class="sd-stockrow"><a href="' + esc(s.page) + '" target="_blank" rel="noopener noreferrer">' + esc(s.author) + ' · ' + s.duration + ' s ↗</a><button type="button" class="mini-btn" data-stock="' + s.id + '">Import</button></div>').join('') : '<p class="muted">Nothing found.</p>';
      host.querySelectorAll('[data-stock]').forEach(b => b.onclick = async () => {
        try { const r = await request('/studio/stock/' + b.dataset.stock, {}); extra = [{ id: r.id, label: 'Pexels · ' + r.credit, duration: r.duration }, ...extra].slice(0, 40); keep(SRC_KEY, extra); drawLib(); drawInspector(); say('✓ Stock footage imported'); }
        catch (err) { say('✗ ' + err.message, 'err'); }
      });
    } catch (err) { host.innerHTML = '<p class="muted">' + esc(err.message) + '</p>'; }
  }
  async function transcript(b) {
    const r = rows[sel]; if (!r) return say('Select a piece first.', 'err');
    b.disabled = true;
    try {
      const info = await request('/transcripts/load', { id: r.id, language: ($('language') ? $('language').value : '').replace(/^auto$/, '') });
      if (info.job) for (;;) { const s = await request('/status/' + info.job); if (s.status === 'error') throw new Error(s.error); if (s.status === 'done') break; b.textContent = s.message || 'Working…'; await new Promise(x => setTimeout(x, 1000)); }
      say('✓ Transcript ready');
    } catch (e) { say('✗ ' + e.message, 'err'); } finally { b.disabled = false; b.textContent = 'Prepare transcript'; }
  }
  async function plan(b) {
    const r = rows[sel], index = sel; if (!r) return say('Select a piece first.', 'err');
    b.disabled = true; const before = JSON.stringify(rows);
    try {
      const res = await request('/studio/plan', { ...r, mode: $('sd-mode').value, broll_source: r.broll || null, prompt: $('sd-prompt').value, language: ($('language') ? $('language').value : '').replace(/^auto$/, '') });
      if (JSON.stringify(rows) !== before) throw new Error('The timeline changed while the AI was working. Run it again.');
      if (!res.segments.length) throw new Error('The AI found nothing to cut. Your piece is unchanged.');
      change([...rows.slice(0, index), ...res.segments.map(s => ({ ...r, ...s })), ...rows.slice(index + 1)], index);
      say('✓ The AI made ' + res.segments.length + ' piece' + (res.segments.length === 1 ? '' : 's') + ' · Undo if you do not like it');
    } catch (e) { say('✗ ' + e.message, 'err'); } finally { b.disabled = false; }
  }

  if (document.readyState === 'complete') setTimeout(build, 700); else window.addEventListener('load', () => setTimeout(build, 700));
  window.openStudio = () => { build(); show(); };
})();
