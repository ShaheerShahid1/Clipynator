"""Creator list: remember streamers, notice when they go live, and start live clipping for them automatically.

The list is stored in data/creators.store. A background thread checks every CHECK_EVERY seconds whether a creator
with "auto" switched on is live (Twitch through Streamlink, YouTube through yt-dlp). When one is, it starts the same
live-clipping session the Live panel uses, with the layout / facecam boxes / caption style saved for that creator.
Only one live session runs at a time (recording + rendering is heavy), so other creators wait for their turn.
Nothing is uploaded; chat is read anonymously, exactly like the Live panel.
"""
import json
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from fastapi import HTTPException, Request

CHECK_EVERY = 60            # seconds between live checks
OFFLINE_AFTER = 2           # a stream counts as ended after this many offline checks in a row (one failed check is not an end)
META = {}                   # creator id -> {'title', 'game'} of their current stream (for the Discord live alert)
API = {}                    # filled by attach(): enable_auto(cid) for the Discord "Start auto-clipping" button
MANUAL_STOP_COOLDOWN = 1800  # after you press Stop, do not restart this creator for 30 minutes
ERROR_COOLDOWN = 300         # after a failed start, wait 5 minutes
from styling import KEYS as STYLE_KEYS
from brands import KEYS as BRAND_KEYS
from hooks import KEYS as HOOK_KEYS
import caption_look
OPT_KEYS = ('aspect','resolution','fps','layout', 'cam', 'cam_auto', 'game', 'top', 'caption_style', 'language', 'clip_every')+STYLE_KEYS+BRAND_KEYS+HOOK_KEYS+caption_look.KEYS


def parse_creator(text):
    """-> dict(platform, ref, url, name). Twitch: name or link. YouTube: @handle, channel link or a link with /@handle."""
    t = (text or '').strip()
    if not t:
        raise ValueError('Type a Twitch name or paste a Twitch / YouTube channel link.')
    if 'youtu' in t:
        m = re.search(r'youtube\.com/(@[\w.\-]{2,60}|channel/UC[A-Za-z0-9_-]{20,24}|c/[\w.\-]{2,60}|user/[\w.\-]{2,60})', t)
        if not m:
            raise ValueError('Paste the YouTube channel link (youtube.com/@name or youtube.com/channel/...), not a video link.')
        path = m.group(1)
        return {'platform': 'youtube', 'ref': path, 'url': 'https://www.youtube.com/' + path,
                'name': path.split('/')[-1].lstrip('@')}
    m = re.search(r'twitch\.tv/([A-Za-z0-9_]{3,25})', t)
    channel = (m.group(1) if m else t.lstrip('#@')).lower()
    if not re.fullmatch(r'[a-z0-9_]{3,25}', channel):
        raise ValueError('Type a Twitch name (like kaicenat), a twitch.tv link, or a YouTube channel link.')
    return {'platform': 'twitch', 'ref': channel, 'url': 'https://twitch.tv/' + channel, 'name': channel}


def live_target(creator):
    """-> ('twitch', channel, url) / ('youtube', video_id, url) when the creator is live right now, else None."""
    if creator['platform'] == 'twitch':
        try:
            r = subprocess.run([sys.executable, '-m', 'streamlink', '--json', creator['url']],
                               capture_output=True, text=True, timeout=40)
            streams = json.loads(r.stdout or '{}').get('streams') or {}
        except (subprocess.TimeoutExpired, ValueError, OSError):
            return None
        if streams:
            meta = json.loads(r.stdout or '{}').get('metadata') or {}
            META[creator['id']] = {'title': str(meta.get('title') or '')[:200], 'game': str(meta.get('category') or '')[:80]}
        return ('twitch', creator['ref'], creator['url']) if streams else None
    try:
        import ytdl
        with ytdl.YDL({'quiet': True, 'no_warnings': True, 'skip_download': True, 'noplaylist': True,
                               'socket_timeout': 20}) as y:
            info = y.extract_info(creator['url'] + '/live', download=False)
    except Exception:
        return None
    if info and info.get('is_live') and re.fullmatch(r'[A-Za-z0-9_-]{11}', str(info.get('id', ''))):
        META[creator['id']] = {'title': str(info.get('title') or '')[:200], 'game': ''}
        return ('youtube', info['id'], 'https://www.youtube.com/watch?v=' + info['id'])
    return None


