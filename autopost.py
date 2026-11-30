"""Auto-publish: good new clips go to a Discord review channel; one tap on Publish uploads them to YouTube as a Short.

Flow: a clip finishes (Make clips or Auto-clip streamers) -> offer() -> if auto-publish is on and the clip scores high enough, the
AI writes a YouTube title, description and tags, a small preview MP4 is made for Discord, and the bot posts it in #clip-review with
Publish / Edit / Skip buttons (discord_bot.py). Nothing reaches YouTube until someone taps Publish: that is the last check.

Settings live in data/autopost.json; the Discord bot token is in the Windows credential store, never in a file.
The review queue is data/autopost.sqlite3.
"""
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

DEFAULTS = {'enabled': False, 'min_score': 60, 'daily_cap': 5, 'privacy': 'public', 'channel': 'clip-review', 'log_channel': 'uploaded',
            'live_alerts': True, 'live_channel': 'live-alerts'}
CATEGORY_GAMING = '20'
PREVIEW_BYTES = 9_500_000          # Discord's free upload limit is 10 MB
TOKEN_SERVICE = 'Clipynator Discord'
_lock = threading.RLock()


# ---------- settings and secrets
def settings(data):
    try:
        saved = json.loads((Path(data) / 'autopost.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        saved = {}
    return {**DEFAULTS, **{k: saved[k] for k in DEFAULTS if k in saved}}


def save_settings(data, body):
    cur = settings(data)
    if 'enabled' in body:
        cur['enabled'] = body['enabled'] is True
    if 'min_score' in body:
        v = int(body['min_score'])
        if not 0 <= v <= 99:
            raise ValueError('Minimum score must be 0-99.')
        cur['min_score'] = v
    if 'daily_cap' in body:
        v = int(body['daily_cap'])
        if not 1 <= v <= 100:
            raise ValueError('Daily limit must be 1-100 (YouTube allows about 100 uploads a day per Google app on the free API quota).')
        cur['daily_cap'] = v
    if 'privacy' in body:
        if body['privacy'] not in ('public', 'unlisted', 'private'):
            raise ValueError('Choose public, unlisted or private.')
        cur['privacy'] = body['privacy']
    if 'live_alerts' in body:
        cur['live_alerts'] = body['live_alerts'] is True
    (Path(data) / 'autopost.json').write_text(json.dumps(cur, indent=1), encoding='utf-8')
    return cur


def discord_token(value=None):
    """The bot token from the OS credential store ('' when none); pass a value to save it."""
    import keyring
    if value is None:
        try:
            return keyring.get_password(TOKEN_SERVICE, 'bot') or ''
        except Exception:      # noqa: BLE001
            return ''
    if value:
        keyring.set_password(TOKEN_SERVICE, 'bot', value)
    else:
        try:
            keyring.delete_password(TOKEN_SERVICE, 'bot')
        except Exception:      # noqa: BLE001
            pass


# ---------- review queue
@contextmanager
def db(data):
    con = sqlite3.connect(Path(data) / 'autopost.sqlite3', timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.execute('create table if not exists reviews(id text primary key, clip text, status text, title text, description text,'
                    ' tags text, score integer, streamer text, source_url text, game text, created real, decided real,'
                    ' message_id text, youtube_id text, error text)')
        # added later; older databases get the columns here. log_id: the clip's one-line entry in #uploaded.
        # channel: the YouTube channel id it goes / went to (youtube_channels.py); empty = the default (waiting) or, for an
        # upload made before channels were stored, the first channel ever connected. app: the Google app whose quota the
        # upload used (youtube_channels.app_of; empty = the main app): the daily limit counts per app
        for col in ('log_id', 'channel', 'app'):
            try:
                con.execute(f'alter table reviews add column {col} text')
            except sqlite3.OperationalError:
                pass
        # posts made by hand (TikTok share kit): "I posted it" records them so My clips, filters and #uploaded know
        con.execute('create table if not exists manual_posts(id text primary key, clip text, platform text, url text, title text,'
                    ' at real, log_id text)')
        for col in ('state', 'publish_id'):     # state: 'draft' (sent to the TikTok inbox, not posted yet) or 'posted'
            try:
                con.execute(f'alter table manual_posts add column {col} text')
            except sqlite3.OperationalError:
                pass
        yield con
        con.commit()
    finally:
        con.close()


def row(data, rid):
    with db(data) as con:
        r = con.execute('select * from reviews where id=?', (rid,)).fetchone()
    return _plain(r) if r else None


def _plain(r):
    d = dict(r)
    d['tags'] = json.loads(d.get('tags') or '[]')
    return d


def update(data, rid, **fields):
    if 'tags' in fields:
        fields['tags'] = json.dumps(fields['tags'], ensure_ascii=False)
    with db(data) as con:
        con.execute('update reviews set ' + ','.join(f'{k}=?' for k in fields) + ' where id=?', (*fields.values(), rid))


def queue(data, limit=50):
    with db(data) as con:
        return [_plain(r) for r in con.execute('select * from reviews order by created desc limit ?', (limit,))]


def rating(data, clip_id):
    """The clip's star rating (shared by every version of the moment), or 0."""
    import learn
    return learn.current(data).get(learn.moment_id(data, clip_id), 0)


def rate(data, clip_id, stars):
    """Rate a clip from Discord exactly like My clips does (0 clears). Returns the new rating."""
    import learn
    try:
        s = json.loads((Path(data) / (clip_id + '.json')).read_text(encoding='utf-8')).get('settings', {})
    except (OSError, ValueError):
        s = {}
    learn.record(data, clip_id, int(stars), s.get('features'), {'layout': s.get('layout'), 'style': s.get('caption_style'), 'via': 'discord'})
    return int(stars)


def _channels(data):
    import youtube_channels
    return youtube_channels.read(data)


def _went_to(reg, value):
    """The channel id an upload went to: the stored one, or (uploaded before channels were stored) the first channel."""
    return value or reg['legacy'] or ''


def _goes_to(reg, value):
    """The channel id a waiting review will go to: the one picked for it, or the default ('' when none is registered)."""
    return value or reg['default'] or ''


def target_channel(data, r):
    return _goes_to(_channels(data), r.get('channel'))


def channel_options(data, r):
    """The channel choice for a waiting review (Discord select): [{'id','name','selected'}], or [] with fewer than 2 channels."""
    reg = _channels(data)
    if len(reg['channels']) < 2:
        return []
    cur = _goes_to(reg, r.get('channel'))
    import youtube_channels
    return [{'id': c['id'], 'name': c['name'], 'selected': c['id'] == cur, 'sign_in': youtube_channels.needs_sign_in(c)}
            for c in reg['channels']]


def set_review_channel(data, rid, cid):
    """Pick the YouTube channel a waiting review will be published to. Returns the channel's name."""
    import youtube_channels
    r = row(data, rid)
    if not r:
        raise ValueError('This clip is no longer in the queue.')
    if r['status'] not in ('pending', 'writing', 'failed'):
        raise ValueError('This clip was already decided.')
    if not cid or not youtube_channels.find(_channels(data), cid):
        raise ValueError(youtube_channels.GONE)
    update(data, rid, channel=cid)
    return youtube_channels.name(data, cid)


def remove_channel(data, cid):
    """Settings > Remove: forget a YouTube channel. Reviews still waiting for it go back to the default channel (their Discord
    post is refreshed), so none is left pointing at a channel that is gone. Returns the channel list."""
    import youtube_channels
    out = youtube_channels.remove(data, cid)
    try:
        with db(data) as con:
            rids = [r['id'] for r in con.execute("select id from reviews where channel=? and status in ('pending','writing','failed')", (cid,))]
            con.execute("update reviews set channel=null where channel=? and status in ('pending','writing','failed')", (cid,))
    except sqlite3.Error:
        rids = []
    try:
        import discord_bot
        for rid in rids:
            discord_bot.review_changed(data, rid, 'That channel was removed: Publish now uploads to the default channel.')
    except Exception:      # noqa: BLE001 - Discord offline: the post shows the default the next time it is refreshed
        pass
    return out


def uploads_by_moment(data):
    """{moment id: [{'platform','id','url','at','title', YouTube also 'channel' (name), 'channel_id'}]} for My clips' "Uploaded
    to" badges. Keyed by moment (learn.moment_id) so a clip that was uploaded and then re-edited still shows where it went."""
    import learn
    out = {}
    try:
        with db(data) as con:
            rows = con.execute("select clip, youtube_id, decided, title, channel from reviews where status='published' and youtube_id is not null"
                               " order by (log_id = 'dup'), decided").fetchall()
    except sqlite3.Error:
        return out
    reg = _channels(data)
    names = {c['id']: c['name'] for c in reg['channels']}
    seen = set()
    for r in rows:
        # one entry per YouTube video: a Discord review closed because the clip was uploaded another way carries the same
        # video id (log_id 'dup'); counting it made one upload show as "×2" with its views counted twice
        if r['youtube_id'] in seen:
            continue
        seen.add(r['youtube_id'])
        cid = _went_to(reg, r['channel'])
        out.setdefault(learn.moment_id(data, r['clip']), []).append(
            {'platform': 'youtube', 'id': r['youtube_id'], 'url': f"https://youtube.com/shorts/{r['youtube_id']}", 'at': r['decided'], 'title': r['title'],
             'channel': names.get(cid, ''), 'channel_id': cid})
    try:
        with db(data) as con:
            manual = con.execute('select clip, platform, url, at, title, id, state from manual_posts').fetchall()
    except sqlite3.Error:
        manual = []
    for r in manual:
        out.setdefault(learn.moment_id(data, r['clip']), []).append(
            {'platform': r['platform'], 'id': r['id'], 'url': r['url'] or '', 'at': r['at'], 'title': r['title'],
             'state': r['state'] or 'posted'})
    return out


def youtube_uploads(data, channel=None):
    """Like uploads_by_moment, YouTube only: what the double-upload guard and the Discord tidy-up look at. With `channel`
    (a channel id, '' = no channel registered) only the uploads to that channel: the same clip may go to two channels."""
    out = {}
    for moment, ups in uploads_by_moment(data).items():
        yt = [u for u in ups if u['platform'] == 'youtube' and (channel is None or u['channel_id'] == channel)]
        if yt:
            out[moment] = yt
    return out


# ---------- TikTok share kit (share.py serves the clip to your phone; you post it in the TikTok app)
def write_tiktok_caption(clip, context):
    """A short TikTok caption: one punchy line, credit, 3-5 hashtags. AI when set up, else built from the clip."""
    streamer, game = context.get('streamer') or '', context.get('game') or ''
    title, hook = str(clip.get('title') or '').strip(), str(clip.get('hook') or '').strip()
    words = ' '.join(str(w.get('text', '')) for w in (context.get('words') or []))[:1200]
    line, tags = '', []
    try:
        import llm, smart
        model = smart._model()
        if model:
            prompt = ('Write a TikTok caption for a gaming stream clip. Reply ONLY with JSON: {"line": "...", "hashtags": ["...", ...]}.\n'
                      'line: max 100 characters, casual and punchy, makes people watch to the end, at most one emoji, no hashtags.\n'
                      'hashtags: 4 or 5, no # sign: the game, the streamer, what happens, plus one broad tag like fyp or gaming.\n'
                      'Call the creator by their name (e.g. "Speed"), never "the streamer" or "this guy". '
                      'If the creator or game is unknown, leave it out; never write "unknown".\n'
                      'Keep it clean: no swear words or slurs, even if the streamer says them (TikTok shows those to fewer people).\n'
                      f'Streamer: {streamer or "unknown"}\nGame: {game or "unknown"}\nTitle: {title}\nHook: {hook}\n'
                      f'Said in the clip: {words}')
            import campaign_rules
            prompt += campaign_rules.prompt_rules(context.get('campaign'))
            ai = llm.parse_json(llm.complete(model, {'model': model, 'prompt': prompt, 'stream': False, 'format': 'json',
                                                     'options': {'num_predict': 200, 'temperature': .5}})) or {}
            line, tags = str(ai.get('line') or '').strip(), list(ai.get('hashtags') or [])
    except Exception:      # noqa: BLE001 - no AI: build it from the clip
        pass
    line = line or hook or title
    tags = _clean_tags(tags + list(clip.get('hashtags') or []) + [game, 'gaming', 'fyp'])[:5]
    handle = re.search(r'tiktok\.com/@([\w.]+)', (context.get('links') or {}).get('tiktok', ''))
    credit = f'🎮 @{handle.group(1)}' if handle else (f'🎮 {streamer}' if streamer else '')
    import campaign_rules
    if campaign_rules.tag_line(context.get('campaign'), 'tiktok'):
        credit = ''                  # the campaign tag on the first line already credits them
    caption = '\n'.join(x for x in (line[:150], credit, ' '.join('#' + t.replace(' ', '') for t in tags)) if x)
    return campaign_rules.with_tag(caption, context.get('campaign'), 'tiktok')


def mark_posted(data, clip_id, platform='tiktok', url=''):
    """Record a post made by hand (\"I posted it on TikTok\"). Returns the record id."""
    clip, _ = clip_record(data, clip_id)
    url = str(url or '').strip()
    if url and not re.match(r'https://(www\.|vm\.|vt\.)?tiktok\.com/', url):
        raise ValueError('Paste the TikTok link (https://www.tiktok.com/...), or leave it empty.')
    with db(data) as con:
        draft = con.execute("select id from manual_posts where clip=? and platform=? and state='draft' order by at desc",
                            (clip_id, platform)).fetchone()
        if draft:                        # the draft we sent to the TikTok inbox got posted
            pid = draft['id']
            con.execute("update manual_posts set state='posted', url=?, at=? where id=?", (url, time.time(), pid))
        else:
            pid = uuid.uuid4().hex[:12]
            con.execute("insert into manual_posts(id,clip,platform,url,title,at,state) values(?,?,?,?,?,?,'posted')",
                        (pid, clip_id, platform, url, str(clip.get('title') or '')[:100], time.time()))
    try:
        import discord_bot
        discord_bot.announce_manual(data, pid)
    except Exception:      # noqa: BLE001
        pass
    return pid


# ---------- TikTok drafts: the clip goes to your TikTok inbox; you tap the notification, paste the caption and post
TT_PIECE = 10 * 1024 * 1024        # TikTok: pieces of 5-64 MB, the last one may hold the rest (up to 128 MB)
TT_ERRORS = {
    'spam_risk_too_many_pending_share': 'TikTok allows 5 drafts waiting at a time per day. Post or delete the ones in your TikTok inbox first.',
    'scope_not_authorized': 'TikTok did not give the drafts permission. Reconnect TikTok in Settings > Auto-publish.',
    'access_token_invalid': 'The TikTok login expired. Reconnect TikTok in Settings > Auto-publish.',
    'rate_limit_exceeded': 'TikTok says too many requests. Wait a minute and try again.',
    'spam_risk_user_banned_from_posting': 'TikTok is not letting this account post right now.',
}


def tiktok_pieces(size):
    """(piece size, piece count) under TikTok's rules: small clips go in one piece, bigger ones in 10 MB pieces."""
    if size < 2 * TT_PIECE:
        return size, 1
    return TT_PIECE, size // TT_PIECE


def _tiktok_api(path, body):
    import requests
    import social
    try:
        r = requests.post(social.TT + path, json=body, timeout=(10, 60),
                          headers={'Authorization': 'Bearer ' + social.token('tiktok'), 'Content-Type': 'application/json; charset=UTF-8'})
        j = r.json()
    except (requests.RequestException, ValueError):
        raise ValueError('TikTok could not be reached. Check the internet connection and try again.') from None
    err = j.get('error') or {}
    if err.get('code', 'ok') != 'ok' or not r.ok:
        code = err.get('code') or f'HTTP {r.status_code}'
        raise ValueError(TT_ERRORS.get(code, f"TikTok said: {code} {err.get('message', '')}".strip()))
    return j.get('data') or {}


def upload_tiktok_draft(path, progress=None):
    """Send one video to the connected account's TikTok inbox. Returns TikTok's publish id."""
    import requests
    from urllib.parse import urlparse
    size = path.stat().st_size
    piece, count = tiktok_pieces(size)
    init = _tiktok_api('/post/publish/inbox/video/init/', {'source_info': {
        'source': 'FILE_UPLOAD', 'video_size': size, 'chunk_size': piece, 'total_chunk_count': count}})
    dest = urlparse(init.get('upload_url') or '')
    if dest.scheme != 'https' or dest.username or not (dest.hostname or '').endswith('.tiktokapis.com'):
        raise ValueError('TikTok returned an unexpected upload address.')
    with path.open('rb') as f:
        for i in range(count):
            start = f.tell()
            body = f.read(size - start if i == count - 1 else piece)       # the last piece takes the rest
            end = start + len(body) - 1
            for attempt in range(3):
                try:
                    r = requests.put(init['upload_url'], data=body, timeout=(10, 300),
                                     headers={'Content-Type': 'video/mp4', 'Content-Range': f'bytes {start}-{end}/{size}'})
                except requests.RequestException:
                    r = None
                if r is not None and r.status_code < 500:
                    break
                time.sleep(2 * (attempt + 1))
            if r is None or r.status_code not in (200, 201, 206):
                raise ValueError(f'TikTok stopped the upload (HTTP {r.status_code if r is not None else "no answer"}). Try again.')
            if progress:
                progress((end + 1) / size)
    return init['publish_id']


def send_tiktok_draft(data, clip_id, progress=None):
    """Upload a saved clip to the TikTok inbox and remember it as a draft (My clips badge). Returns (record id, caption)."""
    clip, ctx = clip_record(data, clip_id)
    with db(data) as con:
        if con.execute("select 1 from manual_posts where clip=? and platform='tiktok' and state='draft' and at>?",
                       (clip_id, time.time() - 86400)).fetchone():
            raise ValueError('This clip is already waiting in your TikTok inbox. Open TikTok and tap the notification.')
    publish_id = upload_tiktok_draft(Path(data) / (clip_id + '.mp4'), progress)
    pid = uuid.uuid4().hex[:12]
    with db(data) as con:
        con.execute("insert into manual_posts(id,clip,platform,url,title,at,state,publish_id) values(?,?,'tiktok','',?,?,'draft',?)",
                    (pid, clip_id, str(clip.get('title') or '')[:100], time.time(), publish_id))
    watch_tiktok_draft(data, pid)
    return pid, write_tiktok_caption(clip, ctx)


def watch_tiktok_draft(data, pid, every=60, hours=12):
    """Ask TikTok now and then whether the draft was posted; when it is, mark it posted (badge, #uploaded line)."""
    def work():
        until = time.time() + hours * 3600
        while time.time() < until:
            time.sleep(every)
            with db(data) as con:
                r = con.execute('select * from manual_posts where id=?', (pid,)).fetchone()
            if not r or r['state'] != 'draft':
                return
            try:
                s = _tiktok_api('/post/publish/status/fetch/', {'publish_id': r['publish_id']})
            except ValueError:
                continue
            if s.get('status') == 'PUBLISH_COMPLETE':
                mark_posted(data, r['clip'], 'tiktok', '')
                return
            if s.get('status') == 'FAILED':
                with db(data) as con:
                    con.execute('delete from manual_posts where id=?', (pid,))
                return
    threading.Thread(target=work, daemon=True, name='tiktok-draft').start()


def start_tiktok_draft(data, clip_id):
    """Background job for the Upload dialog (tasks.js tray). JOBS[job] gets 'caption' when done."""
    clip_record(data, clip_id)
    jid = uuid.uuid4().hex[:12]
    JOBS[jid] = {'status': 'running', 'stage': 'Sending to TikTok', 'progress': 0, 'clip': clip_id}

    def work():
        try:
            pid, caption = send_tiktok_draft(data, clip_id, lambda p: JOBS[jid].update(progress=round(p, 3)))
            JOBS[jid].update(status='done', progress=1, stage='In your TikTok inbox: tap the notification on your phone', caption=caption)
            try:
                import discord_bot
                discord_bot.send_caption(data, clip_id, caption)
            except Exception:      # noqa: BLE001
                pass
        except Exception as e:      # noqa: BLE001
            JOBS[jid].update(status='error', error=str(e)[-300:])
    threading.Thread(target=work, daemon=True).start()
    return jid


def save_for_upload(data, clip_id, folder=None):
    """Copy a clip to Downloads/Clipynator under a readable name (for dragging into TikTok on the PC). Returns the path."""
    import shutil
    clip, _ = clip_record(data, clip_id)
    folder = Path(folder or Path.home() / 'Downloads' / 'Clipynator')
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r'[^A-Za-z0-9 _-]+', '', str(clip.get('title') or '')).strip()[:60] or 'clip'
    dest = folder / f'{name} - {clip_id[:6]}.mp4'
    src = Path(data) / (clip_id + '.mp4')
    if not dest.is_file() or dest.stat().st_size != src.stat().st_size:
        shutil.copy2(src, dest)
    return dest


def reveal(path):
    """Open the folder with the file selected (Windows Explorer), so it can be dragged into the browser."""
    if os.name == 'nt':
        subprocess.Popen(['explorer', '/select,', str(path)])


# ---------- real numbers for My clips: views, likes, comments of uploaded YouTube videos
# Only fetched when you press "Update stats" in My clips (one API call per 50 videos = 1 quota unit), then saved, so the
# cards show the last known numbers without asking YouTube again.
def stats_file(data):
    return Path(data) / 'youtube_stats.json'


def saved_stats(data):
    """{'updated': ts or 0, 'videos': {id: {'views','likes','comments','gone'}}} as last fetched."""
    try:
        return json.loads(stats_file(data).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'updated': 0, 'videos': {}}


def refresh_stats(data):
    """Ask YouTube once for every uploaded video (batches of 50). Returns the saved result."""
    import social
    ids = [u['id'] for ups in youtube_uploads(data).values() for u in ups]
    ids = [i for i in dict.fromkeys(ids) if re.fullmatch(r'[\w-]{11}', str(i))]
    videos = {}
    for k in range(0, len(ids), 50):
        chunk = ids[k:k + 50]
        items = social.call('GET', social.YT + '/videos', 'youtube', params={'part': 'statistics', 'id': ','.join(chunk)}).json().get('items', [])
        got = {it.get('id'): it.get('statistics') or {} for it in items}
        for i in chunk:
            st = got.get(i)
            num = lambda key: int(st[key]) if st and str(st.get(key, '')).isdigit() else None
            videos[i] = {'views': num('viewCount'), 'likes': num('likeCount'), 'comments': num('commentCount'), 'gone': st is None}
    out = {'updated': time.time(), 'videos': videos, 'calls': -(-len(ids) // 50)}
    stats_file(data).write_text(json.dumps(out), encoding='utf-8')
    return out


def published_today(data, app='youtube'):
    """Uploads today through one Google app ('youtube' = the main app): each app has its own API quota and daily limit."""
    start = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    with db(data) as con:
        # a review closed because the same video was uploaded another way (log_id 'dup') is not another upload
        return con.execute("select count(*) from reviews where status='published' and decided>=? and coalesce(app,'youtube')=?"
                           " and coalesce(log_id,'')!='dup'", (start, app or 'youtube')).fetchone()[0]


def _over_limit(data, cid, cfg, again='Publish'):
    """Raise when today's limit of the channel's Google app is reached. Returns that app's key."""
    import youtube_channels
    app = youtube_channels.app_of(data, cid)
    if published_today(data, app) >= cfg['daily_cap']:
        which = ' for ' + youtube_channels.app_label(data, app) if youtube_channels.several_apps(data) else ''
        raise ValueError(f"Today's limit of {cfg['daily_cap']} uploads{which} is reached. {again} again tomorrow, or raise the limit in Settings.")
    return app


# ---------- what the AI writes for YouTube
def _clean_tags(tags):
    out, seen, total = [], set(), 0
    if isinstance(tags, str):           # "a, b, c" from a text box: split it, or every letter becomes a tag
        tags = tags.split(',')
    for t in tags or []:
        t = re.sub(r'[<>#,"]', '', str(t)).strip()[:30]
        if 'unknown' in t.lower():          # the AI's placeholder for a missing streamer or game is not a search tag
            continue
        if t and t.lower() not in seen and total + len(t) + 2 <= 450:      # YouTube: 500 characters of tags in all
            seen.add(t.lower()); out.append(t); total += len(t) + 2
    return out[:15]


# Descriptions the owner's channel found work best on Shorts (29 Nov): one short story line with 1-2 emoji, then 8-15 lowercase
# hashtags: the creator, their short name, the game, what happens, general reach tags, and #shorts #youtubeshorts last.
STYLE_EXAMPLES = (
    "Speed can't believe people actually think his GTA 6 gameplay is recorded after staying up for 49 hours to entertain his "
    "viewers. 😭🔥 #ishowspeed #speed #gta6 #gta6gameplay #gaming #livestream #funny #viral #shorts #youtubeshorts",
    "Speed helped a homeless NPC in GTA 6, then showed the same kindness in real life. ❤️🥹\n\n"
    "#ishowspeed #speed #gta6 #kindness #wholesome #shorts",
    "Speed couldn't believe his eyes when he found Watkins Auto Parts in GTA 6! His family's name in the game made him so "
    "proud. 🥹❤️ #ishowspeed #speed #gta6 #gta6reaction #gaming #emotional #family #watkins #speedclips #ishowspeedclips "
    "#shorts #youtubeshorts #viralshorts #gta6gameplay #gta",
)
# well-known games -> the hashtags people search for (used when the AI is off, and to top up the AI's list)
GAME_TAGS = {'grand theft auto vi': ('gta6', 'gta6gameplay', 'gta'), 'grand theft auto v': ('gta5', 'gta'),
             'gta vi': ('gta6', 'gta6gameplay', 'gta'), 'gta 6': ('gta6', 'gta6gameplay', 'gta'), 'gta v': ('gta5', 'gta'),
             'minecraft': ('minecraft',), 'fortnite': ('fortnite',), 'valorant': ('valorant',), 'roblox': ('roblox',),
             'call of duty': ('cod', 'callofduty'), 'counter-strike 2': ('cs2',), 'ea sports fc 25': ('fc25', 'eafc')}
END_TAGS = ('shorts', 'youtubeshorts')


def _tag(word):
    return re.sub(r'[^\w]', '', str(word or '').lower())


def _hashtags(tags, streamer='', aliases=(), game='', ordered=False):
    """8-15 lowercase hashtags in the order that works: creator, short name, game, the moment's own tags, reach tags,
    then #shorts #youtubeshorts. `ordered`: `tags` are the AI's hashtags, already in that order; only the creator and the
    game are added when it left them out."""
    g = str(game or '').strip().lower()
    game_first = list(GAME_TAGS.get(g, ())[:1]) or ([_tag(game)] if game else [])
    if ordered:
        first = [_tag(streamer)] + [_tag(t) for t in tags[:2]] + game_first
        rest = [_tag(t) for t in tags[2:]] + list(GAME_TAGS.get(g, ())[1:]) + ['gaming']
    else:
        first = [_tag(streamer)] + [_tag(a) for a in aliases][:2] + game_first
        rest = [_tag(t) for t in tags] + list(GAME_TAGS.get(g, ())[1:]) + ['gaming']
    out = []
    skip = {_tag(game)} if g in GAME_TAGS else set()      # "#grandtheftautovi": nobody searches the long name
    for h in first + rest:
        if 2 <= len(h) <= 30 and h not in out and h not in END_TAGS and h not in skip and 'unknown' not in h:
            out.append(h)
    out = out[:13] + list(END_TAGS)
    return ['#' + h for h in out]


def write_metadata(clip, context, data=None):
    """{'title','description','tags'} for YouTube. Uses the Cloud AI / local model when set up, else the clip's own title and tags.
    The description follows STYLE_EXAMPLES: the story line with emoji, then the hashtags; credit and links come after."""
    title = str(clip.get('title') or 'Stream moment').strip()
    hook = str(clip.get('hook') or '').strip()
    streamer, url, game = context.get('streamer') or '', context.get('source_url') or '', context.get('game') or ''
    aliases = list(context.get('aliases') or [])
    words = ' '.join(str(w.get('text', '')) for w in (context.get('words') or []))[:1500]
    ai = {}
    try:
        import llm, smart
        examples = '\n'.join(f'- {e}' for e in STYLE_EXAMPLES)
        prompt = ('You write YouTube Shorts metadata for a gaming clip channel that clips live streams. Reply ONLY with JSON: '
                  '{"title": "...", "caption": "...", "hashtags": ["...", ...], "tags": ["...", ...]}.\n'
                  'title: max 70 characters, punchy and specific to what happens, no false claims, at most one emoji, no hashtags.\n'
                  'caption: the description\'s first line. 1-2 short sentences that tell the moment as a little story with feeling '
                  '(surprise, pride, kindness, rage, funny) and make people want to watch; end with 1-2 emoji that match the mood '
                  '(e.g. 😭🔥, ❤️🥹, 🥹❤️, 💀😂). Plain English, no hashtags.\n'
                  'hashtags: 8-15, lowercase, no # and no spaces, in this order: the creator\'s channel name, their short name, the game '
                  '(e.g. gta6), 2-5 about this exact moment (e.g. gta6reaction, kindness, watkins), a few reach tags (gaming, funny, '
                  'viral, emotional), and always end with shorts, youtubeshorts.\n'
                  'tags: 10-15 search tags for YouTube (the creator\'s name, game, what happens, "funny moments", "stream highlights"), no #.\n'
                  'Call the creator by their name (e.g. "Speed"), never "the streamer", "this streamer" or "this guy".\n'
                  'If the creator or game is unknown, leave it out; never write "unknown".\n'
                  f'Captions and hashtags that work on this channel (copy this style, not the facts):\n{examples}\n'
                  f'Creator: {streamer or "unknown"}' + (f' (also known as {", ".join(aliases)})' if aliases else '') +
                  f'\nGame: {game or "unknown"}\nCurrent title: {title}\nHook: {hook}\n'
                  f'What is said in the clip: {words}')
        import campaign_rules
        prompt += campaign_rules.prompt_rules(context.get('campaign'))
        try:      # the channel's own brief (Settings > channels): only when you wrote one
            import insights
            note = insights.brief(data, context.get('channel')) if data else ''
        except Exception:      # noqa: BLE001
            note = ''
        if note:
            prompt += "\nThis channel's brief from its owner (follow it; it outranks the style examples):\n" + note
        model = smart._model()
        if model:
            raw = llm.complete(model, {'model': model, 'prompt': prompt, 'stream': False, 'format': 'json', 'options': {'num_predict': 500, 'temperature': .5}})
            ai = llm.parse_json(raw) or {}
    except Exception:      # noqa: BLE001 - no AI is not a failure: fall back to what the clip already has
        ai = {}
    t = str(ai.get('title') or title).strip().replace('\n', ' ')[:100]
    tags = _clean_tags(list(ai.get('tags') or []) + list(clip.get('hashtags') or []) + ([streamer] if streamer else [])
                       + aliases[:2] + ([game] if game else []))
    story = str(ai.get('caption') or ai.get('summary') or '').strip()
    if not story:                           # no AI: the clip's hook, then its own description
        story = ' '.join(x for x in (hook, str(clip.get('description') or '').strip()) if x) or t      # at least the title, never empty
    story = re.sub(r'\s*#\w+', '', story).strip()      # hashtags belong on their own line
    ai_tags = [x for x in (ai.get('hashtags') or []) if isinstance(x, str)]
    hashtags = _hashtags(ai_tags or tags, streamer, aliases, game, ordered=bool(ai_tags))
    lines = [(story + '\n\n' if story else '') + ' '.join(hashtags)]
    credit = []
    if streamer:
        credit.append(f'🎮 {streamer}')
    if url:
        credit.append(f'📺 Full stream: {url}')
    if credit:
        lines.append('\n'.join(credit) + (f'\nAll credit to {streamer}. Go support them!' if streamer else '\nAll credit to the original creator.'))
    follow = _follow(streamer, context.get('links') or {})
    if follow:
        lines.append(follow)
    import campaign_rules        # campaign: the creator's tag is the first line of every post
    return {'title': campaign_rules.with_title_tag(t, context.get('campaign'), 'youtube'),
            'description': campaign_rules.with_tag('\n\n'.join(lines), context.get('campaign'), 'youtube')[:4900], 'tags': tags}


# ---------- offering a finished clip for review
def offer(data, clip, context=None, force=False, meta=None, channel=None):
    """Queue a finished clip for review in Discord. Never raises. Returns the review id or None.
    `meta` ({'title','description','tags'}, e.g. edited in the Upload dialog) skips the AI writing step.
    `channel`: the YouTube channel id picked in the Upload dialog (None = the default; it can still be changed in Discord)."""
    try:
        cfg = settings(data)
        score = int(clip.get('viral') or clip.get('score') or 0)
        if not force and (not cfg['enabled'] or score < cfg['min_score'] or not clip.get('file')):
            return None
        if not (Path(data) / (clip['file'] + '.mp4')).is_file():
            return None
        context = with_profile(data, context)
        rid = uuid.uuid4().hex[:12]
        with db(data) as con:
            con.execute('insert into reviews(id,clip,status,title,description,tags,score,streamer,source_url,game,created,channel)'
                        ' values(?,?,?,?,?,?,?,?,?,?,?,?)',
                        (rid, clip['file'], 'writing', str(clip.get('title') or ''), '', '[]', score, context.get('streamer') or '',
                         context.get('source_url') or '', context.get('game') or '', time.time(), channel or None))
        threading.Thread(target=_prepare, args=(data, rid, clip, {**context, 'channel': channel} if channel else context, meta), daemon=True).start()
        return rid
    except Exception:      # noqa: BLE001 - auto-publish must never break clipping
        return None


def _prepare(data, rid, clip, context, meta=None):
    try:
        meta = meta or write_metadata(clip, context, data)
        update(data, rid, title=meta['title'], description=meta['description'], tags=_clean_tags(meta['tags']), status='pending')
        make_preview(data, clip['file'])
        import discord_bot
        discord_bot.post_review(data, rid)
    except Exception as e:      # noqa: BLE001
        update(data, rid, status='failed', error=str(e)[-300:])


def clip_replaced(data, old, new):
    """A clip was re-edited into `new` (reedit.py): its reviews still waiting in Discord follow it, with a fresh preview
    on the same Discord post. Never raises: Discord must never fail an edit."""
    try:
        with db(data) as con:
            rids = [r['id'] for r in con.execute("select id from reviews where clip=? and status in ('writing','pending')", (old,))]
        for rid in rids:
            update(data, rid, clip=new)
        if rids:
            threading.Thread(target=_refresh_previews, args=(data, new, rids), daemon=True).start()
    except Exception:      # noqa: BLE001
        pass


def _refresh_previews(data, clip_id, rids):
    try:
        make_preview(data, clip_id)
        import discord_bot
        for rid in rids:
            discord_bot.refresh_review(data, rid)
    except Exception as e:      # noqa: BLE001
        for rid in rids:
            update(data, rid, error='Preview update failed: ' + str(e)[-200:])


def recent_clips(data, n=15):
    """The newest finished clips, as My clips lists them (no older versions of re-edited clips, no leftover copies):
    [{'id','title','score','created','review','on_youtube'}], newest first. `review` = a waiting Discord review of it or None."""
    from reedit import orphaned_copies
    import learn
    data = Path(data)
    hidden = orphaned_copies(data)
    out = []
    for f in data.glob('*.json'):
        if not re.fullmatch(r'[0-9a-f]{32}', f.stem) or f.stem in hidden:
            continue
        try:
            j = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if (j.get('result') or {}).get('status') != 'done' or j.get('superseded_by') or not (data / (f.stem + '.mp4')).is_file():
            continue
        s = j.get('settings') or {}
        out.append({'id': f.stem, 'title': str(s.get('title') or 'Clipynator clip'), 'score': s.get('viral_score'),
                    'created': f.stat().st_mtime})
    out = sorted(out, key=lambda c: c['created'], reverse=True)[:n]
    uploaded = youtube_uploads(data)
    with db(data) as con:
        waiting = {r['clip']: _plain(r) for r in con.execute("select * from reviews where status in ('writing','pending','uploading')")}
    for c in out:
        c['review'] = waiting.get(c['id'])
        c['on_youtube'] = bool(uploaded.get(learn.moment_id(data, c['id'])))
    return out


def make_preview(data, clip_id):
    """A ≤9.5 MB 540x960 copy of the clip for Discord (the full clip is ~80 MB)."""
    src, out = Path(data) / (clip_id + '.mp4'), Path(data) / (clip_id + '.preview.mp4')
    if out.is_file() and out.stat().st_size <= PREVIEW_BYTES:
        return out
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(src)],
                               capture_output=True, text=True).stdout.strip() or 60)
    for kbps in (int(PREVIEW_BYTES * 8 / 1000 / max(dur, 1) * .9) - 64, None):
        rate = max(300, kbps or 300)
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(src), '-vf', 'scale=540:-2', '-c:v', 'libx264', '-preset', 'veryfast',
                        '-b:v', f'{rate}k', '-maxrate', f'{rate}k', '-bufsize', f'{rate * 2}k', '-c:a', 'aac', '-b:a', '64k', str(out)],
                       capture_output=True, timeout=600)
        if out.is_file() and out.stat().st_size <= PREVIEW_BYTES:
            return out
    raise RuntimeError('Could not make a preview small enough for Discord.')


