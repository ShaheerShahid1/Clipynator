"""Task 1: Hype edit keys, validation and keys flow, and "Hype off is byte-identical" against the export golden frozen
from the code before Hype existed (tests/fixtures/export_golden.txt)."""
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import creators
import hooks
import hype
import reedit
from export_capture import GOLDEN_BODIES, capture

GOLDEN = Path(__file__).parent / 'fixtures' / 'export_golden.txt'
ROOT = Path(__file__).resolve().parent.parent


class Keys(unittest.TestCase):
    def test_keys(self):
        self.assertEqual(hype.STYLE_KEYS, ('hype', 'hype_level', 'hype_famous', 'hype_music', 'hype_caps'))
        self.assertEqual(hype.CLIP_KEYS, ('hype_cues', 'hype_end', 'hype_stage', 'hype_span', 'hype_ai', 'hype_music_vol', 'hype_music_pts', 'hype_music_start'))
        self.assertEqual(hype.KEYS, hype.STYLE_KEYS + hype.CLIP_KEYS)
        self.assertEqual(hype.LEVELS, ('light', 'medium', 'max'))
        self.assertEqual(hype.KINDS, ('zoom', 'shake', 'flash', 'speed', 'emoji', 'whoosh'))
        self.assertEqual(hype.EMOJI, ('😂', '💀', '😭', '❤️', '🔥', '🥹'))
        self.assertEqual(hype.FLASH_COLOURS, ('#FFFFFF', '#FFE600', '#FF3B3B'))
        self.assertEqual(hype.FOCUS, ('face', 'middle'))
        self.assertEqual(hype.DUR, {'zoom': .87, 'shake': .4, 'flash': .15, 'speed': .35, 'emoji': .9, 'whoosh': .4})
        self.assertEqual(hype.END_CARD, 1.2)
        self.assertEqual(hype.MAX_CUES, 60)
        self.assertEqual(hype.MUSIC_EXT, ('.mp3', '.wav', '.m4a', '.aac', '.ogg', '.flac'))
        self.assertEqual(hype.SOUND_EXT, ('.wav', '.mp3', '.ogg', '.m4a', '.flac'))
        import caption_look
        self.assertEqual(hype.CAPTION_KEYS, ('caption_style', 'caption_font', 'caption_size', 'caption_color', 'caption_active',
                                             'caption_outline', 'caption_max_words', 'caption_y') + caption_look.KEYS)

    def test_keys_flow(self):
        for key in hype.STYLE_KEYS:
            self.assertIn(key, hooks.KEYS)
            self.assertIn(key, creators.OPT_KEYS)
        for key in hype.KEYS:
            self.assertIn(key, reedit.CHANGE_KEYS)
        for key in hype.CLIP_KEYS:
            self.assertNotIn(key, hooks.KEYS)
            self.assertNotIn(key, creators.OPT_KEYS)
        self.assertIn("settings.pop('hype_span',None)", (ROOT / 'reedit.py').read_text(encoding='utf-8'))


