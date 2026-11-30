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
        self.assertIn('#shorts #youtubeshorts', m['description'])                    # the hashtag style that works (STYLE_EXAMPLES)
        tags_line = next(l for l in m['description'].split('\n') if l.startswith('#'))
        self.assertTrue(tags_line.startswith('#ishowspeed #gta6 '), tags_line)       # creator, game, then the rest
        self.assertNotIn('#grandtheftautovi', tags_line)
        self.assertTrue(m['description'].startswith('He did NOT see that coming'))   # the story line comes first
        self.assertIn('ishowspeed', [t.lower() for t in m['tags']])                   # once, whatever its capitals

    def test_ai_answer_is_used_and_cleaned(self):
        answer = '{"title": "Speed vs the cops\\n", "summary": "A chase goes wrong.", "tags": ["#gta 6", "funny moments", "gta 6", "x<y>"]}'
        with mock.patch('smart._model', return_value='m'), mock.patch('llm.complete', return_value=answer):
            m = autopost.write_metadata(CLIP, CTX)
        self.assertEqual(m['title'], 'Speed vs the cops')
        self.assertIn('A chase goes wrong.', m['description'])
        self.assertEqual(m['tags'][:3], ['gta 6', 'funny moments', 'xy'])          # '#' and <> stripped, duplicates gone

    def test_ai_caption_and_hashtags_follow_the_working_style(self):
        answer = ('{"title": "Speed finds his family name in GTA 6", "caption": "Speed found Watkins Auto Parts in GTA 6! 🥹❤️ #extra", '
                  '"hashtags": ["ishowspeed", "speed", "gta6", "gta6reaction", "watkins", "emotional", "shorts", "youtubeshorts"], "tags": ["speed"]}')
        with mock.patch('smart._model', return_value='m'), mock.patch('llm.complete', return_value=answer) as call:
            m = autopost.write_metadata(CLIP, CTX)
        self.assertIn('Speed helped a homeless NPC', call.call_args[0][1]['prompt'])     # the working examples are in the prompt
        first, tags_line = m['description'].split('\n\n')[:2]
        self.assertEqual(first, 'Speed found Watkins Auto Parts in GTA 6! 🥹❤️')         # hashtags never stay in the story line
        self.assertEqual(tags_line, '#ishowspeed #speed #gta6 #gta6reaction #watkins #emotional #gta6gameplay #gta #gaming #shorts #youtubeshorts')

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
        for bad in ({'daily_cap': 0}, {'daily_cap': 101}, {'min_score': 120}, {'privacy': 'everyone'}):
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

    def test_a_video_deleted_on_youtube_can_be_uploaded_again(self):
        with mock.patch.object(autopost, 'upload_youtube', return_value='vid00000001'), mock.patch('discord_bot.announce_upload'):
            autopost.upload_now(self.d, self.clip, 'one', '', [], 'public')
        with mock.patch.object(autopost, 'still_on_youtube', return_value={'vid00000001'}), mock.patch.object(autopost, 'upload_youtube') as up:
            with self.assertRaises(ValueError):                         # still there: refused as before
                autopost.upload_now(self.d, self.clip, 'again', '', [], 'public')
            up.assert_not_called()
        with mock.patch.object(autopost, 'still_on_youtube', side_effect=ValueError('offline')), mock.patch.object(autopost, 'upload_youtube') as up:
            with self.assertRaises(ValueError):                         # YouTube could not be asked: the guard stays
                autopost.upload_now(self.d, self.clip, 'again', '', [], 'public')
            up.assert_not_called()
        with mock.patch.object(autopost, 'still_on_youtube', return_value=set()),                 mock.patch.object(autopost, 'upload_youtube', return_value='vid00000002') as up, mock.patch('discord_bot.announce_upload'):
            self.assertEqual(autopost.upload_now(self.d, self.clip, 'again', '', [], 'public'), 'vid00000002')   # deleted there: goes through
            up.assert_called_once()
        self.assertEqual([x['id'] for x in autopost.uploads_by_moment(self.d)[self.clip]], ['vid00000002'])     # the old one is forgotten

    def test_still_on_youtube_asks_with_the_channels_own_sign_in(self):
        class Resp:
            def json(self): return {'items': [{'id': 'aaaaaaaaaaa'}]}
        with mock.patch('social.call', return_value=Resp()) as call:
            self.assertEqual(autopost.still_on_youtube(['aaaaaaaaaaa', 'bbbbbbbbbbb', 'bad id'], 'UCx'), {'aaaaaaaaaaa', 'bad id'})   # an odd id cannot be asked about: kept
        self.assertEqual(call.call_args[0][2], 'youtube:UCx')
        self.assertEqual(call.call_args.kwargs['params'], {'part': 'id', 'id': 'aaaaaaaaaaa,bbbbbbbbbbb'})
        with mock.patch('social.call') as call:
            self.assertEqual(autopost.still_on_youtube(['bad id']), {'bad id'})
        call.assert_not_called()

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


