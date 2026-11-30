// Speed modes as three big tiles (Fast / Balanced / Best), a "What runs" panel where every feature is a tile you can switch on or off,
// and a "Put your API key" window with free providers (Groq, Google Gemini, NVIDIA, xAI Grok, OpenRouter).
// Endpoints: GET /modes, GET/POST /llm/settings, POST /llm/models, POST /llm/test. Feature choices are kept in this browser.
(function () {
  const $ = id => document.getElementById(id);
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const MODE_INFO = {
    fast: ['⚡', 'Fast', 'About 2-3 min. Every PC. Most features on.'],
    balanced: ['⚖', 'Balanced', 'A bit slower. AI fixes spellings and reads the whole talk.'],
    deep: ['🔬', 'Best', 'Slowest. Full video scan and the fairest comparing.'],
  };
  const LOAD = { light: ['Light', 'l'], medium: ['Medium', 'm'], heavy: ['Heavy', 'h'] };
  let cat = null, own = {};
  try { own = JSON.parse(localStorage.getItem('nc-features') || '{}') || {}; } catch (e) { own = {}; }
  const saveOwn = () => { try { localStorage.setItem('nc-features', JSON.stringify(own)); } catch (e) { } };
  const mode = () => (($('mode') || {}).value) || 'fast';
  const isOn = f => (f.key in own) ? own[f.key] : f.modes.includes(mode());
  let panelOpen = false;          // closed by default: the home screen stays calm
  const whatLabel = () => { const n = Object.keys(own).length, on = cat ? cat.features.filter(isOn).length : 0;
    return '☰ What runs in ' + esc((MODE_INFO[mode()] || [, mode()])[1]) + ' <small>' + on + ' on</small>' + (n ? ' <i>' + n + ' changed</i>' : '') + ' <b>' + (panelOpen ? '▴' : '▾') + '</b>'; };

  function ensureBalancedOption() {
    const sel = $('mode'); if (!sel || [...sel.options].some(o => o.value === 'balanced')) return;
    const o = document.createElement('option'); o.value = 'balanced'; o.textContent = '⚖ Balanced'; sel.insertBefore(o, sel.options[1] || null);
    sel.options[0].textContent = '⚡ Fast'; if (sel.options[2]) sel.options[2].textContent = '🔬 Best';
  }

  function draw() {
    const box = $('mode-tiles'); if (!box || !cat) return;
    const m = mode(), extra = Object.keys(own).length;
    box.innerHTML = '<div class="mt-row">' + cat.modes.map(x => { const [ic, name, line] = MODE_INFO[x.key] || ['', x.label, '']; return '<button type="button" class="mt' + (x.key === m ? ' on' : '') + '" data-mode="' + x.key + '"><span class="mt-ic">' + ic + '</span><b>' + esc(name) + '</b><small>' + esc(line) + '</small></button>'; }).join('') +
      '</div><div class="mt-foot"><button type="button" class="mt-link what' + (panelOpen ? ' open' : '') + '" id="mt-what" aria-expanded="' + panelOpen + '">' + whatLabel() + '</button></div>' +
      '<div class="mt-panel" id="mt-panel"' + (panelOpen ? '' : ' hidden') + '></div>';
    if (panelOpen) drawPanel();
  }

  function drawPanel() {
    const p = $('mt-panel'); if (!p || !cat) return;
    p.innerHTML = '<div class="mt-panel-head"><b>What runs in ' + esc((MODE_INFO[mode()] || [, mode()])[1]) + '</b><small>Tap a tile to switch it on or off. Your choice stays for next time.</small>' +
      (Object.keys(own).length ? '<button type="button" class="mt-link" id="mt-reset">Back to the mode\'s choice</button>' : '') + '</div><div class="mt-feats">' +
      cat.features.map(f => { const on = isOn(f), [ln, lc] = LOAD[f.load] || ['', '']; return '<button type="button" class="mf' + (on ? ' on' : '') + (f.key in own ? ' own' : '') + '" data-feat="' + f.key + '" aria-pressed="' + on + '"><span class="mf-top"><b>' + esc(f.name) + '</b><span class="ld ' + lc + '">' + ln + '</span></span><small>' + esc(f.line) + '</small><span class="mf-sw">' + (on ? 'ON' : 'OFF') + '</span></button>'; }).join('') + '</div>';
  }

  // ---------- Settings (left sidebar): AI key and Shortcut live here, not on the home screen
  let installPrompt = null;
  window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); installPrompt = e; });
  function settingsDialog(tab) {
    let d = $('key-dialog');
    if (!d) { d = document.createElement('dialog'); d.id = 'key-dialog'; d.className = 'key-dialog'; document.body.append(d); }
    if (!ON_PC && PC_ONLY_TABS.includes(tab || 'key')) tab = 'auto';      // another device: keys, shortcut and the PIN are PC-only
    tab = tab || 'key';
    const nav = ST_TABS.filter(t => t.length === 1 || ON_PC || !PC_ONLY_TABS.includes(t[0])).map(t => t.length === 1 ? '<div class="st-sec">' + t[0] + '</div>' :
      '<button type="button" data-st="' + t[0] + '"' + (t[0] === tab ? ' class="on"' : '') + '><span class="st-ic">' + t[1] + '</span><span><b>' + t[2] + '</b><small>' + t[3] + '</small></span></button>').join('');
    d.innerHTML = '<div class="kd-head"><b>Settings</b><button type="button" class="kd-x" data-kd="close" aria-label="Close settings">✕</button></div>' +
      '<div class="st-wrap"><nav class="st-tabs">' + nav + (ON_PC ? '' : '<p class="st-remote">🔒 Keys, account connections and the PIN can only be changed on the PC.</p>') + '</nav><div id="st-body"></div></div>';
    if (!d.open) d.showModal();
    openPane(tab);
  }
  const ON_PC = ['localhost', '127.0.0.1', '[::1]', '::1'].includes(location.hostname);
  const PC_ONLY_TABS = ['key', 'shortcut', 'devices', 'claude', 'night'];
  const ST_TABS = [['Clipping'], ['key', '🔑', 'AI key', 'Free online AI for picks'], ['auto', '⚙', 'Automation', 'Watch folder, alerts'], ['claude', '✳', 'Claude', 'Your subscription plans clips'], ['night', '🌙', 'Overnight', 'Clip new streams at night'], ['shortcut', '📌', 'Shortcut', 'Desktop icon or app'],
    ['Publishing'], ['publish', '📤', 'Accounts', 'Discord, YouTube, TikTok'], ['Security'], ['devices', '📱', 'Other devices', 'Phone, tablet, laptop']];
  const pill = (state, text) => '<span class="st-pill ' + state + '">' + text + '</span>';
  const cardHead = (title, right) => '<div class="st-card-h"><b>' + title + '</b>' + (right || '') + '</div>';
  function openPane(tab) {
    if (tab === 'claude') claudePane(); else if (tab === 'night') nightPane(); else if (tab === 'shortcut') shortcutPane(); else if (tab === 'auto') autoPane(); else if (tab === 'publish') publishPane(); else if (tab === 'devices') devicesPane(); else keyDialog();
  }

  // ---------- Claude through your own subscription (claude_cli.py): plans each stream's clips per channel; off by default
  async function claudePane(msg) {
    const b = $('st-body'); b.innerHTML = 'Loading…'; let c;
    try { c = await request('/claude'); } catch (e) { b.textContent = e.message; return; }
    const s = c.settings, a = c.auth || {}, u = c.usage || {};
    const sel = (id, opts, cur) => '<select id="' + id + '">' + opts.map(([v, n]) => '<option value="' + v + '"' + (String(v) === String(cur) ? ' selected' : '') + '>' + n + '</option>').join('') + '</select>';
    const hours = Array.from({ length: 24 }, (_, h) => [h, String(h).padStart(2, '0') + ':00']);
    const state = !a.installed ? pill('off', 'Claude Code not installed') : !a.logged_in ? pill('warn', 'Not signed in') : c.ready ? pill('ok', 'Ready') : pill('warn', 'Waiting');
    b.innerHTML = '<div class="au-card">' + cardHead('✳ Claude (your subscription)', state) +
      '<small>Uses your own Claude plan through Claude Code on this PC: no API key. One call per stream reads the liveliest talk and picks the clips for each YouTube channel (its brief, different moments each) plus the story clips. Turn on the <b>Claude plans the clips</b> tile in "What runs" to use it. If Claude is not ready or says your limit is reached, the usual AI is used instead.</small>' +
      (a.installed && !a.logged_in ? '<div class="cl-login"><b>Sign in once</b><small>Open PowerShell on this PC, run the command below and sign in with your Claude account in the browser. Then press Check again.</small><code>claude auth login</code></div>' : '') +
      '<label class="au-sw"><input type="checkbox" id="cl-on"' + (s.enabled ? ' checked' : '') + '><span><b>Use Claude</b></span></label>' +
      '<div class="kd-row"><label>Model ' + sel('cl-model', [['sonnet', 'Sonnet (lighter on your plan)'], ['opus', 'Opus (best picks)'], ['haiku', 'Haiku (lightest)']], s.model) + '</label>' +
      '<label>Effort ' + sel('cl-effort', [['low', 'Low'], ['medium', 'Medium'], ['high', 'High']], s.effort) + '</label>' +
      '<label>Calls a day <input id="cl-cap" type="number" min="0" max="50" value="' + s.daily_cap + '" style="width:70px"></label></div>' +
      '<label class="au-sw"><input type="checkbox" id="cl-night"' + (s.night_only ? ' checked' : '') + '><span>Only at night, so it never uses your plan while you work</span></label>' +
      '<div class="kd-row"><label>From ' + sel('cl-from', hours, s.night_from) + '</label><label>to ' + sel('cl-to', hours, s.night_to) + '</label></div>' +
      '<small>Today: ' + (u.calls_today || 0) + ' of ' + s.daily_cap + ' calls.' + (c.why && s.enabled ? ' ' + esc(c.why) : '') + '</small></div>' +
      '<div class="kd-row st-foot"><button type="button" class="primary" data-cl="save">Save</button><button type="button" class="mt-link" data-cl="test"' + (c.ready ? '' : ' disabled') + '>Test (uses 1 call)</button>' +
      '<button type="button" class="mt-link" data-cl="check">Check again</button><span class="muted" id="cl-note">' + esc(msg || '') + '</span></div>';
  }
  async function claudeAction(a) {
    const note = t => { const n = $('cl-note'); if (n) n.textContent = t; };
    try {
      if (a === 'check') return claudePane();
      if (a === 'save') {
        await request('/claude', { enabled: $('cl-on').checked, model: $('cl-model').value, effort: $('cl-effort').value, daily_cap: Number($('cl-cap').value),
          night_only: $('cl-night').checked, night_from: Number($('cl-from').value), night_to: Number($('cl-to').value) });
        return claudePane('✓ Saved');
      }
      if (a === 'test') { note('Asking Claude…'); const r = await request('/claude/test', {}); return claudePane('✓ Claude answered: ' + ((r.answer && r.answer.note) || 'ok')); }
    } catch (e) { note('✗ ' + e.message); }
  }
  // ---------- Overnight (overnight.py): finished streams of the creators you tick are clipped at night, then wait in Discord review
  async function nightPane(msg) {
    const b = $('st-body'); b.innerHTML = 'Loading…'; let o;
    try { o = await request('/overnight'); } catch (e) { b.textContent = e.message; return; }
    const s = o.settings, picked = new Set(s.creators || []);
    const hours = Array.from({ length: 24 }, (_, h) => '<option value="' + h + '"' + (h === s.hour ? ' selected' : '') + '>' + String(h).padStart(2, '0') + ':00</option>').join('');
    b.innerHTML = '<div class="au-card">' + cardHead('🌙 Overnight clipping', s.enabled ? pill('ok', 'On') : pill('off', 'Off')) +
      '<small>At the hour you pick, each creator you tick is checked for a finished stream that was not clipped yet (Twitch past streams or YouTube live streams, from the last ' + s.lookback_hours + ' hours). One run per creator goes into the processing queue with that creator\'s saved layout and style, the Smart pipeline, and Claude\'s plan when Claude is set up. The clips wait in the Discord review: nothing is posted without you.</small>' +
      '<label class="au-sw"><input type="checkbox" id="on-on"' + (s.enabled ? ' checked' : '') + '><span><b>Clip new streams overnight</b></span></label>' +
      '<div class="kd-row"><label>At <select id="on-hour">' + hours + '</select></label>' +
      '<label>Clips per channel <input id="on-count" type="number" min="0" max="12" value="' + s.count + '" style="width:64px"></label>' +
      '<label>Story clips <input id="on-stories" type="number" min="0" max="3" value="' + s.stories + '" style="width:64px"></label>' +
      '<label class="au-sw"><input type="checkbox" id="on-hype"' + (s.hype ? ' checked' : '') + '><span>Hype edit</span></label></div>' +
      '<b class="on-h">Creators</b><div class="on-creators">' + ((o.creators || []).map(c => '<label class="au-sw"><input type="checkbox" class="on-c" value="' + esc(c.id) + '"' + (picked.has(c.id) ? ' checked' : '') + '><span>' + esc(c.name) + '</span></label>').join('') ||
        '<small>No creators saved yet: add them on the Creators page.</small>') + '</div>' +
      ((o.last || []).length ? '<small>Last check queued: ' + o.last.map(x => esc(x.creator) + ' · ' + esc(x.title || '')).join('; ') + '</small>' : '') + '</div>' +
      '<div class="kd-row st-foot"><button type="button" class="primary" data-on="save">Save</button><button type="button" class="mt-link" data-on="run">Check now</button><span class="muted" id="on-note">' + esc(msg || '') + '</span></div>';
  }
  async function nightAction(a) {
    const note = t => { const n = $('on-note'); if (n) n.textContent = t; };
    try {
      const body = { enabled: $('on-on').checked, hour: Number($('on-hour').value), count: Number($('on-count').value), stories: Number($('on-stories').value),
        hype: $('on-hype').checked, creators: [...document.querySelectorAll('.on-c')].filter(x => x.checked).map(x => x.value) };
      await request('/overnight', body);
      if (a === 'save') return nightPane('✓ Saved');
      note('Checking the ticked creators…'); const r = await request('/overnight/run', {});
      return nightPane(r.queued.length ? '✓ Queued ' + r.queued.length + ': ' + r.queued.map(x => x.creator).join(', ') : 'Nothing new to clip right now.');
    } catch (e) { note('✗ ' + e.message); }
  }
  // ---------- Other devices: use Clipynator from a phone, tablet or laptop on the same Wi-Fi (phone.py)
  async function devicesPane() {
    const b = $('st-body'); b.innerHTML = 'Loading…'; let p;
    try { p = await request('/phone/status'); } catch (e) { b.textContent = 'This is only available on the PC itself.'; return; }
    const url = (p.urls || [])[0] || '';
    const state = !p.enabled ? pill('off', 'Off') : p.restart_needed ? pill('warn', 'Restart needed') : pill('ok', 'On');
    b.innerHTML = '<p class="muted st-lead">Use Clipynator from a phone, tablet or laptop on the same Wi-Fi. Each device signs in once with a 6-digit PIN. Keys, passwords and account connections can only be changed on this PC.</p>' +
      '<div class="au-card">' + cardHead('Access from other devices', state) +
      '<label class="au-sw"><input type="checkbox" id="dv-on"' + (p.enabled ? ' checked' : '') + '><span>Allow other devices on this Wi-Fi</span></label>' +
      (p.restart_needed ? '<small class="st-warn">Restart Clipynator to apply this. Windows may ask once to allow Python on private networks: choose <b>Allow</b>.</small>' : '') + '</div>' +
      (p.enabled ? '<div class="au-card"><b>1 · Open this address on the other device</b>' +
        '<div class="dv-row"><code class="dv-url">' + esc(url || 'No Wi-Fi address found') + '</code>' + (url ? '<button type="button" class="mini-btn" id="dv-copy">Copy</button>' : '') + '</div>' +
        '<b>2 · Enter the PIN</b><div class="dv-row"><span class="dv-pin" id="dv-pin">••• •••</span><button type="button" class="mini-btn" id="dv-show">Show</button></div>' +
        '<small>The PIN stays hidden so it doesn\'t show up on screen shares or recordings. It hides itself again after 20 seconds.</small>' +
        '<div class="kd-row"><button type="button" class="mini-btn" id="dv-newpin">New PIN</button><small>Signs every other device out.</small></div></div>' : '');
    $('dv-on').onchange = async e => {
      if (e.target.checked && !confirm('Allow other devices on this Wi-Fi?\n\nAnyone on your network who has the PIN can open Clipynator, see your clips and publish them. Keys, passwords and account connections stay on this PC.')) { e.target.checked = false; return; }
      await request('/phone/lan', { on: e.target.checked }); devicesPane();
    };
    let hideT;
    const sh = $('dv-show'); if (sh) sh.onclick = () => {
      const el = $('dv-pin'), showing = sh.textContent === 'Hide'; clearTimeout(hideT);
      if (showing) { el.textContent = '••• •••'; sh.textContent = 'Show'; return; }
      el.textContent = String(p.pin).replace(/^(\d{3})/, '$1 '); sh.textContent = 'Hide';
      hideT = setTimeout(() => { if ($('dv-pin')) { $('dv-pin').textContent = '••• •••'; sh.textContent = 'Show'; } }, 20000);
    };
    const cp = $('dv-copy'); if (cp) cp.onclick = async () => { try { await navigator.clipboard.writeText(url); cp.textContent = '✓ Copied'; } catch (e) { cp.textContent = 'Select and copy'; } setTimeout(() => { cp.textContent = 'Copy'; }, 1500); };
    const np = $('dv-newpin'); if (np) np.onclick = async () => { if (!confirm('Make a new PIN? Every phone, tablet or laptop that is signed in now will have to enter the new one.')) return; await request('/phone/newpin', {}); devicesPane(); };
  }
  // ---------- Automation: watch folder, webhook, words to avoid
  async function autoPane() {
    const b = $('st-body'); b.innerHTML = 'Loading…'; let s = {};
    try { s = await request('/automation'); } catch (e) { b.textContent = e.message; return; }
    b.innerHTML = '<div class="au-card"><label class="au-sw"><input type="checkbox" id="au-on"' + (s.watch_on ? ' checked' : '') + '><span><b>📂 Watch a folder</b></span></label>' +
      '<small>Drop a finished recording into this folder and clips are made by themselves, even overnight. Status: <b id="au-status">' + esc(s.status || 'off') + '</b>' + (s.last ? ' · last: ' + esc(s.last) : '') + '</small>' +
      '<input id="au-folder" placeholder="Full folder path, e.g. D:\Recordings" value="' + esc(s.watch_folder || '') + '">' +
      '<div class="kd-row"><label>Clips per video <input id="au-count" type="number" min="1" max="12" value="' + (s.watch_count || 4) + '" style="width:70px"></label>' +
      '<label>Mode <select id="au-mode"><option value="fast"' + (s.watch_mode === 'fast' ? ' selected' : '') + '>Fast</option><option value="balanced"' + (s.watch_mode === 'balanced' ? ' selected' : '') + '>Balanced</option><option value="deep"' + (s.watch_mode === 'deep' ? ' selected' : '') + '>Best</option></select></label></div></div>' +
      '<div class="au-card"><b>🔔 Tell me when a clip is ready</b><small>A web address (Discord webhook, Zapier, your own script). It gets only the title, hook, score and hashtags; the video is never sent.</small>' +
      '<input id="au-hook" type="password" autocomplete="off" placeholder="https://… (leave empty for none)" value="' + esc(s.webhook_url || '') + '"></div>' +
      '<div class="au-card"><b>🚫 Words to avoid</b><small>A clip whose title, hook, description or captions contain one of these gets a red "Check before posting" tag.</small>' +
      '<textarea id="au-banned" rows="3" placeholder="one word per line or separated by commas">' + esc((s.banned || []).join(', ')) + '</textarea></div>' +
      '<div class="kd-row st-foot"><button type="button" class="primary" data-au="save">Save</button><span class="muted" id="au-note"></span></div>';
  }
  // ---------- Auto-publish: Discord review bot + YouTube upload (autopost.py, discord_bot.py)
  async function publishPane(check) {
    const b = $('st-body'); if (!b) return; b.innerHTML = 'Loading…'; let s;
    try { s = await request('/autopost/status' + (check ? '?check=1' : '')); } catch (e) { b.textContent = e.message; return; }
    let ins = { channels: [] };
    try { ins = await fetch('/insights').then(r => (r.ok ? r.json() : ins)); } catch (e) { /* no results yet */ }
    const insOf = id => (ins.channels || []).find(x => x.id === id) || { brief: '', lines: [], uploads: 0 };
    const d = s.discord, y = s.youtube, c = s.settings, tk = s.tiktok || {}, chans = y.channels || [];
    const dOk = d.state === 'ready' && d.channel;
    const dState = dOk ? pill('ok', 'Online') : d.state === 'connecting' ? pill('warn', 'Connecting…') : d.token_saved ? pill('warn', 'Not connected') : pill('off', 'Not set up');
    const yState = y.connected ? pill('ok', 'Connected') : y.app_saved ? pill('warn', 'Not connected') : pill('off', 'Not set up');
    const tState = tk.connected ? pill('ok', 'Connected') : tk.app_saved ? pill('warn', 'Not connected') : pill('off', 'Not set up');
    // the key fields stay folded away once a service works, and never show on another device (they are PC-only)
    // a Google app's fields: same redirect URI for every app (with a copy button); the ID and secret go to the credential store
    const appFields = lead => '<small>' + lead + '</small><div class="yt-uri"><small>Redirect URI to add in Google Cloud:</small><code>' + esc(y.redirect) + '</code>' +
      '<button type="button" class="mt-link" data-ap="copyuri" data-uri="' + esc(y.redirect) + '">Copy</button></div>' +
      '<input class="yt-app-cid" autocomplete="off" placeholder="Client ID (…apps.googleusercontent.com)"><input class="yt-app-secret" type="password" autocomplete="off" placeholder="Client secret">';
    const ytRow = ch => {
      const data = ' data-id="' + esc(ch.id) + '" data-name="' + esc(ch.name) + '"';
      return '<div class="yt-chan' + (ch.default ? ' on' : '') + '"><span class="yt-chan-name">▶ ' + esc(ch.name) + '</span>' +
        (ch.default ? '<span class="yt-def">Default</span>' : '') + (ch.own_app ? '<span class="yt-own">Own Google app</span>' : '') +
        (ch.sign_in ? '<span class="st-pill warn">Sign in again</span>' : '') +
        (ON_PC ? '<span class="yt-chan-act"><button type="button" class="mt-link' + (ch.sign_in ? ' yt-signin' : '') + '" data-ap="ytsignin"' + data + '>Sign in again</button>' +
          (ch.default ? '' : '<button type="button" class="mt-link" data-ap="ytdefault"' + data + '>Make default</button>') +
          '<button type="button" class="mt-link" data-ap="ytremove"' + data + '>Remove</button></span>' +
          (ch.sign_in ? '<small class="st-warn yt-why">' + (ch.expired ? 'Google no longer accepts the sign-in of ' + esc(ch.name) + ' (it expired or was revoked). Uploads wait until you press Sign in again.'
            : esc(ch.name) + ' now uses ' + (ch.own_app ? 'its own Google app' : 'the main Google app') + '. Its sign-in belonged to the other app, so uploads wait until you press Sign in again.') + '</small>' : '') +
          '<details class="yt-app"><summary>' + (ch.own_app ? 'Change its own Google app' : 'Use its own Google app') + '</summary>' +
          appFields('Its own Google app gives this channel its own daily upload limit (API quota). After saving, sign this channel in again.') +
          '<div class="kd-row"><button type="button" class="primary" data-ap="ytappset"' + data + '>Save</button>' +
          (ch.own_app ? '<button type="button" class="mt-link" data-ap="ytappclear"' + data + '>Use the main app instead</button>' : '') + '</div></details>' : '') +
        briefBox(ch, data) + '</div>';
    };
    // the channel's brief (the AI follows it when it writes posts for this channel) and what its numbers say
    const briefBox = (ch, data) => {
      const i = insOf(ch.id), lines = i.lines || [];
      return '<details class="yt-brief"' + (i.brief ? '' : '') + '><summary>Channel brief' + (i.brief ? ' <span class="yt-def">Set</span>' : '') + '</summary>' +
        '<p class="muted">Who the channel is for, its tone, what works and what to avoid. The AI follows it when it writes titles and descriptions for ' + esc(ch.name) + '.</p>' +
        '<textarea class="yt-brief-text" rows="5" maxlength="1200" placeholder="e.g. Hindi + English gaming audience. Short punchy titles with the streamer name first. Funny fails do best. No swearing in titles.">' + esc(i.brief || '') + '</textarea>' +
        '<div class="kd-row"><button type="button" class="primary" data-ap="ytbrief"' + data + '>Save brief</button>' +
        '<button type="button" class="mt-link" data-ap="ytsuggest"' + data + '>Fill from results</button></div>' +
        (lines.length ? '<div class="yt-ins"><b>What the numbers say</b>' + lines.map(l => '<small>' + esc(l) + '</small>').join('') + '</div>'
          : '<small class="muted">' + (i.uploads ? i.uploads + ' upload' + (i.uploads === 1 ? '' : 's') + ' with views so far: results show from 4.' : 'No results yet: press "Update stats" in My clips after a few uploads.') + '</small>') +
        '</details>';
    };
    const keys = (open, label, inner) => ON_PC ? '<details class="st-creds"' + (open ? ' open' : '') + '><summary>' + label + '</summary>' + inner + '</details>' : '';
    const err = e => e ? '<small class="st-warn">' + esc(e) + '</small>' : '';
    b.innerHTML = '<p class="muted st-lead">Good new clips are posted in your Discord with <b>Publish / Edit / Skip</b>. Nothing reaches YouTube or TikTok until you tap Publish.</p>' +
      '<div class="au-card">' + cardHead('Discord review bot', dState) +
      '<small>' + (dOk ? 'In <b>' + esc(d.guild) + '</b> · ' + esc(d.channel) : 'Posts each good clip for you to approve.') + '</small>' + err(d.error) +
      (d.invite_url ? '<div class="kd-row"><a class="kd-go" href="' + esc(d.invite_url) + '" target="_blank" rel="noopener">Add the bot to a server ↗</a></div>' : '') +
      keys(!d.token_saved, d.token_saved ? 'Replace the bot token' : 'Set up',
        '<input id="ap-token" type="password" autocomplete="off" placeholder="Bot token (Developer Portal › Bot › Reset Token)"><div class="kd-row"><button type="button" class="primary" data-ap="token">Save token</button></div>') + '</div>' +
      '<div class="au-card">' + cardHead('YouTube', yState) +
      '<small>' + (chans.length > 1 ? 'You pick the channel each time you upload, in the app and in Discord. The default one is picked for you.'
        : y.connected ? 'Uploads go to <b>' + esc(y.channel || 'your channel') + '</b>.' : 'Connect your channel so Publish can upload Shorts.') + '</small>' + err(y.error) +
      (chans.length ? '<div class="yt-chans">' + chans.map(ytRow).join('') + '</div>' : '') +
      (ON_PC ? '<div class="kd-row">' + (y.app_saved ? '<button type="button" class="' + (y.connected ? 'mini-btn' : 'primary') + '" data-ap="' + (y.connected ? 'ytaddtoggle' : 'connect') + '"' + (y.connected ? ' aria-expanded="false"' : '') + '>' + (y.connected ? '+ Add another channel' : 'Connect YouTube') + '</button>' : '') + (y.app_saved ? '<button type="button" class="mt-link" data-ap="check">Check connection</button>' : '') + '</div>' +
        (y.connected && y.app_saved ? '<div class="yt-add" id="yt-add" hidden><small>Sign in with Google and pick the account or brand channel. Picking one that is already here signs it in again.</small>' +
          '<div class="kd-row"><button type="button" class="mini-btn" data-ap="connect">With the main Google app</button><button type="button" class="mini-btn" data-ap="ytaddnew">With a new Google app</button></div>' +
          '<div class="yt-app-form" id="yt-add-new" hidden>' + appFields('Its own Google app gives the new channel its own daily upload limit. Enter the app first, then sign in.') +
          '<div class="kd-row"><button type="button" class="primary" data-ap="ytaddgo">Save and sign in</button></div></div></div>' : '') : '') +
      '<small class="yt-note" id="ap-ytnote" role="status"></small>' +
      keys(!y.app_saved, y.app_saved ? 'Change the Google client' : 'Set up',
        '<small>Redirect URI to register in Google Cloud: <code>' + esc(y.redirect) + '</code></small><input id="ap-cid" autocomplete="off" placeholder="Client ID (…apps.googleusercontent.com)"><input id="ap-secret" type="password" autocomplete="off" placeholder="Client secret">' +
        '<div class="kd-row"><button type="button" class="primary" data-ap="ytapp">Save client</button></div>') + '</div>' +
      '<div class="au-card">' + cardHead('TikTok drafts', tState) +
      '<small>' + (tk.connected ? 'Clips go to the TikTok inbox' + (tk.name ? ' of <b>' + esc(tk.name) + '</b>' : '') + '; you post from your phone.' : 'Send clips to your TikTok inbox and post them from your phone.') + '</small>' + err(tk.error) +
      (ON_PC ? '<div class="kd-row">' + (tk.app_saved ? '<button type="button" class="' + (tk.connected ? 'mini-btn' : 'primary') + '" data-ap="ttconnect">' + (tk.connected ? 'Reconnect' : 'Connect TikTok') + '</button>' : '') + (tk.app_saved ? '<button type="button" class="mt-link" data-ap="check">Check connection</button>' : '') + '</div>' : '') +
      keys(!tk.app_saved, tk.app_saved ? 'Change the TikTok app' : 'Set up',
        '<small>Needs a TikTok developer app with Login Kit and Content Posting API. Redirect URI: <code>' + esc(y.redirect) + '</code></small><input id="ap-tkey" autocomplete="off" placeholder="Client key"><input id="ap-tsecret" type="password" autocomplete="off" placeholder="Client secret">' +
        '<div class="kd-row"><button type="button" class="primary" data-ap="ttapp">Save app</button></div>') + '</div>' +
      '<div class="st-h2">Review and alerts</div>' +
      '<div class="au-card"><label class="au-sw"><input type="checkbox" id="ap-on"' + (c.enabled ? ' checked' : '') + '><span><b>Send new clips for review</b><small>Good clips from Create clips and live clipping are posted to Discord.</small></span></label>' +
      '<div class="st-fields"><label>Minimum score<input id="ap-min" type="number" min="0" max="99" value="' + c.min_score + '"></label>' +
      '<label>' + (y.several_apps ? 'Uploads per day, per Google app' : 'Uploads per day') + '<input id="ap-cap" type="number" min="1" max="100" value="' + c.daily_cap + '"></label>' +
      '<label>Publish as<select id="ap-priv"><option value="public"' + (c.privacy === 'public' ? ' selected' : '') + '>Public</option><option value="unlisted"' + (c.privacy === 'unlisted' ? ' selected' : '') + '>Unlisted</option><option value="private"' + (c.privacy === 'private' ? ' selected' : '') + '>Private</option></select></label></div>' +
      '<small>' + (y.apps_today ? 'Published today: ' + y.apps_today.map(p => p.today + ' on ' + esc(p.label)).join(', ') + ' · daily limit ' + c.daily_cap + ' per Google app'
        : 'Published today: ' + s.today + ' · daily limit ' + c.daily_cap) + '</small></div>' +
      '<div class="au-card"><label class="au-sw"><input type="checkbox" id="ap-live"' + (c.live_alerts !== false ? ' checked' : '') + '><span><b>Live alerts in Discord</b><small>When a creator goes live, #' + esc(c.live_channel || 'live-alerts') + ' gets one message with a Start auto-clipping button.</small></span></label></div>' +
      '<div class="kd-row st-foot"><button type="button" class="primary" data-ap="save">Save</button><button type="button" class="mini-btn" data-ap="test">Send my latest clip to Discord</button><span class="muted" id="ap-note"></span></div>';
  }
  async function publishAction(a, el) {
    const yt = a === 'connect' || a === 'copyuri' || (a.startsWith('yt') && a !== 'ytapp');      // YouTube channel actions answer inside the YouTube card
    const note = t => { const n = (yt && $('ap-ytnote')) || $('ap-note'); if (n) n.textContent = t; };
    const id = el && el.dataset.id, name = (el && el.dataset.name) || 'this channel';
    try {
      if (a === 'token') { const v = $('ap-token').value.trim(); if (!v) return note('Paste the token first.'); await request('/autopost/discord-token', { token: v }); note('Saved. Connecting…'); setTimeout(() => publishPane(), 4000); return; }
      if (a === 'ytapp') { await request('/autopost/youtube-app', { client_id: $('ap-cid').value.trim(), client_secret: $('ap-secret').value.trim() }); publishPane(); return; }
      if (a === 'connect') { const r = await request('/autopost/channels/signin', {}); window.open(r.url, '_blank', 'noopener'); note('Finish in the new tab: pick the Google account or brand channel, allow access, then press Check connection.'); return; }
      if (a === 'ytaddtoggle') { const box = $('yt-add'); box.hidden = !box.hidden; el.setAttribute('aria-expanded', String(!box.hidden)); note(''); return; }
      if (a === 'ytaddnew') { $('yt-add-new').hidden = false; el.classList.add('on'); note('Enter the new Google app, then press Save and sign in.'); return; }
      if (a === 'copyuri') { try { await navigator.clipboard.writeText(el.dataset.uri); el.textContent = '✓ Copied'; } catch (e) { el.textContent = 'Select and copy'; } setTimeout(() => { if (el.isConnected) el.textContent = 'Copy'; }, 1500); return; }
      const box = el && el.closest('.yt-app, .yt-app-form'), app = box ? { client_id: box.querySelector('.yt-app-cid').value.trim(), client_secret: box.querySelector('.yt-app-secret').value.trim() } : {};
      if ((a === 'ytaddgo' || a === 'ytappset') && (!app.client_id || !app.client_secret)) { note('Paste the client ID and the client secret first.'); return; }
      if (a === 'ytaddgo') { el.disabled = true; note('Saving the app…'); const r = await request('/autopost/channels/signin', { new_app: true, ...app }); window.open(r.url, '_blank', 'noopener'); el.disabled = false; note('✓ App saved. Finish in the new tab: pick the account or brand channel for the new channel, allow access, then press Check connection.'); return; }
      if (a === 'ytappset') { el.disabled = true; note('Saving…'); await request('/autopost/channels/app', { id, ...app }); await publishPane(); note('✓ ' + name + ' now uses its own Google app. Press Sign in again on ' + name + ': its old sign-in belonged to the main app, so uploads to it wait until then.'); return; }
      if (a === 'ytappclear') {
        if (!confirm('Use the main Google app for ' + name + '?\n\nIts own app is forgotten here (it stays in Google Cloud). ' + name + ' then shares the main app\'s daily limit, and you sign it in again.')) return;
        el.disabled = true; note('Saving…'); await request('/autopost/channels/app/clear', { id }); await publishPane(); note('✓ ' + name + ' uses the main Google app again. Press Sign in again on ' + name + '.'); return;
      }
      if (a === 'ytsignin') { const r = await request('/autopost/channels/signin', { id }); window.open(r.url, '_blank', 'noopener'); note('Finish in the new tab: pick the account that owns ' + name + ', allow access, then press Check connection.'); return; }
      if (a === 'ytbrief' || a === 'ytsuggest') {
        const box = el.closest('.yt-brief'), ta = box && box.querySelector('.yt-brief-text');
        if (!ta) return;
        if (a === 'ytsuggest') {
          const r = await fetch('/insights/suggest?channel=' + encodeURIComponent(id) + '&name=' + encodeURIComponent(name)).then(x => x.json());
          if (!r.text) return note('Not enough results for ' + name + ' yet: it needs at least 4 uploads with views (press "Update stats" in My clips).');
          ta.value = (ta.value.trim() ? ta.value.trim() + '\n\n' : '') + r.text; note('Filled in from ' + name + '\'s results. Check it, then press Save brief.'); return;
        }
        el.disabled = true; note('Saving…'); await request('/insights/brief', { channel: id, text: ta.value }); el.disabled = false;
        note(ta.value.trim() ? '\u2713 Brief saved for ' + name + '. New posts for it follow the brief.' : '\u2713 Brief removed for ' + name + '.'); return;
      }
      if (a === 'ytdefault') { el.disabled = true; note('Saving…'); await request('/autopost/channels/default', { id }); await publishPane(); note('✓ ' + name + ' is now the default channel.'); return; }
      if (a === 'ytremove') {
        if (!confirm('Remove ' + name + '?\n\nClipynator stops uploading to this channel and forgets its sign-in. Videos already on YouTube stay there.')) return;
        el.disabled = true; note('Removing…'); await request('/autopost/channels/remove', { id }); await publishPane(); note('✓ Removed ' + name + '.'); return;
      }
      if (a === 'ttapp') { await request('/autopost/tiktok-app', { client_key: $('ap-tkey').value.trim(), client_secret: $('ap-tsecret').value.trim() }); publishPane(); return; }
      if (a === 'ttconnect') { const r = await request('/social/connect/tiktok', {}); window.open(r.url, '_blank', 'noopener'); note('Finish in the new tab, then press Check connection.'); return; }
      if (a === 'check') { publishPane(true); return; }
      if (a === 'save') { await request('/autopost/settings', { live_alerts: $('ap-live').checked, enabled: $('ap-on').checked, min_score: Number($('ap-min').value), daily_cap: Number($('ap-cap').value), privacy: $('ap-priv').value }); note('✓ Saved'); return; }
      if (a === 'test') { note('Writing the title and description…'); const r = await request('/autopost/test', {}); note('✓ Sent. Check #clip-review in a few seconds (review ' + r.review + ').'); }
    } catch (e) { note('✗ ' + e.message); if (el && el.isConnected) el.disabled = false; }
  }
  async function autoSave() {
    const note = t => { const n = $('au-note'); if (n) n.textContent = t; };
    note('Saving…');
    try {
      const s = await request('/automation', { watch_folder: $('au-folder').value.trim(), watch_on: $('au-on').checked, watch_count: Number($('au-count').value) || 4, watch_mode: $('au-mode').value, webhook_url: $('au-hook').value.trim(), banned: $('au-banned').value });
      note('✓ Saved' + (s.watch_on ? ' · watching ' + s.watch_folder : ''));
    } catch (e) { note('✗ ' + e.message); }
  }

  function shortcutPane() {
    $('st-body').innerHTML = '<p class="muted">Come back to Clipynator in one click. The shortcut opens it if it is running and starts it if not.</p>' +
      '<div class="kd-grid"><button type="button" class="kd-p" data-sc="desk"><b>🖥 Desktop + Start Menu</b><small>An icon on your Desktop and in the Start Menu (Windows), or on the Desktop (Mac / Linux).</small></button>' +
      '<button type="button" class="kd-p" data-sc="app"><b>⬇ Install as an app</b><small>Its own window and taskbar icon from Chrome or Edge, no browser tabs.</small></button></div><p class="muted" id="sc-note"></p>';
  }
  async function shortcutAction(kind) {
    const note = t => { const n = $('sc-note'); if (n) n.innerHTML = t; };
    if (kind === 'desk') { note('Making it…'); try { const r = await request('/shortcut', {}); note(r.made && r.made.length ? '✓ ' + esc(r.note) : '✗ ' + esc(r.note)); } catch (e) { note('✗ ' + esc(e.message)); } return; }
    if (installPrompt) { installPrompt.prompt(); const c = await installPrompt.userChoice.catch(() => ({})); note(c.outcome === 'accepted' ? '✓ Installed. Find Clipynator in your Start Menu / apps.' : 'Not installed.'); installPrompt = null; return; }
    note('In Chrome: menu <b>⋮</b> → <b>Cast, save and share</b> → <b>Install page as app</b>. In Edge: menu <b>…</b> → <b>Apps</b> → <b>Install this site as an app</b>.');
  }
  function addSidebarItem() {
    const side = document.querySelector('aside.sidebar'); if (!side || $('side-settings')) return;
    const navs = side.querySelectorAll('.nav'); const last = navs[navs.length - 1]; if (!last) return;
    const b = document.createElement('button'); b.type = 'button'; b.className = 'nav'; b.id = 'side-settings'; b.innerHTML = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1L7 17M17 7l2.1-2.1"/></svg>Settings';
    b.onclick = () => settingsDialog('key');
    window.openSettings = tab => settingsDialog(tab || 'key');      // e.g. the publishing card in My clips opens 'publish'
    const campaigns = $('side-campaigns');
    if (campaigns) campaigns.before(b); else last.after(b);
  }

  // ---------- API key pane
  function keyDialog() {
    const d = $('key-dialog');
    $('st-body').innerHTML = '<p class="muted">A free key lets an online AI do the thinking (picking moments, hooks, titles, spelling) so a slow PC still feels fast. Only the <b>text</b> of a clip is sent; your video and audio stay on this PC. You can switch it off any time.</p>' +
      '<div class="kd-grid" id="kd-grid">Loading…</div><div class="kd-steps" id="kd-steps" hidden></div>';
    request('/llm/settings').then(s => {
      const order = ['groq', 'gemini', 'nvidia', 'xai', 'openrouter', 'openai', 'lmstudio'], pr = s.presets || {};
      $('kd-grid').innerHTML = order.filter(k => pr[k]).map(k => '<button type="button" class="kd-p" data-prov="' + k + '"><b>' + esc(pr[k].label) + '</b><small>' + esc(pr[k].free || '') + '</small></button>').join('');
      d.dataset.presets = JSON.stringify(pr);
      if (s.ready) $('kd-grid').insertAdjacentHTML('beforebegin', '<p class="kd-ok">' + pill('ok', 'Working') + ' ' + '' + esc(s.model) + '</p>');
    }).catch(e => { $('kd-grid').textContent = e.message; });
  }
  function keySteps(k) {
    const d = $('key-dialog'), p = JSON.parse(d.dataset.presets || '{}')[k]; if (!p) return;
    d.dataset.prov = k;
    const st = $('kd-steps'); st.hidden = false;
    st.innerHTML = '<div class="kd-step"><span>1</span><div><b>Get a free key</b><a class="kd-go" href="' + esc(p.key_url) + '" target="_blank" rel="noopener">Open ' + esc(p.label) + ' ↗</a><small>Sign in, press "Create API key", copy it.</small></div></div>' +
      '<div class="kd-step"><span>2</span><div><b>Paste it here</b><input id="kd-key" type="password" autocomplete="off" placeholder="paste the key"></div></div>' +
      '<div class="kd-step"><span>3</span><div><b>Model</b><div class="kd-row"><input id="kd-model" value="' + esc(p.model) + '" placeholder="press Find models"><button type="button" class="mt-link" data-kd="models">Find models</button></div><div id="kd-list" class="kd-list"></div></div></div>' +
      '<div class="kd-row"><button type="button" class="primary" data-kd="save">Save and test</button><span class="muted" id="kd-note"></span></div>';
  }
  async function keyAction(a) {
    const d = $('key-dialog'), p = JSON.parse(d.dataset.presets || '{}')[d.dataset.prov] || {}, note = t => { const n = $('kd-note'); if (n) n.textContent = t; };
    if (a === 'close') { d.close(); return; }
    if (a === 'models') {
      const l = $('kd-list'); l.textContent = 'Asking the provider…';
      try { const r = await request('/llm/models', { base_url: p.base_url, api_key: $('kd-key').value }); l.innerHTML = (r.models || []).slice(0, 40).map(m => '<button type="button" class="kd-m" data-model="' + esc(m) + '">' + esc(m) + '</button>').join('') || 'No models listed.'; }
      catch (e) { l.textContent = e.message; }
      return;
    }
    if (a === 'save') {
      note('Saving and testing…');
      try {
        await request('/llm/settings', { enabled: true, base_url: p.base_url, model: $('kd-model').value.trim(), api_key: $('kd-key').value.trim() });
        const r = await request('/llm/test', {});
        note(r.ok ? '✓ Works (' + r.ms + ' ms). Clips will now use ' + r.model + '.' : '✗ ' + (r.error || 'Did not work. Check the key and the model.'));
        if (r.ok) { $('kd-key').value = ''; const sum = $('mt-key'); if (sum) sum.classList.add('ok'); }
      } catch (e) { note('✗ ' + e.message); }
    }
  }

  document.addEventListener('click', e => {
    if (e.target.closest('[data-qs="close"]')) { try { localStorage.setItem('nc-quick', '1'); } catch (x) { } const q = $('quick-start'); if (q) q.remove(); return; }
    const b = e.target.closest('[data-mode]'); if (b && $('mode')) { $('mode').value = b.dataset.mode; $('mode').dispatchEvent(new Event('change', { bubbles: true })); draw(); return; }
    if (e.target.closest('#mt-what')) { panelOpen = !panelOpen; draw(); return; }
    if (e.target.closest('#mt-reset')) { own = {}; saveOwn(); draw(); return; }
    if (e.target.closest('[data-au="save"]')) { autoSave(); return; }
    const clb = e.target.closest('[data-cl]'); if (clb) { claudeAction(clb.dataset.cl); return; }
    const onb = e.target.closest('[data-on]'); if (onb) { nightAction(onb.dataset.on); return; }
    const apb = e.target.closest('[data-ap]'); if (apb) { publishAction(apb.dataset.ap, apb); return; }
    if (e.target.closest('[data-sc]')) { shortcutAction(e.target.closest('[data-sc]').dataset.sc); return; }
    const f = e.target.closest('[data-feat]'); if (f && cat) { const feat = cat.features.find(x => x.key === f.dataset.feat); const def = feat.modes.includes(mode()); const next = !isOn(feat); if (next === def) delete own[feat.key]; else own[feat.key] = next; saveOwn(); draw(); return; }
    const stt = e.target.closest('[data-st]'); if (stt) { document.querySelectorAll('.st-tabs button').forEach(x => x.classList.toggle('on', x === stt)); openPane(stt.dataset.st); return; }
    const pv = e.target.closest('.kd-p[data-prov]'); if (pv) {   /* only the provider cards: the dialog itself carries data-prov too, so any click inside it used to rebuild the form (wiping the key box) */ document.querySelectorAll('.kd-p').forEach(x => x.classList.toggle('on', x === pv)); keySteps(pv.dataset.prov); return; }
    const mm = e.target.closest('[data-model]'); if (mm) { $('kd-model').value = mm.dataset.model; return; }
    const ka = e.target.closest('[data-kd]'); if (ka) keyAction(ka.dataset.kd);
  });
  document.addEventListener('change', e => { if (e.target && e.target.id === 'mode') { draw(); const p = $('mt-panel'); if (p && !p.hidden) drawPanel(); } });

  // every Make clips request carries the feature tiles you changed
  const wrap = () => {
    if (!window.request || window.request._modes) return;
    const orig = window.request;
    window.request = function (path, body) { if (path === '/make' && body && Object.keys(own).length) body = { ...body, features: { ...own } }; return orig(path, body); };
    window.request._modes = true;
  };

  async function init() {
    ensureBalancedOption(); wrap(); addSidebarItem(); setTimeout(addSidebarItem, 800);
    const ls = $('link-status');      // the default help line under the link box only shows once something happens
    if (ls) { const upd = () => ls.classList.toggle('quiet', /^Frames arrive first/.test(ls.textContent.trim())); upd(); new MutationObserver(upd).observe(ls, { childList: true, characterData: true, subtree: true }); }
    let seen = false; try { seen = localStorage.getItem('nc-quick') === '1'; } catch (e) { }      // first-run quick start: three steps, gone for good after one click
    const row = $('make') && $('make').closest('.url-row');
    if (!seen && row && !$('quick-start')) {
      const q = document.createElement('div'); q.id = 'quick-start'; q.className = 'qs';
      q.innerHTML = '<div class="qs-steps"><span><b>1</b> Paste a video link</span><i>→</i><span><b>2</b> Pick <em>Fast</em></span><i>→</i><span><b>3</b> Press <em>Make clips</em></span></div>' +
        '<small>That is all. Everything else (caption style, layout, Settings) is optional and is applied when you press Make clips.</small><button type="button" data-qs="close">Got it</button>';
      row.before(q);
    }
    const make = document.querySelector('.make-row') || ($('make') && $('make').closest('.url-row'));
    if (!make || $('mode-tiles')) return;
    const box = document.createElement('div'); box.id = 'mode-tiles'; box.className = 'mode-tiles'; make.after(box);
    try { cat = await request('/modes'); } catch (e) { box.remove(); return; }
    draw();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => setTimeout(init, 0)); else setTimeout(init, 0);
})();
