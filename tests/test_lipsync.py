import sys, unittest
from pathlib import Path
from unittest import mock
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import lipsync, modes

FPS = lipsync.FPS
FACE = (50, 50, 40)          # face centre x, y and size inside the facecam box


def words(spans):
    """[(start, end, text)] -> word dicts, one word every 0.3 s inside each span."""
    out = []
    for a, b, text in spans:
        for i, t in enumerate(text.split()):
            out.append({'start': a + i * .3, 'end': a + i * .3 + .25, 'text': t})
    return out


def track(seconds, talking):
    """Lip movement per frame: high inside the `talking` (start, end) spans, near zero elsewhere."""
    m = np.full(seconds * FPS, .002)
    for a, b in talking:
        m[int(a * FPS):int(b * FPS)] = np.tile([.08, .01], int((b - a) * FPS) // 2 + 1)[:int(b * FPS) - int(a * FPS)]
    return m


class StreamerOnly(unittest.TestCase):
    def run_with(self, ws, tracks, face=FACE):
        tracks = list(tracks)
        with mock.patch.object(lipsync, 'available', return_value=True), \
                mock.patch.object(lipsync, '_face_extent', return_value=face), \
                mock.patch.object(lipsync, '_cached_track', side_effect=lambda *a: tracks.pop(0) if len(tracks) > 1 else tracks[0]):
            return lipsync.streamer_only(ws, 'src.mp4', 0, 30, (0, 0, 100, 100), '.')

    def test_dropped_only_when_every_crop_agrees(self):
        ws = words([(1, 3, 'bring your booty behind'), (10, 12, 'what tapes'), (20, 22, 'we got to go'), (25, 27, 'oh my god')])
        same = track(30, [(1, 3), (20, 22)])                                   # 'what tapes' and 'oh my god' still
        other = track(30, [(1, 3), (20, 22), (25, 27)])                        # one crop thinks 'oh my god' was spoken
        kept, info = self.run_with(ws, [same, same, other])
        self.assertEqual(' '.join(w['text'] for w in kept), 'bring your booty behind we got to go oh my god')
        self.assertTrue(info['used'])
        self.assertEqual((info['dropped_words'], info['crops']), (2, len(lipsync.CROPS)))

    def test_no_face_keeps_everything(self):
        ws = words([(1, 3, 'one two'), (10, 12, 'three four'), (20, 22, 'five six')])
        kept, info = self.run_with(ws, [track(30, [(1, 3)])], face=None)
        self.assertEqual(kept, ws)
        self.assertFalse(info['used'])

    def test_never_drops_most_of_the_clip(self):
        ws = words([(1, 3, 'a b c d'), (10, 12, 'e f g h'), (20, 22, 'i j')])
        kept, info = self.run_with(ws, [track(30, [(20, 22)])])               # only the last 2 of 10 words look spoken
        self.assertEqual(kept, ws)
        self.assertIn('skipped', info)

    def test_crops_stay_inside_the_facecam(self):
        for f in lipsync.CROPS:
            x, y, w, h = lipsync._crop((10, 20, 100, 60), (15, 25, 50), f)    # face near the top-left corner
            self.assertTrue(x >= 10 and y >= 20 and x + w <= 110 and y + h <= 80, (f, x, y, w, h))

    def test_off_without_model(self):
        ws = words([(1, 3, 'a b')])
        with mock.patch.object(lipsync, 'available', return_value=False):
            self.assertEqual(lipsync.streamer_only(ws, 'x', 0, 5, (0, 0, 1, 1), '.')[0], ws)

    def test_is_off_by_default_in_every_mode(self):
        self.assertFalse(any(modes.resolve(m)['streamer_only'] for m in modes.MODES))


if __name__ == '__main__':
    unittest.main()