# ---------- publishing
def with_profile(data, context):
    """Fill in the creator's profile (Creators page): their name, other names and social links, when the clip is from a saved creator."""
    ctx = dict(context or {})
    try:
        import creators
        p = creators.profile_for(data, ctx.get('source_url') or '', ctx.get('streamer') or '', ctx.get('creator_id') or ctx.get('streamer') or '')
    except Exception:      # noqa: BLE001
        p = None
    if p:
        ctx.update(streamer=p['name'], links=p['links'], aliases=p['aliases'], campaign=p.get('campaign'))
    return ctx


def _follow(name, links):
    """'Follow <name>' block with one line per social link."""
    import creators
    rows = [f'{icon} {label}: {links[k]}' for k, label, icon in creators.LINKS if links.get(k)]
    return (f'Follow {name}:\n' if name else 'Follow:\n') + '\n'.join(rows) if rows else ''


def _owner(data, s):
    try:
        import creators
        c = creators.creator_of(creators.read_store(data), s)
        return c['id'] if c else ''
    except Exception:      # noqa: BLE001
        return s.get('creator') or ''


def clip_record(data, clip_id):
    """(clip, context) for offer()/write_metadata() from a saved clip's record. Raises ValueError when the clip is missing."""
    if not re.fullmatch(r'[0-9a-f]{32}', str(clip_id)) or not (Path(data) / (clip_id + '.mp4')).is_file():
        raise ValueError('That clip is not on this PC any more.')
    try:
        s = json.loads((Path(data) / (clip_id + '.json')).read_text(encoding='utf-8')).get('settings', {})
    except (OSError, ValueError):
        s = {}
    clip = {'file': clip_id, 'title': s.get('title'), 'hook': s.get('hook'), 'viral': s.get('viral_score') or 0,
            'hashtags': s.get('hashtags'), 'description': s.get('description')}
    return clip, with_profile(data, {'streamer': s.get('uploader') or '', 'source_url': s.get('source_url') or '',
                                     'game': s.get('game_name') or '', 'words': s.get('words'),
                                     'creator_id': _owner(data, s)})      # live clip id, channel @handle, link or name


