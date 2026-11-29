"""The YouTube channels connected to Clipynator, and which one is the default.

data/youtube_channels.json (no secrets in it):
    {"default": "<channel id>", "legacy": "<channel id>", "channels": [{"id", "name", "key", "own_app", "app"}]}
`key` is the credential-store key (service "NeonClipping Social") holding that channel's tokens. The first channel uses the
old single-account key "youtube", so a connection made before several channels were possible keeps working untouched; later
channels use "youtube:<channel id>". `legacy` is the first channel ever registered: uploads recorded before a review stored its
channel went there; UNKNOWN when the first sign-in replaced a dead old one (that channel is not known). `old_dead`: the old single connection's sign-in is dead (revoked / expired), so it is not asked again
and the next sign-in may take its key.

Google apps (OAuth clients): every channel signs in through the main app (Settings > Accounts, credential-store key "youtube"
in service "Clipynator Social App") unless it has its own app (`own_app`), saved under "youtube:<channel id>" in that same
service; "youtube:new" holds the app typed in for a channel that is being added, until its sign-in says which channel it is.
`app` is the key of the app that issued the channel's current tokens. Each app has its own API quota, so the daily upload
limit counts per app (autopost). A channel whose `app` is not the one it should use now (its app was switched) must sign in
again before it uploads. Client IDs and secrets live only in the credential store.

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
UNKNOWN = 'unknown'          # `legacy` when the channel of the old single connection was never learned
NEW_APP = 'youtube:new'      # the Google app typed in for a channel being added, until its sign-in says which channel it is
SWITCHED = '-'               # `app` after the channel's Google app was set or changed: no sign-in through it yet
NEW_APP_TTL = 600            # an unfinished "with a new Google app" sign-in: its app is forgotten after this many seconds
EXPIRED = "Google no longer accepts {name}'s sign-in (it expired or was revoked). Sign in to it again in Settings > Accounts (YouTube)."
SIGN_IN = '{name} now uses a different Google app. Sign in to it again in Settings > Accounts (YouTube).'
UNSURE = "Couldn't confirm your current YouTube channel. Try again in a few minutes."
RETRY = 600                 # a failed one-time migration is tried again after 10 minutes, not on every screen refresh
_lock = threading.RLock()
_failed = {}                # data folder -> when the migration last failed
_new_app_until = 0          # time.monotonic() until which NEW_APP waits for its sign-in (0 = nothing waiting)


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
            chans.append({'id': cid, 'name': str(c.get('name') or cid), 'key': str(c.get('key') or LEGACY_KEY + ':' + cid),
                          'own_app': c.get('own_app') is True, 'app': str(c.get('app') or LEGACY_KEY), 'dead': c.get('dead') is True})
    ids = [c['id'] for c in chans]
    default = raw.get('default') if raw.get('default') in ids else (ids[0] if ids else None)
    return {'default': default, 'legacy': raw.get('legacy') or None, 'channels': chans, 'old_dead': raw.get('old_dead') is True}


def write(data, reg):
    p = path(data)
    tmp = p.with_suffix('.tmp')
    out = {'default': reg.get('default'), 'legacy': reg.get('legacy'),
           'channels': [{**{k: c[k] for k in ('id', 'name', 'key')},
                         **({'own_app': True} if c.get('own_app') else {}),
                         **({'app': c['app']} if c.get('app', LEGACY_KEY) != LEGACY_KEY else {}),
                         **({'dead': True} if c.get('dead') else {})} for c in reg['channels']]}
    if reg.get('old_dead'):
        out['old_dead'] = True
    tmp.write_text(json.dumps(out, indent=1), encoding='utf-8')
    tmp.replace(p)


def find(reg, cid):
    return next((c for c in reg['channels'] if c['id'] == cid), None) if cid else None


def own_key(cid):
    """Credential-store key of a channel's own Google app."""
    return LEGACY_KEY + ':' + cid


def expected_app(c):
    """The app a channel should sign in with now: its own, or the main one."""
    return own_key(c['id']) if c.get('own_app') else LEGACY_KEY


def needs_sign_in(c):
    """Sign in again first: its sign-in is dead (renewal refused: revoked or expired), or its tokens came from another app
    than the one it uses now (its app was switched)."""
    return bool(c.get('dead')) or c.get('app', LEGACY_KEY) != expected_app(c)


def mark_dead(data, key):
    """Google refused to renew the sign-in stored under credential-store key `key`: show that channel as Sign in again."""
    if data is None:
        return
    with _lock:
        reg = read(data)
        c = next((x for x in reg['channels'] if x['key'] == key), None)
        if c and not c.get('dead'):
            c['dead'] = True
            write(data, reg)


