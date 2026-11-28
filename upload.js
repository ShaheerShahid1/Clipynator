// Upload a clip to YouTube from My clips or the Clip editor: the AI writes the title, description and tags (autopost.py), you edit
// them, then either upload straight away or send the clip to the Discord review channel. TikTok needs its own developer app first.
(function () {
  const $ = id => document.getElementById(id);
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  async function api(path, body) {
    const r = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.detail || 'Request failed');
    return j;
  }

  function dialog() {
    let d = $('upload-dialog');
    if (d) return d;
    d = document.createElement('dialog');
    d.id = 'upload-dialog';
    d.className = 'key-dialog upload-dialog';
    document.body.append(d);
    d.addEventListener('click', e => {
      const b = e.target.closest('[data-up]');
      if (b) action(b.dataset.up);
      else if (e.target === d) d.close();
    });
    return d;
  }

  async function open(clip) {
    if (!clip) return;
    const d = dialog();
    d.dataset.clip = clip;
    d.innerHTML = '<div class="kd-head"><b>Upload clip</b><button type="button" class="mt-link" data-up="close">✕</button></div>' +
      '<div class="up-platforms"><button type="button" class="on" disabled>▶ YouTube Shorts</button>' +
      '<button type="button" disabled title="TikTok needs its own developer app and approval first">TikTok · set up later</button></div>' +
      '<p class="muted" id="up-status">Checking YouTube…</p>' +
      '<label class="up-field">Title<input id="up-title" maxlength="100" placeholder="Writing with AI…"></label>' +
      '<label class="up-field">Description<textarea id="up-desc" rows="8" placeholder="Writing with AI…"></textarea></label>' +
      '<label class="up-field">Tags <small class="muted">(comma separated)</small><input id="up-tags" placeholder="Writing with AI…"></label>' +
      '<div class="kd-row"><label>Visibility <select id="up-priv"><option value="public">Public</option><option value="unlisted">Unlisted</option><option value="private">Private</option></select></label>' +
      '<button type="button" class="mt-link" data-up="rewrite">✨ Rewrite with AI</button></div>' +
      '<div class="kd-row"><button type="button" class="primary" data-up="upload" disabled>Upload to YouTube</button>' +
      '<button type="button" class="mini-btn" data-up="review">Send to Discord for review</button></div>' +
      '<p class="muted" id="up-note"></p>';
    if (!d.open) d.showModal();
    status();
    draft();
  }

  async function status() {
    try {
      const s = await api('/autopost/status');
      const y = s.youtube;
      $('up-status').innerHTML = y.connected
        ? '● Connected to YouTube · ' + s.today + ' of ' + s.settings.daily_cap + ' uploads used today'
        : '● YouTube is not connected yet. Open <b>Settings → Auto-publish</b> to connect it.';
      $('up-status').style.color = y.connected ? 'var(--ok)' : 'var(--warn)';
      $('up-priv').value = s.settings.privacy;
      $('upload-dialog').dataset.connected = y.connected ? '1' : '';
      ready();
    } catch (e) { $('up-status').textContent = e.message; }
  }

  async function draft() {
    const d = $('upload-dialog'), note = $('up-note');
    note.textContent = 'The AI is writing the title, description and tags…';
    d.dataset.drafting = '1'; ready();
    try {
      const m = await api('/autopost/draft', { clip: d.dataset.clip });
      $('up-title').value = m.title; $('up-desc').value = m.description; $('up-tags').value = m.tags.join(', ');
      note.textContent = 'Check it, change anything you like, then upload.';
    } catch (e) { note.textContent = '✗ ' + e.message; }
    d.dataset.drafting = ''; ready();
  }

  function ready() {
    const d = $('upload-dialog'), b = d && d.querySelector('[data-up="upload"]');
    if (b) b.disabled = !d.dataset.connected || !!d.dataset.drafting || !!d.dataset.busy;
  }

  async function action(a) {
    const d = $('upload-dialog'), note = $('up-note');
    if (a === 'close') { d.close(); return; }
    if (a === 'rewrite') { draft(); return; }
    const body = { clip: d.dataset.clip, title: $('up-title').value, description: $('up-desc').value, tags: $('up-tags').value, privacy: $('up-priv').value };
    if (!body.title.trim()) { note.textContent = 'Give it a title first.'; return; }
    d.dataset.busy = '1'; ready();
    try {
      if (a === 'upload') {      // runs in the background (tasks.js tray): close this and keep working
        const { job } = await api('/autopost/upload', body);
        window.trackTask({ url: '/autopost/job/' + job, label: 'Uploading · ' + body.title.slice(0, 40), files: [body.clip],
          onDone: () => { if (typeof refreshLibrary === 'function') refreshLibrary().catch(() => {}); } });
        note.textContent = '⏳ Uploading in the background. You can close this; progress and the link appear in the corner.';
      } else if (a === 'review') {
        note.textContent = 'Sending to Discord…';
        await api('/autopost/review', body);
        note.textContent = '✅ Sent to #clip-review. Tap Publish there when you are happy with it.';
      }
    } catch (e) { note.textContent = '✗ ' + e.message; }
    d.dataset.busy = ''; ready();
  }

  // a button for each clip card (app.js) and one in the Clip editor's title bar
  window.uploadButton = clip => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'upload-btn'; b.textContent = 'Upload ↑';
    b.onclick = () => open(clip);
    return b;
  };
  window.openUpload = open;
  function editorButton() {
    const head = document.querySelector('#clip-editor-view h2, #clip-editor-view .ed-title');
    if (!head || $('ed-upload')) return;
    const b = window.uploadButton('');
    b.id = 'ed-upload';
    b.onclick = () => open(window.editorClip);
    head.after(b);
  }
  new MutationObserver(editorButton).observe(document.body, { childList: true, subtree: true });
})();
