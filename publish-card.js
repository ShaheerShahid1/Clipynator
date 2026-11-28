// My clips: a plain "how publishing works here" card with the real state, instead of the old developer-app publishing form
// (that form came from the original project; uploading now happens with Upload ↑ on each clip and Settings > Auto-publish).
(function () {
  const $ = id => document.getElementById(id);
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  function mount() {
    const old = $('social-panel');
    if (old) old.hidden = true;
    if ($('publish-card')) return $('publish-card');
    const lib = $('library-view'); if (!lib) return null;
    const card = document.createElement('section');
    card.id = 'publish-card'; card.className = 'panel publish-card';
    (old || lib.lastElementChild).after(card);
    card.addEventListener('click', e => {
      const b = e.target.closest('[data-pc]'); if (!b) return;
      if (b.dataset.pc === 'settings' && window.openSettings) window.openSettings('publish');
      if (b.dataset.pc === 'refresh') draw(true);
    });
    return card;
  }

  async function draw(check) {
    const card = mount(); if (!card) return;
    let s;
    try { s = await (await fetch('/autopost/status' + (check ? '?check=1' : ''))).json(); } catch (e) { card.innerHTML = '<p class="muted">Publishing status is unavailable.</p>'; return; }
    const y = s.youtube || {}, d = s.discord || {}, t = s.tiktok || {}, c = s.settings || {};
    const row = (ok, name, text, fix) => '<div class="pc-row"><span class="pc-dot ' + (ok ? 'ok' : 'off') + '">' + (ok ? '✓' : '!') + '</span><b>' + name + '</b><span>' + text + '</span>' + (fix && !ok ? '<button type="button" class="mini-btn" data-pc="settings">' + fix + '</button>' : '') + '</div>';
    card.innerHTML = '<div class="pc-head"><div><h2>Publishing</h2><p class="muted">Every clip has an <b>Upload ↑</b> button (YouTube, or TikTok from this PC). ' +
      'With auto-publish on, good new clips go to Discord first and only reach YouTube when you tap Publish.</p></div>' +
      '<div class="pc-actions"><button type="button" class="mini-btn" data-pc="refresh">↻ Check again</button><button type="button" class="primary" data-pc="settings">Publishing settings</button></div></div>' +
      '<div class="pc-rows">' +
      row(y.connected, 'YouTube', y.connected ? 'Connected' + (y.channel ? ' to ' + esc(y.channel) : '') + ' · ' + s.today + ' uploaded today (daily limit ' + c.daily_cap + ')' : 'Not connected', 'Connect') +
      row(d.state === 'ready', 'Discord review', d.state === 'ready' ? 'Bot online in ' + esc(d.guild) + ' · reviews in ' + esc(d.channel) + (c.enabled ? ' · auto-publish ON (score ' + c.min_score + '+)' : ' · auto-publish off') : (d.error ? esc(d.error) : 'Bot offline'), 'Set up') +
      row(true, 'TikTok', t.connected ? 'Connected: one-tap drafts, or Post from this PC' : 'Post from this PC (Upload ↑ → TikTok): caption copied, TikTok opened, clip ready to drag in') +
      row(c.live_alerts !== false, 'Live alerts', c.live_alerts !== false ? '#live-alerts tells you when a creator goes live' : 'Off', 'Turn on') +
      '</div>';
  }

  // draw when My clips opens
  document.addEventListener('click', e => { if (e.target.closest('[data-view=library]')) setTimeout(() => draw(false), 50); });
  if (document.readyState === 'complete') draw(false); else window.addEventListener('load', () => draw(false));
})();
