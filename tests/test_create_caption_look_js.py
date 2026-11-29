"""Create clips caption look (extras.js) under Node with a stub DOM: new clips carry the chosen look, old clips re-edited
for something else (a trim) get no new caption keys, and every body Make clips / live clipping sends passes caption_look.validate."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import caption_look

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(shutil.which('node'), 'Node.js is not installed')
class CreateCaptionLookTest(unittest.TestCase):
    def test_extras_caption_look_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            presets = Path(tmp) / 'presets.json'
            presets.write_text(json.dumps(caption_look.PRESETS), encoding='utf-8')
            run = subprocess.run(['node', str(ROOT / 'tests' / 'check_create_caption_look.js'), str(presets)],
                                 capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertTrue(run.stdout, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report['failures'], [], run.stderr)
        self.assertEqual(run.returncode, 0, run.stderr)
        for name, body in report['make_bodies'].items():
            with self.subTest(body=name):
                looks = caption_look.validate(body)          # raises on a bad value
                self.assertEqual(looks.get('caption_shadow'), 'off')
        boxed = caption_look.validate(report['make_bodies']['boxed'])
        self.assertEqual({k: boxed[k] for k in caption_look.KEYS if k in caption_look.PRESETS['boxed']},
                         {k: v for k, v in caption_look.PRESETS['boxed'].items() if k in caption_look.KEYS})
        self.assertFalse(set(caption_look.KEYS) & set(report['old_clip_trim_changes']))


if __name__ == '__main__':
    unittest.main()
