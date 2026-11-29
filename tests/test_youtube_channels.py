"""Several YouTube channels: the registry (data/youtube_channels.json), the one-time migration of the old single connection,
which credential-store key a new sign-in lands in, and tokens looked up per channel. Nothing here talks to Google or the
real credential store: HTTP and keyring are mocked."""
import json, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import social_accounts
import youtube_channels as yc


class FakeVault:
    """Stands in for the Windows credential store: tokens (service 'NeonClipping Social') in `store`, developer apps
    (service 'Clipynator Social App') in `apps`."""
    def __init__(self, apps=None, **entries):
        self.store = {k.replace('__', ':'): json.dumps(v) for k, v in entries.items()}
        self.apps = {k: json.dumps(v) for k, v in (apps or {}).items()}

    def _box(self, service):
        return {'NeonClipping Social': self.store, 'Clipynator Social App': self.apps}.get(service, {})

    def get(self, service, key):
        return self._box(service).get(key)

    def set(self, service, key, value):
        self._box(service)[key] = value

    def delete(self, service, key):
        self._box(service).pop(key, None)

    def app(self, key):
        return json.loads(self.apps.get(key, '{}'))

    def read(self, key):
        return json.loads(self.store.get(key, '{}'))

    def patch(self):
        return mock.patch.multiple('keyring', get_password=mock.DEFAULT, set_password=mock.DEFAULT, delete_password=mock.DEFAULT)

    def __enter__(self):
        self._p = self.patch()
        m = self._p.__enter__()
        m['get_password'].side_effect = self.get
        m['set_password'].side_effect = self.set
        m['delete_password'].side_effect = self.delete
        return self

    def __exit__(self, *a):
        self._p.__exit__(*a)


def live(token):
    return {'access_token': token, 'refresh_token': 'r-' + token, 'expires_at': time.time() + 3600}


def mine_answer(cid, name):
    r = mock.Mock()
    r.json.return_value = {'items': [{'id': cid, 'snippet': {'title': name}}]}
    return r


