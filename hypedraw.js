// Hype edit in the Editor: the Hype tab (switch, strength, famous sounds, music, ending line, mini timeline and cue list) and a
// canvas preview of what the export adds (zoom, shake, flash, speed lines, emoji pops, stage directions, the ending card), with
// the cue sounds played as the playhead crosses them. Constants and effect maths are exact ports of hype.py / hype_fx.py /
// captions.py (tested from node against Python). editor.js calls in through one-line hooks and exposes window.EditorApi.
(function () {
  const STYLE_KEYS = ['hype', 'hype_level', 'hype_famous', 'hype_music', 'hype_caps'];
  const CLIP_KEYS = ['hype_cues', 'hype_end', 'hype_stage', 'hype_span', 'hype_music_vol', 'hype_music_pts', 'hype_music_start'];
  const LEVELS = ['light', 'medium', 'max'];
  const KINDS = ['zoom', 'shake', 'flash', 'speed', 'emoji', 'whoosh'];
  const EMOJI = ['😂', '💀', '😭', '❤️', '🔥', '🥹'];
  const FLASH_COLOURS = ['#FFFFFF', '#FFE600', '#FF3B3B'];
  const ACCENTS = ['#39FF14', '#FFE600', '#39FF14', '#FF4FD8', '#39FF14', '#FF3B3B'];          // captions.HYPE_ACCENTS
  const DUR = { zoom: .87, shake: .4, flash: .15, speed: .35, emoji: .9, whoosh: .4 };
  const END_CARD = 1.2, MAX_CUES = 60, MIN_GAP = 1.2;
  const VOL_MAX = 2, CUT_MIN = .05, CUT_MAX = 2.5, MAX_POINTS = 20;
  const MUSIC_BED = .35;        // hype_sounds.MUSIC_VOLUME: the preview plays the bed at about the export's level (not ducked)          // hype.VOL_MAX, CUT_MIN / CUT_MAX, MAX_POINTS                       // hype.MIN_GAP
  const BASICS = ['whoosh', 'swish', 'boom', 'bass', 'impact', 'zoomin', 'camera', 'glitch', 'riser', 'ding', 'pop', 'sting'];   // hype_sounds.BASICS: generated into data/sounds/basic
  const SOUND_TAGS = { zoom: ['zoomin', 'boom'], shake: ['bass', 'impact', 'boom'], flash: ['camera', 'flash'], speed: ['swish', 'whoosh'],
    whoosh: ['whoosh', 'swish'], end: ['sting', 'ding'] };
  const EMOJI_TAGS = { '😂': ['laugh', 'pop'], '💀': ['laugh', 'shock', 'pop'], '😭': ['laugh', 'wholesome', 'ding'], '❤️': ['wholesome', 'ding'],
    '🔥': ['hype', 'boom'], '🥹': ['wholesome', 'ding'] };
  // hype_fx constants (the fix-round values: emoji pad, card emoji above the line, red speed lines with a white core)
  const FX = { ZOOM: .18, SHAKE_ZOOM: 1.06, SHAKE_AMP: .025, FLASH_ALPHA: .45, CARD_DIM: .55, CARD_SAT: .5, ACCENT: '#FFE600', EMOJI_PAD: .125,
    CARD_EMOJI: .11, CARD_GAP: .02, CARD_COLOUR: '#39FF14', CARD_GLOW: .022, SPEED_RED: '#FF2B2B', SPEED_CORE: .45, SPEED_CORE_ALPHA: .85, STREAKS: 28 };
  // the caption keys Hype saves (hype_caps) before it switches the captions to its preset: hype.CAPTION_KEYS without caption_y
  const CAP_KEYS = ['caption_style', 'caption_font', 'caption_size', 'caption_color', 'caption_active', 'caption_outline', 'caption_max_words',
    'caption_lines', 'caption_case', 'caption_width', 'caption_outline_w', 'caption_shadow', 'caption_shadow_d', 'caption_bg', 'caption_bg_c',
    'caption_bg_a', 'caption_hl', 'caption_in', 'caption_reveal', 'caption_star'];
  const NAMES = { zoom: 'Zoom', shake: 'Shake', flash: 'Flash', speed: 'Speed lines', emoji: 'Emoji', whoosh: 'Whoosh' };
  const LEVEL_INFO = { light: ['Light', 'An effect every ~6 s.'], medium: ['Medium', 'An effect every 3–4 s.'], max: ['Max', 'An effect every 2–3 s.'] };
  const MARK = { zoom: '#4FF0FF', shake: '#FF8A00', flash: '#FFFFFF', speed: '#FF2B2B', emoji: '#FFE600', whoosh: '#A66BFF' };
  const ORANGE = '#ff6a3d';
  const TEXT_FONT = '"Poppins Black", "Segoe UI Emoji", sans-serif';
  const EMOJI_FONT = '"Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji", sans-serif';

  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const isObj = v => !!v && typeof v === 'object' && !Array.isArray(v);
  const round3 = v => Math.round(v * 1000) / 1000;
  const byAt = (a, b) => a.at - b.at;
  // Python's round(): halves go to the even neighbour
  const pyRound = x => { const f = Math.floor(x), d = x - f; return d > .5 ? f + 1 : d < .5 ? f : (f % 2 === 0 ? f : f + 1); };
  const halfUp = v => Math.floor(v + .5);                         // hype_fx._round (JavaScript Math.round)
  const WS = /[\t\n\v\f\r \x1c-\x1f\x85\xa0\u1680\u2000-\u200A\u2028\u2029\u202F\u205F\u3000]+/;     // str.isspace()
  const pySplit = s => String(s).split(WS).filter(Boolean);
  // styling.text_field: braces and backslashes replaced, whitespace collapsed, cut to `limit` characters
  const textField = (v, limit) => Array.from(pySplit(String(v || '').replace(/\{/g, '(').replace(/\}/g, ')').replace(/\\/g, '/')).join(' ')).slice(0, limit).join('');
  const now = () => (typeof performance === 'object' && performance.now ? performance.now() : Date.now());
  const later = f => { if (typeof requestAnimationFrame === 'function') requestAnimationFrame(f); else if (typeof setTimeout === 'function') setTimeout(f, 16); };
  const hexA = (hex, a) => { const n = parseInt(String(hex || '#FFFFFF').slice(1), 16); return 'rgba(' + (n >> 16 & 255) + ',' + (n >> 8 & 255) + ',' + (n & 255) + ',' + a + ')'; };
  const api = () => (typeof window === 'object' && window.EditorApi) || null;
  const len = () => { const a = api(); const n = a && typeof a.length === 'function' ? Number(a.length()) : 0; return isFinite(n) ? n : 0; };
  // the editor's live state: undo / redo swap the object, so async work writes into the current one
  const current = st => { const a = api(); return (a && typeof a.state === 'function' && a.state()) || st; };
  const fmt = s => { const d = Math.round(Math.max(0, s) * 10); return Math.floor(d / 600) + ':' + String(Math.floor(d / 10) % 60).padStart(2, '0') + '.' + (d % 10); };

  // ---------- effect maths (hype_fx, line for line)
  const span = c => Math.min(c.dur == null ? DUR[c.kind] : Number(c.dur), DUR[c.kind]);
  // a cue covers [at, at + span): its start included, its end not (1e-9 s early, as hype_fx)
  const inside = (c, t) => { const u = t - c.at; return u >= 0 && u < span(c) - 1e-9; };
  function zoomCurve(u) {
    if (u <= .12) return 1 + FX.ZOOM * Math.sin(Math.PI / 2 * u / .12);
    if (u <= .62) return 1 + FX.ZOOM;
    return 1 + FX.ZOOM * (1 + Math.cos(Math.PI * (u - .62) / .25)) / 2;
  }
  function zoomValue(cues, t) {
    let z = 1;
    for (const c of cues || []) {
      if (!c || (c.kind !== 'zoom' && c.kind !== 'shake')) continue;
      if (inside(c, t)) z = Math.max(z, c.kind === 'zoom' ? zoomCurve(t - c.at) : FX.SHAKE_ZOOM);
    }
    return z;
  }
  function shakeOffset(cues, t, W) {
    let dx = 0, dy = 0;
    for (const c of cues || []) {
      if (!c || c.kind !== 'shake' || !inside(c, t)) continue;
      const u = t - c.at, fall = 1 - u / .4;
      dx += FX.SHAKE_AMP * W * Math.sin(2 * Math.PI * 14 * u) * fall;
      dy += .015 * W * Math.sin(2 * Math.PI * 11 * u) * fall;
    }
    return [dx, dy];
  }
  function popScale(t) {
    if (t <= 0) return 0;
    if (t <= .18) return 1.2 * Math.sin(Math.PI / 2 * t / .18);
    if (t <= .30) return 1.2 - .2 * (t - .18) / .12;
    return 1;
  }
  function emojiAlpha(t) {
    if (t < 0 || t >= .9) return 0;
    if (t <= .75) return 1;
    return (.9 - t) / .15;
  }
  function emojiBox(captionY, W, H, n) {
    const size = halfUp(.2 * W), cx = (n % 2 === 0 ? .32 : .62) * W, cy = Math.abs(.20 * H - captionY) < .12 * H ? .68 * H : .20 * H;
    return [halfUp(cx - size / 2), halfUp(cy - size / 2), size];
  }
  const emojiPad = size => Math.ceil(FX.EMOJI_PAD * size);
  // captions.hype_y at 1080x1920: the Hype caption line on the cam/game seam while caption_y is untouched (1450)
  function hypeY(layout, top, captionY) {
    if (Number(captionY) !== 1450) return null;
    const H = 1920, h = Math.floor(Math.trunc(Number(top) * H) / 2) * 2;
    if (layout === 'stack') return h;
    if (layout === 'bottom') return H - h;
    return pyRound(H / 2);
  }
  // hype_fx._rng (mulberry32) and streaks: the same needles as the exported speed-line layer
  function rng(seed) {
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6D2B79F5) >>> 0;
      let t = Math.imul(a ^ (a >>> 15), a | 1) >>> 0;
      t = ((t + (Math.imul(t ^ (t >>> 7), t | 61) >>> 0)) >>> 0) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function streaks(W, H, variant, i) {
    const base = rng(1013 + 7919 * variant), frame = rng(1013 + 7919 * variant + 104729 * (i + 1));
    const m = Math.min(W, H), clear = .28 * m, P = 2 * Math.PI, out = [];
    for (let k = 0; k < FX.STREAKS; k++) {
      let theta = P * (k + .15 + .7 * base()) / FX.STREAKS;
      const half = (.004 + .007 * base()) * m;
      let depth = .22 + .38 * base();
      theta += (frame() - .5) * .5 * 2 * Math.PI / FX.STREAKS;
      depth *= .75 + .5 * frame();
      const c = Math.abs(Math.cos(theta)), s = Math.abs(Math.sin(theta));
      const edge = Math.min(c > 1e-9 ? W / 2 / c : Infinity, s > 1e-9 ? H / 2 / s : Infinity);
      out.push([((theta % P) + P) % P, Math.max(clear + 2, edge * (1 - depth)), half, edge]);
    }
    return out;
  }

  // ---------- state of one open clip
  let loadedOn = false, selected = -1, placing = false, placeErr = '', placeSeq = 0, replay = null, curVt = 0, cardShown = false;
  let lastCommit = null, lastRepaint = null, lib = null, libLoading = false, libRetry = 0;
  // what the owner changed by hand in this clip's Hype edit (cues, ending line) since it was opened, and what it was opened with
  let edited = { cues: false, end: false, stage: false, music: false }, loadedCues = 'null', loadedEnd = 'null';
  // the clip's pieces as opened: once they change (a cut or trim), Export drops the stage directions and the span, as the
  // server does, so both are placed again for the new cut (the preview stops drawing the old ones)
  let loadedPieces = 'null';
  const piecesSig = st => JSON.stringify(st && Array.isArray(st.pieces) ? st.pieces.map(p => [Number(p.start), Number(p.end)]) : null);
  const recut = st => !!st && Array.isArray(st.pieces) && piecesSig(st) !== loadedPieces;
  // switching Hype on while the Editor's caption presets are not loaded yet: the hype preset is applied once they arrive
  let capsWaiting = false, capsMissing = false, capsSeq = 0;
  const LIB_RETRY_MS = 30000;
  const snd = { last: null, playing: false, cache: new Map() };
  const level = st => (LEVELS.includes(st.hype_level) ? st.hype_level : 'medium');
  const music = st => (typeof st.hype_music === 'string' && st.hype_music ? st.hype_music : 'auto');
  const cueList = st => (st && Array.isArray(st.hype_cues) ? st.hype_cues : []);

  function load(st, settings, info) {
    const s = settings || {};
    const cues = Array.isArray(s.hype_cues) ? s.hype_cues.filter(isObj).map(c => Object.assign({}, c)).sort(byAt) : null;
    const stage = Array.isArray(s.hype_stage) ? s.hype_stage.filter(isObj).map(x => Object.assign({}, x)) : null;
    st.hype = s.hype === true;
    st.hype_level = LEVELS.includes(s.hype_level) ? s.hype_level : 'medium';
    st.hype_famous = s.hype_famous === true;
    st.hype_music = typeof s.hype_music === 'string' && s.hype_music ? s.hype_music : 'auto';
    st.hype_caps = isObj(s.hype_caps) ? Object.assign({}, s.hype_caps) : null;
    st.hype_cues = cues;
    st.hype_end = isObj(s.hype_end) ? { text: String(s.hype_end.text || ''), emoji: EMOJI.includes(s.hype_end.emoji) ? s.hype_end.emoji : '' } : null;
    st.hype_stage = stage;
    st.hype_span = s.hype_span != null && isFinite(Number(s.hype_span)) ? Number(s.hype_span) : null;
    st.hype_music_vol = s.hype_music_vol != null && isFinite(Number(s.hype_music_vol)) ? clamp(Number(s.hype_music_vol), 0, VOL_MAX) : null;
    st.hype_music_pts = Array.isArray(s.hype_music_pts) ? s.hype_music_pts.filter(isObj).map(cleanPoint).sort(byAt) : null;
    st.hype_music_start = s.hype_music_start != null && isFinite(Number(s.hype_music_start)) ? clamp(Number(s.hype_music_start), 0, 600) : null;
    bed.want = ''; bed.track = null; stopBed();
    loadedOn = st.hype;
    selected = -1; placing = false; placeErr = ''; placeSeq++; replay = null; cardShown = false;
    edited = { cues: false, end: false, stage: false, music: false }; loadedCues = cuesSig(st.hype_cues); loadedEnd = JSON.stringify(st.hype_end);
    loadedPieces = piecesSig(st); capsWaiting = capsMissing = false; capsSeq++;
    stopSounds(); snd.last = null; snd.playing = false;
  }
  const cuesSig = cues => JSON.stringify(Array.isArray(cues) ? cues.map(cleanCue) : null);
  // Export to more than this clip: the clip keys are left out (each clip places its own), so edits made here by hand would be
  // lost without a word. Like the timed effects, they go out with "Only this clip" only: the reason, or '' when fine.
  function scopeProblem(st, scope) {
    if (!st || st.hype !== true || !scope || scope === 'one') return '';
    const cues = cueList(st), changedCues = cuesSig(st.hype_cues) !== loadedCues;
    const byHand = edited.cues || edited.end || edited.stage || edited.music || (changedCues && cues.some(c => c.auto !== true)) ||
      (loadedEnd !== 'null' && JSON.stringify(st.hype_end) !== loadedEnd);
    return byHand ? 'Your Hype effect, sound, music, ending and stage edits belong to this clip. Pick "Only this clip" to export them.' : '';
  }

  function cleanCue(c) {
    const kind = KINDS.includes(c.kind) ? c.kind : 'whoosh', d = Number(c.dur);
    const out = { kind, at: round3(clamp(Number(c.at) || 0, 0, 600)), dur: c.dur == null || !isFinite(d) ? DUR[kind] : round3(clamp(d, .05, 3)),
      sound: typeof c.sound === 'string' && c.sound ? c.sound : null, auto: c.auto === true };
    if (kind === 'emoji') out.emoji = EMOJI.includes(c.emoji) ? c.emoji : EMOJI[0];
    else if (kind === 'flash') out.color = /^#[0-9a-f]{6}$/i.test(String(c.color || '')) ? String(c.color).toUpperCase() : FLASH_COLOURS[0];
    else if (kind === 'zoom') out.focus = c.focus === 'face' ? 'face' : 'middle';
    const v = Number(c.vol), cut = Number(c.cut);
    if (c.vol != null && isFinite(v) && round3(clamp(v, 0, VOL_MAX)) !== 1) out.vol = round3(clamp(v, 0, VOL_MAX));     // hype.cue: only when not 100 %
    if (c.cut != null && isFinite(cut)) out.cut = round3(clamp(cut, CUT_MIN, CUT_MAX));
    return out;
  }
  const cleanPoint = q => ({ at: round3(clamp(Number(q.at) || 0, 0, 600)), vol: round3(clamp(isFinite(Number(q.vol)) ? Number(q.vol) : 1, 0, VOL_MAX)) });
  const cleanEnd = e => ({ text: textField(e.text, 30), emoji: EMOJI.includes(e.emoji) ? e.emoji : '' });
  const cleanStage = x => Object.assign({ at: round3(clamp(Number(x.at) || 0, 0, 600)), dur: round3(clamp(Number(x.dur) || 2, .5, 4)), text: textField(String(x.text || '').replace(/\*/g, ''), 30) }, x.up === true ? { up: true } : {});

  // what Export sends: {} for a clip that never had Hype and was not switched on; {hype:false} when switched off; else the
  // settings and (for this clip only) the captions to give back, its cues placed for this length, the ending line and the
  // stage directions. After a cut or trim the span and the stage directions stay out: the server places both again for the new cut.
  function changes(st, scope) {
    if (!st || st.hype === undefined) return {};
    if (st.hype !== true) return loadedOn ? { hype: false } : {};
    const L = len(), out = { hype: true, hype_level: level(st), hype_famous: st.hype_famous === true, hype_music: music(st) };
    // cues and saved captions belong to one clip: other clips place their own and keep their own hype_caps (the server)
    if (scope && scope !== 'one') return out;
    if (isObj(st.hype_caps)) out.hype_caps = Object.assign({}, st.hype_caps);
    const cut = recut(st);
    if (Array.isArray(st.hype_cues)) {
      out.hype_cues = st.hype_cues.filter(c => c.at < L).slice(0, MAX_CUES).map(cleanCue);
      if (!cut) out.hype_span = round3(L);
    }
    if (isObj(st.hype_end)) out.hype_end = cleanEnd(st.hype_end);
    if (!cut && Array.isArray(st.hype_stage)) out.hype_stage = st.hype_stage.filter(x => x.at < L).slice(0, 3).map(cleanStage);
    if (st.hype_music_vol != null) out.hype_music_vol = round3(clamp(Number(st.hype_music_vol), 0, VOL_MAX));
    if (Array.isArray(st.hype_music_pts)) out.hype_music_pts = st.hype_music_pts.slice(0, MAX_POINTS).map(cleanPoint);
    if (st.hype_music_start != null) out.hype_music_start = Math.round(clamp(Number(st.hype_music_start), 0, 600) * 100) / 100;
    return out;
  }
  // a creator style gets only the style keys
  function styleChanges(st) {
    if (!st || st.hype === undefined || (st.hype !== true && !loadedOn)) return {};
    const out = { hype: st.hype === true, hype_level: level(st), hype_famous: st.hype_famous === true, hype_music: music(st) };
    if (isObj(st.hype_caps)) out.hype_caps = Object.assign({}, st.hype_caps);
    return out;
  }

  // ---------- the sound library (GET /hype/sounds): {sounds: [{file, name, tags, famous, pack}], music: ['Folder/file.mp3']}
  // a failed load is tried again only after LIB_RETRY_MS (the pane redraws on every change: no request storm)
  function loadLib() {
    if (lib || libLoading || typeof fetch !== 'function' || now() < libRetry) return;
    libLoading = true;
    Promise.resolve().then(() => fetch('/hype/sounds')).then(r => { if (!r || !r.ok) throw new Error('sounds'); return r.json(); }).then(j => {
      lib = { sounds: Array.isArray(j && j.sounds) ? j.sounds : [], music: Array.isArray(j && j.music) ? j.music : [] };
      libLoading = false; redrawPane(current(null));
    }).catch(() => { libLoading = false; libRetry = now() + LIB_RETRY_MS; });
  }
  const soundsOk = st => ((lib && lib.sounds) || []).filter(e => st.hype_famous === true || !e.famous);
  function defaultSound(st, kind, emoji) {
    const tags = SOUND_TAGS[kind] || EMOJI_TAGS[emoji] || [], pool = soundsOk(st);
    for (const tag of tags) { const hit = pool.find(e => (e.tags || []).includes(tag)); if (hit) return hit.file; }
    const basic = tags.find(t => BASICS.includes(t));                // the library is not loaded (yet): a generated basic
    return basic ? 'basic/' + basic + '.wav' : null;
  }
  const stem = f => String(f).split('/').pop().replace(/\.[^.]+$/, '');
  const cap1 = s => s.charAt(0).toUpperCase() + s.slice(1);
  function soundName(file) {
    if (!file) return 'No sound';
    const hit = ((lib && lib.sounds) || []).find(e => e.file === file);
    return cap1(String(hit ? hit.name : stem(file).replace(/^\d+-/, '').replace(/-/g, ' ')));
  }
  function play(sound, cue) {
    if (!sound || typeof Audio !== 'function') return;
    const src = '/hype/sound/' + String(sound).split('/').map(encodeURIComponent).join('/');
    let a = snd.cache.get(src);
    if (!a) { a = new Audio(src); snd.cache.set(src, a); }
    try { a.currentTime = 0; } catch (e) { /* not loaded yet */ }
    const vol = cue && cue.vol != null && isFinite(Number(cue.vol)) ? Number(cue.vol) : 1;
    a.volume = clamp(.8 * vol, 0, 1);                       // an <audio> cannot go past 100 %: the export can (up to 200 %)
    clearTimeout(a._hyCut);
    if (cue && cue.cut != null && typeof setTimeout === 'function') a._hyCut = setTimeout(() => { try { a.pause(); } catch (e) { /* gone */ } }, Number(cue.cut) * 1000);
    try { const p = a.play(); if (p && typeof p.catch === 'function') p.catch(() => {}); } catch (e) { /* blocked */ }
  }
  // while playing: every cue whose time was crossed since the last frame; a seek (back, or ahead by more than 1 s:
  // a slow frame is never that long) plays nothing
  function stopSounds() {
    for (const a of snd.cache.values()) { try { a.pause(); } catch (e) { /* gone */ } }
  }
  // ---------- the music bed in the preview: GET /hype/music_pick says which track the clip's choice plays (Auto: the same pick as
  // the export), then one <audio> follows the video: from hype_music_start + the playhead, at the bed volume x the music volume x
  // the volume point level there. Paused with the video; re-synced when it drifts more than .3 s.
  const bed = { want: '', track: null, audio: null, loading: false, listening: false, beat: 0 };
  function stopBed() { bed.listening = false; if (bed.audio) { try { bed.audio.pause(); } catch (e) { /* gone */ } } }
  function resolveBed(st) {
    const a = api(), file = a && typeof a.file === 'function' ? a.file() : '', key = file + '|' + music(st);
    if (!file || key === bed.want || typeof fetch !== 'function') return;
    bed.want = key; bed.track = null; stopBed();
    if (music(st) === 'none') { redrawPane(st); return; }
    bed.loading = true;
    fetch('/hype/music_pick?file=' + encodeURIComponent(file) + '&choice=' + encodeURIComponent(music(st)))
      .then(r => (r && r.ok ? r.json() : { track: null })).then(j => {
        if (bed.want !== key) return;
        bed.loading = false; bed.track = j && typeof j.track === 'string' ? j.track : null;
        if (bed.audio) { try { bed.audio.pause(); } catch (e) { /* gone */ } }
        bed.audio = bed.track && typeof Audio === 'function' ? new Audio('/hype/music/' + bed.track.split('/').map(encodeURIComponent).join('/')) : null;
        if (bed.audio && typeof bed.audio.addEventListener === 'function') bed.audio.addEventListener('loadedmetadata', () => redrawPane(current(null)));
        redrawPane(current(null));
      }).catch(() => { if (bed.want === key) { bed.loading = false; redrawPane(current(null)); } });
  }
  // the preview stopped without a last paint (paused, another page, another clip): the music stops within half a second
  if (typeof setInterval === 'function') setInterval(() => { const a = bed.audio; if (a && !a.paused && !bed.listening && Date.now() - bed.beat > 500) stopBed(); }, 250);
  function musicStart(st) { return st && st.hype_music_start != null ? Number(st.hype_music_start) : 0; }
  function bedSync(st, vt, playing) {
    resolveBed(st);
    const a = bed.audio;
    if (!a) return;
    if (!playing && bed.listening) return;                     // "Listen" plays the track on its own while the video is paused
    if (!playing || music(st) === 'none') { if (!a.paused) stopBed(); return; }
    bed.listening = false; bed.beat = Date.now();
    const vol = st.hype_music_vol != null ? Number(st.hype_music_vol) : 1;
    a.volume = clamp(MUSIC_BED * vol * musicLevel(st, vt), 0, 1);
    let want = musicStart(st) + vt;
    if (isFinite(a.duration) && a.duration > 0) want %= a.duration;          // the export loops the track too
    if (a.paused || Math.abs(a.currentTime - want) > .3) { try { a.currentTime = want; } catch (e) { /* not loaded yet */ } }
    if (a.paused) { try { const r = a.play(); if (r && typeof r.catch === 'function') r.catch(() => {}); } catch (e) { /* blocked */ } }
  }
  function cueSounds(st, vt, playing) {
    if (!playing) {
      if (snd.playing) {                                           // paused (or ran out): the cue sounds stop with the video
        stopSounds();
        if (vt >= len() - .05 && cardOn(st)) play(defaultSound(st, 'end'));      // the clip ran out: the card's sting
      }
      snd.playing = false; snd.last = vt; return;
    }
    const prev = snd.playing && snd.last !== null ? snd.last : vt - 1e-3;
    snd.playing = true; snd.last = vt;
    if (vt < prev || vt - prev > 1) return;
    for (const c of cueList(st)) if (c.sound && c.at > prev && c.at <= vt) play(c.sound, c);
  }

  // ---------- placing (POST /hype/place); the owner's cues (auto false) are kept
  async function place(st, keep) {
    const a = api();
    if (!a || typeof fetch !== 'function') return;
    const file = a.file(), seq = ++placeSeq;
    placing = true; placeErr = ''; redrawPane(st);
    try {
      const r = await fetch('/hype/place', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file, hype_level: level(st), hype_famous: st.hype_famous === true, keep: keep.map(cleanCue) }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'The effects could not be placed.');
      if (seq !== placeSeq || a.file() !== file) return;
      const s = current(st);
      if (!s || s.hype !== true) return;
      commitFn()(() => {
        // the owner's cues as they are now (some may have been added, moved or deleted while this ran), and the placed
        // automatic ones that keep their distance from them
        const mine = cueList(s).filter(c => c.auto !== true);
        const auto = (Array.isArray(j.hype_cues) ? j.hype_cues : []).filter(c => isObj(c) && c.auto === true).map(cleanCue)
          .filter(c => !mine.some(m => Math.abs(m.at - c.at) < MIN_GAP - 1e-6));
        s.hype_cues = mine.concat(auto).sort(byAt).slice(0, MAX_CUES);
        s.hype_span = Number(j.hype_span) || len();
        if (!isObj(s.hype_end) && isObj(j.hype_end)) s.hype_end = cleanEnd(j.hype_end);
        if (!Array.isArray(s.hype_stage) && Array.isArray(j.hype_stage)) s.hype_stage = j.hype_stage.filter(isObj).map(cleanStage);
        selected = -1;
      });
    } catch (e) {
      if (seq === placeSeq) placeErr = (e && e.message) || 'The effects could not be placed.';
    } finally {
      if (seq === placeSeq) { placing = false; redrawPane(current(st)); repaint(); }
    }
  }
  const replace = st => place(st, cueList(st).filter(c => c.auto !== true));
  // the editor's commit (one undo step, draft saved, Export enabled): the one handed to event(), else EditorApi's
  const commitFn = () => lastCommit || (api() && typeof api().commit === 'function' ? api().commit : null) || (f => f());

  // ---------- switching Hype on / off swaps the captions (the hype preset, then back to what they were)
  function captionKeys(st) {
    const out = {};
    for (const k of CAP_KEYS) if (st[k] !== undefined && st[k] !== null && st[k] !== '' && ['string', 'number', 'boolean'].includes(typeof st[k])) out[k] = st[k];
    if (typeof st.captions === 'boolean') out.captions = st.captions;     // the preset turns captions on; off comes back too
    return out;
  }
  function switchOn(st, commit) {
    const a = api();
    capsWaiting = capsMissing = false;
    commit(() => {
      st.hype = true;
      st.hype_caps = captionKeys(st);
      // the Editor's applyPreset says false when its caption presets failed or are not loaded yet
      if (a && typeof a.applyPreset === 'function' && a.applyPreset('hype') === false) capsWaiting = true;
    });
    if (capsWaiting && typeof a.onPresets === 'function') {
      const seq = ++capsSeq, f = a.file();
      a.onPresets(() => {              // the presets arrived: one more try, only while this clip still has Hype on
        const b = api(), s = current(st);
        if (seq !== capsSeq || !capsWaiting || !b || b.file() !== f) return;
        capsWaiting = false;
        if (s && s.hype === true && b.applyPreset('hype') === false) capsMissing = true;      // loaded, but no hype preset
        redrawPane(current(st));
      });
    }
    if (!cueList(st).length) place(st, []); else repaint();
  }
  function switchOff(st, commit) {
    const a = api(), touch = k => { if (a && typeof a.touch === 'function') a.touch(k); };
    placeSeq++; placing = false; capsWaiting = capsMissing = false; capsSeq++;
    commit(() => {
      st.hype = false;
      const caps = isObj(st.hype_caps) ? st.hype_caps : null;
      if (caps) {
        for (const k of CAP_KEYS) {
          if (k === 'caption_style') st.caption_style = typeof caps.caption_style === 'string' && caps.caption_style ? caps.caption_style : 'karaoke';
          else if (Object.prototype.hasOwnProperty.call(caps, k)) st[k] = caps[k];
          else if (st[k] !== undefined) st[k] = '';
          else continue;
          touch(k);
        }
        if (typeof caps.captions === 'boolean') st.captions = caps.captions;
      } else if (a && typeof a.applyPreset === 'function') a.applyPreset('karaoke');
      st.hype_caps = null;
    });
  }

  // ---------- editing cues (each edit is the owner's: auto false)
  // a cue's time: snapped to .05 s, never before 0 and always ending before the clip does (< length - dur)
  function clampAt(at, dur, L) {
    const hi = Math.max(0, Math.floor((L - dur) / .05 - 1e-9) * .05);
    return round3(clamp(Math.round(at / .05) * .05, 0, hi));
  }
  const cueDur = c => (c.dur == null ? DUR[c.kind] : Number(c.dur) || DUR[c.kind]);
  function addCue(st, kind, commit) {
    if (!KINDS.includes(kind)) return;
    const cues = cueList(st), L = len();
    if (cues.length >= MAX_CUES) { placeErr = 'At most ' + MAX_CUES + ' Hype effects on a clip.'; redrawPane(st); return; }
    if (L < DUR[kind] + .05) { placeErr = 'This clip is too short for that effect.'; redrawPane(st); return; }
    const at = clampAt(curVt, DUR[kind], L), cue = { kind, at, dur: DUR[kind], sound: null, auto: false };
    if (kind === 'emoji') cue.emoji = EMOJI[0];
    if (kind === 'flash') cue.color = FLASH_COLOURS[cues.filter(c => c.kind === 'flash' && c.at < at).length % FLASH_COLOURS.length];
    if (kind === 'zoom') cue.focus = 'middle';
    cue.sound = defaultSound(st, kind, cue.emoji);
    placeErr = '';
    edited.cues = true;
    commit(() => { st.hype_cues = cues.concat([cue]).sort(byAt); selected = st.hype_cues.indexOf(cue); });
    play(cue.sound);
  }
  function editCue(st, i, commit, fn) {
    const cues = cueList(st), c = cues[i];
    if (!c) return;
    edited.cues = true;
    commit(() => { fn(c); c.auto = false; st.hype_cues = cues.slice().sort(byAt); selected = st.hype_cues.indexOf(c); });
  }
  // a stage direction: its text, its time (± 0.25 s, never past the clip's end) or gone; fn changes a copy, null deletes it
  const stageList = st => (st && Array.isArray(st.hype_stage) ? st.hype_stage : []);
  // the music volume points: fn gets a copy of the list and returns the new one (sorted, at most MAX_POINTS)
  function editPoints(st, commit, fn) {
    edited.music = true;
    commit(() => { const next = fn((st.hype_music_pts || []).map(q => Object.assign({}, q))).map(cleanPoint).sort(byAt).slice(0, MAX_POINTS); st.hype_music_pts = next; });
  }
  // the music's level (x the bed volume) at time t: hype_sounds.music_volume_expr, straight lines between the points
  function musicLevel(st, t) {
    const pts = Array.isArray(st.hype_music_pts) ? st.hype_music_pts : [];
    if (!pts.length) return 1;
    if (t <= pts[0].at) return pts[0].vol;
    for (let k = 1; k < pts.length; k++) if (t < pts[k].at) { const a = pts[k - 1], b = pts[k]; return round3(a.vol + (b.vol - a.vol) * (t - a.at) / Math.max(1e-3, b.at - a.at)); }
    return pts[pts.length - 1].vol;
  }
  const soundSeconds = file => { const e = ((lib && lib.sounds) || []).find(x => x.file === file); return e && Number(e.seconds) > 0 ? Math.min(CUT_MAX, Number(e.seconds)) : CUT_MAX; };
  const pct = v => Math.round(v * 100) + ' %';
  function editStage(st, i, commit, fn) {
    const list = stageList(st);
    if (!list[i]) return;
    edited.stage = true;
    commit(() => { const next = list.map(x => Object.assign({}, x)); next[i] = fn(next[i]); st.hype_stage = next.filter(Boolean).sort(byAt); });
  }

  // ---------- the ending card replay ("Preview ending") and the stage, all repainted through the editor
  function repaint() {
    if (lastRepaint) { lastRepaint(); return; }
    const a = api(); if (a && typeof a.paint === 'function') a.paint();
  }
  function startReplay() {
    const me = replay = now();
    const tick = () => { if (replay !== me) return; if (now() - me > END_CARD * 1000) replay = null; repaint(); if (replay === me) later(tick); };
    later(tick);
  }
  const endText = st => (isObj(st.hype_end) ? textField(st.hype_end.text, 30).trim() : '');
  const cardOn = st => !!st && st.loop_end !== true && !!endText(st);

  function event(e, st, commit, repaintFn) {
    const t = e && e.target;
    if (!t || typeof t.closest !== 'function' || !t.closest('.hy-pane')) return false;
    if (commit) lastCommit = commit;
    if (repaintFn) lastRepaint = repaintFn;
    let b;
    if (e.type === 'click') {
      if ((b = t.closest('[data-hylevel]'))) {
        const v = b.dataset.hylevel;
        if (LEVELS.includes(v) && v !== level(st)) { commit(() => { st.hype_level = v; }); replace(st); }
      } else if ((b = t.closest('[data-hyemoji]'))) {
        const v = b.dataset.hyemoji, end = isObj(st.hype_end) ? st.hype_end : { text: '', emoji: '' };
        if (EMOJI.includes(v)) { edited.end = true; commit(() => { st.hype_end = { text: end.text || '', emoji: end.emoji === v ? '' : v }; }); if (cardOn(st)) startReplay(); }
      } else if ((b = t.closest('[data-hyadd]'))) addCue(st, b.dataset.hyadd, commit);
      else if ((b = t.closest('[data-hydel]'))) {
        const i = Number(b.dataset.hydel), cues = cueList(st);
        if (cues[i]) { edited.cues = true; commit(() => { st.hype_cues = cues.filter((_, k) => k !== i); selected = -1; }); }
      } else if ((b = t.closest('[data-hynudge]'))) {
        const [i, d] = String(b.dataset.hynudge).split(':').map(Number), L = len();
        editCue(st, i, commit, c => { c.at = round3(clamp(c.at + d * .1, 0, Math.max(0, round3(L - cueDur(c)) - .01))); });
      } else if ((b = t.closest('[data-hysel]'))) {
        const i = Number(b.dataset.hysel), c = cueList(st)[i];
        if (c) { selected = i; const a = api(); if (a && typeof a.seek === 'function') a.seek(c.at); redrawPane(st); play(c.sound, c); }
      } else if ((b = t.closest('[data-hystnudge]'))) {
        const [i, d] = String(b.dataset.hystnudge).split(':').map(Number), L = len();
        editStage(st, i, commit, g => Object.assign(g, { at: round3(clamp(Number(g.at) + d * .25, 0, Math.max(0, round3(L - (Number(g.dur) || 2))))) }));
      } else if ((b = t.closest('[data-hystdel]'))) editStage(st, Number(b.dataset.hystdel), commit, () => null);
      else if ((b = t.closest('[data-hystsel]'))) {
        const g = stageList(st)[Number(b.dataset.hystsel)], a = api();
        if (g && a && typeof a.seek === 'function') a.seek(Number(g.at));
      } else if ((b = t.closest('[data-hympdel]'))) editPoints(st, commit, pts => pts.filter((_, k) => k !== Number(b.dataset.hympdel)));
      else if ((b = t.closest('[data-hympsel]'))) {
        const q = (st.hype_music_pts || [])[Number(b.dataset.hympsel)], a = api();
        if (q && a && typeof a.seek === 'function') a.seek(q.at);
      } else if ((b = t.closest('[data-hysoundreset]'))) editCue(st, Number(b.dataset.hysoundreset), commit, c => { delete c.vol; delete c.cut; });
      else if ((b = t.closest('[data-hy]'))) {
        const k = b.dataset.hy;
        if (k === 'mlisten') { const a = bed.audio; if (a) { if (a.paused) { bed.listening = true; try { a.currentTime = musicStart(st); a.volume = clamp(MUSIC_BED * 2, 0, 1); const r = a.play(); if (r && r.catch) r.catch(() => {}); } catch (e) { /* blocked */ } } else stopBed(); } }
        else if (k === 'mpadd') {
          const L = len(), at = round3(clamp(curVt, 0, L)), pts = (st.hype_music_pts || []).slice();
          if (pts.length >= MAX_POINTS) { placeErr = 'At most ' + MAX_POINTS + ' music volume points.'; redrawPane(st); }
          else editPoints(st, commit, list => list.filter(q => Math.abs(q.at - at) > .05).concat([{ at, vol: musicLevel(st, at) }]));
        } else if (k === 'mvreset') { edited.music = true; commit(() => { st.hype_music_vol = 1; st.hype_music_pts = []; st.hype_music_start = 0; }); }      // sent, so saved ones go too
        else if (k === 'replace') replace(st);
        else if (k === 'preview-end') { startReplay(); play(defaultSound(st, 'end')); }
      }
      return true;
    }
    if (e.type !== 'change') return true;
    if ((b = t.closest('[data-hysound]'))) {
      const v = t.value || null;
      editCue(st, Number(b.dataset.hysound), commit, c => { c.sound = v; });
      play(v);
    } else if ((b = t.closest('[data-hysvol]'))) {
      const v = clamp(Number(t.value) / 100, 0, VOL_MAX);
      editCue(st, Number(b.dataset.hysvol), commit, c => { if (round3(v) === 1) delete c.vol; else c.vol = round3(v); });
      const c = cueList(st)[selected]; if (c) play(c.sound, c);
    } else if ((b = t.closest('[data-hyscut]'))) {
      const i = Number(b.dataset.hyscut), c0 = cueList(st)[i], full = c0 ? soundSeconds(c0.sound) : CUT_MAX, v = round3(clamp(Number(t.value), CUT_MIN, CUT_MAX));
      editCue(st, i, commit, c => { if (v >= full - .01) delete c.cut; else c.cut = v; });
      const c = cueList(st)[selected]; if (c) play(c.sound, c);
    } else if ((b = t.closest('[data-hympvol]'))) {
      const i = Number(b.dataset.hympvol), v = round3(clamp(Number(t.value) / 100, 0, VOL_MAX));
      editPoints(st, commit, pts => pts.map((q, k) => (k === i ? { at: q.at, vol: v } : q)));
    } else if ((b = t.closest('[data-hyemo]'))) {
      const v = t.value;
      if (EMOJI.includes(v)) editCue(st, Number(b.dataset.hyemo), commit, c => { c.emoji = v; });
    } else if ((b = t.closest('[data-hystage]'))) {           // cleared: that stage direction goes
      const i = Number(b.dataset.hystage), g = stageList(st)[i], v = textField(String(t.value || '').replace(/\*/g, ''), 30);
      if (g && v !== g.text) editStage(st, i, commit, x => (v ? Object.assign(x, { text: v }) : null));
    } else if ((b = t.closest('[data-hy]'))) {
      const k = b.dataset.hy;
      if (k === 'on') { if (t.checked && st.hype !== true) switchOn(st, commit); else if (!t.checked && st.hype === true) switchOff(st, commit); }
      else if (k === 'famous') { const v = !!t.checked; if (v !== (st.hype_famous === true)) { commit(() => { st.hype_famous = v; }); replace(st); } }
      else if (k === 'music') { const v = String(t.value || 'auto'); if (v !== music(st)) commit(() => { st.hype_music = v; }); }
      else if (k === 'mstart') { const v = Math.round(clamp(Number(t.value), 0, 600) * 100) / 100; edited.music = true; commit(() => { st.hype_music_start = v; }); }
      else if (k === 'mvol') { const v = round3(clamp(Number(t.value) / 100, 0, VOL_MAX)); edited.music = true; commit(() => { st.hype_music_vol = v; }); }
      else if (k === 'endtext') {
        const v = textField(t.value, 30), end = isObj(st.hype_end) ? st.hype_end : { text: '', emoji: '' };
        if (v !== end.text) { edited.end = true; commit(() => { st.hype_end = { text: v, emoji: end.emoji || '' }; }); if (cardOn(st)) startReplay(); }
      }
    }
    return true;
  }

  // ---------- the mini timeline: one mark per cue (drag to move, click to select), stage directions, the playhead
  function drawTimeline() {
    if (typeof document !== 'object' || typeof document.querySelector !== 'function') return;
    const c = document.querySelector('.hy-pane canvas[data-hytl]'), st = current(null);
    if (!c || !c.getContext || !st) return;
    const dpr = (typeof window === 'object' && Number(window.devicePixelRatio)) || 1;
    const w = Math.round((c.clientWidth || 300) * dpr), h = Math.round((c.clientHeight || 48) * dpr);
    if (w > 0 && h > 0 && (c.width !== w || c.height !== h)) { c.width = w; c.height = h; }
    const x = c.getContext('2d'), L = Math.max(.01, len()), X = t => clamp(t / L, 0, 1) * w;
    x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, w, h);
    x.fillStyle = '#0b0c0e'; x.fillRect(0, 0, w, h);
    x.fillStyle = '#23262d';
    for (let s = 5; s < L; s += 5) x.fillRect(Math.round(X(s)), h - 6 * dpr, Math.max(1, dpr), 6 * dpr);
    x.fillStyle = '#ffffff2a';
    for (const g of (recut(st) ? [] : stageList(st))) x.fillRect(X(g.at), h - 10 * dpr, Math.max(2, X(g.at + g.dur) - X(g.at)), 4 * dpr);
    cueList(st).forEach((q, i) => {
      const on = i === selected, x0 = X(q.at), ww = Math.max(5 * dpr, X(q.at + cueDur(q)) - x0), y0 = h * .22, hh = h * .5;
      x.fillStyle = on ? ORANGE : MARK[q.kind] || '#fff';
      x.globalAlpha = on ? 1 : .85;
      x.beginPath(); if (x.roundRect) x.roundRect(x0, y0, ww, hh, 3 * dpr); else x.rect(x0, y0, ww, hh); x.fill();
      if (on) { x.globalAlpha = 1; x.lineWidth = 2 * dpr; x.strokeStyle = '#ffffff'; x.stroke(); }
      x.globalAlpha = 1;
      if (q.kind === 'emoji') { x.font = Math.round(hh * .8) + 'px ' + EMOJI_FONT; x.textBaseline = 'middle'; x.textAlign = 'left'; x.fillText(q.emoji || EMOJI[0], x0 + 1, y0 + hh / 2 + dpr); }
    });
    x.fillStyle = '#ffffff'; x.fillRect(Math.round(X(curVt)) - dpr, 0, 2 * dpr, h);
  }
  let drag = null;
  if (typeof document === 'object' && typeof document.addEventListener === 'function') {
    const timeAt = (c, e) => { const b = c.getBoundingClientRect(); return [(e.clientX - b.left) / Math.max(1, b.width) * len(), len() / Math.max(1, b.width)]; };
    document.addEventListener('pointerdown', e => {
      const c = e.target && e.target.closest && e.target.closest('.hy-pane canvas[data-hytl]'), st = current(null);
      if (!c || !st || st.hype !== true) return;
      const [t, perPx] = timeAt(c, e), cues = cueList(st);
      let best = -1, gap = 8 * perPx;
      cues.forEach((q, i) => { const d = t < q.at ? q.at - t : t > q.at + cueDur(q) ? t - q.at - cueDur(q) : 0; if (d <= gap) { gap = d; best = i; } });
      if (best < 0) { selected = -1; const a = api(); if (a && typeof a.seek === 'function') a.seek(clamp(t, 0, len())); drawTimeline(); return; }
      selected = best;
      drag = { c, cue: cues[best], from: cues[best].at, grab: t - cues[best].at, moved: false };
      try { c.setPointerCapture(e.pointerId); } catch (err) { /* not capturable */ }
      e.preventDefault(); drawTimeline();
    });
    document.addEventListener('pointermove', e => {
      if (!drag) return;
      const [t] = timeAt(drag.c, e), at = clampAt(t - drag.grab, cueDur(drag.cue), len());
      if (at !== drag.cue.at) { drag.cue.at = at; drag.moved = true; drawTimeline(); repaint(); }
    });
    document.addEventListener('pointerup', () => {
      if (!drag) return;
      const d = drag, st = current(null); drag = null;
      if (!st) return;
      const to = d.cue.at; d.cue.at = d.from;
      if (d.moved && to !== d.from) {
        // the editor's commit even when nothing in the pane was clicked yet: one undo step, the draft saved, Export enabled
        edited.cues = true;
        commitFn()(() => { d.cue.at = to; d.cue.auto = false; st.hype_cues = cueList(st).slice().sort(byAt); selected = st.hype_cues.indexOf(d.cue); });
      }
      else redrawPane(st);
    });
  }

  // ---------- the Hype tab
  function css() {
    if (typeof document !== 'object' || typeof document.getElementById !== 'function' || typeof document.createElement !== 'function' || document.getElementById('hy-css')) return;
    const s = document.createElement('style'); s.id = 'hy-css';
    s.textContent = '.hy-pane{display:flex;flex-direction:column;gap:8px}.hy-pane h4{margin:6px 0 0}.hy-switch{font-size:14px}' +
      '.hy-hint{color:#9a9ea8;font-size:12px;margin:0}.hy-note{border:1px solid #ff6a3d66;background:#ff6a3d14;border-radius:10px;padding:8px 10px;font-size:13px;margin:0}' +
      '.hy-pane .ed-row{display:flex;flex-wrap:wrap;gap:6px;align-items:center}.hy-emo .ed-chip{font-size:18px;line-height:1;padding:5px 8px}' +
      '.hy-end{display:flex;flex-direction:column;gap:6px}.hy-end .ed-text{width:100%;box-sizing:border-box}' +
      '.hy-tl{display:block;width:100%;height:48px;border-radius:8px;background:#0b0c0e;cursor:pointer;touch-action:none}' +
      '.hy-cues{display:flex;flex-direction:column;gap:4px;max-height:280px;overflow:auto}' +
      '.hy-cue{display:flex;align-items:center;gap:4px;border:1px solid #26292f;border-radius:10px;padding:3px 4px;background:#111317}' +
      '.hy-snd{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;padding:6px 8px;margin:2px 0 4px;border-left:2px solid #ff6a3d;font-size:12px}' +
      '.hy-snd label{display:flex;align-items:center;gap:6px}.hy-snd input[type=range],.hy-mpts input[type=range]{accent-color:#ff6a3d;width:110px}' +
      '.hy-snd b,.hy-pct{font-variant-numeric:tabular-nums;min-width:44px;font-size:12px}' +
      '.hy-cue .hy-t{flex:1 1 auto;min-width:0;background:none;border:0;color:inherit;text-align:left;cursor:pointer;font-size:12px;padding:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}' +
      '.hy-cue .mini-btn{padding:2px 8px;min-width:0}.hy-cue .ed-sel{width:auto;max-width:120px;font-size:12px;padding:3px 4px}.hy-cue .hy-emsel{max-width:56px}' +
      '.hy-cue .hy-stext{flex:1 1 auto;min-width:0;width:auto;font-size:12px;padding:3px 6px;text-transform:uppercase}.hy-cue .hy-at{font-variant-numeric:tabular-nums}' +
      'html body #clip-editor-view .hy-pane .hy-stext:focus{border-color:#ff6a3d!important;outline:none}' +
      'html body #clip-editor-view .hy-pane .ed-chip.on,html body #clip-editor-view .hy-pane .hy-cue.on{background:#ff6a3d!important;border-color:#ff6a3d!important;color:#ffffff!important;font-weight:700}' +
      'html body #clip-editor-view .hy-pane .hy-cue .hy-t{background:transparent!important;border:0!important;box-shadow:none!important}' +
      'html body #clip-editor-view .hy-pane .hy-cue.on .hy-t{color:#ffffff!important;font-weight:700}' +
      '.hy-wait::before{content:"";display:inline-block;width:10px;height:10px;border:2px solid #ff6a3d;border-top-color:transparent;border-radius:50%;margin-right:8px;vertical-align:-1px;animation:hy-spin .8s linear infinite}' +
      '@keyframes hy-spin{to{transform:rotate(360deg)}}';
    document.head.appendChild(s);
  }
  const chip = (attr, v, label, on, title) => '<button type="button" class="ed-chip' + (on ? ' on' : '') + '" ' + attr + '="' + esc(v) + '" aria-pressed="' + on + '"' +
    (title ? ' title="' + esc(title) + '"' : '') + '>' + label + '</button>';
  function musicSelect(st) {
    const cur = music(st), tracks = (lib && lib.music) || [], groups = new Map();
    tracks.forEach(t => { const i = t.indexOf('/'), g = i < 0 ? '' : t.slice(0, i); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(t); });
    const opt = (v, label) => '<option value="' + esc(v) + '"' + (v === cur ? ' selected' : '') + '>' + esc(label) + '</option>';
    let h = '<select class="ed-sel" data-hy="music" aria-label="Music">' + opt('auto', 'Auto (picked for the clip’s mood)') + opt('none', 'None');
    if (cur !== 'auto' && cur !== 'none' && !tracks.includes(cur)) h += opt(cur, stem(cur) + (lib ? ' (missing)' : ''));
    for (const [g, list] of groups) {
      const items = list.map(t => opt(t, stem(t))).join('');
      h += g ? '<optgroup label="' + esc(g) + '">' + items + '</optgroup>' : items;
    }
    h += '</select>';
    if (lib && !tracks.length) h += '<p class="hy-hint">Put tracks in data/sounds/music to get music.</p>';
    return h;
  }
  function soundSelect(st, c, i) {
    const pool = soundsOk(st), packs = new Map();
    if (c.sound && !pool.some(e => e.file === c.sound)) pool.unshift({ file: c.sound, name: soundName(c.sound), pack: String(c.sound).split('/')[0] });
    pool.forEach(e => { const p = e.pack || String(e.file).split('/')[0]; if (!packs.has(p)) packs.set(p, []); packs.get(p).push(e); });
    const opt = e => '<option value="' + esc(e.file) + '"' + (e.file === c.sound ? ' selected' : '') + '>' + esc(cap1(String(e.name || stem(e.file)))) + '</option>';
    let h = '<select class="ed-sel" data-hysound="' + i + '" aria-label="Sound"><option value=""' + (c.sound ? '' : ' selected') + '>No sound</option>';
    for (const [p, list] of packs) h += '<optgroup label="' + esc(p === 'basic' ? 'Basic' : p === 'meme' ? 'Meme' : p) + '">' + list.map(opt).join('') + '</optgroup>';
    return h + '</select>';
  }
  function cueRow(st, c, i) {
    const label = fmt(c.at) + ' · ' + NAMES[c.kind] + (c.kind === 'emoji' ? ' ' + (c.emoji || EMOJI[0]) : '') + ' · ' + soundName(c.sound);
    return '<div class="hy-cue' + (i === selected ? ' on' : '') + '"><button type="button" class="hy-t" data-hysel="' + i + '" title="Jump here">' + esc(label) + '</button>' +
      (c.kind === 'emoji' ? '<select class="ed-sel hy-emsel" data-hyemo="' + i + '" aria-label="Emoji">' + EMOJI.map(m => '<option' + (m === c.emoji ? ' selected' : '') + '>' + m + '</option>').join('') + '</select>' : '') +
      '<button type="button" class="mini-btn" data-hynudge="' + i + ':-1" title="0.1 s earlier" aria-label="0.1 s earlier">−</button>' +
      '<button type="button" class="mini-btn" data-hynudge="' + i + ':1" title="0.1 s later" aria-label="0.1 s later">+</button>' +
      soundSelect(st, c, i) + '<button type="button" class="mini-btn" data-hydel="' + i + '" title="Remove this effect" aria-label="Remove">✕</button></div>' +
      (i === selected && c.sound ? soundControls(c, i) : '');
  }
  // the selected effect's sound: its volume (0-200 %) and how much of it plays (cut it shorter)
  function soundControls(c, i) {
    const vol = c.vol != null ? Number(c.vol) : 1, full = soundSeconds(c.sound), cut = c.cut != null ? Math.min(Number(c.cut), full) : full;
    return '<div class="hy-snd">' +
      '<label>Volume <input type="range" data-hysvol="' + i + '" min="0" max="200" step="5" value="' + Math.round(vol * 100) + '" aria-label="Sound volume"><b>' + pct(vol) + '</b></label>' +
      '<label>Length <input type="range" data-hyscut="' + i + '" min="' + CUT_MIN + '" max="' + full.toFixed(2) + '" step="0.05" value="' + cut.toFixed(2) + '" aria-label="Sound length"><b>' + cut.toFixed(2) + ' s</b></label>' +
      (c.vol != null || c.cut != null ? '<button type="button" class="mini-btn" data-hysoundreset="' + i + '">Reset sound</button>' : '') + '</div>';
  }
  // the music bed's volume and its volume points (louder here, quieter there; straight lines between them)
  function musicControls(st) {
    if (music(st) === 'none') return '';
    const vol = st.hype_music_vol != null ? Number(st.hype_music_vol) : 1, pts = Array.isArray(st.hype_music_pts) ? st.hype_music_pts : [];
    const dur = bed.audio && isFinite(bed.audio.duration) && bed.audio.duration > 0 ? bed.audio.duration : 0, start = musicStart(st);
    const name = bed.track ? stem(bed.track) + (bed.track.includes('/') ? ' · ' + bed.track.split('/')[0] : '') : '';
    let h = '<p class="hy-hint hy-now">' + (bed.loading ? 'Finding the track…' : name ? '♪ ' + esc(name) : 'No music track found.') + '</p>';
    if (bed.track) h += '<div class="hy-snd"><label>Starts at <input type="range" data-hy="mstart" min="0" max="' + Math.max(1, Math.floor(dur || Math.max(60, start + 30))) +
      '" step="0.5" value="' + start + '" aria-label="Where the music starts"><b>' + fmt(start) + '</b></label>' +
      '<button type="button" class="mini-btn" data-hy="mlisten" title="Listen to the music from the start point">▶ / ❚❚ Listen</button></div>';
    h += '<div class="hy-snd"><label>Music volume <input type="range" data-hy="mvol" min="0" max="200" step="5" value="' + Math.round(vol * 100) + '" aria-label="Music volume"><b>' + pct(vol) + '</b></label></div>';
    if (pts.length) h += '<div class="hy-cues hy-mpts">' + pts.map((q, k) => '<div class="hy-cue">' +
      '<button type="button" class="mini-btn hy-at" data-hympsel="' + k + '" title="Jump here">' + fmt(q.at) + '</button>' +
      '<input type="range" data-hympvol="' + k + '" min="0" max="200" step="5" value="' + Math.round(q.vol * 100) + '" aria-label="Music volume here"><b class="hy-pct">' + pct(q.vol) + '</b>' +
      '<button type="button" class="mini-btn" data-hympdel="' + k + '" title="Remove this point" aria-label="Remove">✕</button></div>').join('') + '</div>';
    h += '<div class="ed-row"><button type="button" class="mini-btn" data-hy="mpadd" title="Set the music\u2019s volume from this moment on">+ Volume point at playhead</button>' +
      (vol !== 1 || pts.length || start ? '<button type="button" class="mini-btn" data-hy="mvreset">Reset music volume</button>' : '') + '</div>';
    if (!pts.length) h += '<p class="hy-hint">Plays with the preview. Add points to make the music louder or quieter at chosen moments; it changes smoothly between them.</p>';
    return h;
  }
  // the stage directions (*STARTS RECORDING*): text, time ± 0.25 s, delete. Shown only when the clip has some.
  function stagePane(st) {
    const list = stageList(st);
    if (!list.length) return '';
    let h = '<h4>Stage directions</h4>';
    if (recut(st)) return h + '<p class="hy-hint">You cut this clip, so the stage directions are placed again for the new cut when you export.</p>';
    return h + '<div class="hy-cues hy-stage">' + list.map((g, i) => '<div class="hy-cue">' +
      '<button type="button" class="mini-btn hy-at" data-hystsel="' + i + '" title="Jump here">' + fmt(Number(g.at) || 0) + '</button>' +
      '<input type="text" class="ed-text hy-stext" data-hystage="' + i + '" maxlength="30" value="' + esc(g.text) + '" aria-label="Stage direction">' +
      '<button type="button" class="mini-btn" data-hystnudge="' + i + ':-1" title="0.25 s earlier" aria-label="0.25 s earlier">−</button>' +
      '<button type="button" class="mini-btn" data-hystnudge="' + i + ':1" title="0.25 s later" aria-label="0.25 s later">+</button>' +
      '<button type="button" class="mini-btn" data-hystdel="' + i + '" title="Remove this stage direction" aria-label="Remove">✕</button></div>').join('') +
      '</div><p class="hy-hint">Clear a line to remove it.</p>';
  }
  function pane(st, info) {
    css(); loadLib();
    st = st || {};
    const on = st.hype === true;
    let h = '<div class="hy-pane"><label class="ed-chk hy-switch"><input type="checkbox" data-hy="on"' + (on ? ' checked' : '') + '> <b>Hype edit</b></label>';
    if (!on) return h + '<p class="hy-hint">Adds zooms, shakes, flashes, emoji, sounds, music and an ending card, placed for you.</p></div>';
    if (isObj(st.hype_caps)) {
      h += '<p class="hy-note">' + (capsWaiting ? 'Captions will switch to Hype once the caption styles load.' :
        capsMissing ? 'The Hype caption style could not be loaded, so your captions stay as they are.' : 'Captions switched to Hype.') +
        ' Turn Hype edit off to get your previous captions back.</p>';
    }
    const lv = level(st), end = isObj(st.hype_end) ? st.hype_end : { text: '', emoji: '' }, cues = cueList(st);
    h += '<h4>Strength</h4><div class="ed-row">' + LEVELS.map(k => chip('data-hylevel', k, LEVEL_INFO[k][0], lv === k)).join('') + '</div>' +
      '<p class="hy-hint">' + LEVEL_INFO[lv][1] + '</p>' +
      '<label class="ed-chk"><input type="checkbox" data-hy="famous"' + (st.hype_famous === true ? ' checked' : '') + '> Allow famous meme sounds</label>' +
      '<h4>Music</h4>' + musicSelect(st) + musicControls(st) +
      '<h4>Ending</h4><div class="hy-end"><input type="text" class="ed-text" data-hy="endtext" maxlength="30" placeholder="No ending card" value="' + esc(end.text) +
      '" aria-label="Ending line"><div class="ed-row hy-emo">' + EMOJI.map(m => chip('data-hyemoji', m, m, end.emoji === m)).join('') +
      '<button type="button" class="mini-btn" data-hy="preview-end"' + (endText(st) ? '' : ' disabled') + '>Preview ending</button></div>' +
      (endText(st) ? (st.loop_end === true ? '<p class="hy-hint">The loop ending is on, so there is no ending card.</p>' : '') : '<p class="hy-hint">No ending card.</p>') + '</div>' +
      stagePane(st) + '<h4>Effects</h4>';
    if (placing) h += '<p class="hy-note hy-wait">Placing effects…</p>';
    if (placeErr) h += '<p class="hy-note">✗ ' + esc(placeErr) + '</p>';
    h += '<canvas class="hy-tl" data-hytl width="600" height="96" aria-label="Effects timeline" title="Drag a mark to move that effect. Click empty space to jump there."></canvas>' +
      '<div class="hy-cues">' + (cues.length ? cues.map((c, i) => cueRow(st, c, i)).join('') :
        '<p class="hy-hint">' + (placing ? 'The effects appear here.' : 'No effects yet. Add one below or press Re-place automatically.') + '</p>') + '</div>' +
      '<p class="hy-hint">Add at the playhead:</p><div class="ed-row">' + KINDS.map(k => chip('data-hyadd', k, '+ ' + NAMES[k], false)).join('') + '</div>' +
      '<div class="ed-row"><button type="button" class="mini-btn" data-hy="replace"' + (placing ? ' disabled' : '') + ' title="Places the automatic effects again; the ones you moved, changed or added stay">Re-place automatically</button></div>';
    if (typeof setTimeout === 'function') setTimeout(drawTimeline, 0);
    return h + '</div>';
  }
  function redrawPane(st) {
    if (!st || typeof document !== 'object' || typeof document.querySelector !== 'function') return;
    const el = document.querySelector('#ed-pane .hy-pane');
    if (el) el.outerHTML = pane(st, null);
  }

  // ---------- the preview (canvas px; the maths run in output px 1080 x 1920 and are scaled)
  function captionY(st) {
    const y = Number(st.caption_y) || 1450;
    if (st.caption_style === 'hype') { const h = hypeY(st.layout || 'stack', clamp(Number(st.top) || .32, .2, .5), y); if (h !== null) return h; }
    return y;
  }
  function transform(ctx, st, vt, W, H) {
    if (!st || st.hype !== true) return;
    const cues = cueList(st);
    ctx.filter = 'saturate(1.15) contrast(1.06)';
    const z = zoomValue(cues, vt), [dx, dy] = shakeOffset(cues, vt, W);
    if (z === 1 && !dx && !dy) return;
    let fx = W / 2, fy = H / 2;
    const zc = cues.find(c => c.kind === 'zoom' && inside(c, vt));
    if (zc && zc.focus === 'face' && typeof window === 'object' && window.FrameDraw && typeof window.FrameDraw.geometry === 'function') {
      try {
        const cam = window.FrameDraw.geometry(st.layout || 'stack', clamp(Number(st.top) || .32, .2, .5), W, H, false).layers.find(l => l.source === 'cam');
        if (cam) { fx = cam.x + cam.w / 2; fy = cam.y + cam.h / 2; }
      } catch (e) { /* a layout without a camera: the middle */ }
    }
    ctx.translate(fx + dx, fy + dy); ctx.scale(z, z); ctx.translate(-fx, -fy);
  }
  const glyphK = new Map();       // emoji ink width per px of font size, measured once
  function emojiFont(ctx, e, px) {
    let k = glyphK.get(e);
    if (k === undefined) {
      ctx.font = '100px ' + EMOJI_FONT;
      const m = ctx.measureText(e) || {}, w = (Number(m.actualBoundingBoxLeft) || 0) + (Number(m.actualBoundingBoxRight) || 0);
      k = w > 20 && w < 300 ? w / 100 : 1.15;
      glyphK.set(e, k);
    }
    ctx.font = Math.max(1, px / k).toFixed(2) + 'px ' + EMOJI_FONT;
  }
  function drawSpeed(ctx, c, vt, variant) {
    const i = Math.floor((vt - c.at) * 30 + 1e-6), p = (i / 30) / DUR.speed, fade = clamp((1 - p) / .3, 0, 1);
    if (fade <= 0) return;
    const lines = streaks(1080, 1920, variant, i), cx = 540, cy = 960;
    const path = (share) => {
      ctx.beginPath();
      for (const [theta, tip, half, edge] of lines) {
        const far = edge * 1.5, slope = half / Math.max(1, edge - tip), w = share * slope * (far - tip), ux = Math.cos(theta), uy = Math.sin(theta);
        ctx.moveTo(cx + ux * tip, cy + uy * tip); ctx.lineTo(cx + ux * far - uy * w, cy + uy * far + ux * w); ctx.lineTo(cx + ux * far + uy * w, cy + uy * far - ux * w); ctx.closePath();
      }
      ctx.fill();
    };
    ctx.globalAlpha = fade; ctx.fillStyle = FX.SPEED_RED; path(1);
    ctx.globalAlpha = fade * FX.SPEED_CORE_ALPHA; ctx.fillStyle = '#FFFFFF'; path(FX.SPEED_CORE);
    ctx.globalAlpha = 1;
  }
  function accents(words) {
    if (typeof window === 'object' && window.HeadDraw && typeof window.HeadDraw.accentIndex === 'function') {
      try { return window.HeadDraw.accentIndex(words, ''); } catch (e) { /* fall through */ }
    }
    let best = -1, n = 3;
    words.forEach((w, i) => { const l = w.replace(/[^\p{L}\p{N}]/gu, '').length; if (l > n) { n = l; best = i; } });
    return best < 0 ? [] : [best];
  }
  function drawCard(ctx, st) {
    const W = 1080, H = 1920, words = pySplit(endText(st).toUpperCase());
    ctx.save();
    ctx.globalCompositeOperation = 'saturation'; ctx.fillStyle = 'rgba(128,128,128,' + FX.CARD_SAT + ')'; ctx.fillRect(0, 0, W, H);
    ctx.globalCompositeOperation = 'source-over'; ctx.fillStyle = 'rgba(0,0,0,' + (1 - FX.CARD_DIM).toFixed(3) + ')'; ctx.fillRect(0, 0, W, H);
    ctx.restore();
    let size = .066 * W, lines = [];
    const width = .84 * W, space = s => { ctx.font = s.toFixed(2) + 'px ' + TEXT_FONT; return ctx.measureText(' ').width; };
    for (let k = 0; k < 40; k++) {
      const sp = space(size), wid = words.map(w => ctx.measureText(w).width);
      lines = []; let line = [], lw = 0;
      wid.forEach((ww, i) => { const add = line.length ? lw + sp + ww : ww; if (line.length && add > width) { lines.push([line, lw]); line = [i]; lw = ww; } else { line.push(i); lw = add; } });
      if (line.length) lines.push([line, lw]);
      if (lines.length <= 2 && Math.max(0, ...lines.map(l => l[1])) <= width) break;
      size *= .92;
    }
    const sp = space(size), lh = 1.08 * size, y0 = .45 * H - lines.length * lh / 2, stroke = Math.max(2, halfUp(.005 * W));
    ctx.save();
    // hype_fx.card_image: green (CARD_COLOUR) with a green glow over a soft dark drop shadow, no outline
    ctx.textBaseline = 'middle'; ctx.textAlign = 'left';
    const passes = [['rgba(0,0,0,.65)', .007 * W, stroke, stroke], [FX.CARD_COLOUR, FX.CARD_GLOW * W, 0, 0], [FX.CARD_COLOUR, 0, 0, 0]];
    for (const [colour, blur, dx, dy] of passes) {
      ctx.fillStyle = colour; ctx.shadowColor = blur ? colour : 'transparent'; ctx.shadowBlur = blur; ctx.shadowOffsetX = dx; ctx.shadowOffsetY = dy;
      lines.forEach(([idx, lw], j) => {
        let x = W / 2 - lw / 2; const y = y0 + lh * (j + .5);
        for (const i of idx) { ctx.fillText(words[i], x, y); x += ctx.measureText(words[i]).width + sp; }
      });
    }
    ctx.shadowBlur = 0; ctx.shadowOffsetX = 0; ctx.shadowOffsetY = 0;
    const e = st.hype_end.emoji;
    if (EMOJI.includes(e)) {
      const px = FX.CARD_EMOJI * W;
      emojiFont(ctx, e, px); ctx.textAlign = 'center'; ctx.fillStyle = '#FFFFFF';
      ctx.fillText(e, W / 2, Math.max(px / 2, y0 - FX.CARD_GAP * W - px / 2));
    }
    ctx.restore();
  }
  function paint(ctx, st, vt, W, H, playing) {
    curVt = vt; cardShown = false;
    if (!st || st.hype !== true) { snd.playing = false; snd.last = vt; stopBed(); drawTimeline(); return; }
    const cues = cueList(st), L = len();
    cueSounds(st, vt, playing); bedSync(st, vt, playing);
    ctx.save(); ctx.scale(W / 1080, H / 1920);
    for (const c of cues) if (c.kind === 'flash' && inside(c, vt)) { ctx.fillStyle = hexA(c.color || FLASH_COLOURS[0], FX.FLASH_ALPHA); ctx.fillRect(0, 0, 1080, 1920); }
    let n = 0;
    for (const c of cues) { if (c.kind === 'speed') { if (inside(c, vt)) drawSpeed(ctx, c, vt, n % 3); n++; } }
    const capY = captionY(st);
    n = 0;
    for (const c of cues) {
      if (c.kind !== 'emoji') continue;
      if (inside(c, vt)) {
        const u = vt - c.at, s = popScale(u), a = emojiAlpha(u), [bx, by, size] = emojiBox(capY, 1080, 1920, n);
        if (s > 0 && a > 0) {
          emojiFont(ctx, c.emoji || EMOJI[0], size * s); ctx.globalAlpha = a; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillStyle = '#FFFFFF';
          ctx.fillText(c.emoji || EMOJI[0], bx + size / 2, by + size / 2); ctx.globalAlpha = 1;
        }
      }
      n++;
    }
    if (st.captions !== false && !recut(st)) {          // after a cut the export places them again: the old times would mislead
      for (const g of stageList(st)) {
        if (!(vt >= g.at && vt < g.at + g.dur)) continue;
        const text = '*' + String(g.text || '').replace(/\*/g, '').toUpperCase() + '*';        // captions.stage_events: upper case
        let px = 64; ctx.font = px + 'px ' + TEXT_FONT;
        const w = ctx.measureText(text).width; if (w > 960) { px = px * 960 / w; ctx.font = px.toFixed(2) + 'px ' + TEXT_FONT; }
        ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round';
        const sy = g.up === true ? capY - 104 : capY;                    // captions.stage_events: 'up' = one line above the captions
        ctx.lineWidth = px * .18; ctx.strokeStyle = '#000000'; ctx.strokeText(text, 540, sy);
        ctx.fillStyle = '#39F3FF'; ctx.fillText(text, 540, sy);
      }
    }
    if (cardOn(st) && (replay !== null || (!playing && vt >= L - .05))) { drawCard(ctx, st); cardShown = true; }
    ctx.restore();
    drawTimeline();
  }

  // ---- Create clips / creator styles: the Hype edit switch. Five hidden inputs hold it (injected into the page), HypeFields() reads them
  const HY_IDS = { on: 'hy-on', level: 'hy-level', famous: 'hy-famous', music: 'hy-music', caps: 'hy-caps' };
  const gid = id => (typeof document === 'object' && typeof document.getElementById === 'function') ? document.getElementById(id) : null;
  const hyVal = k => { const e = gid(HY_IDS[k]); return e ? String(e.value == null ? '' : e.value) : ''; };
  const hySet = (k, v) => { const e = gid(HY_IDS[k]); if (e) e.value = v; };
  const hyOn = () => hyVal('on') === 'true';
  let hyWaiting = false, hyWatching = false;      // the hype caption preset could not be applied yet (presets still loading)
  const hyCaps = () => { try { const c = JSON.parse(hyVal('caps') || 'null'); return c && typeof c === 'object' ? c : null; } catch (e) { return null; } };
  function HypeFields() {
    if (!hyOn()) return { hype: false };
    const out = { hype: true, hype_level: LEVELS.includes(hyVal('level')) ? hyVal('level') : 'medium', hype_famous: hyVal('famous') === 'true', hype_music: hyVal('music') || 'auto' };
    const c = hyCaps();
    if (c) out.hype_caps = c;
    return out;
  }
  HypeFields.load = function (s) {
    s = s || {};
    const on = s.hype === true;
    hySet('on', on ? 'true' : ''); hySet('level', on && LEVELS.includes(s.hype_level) ? s.hype_level : 'medium');
    hySet('famous', on && s.hype_famous === true ? 'true' : ''); hySet('music', on && typeof s.hype_music === 'string' && s.hype_music ? s.hype_music : 'auto');
    hySet('caps', on && s.hype_caps && typeof s.hype_caps === 'object' ? JSON.stringify(s.hype_caps) : '');
  };
  const RB_NOTE = { light: 'Light: an effect every 6 s', medium: 'Medium: an effect every 3\u20134 s', max: 'Max: an effect every 2\u20133 s' };
  HypeFields.rbPane = function () {
    const on = hyOn(), chip = (k, n, sel) => '<button type="button" class="rb-chip' + (sel ? ' on' : '') + '" data-hyrb="' + k + '" aria-pressed="' + sel + '">' + n + '</button>';
    let h = '<div class="hy-rb"><h4>Hype edit</h4><div class="rb-row">' + chip('on', 'Hype edit', on) + '</div>';
    if (on) {
      const lv = LEVELS.includes(hyVal('level')) ? hyVal('level') : 'medium';
      h += '<div class="rb-row">' + LEVELS.map(v => chip('level:' + v, v.charAt(0).toUpperCase() + v.slice(1), lv === v)).join('') + '</div>' +
        '<p class="rb-note">' + RB_NOTE[lv] + '. ' + (hyWaiting ? 'Captions will switch to Hype once the caption styles load.' : 'Captions switched to Hype') +
        '; turn Hype edit off to get yours back.</p>';
    }
    return h + '</div>';
  };
  HypeFields.rbEvent = function (t) {
    const b = t && typeof t.closest === 'function' && t.closest('[data-hyrb]');
    if (!b) return false;
    const v = String(b.dataset.hyrb || ''), L = window.captionLook;
    if (v === 'on') {
      if (!hyOn()) {
        let snap = null;
        try { snap = L && L.snapshot ? L.snapshot() : null; } catch (e) { snap = null; }
        hySet('caps', snap ? JSON.stringify(snap) : ''); hySet('on', 'true');
        hyWaiting = false;
        if (L && L.applyPreset && L.applyPreset('hype') === false) {
          hyWaiting = true;
          if (!hyWatching && typeof L.onChange === 'function') {      // once the presets arrive, apply it (only while Hype is still on)
            hyWatching = true;
            L.onChange(() => {
              if (!hyWaiting) return;
              if (!hyOn()) { hyWaiting = false; return; }
              hyWaiting = false;
              if (window.captionLook.applyPreset('hype') === false) hyWaiting = true;
            });
          }
        }
      } else {
        const caps = hyCaps();
        hySet('on', ''); hySet('caps', ''); hyWaiting = false;
        if (L) { if (caps && L.restore) L.restore(caps); else if (L.applyPreset) L.applyPreset('karaoke'); }
      }
    } else if (v.startsWith('level:') && LEVELS.includes(v.slice(6)) && hyOn()) hySet('level', v.slice(6));
    return true;
  };
  function injectHypeFields() {
    if (typeof document !== 'object' || !document.body || gid(HY_IDS.on)) return;
    const box = document.createElement('div');
    box.id = 'hy-fields'; box.hidden = true;
    box.innerHTML = Object.keys(HY_IDS).map(k => '<input type="hidden" id="' + HY_IDS[k] + '">').join('');
    document.body.appendChild(box);
    HypeFields.load({});
  }
  if (typeof document === 'object' && typeof document.addEventListener === 'function') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', injectHypeFields); else injectHypeFields();
  }
  window.HypeFields = HypeFields;
  window.HypeDraw = { STYLE_KEYS, CLIP_KEYS, LEVELS, KINDS, EMOJI, DUR, END_CARD, ACCENTS, FLASH_COLOURS, MAX_CUES, MIN_GAP, BASICS, SOUND_TAGS, EMOJI_TAGS, FX, CAP_KEYS,
    zoomValue, shakeOffset, popScale, emojiAlpha, emojiBox, emojiPad, hypeY, streaks, clampAt, musicLevel, load, changes, scopeProblem, styleChanges, defaultSound, pane, event, transform, paint,
    hidesCaptions: () => cardShown, setLibrary: l => { lib = { sounds: (l && l.sounds) || [], music: (l && l.music) || [] }; } };
})();
