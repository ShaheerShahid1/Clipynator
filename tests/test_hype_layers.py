"""Task 5: the Hype effect maths (zoom, shake, emoji pop envelopes, emoji box) and the cached Pillow layers
(emoji pop, speed lines, ending card)."""
import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import frames
import hype
import hype_fx

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
    FFMPEG = subprocess.run(['ffmpeg', '-version'], capture_output=True).returncode == 0
except Exception:      # noqa: BLE001
    FFMPEG = False

EMOJI_FONT = frames.EMOJI.exists()


def cue(kind, at):
    return hype.cue({'kind': kind, 'at': at})


class Maths(unittest.TestCase):
    def test_pop_and_alpha(self):
        for t, want in ((0, 0), (.09, 1.2 * math.sin(math.pi / 4)), (.18, 1.2), (.24, 1.1), (.30, 1.0), (.5, 1.0)):
            self.assertAlmostEqual(hype_fx.pop_scale(t), want, delta=1e-6, msg=t)
        self.assertEqual(hype_fx.pop_scale(-.1), 0)
        for t, want in ((.5, 1), (.825, .5), (.9, 0), (0, 1), (-.01, 0), (1.2, 0)):
            self.assertAlmostEqual(hype_fx.emoji_alpha(t), want, delta=1e-6, msg=t)

    def test_zoom_value(self):
        cues = [cue('zoom', 1.0)]
        for t, want in ((.9, 1.0), (1.06, 1 + .18 * math.sin(math.pi / 4)), (1.12, 1.18), (1.5, 1.18), (1.745, 1.09),
                        (1.87, 1.0)):
            self.assertAlmostEqual(hype_fx.zoom_value(cues, t), want, delta=1e-6, msg=t)
        shake = [cue('shake', 3.0)]
        self.assertAlmostEqual(hype_fx.zoom_value(shake, 3.2), 1.06, delta=1e-9)
        self.assertAlmostEqual(hype_fx.zoom_value(shake, 2.9), 1.0, delta=1e-9)
        dx, dy = hype_fx.shake_offset(shake, 3.0 + 1 / 56, 1080)
        self.assertAlmostEqual(dx, 27 * (1 - (1 / 56) / .4), delta=1e-6)
        self.assertAlmostEqual(dy, 1080 * .015 * math.sin(2 * math.pi * 11 / 56) * (1 - (1 / 56) / .4), delta=1e-6)
        self.assertEqual(hype_fx.shake_offset(shake, 3.4, 1080), (0, 0))
        self.assertEqual(hype_fx.shake_offset(shake, 2.9, 1080), (0, 0))
        self.assertEqual(hype_fx.zoom_value([], 1.0), 1.0)
        self.assertEqual(hype_fx.zoom_value([cue('flash', 1.0), cue('emoji', 1.0)], 1.1), 1.0)

    def test_zoom_and_shake_follow_the_cue_length(self):
        short = [{**cue('zoom', 1.0), 'dur': .3}]           # hype.fit shortened it: the zoom stops with the cue
        self.assertAlmostEqual(hype_fx.zoom_value(short, 1.2), 1.18, delta=1e-9)
        self.assertEqual(hype_fx.zoom_value(short, 1.35), 1.0)
        long_shake = [{**cue('shake', 1.0), 'dur': 2.0}]    # never longer than its own .4 s curve
        self.assertEqual(hype_fx.zoom_value(long_shake, 1.6), 1.0)
        self.assertEqual(hype_fx.shake_offset(long_shake, 1.6, 1080), (0, 0))

    def test_constants(self):
        self.assertEqual((hype_fx.VERSION, hype_fx.ZOOM, hype_fx.SHAKE_ZOOM, hype_fx.SHAKE_AMP, hype_fx.FLASH_ALPHA,
                          hype_fx.CARD_DIM, hype_fx.CARD_SAT, hype_fx.ACCENT), (2, .18, 1.06, .025, .45, .55, .5, '#FFE600'))

    def test_emoji_box(self):
        self.assertEqual(hype_fx.emoji_box(1450, 1080, 1920, 0), (238, 276, 216))
        self.assertEqual(hype_fx.emoji_box(1450, 1080, 1920, 1)[0], 562)
        self.assertEqual(hype_fx.emoji_box(614, 1080, 1920, 0)[1], 1198)
        self.assertEqual(hype_fx.emoji_box(614, 1080, 1920, 3), (562, 1198, 216))


def alpha(im):
    return np.asarray(im)[..., 3]


