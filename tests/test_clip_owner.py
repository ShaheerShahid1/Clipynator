"""Clips are linked to a saved creator by the channel's @handle (its display name can differ), and old clips get looked up once."""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import creators

FOLTYN = {'id': 'f1', 'platform': 'youtube', 'ref': '@FoltynGaming3', 'name': 'FoltynGaming3', 'url': 'https://www.youtube.com/@FoltynGaming3'}


class Owner(unittest.TestCase):
    def test_handle_wins_over_a_different_display_name(self):
        s = {'uploader': 'FoltynGaming', 'source_url': 'https://www.youtube.com/watch?v=AXjk2qZ8_7Y'}
        self.assertIsNone(creators.creator_of([FOLTYN], s))                       # the display name alone does not match
        s['channel_handle'] = '@FoltynGaming3'
        self.assertEqual(creators.creator_of([FOLTYN], s)['id'], 'f1')
        self.assertEqual(creators.creator_of([FOLTYN], {'channel_page': 'https://www.youtube.com/@FoltynGaming3'})['id'], 'f1')
        self.assertIsNone(creators.creator_of([FOLTYN], {'channel_handle': '@LiveSpeedy'}))

    def test_old_clips_are_looked_up_once_per_video(self):
        d = Path(tempfile.mkdtemp())
        url = 'https://www.youtube.com/watch?v=wfIbe-SVQZY'
        for name in ('a' * 32, 'b' * 32):           # two clips of the same video, one without an uploader
            (d / (name + '.json')).write_text(json.dumps({'settings': {'source_url': url}, 'result': {'status': 'done'}}))
        (d / ('c' * 32 + '.json')).write_text(json.dumps({'settings': {'creator': 'x'}, 'result': {'status': 'done'}}))   # live clip: no link
        found = {'channel_handle': '@FoltynGaming3', 'channel_page': 'https://www.youtube.com/@FoltynGaming3', 'uploader': 'FoltynGaming'}
        with mock.patch.object(creators, 'channel_of', return_value=found) as look:
            self.assertEqual(creators.backfill_channels(d), 1)
            self.assertEqual(creators.backfill_channels(d), 0)                    # already checked: not again
        look.assert_called_once_with(url)
        s = json.loads((d / ('a' * 32 + '.json')).read_text())['settings']
        self.assertEqual((s['channel_handle'], s['uploader']), ('@FoltynGaming3', 'FoltynGaming'))
        self.assertEqual(creators.creator_of([FOLTYN], s)['id'], 'f1')

    def test_unreadable_videos_are_not_retried_every_start(self):
        d = Path(tempfile.mkdtemp())
        (d / ('a' * 32 + '.json')).write_text(json.dumps({'settings': {'source_url': 'https://youtu.be/gone'}, 'result': {'status': 'done'}}))
        with mock.patch.object(creators, 'channel_of', return_value=None):
            creators.backfill_channels(d)
        self.assertIn('channel_checked', json.loads((d / ('a' * 32 + '.json')).read_text())['settings'])


if __name__ == '__main__':
    unittest.main()
