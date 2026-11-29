"""The YouTube channels connected to Clipynator, and which one is the default.

data/youtube_channels.json (no secrets in it):
    {"default": "<channel id>", "legacy": "<channel id>", "channels": [{"id", "name", "key"}]}
`key` is the credential-store key (service "NeonClipping Social") holding that channel's tokens. The first channel uses the
old single-account key "youtube", so a connection made before several channels were possible keeps working untouched; later
channels use "youtube:<channel id>". `legacy` is the first channel ever registered: uploads recorded before a review stored its
channel went there.

Callers address a channel as "youtube:<channel id>" (social.call / social_accounts.access_token); plain "youtube" means the
default channel. Learning a channel's id and name costs one channels.list call (1 quota unit) when it is connected; nothing
here ever polls YouTube.
"""
import json
import threading
import time
from pathlib import Path

FILE = 'youtube_channels.json'
LEGACY_KEY = 'youtube'
GONE = 'That YouTube channel is not connected any more.'
RETRY = 600                 # a failed one-time migration is tried again after 10 minutes, not on every screen refresh
_lock = threading.RLock()
_failed = {}                # data folder -> when the migration last failed


def path(data):
    return Path(data) / FILE


def read(data):
    """The registry as saved (never calls YouTube): {'default', 'legacy', 'channels': [{'id','name','key'}]}."""
    try:
        raw = json.loads(path(data).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    chans = []
    for c in raw.get('channels') or []:
        if isinstance(c, dict) and c.get('id') and not any(x['id'] == str(c['id']) for x in chans):
            cid = str(c['id'])
            chans.append({'id': cid, 'name': str(c.get('name') or cid), 'key': str(c.get('key') or LEGACY_KEY + ':' + cid)})
    ids = [c['id'] for c in chans]
    default = raw.get('default') if raw.get('default') in ids else (ids[0] if ids else None)
    return {'default': default, 'legacy': raw.get('legacy') or None, 'channels': chans}


def write(data, reg):
    p = path(data)
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps({'default': reg.get('default'), 'legacy': reg.get('legacy'),
                               'channels': [{k: c[k] for k in ('id', 'name', 'key')} for c in reg['channels']]}, indent=1),
                   encoding='utf-8')
    tmp.replace(p)


def find(reg, cid):
    return next((c for c in reg['channels'] if c['id'] == cid), None) if cid else None


def name(data, cid):
    """The channel's name, or '' when it is not registered."""
    c = find(read(data), cid)
    return c['name'] if c else ''


def vault_key(data, address):
    """'youtube' (the default channel) or 'youtube:<channel id>' -> the credential-store key holding its tokens."""
    if data is None:
        return address
    reg = read(data)
    c = find(reg, reg['default'] if address == LEGACY_KEY else address.split(':', 1)[1])
    return c['key'] if c else address


def mine(address=None, token=None):
    """{'id','name'} of the channel these tokens belong to: one channels.list call (1 quota unit)."""
    import social
    headers = {'Authorization': 'Bearer ' + token} if token else {}
    items = social.call('GET', social.YT + '/channels', None if token else address, headers=headers,
                        params={'part': 'snippet', 'mine': 'true'}).json().get('items') or []
    if not items:
        raise ValueError('That Google account has no YouTube channel. Sign in again and pick the account (or brand account) that owns the channel.')
    return {'id': str(items[0]['id']), 'name': str(items[0]['snippet']['title'])}


def migrate(data, force=False):
    """The single channel connected before several were possible: register it once as the default (one API call).
    Never calls YouTube when nothing is connected. Returns the registry."""
    with _lock:
        reg = read(data)
        if reg['channels']:
            return reg
        import social_accounts
        try:
            has = bool(social_accounts.vault(LEGACY_KEY).get('access_token'))
        except ValueError:
            has = False
        if not has or (not force and time.time() - _failed.get(str(data), 0) < RETRY):
            return reg
        try:
            ch = mine(LEGACY_KEY)
        except (ValueError, KeyError, IndexError, TypeError):
            _failed[str(data)] = time.time()
            return reg
        _failed.pop(str(data), None)
        reg = {'default': ch['id'], 'legacy': reg['legacy'] or ch['id'], 'channels': [{**ch, 'key': LEGACY_KEY}]}
        write(data, reg)
        return reg


def listing(data):
    """What the app shows: {'default': id, 'channels': [{'id','name','default'}]} (no keys, no tokens)."""
    reg = migrate(data)
    return {'default': reg['default'], 'channels': [{'id': c['id'], 'name': c['name'], 'default': c['id'] == reg['default']}
                                                    for c in reg['channels']]}


def resolve(data, cid=None):
    """(channel id, address for social.call) for an upload to `cid` (None = the default channel). ('', 'youtube') when no
    channel is registered (the old single connection, or a token from the environment)."""
    reg = read(data)
    cid = cid or reg['default']
    if not cid:
        return '', LEGACY_KEY
    if not find(reg, cid):
        raise ValueError(GONE)
    return cid, LEGACY_KEY + ':' + cid


def connected(data, tokens):
    """After a Google sign-in: learn which channel the new tokens belong to, store them under that channel's key and register
    it (the first channel becomes the default). Returns {'id','name'}."""
    ch = mine(token=tokens['access_token'])
    import social_accounts
    with _lock:
        reg = migrate(data, force=True)          # the old connection is registered first, so its tokens are never overwritten
        c = find(reg, ch['id'])
        if c:
            c['name'] = ch['name']
        else:
            c = {**ch, 'key': LEGACY_KEY if not reg['channels'] else LEGACY_KEY + ':' + ch['id']}
            reg['channels'].append(c)
        reg['default'] = reg['default'] or ch['id']
        reg['legacy'] = reg['legacy'] or ch['id']
        social_accounts.vault(c['key'], tokens)
        write(data, reg)
    return ch


def set_default(data, cid):
    with _lock:
        reg = read(data)
        if not find(reg, cid):
            raise ValueError(GONE)
        reg['default'] = cid
        write(data, reg)
    return listing(data)


def remove(data, cid):
    """Forget a channel: its tokens leave the credential store and it leaves the list. The next one becomes the default."""
    import social_accounts
    with _lock:
        reg = read(data)
        c = find(reg, cid)
        if not c:
            raise ValueError(GONE)
        social_accounts.forget(c['key'])
        reg['channels'] = [x for x in reg['channels'] if x['id'] != cid]
        if reg['default'] == cid:
            reg['default'] = reg['channels'][0]['id'] if reg['channels'] else None
        write(data, reg)
    return listing(data)
