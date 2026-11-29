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
        self.assertIn('🎮 IShowSpeed', m['description'])
        self.assertIn('All credit to IShowSpeed', m['description'])
        self.assertNotIn('streamer', m['description'].lower())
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
        self.assertEqual(args[1:5], ('Edited title', 'Edited', ['a', 'b'], 'public'))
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
        self.assertEqual(up.call_args[0][1:5], ('My title', 'Desc', ['a', 'b'], 'unlisted'))
        r = autopost.queue(self.d)[0]
        self.assertEqual((r['status'], r['streamer']), ('published', 'IShowSpeed'))

    def test_counts_against_the_daily_limit(self):
        autopost.save_settings(self.d, {'daily_cap': 1})
        with mock.patch.object(autopost, 'upload_youtube', return_value='v1'):
            autopost.upload_now(self.d, self.clip, 'one', '', [], 'public')
            with self.assertRaises(ValueError):
                autopost.upload_now(self.d, self.clip, 'two', '', [], 'public')

    def test_upload_marks_the_discord_review_and_tells_discord(self):
        with mock.patch.object(autopost.threading, 'Thread'):
            waiting = autopost.offer(self.d, {'file': self.clip, 'title': 'T', 'viral': 80}, {}, force=True)
        autopost.update(self.d, waiting, status='pending', message_id='123')
        with mock.patch.object(autopost, 'upload_youtube', return_value='v5'), mock.patch('discord_bot.announce_upload') as tell:
            autopost.upload_now(self.d, self.clip, 'Title', '', [], 'public')
        r = autopost.row(self.d, waiting)
        self.assertEqual((r['status'], r['youtube_id'], r['log_id']), ('published', 'v5', 'dup'))   # removed from #clip-review, not logged twice
        self.assertEqual(tell.call_args[0][2], [waiting])

    def test_a_closed_discord_review_does_not_count_as_a_second_upload(self):
        with mock.patch.object(autopost.threading, 'Thread'):
            waiting = autopost.offer(self.d, {'file': self.clip, 'title': 'T', 'viral': 80}, {}, force=True)
        autopost.update(self.d, waiting, status='pending', message_id='123')
        with mock.patch.object(autopost, 'upload_youtube', return_value='v9'), mock.patch('discord_bot.announce_upload'):
            autopost.upload_now(self.d, self.clip, 'Title', '', [], 'public')
        ups = autopost.uploads_by_moment(self.d)[self.clip]
        self.assertEqual([u['id'] for u in ups], ['v9'])          # one video, one badge entry (was two: "YouTube x2")

    def test_same_clip_is_not_uploaded_twice(self):
        with mock.patch.object(autopost, 'upload_youtube', return_value='v6') as up, mock.patch('discord_bot.announce_upload'):
            autopost.upload_now(self.d, self.clip, 'one', '', [], 'public')
            with self.assertRaises(ValueError) as caught:
                autopost.upload_now(self.d, self.clip, 'again', '', [], 'public')
        self.assertIn('already on YouTube', str(caught.exception))
        self.assertEqual(up.call_count, 1)

    def test_unknown_clip_and_empty_title_are_refused(self):
        with self.assertRaises(ValueError):
            autopost.upload_now(self.d, 'b' * 32, 'x', '', [], 'public')
        with self.assertRaises(ValueError):
            autopost.upload_now(self.d, self.clip, '  ', '', [], 'public')


class Upload(unittest.TestCase):
    def test_sends_shorts_metadata_in_pieces_with_progress(self):
        sent, puts, seen = {}, [], []
        class Init:
            headers = {'Location': 'https://www.googleapis.com/upload/youtube/v3/videos?upload_id=1'}
        class Put:
            def __init__(self, code, rng=''): self.status_code, self.headers = code, ({'Range': rng} if rng else {})
            def json(self): return {'id': 'vid9'}
        def put(url, data=None, headers=None, **kw):
            puts.append(headers['Content-Range'])
            return Put(308, 'bytes=0-3') if len(puts) == 1 else Put(200)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'c.mp4'; p.write_bytes(b'x' * 10)
            with mock.patch('social.call', side_effect=lambda m, u, pl=None, **kw: sent.setdefault(m, kw) and Init()),                     mock.patch('social.token', return_value='tok'), mock.patch('requests.put', side_effect=put),                     mock.patch.object(autopost, 'CHUNK', 4):
                self.assertEqual(autopost.upload_youtube(p, 'T', 'D', ['a'], 'public', seen.append), 'vid9')
        meta = sent['POST']['json']
        self.assertEqual((meta['snippet']['categoryId'], meta['snippet']['tags'], meta['status']['privacyStatus']), ('20', ['a'], 'public'))
        self.assertFalse(meta['status']['selfDeclaredMadeForKids'])
        self.assertEqual(puts, ['bytes 0-3/10', 'bytes 4-7/10'])        # resumed where YouTube said it was
        self.assertEqual(seen[-1], 1.0)

    def test_background_upload_reports_done_with_the_link(self):
        d = tempfile.mkdtemp(); clip = 'c' * 32
        (Path(d) / (clip + '.mp4')).write_bytes(b'0' * 10)
        with mock.patch.object(autopost, 'upload_youtube', return_value='v7'):
            jid = autopost.start_upload(d, clip, 'Title', 'Desc', [], 'public')
            for _ in range(100):
                if autopost.JOBS[jid]['status'] != 'running': break
                time.sleep(.02)
        self.assertEqual((autopost.JOBS[jid]['status'], autopost.JOBS[jid]['url']), ('done', 'https://youtube.com/shorts/v7'))
        self.assertEqual(autopost.uploads_by_moment(d)[clip][0]['id'], 'v7')     # My clips badge