def match(rows, url='', uploader=''):
    """The saved creator a video belongs to: by the channel in the link (twitch.tv/name, youtube.com/@name), else by the
    video's channel / uploader name. None when it is nobody on the list."""
    u = (url or '').lower()
    for c in rows:
        ref = c['ref'].lower()
        if c['platform'] == 'twitch' and re.search(r'twitch\.tv/' + re.escape(ref) + r'(?:/|$|\?)', u):
            return c
        if c['platform'] == 'youtube' and 'youtu' in u and ('/' + ref + '/' in u + '/' or '/' + ref + '?' in u):
            return c
    flat = lambda s: re.sub(r'[^a-z0-9]', '', str(s or '').lower())
    who = flat(uploader)
    if who:
        for c in rows:
            names = [c['name'], c['ref'].split('/')[-1], c.get('display_name')] + list(c.get('aliases') or [])
            if who in {flat(n) for n in names if n}:
                return c
    return None


# ---------- creator profiles: the name to use in titles and descriptions, other names they go by, their social links
LINKS = (('youtube', 'YouTube', '▶'), ('twitch', 'Twitch', '🟣'), ('kick', 'Kick', '🟢'), ('tiktok', 'TikTok', '🎵'),
         ('instagram', 'Instagram', '📸'), ('x', 'X', '𝕏'), ('discord', 'Discord', '💬'), ('website', 'Website', '🌐'))
HANDLE_URL = {'tiktok': 'https://www.tiktok.com/@{}', 'instagram': 'https://www.instagram.com/{}', 'x': 'https://x.com/{}',
              'twitch': 'https://twitch.tv/{}', 'kick': 'https://kick.com/{}', 'youtube': 'https://www.youtube.com/@{}'}


def clean_profile(body):
    """Validated {'display_name','aliases','links'} from the profile form. Raises ValueError with a plain message."""
    name = ' '.join(str(body.get('display_name') or '').split())[:60]
    raw = body.get('aliases') or []
    aliases = [' '.join(a.split())[:40] for a in (re.split(r'[,\n]', raw) if isinstance(raw, str) else raw) if str(a).strip()][:8]
    links = {}
    given = body.get('links') or {}
    for key, label, _ in LINKS:
        v = str(given.get(key) or '').strip()
        if not v:
            continue
        if re.fullmatch(r'@?[\w.]{2,40}', v) and key in HANDLE_URL:          # a bare @handle
            v = HANDLE_URL[key].format(v.lstrip('@'))
        if not re.fullmatch(r'https?://[^\s<>"]{3,300}', v):
            raise ValueError(f'{label}: paste the full link (https://...) or an @handle.')
        links[key] = v
    return {'display_name': name, 'aliases': aliases, 'links': links}


def profile(c):
    """{'name','aliases','links'} for metadata: the display name (else the channel name) and every link, theirs first."""
    links = {c['platform']: c['url'], **(c.get('links') or {})}
    order = [k for k, _, _ in LINKS]
    camp = c.get('campaign') or {}
    return {'id': c['id'], 'name': c.get('display_name') or c['name'], 'aliases': list(c.get('aliases') or []),
            'links': {k: links[k] for k in order if links.get(k)},
            'campaign': camp.get('rules') if camp.get('on') and camp.get('rules') else None}


def creator_of(rows, settings):
    """The saved creator a clip belongs to: the live session that made it, else its video's channel (@handle first: a channel's
    display name, e.g. "FoltynGaming", can differ from its handle, @FoltynGaming3), else the channel link / name."""
    cid = settings.get('creator')
    if cid:
        for c in rows:
            if c['id'] == cid:
                return c
    return (match(rows, settings.get('channel_page') or '', settings.get('channel_handle') or '')
            or match(rows, settings.get('source_url') or '', settings.get('uploader') or ''))


