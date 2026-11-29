"""Task 4: the cached facecam frame is overlaid on the export graph (styling.Plan._frame_graph)."""
import shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import frames
import layouts
import styling

try:
    import static_ffmpeg
    static_ffmpeg.add_paths()
    FFMPEG = subprocess.run(['ffmpeg', '-version'], capture_output=True).returncode == 0
except Exception:      # noqa: BLE001
    FFMPEG = False

RECTS = [(0, 0, 480, 270), (480, 0, 1440, 1080)]


class Base(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.data, True)
        self.src = str(self.data / 'missing.mp4')

    def build(self, body, layout='stack', W=1080, H=1920):
        """(plan, graph) for an export of `body` the way app.start_export builds it."""
        p = styling.plan(body, self.data)
        g = layouts.render_graph(layout, RECTS, .32, W, H, '', frames.layout_frame(body, layout, W))
        if p is None:
            return None, g
        p.data = self.data
        return p, p.graph(g, self.src, W, H, 5.0)


class NoFrame(Base):
    def test_no_frame_plan_unchanged(self):
        self.assertIsNone(styling.plan({}, self.data))
        self.assertIsNone(styling.plan({'frame_style': 'none'}, self.data))
        self.assertIsNone(styling.plan({'frame_style': ''}, self.data))
        p1, g1 = self.build({'padding': 6})
        p2, g2 = self.build({'padding': 6, 'frame_style': 'none'})
        self.assertEqual(g1, g2)
        self.assertEqual(p1.inputs, p2.inputs)
        self.assertNotIn('frlayer', g2)
        self.assertNotIn('fmask', g2)