@unittest.skipUnless(EMOJI_FONT, 'needs the Segoe UI Emoji font')
class EmojiLayer(unittest.TestCase):
    def test_emoji_frames(self):
        fr = hype_fx.emoji_frames('😂', 216, 30)
        self.assertEqual(len(fr), 27)
        self.assertEqual(hype_fx.emoji_pad(216), 27)
        self.assertTrue(all(im.size == (270, 270) and im.mode == 'RGBA' for im in fr))   # the box plus the pad each side
        self.assertEqual(alpha(fr[0]).max(), 0)
        x0, y0, x1, y1 = fr[15].getchannel('A').getbbox()
        self.assertLess(abs((x1 - x0) - 216), 21.6)
        self.assertLess(abs((x0 + x1) / 2 - 135), 2)                    # centred on the emoji box centre
        self.assertLess(alpha(fr[26]).max(), 80)
        widest = max(im.getchannel('A').getbbox()[2] - im.getchannel('A').getbbox()[0] for im in fr[1:])
        self.assertGreater(widest, 1.15 * 216 * hype_fx.EMOJI_FILL * .98)   # the 1.2 overshoot is drawn whole ...
        for i, im in enumerate(fr):                                       # ... never cut by the layer's edge
            a = alpha(im)
            self.assertEqual(max(a[0].max(), a[-1].max(), a[:, 0].max(), a[:, -1].max()), 0, i)
        rgb = np.asarray(fr[15])[..., :3][alpha(fr[15]) > 200]
        self.assertGreater(rgb[:, 0].mean(), 150)       # drawn in colour (the yellow face), not a black glyph
        with mock.patch.object(frames, 'EMOJI', Path('Z:/missing/seguiemj.ttf')):
            self.assertIsNone(hype_fx.emoji_frames('😂', 216, 30))

    def test_every_emoji_draws(self):
        for e in hype.EMOJI:
            fr = hype_fx.emoji_frames(e, 120, 25)
            self.assertIsNotNone(fr, e)
            self.assertGreater(alpha(fr[10]).max(), 200, e)


class SpeedLayer(unittest.TestCase):
    def test_speed_frames(self):
        fr = hype_fx.speed_frames(1080, 1920, 30, 0)
        self.assertEqual(len(fr), 11)
        Y, X = np.mgrid[0:1920, 0:1080]
        disc = (X + .5 - 540) ** 2 + (Y + .5 - 960) ** 2 <= 300 ** 2
        for i, im in enumerate(fr):
            self.assertEqual(im.size, (1080, 1920))
            self.assertEqual(alpha(im)[disc].max(), 0, i)
        self.assertGreater((alpha(fr[5]) > 100).mean(), .02)
        self.assertLess(alpha(fr[-1]).max(), 60)
        px = np.asarray(fr[5])[alpha(fr[5]) > 200][:, :3].astype(int)
        red = (px[:, 0] == 255) & (px[:, 1] < 80) & (px[:, 2] < 80)
        core = np.all(px > 220, -1)
        self.assertGreater(red.mean(), .2)                       # red needles (#FF2B2B) ...
        self.assertGreater(core.mean(), .05)                     # ... with a white core
        other = hype_fx.speed_frames(1080, 1920, 30, 1)
        self.assertFalse(np.array_equal(alpha(fr[5]), alpha(other[5])))
        again = hype_fx.speed_frames(1080, 1920, 30, 0)
        self.assertTrue(np.array_equal(alpha(fr[5]), alpha(again[5])))

    def test_landscape(self):
        fr = hype_fx.speed_frames(1920, 1080, 60, 2)
        self.assertEqual(len(fr), 21)
        self.assertGreater((alpha(fr[8]) > 100).mean(), .02)


class CardLayer(unittest.TestCase):
    def test_card_image(self):
        im = hype_fx.card_image('speed made his day', '🥹', 1080, 1920)
        self.assertEqual((im.size, im.mode), ((1080, 1920), 'RGBA'))
        a = np.asarray(im)
        self.assertEqual(a[10, 10, 3], 0)
        green = (a[..., 3] == 255) & np.all(a[..., :3] == hype_fx.CARD_COLOUR, -1)      # the line: solid green ...
        self.assertGreater(green.mean(), .002)
        glow = (a[..., 3] > 0) & (a[..., 3] < 200) & (a[..., 1] > a[..., 0] + 60)          # ... with a green glow around it
        self.assertGreater(glow.mean(), .002)
        self.assertFalse(np.any((a[..., 3] == 255) & np.all(a[..., :3] == 0, -1)), 'no black outline')
        x0, y0, x1, y1 = im.getchannel('A').getbbox()
        self.assertTrue(y0 < .45 * 1920 < y1)

    @unittest.skipUnless(EMOJI_FONT, 'needs the Segoe UI Emoji font')
    def test_card_emoji_above(self):
        text = np.asarray(hype_fx.card_image('speed made his day', '', 1080, 1920))[..., 3] > 0
        both = np.asarray(hype_fx.card_image('speed made his day', '🥹', 1080, 1920))[..., 3] > 0
        emoji = both & ~text
        ys, xs = np.nonzero(emoji)
        solid = np.asarray(hype_fx.card_image('speed made his day', '', 1080, 1920))[..., 3] > 200     # the letters, not the glow
        top_of_text = np.nonzero(solid.any(1))[0][0]
        self.assertLess(ys.max(), top_of_text)                   # wholly above the line, with a gap
        self.assertGreater(top_of_text - ys.max(), 10)
        self.assertLess(abs(ys.max() - ys.min() + 1 - .11 * 1080), .03 * 1080)    # about .11 W tall
        self.assertLess(abs((xs.min() + xs.max()) / 2 - 540), 3)  # centred

    @unittest.skipUnless(EMOJI_FONT, 'needs the Segoe UI Emoji font')
    def test_burst_shrinks_and_fades(self):
        fr = hype_fx.burst_frames('😂', 119, 30)
        self.assertEqual(len(fr), 15)                                        # .5 s at 30 fps
        self.assertEqual(fr[0].size, (math.ceil(2.6 * 119),) * 2)
        alpha = [np.asarray(f)[..., 3] for f in fr]
        extent = [int((x > 8).any(0).sum()) for x in alpha]
        self.assertGreater(extent[0], extent[10])                            # shrinks ...
        self.assertGreater(alpha[0].max(), alpha[10].max())                  # ... and fades
        self.assertLessEqual(alpha[0].max(), round(.7 * 255) + 1)            # never solid: a soft glow behind the line
        self.assertIsNone(hype_fx.burst_frames('', 119, 30))

    def test_card_odd_text(self):
        for text in ('दादी गेम', '', '   '):
            self.assertIsNone(hype_fx.card_image(text, '😂', 1080, 1920), text)
        for text in ('"WOW" 😂', '🔥🔥', 'this is a much longer ending line that keeps going and going ok'):
            im = hype_fx.card_image(text, '😂', 1080, 1920)
            self.assertIsNotNone(im, text)
            x0, y0, x1, y1 = im.getchannel('A').getbbox()
            self.assertTrue(0 < x0 and x1 < 1080 and 0 < y0 and y1 < 1920, (text, (x0, y0, x1, y1)))

    def test_card_without_emoji_font(self):
        with mock.patch.object(frames, 'EMOJI', Path('Z:/missing/seguiemj.ttf')):
            im = hype_fx.card_image('so good', '😂', 1080, 1920)
        self.assertIsNotNone(im)
        self.assertIsNotNone(im.getchannel('A').getbbox())


