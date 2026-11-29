// Opening headings in the Editor: the Heading tab and a preview that draws what the export burns in.
// Mirrors headings.py: keys, defaults, text rules, positions and entrances are exact ports (tested from node against Python);
// the drawing is a canvas port of the Pillow looks (same sizes, colours, wrap, shrink-to-fit and placement). The four classic
// looks are a still approximation of hooks._styled / the box. editor.js calls in through one-line hooks only.
(function () {
  const KEYS = ['hook_in', 'hook_pos', 'hook_key', 'hook_c1', 'hook_c2', 'hook_size'];
  const DEFAULTS = { hook_in: 'pop', hook_pos: 'under_cam', hook_key: '', hook_c1: '#FFE600', hook_c2: '#FF3D6E', hook_size: 1 };
  const NEW = ['impact2', 'highlight', 'glass', 'outline', 'split', 'news', 'gradient', 'bubble'];
  const CLASSIC = ['impact', 'neon', 'banner', 'box'];
  const FALLBACK = { impact2: 'impact', outline: 'impact', gradient: 'impact', highlight: 'banner', split: 'banner', glass: 'box', bubble: 'box', news: 'box' };
  const ENTRANCES = [['pop', 'Pop word by word'], ['slide', 'Slide up'], ['drop', 'Drop in'], ['punch', 'Zoom punch'], ['wipe', 'Wipe'], ['type', 'Type on']];
  const POSITIONS = [['under_cam', 'Under the facecam'], ['middle', 'Middle'], ['over_cam', 'Over the facecam']];
  const NAMES = { impact2: 'Impact (better)', highlight: 'Highlighter', glass: 'Glass card', outline: 'Outlined pop', split: 'Two-line split',
    news: 'Breaking strip', gradient: 'Gradient', bubble: 'Speech bubble', impact: 'Impact', neon: 'Neon', banner: 'Banner', box: 'Box' };
  // the colours each look uses (key, label): a colour picker that changes nothing is left out
  const COLOURS = { impact2: [['hook_c1', 'Key word']], highlight: [['hook_c1', 'Marker'], ['hook_c2', 'Key word']], glass: [['hook_c1', 'Key word']],
    outline: [['hook_c1', 'Key word'], ['hook_c2', 'Shadow']], split: [['hook_c2', 'Label'], ['hook_c1', 'Key word']], news: [['hook_c2', 'Tag and key word']],
    gradient: [['hook_c1', 'Left'], ['hook_c2', 'Right']], bubble: [['hook_c2', 'Key word']] };
  const PER_WORD = ['pop', 'drop', 'type'];
  const UPPER = ['impact2', 'highlight', 'outline', 'gradient'];
  const FONT_PX = { glass: 21, bubble: 20, news: 18 };
  const INSET = { impact2: 28, outline: 28, gradient: 28, split: 28, highlight: 40, glass: 52, bubble: 56, news: 30 };
  const STOP = new Set(('the a an and or but for with from that this these those have has had not are was were you your they them their his her its our out ' +
    'into over under what when where which while would could should about because there then than just like very really actually also still more most some ' +
    'any only').split(' '));
  const WHITE = '#FFFFFF', BLACK = '#000000', INK = '#111111';

  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  // Python's round(): halves go to the even neighbour (round(6 * 3.75) == 22)
  const pyRound = x => { const f = Math.floor(x), d = x - f; return d > .5 ? f + 1 : d < .5 ? f : (f % 2 === 0 ? f : f + 1); };
  const hex = v => /^#[0-9a-f]{6}$/i.test(String(v || '')) ? String(v).toUpperCase() : null;
  const now = () => (typeof performance === 'object' && performance.now ? performance.now() : Date.now());
  const later = f => { if (typeof requestAnimationFrame === 'function') requestAnimationFrame(f); else if (typeof setTimeout === 'function') setTimeout(f, 16); };

  // ---------- text rules (Python str methods)
  const WS = /[\t\n\v\f\r \x1c-\x1f\x85\xa0\u1680\u2000-\u200A\u2028\u2029\u202F\u205F\u3000]+/;     // str.isspace()
  const pySplit = s => String(s).split(WS).filter(Boolean);
  const ALNUM = /[\p{L}\p{N}]/u;                                                                       // str.isalnum()
  const DIGIT = /[\p{Nd}\u00B2\u00B3\u00B9\u1369-\u1371\u19DA\u2070\u2074-\u2079\u2080-\u2089\u2460-\u2468\u2474-\u247C\u2488-\u2490\u24EA\u24F5-\u24FD\u24FF\u2776-\u277E\u2780-\u2788\u278A-\u2792\u{10A40}-\u{10A43}\u{10E60}-\u{10E68}\u{11052}-\u{1105A}\u{1F100}-\u{1F10A}]/u;  // str.isdigit()
  const alnum = s => Array.from(s).filter(ch => ALNUM.test(ch)).join('');
  const isEmoji = o => (o >= 0x1F000 && o <= 0x1FAFF) || (o >= 0x2600 && o <= 0x27BF) || (o >= 0x2B00 && o <= 0x2BFF) || (o >= 0x2190 && o <= 0x23FF);   // frames._is_emoji

  function drawable(text) {
    for (const ch of String(text)) {
      const o = ch.codePointAt(0);
      if (!(o < 0x80 || (o >= 0xA0 && o <= 0x24F) || (o >= 0x2000 && o <= 0x206F) || (o >= 0x20A0 && o <= 0x20CF) || o === 0x200D || o === 0xFE0F || isEmoji(o))) return false;
    }
    return true;
  }
  function clean(text) {
    let t = pySplit(text ? String(text) : '').join(' ');
    const cps = Array.from(t);
    if (cps.length > 60) { t = cps.slice(0, 60).join(''); const i = t.lastIndexOf(' '); if (i >= 0) t = t.slice(0, i); }
    return t;
  }
  // styling.text_field: braces and backslashes replaced, whitespace collapsed, cut to `limit` characters
  const textField = (v, limit) => Array.from(pySplit(String(v || '').replace(/\{/g, '(').replace(/\}/g, ')').replace(/\\/g, '/')).join(' ')).slice(0, limit).join('');
  // hooks.keyword: (line, word) of the word to accent: a number first, otherwise the longest meaningful word
  function keyword(lines) {
    let best = null;
    lines.forEach((line, i) => pySplit(line).forEach((word, j) => {
      const core = alnum(word);
      if (!core) return;
      const n = Array.from(core).length;
      const score = (DIGIT.test(core) ? 100 : 0) + (!STOP.has(core.toLowerCase()) && n >= 4 ? n : 0);
      if (best === null || score > best[0]) best = [score, i, j];
    }));
    return best && best[0] > 0 ? [best[1], best[2]] : null;
  }
  const core = w => alnum(String(w).toLowerCase());
  // headings.accent_index: every word matching the key word (letters and digits, any case), else the one hooks.keyword picks
  function accentIndex(words, key) {
    if (key) { const c = core(key); return words.map((w, i) => (c && core(w) === c ? i : -1)).filter(i => i >= 0); }
    const best = keyword([words.join(' ')]);
    return best ? [best[1]] : [];
  }

  // ---------- motion (headings.bezier / word_motion / block_motion / entrance_seconds, line for line)
  const unit = v => Math.min(Math.max(v, 0), 1);
  function bezier(x1, y1, x2, y2, t) {
    if (t <= 0) return 0;
    if (t >= 1) return 1;
    let lo = 0, hi = 1, s, u;
    for (let n = 0; n < 60; n++) {
      s = (lo + hi) / 2; u = 1 - s;
      if (3 * u * u * s * x1 + 3 * u * s * s * x2 + s * s * s < t) lo = s; else hi = s;
    }
    s = (lo + hi) / 2; u = 1 - s;
    return 3 * u * u * s * y1 + 3 * u * s * s * y2 + s * s * s;
  }
  function wordMotion(entrance, t, i) {
    if (entrance === 'pop') { const e = bezier(.2, 1.6, .4, 1, (t - .07 * i) / .45); return [.2 + .8 * e, 0, 0, 0, unit(e)]; }
    if (entrance === 'drop') { const e = bezier(.3, 1.5, .5, 1, (t - .07 * i) / .55); return [1, 0, -60 * (1 - e), -8 * (1 - e), unit(e)]; }
    if (entrance === 'type') return [1, 0, 0, 0, t >= .11 * (i + 1) ? 1 : 0];
    return [1, 0, 0, 0, 1];
  }
  function blockMotion(entrance, t) {
    if (entrance === 'slide') { const e = bezier(.2, .9, .3, 1, t / .5); return [1, 0, 40 * (1 - e), unit(e), 0, 1]; }
    if (entrance === 'punch') { const e = bezier(.2, 1.4, .4, 1, t / .4); return [2.2 - 1.2 * e, 0, 0, unit(e), Math.max(0, 6 * (1 - e)), 1]; }
    if (entrance === 'wipe') { const e = bezier(0, 0, .58, 1, t / .6); return [1, 0, 0, 1, 0, e]; }
    return [1, 0, 0, 1, 0, 1];
  }
  function entranceSeconds(entrance, n) {
    if (entrance === 'pop') return .45 + .07 * (n - 1);
    if (entrance === 'drop') return .55 + .07 * (n - 1);
    if (entrance === 'type') return .11 * n;
    return { slide: .5, punch: .4, wipe: .6 }[entrance];
  }

  // ---------- position (layouts.text_positions hook_y, headings.cam_layer, headings.top_y)
  const geometry = (layout, top, W, H) => window.FrameDraw.geometry(layout, top, W, H, false);
  function hookY(layout, top, W, H) {
    const cam = geometry(layout, top, W, H).layers.find(l => l.source === 'cam');
    let y = 260 * H / 1920;
    if (cam && cam.y < 100 * H / 1920) y = cam.y + cam.h + 30 * H / 1920;
    if (layout === 'side') y = 260 * H / 1920;
    return pyRound(y);
  }
  const camLayer = (layout, top, W, H) => geometry(layout, top, W, H).layers.find(l => l.source === 'cam') || null;
  function topY(pos, layout, cam, W, H, boxH, hy) {
    const k = Math.min(W / 288, H / 512), safe = pyRound(72 * H / 1920);
    let y;
    if (pos === 'middle') y = pyRound(H * 300 / 512);
    else if (!cam || layout === 'side') y = hy;
    else if (pos === 'over_cam') y = Math.max(cam.y + pyRound(6 * k), safe);
    else {
      y = cam.y + cam.h + pyRound(12 * k);
      if (y + boxH > H - pyRound(H * .06)) y = Math.max(safe, cam.y - boxH - pyRound(12 * k));
    }
    return Math.max(0, Math.min(y, H - boxH));
  }

  // ---------- settings
  let had = new Set(), origDuration = 8, template = '', override = {}, replay = null, lastRepaint = null;
  // after a replay (and on opening a clip) the finished heading stays on the paused preview until the playhead moves
  let hold = null, lastVt = 0;
  const isNew = look => NEW.includes(look);
  function full(st) {
    const n = Number(st.hook_size);
    return { hook_style: st.hook_style, hook_in: ENTRANCES.some(e => e[0] === st.hook_in) ? st.hook_in : DEFAULTS.hook_in,
      hook_pos: POSITIONS.some(p => p[0] === st.hook_pos) ? st.hook_pos : DEFAULTS.hook_pos, hook_key: textField(st.hook_key, 30),
      hook_c1: hex(st.hook_c1) || DEFAULTS.hook_c1, hook_c2: hex(st.hook_c2) || DEFAULTS.hook_c2,
      hook_size: st.hook_size === '' || st.hook_size == null || !isFinite(n) ? DEFAULTS.hook_size : clamp(n, .7, 1.4) };
  }
  const duration = st => { const n = Number(st.hook_duration); return isFinite(n) && st.hook_duration !== '' && st.hook_duration != null ? clamp(n, 2, 60) : 8; };
  function load(st, settings, info) {
    const s = settings || {};
    had = new Set();
    KEYS.concat(['hook_duration']).forEach(k => { if (Object.prototype.hasOwnProperty.call(s, k) && s[k] !== null && s[k] !== undefined) { st[k] = s[k]; had.add(k); } });
    st.hook_duration = duration(st);
    origDuration = st.hook_duration;
    template = s.template && s.template !== 'none' ? String(s.template) : '';
    override = {}; replay = null; hold = 0;
  }
  // what the export / creator style gets: nothing for an untouched classic clip
  function changes(st) {
    if (!st) return {};
    const out = {}, keep = isNew(st.hook_style) || KEYS.some(k => had.has(k)), dur = duration(st), moved = dur !== origDuration;
    if (keep) { const f = full(st); KEYS.forEach(k => { out[k] = f[k]; }); }
    if (moved || (keep && had.has('hook_duration'))) out.hook_duration = dur;
    return out;
  }

  // ---------- measuring (Pillow's Poppins Black metrics: ascent ceil(1.05 em), descent ceil(.35 em))
  const TEXT_FONT = '"Poppins Black", "Segoe UI Emoji", sans-serif';
  const EMOJI_FONT = '"Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji", sans-serif';
  const CLASSIC_FONT = '"Montserrat Black", "Nirmala UI", sans-serif';
  const font = (size, emo) => size.toFixed(3) + 'px ' + (emo ? EMOJI_FONT : TEXT_FONT);
  const metrics = size => [Math.ceil(1.05 * size - 1e-9), Math.ceil(.35 * size - 1e-9)];
  let fontAsked = false, fontsReady = false;
  function askFonts() {
    if (fontAsked) return;
    fontAsked = true;
    const f = typeof document === 'object' && document.fonts;
    if (!f || typeof f.load !== 'function') return;
    Promise.all([f.load('40px "Poppins Black"'), f.load('40px "Montserrat Black"')]).then(() => {
      fontsReady = true; cache.clear(); layouts.clear(); drawTiles();
      if (lastRepaint) lastRepaint();
    }).catch(() => {});
  }
  const cache = new Map();
  function measure(ctx, text, f) {
    const key = f + '|' + text;
    let m = cache.get(key);
    if (m) return m;
    ctx.font = f;
    const kern = 'fontKerning' in ctx, was = kern ? ctx.fontKerning : null;
    if (kern) ctx.fontKerning = 'none';                  // measured as drawn (textStyle turns kerning off)
    const r = ctx.measureText(text) || {}, w = Number(r.width) || 0;
    if (kern) ctx.fontKerning = was;
    const ok = v => typeof v === 'number' && isFinite(v);
    m = { w, l: ok(r.actualBoundingBoxLeft) ? r.actualBoundingBoxLeft : 0, r: ok(r.actualBoundingBoxRight) ? r.actualBoundingBoxRight : w,
      a: ok(r.actualBoundingBoxAscent) ? r.actualBoundingBoxAscent : null, d: ok(r.actualBoundingBoxDescent) ? r.actualBoundingBoxDescent : 0 };
    if (cache.size > 4000) cache.clear();
    cache.set(key, m);
    return m;
  }
  // headings._runs: emoji runs and text runs; U+FE0F / U+200D are never drawn as text, a non-ASCII character followed by
  // U+FE0F is an emoji (drawn with the FE0F so the browser picks its emoji form)
  function runsOf(word) {
    const cps = Array.from(word), parts = [];
    cps.forEach((ch, n) => {
      const o = ch.codePointAt(0);
      if (o === 0x200D || o === 0xFE0F) return;
      const styled = o >= 0x80 && cps[n + 1] === '\uFE0F', emo = isEmoji(o) || styled, draw = styled ? ch + '\uFE0F' : ch;
      const last = parts[parts.length - 1];
      if (last && last.emo === emo) { last.text += draw; last.n++; } else parts.push({ emo, text: draw, n: 1 });
    });
    return parts;
  }
  // headings._block: greedy word wrap at font `size` px and letter-spacing `ls` px into lines no wider than `width`
  function block(ctx, words, size, ls, width) {
    const runs = words.map(w => runsOf(w).map(r => {
      const m = measure(ctx, r.text, font(size, r.emo));
      return Object.assign({}, r, { m, w: m.w + ls * r.n });
    }));
    const widths = runs.map(rs => rs.reduce((s, r) => s + r.w, 0));
    const space = measure(ctx, ' ', font(size)).w + ls;
    const lines = [];
    let line = [], used = 0;
    widths.forEach((w, i) => {
      if (line.length && used + space + w > width) { lines.push(line); line = []; }
      used = line.length ? used + space + w : w;
      line.push(i);
    });
    if (line.length) lines.push(line);
    return { size, ls, words, runs, widths, space, lines, width };
  }
  const lineW = (b, line) => line.reduce((s, i) => s + b.widths[i], 0) + b.space * (line.length - 1);
  function fit(make) {
    let s = 1, blocks = make(s);
    while (blocks.reduce((n, b) => n + b.lines.length, 0) > 3 && s > .6) { s *= .92; blocks = make(s); }
    for (let n = 0; n < 12; n++) {
      const over = Math.max(...blocks.map(b => (b.widths.length ? Math.max(...b.widths) : 0) / b.width));
      if (over <= 1) break;
      s /= over * 1.005;
      blocks = make(s);
    }
    return [s, blocks];
  }
  // headings._placed: every word with its pen x and baseline; left(line width) is the line's left edge
  function placed(b, y0, left) {
    const [asc, desc] = metrics(b.size), lh = 1.08 * b.size, out = [];
    b.lines.forEach((line, n) => {
      let x = left(lineW(b, line));
      const base = y0 + n * lh + (lh - asc - desc) / 2 + asc;
      line.forEach(i => { out.push({ i, x, base }); x += b.widths[i] + b.space; });
    });
    return out;
  }
  // ink box of word i drawn from pen x on baseline `base` (null when nothing draws)
  function ink(b, i, x, base) {
    let box = null, px = x;
    for (const r of b.runs[i]) {
      const a = r.m.a === null ? .74 * b.size : r.m.a;
      const x1 = px + r.m.r + (r.emo ? 0 : b.ls * Math.max(0, r.n - 1)), x0 = px - r.m.l;
      if (x1 > x0 || a + r.m.d > 0) box = union(box, [x0, base - a, Math.max(x1, x0 + .01), base + r.m.d]);
      px += r.w;
    }
    return box;
  }
  const union = (a, b) => (!a ? b : !b ? a : [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])]);
  const grow = (r, l, t, rt, bt) => [r[0] - l, r[1] - t, r[2] + rt, r[3] + bt];

  // ---------- drawing primitives
  function rr(ctx, x0, y0, x1, y1, r) {
    const w = x1 - x0, h = y1 - y0;
    r = Math.max(0, Math.min(r, w / 2, h / 2));
    ctx.moveTo(x0 + r, y0); ctx.arcTo(x1, y0, x1, y1, r); ctx.arcTo(x1, y1, x0, y1, r); ctx.arcTo(x0, y1, x0, y0, r); ctx.arcTo(x0, y0, x1, y0, r); ctx.closePath();
  }
  function fillRR(ctx, box, r, style) { ctx.fillStyle = style; ctx.beginPath(); rr(ctx, box[0], box[1], box[2], box[3], r); ctx.fill(); }
  // device px per drawing unit (shadow blur and offsets are not scaled by the transform)
  function dev(ctx) {
    try { const m = ctx.getTransform(); const s = Math.hypot(m.a, m.b); return isFinite(s) && s > 0 ? s : 1; } catch (e) { return 1; }
  }
  // the text runs of word w (pen x, baseline) through fn(text, x, y); emoji runs are skipped
  function eachText(ctx, b, w, fn, dx, dy) {
    let x = w.x + (dx || 0);
    const y = w.base + (dy || 0);
    for (const r of b.runs[w.i]) {
      if (!r.emo) {
        ctx.font = font(b.size);
        if (b.ls) for (const ch of r.text) { fn(ch, x, y); x += measure(ctx, ch, font(b.size)).w + b.ls; }
        else { fn(r.text, x, y); x += r.w; }
      } else x += r.w;
    }
  }
  function emoji(ctx, b, w) {
    let x = w.x;
    for (const r of b.runs[w.i]) {
      if (r.emo) { ctx.font = font(b.size, true); ctx.fillStyle = BLACK; ctx.fillText(r.text, x, w.base); }
      x += r.w;
    }
  }
  function textStyle(ctx) {
    ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic'; ctx.lineJoin = 'round'; ctx.lineCap = 'round'; ctx.miterLimit = 2;
    if ('fontKerning' in ctx) ctx.fontKerning = 'none';
  }
  const fillT = ctx => (t, x, y) => ctx.fillText(t, x, y);
  const strokeT = ctx => (t, x, y) => ctx.strokeText(t, x, y);
  const bothT = ctx => (t, x, y) => { ctx.strokeText(t, x, y); ctx.fillText(t, x, y); };

  // one word as headings._word draws it: { core (places the heading), box (all it draws; the per-word pivot), draw(ctx) }
  function wordPart(look, b, w, k, colour, c, W, accent) {
    const base = ink(b, w.i, w.x, w.base);
    if (!base) return null;
    let core = base, box = base;
    const r = Math.max(1, 1.25 * k);
    if (look === 'impact2') core = box = grow(base, 3.5 * k, 3.5 * k, 3.5 * k, 8.5 * k);
    else if (look === 'kicker') core = box = grow(base, 2.5 * k, 2.5 * k, 2.5 * k, 2.5 * k);
    else if (look === 'outline') core = box = grow(base, r, r, r + 4 * k, r + 4 * k);
    else if (look === 'gradient') { core = grow(base, 0, 0, 0, 3 * k); box = grow(core, 6 * k, 6 * k, 6 * k, 6 * k); }
    const draw = ctx => {
      ctx.save(); textStyle(ctx);
      if (look === 'impact2') {                  // black stroke 3.5 and its black shadow 5 below
        ctx.fillStyle = ctx.strokeStyle = BLACK; ctx.lineWidth = 7 * k;
        eachText(ctx, b, w, bothT(ctx), 0, 5 * k); eachText(ctx, b, w, strokeT(ctx));
        ctx.fillStyle = colour; eachText(ctx, b, w, fillT(ctx));
      } else if (look === 'kicker') {             // split line 1: black stroke 2.5
        ctx.strokeStyle = BLACK; ctx.lineWidth = 5 * k; eachText(ctx, b, w, strokeT(ctx));
        ctx.fillStyle = colour; eachText(ctx, b, w, fillT(ctx));
      } else if (look === 'outline') {            // hollow ring, c2 shadow of the grown glyph
        ctx.fillStyle = ctx.strokeStyle = c.c2; ctx.lineWidth = 2 * r; eachText(ctx, b, w, bothT(ctx), 4 * k, 4 * k);
        if (accent) { ctx.fillStyle = colour; eachText(ctx, b, w, fillT(ctx)); }
        else { ctx.strokeStyle = colour; eachText(ctx, b, w, strokeT(ctx)); }
      } else if (look === 'gradient') {           // soft black edge, black shadow 3 below, gradient fill c1 -> c2 across the frame
        ctx.save(); ctx.shadowColor = BLACK; ctx.shadowBlur = 4 * k * dev(ctx); ctx.fillStyle = ctx.strokeStyle = BLACK; ctx.lineWidth = 2 * k;
        eachText(ctx, b, w, bothT(ctx)); eachText(ctx, b, w, bothT(ctx), 0, 3 * k); ctx.restore();
        ctx.fillStyle = BLACK; eachText(ctx, b, w, fillT(ctx), 0, 3 * k);
        const g = ctx.createLinearGradient(14 * k, 0, W - 14 * k, 0);
        g.addColorStop(0, c.c1); g.addColorStop(1, c.c2);
        ctx.fillStyle = g; eachText(ctx, b, w, fillT(ctx));
      } else { ctx.fillStyle = colour; eachText(ctx, b, w, fillT(ctx)); }
      emoji(ctx, b, w);
      ctx.restore();
    };
    return { core, box, draw };
  }

  // headings._split: small stroked kicker (first half, upper case) over a big tilted c2 label (one part, its shadow included)
  function splitLayout(ctx, words, hs, c, k, W, size) {
    const n = words.length, first = words.slice(0, Math.floor(n / 2)).map(w => w.toUpperCase()), rest = words.slice(Math.floor(n / 2));
    const [, [b1, b2]] = fit(s => [block(ctx, first, 17 * size * s, k, W - 28 * k), block(ctx, rest, 26 * size * s, 0, W - 48 * k)]);
    const cx = W / 2;
    const parts = placed(b1, 0, lw => cx - lw / 2).map(w => wordPart('kicker', b1, w, k, WHITE, c, W));
    const accents = accentIndex(rest, hs.hook_key);
    const lw = Math.max(...b2.lines.map(line => lineW(b2, line))) + 20 * k, lh = b2.lines.length * 1.08 * b2.size + 8 * k;
    const top = b1.lines.length ? b1.lines.length * 1.08 * b1.size + 4 * k : 0;
    const pad = Math.ceil(12 * k), cw = Math.ceil(lw) + 2 * pad, ch = Math.ceil(lh) + 2 * pad;
    const rect = [(cw - lw) / 2, (ch - lh) / 2, (cw + lw) / 2, (ch + lh) / 2], shadow = [rect[0], rect[1] + 6 * k, rect[2], rect[3] + 6 * k];
    const words2 = placed(b2, rect[1] + 3 * k, w => cw / 2 - w / 2).map(w => wordPart('plain', b2, w, k, accents.includes(w.i) ? c.c1 : WHITE, c, W)).filter(Boolean);
    const P = [cx, top + lh / 2], a = -2 * Math.PI / 180, cos = Math.cos(a), sin = Math.sin(a), R = 8 * k;
    // bounds of the rotated rounded rects: the inner corners turned, grown by the radius
    let core = null;
    for (const q of [rect, shadow]) {
      for (const [x, y] of [[q[0] + R, q[1] + R], [q[2] - R, q[1] + R], [q[0] + R, q[3] - R], [q[2] - R, q[3] - R]]) {
        const u = x - cw / 2, v = y - ch / 2, X = P[0] + cos * u - sin * v, Y = P[1] + sin * u + cos * v;
        core = union(core, [X - R, Y - R, X + R, Y + R]);
      }
    }
    const label = { core, box: core, draw: cx2 => {
      cx2.save(); cx2.translate(P[0], P[1]); cx2.rotate(a); cx2.translate(-cw / 2, -ch / 2);
      fillRR(cx2, shadow, R, BLACK); fillRR(cx2, rect, R, c.c2);
      words2.forEach(p => p.draw(cx2));
      cx2.restore();
    } };
    return { bg: null, parts: parts.concat([label]) };
  }

  // headings._layout: the look drawn with frame x (centred on W / 2) and y from 0
  function lookLayout(ctx, look, words, hs, c, k, W) {
    const size = hs.hook_size * k;
    if (look === 'split') return splitLayout(ctx, words, hs, c, k, W, size);
    const cx = W / 2, cased = UPPER.includes(look) ? words.map(w => w.toUpperCase()) : words.slice();
    const ls = look === 'outline' ? 3 * k : 0;
    const [, [b]] = fit(s => [block(ctx, cased, (FONT_PX[look] || 24) * size * s, ls, W - INSET[look] * k)]);
    const accents = look === 'gradient' ? [] : accentIndex(cased, hs.hook_key);
    const [asc, desc] = metrics(b.size), lh = 1.08 * b.size, textH = b.lines.length * lh;
    const widest = Math.max(...b.lines.map(line => lineW(b, line)));
    let bg = null, y0 = 0, left = lw => cx - lw / 2;
    if (look === 'highlight') {                 // a c1 bar per line over 12 %..88 % of the font's content box
      const bars = b.lines.map((line, n) => {
        const lw = lineW(b, line), ct = n * lh + (lh - asc - desc) / 2;
        return [cx - lw / 2 - 6 * k, ct + .12 * (asc + desc), cx + lw / 2 + 6 * k, ct + .88 * (asc + desc)];
      });
      const core = bars.reduce(union, null);
      bg = { core, box: core, draw: x => bars.forEach(bar => { x.fillStyle = c.c1; x.fillRect(bar[0], bar[1], bar[2] - bar[0], bar[3] - bar[1]); }) };
    } else if (look === 'glass') {              // translucent card, thin light border, soft shadow outside the card
      const card = [cx - widest / 2 - 12 * k, 0, cx + widest / 2 + 12 * k, textH + 16 * k], R = 14 * k, blur = 13 * k, bw = Math.max(1, k);
      const core = [Math.floor(card[0]), 0, Math.ceil(card[2]), Math.ceil(card[3])];
      bg = { core, box: union(core, grow([card[0], card[1] + 10 * k, card[2], card[3] + 10 * k], 2.5 * blur, 2.5 * blur, 2.5 * blur, 2.5 * blur)), draw: x => {
        const d = dev(x);
        x.save(); x.beginPath(); x.rect(-1e5, -1e5, 2e5, 2e5); rr(x, card[0], card[1], card[2], card[3], R); x.clip('evenodd');
        x.shadowColor = 'rgba(0,0,0,.45)'; x.shadowBlur = 2 * blur * d; x.shadowOffsetY = 10 * k * d;
        fillRR(x, card, R, BLACK); x.restore();
        fillRR(x, card, R, 'rgba(18,18,26,.72)');
        x.save(); x.strokeStyle = 'rgba(255,255,255,.28)'; x.lineWidth = bw; x.beginPath();
        rr(x, card[0] + bw / 2, card[1] + bw / 2, card[2] - bw / 2, card[3] - bw / 2, R - bw / 2); x.stroke(); x.restore();
      } };
      y0 = 8 * k;
    } else if (look === 'bubble') {             // white bubble with a tail at its bottom left, hard soft-black shadow
      const bub = [cx - widest / 2 - 14 * k, 0, cx + widest / 2 + 14 * k, textH + 18 * k];
      const tail = [[bub[0] + 34 * k, bub[3] - .5], [bub[0] + 54 * k, bub[3] - .5], [bub[0] + 44 * k, bub[3] + 10 * k]];
      const core = [bub[0], 0, bub[2], bub[3] + 16 * k];
      const shape = (x, dy, style) => {
        fillRR(x, [bub[0], bub[1] + dy, bub[2], bub[3] + dy], 18 * k, style);
        x.beginPath(); tail.forEach(([px, py], n) => (n ? x.lineTo(px, py + dy) : x.moveTo(px, py + dy))); x.closePath(); x.fill();
      };
      bg = { core, box: core, draw: x => { shape(x, 6 * k, 'rgba(0,0,0,.35)'); shape(x, 0, WHITE); } };
      y0 = 9 * k;
    } else if (look === 'news') {               // "BREAKING" tag over a full-width white strip with a c2 left border
      const tf = font(11 * k), [ta, td] = metrics(11 * k);
      const tagW = Array.from('BREAKING').reduce((s, ch) => s + measure(ctx, ch, tf).w + k, 0) + 16 * k, tagH = ta + td + 8 * k;
      const stripB = tagH + textH + 14 * k, core = [0, 0, W, stripB];
      bg = { core, box: core, draw: x => {
        x.fillStyle = c.c2; x.fillRect(12 * k, 0, tagW, tagH);
        x.fillStyle = WHITE; x.fillRect(0, tagH, W, stripB - tagH);
        x.fillStyle = c.c2; x.fillRect(0, tagH, 6 * k, stripB - tagH);
        x.save(); textStyle(x); x.font = tf; x.fillStyle = WHITE;
        let px = 20 * k;
        for (const ch of 'BREAKING') { x.fillText(ch, px, 4 * k + ta); px += measure(x, ch, tf).w + k; }
        x.restore();
      } };
      y0 = tagH + 7 * k; left = () => 18 * k;
    }
    const plain = { highlight: BLACK, news: INK, bubble: INK }[look] || WHITE;
    const accent = ['highlight', 'news', 'bubble'].includes(look) ? c.c2 : c.c1;
    const parts = placed(b, y0, left).map(w => wordPart(look, b, w, k, accents.includes(w.i) ? accent : plain, c, W, accents.includes(w.i)));
    return { bg, parts };
  }

  // headings.layers: background + one part per word (split: the label is one), placed so the visible element lands at top_y
  const layouts = new Map();
  function build(ctx, hs, text, W, H, layout, top) {
    text = clean(text);
    if (!text) return null;
    hs = Object.assign({}, DEFAULTS, hs);
    const key = JSON.stringify([hs.hook_style, KEYS.map(k => hs[k]), text, W, H, layout, top, fontsReady]);
    if (layouts.has(key)) return layouts.get(key);
    const look = hs.hook_style, k = Math.min(W / 288, H / 512), c = { c1: hex(hs.hook_c1) || DEFAULTS.hook_c1, c2: hex(hs.hook_c2) || DEFAULTS.hook_c2 };
    ctx.save();
    const { bg, parts: raw } = lookLayout(ctx, look, pySplit(text), hs, c, k, W);
    ctx.restore();
    const parts = raw.filter(Boolean);
    parts.forEach((p, n) => { p.index = n; });
    const shown = (bg ? [bg] : []).concat(parts);
    let A = shown.map(p => p.core).reduce(union, null), U = shown.map(p => p.box).reduce(union, null);
    if (!A) A = U = [Math.floor(W / 2), 0, Math.floor(W / 2) + 1, 1];
    let y = 0;
    try { y = topY(hs.hook_pos, layout, camLayer(layout, top, W, H), W, H, A[3] - A[1], hookY(layout, top, W, H)); } catch (e) { y = Math.round(H * .3); }
    const dx = (look === 'news' ? 0 : Math.floor((W - (A[2] - A[0])) / 2)) - A[0], dy = y - A[1];
    const box = [Math.max(0, U[0] + dx), Math.max(0, U[1] + dy), Math.min(W, U[2] + dx), Math.min(H, U[3] + dy)];
    const L = { look, k, W, H, bg, parts, dx, dy, box, entrance: hs.hook_in };
    if (layouts.size > 60) layouts.clear();
    layouts.set(key, L);
    return L;
  }
  function render(ctx, L, t) {
    const k = L.k, entrance = L.entrance;
    ctx.save(); ctx.translate(L.dx, L.dy);
    if (PER_WORD.includes(entrance)) {
      if (L.bg) L.bg.draw(ctx);
      const base = ctx.globalAlpha;
      for (const p of L.parts) {
        const [s, mx, my, deg, a] = wordMotion(entrance, t, p.index);
        if (a <= 0) continue;
        const cx = (p.box[0] + p.box[2]) / 2, cy = (p.box[1] + p.box[3]) / 2;      // the sprite's centre
        ctx.save(); ctx.globalAlpha = base * a;
        ctx.translate(cx + mx * k, cy + my * k); ctx.rotate(deg * Math.PI / 180); ctx.scale(s, s); ctx.translate(-cx, -cy);
        p.draw(ctx); ctx.restore();
      }
    } else {
      const [s, mx, my, a, blur, reveal] = blockMotion(entrance, t);
      if (a > 0 && reveal > 0) {
        ctx.save();
        if (reveal < 1) {                       // wipe: shown up to x = left + reveal * (W - 2 left)
          const left = L.look === 'news' ? 0 : 14 * k;
          ctx.beginPath(); ctx.rect(-1e5, -1e5, left + reveal * (L.W - 2 * left) - L.dx + 1e5, 2e5); ctx.clip();
        }
        const cx = (L.box[0] + L.box[2]) / 2 - L.dx, cy = (L.box[1] + L.box[3]) / 2 - L.dy;
        ctx.globalAlpha *= a;
        ctx.translate(cx + mx * k, cy + my * k); ctx.scale(s, s); ctx.translate(-cx, -cy);
        if (blur > 0 && 'filter' in ctx) ctx.filter = 'blur(' + (blur * k * dev(ctx)).toFixed(2) + 'px)';
        if (L.bg) L.bg.draw(ctx);
        L.parts.forEach(p => p.draw(ctx));
        ctx.restore();
      }
    }
    ctx.restore();
  }
  // the new look at t seconds into its entrance, in output px (W x H; the caller scales the context)
  function drawHeading(ctx, hs, text, t, W, H, layout, top) {
    askFonts();
    const L = build(ctx, hs, text, W, H, layout, top);
    if (!L) return false;
    render(ctx, L, t);
    return true;
  }

  // ---------- the classic looks: a still approximation of hooks._styled / the box (sizes, case, outline, accent, bars)
  const SAFE = t => String(t).replace(/\\/g, '/').replace(/\{/g, '(').replace(/\}/g, ')').replace(/\n/g, ' ');
  // captions.hook_lines: whole words, cut to 60 characters, textwrap.wrap at `width` characters, at most 3 lines
  function hookLines(text, width) {
    const words = clean(SAFE(text)).split(' ').filter(Boolean), lines = [];
    let line = '';
    for (let w of words) {
      while (Array.from(w).length > width) {     // textwrap breaks a word longer than a line
        const room = line ? width - Array.from(line).length - 1 : width;
        if (room > 0) { const head = Array.from(w).slice(0, room).join(''); lines.push(line ? line + ' ' + head : head); line = ''; w = Array.from(w).slice(room).join(''); }
        else { lines.push(line); line = ''; }
      }
      if (!w) continue;
      if (line && Array.from(line).length + 1 + Array.from(w).length > width) { lines.push(line); line = ''; }
      line = line ? line + ' ' + w : w;
    }
    if (line) lines.push(line);
    return lines.slice(0, 3);
  }
  // libass sizes Montserrat Black by its win ascent + descent (1109 + 453 per 1000): em = fs / 1.562, baseline .71 fs below the top
  function classicLayout(ctx, look, text, W, H, y) {
    const scale = Math.min(W / 1080, H / 1920), lines = hookLines(text, Math.max(12, Math.trunc(W / (82 * scale * .6))));
    if (!lines.length) return null;
    const n = lines.length, items = [];
    let box = null;
    const textBlock = (size, top, colourOf, opts) => {
      const fs = pyRound(size * 1.28), em = fs / 1.562, f = em.toFixed(2) + 'px ' + CLASSIC_FONT;
      lines.forEach((line, i) => {
        const words = SAFE(line).toUpperCase().split(' ').filter(Boolean), sp = measure(ctx, ' ', f).w;
        const ws = words.map(w => measure(ctx, w, f).w), lw = ws.reduce((s, v) => s + v, 0) + sp * (words.length - 1);
        let x = W / 2 - lw / 2;
        const base = top + i * fs + .71 * fs;
        words.forEach((w, j) => { items.push({ text: w, x, base, f, colour: colourOf(i, j), opts }); x += ws[j] + sp; });
        box = union(box, [W / 2 - lw / 2, top + i * fs, W / 2 + lw / 2, top + (i + 1) * fs]);
      });
    };
    const shapes = [];
    if (look === 'box') {
      const size = pyRound((n === 1 ? 78 : n === 2 ? 72 : 66) * scale), pad = Math.max(8, pyRound(26 * scale)), lh = pyRound(size * 1.22);
      const bw = Math.min(pyRound(W * .94), pyRound(Math.max(...lines.map(l => Array.from(l).length)) * size * .67) + pad * 2), bh = lh * n + pad * 2;
      const x = Math.floor((W - bw) / 2), top = Math.max(pad, Math.min(pyRound(y), H - bh - pad));
      shapes.push([[x, top, x + bw, top + bh], pyRound(24 * scale), 'rgba(0,0,0,.875)']);
      box = [x, top, x + bw, top + bh];
      textBlock(size, top + pad, () => WHITE, { bord: 2, shad: 0, outline: BLACK });
    } else {
      const PINK = '#FF4BA5', CYAN = '#58E8F7', LIME = '#D4FB58', YELLOW = '#FFE500';
      const accent = { impact: YELLOW, neon: LIME, banner: LIME }[look];
      const size = pyRound(({ 1: 100, 2: 92 }[n] || 80) * scale), lineH = pyRound(size * 1.14), pad = Math.max(8, pyRound(24 * scale));
      const key = keyword(lines), longest = Math.max(...lines.map(l => Array.from(l).length)), boxH = lineH * n;
      const top = Math.max(pad, Math.min(pyRound(y), H - boxH - pad * 4));
      if (look === 'banner') {
        const inset = pad * 2;
        shapes.push([[inset, top - pad, W - inset, top - pad + boxH + pad * 2], pyRound(34 * scale), 'rgba(255,75,165,.906)']);
      }
      if (look === 'impact') {
        const bw = pyRound(Math.min(W * .5, Math.max(160 * scale, longest * size * .33))), bh = Math.max(6, pyRound(10 * scale));
        const by = top + boxH + pyRound(8 * scale), bx = Math.floor((W - bw) / 2);
        shapes.push([[bx, by, bx + bw, by + bh], Math.floor(bh / 2), PINK]);
      }
      const opts = { impact: { bord: pyRound(8 * scale), shad: pyRound(4 * scale), outline: BLACK }, neon: { bord: pyRound(3 * scale), shad: 0, outline: CYAN,
        glow: [PINK, pyRound(14 * scale), pyRound(16 * scale)] }, banner: { bord: pyRound(6 * scale), shad: pyRound(4 * scale), outline: BLACK } }[look];
      textBlock(size, top, (i, j) => (key && key[0] === i && key[1] === j ? accent : WHITE), opts);
    }
    shapes.forEach(s => { box = union(box, s[0]); });
    return { box, draw(x) {
      x.save(); textStyle(x);
      shapes.forEach(([r, rad, style]) => fillRR(x, r, rad, style));
      const pass = fn => items.forEach(it => { x.font = it.f; fn(it); });
      const o = items.length ? items[0].opts : {};
      if (o.glow) {                              // neon: a blurred pink border behind the text
        x.save(); x.strokeStyle = o.glow[0]; x.lineWidth = 2 * o.glow[1]; x.shadowColor = o.glow[0]; x.shadowBlur = 2 * o.glow[2] * dev(x); x.globalAlpha *= .55;
        pass(it => x.strokeText(it.text, it.x, it.base)); x.restore();
      }
      if (o.shad) { x.fillStyle = x.strokeStyle = 'rgba(0,0,0,.5)'; x.lineWidth = 2 * o.bord; pass(it => { x.strokeText(it.text, it.x + o.shad, it.base + o.shad); x.fillText(it.text, it.x + o.shad, it.base + o.shad); }); }
      if (o.bord) { x.strokeStyle = o.outline; x.lineWidth = 2 * o.bord; pass(it => x.strokeText(it.text, it.x, it.base)); }
      pass(it => { x.fillStyle = it.colour; x.fillText(it.text, it.x, it.base); });
      x.restore();
    } };
  }
  function drawClassic(ctx, look, text, W, H, hy) {
    askFonts();
    const L = classicLayout(ctx, CLASSIC.includes(look) ? look : 'impact', text, W, H, hy);
    if (L) L.draw(ctx);
    return !!L;
  }

  // ---------- the preview
  function replayAt() {
    if (!replay) return null;
    const t = (now() - replay.start) / 1000;
    return t <= replay.until ? t : null;
  }
  function startReplay(st, repaint) {
    const s = Object.assign({}, st, override), text = clean(s.hook), n = pySplit(text).length;
    const fresh = isNew(s.hook_style) && drawable(text);
    const entrance = full(s).hook_in, parts = s.hook_style === 'split' ? Math.floor(n / 2) + 1 : n;
    replay = { start: now(), until: (fresh ? entranceSeconds(entrance, Math.max(1, parts)) : .1) + 1.5 };
    const me = replay;
    const tick = () => { if (replay !== me) return; if (replayAt() === null) { replay = null; hold = lastVt; } if (repaint) repaint(); if (replay === me) later(tick); };
    later(tick);
  }
  function paint(ctx, st, vt, W, H) {
    if (!st || template) return false;
    const s = Object.keys(override).length ? Object.assign({}, st, override) : st;
    if (s.hook_enabled === false) return false;
    const text = clean(s.hook);
    if (!text) return false;
    const look = s.hook_style || 'impact', fresh = isNew(look) && drawable(text), dur = duration(s), live = replayAt(), held = Object.keys(override).length > 0;
    lastVt = vt;
    if (hold !== null && vt !== hold) hold = null;
    let t = hold !== null ? Math.max(vt, 99) : vt, alpha = 1;
    if (live !== null) { t = live; alpha = fresh ? 1 : Math.min(1, t / .06); }
    else if (fresh) {
      if (vt >= dur + .3) { if (!held) return false; t = 99; }
      else alpha = clamp((dur + .3 - vt) / .3, 0, 1);
    } else if (vt >= dur) { if (!held) return false; }
    else alpha = clamp(Math.min(vt / .06, (dur - vt) / .18), 0, 1);
    if (held || (hold !== null && live === null)) alpha = 1;      // held on a paused preview (a classic look at 0:00 too)
    if (held) t = 99;                                              // a slider / colour being dragged: the finished heading
    const layout = s.layout || 'stack', top = clamp(Number(s.top) || .32, .2, .5);
    ctx.save(); ctx.scale(W / 1080, H / 1920); ctx.globalAlpha = (ctx.globalAlpha == null ? 1 : ctx.globalAlpha) * alpha;
    try {
      if (fresh) drawHeading(ctx, full(s), text, t, 1080, 1920, layout, top);
      else drawClassic(ctx, CLASSIC.includes(look) ? look : FALLBACK[look] || 'impact', text, 1080, 1920, hookY(layout, top, 1080, 1920));
    } catch (e) { /* a layout the port does not know: no heading on the preview */ }
    ctx.restore();
    return true;
  }

  // ---------- the Heading tab
  function css() {
    if (typeof document !== 'object' || typeof document.getElementById !== 'function' || typeof document.createElement !== 'function' || document.getElementById('hd-css')) return;
    const s = document.createElement('style'); s.id = 'hd-css';
    s.textContent = '.hd-pane{display:flex;flex-direction:column;gap:8px}.hd-pane h4{margin:6px 0 0}.hd-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(96px,1fr));gap:8px}' +
      '.hd-tile{border:1px solid #26292f;background:#0b0c0e;border-radius:12px;padding:5px 5px 6px;cursor:pointer;color:inherit;display:flex;flex-direction:column;gap:5px;align-items:stretch;font-size:12px;font-weight:600;text-align:center}' +
      '.hd-tile canvas{display:block;width:100%;height:52px;border-radius:8px;pointer-events:none}' +
      'html body #clip-editor-view .hd-pane .hd-tile{background:#0b0c0e!important;border-color:#2c3038!important;color:#e8ebf0!important}' +
      'html body #clip-editor-view .hd-pane .hd-tile:hover{border-color:#5a606d!important}' +
      'html body #clip-editor-view .hd-pane .hd-tile.on,html body #clip-editor-view .hd-pane .ed-chip.on{background:#ff6a3d!important;border-color:#ff6a3d!important;color:#ffffff!important;font-weight:700}' +
      '.hd-pane .ed-row{display:flex;flex-wrap:wrap;gap:6px}.hd-pane .hd-field{display:flex;flex-direction:row;flex-wrap:wrap;align-items:center;gap:4px 8px;font-size:13px;text-align:left}.hd-pane .hd-field input{flex:1 1 120px;min-width:0;height:auto}.hd-field small{flex-basis:100%;color:#9a9ea8;font-size:11px}' +
      '.hd-cols{display:flex;gap:14px;flex-wrap:wrap}.hd-pane .hd-cols label{display:flex;flex-direction:row;align-items:center;gap:6px;font-size:12px;color:#c9ced8}' +
      'html body .hd-pane input[type=color]{padding:2px!important;width:44px;height:30px;cursor:pointer}' +
      '.hd-range{display:grid;grid-template-columns:auto minmax(50px,1fr) 46px;align-items:center;gap:8px;font-size:13px}.hd-range input{accent-color:#ff6a3d;width:100%}.hd-range output{color:#9a9ea8;font-size:12px}' +
      '.hd-note{border:1px solid #ff6a3d66;background:#ff6a3d14;border-radius:10px;padding:8px 10px;font-size:13px;margin:0}.hd-hint{color:#9a9ea8;font-size:12px;margin:0}' +
      // the right bar (Create clips) Heading tab
      '.hd-rb{display:flex;flex-direction:column;gap:8px}.hd-rb h4{margin:6px 0 0}.hd-rb .hd-grid{grid-template-columns:repeat(auto-fill,minmax(84px,1fr));gap:6px}' +
      'html body #right-bar .hd-rb .hd-tile{background:#0b0c0e!important;border-color:#2c3038!important;color:#e8ebf0!important;padding:4px 4px 5px;font-size:11px}' +
      'html body #right-bar .hd-rb .hd-tile:hover{border-color:#5a606d!important}' +
      'html body #right-bar .hd-rb .hd-tile.on{background:#ff6a3d!important;border-color:#ff6a3d!important;color:#ffffff!important;font-weight:700}' +
      '.hd-rb .hd-cols{display:flex;gap:12px;flex-wrap:wrap}.hd-rb .hd-cols label{display:flex;flex-direction:row;align-items:center;gap:6px;font-size:12px;color:#c9ced8}' +
      'html body #right-bar input[data-hdrbcol]{padding:2px!important;width:40px;height:28px;cursor:pointer}';
    document.head.appendChild(s);
  }
  const fmt = (k, v) => k === 'hook_size' ? Number(v).toFixed(2) + '×' : (Number(v) % 1 ? Number(v).toFixed(1) : String(Number(v))) + ' s';
  const range = (k, label, lo, hi, step, v) => '<label class="hd-range"><span>' + label + '</span><input type="range" data-hdk="' + k + '" min="' + lo + '" max="' + hi +
    '" step="' + step + '" value="' + v + '" aria-label="' + label + '"><output>' + fmt(k, v) + '</output></label>';
  const chip = (k, v, label, on) => '<button type="button" class="ed-chip' + (on ? ' on' : '') + '" data-hdk="' + k + '" data-hdv="' + v + '" aria-pressed="' + on + '">' + label + '</button>';
  const tile = (look, on) => '<button type="button" class="hd-tile' + (on ? ' on' : '') + '" data-hds="' + look + '" aria-pressed="' + on + '"><canvas data-hdtile="' + look + '" width="192" height="104"></canvas>' + NAMES[look] + '</button>';
  let tileSt = {}, rbTileSt = {};
  function pane(st, info) {
    css(); askFonts();
    st = st || {};
    const look = st.hook_style || 'impact', f = full(st), text = clean(st.hook), dur = duration(st), fresh = isNew(look);
    tileSt = { hook_c1: f.hook_c1, hook_c2: f.hook_c2 };
    let h = '<div class="hd-pane"><label class="ed-chk"><input type="checkbox" data-hdk="hook_enabled"' + (st.hook_enabled !== false ? ' checked' : '') + '> Opening heading</label>' +
      '<input type="text" class="ed-text" data-hdk="hook" maxlength="65" value="' + esc(st.hook || '') + '" placeholder="Opening line" aria-label="Heading text">';
    if (template) h += '<p class="hd-note">This clip uses a social-card template, so the export leaves the heading out.</p>';
    if (fresh && text && !drawable(text)) h += '<p class="hd-note">This heading has letters the new looks can\'t draw, so it uses the classic look.</p>';
    if (!text) h += '<p class="hd-hint">Type a heading to see it on the preview.</p>';
    h += '<h4>Look</h4><div class="hd-grid">' + NEW.map(k => tile(k, look === k)).join('') + '</div>' +
      '<h4>Classic (no animation)</h4><div class="hd-grid">' + CLASSIC.map(k => tile(k, look === k)).join('') + '</div>';
    if (fresh) {
      h += '<h4>Entrance</h4><div class="ed-row">' + ENTRANCES.map(([k, n]) => chip('hook_in', k, n, f.hook_in === k)).join('') + '</div>' +
        '<h4>Where</h4><div class="ed-row">' + POSITIONS.map(([k, n]) => chip('hook_pos', k, n, f.hook_pos === k)).join('') + '</div>';
      if (look !== 'gradient') {
        h += '<label class="hd-field"><span>Key word</span><input type="text" class="ed-text" data-hdk="hook_key" maxlength="30" placeholder="Automatic" value="' + esc(f.hook_key) +
          '" aria-label="Key word"><small>gets the accent colour</small></label>';
        if (f.hook_key && text && !accentIndex(look === 'split' ? pySplit(text).slice(Math.floor(pySplit(text).length / 2)) : pySplit(text), f.hook_key).length) h += '<p class="hd-note">That word is not in the heading.</p>';
      }
      h += '<h4>Colours</h4><div class="hd-cols">' + COLOURS[look].map(([k, n]) => '<label><input type="color" data-hdk="' + k + '" value="' + f[k].toLowerCase() + '" title="' + n + '">' + n + '</label>').join('') + '</div>' +
        range('hook_size', 'Size', '0.7', '1.4', '0.05', f.hook_size.toFixed(2));
    } else h += '<p class="hd-hint">Pick one of the new looks above to get entrances, position, key word and colours.</p>';
    h += range('hook_duration', 'Stays on screen', '2', String(Math.max(15, origDuration, dur)), '0.5', dur);
    if (typeof setTimeout === 'function') setTimeout(drawTiles, 0);
    return h + '</div>';
  }
  // each look's tile: "YOUR HOOK" drawn by the same code as the preview, scaled to fit (Editor tiles in its colours, right bar tiles in the page's)
  function drawTiles() { drawTileSet('.hd-pane canvas[data-hdtile]', tileSt); drawTileSet('.hd-rb canvas[data-hdtile]', rbTileSt); }
  function drawTileSet(sel, colours) {
    if (typeof document !== 'object' || typeof document.querySelectorAll !== 'function') return;
    const dpr = (typeof window === 'object' && Number(window.devicePixelRatio)) || 1;
    document.querySelectorAll(sel).forEach(cv => {
      const look = cv.dataset.hdtile, ctx = cv.getContext && cv.getContext('2d');
      if (!ctx) return;
      // the bitmap follows the tile's shown size, so "YOUR HOOK" is never stretched in a narrow layout
      const cw = Math.round((cv.clientWidth || 0) * dpr), ch = Math.round((cv.clientHeight || 0) * dpr);
      if (cw > 0 && ch > 0 && (cv.width !== cw || cv.height !== ch)) { cv.width = cw; cv.height = ch; }
      const w = cv.width, h = cv.height, g = ctx.createLinearGradient(0, 0, w, h);
      ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.clearRect(0, 0, w, h);
      g.addColorStop(0, '#2b3445'); g.addColorStop(1, '#4b3a55'); ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
      try {
        let box, draw;
        if (isNew(look)) {
          const L = build(ctx, Object.assign({}, DEFAULTS, colours, { hook_style: look, hook_in: 'pop', hook_pos: 'middle', hook_key: '', hook_size: 1 }), 'YOUR HOOK', 1080, 1920, 'blur', .32);
          if (!L) return;
          box = [L.box[0], L.box[1], L.box[2], L.box[3]]; draw = () => render(ctx, L, 99);
        } else {
          const L = classicLayout(ctx, look, 'YOUR HOOK', 1080, 1920, 600);
          if (!L) return;
          box = L.box; draw = () => L.draw(ctx);
        }
        const bw = box[2] - box[0], bh = box[3] - box[1], s = Math.min(w * .9 / bw, h * .8 / bh);
        ctx.save(); ctx.translate(w / 2, h / 2); ctx.scale(s, s); ctx.translate(-(box[0] + bw / 2), -(box[1] + bh / 2)); draw(); ctx.restore();
      } catch (e) { /* a tile that cannot be drawn stays blank */ }
    });
  }
  function repaintNow() {
    if (lastRepaint) { lastRepaint(); return; }
    const v = typeof document === 'object' && typeof document.getElementById === 'function' && document.getElementById('ed-src');
    if (v && typeof v.onseeked === 'function') v.onseeked();       // the editor repaints a paused preview on seeked
  }
  const REPLAYS = ['hook_in', 'hook_pos', 'hook_c1', 'hook_c2'];
  function value(k, t) {
    if (k === 'hook_enabled') return !!t.checked;
    if (k === 'hook') return Array.from(pySplit(t.value || '').join(' ')).slice(0, 65).join('');
    if (k === 'hook_key') return textField(t.value, 30);
    if (k === 'hook_c1' || k === 'hook_c2') return hex(t.value);
    if (k === 'hook_size') { const n = Number(t.value); return isFinite(n) && t.value !== '' ? clamp(n, .7, 1.4) : null; }
    if (k === 'hook_duration') { const n = Number(t.value); return isFinite(n) && t.value !== '' ? clamp(n, 2, 60) : null; }
    return null;
  }
  function event(e, st, commit, repaint) {
    const t = e && e.target;
    if (!t || typeof t.closest !== 'function' || !t.closest('.hd-pane')) return false;
    if (repaint) lastRepaint = repaint;
    let b;
    if (e.type === 'click') {
      if ((b = t.closest('[data-hds]'))) {
        const look = b.dataset.hds;
        if (!NEW.includes(look) && !CLASSIC.includes(look)) return true;
        override = {};
        commit(() => {
          if (isNew(look)) KEYS.forEach(k => { if (st[k] === undefined || st[k] === null) st[k] = DEFAULTS[k]; });
          st.hook_style = look; st.hook_enabled = true;
        });
        startReplay(st, repaint);
      } else if ((b = t.closest('[data-hdv]'))) {
        const k = b.dataset.hdk, v = b.dataset.hdv;
        if ((k === 'hook_in' && ENTRANCES.some(x => x[0] === v)) || (k === 'hook_pos' && POSITIONS.some(x => x[0] === v))) {
          if (st[k] !== v) commit(() => { st[k] = v; });
          startReplay(st, repaint);             // the same chip again replays the entrance too
        }
      }
      return true;
    }
    if (e.type !== 'change' || !(b = t.closest('[data-hdk]'))) return true;
    const k = b.dataset.hdk, v = value(k, t);
    delete override[k];
    if (v !== null && st[k] !== v) {
      commit(() => { st[k] = v; });
      if (REPLAYS.includes(k)) startReplay(st, repaint);
    } else if (repaint) repaint();
    return true;
  }
  // sliders, colours and text update the preview while they move (committed on change: one undo step)
  if (typeof document === 'object' && typeof document.addEventListener === 'function') document.addEventListener('input', e => {
    const t = e.target, b = t && t.closest && t.closest('.hd-pane [data-hdk]');
    if (!b || b.dataset.hdv !== undefined) return;
    const k = b.dataset.hdk;
    if (k === 'hook_enabled') return;
    const v = value(k, t);
    if (v === null) return;
    override[k] = v;
    if (t.type === 'range' && t.nextElementSibling) t.nextElementSibling.textContent = fmt(k, v);
    if (t.type === 'color' && !t.dataset.hdBlur) {      // a colour dialog closed without a change: drop its preview
      t.dataset.hdBlur = '1';
      t.addEventListener('blur', () => { delete t.dataset.hdBlur; if (k in override) { delete override[k]; repaintNow(); } }, { once: true });
    }
    repaintNow();
  });

  // ---------- Create clips (Make clips / live / creator styles): the #hook-style select, hidden heading inputs, the right bar's
  // Heading tab and the page preview. extras.js, right-bar.js, app.js / capdraw.js call in through one-line hooks only.
  const HD_IDS = { hook_in: 'hd-in', hook_pos: 'hd-pos', hook_key: 'hd-key', hook_c1: 'hd-c1', hook_c2: 'hd-c2', hook_size: 'hd-size' };
  let loadedHd = null;        // the new hook_* keys of the settings last loaded on screen (null: none)
  let rbReplay = null;        // a right bar pick replays the entrance on the page preview: { start, until }
  let seen = { t: null, at: 0 };   // the page preview's playhead and when it last moved (a paused video shows the finished heading)
  const el = id => (typeof document === 'object' && typeof document.getElementById === 'function' && document.getElementById(id)) || null;
  const fieldsLook = () => { const e = el('hook-style'); return (e && e.value) || 'impact'; };
  function fieldsState() {
    const st = { hook_style: fieldsLook() };
    KEYS.forEach(k => { const e = el(HD_IDS[k]); if (e && e.value !== undefined && e.value !== '') st[k] = e.value; });
    return full(st);
  }
  function setInput(id, v) {
    const e = el(id); if (!e) return;
    if (e.type === 'checkbox') e.checked = !!v; else e.value = v;
    if (typeof e.dispatchEvent === 'function' && typeof Event === 'function') {
      e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true }));
    }
  }
  // what Make clips / a creator style gets: a new look -> the 6 keys; a classic look -> the loaded keys unchanged (or nothing)
  function HeadFields() {
    if (!isNew(fieldsLook())) return loadedHd ? Object.assign({}, loadedHd) : {};
    const f = fieldsState(), out = {};
    KEYS.forEach(k => { out[k] = f[k]; });
    return out;
  }
  HeadFields.load = function (s) {
    s = s || {}; loadedHd = {};
    KEYS.forEach(k => { if (s[k] !== undefined && s[k] !== null) loadedHd[k] = s[k]; });
    if (!Object.keys(loadedHd).length) loadedHd = null;
    const f = full(Object.assign({}, s));
    KEYS.forEach(k => { const e = el(HD_IDS[k]); if (e) e.value = String(f[k]); });
  };
  // right bar Heading tab: look tiles, then (a new look) Entrance and Where chips and its colours, or the classic hint
  HeadFields.rbPane = function () {
    if (!el('hook-style')) return '';
    css(); askFonts();
    const look = fieldsLook(), f = fieldsState();
    rbTileSt = { hook_c1: f.hook_c1, hook_c2: f.hook_c2 };
    const tile = k => '<button type="button" class="hd-tile' + (look === k ? ' on' : '') + '" data-hdrb="look:' + k + '" aria-pressed="' + (look === k) + '">' +
      '<canvas data-hdtile="' + k + '" width="192" height="104"></canvas>' + NAMES[k] + '</button>';
    const chip = (k, v, n, on) => '<button type="button" class="rb-chip' + (on ? ' on' : '') + '" data-hdrb="' + k + ':' + v + '" aria-pressed="' + on + '">' + n + '</button>';
    let h = '<div class="hd-rb"><h4>Look</h4><div class="hd-grid">' + NEW.map(tile).join('') + '</div>' +
      '<h4>Classic (no animation)</h4><div class="hd-grid">' + CLASSIC.map(tile).join('') + '</div>';
    if (isNew(look)) {
      h += '<h4>Entrance</h4><div class="rb-row">' + ENTRANCES.map(([k, n]) => chip('in', k, n, f.hook_in === k)).join('') + '</div>' +
        '<h4>Where</h4><div class="rb-row">' + POSITIONS.map(([k, n]) => chip('pos', k, n, f.hook_pos === k)).join('') + '</div>' +
        '<h4>Colours</h4><div class="hd-cols">' + COLOURS[look].map(([k, n]) => '<label><input type="color" data-hdrbcol="' + HD_IDS[k] + '" value="' +
          f[k].toLowerCase() + '" title="' + n + '">' + n + '</label>').join('') + '</div>';
    } else h += '<p class="hd-hint">Pick one of the new looks above to get entrances, position and colours.</p>';
    if (typeof setTimeout === 'function') setTimeout(drawTiles, 0);
    return h + '</div>';
  };
  // a click in the right bar: true when it was on the Heading tab's choices (the caller redraws the tab)
  HeadFields.rbEvent = function (t) {
    const b = t && typeof t.closest === 'function' && t.closest('[data-hdrb]');
    if (!b) return false;
    const v = String(b.dataset.hdrb || ''), i = v.indexOf(':'), k = v.slice(0, i), x = v.slice(i + 1);
    if (k === 'look' && (isNew(x) || CLASSIC.includes(x))) {
      setInput('hook-style', x);
      const on = el('hook-enabled'); if (on && on.checked === false) setInput('hook-enabled', true);
    } else if (k === 'in' && ENTRANCES.some(e => e[0] === x)) setInput('hd-in', x);
    else if (k === 'pos' && POSITIONS.some(p => p[0] === x)) setInput('hd-pos', x);
    else return true;
    const n = pySplit(clean((el('hook') || {}).value || '')).length, look = fieldsLook();
    rbReplay = { start: now(), until: (isNew(look) ? entranceSeconds(fieldsState().hook_in, Math.max(1, look === 'split' ? Math.floor(n / 2) + 1 : n)) : 0) + 1 };
    return true;
  };
  if (typeof document === 'object' && typeof document.addEventListener === 'function') {
    const colour = (e, done) => {
      const c = e.target && e.target.closest && e.target.closest('[data-hdrbcol]'), dst = c && el(c.dataset.hdrbcol), v = c && hex(c.value);
      if (!dst || !v) return;
      dst.value = v;
      if (done) { rbTileSt = { hook_c1: fieldsState().hook_c1, hook_c2: fieldsState().hook_c2 }; drawTileSet('.hd-rb canvas[data-hdtile]', rbTileSt); }
    };
    document.addEventListener('input', e => colour(e, false));
    document.addEventListener('change', e => colour(e, true));
  }
  if (typeof window === 'object' && typeof window.addEventListener === 'function') {
    let resized = 0;
    window.addEventListener('resize', () => { clearTimeout(resized); resized = setTimeout(drawTiles, 150); });
  }
  function injectFields() {
    const pick = el('hook-style');
    if (!pick || el('hd-in')) return;
    const at = (typeof pick.closest === 'function' && pick.closest('label')) || pick, box = document.createElement('div');
    box.id = 'hd-fields'; box.hidden = true;
    box.innerHTML = KEYS.map(k => '<input type="hidden" id="' + HD_IDS[k] + '">').join('');
    at.parentNode.insertBefore(box, at.nextSibling);
    HeadFields.load(loadedHd || {});
  }
  if (typeof document === 'object' && typeof document.addEventListener === 'function') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', injectFields); else injectFields();
    if (typeof window === 'object' && typeof window.addEventListener === 'function') window.addEventListener('load', injectFields);
  }
  // the page preview (Create clips): the selected new look drawn on `pc` (the /layouts `spec` scaled to pc.canvas) at t seconds;
  // false for a classic look or text the new looks cannot draw (the caller draws its own heading)
  function pagePreview(pc, spec, text, t) {
    const look = fieldsLook();
    if (!pc || !spec || !isNew(look)) return false;
    const words = clean(text);
    if (!words || !drawable(words)) return false;
    const W = Number(spec.width) || 1080, H = Number(spec.height) || 1920, cv = pc.canvas || {};
    const topEl = el('top'), top = clamp((topEl && Number(topEl.value) / 100) || .32, .2, .5);
    t = Number(t);
    if (!isFinite(t)) t = 99;
    // a paused video (the playhead has not moved for a moment): the finished heading, not the entrance frozen at its start
    const ms = now();
    if (t !== seen.t) seen = { t, at: ms }; else if (t >= 0 && ms - seen.at > 250) t = Math.max(t, 99);
    if (rbReplay) { const r = (ms - rbReplay.start) / 1000; if (r <= rbReplay.until) t = r; else rbReplay = null; }
    let ok = false;
    pc.save();
    try {
      pc.scale((Number(cv.width) || W) / W, (Number(cv.height) || H) / H);
      ok = drawHeading(pc, Object.assign(fieldsState(), { hook_style: look }), words, t, W, H, spec.id || 'stack', top);
    } catch (e) { ok = false; }
    pc.restore();
    return ok;
  }

  window.HeadFields = HeadFields;
  window.HeadDraw = { KEYS, DEFAULTS, NEW, CLASSIC, FALLBACK, lookName: look => NAMES[look] || String(look), bezier, wordMotion, blockMotion, entranceSeconds,
    keyword, accentIndex, drawable, clean, hookY, camLayer, topY, drawHeading, drawClassic, load, changes, pane, event, paint, pagePreview };
})();