class DiscordRating(unittest.TestCase):
    def test_rating_from_discord_is_the_one_my_clips_shows(self):
        import learn
        d = tempfile.mkdtemp(); clip = 'e' * 32
        (Path(d) / (clip + '.json')).write_text('{"settings": {"features": {"words": 0.4}}}', encoding='utf-8')
        autopost.rate(d, clip, 4)
        self.assertEqual((autopost.rating(d, clip), learn.current(d)[learn.moment_id(d, clip)]), (4, 4))
        autopost.rate(d, clip, 0)
        self.assertEqual(autopost.rating(d, clip), 0)


class Ratings(unittest.TestCase):
    def test_change_clear_and_rate_clips_without_scoring_data(self):
        import learn
        d = tempfile.mkdtemp()
        learn.record(d, 'a1', 3, {'words': .5})
        learn.record(d, 'a1', 5, {'words': .5})
        self.assertEqual(learn.current(d)['a1'], 5)                   # the newest rating wins
        learn.record(d, 'a1', 0, {'words': .5})
        self.assertNotIn('a1', learn.current(d))                       # cleared
        self.assertEqual([r for r in learn.ratings(d) if r['file'] == 'a1'], [])   # and no longer trains
        learn.record(d, 'b1', 4, None)                                 # no scoring data: still rated
        self.assertEqual(learn.current(d)['b1'], 4)


class TikTokKit(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.clip = 'f' * 32
        (Path(self.d) / (self.clip + '.mp4')).write_bytes(b'video-bytes' * 100)
        (Path(self.d) / (self.clip + '.json')).write_text('{"settings": {"title": "Big jump", "uploader": "Speed", "game_name": "GTA 6"}}', encoding='utf-8')

    def test_caption_without_ai_has_line_credit_and_hashtags(self):
        clip, ctx = autopost.clip_record(self.d, self.clip)
        with mock.patch('smart._model', return_value=None):
            cap = autopost.write_tiktok_caption(clip, ctx)
        lines = cap.splitlines()
        self.assertEqual(lines[0], 'Big jump')
        self.assertEqual(lines[1], '🎮 Speed')
        self.assertIn('#GTA6', lines[2])
        self.assertIn('#fyp', lines[2])

    def test_caption_uses_the_ai_answer(self):
        clip, ctx = autopost.clip_record(self.d, self.clip)
        answer = '{"line": "He really tried that 💀", "hashtags": ["gta6", "speed", "fails", "fyp"]}'
        with mock.patch('smart._model', return_value='m'), mock.patch('llm.complete', return_value=answer):
            cap = autopost.write_tiktok_caption(clip, ctx)
        self.assertEqual(cap.splitlines()[0], 'He really tried that 💀')
        self.assertIn('#fails', cap)

    def test_posted_gives_a_tiktok_badge_but_does_not_block_youtube(self):
        with mock.patch('discord_bot.announce_manual') as tell:
            autopost.mark_posted(self.d, self.clip, 'tiktok', 'https://www.tiktok.com/@me/video/1')
        tell.assert_called_once()
        ups = autopost.uploads_by_moment(self.d)[self.clip]
        self.assertEqual((ups[0]['platform'], ups[0]['url']), ('tiktok', 'https://www.tiktok.com/@me/video/1'))
        self.assertEqual(autopost.youtube_uploads(self.d), {})
        with mock.patch.object(autopost, 'upload_youtube', return_value='v1'), mock.patch('discord_bot.announce_upload'):
            self.assertEqual(autopost.upload_now(self.d, self.clip, 'T', '', [], 'public'), 'v1')

    def test_only_tiktok_links_are_accepted(self):
        with self.assertRaises(ValueError):
            autopost.mark_posted(self.d, self.clip, 'tiktok', 'https://evil.example/x')
        with mock.patch('discord_bot.announce_manual'):
            self.assertTrue(autopost.mark_posted(self.d, self.clip, 'tiktok', ''))       # the link is optional

    def test_phone_link_serves_only_that_clip_and_expires(self):
        import share, socket, urllib.request, urllib.error
        with socket.socket() as s:          # a free port: a fixed one clashes with other test runs (Windows lets two processes bind it)
            s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
        with mock.patch.object(share, 'lan_ip', return_value='127.0.0.1'), mock.patch.object(share, 'PORT', port), mock.patch.object(share, '_server', None):
            url, qr = share.link(Path(self.d) / (self.clip + '.mp4'), 'Big <jump>', 'caption & tags')
            self.assertIn('<svg', qr)
            page = urllib.request.urlopen(url, timeout=5).read().decode()
            self.assertIn('Big &lt;jump&gt;', page)
            self.assertIn('caption &amp; tags', page)
            self.assertEqual(urllib.request.urlopen(url + '/video.mp4', timeout=5).read(), b'video-bytes' * 100)
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(url.rsplit('/', 1)[0] + '/wrong-key', timeout=5)
            share._links[url.rsplit('/', 1)[1]]['expires'] = 0
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(url + '/video.mp4', timeout=5)


if __name__ == '__main__':
    unittest.main()
