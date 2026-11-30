"""Hype caption preset: two-tone lines (white + a rotating accent keyword line) with a glow, per-word pop-in, stage directions
(*STARTS RECORDING*), star-censoring (caption_star) and the cam/game seam position."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import caption_look  # noqa: E402
import captions  # noqa: E402

NODE = shutil.which('node')
STAGE = [{'at': 2.0, 'dur': 1.5, 'text': 'STARTS RECORDING'}]


def _words(*groups, start=0.0):
    """Words in groups: .35 s apart inside a group, a 1 s pause between groups (a pause always starts a new group)."""
    out, t = [], start
    for group in groups:
        for text in group.split():
            out.append({'start': round(t, 2), 'end': round(t + .3, 2), 'text': text})
            t += .35
        t += 1.0
    return out


def _write(words, style='hype', appearance=None, position=1450):
    with tempfile.TemporaryDirectory() as d:
        ass, srt = captions.write(words, style, Path(d), 'c', position=position, appearance=appearance)
        return (Path(d) / ass).read_text(encoding='utf-8'), (Path(d) / srt).read_text(encoding='utf-8')


def _dialogues(ass):
    return [line for line in ass.splitlines() if line.startswith('Dialogue:')]


class Star(unittest.TestCase):
    def test_star(self):
        cases = {'shit': 'sh*t', 'SHIT!': 'SH*T!', 'fucking': 'f*cking', 'Fuck,': 'F*ck,', 'ass': 'a*s', 'wtf': 'w*f',
                 'class': 'class', 'assassin': 'assassin', 'hello': 'hello', 'Hello': 'Hello', 'shitake': 'shitake', '': '',
                 "shit's": "sh*t's", "SHIT'S!": "SH*T'S!", 'holy-shit': 'holy-sh*t', 'Holy-Shit-Bro': 'Holy-Sh*t-Bro',
                 'motherfucking': 'motherf*cking', 'MOTHERFUCKING!': 'MOTHERF*CKING!', 'oh shit, bro': 'oh sh*t, bro'}
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(captions.star(text), want)

    def test_swears_forms(self):
        for form in ('fuck', 'fucks', 'fucked', 'fucker', 'fuckers', 'fuckin', 'shity', 'bitches', 'bhenchod', 'bsdk', 'motherfucker'):
            with self.subTest(form=form):
                self.assertIn(form, captions.SWEARS)
        self.assertIsInstance(captions.SWEARS, frozenset)
        self.assertNotIn('class', captions.SWEARS)
        for word in ('mc', 'bc', 'mcs', 'bcs'):
            self.assertNotIn(word, captions.SWEARS)

    def test_everyday_abbreviations_are_not_starred(self):
        # MC and BC are normal words (Minecraft, an MC, 300 BC), dotted or not; the dotted forms of a real swear still are
        for text in ('MC', 'mc', 'M.C.', 'Minecraft', 'MC!', 'BC', 'B.C.', '300 BC', 'mcs', 'MC-ing'):
            with self.subTest(text=text):
                self.assertEqual(captions.star(text), text)
        self.assertEqual(captions.star('bsdk'), 'b*dk')
        self.assertEqual(captions.star('B.S.D.K.'), 'B.*.D.K.')
        self.assertEqual(captions.star('s.h.i.t'), 's.h.*.t')


class Position(unittest.TestCase):
    def test_hype_y(self):
        self.assertEqual(captions.hype_y('stack', .32, 1450, 1080, 1920), 614)
        self.assertEqual(captions.hype_y('bottom', .32, 1450, 1080, 1920), 1306)
        self.assertEqual(captions.hype_y('blur', .32, 1450, 1080, 1920), 960)
        self.assertIsNone(captions.hype_y('stack', .32, 1300, 1080, 1920))


class HypeAss(unittest.TestCase):
    """The Skyftbl look: line 1 white, line 2 italic in the group's accent with a glow in that colour, a soft dark shadow (no hard
    outline), each word fading in from 112 %, the caption drifting 100 -> 105 %, 1-3 word groups on one line."""
    GREEN, YELLOW = '&H0014FF39&', '&H0000E6FF&'

    def test_two_lines_white_then_italic_accent(self):
        ass, _ = _write(_words('you know lester is not in this game'), appearance={**caption_look.PRESETS['hype']})
        self.assertIn('Style: Main,Poppins Black,', ass)
        text = [e for e in _dialogues(ass) if e.startswith('Dialogue: 1,')]
        line1 = [e for e in text if 'YOU' in e]
        line2 = [e for e in text if 'GAME' in e]
        self.assertTrue(line1 and line2)
        self.assertTrue(all(r'\c&H00FFFFFF&' in e and r'\i1' not in e.split('}')[0] for e in line1))
        self.assertTrue(all(self.GREEN in e and r'\i1' in e.split('}')[0] for e in line2), 'group 0: green italic second line')
        for e in text:
            head = e.split('}')[0]
            self.assertIn(r'\shad5', head)          # the soft drop shadow ...
            self.assertIn(r'\blur3', head)
            self.assertIn(r'\bord2', head)          # ... and a thin rim, not the old 6 px outline
            self.assertNotIn(r'\bord6', e)
        glow = [e for e in _dialogues(ass) if e.startswith('Dialogue: 0,')]
        self.assertTrue(glow and all(r'\3c' + self.GREEN in e and r'\1a&HFF&' in e for e in glow), 'only the accent line glows')
        self.assertFalse(any('YOU' in e for e in glow))

    def test_words_fade_in_and_the_caption_drifts(self):
        ass, _ = _write(_words('you know lester is not in this game'), appearance={**caption_look.PRESETS['hype']})
        text = sorted((e for e in _dialogues(ass) if e.startswith('Dialogue: 1,')), key=lambda e: e.split(',')[1])
        first = text[0]
        self.assertIn(r'\1a&HFF&\3a&HFF&\4a&HFF&\t(0,130,\1a&H00&\3a&H90&\4a&H60&)', first)   # the newest word fades in
        self.assertIn(r'\fscx112\fscy112\t(0,130,\fscx100\fscy100)', first)                    # from 112 %
        self.assertIn(r'\alpha&HFF&', first, 'later words are hidden until spoken')
        last = [e for e in text if 'IS' in e][-1]
        self.assertNotIn(r'\alpha&HFF&', last.split('NOT')[0] if 'NOT' in last else last)
        sizes = [int(v) for v in re.findall(r'\\fscx(\d+)\\fscy\d+\\t\(0,\d+,\\fscx(?:\d+)', ''.join(text))]
        ends = [int(v) for v in re.findall(r'\\t\(\d+,\d+,\\fscx(\d+)\\fscy\d+\)', text[-1])]
        self.assertTrue(ends and max(ends) == 105, ends)                       # grown to 105 % by the group's end

    def test_short_groups_stay_on_one_line(self):
        ass, _ = _write(_words('i know bro', 'oh my god!', 'wow'), appearance={**caption_look.PRESETS['hype']})
        ev = _dialogues(ass)
        ys = lambda word: {re.search(r'\\pos\(540,(\d+)\)', e).group(1) for e in ev if word in e}
        self.assertEqual(len(ys('KNOW') | ys('BRO')), 1)
        white = [e for e in ev if e.startswith('Dialogue: 1,') and 'KNOW' in e]
        self.assertTrue(white and all(r'\c&H00FFFFFF&' in e for e in white), '3 words, no "!": white')
        shout = [e for e in ev if e.startswith('Dialogue: 1,') and 'GOD!' in e]
        self.assertTrue(shout and all(self.YELLOW in e and r'\i1' in e for e in shout), 'ends with "!": the accent (group 1 yellow)')
        lone = [e for e in ev if e.startswith('Dialogue: 1,') and 'WOW' in e]
        self.assertTrue(lone and all(self.GREEN in e for e in lone), 'one word: the accent (group 2 green)')

    def test_punch_words_in_the_accent_on_line_1(self):
        ass, _ = _write(_words('wait what is happening'), appearance={**caption_look.PRESETS['hype'], 'punch_words': ['what']})
        line1 = [e for e in _dialogues(ass) if e.startswith('Dialogue: 1,') and 'WAIT' in e]
        self.assertTrue(line1)
        for e in line1:
            self.assertIn(r'\c' + self.GREEN, e.split('WHAT')[0].rsplit('{', 1)[1], 'the punch word is in the accent')
            self.assertIn(r'\c&H00FFFFFF&', e.split('WAIT')[0].rsplit('{', 1)[1], 'the rest of line 1 stays white')
        self.assertTrue(any(e.startswith('Dialogue: 0,') and 'WHAT' in e for e in _dialogues(ass)), 'and glows')

    def test_hype_break(self):
        self.assertIsNone(captions.hype_break(['A', 'B', 'C']))
        self.assertEqual(captions.hype_break(['YOU', 'KNOW', 'LESTER', 'IS', 'NOT', 'IN', 'THIS', 'GAME']), 4)
        self.assertEqual(captions.hype_break(['AB', 'CD', 'EF', 'GH']), 2)
        self.assertEqual(captions.hype_break(['ABC', 'D', 'E', 'F']), 2)         # tie (|3-5| = |5-3|): the longer first line

    def test_lines_sit_on_both_sides_of_the_position(self):
        ass, _ = _write(_words('he is so fast'), appearance={**caption_look.PRESETS['hype']}, position=614)
        ys = {int(m) for m in re.findall(r'\\pos\(540,(\d+)\)', ass)}
        self.assertEqual(len(ys), 2)
        lo, hi = sorted(ys)
        self.assertLess(lo, 614)
        self.assertGreater(hi, 614)
        self.assertLessEqual(abs((lo + hi) / 2 - 614), 1)

    def test_star_in_ass_and_srt(self):
        words = _words('oh shit bro')
        ass, srt = _write(words, appearance={**caption_look.PRESETS['hype'], 'caption_star': True})
        self.assertIn('SH*T', ass)
        self.assertIn('sh*t', srt)
        ass, srt = _write(words, appearance={**caption_look.PRESETS['hype'], 'caption_star': False})
        self.assertIn('SHIT', ass)
        self.assertIn('shit', srt)
        ass, srt = _write(words, style='karaoke', appearance={'caption_star': True})
        self.assertIn('SH*T', ass)
        self.assertIn('sh*t', srt)


class Stage(unittest.TestCase):
    def test_stage_events(self):
        lines = captions.stage_events(STAGE, 'hype', 1080, 1920, 614, 1.0)
        self.assertEqual(len(lines), 2)
        for line in lines:
            plain = re.sub(r'\{[^}]*\}', '', line.split(',,', 1)[1].split(',', 4)[-1])
            self.assertEqual(plain, '*STARTS RECORDING*')
            self.assertIn('0:00:02.00', line)
            self.assertIn('0:00:03.50', line)
            self.assertIn(r'\i1\c&H00FFF339&', line)                      # cyan italic
        self.assertTrue(any(line.startswith('Dialogue: 2,') and r'\an5\pos(540,614)' in line and r'\shad5' in line for line in lines))
        self.assertTrue(any(line.startswith('Dialogue: 1,') and r'\blur' in line and r'\1a&HFF&' in line for line in lines))
        self.assertTrue(any(r'\t(250,380,' in line for line in lines), 'the second word fades in after the first')
        self.assertEqual(len(captions.stage_events(STAGE, 'karaoke', 1080, 1920, 614, 1.0)), 1)
        words = _words('he is so fast')
        ass, _ = _write(words, appearance={**caption_look.PRESETS['hype'], 'hype': True, 'hype_stage': STAGE})
        self.assertIn('RECORDING*', ass)
        ass, _ = _write(words, appearance={**caption_look.PRESETS['hype'], 'hype_stage': STAGE})
        self.assertNotIn('RECORDING', ass)

    def test_bad_stage_entries_are_skipped(self):
        lines = captions.stage_events([{'at': 'x'}, None, {'at': 1, 'dur': 1, 'text': ''}, {'at': 1, 'dur': 1, 'text': 'A {b}'}], 'hype', 1080, 1920, 960, 1.0)
        self.assertEqual(len(lines), 2)
        self.assertTrue(all('{b}' not in line.split('}', 1)[1] for line in lines))


class Preview(unittest.TestCase):
    def test_preview_hype(self):
        words = _words('he is so fast', 'bro what')
        spec = captions.preview(words, 'hype', appearance={**caption_look.PRESETS['hype']})
        self.assertEqual(spec['hype'], {'accents': ['#39FF14', '#FFE600', '#39FF14', '#FF4FD8', '#39FF14', '#FF3B3B'], 'glow': True})
        self.assertEqual(spec['font'], 'Poppins Black')
        self.assertEqual(spec['case'], 'upper')
        self.assertNotIn('hype', captions.preview(words, 'karaoke'))

    def test_preview_star(self):
        words = _words('oh shit bro')
        spec = captions.preview(words, 'hype', appearance={**caption_look.PRESETS['hype']})
        self.assertEqual(spec['starred'], {'1': 'sh*t'})
        self.assertNotIn('starred', captions.preview(words, 'karaoke'))


class Preset(unittest.TestCase):
    def test_preset(self):
        p = caption_look.PRESETS['hype']
        self.assertEqual(p['caption_lines'], 2)
        self.assertIs(p['caption_star'], True)
        self.assertEqual(p['caption_style'], 'hype')
        self.assertEqual(p['caption_active'], '#39FF14')
        self.assertEqual(p['caption_max_words'], 4)
        self.assertEqual(p['caption_outline_w'], 3)      # R8: the reference has a thin outline
        self.assertIn('caption_star', caption_look.KEYS)
        self.assertEqual(caption_look.validate({'caption_star': True}), {'caption_star': True})
        self.assertEqual(caption_look.validate({'caption_star': False}), {'caption_star': False})
        for bad in ('yes', 1, 0, 'true'):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'Star-censoring must be on or off.'):
                caption_look.validate({'caption_star': bad})
        self.assertEqual(captions.STYLES['hype'], ('&H00FFFFFF&', '&H00FF66B2&', r'\bord6\3c&H00000000&\shad0', 84, 0))
        self.assertEqual(captions.STYLE_FONTS['hype'], 'Poppins Black')
        self.assertEqual(captions.STYLE_FLAGS['hype'], {'hype': True})
        self.assertEqual(captions.HYPE_ACCENTS, ('#39FF14', '#FFE600', '#39FF14', '#FF4FD8', '#39FF14', '#FF3B3B'))
        self.assertIn('hype', captions.STYLE_NAMES)


class OtherStylesUnchanged(unittest.TestCase):
    def test_other_styles_unchanged(self):
        run = subprocess.run([sys.executable, '-m', 'unittest', 'tests.test_hype_settings.OffIsByteIdentical'], cwd=ROOT,
                             capture_output=True, text=True, timeout=600)
        self.assertEqual(run.returncode, 0, run.stderr[-2000:])


class ExportPosition(unittest.TestCase):
    def test_export_position(self):
        from export_capture import GOLDEN_BODIES, capture
        body = {**GOLDEN_BODIES['captions'], 'caption_style': 'hype'}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            got = capture(body, d)
        self.assertIn(r'\pos(540,614)', got['ass'])
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            got = capture({**body, 'caption_y': 1300}, d)
        self.assertNotIn('614', got['ass'])

    def test_preview_endpoint_position(self):
        import app
        body = {'words': _words('he is so fast'), 'duration': 10, 'caption_style': 'hype', 'layout': 'stack', 'top': .32, 'caption_y': 1450}
        self.assertEqual(app.caption_preview(dict(body))['y'], 614)
        self.assertEqual(app.caption_preview({**body, 'layout': 'bottom'})['y'], 1306)
        self.assertNotEqual(app.caption_preview({**body, 'caption_style': 'karaoke'})['y'], 614)
        self.assertEqual(app.caption_preview({**body, 'caption_y': 1300})['y'], 1300)


class JsLists(unittest.TestCase):
    def test_js_lists(self):
        read = lambda name: (ROOT / name).read_text(encoding='utf-8')
        editor, extras = read('editor.js'), read('extras.js')
        self.assertIn("['hype', 'Hype']", editor)
        self.assertIn('caption_star', editor)
        self.assertIn('data-cl="caption_star"', editor)
        self.assertIn("['hype', 'Hype']", extras)
        self.assertIn('slice(-13)', extras)
        self.assertIn("['hype', 'Hype']", read('right-bar.js'))
        self.assertIn('hype:', read('capdraw.js'))
        html = read('index.html')
        self.assertIn('data-style="hype"', html)
        self.assertIn('id="cl-caption_star"', html)
        for name in ('editor.js', 'extras.js', 'right-bar.js', 'capdraw.js'):
            self.assertIn('/assets/' + name + '?v=20261130-hy', html)

    @unittest.skipUnless(NODE, 'Node.js is not installed')
    def test_editor_preset_switch_resets_look(self):
        """editor.js applyPreset (its real source, run under Node): Karaoke after Hype unsets the look keys Karaoke does not set,
        so the stars and the 2 lines go and the Karaoke tile shows as picked."""
        src = (ROOT / 'editor.js').read_text(encoding='utf-8')
        grab = lambda pattern: re.search(pattern, src, re.S).group(0)
        parts = [grab(r'const LOOK_KEYS = \[.*?\];'), grab(r'const CAPTION_PRESETS = \[.*?\];'), grab(r'const sameVal = [^\n]*'),
                 grab(r'const presetOn = [^\n]*'), grab(r'function applyPreset\(name\) \{.*?\n  \}')]
        code = ('const PRESETS=' + json.dumps(caption_look.PRESETS) + ';let st={touched:[]};' + '\n'.join(parts) +
                ';\nconst capPresets=PRESETS,commit=f=>f(),note=()=>{},document={querySelector:()=>null};'
                'const touch=k=>{if(LOOK_KEYS.includes(k)&&!st.touched.includes(k))st.touched.push(k);};'
                "for(const k of LOOK_KEYS)st[k]='';"
                "applyPreset('hype');const hype={star:st.caption_star,lines:st.caption_lines,on:presetOn('hype')};"
                "applyPreset('karaoke');console.log(JSON.stringify({hype,star:st.caption_star,lines:st.caption_lines,"
                "karaoke:presetOn('karaoke'),hypeOn:presetOn('hype'),touched:st.touched.includes('caption_star'),style:st.caption_style}));")
        run = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        got = json.loads(run.stdout)
        self.assertEqual(got['hype'], {'star': True, 'lines': 2, 'on': True})
        self.assertEqual(got['star'], '')          # unset = off (write() stars only when caption_star is True)
        self.assertEqual(got['lines'], '')
        self.assertTrue(got['karaoke'])
        self.assertFalse(got['hypeOn'])
        self.assertTrue(got['touched'], 'a saved clip that had stars gets the key cleared on Apply')
        self.assertEqual(got['style'], 'karaoke')

    @unittest.skipUnless(NODE, 'Node.js is not installed')
    def test_node_check(self):
        for name in ('editor.js', 'extras.js', 'right-bar.js', 'capdraw.js'):
            with self.subTest(file=name):
                run = subprocess.run([NODE, '--check', str(ROOT / name)], capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == '__main__':
    unittest.main()
