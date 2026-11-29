// My clips cards, kept calm:
//   video · title · "38 s · 29 Nov · ★★★★☆" · "▶ YouTube · 5 views   AI 61" · [Edit] [Upload ↑] [⋯]
// Everything else a card used to show (MP4, subtitles, cover image, campaign, delete) lives in the ⋯ menu.
// YouTube numbers are NOT fetched by themselves: "📊 Update stats" at the top asks YouTube once (1 quota unit per 50
// videos) and saves the result; cards show the last saved numbers.
(function () {
  const $ = id => document.getElementById(id);
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const short = n => n == null ? '–' : n >= 1e6 ? (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + 'M' : n >= 1e3 ? (n / 1e3).toFixed(n >= 1e4 ? 0 : 1) + 'K' : String(n);
  const ago = t => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 1 ? 'just now' : m < 60 ? m + ' min ago' : m < 1440 ? Math.round(m / 60) + ' h ago' : Math.round(m / 1440) + ' d ago'; };
  let saved = { updated: 0, videos: {} };

  // ---------- badges (app.js renderLibrary calls this per card)
  window.uploadBadges = (host, uploads) => {
    const yt = uploads.filter(u => u.platform === 'youtube'), tt = uploads.filter(u => u.platform === 'tiktok');
    const byChannel = new Map();          // one badge per YouTube channel it went to: "▶ RDX · 5 views"
    yt.forEach(u => { const k = u.channel_id || u.channel || ''; if (!byChannel.has(k)) byChannel.set(k, []); byChannel.get(k).push(u); });
    for (const ups of byChannel.values()) {
      const a = document.createElement('a');
      a.className = 'up-badge yt'; a.href = ups[ups.length - 1].url; a.target = '_blank'; a.rel = 'noopener';
      a.dataset.yt = ups.map(u => u.id).join(','); a.dataset.n = ups.length; a.dataset.ch = ups[ups.length - 1].channel || '';
      host.append(a); paint(a);
    }
    if (tt.length) {
      const u = tt[tt.length - 1], a = document.createElement('a');
      a.className = 'up-badge tt'; if (u.url) { a.href = u.url; a.target = '_blank'; a.rel = 'noopener'; }
      a.textContent = u.state === 'draft' ? '♪ TikTok draft' : '♪ TikTok';
      a.title = u.state === 'draft' ? 'Waiting in your TikTok inbox: tap the notification on your phone and post it' : 'Posted on TikTok';
      host.append(a);
    }
  };
  function paint(a) {
    const ids = a.dataset.yt.split(','), n = +a.dataset.n, got = ids.map(i => saved.videos[i]).filter(Boolean);
    const live = got.filter(s => !s.gone), sum = k => live.reduce((t, s) => t + (s[k] || 0), 0);
    const ch = a.dataset.ch || '', label = '▶ ' + (ch || 'YouTube') + (n > 1 ? ' ×' + n : '');
    if (got.length && !live.length) { a.textContent = '▶ Removed from ' + (ch || 'YouTube'); a.classList.add('gone'); return; }
    a.textContent = live.length ? label + ' · ' + short(sum('views')) + (sum('views') === 1 ? ' view' : ' views') : label;
    a.title = (ch ? 'Posted on the YouTube channel ' + ch + '\n' : '') + (n > 1 ?'Uploaded ' + n + ' times (numbers added together)\n' : '') +
      (live.length ? sum('likes') + ' likes · ' + sum('comments') + ' comments · numbers from ' + ago(saved.updated) : 'Press 📊 Update stats at the top for views');
  }

  // the AI's estimate, small and clearly a guess
  window.aiPick = (el, score) => {
    el.innerHTML = score == null ? '' : '<span class="ai-mini' + (score >= 70 ? ' good' : '') + '" title="AI pick: the AI\'s guess (0-99) of how well this moment could do, made from the transcript before posting. Not real data.">AI ' + score + '</span>';
  };

  // ---------- tidy each card: one meta line, three buttons, the rest in ⋯
  const menuIcon = { mp4: '↓ Download MP4', srt: '↓ Subtitles (SRT)', cover: '🖼 Cover image' };
  function tidy(card) {
    if (card.dataset.tidy) return;
    const links = card.querySelector('.card-links'), stars = card.querySelector('.stars');
    if (!links || !stars) return;            // still being built
    card.dataset.tidy = '1';
    // meta: "38 s · 29 Nov · ★★★★☆"
    const p = [...card.children].find(x => x.tagName === 'P' && /seconds/.test(x.textContent));
    const meta = document.createElement('div'); meta.className = 'card-meta';
    if (p) {
      const m = p.textContent.match(/([\d.]+) seconds.*·\s*([^·]+)$/);
      const d = m ? new Date(m[2].trim()) : null;
      meta.innerHTML = '<span>' + (m ? Math.round(+m[1]) + ' s' : '') + (d && !isNaN(d) ? ' · ' + d.toLocaleDateString([], { day: 'numeric', month: 'short' }) : '') + '</span>';
      p.replaceWith(meta);
    } else card.querySelector('h3').after(meta);
    meta.append(stars);
    const fb = card.querySelector('small.fb'); if (fb) { stars.title = 'Your rating · click the same star again to clear'; fb.remove(); }
    // badges row also holds the small AI label
    const ups = card.querySelector('.up-badges'), ai = card.querySelector('.viral.lib');
    if (ups && ai) { ups.append(...ai.childNodes); ai.remove(); }
    // ⋯ menu
    const more = document.createElement('details'); more.className = 'card-more';
    more.innerHTML = '<summary aria-label="More actions" title="More">⋯</summary><div class="card-menu"></div>';
    const menu = more.querySelector('.card-menu');
    [...links.children].forEach(x => {
      const t = (x.textContent || '').trim();
      if (x.tagName === 'A') { x.textContent = /MP4/.test(t) ? menuIcon.mp4 : /SRT/.test(t) ? menuIcon.srt : /Cover/.test(t) ? menuIcon.cover : t; menu.append(x); }
      else if (/campaign/i.test(t)) { x.textContent = '📣 Submit to a campaign'; menu.append(x); }
      else if (x.classList.contains('trash')) { x.textContent = '🗑 Delete clip'; x.classList.add('danger'); menu.append(x); }
      else if (/Edit clip/.test(t)) x.textContent = '✎ Edit';
    });
    links.append(more);
  }
  function tidyAll() { document.querySelectorAll('#library .clip-card').forEach(tidy); }
  const lib = $('library');
  if (lib) new MutationObserver(() => requestAnimationFrame(tidyAll)).observe(lib, { childList: true, subtree: true });
  document.addEventListener('click', e => {         // one menu open at a time; a click elsewhere closes it
    document.querySelectorAll('.card-more[open]').forEach(d => { if (!d.contains(e.target)) d.open = false; });
    if (e.target.closest('.card-menu a, .card-menu button')) setTimeout(() => { const d = e.target.closest('.card-more'); if (d) d.open = false; }, 0);
  });

  // ---------- "📊 Update stats" at the top of My clips
  function statsBar() {
    if ($('stats-bar')) return;
    const view = $('library-view'), head = view && view.querySelector('.library-heading');
    if (!head) return;
    const bar = document.createElement('div'); bar.id = 'stats-bar'; bar.className = 'stats-bar';
    bar.innerHTML = '<button type="button" class="mini-btn" id="stats-refresh">📊 Update stats</button><span class="muted" id="stats-when"></span>';
    head.append(bar);
    $('stats-refresh').onclick = async () => {
      const b = $('stats-refresh'); b.disabled = true;
      try {
        const r = await fetch('/autopost/stats/refresh', { method: 'POST' }), j = await r.json();
        if (!r.ok) throw new Error(j.detail || 'YouTube did not answer');
        saved = j; when(); document.querySelectorAll('.up-badge[data-yt]').forEach(paint);
        if (window.toast) toast('📊 Views updated for ' + Object.keys(j.videos).length + ' videos (' + j.calls + ' YouTube call' + (j.calls === 1 ? '' : 's') + ')');
      } catch (e) { if (window.toast) toast('✗ ' + e.message, 'err'); } finally { b.disabled = false; }
    };
  }
  function when() { const w = $('stats-when'); if (w) w.textContent = saved.updated ? 'views from ' + ago(saved.updated) : 'views not loaded yet'; }
  async function loadSaved() {
    try { saved = await (await fetch('/autopost/stats')).json(); } catch (e) { /* keep what we have */ }
    when(); document.querySelectorAll('.up-badge[data-yt]').forEach(paint);
  }
  function start() { statsBar(); loadSaved(); tidyAll(); }
  if (document.readyState === 'complete') start(); else window.addEventListener('load', start);
  document.addEventListener('click', e => { if (e.target.closest('[data-view=library]')) setTimeout(() => { when(); tidyAll(); }, 300); });
})();