def channels(d, *ids, default=None, legacy=None):
    """A registry of connected YouTube channels (youtube_channels.json): 'UCa' -> name 'A'."""
    import json
    (Path(d) / 'youtube_channels.json').write_text(json.dumps({
        'default': default or ids[0], 'legacy': legacy or ids[0],
        'channels': [{'id': c, 'name': c[2:].upper(), 'key': 'youtube' if i == 0 else 'youtube:' + c} for i, c in enumerate(ids)]}),
        encoding='utf-8')


class SeveralChannels(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.clip = 'a' * 32
        (Path(self.d) / (self.clip + '.mp4')).write_bytes(b'0' * 2000)
        (Path(self.d) / (self.clip + '.json')).write_text('{"settings": {"title": "T", "uploader": "IShowSpeed", "viral_score": 40}}', encoding='utf-8')
        channels(self.d, 'UCa', 'UCb')
        self.quiet = mock.patch('discord_bot.announce_upload')
        self.tell = self.quiet.start()
        self.addCleanup(self.quiet.stop)

    def up(self, title='T', channel=None, vid='v1'):
        with mock.patch.object(autopost, 'upload_youtube', return_value=vid) as up:
            autopost.upload_now(self.d, self.clip, title, '', [], 'public', channel=channel)
        return up

    def waiting(self, channel=None):
        with mock.patch.object(autopost.threading, 'Thread'):
            rid = autopost.offer(self.d, {'file': self.clip, 'title': 'T', 'viral': 80}, {}, force=True, channel=channel)
        autopost.update(self.d, rid, status='pending', message_id='123')
        return rid

    def test_upload_goes_to_the_chosen_channel_or_the_default(self):
        up = self.up(channel='UCb')
        self.assertEqual(up.call_args.kwargs['channel'], 'UCb')
        self.assertEqual(autopost.queue(self.d)[0]['channel'], 'UCb')
        up = self.up(vid='v2')                                                         # no choice: the default channel
        self.assertEqual(up.call_args.kwargs['channel'], 'UCa')
        self.assertEqual([r['channel'] for r in autopost.queue(self.d)], ['UCa', 'UCb'])

    def test_a_channel_that_is_gone_is_refused_before_uploading(self):
        with mock.patch.object(autopost, 'upload_youtube') as up:
            with self.assertRaises(ValueError) as caught:
                autopost.upload_now(self.d, self.clip, 'T', '', [], 'public', channel='UCgone')
            up.assert_not_called()
        self.assertEqual(str(caught.exception), 'That YouTube channel is not connected any more.')
        with self.assertRaises(ValueError):
            autopost.start_upload(self.d, self.clip, 'T', '', [], 'public', channel='UCgone')

    def test_same_clip_may_go_to_two_channels_but_not_twice_to_one(self):
        self.up(channel='UCa', vid='v1')
        self.up(channel='UCb', vid='v2')
        with mock.patch.object(autopost, 'upload_youtube') as up:
            with self.assertRaises(ValueError) as caught:
                autopost.upload_now(self.d, self.clip, 'again', '', [], 'public', channel='UCb')
            up.assert_not_called()
        self.assertIn('already on YouTube (B)', str(caught.exception))
        ups = autopost.uploads_by_moment(self.d)[self.clip]
        self.assertEqual([(u['id'], u['channel']) for u in ups], [('v1', 'A'), ('v2', 'B')])

    def test_uploads_from_before_channels_count_for_the_first_channel(self):
        with mock.patch.object(autopost.threading, 'Thread'):
            old = autopost.offer(self.d, {'file': self.clip, 'title': 'T', 'viral': 80}, {}, force=True)
        autopost.update(self.d, old, status='published', youtube_id='vOld', decided=time.time() - 86400 * 3)   # no channel stored
        with self.assertRaises(ValueError):
            self.up(channel='UCa')
        self.assertEqual(self.up(channel='UCb', vid='v2').call_count, 1)

    def test_upload_closes_waiting_reviews_for_the_same_channel_only(self):
        same, other, unset = self.waiting('UCa'), self.waiting('UCb'), self.waiting()
        self.up(channel='UCa', vid='v1')
        self.assertEqual([autopost.row(self.d, r)['status'] for r in (same, other, unset)], ['published', 'pending', 'published'])
        self.assertEqual(sorted(self.tell.call_args[0][2]), sorted([same, unset]))
        self.assertEqual(len(autopost.uploads_by_moment(self.d)[self.clip]), 1)

    def test_discord_choice_is_stored_and_publish_uses_it(self):
        rid = self.waiting()
        opts = autopost.channel_options(self.d, autopost.row(self.d, rid))
        self.assertEqual([(o['id'], o['name'], o['selected']) for o in opts], [('UCa', 'A', True), ('UCb', 'B', False)])
        self.assertEqual(autopost.set_review_channel(self.d, rid, 'UCb'), 'B')
        self.assertEqual([o['selected'] for o in autopost.channel_options(self.d, autopost.row(self.d, rid))], [False, True])
        with self.assertRaises(ValueError):
            autopost.set_review_channel(self.d, rid, 'UCgone')
        with mock.patch.object(autopost, 'upload_youtube', return_value='v3') as up:
            autopost.publish(self.d, rid)
        self.assertEqual(up.call_args.kwargs['channel'], 'UCb')
        with self.assertRaises(ValueError):                      # decided: the choice cannot change any more
            autopost.set_review_channel(self.d, rid, 'UCa')

    def test_one_channel_shows_no_choice(self):
        channels(self.d, 'UCa')
        rid = self.waiting()
        self.assertEqual(autopost.channel_options(self.d, autopost.row(self.d, rid)), [])


class ChannelRoutes(unittest.TestCase):
    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        self.d = tempfile.mkdtemp()
        channels(self.d, 'UCa', 'UCb', 'UCc')
        app = FastAPI()
        import social_accounts
        keep = mock.patch.object(social_accounts, 'DATA', social_accounts.DATA)      # attach() may set it: restore after
        keep.start()
        self.addCleanup(keep.stop)
        with mock.patch.object(autopost.threading, 'Timer'), mock.patch('youtube_channels.drop_new_app'):
            autopost.attach(app, self.d)
        self.pc = TestClient(app, client=('127.0.0.1', 50000))
        self.other = TestClient(app, client=('192.168.1.5', 50001))

    def test_list_make_default_and_remove(self):
        r = self.pc.get('/autopost/channels').json()
        self.assertEqual((r['default'], [c['name'] for c in r['channels']]), ('UCa', ['A', 'B', 'C']))
        self.assertNotIn('key', r['channels'][0])
        r = self.pc.post('/autopost/channels/default', json={'id': 'UCc'}).json()
        self.assertEqual(r['default'], 'UCc')
        (Path(self.d) / ('f' * 32 + '.mp4')).write_bytes(b'0')
        with mock.patch.object(autopost.threading, 'Thread'):
            waiting = autopost.offer(self.d, {'file': 'f' * 32, 'title': 'T', 'viral': 80}, {}, force=True, channel='UCc')
        with mock.patch('social_accounts.forget') as forget, mock.patch('discord_bot.review_changed'):
            r = self.pc.post('/autopost/channels/remove', json={'id': 'UCc'}).json()
        forget.assert_called_once_with('youtube:UCc')
        self.assertIsNone(autopost.row(self.d, waiting)['channel'])                 # no review left pointing at it
        self.assertEqual((r['default'], [c['id'] for c in r['channels']]), ('UCa', ['UCa', 'UCb']))
        self.assertEqual(self.pc.post('/autopost/channels/default', json={'id': 'UCgone'}).status_code, 400)
        self.assertEqual(self.pc.post('/autopost/channels/remove', json={'id': 'UCgone'}).status_code, 400)

    def test_only_this_pc(self):
        self.assertEqual(self.other.get('/autopost/channels').status_code, 403)
        self.assertEqual(self.other.post('/autopost/channels/default', json={'id': 'UCb'}).status_code, 403)
        import phone
        self.assertTrue(phone.pc_only('/autopost/channels/default') and phone.pc_only('/autopost/channels/remove'))
        self.assertFalse(phone.pc_only('/autopost/channels'))          # the Upload dialog on a signed-in phone lists them



class ChannelRemoved(unittest.TestCase):
    """A channel is removed while reviews wait for it: they go back to the default and stay publishable."""
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.clip = 'a' * 32
        (Path(self.d) / (self.clip + '.mp4')).write_bytes(b'0' * 2000)
        (Path(self.d) / (self.clip + '.json')).write_text('{"settings": {"title": "T"}}', encoding='utf-8')
        channels(self.d, 'UCa', 'UCb')
        for p in (mock.patch('discord_bot.announce_upload'), mock.patch('social_accounts.forget')):
            p.start()
            self.addCleanup(p.stop)

    def waiting(self, channel=None):
        with mock.patch.object(autopost.threading, 'Thread'):
            rid = autopost.offer(self.d, {'file': self.clip, 'title': 'T', 'viral': 80}, {}, force=True, channel=channel)
        autopost.update(self.d, rid, status='pending', message_id='123')
        return rid

    def test_waiting_reviews_follow_the_default_and_their_posts_are_redrawn(self):
        gone, kept = self.waiting('UCb'), self.waiting('UCa')
        with mock.patch('discord_bot.review_changed') as redraw:
            autopost.remove_channel(self.d, 'UCb')
        self.assertEqual((autopost.row(self.d, gone)['channel'], autopost.row(self.d, kept)['channel']), (None, 'UCa'))
        self.assertEqual([c.args[1] for c in redraw.call_args_list], [gone])
        self.assertEqual(autopost.channel_options(self.d, autopost.row(self.d, gone)), [])     # one channel left: no select
        with mock.patch.object(autopost, 'upload_youtube', return_value='v1') as up:
            self.assertEqual(autopost.publish(self.d, gone), 'v1')
        self.assertEqual(up.call_args.kwargs['channel'], 'UCa')

    def test_a_failed_publish_does_not_pin_the_channel(self):
        rid = self.waiting()
        with mock.patch.object(autopost, 'upload_youtube', side_effect=ValueError('HTTP 503')):
            with self.assertRaises(ValueError):
                autopost.publish(self.d, rid)
        r = autopost.row(self.d, rid)
        self.assertEqual((r['status'], r['channel']), ('pending', None))          # still follows the default
        autopost.set_review_channel(self.d, rid, 'UCb')
        with mock.patch.object(autopost, 'upload_youtube', side_effect=ValueError('HTTP 503')):
            with self.assertRaises(ValueError):
                autopost.publish(self.d, rid)
        self.assertEqual(autopost.row(self.d, rid)['channel'], 'UCb')            # its own pick stays

    def test_channel_removed_during_the_upload(self):
        rid = self.waiting('UCb')
        def upload(*a, **kw):
            import youtube_channels
            youtube_channels.remove(self.d, 'UCb')
            raise ValueError('Connect your account first.')
        with mock.patch.object(autopost, 'upload_youtube', side_effect=upload):
            with self.assertRaises(ValueError):
                autopost.publish(self.d, rid)
        self.assertEqual(autopost.row(self.d, rid)['channel'], None)


class UploadAddress(unittest.TestCase):
    def test_a_chosen_channel_uses_its_own_tokens_for_every_request(self):
        class Init:
            headers = {'Location': 'https://www.googleapis.com/upload/youtube/v3/videos?upload_id=1'}
        class Done:
            status_code, headers = 200, {}
            def json(self): return {'id': 'vid1'}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'c.mp4'; p.write_bytes(b'x' * 10)
            with mock.patch('social.call', return_value=Init()) as call, mock.patch('social.token', return_value='tok') as token, \
                    mock.patch('requests.put', return_value=Done()):
                self.assertEqual(autopost.upload_youtube(p, 'T', 'D', [], 'public', channel='UCb'), 'vid1')
                autopost.upload_youtube(p, 'T', 'D', [], 'public')
        self.assertEqual([c.args[2] for c in call.call_args_list], ['youtube:UCb', 'youtube'])
        self.assertEqual([c.args[0] for c in token.call_args_list], ['youtube:UCb', 'youtube'])



class DailyLimitPerApp(unittest.TestCase):
    """Each Google app has its own API quota: the daily limit counts the uploads through that app."""
    def setUp(self):
        import json
        self.d = tempfile.mkdtemp()
        self.clips = [c * 32 for c in 'abcd']
        for c in self.clips:
            (Path(self.d) / (c + '.mp4')).write_bytes(b'0' * 100)
            (Path(self.d) / (c + '.json')).write_text('{"settings": {"title": "T"}}', encoding='utf-8')
        (Path(self.d) / 'youtube_channels.json').write_text(json.dumps({'default': 'UCa', 'legacy': 'UCa', 'channels': [
            {'id': 'UCa', 'name': 'A', 'key': 'youtube'}, {'id': 'UCm', 'name': 'M', 'key': 'youtube:UCm'},
            {'id': 'UCb', 'name': 'B', 'key': 'youtube:UCb', 'own_app': True, 'app': 'youtube:UCb'}]}), encoding='utf-8')
        autopost.save_settings(self.d, {'daily_cap': 1})
        p = mock.patch('discord_bot.announce_upload')
        p.start()
        self.addCleanup(p.stop)

    def up(self, clip, channel):
        with mock.patch.object(autopost, 'upload_youtube', return_value='v' + clip[:3] + channel):
            return autopost.upload_now(self.d, clip, 'T', '', [], 'public', channel=channel)

    def test_each_app_has_its_own_limit(self):
        self.up(self.clips[0], 'UCa')
        with self.assertRaises(ValueError) as caught:                 # UCm shares the main app with UCa
            self.up(self.clips[1], 'UCm')
        self.assertIn("Today's limit of 1 uploads for the main Google app is reached", str(caught.exception))
        self.up(self.clips[1], 'UCb')                                 # B's own app: its own limit
        with self.assertRaises(ValueError) as caught:
            self.up(self.clips[2], 'UCb')
        self.assertIn("for B's own Google app", str(caught.exception))
        with self.assertRaises(ValueError):
            autopost.start_upload(self.d, self.clips[3], 'T', '', [], 'public', channel='UCb')
        self.assertEqual((autopost.published_today(self.d), autopost.published_today(self.d, 'youtube:UCb')), (1, 1))

    def test_one_app_keeps_the_old_message(self):
        import json
        (Path(self.d) / 'youtube_channels.json').write_text(json.dumps({'default': 'UCa', 'channels': [
            {'id': 'UCa', 'name': 'A', 'key': 'youtube'}, {'id': 'UCm', 'name': 'M', 'key': 'youtube:UCm'}]}), encoding='utf-8')
        self.up(self.clips[0], 'UCa')
        with self.assertRaises(ValueError) as caught:
            self.up(self.clips[1], 'UCm')
        self.assertEqual(str(caught.exception), "Today's limit of 1 uploads is reached. Publish again tomorrow, or raise the limit in Settings.")

    def test_a_channel_that_must_sign_in_again_is_refused_before_uploading(self):
        import json
        reg = json.loads((Path(self.d) / 'youtube_channels.json').read_text(encoding='utf-8'))
        reg['channels'][1]['own_app'] = True                          # M switched to its own app, still signed in through the main
        (Path(self.d) / 'youtube_channels.json').write_text(json.dumps(reg), encoding='utf-8')
        with mock.patch.object(autopost, 'upload_youtube') as up:
            with self.assertRaises(ValueError) as caught:
                autopost.upload_now(self.d, self.clips[0], 'T', '', [], 'public', channel='UCm')
            up.assert_not_called()
        self.assertIn('M now uses a different Google app. Sign in to it again', str(caught.exception))
        with self.assertRaises(ValueError):
            autopost.start_upload(self.d, self.clips[0], 'T', '', [], 'public', channel='UCm')


class AppRoutes(unittest.TestCase):
    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import social_accounts
        self.d = tempfile.mkdtemp()
        channels(self.d, 'UCa', 'UCb')
        app = FastAPI()
        keep = mock.patch.object(social_accounts, 'DATA', social_accounts.DATA)
        keep.start()
        self.addCleanup(keep.stop)
        with mock.patch.object(autopost.threading, 'Timer'), mock.patch('youtube_channels.drop_new_app'):
            autopost.attach(app, self.d)
        self.pc = TestClient(app, client=('127.0.0.1', 50000))
        self.saved = {}
        for p in (mock.patch('social_accounts.app_credentials', side_effect=self.creds), mock.patch('social_accounts.forget_app', side_effect=lambda k: self.saved.pop(k, None))):
            p.start()
            self.addCleanup(p.stop)

    def creds(self, key, value=None):
        if value is None:
            return dict(self.saved.get(key, {}))
        self.saved[key] = value

    def test_own_app_is_saved_in_the_credential_store_and_never_sent_back(self):
        body = {'id': 'UCb', 'client_id': 'b.apps.googleusercontent.com', 'client_secret': 'top-secret'}
        r = self.pc.post('/autopost/channels/app', json=body)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('top-secret', r.text)
        self.assertNotIn('b.apps.googleusercontent.com', r.text)
        self.assertEqual(self.saved['youtube:UCb'], {'client_id': 'b.apps.googleusercontent.com', 'client_secret': 'top-secret'})
        b = next(c for c in r.json()['channels'] if c['id'] == 'UCb')
        self.assertEqual((b['own_app'], b['sign_in']), (True, True))
        with mock.patch('social_accounts.vault', return_value={}):      # never read the real credential store
            status = self.pc.get('/autopost/status').text
        self.assertNotIn('top-secret', status)
        self.assertNotIn('top-secret', (Path(self.d) / 'youtube_channels.json').read_text(encoding='utf-8'))
        r = self.pc.post('/autopost/channels/app/clear', json={'id': 'UCb'})
        self.assertNotIn('youtube:UCb', self.saved)
        self.assertFalse(next(c for c in r.json()['channels'] if c['id'] == 'UCb')['own_app'])

    def test_bad_app_details_are_refused(self):
        self.assertEqual(self.pc.post('/autopost/channels/app', json={'id': 'UCb', 'client_id': 'nope', 'client_secret': 'x'}).status_code, 400)
        self.assertEqual(self.pc.post('/autopost/channels/app', json={'id': 'UCb', 'client_id': 'b.apps.googleusercontent.com'}).status_code, 400)
        self.assertEqual(self.pc.post('/autopost/channels/signin', json={'client_id': 'b.apps.googleusercontent.com'}).status_code, 400)
        with mock.patch('social_accounts.begin') as begin:      # asked for a new app with empty fields: never the main app instead
            self.assertEqual(self.pc.post('/autopost/channels/signin', json={'new_app': True, 'client_id': '', 'client_secret': ''}).status_code, 400)
        begin.assert_not_called()

    def test_sign_in_routes(self):
        with mock.patch('social_accounts.begin', return_value={'url': 'https://accounts.google.com/x'}) as begin:
            self.assertEqual(self.pc.post('/autopost/channels/signin', json={}).json()['url'], 'https://accounts.google.com/x')
            begin.assert_called_with('youtube')
            self.pc.post('/autopost/channels/signin', json={'client_id': 'n.apps.googleusercontent.com', 'client_secret': 's'})
            begin.assert_called_with('youtube', 'youtube:new')
            self.assertEqual(self.saved['youtube:new']['client_id'], 'n.apps.googleusercontent.com')
            self.pc.post('/autopost/channels/signin', json={'id': 'UCa'})
            begin.assert_called_with('youtube', None, target='UCa')
        import phone
        for p in ('/autopost/channels/app', '/autopost/channels/app/clear', '/autopost/channels/signin'):
            self.assertTrue(phone.pc_only(p), p)



class FixRoundApps(unittest.TestCase):
    def setUp(self):
        import json
        self.d = tempfile.mkdtemp()
        self.clip = 'a' * 32
        (Path(self.d) / (self.clip + '.mp4')).write_bytes(b'0' * 100)
        (Path(self.d) / (self.clip + '.json')).write_text('{"settings": {"title": "T"}}', encoding='utf-8')
        (Path(self.d) / 'youtube_channels.json').write_text(json.dumps({'default': 'UCa', 'legacy': 'UCa', 'channels': [
            {'id': 'UCa', 'name': 'A', 'key': 'youtube'},
            {'id': 'UCb', 'name': 'B', 'key': 'youtube:UCb', 'own_app': True, 'app': 'youtube:UCb'}]}), encoding='utf-8')
        p = mock.patch('discord_bot.announce_upload')
        p.start()
        self.addCleanup(p.stop)

    def test_a_review_closed_as_duplicate_does_not_count_again(self):
        autopost.save_settings(self.d, {'daily_cap': 2})
        with mock.patch.object(autopost.threading, 'Thread'):
            waiting = autopost.offer(self.d, {'file': self.clip, 'title': 'T', 'viral': 80}, {}, force=True)
        autopost.update(self.d, waiting, status='pending')
        with mock.patch.object(autopost, 'upload_youtube', return_value='v1'):
            autopost.upload_now(self.d, self.clip, 'T', '', [], 'public', channel='UCa')
        self.assertEqual(autopost.row(self.d, waiting)['log_id'], 'dup')
        self.assertEqual(autopost.published_today(self.d), 1)                 # one video, not two

    def test_the_real_upload_still_gets_its_uploaded_line_after_closing_a_duplicate(self):
        import asyncio, discord_bot
        from types import SimpleNamespace
        with mock.patch.object(autopost.threading, 'Thread'):
            waiting = autopost.offer(self.d, {'file': self.clip, 'title': 'T', 'viral': 80}, {}, force=True)
        autopost.update(self.d, waiting, status='pending')
        with mock.patch.object(autopost, 'upload_youtube', return_value='v1'):
            autopost.upload_now(self.d, self.clip, 'T', '', [], 'public', channel='UCa')
        real = next(r['id'] for r in autopost.queue(self.d) if r['id'] != waiting)
        sent = []
        async def send(embed=None):
            sent.append(embed)
            return SimpleNamespace(id=555)
        fake = SimpleNamespace(get_channel=lambda cid: SimpleNamespace(send=send))
        with mock.patch.object(discord_bot, '_data', self.d), mock.patch.object(discord_bot, '_client', fake), \
                mock.patch.object(discord_bot, '_log_id', 1):
            asyncio.run(discord_bot._log_upload(real))
        self.assertEqual(len(sent), 1)
        self.assertEqual(autopost.row(self.d, real)['log_id'], '555')

    def test_settings_show_todays_uploads_per_app(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import social_accounts
        keep = mock.patch.object(social_accounts, 'DATA', social_accounts.DATA)
        keep.start()
        self.addCleanup(keep.stop)
        app = FastAPI()
        with mock.patch.object(autopost.threading, 'Timer'), mock.patch('youtube_channels.drop_new_app'):
            autopost.attach(app, self.d)
        pc = TestClient(app, client=('127.0.0.1', 50000))
        with mock.patch.object(autopost, 'upload_youtube', return_value='vb'):
            autopost.upload_now(self.d, self.clip, 'T', '', [], 'public', channel='UCb')
        with mock.patch('social_accounts.app_credentials', return_value={}), mock.patch('social_accounts.vault', return_value={}):
            y = pc.get('/autopost/status').json()['youtube']
        self.assertEqual(y['apps_today'], [{'label': 'the main Google app', 'today': 0}, {'label': "B's own Google app", 'today': 1}])
        # a change asked by another website open in the browser is refused; the app's own page is not
        self.assertEqual(pc.post('/autopost/channels/default', json={'id': 'UCb'}, headers={'Origin': 'https://evil.example'}).status_code, 403)
        self.assertEqual(pc.post('/autopost/channels/default', json={'id': 'UCb'}, headers={'Origin': 'http://testserver'}).status_code, 200)
        self.assertEqual(pc.get('/autopost/channels', headers={'Origin': 'https://evil.example'}).status_code, 200)


if __name__ == '__main__':
    unittest.main()
