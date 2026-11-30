"""Overnight: at the hour you pick, each creator you ticked is checked for a finished stream that was not clipped yet, and one Make
clips run per creator is put in the processing queue (with that creator's saved layout and style, the Smart pipeline, and Claude's
plan when Claude is set up). The clips then go to the Discord review as usual: nothing is posted without you. Off by default.
"""
import json
import threading
import time
from pathlib import Path

DEFAULTS = {'enabled': False, 'hour': 3, 'creators': [], 'count': 4, 'stories': 1, 'hype': False, 'lookback_hours': 48}
VOD_TABS = ('tw_vods', 'yt_streams')
_lock = threading.Lock()


def _path(data, name):
    return Path(data) / name


def _read(path, default):
    try:
        got = json.loads(Path(path).read_text(encoding='utf-8'))
        return got if isinstance(got, type(default)) else default
    except (OSError, ValueError):
        return default


def _write(path, value):
    tmp = Path(path).with_suffix('.tmp')
    tmp.write_text(json.dumps(value, indent=1), encoding='utf-8')
    tmp.replace(path)


def clean(s):
    out = dict(DEFAULTS)
    out['enabled'] = s.get('enabled') is True
    out['hype'] = s.get('hype') is True
    out['creators'] = [str(c) for c in (s.get('creators') or []) if isinstance(c, str) and c.isalnum()][:30]
    for key, lo, hi in (('hour', 0, 23), ('count', 0, 12), ('stories', 0, 3), ('lookback_hours', 6, 168)):
        try:
            out[key] = max(lo, min(hi, int(s.get(key, DEFAULTS[key]))))
        except (TypeError, ValueError):
            out[key] = DEFAULTS[key]
    if out['count'] == 0 and out['stories'] == 0:
        out['stories'] = 1
    return out


def settings(data):
    return clean({**DEFAULTS, **_read(_path(data, 'overnight.json'), {})})


def save_settings(data, body):
    s = clean({**settings(data), **(body if isinstance(body, dict) else {})})
    _write(_path(data, 'overnight.json'), s)
    return s


def done(data):
    return _read(_path(data, 'overnight_done.json'), {})


def mark(data, creator_id, video_id, at=None):
    with _lock:
        d = done(data)
        row = d.get(creator_id) if isinstance(d.get(creator_id), dict) else {'videos': []}
        row['videos'] = ([video_id] + [v for v in row.get('videos', []) if v != video_id])[:50]
        row['last'] = at or time.time()
        d[creator_id] = row
        _write(_path(data, 'overnight_done.json'), d)


def pick(items, seen, lookback_hours, now=None):
    """The newest finished stream that is not in `seen` and was published within the look-back (an item without a date counts only
    when it is the newest one). None when there is nothing new."""
    now = now or time.time()
    for k, it in enumerate(items or []):
        if not isinstance(it, dict) or it.get('live') or not it.get('url') or str(it.get('id')) in seen:
            continue
        when = it.get('published')
        if isinstance(when, (int, float)):
            if now - float(when) > lookback_hours * 3600:
                return None                     # newest first: everything after this is older still
        elif k > 0:
            return None
        return it
    return None


def payload(s, creator, item):
    """The Make clips request for one stream: the creator's saved Make settings, then the overnight choices."""
    opts = dict(creator.get('opts') or {})
    body = {**opts, 'url': item['url'], 'count': s['count'], 'stories': s['stories'], 'mode': 'fast', 'creator': creator['id'],
            'features': {'smart_pipeline': True, 'claude_plan': True}}
    if s['hype']:
        body['hype'] = True
    return body


def check(data, enqueue, now=None, force=False):
    """One pass: queue a Make clips run for each ticked creator with a new finished stream. Returns [{'creator', 'title', 'url'}]."""
    import creator_content
    import creators
    s = settings(data)
    if not (s['enabled'] or force):
        return []
    rows = {c.get('id'): c for c in creators.read_store(data) if isinstance(c, dict)}
    seen = done(data)
    queued = []
    for cid in s['creators']:
        c = rows.get(cid)
        if not c:
            continue
        tabs = [t['key'] for t in creator_content.tabs_for(c) if t['key'] in VOD_TABS]
        for key in tabs[:1]:
            try:
                items = creator_content.content(c, key, refresh=True)['items']
            except Exception:      # noqa: BLE001 - one creator's page failing never stops the others
                continue
            got = pick(items, set((seen.get(cid) or {}).get('videos') or []), s['lookback_hours'], now)
            if got:
                enqueue('make', payload(s, c, got), 0)
                mark(data, cid, str(got['id']), now)
                queued.append({'creator': c.get('name') or cid, 'title': got.get('title'), 'url': got['url']})
    return queued


def due(s, last_day, now=None):
    t = time.localtime(now or time.time())
    return s['enabled'] and t.tm_hour == s['hour'] and last_day != time.strftime('%Y-%m-%d', t)


def attach(app, data):
    from fastapi import HTTPException
    state = {'last_day': '', 'last': []}

    def enqueue(kind, body, when):
        app.processing_queue.enqueue(kind, body, when)

    def loop():
        while True:
            time.sleep(600)
            try:
                s = settings(data)
                if due(s, state['last_day']):
                    state['last_day'] = time.strftime('%Y-%m-%d')
                    state['last'] = check(data, enqueue)
            except Exception:      # noqa: BLE001 - the overnight check must never stop the app
                pass

    threading.Thread(target=loop, daemon=True, name='overnight').start()

    @app.get('/overnight')
    def get_overnight():
        import creators
        return {'settings': settings(data), 'last': state['last'],
                'creators': [{'id': c['id'], 'name': c.get('name') or c['id']} for c in creators.read_store(data) if isinstance(c, dict) and c.get('id')]}

    @app.post('/overnight')
    def post_overnight(body: dict):
        return {'settings': save_settings(data, body)}

    @app.post('/overnight/run')
    def run_now():
        try:
            got = check(data, enqueue, force=True)
        except Exception as error:      # noqa: BLE001
            raise HTTPException(500, str(error)[-200:])
        state['last'] = got
        return {'queued': got}
