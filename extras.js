// Clipynator extras: style panel, caption animation, SRT/ASS import, facecam finder, AI parts.
// Loaded after app.js. It only adds to the page and wraps request()/exportSettings()/openSavedClip(); app.js stays as it is.
(function () {
  const $ = id => document.getElementById(id);
  const STYLE_KEYS = ['template', 'tpl_name', 'tpl_handle', 'bg_mode', 'bg_color', 'bg_color2', 'bg_image', 'bg_dim', 'bg_blur', 'padding', 'radius',
    'watermark_image', 'watermark_pos', 'watermark_size', 'watermark_opacity', 'credit', 'outro_text', 'outro_seconds',
    'music', 'music_volume', 'music_peak', 'music_riser', 'caption_anim',
    'caption_font','caption_size','caption_color','caption_active','caption_outline','caption_max_words','hook_duration','hook_background','hook_enabled','fade_inout','hook_style','cam_contrast','cam_brightness','cam_saturation','cam_clarity',
    'caption_lines','caption_case','caption_width','caption_outline_w','caption_shadow','caption_shadow_d','caption_bg','caption_bg_c','caption_bg_a','caption_hl','caption_in','caption_reveal','caption_star'];
  const CAPTION_LOOK_KEYS = STYLE_KEYS.slice(-13);
  const LOOK_NUM = new Set(['caption_lines', 'caption_width', 'caption_outline_w', 'caption_shadow_d', 'caption_bg_a']);
  // The caption look keys a re-edit of the opened saved clip sends: the ones that clip already has plus the ones changed here since
  // it was loaded. Anything else stays off the re-edit, so an old clip keeps its style's look (and its shadow).
  const lookLoaded = new Set(), lookTouched = new Set();
  const lookValue = key => { const el = $('cl-' + key); if (!el || el.value === '') return ''; if (key === 'caption_star') return String(el.value) === 'true'; return LOOK_NUM.has(key) ? Number(el.value) : el.value; };
  const BRAND_KEYS=['caption_font','caption_size','caption_color','caption_active','caption_outline','caption_max_words'];
  const assets = { bg_image: '', watermark_image: '', music: '' };

  // ---- reading / writing the style fields
  function raw() {
    const v = {
      template: $('st-template').value, tpl_name: $('st-tpl-name').value.trim(), tpl_handle: $('st-tpl-handle').value.trim(),
      bg_mode: $('st-bg-mode').value === 'none' ? '' : $('st-bg-mode').value, bg_color: $('st-bg-color').value, bg_color2: $('st-bg-color2').value,
      bg_image: assets.bg_image, bg_dim: Number($('st-bg-dim').value) / 100, padding: Number($('st-padding').value), radius: Number($('st-radius').value),
      watermark_image: assets.watermark_image, watermark_pos: $('st-wm-pos').value, watermark_size: Number($('st-wm-size').value),
      watermark_opacity: Number($('st-wm-opacity').value) / 100, credit: $('st-credit').value.trim(), outro_text: $('st-outro').value.trim(),
      outro_seconds: Number($('st-outro-sec').value), music: assets.music, music_volume: Number($('st-music-vol').value) / 100,
      music_peak: Number($('st-music-peak').value) / 100, music_riser: Number($('st-music-riser').value),
      caption_anim: $('caption-anim') ? $('caption-anim').value : 'highlight'
    };
    return v;
  }
  // only what is switched on (Make / export), so plain exports stay exactly as before
  function styleFields() {
    const v = raw(), o = {};
    if (window.FrameFields) Object.assign(o, window.FrameFields());
    if (window.HeadFields) Object.assign(o, window.HeadFields());
    if (window.HypeFields) Object.assign(o, window.HypeFields());
    if (v.template !== 'none') { o.template = v.template; o.tpl_name = v.tpl_name; o.tpl_handle = v.tpl_handle; }
    if (v.bg_mode) { o.bg_mode = v.bg_mode; o.bg_color = v.bg_color; o.bg_color2 = v.bg_color2; o.bg_dim = v.bg_dim; if (v.bg_mode === 'image' && v.bg_image) o.bg_image = v.bg_image; }
    if (v.padding > 0) { o.padding = v.padding; o.radius = v.radius; } else if (v.radius > 0 && v.bg_mode) { o.radius = v.radius; }
    if (v.watermark_image) { o.watermark_image = v.watermark_image; o.watermark_pos = v.watermark_pos; o.watermark_size = v.watermark_size; o.watermark_opacity = v.watermark_opacity; }
    if (v.credit) o.credit = v.credit;
    if (v.outro_text) { o.outro_text = v.outro_text; o.outro_seconds = v.outro_seconds; }
    if (v.music) { o.music = v.music; o.music_volume = v.music_volume; o.music_peak = v.music_peak; o.music_riser = v.music_riser; }
    if (v.caption_anim && v.caption_anim !== 'highlight') o.caption_anim = v.caption_anim;
    for(const key of BRAND_KEYS){const value=$('brand-'+key)?.value;if(value)o[key]=['caption_size','caption_max_words'].includes(key)?Number(value):value;}
    o.hook_duration=Number($('hook-duration')?.value||8);o.hook_background=$('hook-background')?.checked!==false;o.hook_enabled=$('hook-enabled')?.checked!==false;o.fade_inout=!!$('fade-inout')?.checked;o.hook_style=$('hook-style')?.value||'impact';['contrast','brightness','saturation','clarity'].forEach(k=>{const el=$('cam-'+k);if(el)o['cam_'+k]=Number(el.value);});
    o.caption_shadow = 'off';      // styleFields() is for NEW clips (Make, export, live, a creator look saved here): no shadow unless chosen
    for (const key of CAPTION_LOOK_KEYS) { const value = lookValue(key); if (value !== '') o[key] = value; }
    return o;
  }
  // every key, '' when off: used when editing saved clips so a switched-off option really turns off.
  // The caption look keys are the exception: only the ones the clip has or that were changed here (no new-clip shadow default).
  function styleState() {
    const on = styleFields(), s = {};
    for (const k of STYLE_KEYS) {
      if (CAPTION_LOOK_KEYS.includes(k)) { if ($('cl-' + k) && (lookLoaded.has(k) || lookTouched.has(k))) s[k] = lookValue(k); continue; }
      s[k] = on[k] === undefined ? (k === 'template' ? 'none' : k === 'caption_anim' ? 'highlight' : '') : on[k];
    }
    if (window.HeadFields) Object.assign(s, window.HeadFields());
    if (window.HypeFields) Object.assign(s, window.HypeFields());
    return s;
  }
  function setRange(id, outId, value, scale) { if ($(id)) $(id).value = value; if ($(outId)) $(outId).textContent = Math.round(Number($(id).value) * (scale || 1)); }
  // put a saved clip's or a creator's settings on the screen; a caption look key they lack stays unset ('' = the style's own look)
  function loadStyleFields(s) {
    s = s || {};
    lookLoaded.clear(); lookTouched.clear();
    for (const key of CAPTION_LOOK_KEYS) if (s[key] !== undefined && s[key] !== null && s[key] !== '') lookLoaded.add(key);
    fillStyleFields(s);
    if (window.FrameFields) window.FrameFields.load(s);
    if (window.HeadFields) window.HeadFields.load(s);
    if (window.HypeFields) window.HypeFields.load(s);
  }
  function fillStyleFields(s) {
    for (const key of CAPTION_LOOK_KEYS) { const el = $('cl-' + key); if (el) el.value = s[key] === undefined || s[key] === null ? '' : s[key]; }
    $('st-template').value = s.template || 'none'; $('st-tpl-name').value = s.tpl_name || ''; $('st-tpl-handle').value = s.tpl_handle || '';
    $('st-bg-mode').value = s.bg_mode || 'none'; if (s.bg_color) $('st-bg-color').value = s.bg_color; if (s.bg_color2) $('st-bg-color2').value = s.bg_color2;
    setRange('st-padding', 'st-padding-o', s.padding || 0); setRange('st-radius', 'st-radius-o', s.radius || 0);
    setRange('st-bg-dim', 'st-dim-o', Math.round((s.bg_dim === undefined ? .25 : s.bg_dim) * 100));
    assets.bg_image = s.bg_image || ''; assets.watermark_image = s.watermark_image || ''; assets.music = s.music || '';
    $('st-bg-name').textContent = assets.bg_image ? 'image set' : ''; $('st-wm-name').textContent = assets.watermark_image ? 'logo set' : 'no logo';
    $('st-music-name').textContent = assets.music ? 'music set' : 'no music';
    $('st-wm-pos').value = s.watermark_pos || 'tr'; setRange('st-wm-size', 'st-wm-size-o', s.watermark_size || 16);
    setRange('st-wm-opacity', 'st-wm-op-o', Math.round((s.watermark_opacity === undefined ? .85 : s.watermark_opacity) * 100));
    $('st-credit').value = s.credit || ''; $('st-outro').value = s.outro_text || ''; $('st-outro-sec').value = s.outro_seconds || 3;
    setRange('st-music-vol', 'st-mv-o', Math.round((s.music_volume === undefined ? .15 : s.music_volume) * 100));
    setRange('st-music-peak', 'st-mp-o', Math.round((s.music_peak === undefined ? .85 : s.music_peak) * 100));
    $('st-music-riser').value = s.music_riser || 4;
    if ($('caption-anim')) $('caption-anim').value = s.caption_anim || 'highlight';
    for(const key of BRAND_KEYS){if($('brand-'+key))$('brand-'+key).value=s[key]||'';}
    if($('hook-duration'))$('hook-duration').value=s.hook_duration||8;
    if($('hook-background'))$('hook-background').checked=s.hook_background!==false;
    if($('hook-enabled'))$('hook-enabled').checked=s.hook_enabled!==false;
    if($('fade-inout'))$('fade-inout').checked=!!s.fade_inout;
    if($('hook-style')){$('hook-style').value=s.hook_style||'impact';$('hook-style').dispatchEvent(new Event('change'));}
    ['contrast','brightness','saturation','clarity'].forEach(k=>{const el=$('cam-'+k);if(el&&s['cam_'+k]!==undefined&&s['cam_'+k]!==null){el.value=s['cam_'+k];el.dispatchEvent(new Event('input'));}});
    lookChanged();
  }

  // ---- uploads (logo, wallpaper, music)
  async function uploadAsset(file, kind, nameEl, key) {
    nameEl.textContent = 'uploading…';
    const fd = new FormData(); fd.append('file', file);
    try {
      const r = await fetch('/upload-asset?kind=' + kind, { method: 'POST', body: fd });
      const j = await r.json();
      if (!r.ok) throw Error(j.detail || 'Upload failed');
      assets[key] = j.id; nameEl.textContent = j.name || 'uploaded';
    } catch (e) { assets[key] = ''; nameEl.textContent = '⚠ ' + e.message; }
  }
  const hook = (id, fn) => { const el = $(id); if (el) el.addEventListener('change', fn); };
  hook('st-bg-file', e => { const f = e.target.files[0]; if (f) { uploadAsset(f, 'image', $('st-bg-name'), 'bg_image'); if ($('st-bg-mode').value === 'none') $('st-bg-mode').value = 'image'; } });
  hook('st-wm-file', e => { const f = e.target.files[0]; if (f) uploadAsset(f, 'image', $('st-wm-name'), 'watermark_image'); });
  hook('st-music-file', e => { const f = e.target.files[0]; if (f) uploadAsset(f, 'audio', $('st-music-name'), 'music'); });
  [['st-padding', 'st-padding-o', 1], ['st-radius', 'st-radius-o', 1], ['st-bg-dim', 'st-dim-o', 1], ['st-wm-size', 'st-wm-size-o', 1], ['st-wm-opacity', 'st-wm-op-o', 1], ['st-music-vol', 'st-mv-o', 1], ['st-music-peak', 'st-mp-o', 1]]
    .forEach(([i, o]) => { const el = $(i); if (el) el.addEventListener('input', () => { $(o).textContent = el.value; }); });
  // Reset keeps which look keys the opened saved clip had, so applying it afterwards really clears them on that clip
  if ($('st-reset')) $('st-reset').onclick = () => {
    for (const key of CAPTION_LOOK_KEYS) if (lookValue(key) !== '') lookTouched.add(key);
    fillStyleFields({});
    lookNote('✓ All style options reset, including the caption look.');
  };
  window.loadStyleFields = loadStyleFields;      // creator-style.js puts a creator's saved style on the screen
  window.styleFields = styleFields;

  // ---- caption look ("Caption look" in the captions panel, step 04, and the right bar's Caption tab): the Editor's presets and groups, for new clips.
  // The cl-<key> hidden inputs hold the values ('' = not set: the caption style's own look); the brand-* inputs (same panel) hold the
  // colours and words per line, and `style` (app.js) the base caption style, so a preset fills in all three.
  const PRESET_NAMES = [['karaoke', 'Karaoke'], ['tiktok', 'TikTok'], ['pill', 'Pill'], ['bold', 'Bold pop'], ['boxed', 'Boxed line'], ['clean', 'Clean'], ['softneon', 'Soft neon'], ['comic', 'Comic'], ['hype', 'Hype']];
  const PRESET_FONT = { karaoke: 'Poppins Black', tiktok: 'Poppins ExtraBold', pill: 'Poppins ExtraBold', hormozi: 'Montserrat Black', boxed: 'Poppins ExtraBold', clean: 'Poppins SemiBold', softneon: 'Poppins ExtraBold', comic: 'Bangers', hype: 'Poppins Black' };
  const SWATCHES = ['#FFFFFF', '#FFE14A', '#FF3D6E', '#4FF0FF', '#3DDC84', '#FF8A00', '#A66BFF', '#000000'];
  const STYLE_OPT = ['', 'Style', 'The caption style\'s own look'];
  const LOOK_CHOICES = {
    caption_lines: [STYLE_OPT, ['1', '1'], ['2', '2']],
    caption_case: [STYLE_OPT, ['upper', 'UPPER'], ['normal', 'Normal'], ['lower', 'lower']],
    caption_hl: [STYLE_OPT, ['color', 'Colour'], ['pill', 'Pill'], ['under', 'Underline'], ['scale', 'Bigger']],
    caption_bg: [STYLE_OPT, ['none', 'None'], ['line', 'Bar behind line'], ['word', 'Box per word']],
    caption_in: [['', 'Style', 'The caption style\'s own motion'], ['pop', 'Pop'], ['bounce', 'Bounce'], ['fade', 'Fade'], ['slide', 'Slide line'], ['none', 'Instant']],
    caption_reveal: [STYLE_OPT, ['line', 'Whole line, spoken word lit'], ['spoken', 'One by one, as spoken']],
  };
  // [min, max, shown while not set, unit, name]; the "shown" values are the Editor's fallbacks
  const LOOK_SLIDERS = { caption_width: [60, 92, 91, '%', 'Max width'], caption_outline_w: [0, 10, 5, '', 'Outline width'], caption_shadow_d: [0, 10, 4, '', 'Shadow distance'], caption_bg_a: [20, 100, 75, '%', 'Background opacity'] };
  const LOOK_LABEL = { caption_lines: 'Lines', caption_case: 'Letters', caption_width: 'Max width', caption_outline_w: 'Outline', caption_shadow: 'Shadow', caption_shadow_d: 'Shadow distance',
    caption_bg: 'Background', caption_bg_c: 'Background colour', caption_bg_a: 'Background opacity', caption_hl: 'Spoken word shows as', caption_in: 'Words appear', caption_reveal: 'Show words', caption_star: 'Star out swear words' };
  const COLOUR_LABEL = { 'brand-caption_color': 'Text colour', 'brand-caption_active': 'Spoken word colour', 'brand-caption_outline': 'Outline colour', 'cl-caption_bg_c': 'Background colour' };
  const lookListeners = [];
  const openLook = new Set(['presets']);
  try { const saved = JSON.parse(localStorage.getItem('neon-cl-groups') || 'null'); if (Array.isArray(saved)) { openLook.clear(); saved.forEach(g => openLook.add(String(g))); } } catch (e) { /* the default: Presets open */ }
  let lookPresets = null, presetsFailed = false, lastNote = '', applying = false, selfInput = false;
  // a brand-* field changed here tells its listeners, without our own redraw-on-typing listener redrawing under the pointer
  const setBrand = (el, value) => { el.value = value; selfInput = true; try { el.dispatchEvent(new Event('input', { bubbles: true })); } finally { selfInput = false; } };
  const escLook = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const same = (a, b) => String(a == null ? '' : a).toUpperCase() === String(b == null ? '' : b).toUpperCase();
  const brandValue = key => { const el = $('brand-' + key); return el ? el.value : ''; };
  const pageStyle = () => { try { return typeof style === 'string' ? style : ''; } catch (e) { return ''; } };
  const editingSaved = () => { try { return typeof editingClip !== 'undefined' && !!editingClip; } catch (e) { return false; } };
  // what a choice shows: the value set here; an unset shadow shows Off, because a new clip gets no shadow (a re-edited saved clip keeps its style's)
  const shown = key => { const v = lookValue(key); return v === '' && key === 'caption_shadow' && !editingSaved() ? 'off' : v; };
  const shadowChoices = () => (editingSaved() ? [['', 'Style', 'This clip\'s caption style shadow']] : []).concat([['off', 'Off'], ['soft', 'Soft'], ['hard', 'Hard']]);
  const choicesOf = key => key === 'caption_shadow' ? shadowChoices() : LOOK_CHOICES[key] || [];
  const choiceLabel = (key, v) => { const f = choicesOf(key).find(x => same(x[0], v)); return f ? f[1] : String(v); };
  const presetName = name => (PRESET_NAMES.find(x => x[0] === name) || [, name])[1];
  const currentOf = key => key === 'caption_style' ? pageStyle() : BRAND_KEYS.includes(key) ? brandValue(key) : CAPTION_LOOK_KEYS.includes(key) ? lookValue(key) : '';
  // a preset is on when every value it sets is on the page and no other look option is set (applyPreset clears them)
  const presetOn = name => { const p = lookPresets && lookPresets[name]; return !!p && Object.entries(p).every(([k, v]) => same(currentOf(k), v)) && CAPTION_LOOK_KEYS.every(k => k in p || lookValue(k) === ''); };
  const matchedPreset = () => PRESET_NAMES.find(([k]) => presetOn(k));
  const useNote = () => editingSaved() ? ' Apply the edit to update the saved clip.' : ' New clips use it.';
  function setLook(key, value) {
    const el = $('cl-' + key); if (!el) return;
    el.value = value === '' || value === null || value === undefined ? '' : String(value);
    lookTouched.add(key);
  }
  function lookNote(text, bad) {
    lastNote = text;
    for (const id of ['cl-note', 'rb-cl-note']) {
      const el = $(id); if (!el) continue;
      el.textContent = text;
      if (el.classList) { el.classList.toggle('err', !!bad); el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash'); }
    }
  }
  function lookChanged() {
    renderLook();
    for (const fn of lookListeners) { try { fn(); } catch (e) { console.warn('caption look listener', e); } }
  }
  function chooseLook(key, value) {
    if (same(shown(key), value)) { lookNote('Already ' + (value === '' ? 'the caption style\'s own look' : choiceLabel(key, value)) + '.'); return false; }
    setLook(key, value); lookChanged();
    lookNote('✓ ' + LOOK_LABEL[key] + ': ' + (value === '' ? 'the caption style\'s own look' : choiceLabel(key, value)) + '.' + useNote());
    return true;
  }
  function applyPreset(name) {
    const p = lookPresets && lookPresets[name];
    if (!p) { lookNote(presetsFailed ? 'Caption presets could not load. Press Try again.' : 'Caption presets are still loading. Try again in a moment.', true); return false; }
    const choice = document.querySelector('.caption-choice[data-style="' + p.caption_style + '"]');
    applying = true;
    try { if (choice) choice.click(); else { try { style = p.caption_style; } catch (e) { /* no Create clips page */ } } } finally { applying = false; }
    for (const key of BRAND_KEYS) if (key in p) { const el = $('brand-' + key); if (el) setBrand(el, p[key]); }
    // the look options the preset does not set go back to unset, so the controls show exactly the preset
    for (const key of CAPTION_LOOK_KEYS) if (key in p) setLook(key, p[key]); else if (lookValue(key) !== '') setLook(key, '');
    const caps = $('captions'), turnedOn = !!caps && !caps.checked;
    if (turnedOn) { caps.checked = true; caps.dispatchEvent(new Event('change', { bubbles: true })); }
    lookChanged();
    document.querySelectorAll('[data-clp="' + name + '"]').forEach(t => { t.classList.add('just'); setTimeout(() => t.classList.remove('just'), 900); });
    lookNote('✓ ' + presetName(name) + ' preset applied' + (turnedOn ? ' and captions turned on' : '') + '. Change any option to adjust it.' + useNote());
    return true;
  }
  function clearLook() {
    const set = CAPTION_LOOK_KEYS.filter(k => lookValue(k) !== '');
    if (!set.length) { lookNote('Already the caption style\'s own look.'); return; }
    set.forEach(k => setLook(k, ''));
    lookChanged();
    lookNote('✓ Look options cleared: the caption style\'s own look is used' + (editingSaved() ? '. Apply the edit to update the saved clip.' : ', with no shadow on new clips.'));
  }
  // a small sample of a preset: its font, colours, outline, shadow, background and how the spoken word shows (as the Editor draws it)
  function presetDemo(p) {
    const cs = t => p.caption_case === 'upper' ? t.toUpperCase() : p.caption_case === 'lower' ? t.toLowerCase() : t, ow = Number(p.caption_outline_w) || 0;
    const base = ['font-family:\'' + (PRESET_FONT[p.caption_style] || 'Poppins Black') + '\',sans-serif', 'color:' + p.caption_color,
      ow && p.caption_bg !== 'line' ? '-webkit-text-stroke:' + Math.min(2.4, ow * .34).toFixed(2) + 'px ' + p.caption_outline : '', 'paint-order:stroke fill',
      p.caption_shadow === 'hard' ? 'text-shadow:1.5px 1.5px 0 ' + p.caption_outline : p.caption_shadow === 'soft' ? 'text-shadow:0 2px 4px rgba(0,0,0,.75)' : ''].filter(Boolean).join(';');
    const hi = { color: 'color:' + p.caption_active, pill: 'color:#000;background:' + p.caption_active + ';border-radius:5px;padding:0 3px;-webkit-text-stroke:0',
      under: 'color:' + p.caption_active + ';box-shadow:inset 0 -2px ' + p.caption_active, scale: 'color:' + p.caption_active + ';display:inline-block;transform:scale(1.15)' }[p.caption_hl] || '';
    const words = '<span style="' + escLook(base) + '">' + escLook(cs('So')) + ' </span><span style="' + escLook(base + ';' + hi) + '">' + escLook(cs('good')) + '</span>';
    return '<span class="demo"' + (p.caption_bg === 'line' ? ' style="background:rgba(0,0,0,.75);padding:1px 6px;border-radius:3px"' : '') + '>' + words + '</span>';
  }
  function presetTiles() {
    if (!lookPresets) return presetsFailed ? '<p class="muted">Caption presets could not load. <button type="button" class="mini-btn" data-clretry>Try again</button></p>' : '<p class="muted">Loading caption presets…</p>';
    return '<div class="ed-styles ed-presets">' + PRESET_NAMES.filter(([k]) => lookPresets[k]).map(([k, name]) => { const on = presetOn(k);
      return '<button type="button" class="ed-style ed-preset' + (on ? ' on' : '') + '" data-clp="' + k + '" aria-pressed="' + on + '" title="Use the ' + escLook(name) + ' look">' + presetDemo(lookPresets[k]) + '<small>' + escLook(name) + '</small></button>'; }).join('') + '</div>';
  }
  // the same controls as the Editor's Captions tab: segmented choices, sliders and colour swatches
  const lookSeg = (key, cur, opts, attr) => '<div class="ed-seg" role="group" aria-label="' + escLook(LOOK_LABEL[key] || key) + '">' + opts.map(([v, label, title]) => '<button type="button" ' +
    (attr ? attr + '="' + escLook(v) + '"' : 'data-cl="' + key + '" data-v="' + escLook(v) + '"') + (same(cur, v) ? ' class="on" aria-pressed="true"' : ' aria-pressed="false"') + (title ? ' title="' + escLook(title) + '"' : '') + '>' + label + '</button>').join('') + '</div>';
  const lookField = (label, body, off) => '<div class="ed-field' + (off ? ' off' : '') + '"><span>' + label + '</span><div class="ed-ctl">' + body + '</div></div>';
  function lookSlider(key, off) {
    const [min, max, fallback, unit, name] = LOOK_SLIDERS[key], v = lookValue(key), n = v === '' ? fallback : v;
    return '<div class="ed-range"><input type="range" data-clr="' + key + '" min="' + min + '" max="' + max + '" step="1" value="' + n + '"' + (off ? ' disabled' : '') + ' aria-label="' + name + '"><output>' + n + unit + (v === '' ? '<small> auto</small>' : '') + '</output></div>';
  }
  function lookSwatches(target, cur) {
    return '<div class="ed-sw">' + SWATCHES.map(c => '<i role="button" tabindex="0" class="ed-swatch' + (same(cur, c) ? ' on' : '') + '" data-clc="' + target + ':' + c + '" style="background:' + c + '" aria-label="' + c + '" aria-pressed="' + same(cur, c) + '"></i>').join('') +
      '<input type="color" class="ed-cp" data-clpick="' + target + '" value="' + escLook(/^#[0-9A-F]{6}$/i.test(cur) ? cur.toLowerCase() : '#ffffff') + '" title="Any colour" aria-label="' + COLOUR_LABEL[target] + ': any colour"></div>';
  }
  const lookDot = c => '<i class="ed-dot" style="background:' + escLook(c) + '"></i>';
  const lookGroup = (id, title, summary, body) => '<details class="ed-grp" data-grp="' + id + '"' + (openLook.has(id) ? ' open' : '') + '><summary><b>' + title + '</b><span class="ed-sum">' + summary + '</span></summary><div class="ed-grp-body">' + body + '</div></details>';
  function renderLook() {
    const box = $('cl-groups'); if (!box) return;
    const words = brandValue('caption_max_words'), lines = lookValue('caption_lines'), width = lookValue('caption_width'), ow = lookValue('caption_outline_w');
    const shadow = shown('caption_shadow'), bg = lookValue('caption_bg'), bgOn = bg === 'line' || bg === 'word', shadowOn = shadow === 'soft' || shadow === 'hard';
    const matched = matchedPreset(), anySet = CAPTION_LOOK_KEYS.some(k => lookValue(k) !== '');
    const presets = presetTiles() + '<div class="cl-actions"><p class="ed-hint">A preset fills in the options below; change any of them after.</p>' +
      '<button type="button" class="mini-btn" data-clclear title="Clear every option below">Use the style\'s own look</button></div>';
    const text = lookField('Words per line', lookSeg('caption_max_words', words, [1, 2, 3, 4, 5, 6].map(v => [String(v), String(v)]).concat([['', 'Auto', 'The caption style\'s own number']]), 'data-clw')) +
      lookField('Lines', lookSeg('caption_lines', lines, choicesOf('caption_lines'))) +
      lookField('Letters', lookSeg('caption_case', lookValue('caption_case'), choicesOf('caption_case'))) +
      lookField('Max width', lookSlider('caption_width'));
    const colour = lookField('Text', lookSwatches('brand-caption_color', brandValue('caption_color'))) + lookField('Spoken word', lookSwatches('brand-caption_active', brandValue('caption_active'))) +
      lookField('Spoken word shows as', lookSeg('caption_hl', lookValue('caption_hl'), choicesOf('caption_hl')));
    const edges = lookField('Outline', lookSlider('caption_outline_w')) + lookField('Outline colour', lookSwatches('brand-caption_outline', brandValue('caption_outline'))) +
      lookField('Shadow', lookSeg('caption_shadow', shadow, choicesOf('caption_shadow'))) + lookField('Shadow distance', lookSlider('caption_shadow_d', !shadowOn), !shadowOn);
    const back = lookField('Background', lookSeg('caption_bg', bg, choicesOf('caption_bg'))) + lookField('Colour', lookSwatches('cl-caption_bg_c', lookValue('caption_bg_c') || '#000000'), !bgOn) +
      lookField('Opacity', lookSlider('caption_bg_a', !bgOn), !bgOn);
    const motion = lookField('Words appear', lookSeg('caption_in', lookValue('caption_in'), choicesOf('caption_in'))) + lookField('Show words', lookSeg('caption_reveal', lookValue('caption_reveal'), choicesOf('caption_reveal')));
    const styleWord = v => v === '' ? 'style' : v;
    box.innerHTML =
      lookGroup('presets', 'Presets', matched ? escLook(matched[1]) : anySet ? 'Custom look' : 'None picked', presets) +
      lookGroup('text', 'Text', escLook([(words || 'Auto') + ' words', lines === '' ? 'style lines' : lines + (lines === 1 ? ' line' : ' lines'), lookValue('caption_case') === '' ? 'style letters' : choiceLabel('caption_case', lookValue('caption_case')),
        width === '' ? 'auto width' : width + '% wide'].join(' · ')), text) +
      lookGroup('colour', 'Colour', (brandValue('caption_color') ? lookDot(brandValue('caption_color')) : '') + (brandValue('caption_active') ? lookDot(brandValue('caption_active')) : '') +
        ' Spoken word: ' + escLook(styleWord(lookValue('caption_hl') === '' ? '' : choiceLabel('caption_hl', lookValue('caption_hl')).toLowerCase())), colour) +
      lookGroup('edges', 'Edges &amp; shadow', escLook('Outline ' + (ow === '' ? 'auto' : ow) + ' · Shadow ' + (shadow === '' ? 'style' : shadow + (shadowOn ? ' ' + (lookValue('caption_shadow_d') === '' ? 'auto' : lookValue('caption_shadow_d')) : ''))), edges) +
      lookGroup('background', 'Background', bg === '' ? 'Style' : bg === 'none' ? 'None' : lookDot(lookValue('caption_bg_c') || '#000000') + ' ' + escLook(choiceLabel('caption_bg', bg)) + ' · ' + escLook(lookValue('caption_bg_a') === '' ? 'auto' : lookValue('caption_bg_a') + '%'), back) +
      lookGroup('motion', 'Motion', escLook((lookValue('caption_in') === '' ? 'Style motion' : choiceLabel('caption_in', lookValue('caption_in'))) + ' · ' +
        ({ spoken: 'one by one', line: 'whole line' }[lookValue('caption_reveal')] || 'style reveal')), motion);
  }
  function pickColour(target, c) {
    const el = $(target); if (!el) return;
    const fallback = target === 'cl-caption_bg_c' ? '#000000' : '', cur = el.value || fallback;
    if (same(cur, c) && !el.value) { lookNote('Already ' + c + '.'); return; }
    const value = same(cur, c) ? '' : c.toUpperCase();      // pressing the chosen colour again goes back to the style's colour
    if (target.startsWith('cl-')) setLook(target.slice(3), value); else setBrand(el, value);
    lookChanged();
    lookNote('✓ ' + COLOUR_LABEL[target] + ': ' + (value || 'the caption style\'s own colour') + '.' + useNote());
  }
  async function loadLookPresets() {
    presetsFailed = false; lookChanged();
    try { const r = await fetch('/captions/presets'); if (!r.ok) throw new Error('presets'); lookPresets = await r.json(); }
    catch (e) { presetsFailed = true; }
    lookChanged();
  }
  // a new video (app.js setSource) closes the saved clip being edited: the Shadow row drops its "Style" option again
  if (typeof setSource === 'function') { const prevSetSource = window.setSource; window.setSource = function () { const r = prevSetSource.apply(this, arguments); lookChanged(); return r; }; }
  // the caption keys on the page now (Hype edit saves them before it switches the captions, and puts them back when it goes off)
  function snapshotLook() {
    const out = { caption_style: pageStyle() }, caps = $('captions');
    if (caps) out.captions = !!caps.checked;
    for (const key of BRAND_KEYS) { const v = brandValue(key); if (v !== '') out[key] = ['caption_size', 'caption_max_words'].includes(key) ? Number(v) : v; }
    for (const key of CAPTION_LOOK_KEYS) { const v = lookValue(key); if (v !== '') out[key] = v; }
    return out;
  }
  function restoreLook(c) {
    if (!c || typeof c !== 'object') return false;
    const choice = c.caption_style ? document.querySelector('.caption-choice[data-style="' + c.caption_style + '"]') : null;
    applying = true;
    try { if (choice) choice.click(); else if (c.caption_style) { try { style = c.caption_style; } catch (e) { /* no Create clips page */ } } } finally { applying = false; }
    for (const key of BRAND_KEYS) { const el = $('brand-' + key); if (el) setBrand(el, key in c ? c[key] : ''); }
    for (const key of CAPTION_LOOK_KEYS) setLook(key, key in c ? c[key] : '');
    const caps = $('captions');
    if (caps && typeof c.captions === 'boolean' && caps.checked !== c.captions) { caps.checked = c.captions; caps.dispatchEvent(new Event('change', { bubbles: true })); }
    lookChanged();
    lookNote('\u2713 Your captions are back.' + useNote());
    return true;
  }
  window.captionLook = {
    snapshot: snapshotLook, restore: restoreLook,
    presetTiles, applyPreset, choose: chooseLook, shown, choices: choicesOf, label: choiceLabel, note: () => lastNote, matched: () => matchedPreset(),
    onChange: fn => { lookListeners.push(fn); }, retry: loadLookPresets,
    reveal() {
      const b = $('cl-block'); if (!b) return;
      // composer.js puts the captions panel behind Advanced > "Captions & heading": open that tab first
      const tab = document.querySelector('#adv .tab[data-key="captions"]'); if (tab && !tab.classList.contains('on')) tab.click();
      b.scrollIntoView({ behavior: 'smooth', block: 'start' }); b.classList.remove('flash'); void b.offsetWidth; b.classList.add('flash'); },
  };
  const groups = $('cl-groups');
  if (groups) {
    groups.addEventListener('click', e => {
      const t = e.target; let b;
      if ((b = t.closest('.ed-grp > summary'))) {
        const d = b.parentElement; if (d.open) openLook.delete(d.dataset.grp); else openLook.add(d.dataset.grp);
        try { localStorage.setItem('neon-cl-groups', JSON.stringify([...openLook])); } catch (x) { /* not remembered */ }
        return;
      }
      if ((b = t.closest('[data-clp]'))) applyPreset(b.dataset.clp);
      else if ((b = t.closest('[data-clretry]'))) loadLookPresets();
      else if (t.closest('[data-clclear]')) clearLook();
      else if ((b = t.closest('button[data-cl]'))) chooseLook(b.dataset.cl, b.dataset.v);
      else if ((b = t.closest('[data-clw]'))) {
        const el = $('brand-caption_max_words'), v = b.dataset.clw; if (!el) return;
        if (same(el.value, v)) { lookNote('Already ' + (v ? v + ' words per line' : 'the style\'s own number of words') + '.'); return; }
        setBrand(el, v); lookChanged(); lookNote('✓ Words per line: ' + (v || 'the caption style\'s own number') + '.' + useNote());
      }
      else if ((b = t.closest('[data-clc]'))) { const i = b.dataset.clc.lastIndexOf(':'); pickColour(b.dataset.clc.slice(0, i), b.dataset.clc.slice(i + 1)); }
    });
    groups.addEventListener('keydown', e => { const s = e.target.closest && e.target.closest('[data-clc]'); if (s && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); s.click(); } });
    // sliders and colour pickers: the value follows the pointer; letting go redraws the group summaries and confirms
    groups.addEventListener('input', e => {
      const t = e.target;
      if (t.dataset.clr) { setLook(t.dataset.clr, Number(t.value)); const out = t.parentElement.querySelector('output'); if (out) out.textContent = t.value + LOOK_SLIDERS[t.dataset.clr][3]; }
      else if (t.dataset.clpick) { const value = t.value.toUpperCase(); if (t.dataset.clpick.startsWith('cl-')) setLook(t.dataset.clpick.slice(3), value); else { const el = $(t.dataset.clpick); if (el) setBrand(el, value); } t.closest('.ed-sw')?.querySelectorAll('.ed-swatch.on').forEach(s => s.classList.remove('on')); }
    });
    groups.addEventListener('change', e => {
      const t = e.target;
      if (t.dataset.clr) { lookChanged(); lookNote('✓ ' + LOOK_LABEL[t.dataset.clr] + ': ' + t.value + LOOK_SLIDERS[t.dataset.clr][3] + '.' + useNote()); }
      else if (t.dataset.clpick) { lookChanged(); lookNote('✓ ' + COLOUR_LABEL[t.dataset.clpick] + ': ' + t.value.toUpperCase() + '.' + useNote()); }
    });
    // keep the highlights true when the base style or the step 04 caption fields change elsewhere on the page
    document.addEventListener('click', e => { if (!applying && e.target.closest && e.target.closest('.caption-choice,.caption-brand button')) setTimeout(lookChanged, 0); });
    let typing = 0;
    document.addEventListener('input', e => { if (!selfInput && e.target.id && e.target.id.startsWith('brand-')) { clearTimeout(typing); typing = setTimeout(lookChanged, 250); } });
    document.addEventListener('change', e => { if (e.target.id === 'brand-profiles') setTimeout(lookChanged, 0); });
    loadLookPresets();
  }

  // ---- caption animation + SRT/ASS import (added to the "Give it a voice" panel next to the language picker)
  if($('mode')){const panel=document.createElement('details');panel.className='caption-brand';panel.innerHTML='<summary>Tell the AI what you want (topic, time, style)</summary><p class="muted">Write it plainly: a topic, a time (<b>1:35:00</b>, <b>10:00-12:00</b>, <b>end mein</b>, <b>shuru mein</b>) and a style (<b>funny</b>, <b>chase</b>, <b>reaction</b>). Write <b>only a time</b> (<b>1:35:00</b> or <b>1:35:00 to 1:36:00</b>) and exactly that clip is made. Add words (funny, chase) and the times become hints that add points and extra moments. A topic guides ranking. Required and excluded phrases are hard transcript filters; fewer clips may match.</p><label>Transcript focus<textarea id="focus-brief" rows="2" maxlength="800" placeholder="Funny moments first, police chase near the end, more from around 1:35:00…"></textarea></label><label>Must mention at least one phrase<input id="focus-include" placeholder="brand name, product name (comma-separated)"></label><label>Exclude passages mentioning<input id="focus-exclude" placeholder="sponsor, subscribe (comma-separated)"></label>';$('mode').closest('label').parentNode.append(panel);}
  const lang = $('language');
  if($('mode')){const label=document.createElement('label');label.textContent='Moment mix';const select=document.createElement('select');select.id='moment-profile';select.innerHTML='<option value="balanced">Balanced: action + dialogue + story</option><option value="action">Action / high energy</option><option value="dialogue">Dialogue, humour & insights</option>';label.append(select);$('mode').closest('label').after(label);}
  if($('hook')){const duration=document.createElement('label');duration.textContent='Opening heading duration (seconds)';const input=document.createElement('input');input.id='hook-duration';input.type='number';input.min='2';input.max='60';input.value='8';duration.append(input);$('hook').closest('label').after(duration);const backing=document.createElement('label');backing.className='check';backing.innerHTML='<input id="hook-background" type="checkbox" checked> Black backing behind opening heading';duration.after(backing);const improve=document.createElement('button');improve.textContent='Improve opening heading';improve.onclick=async()=>{try{const selected=collectWords();if(!selected?.length)throw Error('Generate or import this clip subtitles first.');improve.disabled=true;status('Writing a grounded heading with the local model…');const result=await request('/hooks/suggest',{text:selected.map(w=>w.text).join(' ')});$('hook').value=result.hook;status('Heading ready. Review the wording, then apply or export.');}catch(error){status(error.message);}finally{improve.disabled=false;}};backing.after(improve);const en=document.createElement('label');en.className='check';en.innerHTML='<input id="hook-enabled" type="checkbox" checked> Show opening heading on the clip';$('hook').closest('label').after(en);const fd=document.createElement('label');fd.className='check';fd.innerHTML='<input id="fade-inout" type="checkbox"> Fade in / out (0.3 s, picture and sound)';en.after(fd);const hs=document.createElement('label');hs.textContent='Heading look';const sel=document.createElement('select');sel.id='hook-style';[['impact2','Impact (better)'],['highlight','Highlighter'],['glass','Glass card'],['outline','Outlined pop'],['split','Two-line split'],['news','Breaking strip'],['gradient','Gradient'],['bubble','Speech bubble'],['impact','Impact (bold pop)'],['neon','Neon glow'],['banner','Banner bar'],['box','Classic box']].forEach(([v,t])=>{const o=document.createElement('option');o.value=v;o.textContent=t;sel.append(o);});sel.value='impact';hs.append(sel);fd.after(hs);const NEWLOOKS=['impact2','highlight','glass','outline','split','news','gradient','bubble'];const syncBacking=()=>{const isNew=NEWLOOKS.includes(sel.value);backing.hidden=isNew;const box=backing.querySelector('input');if(box)box.disabled=isNew;};sel.addEventListener('change',syncBacking);syncBacking();}
  if(lang){
    const panel=document.createElement('details');panel.className='caption-brand';
    const summary=document.createElement('summary');summary.textContent='Custom caption look & saved profiles';panel.append(summary);
    const hint=document.createElement('p');hint.className='muted';hint.textContent='Leave a field blank to use the selected style. Fonts must be installed on this PC; unavailable fonts fall back. Apply or export to see the rendered result.';panel.append(hint);
    const names={caption_font:'Font family',caption_size:'Font size (1080 × 1920 reference)',caption_color:'Text colour (#RRGGBB)',caption_active:'Active word colour (#RRGGBB)',caption_outline:'Outline colour (#RRGGBB)',caption_max_words:'Maximum words per caption'};
    for(const key of BRAND_KEYS){const label=document.createElement('label');label.textContent=names[key];const input=document.createElement('input');input.id='brand-'+key;input.placeholder='Style default';if(['caption_size','caption_max_words'].includes(key)){input.type='number';input.min=key==='caption_size'?'24':'1';input.max=key==='caption_size'?'140':'12';input.step='1';}label.append(input);panel.append(label);}
    const label=document.createElement('label');label.textContent='Saved caption profile';const profiles=document.createElement('select');profiles.id='brand-profiles';label.append(profiles);panel.append(label);
    const name=document.createElement('input');name.placeholder='New profile name';name.setAttribute('aria-label','Caption profile name');panel.append(name);
    const save=document.createElement('button');save.textContent='Save caption profile';panel.append(save);
    const reset=document.createElement('button');reset.textContent='Use style defaults';reset.onclick=()=>{for(const key of BRAND_KEYS)$('brand-'+key).value='';status('Caption appearance reset. Apply or export to update the video.');};panel.append(reset);
    (lang.closest('label')||lang).parentNode.append(panel);
    let stored={};async function refresh(){const data=await request('/brands');stored=data.profiles;profiles.replaceChildren(new Option('Choose a profile',''));for(const key of Object.keys(stored))profiles.add(new Option(key,key));}
    profiles.onchange=()=>{const config=stored[profiles.value];if(config){for(const key of BRAND_KEYS)$('brand-'+key).value=config[key]||'';name.value=profiles.value;status('Caption profile loaded. Apply or export to update the video.');}};
    save.onclick=async()=>{try{const settings={};for(const key of BRAND_KEYS){const value=$('brand-'+key).value;if(value)settings[key]=value;}await request('/brands',{name:name.value,settings});await refresh();profiles.value=name.value;status('Caption profile saved on this computer.');}catch(error){status(error.message);}};
    refresh().catch(error=>status(error.message));
  }
  if (lang && !$('caption-anim')) {
    const anchor = lang.closest('label') || lang;
    const sel = document.createElement('label');
    sel.innerHTML = 'Caption animation<select id="caption-anim"><option value="highlight">Highlight (word by word)</option><option value="pop_in">Pop-in</option>' +
      '<option value="pop_in_line">Pop-in line</option><option value="one_by_one">One by one</option><option value="build_up">Build up</option><option value="full_line">Full line</option></select>';
    anchor.parentNode.insertBefore(sel, anchor.nextSibling);
    const up = document.createElement('label');
    up.className = 'upload'; up.innerHTML = '↑ Import .srt / .ass / .vtt<input id="srt-file" type="file" accept=".srt,.ass,.ssa,.vtt" hidden>';
    sel.parentNode.insertBefore(up, sel.nextSibling);const basis=document.createElement('label');basis.textContent='Imported subtitle timing';const basisSelect=document.createElement('select');basisSelect.id='caption-basis';basisSelect.innerHTML='<option value=clip>Relative to this clip</option><option value=source>Full-source timestamps</option>';basis.append(basisSelect);up.after(basis);
    async function importText(text,name){
      const absolute=$('caption-basis')?.value==='source';const j=await request('/captions/parse',{text,start:absolute?(Number($('start').value)||0):0,end:absolute?Number($('end').value):(Number($('end').value)-Number($('start').value))});
      words=j.words;wordRange=signature();renderWords();$('captions').checked=true;
      status('Imported '+j.words.length+' caption words from '+name+' ('+j.cues+' lines). Within-cue word timings are estimated; review before applying.');
    }
    const paste=document.createElement('details');paste.className='caption-brand';const title=document.createElement('summary');title.textContent='Paste subtitle text';paste.append(title);
    const text=document.createElement('textarea');text.rows=6;text.setAttribute('aria-label','Subtitle file contents');text.placeholder='Paste SRT, ASS or WebVTT contents here';paste.append(text);
    const importButton=document.createElement('button');importButton.textContent='Import pasted subtitles';importButton.onclick=async()=>{try{await importText(text.value,'pasted text');}catch(error){status(error.message);}};paste.append(importButton);basis.after(paste);
    $('srt-file').addEventListener('change', async e => {
      const f = e.target.files[0]; e.target.value = '';
      if (!f) return;
      try {
        await importText(await f.text(),f.name);
      } catch (err) { status(err.message); }
    });
  }

  // ---- facecam finder + "find it automatically for Make clips"
  const row = document.querySelector('.preset-row');
  if (row && !$('find-cam')) {
    const b = document.createElement('button');
    b.className = 'chip'; b.id = 'find-cam'; b.textContent = '🔎 Find my facecam';
    const none = row.querySelector('[data-preset=none]');
    row.insertBefore(b, none || null);
    const lab = document.createElement('label');
    lab.className = 'check'; lab.innerHTML = '<input id="cam-auto" type="checkbox" checked> Find the facecam automatically when I press Make clips';
    row.appendChild(lab);
    b.onclick = async () => {
      if (!id) { $('preset-note').textContent = 'Add a video first (wait for it to finish loading).'; return; }
      b.disabled = true; $('preset-note').textContent = 'Looking for the facecam (a few seconds)…';
      try {
        const r = await request('/facecam/detect', { id });
        if (r.found) {
          rectEdited = true; $('cam-auto').checked=false; rect = { cam: { ...r.cam }, game: { ...r.game } };
          document.querySelectorAll('[data-preset]').forEach(x => x.classList.remove('on'));
          $('preset-note').textContent = 'Facecam found (' + Math.round(r.confidence * 100) + '% sure, ' + r.method + '). Boxes set; fine-tune in "Frame your moment" below if needed.';
          const stack = document.querySelector('[data-layout=stack]'); if (stack) stack.click();
        } else {
          $('preset-note').textContent = 'No facecam found: ' + (r.reason || 'nothing convincing') + '. Pick a position or draw the boxes yourself.';
        }
      } catch (e) { $('preset-note').textContent = e.message; } finally { b.disabled = false; }
    };
  }

  // ---- automatic facecam: when a fresh video is ready, find the streamer's webcam and select it (nothing to click)
  async function autoFindCam() {
    try {
      if (!id || ($('saved-edit') && !$('saved-edit').hidden)) return;
      const auto = $('cam-auto');
      if (!auto || !auto.checked || window.__autoCamFor === id || typeof $('find-cam').onclick !== 'function') return;
      window.__autoCamFor = id;
      await $('find-cam').onclick();
      auto.checked = true;                                     // keep looking automatically for the next video
      const note = $('preset-note') && $('preset-note').textContent;
      if (note && typeof status === 'function') status(note);
    } catch (e) { /* the manual button still works */ }
  }
  if (typeof setSource === 'function' && !window.__camHook) {
    window.__camHook = true;
    const originalSetSource = setSource;
    window.setSource = function () { const r = originalSetSource.apply(this, arguments); setTimeout(autoFindCam, 700); return r; };
  }

  // ---- wrap the app.js helpers
  const baseRequest = window.request;
  window.request = function (path, body) {
    if(body&&(path==='/live/start'||path==='/creators'||/^\/creators\/[^/]+\/layout$/.test(path)))body={...styleFields(),...body};
    if (path === '/make' && body) {
      const extra = { ...styleFields(), cam_auto: !!($('cam-auto') && $('cam-auto').checked), credit_auto: !!$('st-credit-auto').checked };
      body = { ...extra, ...body, moment_profile:$('moment-profile')?.value||'balanced',focus_brief:$('focus-brief')?.value||'',include_phrases:$('focus-include')?.value||'',exclude_phrases:$('focus-exclude')?.value||'' };
      if (window.__aiMoments) { body.moments = window.__aiMoments; window.__aiMoments = null; }
    }
    if (path === '/live/start' && body && window.__liveOpts) body = { ...styleFields(), ...window.__liveOpts(), ...body };
    if (typeof path === 'string' && /^\/live\/[^/]+\/clip-now$/.test(path) && window.__liveOpts) body = { seconds: Number($('lv-len').value) || 38, ...(body || {}) };
    if (path === '/clips/reedit' && body && body.changes) body = { ...body, changes: { ...body.changes, ...styleState() } };
    const p = baseRequest(path, body);
    if (typeof path === 'string' && path.startsWith('/make/')) {
      return p.then(r => {
        if (r && r.facecam && $('preset-note')) {
          $('preset-note').textContent = r.facecam.found ? 'Facecam found automatically (' + Math.round((r.facecam.confidence || 0) * 100) + '% sure) and used for every clip.'
            : (r.facecam.layout_fallback ? 'No facecam found, so the full-frame blur layout was used (no empty box). Draw the facecam box in "Frame your moment" (Advanced → Frame & layout) to use a facecam layout.'
            : 'No facecam found automatically; your selected boxes were used.');
        }
        return r;
      });
    }
    return p;
  };
  const baseExport = window.exportSettings;
  window.exportSettings = function (...a) { return Object.assign(baseExport.apply(this, a), styleFields()); };
  const baseOpen = window.openSavedClip;
  window.openSavedClip = async function (file) {
    await baseOpen(file);
    try { const saved = await baseRequest('/clips/' + file + '/edit'); loadStyleFields(saved.settings); } catch (e) { /* the clip loaded; style fields keep their values */ }
  };


  // ---- live clipping: clip length, hook source, captions switch, chat-hype meter, phone access box
  const liveBox = $('live-box');
  if (liveBox && !$('lv-len')) {
    const opts = document.createElement('div');
    opts.className = 'controls'; opts.id = 'live-opts';
      opts.innerHTML = '<label>Clip length<select id="lv-len"><option value="10">10 s (short)</option><option value="20" selected>20 s (reel)</option><option value="30">30 s (viral)</option><option value="0">Auto (38 s)</option></select></label>' +
        '<label>Automatic clips<select id="lv-every"><option value="0">Chat spikes only</option><option value="2">Also every 2 min</option><option value="5">Also every 5 min</option><option value="10">Also every 10 min</option><option value="15">Also every 15 min</option></select></label>' +
      '<label>Hook text<select id="lv-hook"><option value="ai">AI writes it</option><option value="title">Stream title</option><option value="custom">My own text</option></select></label>' +
      '<label id="lv-hook-wrap" hidden>Your hook<input id="lv-hook-text" type="text" maxlength="70" placeholder="Hook text on top"></label>' +
      '<label class="check"><input id="lv-caps" type="checkbox" checked> Captions on live clips (off = faster)</label>';
    liveBox.parentNode.insertBefore(opts, liveBox);
    $('lv-hook').addEventListener('change', () => { $('lv-hook-wrap').hidden = $('lv-hook').value !== 'custom'; });
    const hype = document.createElement('div');
    hype.className = 'hype';
    hype.innerHTML = '<div class="hype-top"><b>🔥 Chat hype</b><span id="lv-hype-label" class="muted">waiting…</span></div><div class="meter"><i id="lv-hype-bar"></i></div><small class="muted" id="lv-hype-info"></small>';
    liveBox.insertBefore(hype, liveBox.firstChild);
    const phoneBox = document.createElement('div');
    phoneBox.className = 'import-note'; phoneBox.id = 'phone-box'; phoneBox.textContent = 'Phone access: checking…';
    liveBox.parentNode.insertBefore(phoneBox, opts.nextSibling);
    const PRE = { 10: [7, 3], 20: [12, 8], 30: [20, 10], 0: [24, 14] };
    window.__liveOpts = () => {
      const len = Number($('lv-len').value), [before, after] = PRE[len];
        return { before, after, clip_every: Number($('lv-every').value), captions: $('lv-caps').checked, hook_mode: $('lv-hook').value, hook_text: $('lv-hook-text').value.trim() };
    };
    setInterval(async () => {
      if (typeof liveId === 'undefined' || !liveId || document.hidden) return;
      try {
        const s = await baseRequest('/live/' + liveId);
        const h = s.hype || 0;
        $('lv-hype-bar').style.width = h + '%'; $('lv-hype-label').textContent = h + '% · ' + (s.hype_label || '');
        $('lv-hype-info').textContent = (s.msgs30 || 0) + ' comments in the last 30 s (usual ' + s.baseline + ' per 10 s)' + (s.title ? ' · ' + s.title.slice(0, 60) : '');
      } catch (e) { /* the session ended or the app restarted */ }
    }, 2000);
    async function loadPhone() {
      try {
        const p = await baseRequest('/phone/status');
        const toggle = '<label style="display:inline-flex;gap:6px;align-items:center;margin-left:8px;cursor:pointer"><input type="checkbox" id="lan-on"' + (p.enabled ? ' checked' : '') + '> Allow other devices on this Wi-Fi</label>';
        const restart = p.restart_needed ? '<br><b style="color:var(--amber,#ffb020)">Restart Clipynator to apply this.</b> Windows may ask once to allow Python on private networks: choose Allow.' : '';
        if (!p.enabled) {
          phoneBox.innerHTML = '📱 <b>Other devices: off.</b>' + toggle + restart;
        } else {
          const urls = p.urls.length ? p.urls.map(u => '<b>' + u + '</b>').join(' or ') : '(no Wi-Fi address found)';
          phoneBox.innerHTML = '📱 <b>Other devices: on.</b>' + toggle + '<br>On a phone, tablet or laptop on the same Wi-Fi open ' + urls + ' and enter the PIN <b style="color:var(--lime);font-size:18px;letter-spacing:.1em">' + p.pin + '</b> <button class="secondary" id="phone-newpin" style="margin-left:8px;padding:4px 10px">New PIN</button>' +
            '<br><span class="muted">Only people on your Wi-Fi who know the PIN can open it. Keys, passwords and account connections stay on this PC.</span>' + restart;
          $('phone-newpin').onclick = async () => { await baseRequest('/phone/newpin', {}); loadPhone(); };
        }
        $('lan-on').onchange = async e => { await baseRequest('/phone/lan', { on: e.target.checked }); loadPhone(); };
      } catch (e) { phoneBox.textContent = ''; }
    }
    loadPhone();
  }

  // ---- keyboard shortcuts for trimming: I = in point, O = out point, Space = play / pause
  document.addEventListener('keydown', e => {
    const tag = (e.target.tagName || '').toLowerCase();
    if (['input', 'textarea', 'select', 'button'].includes(tag) || e.ctrlKey || e.metaKey || e.altKey) return;
    const vid = $('video');
    if (!vid || !id || $('editor-view').hidden) return;
    const k = e.key.toLowerCase();
    const t = Math.round(vid.currentTime * 100) / 100;
    if (k === 'i') {
      const end = Number($('end').value);
      window.setRange(t, end > t + 1 ? end : Math.min(t + 30, sourceDuration || t + 30));
      status('In point set to ' + t.toFixed(2) + ' s');
    } else if (k === 'o') {
      const start = Number($('start').value);
      if (t > start + .5) { window.setRange(start, t); status('Out point set to ' + t.toFixed(2) + ' s'); } else status('Move the video past the in point first.');
    } else if (k === ' ') { e.preventDefault(); if (vid.paused) vid.play(); else vid.pause(); }
  });
  const endBox = $('end');
  if (endBox && endBox.parentNode && !$('kbd-hint')) {
    const h = document.createElement('div'); h.id = 'kbd-hint'; h.className = 'muted'; h.textContent = 'Shortcuts: I = set start here · O = set end here · Space = play / pause';
    (endBox.closest('.controls') || endBox.parentNode).appendChild(h);
  }

  // ---- AI parts
  let aiInfo = null, aiMoments = [];
  const aiStatus = t => { $('ai-status').textContent = t; };
  async function copyText(text, btn) {
    try { await navigator.clipboard.writeText(text); } catch (e) {
      const ta = document.createElement('textarea'); ta.value = text; document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
    }
    const old = btn.textContent; btn.textContent = 'Copied ✓'; setTimeout(() => { btn.textContent = old; }, 1500);
  }
  if ($('ai-split')) {
    $('ai-split').onclick = async () => {
      const url = $('ai-url').value.trim(); if (!url) { aiStatus('Paste a YouTube link first.'); return; }
      $('ai-split').disabled = true; aiStatus('Reading the video and its captions…'); $('ai-list').replaceChildren();
      try {
        const body = { url, per_part: Number($('ai-per').value) || 3 }; if ($('ai-parts').value) body.parts = Number($('ai-parts').value);
        body.min_len = Number($('minlen') ? $('minlen').value : 30); body.max_len = Number($('length') ? $('length').value : 60);
        aiInfo = await request('/ai/parts', body);
        aiStatus(aiInfo.parts.length + ' parts for “' + aiInfo.title + '”. Paste each prompt into a chatbot (one chat per part works best), then paste all answers below.');
        for (const p of aiInfo.parts) {
          const d = document.createElement('div'); d.className = 'queue-item';
          const t = document.createElement('b'); t.textContent = 'Part ' + p.index + ' · ' + p.label;
          const m = document.createElement('small'); m.textContent = p.lines + ' lines · ' + Math.round(p.chars / 1000) + 'k characters';
          const c = document.createElement('button'); c.className = 'secondary'; c.textContent = 'Copy prompt'; c.onclick = () => copyText(p.prompt, c);
          d.append(t, m, c); $('ai-list').append(d);
        }
      } catch (e) { aiStatus('⚠ ' + e.message); } finally { $('ai-split').disabled = false; }
    };
    $('ai-read').onclick = async () => {
      try {
        const r = await request('/ai/answers', { text: $('ai-answers').value, duration: aiInfo ? aiInfo.duration : null });
        aiMoments = r.moments; $('ai-moments').replaceChildren();
        r.moments.forEach((m, i) => {
          const d = document.createElement('label'); d.className = 'queue-item';
          const cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = true; cb.dataset.i = i;
          const t = document.createElement('b'); t.textContent = m.start_label + ' → ' + m.end_label + ' · ' + (m.title || 'Moment ' + (i + 1));
          d.append(cb, t); $('ai-moments').append(d);
        });
        if (r.rejected.length) { const n = document.createElement('small'); n.textContent = r.rejected.length + ' lines skipped: ' + r.rejected.slice(0, 3).map(x => x.why).join(', '); $('ai-moments').append(n); }
        $('ai-make').disabled = false; aiStatus(r.moments.length + ' moments ready.');
      } catch (e) { aiStatus('⚠ ' + e.message); $('ai-make').disabled = true; }
    };
    $('ai-make').onclick = () => {
      const picked = [...$('ai-moments').querySelectorAll('input[type=checkbox]')].filter(c => c.checked).map(c => aiMoments[Number(c.dataset.i)]);
      if (!picked.length) { aiStatus('Tick at least one moment.'); return; }
      const url = (aiInfo && aiInfo.url) || $('ai-url').value.trim();
      $('url').value = url; window.__aiMoments = picked.map(m => ({ start: m.start, end: m.end, title: m.title, hook: m.hook }));
      aiStatus('Making ' + picked.length + ' clips… watch the progress in step 01 / Make clips.');
      $('make').scrollIntoView({ behavior: 'smooth' }); $('make').click();
    };
  }
})();

// "Half + half" in Create clips: the streamer on the top half and the game on the bottom half of a 3:4 frame (stack, face size 50 %)
(function () {
  const btn = document.getElementById('half-half');
  if (!btn) return;
  btn.addEventListener('click', () => {
    const aspect = document.getElementById('aspect'), top = document.getElementById('top');
    if (aspect) { aspect.value = 'threefour'; aspect.dispatchEvent(new Event('change', { bubbles: true })); }
    if (top) { top.value = '50'; top.dispatchEvent(new Event('input', { bubbles: true })); top.dispatchEvent(new Event('change', { bubbles: true })); }
    const stack = document.querySelector('[data-layout=stack]');
    if (stack) stack.click();
    const note = document.getElementById('preset-note');
    if (note) note.textContent = 'Half + half: streamer on top, game below, 3:4. Draw both boxes in "Frame your moment" below if they need fixing.';
  });
})();
