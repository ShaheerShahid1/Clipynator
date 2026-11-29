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


class ChannelChoice(unittest.TestCase):
    """With 2+ YouTube channels each review post gets a 📺 select; the pick is stored and shown on the post."""
    def setUp(self):
        import discord_bot
        self.bot = discord_bot
        self.d = tempfile.mkdtemp()
        clip(self.d, OLD, 'Old cut', time.time() - 100)
        (Path(self.d) / 'youtube_channels.json').write_text(json.dumps({'default': 'UCa', 'legacy': 'UCa', 'channels': [
            {'id': 'UCa', 'name': 'Main', 'key': 'youtube'}, {'id': 'UCb', 'name': 'Second', 'key': 'youtube:UCb'}]}), encoding='utf-8')
        with mock.patch.object(autopost.threading, 'Thread'):
            self.rid = autopost.offer(self.d, {'file': OLD, 'title': 'Old cut', 'viral': 50}, CTX, force=True)
        autopost.update(self.d, self.rid, status='pending', message_id='123')
        p = mock.patch.object(discord_bot, '_data', self.d)
        p.start()
        self.addCleanup(p.stop)

    def select(self, view):
        import discord
        return next((i for i in view.children if isinstance(i, discord.ui.Select)), None)

    def test_post_has_the_select_defaulting_to_the_default_channel(self):
        sel = self.select(self.bot._buttons(self.rid))
        self.assertEqual(sel.custom_id, f'clip:chan:{self.rid}')
        self.assertEqual([(o.value, o.label, o.default) for o in sel.options],
                         [('UCa', 'Upload to: Main', True), ('UCb', 'Upload to: Second', False)])
        self.assertIsNone(self.select(self.bot._buttons(self.rid, True)))           # decided: no choice any more
        fields = {f.name: f.value for f in self.bot._embed(autopost.row(self.d, self.rid)).fields}
        self.assertEqual(fields['Channel'], '📺 Main')

    def test_picking_a_channel_stores_it_and_the_post_shows_it(self):
        self.assertIn('Second', self.bot._pick_channel(self.rid, ['UCb']))
        self.assertEqual(autopost.row(self.d, self.rid)['channel'], 'UCb')
        sel = self.select(self.bot._buttons(self.rid))
        self.assertEqual([o.default for o in sel.options], [False, True])
        fields = {f.name: f.value for f in self.bot._embed(autopost.row(self.d, self.rid)).fields}
        self.assertEqual(fields['Channel'], '📺 Second')
        with self.assertRaises(ValueError):
            self.bot._pick_channel(self.rid, ['UCgone'])
        with self.assertRaises(ValueError):
            self.bot._pick_channel(self.rid, [])

    def test_uploaded_line_names_the_channel(self):
        self.assertEqual(self.bot._uploaded_to({'channel': 'UCb'}), 'Second')
        self.assertEqual(self.bot._uploaded_to({'channel': None}), 'Main')            # uploaded before channels were stored

    def test_one_channel_changes_nothing(self):
        (Path(self.d) / 'youtube_channels.json').write_text(json.dumps({'default': 'UCa', 'channels': [
            {'id': 'UCa', 'name': 'Main', 'key': 'youtube'}]}), encoding='utf-8')
        self.assertIsNone(self.select(self.bot._buttons(self.rid)))
        self.assertNotIn('Channel', [f.name for f in self.bot._embed(autopost.row(self.d, self.rid)).fields])
        self.assertEqual(self.bot._uploaded_to({'channel': 'UCa'}), '')

    def interaction(self, user_id, admin=False, values=('UCb',)):
        import asyncio, discord
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        return SimpleNamespace(type=discord.InteractionType.component,
                               data={'custom_id': f'clip:chan:{self.rid}', 'values': list(values)},
                               user=SimpleNamespace(id=user_id, guild_permissions=SimpleNamespace(administrator=admin)),
                               guild=SimpleNamespace(owner_id=1),
                               response=SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock()))

    def run_handler(self, it):
        import asyncio
        asyncio.run(self.bot.Bot.on_interaction(None, it))

    def test_owner_picks_a_channel_and_the_post_is_redrawn(self):
        it = self.interaction(1)
        self.run_handler(it)
        self.assertEqual(autopost.row(self.d, self.rid)['channel'], 'UCb')
        kw = it.response.edit_message.call_args.kwargs
        fields = {f.name: f.value for f in kw['embed'].fields}
        self.assertEqual(fields['Channel'], '📺 Second')
        self.assertIn('Second', fields['Status'])
        self.assertEqual([o.default for o in self.select(kw['view']).options], [False, True])
        it.response.send_message.assert_not_called()

    def test_admin_may_pick_too_but_nobody_else(self):
        self.run_handler(self.interaction(2, admin=True, values=('UCb',)))
        self.assertEqual(autopost.row(self.d, self.rid)['channel'], 'UCb')
        it = self.interaction(3, values=('UCa',))
        self.run_handler(it)
        self.assertIn('Only the server owner', it.response.send_message.call_args.args[0])
        it.response.edit_message.assert_not_called()
        self.assertEqual(autopost.row(self.d, self.rid)['channel'], 'UCb')

    def test_a_channel_that_is_gone_is_answered_privately(self):
        it = self.interaction(1, values=('UCgone',))
        self.run_handler(it)
        self.assertTrue(it.response.send_message.call_args.kwargs.get('ephemeral'))
        it.response.edit_message.assert_not_called()
        self.assertIsNone(autopost.row(self.d, self.rid)['channel'])


if __name__ == '__main__':
    unittest.main()