# ---------- old clips: look up which channel each video came from, once (yt-dlp reads the public page; no API quota)
def _clip_records(data):
    for f in Path(data).glob('*.json'):
        if f.name.count('.') > 1:
            continue
        try:
            j = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if isinstance(j, dict) and isinstance(j.get('settings'), dict) and (j.get('result') or {}).get('status') == 'done':
            yield f, j


def channel_of(url):
    """{'channel_handle','channel_page','uploader'} of a video link, or None when it cannot be read."""
    try:
        import ytdl
        with ytdl.YDL({'quiet': True, 'no_warnings': True, 'skip_download': True, 'socket_timeout': 20}) as y:
            i = y.extract_info(url, download=False, process=False)
    except Exception:      # noqa: BLE001 - private / deleted / offline
        return None
    handle = str(i.get('uploader_id') or '')
    return {'channel_handle': handle if re.fullmatch(r'@?[\w.\-]{2,60}', handle) else '', 'channel_page': str(i.get('uploader_url') or '')[:200],
            'uploader': str(i.get('channel') or i.get('uploader') or '')[:100]}


def backfill_channels(data, limit=40):
    """Save the channel of every clip made from a video link that does not have it yet. Returns how many videos were looked up."""
    todo = {}
    for f, j in _clip_records(data):
        s = j['settings']
        url = str(s.get('source_url') or '')
        if url.startswith('http') and not s.get('channel_checked'):
            todo.setdefault(url, []).append(f)
    looked = 0
    for url, files in list(todo.items())[:limit]:
        info = channel_of(url) or {}
        looked += 1
        for f in files:
            try:
                j = json.loads(f.read_text(encoding='utf-8'))
                s = j['settings']
                s['channel_checked'] = time.time()
                for k in ('channel_handle', 'channel_page'):
                    if info.get(k):
                        s[k] = info[k]
                if info.get('uploader') and not s.get('uploader'):
                    s['uploader'] = info['uploader']
                tmp = f.with_suffix('.chan.tmp')
                tmp.write_text(json.dumps(j, ensure_ascii=False), encoding='utf-8')
                tmp.replace(f)
            except (OSError, ValueError, KeyError):
                continue
    return looked


def clips_of(data, cid):
    """Every finished, current clip of one creator, newest first."""
    rows, out = read_store(data), []
    for f in Path(data).glob('*.json'):
        if f.name.endswith(('.state.json', '.words.json', '.request.json', '.resume.json')):
            continue
        try:
            j = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not isinstance(j, dict) or j.get('superseded_by') or (j.get('result') or {}).get('status') != 'done':
            continue
        if not (Path(data) / (f.stem + '.mp4')).is_file():
            continue
        c = creator_of(rows, j.get('settings') or {})
        if c and c['id'] == cid:
            out.append((f.stat().st_mtime, f.stem))
    return [file for _, file in sorted(out, reverse=True)]


def profile_for(data, url='', uploader='', creator_id=''):
    """The creator's profile: by the creator id a live clip carries, else by the video's channel link / name."""
    rows = read_store(data)
    c = next((r for r in rows if creator_id and r['id'] == creator_id), None) or match(rows, url, uploader)
    return profile(c) if c else None


def live_alerts_on(data):
    try:
        import autopost
        return autopost.settings(data).get('live_alerts', True) is not False
    except Exception:      # noqa: BLE001
        return False


def read_store(data):
    path = Path(data) / 'creators.store'
    try:
        rows = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return rows if isinstance(rows, list) else []