def campaign_for(data, clip_id):
    """The campaign rules of the creator this clip belongs to, or None."""
    try:
        return clip_record(data, clip_id)[1].get('campaign')
    except ValueError:
        return None


def upload_now(data, clip_id, title, description, tags, privacy, progress=None, channel=None):
    """The Upload button: straight to YouTube with the text from the dialog (still counted against the daily limit).
    `channel`: a connected channel id (None = the default channel)."""
    clip, ctx = clip_record(data, clip_id)
    if not str(title).strip():
        raise ValueError('Give the video a title.')
    rid = uuid.uuid4().hex[:12]
    with db(data) as con:
        con.execute('insert into reviews(id,clip,status,title,description,tags,score,streamer,source_url,game,created,channel)'
                    ' values(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (rid, clip_id, 'pending', str(title).strip()[:100], str(description)[:5000], json.dumps(_clean_tags(tags), ensure_ascii=False),
                     int(clip['viral'] or 0), ctx['streamer'], ctx['source_url'], ctx['game'], time.time(), channel or None))
    return publish(data, rid, privacy, progress, channel)


def still_on_youtube(ids, channel=None):
    """The ones of these video ids that still exist on YouTube, asked with that channel's own sign-in (so its private videos
    count too): a set. An id that is not a YouTube video id cannot be asked about and counts as still there. One API call
    (1 quota unit). Raises when YouTube cannot be asked."""
    import social
    ids = list(dict.fromkeys(ids))
    real = [i for i in ids if re.fullmatch(r'[\w-]{11}', str(i))][:50]
    keep = {i for i in ids if i not in real}
    if not real:
        return keep
    account = 'youtube:' + channel if channel else 'youtube'
    items = social.call('GET', social.YT + '/videos', account, params={'part': 'id', 'id': ','.join(real)}).json().get('items', [])
    return keep | {it.get('id') for it in items}


