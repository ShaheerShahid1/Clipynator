"""Hype edit placement: word classes, peaks, spacing and density, kept cues, sounds, ending line, stage directions,
resolve, the AI extras in smart.py and POST /hype/place."""
import json
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hype
import hype_sounds

ROOT = Path(__file__).resolve().parent.parent

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
    FFMPEG = subprocess.run(['ffmpeg', '-version'], capture_output=True).returncode == 0
except Exception:      # noqa: BLE001
    FFMPEG = False

GAP = 1.2 - 1e-6


def word(text, a, b):
    return {'start': a, 'end': b, 'text': text}


def exact_loud():
    loud = np.full(300, -30.)
    loud[50], loud[120], loud[200] = -6, -10, -12
    return loud


EXACT_WORDS = [word('haha', 8.0, 8.3), word('crash', 15.0, 15.4)]


def exact(**kw):
    args = dict(cuts=[25.0])
    args.update(kw)
    words = args.pop('words', EXACT_WORDS)
    return hype.place(words, exact_loud(), 30, 'medium', **args)


def dense(seconds=60, count=200, seed=7):
    rng = random.Random(seed)
    loud = np.array([-30. if (i // 3) % 2 == 0 else -6. for i in range(seconds * 10)])
    vocab = ['the', 'go', 'run', 'haha', 'crash', 'omg', 'love', 'bro', 'boom', 'what?!', 'nice', 'man', 'okay']
    words, t = [], .1
    step = seconds / count
    for _ in range(count):
        words.append(word(rng.choice(vocab), round(t, 2), round(t + step * .8, 2)))
        t += step
    return loud, words


def basics_lib():
    return [{'file': f'basic/{n}.wav', 'name': n, 'seconds': s, 'tags': [n], 'famous': False, 'pack': 'basic'}
            for n, s in hype_sounds.BASICS.items()]


class WordClass(unittest.TestCase):
    def test_word_class(self):
        self.assertEqual(hype.word_class('haha'), 'laugh')
        self.assertEqual(hype.word_class('LMAO'), 'laugh')
        self.assertEqual(hype.word_class('no', 'way'), 'shock')
        self.assertIsNone(hype.word_class('no', 'thanks'))
        self.assertEqual(hype.word_class('what?!'), 'shock')
        self.assertEqual(hype.word_class('WHAT'), 'impact')
        self.assertIsNone(hype.word_class('what'))
        self.assertEqual(hype.word_class('crash'), 'impact')
        self.assertEqual(hype.word_class('love'), 'wholesome')
        self.assertIsNone(hype.word_class('the'))
        self.assertEqual(hype.word_class('OMG'), 'shock')
        self.assertEqual(hype.word_class('oh', 'my'), 'shock')
        self.assertEqual(hype.word_class('Exploded!'), 'impact')

    def test_mood_and_end_line(self):
        self.assertEqual(hype.mood([word('haha', 1, 2), word('lol', 2, 3), word('omg', 3, 4)]), 'funny')
        self.assertEqual(hype.mood(['omg']), 'shock')
        self.assertEqual(hype.mood(['love']), 'wholesome')
        self.assertIsNone(hype.mood([]))
        self.assertEqual(hype.mood(['omg', 'love']), 'shock')        # ties: funny, shock, wholesome
        line = hype.end_line('funny', 's')
        self.assertEqual(line, hype.end_line('funny', 's'))
        self.assertIn((line['text'], line['emoji']), hype.END_LINES['funny'])
        self.assertIsNone(hype.end_line(None, 's'))
        for mood, lines in hype.END_LINES.items():
            self.assertEqual(len(lines), 3, mood)
            for text, emoji in lines:
                self.assertLessEqual(len(text), 30)
                self.assertEqual(text, text.upper())
                self.assertIn(emoji, hype.EMOJI)


class Place(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(hype.SPACING, {'light': 6.0, 'medium': 3.5, 'max': 2.5})
        self.assertEqual((hype.MIN_GAP, hype.LEAD), (1.2, .6))
        self.assertEqual(hype.SOUND_TAGS['end'], ('sting', 'ding'))
        self.assertEqual(hype.EMOJI_TAGS['😂'], ('laugh', 'pop'))

    def test_place_exact(self):
        out = exact()
        self.assertEqual([(c['kind'], c['at']) for c in out],
                         [('shake', 5.0), ('emoji', 8.0), ('zoom', 12.0), ('speed', 15.0), ('zoom', 20.0), ('flash', 25.0)])
        self.assertEqual({c['focus'] for c in out if c['kind'] == 'zoom'}, {'middle'})
        self.assertEqual(next(c for c in out if c['kind'] == 'flash')['color'], '#FFFFFF')
        self.assertEqual(next(c for c in out if c['kind'] == 'emoji')['emoji'], '😂')
        self.assertTrue(all(c['auto'] is True for c in out))
        self.assertTrue(all(c['sound'] is None for c in out))
        for c in out:
            self.assertEqual(c['dur'], hype.DUR[c['kind']])
            self.assertEqual(hype.cue(c), c)          # every placed cue is a valid cue as it stands

    def test_emoji_map(self):
        out = exact(emoji_map={'haha': '💀'})
        self.assertEqual(next(c for c in out if c['kind'] == 'emoji')['emoji'], '💀')

    def test_cam_focus(self):
        out = exact(cam=True, words=EXACT_WORDS + [word('the', 11.9, 12.3)])
        self.assertEqual(next(c for c in out if c['at'] == 12.0)['focus'], 'face')
        self.assertEqual(next(c for c in out if c['at'] == 20.0)['focus'], 'middle')

    def test_spacing_and_density(self):
        loud, words = dense()
        for level, goal in (('light', 9), ('medium', 16), ('max', 23)):
            with self.subTest(level=level):
                out = hype.place(words, loud, 60, level, seed='x')
                self.assertEqual(len(out), goal)
                ats = sorted(c['at'] for c in out)
                self.assertTrue(all(b - a >= GAP for a, b in zip(ats, ats[1:])))
                self.assertGreaterEqual(min(ats), .6)
                self.assertLessEqual(max(c['at'] + c['dur'] for c in out), 60 + 1e-9)
                self.assertLessEqual(sum(c['kind'] == 'shake' for c in out), 1)

    def test_flash_colours_rotate(self):
        out = hype.place([], np.full(300, -30.), 30, 'max', cuts=[3.0, 8.0, 13.0, 18.0])
        self.assertEqual([c['color'] for c in out if c['kind'] == 'flash'], ['#FFFFFF', '#FFE600', '#FF3B3B', '#FFFFFF'])

    def test_keep_counts(self):
        keep = [{'kind': 'emoji', 'at': 5.1, 'dur': .9, 'emoji': '😂', 'sound': None, 'auto': False}]
        out = exact(keep=keep)
        self.assertFalse([c for c in out if abs(c['at'] - 5.1) < hype.MIN_GAP])
        self.assertFalse([c for c in out if c['kind'] == 'shake'])
        self.assertLessEqual(len(out), 8 - 1)
        self.assertNotIn(keep[0], out)

    def test_target_reached_with_keep(self):
        loud, words = dense()
        keep = [{'kind': 'zoom', 'at': 10.0, 'dur': .87, 'sound': None, 'focus': 'middle', 'auto': False},
                {'kind': 'flash', 'at': 30.0, 'dur': .15, 'sound': None, 'color': '#FFFFFF', 'auto': False}]
        out = hype.place(words, loud, 60, 'medium', keep=keep)
        self.assertEqual(len(out), 16 - 2)
        for c in out:
            self.assertTrue(all(abs(c['at'] - k['at']) >= GAP for k in keep))

    def test_sounds_only_where_they_fit(self):
        """Plain whooshes and hits from the basic pack, with room between them; a meme only when its words are said there."""
        lib = basics_lib() + [{'file': 'meme/25-inception-horns.wav', 'name': 'horns', 'seconds': 2.0, 'tags': ['boom', 'sting'],
                               'famous': True, 'pack': 'meme'}]
        loud, words = dense()
        out = hype.place(words, loud, 60, 'max', lib=lib, famous=True, seed='a')
        self.assertFalse(any(c['sound'] == 'meme/25-inception-horns.wav' for c in out))       # never picked just by a loose tag
        sounded = [c for c in out if c['sound']]
        self.assertTrue(sounded and all(c['sound'].startswith('basic/') for c in sounded))
        self.assertTrue(any(c['sound'] is None for c in out))                                  # not every effect gets a sound
        for a, b in zip(sounded, sounded[1:]):
            self.assertGreaterEqual(b['at'] - a['at'], 1.5 - 1e-9)
        tagged = {c['kind']: c['sound'] for c in exact(lib=basics_lib())}
        self.assertEqual(tagged['shake'], 'basic/impact.wav')
        self.assertEqual(tagged['speed'], 'basic/swish.wav')
        self.assertEqual(tagged['emoji'], 'basic/pop.wav')

    def test_a_meme_when_its_words_are_said(self):
        lib = basics_lib() + [{'file': f, 'name': f, 'seconds': 1.0, 'tags': [], 'famous': fam, 'pack': 'meme'}
                              for f, fam in (('meme/09-gta-5-wasted.wav', True), ('meme/23-hey-what-happened.wav', False))]
        loud = np.full(300, -30.)
        loud[[50, 150]] = -6.
        words = [word('bro', 4.6, 4.9), word('wasted', 5.0, 5.5), word('wait', 14.7, 14.9), word('what', 15.0, 15.2), word('happened', 15.2, 15.6)]
        out = hype.place(words, loud, 30, 'medium', lib=lib, famous=True, seed='m')
        sounds = {c['sound'] for c in out}
        self.assertIn('meme/09-gta-5-wasted.wav', sounds)
        self.assertIn('meme/23-hey-what-happened.wav', sounds)
        meme = next(c for c in out if c['sound'] == 'meme/09-gta-5-wasted.wav')
        self.assertEqual(meme['vol'], hype.MEME_VOL)
        self.assertEqual(hype.cue(meme)['vol'], hype.MEME_VOL)                                 # the export accepts it
        off = hype.place(words, loud, 30, 'medium', lib=lib, famous=False, seed='m')
        self.assertNotIn('meme/09-gta-5-wasted.wav', {c['sound'] for c in off})              # a famous one needs "famous" on
        self.assertIn('meme/23-hey-what-happened.wav', {c['sound'] for c in off})
        self.assertIsNone(hype.meme_for('we just drove away', True, {'meme/09-gta-5-wasted.wav'}))
        self.assertEqual(hype.meme_for('OH MY GOD bro', True, {'meme/12-oh-my-god-ninja.wav'}), 'meme/12-oh-my-god-ninja.wav')
        self.assertIsNone(hype.meme_for('oh my god', True, {'meme/12-oh-my-god-ninja.wav'}, used={'meme/12-oh-my-god-ninja.wav'}))

    def test_speed(self):
        rng = np.random.default_rng(3)
        loud = rng.normal(-30, 8, 1800)
        vocab = ['the', 'haha', 'crash', 'omg', 'love', 'no', 'way', 'what?!', 'run', 'bro', 'go']
        words = []
        for i in range(600):
            a = round(i * .3, 2)
            words.append(word(vocab[int(rng.integers(len(vocab)))], a, a + .25))
        lib = [{'file': f'p/{i}.wav', 'name': str(i), 'seconds': 1.0, 'tags': [['boom', 'impact', 'whoosh', 'laugh', 'pop', 'ding',
                                                                                     'shock', 'sting'][i % 8]], 'famous': i % 4 == 0,
                'pack': 'p'} for i in range(40)]
        best = 9.0
        for _ in range(3):
            t = time.perf_counter()
            out = hype.place(words, loud, 180, 'max', lib=lib, famous=True, seed='z', chat=[30.0, 90.0])
            best = min(best, time.perf_counter() - t)
        self.assertEqual(len(out), hype.MAX_CUES)          # 180 s at Max would be 71: capped, so the cues stay valid
        self.assertEqual(len(hype.settings({'hype': True, 'hype_cues': out})['hype_cues']), hype.MAX_CUES)
        print(f'\nplace() on a 180 s clip: {best * 1000:.1f} ms', file=sys.stderr)
        self.assertLess(best, .5)


class Stage(unittest.TestCase):
    def test_stage_times(self):
        words = [word('one', .2, 10.0), word('two', 13.0, 19.9)]
        self.assertEqual(hype.stage_times(['STARTS RECORDING'], words, np.full(200, -30.), 20),
                         [{'at': 10.15, 'dur': 2.0, 'text': 'STARTS RECORDING'}])
        close = [word('a', .1, 5.0), word('b', 5.5, 10.0), word('c', 10.8, 19.9)]
        self.assertEqual(hype.stage_times(['X'], close, np.full(200, -30.), 20), [])
        self.assertEqual(hype.stage_times([], words, np.full(200, -30.), 20), [])

    def test_stage_loudest_gaps_in_time_order(self):
        words = [word('a', .2, 3.0), word('b', 5.0, 8.0), word('c', 9.5, 12.0), word('d', 15.0, 19.9)]
        loud = np.full(200, -40.)
        loud[30:50] = -10        # 3.0-5.0 loud
        loud[120:150] = -15      # 12.0-15.0 second
        got = hype.stage_times(['FIRST', 'SECOND'], words, loud, 20)
        self.assertEqual([(g['at'], g['text']) for g in got], [(3.15, 'FIRST'), (12.15, 'SECOND')])
        self.assertEqual(got[0]['dur'], 1.7)


class Resolve(unittest.TestCase):
    def hs(self, **kw):
        return hype.settings({'hype': True, **kw})

    def test_resolve(self):
        loud = exact_loud()
        got = hype.resolve(self.hs(), EXACT_WORDS, loud, 30, cuts=[25.0], seed='s')
        self.assertEqual(set(got), {'hype_cues', 'hype_end', 'hype_stage', 'hype_span'})
        self.assertEqual(got['hype_span'], 30.0)
        self.assertEqual([c['at'] for c in got['hype_cues']], [5.0, 8.0, 12.0, 15.0, 20.0, 25.0])
        self.assertIn((got['hype_end']['text'], got['hype_end']['emoji']), hype.END_LINES['funny'])
        self.assertEqual(got['hype_stage'], [])

        given = [{'kind': 'zoom', 'at': 5.0, 'auto': True}]
        same = hype.resolve(self.hs(hype_cues=given, hype_span=30.0), EXACT_WORDS, loud, 30, cuts=[25.0], seed='s')
        self.assertEqual(same['hype_cues'], self.hs(hype_cues=given)['hype_cues'])

        mixed = [{'kind': 'zoom', 'at': 4.0}, {'kind': 'flash', 'at': 9.0, 'auto': True}, {'kind': 'shake', 'at': 31.0}]
        again = hype.resolve(self.hs(hype_cues=mixed), EXACT_WORDS, loud, 30, cuts=[25.0], seed='s')
        ats = [c['at'] for c in again['hype_cues']]
        self.assertIn(4.0, ats)
        self.assertNotIn(31.0, ats)
        self.assertNotIn(9.0, ats)
        manual = [c for c in again['hype_cues'] if not c['auto']]
        self.assertEqual([c['at'] for c in manual], [4.0])
        self.assertTrue([c for c in again['hype_cues'] if c['auto']])
        self.assertEqual(ats, sorted(ats))

        kept_off = hype.resolve(self.hs(hype_end={'text': ''}), EXACT_WORDS, loud, 30, seed='s')
        self.assertEqual(kept_off['hype_end'], {'text': '', 'emoji': ''})
        nothing = hype.resolve(self.hs(), [word('the', 1, 2)], loud, 30, seed='s')
        self.assertIsNone(nothing['hype_end'])

    def test_resolve_span_mismatch_replaces(self):
        given = [{'kind': 'zoom', 'at': 5.0, 'auto': True}]
        got = hype.resolve(self.hs(hype_cues=given, hype_span=40.0), EXACT_WORDS, exact_loud(), 30, cuts=[25.0], seed='s')
        self.assertEqual(len(got['hype_cues']), 6)

    def test_resolve_ai_inputs(self):
        hs = self.hs(hype_ai={'emoji': {'haha': '🔥'}, 'stage': ['STARTS RECORDING'], 'chat': []})
        words = [word('haha', 8.0, 8.3), word('two', 13.0, 19.9)]
        got = hype.resolve(hs, words, exact_loud(), 30, seed='s')
        self.assertEqual(next(c for c in got['hype_cues'] if c['kind'] == 'emoji')['emoji'], '🔥')
        self.assertEqual([s['text'] for s in got['hype_stage']], ['STARTS RECORDING'])
        self.assertEqual(hype.settings({'hype': True, 'hype_stage': got['hype_stage']})['hype_stage'], got['hype_stage'])

    def test_card_on(self):
        self.assertTrue(hype.card_on({'hype_end': {'text': 'HE WAS NOT READY', 'emoji': '😂'}}, {}))
        self.assertFalse(hype.card_on({'hype_end': {'text': 'HE WAS NOT READY', 'emoji': '😂'}}, {'loop_end': True}))
        self.assertFalse(hype.card_on({'hype_end': {'text': '', 'emoji': ''}}, {}))
        self.assertFalse(hype.card_on({'hype_end': {'text': '   ', 'emoji': ''}}, {}))
        self.assertFalse(hype.card_on({'hype_end': None}, {}))

    def test_helpers(self):
        self.assertEqual(hype.seed({'id': 'abc', 'start': 3}), 'abc:3.00')
        self.assertEqual(hype.seed({}), ':0.00')
        self.assertEqual(hype.piece_cuts({'segments': [{'start': 0, 'end': 5}, {'start': 10, 'end': 14}, {'start': 20, 'end': 30}]}),
                         [5.0, 9.0])
        self.assertEqual(hype.piece_cuts({}), [])
        self.assertEqual(hype.piece_cuts({'segments': [{'start': 0, 'end': 5}]}), [])
        body = {'words': [word('a', 0, 1), word('b', 2, 1), {'start': 'x'}, word('c', 5, 6.05), word('d', 5, 7), word('e', -1, 1)]}
        self.assertEqual([w['text'] for w in hype.words_from(body, 6)], ['a', 'c'])
        self.assertEqual(hype.words_from({}, 6), [])


class AiExtras(unittest.TestCase):
    ANSWER = json.dumps({'score': 8, 'kind': 'humour', 'title': 'Granny runs', 'hook': 'Granny runs', 'evidence': 'granny runs',
                         'emoji': [{'word': 'granny', 'emoji': '😂'}, {'word': 'notsaid', 'emoji': '😂'}],
                         'ending': {'text': 'speed made his day', 'emoji': '🥹'}, 'stage': ['*STARTS RECORDING*']})

    def test_ai_extras(self):
        import smart
        self.assertTrue(smart.HYPE_ASK.startswith('HYPE EDIT:'))
        with patch.object(smart.llm, 'complete', return_value=self.ANSWER) as complete:
            got = smart._judge('m', '[CLIP] granny runs', hype=True)
            payload = complete.call_args[0][1]
            self.assertIn('HYPE EDIT:', payload['prompt'])
            self.assertEqual(payload['options']['num_predict'], 560)
            self.assertEqual(got['hype_ai'], {'emoji': {'granny': '😂'}, 'stage': ['STARTS RECORDING']})
            self.assertEqual(got['hype_end'], {'text': 'SPEED MADE HIS DAY', 'emoji': '🥹'})

            plain = smart._judge('m', '[CLIP] granny runs')
            payload = complete.call_args[0][1]
            self.assertNotIn('HYPE EDIT:', payload['prompt'])
            self.assertEqual(payload['options']['num_predict'], 420)
            self.assertFalse([k for k in plain if k.startswith('hype_')])

            self.assertIsInstance(smart._heading('m', 'granny runs'), str)
            self.assertNotIn('HYPE EDIT:', complete.call_args[0][1]['prompt'])
            full = smart._heading_full('m', 'granny runs', True)
            self.assertIn('HYPE EDIT:', complete.call_args[0][1]['prompt'])
            self.assertIsInstance(full['hook'], str)
            self.assertEqual(full['hype_end'], {'text': 'SPEED MADE HIS DAY', 'emoji': '🥹'})

    def test_extras_drop_bad_parts(self):
        import smart
        got = smart.hype_extras({'emoji': 'x', 'ending': {'text': 'ok', 'emoji': '🍕'}, 'stage': 'nope'}, 'granny runs')
        self.assertEqual(got, {'hype_ai': {'emoji': {}, 'stage': []}})
        got = smart.hype_extras({'emoji': [{'word': 'runs', 'emoji': '🔥'}] * 9 + [{'word': 'granny', 'emoji': '💀'}],
                                 'ending': {'text': '', 'emoji': '😂'}}, 'granny runs')
        self.assertEqual(got, {'hype_ai': {'emoji': {'runs': '🔥', 'granny': '💀'}, 'stage': []}})
        many = smart.hype_extras({'emoji': [{'word': w, 'emoji': '🔥'} for w in 'a b c d e f'.split()]}, 'a b c d e f')
        self.assertEqual(list(many['hype_ai']['emoji']), ['a', 'b', 'c', 'd'])
        self.assertEqual(smart.hype_extras(None, 'x'), {'hype_ai': {'emoji': {}, 'stage': []}})


class Wiring(unittest.TestCase):
    def test_wiring_present(self):
        text = (ROOT / 'app.py').read_text(encoding='utf-8')
        for needle in ('hype=b.get(\'hype\') is True', '_heading_full(', 'sess.before-3.0', 'hype.attach(app,DATA)'):
            self.assertIn(needle, text)
        self.assertEqual(text.count("hype=b.get('hype') is True"), 2)      # both find( calls in make

    def test_find_passes_hype(self):
        import inspect
        import smart
        self.assertIn('hype', inspect.signature(smart.find).parameters)
        self.assertIs(inspect.signature(smart.find).parameters['hype'].default, False)


@unittest.skipUnless(FFMPEG, 'ffmpeg not available')
class Endpoint(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)

    def test_read_loudness(self):
        src = self.d / 'tone.mp4'
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x240:r=30:d=4', '-f', 'lavfi',
                        '-i', 'sine=f=440:d=4', '-af', 'volume=enable=\'between(t,2,4)\':volume=0', '-shortest', str(src)], check=True)
        loud = hype.read_loudness(src, 0, 4)
        self.assertEqual((loud.dtype, len(loud)), (np.float32, 40))
        self.assertGreater(float(loud[5:15].mean()), -30)
        self.assertLessEqual(float(loud[25:35].max()), -80)
        self.assertEqual(len(hype.read_loudness(src, 1, 2.05)), 21)
        missing = hype.read_loudness(self.d / 'none.mp4', 0, 3)
        self.assertEqual(len(missing), 30)
        self.assertTrue((missing == -90).all())

    def test_place_endpoint(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x240:r=30:d=6', '-f', 'lavfi',
                        '-i', 'sine=f=220:d=6', '-shortest', '-pix_fmt', 'yuv420p', str(self.d / 'src.mp4')], check=True)
        words = [word('haha', 1.0, 1.3), word('crash', 3.0, 3.4), word('love', 4.5, 4.8)]
        record = {'source': 'src', 'settings': {'id': 'src', 'start': 0, 'end': 6, 'layout': 'blur', 'words': words},
                  'result': {'status': 'done'}}
        (self.d / 'c.json').write_text(json.dumps(record), encoding='utf-8')
        app = FastAPI()
        hype.attach(app, self.d)
        client = TestClient(app)
        res = client.post('/hype/place', json={'file': 'c', 'hype_level': 'max', 'hype_famous': False, 'keep': []})
        self.assertEqual(res.status_code, 200, res.text)
        got = res.json()
        self.assertTrue(got['hype_cues'])
        self.assertTrue(all(c['at'] < 6 for c in got['hype_cues']))
        self.assertTrue(all(c['at'] + c['dur'] <= 6 + 1e-9 for c in got['hype_cues']))
        self.assertTrue(all(c['sound'] and c['sound'].startswith('basic/') for c in got['hype_cues']))
        self.assertEqual(got['hype_span'], 6.0)
        keep = [{'kind': 'zoom', 'at': 2.0, 'auto': False}]
        kept = client.post('/hype/place', json={'file': 'c', 'hype_level': 'max', 'hype_famous': False, 'keep': keep}).json()
        self.assertIn(2.0, [c['at'] for c in kept['hype_cues'] if not c['auto']])
        self.assertEqual(client.post('/hype/place', json={'file': 'nope', 'keep': []}).status_code, 404)
        self.assertEqual(client.post('/hype/place', json={'file': 'c', 'hype_level': 'huge'}).status_code, 400)
        self.assertEqual(client.post('/hype/place', json={'file': 'c', 'keep': [{'kind': 'boom', 'at': 1}]}).status_code, 400)


class Music(unittest.TestCase):
    def test_music_for_clip_uses_mood(self):
        seen = []
        with patch.object(hype_sounds, 'music_for', lambda data, choice, seed, mood=None: seen.append((choice, seed, mood))):
            hype.music_for_clip(Path('.'), {'hype_music': 'auto'}, [word('haha', 1, 2)], 's')
        self.assertEqual(seen, [('auto', 's', 'funny')])


class Variety(unittest.TestCase):
    def test_runs_of_zooms_take_turns(self):
        got = hype.vary([(1, 'zoom', {'focus': 'face'}), (3, 'zoom', {'focus': 'face'}), (5, 'zoom', {'focus': 'middle'}),
                         (7, 'zoom', {'focus': 'face'}), (9, 'emoji', {'emoji': '😂'}), (11, 'zoom', {'focus': 'face'}),
                         (13, 'zoom', {'focus': 'face'})])
        self.assertEqual([k for _, k, _ in got], ['zoom', 'speed', 'zoom', 'shake', 'emoji', 'zoom', 'speed'])
        self.assertEqual(got[1][2], {})                     # speed lines have no focus
        self.assertEqual(got[2][2], {'focus': 'middle'})

    def test_place_breaks_up_zooms_and_never_repeats_a_sound(self):
        loud = np.full(300, -30.)
        for i in (20, 45, 70, 95, 120, 145, 170, 195, 220, 245):
            loud[i] = -8.
        out = hype.place([], loud, 30, 'max', lib=basics_lib(), seed='v')
        kinds = [c['kind'] for c in out]
        self.assertIn('speed', kinds)
        self.assertFalse(any(a == b == 'zoom' for a, b in zip(kinds, kinds[1:])), kinds)
        sounds = [c['sound'] for c in out]
        self.assertTrue(all(a != b for a, b in zip(sounds, sounds[1:])), sounds)


if __name__ == '__main__':
    unittest.main()
