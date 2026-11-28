import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import autopost
import creators
import smart


def store(d, rows):
    (Path(d) / 'creators.store').write_text(json.dumps(rows), encoding='utf-8')


SPEED = {'id': 's1', 'platform': 'youtube', 'ref': '@IShowSpeed', 'name': 'IShowSpeed', 'url': 'https://www.youtube.com/@IShowSpeed',
         'display_name': 'Speed', 'aliases': ['IShowSpeed', 'Darren'],
         'links': {'tiktok': 'https://www.tiktok.com/@ishowspeed', 'x': 'https://x.com/ishowspeedsui', 'website': ''}}


class Profile(unittest.TestCase):
    def test_form_is_cleaned_and_handles_become_links(self):
        p = creators.clean_profile({'display_name': '  Kai   Cenat ', 'aliases': 'Kai, kaicenat\nKC',
                                    'links': {'tiktok': '@kaicenat', 'x': 'https://x.com/KaiCenat', 'instagram': ''}})
        self.assertEqual(p['display_name'], 'Kai Cenat')
        self.assertEqual(p['aliases'], ['Kai', 'kaicenat', 'KC'])
        self.assertEqual(p['links'], {'tiktok': 'https://www.tiktok.com/@kaicenat', 'x': 'https://x.com/KaiCenat'})
        with self.assertRaises(ValueError):
            creators.clean_profile({'links': {'website': 'not a link'}})
        with self.assertRaises(ValueError):
            creators.clean_profile({'links': {'x': 'javascript:alert(1)'}})

    def test_profile_puts_their_own_channel_first_and_matches_aliases(self):
        p = creators.profile(SPEED)
        self.assertEqual(p['name'], 'Speed')
        self.assertEqual(list(p['links']), ['youtube', 'tiktok', 'x'])
        self.assertEqual(creators.match([SPEED], 'https://youtu.be/abc', 'darren')['id'], 's1')


class Metadata(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        store(self.d, [SPEED])
        self.clip = 'c' * 32
        (Path(self.d) / (self.clip + '.mp4')).write_bytes(b'0' * 10)
        (Path(self.d) / (self.clip + '.json')).write_text(json.dumps({'settings': {
            'title': 'Big jump', 'hook': 'He jumped', 'uploader': 'IShowSpeed', 'source_url': 'https://youtu.be/abc'}}), encoding='utf-8')

    def test_youtube_description_uses_the_name_and_links(self):
        clip, ctx = autopost.clip_record(self.d, self.clip)
        self.assertEqual(ctx['streamer'], 'Speed')
        with mock.patch('smart._model', return_value=None):
            m = autopost.write_metadata(clip, ctx)
        self.assertIn('🎮 Speed', m['description'])
        self.assertIn('All credit to Speed', m['description'])
        self.assertIn('Follow Speed:\n▶ YouTube: https://www.youtube.com/@IShowSpeed\n🎵 TikTok: https://www.tiktok.com/@ishowspeed\n𝕏 X: https://x.com/ishowspeedsui',
                      m['description'])
        self.assertIn('Speed', m['tags'])

    def test_ai_is_told_the_name(self):
        clip, ctx = autopost.clip_record(self.d, self.clip)
        with mock.patch('smart._model', return_value='m'), mock.patch('llm.complete', return_value='{}') as ask:
            autopost.write_metadata(clip, ctx)
        prompt = ask.call_args[0][1]['prompt']
        self.assertIn('Creator: Speed (also known as IShowSpeed, Darren)', prompt)
        self.assertIn('never "the streamer"', prompt)

    def test_tiktok_caption_tags_their_handle(self):
        clip, ctx = autopost.clip_record(self.d, self.clip)
        with mock.patch('smart._model', return_value=None):
            self.assertIn('🎮 @ishowspeed', autopost.write_tiktok_caption(clip, ctx))

    def test_not_a_saved_creator_keeps_the_channel_name(self):
        store(self.d, [])
        _, ctx = autopost.clip_record(self.d, self.clip)
        self.assertEqual((ctx['streamer'], ctx.get('links')), ('IShowSpeed', None))


class Titles(unittest.TestCase):
    def test_clip_titles_are_told_to_use_the_name(self):
        self.assertIn('the person streaming is Speed', smart.who_rules('Speed'))
        self.assertEqual(smart.who_rules(''), '')


if __name__ == '__main__':
    unittest.main()
