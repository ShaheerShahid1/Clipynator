// My clips filters: rating, uploaded or not, viral score, game, layout, date, search and sort. Choices are remembered on this PC.
// app.js renderLibrary() calls window.filterLibrary(clips) and draws what it returns.
(function () {
  const $ = id => document.getElementById(id);
  const KEY = 'clipynator-library-filters';
  const DEFAULTS = { q: '', rating: 'any', uploaded: 'any', score: 'any', game: 'any', layout: 'any', when: 'any', sort: 'new' };
  let f = { ...DEFAULTS };
  try { f = { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || '{}') }; } catch (e) { /* private mode: defaults */ }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(f)); } catch (e) { /* ignore */ } };
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  const RATING = { any: () => true, 5: r => r === 5, 4: r => r >= 4, 3: r => r >= 3, low: r => r >= 1 && r <= 2, none: r => !r };
  const SCORE = { any: () => true, 80: s => s >= 80, 70: s => s >= 70, mid: s => s >= 50 && s < 70, low: s => s != null && s < 50, none: s => s == null };
  const DAY = 86400000;
  const WHEN = { any: () => true, today: t => new Date(t).toDateString() === new Date().toDateString(), week: t => Date.now() - t < 7 * DAY, month: t => Date.now() - t < 30 * DAY };
  const SORT = {
    new: (a, b) => b.created - a.created, old: (a, b) => a.created - b.created,
    score: (a, b) => (b.score ?? -1) - (a.score ?? -1), rating: (a, b) => (b.rating || 0) - (a.rating || 0) || b.created - a.created,
  };

  window.filterLibrary = clips => {
    draw(clips);
    const q = f.q.trim().toLowerCase();
    const out = clips.filter(c => {
      const s = c.settings || {};
      return (!q || (c.title || '').toLowerCase().includes(q) || (s.hook || '').toLowerCase().includes(q)) &&
        RATING[f.rating](c.rating || 0) && SCORE[f.score](c.score) && WHEN[f.when](c.created * 1000) &&
        (f.uploaded === 'any' || (['youtube', 'tiktok'].includes(f.uploaded) ? (c.uploads || []).some(u => u.platform === f.uploaded && u.state !== 'draft')
          : (f.uploaded === 'yes') === (c.uploads || []).some(u => u.state !== 'draft'))) &&
        (f.game === 'any' || (s.game_name || 'Unknown game') === f.game) &&
        (f.layout === 'any' || (s.layout || 'stack') === f.layout);
    }).sort(SORT[f.sort] || SORT.new);
    const n = $('lf-count'); if (n) n.textContent = out.length === clips.length ? clips.length + ' clips' : 'Showing ' + out.length + ' of ' + clips.length;
    return out;
  };

  function select(key, label, options) {
    return '<label class="lf-item"><span>' + label + '</span><select data-lf="' + key + '">' +
      options.map(([v, t]) => '<option value="' + esc(v) + '"' + (String(f[key]) === String(v) ? ' selected' : '') + '>' + esc(t) + '</option>').join('') + '</select></label>';
  }

  function draw(clips) {
    const lib = $('library'); if (!lib) return;
    let bar = $('lib-filters');
    const games = [...new Set(clips.map(c => (c.settings || {}).game_name || 'Unknown game'))].sort();
    const layouts = [...new Set(clips.map(c => (c.settings || {}).layout || 'stack'))].sort();
    if (f.game !== 'any' && !games.includes(f.game)) f.game = 'any';
    if (f.layout !== 'any' && !layouts.includes(f.layout)) f.layout = 'any';
    const sig = games.join('|') + '#' + layouts.join('|');
    if (bar && bar.dataset.sig === sig) return;            // same choices: keep the bar (and the search box focus)
    const html = '<input type="search" class="lf-search" data-lf="q" placeholder="Search titles and hooks" value="' + esc(f.q) + '">' +
      select('rating', 'Rating', [['any', 'Any'], ['5', '★★★★★'], ['4', '★★★★ and up'], ['3', '★★★ and up'], ['low', '★–★★'], ['none', 'Not rated']]) +
      select('uploaded', 'Uploaded', [['any', 'Any'], ['yes', 'Uploaded anywhere'], ['youtube', 'On YouTube'], ['tiktok', 'On TikTok'], ['no', 'Not uploaded']]) +
      select('score', 'Viral score', [['any', 'Any'], ['80', '80+'], ['70', '70+ (ready to post)'], ['mid', '50–69'], ['low', 'Under 50'], ['none', 'No score']]) +
      select('game', 'Game', [['any', 'Any']].concat(games.map(g => [g, g]))) +
      select('layout', 'Layout', [['any', 'Any']].concat(layouts.map(l => [l, l]))) +
      select('when', 'Made', [['any', 'Any time'], ['today', 'Today'], ['week', 'Last 7 days'], ['month', 'Last 30 days']]) +
      select('sort', 'Sort', [['new', 'Newest first'], ['old', 'Oldest first'], ['score', 'Highest viral score'], ['rating', 'Highest rating']]) +
      '<button type="button" class="mt-link" data-lf-reset>Clear filters</button><small class="muted" id="lf-count"></small>';
    if (!bar) {
      bar = document.createElement('div'); bar.id = 'lib-filters'; bar.className = 'lib-filters';
      lib.before(bar);
      bar.addEventListener('input', e => {
        const k = e.target.dataset && e.target.dataset.lf; if (!k) return;
        f[k] = e.target.value; save(); window.renderLibrary(window.libraryClips || []);
      });
      bar.addEventListener('click', e => {
        if (!e.target.closest('[data-lf-reset]')) return;
        f = { ...DEFAULTS }; save(); bar.dataset.sig = ''; window.renderLibrary(window.libraryClips || []);
      });
    }
    bar.dataset.sig = sig;
    bar.innerHTML = html;
  }
})();
