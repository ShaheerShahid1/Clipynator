"""Facecam frames: the 9 looks drawn as one transparent loop cycle, clipped to the output, and cached on disk."""
import os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import frames

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
    FFMPEG = subprocess.run(['ffmpeg', '-version'], capture_output=True).returncode == 0
except Exception:      # noqa: BLE001
    FFMPEG = False

CARD = {'x': 42, 'y': 42, 'w': 996, 'h': 530}
SMALL = {'x': 12, 'y': 12, 'w': 264, 'h': 140}          # same card at 288 wide (k = 1): quick to draw
ANIMATED = ('neon', 'ring', 'hud', 'sticker', 'glitch', 'gold', 'duo')


def fs_for(style, **extra):
    return frames.settings({'frame_style': style, **extra})


def px(frame, ox, oy, x, y):
    """Overlay pixel at output position (x, y)."""
    return frame.getpixel((x - ox, y - oy))


class DrawTests(unittest.TestCase):
    def test_every_look_draws(self):
        for style in frames.STYLES[1:]:
            with self.subTest(style=style):
                fs = fs_for(style)
                imgs, ox, oy = frames.draw(fs, CARD, 1080, 1920, 30)
                cycle = frames.cycle_seconds(fs)
                self.assertEqual(len(imgs), 1 if cycle is None else round(cycle * 30))
                sizes = {im.size for im in imgs}
                self.assertEqual(len(sizes), 1)
                self.assertTrue(all(im.mode == 'RGBA' for im in imgs))

    def test_still_looks(self):
        for style in ('glass', 'live'):
            fs = fs_for(style)
            self.assertIsNone(frames.cycle_seconds(fs))
            self.assertEqual(len(frames.draw(fs, CARD, 1080, 1920, 30)[0]), 1)
        fs = fs_for('live', frame_live=True)
        self.assertAlmostEqual(frames.cycle_seconds(fs), 1.2)
        self.assertEqual(len(frames.draw(fs, CARD, 1080, 1920, 30)[0]), round(1.2 * 30))
        self.assertAlmostEqual(frames.cycle_seconds(fs_for('glass', frame_live=True)), 1.2)

    def test_speed(self):
        fs = fs_for('neon', frame_speed=2)
        self.assertAlmostEqual(frames.cycle_seconds(fs), 0.9)
        self.assertEqual(len(frames.draw(fs, CARD, 1080, 1920, 30)[0]), round(0.9 * 30))

    def test_inside_is_clear(self):
        for style in ('neon', 'ring', 'live', 'gold', 'duo'):
            with self.subTest(style=style):
                imgs, ox, oy = frames.draw(fs_for(style), CARD, 1080, 1920, 30)
                for im in (imgs[0], imgs[len(imgs) // 2]):
                    self.assertEqual(px(im, ox, oy, 42 + 498, 42 + 265)[3], 0)

    def test_band_has_colour(self):
        imgs, ox, oy = frames.draw(fs_for('neon', frame_glow=0), CARD, 1080, 1920, 30)
        r, g, b, a = px(imgs[0], ox, oy, 41, 42 + 265)
        self.assertGreater(a, 200)
        for got, want in zip((r, g, b), (57, 243, 255)):
            self.assertLess(abs(got - want), 40)

    def test_it_moves(self):
        for style in ANIMATED:
            with self.subTest(style=style):
                imgs = frames.draw(fs_for(style), SMALL, 288, 512, 30)[0]
                first = imgs[0].tobytes()
                self.assertTrue(any(im.tobytes() != first for im in imgs[1:]))

    def test_loops_without_a_jump(self):
        """The last frame flows into frame 0: it is far closer to frame 0 than the most different frame of the cycle."""
        import numpy as np
        looks = [(s, {}) for s in ('neon', 'ring', 'hud', 'sticker')] + [('glass', {'frame_live': True})]
        for style, extra in looks:
            with self.subTest(style=style):
                imgs = frames.draw(fs_for(style, **extra), SMALL, 288, 512, 30)[0]
                arr = [np.asarray(im.convert('RGBa'), np.float32) for im in imgs]     # what shows: premultiplied
                diff = [float(np.abs(a - arr[0]).mean()) for a in arr]
                self.assertLess(diff[-1], max(diff) / 3)

    def test_sticker_swings_back(self):
        imgs = frames.draw(fs_for('sticker'), SMALL, 288, 512, 30)[0]
        n = len(imgs)
        for i in (5, 20, 40):
            self.assertEqual(imgs[i].tobytes(), imgs[n - i].tobytes())

    def test_overlay_inside_output(self):
        fs = fs_for('neon', frame_glow=40, frame_thickness=10, frame_name=True, frame_name_text='W' * 30)
        for box in (CARD, {'x': 700, 'y': 1300, 'w': 380, 'h': 380}, {'x': 0, 'y': 0, 'w': 1080, 'h': 600}):
            with self.subTest(box=box):
                imgs, ox, oy = frames.draw(fs, box, 1080, 1920, 30)
                w, h = imgs[0].size
                self.assertGreaterEqual(ox, 0)
                self.assertGreaterEqual(oy, 0)
                self.assertLessEqual(ox + w, 1080)
                self.assertLessEqual(oy + h, 1920)

    def test_circle(self):
        box = {'x': 72, 'y': 72, 'w': 486, 'h': 486, 'circle': True}
        imgs, ox, oy = frames.draw(fs_for('neon', frame_glow=0), box, 1080, 1920, 30)
        self.assertGreater(px(imgs[0], ox, oy, 72 + 243, 71)[3], 200)
        self.assertLess(px(imgs[0], ox, oy, 74, 74)[3], 50)

    def test_name_texts(self):
        plain, ox, oy = frames.draw(fs_for('glass'), CARD, 1080, 1920, 30)
        bottom = 42 + 530
        region = (540 - 80 - ox, bottom - oy, 540 + 80 - ox, bottom + 30 - oy)
        base = plain[0].crop(region).tobytes()
        for text in ('Foltyn', '🎮 Foltyn', '🎮', 'W' * 30):
            with self.subTest(text=text):
                if text == '🎮' and not frames.EMOJI.exists():
                    continue            # emoji only: nothing to draw without the emoji font (CI on Linux / macOS)
                imgs, ox2, oy2 = frames.draw(fs_for('glass', frame_name=True), CARD, 1080, 1920, 30, text)
                self.assertEqual((ox2, oy2), (ox, oy))
                self.assertNotEqual(imgs[0].crop(region).tobytes(), base)
        imgs = frames.draw(fs_for('glass', frame_name=True), CARD, 1080, 1920, 30, '')[0]
        self.assertEqual(imgs[0].crop(region).tobytes(), base)
        for pos in ('bottom', 'corner'):        # LIVE pill and both tag places together: no exceptions
            frames.draw(fs_for('neon', frame_name=True, frame_name_pos=pos, frame_live=True), SMALL, 288, 512, 30, '🎮 Foltyn ✨')

    def test_gold_keeps_only_the_held_state(self):
        """Gold's sweep frames are drawn on demand, not all held in memory; only the held state (p >= .6) is reused."""
        import gc, weakref
        imgs = frames.draw(fs_for('gold', frame_speed=.3), SMALL, 288, 512, 30)[0]
        n = len(imgs)
        refs = [weakref.ref(imgs[i]) for i in range(0, int(n * .6) - 1)]
        gc.collect()
        self.assertEqual([r for r in refs if r() is not None], [])
        late = [i for i in range(n) if i / n >= .6]
        self.assertIs(imgs[late[0]], imgs[late[-1]])

    def test_hud_live_has_no_rec(self):
        """HUD with the LIVE pill: the REC pill (same top-left spot) is left out."""
        for live, want in ((False, True), (True, False)):
            with self.subTest(live=live), mock.patch.object(frames, '_pill', wraps=frames._pill) as pill:
                frames.draw(fs_for('hud', frame_live=live), SMALL, 288, 512, 30)[0][0]
                self.assertEqual(any(c.args[0] == 'REC' for c in pill.call_args_list), want)

    def test_name_for(self):
        self.assertEqual(frames.name_for({'frame_name_text': 'Mine', 'uploader': 'up'}, tempfile.gettempdir()), 'Mine')
        with tempfile.TemporaryDirectory() as data:
            self.assertEqual(frames.name_for({'uploader': 'up'}, data), 'up')
            self.assertEqual(frames.name_for({}, data), '')


class CacheTests(unittest.TestCase):
    def test_cache_key(self):
        fs = fs_for('glass')
        with tempfile.TemporaryDirectory() as data, mock.patch.object(frames, 'draw', wraps=frames.draw) as draw:
            a = frames.render(fs, SMALL, 288, 512, 30, data)
            b = frames.render(fs, SMALL, 288, 512, 30, data)
            self.assertEqual(draw.call_count, 1)
            self.assertEqual(a, b)
            self.assertTrue(Path(a.path).is_file())
            c = frames.render(fs, SMALL, 288, 512, 60, data)
            d = frames.render(fs_for('glass', frame_c1='#FF0000'), SMALL, 288, 512, 30, data)
            self.assertEqual(len({a.path, c.path, d.path}), 3)
            self.assertEqual(draw.call_count, 3)

    def test_cache_key_ignores_unused_name_text(self):
        with tempfile.TemporaryDirectory() as data, mock.patch.object(frames, 'draw', wraps=frames.draw) as draw:
            a = frames.render(fs_for('glass', frame_name_text='Neo'), SMALL, 288, 512, 30, data, 'Neo')
            b = frames.render(fs_for('glass', frame_name_text='Trin'), SMALL, 288, 512, 30, data, 'Trin')
            self.assertEqual(a.path, b.path)            # name tag off: the text is not drawn, so the clip is the same
            self.assertEqual(draw.call_count, 1)
            c = frames.render(fs_for('glass', frame_name=True), SMALL, 288, 512, 30, data, 'Neo')
            d = frames.render(fs_for('glass', frame_name=True), SMALL, 288, 512, 30, data, 'Trin')
            self.assertNotEqual(c.path, d.path)
            self.assertEqual(draw.call_count, 3)

    def test_render_never_prunes_its_own_clip(self):
        with tempfile.TemporaryDirectory() as data, mock.patch.object(frames, 'CACHE_CAP', 1):
            old = Path(data) / 'frame_cache' / 'old.png'
            old.parent.mkdir()
            old.write_bytes(b'x' * 64)
            layer = frames.render(fs_for('glass'), SMALL, 288, 512, 30, data)
            self.assertTrue(Path(layer.path).is_file())
            self.assertFalse(old.exists())

    @unittest.skipUnless(FFMPEG, 'needs ffmpeg')
    def test_render_writes_mov_and_png(self):
        with tempfile.TemporaryDirectory() as data:
            fs = fs_for('neon')
            layer = frames.render(fs, SMALL, 288, 512, 30, data)
            self.assertTrue(layer.path.endswith('.mov'))
            self.assertFalse(layer.still)
            out = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries',
                                  'stream=nb_read_frames,pix_fmt', '-of', 'csv=p=0', layer.path], capture_output=True, text=True)
            fmt, count = out.stdout.strip().split(',')
            self.assertEqual(int(count), round(frames.cycle_seconds(fs) * 30))
            self.assertEqual(fmt, 'argb')
            still = frames.render(fs_for('glass'), SMALL, 288, 512, 30, data)
            self.assertTrue(still.path.endswith('.png'))
            self.assertTrue(still.still)
            self.assertEqual(sorted(p.suffix for p in (Path(data) / 'frame_cache').iterdir()), ['.mov', '.png'])

    def test_another_export_wrote_the_same_clip(self):
        """Windows: os.replace fails while another export's ffmpeg holds the finished clip open. Use that clip."""
        fs = fs_for('glass')
        with tempfile.TemporaryDirectory() as data:
            real = os.replace

            def busy(src, dst):
                Path(dst).write_bytes(b'png from the other export')
                raise PermissionError(5, 'Access is denied')
            with mock.patch.object(frames.os, 'replace', side_effect=busy):
                layer = frames.render(fs, SMALL, 288, 512, 30, data)
            self.assertEqual(Path(layer.path).read_bytes(), b'png from the other export')
            self.assertEqual([p.suffix for p in (Path(data) / 'frame_cache').iterdir()], ['.png'])     # temp file gone

            def failing(src, dst):
                raise PermissionError(5, 'Access is denied')
            with mock.patch.object(frames.os, 'replace', side_effect=failing):          # no clip there: the error stands
                with self.assertRaises(PermissionError):
                    frames.render(fs_for('glass', frame_c1='#00FF00'), SMALL, 288, 512, 30, data)
            self.assertIs(os.replace, real)

    def test_prune(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            now = time.time()
            for i in range(4):
                f = folder / f'{i}.mov'
                f.write_bytes(b'x' * 1024)
                os.utime(f, (now - 100 + i, now - 100 + i))
            frames.prune(folder, cap=2560)
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ['2.mov', '3.mov'])
            frames.prune(folder, cap=0, keep=folder / '2.mov')       # the clip just written / in use stays
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ['2.mov'])


if __name__ == '__main__':
    unittest.main()