def app_of(data, cid):
    """The Google app whose quota an upload to `cid` uses ('youtube' = the main app)."""
    c = find(read(data), cid)
    return c['app'] if c else LEGACY_KEY


def several_apps(data):
    return any(c['own_app'] or c['app'] != LEGACY_KEY for c in read(data)['channels'])


def app_label(data, app):
    """'the main Google app' or "<channel>'s own Google app" (for messages)."""
    c = find(read(data), app.split(':', 1)[1]) if app != LEGACY_KEY and ':' in app else None
    return f"{c['name']}'s own Google app" if c else 'the main Google app'


def check_ready(data, cid):
    """Refuse an upload to a channel that must sign in again (its Google app was switched)."""
    c = find(read(data), cid)
    if c and c.get('dead'):
        raise ValueError(EXPIRED.format(name=c['name']))
    if c and needs_sign_in(c):
        raise ValueError(SIGN_IN.format(name=c['name']))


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


def old_tokens():
    """True when the old single-connection key ("youtube") still holds a sign-in."""
    import social_accounts
    try:
        return bool(social_accounts.vault(LEGACY_KEY).get('access_token'))
    except ValueError:
        return False


def _dead(error):
    """Did this failure say the sign-in itself is dead (only a new sign-in helps), rather than a passing problem?"""
    import social_accounts
    return isinstance(error, social_accounts.Reconnect) or getattr(error, 'status', None) == 401


def migrate(data, force=False):
    """The single channel connected before several were possible: register it once as the default (one API call).
    Never calls YouTube when nothing is connected, or once its sign-in turned out dead. A passing failure (quota, network,
    server) is tried again after RETRY seconds, or at once with `force`. Returns the registry."""
    with _lock:
        reg = read(data)
        if reg['channels'] or reg['old_dead'] or not old_tokens():
            return reg
        if not force and time.time() - _failed.get(str(data), 0) < RETRY:
            return reg
        try:
            ch = mine(LEGACY_KEY)
        except (ValueError, KeyError, IndexError, TypeError) as e:
            if _dead(e):                  # remembered until a new sign-in: no more channels.list calls on screen loads
                reg['old_dead'] = True
                write(data, reg)
            else:
                _failed[str(data)] = time.time()
            return reg
        _failed.pop(str(data), None)
        reg = {'default': ch['id'], 'legacy': reg['legacy'] or ch['id'],
               'channels': [{**ch, 'key': LEGACY_KEY, 'own_app': False, 'app': LEGACY_KEY}], 'old_dead': False}
        write(data, reg)
        return reg


def drop_new_app():
    """Forget the app typed in for a channel being added (its sign-in finished, was abandoned or replaced)."""
    global _new_app_until
    import social_accounts
    _new_app_until = 0
    try:
        social_accounts.forget_app(NEW_APP)
    except ValueError:
        pass


def expire_new_app():
    """An abandoned "with a new Google app" sign-in: its client secret does not stay in the credential store."""
    if _new_app_until and time.monotonic() > _new_app_until:
        drop_new_app()


def listing(data):
    """What the app shows: {'default': id, 'channels': [{'id','name','default'}]} (no keys, no tokens)."""
    expire_new_app()
    reg = migrate(data)
    return {'default': reg['default'], 'channels': [{'id': c['id'], 'name': c['name'], 'default': c['id'] == reg['default'],
                                                     'own_app': c['own_app'], 'sign_in': needs_sign_in(c), 'expired': bool(c.get('dead'))}
                                                    for c in reg['channels']],
            'reconnect': not reg['channels'] and reg['old_dead']}     # the old sign-in is dead: show Connect again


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


def _refusal(reg, ch, app, target):
    """Why this sign-in must not be stored ('' = it may). A sign-in never replaces another channel's working sign-in."""
    c = find(reg, ch['id'])
    if target and ch['id'] != target:
        want = find(reg, target)
        want = want['name'] if want else 'another channel'
        return f"You signed in to {ch['name']}, but this sign-in was for {want}. Sign in again and pick the account that owns {want}."
    if c and app == NEW_APP:
        return (f"{c['name']} is already connected. To give it its own Google app, open Use its own Google app on "
                f"{c['name']} instead.")
    if c and app != NEW_APP and app != expected_app(c):
        uses = f"its own Google app" if c['own_app'] else 'the main Google app'
        return f"You signed in to {c['name']}, but {c['name']} uses {uses}. Press Sign in again on {c['name']} instead."
    return ''


