// Upload a clip to YouTube from My clips or the Clip editor: the AI writes the title, description and tags (autopost.py), you edit
// them, then either upload straight away or send the clip to the Discord review channel. TikTok: the share kit gives a caption and a
// QR code that puts the clip on your phone (home Wi-Fi); you post it in the TikTok app, then press "I posted it on TikTok".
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
      if (b) action(b.dataset.up, b);
      else if (e.target === d) d.close();
    });
    return d;
  }

  async function open(clip) {
    if (!clip) return;
    const d = dialog();
    d.dataset.clip = clip;
    d.innerHTML = '<div class="kd-head"><b>Upload clip</b><button type="button" class="mt-link" data-up="close">✕</button></div>' +
      '<div class="up-platforms"><button type="button" class="on" data-up="tab-yt">▶ YouTube Shorts</button>' +
      '<button type="button" data-up="tab-tt">♪ TikTok</button></div>' +
      '<div id="up-yt">' +
      '<p class="muted" id="up-status">Checking YouTube…</p>' +
      '<div class="up-chan" id="up-chan" role="group" aria-label="YouTube channel" hidden></div>' +
      '<div class="up-camp" id="up-camp" hidden></div>' +
      '<label class="up-field">Title<input id="up-title" maxlength="100" placeholder="Writing with AI…"></label>' +
      '<label class="up-field">Description<textarea id="up-desc" rows="8" placeholder="Writing with AI…"></textarea></label>' +
      '<label class="up-field">Tags <small class="muted">(comma separated)</small><input id="up-tags" placeholder="Writing with AI…"></label>' +
      '<div class="kd-row"><label>Visibility <select id="up-priv"><option value="public">Public</option><option value="unlisted">Unlisted</option><option value="private">Private</option></select></label>' +
      '<button type="button" class="mt-link" data-up="rewrite">✨ Rewrite with AI</button></div>' +
      '<div class="kd-row"><button type="button" class="primary" data-up="upload" disabled>Upload to YouTube</button>' +
      '<button type="button" class="mini-btn" data-up="review">Send to Discord for review</button></div>' +
      '<p class="muted" id="up-note"></p></div>' +
      '<div id="up-tt" hidden>' +
      '<div class="up-camp" id="tt-camp" hidden></div>' +
      '<label class="up-field">Caption<textarea id="tt-cap" rows="4" placeholder="Writing with AI…"></textarea></label>' +
      '<div class="kd-row"><button type="button" class="mini-btn" data-up="tt-copy">📋 Copy caption</button>' +
      '<button type="button" class="mt-link" data-up="tt-rewrite">✨ Rewrite</button>' +
      '<a class="mt-link" id="tt-save" download>↓ Save MP4 here</a></div>' +
      '<div class="tt-send" id="tt-send"><p class="muted">Checking TikTok…</p></div>' +
      '<details class="tt-more" id="tt-more"><summary>Or get it on your phone with a QR code (home Wi-Fi)</summary>' +
      '<div class="tt-kit"><div class="tt-qr" id="tt-qr"><span class="muted">Making a phone link…</span></div></div>' +
      '<p class="muted small" id="tt-link"></p></details>' +
      '<label class="up-field">TikTok link <small class="muted">(optional, makes the badge clickable)</small>' +
      '<input id="tt-url" placeholder="https://www.tiktok.com/@you/video/…"></label>' +
      '<div class="kd-row"><button type="button" class="primary" data-up="tt-posted">✓ I posted it on TikTok</button></div>' +
      '<p class="muted" id="tt-note"></p></div>';
    d.dataset.tt = '';
    d.dataset.channel = ''; d._channels = [];      // each upload starts on the default channel
    if (!d.open) d.showModal();
    status();
    draft();
  }

  async function status() {
    try {
      const s = await api('/autopost/status');
      const y = s.youtube, d = $('upload-dialog');
      d._status = { today: s.today, cap: s.settings.daily_cap, connected: y.connected, apps: !!y.several_apps };
      $('up-status').style.color = y.connected ? 'var(--ok)' : 'var(--warn)';
      $('up-priv').value = s.settings.privacy;
      d.dataset.connected = y.connected ? '1' : '';
      channels(y.channels || []);
      ready();
    } catch (e) { $('up-status').textContent = e.message; }
  }

  // 2+ YouTube channels connected: chips to pick where this upload goes (the default one is picked first)
  function channels(list) {
    const d = $('upload-dialog'), box = $('up-chan');
    d._channels = list;
    statusLine();
    if (list.length < 2) { box.hidden = true; box.innerHTML = ''; d.dataset.channel = ''; return; }
    if (!list.some(c => c.id === d.dataset.channel)) d.dataset.channel = (list.find(c => c.default) || list[0]).id;
    box.hidden = false;
    box.innerHTML = '<span>Upload to</span>' + list.map(c => {
      const on = c.id === d.dataset.channel;
      return '<button type="button" data-up="chan" data-id="' + esc(c.id) + '" aria-pressed="' + on + '"' + (on ? ' class="on"' : '') +
        (c.sign_in ? ' title="Sign this channel in again in Settings → Accounts"' : '') + '>▶ ' + esc(c.name) + (c.sign_in ? ' · sign in again' : '') + '</button>';
    }).join('');
    statusLine();
  }
  // the daily limit counts per Google app: with channels on their own apps, show the picked channel's count
  function statusLine() {
    const d = $('upload-dialog'), s = d._status; if (!s) return;
    const c = (d._channels || []).find(x => x.id === d.dataset.channel);
    const today = s.apps && c && c.today != null ? c.today : s.today;
    $('up-status').innerHTML = !s.connected ? '● YouTube is not connected yet. Open <b>Settings → Accounts</b> to connect it.'
      : c && c.sign_in ? '● ' + esc(c.name) + (c.expired ? '\'s sign-in expired.' : ' now uses a different Google app.') + ' Sign it in again in <b>Settings → Accounts</b>.'
      : '● Connected to YouTube · ' + today + ' uploaded today' + (s.apps && c ? ' on ' + (c.own_app ? esc(c.name) + '\'s own Google app' : 'the main Google app') : '') + ' (daily limit ' + s.cap + ')';
    $('up-status').style.color = s.connected && !(c && c.sign_in) ? 'var(--ok)' : 'var(--warn)';
  }
  const channelName = () => { const d = $('upload-dialog'), c = (d._channels || []).find(x => x.id === d.dataset.channel); return c ? c.name : ''; };

  async function draft() {
    const d = $('upload-dialog'), note = $('up-note');
    note.textContent = 'The AI is writing the title, description and tags…';
    d.dataset.drafting = '1'; ready();
    try {
      const m = await api('/autopost/draft', { clip: d.dataset.clip });
      $('up-title').value = m.title; $('up-desc').value = m.description; $('up-tags').value = m.tags.join(', ');
      campaign($('up-camp'), m.campaign, m.creator, 'youtube');
      note.textContent = 'Check it, change anything you like, then upload.';
    } catch (e) { note.textContent = '✗ ' + e.message; }
    d.dataset.drafting = ''; ready();
  }

  async function tiktok(caption) {
    const d = $('upload-dialog'), note = $('tt-note');
    $('tt-save').href = '/media/' + d.dataset.clip;
    $('tt-save').download = 'clipynator-' + d.dataset.clip + '.mp4';
    if (!caption) $('tt-cap').value = '';
    note.textContent = caption ? 'Updating the phone page…' : 'The AI is writing the caption…';
    try {
      const clip = d.dataset.clip;
      const k = await api('/autopost/tiktok', { clip, caption: caption || '' });
      if (d.dataset.clip !== clip) return;           // the dialog moved on to another clip meanwhile
      $('tt-cap').value = $('tt-cap').dataset.sent = k.caption;
      if (k.campaign) { const tb = $('tt-camp'); campaign(tb, k.campaign, k.creator, 'tiktok'); const c = tb.querySelector('.up-camp-confirm'); if (c) c.remove(); }
      if (k.qr) {
        $('tt-qr').innerHTML = k.qr;
        $('tt-link').innerHTML = 'Phone link (home Wi-Fi, 30 minutes): <code>' + esc(k.url) + '</code>';
      } else {
        $('tt-qr').innerHTML = '<span class="muted">No phone link: ' + esc(k.link_error || 'not on a network') + '. Use “Save MP4 here” instead.</span>';
      }
      note.textContent = k.posted ? 'Already marked as posted on TikTok. You can mark it again if you posted it twice.' : '';
      $('tt-more').open = !k.connected;
      $('tt-send').innerHTML = '<div class="kd-row"><button type="button" class="primary" data-up="tt-pc">🖥 Post from this PC</button></div>' +
        '<p class="muted">Copies the caption, opens TikTok\'s upload page and shows the clip in a folder: drag it in, paste the caption (Ctrl+V), Post.</p>' +
        (k.connected
        ? '<div class="kd-row"><button type="button" class="primary" data-up="tt-draft"' + (k.draft ? ' disabled' : '') + '>📲 Send to TikTok drafts</button></div>' +
          '<p class="muted">' + (k.draft ? 'Already waiting in your TikTok inbox: tap the TikTok notification on your phone.'
            : 'One tap: the clip lands in your TikTok inbox. On your phone tap the notification, paste the caption (also sent to your Discord DMs), post. It is marked posted by itself.') + '</p>'
        : '<p class="muted small">Want it on your phone instead? Connect TikTok in <b>Settings → Auto-publish</b> for one-tap drafts, or use the QR code below.</p>');
      $('tt-more').open = false;
    } catch (e) { note.textContent = '✗ ' + e.message; }
  }

  function tab(which) {
    const d = $('upload-dialog');
    $('up-yt').hidden = which !== 'yt';
    $('up-tt').hidden = which !== 'tt';
    d.querySelectorAll('.up-platforms button').forEach(b => b.classList.toggle('on', b.dataset.up === 'tab-' + which));
    if (which === 'tt' && !d.dataset.tt) { d.dataset.tt = '1'; tiktok(); }
  }

  async function ttAction(a) {
    const d = $('upload-dialog'), note = $('tt-note');
    if (a === 'tt-copy') {
      const cap = $('tt-cap');
      try { await navigator.clipboard.writeText(cap.value); } catch (_) { cap.select(); document.execCommand('copy'); }
      note.textContent = '✓ Caption copied.';
      if (cap.value !== cap.dataset.sent) { cap.dataset.sent = cap.value; tiktok(cap.value); }      // phone page gets your edits too
    } else if (a === 'tt-rewrite') {
      tiktok();
    } else if (a === 'tt-pc') {
      // clipboard and the new tab first, while the click still counts as yours (browsers block both after a wait)
      const cap = $('tt-cap').value;
      let copied = true;
      try { await navigator.clipboard.writeText(cap); } catch (_) { $('tt-cap').select(); copied = document.execCommand('copy'); }
      window.open('https://www.tiktok.com/tiktokstudio/upload', '_blank', 'noopener');
      note.textContent = 'Saving the clip…';
      try {
        const r = await api('/autopost/tiktok-pc', { clip: d.dataset.clip });
        note.innerHTML = (copied ? '✓ Caption copied. ' : '') + '✓ TikTok opened. ✓ Clip saved: <code>' + esc(r.path) + '</code><br>' +
          'Drag the clip from the folder into TikTok, click the description, Ctrl+V, Post. Then press “I posted it on TikTok”.';
      } catch (e) { note.textContent = '✗ ' + e.message; }
    } else if (a === 'tt-draft') {
      const b = d.querySelector('[data-up="tt-draft"]'); if (b) b.disabled = true;
      try {
        const { job } = await api('/autopost/tiktok-draft', { clip: d.dataset.clip });
        window.trackTask({ url: '/autopost/job/' + job, label: 'TikTok draft · ' + ($('tt-cap').value.split('\n')[0] || '').slice(0, 40), files: [d.dataset.clip],
          onDone: () => { if (typeof refreshLibrary === 'function') refreshLibrary().catch(() => {}); } });
        note.textContent = '⏳ Sending to your TikTok inbox in the background. You can close this.';
      } catch (e) { note.textContent = '✗ ' + e.message; if (b) b.disabled = false; }
    } else if (a === 'tt-posted') {
      note.textContent = 'Saving…';
      try {
        await api('/autopost/tiktok-posted', { clip: d.dataset.clip, url: $('tt-url').value });
        note.textContent = '✅ Marked as posted on TikTok: badge added in My clips and a line in #uploaded.';
        if (typeof refreshLibrary === 'function') refreshLibrary().catch(() => {});
      } catch (e) { note.textContent = '✗ ' + e.message; }
    }
  }

  // campaign rules of this clip's creator: what was applied, and the checklist to confirm before posting
  function campaign(box, r, who, platform) {
    const d = $('upload-dialog');
    if (!box) return;
    if (!r) { box.hidden = true; box.innerHTML = ''; d.dataset.camp = ''; ready(); return; }
    const tag = (r.tags || {})[platform];
    box.hidden = false; d.dataset.camp = '1';
    box.innerHTML = '<b>📋 Campaign: ' + esc(r.title) + '</b>' +
      (tag && r.tag_first_line !== false ? '<p class="up-camp-ok">✓ ' + esc(tag) + ' is on the first line (an upload without it is refused)</p>' : '') +
      (r.content ? '<p class="muted">Content allowed: ' + esc(r.content) + '</p>' : '') +
      '<details' + ((r.donts || []).length ? '' : ' hidden') + '><summary>Check the rules (' + ((r.dos || []).length + (r.donts || []).length) + ')</summary><ul>' +
      (r.dos || []).map(x => '<li class="do">✅ ' + esc(x) + '</li>').join('') + (r.donts || []).map(x => '<li class="dont">⛔ ' + esc(x) + '</li>').join('') + '</ul></details>' +
      '<label class="up-camp-confirm"><input type="checkbox" data-camp-ok> I checked this clip against the campaign rules</label>';
    box.querySelector('[data-camp-ok]').onchange = ready;
  }

  function ready() {
    const d = $('upload-dialog'), b = d && d.querySelector('[data-up="upload"]');
    const campOk = !d.dataset.camp || !!(d.querySelector('#up-camp [data-camp-ok]') || {}).checked;
    if (b) b.disabled = !d.dataset.connected || !!d.dataset.drafting || !!d.dataset.busy || !campOk;
    const rv = d && d.querySelector('[data-up="review"]'); if (rv) rv.disabled = !campOk;
  }

  async function action(a, el) {
    const d = $('upload-dialog'), note = $('up-note');
    if (a === 'close') { d.close(); return; }
    if (a === 'chan') { d.dataset.channel = el.dataset.id; channels(d._channels || []); note.textContent = '✓ This upload goes to ' + channelName() + '.'; return; }
    if (a === 'rewrite') { draft(); return; }
    if (a === 'tab-yt' || a === 'tab-tt') { tab(a.slice(4)); return; }
    if (a.startsWith('tt-')) { ttAction(a); return; }
    const body = { clip: d.dataset.clip, title: $('up-title').value, description: $('up-desc').value, tags: $('up-tags').value, privacy: $('up-priv').value,
      channel: d.dataset.channel || undefined };
    const where = channelName();
    if (!body.title.trim()) { note.textContent = 'Give it a title first.'; return; }
    d.dataset.busy = '1'; ready();
    try {
      if (a === 'upload') {      // runs in the background (tasks.js tray): close this and keep working
        const { job } = await api('/autopost/upload', body);
        window.trackTask({ url: '/autopost/job/' + job, label: 'Uploading' + (where ? ' to ' + where.slice(0, 24) : '') + ' · ' + body.title.slice(0, 40), files: [body.clip],
          onDone: () => { if (typeof refreshLibrary === 'function') refreshLibrary().catch(() => {}); } });
        note.textContent = '⏳ Uploading' + (where ? ' to ' + where : '') + ' in the background. You can close this; progress and the link appear in the corner.';
      } else if (a === 'review') {
        note.textContent = 'Sending to Discord…';
        await api('/autopost/review', body);
        note.textContent = '✅ Sent to #clip-review' + (where ? ' (for ' + where + ')' : '') + '. Tap Publish there when you are happy with it.';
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
  window.openUpload = (clip, platform) => { open(clip); if (platform === 'tiktok') tab('tt'); };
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
