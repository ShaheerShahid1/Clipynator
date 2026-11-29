// Creators section (sidebar): one profile per creator: the name to use in titles and descriptions, other names they go by,
// their social links (added under every YouTube description, their TikTok @handle in TikTok captions) and their saved style.
// Auto-clipping lives here too (the old Auto-clip page is folded in): live status, the auto-clip switch, clip interval,
// Check now and the live clips view. Status refreshes every 15 s while this page is open.
// Layout: a grid of compact cards; "Edit profile" opens the form inside that one card.
(function () {
  const $ = id => document.getElementById(id);
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  // key, label, placeholder, brand colour, short icon text
  const LINKS = [['youtube', 'YouTube', 'youtube.com/@name', '#ff3b3b', '▶'], ['twitch', 'Twitch', 'twitch.tv/name', '#9b5cff', 'TV'],
    ['kick', 'Kick', 'kick.com/name', '#53fc18', 'K'], ['tiktok', 'TikTok', '@handle', '#25f4ee', '♪'],
    ['instagram', 'Instagram', '@handle', '#e1306c', '◎'], ['x', 'X', '@handle', '#e7e9ea', '𝕏'],
    ['discord', 'Discord', 'discord.gg/invite', '#5865f2', '💬'], ['website', 'Website', 'https://…', '#9aa2b1', '🌐']];
  const PLATFORM = { twitch: ['Twitch', '#9b5cff'], youtube: ['YouTube', '#ff3b3b'] };
  let creators = [], open = null;

  function nav() {
    if (document.querySelector('[data-view=people]')) return;
    const auto = document.querySelector('[data-view=creators]');
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'nav'; b.dataset.view = 'people';
    b.innerHTML = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3.2"/><path d="M3 19c.8-3.3 3.2-5 6-5s5.2 1.7 6 5"/><circle cx="17" cy="9" r="2.4"/><path d="M15.5 14.2c2.4.1 4.3 1.6 5 4.8"/></svg>Creators';
    auto.before(b);
    auto.hidden = true; auto.style.setProperty("display", "none", "important");            // Auto-clip is part of this page now (its code keeps running: it attaches live sessions)
    const s = document.createElement('section');
    s.id = 'people-view'; s.hidden = true;
    $('creators-view').before(s);
    // same switching as the other views (app.js only knows its own four)
    b.addEventListener('click', () => {
      document.querySelectorAll('[data-view]').forEach(n => n.classList.toggle('active', n === b));
      ['editor', 'library', 'youtube', 'creators'].forEach(k => { const v = $(k + '-view'); if (v) v.hidden = true; });
      s.hidden = false;
      render();
    });
    document.addEventListener('click', e => { const n = e.target.closest('.nav'); if (n && n !== b) { s.hidden = true; b.classList.remove('active'); } }, true);      // any other page, the Editor too (Edit style opens it)
  }

  const linksOf = c => ({ [c.platform]: c.url, ...(c.links || {}) });
  const shortUrl = u => String(u || '').replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '');

  async function render() {
    const s = $('people-view');
    try { creators = (await request('/creators')).creators; } catch (e) { s.textContent = e.message; return; }
    s.innerHTML = '<div class="pp-page">' +
      '<header class="pp-top"><div><h1>Creators</h1><p class="muted">Their name goes in titles and descriptions, their links under every YouTube description, ' +
      'their @handle in TikTok captions, and their style on every clip of theirs.</p></div>' +
      '<form class="pp-add" id="pp-add"><input id="pp-url" placeholder="twitch.tv/name, youtube.com/@name or a Twitch name" aria-label="Creator channel">' +
      '<button type="submit" class="primary">+ Add creator</button></form></header>' +
      '<p class="muted pp-note" id="pp-note"></p>' +
      (creators.length ? '<div class="pp-grid-cards">' + creators.map(card).join('') + '</div>'
        : '<div class="pp-empty"><b>No creators yet</b><span class="muted">Add the streamers you clip most. Clips of their videos get their name, links and style automatically.</span></div>') +
      '</div>';
    $('pp-add').onsubmit = e => { e.preventDefault(); action('add', e.target); };
    pollLive();
  }

  function chips(c) {
    const l = linksOf(c);
    const have = LINKS.filter(([k]) => l[k]);
    return have.map(([k, label, , colour, icon]) => '<a class="pp-chip" href="' + esc(l[k]) + '" target="_blank" rel="noopener" title="' + esc(label + ': ' + shortUrl(l[k])) + '" style="--c:' + colour + '">' +
      '<i>' + icon + '</i>' + label + '</a>').join('') +
      (have.length <= 1 ? '<button type="button" class="pp-chip pp-chip-add" data-pp="edit">+ Add links</button>' : '');
  }

  function card(c) {
    const name = c.display_name || c.name, [plat, pc] = PLATFORM[c.platform] || [c.platform, '#9aa2b1'];
    const style = window.creatorStyleText ? creatorStyleText(c.opts).replace(/^Style: /, '') : '';
    const isOpen = open === c.id;
    return '<article class="pp-card' + (isOpen ? ' open' : '') + '" data-id="' + esc(c.id) + '">' +
      '<div class="pp-head"><span class="pp-avatar" style="--c:' + pc + '">' + esc(name.slice(0, 1).toUpperCase()) + '</span>' +
      '<div class="pp-who"><b>' + esc(name) + '</b><span class="muted">' + esc(shortUrl(c.url)) + (c.display_name && c.display_name !== c.name ? ' · ' + esc(c.name) : '') + '</span></div>' +
      '<span class="pp-plat" style="--c:' + pc + '">' + esc(plat) + '</span></div>' +
      '<div class="pp-live">' + liveBadge(c) + '</div>' +
      '<div class="pp-auto"><label class="pp-switch"><input type="checkbox" data-pp-auto' + (c.auto ? ' checked' : '') + '><span></span>Auto-clip when live</label>' +
      '<select data-pp-every aria-label="Clip interval"' + (c.auto ? '' : ' disabled') + '>' + EVERY.map(([v, t]) => '<option value="' + v + '"' + (Number((c.opts || {}).clip_every || 0) === v ? ' selected' : '') + '>' + t + '</option>').join('') + '</select>' +
      (c.session ? '<button type="button" class="mini-btn primary" data-pp="watch">▶ Watch live clips</button>' : '<button type="button" class="mini-btn" data-pp="check">↻ Check now</button>') + '</div>' +
      (c.session ? '<div class="pp-livebox" data-live="' + esc(c.session) + '">' + (liveCache[c.session] || '<span class="muted small">Loading live stats…</span>') + '</div>' : '') +
      '<div class="pp-stats"><span><b>' + (c.clips || 0) + '</b> clips</span>' +
      ((c.aliases || []).length ? '<span>aka ' + esc(c.aliases.join(', ')) + '</span>' : '') + '</div>' +
      '<div class="pp-chips">' + chips(c) + '</div>' +
      (c.campaign && c.campaign.on && c.campaign.rules ? '<div class="pp-camp-chip" title="Every upload of their clips follows these campaign rules">📋 Campaign: ' + esc(c.campaign.rules.title) +
        (Object.keys(c.campaign.rules.tags || {}).length ? ' · tags ' + esc(Object.values(c.campaign.rules.tags).join(' ')) : '') + '</div>' : '') +
      '<div class="pp-style"><span class="muted">Style</span><span>' + esc(style || 'Not set') + '</span></div>' +
      '<div class="pp-actions"><button type="button" class="mini-btn" data-pp="' + (isOpen ? 'close' : 'edit') + '">' + (isOpen ? 'Close' : '✎ Edit profile') + '</button>' +
      '<button type="button" class="mini-btn" data-pp="style">🎨 Edit style</button><button type="button" class="mini-btn" data-pp="videos" title="Their past streams, clips and videos: watch, copy the link or clip one">📺 Videos</button><span class="muted" data-pp-note></span></div>' +
      (isOpen ? form(c) : '') + '</article>';
  }

  // ---- live stats (GET /live/<session>): the same numbers the old Auto-clip page showed, refreshed every 2.5 s
  const liveCache = {};
  const mmss = s => { s = Math.max(0, Math.round(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(s % 60).padStart(2, '0'); };
  function liveHtml(s) {
    if (s.status === 'error') return '<p class="pp-live-msg warn">⚠ ' + esc(s.error || 'The recorder stopped') + '</p>';
    if (s.status === 'starting') return '<p class="pp-live-msg">' + esc(s.stage || 'Starting the recorder…') + '</p>';
    const hot = s.baseline ? s.chat_now / Math.max(1, s.baseline) : 0;
    const tile = (label, value, sub, cls) => '<div class="pp-tile' + (cls ? ' ' + cls : '') + '"><b>' + value + '</b><span>' + label + '</span>' + (sub ? '<small>' + sub + '</small>' : '') + '</div>';
    const clips = (s.clips || []).filter(c => c.file).slice(-4).reverse();
    return '<div class="pp-tiles">' +
      tile('recording', mmss(s.elapsed), s.status === 'recording' ? '' : esc(s.status)) +
      tile('chat / 10 s', s.chat_now || 0, 'normal ' + (s.baseline || 0), hot >= 2 ? 'hot' : '') +
      tile('chatters / 30 s', s.chat_unique || 0, esc(s.chat || '')) +
      tile('hype', (s.hype || 0) + '%', esc(s.hype_label || ''), (s.hype || 0) >= 60 ? 'hot' : '') +
      tile('spikes', s.spikes || 0) +
      tile('clips', (s.clips || []).filter(c => c.file).length, s.pending ? 'cutting ' + s.pending + '…' : '') +
      '</div>' +
      (s.title ? '<p class="pp-live-msg muted">🎬 ' + esc(s.title) + '</p>' : '') +
      (clips.length ? '<div class="pp-live-clips">' + clips.map(c => '<button type="button" class="pp-live-clip" data-pp="open-clip" data-file="' + esc(c.file) + '" title="' + esc(c.title || '') + '">' +
        '<video src="/media/' + esc(c.file) + '#t=1" preload="metadata" muted></video><span>' + esc(c.title || 'Clip') + '</span>' +
        (c.viral != null ? '<i>🔥 ' + c.viral + '</i>' : '') + '</button>').join('') + '</div>' : '') +
      '<div class="pp-actions"><button type="button" class="mini-btn primary" data-pp="clip-now">✂ Clip the last 30 s</button>' +
      '<button type="button" class="mini-btn" data-pp="watch">Open live view</button>' +
      '<button type="button" class="mini-btn pp-remove" data-pp="stop">■ Stop recording</button></div>';
  }
  async function pollLive() {
    const s = $('people-view');
    if (!s || s.hidden || document.hidden) return;
    for (const box of s.querySelectorAll('[data-live]')) {
      try {
        const st = await request('/live/' + box.dataset.live);
        const html = liveHtml(st);
        if (liveCache[box.dataset.live] !== html) { liveCache[box.dataset.live] = html; box.innerHTML = html; }
      } catch (e) { box.innerHTML = '<p class="pp-live-msg muted">Live stats unavailable: ' + esc(e.message) + '</p>'; }
    }
  }
  setInterval(pollLive, 2500);

  const EVERY = [[0, 'Clip on chat spikes'], [2, '+ every 2 min'], [5, '+ every 5 min'], [10, '+ every 10 min'], [15, '+ every 15 min']];
  const ago = t => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 1 ? 'just now' : m < 60 ? m + ' min ago' : Math.round(m / 60) + ' h ago'; };
  function liveBadge(c) {
    if (c.status === 'recording') return '<span class="pp-badge rec"><i></i>LIVE · recording &amp; clipping</span>';
    if (c.status === 'live') return '<span class="pp-badge live"><i></i>LIVE now</span><span class="muted small">' +
      (c.paused_until ? 'paused until ' + new Date(c.paused_until * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) + ' (you stopped it)'
        : c.waiting ? 'waiting: another stream is being recorded' : c.auto ? 'starting…' : 'auto-clip is off') + '</span>';
    if (c.status === 'offline') return '<span class="pp-badge off">Offline</span><span class="muted small">checked ' + ago(c.checked) + (c.last_live ? ' · last live ' + ago(c.last_live) : '') + '</span>';
    return '<span class="pp-badge off">Not checked yet</span>';
  }

  function form(c) {
    const l = c.links || {};
    return '<div class="pp-form">' +
      '<h4>Name</h4><div class="pp-two">' +
      '<label class="up-field">Name in titles and descriptions<input data-f="display_name" maxlength="60" value="' + esc(c.display_name || '') + '" placeholder="' + esc(c.name) + '"></label>' +
      '<label class="up-field">Also known as <small class="muted">comma separated</small><input data-f="aliases" value="' + esc((c.aliases || []).join(', ')) + '" placeholder="Nicknames, other channel names"></label></div>' +
      '<h4>Social links <small class="muted">full link or @handle</small></h4><div class="pp-links">' +
      LINKS.map(([k, label, ph, colour, icon]) => k === c.platform
        ? '<div class="pp-link own has" style="--c:' + colour + '"><i>' + icon + '</i><span>' + esc(shortUrl(c.url)) + '</span><small class="muted">their channel</small><b class="pp-tick">✓</b></div>'
        : '<label class="pp-link' + (l[k] ? ' has' : '') + '" style="--c:' + colour + '" title="' + label + '"><i>' + icon + '</i><input data-l="' + k + '" value="' + esc(l[k] || '') + '" placeholder="' + label + ' · ' + ph + '" aria-label="' + label + '"><b class="pp-tick" aria-label="added">✓</b></label>').join('') +
      '</div><h4>Campaign rules <small class="muted">for clipping campaigns with mandatory guidelines</small></h4>' +
      '<label class="sd-toggle"><input type="checkbox" data-camp-on' + (c.campaign && c.campaign.on ? ' checked' : '') + '> This creator is in a campaign: follow its guidelines on every upload</label>' +
      '<div class="pp-camp" data-camp' + (c.campaign && c.campaign.on ? '' : ' hidden') + '>' + campaignBody(c) + '</div>' +
      '<div class="pp-actions"><button type="button" class="primary" data-pp="save">Save profile</button><button type="button" class="mini-btn" data-pp="close">Cancel</button>' +
      '<button type="button" class="mini-btn pp-remove" data-pp="remove">Remove creator</button></div></div>';
  }

  // ---------- campaign rules (campaign_rules.py)
  const camp = {};            // creator id -> {rules, source} being edited in the open form
  const PLAT = [['youtube', 'YouTube'], ['tiktok', 'TikTok'], ['instagram', 'Instagram'], ['x', 'X']];
  function campaignBody(c) {
    const cur = camp[c.id] || (c.campaign && c.campaign.rules ? { rules: c.campaign.rules, source: c.campaign.source } : null);
    const reader = '<div class="pp-camp-read"><b>' + (cur ? 'Replace the guideline document' : 'Add the campaign\'s guideline document') + '</b>' +
      '<div class="kd-row"><label class="mini-btn sd-file">📄 Upload .docx / .pdf / .txt<input type="file" data-camp-file accept=".docx,.pdf,.txt,.md" hidden></label>' +
      '<input data-camp-link placeholder="or paste a Google Docs link"><button type="button" class="mini-btn" data-pp="camp-link">Read link</button></div>' +
      '<details><summary class="muted">or paste the rules as text</summary><textarea data-camp-text rows="5" placeholder="Paste the guidelines here"></textarea><button type="button" class="mini-btn" data-pp="camp-text">Read text</button></details></div>';
    if (!cur) return reader;
    const r = cur.rules;
    return '<div class="pp-camp-rules"><div class="pp-two"><label class="up-field">Campaign<input data-camp-title value="' + esc(r.title) + '"></label>' +
      '<label class="up-field">Content allowed<input data-camp-content value="' + esc(r.content || '') + '" placeholder="e.g. new GTA 6 videos only"></label></div>' +
      '<h5>Tag on every post</h5><div class="pp-camp-tags">' + PLAT.map(([k, n]) => '<label class="up-field">' + n + '<input data-camp-tag="' + k + '" value="' + esc((r.tags || {})[k] || '') + '" placeholder="@handle"></label>').join('') + '</div>' +
      '<label class="sd-toggle"><input type="checkbox" data-camp-first' + (r.tag_first_line !== false ? ' checked' : '') + '> Put the tag on the first line of every caption and description (uploads that lose it are refused)</label>' +
      '<div class="pp-two"><label class="up-field">✅ DO <small class="muted">one per line</small><textarea data-camp-dos rows="6">' + esc((r.dos || []).join('\n')) + '</textarea></label>' +
      '<label class="up-field">⛔ DON\'T <small class="muted">one per line</small><textarea data-camp-donts rows="6">' + esc((r.donts || []).join('\n')) + '</textarea></label></div>' +
      '<p class="muted small">Read from ' + esc(cur.source || 'the document') + '. The AI follows these when it writes titles and captions; the Upload dialog shows them as a checklist.</p></div>' + reader;
  }
  function campaignFromForm(box) {
    const q = s => box.querySelector(s), tags = {};
    box.querySelectorAll('[data-camp-tag]').forEach(i => { if (i.value.trim()) tags[i.dataset.campTag] = i.value.trim(); });
    if (!q('[data-camp-title]')) return null;
    const lines = s => q(s).value.split('\n').map(x => x.trim()).filter(Boolean);
    return { title: q('[data-camp-title]').value, content: q('[data-camp-content]').value, tags, tag_first_line: q('[data-camp-first]').checked, dos: lines('[data-camp-dos]'), donts: lines('[data-camp-donts]') };
  }
  async function campaignRead(box, c, form) {
    const area = box.querySelector('[data-camp]'), note = t => { const n = box.querySelector('[data-pp-note]'); if (n) n.textContent = t; };
    note('Reading the guidelines…');
    const r = await fetch('/creators/' + c.id + '/campaign/read', { method: 'POST', body: form }), j = await r.json();
    if (!r.ok) throw new Error(j.detail || 'Could not read that document');
    camp[c.id] = { rules: j.rules, source: j.source };
    area.innerHTML = campaignBody(c);
    note('✓ Read ' + j.source + ': ' + Object.keys(j.rules.tags).length + ' tag(s), ' + j.rules.dos.length + ' DOs, ' + j.rules.donts.length + " DON'Ts. Check them, then Save profile.");
  }

  async function action(a, el) {
    const box = el.closest('.pp-card'), note = t => { const n = box ? box.querySelector('[data-pp-note]') : $('pp-note'); if (n) n.textContent = t; };
    try {
      if (a === 'add') {
        const url = $('pp-url').value.trim();
        if (!url) return note('Paste their channel link or Twitch name first.');
        const r = await request('/creators', { url, auto: false });
        open = r.id;
        await render();
        $('pp-note').textContent = '✓ Added. Fill in their name and links. Switch on auto-clipping on the Auto-clip page if you want it.';
        return;
      }
      const c = creators.find(x => x.id === box.dataset.id);
      if (a === 'check') {
        el.disabled = true; note('Checking…');
        const x = await request('/creators/' + c.id + '/check', {});
        await render(); return;
      }
      if (a === 'watch') {          // the live clips view sits on Create clips
        document.querySelector('[data-view=editor]').click();
        if (typeof showLiveControls === 'function') showLiveControls();
        if (typeof attachLive === 'function') attachLive(c.session);
        setTimeout(() => $('live-box') && $('live-box').scrollIntoView({ behavior: 'smooth' }), 200);
        return;
      }
      if (a === 'clip-now') {
        el.disabled = true; note('Cutting the last 30 s…');
        await request('/live/' + c.session + '/clip-now', { seconds: 30 });
        setTimeout(() => { el.disabled = false; }, 4000); return;
      }
      if (a === 'stop') {
        if (!confirm('Stop recording ' + (c.display_name || c.name) + '? Auto-clip will not restart them for 30 minutes.')) return;
        await request('/live/' + c.session + '/stop', {});
        note('Stopping… clips being cut still finish.');
        setTimeout(render, 2000); return;
      }
      if (a === 'open-clip') { window.openInEditor && window.openInEditor(el.dataset.file); return; }
      if (a === 'remove') {
        if (!confirm('Remove ' + (c.display_name || c.name) + '? Their clips stay in My clips.')) return;
        await request('/creators/' + c.id + '/remove', {});
        document.dispatchEvent(new Event('creator-watchlist-change'));
        open = null; await render(); return;
      }
      if (a === 'camp-link') { const f = new FormData(); f.append('link', box.querySelector('[data-camp-link]').value); await campaignRead(box, c, f); return; }
      if (a === 'camp-text') { const f = new FormData(); f.append('text', box.querySelector('[data-camp-text]').value); await campaignRead(box, c, f); return; }
      if (a === 'edit') { open = c.id; delete camp[c.id]; await render(); document.querySelector('.pp-card.open input')?.focus(); }
      else if (a === 'close') { open = null; await render(); }
      else if (a === 'save') {
        const links = {};
        box.querySelectorAll('[data-l]').forEach(i => { links[i.dataset.l] = i.value.trim(); });
        await request('/creators/' + c.id + '/profile', { display_name: box.querySelector('[data-f=display_name]').value, aliases: box.querySelector('[data-f=aliases]').value, links });
        const on = box.querySelector('[data-camp-on]').checked, rules = campaignFromForm(box);
        if (on && !rules) throw new Error('Add the campaign guideline document first, or untick the campaign.');
        await request('/creators/' + c.id + '/campaign', { on, rules, source: (camp[c.id] || {}).source || (c.campaign || {}).source || '' });
        delete camp[c.id];
        open = null; await render();
        const again = document.querySelector('.pp-card[data-id="' + c.id + '"] [data-pp-note]');
        if (again) again.textContent = '✓ Saved';
      } else if (a === 'style') {
        window.editCreatorStyle && window.editCreatorStyle(c);
      } else if (a === 'videos') {
        window.CreatorContent && window.CreatorContent.open(c.id);
      }
    } catch (e) { note('✗ ' + e.message); }
  }

  document.addEventListener('click', e => {
    const b = e.target.closest('[data-pp]');
    if (b && b.closest('#people-view')) action(b.dataset.pp, b);
  });
  // auto-clip switch and interval
  document.addEventListener('change', async e => {
    const box = e.target.closest('#people-view .pp-card');
    if (!box) return;
    const c = creators.find(x => x.id === box.dataset.id), note = t => { const n = box.querySelector('[data-pp-note]'); if (n) n.textContent = t; };
    try {
      if (e.target.matches('[data-pp-auto]')) {
        await request('/creators/' + c.id + '/auto', { auto: e.target.checked });
        note(e.target.checked ? '✓ Auto-clip on: checking if they are live…' : 'Auto-clip off');
        setTimeout(render, 1500);
      } else if (e.target.matches('[data-pp-every]')) {
        await request('/creators/' + c.id + '/layout?only=1', { clip_every: Number(e.target.value) });      // ?only=1: just the interval
        note('✓ Clip interval saved for their next live session');
      }
    } catch (err) { note('✗ ' + err.message); }
  });
  // campaign: show the section when ticked; read an uploaded document straight away
  document.addEventListener('change', async e => {
    const box = e.target.closest('#people-view .pp-card'); if (!box) return;
    if (e.target.matches('[data-camp-on]')) box.querySelector('[data-camp]').hidden = !e.target.checked;
    if (e.target.matches('[data-camp-file]') && e.target.files[0]) {
      const c = creators.find(x => x.id === box.dataset.id), f = new FormData(); f.append('file', e.target.files[0]);
      try { await campaignRead(box, c, f); } catch (err) { const n = box.querySelector('[data-pp-note]'); if (n) n.textContent = '✗ ' + err.message; }
      e.target.value = '';
    }
  });
  // ticks show which links are filled in, as you type
  document.addEventListener('input', e => {
    if (e.target.matches('#people-view [data-l]')) e.target.closest('.pp-link').classList.toggle('has', !!e.target.value.trim());
  });
  // keep live status fresh while the page is open (not while a profile is being edited)
  setInterval(() => {
    const s = $('people-view');
    if (s && !s.hidden && !document.hidden && !open && !s.contains(document.activeElement)) render().catch(() => {});
  }, 15000);
  nav();
})();
