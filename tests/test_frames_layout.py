import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import layouts

GOLDEN = json.loads((Path(__file__).parent / 'fixtures' / 'render_graph_golden.json').read_text())
RECTS = [(0, 0, 640, 360), (100, 0, 1180, 720)]


class FramesLayoutTests(unittest.TestCase):
    def test_no_frame_is_byte_identical(self):
        for key, expected in GOLDEN.items():
            name, w, h, cf = key.split('|', 3)
            w, h = int(w), int(h)
            self.assertEqual(layouts.render_graph(name, RECTS, .32, w, h, cf), expected, key)
            self.assertEqual(layouts.render_graph(name, RECTS, .32, w, h, cf, frame=None), expected, key)

    def test_card_geometry(self):
        stack = layouts.geometry('stack', card=True)
        self.assertEqual(stack['layers'][0], {'source': 'game', 'x': 0, 'y': 614, 'w': 1080, 'h': 1306})   # game keeps its own section
        self.assertEqual(layouts.geometry('bottom', card=True)['layers'][0], {'source': 'game', 'x': 0, 'y': 0, 'w': 1080, 'h': 1306})
        self.assertEqual(layouts.geometry('side', card=True)['layers'][0], {'source': 'game', 'x': 344, 'y': 0, 'w': 736, 'h': 1920})
        self.assertEqual(stack['layers'][1], {'source': 'cam', 'x': 42, 'y': 42, 'w': 996, 'h': 530})
        bottom = layouts.geometry('bottom', card=True)
        self.assertEqual(bottom['layers'][1]['y'], 1920 - 614 + 42)
        side = layouts.geometry('side', card=True)
        self.assertEqual(side['layers'][1]['w'], 344 - 84)

    def test_card_fits_every_aspect(self):
        for w, h in layouts.ASPECTS.values():
            for name in ('stack', 'bottom', 'side'):
                cam = layouts.geometry(name, width=w, height=h, card=True)['layers'][1]
                self.assertEqual(cam['source'], 'cam')
                self.assertTrue(cam['w'] > 0 and cam['h'] > 0)
                self.assertTrue(cam['w'] % 2 == 0 and cam['h'] % 2 == 0)
                self.assertTrue(cam['x'] >= 0 and cam['y'] >= 0 and cam['x'] + cam['w'] <= w and cam['y'] + cam['h'] <= h, (name, w, h))

    def test_card_false_unchanged(self):
        for name, *_ in layouts.CATALOG:
            self.assertEqual(layouts.geometry(name, card=False), layouts.geometry(name))

    def test_rounded_cam_chain(self):
        g = layouts.render_graph('stack', RECTS, frame={'card': True, 'radius': 60})
        self.assertEqual(g.count('[fmask]alphamerge'), 1)
        self.assertIn('overlay=42:42', g)
        self.assertNotIn('fmask', layouts.render_graph('circle', RECTS, frame={'card': False, 'radius': 0}))
        self.assertIn('fmask', layouts.render_graph('pip_tr', RECTS, frame={'card': False, 'radius': 60}))


if __name__ == '__main__':
    unittest.main()
