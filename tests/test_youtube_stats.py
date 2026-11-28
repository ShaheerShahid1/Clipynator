"""YouTube numbers for My clips: fetched only when asked (batches of 50 = 1 quota unit each), saved, and read back free."""
import sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import autopost


class Resp:
    def __init__(self, items): self.items = items
    def json(self): return {'items': self.items}


class Stats(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def uploads(self, ids):
        return mock.patch.object(autopost, 'youtube_uploads', return_value={'m%d' % n: [{'id': i}] for n, i in enumerate(ids)})

    def test_nothing_is_fetched_until_asked(self):
        with mock.patch('social.call') as call:
            self.assertEqual(autopost.saved_stats(self.d), {'updated': 0, 'videos': {}})
        call.assert_not_called()

    def test_refresh_saves_counts_and_marks_removed_videos(self):
        def call(method, url, platform, params=None, **kw):
            return Resp([{'id': i, 'statistics': {'viewCount': '1200', 'likeCount': '84', 'commentCount': '3'}}
                         for i in params['id'].split(',') if i != 'gonegonegon'])
        with self.uploads(['PWuEZPmzbQ4', 'gonegonegon', 'bad id!']), mock.patch('social.call', side_effect=call):
            r = autopost.refresh_stats(self.d)
        self.assertEqual(r['videos']['PWuEZPmzbQ4'], {'views': 1200, 'likes': 84, 'comments': 3, 'gone': False})
        self.assertTrue(r['videos']['gonegonegon']['gone'])
        self.assertNotIn('bad id!', r['videos'])                      # only real video ids are sent
        self.assertEqual(r['calls'], 1)
        with mock.patch('social.call') as again:                      # reading back costs nothing
            self.assertEqual(autopost.saved_stats(self.d)['videos'], r['videos'])
        again.assert_not_called()

    def test_batches_of_fifty(self):
        ids = ['v%010d' % i for i in range(120)]
        seen = []
        with self.uploads(ids), mock.patch('social.call', side_effect=lambda *a, params=None, **k: seen.append(len(params['id'].split(','))) or Resp([])):
            self.assertEqual(autopost.refresh_stats(self.d)['calls'], 3)
        self.assertEqual(seen, [50, 50, 20])

    def test_hidden_likes_are_unknown_not_zero(self):
        with self.uploads(['abcdefghijk']), mock.patch('social.call', return_value=Resp([{'id': 'abcdefghijk', 'statistics': {'viewCount': '7'}}])):
            self.assertIsNone(autopost.refresh_stats(self.d)['videos']['abcdefghijk']['likes'])


if __name__ == '__main__':
    unittest.main()
