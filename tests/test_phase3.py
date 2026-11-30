"""Phase 3: Claude through the subscription (claude_cli), Claude's per-channel plan (editor_pass), overnight clipping (overnight)."""
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import claude_cli  # noqa: E402
import editor_pass  # noqa: E402
import overnight  # noqa: E402


def words_for(n_lines, per=4, step=.5, gap=.8):
    """n_lines sentences of `per` words each; every sentence ends with a full stop."""
    out, t = [], 0.0
    for i in range(n_lines):
        for k in range(per):
            text = f'w{i}_{k}' + ('.' if k == per - 1 else '')
            out.append({'start': round(t, 3), 'end': round(t + step - .05, 3), 'text': text})
            t += step
        t += gap
    return out


class Run:
    def __init__(self, stdout='', stderr='', returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


class ClaudeCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name
        self._binary = claude_cli.binary
        claude_cli.binary = lambda: 'claude.exe'

    def tearDown(self):
        claude_cli.binary = self._binary
        self.tmp.cleanup()

    def on(self, **kw):
        claude_cli.save_settings(self.data, {'enabled': True, **kw})

    def test_off_by_default(self):
        self.assertFalse(claude_cli.settings(self.data)['enabled'])
        ok, why = claude_cli.can_run(self.data)
        self.assertFalse(ok)
        self.assertIn('switched off', why)
        with self.assertRaises(claude_cli.ClaudeError):
            claude_cli.ask(self.data, 'p', {}, 's', runner=lambda *a, **k: self.fail('must not run'))

    def test_clean_bounds(self):
        s = claude_cli.clean({'model': 'gpt', 'effort': 'max', 'daily_cap': 999, 'night_from': -4})
        self.assertEqual((s['model'], s['effort'], s['daily_cap'], s['night_from']), ('sonnet', 'medium', 50, 0))

    def test_structured_answer_and_call_counted(self):
        self.on()
        seen = {}

        def runner(cmd, **kw):
            seen['cmd'], seen['input'] = cmd, kw.get('input')
            return Run(json.dumps({'is_error': False, 'result': '', 'structured_output': {'ok': True, 'note': 'hi'}}))
        got = claude_cli.ask(self.data, 'the prompt', {'type': 'object'}, 'sys', runner=runner)
        self.assertEqual(got, {'ok': True, 'note': 'hi'})
        self.assertEqual(seen['input'], 'the prompt')
        cmd = seen['cmd']
        self.assertIn('-p', cmd)
        self.assertEqual(cmd[cmd.index('--tools') + 1], '')
        self.assertIn('--no-session-persistence', cmd)
        self.assertEqual(cmd[cmd.index('--model') + 1], 'sonnet')
        self.assertEqual(claude_cli.usage(self.data)['calls_today'], 1)

    def test_result_text_json_fallback(self):
        self.on()
        got = claude_cli.ask(self.data, 'p', {}, 's', runner=lambda *a, **k: Run(json.dumps({'result': '{"clips": []}'})))
        self.assertEqual(got, {'clips': []})

    def test_limit_pauses_calls(self):
        self.on()
        with self.assertRaises(claude_cli.LimitReached):
            claude_cli.ask(self.data, 'p', {}, 's', runner=lambda *a, **k: Run(
                json.dumps({'is_error': True, 'result': "You've hit your usage limit · resets 5pm"}), returncode=1))
        self.assertGreater(claude_cli.usage(self.data)['limited_until'], time.time())
        ok, why = claude_cli.can_run(self.data)
        self.assertFalse(ok)
        self.assertIn('limit', why)

    def test_daily_cap(self):
        self.on(daily_cap=1)
        claude_cli.ask(self.data, 'p', {}, 's', runner=lambda *a, **k: Run(json.dumps({'structured_output': {'a': 1}})))
        ok, why = claude_cli.can_run(self.data)
        self.assertFalse(ok)
        self.assertIn('used up', why)

    def test_not_signed_in(self):
        self.on()
        with self.assertRaises(claude_cli.ClaudeError) as e:
            claude_cli.ask(self.data, 'p', {}, 's', runner=lambda *a, **k: Run('', 'Invalid API key · Please run /login', 1))
        self.assertIn('claude auth login', str(e.exception))

    def test_no_structure(self):
        self.on()
        with self.assertRaises(claude_cli.ClaudeError):
            claude_cli.ask(self.data, 'p', {}, 's', runner=lambda *a, **k: Run(json.dumps({'result': 'just words'})))

    def test_night_window(self):
        s = {**claude_cli.DEFAULTS, 'night_from': 1, 'night_to': 8}
        at = lambda h: time.mktime((2026, 12, 1, h, 30, 0, 0, 0, -1))
        self.assertTrue(claude_cli.in_night(s, at(3)))
        self.assertFalse(claude_cli.in_night(s, at(12)))
        wrap = {**s, 'night_from': 23, 'night_to': 6}
        self.assertTrue(claude_cli.in_night(wrap, at(23)))
        self.assertTrue(claude_cli.in_night(wrap, at(2)))
        self.assertFalse(claude_cli.in_night(wrap, at(14)))
        self.on(night_only=True, night_from=1, night_to=8)
        self.assertFalse(claude_cli.can_run(self.data, at(12))[0])
        self.assertTrue(claude_cli.can_run(self.data, at(3))[0])


class EditorPassTest(unittest.TestCase):
    CH = [{'id': 'A', 'name': 'Chan A', 'brief': 'funny fails'}, {'id': 'B', 'name': 'Chan B'}]

    def setUp(self):
        import story
        self.words = words_for(40)
        self.lines = story.lines_of(self.words)
        self.shown = list(range(len(self.lines)))

    def test_lines_are_sentences(self):
        self.assertEqual(len(self.lines), 40)

    def test_clips_from_rules(self):
        ans = {'clips': [
            {'channel': 'A', 'from': 1, 'to': 6, 'title': '**Big** fail', 'hook': 'Why?', 'description': 'd', 'hashtags': ['#Fun', 'Game Play']},
            {'channel': 'A', 'from': 2, 'to': 6, 'title': 'dup', 'hook': '', 'description': '', 'hashtags': []},     # same moment
            {'channel': 'B', 'from': 10, 'to': 15, 'title': 'b', 'hook': '', 'description': '', 'hashtags': []},
            {'channel': 'B', 'from': 20, 'to': 20, 'title': 'short', 'hook': '', 'description': '', 'hashtags': []},  # too short
            {'channel': 'Z', 'from': 30, 'to': 36, 'title': 'unknown', 'hook': '', 'description': '', 'hashtags': []},
            {'channel': 'A', 'from': 25, 'to': 30, 'title': 'a2', 'hook': '', 'description': '', 'hashtags': []},     # over per
        ]}
        got = editor_pass.clips_from(ans, self.lines, self.shown, self.CH, per=1, lo=10, hi=60)
        self.assertEqual([c['channel'] for c in got], ['A', 'B'])
        self.assertEqual(got[0]['title'], 'Big fail')
        self.assertEqual(got[0]['hashtags'], ['fun', 'gameplay'])
        self.assertEqual(got[0]['start'], round(self.lines[0]['cut_start'], 3))
        self.assertEqual(got[0]['end'], round(self.lines[5]['cut_end'], 3))

    def test_long_clip_trimmed(self):
        ans = {'clips': [{'channel': 'A', 'from': 1, 'to': 40, 'title': 't', 'hook': '', 'description': '', 'hashtags': []}]}
        got = editor_pass.clips_from(ans, self.lines, self.shown, self.CH, per=2, lo=10, hi=30)
        self.assertEqual(len(got), 1)
        self.assertLessEqual(got[0]['end'] - got[0]['start'], 30)

    def test_entry_words_relative(self):
        clip = editor_pass.clips_from({'clips': [{'channel': 'B', 'from': 3, 'to': 8, 'title': 't', 'hook': 'h', 'description': 'd',
                                                  'hashtags': []}]}, self.lines, self.shown, self.CH, per=1, lo=10, hi=60)[0]
        e = editor_pass.entry(clip, self.words)
        self.assertEqual(e['channel'], 'B')
        self.assertTrue(e['words'])
        self.assertGreaterEqual(e['words'][0]['start'], 0)
        self.assertLessEqual(e['words'][-1]['end'], e['end'] - e['start'] + 1e-6)

    def test_plan_one_call_prompt_and_result(self):
        calls = []

        def ask(data, prompt, schema, system):
            calls.append((prompt, schema))
            return {'clips': [{'channel': 'A', 'from': 1, 'to': 6, 'title': 't', 'hook': 'h', 'description': 'd', 'hashtags': []}],
                    'stories': []}
        clips, stories = editor_pass.plan('x', self.words, [], self.CH, 2, 1, title='My stream', game='Chess', lo=10, hi=60, ask=ask)
        self.assertEqual(len(calls), 1)
        prompt, schema = calls[0]
        self.assertIn('id A: Chan A', prompt)
        self.assertIn('brief: funny fails', prompt)
        self.assertIn('STORY CLIP', prompt)
        self.assertIn('stories', schema['properties'])
        self.assertEqual(len(clips), 1)
        self.assertEqual(clips[0]['channel_name'], 'Chan A')
        self.assertEqual(stories, [])

    def test_plan_nothing_usable_raises(self):
        with self.assertRaises(claude_cli.ClaudeError):
            editor_pass.plan('x', self.words, [], self.CH, 2, 0, ask=lambda *a: {'clips': []})
        with self.assertRaises(claude_cli.ClaudeError):
            editor_pass.plan('x', words_for(3), [], self.CH, 2, 0, ask=lambda *a: self.fail('must not ask'))


class OvernightTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name
        self.saved = {k: sys.modules.get(k) for k in ('creators', 'creator_content')}

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        self.tmp.cleanup()

    def test_off_by_default_and_clean(self):
        self.assertFalse(overnight.settings(self.data)['enabled'])
        s = overnight.clean({'count': 0, 'stories': 0, 'hour': 40, 'creators': ['ok1', '../bad', 5]})
        self.assertEqual((s['stories'], s['hour'], s['creators']), (1, 23, ['ok1']))

    def test_pick(self):
        now = 1_000_000.0
        items = [{'id': 'live', 'url': 'u0', 'live': True, 'published': now},
                 {'id': 'v1', 'url': 'u1', 'published': now - 3600},
                 {'id': 'v2', 'url': 'u2', 'published': now - 7200}]
        self.assertEqual(overnight.pick(items, set(), 48, now)['id'], 'v1')
        self.assertEqual(overnight.pick(items, {'v1'}, 48, now)['id'], 'v2')
        self.assertIsNone(overnight.pick(items, {'v1'}, 1.5, now))
        self.assertIsNone(overnight.pick([{'id': 'a', 'url': 'x'}, {'id': 'b', 'url': 'y'}], {'a'}, 48, now))

    def test_payload(self):
        s = overnight.clean({'count': 4, 'stories': 1, 'hype': True})
        body = overnight.payload(s, {'id': 'c1', 'opts': {'layout': 'split', 'count': 9}}, {'url': 'U'})
        self.assertEqual((body['url'], body['count'], body['stories'], body['layout'], body['hype']), ('U', 4, 1, 'split', True))
        self.assertTrue(body['features']['claude_plan'] and body['features']['smart_pipeline'])

    def test_check_queues_once(self):
        now = time.time()
        sys.modules['creators'] = types.SimpleNamespace(read_store=lambda d: [{'id': 'c1', 'name': 'Sheri'}, {'id': 'c2', 'name': 'Off'}])
        sys.modules['creator_content'] = types.SimpleNamespace(
            tabs_for=lambda c: [{'key': 'clips'}, {'key': 'tw_vods'}],
            content=lambda c, key, refresh=False: {'items': [{'id': 'v9', 'url': 'https://twitch.tv/videos/9', 'title': 'T', 'published': now - 60}]})
        q = []
        enqueue = lambda kind, body, when: q.append((kind, body))
        self.assertEqual(overnight.check(self.data, enqueue, now), [])          # off: nothing
        overnight.save_settings(self.data, {'enabled': True, 'creators': ['c1']})
        got = overnight.check(self.data, enqueue, now)
        self.assertEqual([g['creator'] for g in got], ['Sheri'])
        self.assertEqual(q[0][0], 'make')
        self.assertEqual(q[0][1]['creator'], 'c1')
        self.assertEqual(overnight.check(self.data, enqueue, now), [])          # already done
        self.assertEqual(len(q), 1)

    def test_due(self):
        s = overnight.clean({'enabled': True, 'hour': 3})
        at3 = time.mktime((2026, 12, 1, 3, 10, 0, 0, 0, -1))
        self.assertTrue(overnight.due(s, '', at3))
        self.assertFalse(overnight.due(s, '2026-12-01', at3))
        self.assertFalse(overnight.due(s, '', at3 + 3 * 3600))


class WiringTest(unittest.TestCase):
    def test_app_and_ui(self):
        app = (ROOT / 'app.py').read_text(encoding='utf-8')
        self.assertIn("flags.get('claude_plan') is True", app)
        self.assertIn('stories_n and not claude_planned', app)
        self.assertIn('claude_cli.attach(app,DATA)', app)
        self.assertIn('overnight.attach(app,DATA)', app)
        self.assertEqual(app.count("channel=c.get('channel') or None"), 2)
        import modes
        self.assertIn('claude_plan', [t[0] for t in modes.CATALOG])
        js = (ROOT / 'modes.js').read_text(encoding='utf-8')
        for needle in ("['claude', ", "['night', ", 'function claudePane', 'function nightPane', "'/claude/test'", "'/overnight/run'"):
            self.assertIn(needle, js)


if __name__ == '__main__':
    unittest.main()
