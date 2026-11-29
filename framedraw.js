// Facecam frames in the Editor: the Frame tab and a preview that draws what the export burns in.
// Mirrors frames.py (keys, defaults, drawing rules) and layouts.geometry (exact port, incl. the framed cam),
// so the canvas preview and the FFmpeg export agree. editor.js calls in through one-line hooks only.
(function () {
  const KEYS = ['frame_style', 'frame_c1', 'frame_c2', 'frame_thickness', 'frame_glow', 'frame_radius',
    'frame_speed', 'frame_name', 'frame_name_text', 'frame_name_pos', 'frame_live'];
  const DEFAULTS = { frame_style: 'none', frame_c1: '#39F3FF', frame_c2: '#9B5CFF', frame_thickness: 4, frame_glow: 18,
    frame_radius: 16, frame_speed: 1, frame_name: false, frame_name_text: '', frame_name_pos: 'bottom', frame_live: false };
  const NUM = { frame_thickness: [1, 10, 1], frame_glow: [0, 40, 1], frame_radius: [0, 60, 1], frame_speed: [0.3, 2.5, 0.1] };
  const LOOKS = [['none', 'None', 'no frame'], ['neon', 'Neon pulse', 'two-layer glow, quick flicker'], ['ring', 'Spinning ring', 'gradient rotates, glows'],
    ['hud', 'HUD', 'brackets, scanlines, REC'], ['sticker', 'Sticker', 'double outline, hard shadow'], ['glass', 'Glass card', 'soft shine, deep shadow'],
    ['live', 'Live', 'red glow, LIVE pill'], ['glitch', 'Glitch', 'RGB split every few seconds'], ['gold', 'Gold shimmer', 'metal border, light sweep'],
    ['duo', 'Duotone', 'two colours that swap']];
  const PAIRS = [['Cyber', '#39f3ff', '#9b5cff'], ['Clipynator', '#ff5b2e', '#ffb020'], ['Toxic', '#3ddc84', '#d4ff3a'], ['Vice', '#ff3d9a', '#7a5cff'], ['Clean', '#ffffff', '#9aa2b1']];
  // seconds per loop at speed 1 (frames.cycle_seconds); glass is still, live is still unless the LIVE pill beats
  const CYCLE = { neon: 1.8, ring: 3.0, hud: 2.4, sticker: 3.0, live: 1.2, glitch: 2.2, gold: 2.6, duo: 2.0 };
  const CATALOG = ['stack', 'bottom', 'blur', 'fill', 'game', 'pip_tl', 'pip_tr', 'pip_bl', 'pip_br', 'circle', 'side'];
  const CARD = ['stack', 'bottom', 'side'];
  const K = 1080 / 288;      // mockup px (288-px-wide phone) -> export px at 1080 wide

  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  // Python's round(): halves go to the even neighbour (round(40.5) == 40)
  const pyRound = x => { const f = Math.floor(x), d = x - f; return d > .5 ? f + 1 : d < .5 ? f : (f % 2 === 0 ? f : f + 1); };
  const even = x => Math.floor(Math.trunc(x) / 2) * 2;      // Python int(x)//2*2

  // ---------- layouts.geometry, ported line for line
  function geometry(name, top, width, height, card) {
    top = top === undefined ? .32 : Number(top); width = width || 1080; height = height || 1920;
    if (!CATALOG.includes(name)) throw new Error('Choose a valid layout.');
    if (!isFinite(top) || !(top >= .2 && top <= .5)) throw new Error('Face size must be between 20% and 50%.');
    const h = even(top * height);
    const full = { source: 'full', x: 0, y: 0, w: width, h: height }, game = { ...full, source: 'game' };
    if (name === 'blur') return { mode: 'blur', layers: [], width, height };
    let layers;
    if (name === 'fill' || name === 'game') layers = [name === 'fill' ? full : game];
    else if (card && CARD.includes(name)) {
      const m = even(width * .04), sw = even(top * width);
      const box = name === 'side' ? [m, m, sw - 2 * m, height - 2 * m] : [m, name === 'stack' ? m : height - h + m, width - 2 * m, h - 2 * m];
      const section = name === 'side' ? { ...game, x: sw, w: width - sw } : { ...game, y: name === 'stack' ? h : 0, h: height - h };
      layers = [section, { source: 'cam', x: box[0], y: box[1], w: box[2], h: box[3] }];
    } else if (name === 'stack' || name === 'bottom') {
      const cam = { source: 'cam', x: 0, y: name === 'stack' ? 0 : height - h, w: width, h };
      layers = [{ ...game, y: name === 'stack' ? h : 0, h: height - h }, cam];
    } else if (name === 'side') {
      const w = even(top * width); layers = [{ ...game, x: w, w: width - w }, { source: 'cam', x: 0, y: 0, w, h: height }];
    } else {
      const w = Math.min(even(top * width), even(height * .45));
      const size = name === 'circle' ? w : even(w * .9);
      const margin = even(width * 36 / 1080);
      layers = [game, { source: 'cam', x: name === 'pip_tr' || name === 'pip_br' ? width - w - margin : margin,
        y: name === 'pip_bl' || name === 'pip_br' ? height - size - pyRound(180 * height / 1920) : pyRound(72 * height / 1920),
        w, h: size, circle: name === 'circle' }];
    }
    return { mode: 'layers', layers, width, height };
  }

  // ---------- settings
  let creatorName = '', uploader = '', template = '';
  const on = st => !!(st && st.frame_style && st.frame_style !== 'none');
  const hex = v => /^#[0-9a-f]{6}$/i.test(String(v || '')) ? String(v).toUpperCase() : null;
  function load(st, settings, info) {
    const s = settings || {};
    KEYS.forEach(k => { if (s[k] !== undefined && s[k] !== null) st[k] = s[k]; });
    creatorName = (info && info.creator && info.creator.name) || '';
    uploader = s.uploader || '';
    template = s.template && s.template !== 'none' ? String(s.template) : '';
  }
  // every key with defaults filled and numbers as numbers (what frames.settings would keep)
  function full(st) {
    const o = {};
    KEYS.forEach(k => { const v = st[k]; o[k] = v === undefined || v === null || (v === '' && k !== 'frame_name_text') ? DEFAULTS[k] : v; });
    for (const k in NUM) { const n = Number(o[k]); o[k] = isFinite(n) ? clamp(n, NUM[k][0], NUM[k][1]) : DEFAULTS[k]; }
    o.frame_c1 = hex(o.frame_c1) || DEFAULTS.frame_c1; o.frame_c2 = hex(o.frame_c2) || DEFAULTS.frame_c2;
    o.frame_name = o.frame_name === true; o.frame_live = o.frame_live === true;
    o.frame_name_pos = o.frame_name_pos === 'corner' ? 'corner' : 'bottom';
    o.frame_name_text = String(o.frame_name_text || '').slice(0, 30);
    return o;
  }
  function changes(st) {
    if (!st || st.frame_style === undefined || st.frame_style === null || st.frame_style === '') return {};
    return full(st);
  }
  function camLayer(st) {
    try { return geometry(st.layout || 'stack', clamp(Number(st.top) || .32, .2, .5), 1080, 1920, false).layers.some(l => l.source === 'cam'); }
    catch (e) { return false; }
  }

  // ---------- the Frame tab
  function css() {
    if (typeof document.getElementById !== 'function' || typeof document.createElement !== 'function' || document.getElementById('fr-css')) return;
    const s = document.createElement('style'); s.id = 'fr-css';
    s.textContent = '.fr-pane{display:flex;flex-direction:column;gap:8px}.fr-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(98px,1fr));gap:8px}' +
      '.fr-look{border:1px solid #26292f;background:#0b0c0e;border-radius:12px;padding:10px 4px 6px;cursor:pointer;color:inherit;display:flex;flex-direction:column;gap:6px;align-items:center;font-size:12px;font-weight:600}' +
      '.fr-look.on{border-color:#ff6a3d;box-shadow:0 0 0 1px #ff6a3d}.fr-look small{color:#9a9ea8;font-size:10px;font-weight:400;text-align:center}' +
      '.fr-mini{display:block;width:38px;height:24px;border-radius:5px;background:#2a2e37;margin:4px;box-sizing:border-box}' +
      '.fr-pair{width:26px;height:26px;border-radius:50%;border:2px solid #26292f;cursor:pointer;padding:0}.fr-pair.on{border-color:#fff;box-shadow:0 0 0 2px #ff6a3d}' +
      'html body .fr-pane .fr-pair{background:var(--pair)!important;border-color:#26292f!important}html body .fr-pane .fr-pair.on{border-color:#fff!important}' +
      'html body .fr-pane input[type=color],html body input[data-frcol]{padding:2px!important;width:44px;height:30px;cursor:pointer}' +
      '.fr-range{display:grid;grid-template-columns:84px 1fr 40px;align-items:center;gap:8px;font-size:13px}.fr-range input{accent-color:#ff6a3d;width:100%}.fr-range output{color:#9a9ea8;font-size:12px}' +
      '.fr-hint{color:#9a9ea8;font-size:11px;margin:-4px 0 0 92px}.fr-note{border:1px solid #ff6a3d66;background:#ff6a3d14;border-radius:10px;padding:8px 10px;font-size:13px;margin:0}';
    document.head.appendChild(s);
  }
  function mini(k, c1, c2) {
    const bg = '#2a2e37';
    return {
      none: 'border:1px dashed #555;background:transparent', neon: 'box-shadow:0 0 0 2px ' + c1 + ',0 0 9px ' + c1 + ',0 0 14px ' + c2,
      ring: 'border:3px solid transparent;background:linear-gradient(' + bg + ',' + bg + ') padding-box,conic-gradient(' + c1 + ',' + c2 + ',#ffb020,' + c1 + ') border-box',
      hud: 'border-radius:2px;outline:2px dashed ' + c1 + ';outline-offset:2px;background:repeating-linear-gradient(0deg,#0004 0 1px,transparent 1px 3px),' + bg,
      sticker: 'box-shadow:0 0 0 2px #fff,0 0 0 4px ' + c1 + ',3px 4px 0 4px #0008;transform:rotate(-3deg)',
      glass: 'box-shadow:0 0 0 1px #fff8,0 5px 10px #000c;background:linear-gradient(140deg,#fff5,transparent 45%),' + bg,
      live: 'box-shadow:0 0 0 2px #ff2e4d,0 0 9px #ff2e4d99', glitch: 'box-shadow:-2px 0 0 2px #ff2e6e,2px 0 0 2px #2ef3ff',
      gold: 'border:3px solid transparent;background:linear-gradient(' + bg + ',' + bg + ') padding-box,linear-gradient(110deg,#8a6a1f,#f5d77a 30%,#b8902c 50%,#fff3c4 65%,#8a6a1f) border-box',
      duo: 'border:3px solid transparent;background:linear-gradient(' + bg + ',' + bg + ') padding-box,linear-gradient(90deg,' + c1 + ' 50%,' + c2 + ' 50%) border-box',
    }[k];
  }
  const fmtNum = (k, v) => k === 'frame_speed' ? Number(v).toFixed(1) + '×' : k === 'frame_thickness' ? v + ' px' : String(v);
  function range(k, label, f) {
    const [lo, hi, step] = NUM[k];
    return '<label class="fr-range"><span>' + label + '</span><input type="range" data-frk="' + k + '" min="' + lo + '" max="' + hi + '" step="' + step + '" value="' + f[k] + '"><output>' + fmtNum(k, f[k]) + '</output></label>';
  }
  function pane(st, info) {
    css();
    const f = full(st || {}), style = on(st) ? st.frame_style : 'none', c1 = f.frame_c1.toLowerCase(), c2 = f.frame_c2.toLowerCase();
    const who = (info && info.creator && info.creator.name) || creatorName || uploader || 'Name on the tag';
    let h = '<div class="fr-pane">';
    if (!camLayer(st || {})) h += '<p class="fr-note">Frames need a layout with a facecam. Pick Face + game, a camera corner, Circle or Side by side in the Framing tab.</p>';
    if (template) h += '<p class="fr-note">This clip uses a social-card template, so the export leaves the frame out.</p>';
    h += '<h4>Facecam frame</h4><div class="fr-grid">' + LOOKS.map(([k, n, d]) => '<button type="button" class="fr-look' + (style === k ? ' on' : '') + '" data-frs="' + k + '"><i class="fr-mini" style="' + mini(k, c1, c2) + '"></i>' + n + '<small>' + d + '</small></button>').join('') + '</div>';
    if (style !== 'none') {
      h += '<h4>Colours</h4><div class="ed-sw"><input type="color" class="ed-cp" data-frk="frame_c1" value="' + c1 + '" title="Main colour"><input type="color" class="ed-cp" data-frk="frame_c2" value="' + c2 + '" title="Second colour">' +
        PAIRS.map(([n, a, b]) => '<button type="button" class="fr-pair' + (a === c1 && b === c2 ? ' on' : '') + '" data-frpair="' + a + ',' + b + '" title="' + n + '" aria-label="' + n + ' colours" style="--pair:linear-gradient(90deg,' + a + ' 50%,' + b + ' 50%)"></button>').join('') + '</div>' +
        '<h4>Look</h4>' + range('frame_thickness', 'Thickness', f) + range('frame_glow', 'Glow', f) + range('frame_radius', 'Roundness', f) +
        '<small class="fr-hint">not used by HUD or circle</small>' + range('frame_speed', 'Speed', f) +
        '<h4>Extras</h4><label class="ed-chk"><input type="checkbox" data-frk="frame_name"' + (f.frame_name ? ' checked' : '') + '> Name tag</label>' +
        '<input type="text" class="ed-text" data-frk="frame_name_text" maxlength="30" placeholder="' + esc(who) + '" value="' + esc(f.frame_name_text) + '" aria-label="Name tag text">' +
        '<label class="ed-chk"><input type="checkbox" data-frk="frame_name_pos"' + (f.frame_name_pos === 'corner' ? ' checked' : '') + '> Name in the corner</label>' +
        '<label class="ed-chk"><input type="checkbox" data-frk="frame_live"' + (f.frame_live ? ' checked' : '') + '> LIVE pill</label>';
    }
    return h + '</div>';
  }
  function event(e, st, commit) {
    const t = e && e.target;
    if (!t || typeof t.closest !== 'function' || !t.closest('.fr-pane')) return false;
    let b;
    if (e.type === 'click') {
      if ((b = t.closest('[data-frs]'))) {
        const s = b.dataset.frs;
        commit(() => {
          if (s !== 'none') {
            KEYS.forEach(k => { if (st[k] === undefined || st[k] === null) st[k] = DEFAULTS[k]; });
          }
          st.frame_style = s;
          if (s === 'live') st.frame_live = true;
        });
      } else if ((b = t.closest('[data-frpair]'))) {
        const [a, c] = b.dataset.frpair.split(',').map(x => x.toUpperCase());
        commit(() => { st.frame_c1 = a; st.frame_c2 = c; });
      }
      return true;
    }
    if (e.type !== 'change' || !(b = t.closest('[data-frk]'))) return true;
    const k = b.dataset.frk; let v = null;
    if (k === 'frame_name_pos') v = t.checked ? 'corner' : 'bottom';
    else if (t.type === 'checkbox') v = !!t.checked;
    else if (NUM[k]) { const n = Number(t.value); if (isFinite(n)) v = clamp(n, NUM[k][0], NUM[k][1]); }
    else if (k === 'frame_c1' || k === 'frame_c2') v = hex(t.value);
    else if (k === 'frame_name_text') v = String(t.value || '').replace(/[{}\\]/g, '').trim().slice(0, 30);
    if (v !== null && st[k] !== v) commit(() => { st[k] = v; });
    return true;
  }
  // slider readouts follow the thumb while dragging (the value itself is committed on change)
  if (typeof document.addEventListener === 'function') document.addEventListener('input', e => {
    const r = e.target && e.target.closest && e.target.closest('.fr-pane input[type=range]');
    if (r && r.nextElementSibling) r.nextElementSibling.textContent = fmtNum(r.dataset.frk, r.value);
  });

  // ---------- drawing (frames.py rules; sizes are mockup px x u, u = canvas px per mockup px)
  const bez = (s, a, b) => 3 * (1 - s) * (1 - s) * s * a + 3 * (1 - s) * s * s * b + s * s * s;
  const dbez = (s, a, b) => 3 * (1 - s) * (1 - s) * a + 6 * (1 - s) * s * (b - a) + 3 * s * s * (1 - b);
  function ease(t) {     // CSS ease-in-out = cubic-bezier(.42, 0, .58, 1)
    if (t <= 0) return 0; if (t >= 1) return 1;
    let x = t;
    for (let i = 0; i < 8; i++) { const d = dbez(x, .42, .58), e = bez(x, .42, .58) - t; if (Math.abs(e) < 1e-6 || !d) break; x = clamp(x - e / d, 0, 1); }
    return bez(x, 0, 1);
  }
  const tri = p => p < .5 ? ease(2 * p) : ease(2 - 2 * p);       // a -> b at p=.5 -> a, eased per half
  const rgb = h => { const n = parseInt(h.slice(1), 16); return [n >> 16 & 255, n >> 8 & 255, n & 255]; };
  const rgba = (h, a) => 'rgba(' + rgb(h).join(',') + ',' + a + ')';
  function cycleOf(f) {
    const s = f.frame_style;
    if (s === 'glass' || (s === 'live' && !f.frame_live)) return f.frame_live ? 1.2 / f.frame_speed : null;
    return CYCLE[s] ? CYCLE[s] / f.frame_speed : null;
  }
  function rr(ctx, x, y, w, h, r) {
    r = Math.max(0, Math.min(r, w / 2, h / 2));
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  // the cam shape grown by `g` (a CSS spread: corner radius grows with it), optionally shifted
  function shape(ctx, b, g, dx, dy) {
    dx = dx || 0; dy = dy || 0;
    if (b.circle) { const r = Math.min(b.w, b.h) / 2 + g, cx = b.x + b.w / 2 + dx, cy = b.y + b.h / 2 + dy; if (r > 0) { ctx.moveTo(cx + r, cy); ctx.arc(cx, cy, r, 0, 2 * Math.PI); ctx.closePath(); } return; }
    const w = b.w + 2 * g, h = b.h + 2 * g;
    if (w > 0 && h > 0) rr(ctx, b.x - g + dx, b.y - g + dy, w, h, b.r > 0 ? Math.max(0, b.r + g) : 0);
  }
  function clipOutside(ctx, b) { ctx.beginPath(); ctx.rect(-1e5, -1e5, 2e5, 2e5); shape(ctx, b, 0); ctx.clip('evenodd'); }
  function clipInside(ctx, b) { ctx.beginPath(); shape(ctx, b, 0); ctx.clip(); }
  // fill a path once per glow (canvas shadowBlur B = Gaussian sigma B/2, like CSS drop-shadow blur B); each glow pass also
  // fills the shape, so the plain fill is only for no glow (a second fill would thicken a see-through shape)
  function fillGlow(ctx, path, fill, glows, rule) {
    let filled = false;
    for (const [blur, color] of glows || []) {
      if (!(blur > .2)) continue;
      ctx.save(); ctx.shadowBlur = blur; ctx.shadowColor = color; ctx.fillStyle = fill; ctx.beginPath(); path(); ctx.fill(rule || 'nonzero'); ctx.restore();
      filled = true;
    }
    if (!filled) { ctx.fillStyle = fill; ctx.beginPath(); path(); ctx.fill(rule || 'nonzero'); }
  }
  // CSS linear-gradient(<deg>) over a box
  function angled(ctx, deg, x, y, w, h) {
    const a = deg * Math.PI / 180, dx = Math.sin(a), dy = -Math.cos(a), L = Math.abs(w * dx) + Math.abs(h * dy), cx = x + w / 2, cy = y + h / 2;
    return ctx.createLinearGradient(cx - dx * L / 2, cy - dy * L / 2, cx + dx * L / 2, cy + dy * L / 2);
  }
  // CSS colour-stop fix-up (a stop never sits before an earlier one), then cut to 0..1 for canvas
  function stops(grad, list) {
    let m = -Infinity; const s = list.map(([p, c]) => [m = Math.max(m, p), rgb(c)]);
    const at = t => {
      if (t <= s[0][0]) return s[0][1];
      for (let i = 1; i < s.length; i++) if (t <= s[i][0]) { const [p0, a] = s[i - 1], [p1, c] = s[i], f = p1 > p0 ? (t - p0) / (p1 - p0) : 1; return a.map((v, j) => v + (c[j] - v) * f); }
      return s[s.length - 1][1];
    };
    const col = c => 'rgb(' + c.map(Math.round).join(',') + ')';
    grad.addColorStop(0, col(at(0)));
    s.forEach(([p, c]) => { if (p > 0 && p < 1) grad.addColorStop(p, col(c)); });
    grad.addColorStop(1, col(at(1)));
    return grad;
  }
  const FONT = '"Poppins ExtraBold", "Segoe UI Emoji", system-ui, sans-serif';
  let fontAsked = false;
  // a rounded tag like frames._pill: padding 6/10, optional 1-px border, optional dot [colour or null, diameter, gap] before the text
  function pill(ctx, text, size, u, bg, border, dot, spacing) {
    ctx.font = (size * u).toFixed(2) + 'px ' + FONT;
    const ls = spacing ? spacing * u : 0, setLs = v => { if ('letterSpacing' in ctx) ctx.letterSpacing = v; };
    if (ls) setLs(ls.toFixed(2) + 'px');
    const bw = border ? u : 0, lead = dot ? (dot[1] + dot[2]) * u : 0, w = ctx.measureText(text).width + 20 * u + lead + 2 * bw, h = (size + 12) * u + 2 * bw;
    if (ls) setLs('0px');
    return { w, h, draw(px, py) {
      ctx.fillStyle = bg; ctx.beginPath(); rr(ctx, px, py, w, h, h / 2); ctx.fill(); ctx.shadowBlur = 0; ctx.shadowColor = 'transparent';
      if (border) { ctx.strokeStyle = 'rgba(255,255,255,.22)'; ctx.lineWidth = bw; ctx.beginPath(); rr(ctx, px + bw / 2, py + bw / 2, w - bw, h - bw, (h - bw) / 2); ctx.stroke(); }
      if (dot && dot[0]) { ctx.fillStyle = dot[0]; ctx.beginPath(); ctx.arc(px + 10 * u + bw + dot[1] * u / 2, py + h / 2, dot[1] * u / 2, 0, 2 * Math.PI); ctx.fill(); }
      ctx.fillStyle = '#fff'; ctx.textBaseline = 'middle'; ctx.textAlign = 'left';
      if (ls) setLs(ls.toFixed(2) + 'px');
      ctx.fillText(text, px + 10 * u + lead + bw, py + h / 2 + .5 * u);
      if (ls) setLs('0px');
    } };
  }
  function drawFrame(ctx, f, b, t, u, name) {
    const s = f.frame_style, th = f.frame_thickness * u, gl = f.frame_glow * u, c1 = f.frame_c1, c2 = f.frame_c2;
    const cyc = cycleOf(f), p = cyc ? (((t || 0) / cyc) % 1 + 1) % 1 : 0, w = tri(p);
    const cx = b.x + b.w / 2, cy = b.y + b.h / 2, grown = (g, dx, dy) => () => shape(ctx, b, g, dx, dy);
    ctx.save();
    // 1. the layer around the cam: bands and glows; the cam area stays clear (the export clears it in its overlay)
    if (s === 'sticker') { ctx.translate(cx, cy - 3 * u * w); ctx.rotate((-2.5 + 4 * w) * Math.PI / 180); ctx.translate(-cx, -cy); }
    let glitch = null;
    if (s === 'glitch') {
      let dx = 0, dy = 0, skew = 0; glitch = [[0, '#FFFFFF']];
      if (p >= .88 && p < .91) { dx = 3; skew = -2; glitch = [[5, '#2EF3FF'], [-5, '#FF2E6E']]; }
      else if (p >= .91 && p < .94) { dx = -3; glitch = [[-4, '#2EF3FF'], [4, '#FF2E6E']]; }
      else if (p >= .94) dy = 1;
      clipOutside(ctx, b);          // the moved layer keeps clear of the cam where it stands, and of its own moved inside
      ctx.translate(dx * u, dy * u);
      if (skew) { ctx.translate(cx, cy); ctx.transform(1, 0, Math.tan(skew * Math.PI / 180), 1, 0, 0); ctx.translate(-cx, -cy); }
    }
    clipOutside(ctx, b);
    if (s === 'neon') {
      let g1, g2 = 0, a2 = 0;
      if (p >= .04 && p < .08) g1 = p >= .055 && p < .065 ? gl : 0;      // the quick flicker
      else { g1 = gl * .3 + gl * .7 * w; g2 = gl * 1.6 * w; a2 = w; }
      fillGlow(ctx, grown(th), c1, [[g2, rgba(c2, a2.toFixed(3))], [g1, c1]]);
    } else if (s === 'ring') {
      let fill = c1;
      if (typeof ctx.createConicGradient === 'function') {
        fill = ctx.createConicGradient(2 * Math.PI * p - Math.PI / 2, cx, cy);      // CSS conic "from" starts at 12 o'clock
        fill.addColorStop(0, c1); fill.addColorStop(1 / 3, c2); fill.addColorStop(2 / 3, '#FFB020'); fill.addColorStop(1, c1);
      }
      fillGlow(ctx, grown(th), fill, [[gl * .6, c1]]);
    } else if (s === 'sticker') {
      ctx.fillStyle = 'rgba(0,0,0,.5)'; ctx.beginPath(); shape(ctx, b, 2 * th + 3 * u, 8 * u, 10 * u); ctx.fill();
      ctx.fillStyle = c1; ctx.beginPath(); shape(ctx, b, 2 * th + 3 * u); ctx.fill();
      ctx.fillStyle = '#FFFFFF'; ctx.beginPath(); shape(ctx, b, th + 2 * u); ctx.fill();
    } else if (s === 'glass') {
      ctx.save(); ctx.shadowColor = 'rgba(0,0,0,.6)'; ctx.shadowBlur = 34 * u; ctx.shadowOffsetY = 14 * u; ctx.fillStyle = '#000'; ctx.beginPath(); shape(ctx, b, 0); ctx.fill(); ctx.restore();
      fillGlow(ctx, grown(1.5 * u), 'rgba(255,255,255,.55)');
    } else if (s === 'live') {
      fillGlow(ctx, grown(0), '#000', [[gl, 'rgba(255,46,77,.6)']]);       // CSS box-shadow blur of the box itself (its fill is clipped away)
      fillGlow(ctx, grown(th), '#FF2E4D');
    } else if (s === 'glitch') {
      glitch.forEach(([dx, col]) => fillGlow(ctx, grown(th, dx * u, 0), col));
    } else if (s === 'gold') {
      const sh = p < .6 ? -.2 + 1.3 * ease(p / .6) : 1.1;
      const grad = stops(angled(ctx, 110, b.x - th, b.y - th, b.w + 2 * th, b.h + 2 * th),
        [[0, '#8A6A1F'], [.2, '#F5D77A'], [.4, '#B8902C'], [sh, '#FFF3C4'], [sh + .12, '#B8902C'], [.8, '#F5D77A'], [1, '#8A6A1F']]);
      fillGlow(ctx, grown(th), grad, [[gl * .5, 'rgba(245,215,122,.7)']]);
    } else if (s === 'duo') {
      const [a, c] = p < .5 ? [c1, c2] : [c2, c1], grad = ctx.createLinearGradient(b.x - th, 0, b.x + b.w + th, 0);
      grad.addColorStop(0, a); grad.addColorStop(.5, a); grad.addColorStop(.5, c); grad.addColorStop(1, c);
      fillGlow(ctx, grown(th), grad, [[gl * .5, c2]]);
    }
    ctx.restore();
    // 2. inside items, on top of the cam
    if (s === 'neon') fillGlow(ctx, () => { shape(ctx, b, 0); shape(ctx, b, -1.5 * u); }, 'rgba(255,255,255,.85)', null, 'evenodd');
    else if (s === 'hud') {
      ctx.save(); clipInside(ctx, b); ctx.fillStyle = 'rgba(0,0,0,.18)';
      for (let y = b.y; y < b.y + b.h; y += 3 * u) ctx.fillRect(b.x, y, b.w, u);
      ctx.restore();
      // 4 L brackets over the cam edge (like the export), each scaling about its own outer corner and fading
      const sc = 1 + .15 * w, arm = 26 * u, o = 6 * u;
      [[b.x - o, b.y - o, 1, 1], [b.x + b.w + o, b.y - o, -1, 1], [b.x - o, b.y + b.h + o, 1, -1], [b.x + b.w + o, b.y + b.h + o, -1, -1]].forEach(([x, y, sx, sy]) => {
        ctx.save(); ctx.globalAlpha = 1 - .35 * w; ctx.translate(x, y); ctx.scale(sx * sc, sy * sc);
        fillGlow(ctx, () => { ctx.rect(0, 0, arm, th); ctx.rect(0, 0, th, arm); }, c1, [[gl * .4, c1]]);
        ctx.restore();
      });
      if (!f.frame_live) { ctx.save(); const rec = pill(ctx, 'REC', 10, u, 'rgba(0,0,0,.6)', false, [(p * 3) % 1 < .5 ? '#FF2E4D' : null, 7, 5], .5); rec.draw(b.x + 12 * u, b.y + 12 * u); ctx.restore(); }     // LIVE takes that spot
    } else if (s === 'glass') {
      ctx.save(); clipInside(ctx, b);
      const g = angled(ctx, 140, b.x, b.y, b.w, b.h); g.addColorStop(0, 'rgba(255,255,255,.22)'); g.addColorStop(.38, 'rgba(255,255,255,0)'); g.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.fillStyle = g; ctx.fillRect(b.x, b.y, b.w, b.h); ctx.restore();
    }
    // 3. tags: LIVE pill top-left inside (beats), name tag under the box or in the top-right corner
    if (f.frame_live) {
      const beats = Math.max(1, pyRound(cyc / (1.2 / f.frame_speed))), bp = ((p * beats) % 1), bw = tri(bp);
      ctx.save(); const live = pill(ctx, 'LIVE', 11.5, u, '#FF2E4D', false, ['#FFFFFF', 6.5, 4]);
      const px = b.x + 10 * u, py = b.y + 10 * u, sc = 1 + .1 * bw;
      ctx.translate(px + live.w / 2, py + live.h / 2); ctx.scale(sc, sc); ctx.translate(-px - live.w / 2, -py - live.h / 2);
      if (bw > .01) { ctx.shadowBlur = 14 * u; ctx.shadowColor = 'rgba(255,46,77,' + bw.toFixed(3) + ')'; }
      live.draw(px, py); ctx.restore();
    }
    if (f.frame_name && name) {
      ctx.save(); const tag = pill(ctx, name, 11.5, u, 'rgba(14,14,20,.78)', true);
      if (f.frame_name_pos === 'corner') tag.draw(b.x + b.w - 10 * u - tag.w, b.y + 10 * u);
      else tag.draw(cx - tag.w / 2, b.y + b.h + 12 * u - tag.h);
      ctx.restore();
    }
  }
  function paint(ctx, st, v, vt, W, H, cover) {
    if (!on(st) || template) return false;
    let g;
    try { g = geometry(st.layout || 'stack', clamp(Number(st.top) || .32, .2, .5), 1080, 1920, CARD.includes(st.layout || 'stack')); } catch (e) { return false; }
    const cam = g.layers.find(l => l.source === 'cam'); if (!cam) return false;
    if (!fontAsked && typeof document.fonts === 'object' && document.fonts.load) { fontAsked = true; document.fonts.load('20px "Poppins ExtraBold"').catch(() => {}); }
    const f = full(st), sx = W / 1080, sy = H / 1920, u = sx * K;
    const radius = cam.circle ? 0 : f.frame_style === 'hud' ? pyRound(6 * K) : pyRound(f.frame_radius * K);     // frames.layout_frame
    const box = { x: cam.x * sx, y: cam.y * sy, w: cam.w * sx, h: cam.h * sy, r: radius * sx, circle: !!cam.circle };
    for (const l of g.layers) {
      const dx = l.x * sx, dy = l.y * sy, dw = l.w * sx, dh = l.h * sy;
      if (l.source === 'cam') { ctx.save(); clipInside(ctx, box); cover(ctx, v, st.cam, dx, dy, dw, dh); ctx.restore(); }
      else cover(ctx, v, l.source === 'full' ? { x: 0, y: 0, w: 1, h: 1 } : st.game, dx, dy, dw, dh);
    }
    drawFrame(ctx, f, box, vt, u, String(f.frame_name_text || creatorName || uploader || '').trim().slice(0, 30));     // frames.name_for
    return true;
  }

  // ---------- Make clips / live / creator styles: the Style panel's "Facecam frame" row and what it sends
  let carried = null;       // the frame_* keys of the creator style last loaded on screen (null: nothing loaded)
  const el = id => (typeof document.getElementById === 'function' && document.getElementById(id)) || null;
  function FrameFields() {
    const pick = el('fr-style'), style = pick ? pick.value : (carried && carried.frame_style) || 'none';
    if (!style || style === 'none') return carried && carried.frame_style !== undefined ? { frame_style: 'none' } : {};
    const st = Object.assign({}, carried, { frame_style: style });
    [['frame_c1', 'fr-c1'], ['frame_c2', 'fr-c2']].forEach(([k, id]) => { const e = el(id), v = e && hex(e.value); if (v && (!carried || carried[k] === undefined || v !== hex(carried[k]))) st[k] = v; });
    return full(st);
  }
  FrameFields.load = function (s) {
    s = s || {}; carried = {};
    KEYS.forEach(k => { if (s[k] !== undefined && s[k] !== null) carried[k] = s[k]; });
    if (carried.frame_style === undefined) carried = null;
    const set = (id, v) => { const e = el(id); if (e) e.value = v; };
    set('fr-style', carried ? carried.frame_style : 'none');
    set('fr-c1', (hex(carried && carried.frame_c1) || DEFAULTS.frame_c1).toLowerCase());
    set('fr-c2', (hex(carried && carried.frame_c2) || DEFAULTS.frame_c2).toLowerCase());
  };
  // right bar (Create clips) Layout tab: "Facecam frame" chips + colours; they set the hidden #fr-style / #fr-c1 / #fr-c2
  FrameFields.chips = function () {
    const pick = el('fr-style'); if (!pick) return '';
    css();
    const style = pick.value || 'none', chip = (k, n) => '<button type="button" class="rb-chip' + (style === k ? ' on' : '') + '" data-frchip="' + k + '">' + n + '</button>';
    const col = id => { const e = el(id); return '<input type="color" data-frcol="' + id + '" value="' + esc((e && hex(e.value) || DEFAULTS[id === 'fr-c1' ? 'frame_c1' : 'frame_c2']).toLowerCase()) + '" title="' + (id === 'fr-c1' ? 'Main' : 'Second') + ' frame colour">'; };
    return '<h4>Facecam frame</h4><div class="rb-row">' + LOOKS.map(([k, n]) => chip(k, n)).join('') + '</div>' +
      (style !== 'none' ? '<div class="rb-row">' + col('fr-c1') + col('fr-c2') + '</div>' : '');
  };
  FrameFields.rbEvent = function (t) {      // a click in the right bar: true when it picked a frame (the caller redraws)
    const b = t && typeof t.closest === 'function' && t.closest('[data-frchip]'), pick = el('fr-style');
    if (!b || !pick) return false;
    pick.value = b.dataset.frchip;
    return true;
  };
  if (typeof document.addEventListener === 'function') document.addEventListener('input', e => {
    const c = e.target && e.target.closest && e.target.closest('[data-frcol]'), dst = c && el(c.dataset.frcol), v = c && hex(c.value);
    if (dst && v) dst.value = v.toLowerCase();
  });
  function injectRow() {
    const reset = el('st-reset');
    if (!reset || el('fr-style')) return;
    const row = document.createElement('div'); row.className = 'controls'; row.id = 'fr-row';
    row.innerHTML = '<label>Facecam frame<select id="fr-style">' + LOOKS.map(([k, n]) => '<option value="' + k + '">' + n + '</option>').join('') + '</select></label>' +
      '<label>Frame colours<input type="color" id="fr-c1" value="' + DEFAULTS.frame_c1.toLowerCase() + '"><input type="color" id="fr-c2" value="' + DEFAULTS.frame_c2.toLowerCase() + '"></label>';
    const host = reset.closest ? reset.closest('.controls') : null, at = host || reset;
    at.parentNode.insertBefore(row, at);
    FrameFields.load(carried || {});
  }
  if (typeof document.addEventListener === 'function') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', injectRow); else injectRow();
  }

  window.FrameFields = FrameFields;
  window.FrameDraw = { KEYS, DEFAULTS, geometry, load, changes, pane, event, paint, drawFrame, fillGlow };
})();