def forget_deleted(data, ids):
    """Videos the owner deleted on YouTube stop counting as uploads: their reviews leave 'published' (the "Uploaded to" badge
    goes, and the clip can be uploaded again). The video id stays on the row as a note of what was there."""
    if not ids:
        return
    with db(data) as con:
        for vid in ids:
            con.execute("update reviews set status='skipped', error='Deleted on YouTube.' where status='published' and youtube_id=?", (vid,))


def publish(data, rid, privacy=None, progress=None, channel=None):
    """Upload the reviewed clip to YouTube. Returns the video id. Raises ValueError with a plain message on failure.
    `channel`: a connected channel id; None = the one picked for this review, else the default channel."""
    with _lock:
        r = row(data, rid)
        if not r:
            raise ValueError('This review no longer exists.')
        if r['status'] == 'published':
            return r['youtube_id']
        cfg = settings(data)
        import learn
        import youtube_channels
        cid, _ = youtube_channels.resolve(data, channel or r.get('channel'))      # a removed channel is refused here
        done = youtube_uploads(data, cid).get(learn.moment_id(data, r['clip']))  # this moment is already on that channel
        if done:      # ... unless the owner deleted it there: ask YouTube (1 quota unit), forget what is gone, then upload again
            try:
                alive = still_on_youtube([u['id'] for u in done], cid or None)
            except Exception:      # noqa: BLE001 - YouTube could not be asked (offline, quota, sign-in): keep the guard
                alive = None
            if alive is not None:
                forget_deleted(data, [u['id'] for u in done if u['id'] not in alive])
                done = [u for u in done if u['id'] in alive]
        if done:
            several = len(_channels(data)['channels']) > 1
            raise ValueError(f"This clip is already on YouTube{' (' + youtube_channels.name(data, cid) + ')' if several else ''}: {done[0]['url']}")
        youtube_channels.check_ready(data, cid)                                   # its Google app was switched: sign in again
        app = _over_limit(data, cid, cfg)        # the API quota (and so the daily limit) belongs to the channel's Google app
        import campaign_rules
        camp = campaign_for(data, r['clip'])
        why = campaign_rules.check(r['description'], camp, 'youtube')
        if why:
            raise ValueError(why)
        tagged = campaign_rules.with_title_tag(r['title'], camp, 'youtube')     # '@FoltynFamily   …' even after an edit
        if tagged != r['title']:
            r['title'] = tagged
            update(data, rid, title=tagged)
        update(data, rid, status='uploading', error=None, channel=cid or None)
    try:
        vid = upload_youtube(Path(data) / (r['clip'] + '.mp4'), r['title'], r['description'], r['tags'], privacy or cfg['privacy'], progress,
                             channel=cid or None)
    except Exception as e:      # noqa: BLE001 - back to waiting, still following its own pick (or the default) as before
        prev = r.get('channel')
        if prev and not youtube_channels.find(_channels(data), prev):
            prev = None              # removed while uploading: follow the default, never point at a channel that is gone
        update(data, rid, status='pending', error=str(e)[-300:], channel=prev)
        raise ValueError(str(e)[-300:]) from None
    update(data, rid, status='published', youtube_id=vid, decided=time.time(), error=None, app=None if app == 'youtube' else app)
    sync_uploaded(data, rid)
    return vid