class SoundControls(unittest.TestCase):
    def test_cue_volume_and_cut(self):
        base = {'kind': 'zoom', 'at': 1.0}
        self.assertNotIn('vol', hype.cue(base))
        self.assertNotIn('vol', hype.cue({**base, 'vol': 1}))                    # the default is not stored
        self.assertEqual(hype.cue({**base, 'vol': 1.5})['vol'], 1.5)
        self.assertEqual(hype.cue({**base, 'vol': 0})['vol'], 0)
        self.assertEqual(hype.cue({**base, 'cut': .4})['cut'], .4)
        for bad in ({'vol': 2.1}, {'vol': -0.1}, {'vol': 'x'}, {'cut': .01}, {'cut': 3}, {'cut': True}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'Check the Hype effects'):
                hype.cue({**base, **bad})

    def test_music_volume_and_points(self):
        got = hype.settings({'hype': True, 'hype_music_vol': 1.4, 'hype_music_pts': [{'at': 5, 'vol': .2}, {'at': 1, 'vol': 1.5}]})
        self.assertEqual(got['hype_music_vol'], 1.4)
        self.assertEqual(got['hype_music_pts'], [{'at': 1, 'vol': 1.5}, {'at': 5, 'vol': .2}])          # sorted by time
        for bad in ({'hype_music_vol': 3}, {'hype_music_pts': 'x'}, {'hype_music_pts': [{'at': 1}]},
                    {'hype_music_pts': [{'at': -1, 'vol': 1}]}, {'hype_music_pts': [{'at': 1, 'vol': 1}] * 21}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                hype.settings({'hype': True, **bad})

    def test_music_start(self):
        self.assertEqual(hype.settings({'hype': True, 'hype_music_start': 42.257})['hype_music_start'], 42.26)
        for bad in (-1, 601, 'x', True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                hype.settings({'hype': True, 'hype_music_start': bad})

    def test_trim_moves_the_points(self):
        pts = [{'at': 1.0, 'vol': .5}, {'at': 4.0, 'vol': 1.2}, {'at': 9.0, 'vol': 0}]
        self.assertEqual(hype.trim_points(pts, 2.0, 6.0), [{'at': 2.0, 'vol': 1.2}])
        self.assertEqual(hype.trim_points(pts, -1.0, 20.0), [{'at': 2.0, 'vol': .5}, {'at': 5.0, 'vol': 1.2}, {'at': 10.0, 'vol': 0}])
        self.assertIsNone(hype.trim_points(None, 1, 1))


class Settings(unittest.TestCase):
    def test_off_is_none(self):
        for body in ({}, {'hype': False}, {'hype': False, 'hype_level': 'max'}):
            with self.subTest(body=body):
                self.assertIsNone(hype.settings(body))

    def test_on_defaults(self):
        self.assertEqual(hype.settings({'hype': True}), {
            'hype': True, 'hype_level': 'medium', 'hype_famous': False, 'hype_music': 'auto', 'hype_caps': None, 'hype_cues': None,
            'hype_end': None, 'hype_stage': None, 'hype_span': None, 'hype_ai': {'emoji': {}, 'stage': [], 'chat': []},
            'hype_music_vol': None, 'hype_music_pts': None, 'hype_music_start': None})

    def test_on_values_kept(self):
        got = hype.settings({'hype': True, 'hype_level': 'max', 'hype_famous': True, 'hype_music': 'Night Drive.mp3',
                             'hype_caps': {'caption_style': 'karaoke', 'caption_lines': 2, 'caption_y': 1450},
                             'hype_cues': [{'kind': 'flash', 'at': 2, 'color': '#ff3b3b', 'sound': 'basic/boom.wav', 'auto': True}],
                             'hype_end': {'text': '  speed {made} his day  ', 'emoji': '🥹'},
                             'hype_stage': [{'at': 3, 'dur': 2, 'text': '*STARTS RECORDING*'}], 'hype_span': 6})
        self.assertEqual(got['hype_level'], 'max')
        self.assertIs(got['hype_famous'], True)
        self.assertEqual(got['hype_music'], 'Night Drive.mp3')
        self.assertEqual(got['hype_caps'], {'caption_style': 'karaoke', 'caption_lines': 2, 'caption_y': 1450})
        self.assertEqual(got['hype_cues'], [{'kind': 'flash', 'at': 2.0, 'dur': .15, 'sound': 'basic/boom.wav', 'color': '#FF3B3B',
                                             'auto': True}])
        self.assertEqual(got['hype_end'], {'text': 'speed (made) his day', 'emoji': '🥹'})
        self.assertEqual(got['hype_stage'], [{'at': 3.0, 'dur': 2.0, 'text': 'STARTS RECORDING'}])
        self.assertEqual(got['hype_span'], 6.0)
        self.assertEqual(hype.settings({'hype': True, 'hype_end': {'text': ''}})['hype_end'], {'text': '', 'emoji': ''})

    def test_music_in_mood_folder(self):
        for name in ('Funny/Track (Remix) #2.mp3', 'Dark Vibe/x.wav', 'Night Drive.mp3', 'BEST/a&b, c.flac'):
            with self.subTest(name=name):
                self.assertEqual(hype.settings({'hype': True, 'hype_music': name})['hype_music'], name)
        self.assertEqual(hype.settings({'hype': True, 'hype_music': 'none'})['hype_music'], 'none')
        self.assertEqual(hype.settings({'hype': True})['hype_music'], 'auto')

    def test_double_dots_inside_a_name_are_fine(self):
        # real library tracks: only a whole '.' or '..' part could climb out of data/sounds/music
        for name in ('Emotional/lucid..mp3', 'Instrumental Reflection/Gibran Alcocer - Idea 22 [Sped up] Ew..mp3', 'a...b.wav'):
            with self.subTest(name=name):
                self.assertTrue(hype.music_name(name))
                self.assertEqual(hype.settings({'hype': True, 'hype_music': name})['hype_music'], name)
        for name in ('../x.mp3', 'a/../b.mp3', './x.mp3', 'a/./x.mp3', '../a', 'Funny/..', 'x/.hidden.mp3'):
            with self.subTest(name=name):
                self.assertFalse(hype.music_name(name))
        self.assertTrue(hype.sound_name('meme/wow...wav'))
        self.assertTrue(hype.sound_name('my..pack/x.wav'))
        for name in ('../x.wav', 'basic/../x.wav', './x.wav', '../basic.wav', 'basic/..'):
            with self.subTest(name=name):
                self.assertFalse(hype.sound_name(name))

    def test_cue_normalised(self):
        self.assertEqual(hype.cue({'kind': 'zoom', 'at': 1}),
                         {'kind': 'zoom', 'at': 1.0, 'dur': .87, 'sound': None, 'focus': 'middle', 'auto': False})
        self.assertEqual(hype.cue({'kind': 'flash', 'at': 1, 'color': '#ffe600'})['color'], '#FFE600')
        self.assertEqual(hype.cue({'kind': 'flash', 'at': 1})['color'], '#FFFFFF')
        self.assertEqual(hype.cue({'kind': 'emoji', 'at': 1})['emoji'], '😂')
        self.assertEqual(hype.cue({'kind': 'shake', 'at': 0, 'dur': 3}),
                         {'kind': 'shake', 'at': 0.0, 'dur': 3.0, 'sound': None, 'auto': False})
        self.assertEqual(hype.cue({'kind': 'zoom', 'at': 1, 'focus': 'face', 'sound': 'meme pack/vine-boom_2.mp3'})['sound'],
                         'meme pack/vine-boom_2.mp3')

    def test_rejects_bad_values(self):
        bad = [{'hype': 'yes'}, {'hype_level': 'huge'}, {'hype_famous': 1},
               {'hype_music': '../x.mp3'}, {'hype_music': 'a/b/c.mp3'}, {'hype_music': 'song.exe'},
               {'hype_music': '/x.mp3'}, {'hype_music': '\\x.mp3'}, {'hype_music': 'C:x.mp3'}, {'hype_music': 'a/../b.mp3'},
               {'hype_music': 'Funny/'}, {'hype_music': 'Funny\\x.mp3'}, {'hype_music': 3},
               {'hype_cues': 'x'}, {'hype_cues': [{'kind': 'boom', 'at': 1}]}, {'hype_cues': [{'kind': 'zoom', 'at': -1}]},
               {'hype_cues': [{'kind': 'zoom', 'at': math.nan}]}, {'hype_cues': [{'kind': 'zoom', 'at': i} for i in range(61)]},
               {'hype_cues': [{'kind': 'zoom', 'at': 1, 'sound': '../../x.wav'}]},
               {'hype_cues': [{'kind': 'emoji', 'at': 1, 'emoji': '🍕'}]},
               {'hype_stage': [{'at': i, 'dur': 1, 'text': 'X'} for i in range(4)]},
               {'hype_caps': {'title': 'x'}}]
        for extra in bad:
            for on in (True, False):
                body = {'hype': on, **extra} if 'hype' not in extra else extra
                with self.subTest(body=body), self.assertRaises(ValueError):
                    hooks.settings(body)

    def test_messages(self):
        cases = [({'hype': 'yes'}, 'Hype edit must be on or off.'),
                 ({'hype_level': 'huge'}, 'Choose Light, Medium or Max for Hype edit.'),
                 ({'hype_famous': 1}, '"Allow famous meme sounds" must be on or off.'),
                 ({'hype_music': 'song.exe'}, 'Choose a music track from data/sounds/music, Auto or None.'),
                 ({'hype_cues': [{'kind': 'zoom', 'at': i} for i in range(61)]}, 'Use at most 60 Hype effects on a clip.'),
                 ({'hype_cues': [{'kind': 'boom', 'at': 1}]}, 'Check the Hype effects: one of them is not valid.'),
                 ({'hype_stage': [{'at': i, 'dur': 1, 'text': 'X'} for i in range(4)]}, 'Check the stage directions.'),
                 ({'hype_caps': {'title': 'x'}}, 'Check the saved captions for Hype edit.')]
        for body, message in cases:
            with self.subTest(body=body):
                with self.assertRaises(ValueError) as caught:
                    hype.settings(body)
                self.assertEqual(str(caught.exception), message)

    def test_ai_never_raises(self):
        empty = {'emoji': {}, 'stage': [], 'chat': []}
        for junk in ('junk', None, 3, [], {'emoji': 'x', 'stage': 'y', 'chat': 'z'}, {'chat': [math.inf, math.nan, True]}):
            with self.subTest(junk=junk):
                self.assertEqual(hype.sanitize_ai(junk), empty)
        self.assertEqual(hype.sanitize_ai({'emoji': {'LOL': '😂', 'x': '🍕'}, 'stage': ['*starts recording*', 'x' * 50], 'chat': [3, 'a', -1]}),
                         {'emoji': {'lol': '😂'}, 'stage': ['STARTS RECORDING', 'X' * 30], 'chat': [3.0]})
        many = hype.sanitize_ai({'emoji': {f'w{i}': '🔥' for i in range(20)}, 'stage': ['A'] * 9, 'chat': list(range(30))})
        self.assertEqual((len(many['emoji']), len(many['stage']), len(many['chat'])), (8, 3, 10))
        self.assertEqual(hype.settings({'hype': True, 'hype_ai': 'junk'})['hype_ai'], empty)


class OffIsByteIdentical(unittest.TestCase):
    def test_off_byte_identical(self):
        golden = json.loads(GOLDEN.read_text(encoding='utf-8'))
        self.assertEqual(set(golden), set(GOLDEN_BODIES))
        for name, body in GOLDEN_BODIES.items():
            variants = (body, {**body, 'hype': False},
                        {**body, 'hype': False, 'hype_level': 'max', 'hype_cues': [{'kind': 'zoom', 'at': 1.0}],
                         'hype_end': {'text': 'X', 'emoji': '😂'}, 'hype_music': 'none'})
            for i, variant in enumerate(variants):
                with self.subTest(name=name, variant=i), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
                    got = capture(variant, d)
                    self.assertEqual(got['cmd'], golden[name]['cmd'])
                    self.assertEqual(got['ass'], golden[name]['ass'])


if __name__ == '__main__':
    unittest.main()
