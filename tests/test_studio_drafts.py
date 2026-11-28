"""Studio drafts: save, update in place (autosave), list newest first, reopen, delete, refuse broken input."""
import json, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi import FastAPI, HTTPException
import timeline

ROWS = [{'id': 'a1', 'start': 2, 'end': 6, 'label': 'One'}, {'id': 'b2', 'start': 0, 'end': 4, 'speed': 2, 'freeze': 1}]


class Drafts(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        app = FastAPI()
        timeline.attach(app, self.d, {}, lambda p: {'duration': 10})
        self.ep = {(r.path, tuple(sorted(r.methods))): r.endpoint for r in app.routes if hasattr(r, 'methods')}
        self.save = self.ep[('/studio/drafts', ('POST',))]
        self.list = self.ep[('/studio/drafts', ('GET',))]
        self.get = self.ep[('/studio/drafts/{did}', ('GET',))]
        self.delete = self.ep[('/studio/drafts/{did}/delete', ('POST',))]

    def test_save_then_autosave_updates_the_same_draft(self):
        first = self.save({'title': 'Top 5 GTA', 'rows': ROWS, 'music': 'm9', 'music_name': 'beat.mp3'})
        self.assertEqual((first['pieces'], first['seconds']), (2, 7.0))           # 4 s + 4 s at 2x + 1 s freeze
        time.sleep(.01)
        again = self.save({'id': first['id'], 'title': 'Top 5 GTA', 'rows': ROWS[:1]})
        self.assertEqual(again['id'], first['id'])
        self.assertEqual(len(self.list()), 1)
        d = self.get(first['id'])
        self.assertEqual((d['rows'], d['title']), (ROWS[:1], 'Top 5 GTA'))
        self.assertGreater(d['updated'], d['created'])

    def test_list_is_newest_first_and_delete_removes(self):
        a = self.save({'title': 'A', 'rows': ROWS}); time.sleep(.01)
        b = self.save({'title': 'B', 'rows': []})
        self.assertEqual([x['title'] for x in self.list()], ['B', 'A'])
        self.assertEqual(self.list()[0]['first'], None)                          # an empty draft has no thumbnail
        self.delete(a['id'])
        self.assertEqual([x['id'] for x in self.list()], [b['id']])
        with self.assertRaises(HTTPException):
            self.get(a['id'])

    def test_broken_input_is_refused(self):
        for bad in ({'rows': 'x'}, {'rows': [{'id': '../x'}]}, {'rows': [{}] * 3}, {'id': '../../x', 'rows': []}, {'rows': [{'id': 'a'}] * 241}):
            with self.assertRaises(HTTPException):
                self.save(bad)
        with self.assertRaises(HTTPException):
            self.get('..')
        self.assertEqual(self.save({'rows': [], 'music': '../evil'})['title'], 'Untitled video')
        self.assertIsNone(json.loads(next((self.d / 'studio_drafts').glob('*.json')).read_text())['music'])


if __name__ == '__main__':
    unittest.main()