class Registry(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        yc._failed.clear()

    def test_nothing_connected_means_no_registry_and_no_api_call(self):
        with FakeVault(), mock.patch('social.call') as call:
            self.assertEqual(yc.listing(self.d), {'default': None, 'channels': [], 'reconnect': False})
        call.assert_not_called()
        self.assertFalse((Path(self.d) / 'youtube_channels.json').exists())

    def test_old_single_connection_is_registered_once_as_the_default(self):
        with FakeVault(youtube=live('old')), mock.patch('social.call', return_value=mine_answer('UCold', 'Old Channel')) as call:
            first = yc.listing(self.d)
            second = yc.listing(self.d)
        self.assertEqual(call.call_count, 1)                               # one channels.list call, ever
        self.assertEqual(call.call_args[0][2], 'youtube')                  # with the old tokens
        self.assertEqual(first, second)
        self.assertEqual(first, {'default': 'UCold', 'channels': [{'id': 'UCold', 'name': 'Old Channel', 'default': True, 'own_app': False, 'sign_in': False, 'expired': False}], 'reconnect': False})
        saved = json.loads((Path(self.d) / 'youtube_channels.json').read_text(encoding='utf-8'))
        self.assertEqual(saved['channels'], [{'id': 'UCold', 'name': 'Old Channel', 'key': 'youtube'}])
        self.assertNotIn('token', json.dumps(saved))                       # no tokens in the file

    def test_a_failed_migration_is_not_retried_at_once(self):
        with FakeVault(youtube=live('old')), mock.patch('social.call', side_effect=ValueError('Platform returned HTTP 401')) as call:
            self.assertEqual(yc.listing(self.d)['channels'], [])
            self.assertEqual(yc.listing(self.d)['channels'], [])
        self.assertEqual(call.call_count, 1)

    def test_first_sign_in_uses_the_old_key_and_becomes_default(self):
        with FakeVault() as v, mock.patch('social.call', return_value=mine_answer('UCa', 'A')) as call:
            ch = yc.connected(self.d, live('a'))
        self.assertEqual(ch, {'id': 'UCa', 'name': 'A'})
        self.assertEqual(call.call_args.kwargs['headers'], {'Authorization': 'Bearer a'})     # asked with the new token
        self.assertEqual(v.read('youtube')['access_token'], 'a')
        self.assertEqual(yc.read(self.d)['default'], 'UCa')

    def test_another_channel_gets_its_own_key_and_the_default_stays(self):
        with FakeVault() as v:
            with mock.patch('social.call', return_value=mine_answer('UCa', 'A')):
                yc.connected(self.d, live('a'))
            with mock.patch('social.call', return_value=mine_answer('UCb', 'B')):
                yc.connected(self.d, live('b'))
        self.assertEqual(v.read('youtube')['access_token'], 'a')               # the first channel's tokens are untouched
        self.assertEqual(v.read('youtube:UCb')['access_token'], 'b')
        reg = yc.read(self.d)
        self.assertEqual(reg['default'], 'UCa')
        self.assertEqual([(c['id'], c['key']) for c in reg['channels']], [('UCa', 'youtube'), ('UCb', 'youtube:UCb')])

    def test_signing_in_to_a_registered_channel_again_replaces_its_tokens(self):
        with FakeVault() as v:
            with mock.patch('social.call', return_value=mine_answer('UCa', 'A')):
                yc.connected(self.d, live('a'))
            with mock.patch('social.call', return_value=mine_answer('UCb', 'B')):
                yc.connected(self.d, live('b'))
            with mock.patch('social.call', return_value=mine_answer('UCb', 'B renamed')):
                yc.connected(self.d, live('b2'))
        self.assertEqual(v.read('youtube:UCb')['access_token'], 'b2')
        self.assertEqual([c['name'] for c in yc.read(self.d)['channels']], ['A', 'B renamed'])

    def test_adding_a_channel_before_the_old_one_was_registered_keeps_the_old_one(self):
        def answer(method, url, platform=None, **kw):
            return mine_answer('UCold', 'Old') if platform == 'youtube' else mine_answer('UCnew', 'New')
        with FakeVault(youtube=live('old')) as v, mock.patch('social.call', side_effect=answer):
            yc.connected(self.d, live('new'))
        self.assertEqual(v.read('youtube')['access_token'], 'old')
        self.assertEqual(v.read('youtube:UCnew')['access_token'], 'new')
        self.assertEqual(yc.read(self.d)['default'], 'UCold')

    def test_a_google_account_without_a_channel_is_refused(self):
        empty = mock.Mock(); empty.json.return_value = {'items': []}
        with FakeVault() as v, mock.patch('social.call', return_value=empty):
            with self.assertRaises(ValueError):
                yc.connected(self.d, live('x'))
        self.assertEqual(v.store, {})

    def test_make_default_and_remove(self):
        with FakeVault() as v:
            for cid, tok in (('UCa', 'a'), ('UCb', 'b'), ('UCc', 'c')):
                with mock.patch('social.call', return_value=mine_answer(cid, cid[2:].upper())):
                    yc.connected(self.d, live(tok))
            yc.set_default(self.d, 'UCb')
            self.assertEqual(yc.read(self.d)['default'], 'UCb')
            yc.remove(self.d, 'UCb')                                          # the default goes: the next one takes over
            self.assertNotIn('youtube:UCb', v.store)
            reg = yc.read(self.d)
            self.assertEqual((reg['default'], [c['id'] for c in reg['channels']]), ('UCa', ['UCa', 'UCc']))
            yc.remove(self.d, 'UCa')
            self.assertNotIn('youtube', v.store)
            self.assertEqual(yc.read(self.d)['default'], 'UCc')
            with self.assertRaises(ValueError):
                yc.set_default(self.d, 'UCgone')
            with self.assertRaises(ValueError):
                yc.remove(self.d, 'UCgone')

    def test_resolve_picks_the_default_or_refuses_an_unknown_channel(self):
        self.assertEqual(yc.resolve(self.d), ('', 'youtube'))                     # nothing registered: the old single connection
        with FakeVault():
            for cid in ('UCa', 'UCb'):
                with mock.patch('social.call', return_value=mine_answer(cid, cid)):
                    yc.connected(self.d, live(cid))
        self.assertEqual(yc.resolve(self.d), ('UCa', 'youtube:UCa'))
        self.assertEqual(yc.resolve(self.d, 'UCb'), ('UCb', 'youtube:UCb'))
        with self.assertRaises(ValueError) as caught:
            yc.resolve(self.d, 'UCgone')
        self.assertEqual(str(caught.exception), 'That YouTube channel is not connected any more.')


class Tokens(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        (Path(self.d) / 'youtube_channels.json').write_text(json.dumps(
            {'default': 'UCb', 'channels': [{'id': 'UCa', 'name': 'A', 'key': 'youtube'}, {'id': 'UCb', 'name': 'B', 'key': 'youtube:UCb'}]}),
            encoding='utf-8')
        self._data = mock.patch.object(social_accounts, 'DATA', self.d)
        self._data.start()
        self.addCleanup(self._data.stop)

    def test_each_channel_uses_its_own_tokens(self):
        with FakeVault(youtube=live('tok-a'), youtube__UCb=live('tok-b')):
            self.assertEqual(social_accounts.access_token('youtube:UCa'), 'tok-a')     # the old key
            self.assertEqual(social_accounts.access_token('youtube:UCb'), 'tok-b')
            self.assertEqual(social_accounts.access_token('youtube'), 'tok-b')         # plain 'youtube' = the default channel

    def test_an_expired_token_is_renewed_under_that_channels_key(self):
        stale = {'access_token': 'old-b', 'refresh_token': 'rb', 'expires_at': 0}
        with FakeVault(youtube=live('tok-a'), youtube__UCb=stale) as v, \
                mock.patch.object(social_accounts, 'config', return_value=('cid', 'secret', 'http://127.0.0.1/cb')) as cfg, \
                mock.patch.object(social_accounts, 'exchange', return_value={'access_token': 'new-b', 'expires_at': time.time() + 3600}) as ex:
            self.assertEqual(social_accounts.access_token('youtube:UCb'), 'new-b')
        cfg.assert_called_with('youtube')
        self.assertEqual(ex.call_args[0][0], social_accounts.PROVIDERS['youtube'][1])
        self.assertEqual(ex.call_args[0][1]['refresh_token'], 'rb')
        self.assertEqual(v.read('youtube:UCb')['access_token'], 'new-b')
        self.assertEqual(v.read('youtube')['access_token'], 'tok-a')

    def test_other_platforms_cannot_use_a_channel_suffix(self):
        with self.assertRaises(ValueError):
            social_accounts.access_token('tiktok:x')

    def test_youtube_sign_in_asks_which_account(self):
        with mock.patch.object(social_accounts, 'config', return_value=('cid', '', 'http://127.0.0.1:8770/social-callback')), \
                mock.patch.object(social_accounts, 'vault', return_value={}):
            url = social_accounts.begin('youtube')['url']
        self.assertIn('prompt=select_account+consent', url)
        self.assertIn('access_type=offline', url)

    def test_finish_registers_the_youtube_channel(self):
        with mock.patch.object(social_accounts, 'config', return_value=('cid', '', 'http://127.0.0.1:8770/social-callback')), \
                mock.patch.object(social_accounts, 'vault', return_value={}):
            url = social_accounts.begin('youtube')['url']
        state = url.split('state=')[1].split('&')[0]
        with mock.patch.object(social_accounts, 'config', return_value=('cid', '', 'http://127.0.0.1:8770/social-callback')), \
                mock.patch.object(social_accounts, 'exchange', return_value=live('fresh')), \
                mock.patch('youtube_channels.connected', return_value={'id': 'UCc', 'name': 'C'}) as conn, \
                mock.patch.object(social_accounts, 'vault') as vault:
            out = social_accounts.finish(f'http://127.0.0.1:8770/social-callback?state={state}&code=abc')
        self.assertEqual(out, {'platform': 'youtube', 'channel': 'C'})
        self.assertEqual(conn.call_args[0][0], self.d)
        vault.assert_not_called()                     # connected() stores the tokens under the channel's key



def http_error(status):
    e = ValueError(f'Platform returned HTTP {status}.')
    e.status = status
    return e


class OldSignInProblems(unittest.TestCase):
    """The old single connection could not be confirmed: a passing problem must never cost its tokens; a dead sign-in may
    be replaced, and is not asked about again."""
    def setUp(self):
        self.d = tempfile.mkdtemp()
        yc._failed.clear()

    def sign_in_new(self, old_error):
        def answer(method, url, platform=None, **kw):
            if platform == 'youtube':
                raise old_error
            return mine_answer('UCnew', 'New')
        return mock.patch('social.call', side_effect=answer)

    def test_a_passing_failure_refuses_the_new_sign_in_and_keeps_the_old_tokens(self):
        for error in (http_error(403), http_error(503), ValueError('Platform connection failed.')):
            with FakeVault(youtube=live('old')) as v, self.sign_in_new(error):
                with self.assertRaises(ValueError) as caught:
                    yc.connected(self.d, live('new'))
            self.assertEqual(str(caught.exception), "Couldn't confirm your current YouTube channel. Try again in a few minutes.")
            self.assertEqual(v.read('youtube')['access_token'], 'old')
            self.assertNotIn('youtube:UCnew', v.store)
            self.assertEqual(yc.read(self.d)['channels'], [])

    def test_a_dead_old_sign_in_is_replaced_by_the_new_one(self):
        for error in (social_accounts.Reconnect('Reconnect this account to renew access.'), http_error(401)):
            d = tempfile.mkdtemp()
            with FakeVault(youtube=live('old')) as v, self.sign_in_new(error):
                ch = yc.connected(d, live('new'))
            self.assertEqual(ch['id'], 'UCnew')
            self.assertEqual(v.read('youtube')['access_token'], 'new')
            reg = yc.read(d)
            self.assertEqual((reg['default'], reg['old_dead'], reg['channels'][0]['key']), ('UCnew', False, 'youtube'))
            self.assertEqual(reg['legacy'], 'unknown')        # old uploads went to the dead channel, maybe not this one

    def test_a_dead_old_sign_in_is_not_asked_again_and_asks_to_connect(self):
        with FakeVault(youtube=live('old')), mock.patch('social.call', side_effect=social_accounts.Reconnect('x')) as call:
            first = yc.listing(self.d)
            yc._failed.clear()                                                  # even with the 10-minute wait over
            with mock.patch.object(yc.time, 'time', return_value=time.time() + 3600):
                second = yc.listing(self.d)
        self.assertEqual(call.call_count, 1)
        self.assertEqual((first['reconnect'], second['reconnect'], second['channels']), (True, True, []))

    def test_dead_refresh_token_is_recognised(self):
        """Any 4xx from the token endpoint is final (only a new sign-in helps); 429 and 5xx are passing problems."""
        for status, error in ((400, 'invalid_grant'), (401, 'invalid_client'), (401, 'unauthorized_client'), (401, 'deleted_client'), (403, '')):
            bad = mock.Mock(ok=False, status_code=status)
            bad.json.return_value = {'error': error}
            with mock.patch('requests.request', return_value=bad):
                with self.assertRaises(social_accounts.Reconnect, msg=(status, error)):
                    social_accounts.exchange('https://oauth2.googleapis.com/token', {})
        for status in (429, 500, 503):
            bad = mock.Mock(ok=False, status_code=status)
            bad.json.return_value = {}
            with mock.patch('requests.request', return_value=bad):
                with self.assertRaises(ValueError) as caught:
                    social_accounts.exchange('https://oauth2.googleapis.com/token', {})
            self.assertNotIsInstance(caught.exception, social_accounts.Reconnect, status)

    def test_old_sign_in_from_a_replaced_google_client_does_not_lock_you_out(self):
        """The owner changed the Google client: the old refresh token now gets unauthorized_client. A new sign-in must work."""
        stale = {'access_token': 'old', 'refresh_token': 'r-old', 'expires_at': 0}
        refused = mock.Mock(ok=False, status_code=401)
        refused.json.return_value = {'error': 'unauthorized_client'}
        def answer(method, url, platform=None, **kw):
            if platform == 'youtube':
                social_accounts.access_token('youtube')          # the real refresh: the token endpoint refuses it
            return mine_answer('UCnew', 'New')
        with FakeVault(youtube=stale) as v, mock.patch('social.call', side_effect=answer),                 mock.patch.object(social_accounts, 'DATA', None), mock.patch('requests.request', return_value=refused),                 mock.patch.object(social_accounts, 'config', return_value=('cid', 'secret', 'http://127.0.0.1/cb')):
            self.assertEqual(yc.connected(self.d, live('new'))['id'], 'UCnew')
        self.assertEqual(v.read('youtube')['access_token'], 'new')
        reg = yc.read(self.d)
        self.assertEqual((reg['default'], reg['legacy'], reg['old_dead']), ('UCnew', 'unknown', False))


class Housekeeping(unittest.TestCase):
    def test_forget_holds_the_token_lock(self):
        held = []           # a token refresh holds the same lock, so it cannot write the deleted tokens back
        with mock.patch('keyring.delete_password', side_effect=lambda s, k: held.append(social_accounts.lock._is_owned())):
            social_accounts.forget('youtube')
        self.assertEqual(held, [True])

    def test_disconnect_route_does_not_bypass_the_channel_list(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app = FastAPI()
        social_accounts.attach(app)
        with mock.patch.object(social_accounts, 'vault') as vault:
            r = TestClient(app, base_url='http://127.0.0.1').post('/social/disconnect/youtube')
        self.assertEqual(r.status_code, 400)
        self.assertIn('Settings > Accounts', r.json()['detail'])
        vault.assert_not_called()



MAIN = {'client_id': 'main.apps.googleusercontent.com', 'client_secret': 'main-secret'}
OWN_B = {'client_id': 'b.apps.googleusercontent.com', 'client_secret': 'b-secret'}
NEW = {'client_id': 'new.apps.googleusercontent.com', 'client_secret': 'new-secret'}
NO_ENV = {'NEONCLIPPING_YOUTUBE_CLIENT_ID': '', 'NEONCLIPPING_YOUTUBE_CLIENT_SECRET': '', 'NEONCLIPPING_YOUTUBE_TOKEN': ''}


def client_of(url):
    from urllib.parse import parse_qs, urlparse
    q = parse_qs(urlparse(url).query)
    return q['client_id'][0], q['state'][0], q['redirect_uri'][0]


class OwnGoogleApp(unittest.TestCase):
    """A channel may use its own Google app (OAuth client), mainly for its own API quota."""
    def setUp(self):
        self.d = tempfile.mkdtemp()
        (Path(self.d) / 'youtube_channels.json').write_text(json.dumps({'default': 'UCa', 'legacy': 'UCa', 'channels': [
            {'id': 'UCa', 'name': 'A', 'key': 'youtube'},
            {'id': 'UCb', 'name': 'B', 'key': 'youtube:UCb', 'own_app': True, 'app': 'youtube:UCb'}]}), encoding='utf-8')
        for p in (mock.patch.object(social_accounts, 'DATA', self.d), mock.patch.dict('os.environ', NO_ENV)):
            p.start()
            self.addCleanup(p.stop)

    def vault(self, **tokens):
        return FakeVault(apps={'youtube': MAIN, 'youtube:UCb': OWN_B}, **tokens)

    def finish(self, url, cid, name, captured):
        client, state, redirect = client_of(url)
        def exchange(endpoint, fields, method='POST'):
            captured.append(dict(fields))
            return live('tok-' + cid)
        with mock.patch.object(social_accounts, 'exchange', side_effect=exchange), \
                mock.patch('social.call', return_value=mine_answer(cid, name)):
            return social_accounts.finish(f'{redirect}?state={state}&code=abc')

    def test_sign_in_uses_the_channels_own_app_and_the_main_app_for_the_others(self):
        with self.vault():
            self.assertEqual(client_of(yc.begin_sign_in(self.d, 'UCb')['url'])[0], OWN_B['client_id'])
            self.assertEqual(client_of(yc.begin_sign_in(self.d, 'UCa')['url'])[0], MAIN['client_id'])
            self.assertEqual(client_of(yc.begin_sign_in(self.d)['url'])[0], MAIN['client_id'])
            redirects = {client_of(yc.begin_sign_in(self.d, c)['url'])[2] for c in ('UCa', 'UCb')}
        self.assertEqual(redirects, {'http://127.0.0.1:8770/social-callback'})          # one redirect URI for every app

    def test_signing_a_channel_in_again_exchanges_the_code_with_its_own_app(self):
        sent = []
        with self.vault() as v:
            self.finish(yc.begin_sign_in(self.d, 'UCb')['url'], 'UCb', 'B', sent)
        self.assertEqual((sent[0]['client_id'], sent[0]['client_secret']), (OWN_B['client_id'], OWN_B['client_secret']))
        self.assertEqual(v.read('youtube:UCb')['app'], 'youtube:UCb')

    def test_a_new_channel_with_a_new_app(self):
        sent = []
        with self.vault() as v:
            url = yc.begin_sign_in(self.d, None, NEW['client_id'], NEW['client_secret'])['url']
            self.assertEqual(client_of(url)[0], NEW['client_id'])
            out = self.finish(url, 'UCn', 'N', sent)
        self.assertEqual(out['channel'], 'N')
        self.assertEqual((sent[0]['client_id'], sent[0]['client_secret']), (NEW['client_id'], NEW['client_secret']))
        self.assertEqual(v.app('youtube:UCn'), NEW)                     # the app now belongs to that channel
        self.assertNotIn('youtube:new', v.apps)
        self.assertEqual(v.read('youtube:UCn')['app'], 'youtube:UCn')
        c = yc.find(yc.read(self.d), 'UCn')
        self.assertEqual((c['own_app'], c['app']), (True, 'youtube:UCn'))
        self.assertNotIn('secret', (Path(self.d) / 'youtube_channels.json').read_text(encoding='utf-8'))

    def test_a_new_channel_with_the_main_app_changes_nothing(self):
        sent = []
        with self.vault() as v:
            self.finish(yc.begin_sign_in(self.d)['url'], 'UCc', 'C', sent)
        self.assertEqual(sent[0]['client_id'], MAIN['client_id'])
        c = yc.find(yc.read(self.d), 'UCc')
        self.assertEqual((c['own_app'], c['app'], yc.needs_sign_in(c)), (False, 'youtube', False))
        self.assertEqual(v.read('youtube:UCc')['app'], 'youtube')

    def test_renewal_uses_the_app_that_issued_the_token(self):
        stale_b = {'access_token': 'old-b', 'refresh_token': 'rb', 'expires_at': 0, 'app': 'youtube:UCb'}
        stale_a = {'access_token': 'old-a', 'refresh_token': 'ra', 'expires_at': 0}          # from before apps were stored
        sent = []
        def exchange(endpoint, fields, method='POST'):
            sent.append(dict(fields))
            return {'access_token': 'fresh', 'expires_at': time.time() + 3600}
        with self.vault(youtube=stale_a, youtube__UCb=stale_b) as v, mock.patch.object(social_accounts, 'exchange', side_effect=exchange):
            social_accounts.access_token('youtube:UCb')
            social_accounts.access_token('youtube:UCa')
        self.assertEqual([(s['client_id'], s['client_secret'], s['refresh_token']) for s in sent],
                         [(OWN_B['client_id'], OWN_B['client_secret'], 'rb'), (MAIN['client_id'], MAIN['client_secret'], 'ra')])
        self.assertEqual(v.read('youtube:UCb')['app'], 'youtube:UCb')

    def test_a_missing_own_app_is_said_plainly(self):
        stale_b = {'access_token': 'old-b', 'refresh_token': 'rb', 'expires_at': 0, 'app': 'youtube:UCb'}
        with FakeVault(apps={'youtube': MAIN}, youtube__UCb=stale_b):
            with self.assertRaises(ValueError) as caught:
                social_accounts.access_token('youtube:UCb')
        self.assertIn("own Google app is not saved", str(caught.exception))

    def test_switching_the_app_asks_for_a_new_sign_in(self):
        with self.vault() as v:
            yc.set_app(self.d, 'UCa', NEW['client_id'], NEW['client_secret'])
            self.assertEqual(v.app('youtube:UCa'), NEW)
            a = next(c for c in yc.listing(self.d)['channels'] if c['id'] == 'UCa')
            self.assertEqual((a['own_app'], a['sign_in']), (True, True))
            with self.assertRaises(ValueError) as caught:
                yc.check_ready(self.d, 'UCa')
            self.assertIn('Sign in to it again', str(caught.exception))
            self.assertEqual(client_of(yc.begin_sign_in(self.d, 'UCa')['url'])[0], NEW['client_id'])
            self.finish(yc.begin_sign_in(self.d, 'UCa')['url'], 'UCa', 'A', [])
            yc.check_ready(self.d, 'UCa')                                    # signed in through its own app: ready
            yc.clear_app(self.d, 'UCa')                                      # back to the main app
            self.assertNotIn('youtube:UCa', v.apps)
            a = next(c for c in yc.listing(self.d)['channels'] if c['id'] == 'UCa')
            self.assertEqual((a['own_app'], a['sign_in']), (False, True))

    def test_changing_an_own_app_asks_for_a_new_sign_in_too(self):
        with self.vault() as v:
            yc.check_ready(self.d, 'UCb')
            yc.set_app(self.d, 'UCb', NEW['client_id'], NEW['client_secret'])          # B already had its own app
            self.assertEqual(v.app('youtube:UCb'), NEW)
            b = next(c for c in yc.listing(self.d)['channels'] if c['id'] == 'UCb')
            self.assertEqual((b['own_app'], b['sign_in']), (True, True))
            with self.assertRaises(ValueError):
                yc.check_ready(self.d, 'UCb')
            sent = []
            self.finish(yc.begin_sign_in(self.d, 'UCb')['url'], 'UCb', 'B', sent)
            self.assertEqual(sent[0]['client_id'], NEW['client_id'])
            yc.check_ready(self.d, 'UCb')

    def test_signing_in_to_the_wrong_account_never_touches_another_channels_sign_in(self):
        a_tokens = {'access_token': 'a-ok', 'refresh_token': 'ra', 'expires_at': time.time() + 3600, 'app': 'youtube'}
        b_tokens = {'access_token': 'b-ok', 'refresh_token': 'rb', 'expires_at': time.time() + 3600, 'app': 'youtube:UCb'}
        with self.vault(youtube=a_tokens, youtube__UCb=b_tokens) as v:
            with self.assertRaises(ValueError) as caught:                  # Sign in again on B, but picked A's account
                self.finish(yc.begin_sign_in(self.d, 'UCb')['url'], 'UCa', 'A', [])
            self.assertEqual(str(caught.exception), 'You signed in to A, but this sign-in was for B. Sign in again and pick the account that owns B.')
            with self.assertRaises(ValueError) as caught:                  # + Add another channel (main app), picked B
                self.finish(yc.begin_sign_in(self.d)['url'], 'UCb', 'B', [])
            self.assertIn('B uses its own Google app. Press Sign in again on B', str(caught.exception))
            with self.assertRaises(ValueError) as caught:                  # + Add with a new app, picked A (already connected)
                self.finish(yc.begin_sign_in(self.d, None, NEW['client_id'], NEW['client_secret'])['url'], 'UCa', 'A', [])
            self.assertIn('A is already connected', str(caught.exception))
            self.assertNotIn('youtube:new', v.apps)                        # the typed-in app does not linger
            self.assertNotIn('youtube:UCa', v.apps)
            self.assertEqual((v.read('youtube'), v.read('youtube:UCb')), (a_tokens, b_tokens))
        reg = yc.read(self.d)
        self.assertEqual([(c['id'], c['own_app'], c['app']) for c in reg['channels']],
                         [('UCa', False, 'youtube'), ('UCb', True, 'youtube:UCb')])

    def test_an_abandoned_new_app_is_forgotten(self):
        with self.vault() as v:
            yc.begin_sign_in(self.d, None, NEW['client_id'], NEW['client_secret'])
            self.assertEqual(v.app('youtube:new'), NEW)
            yc.listing(self.d)
            self.assertIn('youtube:new', v.apps)                           # still waiting for its sign-in
            with mock.patch.object(yc.time, 'monotonic', return_value=yc.time.monotonic() + yc.NEW_APP_TTL + 1):
                yc.listing(self.d)
            self.assertNotIn('youtube:new', v.apps)
            yc.begin_sign_in(self.d, None, NEW['client_id'], NEW['client_secret'])
            yc.begin_sign_in(self.d)                                       # a sign-in without a new app replaces it
            self.assertNotIn('youtube:new', v.apps)

    def test_a_dead_sign_in_shows_sign_in_again_and_a_new_sign_in_clears_it(self):
        stale_b = {'access_token': 'old-b', 'refresh_token': 'rb', 'expires_at': 0, 'app': 'youtube:UCb'}
        with self.vault(youtube__UCb=stale_b),                 mock.patch.object(social_accounts, 'exchange', side_effect=social_accounts.Reconnect('declined')):
            with self.assertRaises(social_accounts.Reconnect):              # e.g. a Testing-mode app after 7 days
                social_accounts.access_token('youtube:UCb')
        b = next(c for c in yc.listing(self.d)['channels'] if c['id'] == 'UCb')
        self.assertEqual((b['sign_in'], b['expired']), (True, True))
        with self.assertRaises(ValueError) as caught:
            yc.check_ready(self.d, 'UCb')
        self.assertIn("Google no longer accepts B's sign-in", str(caught.exception))
        a = next(c for c in yc.listing(self.d)['channels'] if c['id'] == 'UCa')
        self.assertEqual(a['sign_in'], False)                               # the other channel is untouched
        sent = []
        with self.vault() as v:
            self.finish(yc.begin_sign_in(self.d, 'UCb')['url'], 'UCb', 'B', sent)
        self.assertEqual(sent[0]['client_id'], OWN_B['client_id'])          # through its own app
        b = next(c for c in yc.listing(self.d)['channels'] if c['id'] == 'UCb')
        self.assertEqual((b['sign_in'], b['expired']), (False, False))
        yc.check_ready(self.d, 'UCb')

    def test_removing_a_channel_deletes_its_own_app(self):
        with self.vault() as v:
            with mock.patch('social_accounts.forget'):
                yc.remove(self.d, 'UCb')
        self.assertNotIn('youtube:UCb', v.apps)
        self.assertIn('youtube', v.apps)                                     # the main app stays


if __name__ == '__main__':
    unittest.main()
