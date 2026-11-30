"""What performs, per YouTube channel, from numbers the tool already has (no extra API calls): the views saved by "Update stats"
in My clips (youtube_stats.json), the uploads (reviews), and each clip's own record (length, heading, title). Plus channel briefs:
a short note per channel (audience, tone, what works, what to avoid) that the AI follows when it writes posts for that channel.

Nothing here changes what Make clips does unless the Smart pipeline is on (length preference) or you write a brief.
"""
import json
import math
import re
import statistics
import time
from pathlib import Path

MIN_UPLOADS = 4          # fewer uploads than this on a channel: too few to say what works
BRIEF_MAX = 1200         # characters of a channel brief
LENGTHS = ((0, 30, 'under 30 s'), (30, 45, '30-45 s'), (45, 60, '45-60 s'), (60, 1e9, 'over 60 s'))


def _record(data, clip):
    try:
        return json.loads((Path(data) / (clip + '.json')).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _length(rec):
    try:
        return float(rec['result']['meta']['duration'])
    except (KeyError, TypeError, ValueError):
        s = rec.get('settings') or {}
        try:
            return float(s.get('end', 0)) - float(s.get('start', 0))
        except (TypeError, ValueError):
            return None


def _style(hook):
    hook = str(hook or '').strip()
    if not hook:
        return 'no heading'
    if hook.endswith('?!') or hook.endswith('!?'):
        return 'question + shock (?!)'
    if hook.endswith('?'):
        return 'question'
    if hook.endswith('!'):
        return 'exclamation'
    return 'statement'


def uploads(data):
    """[{'channel_id', 'channel', 'clip', 'video', 'views', 'likes', 'title', 'hook', 'seconds', 'story', 'hype'}] for every
    YouTube upload that has saved stats and is not gone."""
    import autopost
    stats = autopost.saved_stats(data).get('videos', {})
    out = []
    for moment, ups in autopost.youtube_uploads(data).items():
        for u in ups:
            st = stats.get(u['id'])
            if not st or st.get('gone') or st.get('views') is None:
                continue
            clip = None
            try:
                with autopost.db(data) as con:
                    row = con.execute("select clip from reviews where youtube_id=? order by decided desc limit 1", (u['id'],)).fetchone()
                clip = row['clip'] if row else None
            except Exception:      # noqa: BLE001
                clip = None
            rec = _record(data, clip) if clip else {}
            s = rec.get('settings') or {}
            out.append({'channel_id': u.get('channel_id') or '', 'channel': u.get('channel') or '', 'clip': clip, 'video': u['id'],
                        'views': int(st['views']), 'likes': st.get('likes'), 'title': u.get('title') or s.get('title') or '',
                        'hook': s.get('hook') or '', 'seconds': _length(rec), 'story': bool(s.get('story')), 'hype': s.get('hype') is True})
    return out


def _relative(rows, key):
    """{group: (median views of the group / median views of all, count)} for groups with at least 2 uploads."""
    base = statistics.median(r['views'] for r in rows) or 1
    groups = {}
    for r in rows:
        g = key(r)
        if g is not None:
            groups.setdefault(g, []).append(r['views'])
    return {g: (round(statistics.median(v) / base, 2), len(v)) for g, v in groups.items() if len(v) >= 2}


def _length_group(r):
    if r['seconds'] is None:
        return None
    return next(name for lo, hi, name in LENGTHS if lo <= r['seconds'] < hi)


def channel_insights(data, channel_id=None, rows=None):
    """What works on one channel (None: all channels together): {'uploads', 'median_views', 'by_length', 'by_style', 'by_hype',
    'top': [{title, hook, views}], 'lines': [plain sentences]}; 'lines' is [] with fewer than MIN_UPLOADS uploads."""
    rows = [r for r in (rows if rows is not None else uploads(data)) if channel_id is None or r['channel_id'] == channel_id]
    out = {'uploads': len(rows), 'median_views': int(statistics.median(r['views'] for r in rows)) if rows else 0,
           'by_length': {}, 'by_style': {}, 'by_hype': {}, 'top': [], 'lines': []}
    if len(rows) < MIN_UPLOADS:
        return out
    out['by_length'] = _relative(rows, _length_group)
    out['by_style'] = _relative(rows, lambda r: _style(r['hook']))
    out['by_hype'] = _relative(rows, lambda r: 'Hype edit' if r['hype'] else 'plain edit')
    out['top'] = [{'title': r['title'], 'hook': r['hook'], 'views': r['views']} for r in sorted(rows, key=lambda r: -r['views'])[:3]]
    lines = [f"{len(rows)} uploads, median {out['median_views']:,} views."]
    for label, table in (('Length', out['by_length']), ('Heading style', out['by_style']), ('Edit', out['by_hype'])):
        if len(table) >= 2:
            best = max(table.items(), key=lambda kv: kv[1][0])
            worst = min(table.items(), key=lambda kv: kv[1][0])
            if best[1][0] >= 1.15 and best[0] != worst[0]:
                lines.append(f'{label}: {best[0]} does best ({best[1][0]:g}x the median, {best[1][1]} uploads); '
                             f'{worst[0]} does worst ({worst[1][0]:g}x).')
    if out['top']:
        lines.append('Best so far: ' + '; '.join(f"\"{t['hook'] or t['title']}\" ({t['views']:,} views)" for t in out['top']) + '.')
    out['lines'] = lines
    return out


def length_preference(data, channel_id=None):
    """A small ranking nudge by clip length, like social.duration_preferences: {15 s bucket: -.03 .. +.03} from the views of the
    channel's uploads (MIN_UPLOADS at least). Used by Make clips only with the Smart pipeline on."""
    rows = [r for r in uploads(data) if (channel_id is None or r['channel_id'] == channel_id) and r['seconds']]
    if len(rows) < MIN_UPLOADS:
        return {}
    base = statistics.median(r['views'] for r in rows) or 1
    buckets = {}
    for r in rows:
        buckets.setdefault(int(r['seconds'] // 15), []).append(r['views'] / base - 1)
    return {b: max(-.03, min(.03, .03 * math.tanh(sum(v) / len(v)))) for b, v in buckets.items() if len(v) >= 2}


# ---------------------------------------------------------------------------------------------------------------- briefs
def _briefs_path(data):
    return Path(data) / 'channel_briefs.json'


def briefs(data):
    try:
        got = json.loads(_briefs_path(data).read_text(encoding='utf-8'))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def clean_brief(text):
    text = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]+', ' ', str(text or ''))
    return '\n'.join(line.rstrip() for line in text.strip().splitlines())[:BRIEF_MAX]


def brief(data, channel_id):
    """The brief for a channel ('' when none). channel_id None or '': the default channel's."""
    if not channel_id:
        try:
            import autopost
            reg = autopost._channels(data)
            channel_id = next((c['id'] for c in reg['channels'] if c.get('default')), None) or (reg['channels'][0]['id'] if reg['channels'] else '')
        except Exception:      # noqa: BLE001
            channel_id = ''
    row = briefs(data).get(channel_id or '')
    return clean_brief(row.get('text')) if isinstance(row, dict) else ''


def save_brief(data, channel_id, text):
    if not isinstance(channel_id, str) or not re.fullmatch(r'[\w-]{1,64}', channel_id):
        raise ValueError('Pick a connected channel.')
    allb = briefs(data)
    text = clean_brief(text)
    if text:
        allb[channel_id] = {'text': text, 'updated': time.time()}
    else:
        allb.pop(channel_id, None)
    tmp = _briefs_path(data).with_suffix('.tmp')
    tmp.write_text(json.dumps(allb, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(_briefs_path(data))
    return allb.get(channel_id)


def suggested_brief(data, channel_id, name=''):
    """A starting brief from the channel's results: what works, in plain lines. '' when there are too few uploads."""
    got = channel_insights(data, channel_id)
    if not got['lines']:
        return ''
    head = f"Channel: {name}." if name else ''
    return clean_brief('\n'.join(x for x in [head, 'What the numbers say:'] + ['- ' + l for l in got['lines']] +
                                 ['Write titles and descriptions in the style of the best ones above.'] if x))


def attach(app, data):
    from fastapi import HTTPException

    @app.get('/insights')
    def get_insights(channel: str = ''):
        import autopost
        rows = uploads(data)
        reg = autopost._channels(data)
        chans = [{'id': c['id'], 'name': c['name'], 'brief': brief(data, c['id']), **channel_insights(data, c['id'], rows)} for c in reg['channels']]
        return {'all': channel_insights(data, None, rows), 'channels': chans, 'stats_updated': autopost.saved_stats(data).get('updated', 0)}

    @app.post('/insights/brief')
    def post_brief(body: dict):
        try:
            row = save_brief(data, str(body.get('channel') or ''), body.get('text'))
        except ValueError as error:
            raise HTTPException(400, str(error))
        return {'ok': True, 'brief': row}

    @app.get('/insights/suggest')
    def get_suggest(channel: str, name: str = ''):
        return {'text': suggested_brief(data, channel, name)}
