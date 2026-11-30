"""Smart pipeline (beta), off by default: moments read together, the next clip prepared while one exports. With the switch
off, every path is the one that was there before."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import modes  # noqa: E402
import smart  # noqa: E402
import smartpass  # noqa: E402
import story  # noqa: E402

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
except Exception:      # noqa: BLE001
    pass
FFMPEG = bool(shutil.which('ffmpeg'))


def answer(n, **extra):
    return {'n': n, 'score': 7, 'kind': 'humour', 'title': f'Title {n}', 'hook': 'He jumped off the roof?!', 'evidence': 'jumped off the roof',
            'parts': {'hook': 7, 'engagement': 7, 'value': 6, 'shareability': 7}, 'highlight_words': ['roof'], 'hashtags': ['gta6'],
            'description': 'A jump.', **extra}


class Switch(unittest.TestCase):
    def test_off_in_every_mode(self):
        for mode in modes.MODES:
            self.assertFalse(modes.resolve(mode)['smart_pipeline'], mode)
        self.assertTrue(modes.resolve('fast', {'smart_pipeline': True})['smart_pipeline'])
        self.assertIn('smart_pipeline', [f['key'] for f in modes.catalog()['features']])

    def test_make_clips_passes_it_and_the_old_wait_stays(self):
        src = (ROOT / 'app.py').read_text(encoding='utf-8')
        self.assertNotIn('batch=flags', src)                                   # moments are still read one by one (combined reading held back)
        self.assertIn("     while state.get(ej,{}).get('status')=='running':time.sleep(.7)\n", src.replace('\r\n', '\n'))   # the classic wait


class JudgeAll(unittest.TestCase):
    TEXTS = ['he jumped off the roof into the pool', 'he jumped off the roof again bro', 'chat look', 'he jumped off the roof',
             'what a jump off the roof', 'one more jumped off the roof', 'jumped off the roof seven']

    def test_one_request_per_chunk(self):
        def complete(model, payload):
            k = payload['prompt'].count('CANDIDATE ')
            return json.dumps({'clips': [answer(n) for n in range(1, k + 1)]})
        with mock.patch('llm.complete', side_effect=complete) as call:
            got = smartpass.judge_all('m', self.TEXTS)
        self.assertEqual(call.call_count, 2)                                   # 7 moments, 5 per request
        self.assertEqual(smartpass.calls(7), 2)
        self.assertTrue(all(g and g['score'] == 7 for g in got))
        self.assertEqual(got[0]['hook'], 'He jumped off the roof?!')            # quote is in that clip: the heading stays
        self.assertEqual(got[2]['evidence'], '')                                # 'chat look' has no such words: a real line instead
        self.assertNotEqual(got[2]['hook'], 'He jumped off the roof?!')

    def test_a_broken_or_short_answer_falls_back_to_one_by_one(self):
        single = mock.Mock(return_value={'score': 5, 'hook': 'x'})
        with mock.patch('llm.complete', return_value='not json'):
            got = smartpass.judge_all('m', self.TEXTS[:3], single=single)
        self.assertEqual(single.call_count, 3)
        self.assertEqual(got, [{'score': 5, 'hook': 'x'}] * 3)
        single.reset_mock()
        with mock.patch('llm.complete', return_value=json.dumps({'clips': [answer(2)]})):
            got = smartpass.judge_all('m', self.TEXTS[:3], single=single)
        self.assertEqual(single.call_count, 2)                                  # only the two it skipped
        self.assertEqual(got[1]['title'], 'Title 2')
        with mock.patch('llm.complete', side_effect=RuntimeError('limit')):
            self.assertEqual(smartpass.judge_all('m', ['a'], single=mock.Mock(side_effect=RuntimeError('also'))), [None])

    def test_same_checks_as_the_single_judge(self):
        text = 'he jumped off the roof into the pool'
        out = answer(1, hook='He won 500 dollars?!', evidence='he won 500 dollars')     # unsupported quote and a made-up number
        mine = smartpass._checked(out, text)
        with mock.patch('llm.complete', return_value=json.dumps(out)):
            theirs = smart._judge('m', text)
        self.assertEqual(mine, theirs)


class Finder(unittest.TestCase):
    def run_find(self, batch):
        words = [{'start': float(t), 'end': float(t) + .4, 'text': w} for t, w in enumerate('he jumped off the roof into the pool and the crowd went wild'.split() * 8)]
        clip = lambda s: {'start': s, 'end': s + 20, 'title': '', 'score': 50, 'reason': '', 'status': 'done', 'features': {}}
        with mock.patch.object(smart, 'rank', return_value=[clip(0), clip(30), clip(60)]), \
                mock.patch.object(smart, '_model', return_value='m'), \
                mock.patch('curation.transcript_candidates', return_value=[]), \
                mock.patch.object(smart, '_judge', return_value={'score': 6, 'title': 'T', 'hook': 'H', 'kind': 'other', 'evidence': '',
                                                                  'parts': {}, 'focus_match': None, 'highlight_words': [], 'hashtags': [],
                                                                  'description': ''}) as single, \
                mock.patch.object(smartpass, 'judge_all', wraps=lambda model, texts, *a, **k: [single(model, t) for t in texts]) as together:
            smart.find('x.mp4', 120, 2, 20, lambda f, m: None, words=words, rerank_on=False, select=False, batch=batch)
        return single.call_count, together.call_count

    def test_off_reads_one_by_one_on_reads_together(self):
        self.assertEqual(self.run_find(False), (3, 0))
        self.assertEqual(self.run_find(True), (3, 1))       # one judge_all for all three (the mock judges each with the single judge)


if __name__ == '__main__':
    unittest.main()