def connected(data, tokens, app=None, target=None):
    """After a Google sign-in: learn which channel the new tokens belong to, store them under that channel's key and register
    it (the first channel becomes the default). `app`: the Google app the sign-in used (None = the main app; NEW_APP = one
    typed in for this channel, which then becomes the channel's own app). `target`: the channel this sign-in was for
    ("Sign in again"), None when adding one. A sign-in for the wrong channel or through the wrong app is refused and stores
    nothing. Returns {'id','name'}."""
    app = app or LEGACY_KEY
    try:
        ch = mine(token=tokens['access_token'])
    except ValueError:
        if app == NEW_APP:
            drop_new_app()
        raise
    import social_accounts
    with _lock:
        reg = migrate(data, force=True)          # the old connection is registered first, so its tokens are never overwritten
        if not reg['channels'] and not reg['old_dead'] and old_tokens():
            raise ValueError(UNSURE)             # it could not be confirmed (quota, network): keep its tokens, try again later
        why = _refusal(reg, ch, app, target)
        if why:
            if app == NEW_APP:
                drop_new_app()
            raise ValueError(why)
        replaced = reg.get('old_dead', False)               # a dead old sign-in may be replaced: its key is taken over below
        reg['old_dead'] = False
        c = find(reg, ch['id'])
        if c:
            c['name'] = ch['name']
        else:
            c = {**ch, 'key': LEGACY_KEY if not reg['channels'] else LEGACY_KEY + ':' + ch['id'], 'own_app': False, 'app': LEGACY_KEY}
            reg['channels'].append(c)
        reg['default'] = reg['default'] or ch['id']
        # uploads from before channels were stored went to the old connection's channel: when it died unknown, they are
        # attributed to no channel (rather than to this one, which may be a different channel)
        reg['legacy'] = reg['legacy'] or (UNKNOWN if replaced else ch['id'])
        if app == NEW_APP:                       # the app typed in for a new channel is now this channel's own app
            creds = social_accounts.app_credentials(NEW_APP)
            if not creds.get('client_id'):
                raise ValueError('The Google app for this channel was not saved. Enter it again and sign in.')
            social_accounts.app_credentials(own_key(ch['id']), creds)
            drop_new_app()
            app = own_key(ch['id'])
            c['own_app'] = True
        c['app'] = app                           # the refresh token belongs to this app: renewals must use it
        c['dead'] = False
        social_accounts.vault(c['key'], {**tokens, 'app': app})
        write(data, reg)
    return ch


def set_app(data, cid, client_id, client_secret):
    """Give a channel its own Google app (own API quota). Its current sign-in belongs to the old app: sign in again."""
    import social_accounts
    with _lock:
        reg = read(data)
        c = find(reg, cid)
        if not c:
            raise ValueError(GONE)
        social_accounts.app_credentials(own_key(cid), {'client_id': client_id, 'client_secret': client_secret})
        c['own_app'] = True
        c['app'] = SWITCHED                      # even a changed own app: the tokens belong to the previous one
        write(data, reg)
    return listing(data)


def clear_app(data, cid):
    """Back to the main Google app: the channel's own app is forgotten; it signs in again through the main app."""
    import social_accounts
    with _lock:
        reg = read(data)
        c = find(reg, cid)
        if not c:
            raise ValueError(GONE)
        social_accounts.forget_app(own_key(cid))
        c['own_app'] = False
        write(data, reg)
    return listing(data)


def begin_sign_in(data, cid=None, client_id=None, client_secret=None):
    """Google's consent screen URL: for channel `cid` (through the app it uses now), or for a new channel, through the main
    app or, with client_id/secret, through a new app of its own."""
    global _new_app_until
    import social_accounts
    if cid:
        c = find(read(data), cid)
        if not c:
            raise ValueError(GONE)
        drop_new_app()
        return social_accounts.begin('youtube', expected_app(c) if c['own_app'] else None, target=cid)
    if client_id:
        social_accounts.app_credentials(NEW_APP, {'client_id': client_id, 'client_secret': client_secret})
        _new_app_until = time.monotonic() + NEW_APP_TTL
        return social_accounts.begin('youtube', NEW_APP)
    drop_new_app()
    return social_accounts.begin('youtube')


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
        social_accounts.forget_app(own_key(cid))         # its own Google app, if it had one
        reg['channels'] = [x for x in reg['channels'] if x['id'] != cid]
        if reg['default'] == cid:
            reg['default'] = reg['channels'][0]['id'] if reg['channels'] else None
        write(data, reg)
    return listing(data)