def attach(app, data, live, start_live):
    """Register the /creators routes and start the watcher thread.
    live = dict of LiveSession objects, start_live(target, opts, creator_id) starts one (raises RuntimeError if busy)."""
    path = Path(data) / 'creators.store'   # not *.json: the library and the editor read every data/*.json as a clip record
    lock = threading.RLock()
    runtime = {}   # creator id -> {'live': bool, 'checked': ts, 'session': id, 'wait_until': ts, 'last_live': ts}

    def load():
        return read_store(data)

    def save(rows):
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(path)

    def clip_counts():
        counts, rows = {}, load()
        for f in Path(data).glob('*.json'):
            if f.name.endswith(('.state.json', '.words.json', '.request.json')):
                continue
            try:
                j = json.loads(f.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if not isinstance(j, dict):
                continue
            if j.get('superseded_by') or j.get('result', {}).get('status') != 'done':
                continue
            c = creator_of(rows, j.get('settings') or {})
            if c:
                counts[c['id']] = counts.get(c['id'], 0) + 1
        return counts

    def session_of(cid):
        for s in live.values():
            if getattr(s, 'creator', None) == cid and s.state['status'] in ('starting', 'recording'):
                return s
        return None

    def anything_running():
        return any(s.state['status'] in ('starting', 'recording') for s in live.values())

    def view(rows):
        counts = clip_counts()
        out = []
        for c in rows:
            rt = runtime.get(c['id'], {})
            s = session_of(c['id'])
            status = 'recording' if s else ('live' if rt.get('live') else ('unknown' if not rt.get('checked') else 'offline'))
            out.append({**c, 'status': status, 'session': s.id if s else None, 'checked': rt.get('checked'),
                        'last_live': rt.get('last_live') or c.get('last_live'), 'clips': counts.get(c['id'], 0),
                        'waiting': bool(rt.get('live') and not s and anything_running()),
                        'paused_until': rt.get('wait_until') if rt.get('wait_until', 0) > time.time() else None})
        return out

    def opts_from(body, old=None):
        if body.get('clip_every') is not None:
            from live_session import clip_interval
            try:
                clip_interval(body['clip_every'])
            except ValueError as err:
                raise HTTPException(400, str(err)) from err
        try:
            caption_look.validate(body)
        except ValueError as err:
            raise HTTPException(400, str(err)) from err
        o = dict(old or {})
        for k in OPT_KEYS:
            if body.get(k) is not None:
                o[k] = body[k]
        return o

    def remember_stop_reasons():
        """If a creator's session was stopped by hand, give it a cooldown so the watcher does not restart it at once."""
        for cid, rt in runtime.items():
            sid = rt.get('session')
            s = live.get(sid) if sid else None
            if s and s.state['status'] not in ('starting', 'recording'):
                rt['session'] = None
                if s.state['status'] == 'stopped':
                    rt['wait_until'] = time.time() + MANUAL_STOP_COOLDOWN
                elif s.state['status'] == 'error':
                    rt['wait_until'] = time.time() + ERROR_COOLDOWN

    def check(creator, start=True):
        """Check one creator; start live clipping if they are live and auto is on. Returns True if live."""
        target = live_target(creator)
        with lock:
            remember_stop_reasons()
            cid = creator['id']
            current = next((row for row in load() if row['id'] == cid), None)
            if current is None:
                return False
            rt = runtime.setdefault(cid, {})
            was = rt.get('live')
            rt['checked'] = time.time()
            if target:
                rt['off_count'] = 0
                rt['live'] = True
                rt['last_live'] = time.time()
            else:          # a single failed check is not the end of a stream
                rt['off_count'] = rt.get('off_count', 0) + 1
                if not was or rt['off_count'] >= OFFLINE_AFTER:
                    rt['live'] = False
            events = []
            if rt['live'] and not was:
                events.append('live')
            if was and not rt['live']:
                events.append('ended')
            if target and start and current.get('auto') and not session_of(cid) \
                    and time.time() >= rt.get('wait_until', 0) and not anything_running():
                try:
                    rt['session'] = start_live(target, current.get('opts') or {}, cid)
                    events.append('recording')
                except Exception as e:
                    rt['error'] = str(e)[:160]
                    rt['wait_until'] = time.time() + 60
            has = bool(session_of(cid))
            if rt.get('had_session') and not has and rt['live'] and 'recording' not in events:
                events.append('stopped')         # recording stopped by hand while they are still live
            rt['had_session'] = has or 'recording' in events
            if 'live' in events and 'recording' in events:
                events.remove('recording')       # one update: the live alert already says "recording"
            snapshot = dict(current, auto=bool(current.get('auto')))
        for event in events:          # Discord #live-alerts: one message per stream, updated in place
            try:
                import discord_bot
                discord_bot.live_event(data, event, snapshot, META.get(cid, {}))
            except Exception:      # noqa: BLE001 - alerts never stop clipping
                pass
        return bool(target)

    def enable_auto(cid):
        """The Discord button: switch auto-clip on and check now. Returns 'recording', 'waiting' (another stream is being
        recorded) or 'offline'."""
        with lock:
            rows = load()
            c = find(rows, cid)
            c['auto'] = True
            save(rows)
            runtime.setdefault(cid, {}).pop('wait_until', None)
        live_now = check(c)
        if session_of(cid):
            return 'recording'
        return 'waiting' if live_now else 'offline'
    API['enable_auto'] = enable_auto
    API['session_of'] = lambda cid: session_of(cid)

    def watcher():
        time.sleep(20)       # let the app finish starting
        while True:
            try:
                with lock:
                    rows = load()
                remember_stop_reasons()
                alerts = live_alerts_on(data)
                for c in rows:
                    if c.get('auto') or alerts:          # with live alerts on, everyone is checked (alert + Start button)
                        check(c)
                    time.sleep(1)
            except Exception:
                pass
            time.sleep(CHECK_EVERY)

    threading.Thread(target=watcher, daemon=True, name='creator-watcher').start()

    def backfill_later(delay):
        def run():
            time.sleep(delay)
            try:
                backfill_channels(data)
            except Exception:      # noqa: BLE001 - offline: try again next start
                pass
        threading.Thread(target=run, daemon=True, name='clip-channels').start()
    backfill_later(45)

    @app.get('/creators')
    def creators_list():
        with lock:
            remember_stop_reasons()
            return {'creators': view(load()), 'busy': anything_running(), 'every': CHECK_EVERY}

    @app.post('/creators')
    def creators_add(b: dict):
        try:
            c = parse_creator(str(b.get('url', '')))
        except ValueError as e:
            raise HTTPException(400, str(e))
        with lock:
            rows = load()
            if any(r['platform'] == c['platform'] and r['ref'].lower() == c['ref'].lower() for r in rows):
                raise HTTPException(400, c['name'] + ' is already in your list.')
            if len(rows) >= 30:
                raise HTTPException(400, 'The list holds up to 30 creators. Remove one first.')
            c.update(id=uuid.uuid4().hex[:12], auto=b.get('auto', True) is not False, added=time.time(), opts=opts_from(b))
            rows.append(c)
            save(rows)
        threading.Thread(target=lambda: check(c), daemon=True).start()
        backfill_later(1)            # link clips you already made of them
        return {'id': c['id']}

    def find(rows, cid):
        for r in rows:
            if r['id'] == cid:
                return r
        raise HTTPException(404, 'Creator not found.')

    @app.post('/creators/{cid}/auto')
    def creators_auto(cid: str, b: dict):
        with lock:
            rows = load()
            c = find(rows, cid)
            c['auto'] = bool(b.get('auto'))
            save(rows)
            runtime.setdefault(cid, {}).pop('wait_until', None)
        if c['auto']:
            threading.Thread(target=lambda: check(c), daemon=True).start()
        return {'ok': True}

    @app.post('/creators/{cid}/layout')
    def creators_layout(cid: str, b: dict):
        with lock:
            rows = load()
            c = find(rows, cid)
            c['opts'] = opts_from(b, c.get('opts'))
            save(rows)
        return {'ok': True}

    @app.get('/creators/match')
    def creators_match(url: str = ''):
        """Which saved creator a pasted video is from, with their saved style, so Create clips can use it."""
        rows = load()
        c = match(rows, url)
        if not c and url.startswith(('http://', 'https://')):
            try:          # a plain video link: ask for its channel (Get preview usually fetched it already)
                import prefetch, ytdl
                info, _ = prefetch.get(url, wait=0)
                if not info:
                    prefetch.start(url, lambda o: ytdl.YDL({'noplaylist': True, 'quiet': True, 'no_warnings': True, 'socket_timeout': 20, **o}))
                    info, _ = prefetch.get(url, wait=25)
                if info:
                    c = match(rows, '', info.get('channel') or info.get('uploader') or '')
            except Exception:      # noqa: BLE001 - no match is fine
                c = None
        if not c or not c.get('opts'):
            return {}
        return {'creator': {'id': c['id'], 'name': c['name']}, 'opts': c['opts']}

    @app.post('/creators/{cid}/profile')
    def creators_profile(cid: str, b: dict):
        try:
            p = clean_profile(b)
        except ValueError as e:
            raise HTTPException(400, str(e))
        with lock:
            rows = load()
            c = find(rows, cid)
            c.update(p)
            save(rows)
        return {'ok': True, 'profile': profile(c)}

    # ---------- campaign rules (campaign_rules.py): a guideline document read into tags + DO / DON'T lists
    @app.post('/creators/{cid}/campaign/read')
    async def creators_campaign_read(cid: str, request: Request):
        """Read a guideline document (file, Google Docs link or pasted text) and return the rules found. Saves nothing."""
        import campaign_rules
        with lock:
            find(load(), cid)
        form = await request.form()
        try:
            f = form.get('file')
            if f is not None and getattr(f, 'filename', ''):
                text, source = campaign_rules.text_from_file(f.filename, await f.read()), f.filename
            elif str(form.get('link') or '').strip():
                text, source = campaign_rules.text_from_link(str(form['link'])), str(form['link']).strip()
            elif str(form.get('text') or '').strip():
                text, source = str(form['text']), 'pasted text'
            else:
                raise ValueError('Upload the guideline document, paste its Google Docs link, or paste the rules.')
        except ValueError as e:
            raise HTTPException(400, str(e))
        rules = campaign_rules.parse(text)
        if not rules['tags'] and not rules['dos'] and not rules['donts']:
            raise HTTPException(400, 'No rules found in that document. Check it is the guideline doc, or paste the rules as text.')
        return {'rules': rules, 'source': source[:200], 'chars': len(text)}

    @app.post('/creators/{cid}/campaign')
    def creators_campaign(cid: str, b: dict):
        """Save the campaign (on/off + the rules as checked and edited on the Creators page)."""
        import campaign_rules
        try:
            rules = campaign_rules.clean(b.get('rules') or {}) if b.get('rules') else None
        except ValueError as e:
            raise HTTPException(400, str(e))
        with lock:
            rows = load()
            c = find(rows, cid)
            old = c.get('campaign') or {}
            c['campaign'] = {'on': b.get('on') is True and bool(rules or old.get('rules')), 'rules': rules or old.get('rules'),
                             'source': str(b.get('source') or old.get('source') or '')[:200], 'updated': time.time()}
            save(rows)
        return {'ok': True, 'campaign': c['campaign']}

    @app.get('/creators/{cid}/latest-clip')
    def creators_latest(cid: str):
        """Their newest clip: Edit style opens it in the Clip editor so you set the style on their real stream."""
        with lock:
            find(load(), cid)
        import reedit
        hidden = reedit.orphaned_copies(Path(data))
        files = [f for f in clips_of(data, cid) if f not in hidden]
        return {'file': files[0] if files else None, 'clips': len(files)}

    @app.post('/creators/{cid}/check')
    def creators_check(cid: str):
        with lock:
            c = find(load(), cid)
        is_live = check(c)
        return {'live': is_live}

    @app.post('/creators/{cid}/remove')
    def creators_remove(cid: str):
        with lock:
            rows = load()
            find(rows, cid)
            save([r for r in rows if r['id'] != cid])
            runtime.pop(cid, None)
        return {'ok': True}
