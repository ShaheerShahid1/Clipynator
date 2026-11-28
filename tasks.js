// Background tasks tray (bottom right): edits being applied and uploads going to YouTube run in the background, so the rest of
// the app stays usable. Each task polls its own status URL until it finishes, shows its progress, and calls onDone.
//   window.trackTask({url, label, files, onDone})   url: /status/<job> (re-edits) or /autopost/job/<id> (uploads)
//   window.taskBusy(file) -> true while a task is working on that clip
(function () {
  const tasks = new Map();
  let tray = null;
  const esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  function el() {
    if (tray) return tray;
    tray = document.createElement('div');
    tray.id = 'task-tray';
    tray.className = 'task-tray';
    tray.addEventListener('click', e => {
      const x = e.target.closest('[data-task-close]');
      if (x) { tasks.delete(x.dataset.taskClose); draw(); }
    });
    document.body.append(tray);
    return tray;
  }

  function draw() {
    const t = el();
    t.hidden = !tasks.size;
    t.innerHTML = [...tasks.entries()].map(([id, k]) => {
      const pct = Math.round(100 * (k.progress || 0)), secs = Math.round(((k.end || Date.now()) - k.started) / 1000);
      const state = k.status === 'done' ? '✓' : k.status === 'error' ? '✗' : '⏳';
      const line = k.status === 'error' ? esc(k.error || 'Failed')
        : k.status === 'done' ? (k.link ? '<a href="' + esc(k.link) + '" target="_blank" rel="noopener">' + esc(k.link) + '</a>' : esc(k.doneText || 'Done')) + ' · ' + secs + ' s'
        : esc(k.stage || 'Working') + ' · ' + pct + '% · ' + secs + ' s';
      return '<div class="task ' + k.status + '"><div class="task-head"><b>' + state + ' ' + esc(k.label) + '</b>' +
        (k.status === 'running' ? '' : '<button type="button" class="mt-link" data-task-close="' + esc(id) + '" aria-label="Dismiss">✕</button>') + '</div>' +
        '<small>' + line + '</small>' + (k.status === 'running' ? '<span class="task-bar"><i style="width:' + pct + '%"></i></span>' : '') + '</div>';
    }).join('');
  }

  async function poll(id) {
    const k = tasks.get(id);
    if (!k) return;
    try {
      const r = await (await fetch(k.poll)).json();
      Object.assign(k, { stage: r.stage, progress: r.progress });
      if (r.status === 'done' || r.status === 'error') {
        k.status = r.status; k.error = r.error; k.end = Date.now(); k.link = r.url || ''; k.doneText = r.stage;
        draw();
        try { k.onDone && k.onDone(r); } catch (e) { /* a caller's refresh must not break the tray */ }
        if (r.status === 'done') setTimeout(() => { if (tasks.get(id) === k) { tasks.delete(id); draw(); } }, r.url || r.caption ? 60000 : 12000);
        return;
      }
    } catch (e) { /* the app restarting: keep trying */ }
    draw();
    setTimeout(() => poll(id), 1000);
  }

  window.trackTask = ({ url, label, files, onDone }) => {
    const id = Math.random().toString(36).slice(2);
    tasks.set(id, { poll: url, label, files: files || [], onDone, status: 'running', progress: 0, started: Date.now() });
    draw();
    setTimeout(() => poll(id), 600);
    return id;
  };
  window.taskBusy = file => [...tasks.values()].some(k => k.status === 'running' && k.files.includes(file));
})();