@unittest.skipUnless(FFMPEG, 'needs ffmpeg')
class FrameGraph(Base):
    def setUp(self):
        super().setUp()
        self.layer = self.data / 'frame.mov'
        patcher = mock.patch('frames.render', return_value=frames.FrameLayer(str(self.layer), 0, 0, False))
        self.render = patcher.start()
        self.addCleanup(patcher.stop)

    def test_frame_makes_plan(self):
        self.assertIsInstance(styling.plan({'frame_style': 'neon', 'layout': 'stack', 'top': .32}, self.data), styling.Plan)

    def test_frame_graph(self):
        p, g = self.build({'frame_style': 'neon', 'layout': 'stack', 'top': .32})
        self.assertTrue(g.endswith('overlay=0:0:shortest=1[base]'), g[-120:])
        self.assertEqual(g.count('[fmask]'), 0)                  # stack: the cam fills its section, square, no rounding mask
        self.assertEqual(g.count('[base]'), 1)
        self.assertIn('-stream_loop', p.inputs)
        self.assertEqual(p.inputs[p.inputs.index('-stream_loop') + 1], '-1')
        self.assertIn(str(self.layer), p.inputs)
        cam = next(l for l in layouts.geometry('stack', .32, 1080, 1920, card=True)['layers'] if l['source'] == 'cam')
        self.assertEqual(self.render.call_args[0][1], frames.frame_box(frames.settings({'frame_style': 'neon'}), 'stack', cam, 1080))
        p, g = self.build({'frame_style': 'neon', 'layout': 'pip_tr', 'top': .32}, 'pip_tr')
        self.assertEqual(g.count('[fmask]'), 2)                  # small cams: rounded, mask produced once, used once
        self.assertTrue(any(str(a).endswith('.png') and 'round_' in str(a) for a in p.inputs), p.inputs)
        self.assertEqual(self.render.call_args[0][4], 30)        # no fps chosen: the source's rate (30 when unknown)

    def test_output_fps_and_name(self):
        self.build({'frame_style': 'neon', 'layout': 'stack', 'fps': 60, 'frame_name': True, 'frame_name_text': 'Neo'})
        args = self.render.call_args[0]
        self.assertEqual((args[2], args[3], args[4]), (1080, 1920, 60))
        self.assertEqual(args[6], 'Neo')

    def test_still_frame_loops_png(self):
        self.render.return_value = frames.FrameLayer(str(self.data / 'frame.png'), 10, 20, True)
        p, g = self.build({'frame_style': 'glass', 'layout': 'pip_tr'}, 'pip_tr')
        i = p.inputs.index(str(self.data / 'frame.png'))
        self.assertEqual(p.inputs[i - 5:i], ['-loop', '1', '-framerate', '30.000', '-i'])
        self.assertNotIn('-stream_loop', p.inputs)
        self.assertTrue(g.endswith('overlay=10:20:shortest=1[base]'))

    def test_mask_radius_is_clamped_like_the_frame(self):
        """Roundness 60 on a small camera corner: the mask uses the frame's clamped radius, so no gameplay shows between them."""
        from PIL import Image
        body = {'frame_style': 'neon', 'layout': 'pip_tr', 'top': .2, 'frame_radius': 60}
        p = styling.plan(body, self.data)
        p.data = self.data
        g = layouts.render_graph('pip_tr', RECTS, .2, 1080, 1920, '', frames.layout_frame(body, 'pip_tr', 1080))
        p.graph(g, self.src, 1080, 1920, 5.0)
        cam = next(l for l in layouts.geometry('pip_tr', .2, 1080, 1920)['layers'] if l['source'] == 'cam')
        mask = next(Path(a) for a in p.inputs if 'round_' in str(a))
        geo = frames._Geo(frames.settings(body), cam, 1080, 1920)
        self.assertEqual(mask.name, f"round_{cam['w']}x{cam['h']}_{int(geo.r)}.png")
        im = Image.open(mask).convert('L')
        self.assertEqual(im.getpixel((cam['w'] // 2, 0)), 255)        # top edge centre: cam, not a gap
        self.assertEqual(im.getpixel((2, cam['h'] // 2)), 255)

    def test_circle_has_no_mask(self):
        p, g = self.build({'frame_style': 'ring', 'layout': 'circle'}, 'circle')
        self.assertNotIn('[fmask]', g)
        self.assertIn('[frlayer]', g)
        self.assertTrue(self.render.call_args[0][1].get('circle'))

    def test_blur_layout_ignores_frame(self):
        body = {'frame_style': 'neon', 'layout': 'blur'}
        p, g = self.build(body, 'blur')
        self.assertEqual(g, layouts.render_graph('blur', RECTS, .32, 1080, 1920))
        self.assertEqual(p.inputs, [])
        self.render.assert_not_called()

    def test_template_ignores_frame(self):
        p, g = self.build({'frame_style': 'neon', 'layout': 'stack', 'template': 'x_dark'})
        self.assertNotIn(str(self.layer), p.inputs)
        self.assertNotIn('frlayer', g)
        self.render.assert_not_called()

    def test_card_wraps_the_frame(self):
        p, g = self.build({'frame_style': 'neon', 'layout': 'stack', 'padding': 6})
        self.assertIn('[frbase][frlayer]overlay=0:0:shortest=1[lay]', g)
        self.assertTrue(g.endswith('[bgc][card]overlay=(W-w)/2:(H-h)/2:shortest=1[base]'))

    def test_last_base_is_replaced(self):
        """A censor visual (clip_effects) rewrites [base] before the plan: only the last [base] gets the frame."""
        body = {'frame_style': 'neon', 'layout': 'stack'}
        p = styling.plan(body, self.data)
        p.data = self.data
        g0 = layouts.render_graph('stack', RECTS, .32, 1080, 1920, '', frames.layout_frame(body, 'stack', 1080))
        g0 = g0.replace('[base]', '[effect_input]') + ';[effect_input]null[base]'
        g = p.graph(g0, self.src, 1080, 1920, 5.0)
        self.assertIn('[effect_input]null[frbase]', g)
        self.assertEqual(g.count('[base]'), 1)


@unittest.skipUnless(FFMPEG, 'needs ffmpeg')
class RealExport(Base):
    def test_real_export_has_frame(self):
        from PIL import Image
        src = self.data / 'src.mp4'
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=1920x1080:r=30:d=3', '-pix_fmt', 'yuv420p',
                        str(src)], check=True)
        body = {'frame_style': 'neon', 'frame_glow': 0, 'layout': 'stack'}
        p = styling.plan(body, self.data)
        p.data = self.data
        g = layouts.render_graph('stack', RECTS, .32, 1080, 1920, '', frames.layout_frame(body, 'stack', 1080))
        g = p.graph(g, str(src), 1080, 1920, 3.0)
        out = self.data / 'out.png'
        r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(src), *p.inputs, '-filter_complex', g, '-map', '[base]',
                            '-frames:v', '1', str(out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        cam = next(l for l in layouts.geometry('stack', .32, 1080, 1920, card=True)['layers'] if l['source'] == 'cam')
        box = frames.frame_box(frames.settings(body), 'stack', cam, 1080)
        px = Image.open(out).convert('RGB').getpixel((box['x'] - 2, box['y'] + box['h'] // 2))     # in the border, inside the section
        for got, want in zip(px, (57, 243, 255)):
            self.assertLessEqual(abs(got - want), 60, px)


if __name__ == '__main__':
    unittest.main()
