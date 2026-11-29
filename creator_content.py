"""Creator content: a saved creator's past live streams, clips and videos, with thumbnails, to watch or clip from.

Read with yt-dlp's flat listing of the public channel pages (no YouTube API quota is used). Each creator gets the tabs their
links allow: Twitch past streams and clips (twitch.tv/<name>), YouTube live streams and videos (youtube.com/@name). Results are
kept in memory for 10 minutes; Refresh reads them again.
"""
import re
import threading
import time
from urllib.parse import quote

TTL = 600
LIMIT = 30
TWITCH = re.compile(r'(?:https?://)?(?:www\.|m\.)?twitch\.tv/([A-Za-z0-9_]{2,40})', re.I)
YOUTUBE = re.compile(r'(?:https?://)?(?:www\.|m\.)?youtube\.com/(@[-\w.]{2,60}|channel/UC[\w-]{20,24}|(?:c|user)/[-\w.]{2,60})', re.I)
VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')
# key, label, platform, page path (after the channel), what the cards are
TABS = (('tw_vods', 'Twitch · Past streams', 'twitch', '/videos?filter=archives'),
        ('tw_clips', 'Twitch · Top clips (30 days)', 'twitch', '/clips?filter=clips&range=30d'),
        ('yt_streams', 'YouTube · Live streams', 'youtube', '/streams'),
        ('yt_videos', 'YouTube · Videos', 'youtube', '/videos'))

_cache = {}
_lock = threading.Lock()


class _Quiet:
    def debug(self, m):
        pass

    def warning(self, m):
        pass

    def error(self, m):
        pass


def channels(creator):
    """{'twitch': name, 'youtube': '@handle' | 'channel/UC…'} from the creator's own link and their profile links."""
    out = {}
    for url in [creator.get('url') or ''] + list((creator.get('links') or {}).values()):
        url = str(url or '')
        m = TWITCH.search(url)
        if m and 'twitch' not in out and m.group(1).lower() not in ('videos', 'directory', 'settings'):
            out['twitch'] = m.group(1)
        m = YOUTUBE.search(url)
        if m and 'youtube' not in out:
            out['youtube'] = m.group(1)
    ref = str(creator.get('ref') or '')
    if creator.get('platform') == 'twitch' and 'twitch' not in out and re.fullmatch(r'[A-Za-z0-9_]{2,40}', ref):
        out['twitch'] = ref
    if creator.get('platform') == 'youtube' and 'youtube' not in out and ref.startswith('@'):
        out['youtube'] = ref
    return out


def tabs_for(creator):
    have = channels(creator)
    rows = [(plat != creator.get('platform'), i, k, label) for i, (k, label, plat, _) in enumerate(TABS) if plat in have]
    return [{'key': k, 'label': label} for _, _, k, label in sorted(rows)]      # their own platform first


def page_url(creator, key):
    have = channels(creator)
    for k, _, plat, path in TABS:
        if k == key and plat in have:
            if plat == 'twitch':
                return f'https://www.twitch.tv/{have["twitch"]}{path}'
            return f'https://www.youtube.com/{quote(have["youtube"], safe="/@")}{path}'
    raise ValueError('This creator has no such tab. Add their Twitch or YouTube link in Edit profile.')


def _thumb(row, platform):
    if platform == 'youtube':
        return f"https://i.ytimg.com/vi/{row['id']}/mqdefault.jpg"
    t = row.get('thumbnail') or ''
    if not t and row.get('thumbnails'):
        t = (row['thumbnails'][-1] or {}).get('url') or ''
    return str(t).replace('%{width}', '320').replace('%{height}', '180').replace('{width}', '320').replace('{height}', '180')


def normalize(listing, key):
    """Cards for one tab: [{'id','url','title','thumb','duration','published','views','live'}], newest first as listed."""
    platform = 'twitch' if key.startswith('tw_') else 'youtube'
    out = []
    for row in (listing or {}).get('entries') or []:
        if not row or not row.get('title'):
            continue
        if platform == 'youtube':
            if not VIDEO_ID.fullmatch(str(row.get('id') or '')) or '/shorts/' in str(row.get('url') or ''):
                continue
            status = row.get('live_status')
            if status == 'is_upcoming':
                continue
            url = 'https://www.youtube.com/watch?v=' + row['id']
            live = status == 'is_live'
        else:
            url = str(row.get('url') or row.get('webpage_url') or '')
            if not url.startswith('https://www.twitch.tv/'):
                continue
            live = False
        try:
            duration = float(row['duration']) if row.get('duration') else None
        except (TypeError, ValueError):
            duration = None
        out.append({'id': str(row.get('id')), 'url': url, 'title': str(row['title'])[:200], 'thumb': _thumb(row, platform),
                    'duration': duration, 'published': row.get('timestamp'), 'views': row.get('view_count'), 'live': live})
    return out[:LIMIT]


def read(url, key):
    from yt_dlp import YoutubeDL
    options = {'extract_flat': 'in_playlist', 'playlistend': LIMIT, 'skip_download': True, 'socket_timeout': 15,
               'quiet': True, 'no_warnings': True, 'logger': _Quiet(),
               'extractor_args': {'youtubetab': {'approximate_date': ['true']}}}
    with YoutubeDL(options) as y:
        try:
            listing = y.extract_info(url, download=False)
        except Exception as e:      # noqa: BLE001 - yt-dlp raises many kinds; a channel without the tab is just empty
            msg = str(e)
            if 'does not have a' in msg or 'no videos' in msg.lower():
                return []
            raise ValueError('Could not read this list from ' + ('Twitch' if 'twitch' in url else 'YouTube') +
                             '. Try Refresh in a minute.') from None
    return normalize(listing, key)


def content(creator, key=None, refresh=False):
    tabs = tabs_for(creator)
    if not tabs:
        return {'tabs': [], 'tab': None, 'items': [], 'checked': None,
                'note': 'Add their Twitch or YouTube link in Edit profile to see their streams and videos here.'}
    key = key if key in {t['key'] for t in tabs} else tabs[0]['key']
    url = page_url(creator, key)
    now = time.time()
    with _lock:
        hit = _cache.get((creator['id'], key, url))
    if hit and not refresh and now - hit[0] < TTL:
        return {'tabs': tabs, 'tab': key, 'items': hit[1], 'checked': hit[0], 'page': url}
    items = read(url, key)
    with _lock:
        _cache[(creator['id'], key, url)] = (now, items)
    return {'tabs': tabs, 'tab': key, 'items': items, 'checked': now, 'page': url}


def attach(app, data):
    from fastapi import HTTPException
    import creators

    @app.get('/creators/{cid}/content')
    def creator_content(cid: str, tab: str = '', refresh: int = 0):
        row = next((c for c in creators.read_store(data) if c['id'] == cid), None)
        if not row:
            raise HTTPException(404, 'That creator is not saved any more.')
        try:
            out = content(row, tab or None, bool(refresh))
        except ValueError as e:
            raise HTTPException(502, str(e))
        return {'creator': {'id': row['id'], 'name': row.get('display_name') or row['name']}, **out}
