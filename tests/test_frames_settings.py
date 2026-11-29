import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import frames, hooks, reedit, creators


class FrameSettingsTests(unittest.TestCase):
    def test_absent_or_none_is_none(self):
        for body in ({}, {'frame_style': ''}, {'frame_style': 'none'}):
            self.assertIsNone(frames.settings(body))

    def test_defaults_filled(self):
        fs = frames.settings({'frame_style': 'neon'})
        self.assertEqual(set(fs), set(frames.KEYS))
        self.assertEqual(len(frames.KEYS), 11)
        self.assertEqual(fs['frame_c1'], '#39F3FF')
        self.assertEqual(fs['frame_thickness'], 4)
        self.assertIs(fs['frame_name'], False)

    def test_rejects_bad_values(self):
        for bad in ({'frame_style': 'x'}, {'frame_c1': 'red'}, {'frame_thickness': 0}, {'frame_thickness': 11},
                    {'frame_glow': 41}, {'frame_radius': -1}, {'frame_speed': 0.2}, {'frame_speed': 2.6},
                    {'frame_name': 'yes'}, {'frame_name_pos': 'top'}, {'frame_live': 1}):
            with self.assertRaises(ValueError, msg=str(bad)):
                frames.settings({'frame_style': 'neon', **bad} if 'frame_style' not in bad else bad)

    def test_name_text_cleaned(self):
        text = frames.settings({'frame_style': 'neon', 'frame_name_text': '{a}' * 20})['frame_name_text']
        self.assertLessEqual(len(text), 30)
        self.assertNotIn('{', text)

    def test_layout_frame(self):
        self.assertEqual(frames.layout_frame({'frame_style': 'neon', 'frame_radius': 16}, 'stack', 1080), {'card': True, 'radius': 0})     # fills its section: square
        self.assertEqual(frames.layout_frame({'frame_style': 'neon', 'frame_radius': 16}, 'pip_tr', 1080), {'card': False, 'radius': 60})
        self.assertEqual(frames.layout_frame({'frame_style': 'neon'}, 'circle', 1080), {'card': False, 'radius': 0})
        self.assertEqual(frames.layout_frame({'frame_style': 'hud'}, 'pip_tr', 1080)['radius'], round(6 * 1080 / 288))
        self.assertIsNone(frames.layout_frame({'frame_style': 'neon', 'template': 'x_dark'}, 'stack', 1080))
        self.assertIsNone(frames.layout_frame({}, 'stack', 1080))

    def test_keys_flow_everywhere(self):
        for key in frames.KEYS:
            self.assertIn(key, hooks.KEYS)
            self.assertIn(key, reedit.CHANGE_KEYS)
            self.assertIn(key, creators.OPT_KEYS)
        with self.assertRaises(ValueError):
            hooks.settings({'frame_style': 'bad'})


if __name__ == '__main__':
    unittest.main()
