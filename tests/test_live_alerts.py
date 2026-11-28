"""Creator watcher -> Discord #live-alerts events: one 'live' per stream, 'ended' only after two offline checks in a row,
'recording' when auto-clip starts, and the Discord button switches auto-clip on."""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi import FastAPI
import creators


class Session:
    def __init__(self, cid):
        self.creator, self.id, self.state = cid, 's1', {'status': 'recording'}


class Watcher(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / 'creators.store').write_text(json.dumps([{'id': 'k1', 'platform': 'twitch', 'ref': 'acie', 'name': 'acie',
                                                             'url': 'https://twitch.tv/acie', 'auto': False}]), encoding='utf-8')
        self.live, self.events, self.on = {}, [], [True]
        def start_live(target, opts, cid):
            self.live['s1'] = Session(cid); return 's1'
        app = FastAPI()
        with mock.patch.object(creators.threading, 'Thread'):          # no background watcher in tests
            creators.attach(app, self.d, self.live, start_live)
        self.check = {r.path: r.endpoint for r in app.routes}['/creators/{cid}/check']
        p1 = mock.patch.object(creators, 'live_target', side_effect=lambda c: ('twitch', 'acie', c['url']) if self.on[0] else None)
        p2 = mock.patch('discord_bot.live_event', side_effect=lambda data, ev, c, meta: self.events.append(ev))
        p1.start(); p2.start(); self.addCleanup(p1.stop); self.addCleanup(p2.stop)

    def test_one_alert_per_stream_and_no_end_on_a_single_failed_check(self):
        self.check('k1'); self.check('k1')
        self.assertEqual(self.events, ['live'])
        self.on[0] = False
        self.check('k1')
        self.assertEqual(self.events, ['live'])                 # one failed check: still live
        self.check('k1')
        self.assertEqual(self.events, ['live', 'ended'])

    def test_discord_button_turns_auto_clip_on_and_starts_recording(self):
        self.check('k1')
        self.assertEqual(creators.API['enable_auto']('k1'), 'recording')
        self.assertTrue(creators.read_store(self.d)[0]['auto'])
        self.assertEqual(self.events, ['live', 'recording'])

    def test_going_live_with_auto_on_sends_one_update(self):
        rows = creators.read_store(self.d); rows[0]['auto'] = True
        (self.d / 'creators.store').write_text(json.dumps(rows), encoding='utf-8')
        self.check('k1')
        self.assertEqual(self.events, ['live'])                 # the live alert already shows "recording"
        self.assertIn('s1', self.live)

    def test_stopping_by_hand_while_live_updates_the_alert(self):
        self.check('k1'); creators.API['enable_auto']('k1')
        self.live['s1'].state['status'] = 'stopped'
        self.check('k1')
        self.assertEqual(self.events[-1], 'stopped')


class DiscordMessage(unittest.TestCase):
    """The #live-alerts message: posted once, then edited in place (live -> recording -> ended)."""
    def test_one_message_updated_in_place(self):
        import asyncio, discord_bot
        d = Path(tempfile.mkdtemp())
        sent = []
        class Msg:
            def __init__(self): self.id, self.edits = 99, []
            async def edit(self, embed=None, view=None): self.edits.append((embed.title, [getattr(i, 'label', None) for i in view.children]))
        msg = Msg()
        class Channel:
            async def send(self, embed=None, view=None):
                sent.append((embed.title, [getattr(i, 'label', None) for i in view.children])); return msg
            async def fetch_message(self, mid): return msg
        class Client:
            def get_channel(self, cid): return Channel()
        creator = {'id': 'k1', 'name': 'acie', 'display_name': 'Acie', 'url': 'https://twitch.tv/acie', 'auto': False, 'platform': 'twitch', 'ref': 'acie'}
        with mock.patch.object(discord_bot, '_data', str(d)), mock.patch.object(discord_bot, '_live_id', 1),                 mock.patch.object(discord_bot, '_client', Client()), mock.patch.object(discord_bot, 'API_session', return_value=False):
            run = lambda ev, c: asyncio.run(discord_bot._live_event(ev, c, {'title': 'GTA RP', 'game': 'GTA V'}))
            run('live', creator)
            run('live', creator)                                   # the app restarted mid-stream: no second message
            run('recording', dict(creator, auto=True))
            run('ended', dict(creator, auto=True))
        self.assertEqual(sent, [('🔴 Acie is live', ['Start auto-clipping', 'Watch stream'])])
        self.assertEqual([e[0] for e in msg.edits], ['🔴 Acie is live', '🔴 Acie is live', '⚫ Acie ended the stream'])
        self.assertEqual(msg.edits[1][1], ['Watch stream'])          # recording: no Start button any more
        self.assertEqual(msg.edits[2][1], [])                        # ended: no buttons


if __name__ == '__main__':
    unittest.main()
