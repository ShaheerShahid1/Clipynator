import sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import autopost

CLIP = {'file': 'abc', 'title': 'Speed gets chased', 'hook': 'He did NOT see that coming', 'viral': 72,
        'hashtags': ['GTA6', 'iShowSpeed'], 'description': 'Speed runs from the cops.'}
CTX = {'streamer': 'IShowSpeed', 'source_url': 'https://www.youtube.com/watch?v=x', 'game': 'Grand Theft Auto VI', 'words': []}


class Metadata(unittest.TestCase):
    def test_without_ai_uses_the_clip_and_credits_the_streamer(self):
        with mock.patch('smart._model', return_value=None):
            m = autopost.write_metadata(CLIP, CTX)
        self.assertEqual(m['title'], 'Speed gets chased')
        self.assertIn('He did NOT see that coming', m['description'])
        self.assertIn('🎮 Streamer: IShowSpeed', m['description'])
        self.assertIn('📺 Full stream: https://www.youtube.com/watch?v=x', m['description'])
        self.assertIn('#Shorts', m['description'])
        self.assertIn('ishowspeed', [t.lower() for t in m['tags']])                   # once, whatever its capitals

    def test_ai_answer_is_used_and_cleaned(self):
        answer = '{"title": "Speed vs the cops\\n", "summary": "A chase goes wrong.", "tags": ["#gta 6", "funny moments", "gta 6", "x<y>"]}'
        with mock.patch('smart._model', return_value='m'), mock.patch('llm.complete', return_value=answer):
            m = autopost.write_metadata(CLIP, CTX)
        self.assertEqual(m['title'], 'Speed vs the cops')
        self.assertIn('A chase goes wrong.', m['description'])
        self.assertEqual(m['tags'][:3], ['gta 6', 'funny moments', 'xy'])          # '#' and <> stripped, duplicates gone

    def test_unknown_placeholders_are_not_tags(self):
        self.assertEqual(autopost._clean_tags(['unknown streamer', 'GTA 6', 'Unknown']), ['GTA 6'])

    def test_tags_fit_youtubes_limits(self):
        tags = autopost._clean_tags([f'tag number {i} ' * 3 for i in range(40)])
        self.assertLessEqual(len(tags), 15)
        self.assertLessEqual(sum(len(t) + 2 for t in tags), 450)


class Queue(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        (Path(self.d) / 'abc.mp4').write_bytes(b'0' * 2000)

    def offer(self, clip=CLIP, **kw):
        with mock.patch.object(autopost.threading, 'Thread') as t:
            rid = autopost.offer(self.d, clip, CTX, **kw)
        return rid, t

    def test_off_by_default_and_respects_the_score(self):
        self.assertIsNone(self.offer()[0])                                          # auto-publish is off
        autopost.save_settings(self.d, {'enabled': True, 'min_score': 80})
        self.assertIsNone(self.offer()[0])                                          # 72 < 80
        autopost.save_settings(self.d, {'min_score': 60})
        rid, thread = self.offer()
        self.assertTrue(rid)
        thread.assert_called_once()
        self.assertEqual(autopost.row(self.d, rid)['status'], 'writing')

    def test_force_sends_even_when_off(self):
        self.assertTrue(self.offer(force=True)[0])

    def test_settings_are_validated(self):
        for bad in ({'daily_cap': 0}, {'daily_cap': 20}, {'min_score': 120}, {'privacy': 'everyone'}):
            with self.assertRaises(ValueError):
                autopost.save_settings(self.d, bad)

    def test_daily_limit_blocks_publishing(self):
        autopost.save_settings(self.d, {'daily_cap': 1})
        a, b = self.offer(force=True)[0], self.offer(force=True)[0]
        autopost.update(self.d, a, status='published', decided=time.time(), youtube_id='v1')
        with mock.patch.object(autopost, 'upload_youtube') as up:
            with self.assertRaises(ValueError):
                autopost.publish(self.d, b)
            up.assert_not_called()

    def test_publish_uploads_with_the_reviewed_text(self):
        rid = self.offer(force=True)[0]
        autopost.update(self.d, rid, title='Edited title', description='Edited', tags=['a', 'b'], status='pending')
        with mock.patch.object(autopost, 'upload_youtube', return_value='vid123') as up:
            self.assertEqual(autopost.publish(self.d, rid), 'vid123')
        args = up.call_args[0]
        self.assertEqual(args[1:], ('Edited title', 'Edited', ['a', 'b'], 'public'))
        self.assertEqual(autopost.row(self.d, rid)['status'], 'published')

    def test_failed_upload_goes_back_to_pending_with_the_reason(self):
        rid = self.offer(force=True)[0]
        with mock.patch.object(autopost, 'upload_youtube', side_effect=ValueError('Platform returned HTTP 403: quota')):
            with self.assertRaises(ValueError):
                autopost.publish(self.d, rid)
        r = autopost.row(self.d, rid)
        self.assertEqual(r['status'], 'pending')
        self.assertIn('quota', r['error'])


class UploadButton(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.clip = 'a' * 32
        (Path(self.d) / (self.clip + '.mp4')).write_bytes(b'0' * 2000)
        (Path(self.d) / (self.clip + '.json')).write_text('{"settings": {"title": "T", "uploader": "IShowSpeed", "viral_score": 40}}', encoding='utf-8')

    def test_uploads_the_dialog_text_with_the_chosen_visibility(self):
        with mock.patch.object(autopost, 'upload_youtube', return_value='v42') as up:
            self.assertEqual(autopost.upload_now(self.d, self.clip, 'My title', 'Desc', 'a, b, unknown x', 'unlisted'), 'v42')
        self.assertEqual(up.call_args[0][1:], ('My title', 'Desc', ['a', 'b'], 'unlisted'))
        r = autopost.queue(self.d)[0]
        self.assertEqual((r['status'], r['streamer']), ('published', 'IShowSpeed'))

    def test_counts_against_the_daily_limit(self):
        autopost.save_settings(self.d, {'daily_cap': 1})
        with mock.patch.object(autopost, 'upload_youtube', return_value='v1'):
            autopost.upload_now(self.d, self.clip, 'one', '', [], 'public')
            with self.assertRaises(ValueError):
                autopost.upload_now(self.d, self.clip, 'two', '', [], 'public')

    def test_unknown_clip_and_empty_title_are_refused(self):
        with self.assertRaises(ValueError):
            autopost.upload_now(self.d, 'b' * 32, 'x', '', [], 'public')
        with self.assertRaises(ValueError):
            autopost.upload_now(self.d, self.clip, '  ', '', [], 'public')


class Upload(unittest.TestCase):
    def test_sends_shorts_metadata(self):
        sent = {}
        class R:
            headers = {'Location': 'https://www.googleapis.com/upload/youtube/v3/videos?upload_id=1'}
            def json(self): return {'id': 'vid9'}
        def call(method, url, platform=None, **kw):
            sent.setdefault(method, kw)
            return R()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'c.mp4'; p.write_bytes(b'x' * 10)
            with mock.patch('social.call', side_effect=call):
                self.assertEqual(autopost.upload_youtube(p, 'T', 'D', ['a'], 'public'), 'vid9')
        meta = sent['POST']['json']
        self.assertEqual(meta['snippet']['categoryId'], '20')
        self.assertEqual(meta['snippet']['tags'], ['a'])
        self.assertFalse(meta['status']['selfDeclaredMadeForKids'])
        self.assertEqual(meta['status']['privacyStatus'], 'public')


if __name__ == '__main__':
    unittest.main()