def sync_uploaded(data, rid):
    """After an upload: every other review of the same moment waiting for the same channel (e.g. a Discord post waiting for
    Publish) is marked uploaded too, and Discord is told, so nobody publishes the clip twice to one channel. Never raises."""
    try:
        import learn
        r = row(data, rid)
        moment = learn.moment_id(data, r['clip'])
        reg = _channels(data)
        went = _went_to(reg, r.get('channel'))
        others = [x['id'] for x in queue(data, 1000) if x['id'] != rid and x['status'] in ('pending', 'writing', 'failed')
                  and learn.moment_id(data, x['clip']) == moment and _goes_to(reg, x.get('channel')) == went]
        for oid in others:
            update(data, oid, status='published', youtube_id=r['youtube_id'], decided=time.time(), error=None, log_id='dup',
                   channel=r.get('channel'), app=r.get('app'))
        import discord_bot
        discord_bot.announce_upload(data, rid, others)
    except Exception:      # noqa: BLE001 - Discord being offline must never fail an upload
        pass


def skip(data, rid):
    update(data, rid, status='skipped', decided=time.time())


# Background uploads for the Upload dialog, so the app is never locked while a clip goes up: {job id: status}.
JOBS = {}
CHUNK = 8 * 1024 * 1024            # resumable upload in 8 MB pieces (a multiple of 256 KB): real progress, and a dropped
                                   # connection loses one piece instead of the whole clip


