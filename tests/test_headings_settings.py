import json, pathlib, tempfile, unittest
import captions, creators, headings, hooks, reedit

GOLDEN = pathlib.Path(__file__).parent / 'fixtures' / 'hook_ass_golden.txt'
WORDS = [{'start': .2, 'end': .6, 'text': 'granny'}, {'start': .6, 'end': 1.0, 'text': 'is'}, {'start': 1.0, 'end': 1.5, 'text': 'chasing'}]
EXTRA = {'hook_in': 'drop', 'hook_pos': 'middle', 'hook_key': 'GTA', 'hook_c1': '#000000', 'hook_c2': '#123456', 'hook_size': 1.4}


def ass(look, text, w, h, bg, extra=None):
    with tempfile.TemporaryDirectory() as d:
        appearance = {'hook_style': look, 'hook_background': bg, **(extra or {})}
        captions.write(WORDS, 'karaoke', pathlib.Path(d), 'g', hook=text, position=1450, hook_y=300, width=w, height=h, appearance=appearance)
        return (pathlib.Path(d) / 'g.ass').read_text(encoding='utf-8', newline='').replace('\r\n', '\n')


class HeadingSettings(unittest.TestCase):
    def test_keys_and_defaults(self):
        self.assertEqual(headings.KEYS, ('hook_in', 'hook_pos', 'hook_key', 'hook_c1', 'hook_c2', 'hook_size'))
        self.assertEqual(headings.DEFAULTS, {'hook_in': 'pop', 'hook_pos': 'under_cam', 'hook_key': '', 'hook_c1': '#FFE600',
                                             'hook_c2': '#FF3D6E', 'hook_size': 1.0})

    def test_old_or_absent_is_none(self):
        self.assertIsNone(headings.settings({}))
        for look in headings.OLD_LOOKS:
            self.assertIsNone(headings.settings({'hook_style': look}))

    def test_new_look_filled(self):
        self.assertEqual(headings.settings({'hook_style': 'glass'}), {'hook_style': 'glass', **headings.DEFAULTS})
        self.assertEqual(headings.settings({'hook_style': 'glass', 'hook_c1': '#abcdef'})['hook_c1'], '#ABCDEF')
        self.assertEqual(headings.settings({'hook_style': 'glass', 'hook_size': '1.25'})['hook_size'], 1.25)

    def test_rejects_bad_values(self):
        for body in ({'hook_style': 'rainbow'}, {'hook_in': 'spin'}, {'hook_pos': 'top'}, {'hook_c1': 'red'},
                     {'hook_size': .6}, {'hook_size': 1.5}, {'hook_size': 'big'}, {'hook_style': 'impact', 'hook_in': 'spin'}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                hooks.settings(body)

    def test_key_cleaned(self):
        key = headings.settings({'hook_style': 'glass', 'hook_key': '{GTA}' * 10})['hook_key']
        self.assertLessEqual(len(key), 30)
        self.assertNotIn('{', key)
        self.assertNotIn('}', key)

    def test_keys_flow_everywhere(self):
        for key in headings.KEYS:
            self.assertIn(key, hooks.KEYS)
            self.assertIn(key, reedit.CHANGE_KEYS)
            self.assertIn(key, creators.OPT_KEYS)


class OldLooksFrozen(unittest.TestCase):
    def test_old_looks_byte_identical(self):
        golden = json.loads(GOLDEN.read_text(encoding='utf-8'))
        self.assertEqual(len(golden), 72)
        for key, expected in golden.items():
            look, text, w, h, bg = key.split('|')
            for extra in (None, EXTRA):
                with self.subTest(key=key, extra=bool(extra)):
                    self.assertEqual(ass(look, text, int(w), int(h), bg == 'True', extra), expected.replace('\r\n', '\n'))

    def test_undrawable_new_look_uses_fallback(self):
        for new in headings.NEW_LOOKS:
            with self.subTest(look=new):
                got = hooks.events(['दादी GTA में'], 1080, 1920, 300, 1, {'hook_style': new})
                self.assertTrue(got)
                self.assertEqual(got, hooks.events(['दादी GTA में'], 1080, 1920, 300, 1, {'hook_style': headings.FALLBACK[new]}))


if __name__ == '__main__':
    unittest.main()
