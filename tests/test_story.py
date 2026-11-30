"""Story clips: moments from across a stream cut together into one clip under a minute (story.py)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import captions  # noqa: E402
import hype  # noqa: E402
import story  # noqa: E402

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
except Exception:      # noqa: BLE001
    pass
FFMPEG = bool(shutil.which('ffmpeg'))


def talk(start, *sentences, pace=.4, pause=1.0):
    """Words for sentences said one after another from `start`: `pace` s a word, `pause` s between sentences."""
    out, t = [], start
    for sentence in sentences:
        for text in sentence.split():
            out.append({'start': round(t, 2), 'end': round(t + pace - .1, 2), 'text': text})
            t += pace
        t += pause
    return out


def stream():
    """A 40-minute 'stream': three scenes with talk, far apart."""
    return (talk(60, 'ok chat we are stealing this car', 'the keys are right here', 'nobody is looking') +
            talk(600, 'wait why is the alarm going', 'no no no the cops are here', 'drive drive drive') +
            talk(1800, 'bro they flipped my car', 'I am never playing this again!', 'that was actually insane') +
            talk(2300, 'thanks for the sub', 'ok where were we', 'let me read chat for a second', 'alright back to it'))


CANDS = [{'start': 595, 'end': 615, 'score': 90, 'title': 'Cops arrive'}, {'start': 1795, 'end': 1815, 'score': 80, 'title': 'Car flipped'},
         {'start': 55, 'end': 75, 'score': 60, 'title': 'Stealing the car'}]


class Lines(unittest.TestCase):
    def test_a_pause_or_punctuation_ends_a_line(self):
        lines = story.lines_of(talk(10, 'one two three', 'four five') + talk(30, 'six. seven eight', pause=.1))
        self.assertEqual([l['text'] for l in lines], ['one two three', 'four five', 'six.', 'seven eight'])
        first = lines[0]
        self.assertLess(first['cut_start'], first['start'])              # a little air before the first word ...
        self.assertGreater(first['cut_end'], first['end'])               # ... and after the last
        self.assertLessEqual(first['cut_end'], lines[1]['start'])        # never into the next line's words
        self.assertGreaterEqual(lines[1]['cut_start'], first['end'])

    def test_a_long_run_breaks_at_its_longest_pause(self):
        words = [{'start': i * .4, 'end': i * .4 + .3, 'text': f'w{i}'} for i in range(12)]
        for w in words[12 - 3:]:
            w['start'] += .3
            w['end'] += .3                                               # the longest pause (.4 s) sits before w9
        words += [{'start': 5.2 + i * .4, 'end': 5.5 + i * .4, 'text': f'x{i}'} for i in range(10)]
        lines = story.lines_of(words, max_words=12)
        self.assertEqual(lines[0]['text'].split()[-1], 'w8')
        self.assertTrue(all(len(l['text'].split()) <= 13 for l in lines))

    def test_bad_words_are_skipped(self):
        self.assertEqual(story.lines_of([{'start': 'x'}, None, {'start': 1, 'end': 2, 'text': ' '}]), [])


class Shown(unittest.TestCase):
    def test_a_long_stream_shows_the_lines_around_the_best_moments(self):
        lines = story.lines_of(stream())
        self.assertEqual(story.shown_lines(lines, CANDS), list(range(len(lines))))          # they all fit
        shown = story.shown_lines(lines, CANDS, budget=6)
        texts = [lines[i]['text'] for i in shown]
        self.assertIn('no no no the cops are here', texts)                                  # the best candidate's scene
        self.assertNotIn('thanks for the sub', texts)
        text = story.lines_text(lines, shown)
        self.assertIn('-----', text)                                                        # a jump in time is marked
        self.assertRegex(text.splitlines()[0], r'^1 \| \d+:\d\d \| \d+s \| ')


class Parse(unittest.TestCase):
    def setUp(self):
        self.lines = story.lines_of(stream())
        self.shown = list(range(len(self.lines)))
        self.n = {l['text']: i + 1 for i, l in enumerate(self.lines)}

    def answer(self, *pieces, **meta):
        return {'stories': [{'kind': 'event', 'title': 'He stole a car and it went wrong', 'hook': 'The cops came instantly',
                             'description': 'A car theft goes wrong.', 'ending': 'never again', **meta,
                             'pieces': [{'from': a, 'to': b} for a, b in pieces]}]}

    def test_hook_first_then_the_story(self):
        n = self.n
        got = story.parse(self.answer((n['no no no the cops are here'],) * 2, (n['ok chat we are stealing this car'], n['nobody is looking']),
                                      (n['wait why is the alarm going'], n['drive drive drive']),
                                      (n['bro they flipped my car'], n['that was actually insane'])), self.lines, self.shown, 1)
        self.assertEqual(len(got), 1)
        s = got[0]
        self.assertEqual(s['kind'], 'event')
        self.assertEqual(len(s['pieces']), 4)
        self.assertTrue(600 < s['pieces'][0]['start'] < 610)                 # the hook is the cops line ...
        self.assertTrue(55 < s['pieces'][1]['start'] < 62)                   # ... then back to the start
        self.assertTrue(story.MIN_TOTAL <= s['total'] <= story.TARGET[1] + 4)
        self.assertEqual(s['ending'], 'NEVER AGAIN')
        for piece, idx in zip(s['pieces'], s['lines']):                      # every cut is on a line edge
            self.assertEqual(piece['start'], self.lines[idx[0]]['cut_start'])
            self.assertEqual(piece['end'], self.lines[idx[-1]]['cut_end'])

    def test_a_piece_never_runs_across_a_time_jump_and_lines_are_not_repeated(self):
        n = self.n
        got = story.parse(self.answer((n['drive drive drive'],) * 2, (n['ok chat we are stealing this car'], n['wait why is the alarm going']),
                                      (n['the keys are right here'], n['drive drive drive']),
                                      (n['bro they flipped my car'], n['that was actually insane'])), self.lines, self.shown, 1)[0]
        said = [[self.lines[i]['text'] for i in idx] for idx in got['lines']]
        self.assertEqual(said[1], ['ok chat we are stealing this car', 'the keys are right here', 'nobody is looking'])   # stopped at the jump
        flat = [t for piece in said[1:] for t in piece]
        self.assertEqual(len(flat), len(set(flat)))                           # 'the keys are right here' is not said twice

    def test_too_long_is_cut_down_and_rubbish_is_dropped(self):
        words = talk(0, *['this is line number %d of a long story' % i for i in range(40)], pause=.7)
        lines = story.lines_of(words)
        ans = {'stories': [{'pieces': [{'from': 5, 'to': 5}, {'from': 1, 'to': 12}, {'from': 13, 'to': 30}, {'from': 31, 'to': 40}]}]}
        got = story.parse(ans, lines, list(range(len(lines))), 1)[0]
        self.assertLessEqual(got['total'], story.TARGET[1])
        self.assertEqual(got['lines'][-1][-1], 39)                            # the payoff's end is kept
        for bad in ({}, {'stories': 'x'}, {'stories': [{'pieces': [{'from': 'a'}]}]}, {'stories': [{'pieces': [{'from': 999, 'to': 1000}]}]},
                    {'stories': [{'pieces': [{'from': 1, 'to': 1}]}]}):
            self.assertEqual(story.parse(bad, lines, list(range(len(lines))), 1), [], bad)

    def test_a_one_word_hook_takes_the_next_line(self):
        words = talk(0, 'Crap.', 'did I just mess up the game', pause=.5) + talk(100, *['line %d goes on here for a while' % i for i in range(8)])
        lines = story.lines_of(words)
        got = story.parse({'stories': [{'pieces': [{'from': 1, 'to': 1}, {'from': 3, 'to': 10}]}]}, lines, list(range(len(lines))), 1)[0]
        self.assertEqual(got['lines'][0], [0, 1])
        self.assertGreaterEqual(got['pieces'][0]['end'] - got['pieces'][0]['start'], story.HOOK_MIN)

    def test_two_stories_must_differ(self):
        n = self.n
        a = self.answer((n['no no no the cops are here'],) * 2, (n['ok chat we are stealing this car'], n['nobody is looking']),
                        (n['wait why is the alarm going'], n['drive drive drive']), (n['bro they flipped my car'], n['that was actually insane']))
        a['stories'] *= 2
        self.assertEqual(len(story.parse(a, self.lines, self.shown, 2)), 1)


class Plan(unittest.TestCase):
    def test_the_ai_plan_is_used(self):
        lines = story.lines_of(stream())
        n = {l['text']: i + 1 for i, l in enumerate(lines)}
        seen = {}

        def complete(model, prompt):
            seen['prompt'] = prompt
            return json.dumps({'stories': [{'kind': 'event', 'title': 'Car theft gone wrong', 'hook': 'Cops in 5 seconds',
                                            'pieces': [{'from': n['no no no the cops are here'], 'to': n['no no no the cops are here']},
                                                       {'from': n['ok chat we are stealing this car'], 'to': n['nobody is looking']},
                                                       {'from': n['wait why is the alarm going'], 'to': n['drive drive drive']},
                                                       {'from': n['bro they flipped my car'], 'to': n['that was actually insane']}]}]})
        got = story.plan('m', stream(), CANDS, 1, title='GTA stream', game='GTA VI', complete=complete)
        self.assertEqual(got[0]['title'], 'Car theft gone wrong')
        self.assertIn('of "GTA stream" (game: GTA VI)', seen['prompt'])
        self.assertIn('| no no no the cops are here', seen['prompt'])

    def test_without_ai_or_on_a_failure_the_best_moments_are_compiled(self):
        def boom(model, prompt):
            raise RuntimeError('daily limit')
        for model, complete in ((None, None), ('m', boom), ('m', lambda m, p: 'not json')):
            got = story.plan(model, stream(), CANDS, 1, complete=complete)
            self.assertEqual(len(got), 1)
            s = got[0]
            self.assertEqual(s['kind'], 'theme')
            self.assertGreaterEqual(len(s['pieces']), 3)
            self.assertLessEqual(s['pieces'][0]['end'] - s['pieces'][0]['start'], story.HOOK_MAX)   # a short hook first ...
            middle = [p['start'] for p in s['pieces'][1:-1]]
            self.assertEqual(middle, sorted(middle))                                                # ... the others in stream order
            self.assertTrue(s['pieces'][-1]['start'] <= s['pieces'][0]['start'] < s['pieces'][-1]['end'])   # ... the best moment in full last
            self.assertEqual((s['title'], s['hook']), ('', ''))          # Make clips writes them fresh: the moment's own stay with its clip
        self.assertEqual(story.plan(None, talk(0, 'hi'), CANDS, 1), [])
        self.assertEqual(story.plan(None, stream(), CANDS, 0), [])

    def test_words_from_candidates(self):
        cands = [{'start': 100, 'end': 110, 'words': [{'start': 1, 'end': 1.5, 'text': 'a'}, {'start': 8, 'end': 8.5, 'text': 'b'}]},
                 {'start': 105, 'end': 120, 'words': [{'start': 2, 'end': 2.5, 'text': 'dup'}, {'start': 9, 'end': 9.5, 'text': 'c'}]}]
        got = story.words_from_candidates(cands)
        self.assertEqual([(w['start'], w['text']) for w in got], [(101.0, 'a'), (108.0, 'b'), (114.0, 'c')])


class Clip(unittest.TestCase):
    PIECES = [{'start': 604.0, 'end': 607.0}, {'start': 60.0, 'end': 70.0}, {'start': 600.0, 'end': 612.0}, {'start': 1800.0, 'end': 1810.0}]

    def test_words_move_to_where_their_piece_plays(self):
        words = [{'start': 605.0, 'end': 605.4, 'text': 'cops'}, {'start': 61.0, 'end': 61.4, 'text': 'steal'},
                 {'start': 1809.8, 'end': 1810.6, 'text': 'insane'}, {'start': 300.0, 'end': 300.5, 'text': 'unused'}]
        got = story.story_words(words, self.PIECES)
        self.assertEqual([(w['text'], w['start']) for w in got], [('cops', 1.0), ('steal', 4.0), ('cops', 18.0), ('insane', 34.8)])
        self.assertEqual(got[-1]['end'], 35.0)                                # cut at its piece's end

    def test_jump_cards(self):
        cards = story.jump_cards(self.PIECES)
        self.assertEqual([c['text'] for c in cards], ['9 MINUTES EARLIER', '9 MINUTES LATER', '20 MINUTES LATER'])
        self.assertEqual([c['at'] for c in cards], [3.05, 13.05, 25.05])
        self.assertTrue(all(c['up'] is True and c['dur'] == 1.2 for c in cards))
        self.assertEqual(story.jump_cards([{'start': 10, 'end': 14}, {'start': 20, 'end': 30}]), [])           # a small step: no card
        self.assertEqual(story.jump_cards([{'start': 50, 'end': 54}, {'start': 20, 'end': 30}])[0]['text'], 'MOMENTS EARLIER')
        self.assertEqual(story.jump_cards([{'start': 0, 'end': 4}, {'start': 7300, 'end': 7310}])[0]['text'], '2 HOURS LATER')
        self.assertEqual(len(story.jump_cards([{'start': k * 500, 'end': k * 500 + 5} for k in range(6)])), 3)
        self.assertEqual(hype.settings({'hype': True, 'hype_stage': cards})['hype_stage'], cards)               # the export accepts them

    def test_entry(self):
        s = story.plan(None, stream(), CANDS, 1)[0]
        clip = story.entry({**s, 'ending': 'NEVER AGAIN'}, stream(), hype_on=True, score=88)
        self.assertEqual(clip['score'], 88)
        self.assertEqual(clip['story']['kind'], 'theme')
        self.assertAlmostEqual(clip['end'] - clip['start'], clip['story']['total'], places=2)
        self.assertLessEqual(clip['words'][-1]['end'], clip['story']['total'] + .01)
        self.assertEqual(clip['hype_end']['text'], 'NEVER AGAIN')
        self.assertIn(clip['hype_end']['emoji'], hype.EMOJI)
        self.assertTrue(clip['story']['cards'])
        plain = story.entry(s, stream(), hype_on=False)
        self.assertNotIn('cards', plain['story'])
        self.assertNotIn('hype_end', plain)
        json.dumps(clip)                                                       # saved in the resume file

    def test_up_card_sits_above_the_captions(self):
        up = captions.stage_events([{'at': 1, 'dur': 1.2, 'text': '5 MINUTES LATER', 'up': True}], 'hype', 1080, 1920, 614, 1.0)
        flat = captions.stage_events([{'at': 1, 'dur': 1.2, 'text': '5 MINUTES LATER'}], 'hype', 1080, 1920, 614, 1.0)
        self.assertIn(r'\pos(540,614)', flat[0])
        y = int(up[0].split(r'\pos(540,')[1].split(')')[0])
        self.assertTrue(480 < y < 560, y)


class Layout(unittest.TestCase):
    def test_parts_and_pieces_inside_the_origin(self):
        pieces = [{'start': 100.0, 'end': 104.0}, {'start': 1.0, 'end': 6.0}]
        covers = [('a.mp4', 85.0, 34.0), ('b.mp4', 0.0, 30.0)]
        parts, segs = story.layout(pieces, covers, 30.0)
        self.assertEqual(parts[0], ('a.mp4', 13.0, 240))                       # 2 s spare + 4 s + 2 s spare, from 98 s = 13 s into the file
        self.assertEqual(parts[1], ('b.mp4', 0.0, 240))                        # only 1 s before it exists: 1 + 5 + 2
        self.assertEqual(segs, [(2.0, 6.0), (9.0, 14.0)])
        with self.assertRaisesRegex(RuntimeError, 'could not be fetched'):
            story.layout([{'start': 500.0, 'end': 504.0}], [('a.mp4', 85.0, 34.0)], 30.0)

    @unittest.skipUnless(FFMPEG, 'needs ffmpeg')
    def test_assemble_real(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        src = d / 'src.mp4'
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=30:d=40', '-f', 'lavfi', '-i', 'sine=f=440:d=40',
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '30', '-c:a', 'aac', '-shortest', str(src)], check=True)
        pieces = [{'start': 30.0, 'end': 33.5}, {'start': 5.0, 'end': 11.0}, {'start': 20.25, 'end': 26.0}]
        sid, oid, segs = story.assemble(d, pieces, [(src, 0.0, 40.0)] * 3, (640, 360), 30.0)
        self.assertTrue(oid.isalnum() and sid.isalnum())
        probe = lambda f: float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(f)],
                                               capture_output=True, text=True).stdout)
        self.assertAlmostEqual(probe(d / (oid + '.mp4')), 7.5 + 10 + 9.75, delta=.08)       # each piece with 2 s spare on both sides
        self.assertAlmostEqual(probe(d / (sid + '.mp4')), 3.5 + 6 + 5.75, delta=.12)
        self.assertEqual([round(s['end'] - s['start'], 2) for s in segs], [3.5, 6.0, 5.75])
        again = story.assemble(d, pieces, [(src, 0.0, 40.0)] * 3, (640, 360), 30.0)
        self.assertEqual(again[:2], (sid, oid))                                             # made once


if __name__ == '__main__':
    unittest.main()