def start_upload(data, clip_id, title, description, tags, privacy, channel=None):
    """Start an Upload-dialog upload in the background; poll JOBS[job] (GET /autopost/job/<id>)."""
    import youtube_channels
    clip_record(data, clip_id)                           # fail fast on a missing clip
    cid, _ = youtube_channels.resolve(data, channel)     # ... or a channel that is not connected any more
    youtube_channels.check_ready(data, cid)
    _over_limit(data, cid, settings(data), 'Upload')
    where = youtube_channels.name(data, cid) if len(_channels(data)['channels']) > 1 else ''
    jid = uuid.uuid4().hex[:12]
    JOBS[jid] = {'status': 'running', 'stage': 'Starting upload', 'progress': 0, 'title': str(title)[:100], 'clip': clip_id, 'channel': where}

    def work():
        try:
            vid = upload_now(data, clip_id, title, description, tags, privacy,
                             lambda p: JOBS[jid].update(stage='Uploading to ' + (where or 'YouTube'), progress=round(p, 3)), cid or None)
            JOBS[jid].update(status='done', stage='Uploaded' + (' to ' + where if where else ''), progress=1, youtube_id=vid,
                             url=f'https://youtube.com/shorts/{vid}')
        except Exception as e:      # noqa: BLE001
            JOBS[jid].update(status='error', error=str(e)[-300:])
    threading.Thread(target=work, daemon=True).start()
    return jid


