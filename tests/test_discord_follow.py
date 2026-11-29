"""Discord keeps up with the tool: a re-edited clip's waiting review shows the new version; /clips lists the newest clips."""
import json, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import autopost

OLD, NEW, OTHER = 'a' * 32, 'b' * 32, 'c' * 32
CTX = {'streamer': 'IShowSpeed', 'source_url': '', 'game': '', 'words': []}


def clip(d, cid, title, mtime, **record):
    (Path(d) / (cid + '.mp4')).write_bytes(b'0' * 100)
    p = Path(d) / (cid + '.json')
    p.write_text(json.dumps({'result': {'status': 'done'}, 'settings': {'title': title, 'viral_score': 50}, **record}), encoding='utf-8')
    import os
    os.utime(p, (mtime, mtime))


class FollowReedit(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        clip(self.d, OLD, 'Old cut', time.time() - 100)
        with mock.patch.object(autopost.threading, 'Thread'):
            self.rid = autopost.offer(self.d, {'file': OLD, 'title': 'Old cut', 'viral': 50}, CTX, force=True)
        autopost.update(self.d, self.rid, status='pending', message_id='123')

    def test_waiting_review_moves_to_the_new_version_and_refreshes(self):
        with mock.patch.object(autopost.threading, 'Thread') as t:
            autopost.clip_replaced(self.d, OLD, NEW)
        self.assertEqual(autopost.row(self.d, self.rid)['clip'], NEW)
        t.assert_called_once()
        self.assertEqual(t.call_args.kwargs['args'], (self.d, NEW, [self.rid]))
        with mock.patch('autopost.make_preview') as mp, mock.patch('discord_bot.refresh_review') as rr:
            autopost._refresh_previews(self.d, NEW, [self.rid])
        mp.assert_called_once_with(self.d, NEW)
        rr.assert_called_once_with(self.d, self.rid)

    def test_decided_reviews_stay_on_the_clip_they_were_about(self):
        autopost.update(self.d, self.rid, status='published')
        with mock.patch.object(autopost.threading, 'Thread') as t:
            autopost.clip_replaced(self.d, OLD, NEW)
        self.assertEqual(autopost.row(self.d, self.rid)['clip'], OLD)
        t.assert_not_called()

    def test_never_raises(self):
        autopost.clip_replaced('/nonexistent/folder/x', OLD, NEW)

    def test_reedit_calls_it(self):
        src = (Path(__file__).resolve().parent.parent / 'reedit.py').read_text(encoding='utf-8')
        self.assertIn('autopost.clip_replaced(data,file,child)', src)


class RecentClips(unittest.TestCase):
    def test_newest_first_without_old_versions_and_marks_waiting(self):
        d = tempfile.mkdtemp()
        clip(d, OLD, 'Old cut', time.time() - 300, superseded_by=NEW)
        clip(d, NEW, 'New cut', time.time() - 100)
        clip(d, OTHER, 'Other', time.time() - 200)
        with mock.patch.object(autopost.threading, 'Thread'):
            rid = autopost.offer(d, {'file': OTHER, 'title': 'Other', 'viral': 50}, CTX, force=True)
        autopost.update(d, rid, status='pending')
        rows = autopost.recent_clips(d, 10)
        self.assertEqual([r['id'] for r in rows], [NEW, OTHER])
        self.assertIsNone(rows[0]['review'])
        self.assertEqual(rows[1]['review']['id'], rid)
        self.assertEqual(len(autopost.recent_clips(d, 1)), 1)


if __name__ == '__main__':
    unittest.main()
