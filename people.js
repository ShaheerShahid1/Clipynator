// Creators section (sidebar): one profile per creator: the name to use in titles and descriptions, other names they go by,
// their social links (added under every YouTube description, their TikTok @handle in TikTok captions) and their saved style.
// Live auto-clipping of the same creators stays on the Auto-clip page; both use the same list (creators.py).
(function () {
  const $ = id => document.getElementById(id);
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const LINKS = [['youtube', 'YouTube', 'youtube.com/@name'], ['twitch', 'Twitch', 'twitch.tv/name'], ['kick', 'Kick', 'kick.com/name'],
    ['tiktok', 'TikTok', '@handle'], ['instagram', 'Instagram', '@handle'], ['x', 'X', '@handle'], ['discord', 'Discord', 'discord.gg/…'],
    ['website', 'Website', 'https://…']];
  let creators = [];

  function nav() {
    if (document.querySelector('[data-view=people]')) return;
    const auto = document.querySelector('[data-view=creators]');
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'nav'; b.dataset.view = 'people';
    b.innerHTML = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3.2"/><path d="M3 19c.8-3.3 3.2-5 6-5s5.2 1.7 6 5"/><circle cx="17" cy="9" r="2.4"/><path d="M15.5 14.2c2.4.1 4.3 1.6 5 4.8"/></svg>Creators';
    auto.before(b);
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

  async function render() {
    const s = $('people-view');
    try { creators = (await request('/creators')).creators; } catch (e) { s.textContent = e.message; return; }
    s.innerHTML = '<div class="panel people"><h1>Creators</h1>' +
      '<p class="muted">Each creator\'s profile is used when you upload their clips: titles and descriptions call them by name, their links go under every YouTube description, and TikTok captions tag their @handle. Clips are matched to a creator by the video\'s channel.</p>' +
      '<div class="kd-row people-add"><input id="pp-url" placeholder="Add a creator: twitch.tv/name, youtube.com/@name or a Twitch name"><button type="button" class="primary" data-pp="add">Add creator</button></div>' +
      '<p class="muted" id="pp-note"></p>' +
      (creators.length ? creators.map(card).join('') : '<p class="muted">No creators yet. Add the streamers you clip most.</p>') + '</div>';
  }

  function card(c) {
    const links = c.links || {};
    return '<div class="pp-card" data-id="' + esc(c.id) + '">' +
      '<div class="pp-head"><b>' + esc(c.display_name || c.name) + '</b><span class="plat">' + esc(c.platform) + '</span>' +
      '<a class="mt-link" href="' + esc(c.url) + '" target="_blank" rel="noopener">' + esc(c.url.replace(/^https?:\/\/(www\.)?/, '')) + ' ↗</a>' +
      '<span class="muted small">' + (c.auto ? '● Auto-clips when live' : 'Not auto-clipped') + ' · ' + (c.clips || 0) + ' clips</span></div>' +
      '<div class="pp-grid">' +
      '<label class="up-field">Name in titles and descriptions<input data-f="display_name" maxlength="60" value="' + esc(c.display_name || '') + '" placeholder="' + esc(c.name) + '  (e.g. Speed, Kai Cenat)"></label>' +
      '<label class="up-field">Also known as <small class="muted">(comma separated, helps match their videos)</small><input data-f="aliases" value="' + esc((c.aliases || []).join(', ')) + '" placeholder="Other names or nicknames"></label>' +
      '</div><div class="pp-links">' +
      LINKS.map(([k, label, ph]) => '<label class="up-field">' + label + '<input data-l="' + k + '" value="' + esc(links[k] || '') + '" placeholder="' +
        (k === c.platform ? esc(c.url) + ' (already added)' : ph) + '"></label>').join('') +
      '</div><div class="creator-style">' + esc(window.creatorStyleText ? creatorStyleText(c.opts) : '') + '</div>' +
      '<div class="kd-row"><button type="button" class="primary" data-pp="save">Save profile</button>' +
      '<button type="button" class="mini-btn" data-pp="style">Edit style</button><span class="muted" data-pp-note></span></div></div>';
  }

  async function action(a, el) {
    const box = el.closest('.pp-card'), note = t => { const n = box ? box.querySelector('[data-pp-note]') : $('pp-note'); if (n) n.textContent = t; };
    try {
      if (a === 'add') {
        const url = $('pp-url').value.trim();
        if (!url) return note('Paste their channel link or Twitch name first.');
        await request('/creators', { url, auto: false });
        await render();
        $('pp-note').textContent = '✓ Added. Fill in their name and links below. Switch on auto-clipping on the Auto-clip page if you want it.';
        return;
      }
      const c = creators.find(x => x.id === box.dataset.id);
      if (a === 'save') {
        const links = {};
        box.querySelectorAll('[data-l]').forEach(i => { links[i.dataset.l] = i.value.trim(); });
        const r = await request('/creators/' + c.id + '/profile', { display_name: box.querySelector('[data-f=display_name]').value, aliases: box.querySelector('[data-f=aliases]').value, links });
        Object.assign(c, { display_name: box.querySelector('[data-f=display_name]').value.trim() });
        box.querySelector('.pp-head b').textContent = r.profile.name;
        note('✓ Saved. Next uploads of ' + r.profile.name + '\'s clips use this.');
      } else if (a === 'style') {
        window.editCreatorStyle && window.editCreatorStyle(c);
      }
    } catch (e) { note('✗ ' + e.message); }
  }

  document.addEventListener('click', e => {
    const b = e.target.closest('[data-pp]');
    if (b && b.closest('#people-view')) action(b.dataset.pp, b);
  });
  nav();
})();