def upload_youtube(path, title, description, tags, privacy, progress=None, channel=None):
    """Resumable upload with the full Shorts metadata: title, description, tags, Gaming category, not made for kids.
    `channel`: the connected channel id to upload to (None = the default channel)."""
    import social
    account = 'youtube:' + channel if channel else 'youtube'      # social_accounts finds that channel's tokens
    size = path.stat().st_size
    meta = {'snippet': {'title': title[:100], 'description': description[:5000], 'tags': tags, 'categoryId': CATEGORY_GAMING},
            'status': {'privacyStatus': privacy, 'selfDeclaredMadeForKids': False, 'embeddable': True}}
    response = social.call('POST', 'https://www.googleapis.com/upload/youtube/v3/videos', account,
                           params={'uploadType': 'resumable', 'part': 'snippet,status'},
                           headers={'X-Upload-Content-Length': str(size), 'X-Upload-Content-Type': 'video/mp4'}, json=meta)
    dest = social.upload_url(response.headers['Location'], {'www.googleapis.com', 'youtube.googleapis.com'})
    import requests
    pos = 0
    with path.open('rb') as f:
        while True:
            piece = f.read(CHUNK)
            end = pos + len(piece) - 1
            headers = {'Authorization': 'Bearer ' + social.token(account), 'Content-Type': 'video/mp4',
                       'Content-Range': f'bytes {pos}-{end}/{size}' if piece else f'bytes */{size}'}
            try:
                r = requests.put(dest, data=piece, headers=headers, timeout=(10, 300), allow_redirects=False)
            except requests.RequestException:
                raise ValueError('The connection to YouTube dropped during the upload. Try again.') from None
            if r.status_code in (200, 201):
                if progress:
                    progress(1.0)
                return r.json()['id']
            if r.status_code != 308:                        # 308 = "resume incomplete": send the next piece
                try:
                    reason = str(r.json().get('error', {}).get('message', ''))[:200]
                except ValueError:
                    reason = ''
                raise ValueError(f'YouTube refused the upload (HTTP {r.status_code})' + (f': {reason}' if reason else '') + '.')
            got = r.headers.get('Range', '')                # bytes=0-N: what YouTube actually has
            pos = int(got.rsplit('-', 1)[1]) + 1 if got else end + 1
            f.seek(pos)
            if progress:
                progress(pos / size)


