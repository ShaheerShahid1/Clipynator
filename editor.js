// Editor (visual): live 9:16 preview of your cut, filmstrip timeline you drag, camera/game boxes you drag on the frame, caption you drag on the preview.
// Ideas read from SupoClip's editor (sequence timeline with filmstrips, canvas preview, drag-to-frame) and OpenCut (split = two pieces).
// Endpoints used: GET /library, GET /clips/<id>/edit, POST /clips/reedit, GET /status/<job>, GET /media/<id>.
(function () {
  const $ = id => document.getElementById(id);
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  async function req(path, body) {
    const r = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Request failed');
    return j;
  }

  // ---------- catalogues (all shown as pictures, not lists)
  const STYLES = {
    karaoke: ['Karaoke', 'color:#fff;font-weight:800', 'color:#ffe14a'], tiktok: ['TikTok', 'color:#fff;font-weight:900;-webkit-text-stroke:2px #000;paint-order:stroke fill', 'color:#25f4ee'],
    pill: ['Pill', 'color:#fff;font-weight:700;background:#000a;border-radius:99px;padding:2px 10px', 'background:#ff3d6e;border-radius:99px;padding:2px 8px'],
    oneword: ['One word', 'color:#fff;font-weight:900;font-size:22px', ''], cine: ['Cinematic', 'color:#eee;font-weight:300;letter-spacing:.25em;font-size:11px', 'color:#fff;font-weight:700'],
    boxed: ['Boxed', 'color:#fff;font-weight:800', 'background:#ffe14a;color:#000;padding:0 5px'], outlined: ['Outlined', 'color:transparent;-webkit-text-stroke:1.5px #fff;font-weight:900', 'color:#ffe14a;-webkit-text-stroke:0'],
    comic: ['Comic', 'color:#ffe14a;font-weight:900;font-style:italic;-webkit-text-stroke:2px #c00;paint-order:stroke fill', 'color:#fff'], gta: ['GTA Neon', 'color:#ff4fa3;font-weight:900;text-shadow:0 0 8px #ff4fa3', 'color:#4ff0ff;text-shadow:0 0 8px #4ff0ff'],
    bold: ['Impact', 'color:#fff;font-weight:900;text-transform:uppercase;font-family:Impact,sans-serif', 'color:#ffe14a'], hormozi: ['Hormozi', 'color:#fff;font-weight:900;text-transform:uppercase', 'color:#3ddc84'],
    mrbeast: ['MrBeast', 'color:#fff;font-weight:900;-webkit-text-stroke:3px #000;paint-order:stroke fill;text-transform:uppercase', 'color:#ff3d3d'], clean: ['Clean', 'color:#fff;font-weight:500', 'font-weight:800'],
    softneon: ['Soft neon', 'color:#e9fbff;font-weight:800;text-transform:uppercase;-webkit-text-stroke:1px #0a2a44;paint-order:stroke fill', 'color:#39f3ff;text-shadow:0 0 6px #39f3ff'],
    hype: ['Hype', 'color:#fff;font-weight:900;text-transform:uppercase;text-shadow:2px 3px 4px rgba(0,0,0,.6)', 'color:#39ff14;font-style:italic;text-shadow:0 0 8px #39ff14'],
  };
  // "Half + half": the streamer on the top half and the game on the bottom half of a 3:4 frame (the squarish Shorts look)
  const HALF = { top: .5, aspect: 'threefour' };
  const isHalf = s => !!s && s.layout === 'stack' && Number(s.top) === HALF.top && s.aspect === HALF.aspect;
  const LAYOUTS = [['stack', 'Face + game'], ['bottom', 'Game + face'], ['blur', 'Blurred'], ['fill', 'Fill'], ['game', 'Game only'], ['pip_tl', 'Cam ↖'], ['pip_tr', 'Cam ↗'], ['pip_bl', 'Cam ↙'], ['pip_br', 'Cam ↘'], ['circle', 'Circle'], ['side', 'Side by side']];
  function layoutSvg(id) {
    const g = '#4a4a5a', c = '#ff3d6e';
    const r = (x, y, w, h, f) => '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" rx="2" fill="' + f + '"/>';
    const body = {
      stack: r(0, 0, 36, 22, c) + r(0, 22, 36, 42, g), bottom: r(0, 0, 36, 42, g) + r(0, 42, 36, 22, c), blur: r(0, 0, 36, 64, '#2a2a38') + r(0, 18, 36, 28, g), fill: r(0, 0, 36, 64, g), game: r(0, 0, 36, 64, g) + '<text x="18" y="36" font-size="9" fill="#fff" text-anchor="middle">🎮</text>',
      pip_tl: r(0, 0, 36, 64, g) + r(3, 3, 14, 14, c), pip_tr: r(0, 0, 36, 64, g) + r(19, 3, 14, 14, c), pip_bl: r(0, 0, 36, 64, g) + r(3, 47, 14, 14, c), pip_br: r(0, 0, 36, 64, g) + r(19, 47, 14, 14, c),
      circle: r(0, 0, 36, 64, g) + '<circle cx="18" cy="48" r="9" fill="' + c + '"/>', side: r(0, 0, 18, 64, c) + r(18, 0, 18, 64, g),
    }[id] || r(0, 0, 36, 64, g);
    return '<svg viewBox="0 0 36 64" width="30" height="53">' + body + '</svg>';
  }
  const ASPECTS = [['vertical', '9:16'], ['square', '1:1'], ['portrait', '4:5'], ['threefour', '3:4'], ['landscape', '16:9']];
  const PRESETS = [['shorts', 'YouTube Shorts', 180], ['tiktok', 'TikTok', 600], ['reels', 'Instagram Reels', 90]];
  const FONTS = ['Montserrat Black', 'Montserrat ExtraBold', 'Poppins Black', 'Poppins ExtraBold', 'Poppins SemiBold', 'Anton', 'Bebas Neue', 'Bangers', 'Luckiest Guy', 'Archivo Black',
    'Arial', 'Arial Black', 'Impact', 'Verdana', 'Georgia', 'Nirmala UI', 'DejaVu Sans', 'Liberation Sans'];
  // same as captions.STYLE_FONTS, so the live preview uses the font the export burns in
  const STYLE_FONT = { gta: 'Bangers', bold: 'Montserrat Black', hormozi: 'Montserrat Black', mrbeast: 'Luckiest Guy', karaoke: 'Poppins Black', tiktok: 'Poppins ExtraBold',
    pill: 'Poppins ExtraBold', oneword: 'Anton', cine: 'Poppins SemiBold', boxed: 'Poppins ExtraBold', outlined: 'Archivo Black', comic: 'Bangers', clean: 'Poppins SemiBold', softneon: 'Poppins ExtraBold', hype: 'Poppins Black' };
  const COLORS = ['#FFFFFF', '#FFE14A', '#FF3D6E', '#4FF0FF', '#3DDC84', '#FF8A00', '#A66BFF', '#000000'];
  const SIZES = [['S', 44], ['M', 58], ['L', 74], ['XL', 92]];
  const LOOKS = [['Normal', 0, 1, 1, 0], ['Vivid', .02, 1.15, 1.35, .3], ['Bright', .1, 1.05, 1.1, .1], ['Moody', -.08, 1.2, .85, .2], ['Sharp', 0, 1.1, 1, .9]];
  const VOLUMES = [['Mute', 0], ['50%', .5], ['100%', 1], ['150%', 1.5]];
  const CAPTION_BRAND_KEYS = ['caption_font', 'caption_size', 'caption_color', 'caption_active', 'caption_outline', 'caption_max_words'];
  // caption_look.KEYS: the newer look options. '' = not set (the style's own look). A clip only gets one of these on Export when
  // you changed it here (st.touched) or it already had it, so re-editing an old clip for something else keeps its look.
  const LOOK_KEYS = ['caption_lines', 'caption_case', 'caption_width', 'caption_outline_w', 'caption_shadow', 'caption_shadow_d',
    'caption_bg', 'caption_bg_c', 'caption_bg_a', 'caption_hl', 'caption_in', 'caption_reveal', 'caption_star'];
  const LOOK_NUM = new Set(['caption_lines', 'caption_width', 'caption_outline_w', 'caption_shadow_d', 'caption_bg_a']);
  // caption_look.PRESETS names, in the mockup's order; the values come from GET /captions/presets
  const CAPTION_PRESETS = [['karaoke', 'Karaoke'], ['tiktok', 'TikTok'], ['pill', 'Pill'], ['bold', 'Bold pop'], ['boxed', 'Boxed line'], ['clean', 'Clean'], ['softneon', 'Soft neon'], ['comic', 'Comic'], ['hype', 'Hype']];
  const BG_ALPHA_DEFAULT = 75;      // caption_look.BG_ALPHA; only used until the preview (sp.bg_alpha) has loaded
  const RECIPES = {
    gaming: { label: 'Gaming neon', caption_style: 'gta', caption_max_words: 3, hook_style: 'neon' },
    dialogue: { label: 'Clean dialogue', caption_style: 'clean', caption_max_words: 5, hook_style: 'box' },
    reaction: { label: 'Big reaction', caption_style: 'bold', caption_max_words: 2, hook_style: 'impact' },
  };

  // ---------- state: everything editable lives in `st`, so undo/redo is a snapshot
  const busy = new Set();      // clips with an Apply still running in the background
  let pendingOpen = null, exporting = false, sortBest = false, clips = [], file = '', info = null, st = null, original = null, undo = [], redo = [], tab = 'captions';
  let vt = 0, playing = false, curPiece = 0, token = 0, sel = 0;
  let captionProfiles = {}, profilesReady = false, capPresets = null, capLoading = false;
  const presetWaiters = [];      // EditorApi.onPresets callbacks for the next load of the caption presets
  // Captions tab groups that are open (Presets by default); remembered across clips and visits
  const openGroups = new Set(['presets']);
  try { const g = JSON.parse(localStorage.getItem('neon-editor-capgroups') || 'null'); if (Array.isArray(g)) { openGroups.clear(); g.forEach(x => openGroups.add(String(x))); } } catch (e) { /* ignore */ }
  const saveGroups = () => { try { localStorage.setItem('neon-editor-capgroups', JSON.stringify([...openGroups])); } catch (e) { /* ignore */ } };
  const thumbs = new Map();
  const snap = () => JSON.stringify(st);
  const dirty = () => original !== null && snap() !== original;
  const draftKey = () => 'neon-editor-draft-' + file;
  function draftSave() { try { if (dirty()) localStorage.setItem(draftKey(), snap()); else localStorage.removeItem(draftKey()); } catch (e) { /* ignore */ } }
  // a commit inside a commit (Hype edit switching the caption preset) joins the outer one: one undo step
  let committing = false;
  function commit(change) {
    if (committing) { change(); return; }
    undo.push(snap()); if (undo.length > 80) undo.shift(); redo = [];
    committing = true; try { change(); } finally { committing = false; }
    afterChange();
  }
  function jump(stack, other) { if (!stack.length) return; other.push(snap()); st = JSON.parse(stack.pop()); vt = Math.min(vt, length()); afterChange(); }
  function afterChange() { drawPane(); drawTranscript(); drawTimeline(); updateButtons(); draftSave(); paint(); }
  // a drag is one undo step: snapshot at pointer-down, keep it only if something moved
  let dragSnap = null;
  const dragStart = () => { dragSnap = snap(); };
  const dragEnd = () => { if (dragSnap !== null && dragSnap !== snap()) { undo.push(dragSnap); redo = []; if (undo.length > 80) undo.shift(); } dragSnap = null; afterChange(); };

  // ---------- pieces: ordered ranges of the ORIGINAL video; words keep original-video times
  const plen = ps => ps.reduce((n, p) => n + (p.end - p.start), 0);
  const length = () => plen(st.pieces);
  function rel(ps) {
    const out = []; let off = 0;
    ps.forEach((p, piece) => { st.words.forEach((w, i) => { if (w.b > p.start && w.a < p.end) out.push({ i, piece, start: off + Math.max(w.a, p.start) - p.start, end: off + Math.min(w.b, p.end) - p.start, text: w.text }); }); off += p.end - p.start; });
    return out.sort((a, b) => a.start - b.start);
  }
  function locate(t) {
    let off = 0;
    for (let i = 0; i < st.pieces.length; i++) { const l = st.pieces[i].end - st.pieces[i].start; if (t < off + l || i === st.pieces.length - 1) return { i, src: st.pieces[i].start + clamp(t - off, 0, l) }; off += l; }
    return { i: 0, src: st.pieces[0].start };
  }
  const outTime = (i, src) => { let off = 0; for (let k = 0; k < i; k++) off += st.pieces[k].end - st.pieces[k].start; return off + clamp(src - st.pieces[i].start, 0, st.pieces[i].end - st.pieces[i].start); };
  const note = t => { const n = $('ed-note'); if (n) n.textContent = t || ''; };
  const fmt = s => Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0') + '.' + String(Math.floor((s % 1) * 10));

  // ---------- page skeleton
  function build() {
    const sec = document.createElement('section');
    sec.id = 'clip-editor-view'; sec.hidden = true;
    sec.innerHTML = '<section class="library-heading"><h2>Clip editor</h2><span class="ed-note" id="ed-note" role="status"></span></section>' +
      '<div class="ed-grid"><aside class="ed-list panel"><button type="button" class="mini-btn" id="ed-sort">Sort: newest</button><div id="ed-list"></div></aside>' +
      '<div class="ed-center panel"><div class="ed-stage" id="ed-stage"><canvas id="ed-canvas" width="540" height="960"></canvas><div class="ed-safe" id="ed-safe" hidden><div class="ed-sz ed-sz-top"><span>App top bar</span></div><div class="ed-sz ed-sz-right"><span>Like · comment · share</span></div><div class="ed-sz ed-sz-bot"><span>Title, channel &amp; post text</span></div><div class="ed-capw" id="ed-capw"></div></div><div class="ed-cap" id="ed-cap" title="Drag up or down to move the captions"></div></div>' +
      '<div class="ed-bar"><button class="mini-btn primary" id="ed-play" aria-label="Play or pause">▶</button><span id="ed-clock" class="muted">0:00.0 / 0:00.0</span><button class="mini-btn" id="ed-undo" disabled>↶</button><button class="mini-btn" id="ed-redo" disabled>↷</button>' +
      '<label class="ed-chk" title="Orange: covered by the YouTube Shorts, TikTok and Reels buttons and text. Dashed lines: the caption width (no caption text goes outside them)."><input type="checkbox" id="ed-safe-on"> Show safe area</label><small class="ed-safe-key" id="ed-safe-key" hidden><i class="k-zone"></i>covered by the app <i class="k-cap"></i>caption width</small></div></div>' +
      '<div class="ed-side panel"><div class="ed-tabs" id="ed-tabs"></div><div class="ed-pane" id="ed-pane"></div>' +
      '<div class="ed-export"><label class="ed-chk"><input type="radio" name="ed-scope" value="one" checked> Only this clip</label><label class="ed-chk"><input type="radio" name="ed-scope" value="video"> All clips of this video <small id="ed-count"></small></label>' +
      '<label class="ed-chk" id="ed-scope-creator" hidden><input type="radio" name="ed-scope" value="creator"> All of <b class="ed-cname"></b>\'s clips <small id="ed-ccount"></small></label>' +
      '<button class="mini-btn primary" id="ed-export" disabled>Export changes</button><button class="mini-btn" id="ed-reset" disabled>Reset</button><button class="mini-btn" id="ed-export-tracks" hidden title="A ZIP with the gameplay and the facecam as separate videos plus a timeline (XML) that opens in Premiere Pro or DaVinci Resolve, to finish the clip in a pro editor">📦 Open in Premiere / Resolve</button><button class="mini-btn" id="ed-reaction-gif" disabled title="Downloads a 2.5-second GIF of the moment around the playhead (no sound), to post as a reaction on Discord or X">🎞 GIF of this moment</button>' +
      '<div class="ed-creator" id="ed-creator" hidden><button type="button" class="mini-btn" id="ed-save-style">💾 Save this look as <b class="ed-cname"></b>\'s style</button>' +
      '<small class="muted">Their upcoming clips (live and Create clips) use it. To change their existing clips too, pick “All of <span class="ed-cname"></span>\'s clips” and Export.</small></div>' +
      '<div class="ed-creator" id="ed-creator-pick" hidden><label class="ed-pick">💾 Save this look for <select class="ed-sel" id="ed-pick-creator" aria-label="Creator to save this look for"><option value="">choose a creator…</option></select></label>' +
      '<button type="button" class="mini-btn" id="ed-save-pick" disabled>Save as their style</button>' +
      '<small class="muted">This clip isn’t linked to one of your creators. Pick one: their upcoming clips (live and Create clips) use this look.</small></div></div></div></div>' +
      '<div class="panel ed-tl"><div class="ed-tools"><button type="button" class="mini-btn" id="ed-split">✂ Split</button><button type="button" class="mini-btn" data-pa="dup">⧉ Duplicate</button><button type="button" class="mini-btn" data-pa="left">◀</button><button type="button" class="mini-btn" data-pa="right">▶</button><button type="button" class="mini-btn warn" data-pa="drop">🗑 Remove</button><span class="muted" id="ed-tl-note"></span></div>' +
      '<div class="ed-tools ed-timing-tools"><label class="ed-chk"><input type="checkbox" id="ed-snap" checked> Snap to words</label><button type="button" id="ed-in" class="mini-btn">Set in</button><button type="button" id="ed-out" class="mini-btn">Set out</button></div>' +
      '<div class="ed-track"><span>Clip</span><div class="ed-lane" id="ed-lane"></div></div><div class="ed-track"><span>Words</span><div class="ed-lane ed-capl" id="ed-capl"></div></div></div>' +
      '<div class="panel ed-words"><h3>Transcript</h3><div id="ed-fixask" class="ed-fixask" hidden></div><div id="ed-words" class="ed-wordlist"></div>' +
      '<div class="ed-gloss"><div class="ed-gloss-head"><b>Your words</b><small>Fixed once, spelled right in every new clip</small></div><div id="ed-gloss" class="ed-gloss-list"></div>' +
      '<div class="ed-gloss-add"><input id="ed-gl-from" placeholder="Written as (pulis)" maxlength="60"><span>→</span><input id="ed-gl-to" placeholder="Should be (police)" maxlength="60"><button type="button" class="mini-btn" id="ed-gl-add">Add</button></div></div></div>' +
      '<video id="ed-src" preload="auto" playsinline style="display:none"></video>';
    $('library-view').after(sec);
    $('ed-tabs').innerHTML = [['captions', 'Captions'], ['heading', 'Heading'], ['framing', 'Framing'], ['frame', 'Facecam frame'], ['audio', 'Audio'], ['effects', 'Effects'], ['hype', 'Hype']].map(([k, n]) => '<button type="button" data-tab="' + k + '">' + n + '</button>').join('');
    $('ed-tabs').onclick = e => { const b = e.target.closest('[data-tab]'); if (b) { tab = b.dataset.tab; drawPane(); paint(); } };
    $('ed-sort').onclick = () => { sortBest = !sortBest; $('ed-sort').textContent = 'Sort: ' + (sortBest ? 'best first' : 'newest'); loadList(); };
    $('ed-undo').onclick = () => jump(undo, redo); $('ed-redo').onclick = () => jump(redo, undo);
    $('ed-reset').onclick = () => commit(() => { st = JSON.parse(original); });
    $('ed-safe-on').onchange = e => { $('ed-safe').hidden = $('ed-safe-key').hidden = !e.target.checked; };
    $('ed-save-style').onclick = () => saveStyle().catch(e => note('✗ ' + e.message));
    $('ed-pick-creator').onchange = e => { $('ed-save-pick').disabled = !e.target.value; };
    $('ed-save-pick').onclick = () => {
      const sel = $('ed-pick-creator'), opt = sel.options[sel.selectedIndex];
      if (sel.value) saveStyle(false, { id: sel.value, name: opt.textContent }).catch(e => note('✗ ' + e.message));
    };
    $('ed-export').onclick = exportNow; $('ed-export-tracks').onclick = exportTracks; $('ed-play').onclick = togglePlay;
    $('ed-reaction-gif').onclick = async () => {
      if (!file) return;
      if (dirty()) { note('Export your changes first to include them in the GIF.'); return; }
      const button = $('ed-reaction-gif');
      button.disabled = true;
      try {
        const response = await fetch('/reaction-gif/' + encodeURIComponent(file) + '?at=' + vt.toFixed(3));
        if (!response.ok) throw new Error('Could not make the reaction GIF.');
        const objectUrl = URL.createObjectURL(await response.blob());
        const download = document.createElement('a');
        download.href = objectUrl; download.download = 'Clipynator-reaction.gif'; download.click();
        setTimeout(() => URL.revokeObjectURL(objectUrl), 2000);
      } catch (error) {
        note(error.message);
      } finally {
        button.disabled = false;
      }
    };
    $('ed-list').onclick = e => { const c = e.target.closest('[data-clip]'); if (c) openClip(c.dataset.clip); };
    $('ed-split').onclick = splitHere;
    $('ed-in').onclick = () => setPieceBoundary('start');
    $('ed-out').onclick = () => setPieceBoundary('end');
    sec.addEventListener('click', onClick); sec.addEventListener('change', onChange); sec.addEventListener('input', onInput); drawGloss();
    document.addEventListener('keydown', e => {
      if (sec.hidden || /INPUT|TEXTAREA|SELECT|SUMMARY/.test(e.target.tagName || '') || e.target.isContentEditable) return;
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === 'z') { e.preventDefault(); e.shiftKey ? jump(redo, undo) : jump(undo, redo); }
      else if ((e.ctrlKey || e.metaKey) && k === 'y') { e.preventDefault(); jump(redo, undo); }
      else if (e.key === ' ') { e.preventDefault(); togglePlay(); }
      else if (k === 's' && !e.ctrlKey && !e.metaKey) splitHere();
      else if (e.key === 'ArrowLeft') seekTo(vt - (e.shiftKey ? 1 : 0.1));
      else if (e.key === 'ArrowRight') seekTo(vt + (e.shiftKey ? 1 : 0.1));
    });
    wireStage(); wireLane();
  }

  async function loadList() {
    try {
      const lib = await req('/library');
      clips = (Array.isArray(lib) ? lib : lib.clips || lib.items || []).slice().sort((a, b) => sortBest ? ((b.meta && b.meta.score) || 0) - ((a.meta && a.meta.score) || 0) : (b.created || 0) - (a.created || 0));
    } catch (e) { clips = []; }
    $('ed-list').innerHTML = clips.length ? clips.map(c => '<button type="button" class="ed-clip' + (c.id === file ? ' on' : '') + '" data-clip="' + c.id + '"><img loading="lazy" src="/cover/' + c.id + '" alt=""><span>' + esc(String(c.title).slice(0, 44)) + '</span></button>').join('') : '<p class="muted">No clips yet. Make some first.</p>';
  }

  async function openClip(id) {
    if (dirty() && !confirm('Leave this clip? Your unsaved changes stay as a draft and come back when you reopen it.')) return;
    note('Loading…');
    try { info = await req('/clips/' + id + '/edit'); } catch (e) { note(e.message); return; }
    file = info.file; window.editorClip = file;      // upload.js: the Upload button in the editor uploads this clip
    const s = info.settings || {};
    const base = info.origin || info.source;
    st = {
      caption_style: STYLES[s.caption_style] ? s.caption_style : 'karaoke', captions: s.captions !== false, streamer_only: s.streamer_only === true, caption_y: s.caption_y || 1450, layout: s.layout || 'stack', aspect: s.aspect || 'vertical',
      resolution: Number(s.resolution || 1080), fps: Number(s.fps || 30), voice_volume: s.voice_volume == null ? 1 : Number(s.voice_volume), caption_font: s.caption_font || '', caption_size: s.caption_size || '',
      caption_color: s.caption_color || '', caption_active: s.caption_active || '', caption_outline: s.caption_outline || '', caption_max_words: s.caption_max_words || '',
      ...Object.fromEntries(LOOK_KEYS.map(k => [k, s[k] == null ? '' : s[k]])), touched: [],
      hook: s.hook || '', hook_enabled: s.hook_enabled !== false, hook_style: s.hook_style || 'impact', fade_inout: !!s.fade_inout, top: Number(s.top || 0.32),
      cam: s.cam || { x: 0, y: 0, w: .3, h: .3 }, game: s.game || { x: 0, y: 0, w: 1, h: 1 },
      cam_brightness: s.cam_brightness == null ? 0 : s.cam_brightness, cam_contrast: s.cam_contrast == null ? 1 : s.cam_contrast, cam_saturation: s.cam_saturation == null ? 1 : s.cam_saturation, cam_clarity: s.cam_clarity == null ? 0 : s.cam_clarity,
      censor_mode: s.censor_mode || 'off', censor_words: s.censor_words || '', clip_progress: s.clip_progress === true, loop_end: s.loop_end === true,
      effect_cues: (s.effect_cues || []).map(cue => ({ ...cue })),
      pieces: (s.segments && s.segments.length ? s.segments : [{ start: Number(s.start || 0), end: Number(s.end || 0) }]).map(p => ({ start: Number(p.start), end: Number(p.end) })), words: [], base: base.duration || 0,
    };
    if (window.FrameDraw) FrameDraw.load(st, s, info);
    if (window.HeadDraw) HeadDraw.load(st, s, info);
    if (window.HypeDraw) HypeDraw.load(st, s, info);
    const seen = new Set();
    (s.words || []).forEach(w => { let off = 0; for (const p of st.pieces) { const l = p.end - p.start; if (w.start < off + l) { const a = p.start + (w.start - off), b = p.start + (Math.min(w.end, off + l) - off), k = a.toFixed(2) + w.text; if (!seen.has(k)) { seen.add(k); st.words.push({ a, b, text: w.text }); } break; } off += l; } });
    for (const word of s.context_words || []) {
      if (st.pieces.some(piece => word.start < piece.end && word.end > piece.start)) continue;
      st.words.push({ a: word.start, b: word.end, text: word.text });
    }
    original = snap(); undo = []; redo = []; sel = 0;
    clearTimeout(capTimer); capReq++; capSpec = null; capKey = ''; capWant = ''; capLook = '';      // a fresh preview for this clip
    try { const d = localStorage.getItem(draftKey()); if (d) { const dd = JSON.parse(d); if (dd && Array.isArray(dd.pieces) && dd.cam && confirm('Restore your unsaved changes for this clip?')) { st = dd; } else if (!dd || !Array.isArray(dd.pieces) || !dd.cam) localStorage.removeItem(draftKey()); } } catch (e) { /* ignore */ }
    // a draft saved before the newer caption options existed has none of their keys
    for (const k of LOOK_KEYS) if (st[k] === undefined) st[k] = s[k] == null ? '' : s[k];
    if (!Array.isArray(st.touched)) st.touched = [];
    const v = $('ed-src'); v.src = '/media/' + base.id; v.muted = false;
    vt = 0; playing = false; curPiece = 0; $('ed-play').textContent = '▶';
    $('ed-count').textContent = info.video_clips > 1 ? '(' + info.video_clips + ')' : '';
    const who = info.creator;
    $('ed-scope-creator').hidden = $('ed-creator').hidden = !who;
    $('ed-creator-pick').hidden = !!who;
    if (!who) fillCreatorPick();
    document.querySelectorAll('.ed-cname').forEach(x => { x.textContent = who ? who.name : ''; });
    $('ed-ccount').textContent = who ? '(' + who.clips + ')' : '';
    if (!who && document.querySelector('input[name=ed-scope][value=creator]').checked) document.querySelector('input[name=ed-scope][value=one]').checked = true;
    note(''); loadList();
    v.onloadeddata = () => { seekTo(0); afterChange(); };
    v.onseeked = () => { if (!playing) { paint(); if (tab === 'framing') drawFrame(); } };
    afterChange();
  }

  // ---------- playback: the source video plays piece after piece, so cuts are live
  function seekTo(t) {
    if (!st) return; vt = clamp(t, 0, length());
    const l = locate(vt); curPiece = l.i; const v = $('ed-src'); try { v.currentTime = l.src; } catch (e) { /* not ready */ }
    paint(); markPlayhead();
  }
  function togglePlay() {
    if (!st) return; const v = $('ed-src');
    if (playing) { playing = false; v.pause(); $('ed-play').textContent = '▶'; paint(); return; }      // paint: the Hype music and cue sounds stop with the video
    if (vt >= length() - 0.05) seekTo(0);
    playing = true; v.volume = clamp(st.voice_volume, 0, 1); v.play().catch(() => { playing = false; }); $('ed-play').textContent = '❚❚'; loop();
  }
  function loop() {
    if (!playing || !st) return; const v = $('ed-src'), p = st.pieces[curPiece];
    if (v.currentTime >= p.end - 0.03) {
      if (curPiece < st.pieces.length - 1) { curPiece++; v.currentTime = st.pieces[curPiece].start; }
      else { playing = false; v.pause(); $('ed-play').textContent = '▶'; vt = length(); paint(); markPlayhead(); return; }
    }
    vt = outTime(curPiece, v.currentTime); paint(); markPlayhead(); requestAnimationFrame(loop);
  }

  // ---------- canvas compositor (approximate look of the 9:16 result, using your camera and game boxes)
  function cover(ctx, v, r, dx, dy, dw, dh) {
    const sw = v.videoWidth, sh = v.videoHeight; if (!sw) return;
    const sx = r.x * sw, sy = r.y * sh, rw = r.w * sw, rh = r.h * sh, k = Math.max(dw / rw, dh / rh), cw = dw / k, ch = dh / k;
    ctx.drawImage(v, sx + (rw - cw) / 2, sy + (rh - ch) / 2, cw, ch, dx, dy, dw, dh);
  }
  function paint() {
    const c = $('ed-canvas'); if (!c || !st) return; const v = $('ed-src'), ctx = c.getContext('2d'), W = c.width, H = c.height, full = { x: 0, y: 0, w: 1, h: 1 };
    ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H);
    ctx.save(); if (window.HypeDraw) HypeDraw.transform(ctx, st, vt, W, H);
    if (v.readyState >= 2 && v.videoWidth && !(window.FrameDraw && FrameDraw.paint(ctx, st, v, vt, W, H, cover))) {
      const top = clamp(st.top, .2, .5) * H, L = st.layout, cam = st.cam, game = st.game, ar = (cam.h * v.videoHeight) / Math.max(1, cam.w * v.videoWidth);
      if (L === 'stack') { cover(ctx, v, cam, 0, 0, W, top); cover(ctx, v, game, 0, top, W, H - top); }
      else if (L === 'bottom') { cover(ctx, v, game, 0, 0, W, H - top); cover(ctx, v, cam, 0, H - top, W, top); }
      else if (L === 'blur') { ctx.save(); ctx.filter = 'blur(14px) brightness(.7)'; cover(ctx, v, full, -20, -20, W + 40, H + 40); ctx.restore(); const h = W * v.videoHeight / v.videoWidth; ctx.drawImage(v, 0, (H - h) / 2, W, h); }
      else if (L === 'fill') cover(ctx, v, full, 0, 0, W, H);
      else if (L === 'game') cover(ctx, v, game, 0, 0, W, H);
      else if (L === 'side') { cover(ctx, v, cam, 0, 0, W / 2, H); cover(ctx, v, game, W / 2, 0, W / 2, H); }
      else if (L === 'circle') { cover(ctx, v, game, 0, 0, W, H); const d = W * .46, cy = H - d / 2 - 90; ctx.save(); ctx.beginPath(); ctx.arc(W / 2, cy, d / 2, 0, 7); ctx.clip(); cover(ctx, v, cam, W / 2 - d / 2, cy - d / 2, d, d); ctx.restore(); ctx.lineWidth = 5; ctx.strokeStyle = '#fff'; ctx.beginPath(); ctx.arc(W / 2, cy, d / 2, 0, 7); ctx.stroke(); }
      else { cover(ctx, v, game, 0, 0, W, H); const w = W * .4, h = Math.min(H * .3, w * ar), m = 24, x = L.endsWith('r') ? W - w - m : m, y = L.startsWith('pip_t') ? m + 120 : H - h - m - 120; cover(ctx, v, cam, x, y, w, h); ctx.lineWidth = 4; ctx.strokeStyle = '#fff'; ctx.strokeRect(x, y, w, h); }
    }
    if (window.HeadDraw) HeadDraw.paint(ctx, st, vt, W, H);
    ctx.restore(); if (window.HypeDraw) HypeDraw.paint(ctx, st, vt, W, H, playing);
    drawCaption(); markPlayhead();
  }
  // ---------- captions on the preview. The look comes from the server (/captions/preview = the code that burns the captions in), so
  // the preview matches the export: same line grouping, font, size, colours, outline, shadow, background, highlight, fit-to-width
  // scale and position. It is fetched again only when a caption setting changes. The motion (entrance, spoken-word pop) is CSS that
  // follows the ASS timings in captions._fancy; when paused, the animation is frozen at the playhead, so a still matches the export.
  let capSpec = null, capWant = '', capTimer = 0, capVer = 0, capReq = 0, capKey = '', capLook = '', capReplayNext = false, capReplay = false, paneSig = '';
  const hexA = (hex, a) => { const n = parseInt(String(hex || '#000000').slice(1), 16); return 'rgba(' + (n >> 16 & 255) + ',' + (n >> 8 & 255) + ',' + (n & 255) + ',' + (a == null ? 1 : a) + ')'; };
  const caseText = (c, t) => c === 'upper' ? t.toUpperCase() : c === 'lower' ? t.toLowerCase() : t;
  // captions._break: the word that starts line 2 is the word boundary nearest the middle, by characters
  function breakAt(cased) {
    if (cased.length < 2) return null;
    const total = cased.join(' ').length; let best = null;
    for (let i = 1; i < cased.length; i++) { const left = cased.slice(0, i).join(' ').length, gap = Math.abs(left - (total - left - 1)); if (!best || gap < best[0]) best = [gap, i]; }
    return best[1];
  }
  // captions.hype_break: one line for 1-3 words, else the boundary nearest the middle (a tie: the longer first line)
  function hypeBreak(cased) {
    if (cased.length < 4) return null;
    const total = cased.join(' ').length; let best = null;
    for (let i = 1; i < cased.length; i++) { const left = cased.slice(0, i).join(' ').length, gap = Math.abs(left - (total - left - 1)); if (!best || gap <= best[0]) best = [gap, i]; }
    return best[1];
  }
  function placeSafe(sp) {
    const el = $('ed-capw'), side = ((1080 - (sp ? sp.safe_width : 980)) / 2 / 1080 * 100).toFixed(2) + '%';
    if (el && el.style.left !== side) { el.style.left = side; el.style.right = side; }
  }
  function drawCaption() {
    const cap = $('ed-cap');
    if (!st || !st.captions || tab === 'framing' || (window.HypeDraw && HypeDraw.hidesCaptions())) { if (capKey !== 'off') { cap.innerHTML = ''; cap.style.display = 'none'; capKey = 'off'; } return; }
    const rw = rel(st.pieces);
    const look = JSON.stringify([st.caption_style, CAPTION_BRAND_KEYS.map(k => st[k]), LOOK_KEYS.map(k => st[k])]);
    const want = JSON.stringify([look, st.caption_y, st.layout, st.top, rw.map(w => [w.start, w.end, w.text])]);
    if (look !== capLook) { capLook = look; capReplayNext = true; }      // a look change replays the entrance once, even when paused
    if (want !== capWant) { capWant = want; fetchCapSpec(rw); }
    const sp = capSpec, k = $('ed-stage').getBoundingClientRect().height / 1920;
    placeSafe(sp);
    cap.style.display = ''; cap.style.top = clamp(100 * (sp ? sp.y : st.caption_y) / 1920, 15, 92) + '%';
    // the group and word on screen at the playhead, timed like captions.write (a quiet gap after a word clears the line)
    let gi = -1, n = 0, peek = false;
    if (sp) for (let i = 0; i < sp.groups.length; i++) {
      const g = sp.groups[i], first = rw[g[0]], last = rw[g[g.length - 1]];
      if (!first || !last || vt < first.start || vt >= last.end) continue;
      let m = 0; for (let j = 0; j < g.length; j++) if (rw[g[j]] && vt >= rw[g[j]].start) m = j;
      const w = rw[g[m]], nx = rw[g[m + 1]], end = nx ? Math.min(nx.start, Math.max(w.end, w.start) + .8) : last.end;
      if (sp.highlight && vt >= end) break;
      gi = i; n = m; break;
    }
    // paused between lines: show the nearest line faintly, so a change of look is always visible
    if (sp && gi < 0 && !playing && sp.groups.length) {
      let best = Infinity;
      sp.groups.forEach((g, i) => { const a = rw[g[0]], b = rw[g[g.length - 1]]; if (!a || !b) return; const d = vt < a.start ? a.start - vt : vt - b.end; if (d < best) { best = d; gi = i; } });
      if (gi >= 0) { n = 0; peek = true; }
    }
    if (gi < 0 || !rw[sp.groups[gi][n]]) {
      if (capKey !== 'ghost') { cap.className = 'ed-cap'; cap.innerHTML = '<span class="ghost">⇕ drag captions</span>'; capKey = 'ghost'; }
      return;
    }
    const since = peek ? 9 : Math.max(0, vt - rw[sp.groups[gi][n]].start);
    const key = [capVer, gi, n, peek, playing ? 'play' : Math.min(60, Math.round(since * 100)), Math.round(k * 1000)].join('|');
    if (key === capKey) return;
    capKey = key;
    const replay = capReplay && !playing; capReplay = false;
    cap.className = 'ed-cap' + (peek ? ' peek' : '');
    cap.title = peek ? 'No caption at the playhead: this is the nearest line. Drag up or down to move the captions' : 'Drag up or down to move the captions';
    cap.innerHTML = captionHtml(sp, rw, sp.groups[gi], n, k, replay ? 0 : since, !playing && !replay);
  }
  // The shrink-to-fit percent captions.write burns in: per word for one_by_one (one word on screen), else per group.
  function fitScale(sp, gi, shown) {
    if (sp.word_scale && sp.anim === 'one_by_one' && shown.length === 1 && sp.word_scale[gi]) return sp.word_scale[gi][shown[0]] || 100;
    return (sp.scale && sp.scale[gi]) || 100;
  }
  // One caption group as captions._fancy draws it at word `n`: lines, colours, highlight, backgrounds and the entrance motion.
  function captionHtml(sp, rw, g, n, k, since, frozen) {
    const em = (sp.em || 80) * k, px = v => (v * k).toFixed(2) + 'px', cased = g.map(i => caseText(sp.case, (sp.starred && sp.starred[i]) || rw[i].text));
    if (sp.hype) {
      // captions._hype: 4+ words split in 2 rows (hypeBreak), row 1 white and row 2 italic in the group's accent with a glow in that
      // colour; 1-3 words: one row, in the accent (italic) when it is 1-2 words or ends with '!'. A soft dark shadow under everything,
      // no hard outline. The words not said yet keep their place (hidden) and the newest word fades in.
      const gi = sp.groups.indexOf(g), all = cased.map((_, j) => j), hb = sp.lines === 2 ? hypeBreak(cased) : null;
      const accents = sp.hype.accents || ['#39FF14'], accent = accents[(gi < 0 ? 0 : gi) % accents.length], rest = sp.rest || '#FFFFFF';
      const one = hb == null, oneLit = one && (cased.length <= 2 || /!$/.test(String(cased[cased.length - 1]).trim()));
      const hrows = one ? [[all, oneLit ? accent : rest, oneLit]] : [[all.slice(0, hb), rest, false], [all.slice(hb), accent, true]];
      const hbox = ['font-family:\'' + String(sp.font).replace(/['"<>]/g, '') + '\',sans-serif', 'font-size:' + (sp.size * k).toFixed(1) + 'px', 'font-weight:' + (sp.bold ? 700 : 400), 'line-height:' + (em * .92).toFixed(2) + 'px',
        'letter-spacing:' + px(3), '-webkit-text-stroke:' + px(2) + ' rgba(0,0,0,.45)', 'paint-order:stroke fill', 'transform:scale(' + fitScale(sp, gi, all) / 100 + ')'];
      const hdelay = 'animation-delay:' + (-since).toFixed(3) + 's;animation-duration:.13s';
      const dark = px(3) + ' ' + px(5) + ' ' + px(6) + ' rgba(0,0,0,.62)';
      const hword = (j, colour, lit) => '<span class="wd" style="color:' + colour + ';text-shadow:' + dark + (lit ? ',0 0 .3em ' + colour : '') + (j > n ? ';visibility:hidden' : '') + '"><span class="t' + (j === n ? ' a-wfade" style="' + hdelay : '') + '">' + esc(cased[j]) + '</span></span>';
      return '<div class="cbx' + (frozen ? ' frozen' : '') + '" style="' + hbox.join(';') + '"><div class="cmv">' +
        hrows.map(([r, colour, lit]) => '<span class="ln"' + (lit ? ' style="font-style:italic"' : '') + '>' + r.map(j => hword(j, colour, lit)).join(' ') + '</span>').join('') + '</div></div>';
    }
    const full = !sp.highlight, lit = full ? -1 : n, inn = sp.anim_in, hl = sp.hl, spoken = sp.reveal === 'spoken', keep = st.caption_reveal === 'spoken';
    const lineLevel = full || n === 0, delay = 'animation-delay:' + (-since).toFixed(3) + 's';
    let shown = cased.map((_, j) => j);
    if (!full && !keep) { if (sp.anim === 'one_by_one') shown = [n]; else if (sp.anim === 'build_up' || sp.anim === 'pop_in') shown = shown.filter(j => j <= n); }
    const brk = sp.lines === 2 ? breakAt(cased) : null;
    const rows = brk == null ? [shown] : [shown.filter(j => j < brk), shown.filter(j => j >= brk)].filter(r => r.length);
    const bgA = (sp.bg_alpha == null ? BG_ALPHA_DEFAULT : Number(sp.bg_alpha)) / 100;
    const lineBox = sp.bg === 'line' ? hexA(sp.bg_color, bgA) : sp.boxed ? hexA(sp.boxed, .81) : '';
    // outline: a set width is multiplied by the font's size factor (captions.write); a bar behind the line takes the outline away
    const bord = lineBox ? 0 : st.caption_outline_w !== '' ? sp.outline_w * (sp.font_scale || 1) : sp.outline;
    let shadow = 'none';
    if (sp.shadow_mode === 'soft') shadow = '0 ' + px(sp.shadow_d) + ' ' + px(13) + ' rgba(0,0,0,.62)';
    else if (lineBox) shadow = 'none';
    else if (sp.shadow_mode === 'hard' && sp.shadow_d > 0) shadow = px(sp.shadow_d) + ' ' + px(sp.shadow_d) + ' 0 ' + sp.outline_color;
    else if (sp.shadow_mode === 'style' && sp.shadow) shadow = px(sp.shadow) + ' ' + px(sp.shadow) + ' 0 ' + hexA(sp.shadow_color, sp.shadow_opacity);
    const box = ['font-family:\'' + String(sp.font).replace(/['"<>]/g, '') + '\',sans-serif', 'font-size:' + (sp.size * k).toFixed(1) + 'px', 'font-weight:' + (sp.bold ? 700 : 400), 'line-height:' + em.toFixed(2) + 'px',
      '-webkit-text-stroke:' + (bord ? px(bord * 2) + ' ' + sp.outline_color : '0'), 'paint-order:stroke fill', 'text-shadow:' + shadow,
      '--em:' + em.toFixed(2) + 'px', '--b3:' + px(3), 'transform:scale(' + fitScale(sp, sp.groups.indexOf(g), shown) / 100 + ')'];
    // motion of the whole line (bounce, slide, line fade, the style's own line fade/pop)
    let mv = '';
    if (inn === 'bounce' && lineLevel) mv = 'a-bounce';
    else if (inn === 'slide' && lineLevel) mv = 'a-slide';
    else if (inn === 'fade' && !spoken && lineLevel) mv = 'a-lfade';
    else if (inn === 'style' && full) mv = 'a-fad90';
    else if (inn === 'style' && sp.anim === 'pop_in_line' && n === 0) mv = 'a-linepop';
    const pop = inn === 'style' ? (sp.pop || (sp.anim === 'pop_in' || sp.anim === 'one_by_one' ? 118 : 0)) : 0;
    const pad = Math.max(2, (sp.em || 80) * .07 - 3);
    const word = j => {
      const isLit = j === lit, enter = full || (spoken ? j === n : n === 0), grow = hl === 'scale' && isLit ? 1.18 : 1, css = [], kids = [];
      let cls = '';
      if (sp.pill && hl === 'color' && isLit) css.push('color:' + sp.pill_text, 'background:' + sp.pill, 'border-radius:999px', 'padding:0 .25em', '-webkit-text-stroke:0');
      else css.push('color:' + (isLit && hl === 'pill' ? '#000000' : isLit ? sp.active : sp.rest));
      if (grow !== 1) css.push('transform:scale(' + grow + ')');
      if (inn === 'pop' && enter) { cls = 'a-pop'; css.push('--g:' + grow); }
      else if (hl === 'scale' && isLit) cls = 'a-grow';
      else if (pop && isLit) { cls = 'a-bump'; css.push('--pp:' + pop / 100); }
      if (cls) css.push(delay);
      if (keep && !full && j > n) css.push('visibility:hidden');
      if (sp.bg === 'word') kids.push('<b style="background:' + hexA(sp.bg_color, bgA) + ';left:-' + px(pad) + ';right:-' + px(pad) + ';top:calc(50% - ' + (em * .46).toFixed(2) + 'px);height:' + (em * .92).toFixed(2) + 'px;border-radius:' + (em * .2).toFixed(2) + 'px"></b>');
      if (isLit && hl === 'pill') kids.push('<b class="a-pin" style="background:' + sp.active + ';left:' + (-em * .18).toFixed(2) + 'px;right:' + (-em * .18).toFixed(2) + 'px;top:calc(50% - ' + (em * .46).toFixed(2) + 'px);height:' + (em * .92).toFixed(2) + 'px;border-radius:' + (em * .3).toFixed(2) + 'px;' + delay + '"></b>');
      if (isLit && hl === 'under') { const h = Math.max(3, Math.round((sp.em || 80) * .14)); kids.push('<b style="background:' + sp.active + ';left:0;right:0;top:calc(50% + ' + (em * .34).toFixed(2) + 'px);height:' + px(h) + ';border-radius:' + px(h / 2) + '"></b>'); }
      const fade = inn === 'fade' && spoken && enter && !full ? ' class="t a-wfade" style="' + delay + '"' : ' class="t"';
      return '<span class="wd' + (cls ? ' ' + cls : '') + '" style="' + css.join(';') + '">' + kids.join('') + '<span' + fade + '>' + esc(cased[j]) + '</span></span>';
    };
    const lineCss = lineBox ? ' style="background:' + lineBox + ';padding:' + px(14) + ';margin:-' + px(14) + ' 0"' : '';
    return '<div class="cbx' + (frozen ? ' frozen' : '') + '" style="' + box.join(';') + '"><div class="cmv' + (mv ? ' ' + mv : '') + '"' + (mv ? ' style="' + delay + '"' : '') + '>' +
      rows.map(r => '<span class="ln"' + lineCss + '>' + r.map(word).join(' ') + '</span>').join('') + '</div></div>';
  }
  function fetchCapSpec(rw) {
    clearTimeout(capTimer);
    capTimer = setTimeout(async () => {
      const s = (info && info.settings) || {}, me = ++capReq, forClip = file;
      const body = { words: rw.map(w => ({ start: w.start, end: w.end, text: w.text })), duration: Math.max(1, ...rw.map(w => w.end)), caption_style: st.caption_style,
        caption_anim: s.caption_anim || 'highlight', caption_y: st.caption_y, layout: st.layout, top: st.top };
      for (const key of CAPTION_BRAND_KEYS) if (st[key] !== '' && st[key] != null) body[key] = st[key];
      for (const key of LOOK_KEYS) if (st[key] !== '' && st[key] != null) body[key] = st[key];
      let spec = null;
      try { spec = await req('/captions/preview', body); } catch (e) { spec = null; }
      if (me !== capReq || forClip !== file) return;          // a newer request is on its way, or another clip was opened
      capSpec = spec && Array.isArray(spec.groups) ? spec : null; capVer++; capKey = '';
      capReplay = capReplayNext && dragSnap === null; capReplayNext = false;
      drawCaption();
      if (tab === 'captions' && dragSnap === null && effSig() !== paneSig) drawPane();     // "Auto" values now known: show them
    }, 120);
  }
  function wireStage() {
    const stage = $('ed-stage');
    stage.addEventListener('pointerdown', e => { if (!st || !e.target.closest('#ed-cap')) return; stage.setPointerCapture(e.pointerId); dragStart(); stage._drag = true; });
    stage.addEventListener('pointermove', e => { if (!stage._drag) return; const b = stage.getBoundingClientRect(); st.caption_y = Math.round(clamp((e.clientY - b.top) / b.height * 1920, 400, 1750) / 10) * 10; drawCaption(); });
    const end = () => { if (stage._drag) { stage._drag = false; dragEnd(); } };
    stage.addEventListener('pointerup', end); stage.addEventListener('pointercancel', end);
  }

  // ---------- timeline: source context stays visible beside the edit
  function context() {
    const first = st.pieces[0], last = st.pieces.at(-1);
    return { lead: Math.min(15, first.start), trail: Math.min(15, Math.max(0, st.base - last.end)) };
  }
  function syncContext() {
    const { lead, trail } = context();
    for (const [id, seconds] of [['ed-source-lead', lead], ['ed-source-trail', trail]]) {
      const item = $(id);
      item.hidden = seconds < 0.05;
      item.style.flex = seconds + ' 1 0';
      item.textContent = seconds.toFixed(1) + 's';
    }
    return { lead, span: length() + lead + trail };
  }
  function drawTimeline() {
    const lane = $('ed-lane'); if (!st) { lane.innerHTML = ''; return; }
    sel = clamp(sel, 0, st.pieces.length - 1); const total = length();
    const grey = (id, label) => '<div class="ed-context" id="' + id + '" title="' + label + '"></div>';
    lane.innerHTML = grey('ed-source-lead', 'Available source before the clip') + st.pieces.map((p, i) => '<div class="ed-piece' + (i === sel ? ' on' : '') + '" data-p="' + i + '" style="flex:' + (p.end - p.start) + ' 1 0"><div class="ed-film"></div><i class="ed-h l" data-h="' + i + ':start"></i><i class="ed-h r" data-h="' + i + ':end"></i><b>' + (p.end - p.start).toFixed(1) + 's</b></div>').join('') + grey('ed-source-trail', 'Available source after the clip') + '<div class="ed-ph" id="ed-ph"></div>';
    const { lead, span } = syncContext();
    const r = rel(st.pieces); $('ed-capl').innerHTML = r.map(w => '<span style="left:' + (100 * (lead + w.start) / span) + '%;width:' + Math.max(0.4, 100 * (w.end - w.start) / span) + '%" title="' + esc(w.text) + '">' + esc(w.text) + '</span>').join('');
    $('ed-tl-note').textContent = st.pieces.length + ' piece' + (st.pieces.length > 1 ? 's' : '') + ' · ' + total.toFixed(1) + ' s' + (fits(st.pieces, true) ? '' : ' ⚠ length');
    markPlayhead(); fillFilm();
  }
  function markPlayhead() {
    if (!st) return;
    const { lead, trail } = context(), ph = $('ed-ph');
    if (ph) ph.style.left = (100 * (lead + vt) / Math.max(0.01, length() + lead + trail)) + '%';
    $('ed-clock').textContent = fmt(vt) + ' / ' + fmt(length());
  }
  async function fillFilm() {
    const me = ++token, films = [...document.querySelectorAll('#ed-lane .ed-film')], jobs = [], base = info.origin || info.source;
    films.forEach((f, i) => { const w = f.getBoundingClientRect().width || 120, n = Math.max(1, Math.round(w / 96)), p = st.pieces[i]; for (let k = 0; k < n; k++) { const s = document.createElement('span'); f.append(s); jobs.push([s, p.start + (k + .5) / n * (p.end - p.start)]); } });
    const vid = document.createElement('video'); vid.muted = true; vid.preload = 'auto'; vid.src = '/media/' + base.id;
    await new Promise(r => { vid.onloadeddata = r; vid.onerror = r; setTimeout(r, 5000); });
    if (!vid.videoWidth) return;
    const c = document.createElement('canvas'); c.width = 96; c.height = 54; const x = c.getContext('2d');
    for (const [span, t] of jobs) {
      if (me !== token) return; const key = base.id + ':' + t.toFixed(1); let u = thumbs.get(key);
      if (!u) { vid.currentTime = t; await new Promise(r => { vid.onseeked = r; setTimeout(r, 2500); }); try { x.drawImage(vid, 0, 0, 96, 54); u = c.toDataURL('image/jpeg', .55); thumbs.set(key, u); } catch (e) { u = ''; } }
      if (u && span.isConnected) span.style.backgroundImage = 'url(' + u + ')';
    }
  }
  function fits(ps, quiet) {
    const t = plen(ps), say = m => { if (!quiet) note(m); return false; };
    if (ps.some(p => !(p.end - p.start >= 0.2) || p.start < 0 || p.end > st.base + 0.05)) return say('A piece must be at least 0.2 s and inside the saved video (' + st.base.toFixed(0) + ' s).');
    if (t < 3 || t > 180) return say('The clip must be 3 to 180 seconds in total (now ' + t.toFixed(1) + ' s).');
    if (ps.length > 16) return say('At most 16 pieces.');
    if (!quiet) note(''); return true;
  }
  function splitHere() {
    if (!st) return; const l = locate(vt), p = st.pieces[l.i];
    if (!(l.src > p.start + 0.1 && l.src < p.end - 0.1)) { note('Move the playhead inside a piece first.'); return; }
    commit(() => { st.pieces.splice(l.i, 1, { start: p.start, end: l.src }, { start: l.src, end: p.end }); sel = l.i + 1; });
  }
  function snapTime(value, type) {
    if (!$('ed-snap').checked) return value;
    let closest = value, distance = 0.16;
    for (const word of st.words) {
      const edge = type === 'start' ? word.a : word.b;
      const delta = Math.abs(value - edge);
      if (delta < distance) { closest = edge; distance = delta; }
    }
    return closest;
  }
  function setPieceBoundary(edge) {
    if (!st) return;
    const current = locate(vt);
    const next = st.pieces.map(piece => ({ ...piece }));
    next[current.i][edge] = snapTime(current.src, edge);
    if (!fits(next, false)) return;
    if (playing) togglePlay();
    commit(() => { st.pieces = next; sel = current.i; vt = Math.min(vt, length()); });
    seekTo(vt);
  }
  function wireLane() {
    const lane = $('ed-lane'); let mode = null;
    const xToVt = e => {
      const b = lane.getBoundingClientRect(), { lead, trail } = context();
      return clamp((e.clientX - b.left) / b.width * (length() + lead + trail) - lead, 0, length());
    };
    lane.addEventListener('pointerdown', e => {
      if (!st) return; lane.setPointerCapture(e.pointerId);
      const h = e.target.closest('[data-h]');
      if (h) {
        if (playing) togglePlay();
        const [i, edge] = h.dataset.h.split(':'), { lead, trail } = context();
        mode = { kind: 'trim', i: Number(i), edge, x: e.clientX, p0: { ...st.pieces[Number(i)] },
          rate: (length() + lead + trail) / lane.getBoundingClientRect().width };
        dragStart(); return;
      }
      const pc = e.target.closest('[data-p]'); if (pc) sel = Number(pc.dataset.p);
      mode = { kind: 'scrub' }; seekTo(xToVt(e)); lane.querySelectorAll('.ed-piece').forEach((n, i) => n.classList.toggle('on', i === sel));
    });
    lane.addEventListener('pointermove', e => {
      if (!mode) return;
      if (mode.kind === 'scrub') { seekTo(xToVt(e)); return; }
      const dt = (e.clientX - mode.x) * mode.rate, p = st.pieces[mode.i];
      const time = snapTime(mode.p0[mode.edge] + dt, mode.edge);
      if (mode.edge === 'start') p.start = clamp(time, 0, p.end - 0.2); else p.end = clamp(time, p.start + 0.2, st.base);
      const el = lane.querySelectorAll('.ed-piece')[mode.i]; if (el) { el.style.flex = (p.end - p.start) + ' 1 0'; el.querySelector('b').textContent = (p.end - p.start).toFixed(1) + 's'; }
      syncContext();
    });
    const end = () => { if (!mode) return; const m = mode; mode = null; if (m.kind === 'trim') { if (!fits(st.pieces, false)) { st.pieces[m.i] = m.p0; dragSnap = null; afterChange(); return; } note(''); dragEnd(); seekTo(vt); } };
    lane.addEventListener('pointerup', end); lane.addEventListener('pointercancel', end);
  }
  function pieceAction(act) {
    if (!st) return; const next = st.pieces.map(p => ({ ...p })), i = sel;
    if (act === 'left' && i > 0) { [next[i - 1], next[i]] = [next[i], next[i - 1]]; sel = i - 1; }
    else if (act === 'right' && i < next.length - 1) { [next[i + 1], next[i]] = [next[i], next[i + 1]]; sel = i + 1; }
    else if (act === 'dup') { next.splice(i + 1, 0, { ...next[i] }); sel = i + 1; }
    else if (act === 'drop') { if (next.length < 2) { note('A clip needs at least one piece.'); return; } next.splice(i, 1); sel = Math.max(0, i - 1); }
    else return;
    if (fits(next, false)) commit(() => { st.pieces = next; });
  }

  // ---------- side panel: everything is a picture, a swatch or a chip
  const chip = (attrs, label, on) => '<button type="button" class="ed-chip' + (on ? ' on' : '') + '" ' + attrs + '>' + label + '</button>';
  // swatches for a colour key; `fallback` is the colour in use while the key is not set (shown ringed, not saved)
  function swatches(key, fallback) {
    const cur = String(st[key] || fallback || '').toUpperCase();
    return '<div class="ed-sw">' + COLORS.map(c => '<i role="button" tabindex="0" class="ed-swatch' + (cur === c ? ' on' : '') + '" data-color="' + key + ':' + c + '" style="background:' + c + '" aria-label="' + c + '"></i>').join('') +
      '<input type="color" class="ed-cp" data-key="' + key + '" value="' + esc(/^#[0-9A-F]{6}$/.test(cur) ? cur.toLowerCase() : '#ffffff') + '" title="Any colour"></div>';
  }
  // ---------- Captions tab: presets, then compact groups (closed groups show their current value in one line)
  // the value a look control shows: what the clip has, else what the export would use now (from the preview), else the default
  function eff(k) {
    const v = st[k]; if (v !== '' && v != null) return v;
    const sp = capSpec;
    return {
      caption_lines: 1, caption_case: sp ? ({ upper: 'upper', lower: 'lower', mixed: 'normal' })[sp.case] : 'upper', caption_width: sp ? Math.round(sp.safe_width / 10.8) : 91,
      caption_outline_w: sp ? Math.round(sp.outline_w) : 5, caption_shadow: '', caption_shadow_d: 4, caption_bg: 'none', caption_bg_c: '#000000', caption_bg_a: sp && sp.bg_alpha != null ? sp.bg_alpha : BG_ALPHA_DEFAULT,
      caption_hl: 'color', caption_in: '', caption_reveal: sp ? (sp.highlight ? sp.reveal : '') : 'line', caption_star: false,
    }[k];
  }
  const effSig = () => JSON.stringify([LOOK_KEYS.map(eff), capSpec && [capSpec.rest, capSpec.active, capSpec.outline_color]]);
  const touch = k => { if (LOOK_KEYS.includes(k) && !st.touched.includes(k)) st.touched.push(k); };
  const setLook = (k, v) => { st[k] = v; touch(k); };
  const sameVal = (a, b) => String(a == null ? '' : a).toUpperCase() === String(b == null ? '' : b).toUpperCase();
  const presetOn = name => { const p = capPresets && capPresets[name]; return !!p && Object.entries(p).every(([k, v]) => sameVal(st[k], v)); };
  // false when the presets failed or are not loaded yet (they are fetched again): nothing changed, EditorApi.onPresets says when
  function applyPreset(name) {
    const p = capPresets && capPresets[name]; if (!p) { if (!capPresets) loadCapPresets(); return false; }
    // the look options the preset does not set go back to unset (the style's own look), as on Create clips: Karaoke after Hype has no stars
    commit(() => { for (const k of LOOK_KEYS) if (!(k in p) && st[k] !== '') { st[k] = ''; touch(k); } for (const [k, v] of Object.entries(p)) { st[k] = v; touch(k); } st.captions = true; });
    const tile = document.querySelector('#ed-pane [data-cpreset="' + name + '"]');
    if (tile) { tile.classList.add('just'); setTimeout(() => tile.classList.remove('just'), 900); }
    note('✓ ' + ((CAPTION_PRESETS.find(x => x[0] === name) || [, name])[1]) + ' preset applied. Change any control below to adjust it.');
    return true;
  }
  // f runs once the caption presets are loaded (soon, when they already are)
  const onPresets = f => { if (typeof f !== 'function') return; if (capPresets) setTimeout(f, 0); else { presetWaiters.push(f); loadCapPresets(); } };
  window.EditorApi = { applyPreset, onPresets, touch, length: () => length(), file: () => file, state: () => st, commit, seek: t => seekTo(t), paint: () => paint() };
  // a small sample of the preset: its font, colours, outline, shadow, background and how the spoken word shows
  function presetDemo(p) {
    const cs = t => caseText(p.caption_case === 'normal' ? 'mixed' : p.caption_case, t), ow = Number(p.caption_outline_w) || 0;
    const base = ['font-family:\'' + (STYLE_FONT[p.caption_style] || 'Poppins Black') + '\',sans-serif', 'color:' + p.caption_color,
      ow && p.caption_bg !== 'line' ? '-webkit-text-stroke:' + Math.min(2.4, ow * .34).toFixed(2) + 'px ' + p.caption_outline : '', 'paint-order:stroke fill',
      p.caption_shadow === 'hard' ? 'text-shadow:1.5px 1.5px 0 ' + p.caption_outline : p.caption_shadow === 'soft' ? 'text-shadow:0 2px 4px rgba(0,0,0,.75)' : ''].filter(Boolean).join(';');
    const hi = { color: 'color:' + p.caption_active, pill: 'color:#000;background:' + p.caption_active + ';border-radius:5px;padding:0 3px;-webkit-text-stroke:0',
      under: 'color:' + p.caption_active + ';box-shadow:inset 0 -2px ' + p.caption_active, scale: 'color:' + p.caption_active + ';display:inline-block;transform:scale(1.15)' }[p.caption_hl] || '';
    const words = '<span style="' + base + '">' + esc(cs('So')) + ' </span><span style="' + base + ';' + hi + '">' + esc(cs('good')) + '</span>';
    return '<span class="demo"' + (p.caption_bg === 'line' ? ' style="background:rgba(0,0,0,.75);padding:1px 6px;border-radius:3px"' : '') + '>' + words + '</span>';
  }
  // segmented choice; buttons carry data-cl (caption look key) + data-v, or `attr`="value" for the older handlers (data-size, data-words)
  const seg = (key, opts, cur, attr) => '<div class="ed-seg" role="group">' + opts.map(([v, label, title]) => '<button type="button" ' + (attr ? attr + '="' + esc(v) + '"' : 'data-cl="' + key + '" data-v="' + esc(v) + '"') +
    (sameVal(cur, v) ? ' class="on" aria-pressed="true"' : ' aria-pressed="false"') + (title ? ' title="' + esc(title) + '"' : '') + '>' + label + '</button>').join('') + '</div>';
  const field = (label, body, off) => '<div class="ed-field' + (off ? ' off' : '') + '"><span>' + label + '</span><div class="ed-ctl">' + body + '</div></div>';
  const LOOK_UNIT = { caption_width: '%', caption_bg_a: '%' };
  const lookOut = (k, v) => v + (LOOK_UNIT[k] || '');
  const LOOK_NAME = { caption_width: 'Max width', caption_outline_w: 'Outline width', caption_shadow_d: 'Shadow distance', caption_bg_a: 'Background opacity' };
  const slider = (k, min, max, off) => { const v = Number(eff(k)); return '<div class="ed-range"><input type="range" data-range="' + k + '" min="' + min + '" max="' + max + '" step="1" value="' + v + '"' + (off ? ' disabled' : '') +
    ' aria-label="' + LOOK_NAME[k] + '"><output>' + lookOut(k, v) + (st[k] === '' ? '<small> auto</small>' : '') + '</output></div>'; };
  const grp = (id, title, summary, body) => '<details class="ed-grp" data-grp="' + id + '"' + (openGroups.has(id) ? ' open' : '') + '><summary><b>' + title + '</b><span class="ed-sum">' + summary + '</span></summary><div class="ed-grp-body">' + body + '</div></details>';
  const dot = c => '<i class="ed-dot" style="background:' + esc(c) + '"></i>';
  const HL = [['color', 'Colour'], ['pill', 'Pill'], ['under', 'Underline'], ['scale', 'Bigger']];
  const SHADOWS = [['', 'Style', 'The caption style\'s own shadow'], ['off', 'Off'], ['soft', 'Soft'], ['hard', 'Hard']];
  const BGS = [['none', 'None'], ['line', 'Bar behind line'], ['word', 'Box per word']];
  const APPEAR = [['', 'Style', 'The caption style\'s own motion'], ['pop', 'Pop'], ['bounce', 'Bounce'], ['fade', 'Fade'], ['slide', 'Slide line'], ['none', 'Instant']];
  const REVEAL = [['line', 'Whole line, spoken word lit'], ['spoken', 'One by one, as spoken']];
  const CASES = [['upper', 'UPPER'], ['normal', 'Normal'], ['lower', 'lower']];
  const label = (list, v) => { const f = list.find(x => sameVal(x[0], v)); return f ? f[1] : esc(v); };
  function captionsPane() {
    const sp = capSpec, words = Number(st.caption_max_words) || (st.caption_style === 'oneword' ? 1 : 3), lines = Number(eff('caption_lines')) || 1;
    const shadow = eff('caption_shadow'), bg = eff('caption_bg'), font = st.caption_font || STYLE_FONT[st.caption_style] || '';
    const sizeName = (SIZES.find(([, v]) => Number(st.caption_size) === v) || ['Auto'])[0];
    const matched = CAPTION_PRESETS.find(([k]) => presetOn(k));
    const presets = capPresets ? '<div class="ed-styles ed-presets">' + CAPTION_PRESETS.filter(([k]) => capPresets[k]).map(([k, name]) => '<button type="button" class="ed-style ed-preset' + (presetOn(k) ? ' on' : '') + '" data-cpreset="' + k + '" aria-pressed="' + presetOn(k) + '">' + presetDemo(capPresets[k]) + '<small>' + name + '</small></button>').join('') + '</div>' +
      '<p class="ed-hint">A preset fills in the controls below; change any of them after.</p>' : '<p class="muted">Loading presets…</p>';
    const styleGrid = '<div class="ed-styles">' + Object.entries(STYLES).map(([k, [n, base, hi]]) => '<button type="button" class="ed-style' + (st.caption_style === k ? ' on' : '') + '" data-style="' + k + '"><span class="demo"><span style="' + base + '">YOUR </span><span style="' + base + ';' + hi + '">STORY</span></span><small>' + n + '</small></button>').join('') + '</div>' +
      '<p class="ed-hint">The base look the options below change. Presets pick one for you.</p>';
    const fontSel = '<select class="ed-sel" data-key="caption_font" aria-label="Caption font"><option value="">Auto (' + esc(STYLE_FONT[st.caption_style] || 'style font') + ')</option>' +
      FONTS.map(f => '<option value="' + esc(f) + '"' + (st.caption_font === f ? ' selected' : '') + ' style="font-family:\'' + f + '\'">' + esc(f) + '</option>').join('') + '</select>';
    const text = field('Font', fontSel) +
      field('Size', seg('', SIZES.map(([n, v]) => [String(v), n]).concat([['', 'Auto']]), st.caption_size === '' ? '' : String(st.caption_size), 'data-size')) +
      field('Words per line', seg('', [1, 2, 3, 4, 5, 6].map(v => [String(v), String(v)]), String(words), 'data-words')) +
      field('Lines', seg('caption_lines', [['1', '1'], ['2', '2']], String(lines))) +
      field('Letters', seg('caption_case', CASES, eff('caption_case'))) +
      field('Max width', slider('caption_width', 60, 92));
    const colour = field('Text', swatches('caption_color', sp && sp.rest)) + field('Spoken word', swatches('caption_active', sp && sp.active)) +
      field('Spoken word shows as', seg('caption_hl', HL, eff('caption_hl')));
    const edges = field('Outline', slider('caption_outline_w', 0, 10)) + field('Outline colour', swatches('caption_outline', sp && sp.outline_color)) +
      field('Shadow', seg('caption_shadow', SHADOWS, shadow)) + field('Shadow distance', slider('caption_shadow_d', 0, 10, shadow !== 'soft' && shadow !== 'hard'), shadow !== 'soft' && shadow !== 'hard');
    const back = field('Background', seg('caption_bg', BGS, bg)) + field('Colour', swatches('caption_bg_c', '#000000'), bg === 'none') + field('Opacity', slider('caption_bg_a', 20, 100, bg === 'none'), bg === 'none');
    const motion = field('Words appear', seg('caption_in', APPEAR, eff('caption_in'))) + field('Show words', seg('caption_reveal', REVEAL, eff('caption_reveal')));
    const profiles = '<div class="ed-row"><select id="ed-brand-profile" class="ed-sel" aria-label="Saved caption profile"><option value="">Choose saved profile</option>' +
      Object.keys(captionProfiles).map(name => '<option value="' + esc(name) + '">' + esc(name) + '</option>').join('') + '</select></div>' +
      '<div class="ed-row"><input type="text" id="ed-brand-name" class="ed-text" maxlength="60" placeholder="Profile name" aria-label="Caption profile name"><button type="button" id="ed-brand-save" class="mini-btn">Save current look</button></div>';
    const out = '<div class="ed-capon"><label class="ed-chk"><input type="checkbox" data-key="captions"' + (st.captions ? ' checked' : '') + '> Captions on</label>' +
      '<label class="ed-chk" title="Uses the facecam: lines said while the streamer lips are still (game cutscenes, NPCs) are left out. Applies when you press Apply."><input type="checkbox" data-key="streamer_only"' + (st.streamer_only ? ' checked' : '') + '> Streamer-only (lip check, experimental)</label>' +
      '<label class="ed-chk" title="Swear words get a star for a vowel in the captions, like SH*T. Hype turns this on."><input type="checkbox" data-cl="caption_star"' + (eff('caption_star') === true ? ' checked' : '') + '> Star out swear words (SH*T)</label></div>' +
      '<div class="ed-capctl' + (st.captions ? '' : ' dim') + '">' +
      grp('presets', 'Presets', matched ? matched[1] : 'Custom look', presets) +
      grp('style', 'Base style', esc((STYLES[st.caption_style] || ['?'])[0]), styleGrid) +
      grp('text', 'Text', esc([font, sizeName, words + (words === 1 ? ' word' : ' words'), lines + (lines === 1 ? ' line' : ' lines'), label(CASES, eff('caption_case')), eff('caption_width') + '%'].join(' · ')), text) +
      grp('colour', 'Colour', dot(st.caption_color || (sp && sp.rest) || '#FFFFFF') + dot(st.caption_active || (sp && sp.active) || '#FFE14A') + ' Spoken word: ' + label(HL, eff('caption_hl')).toLowerCase(), colour) +
      grp('edges', 'Edges &amp; shadow', esc('Outline ' + eff('caption_outline_w') + ' · Shadow ' + (shadow === '' ? 'style' : String(shadow).toLowerCase() + (shadow === 'off' ? '' : ' ' + eff('caption_shadow_d')))), edges) +
      grp('background', 'Background', bg === 'none' ? 'None' : dot(eff('caption_bg_c')) + ' ' + label(BGS, bg) + ' · ' + esc(eff('caption_bg_a')) + '%', back) +
      grp('motion', 'Motion', label(APPEAR, eff('caption_in')) + ' · ' + ({ spoken: 'one by one', line: 'whole line' }[eff('caption_reveal')] || 'whole line, nothing lit'), motion) +
      grp('profiles', 'Saved looks', Object.keys(captionProfiles).length + ' saved', profiles) + '</div>' +
      '<p class="ed-hint">Tip: drag the captions on the preview to move them.</p>';
    paneSig = effSig();
    return out;
  }
  const presetNote = () => { const n = PRESETS.find(p => p[0] === st.preset); if (!n) return '9:16 · 1080p · 30 fps · H.264.'; const l = length(); return n[1] + ': 9:16 · 1080p · 30 fps. ' + (l > n[2] ? '⚠ This clip is ' + Math.round(l) + ' s; limit ' + n[2] + ' s.' : 'Length fine (' + Math.round(l) + ' of ' + n[2] + ' s).'); };
  function drawPane() {
    document.querySelectorAll('#ed-tabs [data-tab]').forEach(b => b.classList.toggle('on', b.dataset.tab === tab));
    const pane = $('ed-pane'); if (!st) { pane.innerHTML = '<p class="muted">Pick a clip on the left.</p>'; return; }
    if (tab === 'captions') {
      pane.innerHTML = captionsPane();
    } else if (tab === 'framing') {
      pane.innerHTML = '<h4>Layout</h4><div class="ed-lays">' + LAYOUTS.map(([k, n]) => '<button type="button" class="ed-lay' + (st.layout === k ? ' on' : '') + '" data-layout="' + k + '">' + layoutSvg(k) + '<small>' + n + '</small></button>').join('') + '</div>' +
        '<div class="ed-row">' + chip('data-halfhalf="1" title="Streamer on the top half, game on the bottom half, 3:4"', '▣ Half + half', isHalf(st)) + '</div>' +
        '<h4>Camera and game boxes: drag a box, drag its corner to resize</h4><div class="ed-framewrap"><canvas id="ed-frame" class="ed-frame"></canvas></div>' +
        '<h4>Shape</h4><div class="ed-row">' + ASPECTS.map(([k, n]) => chip('data-aspect="' + k + '"', n, st.aspect === k)).join('') + '</div>' +
        '<h4>Export for</h4><div class="ed-row">' + PRESETS.map(([k, n]) => chip('data-preset="' + k + '"', n, st.preset === k)).join('') + '</div><p class="muted">' + presetNote() + '</p>';
      drawFrame();
    } else if (tab === 'frame' && window.FrameDraw) { pane.innerHTML = FrameDraw.pane(st, info);
    } else if (tab === 'heading' && window.HeadDraw) { pane.innerHTML = HeadDraw.pane(st, info);
    } else if (tab === 'hype' && window.HypeDraw) { pane.innerHTML = HypeDraw.pane(st, info);
    } else if (tab === 'audio') {
      pane.innerHTML = '<h4>Volume</h4><div class="ed-row">' + VOLUMES.map(([n, v]) => chip('data-vol="' + v + '"', (v === 0 ? '🔇 ' : '🔊 ') + n, st.voice_volume === v)).join('') + '</div>' +
        '<label class="ed-chk"><input type="checkbox" data-key="fade_inout"' + (st.fade_inout ? ' checked' : '') + '> Fade in and out</label>';
    } else {
      pane.innerHTML = '<h4>At the playhead</h4><div class="ed-row">' +
        [['hit','Bass hit'],['sweep','Sweep'],['flash','Flash']].map(([value,label]) => chip('data-cue="' + value + '"',label,false)).join('') + '</div>' +
        (st.effect_cues || []).map((cue,i) => '<div class="ed-row"><span>' + fmt(cue.at) + ' · ' + ({hit:'Bass hit',sweep:'Sweep',flash:'Flash'})[cue.kind] +
          '</span><button type="button" class="mini-btn" data-delete-cue="' + i + '">Remove</button></div>').join('') +
        '<h4>Look recipes</h4><div class="ed-row">' +
        Object.entries(RECIPES).map(([value,recipe]) => chip('data-recipe="' + value + '"',recipe.label,st.recipe === value)).join('') + '</div>' +
        '<label class="ed-chk"><input type="checkbox" data-key="clip_progress"' + (st.clip_progress ? ' checked' : '') + '> Clip progress bar</label>' +
        '<label class="ed-chk"><input type="checkbox" data-key="loop_end"' + (st.loop_end ? ' checked' : '') + '> Blend the ending into the opening frame</label>' +
        '<h4>Censor spoken words</h4><div class="ed-row">' + [['off','Off'],['mute','Mute'],['bleep','Bleep'],['bar','Mute + bar'],['blur','Mute + blur']].map(([value,label]) => chip('data-censor="' + value + '"',label,(st.censor_mode || 'off') === value)).join('') + '</div>' +
        '<label>Words to censor<input type="text" data-key="censor_words" maxlength="1000" placeholder="Separate words with commas" value="' + esc(st.censor_words) + '"></label>' +
        '<h4>Camera look</h4><div class="ed-row">' + LOOKS.map(([n, b, c, s, k]) => chip('data-look="' + [b, c, s, k].join(',') + '"', n, st.cam_brightness === b && st.cam_contrast === c && st.cam_saturation === s && st.cam_clarity === k)).join('') + '</div>';
    }
  }

  // camera / game boxes on the source frame
  function drawFrame() {
    const c = $('ed-frame'), v = $('ed-src'); if (!c || !st) return;
    const ar = v.videoWidth ? v.videoWidth / v.videoHeight : 16 / 9, w = (c.parentElement.clientWidth || 280); c.width = Math.round(w); c.height = Math.round(w / ar);
    const x = c.getContext('2d'); if (v.readyState >= 2 && v.videoWidth) x.drawImage(v, 0, 0, c.width, c.height); else { x.fillStyle = '#111'; x.fillRect(0, 0, c.width, c.height); }
    [['game', '#ff3d9a', 'GAME'], ['cam', '#18e0ff', 'CAM']].forEach(([k, col, name]) => {
      const r = st[k]; x.lineWidth = 3; x.strokeStyle = col; x.fillStyle = col + '22'; x.fillRect(r.x * c.width, r.y * c.height, r.w * c.width, r.h * c.height); x.strokeRect(r.x * c.width, r.y * c.height, r.w * c.width, r.h * c.height);
      x.fillStyle = col; x.font = 'bold 12px sans-serif'; x.fillText(name, r.x * c.width + 6, r.y * c.height + 15); x.fillRect((r.x + r.w) * c.width - 12, (r.y + r.h) * c.height - 12, 12, 12);
    });
  }
  document.addEventListener('pointerdown', e => {
    const c = e.target.closest && e.target.closest('#ed-frame'); if (!c || !st) return; c.setPointerCapture(e.pointerId);
    const b = c.getBoundingClientRect(), px = (e.clientX - b.left) / b.width, py = (e.clientY - b.top) / b.height;
    for (const k of ['cam', 'game']) {
      const r = st[k], corner = Math.abs(px - (r.x + r.w)) < 16 / b.width && Math.abs(py - (r.y + r.h)) < 16 / b.height, inside = px >= r.x && px <= r.x + r.w && py >= r.y && py <= r.y + r.h;
      if (corner || inside) { c._d = { k, resize: corner, px, py, r0: { ...r } }; dragStart(); return; }
    }
  });
  document.addEventListener('pointermove', e => {
    const c = $('ed-frame'); if (!c || !c._d || !st) return; const d = c._d, b = c.getBoundingClientRect(), px = (e.clientX - b.left) / b.width, py = (e.clientY - b.top) / b.height, r = st[d.k];
    if (d.resize) { r.w = clamp(d.r0.w + px - d.px, .05, 1 - r.x); r.h = clamp(d.r0.h + py - d.py, .05, 1 - r.y); }
    else { r.x = clamp(d.r0.x + px - d.px, 0, 1 - r.w); r.y = clamp(d.r0.y + py - d.py, 0, 1 - r.h); }
    drawFrame(); paint();
  });
  document.addEventListener('pointerup', () => { const c = $('ed-frame'); if (c && c._d) { c._d = null; dragEnd(); } });

  function onClick(e) {
    if (!st) return;
    if (window.FrameDraw && FrameDraw.event(e, st, commit)) return;
    if (window.HeadDraw && HeadDraw.event(e, st, commit, paint)) return;
    if (window.HypeDraw && HypeDraw.event(e, st, commit, paint)) return;
    const q = sel2 => e.target.closest(sel2); let b;
    if ((b = q('.ed-grp > summary'))) { const d = b.parentElement; if (d.open) openGroups.delete(d.dataset.grp); else openGroups.add(d.dataset.grp); saveGroups(); return; }
    if ((b = q('[data-cpreset]'))) applyPreset(b.dataset.cpreset);
    else if ((b = q('button[data-cl]'))) {
      const k = b.dataset.cl, v = b.dataset.v === '' ? '' : LOOK_NUM.has(k) ? Number(b.dataset.v) : b.dataset.v;
      if (sameVal(st[k] === '' ? eff(k) : st[k], v)) { if (st[k] === '') note('Already the style\'s look: nothing to change.'); return; }
      commit(() => setLook(k, v));
    }
    else if ((b = q('[data-style]'))) commit(() => { st.caption_style = b.dataset.style; });
    else if ((b = q('[data-layout]'))) commit(() => { st.layout = b.dataset.layout; });
    else if ((b = q('[data-halfhalf]'))) commit(() => { st.layout = 'stack'; st.top = HALF.top; st.aspect = HALF.aspect; });
    else if ((b = q('[data-size]'))) commit(() => { st.caption_size = b.dataset.size ? Number(b.dataset.size) : ''; });
    else if ((b = q('[data-words]'))) commit(() => { st.caption_max_words = Number(b.dataset.words); });
    else if ((b = q('[data-font]'))) commit(() => { st.caption_font = b.dataset.font; });
    else if ((b = q('[data-color]'))) {
      const [k, c] = b.dataset.color.split(':');
      if (LOOK_KEYS.includes(k) && st[k] === '' && sameVal(eff(k), c)) { note('Already the style\'s look: nothing to change.'); return; }
      commit(() => { st[k] = (st[k] || '').toUpperCase() === c ? '' : c; touch(k); });
    }
    else if ((b = q('[data-aspect]'))) commit(() => { st.aspect = b.dataset.aspect; });
    else if ((b = q('[data-preset]'))) commit(() => { st.aspect = 'vertical'; st.resolution = 1080; st.fps = 30; st.preset = b.dataset.preset; });
    else if ((b = q('[data-vol]'))) commit(() => { st.voice_volume = Number(b.dataset.vol); });
    else if ((b = q('[data-censor]'))) commit(() => { st.censor_mode = b.dataset.censor; });
    else if ((b = q('[data-cue]'))) {
      if ((st.effect_cues || []).length >= 16) { note('At most 16 effects per clip.'); return; }
      const at = Number(Math.min(vt,Math.max(0,length()-.05)).toFixed(3));
      commit(() => { st.effect_cues = [...(st.effect_cues || []),{ kind:b.dataset.cue,at }]; });
    }
    else if ((b = q('[data-delete-cue]'))) commit(() => { st.effect_cues.splice(Number(b.dataset.deleteCue),1); });
    else if ((b = q('[data-recipe]'))) commit(() => {
      const { label, ...recipe } = RECIPES[b.dataset.recipe];
      Object.assign(st, recipe, { captions: true, recipe: b.dataset.recipe });
    });
    else if (q('#ed-brand-save')) saveCaptionProfile();
    else if ((b = q('[data-look]'))) commit(() => { const [br, co, sa, cl] = b.dataset.look.split(',').map(Number); st.cam_brightness = br; st.cam_contrast = co; st.cam_saturation = sa; st.cam_clarity = cl; });
    else if ((b = q('[data-pa]'))) pieceAction(b.dataset.pa);
    else if ((b = q('[data-seek]'))) seekTo(Number(b.dataset.seek));
    else if ((b = q('[data-del]'))) commit(() => { st.words.splice(Number(b.dataset.del), 1); });
    else if ((b = q('[data-cut-word]'))) cutWord(Number(b.dataset.piece), Number(b.dataset.cutWord));
  }
  function onChange(e) {
    if (!st) return; const t = e.target;
    if (window.FrameDraw && FrameDraw.event(e, st, commit)) return;
    if (window.HeadDraw && HeadDraw.event(e, st, commit, paint)) return;
    if (window.HypeDraw && HypeDraw.event(e, st, commit, paint)) return;
    if (t.id === 'ed-brand-profile') {
      const profile = Object.hasOwn(captionProfiles, t.value) ? captionProfiles[t.value] : null;
      if (profile) {
        commit(() => { for (const key of CAPTION_BRAND_KEYS) st[key] = profile[key] || ''; });
        note('Caption profile applied.');
      }
      return;
    }
    if (t.matches('#ed-words [data-word]')) { const i = Number(t.dataset.word), text = t.value.trim(); if (!text) commit(() => { st.words.splice(i, 1); }); else if (text !== st.words[i].text) { const old = st.words[i].text; commit(() => { st.words[i].text = text; }); askAlways(old, text); } return; }
    // a slider or colour picker was live-previewed while it moved (onInput): its release is one undo step
    if ((t.dataset.range || t.type === 'color') && dragSnap !== null) { colourDrag = null; dragEnd(); return; }
    if (t.type === 'checkbox' && t.dataset && t.dataset.cl) {      // caption look on/off (Star out swear words)
      const on = t.checked; commit(() => setLook(t.dataset.cl, on));
      note(on ? '✓ Swear words are starred in the captions (SH*T).' : '✓ Swear words show as they are said.'); return;
    }
    const key = t.dataset && t.dataset.key; if (!key) return;
    const value = t.type === 'checkbox' ? t.checked : (t.type === 'color' ? t.value.toUpperCase() : t.value); if (st[key] === value) return; commit(() => { st[key] = value; touch(key); });
  }
  // sliders and colour pickers update the preview while they move, without re-drawing the panel under the pointer
  let colourDrag = null;
  function onInput(e) {
    const t = e.target; if (!st || !t.dataset) return;
    const k = t.dataset.range || (t.type === 'color' && t.dataset.key) || ''; if (!k) return;
    if (dragSnap === null) {
      dragStart();
      // the colour dialog can close without a change event (cancel): finish the drag when the picker loses focus
      if (!t.dataset.range) { colourDrag = t; t.addEventListener('blur', () => { if (colourDrag === t && dragSnap !== null) { colourDrag = null; dragEnd(); } }, { once: true }); }
    }
    if (t.dataset.range) { setLook(k, Number(t.value)); const out = t.parentElement.querySelector('output'); if (out) out.textContent = lookOut(k, Number(t.value)); }
    else { st[k] = t.value.toUpperCase(); touch(k); t.closest('.ed-sw')?.querySelectorAll('.ed-swatch.on').forEach(s => s.classList.remove('on')); }
    drawCaption(); updateButtons();
  }

  // ---------- your words (glossary): fix a word once, every future caption, hook and title spells it right
  const strip = t => String(t).replace(/^(?:[^\wऀ-ॿ]|[।॥])+|(?:[^\wऀ-ॿ]|[।॥])+$/g, '');   // ।॥ are punctuation
  let gloss = [];
  function drawGloss() {
    const box = $('ed-gloss'); if (!box) return;
    box.innerHTML = gloss.length ? gloss.map(g => '<span class="gl"><s>' + esc(g.from) + '</s><i>→</i><b>' + esc(g.to) + '</b><button type="button" data-glrm="' + esc(g.from) + '" title="Stop fixing this word">✕</button></span>').join('')
      : '<p class="muted">No words yet. Change a word in the transcript and press <b>Always fix</b>, or add one here.</p>';
  }
  async function loadGloss() { try { gloss = (await req('/glossary')).words || []; } catch (e) { gloss = []; } drawGloss(); }
  async function saveGloss(from, to) {
    try { gloss = (await req('/glossary', { from, to })).words; drawGloss(); return true; }
    catch (e) { const a = $('ed-fixask'); a.hidden = false; a.innerHTML = '<span class="ed-note">' + esc(e.message) + '</span>'; return false; }
  }
  function askAlways(oldText, newText) {
    const from = strip(oldText), to = strip(newText), a = $('ed-fixask'); if (!a || !from || !to || from === to) return;
    const same = st.words.filter(w => strip(w.text).toLowerCase() === from.toLowerCase()).length;
    a.hidden = false; a.dataset.from = from; a.dataset.to = to;
    a.innerHTML = '<span>Always write <s>' + esc(from) + '</s> as <b>' + esc(to) + '</b>?' + (same ? ' <small>(' + same + ' more in this clip)</small>' : '') + '</span>' +
      '<button type="button" class="mini-btn hot" data-fix="always">Always fix</button><button type="button" class="mini-btn" data-fix="once">Only here</button>';
  }
  async function fixAnswer(kind) {
    const a = $('ed-fixask'), from = a.dataset.from, to = a.dataset.to; a.hidden = true; if (kind !== 'always') return;
    if (!(await saveGloss(from, to))) return;
    if (st.words.some(w => strip(w.text).toLowerCase() === from.toLowerCase()))
      commit(() => { st.words.forEach(w => { if (strip(w.text).toLowerCase() === from.toLowerCase()) w.text = w.text.replace(strip(w.text), to); }); });
  }
  document.addEventListener('click', async e => {
    const f = e.target.closest('#ed-fixask [data-fix]'); if (f) { fixAnswer(f.dataset.fix); return; }
    const rm = e.target.closest('[data-glrm]'); if (rm) { try { gloss = (await req('/glossary/remove', { from: rm.dataset.glrm })).words; } catch (x) { } drawGloss(); return; }
    if (e.target.closest('#ed-gl-add')) { const fr = $('ed-gl-from'), to = $('ed-gl-to'); if (fr.value.trim() && to.value.trim() && await saveGloss(fr.value.trim(), to.value.trim())) { fr.value = ''; to.value = ''; } }
  });
  setTimeout(loadGloss, 0);

  // ---------- transcript (words as chips; click to jump, edit, remove)
  function cutWord(pieceIndex, wordIndex) {
    const piece = st.pieces[pieceIndex], word = st.words[wordIndex];
    if (!piece || !word) return;
    const a = Math.max(piece.start, word.a), b = Math.min(piece.end, word.b);
    if (a >= b) return;
    const keep = [];
    if (a - piece.start >= .2) keep.push({ start: piece.start, end: a });
    if (piece.end - b >= .2) keep.push({ start: b, end: piece.end });
    const next = st.pieces.slice();
    next.splice(pieceIndex, 1, ...keep);
    if (!fits(next, false)) return;
    if (playing) togglePlay();
    commit(() => { st.pieces = next; sel = Math.min(pieceIndex, next.length - 1); vt = Math.min(vt, length()); });
    seekTo(vt);
  }
  function drawTranscript() {
    const box = $('ed-words'); if (!st) { box.innerHTML = ''; return; }
    const rw = rel(st.pieces);
    box.innerHTML = rw.length ? rw.map(w => '<span class="w"><button type="button" class="seek" data-seek="' + w.start.toFixed(2) + '" title="Jump here">▸</button><input value="' + esc(w.text) + '" data-word="' + w.i + '" size="' + Math.max(2, w.text.length) + '" aria-label="Word"><button type="button" class="del" data-del="' + w.i + '" title="Remove caption word only">✕</button><button type="button" class="cut-word" data-cut-word="' + w.i + '" data-piece="' + w.piece + '" title="Cut this word from the video" aria-label="Cut ' + esc(w.text) + ' from video">✂</button></span>').join('') : '<p class="muted">This clip has no saved transcript.</p>';
  }

  function updateButtons() {
    $('ed-undo').disabled = !undo.length; $('ed-redo').disabled = !redo.length;
    // while an Apply runs the button stays locked: clicking it again used to start a second job and duplicate every clip
    const locked = exporting || busy.has(file);
    $('ed-reset').disabled = !dirty() || locked; $('ed-export').disabled = !dirty() || locked;
    $('ed-export').textContent = locked ? 'Updating this clip…' : dirty() ? 'Export changes' : 'No changes yet';
    const tracks = $('ed-export-tracks');
    tracks.hidden = !info || ['blur', 'fill', 'game'].includes(info.settings?.layout || 'blur');
    $('ed-reaction-gif').disabled = !file;
  }

  async function exportTracks() {
    if (!file) return;
    const button = $('ed-export-tracks');
    if (dirty()) { note('Export your changes first to include them in the editing tracks.'); return; }
    button.disabled = true;
    note('Preparing gameplay, facecam and XML…');
    try {
      const result = await req('/editor-export', { file });
      const download = document.createElement('a');
      download.href = result.download;
      download.download = 'Clipynator-editing-tracks.zip';
      download.click();
      note('Editing tracks ready. Extract the ZIP and import the XML.');
    } catch (error) {
      note(error.message);
    } finally {
      button.disabled = false;
    }
  }
  // the clip's look as its creator's saved style (creators.py OPT_KEYS); ?only=1 so the Create-clips screen is not mixed in
  const STYLE_KEYS_FOR_CREATOR = ['caption_style', 'caption_font', 'caption_size', 'caption_color', 'caption_active', 'caption_outline', 'caption_max_words',
    'resolution', 'fps', 'layout', 'aspect', 'hook_enabled', 'hook_style', 'fade_inout', 'top', 'cam', 'game',
    'cam_brightness', 'cam_contrast', 'cam_saturation', 'cam_clarity', ...LOOK_KEYS];
  // a clip from a channel that isn't one of the saved creators (a fan or re-upload channel): pick whose style to save
  let creatorRows = null;
  async function fillCreatorPick() {
    const sel = $('ed-pick-creator'), keep = sel.value;
    try { if (!creatorRows) creatorRows = ((await req('/creators')).creators || []).map(c => ({ id: c.id, name: c.display_name || c.name })); }
    catch (e) { return; }
    sel.innerHTML = '<option value="">choose a creator…</option>' + creatorRows.map(c => '<option value="' + esc(c.id) + '">' + esc(c.name) + '</option>').join('');
    sel.value = creatorRows.some(c => c.id === keep) ? keep : '';
    $('ed-save-pick').disabled = !sel.value;
  }
  async function saveStyle(quiet, target) {
    const who = target || (info && info.creator);
    if (!st || !who) return;
    const opts = { cam_auto: false };
    if (window.FrameDraw) Object.assign(opts, FrameDraw.changes(st));
    if (window.HeadDraw) Object.assign(opts, HeadDraw.changes(st));
    if (window.HypeDraw) Object.assign(opts, HypeDraw.styleChanges(st));
    STYLE_KEYS_FOR_CREATOR.forEach(k => { if (st[k] !== undefined && st[k] !== '') opts[k] = st[k]; });
    if (!opts.caption_shadow) opts.caption_shadow = 'off';      // creator styles saved from now on carry the no-shadow default
    await req('/creators/' + who.id + '/layout?only=1', opts);
    if (!quiet) note('✓ Saved as ' + who.name + '\'s style. Their upcoming clips use it.');
  }

  async function exportNow() {
    if (!st || !dirty()) return;
    const scope = (document.querySelector('input[name=ed-scope]:checked') || {}).value || 'one', changes = {};
    ['caption_style', 'captions', 'streamer_only', 'caption_y', 'voice_volume', 'caption_font', 'caption_size', 'caption_color', 'caption_active', 'caption_outline', 'caption_max_words', 'resolution', 'fps', 'layout', 'aspect', 'hook', 'hook_enabled', 'hook_style', 'fade_inout', 'top', 'cam', 'game', 'cam_brightness', 'cam_contrast', 'cam_saturation', 'cam_clarity', 'censor_mode', 'censor_words', 'clip_progress', 'loop_end'].forEach(k => { changes[k] = st[k]; });
    // the newer caption look keys: the ones you changed here plus the ones this clip already has (for every scope, like the keys
    // above), so an old clip re-edited for something else keeps its look and gets no new keys; '' is sent only to clear a key it has
    const had = (info && info.settings) || {}, send = new Set(st.touched || []);
    LOOK_KEYS.forEach(k => { if (Object.hasOwn(had, k)) send.add(k); });
    for (const k of LOOK_KEYS) if (send.has(k) && (st[k] !== '' || Object.hasOwn(had, k))) changes[k] = st[k];
    const body = { file, scope, changes }, o = JSON.parse(original);
    const cut = JSON.stringify(o.pieces) !== JSON.stringify(st.pieces);
    const cues = (st.effect_cues || []).filter(cue => cue.at < length());
    if (JSON.stringify(o.effect_cues || []) !== JSON.stringify(cues)) {
      if (scope === 'video') { note('Place timed effects on one clip at a time.'); return; }
      changes.effect_cues = cues;
    }
    if (cut || JSON.stringify(o.words) !== JSON.stringify(st.words)) {
      if (scope === 'video') { note('Transcript edits and cutting work on one clip at a time. Pick "Only this clip".'); return; }
      body.words = rel(st.pieces).map(w => ({ start: Number(w.start.toFixed(3)), end: Number(w.end.toFixed(3)), text: w.text }));
      if (cut) body.segments = st.pieces;
    }
    // The job runs in the background (tasks.js tray); the editor stays free for other clips. Only this clip stays locked until
    // its new version is ready, and the server refuses a second Apply on clips that are still being updated.
    const anchor = file, label = (info && info.settings && info.settings.title) || 'clip';
    if (window.FrameDraw) Object.assign(changes, FrameDraw.changes(st));
    if (window.HeadDraw) Object.assign(changes, HeadDraw.changes(st));
    if (window.HypeDraw) { const why = HypeDraw.scopeProblem(st, scope); if (why) { note(why); return; } Object.assign(changes, HypeDraw.changes(st, scope)); }
    exporting = true; updateButtons();
    try {
      const { job, clips: n } = await req('/clips/reedit', body);
      if (scope === 'creator' && info.creator) saveStyle(true).catch(() => {});      // all their clips changed: upcoming ones match
      try { localStorage.removeItem(draftKey()); } catch (e) { /* ignore */ }
      original = snap();                                    // what was sent is now "saved": no leftover unsaved-changes state
      busy.add(anchor);
      window.trackTask({ url: '/status/' + job, label: 'Applying edits · ' + (n > 1 ? n + ' clips' : label), files: [anchor], onDone: async r => {
        busy.delete(anchor);
        if (typeof refreshLibrary === 'function') refreshLibrary().catch(() => {});
        loadList().catch(() => {});
        if (r.status !== 'done') { if (file === anchor) { note('✗ ' + (r.error || 'Export failed')); updateButtons(); } return; }
        const first = (r.clips || []).find(c => c.previous === anchor) || (r.clips || [])[0];
        if (file === anchor && !dirty()) { await openClip(first ? first.file || first.id || anchor : anchor); note('✓ Updated: the new version replaced the old one.'); }
        else updateButtons();
      } });
      note('Applying in the background (' + n + ' clip' + (n > 1 ? 's' : '') + '). You can keep working; progress is in the corner.');
    } catch (e) { note('✗ ' + e.message); }
    finally { exporting = false; updateButtons(); }
  }

  async function loadCaptionProfiles() {
    try { captionProfiles = (await req('/brands')).profiles || {}; profilesReady = true; }
    catch (error) { note(error.message); }
    if (st && tab === 'captions') drawPane();
  }
  async function saveCaptionProfile() {
    const name = $('ed-brand-name').value.trim();
    if (!name) { note('Enter a caption profile name.'); return; }
    const settings = Object.fromEntries(CAPTION_BRAND_KEYS.filter(key => st[key]).map(key => [key, st[key]]));
    try {
      await req('/brands', { name, settings });
      await loadCaptionProfiles();
      note('Caption profile saved.');
    } catch (error) {
      note(error.message);
    }
  }
  async function loadCapPresets() {
    if (capLoading) return; capLoading = true;
    try { capPresets = await req('/captions/presets'); } catch (error) { capPresets = null; return; } finally { capLoading = false; }
    for (const f of presetWaiters.splice(0)) { try { f(); } catch (error) { /* one waiter's problem */ } }
    if (st && tab === 'captions') drawPane();
  }
  async function show() {
    if (!$('clip-editor-view')) return;
    if (!profilesReady) loadCaptionProfiles();
    if (!capPresets) loadCapPresets();
    await loadList();
    // a clip asked for by Edit clip wins; opening the newest one here as well raced it and could show the wrong clip
    const want = pendingOpen; pendingOpen = null;
    if (want) await openClip(want); else if (!file && clips.length) openClip(clips[0].id);
  }
  function init() {
    if ($('clip-editor-view')) return; const nav = document.querySelector('[data-view=library]'); if (!nav) return;
    build();
    const btn = document.createElement('button'); btn.className = 'nav'; btn.type = 'button'; btn.id = 'nav-clip-editor'; btn.innerHTML = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/></svg>Editor'; nav.after(btn);
    const views = ['editor-view', 'library-view', 'youtube-view', 'creators-view', 'clip-editor-view'];
    btn.onclick = () => { document.querySelectorAll('.nav').forEach(x => x.classList.toggle('active', x === btn)); views.forEach(v => { const el = $(v); if (el) el.hidden = v !== 'clip-editor-view'; }); show(); };
    document.querySelectorAll('[data-view]').forEach(b => b.addEventListener('click', () => { $('clip-editor-view').hidden = true; btn.classList.remove('active'); if (playing) togglePlay(); }));
    window.openInEditor = id => { pendingOpen = id; btn.click(); };
  }
  if (document.readyState === 'complete') setTimeout(init, 500); else window.addEventListener('load', () => setTimeout(init, 500));
})();