def probe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries',
                          'stream=pix_fmt,nb_read_frames,width,height', '-of', 'json', str(path)],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)['streams'][0]


@unittest.skipUnless(FFMPEG, 'needs ffmpeg')
class Cache(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.data, True)

    @unittest.skipUnless(EMOJI_FONT, 'needs the Segoe UI Emoji font')
    def test_emoji_cache(self):
        with mock.patch.object(hype_fx, 'emoji_frames', wraps=hype_fx.emoji_frames) as draw:
            a = hype_fx.render_emoji('😂', 216, 30, self.data)
            b = hype_fx.render_emoji('😂', 216, 30, self.data)
            c = hype_fx.render_emoji('😂', 216, 60, self.data)
        self.assertEqual(draw.call_count, 2)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(Path(a).parent, self.data / 'hype_cache')
        self.assertEqual(Path(a).suffix, '.mov')
        info = probe(a)
        self.assertEqual((info['pix_fmt'], int(info['nb_read_frames']), info['width']), ('argb', 27, 270))
        self.assertEqual(sorted(p.suffix for p in (self.data / 'hype_cache').iterdir()), ['.mov', '.mov'])   # no temp left
        with mock.patch.object(frames, 'EMOJI', Path('Z:/missing/seguiemj.ttf')):
            self.assertIsNone(hype_fx.render_emoji('💀', 216, 30, self.data))

    def test_speed_cache(self):
        with mock.patch.object(hype_fx, 'speed_frames', wraps=hype_fx.speed_frames) as draw:
            a = hype_fx.render_speed(540, 960, 30, 0, self.data)
            b = hype_fx.render_speed(540, 960, 30, 0, self.data)
            c = hype_fx.render_speed(540, 960, 30, 1, self.data)
        self.assertEqual(draw.call_count, 2)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        info = probe(a)
        self.assertEqual((info['pix_fmt'], int(info['nb_read_frames']), info['height']), ('argb', 11, 960))

    def test_card_cache(self):
        with mock.patch.object(hype_fx, 'card_image', wraps=hype_fx.card_image) as draw:
            a = hype_fx.render_card('so good', '😂', 1080, 1920, self.data)
            b = hype_fx.render_card('so good', '😂', 1080, 1920, self.data)
            c = hype_fx.render_card('too good', '😂', 1080, 1920, self.data)
            self.assertIsNone(hype_fx.render_card('दादी', '😂', 1080, 1920, self.data))
        self.assertEqual(draw.call_count, 3)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(Path(a).suffix, '.png')
        info = probe(a)
        self.assertEqual((info['width'], info['height']), (1080, 1920))
        self.assertIn(info['pix_fmt'], ('rgba', 'rgba64be'))

    def test_hit_touches_mtime(self):
        import os
        path = Path(hype_fx.render_speed(270, 480, 24, 2, self.data))
        os.utime(path, (1_000_000, 1_000_000))
        with mock.patch.object(hype_fx, 'speed_frames', side_effect=AssertionError('drawn again')):
            self.assertEqual(hype_fx.render_speed(270, 480, 24, 2, self.data), str(path))
        self.assertGreater(path.stat().st_mtime, 1_000_000)


if __name__ == '__main__':
    unittest.main()
