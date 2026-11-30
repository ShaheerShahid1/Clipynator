// A saved style per creator (Creators page): framing, facecam boxes, caption look, hook, background.
//  - "Edit style" on a creator puts their style on the Create clips screen with a banner; change anything there, then Save.
//  - Paste a video from a saved creator on Create clips and their style is put on the screen by itself (change it freely for
//    that video; the creator's style only changes when you press Save on the banner).
//  - Live clipping of that creator always uses the saved style.
// Uses app.js globals (rect, layout, style, setLayout, creatorOpts, request) and extras.js (loadStyleFields, styleFields).
(function () {
  const $ = id => document.getElementById(id);
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const LAYOUTS = { stack: 'Facecam on top', blur: 'Blurred full frame', split: 'Split', full: 'Full frame', pip: 'Picture in picture' };
  const cap = s => String(s || '').replace(/[_-]/g, ' ').replace(/^./, c => c.toUpperCase());
  let editing = null, matched = null, before = null, lastUrl = '';

  window.creatorStyleText = o => {
    if (!o || !(o.layout || o.caption_style)) return 'Style: not set yet. Press Edit style to choose framing and captions.';
    const bits = [LAYOUTS[o.layout] || cap(o.layout || 'auto framing')];
    if (o.cam && o.cam_auto === false) bits.push('facecam box set');
    if (o.caption_style) bits.push(cap(o.caption_style) + ' captions');
    if (o.caption_font) bits.push(o.caption_font);
    if (o.hook_enabled === false) bits.push('no hook'); else if (o.hook_style) bits.push(((window.HeadDraw && HeadDraw.lookName(o.hook_style)) || cap(o.hook_style)) + ' hook');
    if (o.hype === true) bits.push('Hype edit (' + cap(o.hype_level || 'medium') + ')');
    if (o.bg_mode) bits.push(cap(o.bg_mode) + ' background');
    if (o.frame_style && o.frame_style !== 'none') bits.push(cap(o.frame_style) + ' frame');
    if (o.aspect && o.aspect !== 'vertical') bits.push(cap(o.aspect));
    return 'Style: ' + bits.join(' · ');
  };

  function snapshot() {
    return { ...(window.styleFields ? styleFields() : {}), ...creatorOpts() };
  }

  // put a saved style on the Create clips screen
  function apply(o) {
    o = o || {};
    try {
      if (o.aspect) $('aspect').value = o.aspect;
      if (o.resolution) $('resolution').value = o.resolution;
      if (o.fps != null) $('fps').value = o.fps;
      if (typeof o.top === 'number') { $('top').value = Math.round(o.top * 100); if ($('edit-top')) $('edit-top').value = $('top').value; }
      if (o.cam && o.game) {
        rect = { cam: { ...o.cam }, game: { ...o.game } };
        const auto = o.cam_auto !== false;
        rectEdited = !auto;
        if ($('cam-auto')) $('cam-auto').checked = auto;
      }
      if (o.layout) { layoutClicked = true; setLayout(o.layout); }
      if (o.caption_style) {
        style = o.caption_style;
        document.querySelectorAll('[data-style]').forEach(b => b.classList.toggle('active', b.dataset.style === style));
      }
      if (o.language != null && $('language')) $('language').value = o.language || 'auto';
      if (window.loadStyleFields) loadStyleFields(o);
      if (typeof captionPreview === 'function') captionPreview();
    } catch (e) { console.warn('creator style', e); }
  }
  window.applyCreatorStyle = apply;

  function banner(html) {
    let b = $('creator-style-banner');
    if (!b) {
      b = document.createElement('div');
      b.id = 'creator-style-banner';
      b.className = 'creator-banner';
      const host = $('editor-view');
      host.insertBefore(b, host.firstChild);
      b.addEventListener('click', e => { const x = e.target.closest('[data-cs]'); if (x) action(x.dataset.cs); });
    }
    b.hidden = !html;
    b.innerHTML = html || '';
  }

  async function action(a) {
    const note = t => { const n = $('cs-note'); if (n) n.textContent = t; };
    try {
      if (a === 'save' && editing) {
        await request('/creators/' + editing.id + '/layout', creatorOpts());
        note('✓ Saved. ' + editing.name + "'s live clips and pasted videos use this style from now on.");
      } else if (a === 'done') {
        editing = null; banner('');
        document.querySelector('[data-view=people]')?.click();
      } else if (a === 'undo' && before) {
        apply(before); matched = null; before = null; banner('');
      } else if (a === 'save-matched' && matched) {
        await request('/creators/' + matched.id + '/layout', creatorOpts());
        note('✓ Saved as ' + matched.name + "'s style.");
      }
    } catch (e) { note('✗ ' + e.message); }
  }

  // Edit style: open their newest clip in the Clip editor (their real stream in the preview); with no clips yet, Create clips
  window.editCreatorStyle = async c => {
    try {
      const r = await request('/creators/' + c.id + '/latest-clip');
      if (r.file && window.openInEditor) { window.openInEditor(r.file); return; }
    } catch (e) { /* fall back to Create clips */ }
    editing = { id: c.id, name: c.display_name || c.name }; c = { ...c, name: c.display_name || c.name }; matched = null;
    document.querySelector('[data-view=editor]')?.click();
    if (c.opts) apply(c.opts);
    banner('<b>✏ Editing ' + esc(c.name) + "'s style</b><span>Pick the layout, draw the facecam box, choose captions and the hook below." +
      (typeof id !== 'undefined' && id ? '' : ' No clips from them yet: paste one of their videos to see their stream while you set the facecam.') + '</span>' +
      '<div class="kd-row"><button type="button" class="primary" data-cs="save">Save to ' + esc(c.name) + '</button>' +
      '<button type="button" class="mini-btn" data-cs="done">Done</button><span class="muted" id="cs-note"></span></div>');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  // a pasted video from a saved creator: use their style
  async function check(url) {
    url = (url || '').trim();
    if (!/^https?:\/\//.test(url) || url === lastUrl) return;
    lastUrl = url;
    let r;
    try { r = await request('/creators/match?url=' + encodeURIComponent(url)); } catch (e) { return; }
    if (!r || !r.creator || url !== lastUrl) return;
    if (editing && editing.id === r.creator.id) return;          // already editing this creator's style
    before = before || snapshot();
    matched = r.creator;
    apply(r.opts);
    banner('<b>🎨 Using ' + esc(r.creator.name) + "'s saved style</b><span>Change anything for this video; their saved style stays as it is unless you save.</span>" +
      '<div class="kd-row"><button type="button" class="mini-btn" data-cs="undo">Don\'t use it</button>' +
      '<button type="button" class="mt-link" data-cs="save-matched">Save my changes to ' + esc(r.creator.name) + '</button><span class="muted" id="cs-note"></span></div>');
  }
  ['url', 'link'].forEach(k => {
    const el = $(k);
    if (!el) return;
    el.addEventListener('change', () => check(el.value));
    el.addEventListener('paste', () => setTimeout(() => check(el.value), 50));
  });
})();