# ---------- settings screen API (this PC only, like the /social routes)
def attach(app, data):
    from fastapi import HTTPException, Request
    import discord_bot
    import social_accounts

    def local(request):
        # a change asked by another website open in the browser (its Origin is not this app's): refused, like /social/*
        origin = request.headers.get('origin')
        if request.method not in ('GET', 'HEAD') and origin and origin != str(request.base_url).rstrip('/'):
            raise HTTPException(403, 'Open auto-publish settings in Clipynator itself.')
        if request.scope.get('clipynator_device'):      # another device that signed in with the PIN (phone.py; secrets stay PC-only there)
            return
        if request.client is None or request.client.host not in ('127.0.0.1', '::1', 'localhost'):
            raise HTTPException(403, 'Open auto-publish settings on this PC.')

    import youtube_channels
    if social_accounts.DATA is None:        # tokens of "youtube:<channel id>" are found through this folder's channel list
        social_accounts.DATA = data
    youtube_channels.drop_new_app()         # a "with a new Google app" sign-in never survives a restart: forget its app

    def youtube_state(check):
        app_saved = bool(social_accounts.app_credentials('youtube').get('client_id'))
        chans = youtube_channels.listing(data)       # registers a connection made before several channels (once, 1 API call)
        connected = bool(chans['channels'])
        if chans.get('reconnect'):              # the old sign-in was revoked or expired: Connect YouTube again
            return {'app_saved': app_saved, 'connected': False, 'channel': None, 'channels': [],
                    'error': 'The YouTube sign-in expired. Press Connect YouTube and sign in again.'}
        if not connected:
            try:
                connected = bool(social_accounts.vault('youtube').get('access_token'))
            except ValueError:
                connected = False
        default = next((c['name'] for c in chans['channels'] if c['default']), None)
        for c in chans['channels']:          # uploads today through the channel's Google app (each app has its own limit)
            c['today'] = published_today(data, youtube_channels.app_of(data, c['id']))
        out = {'app_saved': app_saved, 'connected': connected, 'channel': default, 'channels': chans['channels'], 'error': '',
               'several_apps': youtube_channels.several_apps(data)}
        if out['several_apps']:              # Settings: today's uploads per Google app (each has its own daily limit)
            apps = ['youtube'] + sorted({c['app'] for c in youtube_channels.read(data)['channels']
                                         if c['app'].startswith('youtube:')})
            out['apps_today'] = [{'label': youtube_channels.app_label(data, a), 'today': published_today(data, a)} for a in apps]
        if check and connected:
            try:
                import social
                out['channel'] = social.account('youtube')['name']       # the default channel
            except ValueError as e:
                out['error'] = str(e)
        return out

    def tiktok_state(check):
        out = {'app_saved': bool(social_accounts.app_credentials('tiktok').get('client_id')), 'connected': False, 'name': None, 'error': ''}
        try:
            out['connected'] = bool(social_accounts.vault('tiktok').get('access_token'))
        except ValueError:
            pass
        if check and out['connected']:
            try:
                import social
                user = social.call('GET', social.TT + '/user/info/', 'tiktok', params={'fields': 'display_name'}).json()
                out['name'] = ((user.get('data') or {}).get('user') or {}).get('display_name')
            except ValueError as e:
                out['error'] = str(e)
        return out

    @app.get('/autopost/status')
    def ap_status(request: Request, check: int = 0):
        local(request)
        return {'tiktok': tiktok_state(check),'settings': settings(data), 'today': published_today(data),
                'discord': {**{k: discord_bot.status[k] for k in ('state', 'error', 'guild', 'channel')},
                            'token_saved': bool(discord_token()), 'invite_url': discord_bot.invite_url()},
                'youtube': {**youtube_state(check), 'redirect': 'http://127.0.0.1:' + os.getenv('NEONCLIPPING_PORT', '8770') + '/social-callback'}}

    # ---------- connected YouTube channels (adding one is POST /social/connect/youtube, the same Google sign-in)
    @app.get('/autopost/channels')
    def ap_channels(request: Request):
        local(request)
        return youtube_channels.listing(data)

    @app.post('/autopost/channels/default')
    def ap_channel_default(request: Request, body: dict):
        local(request)
        try:
            return youtube_channels.set_default(data, str(body.get('id') or ''))
        except ValueError as e:
            raise HTTPException(400, str(e))

    def _client(body):
        """(client id, client secret) typed in for a Google app, checked like the main app's."""
        cid, secret = str(body.get('client_id') or '').strip(), str(body.get('client_secret') or '').strip()
        if not re.fullmatch(r'[\w.-]+\.apps\.googleusercontent\.com', cid):
            raise HTTPException(400, 'The client ID ends with .apps.googleusercontent.com. Copy it from Google Cloud > Credentials.')
        if not secret:
            raise HTTPException(400, 'Paste the client secret too.')
        return cid, secret

    def _apps_answer(listing):
        """Channel list for the app: whether each channel has its own Google app, never the app's ID or secret."""
        return {'default': listing['default'], 'channels': [{k: c[k] for k in ('id', 'name', 'default', 'own_app', 'sign_in', 'expired')}
                                                            for c in listing['channels']]}

    @app.post('/autopost/channels/app')
    def ap_channel_app(request: Request, body: dict):
        """Give a channel its own Google app (its own API quota). It must sign in again through that app."""
        local(request)
        cid, secret = _client(body)
        try:
            return _apps_answer(youtube_channels.set_app(data, str(body.get('id') or ''), cid, secret))
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post('/autopost/channels/app/clear')
    def ap_channel_app_clear(request: Request, body: dict):
        local(request)
        try:
            return _apps_answer(youtube_channels.clear_app(data, str(body.get('id') or '')))
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post('/autopost/channels/signin')
    def ap_channel_signin(request: Request, body: dict):
        """Google's sign-in page: {id} signs that channel in again through the app it uses now; without an id a new channel
        is added, through the main app or, with client_id/client_secret, through a new Google app of its own."""
        local(request)
        try:
            if body.get('id'):
                return youtube_channels.begin_sign_in(data, str(body['id']))
            if body.get('new_app') or body.get('client_id') or body.get('client_secret'):
                return youtube_channels.begin_sign_in(data, None, *_client(body))
            return youtube_channels.begin_sign_in(data)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post('/autopost/channels/remove')
    def ap_channel_remove(request: Request, body: dict):
        local(request)
        try:
            return remove_channel(data, str(body.get('id') or ''))
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post('/autopost/settings')
    def ap_settings(request: Request, body: dict):
        local(request)
        try:
            return save_settings(data, body)
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e))

    @app.post('/autopost/discord-token')
    def ap_token(request: Request, body: dict):
        local(request)
        token = str(body.get('token') or '').strip()
        if token and not re.fullmatch(r'[\w.-]{50,100}', token):
            raise HTTPException(400, 'That does not look like a bot token. In the Developer Portal open Bot > Reset Token and copy it.')
        discord_token(token)
        discord_bot.start(data)
        return {'ok': True}

    @app.post('/autopost/youtube-app')
    def ap_youtube_app(request: Request, body: dict):
        local(request)
        cid, secret = str(body.get('client_id') or '').strip(), str(body.get('client_secret') or '').strip()
        if not re.fullmatch(r'[\w.-]+\.apps\.googleusercontent\.com', cid):
            raise HTTPException(400, 'The client ID ends with .apps.googleusercontent.com. Copy it from Google Cloud > Credentials.')
        if not secret:
            raise HTTPException(400, 'Paste the client secret too.')
        social_accounts.app_credentials('youtube', {'client_id': cid, 'client_secret': secret})
        return {'ok': True}

    @app.get('/autopost/stats')
    def ap_stats(request: Request):
        """The last fetched YouTube numbers. Never calls YouTube."""
        local(request)
        return saved_stats(data)

    @app.post('/autopost/stats/refresh')
    def ap_stats_refresh(request: Request):
        """The Update stats button: one YouTube call per 50 uploaded videos."""
        local(request)
        try:
            return refresh_stats(data)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post('/autopost/tiktok-app')
    def ap_tiktok_app(request: Request, body: dict):
        local(request)
        key, secret = str(body.get('client_key') or '').strip(), str(body.get('client_secret') or '').strip()
        if not re.fullmatch(r'[A-Za-z0-9]{8,64}', key):
            raise HTTPException(400, 'Paste the Client key from your TikTok app (developers.tiktok.com > your app > App details).')
        if not secret:
            raise HTTPException(400, 'Paste the Client secret too.')
        social_accounts.app_credentials('tiktok', {'client_id': key, 'client_secret': secret})
        return {'ok': True}

    @app.post('/autopost/tiktok-draft')
    def ap_tiktok_draft(request: Request, body: dict):
        local(request)
        try:
            return {'job': start_tiktok_draft(data, str(body.get('clip') or ''))}
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post('/autopost/test')
    def ap_test(request: Request):
        local(request)
        records = []
        for f in Path(data).glob('*.json'):
            try:
                rec = json.loads(f.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if rec.get('result', {}).get('status') == 'done' and (Path(data) / (f.stem + '.mp4')).is_file():
                records.append((f.stat().st_mtime, f.stem, rec))
        if not records:
            raise HTTPException(404, 'Make a clip first.')
        clip_id = max(records)[1]
        rid = offer(data, *clip_record(data, clip_id), force=True)
        if not rid:
            raise HTTPException(500, 'Could not queue the test clip.')
        return {'review': rid, 'clip': clip_id}

    # ---------- the Upload button on each clip (My clips, Clip editor)
    def _meta(body):
        tags = body.get('tags')
        tags = [t for t in (tags.split(',') if isinstance(tags, str) else tags or [])]
        return {'title': str(body.get('title') or '').strip()[:100], 'description': str(body.get('description') or '')[:5000], 'tags': tags}

    @app.post('/autopost/draft')
    def ap_draft(request: Request, body: dict):
        """AI-written title, description and tags for one clip, for the Upload dialog to show and edit."""
        local(request)
        try:
            clip, ctx = clip_record(data, str(body.get('clip') or ''))
        except ValueError as e:
            raise HTTPException(404, str(e))
        if isinstance(body.get('channel'), str) and body['channel']:
            ctx = {**ctx, 'channel': body['channel']}      # written for the channel picked in the dialog (its brief)
        return {**write_metadata(clip, ctx, data), 'today': published_today(data), 'daily_cap': settings(data)['daily_cap'],
                'privacy': settings(data)['privacy'], 'campaign': ctx.get('campaign'), 'creator': ctx.get('streamer')}

    @app.post('/autopost/upload')
    def ap_upload(request: Request, body: dict):
        local(request)
        privacy = body.get('privacy') or settings(data)['privacy']
        if privacy not in ('public', 'unlisted', 'private'):
            raise HTTPException(400, 'Choose public, unlisted or private.')
        m = _meta(body)
        if not m['title']:
            raise HTTPException(400, 'Give the video a title.')
        try:      # runs in the background: the app stays usable, the progress tray (tasks.js) follows it
            return {'job': start_upload(data, str(body.get('clip') or ''), m['title'], m['description'], m['tags'], privacy,
                                        str(body.get('channel') or '') or None)}
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.get('/autopost/job/{jid}')
    def ap_job(request: Request, jid: str):
        local(request)
        if jid not in JOBS:
            raise HTTPException(404, 'Unknown upload.')
        return JOBS[jid]

    @app.post('/autopost/review')
    def ap_review(request: Request, body: dict):
        """Send one clip to the Discord review channel with the text from the Upload dialog."""
        local(request)
        if discord_bot.status['state'] != 'ready':
            raise HTTPException(409, 'The Discord bot is not online. Check Settings > Auto-publish.')
        try:
            clip, ctx = clip_record(data, str(body.get('clip') or ''))
        except ValueError as e:
            raise HTTPException(404, str(e))
        try:      # the channel picked in the dialog; it can still be changed on the Discord post
            channel = youtube_channels.resolve(data, str(body.get('channel') or '') or None)[0] if body.get('channel') else None
        except ValueError as e:
            raise HTTPException(400, str(e))
        rid = offer(data, clip, ctx, force=True, meta=_meta(body), channel=channel)
        if not rid:
            raise HTTPException(500, 'Could not send it to Discord.')
        return {'review': rid}

    # ---------- TikTok share kit: caption + phone link; you post in the TikTok app, then tell Clipynator
    @app.post('/autopost/tiktok')
    def ap_tiktok(request: Request, body: dict):
        """The TikTok caption and a QR/link that gets the clip onto your phone over home Wi-Fi."""
        local(request)
        clip_id = str(body.get('clip') or '')
        try:
            clip, ctx = clip_record(data, clip_id)
        except ValueError as e:
            raise HTTPException(404, str(e))
        caption = str(body.get('caption') or '').strip() or write_tiktok_caption(clip, ctx)
        mine = [u for u in _uploads_of(clip_id) if u['platform'] == 'tiktok']
        out = {'caption': caption, 'campaign': ctx.get('campaign'), 'creator': ctx.get('streamer'),
               'posted': any(u['state'] == 'posted' for u in mine), 'draft': any(u['state'] == 'draft' for u in mine),
               'connected': tiktok_state(False)['connected']}
        if body.get('link', True):
            import share
            try:
                out['url'], out['qr'] = share.link(Path(data) / (clip_id + '.mp4'), clip.get('title') or 'Clip', caption)
            except Exception as e:      # noqa: BLE001 - no network / port taken: the caption still works
                out['link_error'] = str(e)
        return out

    @app.post('/autopost/tiktok-pc')
    def ap_tiktok_pc(request: Request, body: dict):
        """Post from this PC: save the clip to Downloads/Clipynator and show it in Explorer (the page copies the caption
        and opens TikTok's upload page itself)."""
        local(request)
        try:
            path = save_for_upload(data, str(body.get('clip') or ''))
        except ValueError as e:
            raise HTTPException(404, str(e))
        reveal(path)
        return {'path': str(path)}

    @app.post('/autopost/tiktok-posted')
    def ap_tiktok_posted(request: Request, body: dict):
        local(request)
        try:
            return {'post': mark_posted(data, str(body.get('clip') or ''), 'tiktok', body.get('url') or '')}
        except ValueError as e:
            raise HTTPException(400, str(e))

    def _uploads_of(clip_id):
        import learn
        return uploads_by_moment(data).get(learn.moment_id(data, clip_id), [])

    @app.get('/autopost/queue')
    def ap_queue(request: Request):
        local(request)
        return queue(data)

    threading.Timer(3, discord_bot.start, args=(data,)).start()
    try:          # keep watching TikTok drafts sent in the last 12 hours (the watcher stops when the app closes)
        with db(data) as con:
            for r in con.execute("select id from manual_posts where state='draft' and at>?", (time.time() - 12 * 3600,)):
                watch_tiktok_draft(data, r['id'])
    except sqlite3.Error:
        pass      # bring the bot online shortly after the app starts
