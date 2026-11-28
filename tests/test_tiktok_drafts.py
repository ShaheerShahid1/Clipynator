import base64, hashlib, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import autopost
import social_accounts


class Pieces(unittest.TestCase):
    def test_follow_tiktoks_chunk_rules(self):
        mb = 1024 * 1024
        self.assertEqual(autopost.tiktok_pieces(3 * mb), (3 * mb, 1))             # under 5 MB: one piece
        self.assertEqual(autopost.tiktok_pieces(19 * mb), (19 * mb, 1))
        for size in (20 * mb, 51_772_130, 300 * mb + 7):
            piece, count = autopost.tiktok_pieces(size)
            last = size - piece * (count - 1)
            self.assertTrue(5 * mb <= piece <= 64_000_000)
            self.assertTrue(piece <= last < 128_000_000)                          # the last piece takes the rest


class Login(unittest.TestCase):
    def test_tiktok_uses_hex_pkce_and_the_drafts_scope(self):
        with mock.patch.object(social_accounts, 'app_credentials', return_value={'client_id': 'abc123def', 'client_secret': 's'}), \
                mock.patch.object(social_accounts, 'vault', return_value={}):
            url = social_accounts.begin('tiktok')['url']
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        verifier = social_accounts.pending[q['state']][2]
        self.assertEqual(q['code_challenge'], hashlib.sha256(verifier.encode()).hexdigest())
        self.assertEqual(q['scope'], 'user.info.basic,video.upload')
        self.assertEqual(q['client_key'], 'abc123def')

    def test_youtube_keeps_base64url_pkce(self):
        with mock.patch.object(social_accounts, 'app_credentials', return_value={'client_id': 'x.apps.googleusercontent.com'}), \
                mock.patch.object(social_accounts, 'vault', return_value={}):
            url = social_accounts.begin('youtube')['url']
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        verifier = social_accounts.pending[q['state']][2]
        self.assertEqual(q['code_challenge'], base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('='))


class Resp:
    def __init__(self, code, body=None):
        self.status_code, self.ok, self._b = code, code < 400, body or {}

    def json(self):
        return self._b


class Drafts(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.clip = '9' * 32
        (Path(self.d) / (self.clip + '.mp4')).write_bytes(b'v' * 1000)
        (Path(self.d) / (self.clip + '.json')).write_text('{"settings": {"title": "Big jump", "uploader": "Speed"}}', encoding='utf-8')

    def send(self, init=None):
        init = init or Resp(200, {'data': {'publish_id': 'p1', 'upload_url': 'https://open-upload.tiktokapis.com/upload?x=1'}, 'error': {'code': 'ok'}})
        with mock.patch('social.token', return_value='tok'), mock.patch('requests.post', return_value=init) as post, \
                mock.patch('requests.put', return_value=Resp(201)) as put, mock.patch.object(autopost, 'watch_tiktok_draft'), \
                mock.patch('smart._model', return_value=None):
            out = autopost.send_tiktok_draft(self.d, self.clip)
        return out, post, put

    def test_sends_to_the_inbox_and_shows_a_draft_badge(self):
        (pid, caption), post, put = self.send()
        self.assertTrue(post.call_args[0][0].endswith('/post/publish/inbox/video/init/'))
        self.assertEqual(post.call_args[1]['json']['source_info'], {'source': 'FILE_UPLOAD', 'video_size': 1000, 'chunk_size': 1000, 'total_chunk_count': 1})
        self.assertEqual(put.call_args[1]['headers']['Content-Range'], 'bytes 0-999/1000')
        self.assertIn('Big jump', caption)
        up = autopost.uploads_by_moment(self.d)[self.clip][0]
        self.assertEqual((up['platform'], up['state']), ('tiktok', 'draft'))

    def test_a_second_send_is_refused_while_the_draft_waits(self):
        self.send()
        with self.assertRaises(ValueError) as e:
            self.send()
        self.assertIn('already waiting', str(e.exception))

    def test_posting_the_draft_turns_the_badge_into_posted(self):
        self.send()
        with mock.patch('discord_bot.announce_manual') as tell:
            autopost.mark_posted(self.d, self.clip, 'tiktok', '')
        ups = autopost.uploads_by_moment(self.d)[self.clip]
        self.assertEqual([u['state'] for u in ups], ['posted'])                  # the same record, not a second badge
        tell.assert_called_once()

    def test_tiktok_errors_are_explained(self):
        busy = Resp(403, {'error': {'code': 'spam_risk_too_many_pending_share', 'message': 'x'}})
        with self.assertRaises(ValueError) as e:
            self.send(busy)
        self.assertIn('5 drafts', str(e.exception))
        self.assertNotIn(self.clip, autopost.uploads_by_moment(self.d))

    def test_refuses_an_upload_address_outside_tiktok(self):
        evil = Resp(200, {'data': {'publish_id': 'p', 'upload_url': 'https://evil.example/u'}, 'error': {'code': 'ok'}})
        with self.assertRaises(ValueError):
            self.send(evil)

    def test_watcher_marks_it_posted_when_tiktok_says_so(self):
        self.send()
        pid = autopost.uploads_by_moment(self.d)[self.clip][0]['id']
        done = Resp(200, {'data': {'status': 'PUBLISH_COMPLETE'}, 'error': {'code': 'ok'}})
        with mock.patch('social.token', return_value='tok'), mock.patch('requests.post', return_value=done), \
                mock.patch('discord_bot.announce_manual'), mock.patch.object(autopost.threading, 'Thread') as th:
            autopost.watch_tiktok_draft(self.d, pid, every=0)
            th.call_args[1]['target']()
        self.assertEqual(autopost.uploads_by_moment(self.d)[self.clip][0]['state'], 'posted')


class PostFromPC(unittest.TestCase):
    def test_saves_a_readable_copy_once(self):
        d, out = tempfile.mkdtemp(), tempfile.mkdtemp()
        clip = '8' * 32
        (Path(d) / (clip + '.mp4')).write_bytes(b'v' * 500)
        (Path(d) / (clip + '.json')).write_text('{"settings": {"title": "GTA VI: Ban <Sleep> Chaos!"}}', encoding='utf-8')
        p = autopost.save_for_upload(d, clip, out)
        self.assertEqual(p.name, 'GTA VI Ban Sleep Chaos - 888888.mp4')
        self.assertEqual(p.read_bytes(), b'v' * 500)
        self.assertEqual(autopost.save_for_upload(d, clip, out), p)                # pressing again reuses it
        with self.assertRaises(ValueError):
            autopost.save_for_upload(d, 'a' * 32, out)


if __name__ == '__main__':
    unittest.main()
