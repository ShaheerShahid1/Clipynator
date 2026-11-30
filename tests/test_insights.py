"""Phase 2: what performs per channel (views from saved stats), channel briefs in post writing, the Smart-only quality check."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import autopost  # noqa: E402
import insights  # noqa: E402


def row(views, seconds, hook, hype=False, channel='UCa'):
    return {'channel_id': channel, 'channel': 'A', 'clip': None, 'video': 'v' * 11, 'views': views, 'likes': 1, 'title': hook,
            'hook': hook, 'seconds': seconds, 'story': False, 'hype': hype}


ROWS = [row(9000, 35, 'He did WHAT?!', True), row(8000, 40, 'No way he lost?!', True), row(1500, 20, 'Funny moment'),
        row(1200, 25, 'Speed plays GTA'), row(5000, 38, 'Who took the car?!', True), row(700, 70, 'Long story', channel='UCb')]


class Insights(unittest.TestCase):
    def test_what_works_on_a_channel(self):
        got = insights.channel_insights(None, 'UCa', ROWS)
        self.assertEqual(got['uploads'], 5)
        self.assertEqual(got['median_views'], 5000)
        self.assertEqual(got['by_length']['30-45 s'][1], 3)
        self.assertGreater(got['by_length']['30-45 s'][0], got['by_length']['under 30 s'][0])
        self.assertIn('question + shock (?!)', got['by_style'])
        self.assertEqual(got['top'][0]['views'], 9000)
        text = ' '.join(got['lines'])
        self.assertIn('30-45 s does best', text)
        self.assertIn('He did WHAT?!', text)

    def test_too_few_uploads_say_nothing(self):
        got = insights.channel_insights(None, 'UCb', ROWS)
        self.assertEqual((got['uploads'], got['lines']), (1, []))
        with mock.patch.object(insights, 'uploads', return_value=ROWS[-1:]):
            self.assertEqual(insights.length_preference(None), {})
            self.assertEqual(insights.suggested_brief(None, 'UCb'), '')

    def test_length_preference_is_a_small_nudge(self):
        with mock.patch.object(insights, 'uploads', return_value=ROWS):
            pref = insights.length_preference(None, 'UCa')
        self.assertTrue(all(-.03 <= v <= .03 for v in pref.values()))
        self.assertGreater(pref[2], pref[1])               # 30-44 s beats 15-29 s on this channel

    def test_style_names(self):
        self.assertEqual(insights._style('Why?!'), 'question + shock (?!)')
        self.assertEqual(insights._style('Why?'), 'question')
        self.assertEqual(insights._style(''), 'no heading')


class Briefs(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_save_read_and_clear(self):
        insights.save_brief(self.d, 'UCa', '  Hinglish audience.\x07 Short titles.  ')
        self.assertEqual(insights.brief(self.d, 'UCa'), 'Hinglish audience.  Short titles.')
        self.assertEqual(insights.brief(self.d, 'UCb'), '')
        insights.save_brief(self.d, 'UCa', '')
        self.assertEqual(insights.brief(self.d, 'UCa'), '')
        with self.assertRaises(ValueError):
            insights.save_brief(self.d, '../x', 'hi')
        self.assertEqual(len(insights.clean_brief('x' * 5000)), insights.BRIEF_MAX)

    def test_default_channel_brief_when_none_is_named(self):
        insights.save_brief(self.d, 'UCdef', 'Default channel brief.')
        with mock.patch.object(autopost, '_channels', return_value={'channels': [{'id': 'UCx'}, {'id': 'UCdef', 'default': True}]}):
            self.assertEqual(insights.brief(self.d, None), 'Default channel brief.')

    def test_the_post_writer_follows_the_brief_only_when_there_is_one(self):
        insights.save_brief(self.d, 'UCa', 'Always put the game first.')
        seen = []

        def complete(model, payload):
            seen.append(payload['prompt'])
            return json.dumps({'title': 'T', 'caption': 'c', 'hashtags': ['gta6'], 'tags': ['gta6']})
        clip = {'title': 'T', 'hook': 'H'}
        with mock.patch('smart._model', return_value='m'), mock.patch('llm.complete', side_effect=complete):
            autopost.write_metadata(clip, {'channel': 'UCa'}, self.d)
            autopost.write_metadata(clip, {'channel': 'UCb'}, self.d)
            autopost.write_metadata(clip, {})
        self.assertIn('Always put the game first.', seen[0])
        self.assertNotIn("This channel's brief", seen[1])
        self.assertNotIn("This channel's brief", seen[2])


class Wiring(unittest.TestCase):
    def test_quality_check_and_length_nudge_are_smart_only(self):
        src = (ROOT / 'app.py').read_text(encoding='utf-8').replace('\r\n', '\n')
        self.assertEqual(src.count('found=quality_gate(choose(found,'), 2)
        self.assertIn("    if flags.get('smart_pipeline') is not True or moments or len(chosen)<2:return chosen\n", src)
        self.assertIn("   if flags.get('smart_pipeline') is True:      # Smart pipeline: what length gets views", src)
        self.assertIn("kept=[c for c in chosen if c.get('review_reason') not in weak] or chosen[:1]", src)
        self.assertIn('import insights;insights.attach(app,DATA)', src)


if __name__ == '__main__':
    unittest.main()
