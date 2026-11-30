"""Subtitle-drawn headings (box, impact, neon, banner): the emoji is overlaid in colour, and the heading sits under the captions."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import captions  # noqa: E402
import frames  # noqa: E402
import hooks  # noqa: E402

HOOK = 'Speed Spotted Alien in GTAVI? \U0001F47D'
WORDS = [{'start': .2, 'end': .6, 'text': 'the'}, {'start': .6, 'end': 1.2, 'text': 'aliens.'}]
EMOJI_FONT = frames.EMOJI.exists()


def write(d, look, emoji=True, hook=HOOK):
    body = {'hook_style': look, 'hook_duration': 3, **({'hook_emoji': True} if emoji else {})}
    ass, _ = captions.write(WORDS, 'karaoke', Path(d), 'h', hook, position=670, hook_y=690, width=1080, height=1920, appearance=body)
    return (Path(d) / ass).read_text(encoding='utf-8'), body


class Layers(unittest.TestCase):
    def test_the_heading_is_under_the_captions(self):
        with tempfile.TemporaryDirectory() as d:
            text, _ = write(d, 'box', emoji=False)
        heading = [int(m) for m in re.findall(r'Dialogue: (-?\d+),[^,]*,[^,]*,Hook,,', text)]
        caption = [int(m) for m in re.findall(r'Dialogue: (-?\d+),[^,]*,[^,]*,Main,,', text)]
        self.assertTrue(heading and caption)
        self.assertLess(max(heading), min(caption))


@unittest.skipUnless(EMOJI_FONT, 'needs the Segoe UI Emoji font')
class Emoji(unittest.TestCase):
    def test_the_emoji_leaves_the_text_and_becomes_a_sprite(self):
        for look in ('box', 'impact', 'banner', 'neon'):
            with self.subTest(look=look), tempfile.TemporaryDirectory() as d:
                text, body = write(d, look)
                self.assertNotIn('\U0001F47D', text)
                self.assertIn(r'GTAVI? \h\h', text)                      # hard spaces keep its room
                sprites = hooks.sprites(HOOK, 1080, 1920, 690, body, d)
                self.assertEqual(len(sprites), 1)
                png, x, y, seconds = sprites[0]
                self.assertTrue(Path(png).is_file())
                self.assertEqual(seconds, 3)
                self.assertTrue(540 < x < 900 and 690 < y < 1000, (x, y))   # right of the centred second line, inside the heading

    def test_only_an_export_takes_the_emoji_out(self):
        with tempfile.TemporaryDirectory() as d:
            text, _ = write(d, 'box', emoji=False)                       # e.g. the cover image: nobody overlays a sprite there
            self.assertIn('\U0001F47D', text)

    def test_no_sprite_when_there_is_nothing_to_draw(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(hooks.sprites('No emoji here', 1080, 1920, 690, {'hook_style': 'box'}, d), [])
            self.assertEqual(hooks.sprites(HOOK, 1080, 1920, 690, {'hook_style': 'box', 'hook_enabled': False}, d), [])
            self.assertEqual(hooks.sprites(HOOK, 1080, 1920, 690, {'hook_style': 'glass'}, d), [])      # Pillow draws that look, emoji included
            self.assertEqual(hooks.sprites('', 1080, 1920, 690, {'hook_style': 'box'}, d), [])

    def test_marks_follow_the_line_layout(self):
        texts, marks = hooks.emoji_marks(['A \U0001F525 B', 'LAST \U0001F602'], 1080, 100, 72)
        self.assertEqual(len(marks), 2)
        (e1, x1, y1, px), (e2, x2, y2, _) = marks
        self.assertEqual((e1, e2), ('\U0001F525', '\U0001F602'))
        self.assertLess(abs(x1 - 540), 12)                               # the middle of a symmetric line
        self.assertGreater(x2, 540)                                      # at the end of line 2
        self.assertAlmostEqual(y2 - y1, round(72 * captions.FONT_SCALE[captions.HOOK_FONT]), delta=1)   # one line lower
        self.assertIsNone(hooks.emoji_marks(['NO EMOJI'], 1080, 100, 72))


class Page(unittest.TestCase):
    def test_story_clips_and_half_half_are_where_people_look(self):
        bar = (ROOT / 'right-bar.js').read_text(encoding='utf-8')
        self.assertIn("'<h4>Story clips</h4>", bar)
        self.assertIn("setField('stories', b.dataset.story)", bar)
        self.assertIn("press('#half-half')", bar)
        composer = (ROOT / 'composer.js').read_text(encoding='utf-8')
        self.assertIn("' story clip'", composer)
        self.assertIn("'stories'", composer)


if __name__ == '__main__':
    unittest.main()
